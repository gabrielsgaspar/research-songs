"""Figures that count songs and artists. They use no model of the topic scores.

`build` reads the newest analysis release and writes four figures: the songs of each
country against its population and against its GDP per capita, and the songs and the
artists of each decade by region. The release holds only eligible songs, so this
module leaves out no song by a rule of its own. Each figure returns its rows: the
countries in, the countries out, and the countries left out for each reason.
"""

from pathlib import Path

import duckdb
import matplotlib
import numpy as np
import pandas as pd
from matplotlib.figure import Figure
from matplotlib.ticker import FuncFormatter

from songs.common import paths
from songs.common import plot_style as ps
from songs.common.data_sources import canonical

MACRO_YEAR = 2010
FIRST_DECADE = 1950
NO_REGION = "no region"

# Name of the figure: column of the country table, concept in data_sources.toml, file.
SCATTERS = {
    "population": ("population_total", "Population", "songs_and_population.png"),
    "GDP per capita": ("gdp_per_capita", "GDP per capita", "songs_and_gdp_per_capita.png"),
}
# Column of the decade table: file.
BARS = {"songs": "songs_by_decade_and_region.png", "artists": "artists_by_decade_and_region.png"}


def country_table(connection: duckdb.DuckDBPyConnection, release: Path) -> pd.DataFrame:
    """Return one row per country with songs: its counts, its region and the macro year."""
    return connection.execute(
        """
        SELECT country_iso3, songs, by_exception, first_year, last_year,
               region_name, population_total, gdp_per_capita
        FROM (
            SELECT country_iso3, count(*) AS songs, count(*) FILTER (by_exception) AS by_exception,
                   min(year) AS first_year, max(year) AS last_year
            FROM read_parquet(?) GROUP BY country_iso3
        )
        LEFT JOIN (
            SELECT country_iso3, region_name, population_total, gdp_per_capita
            FROM read_parquet(?) WHERE year = ?
        ) USING (country_iso3)
        ORDER BY country_iso3
        """,
        [str(release / "songs.parquet"), str(release / "country_year.parquet"), MACRO_YEAR],
    ).df()


def decade_table(connection: duckdb.DuckDBPyConnection, release: Path) -> pd.DataFrame:
    """Return one row per country and decade: songs, artists and songs by exception.

    Years before `FIRST_DECADE` form one group, with the decade `FIRST_DECADE - 10`.
    Songs with no year have no decade (a null).
    """
    return connection.execute(
        """
        SELECT country_iso3, region_name, decade, songs, artists, by_exception,
               first_year, last_year
        FROM (
            SELECT country_iso3,
                   CASE WHEN year < ? THEN ? ELSE year // 10 * 10 END AS decade,
                   count(*) AS songs, count(DISTINCT artist_id) AS artists,
                   count(*) FILTER (by_exception) AS by_exception,
                   min(year) AS first_year, max(year) AS last_year
            FROM read_parquet(?) GROUP BY ALL
        )
        LEFT JOIN (SELECT DISTINCT country_iso3, region_name FROM read_parquet(?))
            USING (country_iso3)
        ORDER BY country_iso3, decade
        """,
        [
            FIRST_DECADE,
            FIRST_DECADE - 10,
            str(release / "songs.parquet"),
            str(release / "country_year.parquet"),
        ],
    ).df()


def log_fit(x: pd.Series, y: pd.Series) -> dict[str, float]:
    """Fit log y on log x by least squares; return slope, robust standard error and R squared."""
    # shortcut: numpy least squares with HC1 errors for one regressor; use the regression
    # module when pyfixest is installed (decision 0008).
    design = np.column_stack([np.ones(len(x)), np.log(x.to_numpy(dtype=float))])
    outcome = np.log(y.to_numpy(dtype=float))
    bread = np.linalg.inv(design.T @ design)
    beta = bread @ design.T @ outcome
    residual = outcome - design @ beta
    meat = design.T @ (design * residual[:, None] ** 2)
    variance = bread @ meat @ bread * len(x) / (len(x) - 2)
    total = ((outcome - outcome.mean()) ** 2).sum()
    return {
        "intercept": float(beta[0]),
        "slope": float(beta[1]),
        "standard_error": float(np.sqrt(variance[1, 1])),
        "r_squared": float(1 - (residual**2).sum() / total),
    }


def _report(path: Path, frame: pd.DataFrame, kept: pd.DataFrame, left_out: dict) -> dict:
    return {
        "figure": path.name,
        "countries_in": int(frame["country_iso3"].nunique()),
        "countries_out": int(kept["country_iso3"].nunique()),
        "left_out": left_out,
        "songs": int(kept["songs"].sum()),
        "songs_by_exception": int(kept["by_exception"].sum()),
    }


def _finish(fig: Figure, path: Path, report: dict, note: dict) -> dict:
    ps.add_note(
        fig,
        ps.figure_note(
            countries=report["countries_out"],
            songs=report["songs"],
            by_exception=report["songs_by_exception"],
            left_out=report["left_out"],
            **note,
        ),
    )
    ps.save_png(fig, path)
    return report


def scatter(countries: pd.DataFrame, name: str, folder: Path, release: str) -> dict:
    """Draw the songs of each country against one macro variable, both in logs."""
    column, concept, file_name = SCATTERS[name]
    no_region = countries["region_name"].isna()
    no_value = ~no_region & ~(countries[column] > 0)
    kept = countries[~no_region & ~no_value]
    left_out = {
        NO_REGION: sorted(countries.loc[no_region, "country_iso3"]),
        f"no {name} in {MACRO_YEAR}": sorted(countries.loc[no_value, "country_iso3"]),
    }
    report = _report(folder / file_name, countries, kept, left_out)
    fit = log_fit(kept[column], kept["songs"])
    report |= fit

    fig = Figure(figsize=ps.SIZE_LARGE, layout="constrained")
    ax = fig.subplots()
    for region, color in ps.REGION_COLORS.items():
        part = kept[kept["region_name"] == region]
        ax.scatter(
            part[column], part["songs"], color=color, marker=ps.REGION_MARKERS[region], label=region
        )
    for row in kept.itertuples():
        ax.annotate(
            row.country_iso3,
            (getattr(row, column), row.songs),
            xytext=(3, 2),
            textcoords="offset points",
            color=ps.POINT_LABEL_COLOR,
            fontsize=ps.POINT_LABEL_FONT_SIZE,
        )
    ends = np.array([kept[column].min(), kept[column].max()], dtype=float)
    ax.plot(ends, np.exp(fit["intercept"]) * ends ** fit["slope"], color=ps.PAPER_TEXT_COLOR)
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.xaxis.set_major_formatter(FuncFormatter(lambda value, _: ps.thousands(value)))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda value, _: ps.thousands(value)))
    source = canonical(concept)
    ax.set_xlabel(f"{name[0].upper()}{name[1:]} in {MACRO_YEAR}, {source.unit} (log scale)")
    ax.set_ylabel("Songs (log scale)")
    ax.legend(loc="best")
    ax.text(
        0.02,
        0.97,
        f"N = {len(kept)}; slope = {fit['slope']:.2f} ({fit['standard_error']:.2f}); "
        f"R$^2$ = {fit['r_squared']:.2f}",
        transform=ax.transAxes,
        va="top",
    )
    note = {
        "data": f"Each point is one country: its eligible songs of all years, and songs with "
        f"no year, against its {name} in {MACRO_YEAR}. The line is a least-squares fit of "
        "log songs on the log of the horizontal variable.",
        "source": f"analysis release {release}; {source.source} ({source.version})",
        "first_year": int(kept["first_year"].min()),
        "last_year": int(kept["last_year"].max()),
        "more": [
            "The standard error of the slope, in parentheses, is robust. With one row for "
            "each country, this is the same as a cluster for each country."
        ],
    }
    return _finish(fig, folder / file_name, report, note)


def decade_bars(decades: pd.DataFrame, column: str, folder: Path, release: str) -> dict:
    """Draw the songs or the artists of each decade as bars stacked by region."""
    dated = decades[decades["decade"].notna()]
    no_region = dated["region_name"].isna()
    kept = dated[~no_region]
    undated = set(decades["country_iso3"]) - set(dated["country_iso3"])
    left_out = {
        NO_REGION: sorted(dated.loc[no_region, "country_iso3"].unique()),
        "no song with a year": sorted(undated),
    }
    report = _report(folder / BARS[column], decades, kept, left_out)
    report["songs_with_no_year"] = int(decades.loc[decades["decade"].isna(), "songs"].sum())

    table = kept.pivot_table(index="decade", columns="region_name", values=column, aggfunc="sum")
    table = table.reindex(columns=list(ps.REGION_COLORS)).fillna(0)
    labels = [
        f"Before {FIRST_DECADE}" if decade < FIRST_DECADE else f"{int(decade)}s"
        for decade in table.index
    ]
    fig = Figure(figsize=ps.SIZE_STANDARD, layout="constrained")
    ax = fig.subplots()
    bottom = np.zeros(len(table))
    for region, color in ps.REGION_COLORS.items():
        ax.bar(labels, table[region], bottom=bottom, color=color, label=region)
        bottom += table[region].to_numpy()
    ax.yaxis.set_major_formatter(FuncFormatter(lambda value, _: ps.thousands(value)))
    ax.set_ylabel(column.capitalize())
    ax.legend(loc="upper left")
    unit = (
        "eligible songs"
        if column == "songs"
        else "artists with an eligible song; an artist counts one time for each country and decade"
    )
    note = {
        "data": f"Each bar is one decade: its {unit}, by World Bank region.",
        "source": f"analysis release {release}; {canonical('World region').source}",
        "first_year": int(kept["first_year"].min()),
        "last_year": int(kept["last_year"].max()),
        "more": [f"{ps.thousands(report['songs_with_no_year'])} songs with no year are left out."],
    }
    return _finish(fig, folder / BARS[column], report, note)


def build(data: Path, folder: Path) -> list[dict]:
    """Write the four figures to `folder` from the newest release; return their row counts."""
    release = paths.latest_analysis_dir(data)
    if release is None:
        raise FileNotFoundError("no complete analysis/<YYYYMMDD>/ folder")
    connection = duckdb.connect()
    countries = country_table(connection, release)
    decades = decade_table(connection, release)
    ps.apply_paper_matplotlib(matplotlib)
    return [
        *(scatter(countries, name, folder, release.name) for name in SCATTERS),
        *(decade_bars(decades, column, folder, release.name) for column in BARS),
    ]
