"""Figures of the topic scores over time. They use no model, except one trend by region.

`build` reads the newest analysis release and writes every figure: the breadth of topics
by year and across songs, the highest scores of a song, the topic scores of the late
years against the early years, the trend of each topic of a family, the turnover heat
maps, the shares of songs of each family, love and selfhood, spirituality by region, and
the distance of the topic scores of each country to the USA by decade.
The tables, the measures and the samples are in `topic_score_figures`. Each figure returns
its rows: the countries in, the countries out, the countries left out for each reason,
and the songs.
"""

import textwrap
from pathlib import Path

import duckdb
import matplotlib
import pandas as pd
from matplotlib.figure import Figure
from matplotlib.patches import Rectangle

from songs.common import plot_style as ps
from songs.stage_30_topics import topic_ids
from songs.stage_50_analysis import figure_data as fd
from songs.stage_50_analysis.regressions import least_squares
from songs.stage_50_analysis.sample_tiers import split_sample
from songs.stage_50_analysis.topic_score_figures import (
    COUNTRY,
    FIRST_YEAR,
    LARGEST,
    LAST_YEAR,
    LOVE,
    LOVE_NARROW,
    SELFHOOD,
    SHARE_SCORE,
    SMOOTH_MIN_YEARS,
    SMOOTH_YEARS,
    SONG,
    SPIRITUALITY,
    USA,
    Run,
    breadth_distribution,
    cell_table,
    family_label,
    percent_axis,
    prevalence,
    series,
    slug,
    song_table,
    top_scores,
)

MIN_REGION_COUNTRIES = 2
TURNOVER_LIMIT = 2
TURNOVER_COLORS = "RdBu"
BAND_ALPHA = 0.18
WEIGHT_LABELS = {SONG: "Song-weighted", COUNTRY: "Equal per country"}
# Measure of the distance of a country to the USA: the label of its axis.
DISTANCES = {"correlation": "Correlation with the USA", "gap": "Mean absolute gap to the USA"}


def _topic(topic: str) -> str:
    return f"{topic} {topic_ids.TOPIC_LABELS[topic]}"


def _year_axis(ax, step: int = 10) -> None:
    ax.set_xlim(FIRST_YEAR, LAST_YEAR)
    ax.set_xticks(range(FIRST_YEAR, LAST_YEAR + 1, step))


def _band_line(
    ax, table: pd.DataFrame, color: str, label: str | None = None, x: str = "year"
) -> None:
    ax.fill_between(
        table[x], table["low"], table["high"], color=color, alpha=BAND_ALPHA, linewidth=0
    )
    ax.plot(table[x], table["value"], color=color, label=label)


def _key_under(fig: Figure, grid, entries: dict[str, str], columns: int = 4) -> None:
    """Draw the key (label: color) under a grid of panels, on one hidden axis over the grid."""
    ax = fig.add_subplot(grid[:, :], zorder=-1)
    ax.set_axis_off()
    for label, color in entries.items():
        ax.plot([], [], label=label, color=color)
    ps.legend_below(ax, columns=columns)


def _long(lines: dict[str, pd.DataFrame], **more: str) -> pd.DataFrame:
    """Return the tables of `lines` as one table, with the name of each line."""
    return pd.concat([table.assign(line=label, **more) for label, table in lines.items()])


SMOOTH_NOTE = (
    f"Each line is a centered {SMOOTH_YEARS}-year moving average of the yearly values, "
    f"with {SMOOTH_MIN_YEARS} or more years."
)
BAND_NOTE = "The bands are 95% intervals of the mean, with the same moving average."


def _weight_notes(kept: pd.DataFrame) -> list[str]:
    """Return the sentences that say what the two weights are, with the rows of the second."""
    used = kept[kept["songs"] >= fd.MIN_SONGS_COUNTRY_YEAR]
    return [
        f"{WEIGHT_LABELS[SONG]}: each song has the same weight. {WEIGHT_LABELS[COUNTRY]}: "
        "the mean of the country means of the year, for the country-years with "
        f"{fd.MIN_SONGS_COUNTRY_YEAR} or more scored songs "
        f"({ps.thousands(len(used))} country-years of "
        f"{ps.thousands(used['country_iso3'].nunique())} countries).",
        SMOOTH_NOTE,
    ]


def breadth_by_year(run: Run, sample: str = "Core") -> dict:
    """Draw the mean effective number of topics of a song by year, with the two weights."""
    kept, left_out = run.sample(sample)
    lines = {label: series(kept, "breadth", weight) for weight, label in WEIGHT_LABELS.items()}
    fig = Figure(figsize=ps.SIZE_STANDARD, layout="constrained")
    ax = fig.subplots()
    for (label, table), color in zip(lines.items(), ps.CATEGORICAL, strict=False):
        _band_line(ax, table, color, label)
    _year_axis(ax)
    ax.set_ylabel("Effective topics")
    ps.legend_below(ax)
    no_breadth = int((kept["songs"] - kept["breadth_n"]).sum())
    return run.save(
        fig,
        f"topic_breadth_by_year_{slug(sample)}",
        kept,
        left_out,
        data="Each line is the mean effective number of topics of a song, by year, in the "
        f"{sample} sample. The effective number of topics of a song is the exponential of "
        f"the entropy of its {len(topic_ids.TOPIC_IDS)} topic scores as shares of their sum.",
        values={
            "y": "Effective topics",
            "lines": _long(lines),
            "songs_with_no_score_above_zero": no_breadth,
        },
        more=[
            *_weight_notes(kept),
            BAND_NOTE,
            f"{ps.thousands(no_breadth)} songs with no score above 0 have no effective number.",
        ],
    )


def family_trends(run: Run, family: str, sample: str, *, by_country: bool = False) -> dict:
    """Draw one panel per topic of a family: its mean score by year.

    The lines are the two weights, or one line for each country of the sample
    (`by_country`), from the country-years with enough songs.
    """
    kept, left_out = run.sample(sample)
    topics = topic_ids.FAMILY_TOPIC_IDS[family]
    if by_country:
        groups = {str(name): rows for name, rows in kept.groupby("country_name")}
        lines = {
            topic: {name: series(rows, topic) for name, rows in groups.items()} for topic in topics
        }
        notes = [
            f"Each line is one country, from its years with {fd.MIN_SONGS_COUNTRY_YEAR} or "
            "more scored songs. Each song of a country has the same weight.",
            SMOOTH_NOTE,
        ]
    else:
        lines = {
            topic: {label: series(kept, topic, weight) for weight, label in WEIGHT_LABELS.items()}
            for topic in topics
        }
        notes = _weight_notes(kept)
    fig = Figure(figsize=ps.SIZE_WIDE, layout="constrained")
    grid = fig.add_gridspec(2, -(-len(topics) // 2))
    axes = grid.subplots(squeeze=False)
    for ax, topic in zip(axes.flat, topics, strict=False):
        for table, color in zip(lines[topic].values(), ps.CATEGORICAL, strict=False):
            _band_line(ax, table, color)
        ax.set_title(textwrap.fill(_topic(topic), 30))
        _year_axis(ax, 20)
    for ax in axes.flat[len(topics) :]:
        ax.set_visible(False)
    for ax in axes[:, 0]:
        ax.set_ylabel("Mean score")
    _key_under(fig, grid, dict(zip(lines[topics[0]], ps.CATEGORICAL, strict=False)))
    return run.save(
        fig,
        f"topic_trends_family_{family.lower()}_{slug(sample)}",
        kept,
        left_out,
        data=f"Each panel is one topic of family {family_label(family)}: its mean score (0 to "
        f"100) by year, in the sample {sample}. The label of a panel is the topic.",
        values={
            "y": "Mean score",
            "lines": pd.concat(
                _long(tables, topic_id=topic, topic=topic_ids.TOPIC_LABELS[topic])
                for topic, tables in lines.items()
            ),
        },
        more=[*notes, BAND_NOTE],
    )


def turnover(
    run: Run,
    sample: str,
    weighting: str = SONG,
    *,
    family: str | None = None,
    outline: str | None = None,
) -> dict:
    """Draw a heat map: one row per topic, one column per year, in units of the topic.

    A cell is the mean score of the topic in the year, less the mean over the years,
    divided by the standard deviation over the years. `family` keeps the topics of one
    family. `outline` draws a box around the rows of one family.
    """
    kept, left_out = run.sample(sample, min_songs=weighting == COUNTRY)
    topics = list(topic_ids.FAMILY_TOPIC_IDS[family] if family else topic_ids.TOPIC_DISPLAY_IDS)
    means = pd.DataFrame(
        {topic: series(kept, topic, weighting).set_index("year")["value"] for topic in topics}
    ).dropna(how="all")
    scaled = (means - means.mean()) / means.std(ddof=0)
    peaks = scaled.idxmax()

    fig = Figure(figsize=ps.SIZE_STANDARD if family else ps.SIZE_TALL, layout="constrained")
    ax = fig.subplots()
    first, last = int(scaled.index[0]), int(scaled.index[-1])
    image = ax.imshow(
        scaled.T.to_numpy(),
        aspect="auto",
        cmap=TURNOVER_COLORS,
        vmin=-TURNOVER_LIMIT,
        vmax=TURNOVER_LIMIT,
        interpolation="nearest",
        extent=(first - 0.5, last + 0.5, len(topics) - 0.5, -0.5),
    )
    ax.plot(
        peaks.to_numpy(),
        range(len(topics)),
        linestyle="none",
        marker="|",
        markersize=10,
        color=ps.PAPER_TEXT_COLOR,
    )
    ax.set_xticks(range(FIRST_YEAR, LAST_YEAR + 1, 10))
    ax.set_yticks(range(len(topics)), [_topic(topic) for topic in topics])
    families = [topic_ids.FAMILY_BY_TOPIC_ID[topic] for topic in topics]
    for row in range(1, len(topics)):
        if families[row] != families[row - 1]:
            ax.axhline(row - 0.5, color=ps.PAPER_TEXT_COLOR, linewidth=0.8)
    boxed = [row for row, letter in enumerate(families) if letter == outline]
    if boxed:
        ax.add_patch(
            Rectangle(
                (first - 0.5, boxed[0] - 0.5),
                last - first + 1,
                len(boxed),
                fill=False,
                edgecolor=ps.PAPER_TEXT_COLOR,
                linewidth=2.5,
                clip_on=False,
                zorder=4,
            )
        )
        for row in boxed:
            ax.get_yticklabels()[row].set_fontweight("bold")
    ticks = range(-TURNOVER_LIMIT, TURNOVER_LIMIT + 1)
    fig.colorbar(image, ax=ax, ticks=ticks, label="Standard deviations")

    cells = scaled.rename_axis(columns="topic_id").stack().rename("value").reset_index()
    cells["mean_score"] = means.rename_axis(columns="topic_id").stack().to_numpy()
    weight = (
        "the mean of the country means of the year, for the country-years with "
        f"{fd.MIN_SONGS_COUNTRY_YEAR} or more scored songs"
        if weighting == COUNTRY
        else "the mean over the songs of the year, each song with the same weight"
    )
    return run.save(
        fig,
        "topic_turnover"
        + (f"_family_{family.lower()}" if family else "")
        + f"_{slug(sample)}"
        + ("_country_means" if weighting == COUNTRY else "")
        + (f"_family_{outline.lower()}_outlined" if outline else ""),
        kept,
        left_out,
        data="Each row is one topic"
        + (f" of family {family_label(family)}" if family else ", in the order of the families")
        + f" and each column is one year, in the sample {sample}. A cell is the mean score "
        "of the topic in the year, less its mean over the years, in units of its standard "
        f"deviation over the years. The mean score of a year is {weight}, as a centered "
        f"{SMOOTH_YEARS}-year moving average with {SMOOTH_MIN_YEARS} or more years.",
        values={
            "x": "Year",
            "color": "Standard deviations",
            "cells": cells,
            "peak_year": peaks,
            "rows": {topic: _topic(topic) for topic in topics},
        },
        more=[
            "The black mark in a row is the year with the highest value. The color scale "
            f"stops at {TURNOVER_LIMIT} standard deviations."
        ]
        + (["The lines divide the families."] if not family else [])
        + ([f"The box marks family {family_label(outline)}."] if outline else []),
    )


def weighting_lines(
    run: Run,
    name: str,
    measures: dict[str, tuple[str, str]],
    *,
    share: bool,
    data: str,
    sample: str = "Core",
) -> dict:
    """Draw each measure by year with the two weights: a solid line and a dashed line.

    `measures` maps the label of a line to its measure in `MEASURES` and to the family
    that gives its color and marker. `share` writes the y-axis in percent of songs.
    """
    kept, left_out = run.sample(sample)
    dashes = {SONG: "-", COUNTRY: "--"}
    fig = Figure(figsize=ps.SIZE_LARGE, layout="constrained")
    ax = fig.subplots()
    tables = []
    for label, (measure, family) in measures.items():
        for weight, dash in dashes.items():
            table = series(kept, measure, weight)[["year", "value"]]
            ax.plot(
                table["year"],
                table["value"],
                dash,
                color=ps.FAMILY_COLORS[family],
                marker=ps.FAMILY_MARKERS[family],
                markevery=10,
                label=label if weight == SONG else None,
            )
            tables.append(table.assign(line=label, weight=WEIGHT_LABELS[weight]))
    for weight, dash in dashes.items():
        ax.plot([], [], dash, color=ps.PAPER_TEXT_COLOR, label=WEIGHT_LABELS[weight])
    _year_axis(ax)
    if share:
        percent_axis(ax.yaxis, 0.1)
    y_label = "Share of songs" if share else "Mean score"
    ax.set_ylabel(y_label)
    ps.legend_below(ax, columns=2)
    return run.save(
        fig,
        f"{name}_{slug(sample)}",
        kept,
        left_out,
        data=f"{data} The sample is {sample}.",
        values={"y": y_label, "lines": pd.concat(tables)},
        more=_weight_notes(kept),
    )


def spirituality_by_region(run: Run, sample: str = "Total with a region") -> dict:
    """Draw the mean score of the spirituality topic by region, and its trend by region."""
    kept, left_out = run.sample(sample)
    size = kept.groupby("region_name")["country_iso3"].transform("nunique")
    kept, small = split_sample(
        kept, {f"region with under {MIN_REGION_COUNTRIES} countries": size < MIN_REGION_COUNTRIES}
    )
    left_out |= small
    kept = kept.assign(
        score=kept[f"{SPIRITUALITY}_sum"] / kept[f"{SPIRITUALITY}_n"], decade=kept["year"] / 10
    )
    regions = {
        region: kept[kept["region_name"] == region]
        for region in ps.REGION_COLORS
        if (kept["region_name"] == region).any()
    }
    lines = {"All countries": series(kept, SPIRITUALITY, COUNTRY)[["year", "value"]]} | {
        region: series(rows, SPIRITUALITY, COUNTRY)[["year", "value"]]
        for region, rows in regions.items()
    }
    fits = {
        region: least_squares(
            rows, "score", ["decade"], fixed_effects=["country_iso3"], cluster="country_iso3"
        )
        for region, rows in regions.items()
    }
    trends = {region: fit.row("decade") for region, fit in fits.items()}

    fig = Figure(figsize=ps.SIZE_WIDE, layout="constrained")
    grid = fig.add_gridspec(1, 2, width_ratios=(3, 2))
    left, right = fig.add_subplot(grid[0]), fig.add_subplot(grid[1])
    colors = {"All countries": ps.PAPER_TEXT_COLOR} | ps.REGION_COLORS
    for label, table in lines.items():
        left.plot(table["year"], table["value"], color=colors[label])
    _year_axis(left)
    left.set_ylabel("Mean score")
    for position, (region, row) in enumerate(trends.items()):
        right.errorbar(
            row["estimate"],
            position,
            xerr=row["ci95_high"] - row["estimate"],
            color=colors[region],
            marker=ps.REGION_MARKER,
        )
    right.axvline(0, color=ps.PAPER_TEXT_COLOR, linestyle="--", linewidth=0.8)
    right.set_yticks(range(len(trends)), list(trends))
    right.set_ylim(len(trends) - 0.5, -0.5)
    right.set_xlabel("Trend per decade")
    _key_under(fig, grid, {label: colors[label] for label in lines})
    topic = _topic(SPIRITUALITY)
    return run.save(
        fig,
        "spirituality_by_region",
        kept,
        left_out,
        data=f"Left: the mean score (0 to 100) of the topic {topic} by year, for all "
        "countries and for each World Bank region. Each line is the mean of the country "
        "means of the year. Right: the linear trend of the country-year mean score, in "
        "score points per decade, for each region, with its 95% interval.",
        values={
            "left_y": "Mean score",
            "right_x": "Trend per decade",
            "lines": _long(lines),
            "trends": [
                {
                    "region": region,
                    "countries": fits[region].clusters,
                    "country_years": fits[region].n,
                }
                | row
                for region, row in trends.items()
            ],
        },
        more=[
            f"A country-year has {fd.MIN_SONGS_COUNTRY_YEAR} or more scored songs.",
            SMOOTH_NOTE,
            "The trend has one intercept for each country. Its standard error has one "
            "cluster for each country, and its interval uses Student's t with the number of "
            "countries less 1 as degrees of freedom.",
        ],
        sources=("World region",),
    )


def distance_to_usa(run: Run) -> dict:
    """Draw, by decade, how far the topic scores of the Core countries are from the USA."""
    kept, left_out = run.sample("Core", min_songs=True)
    topics = topic_ids.TOPIC_IDS
    means = pd.DataFrame({topic: kept[f"{topic}_sum"] / kept[f"{topic}_n"] for topic in topics})
    decade = (kept["year"] // 10 * 10).rename("decade")
    means = means.groupby([decade, kept["country_iso3"]]).mean()
    others = means.drop(index=USA, level="country_iso3")
    usa = means.xs(USA, level="country_iso3").reindex(others.index, level="decade")
    distance = pd.DataFrame(
        {"correlation": others.corrwith(usa, axis=1), "gap": (others - usa).abs().mean(axis=1)}
    ).groupby(level="decade")
    lines = {
        label: pd.DataFrame(
            {
                "value": distance[measure].mean(),
                "low": distance[measure].quantile(0.25),
                "high": distance[measure].quantile(0.75),
                "countries": distance[measure].count(),
            }
        ).reset_index()
        for measure, label in DISTANCES.items()
    }
    fig = Figure(figsize=ps.SIZE_WIDE, layout="constrained")
    for ax, (label, table) in zip(fig.subplots(1, 2), lines.items(), strict=True):
        _band_line(ax, table, ps.PAPER_TEXT_COLOR, x="decade")
        ax.set_xticks(table["decade"], [f"{value}s" for value in table["decade"]])
        ax.set_ylabel(label)
    return run.save(
        fig,
        "topic_scores_distance_to_usa",
        kept,
        left_out,
        data="Each point is one decade, in the Core sample without the USA. For each country "
        f"and decade, the {len(topics)} mean topic scores (0 to 100) are the mean of the "
        f"yearly means of the country. Left: the Pearson correlation, across the {len(topics)} "
        "topics, of the scores of a country with the scores of the USA in the same decade, as "
        f"the mean over the countries. Right: the mean absolute difference between the "
        f"{len(topics)} scores of a country and of the USA, in score points, as the mean over "
        "the countries. The band is the range from the 25th to the 75th percentile of the "
        "countries.",
        values={"left_y": DISTANCES["correlation"], "right_y": DISTANCES["gap"]}
        | {"lines": _long(lines)},
        more=[f"A country-year has {fd.MIN_SONGS_COUNTRY_YEAR} or more scored songs."],
    )


def build(data: Path, folder: Path) -> list[dict]:
    """Write every figure to `folder` from the newest release; return their row counts."""
    release = fd.latest_release(data)
    connection = duckdb.connect()
    connection.execute("SET memory_limit='6GB'")
    run = Run(cell_table(connection, release), folder, release.name)
    ps.apply_paper_matplotlib(matplotlib)
    core = sorted(run.sample("Core")[0]["country_iso3"].unique())
    songs = song_table(connection, release, core)
    families = list(topic_ids.FAMILY_TOPIC_IDS)
    love, selfhood = f"T01 to T{len(LOVE):02d}", f"{SELFHOOD[0]} to {SELFHOOD[-1]}"
    share = (
        "Each line is the share of songs with a score of "
        f"{SHARE_SCORE} or more (0 to 100) in one or more topics of"
    )
    return [
        breadth_by_year(run),
        breadth_distribution(run, songs),
        top_scores(run, songs),
        *(prevalence(run, sample, LARGEST) for sample in ("Core", "Extended")),
        *(
            prevalence(run, sample, emphasis)
            for sample in ("Core", "USA")
            for emphasis in (None, "D")
        ),
        *(
            prevalence(run, sample)
            for sample in (
                "Core without USA",
                "Core high income without USA",
                "Core not high income",
            )
        ),
        *(
            family_trends(run, family, sample)
            for sample in ("Extended", "Core")
            for family in families
        ),
        *(family_trends(run, family, "USA and GBR", by_country=True) for family in families),
        *(
            turnover(run, sample, weighting, family=family)
            for sample in ("Core", "Core without GBR and USA")
            for weighting in WEIGHT_LABELS
            for family in families
        ),
        turnover(run, "Core without GBR and USA"),
        turnover(run, "Core without USA", COUNTRY),
        turnover(run, "Core", outline="D"),
        weighting_lines(
            run,
            "family_share_of_songs",
            {family_label(family): (f"family_{family}_share", family) for family in families},
            share=True,
            data=f"{share} a family, by year.",
        ),
        weighting_lines(
            run,
            "love_and_selfhood_scores",
            {f"Love ({love})": ("love", "A"), f"Selfhood ({selfhood})": ("selfhood", "C")},
            share=False,
            data=f"Each line is a mean score (0 to 100) by year. Love is the mean of the "
            f"scores of the topics {love} of a song. Selfhood is the mean of the scores of "
            f"the topics {selfhood}.",
        ),
        weighting_lines(
            run,
            "love_and_selfhood_share_of_songs",
            {
                f"Love ({' and '.join(LOVE_NARROW)})": ("love_narrow_share", "A"),
                f"Selfhood ({selfhood})": ("selfhood_share", "C"),
            },
            share=True,
            data=f"{share} a group, by year. Love is the topics {' and '.join(LOVE_NARROW)}. "
            f"Selfhood is the topics {selfhood}.",
        ),
        spirituality_by_region(run),
        distance_to_usa(run),
    ]
