"""The figures and tables of the validation presentation.

Do the topics of the songs of a country agree with what surveys and statistics say about
the country? `build` reads the newest analysis release and writes each figure to
`exhibits/figures/` and each table to `exhibits/tables/`.

The songs are the scored songs of the release, from a first year to `LAST_YEAR`. The
outcome of a topic is the percent of the songs of a country with a score of
`SCORE_CUTOFF` or more, counted from `songs.parquet`. A country enters a sample when it
has at least a threshold of these songs. The baseline is `BASELINE_FIRST_YEAR` to
`LAST_YEAR` and `BASELINE_THRESHOLD` songs; the appendix figures change the window, the
threshold, the countries and the outcome. A survey measure (the Integrated Values Survey,
Hofstede, Barro and McCleary, and Gallup social connection) is the mean of the country
over all its years; another
measure, and each control, is the mean of the country over the years of the window.

A figure whose measure has no value in the release is skipped: its report has the key
`skipped` with the reason, and no file is written. Each other report names the file.
"""

import json
import math
import re
import textwrap
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from fnmatch import fnmatch
from functools import partial
from pathlib import Path

import duckdb
import matplotlib
import numpy as np
import pandas as pd
from matplotlib.figure import Figure
from matplotlib.ticker import FuncFormatter, MultipleLocator

from songs.common import paths
from songs.common import plot_style as ps
from songs.common.data_sources import SOURCES_FILE, DataSource, load_sources
from songs.stage_30_topics.topic_ids import (
    FAMILY_LABELS,
    FAMILY_TOPIC_IDS,
    TOPIC_DEFINITIONS,
    TOPIC_IDS,
    TOPIC_LABELS,
)
from songs.stage_50_analysis import coefficient_plots as cp
from songs.stage_50_analysis import figure_data as fd
from songs.stage_50_analysis import regressions as rg
from songs.stage_50_analysis.sample_tiers import split_sample
from songs.stage_50_analysis.variable_definitions import COUNTRY_ONLY_YEARS, DEFINITIONS

COMMAND = "uv run songs figures validation"
DOCUMENT = "validation presentation"

LAST_YEAR = 2019
FIRST_YEARS = (1950, 1970, 1990)
BASELINE_FIRST_YEAR = 1970
THRESHOLDS = (1000, 5000)
BASELINE_THRESHOLD = 5000
SCORE_CUTOFF = 20
SHARE, MEAN = "share", "mean"
# An estimate needs this number of countries; a figure with fewer is skipped.
MIN_COUNTRIES = 10
PANEL_MIN_SONGS = 30
LONG_DIFFERENCE_YEARS = 10
SERIES_MIN_SONGS = 10
# The characters of one line of the label of a y-axis.
WRAP = 28

LOVE, SELF, RELIGIOSITY, SUBSTANCE = "love", "self", "religiosity", "substance"
LONELINESS, ISOLATION, MARRIAGE = "loneliness", "isolation", "marriage"
COMPONENT_FAMILIES = {LOVE: "A", SELF: "C"}
RELIGION_ITEMS = (
    "ivs_religion_important",
    "ivs_god_important",
    "ivs_attend_services",
    "ivs_religious_person",
)
COMPONENT_INPUTS: dict[str, tuple[str, ...]] = {
    LOVE: FAMILY_TOPIC_IDS["A"],
    SELF: FAMILY_TOPIC_IDS["C"],
    RELIGIOSITY: RELIGION_ITEMS,
    SUBSTANCE: ("alcohol_litres_per_capita", "cannabis_use_prevalence"),
    LONELINESS: ("whr_negative_affect", "whr_positive_affect", "whr_life_evaluation"),
    ISOLATION: ("gallup_connected", "gallup_not_connected"),
    MARRIAGE: ("singulate_mean_age_at_marriage_women", "currently_married_women_25_29"),
}
# The input with a positive loading, for a component whose inputs point in opposite ways.
COMPONENT_DIRECTION = {
    LONELINESS: "whr_negative_affect",
    ISOLATION: "gallup_not_connected",
    MARRIAGE: "currently_married_women_25_29",
}
# The inputs of a component of measures, as the notes name them.
COMPONENT_INPUT_TEXT = {
    RELIGIOSITY: "four items of the Integrated Values Survey (importance of religion, importance "
    "of God, attendance at religious services, and a religious person), each the mean of the "
    "country over all survey years",
    SUBSTANCE: "alcohol consumption (litres of pure alcohol per person aged 15 and over) and "
    "cannabis use (percent of adults), each the mean of the country over the years of the window",
    LONELINESS: "negative affect, positive affect and life evaluation (World Happiness Report), "
    "each the mean of the country over the years of the window",
    ISOLATION: "the percent of people who feel connected and the percent who feel not at all "
    "connected to other people (Meta-Gallup, 2022 and 2023)",
    MARRIAGE: "the singulate mean age at marriage of women and the percent of women aged 25 to "
    "29 who are married (UN World Marriage Data), each the mean of the country over the years "
    "of the window",
}
COMPONENT_LABELS = {
    LOVE: "Love component",
    SELF: "Self component",
    RELIGIOSITY: "Religiosity",
    SUBSTANCE: "Substance use component",
    LONELINESS: "Loneliness component",
    ISOLATION: "Social isolation component",
    MARRIAGE: "Marriage component",
}
COMPONENT_MEANING = {
    LOVE: "more songs on romantic love",
    SELF: "more songs on the self",
    RELIGIOSITY: "a more religious population",
    SUBSTANCE: "more alcohol and cannabis use",
    LONELINESS: "more negative affect, less positive affect and a lower life evaluation",
    ISOLATION: "fewer people who feel connected and more who feel not at all connected",
    MARRIAGE: "earlier marriage of women and more young women married",
}
WHR = ("whr_negative_affect", "whr_positive_affect", "whr_life_evaluation")
ENVIRONMENT = ("ivs_env_over_growth", "ivs_env_give_income", "ivs_env_pay_taxes")
HOFSTEDE = (
    "hofstede_pdi",
    "hofstede_idv",
    "hofstede_mas",
    "hofstede_uai",
    "hofstede_lto",
    "hofstede_ivr",
)
DIVORCE = "divorce_rate_per_1000"
BARRO_MCCLEARY = ("bm_attend_monthly", "bm_believe_god")
GALLUP = ("gallup_connected", "gallup_not_connected")
# The Gallup survey of social connection ran in 2022 and 2023: its songs are those of 2010 on.
CONNECTION_FIRST_YEAR = 2010
MEASURE_LABELS = {
    "bm_attend_monthly": "Monthly attendance (share)",
    "bm_believe_god": "Belief in God (share)",
    "gallup_connected": "Feel connected (%)",
    "gallup_not_connected": "Feel not at all connected (%)",
    "ivs_trust_people": "Trust in people",
    "ivs_trust_neighborhood": "Trust in the neighborhood",
    "ivs_trust_family": "Trust in the family",
    "ivs_env_over_growth": "Environment over growth",
    "ivs_env_give_income": "Give income for the environment",
    "ivs_env_pay_taxes": "Pay taxes for the environment",
    "alcohol_litres_per_capita": "Alcohol",
    "cannabis_use_prevalence": "Cannabis use",
    "drug_use_death_rate": "Drug use deaths",
    "whr_negative_affect": "Negative affect",
    "whr_positive_affect": "Positive affect",
    "whr_life_evaluation": "Life evaluation",
    DIVORCE: "Divorce rate",
    "marriage_rate_per_1000": "Marriage rate",
    "singulate_mean_age_at_marriage_women": "Age at first marriage, women",
    "currently_married_women_25_29": "Women 25 to 29 married (%)",
    "hofstede_pdi": "Power distance",
    "hofstede_idv": "Individualism",
    "hofstede_mas": "Masculinity",
    "hofstede_uai": "Uncertainty avoidance",
    "hofstede_lto": "Long-term orientation",
    "hofstede_ivr": "Indulgence",
}
LABELS = COMPONENT_LABELS | MEASURE_LABELS
MEASURES = (*RELIGION_ITEMS, *MEASURE_LABELS)
SURVEY_MEASURES = tuple(
    m for m in MEASURES if m.startswith("ivs_") or m in (*HOFSTEDE, *BARRO_MCCLEARY, *GALLUP)
)
YEARLY_MEASURES = tuple(m for m in MEASURES if m not in SURVEY_MEASURES)

# An exercise: the topic or component of the songs, the measure of the country, the expected sign.
Exercise = tuple[str, str, int]
MAIN_EXERCISES: tuple[Exercise, ...] = (
    ("T13", RELIGIOSITY, 1),
    ("T30", "ivs_trust_people", 1),
    ("T38", "alcohol_litres_per_capita", 1),
    ("T38", "cannabis_use_prevalence", 1),
    ("T38", SUBSTANCE, 1),
    ("T08", "whr_negative_affect", 1),
    ("T08", "whr_positive_affect", -1),
    ("T08", "whr_life_evaluation", -1),
    ("T08", LONELINESS, 1),
    (LOVE, DIVORCE, -1),
    (LOVE, "singulate_mean_age_at_marriage_women", -1),
    (LOVE, "currently_married_women_25_29", 1),
    (LOVE, MARRIAGE, 1),
    (LOVE, "hofstede_idv", -1),
    (SELF, "hofstede_idv", 1),
)
HOFSTEDE_EXERCISES: tuple[Exercise, ...] = (
    ("T27", "hofstede_pdi", 1),
    ("T20", "hofstede_pdi", -1),
    ("T22", "hofstede_pdi", -1),
    ("T23", "hofstede_pdi", -1),
    (SELF, "hofstede_idv", 1),
    ("T20", "hofstede_idv", 1),
    (LOVE, "hofstede_idv", -1),
    ("T18", "hofstede_mas", 1),
    ("T27", "hofstede_mas", 1),
    ("T30", "hofstede_mas", -1),
    ("T10", "hofstede_uai", 1),
    ("T09", "hofstede_uai", 1),
    ("T07", "hofstede_lto", -1),
    ("T17", "hofstede_lto", 1),
    ("T36", "hofstede_ivr", 1),
    ("T27", "hofstede_ivr", 1),
    ("T05", "hofstede_ivr", 1),
)
SUMMARY_EXERCISES = tuple(dict.fromkeys((*MAIN_EXERCISES, *HOFSTEDE_EXERCISES)))

REGION = ("region_name",)
CONTROLS = ("log_songs", "log_population", "log_gdp")
SPECIFICATIONS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "(1)": ((), ()),
    "(2)": ((), REGION),
    "(3)": (CONTROLS[:1], REGION),
    "(4)": (CONTROLS[:2], REGION),
    "(5)": (CONTROLS, REGION),
}
SPECIFICATION_LABELS = {
    "(1)": "(1) No controls",
    "(2)": "(2) Region fixed effects",
    "(3)": "(3) Plus log songs",
    "(4)": "(4) Plus log population",
    "(5)": "(5) Plus log GDP per capita",
}
SPECIFICATION_TEXT = (
    "Specification (1) has no controls and (2) has World Bank region fixed effects. (3) adds "
    "the log of the scored songs of the country in the window, (4) the log of its mean "
    "population over the window and (5) the log of its mean GDP per capita over the window. "
    "All specifications of a measure use the same countries."
)
MAIN_SPECIFICATION = "(2)"
X_LABEL = "Standardized coefficient"
STANDARDIZED = (
    "Each mark is the coefficient of the measure on the outcome, both in standard deviations "
    "across the countries of the estimate: the change of the outcome, in standard deviations, "
    "for one standard deviation more of the measure."
)

ENGLISH_SPEAKING = ("AUS", "CAN", "GBR", "IRL", "NZL", "USA")
HIGH_INCOME = "High income"
# A group that an appendix figure leaves out: the column and the values that name it.
GROUPS: dict[str, tuple[str, tuple[str, ...]]] = {
    "the United States": ("country_iso3", ("USA",)),
    "English-speaking countries": ("country_iso3", ENGLISH_SPEAKING),
    "high-income countries": ("world_bank_income_group", (HIGH_INCOME,)),
    **{region: ("region_name", (region,)) for region in ps.REGION_COLORS},
}
ALL_COUNTRIES = "All countries"
LOWEST, HIGHEST = "Without one region, lowest", "Without one region, highest"

CRISIS_COUNTRIES = ("GRC", "PRT", "IRL", "ITA", "ESP")
CRISIS_TOPICS = ("T25", "T23")
CRISIS_YEAR = 2010
ARAB_SPRING_TOPICS = ("T22", "T23", "T21", "T16", "T31")
ARAB_SPRING_YEAR = 2011
ARAB_SPRING_OTHERS = ("TUN", "MAR", "JOR")
SERIES_YEARS = (2000, LAST_YEAR)
MACRO = {"gdp_growth": "GDP per capita growth (%)", "unemployment_rate": "Unemployment (%)"}
RELIGIOSITY_SAMPLES = ((BASELINE_FIRST_YEAR, 1000), (1950, BASELINE_THRESHOLD), (1990, 5000))
BASE_COLUMNS = ("gdp_per_capita", "population_total", "region_name")
NO_GDP = "no GDP per capita in the window"
NO_POPULATION = "no population in the window"


@dataclass
class Release:
    """The tables of one analysis release that the validation figures read."""

    name: str
    countries: pd.DataFrame
    years: pd.DataFrame
    panel: pd.DataFrame
    counts: dict[str, int]
    tables: dict = field(default_factory=dict)


def read_release(connection: duckdb.DuckDBPyConnection, release: Path) -> Release:
    """Read a release: the countries, the scored songs of each country-year and the panel.

    `years` has, for each country and year from the first of `FIRST_YEARS` to `LAST_YEAR`,
    the scored songs, those that entered by exception, and for each topic `hits_<topic>`
    (the songs with a score of `SCORE_CUTOFF` or more) and `sum_<topic>` (the sum of scores).
    """
    topics = ", ".join(
        f"count(*) FILTER ({topic} >= {SCORE_CUTOFF}) AS hits_{topic}, sum({topic}) AS sum_{topic}"
        for topic in TOPIC_IDS
    )
    years = connection.execute(
        f"""
        SELECT country_iso3, CAST(year AS INTEGER) AS year, count(*) AS songs,
               count(*) FILTER (by_exception) AS by_exception, {topics}
        FROM read_parquet(?) WHERE scored AND year BETWEEN ? AND ?
        GROUP BY ALL ORDER BY ALL
        """,
        [str(release / "songs.parquet"), min(FIRST_YEARS), LAST_YEAR],
    ).df()
    panel = connection.execute(
        "SELECT * FROM read_parquet(?)", [str(release / "country_year.parquet")]
    ).df()
    manifest = json.loads((release / paths.MANIFEST_NAME).read_text(encoding="utf-8"))
    return Release(
        release.name, fd.countries(connection, release), years, panel, manifest.get("counts", {})
    )


def first_component(
    frame: pd.DataFrame, columns: Sequence[str], positive: str | None = None
) -> tuple[pd.Series, dict]:
    """Return the first principal component of the standardized `columns`, and its numbers.

    The component uses the rows with every column. Its sign makes the loading of `positive`
    positive, or else the sum of the loadings, so a higher value means more of what the
    columns measure. It is in standard deviations. With fewer than `MIN_COUNTRIES` rows,
    every value is missing.
    """
    rows = frame[list(columns)].astype(float).dropna()
    if len(rows) < MIN_COUNTRIES:
        return pd.Series(np.nan, index=frame.index), {}
    z = (rows - rows.mean()) / rows.std()
    values, vectors = np.linalg.eigh(np.corrcoef(z.to_numpy(), rowvar=False))
    vector = vectors[:, -1]
    lead = vector[list(columns).index(positive)] if positive else vector.sum()
    vector = vector * (1 if lead >= 0 else -1)
    scores = z.to_numpy() @ vector
    component = pd.Series(scores / scores.std(ddof=1), index=rows.index).reindex(frame.index)
    return component, {
        "countries": len(rows),
        "variance_share": float(values[-1] / values.sum()),
        "loadings": dict(zip(columns, map(float, vector), strict=True)),
    }


def country_table(
    release: Release,
    first_year: int = BASELINE_FIRST_YEAR,
    threshold: int = BASELINE_THRESHOLD,
    outcome: str = SHARE,
) -> tuple[pd.DataFrame, dict]:
    """Return one row per country with songs, for the window from `first_year`, and the components.

    `scored_songs` and `scored_by_exception` count the scored songs of the window. The
    column of each topic is its outcome: the percent of these songs with a score of
    `SCORE_CUTOFF` or more (`SHARE`), or their mean score (`MEAN`). The controls are logs
    of means over the window. Each measure is the mean of the country over all its years,
    and a measure that the release does not have is empty. The components use the
    countries with at least `threshold` songs.
    """
    key = (first_year, threshold, outcome)
    if key in release.tables:
        return release.tables[key]
    years = release.years[release.years["year"] >= first_year]
    sums = years.groupby("country_iso3").agg(
        scored_songs=("songs", "sum"),
        scored_by_exception=("by_exception", "sum"),
        first_year=("year", "min"),
        last_year=("year", "max"),
        **{
            name: (name, "sum") for topic in TOPIC_IDS for name in (f"hits_{topic}", f"sum_{topic}")
        },
    )
    column = "hits" if outcome == SHARE else "sum"
    scale = 100 if outcome == SHARE else 1
    topics = pd.DataFrame(
        {topic: scale * sums[f"{column}_{topic}"] / sums["scored_songs"] for topic in TOPIC_IDS}
    )
    counted = sums[["scored_songs", "scored_by_exception", "first_year", "last_year"]]
    frame = release.countries.drop(columns=list(counted.columns)).merge(
        pd.concat([counted, topics], axis=1).reset_index(), on="country_iso3", how="left"
    )
    frame[["scored_songs", "scored_by_exception"]] = frame[
        ["scored_songs", "scored_by_exception"]
    ].fillna(0)
    panel = release.panel.reindex(columns=["country_iso3", "year", *BASE_COLUMNS[:2], *MEASURES])
    in_window = panel[panel["year"].between(first_year, LAST_YEAR)]
    numbers = {name: float for name in (*BASE_COLUMNS[:2], *MEASURES)}
    window = (
        in_window.astype(numbers)
        .groupby("country_iso3")[[*BASE_COLUMNS[:2], *YEARLY_MEASURES]]
        .mean()
    )
    surveys = panel.astype(numbers).groupby("country_iso3")[list(SURVEY_MEASURES)].mean()
    frame = frame.merge(window.reset_index(), on="country_iso3", how="left").merge(
        surveys.reset_index(), on="country_iso3", how="left"
    )
    with np.errstate(divide="ignore", invalid="ignore"):
        frame["log_songs"] = np.log(frame["scored_songs"].astype(float))
        frame["log_population"] = np.log(frame["population_total"].astype(float))
        frame["log_gdp"] = np.log(frame["gdp_per_capita"].astype(float))
    above = frame[frame["scored_songs"] >= threshold]
    components = {}
    for name, columns in COMPONENT_INPUTS.items():
        frame[name], components[name] = first_component(
            above, columns, COMPONENT_DIRECTION.get(name)
        )
    release.tables[key] = frame, components
    return frame, components


def finite(frame: pd.DataFrame, column: str) -> pd.Series:
    return pd.Series(np.isfinite(frame[column].astype(float)), index=frame.index)


def missing(frame: pd.DataFrame, columns: Sequence[str]) -> list[str]:
    """Return the columns with no finite value."""
    return [column for column in columns if not finite(frame, column).any()]


def lower(text: str) -> str:
    return text[0].lower() + text[1:]


def sample(
    frame: pd.DataFrame,
    columns: Sequence[str],
    threshold: int,
    first_year: int,
    leave_out: Sequence[str] = (),
) -> tuple[pd.DataFrame, dict[str, list[str]]]:
    """Return the countries of an estimate or a figure, and the countries left out for each reason.

    A country needs `threshold` scored songs in the window, a region, the controls, and a
    value in each of `columns`. A group of `leave_out` (a key of `GROUPS`) is left out by
    design.
    """
    reasons = {
        f"under {threshold:,} scored songs from {first_year} to {LAST_YEAR}": frame["scored_songs"]
        < threshold,
        fd.NO_REGION: frame["region_name"].isna(),
        NO_GDP: ~finite(frame, "log_gdp"),
        NO_POPULATION: ~finite(frame, "log_population"),
    }
    for column in dict.fromkeys(columns):
        if column not in TOPIC_IDS:
            reasons[f"no value of {lower(LABELS[column])}"] = ~finite(frame, column)
    for group in leave_out:
        name, values = GROUPS[group]
        reasons[f"{group}, left out by design"] = frame[name].isin(values)
    return split_sample(frame, reasons)


def axis_label(key: str, outcome: str = SHARE) -> str:
    if key in TOPIC_LABELS:
        return f"{TOPIC_LABELS[key]} ({'%' if outcome == SHARE else 'mean score'})"
    return LABELS[key]


def short_label(key: str) -> str:
    return TOPIC_LABELS.get(key) or LABELS[key]


def source_of(column: str, sources: Sequence[DataSource]) -> DataSource:
    """Return the source of a column of the panel: the canonical one, or else one in use."""
    found = [
        source
        for source in sources
        if source.status != "retired" and any(fnmatch(column, name) for name in source.columns)
    ]
    if not found:
        raise KeyError(f"{column} has no source in {SOURCES_FILE.as_posix()}; add one first")
    return sorted(found, key=lambda source: source.status != "canonical")[0]


def inputs_of(columns: Sequence[str]) -> list[str]:
    """Return the panel columns behind `columns`: the items of a component, and no topic."""
    return [
        name
        for column in columns
        for name in COMPONENT_INPUTS.get(column, (column,))
        if name not in TOPIC_IDS
    ]


def sources_text(release: Release, columns: Sequence[str], base: bool = True) -> str:
    """Return the release and the source of each column, and of the controls with `base`."""
    sources = load_sources()
    wanted = [*(BASE_COLUMNS if base else ()), *inputs_of(columns)]
    found = [source_of(column, sources) for column in dict.fromkeys(wanted)]
    texts = dict.fromkeys(f"{source.source} ({source.version})" for source in found)
    return "; ".join([f"analysis release {release.name}", *texts])


def measure_years(
    release: Release, column: str, codes: Sequence[str], first_year: int
) -> tuple[int, int]:
    """Return the first and the last year with a value of `column` for `codes`, in its years."""
    rows = release.panel[release.panel["country_iso3"].isin(codes)]
    if column in YEARLY_MEASURES:
        rows = rows[rows["year"].between(first_year, LAST_YEAR)]
    years = rows.loc[finite(rows, column), "year"]
    return int(years.min()), int(years.max())


def describe(
    release: Release,
    key: str,
    kept: pd.DataFrame,
    components: dict,
    *,
    first_year: int,
    threshold: int,
    outcome: str = SHARE,
) -> str:
    """Return one sentence that says what a column of the country table is."""
    window = f"from {first_year} to {LAST_YEAR}"
    if key in TOPIC_LABELS:
        if outcome == SHARE:
            return (
                f"{axis_label(key)} is the percent of the scored songs of a country {window} "
                f"with a score of {SCORE_CUTOFF} or more on the topic."
            )
        return (
            f"{axis_label(key, MEAN)} is the mean score of the scored songs of a country {window}."
        )
    if key in COMPONENT_INPUTS:
        info = components[key]
        if key in COMPONENT_INPUT_TEXT:
            inputs = COMPONENT_INPUT_TEXT[key]
        else:
            family = COMPONENT_FAMILIES[key]
            kind = (
                f"percent of songs with a score of {SCORE_CUTOFF} or more"
                if outcome == SHARE
                else "mean score"
            )
            inputs = (
                f"the {kind} {window} on the {len(COMPONENT_INPUTS[key])} topics of family "
                f"{family} ({FAMILY_LABELS[family]})"
            )
        return (
            f"{COMPONENT_LABELS[key]} is the first principal component of {inputs}, across the "
            f"{info['countries']} countries with at least {threshold:,} scored songs and all "
            f"inputs. It holds {ps.percent(info['variance_share'])} of their variance, it is in "
            f"standard deviations, and a higher value means {COMPONENT_MEANING[key]}."
        )
    definition = f"{LABELS[key]}: {DEFINITIONS[key][0]}"
    if key in COUNTRY_ONLY_YEARS:
        return definition
    first, last = measure_years(release, key, list(kept["country_iso3"]), first_year)
    return f"{definition} The countries here have values from {first} to {last}."


# Labels of the inputs of a component that no figure draws on its own.
INPUT_LABELS = {
    "ivs_religion_important": "Importance of religion",
    "ivs_god_important": "Importance of God",
    "ivs_attend_services": "Attendance at religious services",
    "ivs_religious_person": "A religious person",
}
VARIABLE_HEADER = (
    "Variable",
    "What it is and how it is built",
    "Source",
    "How to read it",
    "Values: lowest, mean, highest",
    "Years",
    "Countries",
)
VARIABLE_WIDTHS = (0.13, 0.33, 0.11, 0.15, 0.10, 0.10, 0.08)
# Widths share the line less the space between columns, so the table is as wide as its note.
VARIABLE_COLUMNS = "".join(
    rf">{{\{align}\arraybackslash}}"
    rf"p{{{width}\dimexpr\linewidth-{2 * len(VARIABLE_WIDTHS)}\tabcolsep\relax}}"
    for align, width in zip(
        ["raggedright"] * (len(VARIABLE_WIDTHS) - 1) + ["raggedleft"], VARIABLE_WIDTHS, strict=True
    )
)


def number_text(value: float, top: float) -> str:
    """Return a value with the decimals that its scale needs: 0 from 100 up, 1 from 10 up."""
    decimals = 0 if abs(top) >= 100 else 1 if abs(top) >= 10 else 2
    return f"{value:,.{decimals}f}"


def years_text(release: Release, key: str, kept: pd.DataFrame, first_year: int) -> str:
    """Return the years of the values of a variable for the countries of a figure."""
    if key in TOPIC_LABELS or key in (LOVE, SELF):
        return f"{first_year} to {LAST_YEAR}"
    inputs = COMPONENT_INPUTS.get(key, (key,))
    if all(item in COUNTRY_ONLY_YEARS for item in inputs):
        return COUNTRY_ONLY_YEARS[inputs[0]]
    spans = [
        measure_years(release, item, list(kept["country_iso3"]), first_year)
        for item in inputs
        if item not in COUNTRY_ONLY_YEARS
    ]
    first, last = min(s[0] for s in spans), max(s[1] for s in spans)
    surveys = "survey years " if all(item in SURVEY_MEASURES for item in inputs) else ""
    return f"{surveys}{first} to {last}"


def topic_gist(topic: str) -> str:
    """Return the definition of a topic up to its list of examples."""
    return TOPIC_DEFINITIONS[topic].split(", including")[0].rstrip(".")


def short_source(source: DataSource) -> str:
    """Return the name of a source up to its first colon or comma: "World Health Organization"."""
    return re.split(r"[:,]", source.source)[0]


def variable_row(
    release: Release,
    key: str,
    kept: pd.DataFrame,
    components: dict,
    *,
    first_year: int,
    threshold: int,
    outcome: str,
) -> tuple[str, ...]:
    """Return the row of one variable: what it is, its source, how to read it, its values."""
    songs = "Song lyrics of the project"
    built = (
        f"% of the scored songs with a score of {SCORE_CUTOFF} or more"
        if outcome == SHARE
        else "mean score of the scored songs"
    )
    if key in TOPIC_LABELS:
        what = f"Topic: {topic_gist(key)}. The {built} (a model scores each song 0 to 100)."
        source, read = songs, "percent; higher: more songs on the topic"
        if outcome != SHARE:
            read = "mean score, 0 to 100; higher: more of the topic"
    elif key in COMPONENT_INPUTS:
        share = ps.percent(components[key]["variance_share"])
        if key in (LOVE, SELF):
            topics = ", ".join(TOPIC_LABELS[topic] for topic in COMPONENT_INPUTS[key])
            what = (
                f"First principal component of the {built} on {topics} ({share} of the variance)."
            )
            source = songs
        else:
            what = f"First principal component of the inputs below ({share} of the variance)."
            sources = load_sources()
            found = [short_source(source_of(item, sources)) for item in COMPONENT_INPUTS[key]]
            source = "; ".join(dict.fromkeys(found))
        read = f"standard deviations; higher: {COMPONENT_MEANING[key]}"
    else:
        what, read = DEFINITIONS[key]
        source = short_source(source_of(key, load_sources()))
    values = kept[key].astype(float).dropna()
    top = float(values.abs().max())
    shown = ", ".join(number_text(v, top) for v in (values.min(), values.mean(), values.max()))
    label = axis_label(key, outcome) if key in LABELS or key in TOPIC_LABELS else INPUT_LABELS[key]
    return (
        label,
        what,
        source,
        read,
        shown,
        years_text(release, key, kept, first_year),
        ps.thousands(len(values)),
    )


def variables_table(
    release: Release,
    folder: Path,
    name: str,
    pairs: Sequence[tuple[str, str]],
    *,
    first_year: int = BASELINE_FIRST_YEAR,
    threshold: int = BASELINE_THRESHOLD,
    outcome: str = SHARE,
) -> dict:
    """Write the table of the variables of the scatter `name`, for the slide before it.

    One row per variable of the figure, and one per input of a component of measures:
    what it is and how the project builds it, its source, how to read it, and its lowest,
    mean and highest value, years and countries in the sample of the figure.
    """
    table = f"{name}_variables"
    frame, components = country_table(release, first_year, threshold, outcome)
    columns = list(dict.fromkeys(column for pair in pairs for column in pair))
    absent = missing(frame, columns)
    if absent:
        return skipped(table, f"no value of {', '.join(absent)} in the release")
    kept, left_out = sample(frame, columns, threshold, first_year)
    if len(kept) < MIN_COUNTRIES:
        return skipped(table, f"fewer than {MIN_COUNTRIES} countries")
    options = {"first_year": first_year, "threshold": threshold, "outcome": outcome}
    rows = []
    for column in columns:
        rows.append(variable_row(release, column, kept, components, **options))
        if column in COMPONENT_INPUTS and column not in (LOVE, SELF):
            for item in COMPONENT_INPUTS[column]:
                label, *rest = variable_row(release, item, kept, components, **options)
                rows.append((f"\u2013\u00a0{label}", *rest))
    figure_sample = fd.sample_of(kept, left_out)
    note = ps.figure_note(
        data="Each row is one variable of the figure that follows; a row that starts with a dash "
        "is an input of the component above it. The values, years and countries are those of the "
        "countries of the figure.",
        source=sources_text(release, columns),
        **figure_sample,
    )
    save_table(folder, table, VARIABLE_HEADER, rows, note, columns=VARIABLE_COLUMNS)
    return cp.report(table, release.countries, figure_sample, file=f"tables/{table}.tex")


def standardized(values: pd.Series) -> pd.Series:
    return (values - values.mean()) / values.std()


def fit_row(fit: rg.Fit, name: str = "x") -> dict:
    return fit.row(name) | {"n": fit.n, "clusters": fit.clusters, "r_squared": fit.r_squared}


def estimate_for(
    release: Release,
    outcome_key: str,
    measure: str,
    specification: str,
    *,
    first_year: int = BASELINE_FIRST_YEAR,
    threshold: int = BASELINE_THRESHOLD,
    outcome: str = SHARE,
    require: Sequence[str] = (),
    extra: Sequence[str] = (),
    leave_out: Sequence[str] = (),
) -> dict | None:
    """Return the standardized coefficient of `measure` on `outcome_key`, with robust errors.

    The countries need every column of the model and of `require`. `extra` adds controls.
    Return None when a column has no value or fewer than `MIN_COUNTRIES` countries stay.
    """
    frame, _ = country_table(release, first_year, threshold, outcome)
    columns = [outcome_key, measure, *require, *extra]
    if missing(frame, columns):
        return None
    kept, _ = sample(frame, columns, threshold, first_year, leave_out)
    if len(kept) < MIN_COUNTRIES:
        return None
    controls, effects = SPECIFICATIONS[specification]
    data = kept.assign(y=standardized(kept[outcome_key]), x=standardized(kept[measure]))
    fit = rg.least_squares(data, "y", ["x", *controls, *extra], fixed_effects=effects)
    return fit_row(fit) | {"countries": len(kept), "songs": int(kept["scored_songs"].sum())}


def skipped(name: str, reason: str) -> dict:
    return {"figure": name, "skipped": reason}


def save(
    fig: Figure,
    release: Release,
    folder: Path,
    name: str,
    kept: pd.DataFrame,
    left_out: dict,
    *,
    data: str,
    columns: Sequence[str],
    values: dict,
    more: Sequence[str] = (),
    songs: str = "scored_songs",
    by_exception: str = "scored_by_exception",
    base: bool = True,
) -> dict:
    """Write one figure with its note and data; return its report."""
    figure_sample = fd.sample_of(kept, left_out, songs=songs, by_exception=by_exception)
    ps.save_figure(
        fig,
        folder / "figures",
        name,
        data=data,
        source=sources_text(release, columns, base),
        sample=figure_sample,
        values=values,
        more=more,
    )
    return cp.report(name, release.countries, figure_sample, file=f"figures/{name}")


def draw_scatters(
    panels: Sequence[tuple[pd.DataFrame, str, str]], outcome: str = SHARE, marks: bool = False
) -> tuple[Figure, list[dict]]:
    """Draw one scatter per panel: the countries of the frame, `y` against `x`, with a fit.

    With `marks` each x label ends with the number of its panel, (1), (2) and so on.
    """
    columns = 2 if len(panels) == 4 else min(len(panels), 3)  # four panels: a 2 x 2 grid
    rows = math.ceil(len(panels) / columns)
    size = ps.SIZE_STANDARD if len(panels) == 1 else ps.SIZE_WIDE if rows == 1 else ps.SIZE_TALL
    if len(panels) == 4:
        size = ps.SIZE_LARGE  # a 2 x 2 grid as wide as a slide allows
    fig = Figure(figsize=size, layout="constrained")
    axes = fig.subplots(rows, columns, squeeze=False).ravel()
    values = []
    for number, (ax, (kept, y, x)) in enumerate(zip(axes, panels, strict=False), start=1):
        points = kept[["country_iso3", "region_name", x, y]]
        for region, color in ps.REGION_COLORS.items():
            part = points[points["region_name"] == region]
            ax.scatter(part[x], part[y], color=color, marker=ps.REGION_MARKER, label=region)
        for code, x_value, y_value in zip(
            points["country_iso3"], points[x], points[y], strict=True
        ):
            ax.annotate(
                code,
                (x_value, y_value),
                xytext=(3, 2),
                textcoords="offset points",
                color=ps.POINT_LABEL_COLOR,
                fontsize=ps.POINT_LABEL_FONT_SIZE,
            )
        slope, intercept = np.polyfit(points[x].astype(float), points[y].astype(float), 1)
        correlation = float(np.corrcoef(points[x].astype(float), points[y].astype(float))[0, 1])
        ends = np.array([points[x].min(), points[x].max()], dtype=float)
        ax.plot(ends, intercept + slope * ends, color=ps.PAPER_TEXT_COLOR)
        text = f"N = {len(points)}; r = {correlation:.2f}"
        ax.text(0.02, 0.97, text, transform=ax.transAxes, va="top")
        ax.set_xlabel(f"{axis_label(x, outcome)} ({number})" if marks else axis_label(x, outcome))
        ax.set_ylabel(textwrap.fill(axis_label(y, outcome), WRAP))
        values.append(
            {
                "panel": number,
                "x": axis_label(x, outcome),
                "y": axis_label(y, outcome),
                "n": len(points),
                "correlation": correlation,
                "slope": float(slope),
                "intercept": float(intercept),
                "points": points.rename(columns={x: "x", y: "y"}),
            }
        )
    # The legend centers on the whole last row, so the empty places of that row go after it.
    cp.legend_below_figure(axes[(rows - 1) * columns :])
    for ax in axes[len(panels) :]:
        fig.delaxes(ax)
    return fig, values


SCATTER_TEXT = (
    "Each point is one country, in the color of its World Bank region, with its ISO3 code. "
    "The line is the least-squares fit, and each panel gives the number of countries (N) and "
    "the correlation (r)."
)


def scatter_figure(
    release: Release,
    folder: Path,
    name: str,
    pairs: Sequence[tuple[str, str]],
    *,
    first_year: int = BASELINE_FIRST_YEAR,
    threshold: int = BASELINE_THRESHOLD,
    outcome: str = SHARE,
) -> dict:
    """Draw the scatter of each pair (outcome, measure) on the countries that have all columns."""
    frame, components = country_table(release, first_year, threshold, outcome)
    columns = list(dict.fromkeys(column for pair in pairs for column in pair))
    absent = missing(frame, columns)
    if absent:
        return skipped(name, f"no value of {', '.join(absent)} in the release")
    kept, left_out = sample(frame, columns, threshold, first_year)
    if len(kept) < MIN_COUNTRIES:
        return skipped(name, f"fewer than {MIN_COUNTRIES} countries")
    fig, values = draw_scatters([(kept, y, x) for y, x in pairs], outcome)
    text = " ".join(
        describe(
            release,
            column,
            kept,
            components,
            first_year=first_year,
            threshold=threshold,
            outcome=outcome,
        )
        for column in columns
    )
    return save(
        fig,
        release,
        folder,
        name,
        kept,
        left_out,
        data=f"{SCATTER_TEXT} {text} All panels use the same {len(kept):,} countries.",
        columns=columns,
        values={"panels": values, "components": components},
    )


def religiosity_samples(release: Release, folder: Path, topic: str = "T13") -> dict:
    """Draw the religiosity scatter in each window and threshold of `RELIGIOSITY_SAMPLES`."""
    name = "validation_religiosity_samples"
    panels, samples, texts = [], [], []
    for number, (first_year, threshold) in enumerate(RELIGIOSITY_SAMPLES, start=1):
        frame, components = country_table(release, first_year, threshold)
        if missing(frame, [RELIGIOSITY]):
            return skipped(name, "no value of religiosity in the release")
        kept, left_out = sample(frame, [topic, RELIGIOSITY], threshold, first_year)
        if len(kept) < MIN_COUNTRIES:
            return skipped(name, f"fewer than {MIN_COUNTRIES} countries in panel ({number})")
        samples.append((kept, left_out, components))
        panels.append((kept, topic, RELIGIOSITY))
        texts.append(
            f"Panel ({number}) uses the {len(kept)} countries with at least {threshold:,} scored "
            f"songs from {first_year} to {LAST_YEAR}, with "
            f"{ps.thousands(kept['scored_songs'].sum())} songs, and religiosity across the "
            f"{components[RELIGIOSITY]['countries']} countries of that threshold with all items."
        )
    kept, left_out, components = samples[0]
    fig, values = draw_scatters(panels, marks=True)
    first_year, threshold = RELIGIOSITY_SAMPLES[0]
    religiosity = describe(
        release, RELIGIOSITY, kept, components, first_year=first_year, threshold=threshold
    )
    return save(
        fig,
        release,
        folder,
        name,
        kept,
        left_out,
        data=f"{SCATTER_TEXT} The outcome is the percent of the scored songs of a country in the "
        f"window of the panel with a score of {SCORE_CUTOFF} or more on "
        f"{TOPIC_LABELS[topic]}. In panel (1), {lower(religiosity)} " + " ".join(texts),
        columns=[topic, RELIGIOSITY],
        values={"panels": values},
        more=["The sample below is the sample of panel (1)."],
    )


def estimates_figure(
    release: Release,
    folder: Path,
    name: str,
    cells: Sequence[tuple[str, str, str, str, str, dict]],
    labels: dict[str, str],
    *,
    rows_text: str,
    columns: Sequence[str] = (),
    describe_columns: bool = True,
    first_year: int = BASELINE_FIRST_YEAR,
    threshold: int = BASELINE_THRESHOLD,
    more: Sequence[str] = (),
) -> dict:
    """Draw a coefficient plot of `cells`: (row, series, outcome, measure, specification, options).

    `options` go to `estimate_for`. The note states the sample of `columns`: the
    countries of the estimates when every cell has the same columns, else the countries
    that every estimate starts from.
    """
    rows = []
    for row, series, outcome_key, measure, specification, options in cells:
        found = estimate_for(release, outcome_key, measure, specification, **options)
        if found is not None:
            rows.append(
                {
                    "topic": row,
                    "series": series,
                    "outcome": outcome_key,
                    "measure": measure,
                    "specification": specification,
                    **found,
                }
            )
    if not rows:
        return skipped(name, f"no estimate has a value and {MIN_COUNTRIES} countries")
    table = pd.DataFrame(rows)
    return draw_estimates(
        release,
        folder,
        name,
        table,
        labels,
        rows_text=rows_text,
        columns=columns,
        describe_columns=describe_columns,
        first_year=first_year,
        threshold=threshold,
        more=more,
    )


def draw_estimates(
    release: Release,
    folder: Path,
    name: str,
    table: pd.DataFrame,
    labels: dict[str, str],
    *,
    rows_text: str,
    columns: Sequence[str],
    describe_columns: bool,
    first_year: int,
    threshold: int,
    more: Sequence[str],
) -> dict:
    frame, components = country_table(release, first_year, threshold)
    present = [column for column in columns if column not in missing(frame, [column])]
    kept, left_out = sample(frame, present, threshold, first_year)
    order = tuple(key for key in labels if key in set(table["topic"]))
    text = (
        " ".join(
            describe(release, c, kept, components, first_year=first_year, threshold=threshold)
            for c in present
        )
        if describe_columns
        else "Each outcome and measure is the one of the main figures."
    )
    measures = list(dict.fromkeys([*table["outcome"], *table["measure"]]))
    return save(
        cp.draw(table, order, X_LABEL, labels=labels),
        release,
        folder,
        name,
        kept,
        left_out,
        data=f"{rows_text} {STANDARDIZED} {text} {SPECIFICATION_TEXT} {cp.INTERVALS}",
        columns=measures,
        values={"x": X_LABEL, "components": components, "estimates": table},
        more=[
            *more,
            cp.ROBUST,
            "The sample below is the countries that the estimates start from; the data file "
            "gives the countries and the songs of each estimate.",
        ],
    )


def specifications_figure(
    release: Release,
    folder: Path,
    name: str,
    outcome_key: str,
    measure: str,
    *,
    first_year: int = BASELINE_FIRST_YEAR,
    threshold: int = BASELINE_THRESHOLD,
    with_religiosity: bool = False,
) -> dict:
    """Draw the coefficient of one exercise in specifications (1) to (5), on one sample.

    With `with_religiosity` each specification also appears with religiosity as a control,
    and both series use the countries with religiosity.
    """
    options = {"first_year": first_year, "threshold": threshold}
    series = {axis_label(outcome_key): {}}
    if with_religiosity:
        series = {
            "Without religiosity": {"require": (RELIGIOSITY,)},
            "With religiosity": {"extra": (RELIGIOSITY,)},
        }
    cells = [
        (spec, label, outcome_key, measure, spec, options | more)
        for spec in SPECIFICATIONS
        for label, more in series.items()
    ]
    columns = [outcome_key, measure, *([RELIGIOSITY] if with_religiosity else [])]
    return estimates_figure(
        release,
        folder,
        name,
        cells,
        SPECIFICATION_LABELS,
        rows_text=f"Each row is one specification of the model of the outcome "
        f"{lower(axis_label(outcome_key))} on the measure {lower(LABELS[measure])}."
        + (" The second series adds religiosity as a control." if with_religiosity else ""),
        columns=columns,
        first_year=first_year,
        threshold=threshold,
    )


def love_topics_divorce(release: Release, folder: Path) -> dict:
    """Draw the love component and each love topic on the divorce rate, in each specification."""
    keys = (LOVE, *FAMILY_TOPIC_IDS["A"])
    cells = [
        (key, SPECIFICATION_LABELS[spec], key, DIVORCE, spec, {})
        for key in keys
        for spec in SPECIFICATIONS
    ]
    return estimates_figure(
        release,
        folder,
        "validation_love_topics_divorce",
        cells,
        {key: short_label(key) for key in keys},
        rows_text="Each row is the love component or one topic of family A "
        f"({FAMILY_LABELS['A']}); each series is one specification of its model on the divorce "
        "rate.",
        columns=[LOVE, DIVORCE],
        describe_columns=True,
    )


def exercise_key(exercise: Exercise) -> str:
    return f"{exercise[0]}|{exercise[1]}"


def exercise_labels(exercises: Sequence[Exercise]) -> dict[str, str]:
    return {
        exercise_key(exercise): f"{LABELS[exercise[1]]}: {short_label(exercise[0])}"
        for exercise in exercises
    }


def hofstede_specifications(release: Release, folder: Path) -> dict:
    """Draw each Hofstede dimension on its topics, with region fixed effects and all controls."""
    cells = [
        (exercise_key(e), SPECIFICATION_LABELS[spec], e[0], e[1], spec, {})
        for e in HOFSTEDE_EXERCISES
        for spec in ("(2)", "(5)")
    ]
    signs = "; ".join(
        f"{LABELS[measure]} and {short_label(key)}: {'positive' if sign > 0 else 'negative'}"
        for key, measure, sign in HOFSTEDE_EXERCISES
    )
    return estimates_figure(
        release,
        folder,
        "validation_hofstede_specifications",
        cells,
        exercise_labels(HOFSTEDE_EXERCISES),
        rows_text="Each row is one Hofstede dimension and one topic or component of the songs. "
        f"The expected signs are: {signs}.",
        columns=[],
        describe_columns=False,
    )


ROBUSTNESS_TEXT = (
    "Each row is one exercise of the main figures: a measure of the country and a topic or "
    "component of its songs."
)
MAIN_TEXT = f"Each estimate uses specification {SPECIFICATION_LABELS[MAIN_SPECIFICATION]}."


def robustness_figure(
    release: Release,
    folder: Path,
    name: str,
    variants: dict[str, dict],
    text: str,
) -> dict:
    """Draw the main estimate of each main exercise in each variant: a series of options."""
    cells = [
        (exercise_key(e), series, e[0], e[1], MAIN_SPECIFICATION, options)
        for e in MAIN_EXERCISES
        for series, options in variants.items()
    ]
    return estimates_figure(
        release,
        folder,
        name,
        cells,
        exercise_labels(MAIN_EXERCISES),
        rows_text=f"{ROBUSTNESS_TEXT} {MAIN_TEXT} {text}",
        describe_columns=False,
    )


def windows_figure(release: Release, folder: Path) -> dict:
    variants = {f"{first} to {LAST_YEAR}": {"first_year": first} for first in FIRST_YEARS}
    return robustness_figure(
        release,
        folder,
        "validation_windows",
        variants,
        "Each series counts the songs of one window, and the countries need "
        f"{BASELINE_THRESHOLD:,} scored songs in it.",
    )


def thresholds_figure(release: Release, folder: Path) -> dict:
    variants = {f"{t:,} songs or more": {"threshold": t} for t in THRESHOLDS}
    return robustness_figure(
        release,
        folder,
        "validation_thresholds",
        variants,
        "Each series asks a country for a different number of scored songs from "
        f"{BASELINE_FIRST_YEAR} to {LAST_YEAR}.",
    )


def mean_score_figure(release: Release, folder: Path) -> dict:
    variants = {"Share of songs (%)": {"outcome": SHARE}, "Mean score": {"outcome": MEAN}}
    return robustness_figure(
        release,
        folder,
        "validation_mean_score",
        variants,
        f"The first series uses the percent of songs with a score of {SCORE_CUTOFF} or more on "
        "the topic, the second the mean score of the songs. A component uses the same outcome "
        "for its topics.",
    )


def groups_figure(release: Release, folder: Path) -> dict:
    """Draw the main estimates with all countries and without each group of `GROUPS`.

    The regions give two series: the lowest and the highest estimate when one region is
    left out. The data file holds the estimate without each region.
    """
    name = "validation_groups"
    rows = []
    for exercise in MAIN_EXERCISES:
        for group in (None, *GROUPS):
            found = estimate_for(
                release,
                exercise[0],
                exercise[1],
                MAIN_SPECIFICATION,
                leave_out=(group,) if group else (),
            )
            if found is not None:
                series = f"Without {group}" if group else ALL_COUNTRIES
                rows.append({"topic": exercise_key(exercise), "series": series, **found})
    if not rows:
        return skipped(name, f"no estimate has a value and {MIN_COUNTRIES} countries")
    every = pd.DataFrame(rows)
    regional = every["series"].isin([f"Without {region}" for region in ps.REGION_COLORS])
    by_row = every[regional].groupby("topic")["estimate"]
    lowest = every[regional].loc[by_row.idxmin()].assign(series=LOWEST)
    highest = every[regional].loc[by_row.idxmax()].assign(series=HIGHEST)
    table = pd.concat([every[~regional], lowest, highest], ignore_index=True)
    table = table.assign(outcome=table["topic"].str.split("|").str[0])
    table = table.assign(measure=table["topic"].str.split("|").str[1])
    english = ", ".join(ENGLISH_SPEAKING)
    report = draw_estimates(
        release,
        folder,
        name,
        table,
        exercise_labels(MAIN_EXERCISES),
        rows_text=f"{ROBUSTNESS_TEXT} {MAIN_TEXT} The series use all countries, or leave out "
        f"the United States, the English-speaking countries ({english}), or the high-income "
        "countries of the World Bank. The last two series are the lowest and the highest "
        "estimate when one World Bank region is left out; the data file names the region of "
        "each.",
        columns=[],
        describe_columns=False,
        first_year=BASELINE_FIRST_YEAR,
        threshold=BASELINE_THRESHOLD,
        more=[],
    )
    return report


def love_divorce_panel(
    release: Release,
    folder: Path,
    *,
    first_year: int = BASELINE_FIRST_YEAR,
    threshold: int = BASELINE_THRESHOLD,
) -> dict:
    """Draw the love component and each love topic on the divorce rate in a panel of country-years.

    The first series has country and year fixed effects and errors clustered by country.
    The second is the long difference: the change of the outcome from the first
    `LONG_DIFFERENCE_YEARS` years of the window to the last ones, on the change of the
    divorce rate, with robust errors.
    """
    name = "validation_love_divorce_panel"
    if missing(release.panel.reindex(columns=[DIVORCE]), [DIVORCE]):
        return skipped(name, f"no value of {DIVORCE} in the release")
    frame, _ = country_table(release, first_year, threshold)
    totals = frame.set_index("country_iso3")["scored_songs"]
    years = release.years[release.years["year"] >= first_year].merge(
        release.panel[["country_iso3", "year", DIVORCE]], on=["country_iso3", "year"], how="left"
    )
    topics = FAMILY_TOPIC_IDS["A"]
    for topic in topics:
        years[topic] = 100 * years[f"hits_{topic}"] / years["songs"]
    kept, left_out = split_sample(
        years,
        {
            f"under {threshold:,} scored songs from {first_year} to {LAST_YEAR}": years[
                "country_iso3"
            ].map(totals)
            < threshold,
            f"no year with {PANEL_MIN_SONGS} or more scored songs": years["songs"]
            < PANEL_MIN_SONGS,
            "no divorce rate in these years": ~finite(years, DIVORCE),
        },
    )
    if kept["country_iso3"].nunique() < MIN_COUNTRIES:
        return skipped(name, f"fewer than {MIN_COUNTRIES} countries")
    kept = kept.copy()
    kept[LOVE], component = first_component(kept, topics)
    early = kept["year"] < first_year + LONG_DIFFERENCE_YEARS
    late = kept["year"] > LAST_YEAR - LONG_DIFFERENCE_YEARS
    rows = []
    for key in (LOVE, *topics):
        data = kept.assign(y=standardized(kept[key]), x=standardized(kept[DIVORCE]))
        fit = rg.least_squares(
            data, "y", ["x"], fixed_effects=("country_iso3", "year"), cluster="country_iso3"
        )
        rows.append({"topic": key, "series": "Country and year fixed effects", **fit_row(fit)})
        means = [data[part].groupby("country_iso3")[["y", "x"]].mean() for part in (early, late)]
        change = (means[1] - means[0]).dropna()
        if len(change) >= MIN_COUNTRIES:
            fit = rg.least_squares(change, "y", ["x"])
            rows.append({"topic": key, "series": "Long differences", **fit_row(fit)})
    table = pd.DataFrame(rows)
    labels = {key: short_label(key) for key in (LOVE, *topics)}
    first, last = int(kept["year"].min()), int(kept["year"].max())
    source = (
        f"The love component is the first principal component of the {len(topics)} topic "
        "outcomes across the country-years, in standard deviations; it holds "
        f"{ps.percent(component['variance_share'])} of their variance, and a higher value "
        "means more songs on romantic love."
        if component
        else ""
    )
    return save(
        cp.draw(table, tuple(labels), X_LABEL, labels=labels),
        release,
        folder,
        name,
        kept,
        left_out,
        data="Each row is the love component or one topic of family A "
        f"({FAMILY_LABELS['A']}). The outcome of a topic is the percent of the scored songs of "
        f"a country-year with a score of {SCORE_CUTOFF} or more on it. {source} Each mark is "
        "the coefficient of the divorce rate on the outcome, both in standard deviations "
        "across the country-years. The first series has country and year fixed effects, with "
        f"one row for each country-year from {first} to {last} with at least {PANEL_MIN_SONGS} "
        "scored songs and a divorce rate, and standard errors with one cluster for each "
        "country. The second series is the long difference: the change of the mean outcome "
        f"from the first {LONG_DIFFERENCE_YEARS} years of the window to the last "
        f"{LONG_DIFFERENCE_YEARS}, on the change of the mean divorce rate, with one row for "
        f"each country with both periods and robust standard errors. {cp.INTERVALS}",
        columns=[DIVORCE],
        values={"x": X_LABEL, "component": component, "estimates": table},
        more=[f"The panel has {ps.thousands(len(kept))} country-years."],
        songs="songs",
        by_exception="by_exception",
        base=False,
    )


def macro_series(release: Release, codes: Sequence[str], years: tuple[int, int]) -> pd.DataFrame:
    """Return the mean over `codes` of the growth of GDP per capita and of unemployment, by year."""
    panel = release.panel.reindex(columns=["country_iso3", "year", "gdp_per_capita", *MACRO])
    panel = panel[panel["country_iso3"].isin(codes)].sort_values(["country_iso3", "year"])
    growth = panel.groupby("country_iso3")["gdp_per_capita"].pct_change(fill_method=None)
    panel = panel.assign(gdp_growth=100 * growth)
    panel = panel[panel["year"].between(*years)]
    return panel.groupby("year")[list(MACRO)].mean().astype(float)


def series_figure(
    release: Release,
    folder: Path,
    name: str,
    groups: Mapping[str, tuple[str, ...]],
    topics: Sequence[str],
    event: tuple[int, str],
    *,
    years: tuple[int, int] = SERIES_YEARS,
    macro: bool = False,
) -> dict:
    """Draw the yearly share of each topic in the songs of each group of countries.

    Each group is one column of panels: the shares on top, the macro series in the middle
    when `macro` is true, and the scored songs of each year at the bottom.
    """
    codes = [code for group in groups.values() for code in group]
    rows = release.years[
        release.years["country_iso3"].isin(codes) & release.years["year"].between(*years)
    ]
    left_out = {
        f"no scored song from {years[0]} to {years[1]}": sorted(
            set(codes) - set(rows["country_iso3"])
        )
    }
    if rows.empty:
        return skipped(name, f"no scored song of {', '.join(codes)} from {years[0]} to {years[1]}")
    if macro and missing(
        release.panel.reindex(columns=["unemployment_rate"]), ["unemployment_rate"]
    ):
        return skipped(name, "no value of unemployment_rate in the release")
    heights = [3, 2, 1.2] if macro else [3, 1.2]
    size = ps.SIZE_TALL if macro else ps.SIZE_STANDARD if len(groups) == 1 else ps.SIZE_WIDE
    fig = Figure(figsize=size, layout="constrained")
    axes = fig.subplots(
        len(heights), len(groups), squeeze=False, sharex=True, height_ratios=heights
    )
    names = release.countries.set_index("country_iso3")["country_name"]
    values = {}
    for column, (group, members) in enumerate(groups.items()):
        pooled = rows[rows["country_iso3"].isin(members)].groupby("year").sum(numeric_only=True)
        pooled = pooled.reindex(range(years[0], years[1] + 1), fill_value=0)
        enough = pooled["songs"] >= SERIES_MIN_SONGS
        shares = {t: (100 * pooled[f"hits_{t}"] / pooled["songs"]).where(enough) for t in topics}
        top = axes[0, column]
        for topic, share in shares.items():
            top.plot(share.index, share, color=ps.TOPIC_COLORS[topic], label=TOPIC_LABELS[topic])
        top.axvline(event[0], color=ps.PAPER_TEXT_COLOR, linestyle="--", linewidth=0.8)
        record = {"years": list(pooled.index), "songs": pooled["songs"], "shares": shares}
        if macro:
            series = macro_series(release, members, years)
            middle = axes[1, column]
            for (key, label), color in zip(MACRO.items(), ps.CATEGORICAL[::2], strict=False):
                middle.plot(series.index, series[key], color=color, label=label)
            middle.axvline(event[0], color=ps.PAPER_TEXT_COLOR, linestyle="--", linewidth=0.8)
            record["macro"] = series.reset_index()
        bottom = axes[-1, column]
        bottom.bar(pooled.index, pooled["songs"], color=ps.CATEGORICAL[0])
        bottom.yaxis.set_major_formatter(FuncFormatter(lambda value, _: ps.thousands(value)))
        bottom.xaxis.set_major_locator(MultipleLocator(5))
        title = names.get(group, group) if group else ""
        bottom.set_xlabel(f"Year ({title})" if len(groups) > 1 else "Year")
        values[group or "pooled"] = record
    axes[0, 0].set_ylabel("Songs (%)")
    if macro:
        axes[1, 0].set_ylabel("%")
    axes[-1, 0].set_ylabel("Scored songs")
    for topic in topics:
        axes[-1, 0].plot([], [], color=ps.TOPIC_COLORS[topic], label=TOPIC_LABELS[topic])
    if macro:
        for (_, label), color in zip(MACRO.items(), ps.CATEGORICAL[::2], strict=False):
            axes[-1, 0].plot([], [], color=color, label=label)
    cp.legend_below_figure(axes[-1], columns=3)
    kept = rows.assign(year=rows["year"].astype(int))
    country_names = ", ".join(str(names.get(code, code)) for code in codes)
    pooled_text = (
        f"pooled over the songs of {country_names}" if len(groups) == 1 else "of each country"
    )
    macro_text = (
        " The middle panel gives the growth of GDP per capita (the percent change from the "
        "year before) and the unemployment rate, as means over the countries."
        if macro
        else ""
    )
    return save(
        fig,
        release,
        folder,
        name,
        kept,
        left_out,
        data=f"Each line is the percent of the scored songs of a year {pooled_text} with a "
        f"score of {SCORE_CUTOFF} or more on the topic. A year with fewer than "
        f"{SERIES_MIN_SONGS} scored songs has no value. The dashed line marks {event[1]} "
        f"({event[0]}).{macro_text} The bars at the bottom are the scored songs of each year.",
        columns=["gdp_per_capita", "unemployment_rate"] if macro else [],
        values=values,
        songs="songs",
        by_exception="by_exception",
        base=False,
    )


def save_table(
    folder: Path,
    name: str,
    header: Sequence[str],
    rows: Sequence[Sequence[str]],
    note: str,
    columns: str = "",
) -> Path:
    """Write a table as LaTeX text: the tabular, then the note.

    `columns` is the column format of the tabular; the default is one left column, then
    right columns. The tabular spreads its columns over the width of the line, so the note
    under it is as wide as the table.
    """
    escape = ps.LATEX_ESCAPES

    def line(cells: Sequence[str]) -> str:
        return " & ".join(cell.translate(escape) for cell in cells) + r" \\"

    lines = [
        r"\begin{tabular*}{\linewidth}{@{\extracolsep{\fill}}"
        + (columns or "l" + "r" * (len(header) - 1))
        + "}",
        r"\hline",
        line(header),
        r"\hline",
        *(line(row) for row in rows),
        r"\hline",
        r"\end{tabular*}",
        "",
        r"\smallskip",
        r"{\footnotesize " + note.translate(escape) + r"\par}",
    ]
    path = folder / "tables" / f"{name}.tex"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return path


def sample_rows(release: Release) -> list[tuple[str, int | None, int | None]]:
    """Return the rows of the table of sample counts: a label, the countries and the songs."""
    countries = release.countries
    rows: list[tuple[str, int | None, int | None]] = [
        ("Songs collected", release.counts.get("countries"), release.counts.get("songs")),
        ("Eligible songs", len(countries), int(countries["songs"].sum())),
        (
            "Scored songs",
            int((countries["scored_songs"] > 0).sum()),
            int(countries["scored_songs"].sum()),
        ),
    ]
    for first_year in FIRST_YEARS:
        frame, _ = country_table(release, first_year)
        window = f"Scored songs, {first_year} to {LAST_YEAR}"
        has = frame[frame["scored_songs"] > 0]
        rows.append((window, len(has), int(has["scored_songs"].sum())))
        for threshold in THRESHOLDS:
            passing = frame[frame["scored_songs"] >= threshold]
            label = f"{window}, countries with {threshold:,} or more"
            rows.append((label, len(passing), int(passing["scored_songs"].sum())))
    return rows


def count_text(value: int | None) -> str:
    return "" if value is None else ps.thousands(value)


def baseline(release: Release) -> tuple[pd.DataFrame, dict]:
    frame, _ = country_table(release)
    return sample(frame, [], BASELINE_THRESHOLD, BASELINE_FIRST_YEAR)


def sample_counts_table(release: Release, folder: Path) -> dict:
    """Write the table of the songs and countries at each step and in each window."""
    name = "validation_sample_counts"
    rows = sample_rows(release)
    kept, left_out = baseline(release)
    figure_sample = fd.sample_of(kept, left_out)
    note = ps.figure_note(
        data="Each row counts the countries and the songs at one step. Collected songs are the "
        "songs of every country before the eligibility rule; eligible songs are those that the "
        "rule keeps; scored songs are the eligible songs with topic scores. A window counts the "
        "scored songs with a year in it, and the last rows keep the countries with at least "
        "that number of scored songs in the window.",
        source=f"analysis release {release.name}",
        **figure_sample,
        more=[
            f"The sample is the baseline: {BASELINE_FIRST_YEAR} to {LAST_YEAR}, countries with "
            f"{BASELINE_THRESHOLD:,} or more scored songs, a region and the controls."
        ],
    )
    header = ("", "Countries", "Songs")
    save_table(
        folder,
        name,
        header,
        [(label, count_text(c), count_text(s)) for label, c, s in rows],
        note,
    )
    return cp.report(name, release.countries, figure_sample, file=f"tables/{name}.tex")


def sample_funnel(
    release: Release,
    folder: Path,
    *,
    first_year: int = BASELINE_FIRST_YEAR,
    threshold: int = BASELINE_THRESHOLD,
) -> dict:
    """Draw the songs at each step: collected, eligible, scored, in the window and in the sample."""
    frame, _ = country_table(release, first_year, threshold)
    kept, left_out = sample(frame, [], threshold, first_year)
    countries = release.countries
    steps = {
        "Collected": release.counts.get("songs"),
        "Eligible": int(countries["songs"].sum()),
        "Scored": int(countries["scored_songs"].sum()),
        f"Scored, {first_year} to {LAST_YEAR}": int(frame["scored_songs"].sum()),
        "Baseline sample": int(kept["scored_songs"].sum()),
    }
    steps = {label: value for label, value in steps.items() if value is not None}
    fig = Figure(figsize=ps.SIZE_STANDARD, layout="constrained")
    ax = fig.subplots()
    ax.barh(list(steps), list(steps.values()), color=ps.CATEGORICAL[0])
    for position, value in enumerate(steps.values()):
        ax.annotate(
            ps.thousands(value), (value, position), xytext=(3, 0), textcoords="offset points"
        )
    ax.invert_yaxis()
    ax.xaxis.set_major_formatter(FuncFormatter(lambda value, _: ps.thousands(value)))
    ax.set_xlabel("Songs")
    return save(
        fig,
        release,
        folder,
        "validation_sample_funnel",
        kept,
        left_out,
        data="Each bar is the number of songs at one step. Collected songs are the songs of "
        "every country before the eligibility rule; eligible songs are those that the rule "
        "keeps; scored songs are the eligible songs with topic scores. The next bar keeps the "
        f"scored songs with a year from {first_year} to {LAST_YEAR}, and the last bar the songs "
        f"of the countries with at least {threshold:,} of them, a region and the controls.",
        columns=[],
        values={"steps": steps},
    )


def summary_table(release: Release, folder: Path) -> dict:
    """Write one row per exercise: measure, outcome, expected sign, estimate and sample."""
    name = "validation_summary"
    rows, used = [], []
    window = f"{BASELINE_FIRST_YEAR} to {LAST_YEAR}, {BASELINE_THRESHOLD:,} songs"
    for outcome_key, measure, sign in SUMMARY_EXERCISES:
        found = estimate_for(release, outcome_key, measure, MAIN_SPECIFICATION)
        if found is None:
            continue
        used.append(measure)
        rows.append(
            (
                LABELS[measure],
                short_label(outcome_key),
                "positive" if sign > 0 else "negative",
                f"{found['estimate']:.2f}",
                f"[{found['ci90_low']:.2f}, {found['ci90_high']:.2f}]",
                ps.thousands(found["countries"]),
                ps.thousands(found["songs"]),
                window,
            )
        )
    if not rows:
        return skipped(name, f"no estimate has a value and {MIN_COUNTRIES} countries")
    kept, left_out = baseline(release)
    figure_sample = fd.sample_of(kept, left_out)
    note = ps.figure_note(
        data=f"{ROBUSTNESS_TEXT} {MAIN_TEXT} {STANDARDIZED} The interval is the 90% interval "
        "of robust standard errors. The expected sign is the sign that the measure should "
        "have if the topic measures what its name says. Each estimate uses the countries of "
        "the baseline sample with a value of its measure.",
        source=sources_text(release, used),
        **figure_sample,
    )
    header = (
        "Measure",
        "Topic or component",
        "Expected sign",
        "Estimate",
        "90% interval",
        "Countries",
        "Songs",
        "Sample",
    )
    save_table(folder, name, header, rows, note)
    return cp.report(name, release.countries, figure_sample, file=f"tables/{name}.tex")


def hofstede_figure(dimension: str) -> str:
    """Return the name of the scatter of one Hofstede dimension: validation_hofstede_idv."""
    return f"validation_{dimension}"


def component_loadings(
    release: Release,
    folder: Path,
    name: str,
    key: str,
    first_year: int = BASELINE_FIRST_YEAR,
) -> dict:
    """Write the loadings of the component `key` of measures, in the window from `first_year`."""
    frame, components = country_table(release, first_year)
    info = components[key]
    if not info:
        return skipped(name, f"fewer than {MIN_COUNTRIES} countries with all inputs")
    rows = [(LABELS[item], f"{loading:.2f}") for item, loading in info["loadings"].items()]
    rows += [
        ("Share of the variance", ps.percent(info["variance_share"])),
        ("Countries", ps.thousands(info["countries"])),
    ]
    inputs = list(COMPONENT_INPUTS[key])
    kept, left_out = sample(frame, inputs, BASELINE_THRESHOLD, first_year)
    figure_sample = fd.sample_of(kept, left_out)
    two = (
        " With two inputs, the loadings are equal in size and the share of the variance is "
        "(1 + |r|) / 2, where r is the correlation of the two inputs."
        if len(inputs) == 2
        else ""
    )
    note = ps.figure_note(
        data=f"The first principal component of the standardized {COMPONENT_INPUT_TEXT[key]}. "
        f"It uses the countries with at least {BASELINE_THRESHOLD:,} scored songs from "
        f"{first_year} to {LAST_YEAR} and all inputs. A loading is the weight of an input; "
        f"the sign makes a higher value mean {COMPONENT_MEANING[key]}.{two}",
        source=sources_text(release, inputs, base=False),
        **figure_sample,
    )
    save_table(folder, name, ["Input", "Loading"], rows, note)
    return cp.report(name, release.countries, figure_sample, file=f"tables/{name}.tex")


def sample_windows_table(release: Release, folder: Path) -> dict:
    """Write the countries that pass each threshold in each window, with their songs."""
    name = "validation_sample_windows"
    rows = []
    for first_year in FIRST_YEARS:
        frame, _ = country_table(release, first_year)
        listed: set[str] = set()
        for threshold in sorted(THRESHOLDS, reverse=True):
            passing = frame[frame["scored_songs"] >= threshold]
            new = sorted(set(passing["country_iso3"]) - listed)
            codes = " ".join(new) or "none"
            codes = f"plus {codes}" if listed else codes
            listed |= set(new)
            rows.append(
                (
                    f"{first_year} to {LAST_YEAR}",
                    ps.thousands(threshold),
                    ps.thousands(len(passing)),
                    ps.thousands(int(passing["scored_songs"].sum())),
                    codes,
                )
            )
    kept, left_out = baseline(release)
    figure_sample = fd.sample_of(kept, left_out)
    note = ps.figure_note(
        data="Each row gives the countries with at least the number of scored songs in the "
        "window, and their scored songs. The codes are ISO3 codes; a row of 1,000 songs lists "
        "only the countries that the row of 5,000 songs does not have.",
        source=f"analysis release {release.name}",
        **figure_sample,
    )
    header = ["Window", "Songs per country", "Countries", "Songs", "Countries (ISO3)"]
    save_table(folder, name, header, rows, note, columns=r"lrrrp{0.5\linewidth}")
    return cp.report(name, release.countries, figure_sample, file=f"tables/{name}.tex")


def figures() -> dict[str, partial]:
    """Return each exhibit of the validation presentation and the function that makes it.

    Each scatter comes after the table of its variables, `<name>_variables`.
    """
    with_tables = {}
    for name, make in exhibit_functions().items():
        if make.func is scatter_figure:
            with_tables[f"{name}_variables"] = partial(variables_table, **make.keywords)
        with_tables[name] = make
    return with_tables


def exhibit_functions() -> dict[str, partial]:
    """Return each figure and table of the validation presentation, with no table of variables."""
    scatters = {
        "validation_religiosity": [("T13", RELIGIOSITY)],
        "validation_religiosity_barro_mccleary": [("T13", measure) for measure in BARRO_MCCLEARY],
        "validation_trust_community": [("T30", "ivs_trust_people")],
        "validation_substance_use": [
            ("T38", "alcohol_litres_per_capita"),
            ("T38", "cannabis_use_prevalence"),
        ],
        "validation_loneliness_gallup": [("T08", measure) for measure in WHR],
        "validation_social_connection": [("T08", measure) for measure in GALLUP],
        "validation_love_divorce": [(LOVE, DIVORCE)],
        "validation_love_marriage": [
            (LOVE, "singulate_mean_age_at_marriage_women"),
            (LOVE, "currently_married_women_25_29"),
        ],
        "validation_trust_other": [("T30", "ivs_trust_neighborhood"), ("T30", "ivs_trust_family")],
        "validation_drug_deaths": [("T38", "drug_use_death_rate")],
        "validation_environment": [("T35", measure) for measure in ENVIRONMENT],
        "validation_love_marriage_rate": [(LOVE, "marriage_rate_per_1000")],
        **{
            hofstede_figure(dimension): [(k, m) for k, m, _ in HOFSTEDE_EXERCISES if m == dimension]
            for dimension in HOFSTEDE
        },
        "validation_substance_component": [("T38", SUBSTANCE)],
        "validation_loneliness_component": [("T08", LONELINESS)],
        "validation_social_connection_component": [("T08", ISOLATION)],
        "validation_love_marriage_component": [(LOVE, MARRIAGE)],
    }

    def loadings(key: str, **options) -> partial:
        return partial(component_loadings, name=f"validation_{key}_loadings", key=key, **options)

    def scatter(name: str, **options) -> partial:
        return partial(scatter_figure, name=name, pairs=scatters[name], **options)

    crisis = {"": CRISIS_COUNTRIES}
    return {
        "validation_sample_counts": partial(sample_counts_table),
        "validation_sample_funnel": partial(sample_funnel),
        "validation_religiosity": scatter("validation_religiosity"),
        "validation_religiosity_barro_mccleary": scatter("validation_religiosity_barro_mccleary"),
        "validation_religiosity_specifications": partial(
            specifications_figure,
            name="validation_religiosity_specifications",
            outcome_key="T13",
            measure=RELIGIOSITY,
        ),
        "validation_trust_community": scatter("validation_trust_community"),
        "validation_substance_use": scatter("validation_substance_use"),
        "validation_substance_component": scatter("validation_substance_component"),
        "validation_substance_loadings": loadings(SUBSTANCE),
        "validation_loneliness_gallup": scatter("validation_loneliness_gallup"),
        "validation_loneliness_component": scatter("validation_loneliness_component"),
        "validation_loneliness_loadings": loadings(LONELINESS),
        "validation_social_connection": scatter(
            "validation_social_connection", first_year=CONNECTION_FIRST_YEAR
        ),
        "validation_social_connection_component": scatter(
            "validation_social_connection_component", first_year=CONNECTION_FIRST_YEAR
        ),
        "validation_isolation_loadings": loadings(ISOLATION, first_year=CONNECTION_FIRST_YEAR),
        "validation_love_divorce": scatter("validation_love_divorce"),
        "validation_love_divorce_specifications": partial(
            specifications_figure,
            name="validation_love_divorce_specifications",
            outcome_key=LOVE,
            measure=DIVORCE,
            with_religiosity=True,
        ),
        "validation_love_divorce_panel": partial(love_divorce_panel),
        "validation_love_marriage": scatter("validation_love_marriage"),
        "validation_love_marriage_component": scatter("validation_love_marriage_component"),
        "validation_marriage_loadings": loadings(MARRIAGE),
        **{hofstede_figure(d): scatter(hofstede_figure(d)) for d in HOFSTEDE},
        "validation_hofstede_specifications": partial(hofstede_specifications),
        "validation_debt_crisis": partial(
            series_figure,
            name="validation_debt_crisis",
            groups=crisis,
            topics=CRISIS_TOPICS,
            event=(CRISIS_YEAR, "the start of the debt crisis"),
            macro=True,
        ),
        "validation_arab_spring_egypt": partial(
            series_figure,
            name="validation_arab_spring_egypt",
            groups={"EGY": ("EGY",)},
            topics=ARAB_SPRING_TOPICS,
            event=(ARAB_SPRING_YEAR, "the Arab Spring"),
        ),
        "validation_summary": partial(summary_table),
        "validation_sample_windows": partial(sample_windows_table),
        "validation_windows": partial(windows_figure),
        "validation_thresholds": partial(thresholds_figure),
        "validation_groups": partial(groups_figure),
        "validation_mean_score": partial(mean_score_figure),
        "validation_religiosity_samples": partial(religiosity_samples),
        "validation_trust_other": scatter("validation_trust_other"),
        "validation_drug_deaths": scatter("validation_drug_deaths"),
        "validation_loneliness_gallup_1000": partial(
            scatter_figure,
            name="validation_loneliness_gallup_1000",
            pairs=scatters["validation_loneliness_gallup"],
            threshold=1000,
        ),
        "validation_environment": scatter("validation_environment"),
        "validation_love_topics_divorce": partial(love_topics_divorce),
        "validation_love_marriage_rate": scatter("validation_love_marriage_rate"),
        "validation_debt_crisis_countries": partial(
            series_figure,
            name="validation_debt_crisis_countries",
            groups={code: (code,) for code in CRISIS_COUNTRIES},
            topics=CRISIS_TOPICS,
            event=(CRISIS_YEAR, "the start of the debt crisis"),
        ),
        "validation_arab_spring_others": partial(
            series_figure,
            name="validation_arab_spring_others",
            groups={code: (code,) for code in ARAB_SPRING_OTHERS},
            topics=ARAB_SPRING_TOPICS,
            event=(ARAB_SPRING_YEAR, "the Arab Spring"),
        ),
    }


def build(data: Path, folder: Path) -> list[dict]:
    """Write every exhibit to `folder` (`exhibits/`) from the newest release; return the reports."""
    connection = duckdb.connect()
    release = read_release(connection, fd.latest_release(data))
    ps.apply_paper_matplotlib(matplotlib)
    return [make(release, folder) for make in figures().values()]
