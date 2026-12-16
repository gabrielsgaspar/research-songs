"""Divorce and marriage: the divorce rate, the crude marriage rate, and World Marriage Data.

Divorces come from table 16 of the UN Demographic Yearbook. For each country and year,
the loader keeps one row of the area Total: year of occurrence before year of
registration before other record types, then final figures before other figures,
then the latest source year. The rate is 1,000 times the divorces over the population
of the panel; a rate above 30 per 1,000 is a unit error and is left out.

World Marriage Data has observations that span `YearStart` to `YearEnd`. An observation
belongs to its `YearEnd`. When one country, year and sex has more than one, the loader
keeps one: census before survey before other processes, then the higher catalog id,
then a published tabulation before a value from the household file (`_HH`), then the
first data source in alphabetical order.

The two UN files give UN M49 codes. `population.load_m49_codes` turns them into ISO3
codes. Each loader returns its table and its row counts: rows in, rows out, and rows
left out for each reason.
"""

from pathlib import Path

import pandas as pd

DIVORCE_CONCEPT = "Divorce rate"
DIVORCE_FILE_NAME = "UNdata_Export_20260921_194828343.csv"
MARRIAGE_RATE_CONCEPT = "Marriage rate"
MARRIAGE_RATE_FILE_NAME = "marriage-rate-per-1000-inhabitants.csv"
WORLD_MARRIAGE_CONCEPT = "Age at marriage and share married"
WORLD_MARRIAGE_FILE_NAME = "undesa_pd_2019_wmd_marital_status.xlsx"

DIVORCE_COLUMN = "divorce_rate_per_1000"
MARRIAGE_RATE_COLUMN = "marriage_rate_per_1000"
SMAM_COLUMNS = {
    "Women": "singulate_mean_age_at_marriage_women",
    "Men": "singulate_mean_age_at_marriage_men",
}
CURRENTLY_MARRIED_COLUMN = "currently_married_women_25_29"
WORLD_MARRIAGE_COLUMNS = [*SMAM_COLUMNS.values(), CURRENTLY_MARRIED_COLUMN]
# The order is the column order of the panel.
COLUMNS = [DIVORCE_COLUMN, MARRIAGE_RATE_COLUMN, *WORLD_MARRIAGE_COLUMNS]

MAX_DIVORCE_RATE = 30.0
# The divorce file ends with a table of footnotes. This value of `Table Code` starts it.
FOOTNOTE_START = "footnoteSeqID"
# Record type code -> order: year of occurrence, then year of registration, then others.
RECORD_ORDER = {"1": 0, "2": 1}
FINAL_FIGURE = "0"
# World Marriage Data gives Kosovo a code that the WPP file does not have.
EXTRA_M49 = {11578: "XKX"}
SMAM_SHEET = "SMAM"
CURRENTLY_MARRIED_SHEET = "CURRENTLY MARRIED"
HEADER_ROW = 2
# Data process -> order. A process that is not named here comes after them.
PROCESS_ORDER = {"Census": 0, "Survey": 1, "Multiround surv": 1, "GGS": 1}
# Lowest and highest value that can be true.
RANGES = {
    MARRIAGE_RATE_COLUMN: (0, 50),
    **dict.fromkeys(SMAM_COLUMNS.values(), (10, 60)),
    CURRENTLY_MARRIED_COLUMN: (0, 100),
}


def _check_ranges(frame: pd.DataFrame) -> None:
    for column in frame.columns.intersection(list(RANGES)):
        low, high = RANGES[column]
        if not frame[column].dropna().between(low, high).all():
            raise ValueError(f"{column} has a value outside {low} to {high}")


def load_divorces(path: Path, m49: dict[int, str]) -> tuple[pd.DataFrame, dict[str, int]]:
    """Return one divorce count per country and year, with its footnote text, and the counts."""
    raw = pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8")
    start = raw.index[raw["Table Code"].eq(FOOTNOTE_START)]
    end = start[0] if len(start) else len(raw)
    rows, notes = raw.iloc[:end], raw.iloc[end + 1 :]
    if not rows["Table Code"].eq("16").all():
        raise ValueError("the divorce file has rows of a table other than table 16")
    footnotes = dict(zip(notes["Table Code"], notes["Country or Area Code"], strict=True))
    total = rows[rows["Area"].eq("Total")]
    frame = pd.DataFrame(
        {
            "country_iso3": pd.to_numeric(total["Country or Area Code"], errors="raise").map(m49),
            "year": pd.to_numeric(total["Year"], errors="raise").astype("int64"),
            "divorces": pd.to_numeric(total["Value"], errors="raise").astype("float64"),
            "record_order": total["Record Type Code"].map(RECORD_ORDER).fillna(len(RECORD_ORDER)),
            "not_final": total["Reliability Code"].ne(FINAL_FIGURE),
            "source_year": pd.to_numeric(total["Source Year"], errors="raise"),
            # An unknown footnote number raises KeyError.
            "footnote": total["Value Footnotes"].map(
                lambda numbers: " ".join(footnotes[n] for n in numbers.split(",") if n)
            ),
        }
    )
    if (frame["divorces"] < 0).any():
        raise ValueError("the divorce file has a negative count")
    mapped = frame.dropna(subset=["country_iso3"])
    kept = mapped.sort_values(
        ["country_iso3", "year", "record_order", "not_final", "source_year"],
        ascending=[True, True, True, True, False],
        kind="stable",
    ).drop_duplicates(["country_iso3", "year"])
    counts = {
        "divorce_rows_in": len(raw),
        "divorce_left_out_footnote_table": len(raw) - end,
        "divorce_left_out_not_total_area": len(rows) - len(total),
        "divorce_left_out_code_outside_wpp": len(frame) - len(mapped),
        "divorce_left_out_second_row_of_country_year": len(mapped) - len(kept),
        "divorce_country_years": len(kept),
    }
    kept = kept[["country_iso3", "year", "divorces", "footnote"]]
    return kept.reset_index(drop=True), counts


def divorce_rates(
    divorces: pd.DataFrame, population: pd.DataFrame
) -> tuple[pd.DataFrame, dict[str, int]]:
    """Return divorces per 1,000 persons where the population is known, and the counts."""
    joined = divorces.merge(
        population[["country_iso3", "year", "population_total"]],
        on=["country_iso3", "year"],
        how="left",
        validate="1:1",
    )
    known = joined[joined["population_total"].notna()]
    rate = 1000 * known["divorces"] / known["population_total"]
    kept = known.assign(**{DIVORCE_COLUMN: rate})[rate <= MAX_DIVORCE_RATE]
    counts = {
        "divorce_left_out_no_population": len(joined) - len(known),
        "divorce_left_out_above_30_per_1000": len(known) - len(kept),
        "divorce_rows_out": len(kept),
        "divorce_rows_out_with_footnote": int(kept["footnote"].ne("").sum()),
    }
    return kept[["country_iso3", "year", DIVORCE_COLUMN]].reset_index(drop=True), counts


def load_marriage_rate(path: Path) -> tuple[pd.DataFrame, dict[str, int]]:
    """Return the crude marriage rate by country and year, and the counts."""
    raw = pd.read_csv(path, encoding="utf-8")
    rows = raw[raw["Code"].fillna("").str.fullmatch("[A-Z]{3}")]
    frame = pd.DataFrame(
        {
            "country_iso3": rows["Code"],
            "year": rows["Year"].astype("int64"),
            MARRIAGE_RATE_COLUMN: rows["Crude marriage rate"].astype("float64"),
        }
    ).dropna(subset=[MARRIAGE_RATE_COLUMN])
    if frame.duplicated(["country_iso3", "year"]).any():
        raise ValueError("the marriage rate file has duplicate country-year rows")
    _check_ranges(frame)
    counts = {
        "marriage_rate_rows_in": len(raw),
        "marriage_rate_left_out_not_a_country": len(raw) - len(rows),
        "marriage_rate_left_out_no_value": len(rows) - len(frame),
        "marriage_rate_rows_out": len(frame),
    }
    return frame.sort_values(["country_iso3", "year"]).reset_index(drop=True), counts


def _one_per_year(
    sheet: pd.DataFrame, m49: dict[int, str], name: str
) -> tuple[pd.DataFrame, dict[str, int]]:
    """Return one observation per country, year and sex (the rule above), and the counts."""
    rows = sheet.assign(
        country_iso3=sheet["ISO code"].astype("int64").map(m49 | EXTRA_M49),
        year=sheet["YearEnd"].astype("int64"),
        process_order=sheet["DataProcess"].map(PROCESS_ORDER).fillna(len(PROCESS_ORDER)),
        household_file=sheet["Data Source"].str.endswith("_HH"),
    )
    mapped = rows.dropna(subset=["country_iso3"])
    kept = mapped.sort_values(
        ["process_order", "DataCatalog ID", "household_file", "Data Source"],
        ascending=[True, False, True, True],
        kind="stable",
    ).drop_duplicates(["country_iso3", "year", "Sex"])
    counts = {
        f"{name}_rows_in": len(sheet),
        f"{name}_left_out_code_outside_wpp": len(rows) - len(mapped),
        f"{name}_left_out_second_observation": len(mapped) - len(kept),
        f"{name}_rows_out": len(kept),
    }
    return kept, counts


def load_world_marriage(path: Path, m49: dict[int, str]) -> tuple[pd.DataFrame, dict[str, int]]:
    """Return the mean age at marriage by sex and the share of women 25-29 who are married."""
    sheets = pd.read_excel(
        path, sheet_name=[SMAM_SHEET, CURRENTLY_MARRIED_SHEET], header=HEADER_ROW
    )
    smam, counts = _one_per_year(sheets[SMAM_SHEET], m49, "smam")
    married = sheets[CURRENTLY_MARRIED_SHEET]
    married = married[married["AgeGroup"].eq("[25-29]") & married["Sex"].eq("Women")]
    married, married_counts = _one_per_year(married, m49, "currently_married_women_25_29")
    wide = smam.pivot(index=["country_iso3", "year"], columns="Sex", values="DataValue")
    wide = wide.rename(columns=SMAM_COLUMNS).reindex(columns=list(SMAM_COLUMNS.values()))
    married = married.set_index(["country_iso3", "year"])["DataValue"]
    result = wide.join(married.rename(CURRENTLY_MARRIED_COLUMN), how="outer").reset_index()
    _check_ranges(result)
    counts |= married_counts | {"world_marriage_country_years": len(result)}
    return result.rename_axis(columns=None), counts
