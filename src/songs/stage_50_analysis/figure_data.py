"""The tables that figures read from an analysis release, and the country samples.

Every figure reads the release through these functions. It makes its sample with
`sample_reasons` and `sample_tiers.split_sample`, and it counts its songs with
`sample_of`. So every figure states the same samples, with the same reasons, in the
same order. The release holds only eligible songs, so no function here applies a
rule to songs.
"""

from pathlib import Path

import duckdb
import pandas as pd

from songs.common import paths
from songs.stage_50_analysis.sample_tiers import CORE, TOTAL

EXTENDED = "Extended"
EXTENDED_MIN_SCORED_SONGS = 5000
# The years of the figures that show time, and the songs that a country-year needs.
SAMPLE_YEARS = (1950, 2019)
MIN_SONGS_COUNTRY_YEAR = 25
NO_REGION = "no region"


def latest_release(data: Path) -> Path:
    """Return the folder of the newest complete analysis release."""
    release = paths.latest_analysis_dir(data)
    if release is None:
        raise FileNotFoundError("no complete analysis/<YYYYMMDD>/ folder")
    return release


def countries(connection: duckdb.DuckDBPyConnection, release: Path) -> pd.DataFrame:
    """Return one row per country with songs: its counts, its years and its groups.

    `songs` counts every eligible song, `scored_songs` the songs with topic scores.
    `by_exception` and `scored_by_exception` count the songs that entered by exception.
    """
    return connection.execute(
        """
        SELECT country_iso3, songs, scored_songs, by_exception, scored_by_exception,
               first_year, last_year, country_name, region_name, world_bank_income_group,
               analysis_tier
        FROM (
            SELECT country_iso3, count(*) AS songs, count(*) FILTER (scored) AS scored_songs,
                   count(*) FILTER (by_exception) AS by_exception,
                   count(*) FILTER (scored AND by_exception) AS scored_by_exception,
                   min(year) AS first_year, max(year) AS last_year
            FROM read_parquet(?) GROUP BY country_iso3
        )
        LEFT JOIN (
            SELECT country_iso3, any_value(country_name) AS country_name,
                   any_value(region_name) AS region_name,
                   any_value(world_bank_income_group) AS world_bank_income_group,
                   any_value(analysis_tier) AS analysis_tier
            FROM read_parquet(?) GROUP BY country_iso3
        ) USING (country_iso3)
        ORDER BY country_iso3
        """,
        [str(release / "songs.parquet"), str(release / "country_year.parquet")],
    ).df()


def country_years(
    connection: duckdb.DuckDBPyConnection, release: Path, years: tuple[int, int] = SAMPLE_YEARS
) -> pd.DataFrame:
    """Return the country-year table of the release for `years`, rows with scored songs only.

    The topic columns are means over the scored songs of the country-year. The column
    `scored_by_exception` counts the scored songs that entered by exception.
    """
    return connection.execute(
        """
        SELECT panel.*, coalesce(scored_by_exception, 0) AS scored_by_exception
        FROM read_parquet(?) AS panel
        LEFT JOIN (
            SELECT country_iso3, year, count(*) AS scored_by_exception
            FROM read_parquet(?) WHERE scored AND by_exception GROUP BY ALL
        ) USING (country_iso3, year)
        WHERE num_songs_scored > 0 AND year BETWEEN ? AND ?
        ORDER BY country_iso3, year
        """,
        [str(release / "country_year.parquet"), str(release / "songs.parquet"), *years],
    ).df()


def sample_reasons(frame: pd.DataFrame, sample: str) -> dict[str, pd.Series]:
    """Return the reasons that leave a row of `frame` out of `sample`, for `split_sample`.

    `frame` has `country_iso3`, and one row per country or per country and year. The
    samples are Total (every country with songs), Core (`analysis_tier` of the release)
    and Extended (`EXTENDED_MIN_SCORED_SONGS` scored songs or more, in all years).
    """
    if sample == TOTAL:
        return {}
    if sample == CORE:
        return {
            "not in the Core sample (under 100 songs in a required decade)": frame["analysis_tier"]
            != CORE
        }
    if sample == EXTENDED:
        return {
            f"under {EXTENDED_MIN_SCORED_SONGS:,} scored songs": frame["scored_songs"]
            < EXTENDED_MIN_SCORED_SONGS
        }
    raise ValueError(f"sample must be {TOTAL}, {CORE} or {EXTENDED}; got {sample}")


def sample_of(
    kept: pd.DataFrame,
    left_out: dict[str, list[str]],
    *,
    songs: str = "scored_songs",
    by_exception: str = "scored_by_exception",
) -> dict:
    """Return the sample of a figure, with the keys of `plot_style.SAMPLE_KEYS`.

    `kept` is the rows that the figure uses: one per country (with `first_year` and
    `last_year`) or one per country and year (with `year`). `songs` and `by_exception`
    name the columns that count the songs of a row.
    """
    years = kept["year"] if "year" in kept else kept[["first_year", "last_year"]].stack()
    return {
        "countries": int(kept["country_iso3"].nunique()),
        "first_year": int(years.min()),
        "last_year": int(years.max()),
        "songs": int(kept[songs].sum()),
        "by_exception": int(kept[by_exception].sum()),
        "left_out": left_out,
    }
