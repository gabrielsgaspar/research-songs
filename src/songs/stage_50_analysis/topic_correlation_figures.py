"""Figures of the correlations between topic scores across songs.

`build` reads the newest analysis release and writes four kinds of figure: the
correlation matrix of the 38 topics in a clustered order, the matrices of two periods
side by side, the percent change of each correlation between the periods, and bars
of the change of the correlation of one group of topics with each other topic.

The release holds only eligible songs, so this module leaves out no song by a rule of
its own. It reads the scored songs one time, as sums for each country and period
(`moments`). Every sample, weight and period comes from these sums. Each figure
returns its rows: the countries in, the countries out, and the countries left out
for each reason.
"""

from pathlib import Path
from typing import NamedTuple

import duckdb
import matplotlib
import numpy as np
import pandas as pd
from matplotlib.figure import Figure

from songs.common import plot_style as ps
from songs.common.data_sources import canonical
from songs.stage_30_topics.topic_ids import (
    FAMILY_BY_TOPIC_ID,
    FAMILY_LABELS,
    FAMILY_TOPIC_IDS,
    TOPIC_DISPLAY_IDS,
    TOPIC_IDS,
    TOPIC_LABELS,
)
from songs.stage_50_analysis import figure_data
from songs.stage_50_analysis.sample_tiers import CORE, split_sample

EARLY = (1950, 1969)
LATE = (2010, 2019)
OTHER_YEARS = "other years"
HIGH_INCOME = "High income"
NOT_HIGH_INCOME = "not a high-income country"
USA_BY_DESIGN = "USA is left out by design"
CHANGE_CAP = 200.0
BARS_PER_SIDE = 10
COLOR_MAP = "RdBu"
# shortcut: plot_style has no font size for the 38 labels of a matrix axis, and 9 pt
# labels overlap; move this size to plot_style when the standard names one.
MATRIX_FONT_SIZE = 7

SONGS, EQUAL, MEANS = "songs", "equal", "means"
# Weight: the end of the figure name, and the sentence of the note.
WEIGHTS = {
    SONGS: ("", "Each song has the same weight."),
    EQUAL: (
        "_equal_country_weight",
        "Each country has the same total weight: a song has the weight 1 divided by the "
        "number of songs of its country.",
    ),
    MEANS: (
        "_country_means",
        "The correlation is across countries: each country is one row with its mean scores.",
    ),
}
# Sample of a figure: the named sample, high-income countries only, without the USA.
SAMPLES = {
    "extended": (figure_data.EXTENDED, False, False),
    "extended_without_usa": (figure_data.EXTENDED, False, True),
    "core": (CORE, False, False),
    "core_without_usa": (CORE, False, True),
    "core_high_income_without_usa": (CORE, True, True),
}
CLUSTERED = (
    ("extended", SONGS),
    ("extended", EQUAL),
    ("extended_without_usa", SONGS),
    ("core_without_usa", EQUAL),
    ("core_high_income_without_usa", SONGS),
    ("core_without_usa", MEANS),
)
TWO_PERIODS = ("core", "core_without_usa", "core_high_income_without_usa")
# Group of topics whose mean score is compared with each other topic: the topic ids.
BUNDLES = {f"family_{family.lower()}": ids for family, ids in FAMILY_TOPIC_IDS.items()} | {
    "selfhood": ("T15", "T16", "T17", "T18")
}
DISPLAY_ORDER = [TOPIC_IDS.index(topic) for topic in TOPIC_DISPLAY_IDS]


class Moments(NamedTuple):
    """The sums of the scored songs of each country and period.

    `rows` has one row per country and period. Row `n` of `sums` holds the sum of each
    topic score, and row `n` of `products` the sum of each product of two topic scores,
    over the scored songs of row `n` of `rows`.
    """

    rows: pd.DataFrame
    sums: np.ndarray
    products: np.ndarray


def period_name(period: tuple[int, int]) -> str:
    return f"{period[0]} to {period[1]}"


def moments(connection: duckdb.DuckDBPyConnection, release: Path) -> Moments:
    """Read the scored songs of the release as sums for each country and period.

    The periods are `EARLY`, `LATE` and the other years (with the songs with no year).
    A country with songs and no scored song has rows with 0 songs.
    """
    pairs = [(first, second) for n, first in enumerate(TOPIC_IDS) for second in TOPIC_IDS[n:]]
    sums = ", ".join(f"sum({topic}::DOUBLE) AS {topic}" for topic in TOPIC_IDS)
    products = ", ".join(f"sum({a}::DOUBLE * {b}) AS {a}_{b}" for a, b in pairs)
    table = connection.execute(
        f"""
        SELECT country_iso3,
               CASE WHEN year BETWEEN {EARLY[0]} AND {EARLY[1]} THEN '{period_name(EARLY)}'
                    WHEN year BETWEEN {LATE[0]} AND {LATE[1]} THEN '{period_name(LATE)}'
                    ELSE '{OTHER_YEARS}' END AS period,
               count(*) FILTER (scored) AS period_songs,
               count(*) FILTER (scored AND by_exception) AS period_by_exception,
               min(year) FILTER (scored) AS first_year, max(year) FILTER (scored) AS last_year,
               {sums}, {products}
        FROM read_parquet(?) GROUP BY country_iso3, period ORDER BY country_iso3, period
        """,
        [str(release / "songs.parquet")],
    ).df()
    groups = figure_data.countries(connection, release)[
        ["country_iso3", "scored_songs", "analysis_tier", "world_bank_income_group"]
    ]
    rows = table.iloc[:, :6].merge(groups, on="country_iso3", how="left", validate="many_to_one")
    cross = np.zeros((len(table), len(TOPIC_IDS), len(TOPIC_IDS)))
    upper = np.triu_indices(len(TOPIC_IDS))
    cross[:, upper[0], upper[1]] = cross[:, upper[1], upper[0]] = np.nan_to_num(
        table[[f"{a}_{b}" for a, b in pairs]].to_numpy(dtype=float)
    )
    return Moments(rows, np.nan_to_num(table[list(TOPIC_IDS)].to_numpy(dtype=float)), cross)


def select(
    rows: pd.DataFrame,
    sample: str,
    periods: tuple[tuple[int, int], ...] = (),
) -> tuple[pd.DataFrame, dict]:
    """Return the rows of one sample of `SAMPLES`, and the sample for the note.

    The reasons have a fixed order: the named sample, the income group, the USA, then
    the rows with no scored song in `periods` (all years when `periods` is empty).
    """
    base, high_income, without_usa = SAMPLES[sample]
    reasons = dict(figure_data.sample_reasons(rows, base))
    if high_income:
        reasons[NOT_HIGH_INCOME] = rows["world_bank_income_group"] != HIGH_INCOME
    if without_usa:
        reasons[USA_BY_DESIGN] = rows["country_iso3"] == "USA"
    names = [period_name(period) for period in periods]
    reasons["no scored song" + (f" in {' or '.join(names)}" if names else "")] = (
        rows["period_songs"] == 0
    ) | ~rows["period"].isin(names or rows["period"])
    kept, left_out = split_sample(rows, reasons)
    return kept, figure_data.sample_of(
        kept, left_out, songs="period_songs", by_exception="period_by_exception"
    )


def covariance(table: Moments, kept: pd.DataFrame, weight: str = SONGS) -> np.ndarray:
    """Return the covariance matrix of the 38 topic scores over the songs of `kept`."""
    index = kept.index.to_numpy()
    songs = kept["period_songs"].to_numpy(dtype=float)
    of_country = kept.groupby("country_iso3")["period_songs"].transform("sum").to_numpy(dtype=float)
    if weight == MEANS:
        means = pd.DataFrame(table.sums[index] / of_country[:, None])
        return np.cov(means.groupby(kept["country_iso3"].to_numpy()).sum(), rowvar=False)
    weights = 1 / of_country if weight == EQUAL else np.ones(len(kept))
    total = weights @ songs
    mean = weights @ table.sums[index] / total
    return np.einsum("n,nij->ij", weights, table.products[index]) / total - np.outer(mean, mean)


def correlation(matrix: np.ndarray) -> np.ndarray:
    """Return the Pearson correlation matrix of a covariance matrix."""
    scale = np.sqrt(np.diag(matrix))
    return matrix / np.outer(scale, scale)


def cluster_order(distance: np.ndarray) -> list[int]:
    """Return the leaf order of an average-linkage clustering of a distance matrix.

    Each step joins the two clusters with the smallest mean distance between their
    members. The joined cluster holds the leaves of the older cluster first.
    """
    clusters = {leaf: [leaf] for leaf in range(len(distance))}
    for joined in range(len(distance), 2 * len(distance) - 1):
        _, first, second = min(
            (distance[np.ix_(clusters[a], clusters[b])].mean(), a, b)
            for a in clusters
            for b in clusters
            if a < b
        )
        clusters[joined] = clusters.pop(first) + clusters.pop(second)
    return next(iter(clusters.values()))


def percent_change(early: np.ndarray, late: np.ndarray) -> np.ndarray:
    """Return the percent change from `early` to `late`, relative to the size of `early`."""
    with np.errstate(divide="ignore", invalid="ignore"):
        change = 100 * (late - early) / np.abs(early)
    np.fill_diagonal(change, 0)
    return change


def bundle_correlation(matrix: np.ndarray, members: list[int]) -> np.ndarray:
    """Return the correlation of the mean score of `members` with each of the 38 topics."""
    variance = matrix[np.ix_(members, members)].mean()
    return matrix[members].mean(axis=0) / np.sqrt(variance * np.diag(matrix))


def bundle_changes(early: np.ndarray, late: np.ndarray, topics: tuple[str, ...]) -> pd.DataFrame:
    """Return one row per topic outside `topics`, sorted by the change of its correlation.

    `early` and `late` are covariance matrices. `shown` marks the `BARS_PER_SIDE`
    lowest and the `BARS_PER_SIDE` highest changes.
    """
    members = [TOPIC_IDS.index(topic) for topic in topics]
    table = pd.DataFrame(
        {
            "topic_id": TOPIC_IDS,
            "topic": [TOPIC_LABELS[topic] for topic in TOPIC_IDS],
            "family": [FAMILY_BY_TOPIC_ID[topic] for topic in TOPIC_IDS],
            period_name(EARLY): bundle_correlation(early, members),
            period_name(LATE): bundle_correlation(late, members),
        }
    )
    table["change"] = table[period_name(LATE)] - table[period_name(EARLY)]
    table = table[~table["topic_id"].isin(topics)].sort_values("change", ignore_index=True)
    table["shown"] = (table.index < BARS_PER_SIDE) | (table.index >= len(table) - BARS_PER_SIDE)
    return table


def report(name: str, rows: pd.DataFrame, sample: dict) -> dict:
    """Return the row counts of one figure."""
    return {
        "figure": name,
        "countries_in": int(rows["country_iso3"].nunique()),
        "countries_out": sample["countries"],
        "left_out": sample["left_out"],
        "songs": sample["songs"],
        "songs_by_exception": sample["by_exception"],
    }


def _source(release: str, sample: str) -> str:
    income = canonical("Income group")
    high_income = SAMPLES[sample][1]
    return f"analysis release {release}" + (
        f"; {income.source} ({income.version})" if high_income else ""
    )


def _matrix_values(matrix: np.ndarray, order: list[int], digits: int) -> dict:
    ids = [TOPIC_IDS[n] for n in order]
    return {
        "topic_ids": ids,
        "topic_labels": [TOPIC_LABELS[topic] for topic in ids],
        "rows": np.round(matrix[np.ix_(order, order)], digits),
    }


def _draw_matrix(ax, matrix: np.ndarray, order: list[int], limit: float, *, labels: bool = True):
    """Draw a 38 by 38 matrix in `order`, with a color scale from -limit to +limit."""
    ids = [TOPIC_IDS[n] for n in order]
    image = ax.imshow(matrix[np.ix_(order, order)], cmap=COLOR_MAP, vmin=-limit, vmax=limit)
    ax.set_xticks(range(len(ids)), ids, rotation=90, fontsize=MATRIX_FONT_SIZE)
    names = [f"{topic} {TOPIC_LABELS[topic]}" for topic in ids] if labels else ids
    ax.set_yticks(range(len(ids)), names, fontsize=MATRIX_FONT_SIZE)
    ax.tick_params(length=0)
    return image


def _period_counts(kept: pd.DataFrame) -> list[str]:
    """Return one sentence per period: its songs and its countries."""
    return [
        f"{name}: {ps.thousands(part['period_songs'].sum())} songs of "
        f"{part['country_iso3'].nunique()} countries."
        for name, part in kept.groupby("period")
    ]


def _period_covariances(table: Moments, kept: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    early, late = (
        covariance(table, kept[kept["period"] == period_name(period)]) for period in (EARLY, LATE)
    )
    return early, late


def clustered(
    table: Moments, sample_name: str, weight: str, order: list[int], folder: Path, release: str
) -> dict:
    """Draw the correlation matrix of the topics over the songs of all years, in `order`."""
    name = f"topic_correlation_{sample_name}{WEIGHTS[weight][0]}"
    kept, sample = select(table.rows, sample_name)
    matrix = correlation(covariance(table, kept, weight))
    fig = Figure(figsize=ps.SIZE_TALL, layout="constrained")
    ax = fig.subplots()
    fig.colorbar(_draw_matrix(ax, matrix, order, 1), ax=ax, label="Correlation", shrink=0.5)
    ps.save_figure(
        fig,
        folder,
        name,
        data="Each cell is the Pearson correlation of two topic scores (0 to 100) across the "
        f"scored songs of all years and the scored songs with no year. {WEIGHTS[weight][1]} "
        "The topics are in the order of an average-linkage clustering of the correlations of "
        "the Extended sample with the same weight for each song. Every figure of this kind "
        "uses this order.",
        source=_source(release, sample_name),
        sample=sample,
        values={"color": "Correlation", "weight": weight, **_matrix_values(matrix, order, 4)},
    )
    return report(name, table.rows, sample)


def two_periods(table: Moments, sample_name: str, folder: Path, release: str) -> dict:
    """Draw the correlation matrices of `EARLY` and `LATE` side by side, in display order."""
    name = f"topic_correlation_two_periods_{sample_name}"
    kept, sample = select(table.rows, sample_name, (EARLY, LATE))
    matrices = [correlation(matrix) for matrix in _period_covariances(table, kept)]
    fig = Figure(figsize=ps.SIZE_WIDE, layout="constrained")
    axes = fig.subplots(1, 2)
    for ax, period, matrix in zip(axes, (EARLY, LATE), matrices, strict=True):
        image = _draw_matrix(ax, matrix, DISPLAY_ORDER, 1, labels=ax is axes[0])
        ax.set_xlabel(period_name(period))
    fig.colorbar(image, ax=axes, label="Correlation", shrink=0.7)
    ps.save_figure(
        fig,
        folder,
        name,
        data="Each cell is the Pearson correlation of two topic scores (0 to 100) across the "
        f"scored songs of one period: {period_name(EARLY)} in the left panel and "
        f"{period_name(LATE)} in the right panel. Each song has the same weight.",
        source=_source(release, sample_name),
        sample=sample,
        values={
            "color": "Correlation",
            **{
                period_name(period): _matrix_values(matrix, DISPLAY_ORDER, 4)
                for period, matrix in zip((EARLY, LATE), matrices, strict=True)
            },
        },
        more=_period_counts(kept),
    )
    return report(name, table.rows, sample)


def change(table: Moments, sample_name: str, folder: Path, release: str) -> dict:
    """Draw the percent change of each correlation from `EARLY` to `LATE`."""
    name = f"topic_correlation_change_{sample_name}"
    kept, sample = select(table.rows, sample_name, (EARLY, LATE))
    early, late = (correlation(matrix) for matrix in _period_covariances(table, kept))
    matrix = percent_change(early, late)
    beyond = int((np.abs(matrix) > CHANGE_CAP).sum())
    fig = Figure(figsize=ps.SIZE_TALL, layout="constrained")
    ax = fig.subplots()
    image = _draw_matrix(ax, matrix, DISPLAY_ORDER, CHANGE_CAP)
    fig.colorbar(image, ax=ax, label="Percent change", shrink=0.5)
    ps.save_figure(
        fig,
        folder,
        name,
        data="Each cell is the percent change of the Pearson correlation of two topic scores "
        f"(0 to 100) across scored songs, from {period_name(EARLY)} to {period_name(LATE)}: "
        "100 times the late correlation minus the early correlation, divided by the absolute "
        "early correlation. Each song has the same weight. The color scale stops at plus and "
        f"minus {CHANGE_CAP:.0f} percent.",
        source=_source(release, sample_name),
        sample=sample,
        values={
            "color": "Percent change",
            "color_cap": CHANGE_CAP,
            "cells_beyond_cap": beyond,
            **_matrix_values(matrix, DISPLAY_ORDER, 2),
        },
        more=[
            *_period_counts(kept),
            f"{beyond} of {matrix.size - len(matrix)} cells off the diagonal are beyond the "
            "color scale. The data file holds their values.",
        ],
    )
    return report(name, table.rows, sample)


def bundle_bars(
    rows: pd.DataFrame,
    kept: pd.DataFrame,
    sample: dict,
    bundle: str,
    changes: pd.DataFrame,
    bound: float,
    folder: Path,
    release: str,
) -> dict:
    """Draw the lowest and the highest changes of the correlation of one bundle with a topic."""
    name = f"{bundle}_correlation_change_by_topic"
    shown = changes[changes["shown"]].reset_index(drop=True)
    fig = Figure(figsize=ps.SIZE_LARGE, layout="constrained")
    ax = fig.subplots()
    for family, label in FAMILY_LABELS.items():
        part = shown[shown["family"] == family]
        if len(part):
            ax.barh(part.index, part["change"], color=ps.FAMILY_COLORS[family], label=label)
    ax.axvline(0, color=ps.PAPER_TEXT_COLOR, linewidth=0.8)
    ax.set_yticks(shown.index, list(shown["topic_id"] + " " + shown["topic"]))
    ax.set_xlim(-bound, bound)
    ax.set_xlabel("Change in correlation")
    ps.legend_below(ax, columns=2)
    topics = ", ".join(BUNDLES[bundle])
    ps.save_figure(
        fig,
        folder,
        name,
        data=f"The bundle is the mean of the scores (0 to 100) of the topics {topics} of a "
        "song. Each bar is one topic outside the bundle: the Pearson correlation of its "
        f"score with the bundle across the scored songs of {period_name(LATE)}, minus the "
        f"same correlation in {period_name(EARLY)}. Each song has the same weight. The "
        f"figure shows the {BARS_PER_SIDE} lowest and the {BARS_PER_SIDE} highest changes. "
        "The color is the family of the topic.",
        source=_source(release, "core"),
        sample=sample,
        values={
            "x": "Change in correlation",
            "bundle": bundle,
            "bundle_topic_ids": list(BUNDLES[bundle]),
            "x_limit": bound,
            "bars": changes,
        },
        more=[
            *_period_counts(kept),
            "Every figure of this kind has the same x-axis limits. The data file holds the "
            "topics that the figure does not show.",
        ],
    )
    return report(name, rows, sample)


def build(data: Path, folder: Path) -> list[dict]:
    """Write the correlation figures to `folder` from the newest release; return their rows."""
    release = figure_data.latest_release(data)
    connection = duckdb.connect()
    connection.execute("SET memory_limit='6GB'")
    table = moments(connection, release)
    ps.apply_paper_matplotlib(matplotlib)
    extended, _ = select(table.rows, "extended")
    order = cluster_order(1 - correlation(covariance(table, extended)))
    core, core_sample = select(table.rows, "core", (EARLY, LATE))
    early, late = _period_covariances(table, core)
    changes = {bundle: bundle_changes(early, late, topics) for bundle, topics in BUNDLES.items()}
    largest = max(part.loc[part["shown"], "change"].abs().max() for part in changes.values())
    bound = float(np.ceil(largest * 20) / 20)
    return [
        *(
            clustered(table, sample, weight, order, folder, release.name)
            for sample, weight in CLUSTERED
        ),
        *(two_periods(table, sample, folder, release.name) for sample in TWO_PERIODS),
        *(change(table, sample, folder, release.name) for sample in TWO_PERIODS),
        *(
            bundle_bars(table.rows, core, core_sample, bundle, part, bound, folder, release.name)
            for bundle, part in changes.items()
        ),
    ]
