"""GDP per capita: the Maddison Project Database file from Our World in Data.

Maddison ends in 2022. `extend_gdp` carries each country's last Maddison level forward
with the World Bank growth rate of real GDP per capita (NY.GDP.PCAP.KD.ZG).
"""

import json
import re
from pathlib import Path

import pandas as pd

CONCEPT = "GDP per capita"
FILE_NAME = "gdp-per-capita-maddison-project-database.csv"
VALUE_COLUMN = "GDP per capita"
MIN_COUNTRIES = 150
MIN_LAST_YEAR = 2020

GROWTH_CONCEPT = "GDP per capita growth"
GROWTH_INDICATOR = "NY.GDP.PCAP.KD.ZG"
GROWTH_FILE_NAME = f"{GROWTH_INDICATOR}.json"


def clean_gdp(frame: pd.DataFrame) -> pd.DataFrame:
    """Return `country_iso3`, `year`, `gdp_per_capita`, `gdp_is_extended` (False) for the
    country rows of the source."""
    missing = sorted({"Code", "Year", VALUE_COLUMN} - set(frame.columns))
    if missing:
        raise ValueError(f"the GDP source lacks columns: {missing}")
    # Aggregates (World, regions) have no code or a code that is not three letters.
    rows = frame[frame["Code"].astype(str).str.fullmatch(r"[A-Z]{3}")]
    gdp = pd.DataFrame(
        {
            "country_iso3": rows["Code"].astype(str),
            "year": rows["Year"].astype("int64"),
            "gdp_per_capita": pd.to_numeric(rows[VALUE_COLUMN], errors="coerce"),
            "gdp_is_extended": False,
        }
    ).dropna(subset=["gdp_per_capita"])
    if gdp.duplicated(["country_iso3", "year"]).any():
        raise ValueError("the GDP source has duplicate country-year rows")
    if not (gdp["gdp_per_capita"] > 0).all():
        raise ValueError("the GDP source has a value that is not positive")
    return gdp.sort_values(["country_iso3", "year"]).reset_index(drop=True)


def load_gdp(path: Path) -> pd.DataFrame:
    """Read the raw file, clean it, and refuse a file that is too short to be the full one."""
    gdp = clean_gdp(pd.read_csv(path, encoding="utf-8"))
    countries = gdp["country_iso3"].nunique()
    if countries < MIN_COUNTRIES:
        raise ValueError(f"expected at least {MIN_COUNTRIES} countries, found {countries}")
    if gdp["year"].max() < MIN_LAST_YEAR:
        raise ValueError(f"the GDP source ends before {MIN_LAST_YEAR}")
    return gdp


def clean_growth(records: list[dict]) -> pd.DataFrame:
    """Return `country_iso3`, `year`, `growth_percent` from the records of the World Bank API.

    Records with no value or with no three-letter code are left out. Aggregates such as
    WLD keep their code; they match no Maddison country.
    """
    rows = [
        (record["countryiso3code"], int(record["date"]), float(record["value"]))
        for record in records
        if record["indicator"]["id"] == GROWTH_INDICATOR
        and record["value"] is not None
        and re.fullmatch("[A-Z]{3}", record["countryiso3code"] or "")
    ]
    growth = pd.DataFrame(rows, columns=["country_iso3", "year", "growth_percent"])
    if growth.duplicated(["country_iso3", "year"]).any():
        raise ValueError("the growth source has duplicate country-year rows")
    if not (growth["growth_percent"] > -100).all():
        raise ValueError("the growth source has a fall of 100% or more")
    return growth


def load_growth(path: Path) -> pd.DataFrame:
    """Read the World Bank API answer (one page of all countries and years) and clean it."""
    header, records = json.loads(path.read_text(encoding="utf-8"))
    if header["pages"] != 1:
        raise ValueError(f"{path.name} is one page of {header['pages']}")
    return clean_growth(records)


def extend_gdp(gdp: pd.DataFrame, growth: pd.DataFrame) -> pd.DataFrame:
    """Add years after each country's last GDP year: the last level times the growth that follows.

    The chain stops at the first year with no growth rate. The added rows have
    `gdp_is_extended` True.
    """
    rates = dict(
        zip(
            zip(growth["country_iso3"], growth["year"], strict=True),
            growth["growth_percent"],
            strict=True,
        )
    )
    last = gdp.loc[gdp.groupby("country_iso3")["year"].idxmax()]
    added = []
    for country, year, level in last[["country_iso3", "year", "gdp_per_capita"]].itertuples(
        index=False
    ):
        while (country, year + 1) in rates:
            year += 1
            level *= 1 + rates[(country, year)] / 100
            added.append((country, year, level))
    extended = pd.DataFrame(added, columns=["country_iso3", "year", "gdp_per_capita"])
    return (
        pd.concat([gdp, extended.assign(gdp_is_extended=True)], ignore_index=True)
        .sort_values(["country_iso3", "year"])
        .reset_index(drop=True)
    )
