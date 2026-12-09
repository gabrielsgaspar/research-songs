"""The figure of the songs that each country still needs for the Core sample.

A country is Core when it has `CORE_MIN_SONGS_PER_DECADE` eligible songs in each of its
required decades (`sample_tiers`). `build` reads the newest analysis release and draws
the countries of the Extended sample that are not Core: one row per country, one
column per decade. The figure returns its rows.
"""

from pathlib import Path

import duckdb
import matplotlib
import numpy as np
import pandas as pd
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.figure import Figure

from songs.common import plot_style as ps
from songs.common.data_sources import canonical
from songs.stage_50_analysis import figure_data
from songs.stage_50_analysis.sample_tiers import (
    CORE,
    CORE_MIN_SONGS_PER_DECADE,
    SAMPLE_DECADES,
    load_independence,
    required_decades,
    split_sample,
)
from songs.stage_50_analysis.topic_correlation_figures import report

NAME = "songs_needed_for_core_by_decade"
IN_CORE = "in the Core sample"
NOT_REQUIRED_COLOR = "#d9d9d9"


def decade_songs(connection: duckdb.DuckDBPyConnection, release: Path) -> pd.DataFrame:
    """Return the eligible songs of each country in each decade of `SAMPLE_DECADES`.

    The table has one row per country with songs and one column per decade.
    """
    counts = connection.execute(
        """
        SELECT country_iso3, year // 10 * 10 AS decade, count(*) AS songs
        FROM read_parquet(?) WHERE year BETWEEN ? AND ? GROUP BY ALL
        """,
        [str(release / "songs.parquet"), SAMPLE_DECADES[0], SAMPLE_DECADES[-1] + 9],
    ).df()
    table = counts.pivot_table(index="country_iso3", columns="decade", values="songs")
    return table.reindex(columns=list(SAMPLE_DECADES)).fillna(0).astype(int)


def songs_needed(songs: pd.DataFrame, independence: pd.DataFrame) -> pd.DataFrame:
    """Return the songs that each country of `songs` still needs in each decade for Core.

    A decade that the Core rule does not require of a country has no number (NaN).
    """
    needed = (CORE_MIN_SONGS_PER_DECADE - songs).clip(lower=0).astype(float)
    for iso3 in needed.index:
        needed.loc[iso3, ~needed.columns.isin(required_decades(iso3, independence))] = np.nan
    return needed


def core_gap(
    countries: pd.DataFrame,
    songs: pd.DataFrame,
    independence: pd.DataFrame,
    folder: Path,
    release: str,
) -> dict:
    """Draw the songs needed for Core by country and decade, with the songs in each cell."""
    kept, left_out = split_sample(
        countries,
        {
            **figure_data.sample_reasons(countries, figure_data.EXTENDED),
            IN_CORE: countries["analysis_tier"] == CORE,
        },
    )
    sample = figure_data.sample_of(kept, left_out, songs="songs", by_exception="by_exception")
    needed = songs_needed(songs.reindex(kept["country_iso3"]).fillna(0).astype(int), independence)
    needed = needed.loc[needed.sum(axis=1).sort_values(kind="stable").index]
    stored = songs.reindex(needed.index).fillna(0).astype(int)
    names = kept.set_index("country_iso3")["country_name"].reindex(needed.index)
    ready = list(needed.index[needed.sum(axis=1) == 0])

    colors = LinearSegmentedColormap.from_list("needed", ["white", ps.CATEGORICAL[0]])
    colors = colors.with_extremes(bad=NOT_REQUIRED_COLOR)
    fig = Figure(figsize=ps.SIZE_TALL, layout="constrained")
    ax = fig.subplots()
    image = ax.imshow(
        needed.to_numpy(), cmap=colors, vmin=0, vmax=CORE_MIN_SONGS_PER_DECADE, aspect="auto"
    )
    for row, iso3 in enumerate(needed.index):
        for column, decade in enumerate(needed.columns):
            if not np.isnan(needed.at[iso3, decade]):
                ax.text(
                    column, row, ps.thousands(stored.at[iso3, decade]), ha="center", va="center"
                )
    ax.set_xticks(range(len(needed.columns)), [f"{decade}s" for decade in needed.columns])
    ax.set_yticks(range(len(needed)), list(names.fillna(names.index.to_series())))
    ax.tick_params(length=0)
    fig.colorbar(image, ax=ax, label="Songs needed", shrink=0.5)
    cells = pd.DataFrame(
        {
            "country_iso3": np.repeat(needed.index, len(needed.columns)),
            "decade": np.tile(needed.columns, len(needed)),
            "songs": stored.to_numpy().ravel(),
            "songs_needed": needed.to_numpy().ravel(),
        }
    )
    source = canonical("Independence year")
    ps.save_figure(
        fig,
        folder,
        NAME,
        data="Each row is one country of the Extended sample that is not in the Core sample. "
        "Each column is one decade. The number in a cell is the eligible songs of the country "
        "in the decade. The color is the songs that the country still needs in the decade for "
        f"the Core sample: {CORE_MIN_SONGS_PER_DECADE} eligible songs minus its songs, or 0. A "
        "gray cell with no number is a decade that the Core rule does not require of the "
        "country: the rule starts with the first full decade after the independence year. "
        "The rows are in the order of the total songs needed.",
        source=f"analysis release {release}; {source.source}",
        sample=sample,
        values={
            "color": "Songs needed",
            "songs_per_required_decade": CORE_MIN_SONGS_PER_DECADE,
            "row_order": list(needed.index),
            "need_no_song": ready,
            "country_names": names,
            "cells": cells,
        },
        more=[
            "The songs of the sample are the eligible songs of these countries in all years, "
            "and their songs with no year.",
            *(
                [
                    "Countries that need no song, but that the release does not name Core "
                    f"({len(ready)}): {', '.join(ready)}."
                ]
                if ready
                else []
            ),
        ],
    )
    return report(NAME, countries, sample) | {"need_no_song": ready}


def build(data: Path, folder: Path) -> list[dict]:
    """Write the figure to `folder` from the newest release; return its rows."""
    release = figure_data.latest_release(data)
    connection = duckdb.connect()
    connection.execute("SET memory_limit='6GB'")
    countries = figure_data.countries(connection, release)
    songs = decade_songs(connection, release)
    ps.apply_paper_matplotlib(matplotlib)
    return [core_gap(countries, songs, load_independence(), folder, release.name)]
