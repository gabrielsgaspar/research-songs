"""Figures of the topic scores and the songs of a country against its GDP per capita.

`build` reads the newest analysis release and writes, for each topic family, coefficient
plots of the cross-section of countries: with region fixed effects and controls, with
count controls, for the mean score beside the share of songs, and beside the panel
estimates. It also writes the partial regression of the songs of a country on its GDP
per capita. A model has one row for each country, so its robust standard errors are the
same as errors with a cluster for each country.

The topic figures use the Extended sample, and all of them use the same countries. The
release holds only eligible songs, so this module leaves out no song by a rule of its
own. Each figure returns its rows.
"""

from collections.abc import Mapping
from pathlib import Path

import duckdb
import matplotlib
import numpy as np
import pandas as pd
from matplotlib.figure import Figure

from songs.common import plot_style as ps
from songs.common.data_sources import canonical
from songs.stage_30_topics.topic_ids import FAMILY_LABELS, FAMILY_TOPIC_IDS, TOPIC_IDS
from songs.stage_50_analysis import coefficient_plots as cp
from songs.stage_50_analysis import figure_data as fd
from songs.stage_50_analysis import gdp_panel_figures as panel_figures
from songs.stage_50_analysis import regressions as rg
from songs.stage_50_analysis.sample_tiers import TOTAL, split_sample

MACRO_YEAR = 2010
SHARE_THRESHOLD = 25
GDP = panel_figures.GDP
X_LABEL = panel_figures.X_LABEL
REGION = ("region_name",)
# Outcome: its text in a note, and the reason that leaves a country with no log out.
OUTCOMES = {
    "mean": (
        "100 times the log of the mean topic score of a country",
        "a topic with a mean score of zero",
    ),
    "share": (
        "100 times the log of the percent of the songs of a country with a topic score of "
        f"{SHARE_THRESHOLD} or more",
        f"a topic with no song at a score of {SHARE_THRESHOLD} or more",
    ),
}
Model = tuple[str, tuple[str, ...], tuple[str, ...]]
CROSS_MODELS: dict[str, Model] = {
    "Cross-section, no fixed effects": ("mean", (), ()),
    "Cross-section, region fixed effects": ("mean", (), REGION),
}
# Figure: the outcome, the controls and the fixed effects of each series, and the note text.
FIGURES: dict[str, tuple[dict[str, Model], str]] = {
    "gdp_cross_section_region_effects": (
        {
            "No fixed effects": ("mean", (), ()),
            "Region fixed effects": ("mean", (), REGION),
            "Region fixed effects, log population and log songs": (
                "mean",
                ("log_population", "log_songs"),
                REGION,
            ),
        },
        "three models: no fixed effects; World Bank region fixed effects; region fixed "
        f"effects with log population in {MACRO_YEAR} and the log of the scored songs of "
        "the country",
    ),
    "gdp_cross_section_count_controls": (
        {
            "No count control": ("mean", (), ()),
            "Log songs": ("mean", ("log_songs",), ()),
            "Log artists": ("mean", ("log_artists",), ()),
        },
        "three models with no fixed effects: no count control; the log of the scored songs "
        "of the country; the log of the artists of these songs",
    ),
    "gdp_cross_section_score_and_share": (
        {
            "Mean score, no fixed effects": ("mean", (), ()),
            "Share of songs, no fixed effects": ("share", (), ()),
            "Mean score, region fixed effects": ("mean", (), REGION),
            "Share of songs, region fixed effects": ("share", (), REGION),
        },
        "models of two outcomes, with no fixed effects and with World Bank region fixed "
        f"effects. The second outcome is {OUTCOMES['share'][0]}. Each coefficient is in "
        "percent of one standard deviation of its outcome across the countries",
    ),
}
STANDARDIZED = "gdp_cross_section_score_and_share"
CROSS_AND_PANEL = "gdp_cross_section_and_panel"
PARTIAL = "songs_and_gdp_per_capita_given_population"
# The mark of each panel of the partial regression, and its fixed effects.
PARTIAL_PANELS: dict[str, tuple[str, ...]] = {"(1)": (), "(2)": REGION}


def country_table(connection: duckdb.DuckDBPyConnection, release: Path) -> pd.DataFrame:
    """Return one row per country with songs: counts, groups, the macro year and the logs.

    `mean_<topic>` is the mean score of the scored songs of all years and of the scored
    songs with no year. `share_<topic>` is the percent of these songs with a score of
    `SHARE_THRESHOLD` or more. A value with no log (zero, or missing) is not finite.
    """
    scores = ", ".join(
        f"avg({topic}) AS mean_{topic}, "
        f"100 * avg(({topic} >= {SHARE_THRESHOLD})::INT) AS share_{topic}"
        for topic in TOPIC_IDS
    )
    measured = connection.execute(
        f"""
        SELECT * FROM (
            SELECT country_iso3, count(DISTINCT artist_id) AS scored_artists, {scores}
            FROM read_parquet(?) WHERE scored GROUP BY country_iso3
        )
        LEFT JOIN (
            SELECT country_iso3, gdp_per_capita, population_total
            FROM read_parquet(?) WHERE year = ?
        ) USING (country_iso3)
        """,
        [str(release / "songs.parquet"), str(release / "country_year.parquet"), MACRO_YEAR],
    ).df()
    frame = fd.countries(connection, release).merge(
        measured, on="country_iso3", how="left", validate="one_to_one"
    )
    with np.errstate(divide="ignore", invalid="ignore"):
        logs = {
            GDP: np.log(frame["gdp_per_capita"]),
            "log_population": np.log(frame["population_total"]),
            "log_eligible_songs": np.log(frame["songs"]),
            "log_songs": np.log(frame["scored_songs"]),
            "log_artists": np.log(frame["scored_artists"]),
            **{
                f"log_{outcome}_{topic}": 100 * np.log(frame[f"{outcome}_{topic}"])
                for outcome in OUTCOMES
                for topic in TOPIC_IDS
            },
        }
    return pd.concat([frame, pd.DataFrame(logs)], axis=1)


def _not_finite(frame: pd.DataFrame, columns: list[str]) -> pd.Series:
    return ~np.isfinite(frame[columns].astype(float)).all(axis=1)


def sample_countries(
    countries: pd.DataFrame, sample: str = fd.EXTENDED, outcomes: tuple[str, ...] = ("mean",)
) -> tuple[pd.DataFrame, dict]:
    """Return the countries of a cross-section, and the countries left out for each reason."""
    reasons = {
        **fd.sample_reasons(countries, sample),
        fd.NO_REGION: countries["region_name"].isna(),
        f"no GDP per capita in {MACRO_YEAR}": _not_finite(countries, [GDP]),
        f"no population in {MACRO_YEAR}": _not_finite(countries, ["log_population"]),
    }
    for outcome in outcomes:
        columns = [f"log_{outcome}_{topic}" for topic in TOPIC_IDS]
        reasons[OUTCOMES[outcome][1]] = _not_finite(countries, columns)
    return split_sample(countries, reasons)


def estimates(
    kept: pd.DataFrame,
    topics: tuple[str, ...],
    models: Mapping[str, Model],
    *,
    standardize: bool = False,
) -> pd.DataFrame:
    """Return the coefficient of log GDP per capita for each topic and model, with HC1 errors.

    With `standardize` the estimate is in percent of one standard deviation of the
    outcome across the countries, and `outcome_sd` is that standard deviation.
    """
    rows = []
    for label, (outcome, controls, effects) in models.items():
        for topic in topics:
            column = f"log_{outcome}_{topic}"
            fit = rg.least_squares(kept, column, [GDP, *controls], fixed_effects=effects)
            row = fit.row(GDP)
            if standardize:
                spread = float(np.std(kept[column]))
                row = {key: 100 * value / spread for key, value in row.items()}
                row["outcome_sd"] = spread
            rows.append(cp.estimate_row(topic, label, row, fit))
    return pd.DataFrame(rows)


def _source(release: str) -> str:
    sources = [canonical(concept) for concept in ("GDP per capita", "Population", "World region")]
    return "; ".join(
        [f"analysis release {release}"]
        + [f"{source.source} ({source.version})" for source in sources]
    )


def _rows_text(family: str) -> str:
    return (
        f"Each row is one topic of family {family} ({FAMILY_LABELS[family]}). The marks are "
        f"the coefficient of log GDP per capita in {MACRO_YEAR} "
        f"({canonical('GDP per capita').unit}) on {OUTCOMES['mean'][0]}"
    )


def family_figure(
    countries: pd.DataFrame, family: str, stem: str, folder: Path, release: str
) -> dict:
    """Draw the cross-section coefficients of log GDP per capita for one family."""
    models, text = FIGURES[stem]
    outcomes = tuple(dict.fromkeys(outcome for outcome, _, _ in models.values()))
    kept, left_out = sample_countries(countries, outcomes=outcomes)
    sample = fd.sample_of(kept, left_out)
    topics = FAMILY_TOPIC_IDS[family]
    table = estimates(kept, topics, models, standardize=stem == STANDARDIZED)
    name = f"{stem}_family_{family.lower()}"
    ps.save_figure(
        cp.draw(table, topics, X_LABEL),
        folder,
        name,
        data=f"{_rows_text(family)}, in {text}. The scores are those of the scored songs of "
        "all years and of the scored songs with no year. Each model has one row for each of "
        f"the same {len(kept):,} countries. {cp.INTERVALS}",
        source=_source(release),
        sample=sample,
        values={
            "x": X_LABEL,
            "x_year": MACRO_YEAR,
            "x_unit": canonical("GDP per capita").unit,
            "outcomes": {outcome: OUTCOMES[outcome][0] for outcome in outcomes},
            "estimates": table,
        },
        more=[cp.ROBUST],
    )
    return cp.report(name, countries, sample)


def cross_and_panel(
    countries: pd.DataFrame, panel: pd.DataFrame, family: str, folder: Path, release: str
) -> dict:
    """Draw the cross-section coefficients beside the static panel coefficients for one family."""
    kept, left_out = sample_countries(countries)
    sample = fd.sample_of(kept, left_out)
    panel_kept, panel_left_out = panel_figures.sample_rows(panel)
    panel_sample = fd.sample_of(panel_kept, panel_left_out, songs="num_songs_scored")
    topics = FAMILY_TOPIC_IDS[family]
    table = pd.concat(
        [
            estimates(kept, topics, CROSS_MODELS),
            panel_figures.static_estimates(panel_kept, topics, panel_figures.PANEL_MODELS),
        ],
        ignore_index=True,
    )
    name = f"{CROSS_AND_PANEL}_family_{family.lower()}"
    ps.save_figure(
        cp.draw(table, topics, X_LABEL),
        folder,
        name,
        data=f"{_rows_text(family)}, in two cross-section models, and the coefficient of log "
        f"GDP per capita of the same year on {panel_figures.OUTCOME}, in two panel models. "
        "The cross-section models have no fixed effects, or World Bank region fixed "
        f"effects, and one row for each of the same {len(kept):,} countries, with the "
        "scores of the scored songs of all years and of the scored songs with no year. The "
        "panel models have country and year fixed effects, or region and year fixed "
        f"effects, and the same {len(panel_kept):,} country-years. {cp.INTERVALS}",
        source=_source(release),
        sample=sample,
        values={
            "x": X_LABEL,
            "x_year": MACRO_YEAR,
            "x_unit": canonical("GDP per capita").unit,
            "outcomes": {"cross-section": OUTCOMES["mean"][0], "panel": panel_figures.OUTCOME},
            "panel_sample": panel_sample | {"country_years": len(panel_kept)},
            "estimates": table,
        },
        more=[
            "The sample above is the sample of the cross-section models. The panel models use "
            f"{ps.thousands(len(panel_kept))} country-years of {panel_sample['countries']} "
            f"countries of the Core sample, {panel_sample['first_year']} to "
            f"{panel_sample['last_year']}, with {ps.thousands(panel_sample['songs'])} songs, "
            f"of which {ps.thousands(panel_sample['by_exception'])} entered by exception. "
            "The data file of the figure names the countries left out of the panel.",
            f"{cp.ROBUST} The panel standard errors have one cluster for each country.",
        ],
    )
    return cp.report(
        name,
        countries,
        sample,
        panel_countries_out=panel_sample["countries"],
        country_years_out=len(panel_kept),
        panel_songs=panel_sample["songs"],
    )


def partial_regression(countries: pd.DataFrame, folder: Path, release: str) -> dict:
    """Draw the partial regression of log songs on log GDP per capita, in two panels."""
    kept, left_out = sample_countries(countries, TOTAL, outcomes=())
    sample = fd.sample_of(kept, left_out, songs="songs", by_exception="by_exception")
    outcome, controls = "log_eligible_songs", ["log_population"]
    fig = Figure(figsize=ps.SIZE_WIDE, layout="constrained")
    axes = fig.subplots(1, len(PARTIAL_PANELS), sharey=True)
    values = {}
    for ax, (mark, effects) in zip(axes, PARTIAL_PANELS.items(), strict=True):
        fit = rg.least_squares(kept, outcome, [GDP, *controls], fixed_effects=effects)
        residuals = rg.partial_residuals(kept, outcome, GDP, controls, effects)
        points = kept[["country_iso3", "region_name"]].join(residuals)
        for region, color in ps.REGION_COLORS.items():
            part = points[points["region_name"] == region]
            ax.scatter(part[GDP], part[outcome], color=color, marker=ps.REGION_MARKER, label=region)
        for row in points.itertuples():
            ax.annotate(
                row.country_iso3,
                (getattr(row, GDP), getattr(row, outcome)),
                xytext=(3, 2),
                textcoords="offset points",
                color=ps.POINT_LABEL_COLOR,
                fontsize=ps.POINT_LABEL_FONT_SIZE,
            )
        slope = fit.row(GDP)
        ends = np.array([points[GDP].min(), points[GDP].max()])
        ax.plot(ends, slope["estimate"] * ends, color=ps.PAPER_TEXT_COLOR)
        ax.text(
            0.02,
            0.97,
            f"N = {fit.n}; slope = {slope['estimate']:.2f} ({slope['standard_error']:.2f})",
            transform=ax.transAxes,
            va="top",
        )
        ax.set_xlabel(f"Residual log GDP per capita {mark}")
        values[mark] = {
            "fixed_effects": list(effects),
            "fit": slope | {"n": fit.n, "r_squared": fit.r_squared},
            "points": points,
        }
    axes[0].set_ylabel("Residual log songs")
    cp.legend_below_figure(axes)
    gdp, population = canonical("GDP per capita"), canonical("Population")
    ps.save_figure(
        fig,
        folder,
        PARTIAL,
        data="Each point is one country: the residual of the log of its eligible songs of all "
        "years, and songs with no year, against the residual of its log GDP per capita in "
        f"{MACRO_YEAR} ({gdp.unit}). In panel (1) the residuals are from a least-squares fit "
        f"on log population in {MACRO_YEAR} ({population.unit}). In panel (2) they are from a "
        "fit on log population and World Bank region fixed effects. The line is the "
        "least-squares fit. Its slope is the coefficient of log GDP per capita in the model "
        "with these controls. Each panel gives the number of countries and the slope with "
        f"its standard error in parentheses. Both panels use the same {len(kept):,} countries.",
        source=_source(release),
        sample=sample,
        values={
            "x": "Residual log GDP per capita",
            "x_year": MACRO_YEAR,
            "x_unit": gdp.unit,
            "y": "Residual log songs",
            "panels": values,
        },
        more=[cp.ROBUST],
    )
    return cp.report(PARTIAL, countries, sample)


def build(data: Path, folder: Path) -> list[dict]:
    """Write the cross-section figures to `folder` from the newest release; return their rows."""
    release = fd.latest_release(data)
    connection = duckdb.connect()
    countries = country_table(connection, release)
    panel = panel_figures.panel_table(connection, release)
    ps.apply_paper_matplotlib(matplotlib)
    return [
        *(
            family_figure(countries, family, stem, folder, release.name)
            for stem in FIGURES
            for family in FAMILY_TOPIC_IDS
        ),
        *(
            cross_and_panel(countries, panel, family, folder, release.name)
            for family in FAMILY_TOPIC_IDS
        ),
        partial_regression(countries, folder, release.name),
    ]
