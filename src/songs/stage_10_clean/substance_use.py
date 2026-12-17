"""Alcohol and drugs: alcohol consumption, cannabis use, and deaths from drug use disorders.

Alcohol consumption comes from the WHO data portal, with UN M49 country codes. Deaths
from drug use disorders (WHO Global Health Estimates) come from an Our World in Data
file with one row per entity and year.
Cannabis use comes from the UNODC World Drug Report. Each loader returns its table
and its row counts: rows in, rows out, and rows left out for each reason.
"""

import re
from pathlib import Path

import pandas as pd

from songs.stage_10_clean import crises

ALCOHOL_CONCEPT = "Alcohol consumption"
ALCOHOL_FILE_NAME = "EE6F72A_ALL_LATEST.csv"
ALCOHOL_COLUMN = "alcohol_litres_per_capita"

CANNABIS_CONCEPT = "Drug use prevalence"
CANNABIS_FILE_NAME = "wdr2024_annex_1_1_prevalence_national.xlsx"
CANNABIS_COLUMN = "cannabis_use_prevalence"
CANNABIS_SHEET = "Cannabis"
CANNABIS_HEADER_ROW = 2  # two title lines come before the column names
# The age range of the sheet title. A row with no age range is for this range.
REFERENCE_AGES = "15-64"
# A survey that counts people younger than this does not measure adults.
YOUNGEST_FIRST_AGE = 12

DRUG_DEATHS_CONCEPT = "Deaths from drug use disorders"
DRUG_DEATHS_FILE_NAME = "death-rate-from-drug-use-disorders.csv"
DRUG_DEATHS_COLUMN = "drug_use_death_rate"

# Our World in Data gives Kosovo a code of its own. Other codes that start with OWID_ are groups.
OWID_CODES = {"OWID_KOS": "XKX"}
# Lowest and highest value that can be true.
RANGES = {ALCOHOL_COLUMN: (0, 30), CANNABIS_COLUMN: (0, 100), DRUG_DEATHS_COLUMN: (0, 200)}


def _check_range(frame: pd.DataFrame, column: str) -> None:
    low, high = RANGES[column]
    if not frame[column].between(low, high).all():
        raise ValueError(f"{column} has a value outside {low} to {high}")


def load_owid(path: Path, column: str, name: str) -> tuple[pd.DataFrame, dict[str, int]]:
    """Return the one value column of an Our World in Data file by country and year.

    A row with no code, or with the code of a group of countries, is left out.
    """
    raw = pd.read_csv(path, encoding="utf-8")
    values = [c for c in raw.columns if c.casefold() not in {"entity", "code", "year"}]
    if len(values) != 1:
        raise ValueError(f"{path.name} has {len(values)} value columns, not 1: {values}")
    code = raw["code"].replace(OWID_CODES)
    rows = raw[code.fillna("").str.fullmatch("[A-Z]{3}")]
    frame = pd.DataFrame(
        {
            "country_iso3": code[rows.index],
            "year": rows["year"].astype("int64"),
            column: pd.to_numeric(rows[values[0]], errors="raise"),
        }
    ).dropna(subset=[column])
    if frame.duplicated(["country_iso3", "year"]).any():
        raise ValueError(f"{path.name} has duplicate country-year rows")
    _check_range(frame, column)
    counts = {
        f"{name}_rows_in": len(raw),
        f"{name}_left_out_not_a_country": len(raw) - len(rows),
        f"{name}_left_out_no_value": len(rows) - len(frame),
        f"{name}_rows_out": len(frame),
    }
    return frame.sort_values(["country_iso3", "year"]).reset_index(drop=True), counts


def load_who_alcohol(path: Path, m49: dict[int, str]) -> tuple[pd.DataFrame, dict[str, int]]:
    """Return alcohol consumption (litres of pure alcohol per person aged 15+) by country and year.

    `m49` turns the UN M49 code of a country into its ISO3 code; an unknown code stops the
    build. Rows of groups of countries (regions, income groups, the world) and rows for one
    sex are left out.
    """
    raw = pd.read_csv(path, encoding="utf-8")
    countries = raw[raw["DIM_GEO_CODE_TYPE"].eq("COUNTRY")]
    rows = countries[countries["DIM_SEX"].eq("TOTAL")]
    codes = rows["DIM_GEO_CODE_M49"].astype("int64")
    unknown = sorted(set(codes) - set(m49))
    if unknown:
        raise ValueError(f"the WHO alcohol file has M49 codes with no ISO3 code: {unknown}")
    frame = pd.DataFrame(
        {
            "country_iso3": codes.map(m49),
            "year": rows["DIM_TIME"].astype("int64"),
            ALCOHOL_COLUMN: pd.to_numeric(rows["RATE_PER_CAPITA_N"], errors="raise"),
        }
    ).dropna(subset=[ALCOHOL_COLUMN])
    if frame.duplicated(["country_iso3", "year"]).any():
        raise ValueError(f"{path.name} has duplicate country-year rows")
    _check_range(frame, ALCOHOL_COLUMN)
    counts = {
        "alcohol_rows_in": len(raw),
        "alcohol_left_out_not_a_country": len(raw) - len(countries),
        "alcohol_left_out_one_sex": len(countries) - len(rows),
        "alcohol_left_out_no_value": len(rows) - len(frame),
        "alcohol_rows_out": len(frame),
    }
    return frame.sort_values(["country_iso3", "year"]).reset_index(drop=True), counts


def _survey_year(text: str) -> int:
    """Return the year of a survey. A survey over two years ("2022/23") gets the second."""
    match = re.fullmatch(r"(\d{4})(?:/(\d{2}))?", text.strip())
    if match is None:
        raise ValueError(f"the cannabis sheet has a year that is not a year: {text!r}")
    first, second = match.groups()
    return int(first[:2] + second) if second else int(first)


def load_cannabis(path: Path, lookup: dict[str, str]) -> tuple[pd.DataFrame, dict[str, int]]:
    """Return the share of people who used cannabis in the past year, and the row counts.

    The value is the best estimate, in percent. The year is the survey year. When a
    country has more than one row in a year, the loader keeps one: the age range 15-64
    before other ranges, then a household survey before other methods, then the first
    row in the file. A range that starts below age 12 does not measure adults and is
    left out. A row of a part of a country ("United Kingdom (Scotland)") is left out.
    """
    raw = pd.read_excel(path, sheet_name=CANNABIS_SHEET, header=CANNABIS_HEADER_ROW)
    rows = raw[raw["Country/Territory"].notna()]
    valued = rows[rows["Best"].notna()]
    codes = crises.to_iso3(valued["Country/Territory"], lookup)
    mapped = valued[codes.notna()]
    ages = mapped["Age"].fillna(REFERENCE_AGES).astype(str).str.strip()
    first_age = ages.str.extract(r"^(\d+)", expand=False).astype("int64")
    adults = mapped[first_age >= YOUNGEST_FIRST_AGE]
    frame = pd.DataFrame(
        {
            "country_iso3": codes[adults.index],
            "year": adults["Year"].astype(str).map(_survey_year).astype("int64"),
            CANNABIS_COLUMN: adults["Best"].astype("float64"),
            "other_ages": ages[adults.index].ne(REFERENCE_AGES),
            "not_household": ~adults["Method"].fillna("").str.strip().str.startswith("HHS"),
        }
    )
    kept = frame.sort_values(
        ["country_iso3", "year", "other_ages", "not_household"], kind="stable"
    ).drop_duplicates(["country_iso3", "year"])
    _check_range(kept, CANNABIS_COLUMN)
    counts = {
        "cannabis_rows_in": len(rows),
        "cannabis_left_out_no_value": len(rows) - len(valued),
        "cannabis_left_out_part_of_country": len(valued) - len(mapped),
        "cannabis_left_out_ages_below_12": len(mapped) - len(adults),
        "cannabis_left_out_second_row_of_country_year": len(frame) - len(kept),
        "cannabis_rows_out": len(kept),
        "cannabis_rows_out_other_age_range": int(kept["other_ages"].sum()),
    }
    kept = kept[["country_iso3", "year", CANNABIS_COLUMN]]
    return kept.reset_index(drop=True), counts
