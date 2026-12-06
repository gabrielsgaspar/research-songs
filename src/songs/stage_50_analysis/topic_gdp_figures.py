"""Figures of the mean topic scores of each country against its GDP per capita.

`build` reads the newest analysis release and writes one figure for each topic family.
A figure has one panel for each topic of the family: one point per country and one
least-squares line. The lines describe the data. They have no standard errors.

The release holds only eligible songs, so this module leaves out no song by a rule of
its own. All figures use the same countries. Each figure returns its rows.
"""

import math
from pathlib import Path

import duckdb
import matplotlib
import numpy as np
import pandas as pd
from matplotlib.figure import Figure

from songs.common import plot_style as ps
from songs.common.data_sources import canonical
from songs.stage_30_topics.topic_ids import FAMILY_LABELS, FAMILY_TOPIC_IDS, TOPIC_IDS, TOPIC_LABELS
from songs.stage_50_analysis import figure_data
from songs.stage_50_analysis.sample_tiers import TOTAL, split_sample
from songs.stage_50_analysis.topic_correlation_figures import report

MACRO_YEAR = 2010
MIN_SCORED_SONGS = 500
POINT_SIZE = 10


def country_points(connection: duckdb.DuckDBPyConnection, release: Path) -> pd.DataFrame:
    """Return one row per country with songs: its mean topic scores and its GDP per capita.

    The means are over the scored songs of all years and the scored songs with no year.
    `first_year` and `last_year` are the years of the scored songs.
    """
    means = ", ".join(f"avg({topic}) AS {topic}" for topic in TOPIC_IDS)
    scores = connection.execute(
        f"""
        SELECT * FROM (
            SELECT country_iso3, min(year) AS first_year, max(year) AS last_year, {means}
            FROM read_parquet(?) WHERE scored GROUP BY country_iso3
        )
        LEFT JOIN (SELECT country_iso3, gdp_per_capita FROM read_parquet(?) WHERE year = ?)
            USING (country_iso3)
        """,
        [str(release / "songs.parquet"), str(release / "country_year.parquet"), MACRO_YEAR],
    ).df()
    countries = figure_data.countries(connection, release).drop(columns=["first_year", "last_year"])
    return countries.merge(scores, on="country_iso3", how="left", validate="one_to_one")


def sample_points(points: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Return the countries of the figures, and the sample for the note."""
    kept, left_out = split_sample(
        points,
        {
            **figure_data.sample_reasons(points, TOTAL),
            figure_data.NO_REGION: points["region_name"].isna(),
            f"under {MIN_SCORED_SONGS} scored songs": points["scored_songs"] < MIN_SCORED_SONGS,
            f"no GDP per capita in {MACRO_YEAR}": ~(points["gdp_per_capita"] > 0),
        },
    )
    return kept, figure_data.sample_of(kept, left_out)


def fit_line(gdp: pd.Series, score: pd.Series) -> dict[str, float]:
    """Fit the score on the natural log of GDP per capita by least squares."""
    slope, intercept = np.polyfit(np.log(gdp.to_numpy(dtype=float)), score.to_numpy(dtype=float), 1)
    return {"slope": float(slope), "intercept": float(intercept), "countries": len(gdp)}


def family_scatter(
    points: pd.DataFrame, kept: pd.DataFrame, sample: dict, family: str, folder: Path, release: str
) -> dict:
    """Draw one panel per topic of `family`: the country means against GDP per capita."""
    name = f"topic_scores_and_gdp_per_capita_family_{family.lower()}"
    topics = FAMILY_TOPIC_IDS[family]
    columns = math.ceil(len(topics) / 2)
    lines = {topic: fit_line(kept["gdp_per_capita"], kept[topic]) for topic in topics}
    ends = np.array([kept["gdp_per_capita"].min(), kept["gdp_per_capita"].max()])

    fig = Figure(figsize=ps.SIZE_WIDE, layout="constrained")
    grid = fig.add_gridspec(2, columns)
    first = None
    for n, topic in enumerate(topics):
        ax = first = fig.add_subplot(grid[n // columns, n % columns], sharex=first, sharey=first)
        ax.scatter(
            kept["gdp_per_capita"],
            kept[topic],
            s=POINT_SIZE,
            color=kept["region_name"].map(ps.REGION_COLORS),
            marker=ps.REGION_MARKER,
        )
        for iso3, gdp, score in zip(
            kept["country_iso3"], kept["gdp_per_capita"], kept[topic], strict=True
        ):
            ax.annotate(
                iso3,
                (gdp, score),
                xytext=(2, 1),
                textcoords="offset points",
                color=ps.POINT_LABEL_COLOR,
                fontsize=ps.POINT_LABEL_FONT_SIZE,
            )
        line = lines[topic]
        ax.plot(ends, line["intercept"] + line["slope"] * np.log(ends), color=ps.PAPER_TEXT_COLOR)
        ax.text(0.02, 0.97, f"{topic} {TOPIC_LABELS[topic]}", transform=ax.transAxes, va="top")
        ps.log_axes(ax, x=True)
        ax.set_ylim(0, 1.2 * kept[list(topics)].to_numpy().max())
        bottom = n + columns >= len(topics)
        ax.tick_params(labelbottom=bottom, labelleft=n % columns == 0)
        if bottom:
            ax.set_xlabel("Log GDP per capita")
        if n % columns == 0:
            ax.set_ylabel("Mean score")
    key = fig.add_subplot(grid[:, :], frameon=False)
    key.set_xticks([])
    key.set_yticks([])
    for region in kept["region_name"].drop_duplicates().sort_values():
        key.scatter([], [], color=ps.REGION_COLORS[region], marker=ps.REGION_MARKER, label=region)
    ps.legend_below(key)
    source = canonical("GDP per capita")
    ps.save_figure(
        fig,
        folder,
        name,
        data=f"Family {family}: {FAMILY_LABELS[family]}. Each panel is one topic of the family. "
        "Each point is one country: the mean score of the topic (0 to 100) over its scored "
        "songs of all years and its scored songs with no year, against its GDP per capita in "
        f"{MACRO_YEAR} ({source.unit}). The x-axis has a log scale. The line is a "
        "least-squares fit of the mean score on the natural log of GDP per capita, with the "
        "same weight for each country. The line describes the data. It has no standard error.",
        source=f"analysis release {release}; {source.source} ({source.version})",
        sample=sample,
        values={
            "x": "Log GDP per capita",
            "x_year": MACRO_YEAR,
            "x_unit": source.unit,
            "y": "Mean score",
            "panels": {topic: TOPIC_LABELS[topic] for topic in topics},
            "lines": lines,
            "points": kept[["country_iso3", "region_name", "gdp_per_capita", *topics]],
        },
        more=[
            f"A country needs {MIN_SCORED_SONGS} scored songs or more. All {len(FAMILY_LABELS)} "
            "figures of this kind use the same countries."
        ],
    )
    return report(name, points, sample)


def build(data: Path, folder: Path) -> list[dict]:
    """Write one figure per topic family to `folder` from the newest release; return their rows."""
    release = figure_data.latest_release(data)
    connection = duckdb.connect()
    connection.execute("SET memory_limit='6GB'")
    points = country_points(connection, release)
    kept, sample = sample_points(points)
    ps.apply_paper_matplotlib(matplotlib)
    return [
        family_scatter(points, kept, sample, family, folder, release.name)
        for family in FAMILY_TOPIC_IDS
    ]
