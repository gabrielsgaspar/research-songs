"""Coefficient plots of the topic scores of a country-year on its GDP per capita, in a panel.

`build` reads the newest analysis release and writes, for each topic family: the
short-run and the long-run effect of log GDP per capita (one specification, and three
specifications side by side), and the static coefficient with count controls and with
other fixed effects. For five headline topics it writes the same effects for the mean
of the high scores, and for five sample rules. The outcome is 100 times the log of the
mean topic score of a country-year. The sample is the Core countries, 1950 to 2019.
Every model of one figure uses the same country-years, but for the figure of the sample
rules. Every standard error has one cluster for each country.

The release holds only eligible songs, so this module leaves out no song by a rule of
its own. Each figure returns its rows.
"""

from collections.abc import Mapping
from pathlib import Path

import duckdb
import matplotlib
import numpy as np
import pandas as pd

from songs.common import plot_style as ps
from songs.common.data_sources import canonical
from songs.stage_30_topics.topic_ids import FAMILY_LABELS, FAMILY_TOPIC_IDS, TOPIC_IDS
from songs.stage_50_analysis import coefficient_plots as cp
from songs.stage_50_analysis import figure_data as fd
from songs.stage_50_analysis import regressions as rg
from songs.stage_50_analysis.sample_tiers import CORE, split_sample

LAGS = 4
GDP = "log_gdp_per_capita"
CLUSTER = "country_iso3"
COUNTRY_YEAR = ("country_iso3", "year")
REGION_YEAR = ("region_name", "year")
X_LABEL = "Coefficient on log GDP per capita"
OUTCOME = "100 times the log of the mean topic score of a country-year"
SHORT_RUN, LONG_RUN = "Short run", "Long run"
HEADLINE = ("T03", "T04", "T01", "T26", "T38")
MEAN20_THRESHOLD = 20
MEAN20_MIN_SONGS = 5
# Outcome column prefix: the outcome in a note, and the reason that leaves a row with no log out.
OUTCOMES = {
    "log_mean": (OUTCOME, "no country-year with a mean above zero for each topic"),
    "log_mean20": (
        "100 times the log of the mean topic score of a country-year over its songs with a "
        f"score of {MEAN20_THRESHOLD} or more",
        f"no country-year with {MEAN20_MIN_SONGS} songs at a score of {MEAN20_THRESHOLD} or "
        "more for each topic of the figure",
    ),
}

# The mark of each specification of a dynamic figure, and its controls.
ONE_SPECIFICATION: dict[str, tuple[str, ...]] = {"": ()}
THREE_SPECIFICATIONS: dict[str, tuple[str, ...]] = {
    "(1)": (),
    "(2)": ("log_songs",),
    "(3)": ("log_songs", "log_population"),
}
DYNAMIC = {
    "gdp_panel_short_and_long_run": ONE_SPECIFICATION,
    "gdp_panel_three_specifications": THREE_SPECIFICATIONS,
}
COUNT_CONTROLS: dict[str, tuple[str, ...]] = {
    "No count control": (),
    "Log songs": ("log_songs",),
    "Log artists": ("log_artists",),
}
COUNT_CONTROLS_TEXT = (
    "no count control; the log of the scored songs of the country-year; the log of the "
    "artists of the country-year"
)
PANEL_MODELS = {
    "Panel, country and year fixed effects": ((), COUNTRY_YEAR),
    "Panel, region and year fixed effects": ((), REGION_YEAR),
}
# Headline figure: the outcome, and the sample rule of each series (options of `sample_rows`).
HEADLINE_FIGURES: dict[str, tuple[str, dict[str, dict]]] = {
    "gdp_panel_mean_of_scores_of_20_or_more": ("log_mean20", {"": {"topics": HEADLINE}}),
    "gdp_panel_sample_rules": (
        "log_mean",
        {
            "1 song or more": {},
            "10 songs or more": {"minimum_songs": 10},
            "25 songs or more": {"minimum_songs": 25},
            "50 songs or more": {"minimum_songs": 50},
            "A row in each year": {"each_year": True},
        },
    ),
}
# Static figure: the controls and the fixed effects of each series, and the text of the note.
STATIC: dict[str, tuple[dict[str, tuple[tuple[str, ...], tuple[str, ...]]], str]] = {
    "gdp_panel_count_controls_country_and_year_effects": (
        {label: (controls, COUNTRY_YEAR) for label, controls in COUNT_CONTROLS.items()},
        f"three models with country and year fixed effects: {COUNT_CONTROLS_TEXT}",
    ),
    "gdp_panel_count_controls_region_and_year_effects": (
        {label: (controls, REGION_YEAR) for label, controls in COUNT_CONTROLS.items()},
        "three models with World Bank region and year fixed effects, and no country fixed "
        f"effects: {COUNT_CONTROLS_TEXT}",
    ),
    "gdp_pooled_country_years": (
        {"No fixed effects": ((), ()), "Region fixed effects": ((), ("region_name",))},
        "two models with no year and no country fixed effects: no fixed effects; World "
        "Bank region fixed effects",
    ),
}


def outcome(topic: str, prefix: str = "log_mean") -> str:
    """Return the name of the outcome column of one topic."""
    return f"{prefix}_{topic}"


def high_score_means(connection: duckdb.DuckDBPyConnection, release: Path) -> pd.DataFrame:
    """Return, by country-year, the mean score of each headline topic over its high scores.

    The mean is over the scored songs with a score of `MEAN20_THRESHOLD` or more. It is
    missing when the country-year has under `MEAN20_MIN_SONGS` such songs.
    """
    high = f">= {MEAN20_THRESHOLD}"
    means = ", ".join(
        f"CASE WHEN count(*) FILTER ({topic} {high}) >= {MEAN20_MIN_SONGS} "
        f"THEN avg({topic}) FILTER ({topic} {high}) END AS mean20_{topic}"
        for topic in HEADLINE
    )
    return connection.execute(
        f"""
        SELECT country_iso3, year, {means} FROM read_parquet(?)
        WHERE scored AND year BETWEEN ? AND ? GROUP BY country_iso3, year
        """,
        [str(release / "songs.parquet"), *fd.SAMPLE_YEARS],
    ).df()


def panel_table(connection: duckdb.DuckDBPyConnection, release: Path) -> pd.DataFrame:
    """Return the country-years of the release with the logs that the models use.

    A value with no log (zero, or missing) is not finite. `sample_rows` leaves it out.
    """
    frame = fd.country_years(connection, release).merge(
        high_score_means(connection, release),
        on=["country_iso3", "year"],
        how="left",
        validate="one_to_one",
    )
    with np.errstate(divide="ignore", invalid="ignore"):
        logs = {
            GDP: np.log(frame["gdp_per_capita"]),
            "log_songs": np.log(frame["num_songs_scored"]),
            "log_artists": np.log(frame["num_artists"]),
            **{outcome(topic): 100 * np.log(frame[topic]) for topic in TOPIC_IDS},
            **{
                outcome(topic, "log_mean20"): 100 * np.log(frame[f"mean20_{topic}"])
                for topic in HEADLINE
            },
        }
    return pd.concat([frame, pd.DataFrame(logs)], axis=1)


def _not_finite(frame: pd.DataFrame, columns: list[str]) -> pd.Series:
    return ~np.isfinite(frame[columns].astype(float)).all(axis=1)


def sample_rows(
    panel: pd.DataFrame,
    *,
    lags: bool = False,
    prefix: str = "log_mean",
    topics: tuple[str, ...] = TOPIC_IDS,
    minimum_songs: int = 1,
    each_year: bool = False,
) -> tuple[pd.DataFrame, dict]:
    """Return the Core country-years of the panel models, and the countries left out.

    The rows have a finite outcome (`prefix`) for each of `topics`. `minimum_songs` leaves
    out the country-years with fewer scored songs. `each_year` keeps only the countries
    with a row in each year of the sample. With `lags` the rows also have `LAGS` lags of
    the regressor, the controls and the outcomes, and a country-year with a year missing
    in the `LAGS` years before it is out.
    """
    outcomes = [outcome(topic, prefix) for topic in topics]
    reasons = {
        **fd.sample_reasons(panel, CORE),
        fd.NO_REGION: panel["region_name"].isna(),
        "no country-year with GDP per capita": _not_finite(panel, [GDP]),
        "no country-year with population": _not_finite(panel, ["log_population"]),
    }
    if minimum_songs > 1:
        few = f"no country-year with {minimum_songs} scored songs or more"
        reasons[few] = panel["num_songs_scored"] < minimum_songs
    reasons[OUTCOMES[prefix][1]] = _not_finite(panel, outcomes)
    kept, left_out = split_sample(panel, reasons)
    if each_year:
        first, last = int(kept["year"].min()), int(kept["year"].max())
        years = kept.groupby("country_iso3")["year"].transform("nunique")
        reason = f"no row in one or more years from {first} to {last}"
        kept, more = split_sample(kept, {reason: years < last - first + 1})
        left_out |= more
    if lags:
        names = [GDP, "log_songs", "log_population", *outcomes]
        lagged = rg.add_lags(kept, names, LAGS)
        columns = [f"{name}_l{lag}" for name in names for lag in range(1, LAGS + 1)]
        reason = f"no country-year with the {LAGS} years before it"
        kept, more = split_sample(lagged, {reason: _not_finite(lagged, columns)})
        left_out |= more
    return kept, left_out


def _lagged(names: list[str]) -> list[str]:
    return [f"{name}_l{lag}" for name in names for lag in range(1, LAGS + 1)]


def short_and_long_run(
    kept: pd.DataFrame, topic: str, controls: tuple[str, ...] = (), prefix: str = "log_mean"
) -> list[dict]:
    """Return the static coefficient of log GDP per capita and its long-run multiplier.

    Both models have country and year fixed effects. The dynamic model has `LAGS` lags of
    the outcome, the regressor with `LAGS` lags, and each control with `LAGS` lags.
    """
    column = outcome(topic, prefix)
    static = rg.least_squares(
        kept, column, [GDP, *controls], fixed_effects=COUNTRY_YEAR, cluster=CLUSTER
    )
    gdp_terms, lag_terms = [GDP, *_lagged([GDP])], _lagged([column])
    dynamic = rg.least_squares(
        kept,
        column,
        [*gdp_terms, *lag_terms, *controls, *_lagged(list(controls))],
        fixed_effects=COUNTRY_YEAR,
        cluster=CLUSTER,
    )
    return [
        cp.estimate_row(topic, SHORT_RUN, static.row(GDP), static),
        cp.estimate_row(topic, LONG_RUN, rg.long_run(dynamic, gdp_terms, lag_terms), dynamic),
    ]


def static_estimates(
    kept: pd.DataFrame,
    topics: tuple[str, ...],
    models: Mapping[str, tuple[tuple[str, ...], tuple[str, ...]]],
) -> pd.DataFrame:
    """Return the static coefficient of log GDP per capita for each topic and model.

    `models` maps the label of a series to its controls and its fixed effects.
    """
    rows = []
    for label, (controls, effects) in models.items():
        for topic in topics:
            fit = rg.least_squares(
                kept, outcome(topic), [GDP, *controls], fixed_effects=effects, cluster=CLUSTER
            )
            rows.append(cp.estimate_row(topic, label, fit.row(GDP), fit))
    return pd.DataFrame(rows)


def _source(release: str, *concepts: str) -> str:
    sources = [canonical(concept) for concept in ("GDP per capita", *concepts)]
    return "; ".join(
        [f"analysis release {release}"]
        + [f"{source.source} ({source.version})" for source in sources]
    )


def _degrees_text(estimates: pd.DataFrame) -> str:
    degrees = sorted({int(clusters) - 1 for clusters in estimates["clusters"]})
    return (
        f"{cp.CLUSTERED} The intervals use a t distribution with the number of countries "
        f"minus 1 degrees of freedom ({', '.join(map(str, degrees))})."
    )


def _save(
    fig,
    folder: Path,
    name: str,
    panel: pd.DataFrame,
    kept: pd.DataFrame,
    left_out: dict,
    *,
    data: str,
    source: str,
    estimates: pd.DataFrame,
    prefix: str = "log_mean",
    values: Mapping | None = None,
    more: tuple[str, ...] = (),
) -> dict:
    """Write one coefficient plot of the panel and return its rows.

    `kept` and `left_out` are the sample of the note. `values` and `more` add numbers to
    the data file and sentences to the note.
    """
    sample = fd.sample_of(kept, left_out, songs="num_songs_scored")
    ps.save_figure(
        fig,
        folder,
        name,
        data=f"{data} {cp.INTERVALS}",
        source=source,
        sample=sample,
        values={
            "x": X_LABEL,
            "x_unit": canonical("GDP per capita").unit,
            "outcome": OUTCOMES[prefix][0],
            "country_years": len(kept),
            **(values or {}),
            "estimates": estimates,
        },
        more=[*more, _degrees_text(estimates)],
    )
    return cp.report(name, panel, sample, country_years_in=len(panel), country_years_out=len(kept))


def _rows_text(family: str) -> str:
    return f"Each row is one topic of family {family} ({FAMILY_LABELS[family]})."


def _same_rows(kept: pd.DataFrame) -> str:
    return f"All models use the same {len(kept):,} country-years."


def _dynamic_text(prefix: str = "log_mean") -> str:
    return (
        "the short-run and the long-run effect of log GDP per capita "
        f"({canonical('GDP per capita').unit}) on {OUTCOMES[prefix][0]}, in models with "
        "country and year fixed effects. The short run is the coefficient of the static "
        f"model. The long run is from a model with {LAGS} lags of the outcome, and the "
        f"regressor with {LAGS} lags: the sum of the regressor coefficients divided by one "
        "minus the sum of the lag coefficients, with a delta-method standard error."
    )


def dynamic_figure(panel: pd.DataFrame, family: str, stem: str, folder: Path, release: str) -> dict:
    """Draw the short-run and the long-run effect of log GDP per capita for one family."""
    specifications = DYNAMIC[stem]
    kept, left_out = sample_rows(panel, lags=True)
    topics = FAMILY_TOPIC_IDS[family]
    estimates = pd.DataFrame(
        [
            row | {"specification": mark}
            for mark, controls in specifications.items()
            for topic in topics
            for row in short_and_long_run(kept, topic, controls)
        ]
    )
    several = len(specifications) > 1
    fig = cp.draw(estimates, topics, X_LABEL, panels="specification" if several else None)
    text = f"{_rows_text(family)} The marks are {_dynamic_text()}"
    if several:
        text += (
            " Specification (1) has no control. Specification (2) adds the log of the scored "
            "songs of the country-year. Specification (3) adds the log of the scored songs "
            f"and log population ({canonical('Population').unit}). The long-run models also "
            f"have {LAGS} lags of each control."
        )
    return _save(
        fig,
        folder,
        f"{stem}_family_{family.lower()}",
        panel,
        kept,
        left_out,
        data=f"{text} {_same_rows(kept)}",
        source=_source(release, *(["Population"] if several else [])),
        estimates=estimates,
        values={"lags": LAGS},
    )


def headline_figure(panel: pd.DataFrame, stem: str, folder: Path, release: str) -> dict:
    """Draw the short-run and the long-run effect for the headline topics.

    With one sample rule the figure has one panel, as a dynamic figure. With several
    rules it has one panel for the short run and one for the long run, and one series for
    each rule. The sample of the note is the sample of the first rule.
    """
    prefix, rules = HEADLINE_FIGURES[stem]
    rows, samples = [], {}
    for label, options in rules.items():
        kept, left_out = sample_rows(panel, lags=True, prefix=prefix, **options)
        samples[label] = (kept, left_out)
        for topic in HEADLINE:
            for row in short_and_long_run(kept, topic, prefix=prefix):
                run = f"({row['series'].lower()})"
                rows.append(row | ({"run": run, "series": label} if label else {}))
    estimates = pd.DataFrame(rows)
    several = len(rules) > 1
    kept, left_out = next(iter(samples.values()))
    text = (
        f"Each row is one of {len(HEADLINE)} headline topics. The marks are {_dynamic_text(prefix)}"
    )
    counts = {
        label: fd.sample_of(rows_kept, rows_out, songs="num_songs_scored")
        | {"country_years": len(rows_kept)}
        for label, (rows_kept, rows_out) in samples.items()
    }
    if several:
        text += (
            " Each series is one rule for the sample: the scored songs that a country-year "
            "needs, or a row for the country in each year."
        )
        more = (
            "The sample above is the sample of the first rule. The samples of the rules are: "
            + "; ".join(
                f"{label}, {ps.thousands(count['country_years'])} country-years of "
                f"{count['countries']} countries with {ps.thousands(count['songs'])} songs"
                for label, count in counts.items()
            )
            + ". The data file of the figure names the countries left out by each rule.",
        )
    else:
        text += f" {_same_rows(kept)}"
        more = ()
    return _save(
        cp.draw(estimates, HEADLINE, X_LABEL, panels="run" if several else None),
        folder,
        stem,
        panel,
        kept,
        left_out,
        data=text,
        source=_source(release),
        estimates=estimates,
        prefix=prefix,
        values={"lags": LAGS, "samples": counts},
        more=more,
    )


def static_figure(panel: pd.DataFrame, family: str, stem: str, folder: Path, release: str) -> dict:
    """Draw the static coefficient of log GDP per capita for one family and one set of models."""
    models, text = STATIC[stem]
    kept, left_out = sample_rows(panel)
    topics = FAMILY_TOPIC_IDS[family]
    estimates = static_estimates(kept, topics, models)
    return _save(
        cp.draw(estimates, topics, X_LABEL),
        folder,
        f"{stem}_family_{family.lower()}",
        panel,
        kept,
        left_out,
        data=f"{_rows_text(family)} The marks are the coefficient of log GDP per capita "
        f"({canonical('GDP per capita').unit}) on {OUTCOME}, in {text}. {_same_rows(kept)}",
        source=_source(release, "World region"),
        estimates=estimates,
    )


def build(data: Path, folder: Path) -> list[dict]:
    """Write the panel figures to `folder` from the newest release; return their row counts."""
    release = fd.latest_release(data)
    panel = panel_table(duckdb.connect(), release)
    ps.apply_paper_matplotlib(matplotlib)
    return [
        *(
            dynamic_figure(panel, family, stem, folder, release.name)
            for stem in DYNAMIC
            for family in FAMILY_TOPIC_IDS
        ),
        *(
            static_figure(panel, family, stem, folder, release.name)
            for stem in STATIC
            for family in FAMILY_TOPIC_IDS
        ),
        *(headline_figure(panel, stem, folder, release.name) for stem in HEADLINE_FIGURES),
    ]
