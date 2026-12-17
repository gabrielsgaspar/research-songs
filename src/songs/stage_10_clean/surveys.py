"""Surveys of values and wellbeing: the Integrated Values Surveys, Hofstede, Barro and
McCleary, the WHR, and the Meta-Gallup survey of social connection.

Each loader returns its table and its row counts: rows in, rows out, and rows left out
for each reason. A country name becomes an ISO3 code through `crises.to_iso3`, which
stops on a name that `resources/country_names.csv` and the registry do not know.
"""

from pathlib import Path

import duckdb
import pandas as pd

from songs.stage_10_clean import crises

IVS_CONCEPT = "Religion, trust and environmental values"
IVS_FILE_NAME = "ivs_1981_2022.parquet"
# Panel column -> (question, lowest valid answer, highest valid answer, value of an answer).
# A negative answer is a missing code (don't know, no answer, not asked) and is left out.
# A recode turns the scale so that a higher value means more of the named thing.
IVS_MEASURES = {
    "ivs_religion_important": ("A006", 1, 4, "5 - A006"),
    "ivs_god_important": ("F063", 1, 10, "F063"),
    "ivs_attend_services": ("F028", 1, 8, "9 - F028"),
    "ivs_religious_person": ("F034", 1, 3, "CAST(F034 = 1 AS INTEGER)"),
    "ivs_trust_people": ("A165", 1, 2, "CAST(A165 = 1 AS INTEGER)"),
    "ivs_trust_neighborhood": ("G007_18_B", 1, 4, "5 - G007_18_B"),
    "ivs_trust_family": ("D001_B", 1, 4, "5 - D001_B"),
    "ivs_env_over_growth": ("B008", 1, 3, "CAST(B008 = 1 AS INTEGER)"),
    "ivs_env_give_income": ("B001", 1, 4, "5 - B001"),
    "ivs_env_pay_taxes": ("B002", 1, 4, "5 - B002"),
}
IVS_COLUMNS = list(IVS_MEASURES)
# A mean of fewer answers than this in a country and year is left out.
IVS_MIN_ANSWERS = 100
# IVS country codes (S009) that are not ISO alpha-2 codes of the World Bank list.
# None: a part of a country, or an area with no ISO3 code. Its answers are left out.
IVS_CODES = {
    "GB-GBN": "GBR",  # Great Britain, the EVS sample of the United Kingdom
    "RS-KM": "XKX",  # Kosovo
    "TW": "TWN",
    "GB-NIR": None,  # Northern Ireland, a separate EVS sample
    "NIR": None,  # Northern Ireland, a separate WVS sample
    "CY-TCC": None,  # the Turkish Cypriot community
}

HOFSTEDE_CONCEPT = "Cultural dimensions"
HOFSTEDE_FILE_NAME = "6-dimensions-2015-12-08-0-100.csv"
# Source column -> panel column. The order is the column order of the panel.
HOFSTEDE_SOURCE = {
    "pdi": "hofstede_pdi",
    "idv": "hofstede_idv",
    "mas": "hofstede_mas",
    "uai": "hofstede_uai",
    "ltowvs": "hofstede_lto",
    "ivr": "hofstede_ivr",
}
HOFSTEDE_COLUMNS = list(HOFSTEDE_SOURCE.values())

BARRO_CONCEPT = "Religious attendance and belief"
BARRO_FILE_NAME = "7_religion_adherence_data.xls"
BARRO_SHEET = "Sheet1"
# The surveys of the file: the World Values Survey (WV), the ISSP (IS) and Gallup (GA).
BARRO_SURVEYS = ("WV81", "WV90", "WV95", "WV00", "IS91", "IS98", "GA00")
# Item of the file -> panel column. A column of the file is the survey and the item: WV90CHMO.
BARRO_SOURCE = {"CHMO": "bm_attend_monthly", "GOD": "bm_believe_god"}
BARRO_COLUMNS = list(BARRO_SOURCE.values())

WHR_CONCEPT = "Subjective wellbeing"
WHR_FILE_NAME = "World-happiness-report-updated_2024.csv"
WHR_ENCODING = "cp1252"  # the copy is not UTF-8
WHR_SOURCE = {
    "Negative affect": "whr_negative_affect",
    "Positive affect": "whr_positive_affect",
}
WHR_COLUMNS = list(WHR_SOURCE.values())

WHR_LIFE_CONCEPT = "Life evaluation"
WHR_LIFE_FILE_NAME = "WHR26_Data_Figure_2.1.xlsx"
WHR_LIFE_SOURCE = "Life evaluation (3-year average)"
WHR_LIFE_COLUMN = "whr_life_evaluation"

GALLUP_CONCEPT = "Social connection"
# The raw folder has one file per group of people; each gives the percent of each answer.
GALLUP_FILES = {
    "": "all_connected.csv",
    "_male": "male_connected.csv",
    "_female": "female_connected.csv",
}
GALLUP_COLUMNS = [
    "gallup_connected",
    "gallup_not_connected",
    "gallup_connected_male",
    "gallup_connected_female",
]

# Lowest and highest value that can be true.
RANGES = {
    **{
        column: (0, 1) if "CAST" in value else (low, high)
        for column, (_, low, high, value) in IVS_MEASURES.items()
    },
    **dict.fromkeys(HOFSTEDE_COLUMNS, (0, 100)),
    **dict.fromkeys(BARRO_COLUMNS, (0, 1)),
    "whr_negative_affect": (0, 1),
    "whr_positive_affect": (0, 1),
    WHR_LIFE_COLUMN: (0, 10),
    **dict.fromkeys(GALLUP_COLUMNS, (0, 100)),
}


def check_ranges(frame: pd.DataFrame) -> None:
    """Raise ValueError when a column of `RANGES` has a value outside its range."""
    for column in frame.columns.intersection(list(RANGES)):
        low, high = RANGES[column]
        if not frame[column].dropna().between(low, high).all():
            raise ValueError(f"{column} has a value outside {low} to {high}")


def load_ivs(path: Path, alpha2: dict[str, str]) -> tuple[pd.DataFrame, dict[str, int]]:
    """Return the weighted IVS measures by country and survey year, and the row counts.

    The year is the survey year of the country (S020). The respondent weight is S017.
    When the WVS and the EVS both surveyed a country in one year, the answers of both
    surveys make one mean. `alpha2` turns the country code (S009) into an ISO3 code;
    `IVS_CODES` adds the codes that it does not have. An unknown code stops the build.
    """
    connection = duckdb.connect()
    connection.read_parquet(path.as_posix()).create_view("respondents")
    codes = alpha2 | IVS_CODES
    found = connection.sql("SELECT DISTINCT coalesce(S009, '') FROM respondents").fetchall()
    unknown = sorted({code for (code,) in found} - set(codes))
    if unknown:
        raise ValueError(f"IVS country codes with no ISO3 code: {unknown}")
    mapping = pd.DataFrame(list(codes.items()), columns=["S009", "country_iso3"])
    connection.register("mapping", mapping)

    def count(sql: str) -> int:
        return connection.sql(sql).fetchall()[0][0]

    measures = ", ".join(
        f"sum(S017 * ({value})) FILTER (WHERE {question} BETWEEN {low} AND {high}) "
        f"/ nullif(sum(S017) FILTER (WHERE {question} BETWEEN {low} AND {high}), 0) AS {column}, "
        f"count(*) FILTER (WHERE {question} BETWEEN {low} AND {high}) AS {column}_answers"
        for column, (question, low, high, value) in IVS_MEASURES.items()
    )
    cells = connection.sql(
        f"""
        SELECT country_iso3, CAST(S020 AS BIGINT) AS year, count(DISTINCT S001) AS studies,
            {measures}
        FROM respondents JOIN mapping USING (S009)
        WHERE country_iso3 IS NOT NULL
        GROUP BY ALL
        """
    ).df()
    counts = {
        "ivs_respondents_in": count("SELECT count(*) FROM respondents"),
        "ivs_respondents_left_out_part_of_country": count(
            "SELECT count(*) FROM respondents JOIN mapping USING (S009) WHERE country_iso3 IS NULL"
        ),
        "ivs_country_years": len(cells),
        "ivs_country_years_with_wvs_and_evs": int(cells["studies"].gt(1).sum()),
    }
    for column in IVS_COLUMNS:
        few = cells[f"{column}_answers"] < IVS_MIN_ANSWERS
        cells.loc[few, column] = None
        counts[f"{column}_left_out_fewer_than_{IVS_MIN_ANSWERS}_answers"] = int(
            (few & cells[f"{column}_answers"].gt(0)).sum()
        )
    frame = cells[["country_iso3", "year", *IVS_COLUMNS]].dropna(subset=IVS_COLUMNS, how="all")
    check_ranges(frame)
    counts["ivs_country_years_left_out_no_measure"] = len(cells) - len(frame)
    counts["ivs_rows_out"] = len(frame)
    return frame.sort_values(["country_iso3", "year"]).reset_index(drop=True), counts


def load_hofstede(path: Path, lookup: dict[str, str]) -> tuple[pd.DataFrame, dict[str, int]]:
    """Return the six Hofstede dimensions by country, and the row counts.

    A row of a region or of a part of a country (for example "Arab countries" or
    "Belgium French") has an empty code in `resources/country_names.csv` and is left out.
    """
    raw = pd.read_csv(path, sep=";", na_values="#NULL!", encoding="utf-8")
    codes = crises.to_iso3(raw["country"], lookup)
    rows = raw[codes.notna()]
    frame = pd.DataFrame({"country_iso3": codes[rows.index]}).join(
        rows[list(HOFSTEDE_SOURCE)].astype("float64").rename(columns=HOFSTEDE_SOURCE)
    )
    if frame["country_iso3"].duplicated().any():
        raise ValueError("the Hofstede file has two rows for one country")
    check_ranges(frame)
    counts = {
        "hofstede_rows_in": len(raw),
        "hofstede_left_out_region_or_part_of_country": len(raw) - len(rows),
        "hofstede_rows_out": len(frame),
    }
    return frame.sort_values("country_iso3").reset_index(drop=True), counts


def load_barro_mccleary(path: Path, lookup: dict[str, str]) -> tuple[pd.DataFrame, dict[str, int]]:
    """Return monthly attendance and belief in God by country, and the row counts.

    Each value is the mean of the surveys of `BARRO_SURVEYS` that have one. The rows under
    the table are notes, with no number in the column Ordering, and are left out. A row of
    a part of a country (the ISSP samples of East and West Germany) or of a territory
    outside the registry has an empty code in `resources/country_names.csv` and is left out.
    """
    raw = pd.read_excel(path, sheet_name=BARRO_SHEET, engine="calamine")
    columns = [f"{survey}{item}" for item in BARRO_SOURCE for survey in BARRO_SURVEYS]
    missing = sorted({"Ordering", "Country", *columns} - set(raw.columns))
    if missing:
        raise ValueError(f"the Barro and McCleary file lacks columns: {missing}")
    table = raw[pd.to_numeric(raw["Ordering"], errors="coerce").notna()]
    codes = crises.to_iso3(table["Country"], lookup)
    rows = table[codes.notna()]
    frame = pd.DataFrame({"country_iso3": codes[rows.index]})
    for item, column in BARRO_SOURCE.items():
        answers = rows[[f"{survey}{item}" for survey in BARRO_SURVEYS]].astype("float64")
        frame[column] = answers.mean(axis=1)
    frame = frame.dropna(subset=BARRO_COLUMNS, how="all")
    if frame["country_iso3"].duplicated().any():
        raise ValueError("the Barro and McCleary file has two rows for one country")
    check_ranges(frame)
    counts = {
        "barro_mccleary_rows_in": len(table),
        "barro_mccleary_left_out_part_of_country_or_territory": len(table) - len(rows),
        "barro_mccleary_left_out_no_survey": len(rows) - len(frame),
        "barro_mccleary_rows_out": len(frame),
    }
    return frame.sort_values("country_iso3").reset_index(drop=True), counts


def load_whr(path: Path, lookup: dict[str, str]) -> tuple[pd.DataFrame, dict[str, int]]:
    """Return positive and negative affect of the World Happiness Report by country and year.

    The year is the survey year of the Gallup World Poll. A row with neither value is left
    out; a row of an area with no code ("Somaliland region") too.
    """
    raw = pd.read_csv(path, encoding=WHR_ENCODING)
    codes = crises.to_iso3(raw["Country name"], lookup)
    rows = raw[codes.notna()]
    frame = (
        pd.DataFrame({"country_iso3": codes[rows.index], "year": rows["year"].astype("int64")})
        .join(rows[list(WHR_SOURCE)].astype("float64").rename(columns=WHR_SOURCE))
        .dropna(subset=WHR_COLUMNS, how="all")
    )
    if frame.duplicated(["country_iso3", "year"]).any():
        raise ValueError("the WHR file has duplicate country-year rows")
    check_ranges(frame)
    counts = {
        "whr_rows_in": len(raw),
        "whr_left_out_no_code": len(raw) - len(rows),
        "whr_left_out_no_value": len(rows) - len(frame),
        "whr_rows_out": len(frame),
    }
    return frame.sort_values(["country_iso3", "year"]).reset_index(drop=True), counts


def load_whr_life(path: Path, lookup: dict[str, str]) -> tuple[pd.DataFrame, dict[str, int]]:
    """Return the life evaluation of the World Happiness Report 2026 by country and year.

    The value is the mean of the Cantril ladder over 3 survey years; the year is the last
    of the 3. A row of an area with no code ("North Cyprus") is left out.
    """
    raw = pd.read_excel(path, sheet_name=0, engine="calamine")
    missing = sorted({"Year", "Country name", WHR_LIFE_SOURCE} - set(raw.columns))
    if missing:
        raise ValueError(f"the WHR 2026 file lacks columns: {missing}")
    codes = crises.to_iso3(raw["Country name"], lookup)
    rows = raw[codes.notna()]
    frame = pd.DataFrame(
        {
            "country_iso3": codes[rows.index],
            "year": rows["Year"].astype("int64"),
            WHR_LIFE_COLUMN: rows[WHR_LIFE_SOURCE].astype("float64"),
        }
    ).dropna(subset=[WHR_LIFE_COLUMN])
    if frame.duplicated(["country_iso3", "year"]).any():
        raise ValueError("the WHR 2026 file has duplicate country-year rows")
    check_ranges(frame)
    counts = {
        "whr_life_rows_in": len(raw),
        "whr_life_left_out_no_code": len(raw) - len(rows),
        "whr_life_left_out_no_value": len(rows) - len(frame),
        "whr_life_rows_out": len(frame),
    }
    return frame.sort_values(["country_iso3", "year"]).reset_index(drop=True), counts


def _percent(values: pd.Series) -> pd.Series:
    return pd.to_numeric(values.astype(str).str.strip().str.removesuffix("%"), errors="raise")


def load_gallup_connection(
    folder: Path, lookup: dict[str, str]
) -> tuple[pd.DataFrame, dict[str, int]]:
    """Return the percent of people who feel connected to others, one row per country.

    `gallup_connected` is the percent who feel very or fairly connected, and
    `gallup_not_connected` the percent who feel not at all connected, of all people. The
    male and female columns give the first percent for men and for women. Each file of
    `GALLUP_FILES` must name the same countries. A row of an area with no code
    ("Northern Cyprus") is left out.
    """
    parts = []
    for group, name in GALLUP_FILES.items():
        raw = pd.read_csv(folder / name, encoding="utf-8-sig")
        part = pd.DataFrame({f"gallup_connected{group}": _percent(raw["Very+Fairly"])})
        if not group:
            part["gallup_not_connected"] = _percent(raw["Not at all connected"])
        parts.append(part.set_axis(raw["Country"].str.strip()))
    if any(set(part.index) != set(parts[0].index) for part in parts):
        raise ValueError("the Gallup files do not name the same countries")
    table = pd.concat(parts, axis=1)
    codes = crises.to_iso3(table.index.to_series(), lookup)
    frame = table[codes.notna().to_numpy()][GALLUP_COLUMNS]
    frame.insert(0, "country_iso3", codes.dropna().to_numpy())
    if frame["country_iso3"].duplicated().any():
        raise ValueError("the Gallup files have two rows for one country")
    check_ranges(frame)
    counts = {
        "gallup_rows_in": len(table),
        "gallup_left_out_no_code": len(table) - len(frame),
        "gallup_rows_out": len(frame),
    }
    return frame.sort_values("country_iso3").reset_index(drop=True), counts
