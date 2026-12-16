"""Labor market: female labor force participation (World Bank) and unemployment (OECD)."""

from pathlib import Path

import pandas as pd

CONCEPT = "Female labor force participation"
FILE_NAME = "API_SL.TLF.CACT.FE.ZS_DS2_en_csv_v2_345713.csv"
INDICATOR = "SL.TLF.CACT.FE.ZS"
COLUMN = "female_labor_force_participation_rate"
HEADER_LINES = 4  # the download starts with four lines that are not the table

UNEMPLOYMENT_CONCEPT = "Unemployment rate"
UNEMPLOYMENT_FILE_NAME = "oecd_ialfs_une_annual.csv"
UNEMPLOYMENT_COLUMN = "unemployment_rate"


def clean_female_labor_force(frame: pd.DataFrame) -> pd.DataFrame:
    """Turn the wide table (one column per year) into country-year rows with a value."""
    missing = sorted({"Country Code", "Indicator Code"} - set(frame.columns))
    if missing:
        raise ValueError(f"the labor force source lacks columns: {missing}")
    years = [column for column in frame.columns if str(column).isdigit()]
    long = frame[frame["Indicator Code"].eq(INDICATOR)].melt(
        id_vars="Country Code", value_vars=years, var_name="year", value_name=COLUMN
    )
    labor = pd.DataFrame(
        {
            "country_iso3": long["Country Code"].astype(str).str.strip().str.upper(),
            "year": long["year"].astype("int64"),
            COLUMN: pd.to_numeric(long[COLUMN], errors="coerce"),
        }
    ).dropna(subset=[COLUMN])
    if labor.duplicated(["country_iso3", "year"]).any():
        raise ValueError("the labor force source has duplicate country-year rows")
    return labor.sort_values(["country_iso3", "year"]).reset_index(drop=True)


def load_female_labor_force(path: Path) -> pd.DataFrame:
    """Read the raw download and clean it."""
    return clean_female_labor_force(pd.read_csv(path, skiprows=HEADER_LINES, encoding="utf-8"))


def load_unemployment(path: Path) -> tuple[pd.DataFrame, dict[str, int]]:
    """Return the OECD unemployment rate by country and year, and the row counts.

    The OECD file has one row per area and year. A group of countries (EA20, EU27_2020,
    G7, OECD) has no ISO3 code and is left out.
    """
    raw = pd.read_csv(path, encoding="utf-8")
    rows = raw[raw["REF_AREA"].str.fullmatch("[A-Z]{3}")]
    frame = pd.DataFrame(
        {
            "country_iso3": rows["REF_AREA"],
            "year": rows["TIME_PERIOD"].astype("int64"),
            UNEMPLOYMENT_COLUMN: pd.to_numeric(rows["OBS_VALUE"], errors="raise"),
        }
    ).dropna(subset=[UNEMPLOYMENT_COLUMN])
    if frame.duplicated(["country_iso3", "year"]).any():
        raise ValueError("the unemployment file has duplicate country-year rows")
    if not frame[UNEMPLOYMENT_COLUMN].between(0, 100).all():
        raise ValueError(f"{UNEMPLOYMENT_COLUMN} has a value outside 0 to 100")
    counts = {
        "unemployment_rows_in": len(raw),
        "unemployment_left_out_not_a_country": len(raw) - len(rows),
        "unemployment_left_out_no_value": len(rows) - len(frame),
        "unemployment_rows_out": len(frame),
    }
    return frame.sort_values(["country_iso3", "year"]).reset_index(drop=True), counts
