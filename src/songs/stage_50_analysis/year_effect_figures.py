"""Figures of the year effects of topic scores, net of country fixed effects.

`build` reads the newest analysis release and writes line figures. Each line is one
measure: the mean of the scores of some topics over the scored songs of a country-year.
A model with country and year fixed effects gives the effect of each year relative to
`BASE_YEAR`, in units of the standard deviation of the country-year means of
`BASE_DECADE`. The standard errors have one cluster for each country.

The samples start from every country with songs (Total), 1950 to 2019, and keep the
country-years with `MIN_SONGS_COUNTRY_YEAR` scored songs or more. The release holds only
eligible songs, so this module leaves out no song by a rule of its own. Each figure
returns its rows.
"""

from collections.abc import Callable
from pathlib import Path

import duckdb
import matplotlib
import pandas as pd
from matplotlib.figure import Figure
from matplotlib.ticker import MultipleLocator

from songs.common import plot_style as ps
from songs.common.data_sources import canonical
from songs.stage_30_topics.topic_ids import (
    FAMILY_BY_TOPIC_ID,
    FAMILY_LABELS,
    FAMILY_TOPIC_IDS,
    TOPIC_LABELS,
)
from songs.stage_50_analysis import coefficient_plots as cp
from songs.stage_50_analysis import figure_data as fd
from songs.stage_50_analysis import regressions as rg
from songs.stage_50_analysis.sample_tiers import TOTAL, split_sample

BASE_YEAR = 1965
BASE_DECADE = (1960, 1969)
CLUSTER = "country_iso3"
Y_LABEL = "Year effect"
BAND = "ci95"
BAND_ALPHA = 0.15
MARKER_EVERY = 5

Measure = tuple[str, ...]
FAMILIES: tuple[Measure, ...] = tuple(FAMILY_TOPIC_IDS.values())
LOVE: Measure = FAMILY_TOPIC_IDS["A"]
FIRST_LOVE_TOPICS: Measure = ("T01", "T02")
SELFHOOD: Measure = ("T15", "T16", "T17", "T18")
SPIRITUALITY: Measure = ("T13",)

# A reason that leaves countries out of a sample: its text and the rows that it removes.
REASONS: dict[str, tuple[str, Callable[[pd.DataFrame], pd.Series]]] = {
    "no_income_group": (
        "no World Bank income group",
        lambda frame: frame["world_bank_income_group"].isna(),
    ),
    "not_high_income": (
        "not a high-income country",
        lambda frame: frame["world_bank_income_group"] != "High income",
    ),
    "high_income": (
        "a high-income country",
        lambda frame: frame["world_bank_income_group"] == "High income",
    ),
    "usa": ("USA is left out by design", lambda frame: frame["country_iso3"] == "USA"),
    "not_usa": ("not the USA", lambda frame: frame["country_iso3"] != "USA"),
}
INCOME_REASONS = {"no_income_group", "not_high_income", "high_income"}
# Figure: its measures, and the reasons of its sample after the reasons of every figure.
FIGURES: dict[str, tuple[tuple[Measure, ...], tuple[str, ...]]] = {
    "family_year_effects": (FAMILIES, ()),
    "love_and_selfhood_year_effects": ((LOVE, SELFHOOD), ()),
    "love_and_selfhood_year_effects_without_usa": ((LOVE, SELFHOOD), ("usa",)),
    "love_and_selfhood_year_effects_high_income_without_usa": (
        (LOVE, SELFHOOD),
        ("no_income_group", "not_high_income", "usa"),
    ),
    "love_and_selfhood_year_effects_usa": ((LOVE, SELFHOOD), ("not_usa",)),
    "love_and_selfhood_year_effects_not_high_income": (
        (LOVE, SELFHOOD),
        ("no_income_group", "high_income"),
    ),
    "first_love_topics_and_selfhood_year_effects": ((FIRST_LOVE_TOPICS, SELFHOOD), ()),
    "love_selfhood_and_spirituality_year_effects": ((LOVE, SELFHOOD, SPIRITUALITY), ()),
}


def measure_label(topics: Measure) -> str:
    """Return the label of a measure: its topic, its family, or its family and its topics."""
    family = FAMILY_BY_TOPIC_ID[topics[0]]
    if len(topics) == 1:
        return TOPIC_LABELS[topics[0]]
    if topics == FAMILY_TOPIC_IDS[family]:
        return FAMILY_LABELS[family]
    return f"{FAMILY_LABELS[family]} ({topics[0]} to {topics[-1]})"


def sample_rows(panel: pd.DataFrame, reasons: tuple[str, ...]) -> tuple[pd.DataFrame, dict]:
    """Return the country-years of one figure, and the countries left out for each reason."""
    few = f"no country-year with {fd.MIN_SONGS_COUNTRY_YEAR} scored songs or more"
    return split_sample(
        panel,
        {
            **fd.sample_reasons(panel, TOTAL),
            few: panel["num_songs_scored"] < fd.MIN_SONGS_COUNTRY_YEAR,
            **{REASONS[key][0]: REASONS[key][1](panel) for key in reasons},
        },
    )


def year_effects(kept: pd.DataFrame, topics: Measure) -> dict:
    """Return the effect of each year on one measure, relative to `BASE_YEAR`.

    The effects, their standard errors and their intervals are in units of `base_sd`: the
    standard deviation of the country-year means of `BASE_DECADE`. With one country there
    is no model: the effect is the mean of the year minus the mean of `BASE_YEAR`.
    """
    frame = kept[[CLUSTER, "year"]].assign(measure=kept[list(topics)].mean(axis=1))
    scale = float(frame.loc[frame["year"].between(*BASE_DECADE), "measure"].std(ddof=1))
    if BASE_YEAR not in set(frame["year"]) or not scale > 0:
        raise ValueError(f"the sample needs {BASE_YEAR} and a spread in {BASE_DECADE}")
    if frame[CLUSTER].nunique() == 1:
        by_year = frame.set_index("year")["measure"]
        effects = ((by_year - by_year[BASE_YEAR]) / scale).rename("estimate").reset_index()
        return {"base_sd": scale, "n": len(frame), "clusters": 1, "effects": effects}
    years = sorted(set(frame["year"]) - {BASE_YEAR})
    dummies = pd.DataFrame(
        {f"year_{year}": (frame["year"] == year).astype(float) for year in years}
    )
    fit = rg.least_squares(
        pd.concat([frame, dummies], axis=1),
        "measure",
        list(dummies),
        fixed_effects=[CLUSTER],
        cluster=CLUSTER,
    )
    rows = [{"year": year} | fit.row(f"year_{year}") for year in years]
    effects = pd.DataFrame(rows).set_index("year") / scale
    effects.loc[BASE_YEAR] = 0.0
    return {
        "base_sd": scale,
        "n": fit.n,
        "clusters": fit.clusters,
        "effects": effects.sort_index().reset_index(),
    }


def figure(panel: pd.DataFrame, name: str, folder: Path, release: str) -> dict:
    """Draw the year effects of the measures of one figure, each as a line with a band."""
    measures, reasons = FIGURES[name]
    kept, left_out = sample_rows(panel, reasons)
    sample = fd.sample_of(kept, left_out, songs="num_songs_scored")
    size = ps.SIZE_STANDARD if len(measures) <= 3 else ps.SIZE_LARGE
    fig = Figure(figsize=size, layout="constrained")
    ax = fig.subplots()
    ax.axhline(0, color=ps.PAPER_TEXT_COLOR, linewidth=0.6)
    values = {}
    for topics in measures:
        family = FAMILY_BY_TOPIC_ID[topics[0]]
        result = year_effects(kept, topics)
        effects, color = result["effects"], ps.FAMILY_COLORS[family]
        if f"{BAND}_low" in effects:
            ax.fill_between(
                effects["year"],
                effects[f"{BAND}_low"],
                effects[f"{BAND}_high"],
                color=color,
                alpha=BAND_ALPHA,
                linewidth=0,
            )
        ax.plot(
            effects["year"],
            effects["estimate"],
            color=color,
            marker=ps.FAMILY_MARKERS[family],
            markevery=MARKER_EVERY,
            markersize=4,
            label=measure_label(topics),
        )
        values[measure_label(topics)] = {"topics": list(topics)} | result
    ax.xaxis.set_major_locator(MultipleLocator(5))
    ax.set_xlabel("Year")
    ax.set_ylabel(Y_LABEL)
    ps.legend_below(ax, columns=2)
    one_country = sample["countries"] == 1
    model = (
        "With one country there is no model: the effect of a year is the mean of the year "
        f"minus the mean of {BASE_YEAR}, and there is no interval."
        if one_country
        else "The effects are from a least-squares model of the country-year means with "
        f"country and year fixed effects, relative to {BASE_YEAR}. The band is the 95% "
        "interval."
    )
    sources = [f"analysis release {release}"]
    if INCOME_REASONS & set(reasons):
        income = canonical("Income group")
        sources.append(f"{income.source} ({income.version})")
    degrees = sample["countries"] - 1
    ps.save_figure(
        fig,
        folder,
        name,
        data="Each line is the year effect of one measure. A measure is the mean of the "
        "scores (0 to 100) of its topics over the scored songs of a country-year. "
        f"{model} The unit is one standard deviation of the country-year means of "
        f"{BASE_DECADE[0]} to {BASE_DECADE[1]}. The figure uses {len(kept):,} country-years "
        f"with {fd.MIN_SONGS_COUNTRY_YEAR} scored songs or more.",
        source="; ".join(sources),
        sample=sample,
        values={
            "y": Y_LABEL,
            "base_year": BASE_YEAR,
            "base_decade": list(BASE_DECADE),
            "country_years": len(kept),
            "measures": values,
        },
        more=[]
        if one_country
        else [
            f"{cp.CLUSTERED} The intervals use a t distribution with {degrees} degrees of freedom."
        ],
    )
    return cp.report(name, panel, sample, country_years_in=len(panel), country_years_out=len(kept))


def build(data: Path, folder: Path) -> list[dict]:
    """Write the year-effect figures to `folder` from the newest release; return their rows."""
    release = fd.latest_release(data)
    panel = fd.country_years(duckdb.connect(), release)
    ps.apply_paper_matplotlib(matplotlib)
    return [figure(panel, name, folder, release.name) for name in FIGURES]
