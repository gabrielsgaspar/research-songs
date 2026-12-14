"""Figures that count songs and artists. They use no model of the topic scores.

`build` reads the newest analysis release and writes eight figures: the songs of each
country against its population, its GDP per capita and its artists, the songs and the
artists of each decade by region, the songs of each decade by region with the share of
each region, the songs of the largest countries, and a map of the songs of each country.
The release holds only eligible songs, so this module leaves out no song by a rule of
its own. Each figure returns its rows: the countries in, the countries out, and the
countries left out for each reason.
"""

import json
from pathlib import Path

import duckdb
import matplotlib
import numpy as np
import pandas as pd
from matplotlib.cm import ScalarMappable
from matplotlib.collections import PatchCollection
from matplotlib.colors import LinearSegmentedColormap, LogNorm
from matplotlib.figure import Figure
from matplotlib.patches import PathPatch
from matplotlib.path import Path as Outline
from matplotlib.ticker import FuncFormatter

from songs.common import paths
from songs.common import plot_style as ps
from songs.common.data_sources import canonical
from songs.stage_50_analysis.coefficient_plots import legend_below_figure
from songs.stage_50_analysis.sample_tiers import split_sample

MACRO_YEAR = 2010
FIRST_DECADE = 1950
NO_REGION = "no region"
TOP_COUNTRIES = 25

# Variable of the scatter: column of the country table, concept in data_sources.toml, figure.
# The artists come from the release, so they have no concept and no macro year.
SCATTERS = {
    "population": ("population_total", "Population", "songs_and_population"),
    "GDP per capita": ("gdp_per_capita", "GDP per capita", "songs_and_gdp_per_capita"),
    "artists": ("artists", None, "songs_and_artists"),
}
# Column of the decade table: figure.
BARS = {"songs": "songs_by_decade_and_region", "artists": "artists_by_decade_and_region"}
SHARES = "songs_by_region_shares_and_totals"
LARGEST = "songs_of_largest_countries"
MAP = "songs_map"
SHAPES = "Country shapes"
NO_SHAPE = "no shape on the map"
# Code of the shape file for a country with no ISO3 code in it: the code of the project.
SHAPE_CODES = {"KOS": "XKX"}


def country_table(connection: duckdb.DuckDBPyConnection, release: Path) -> pd.DataFrame:
    """Return one row per country with songs: its counts, its region and the macro year."""
    return connection.execute(
        """
        SELECT country_iso3, songs, artists, by_exception, first_year, last_year,
               region_name, population_total, gdp_per_capita
        FROM (
            SELECT country_iso3, count(*) AS songs, count(DISTINCT artist_id) AS artists,
                   count(*) FILTER (by_exception) AS by_exception,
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


def world_shapes(data: Path) -> list[tuple[str, Outline]]:
    """Return the code and the outline of each part of each country of the shape file.

    The file is the newest download of the source of `SHAPES`. A part is one polygon,
    with its holes. Longitude is x and latitude is y.
    """
    source = canonical(SHAPES)
    folder = paths.latest_raw_dir(data, source.id)
    if folder is None:
        raise FileNotFoundError(f"no complete raw/{source.id}/<YYYYMMDD>/ folder")
    (file,) = folder.glob("*.geojson")
    shapes = []
    for feature in json.loads(file.read_text(encoding="utf-8"))["features"]:
        code = feature["properties"]["ISO_A3_EH"]
        if code == "-99":
            code = feature["properties"]["ADM0_A3"]
        geometry = feature["geometry"]
        polygons = geometry["coordinates"]
        for rings in polygons if geometry["type"] == "MultiPolygon" else [polygons]:
            outline = Outline.make_compound_path(*(Outline(ring) for ring in rings))
            shapes.append((SHAPE_CODES.get(code, code), outline))
    return shapes


def _sample(frame: pd.DataFrame, kept: pd.DataFrame, left_out: dict) -> dict:
    """Return the sample of a figure, with the keys of `ps.SAMPLE_KEYS`."""
    return {
        "countries": int(kept["country_iso3"].nunique()),
        "first_year": int(kept["first_year"].min()),
        "last_year": int(kept["last_year"].max()),
        "songs": int(kept["songs"].sum()),
        "by_exception": int(kept["by_exception"].sum()),
        "left_out": left_out,
    }


def _report(name: str, frame: pd.DataFrame, sample: dict) -> dict:
    return {
        "figure": name,
        "countries_in": int(frame["country_iso3"].nunique()),
        "countries_out": sample["countries"],
        "left_out": sample["left_out"],
        "songs": sample["songs"],
        "songs_by_exception": sample["by_exception"],
    }


def scatter(countries: pd.DataFrame, variable: str, folder: Path, release: str) -> dict:
    """Draw the songs of each country against one variable of `SCATTERS`, both in logs."""
    column, concept, name = SCATTERS[variable]
    reasons = {NO_REGION: countries["region_name"].isna()}
    if concept:
        reasons[f"no {variable} in {MACRO_YEAR}"] = ~(countries[column] > 0)
    kept, left_out = split_sample(countries, reasons)
    sample = _sample(countries, kept, left_out)
    fit = log_fit(kept[column], kept["songs"])

    fig = Figure(figsize=ps.SIZE_LARGE, layout="constrained")
    ax = fig.subplots()
    for region, color in ps.REGION_COLORS.items():
        part = kept[kept["region_name"] == region]
        ax.scatter(part[column], part["songs"], color=color, marker=ps.REGION_MARKER, label=region)
    for code, x, y in zip(kept["country_iso3"], kept[column], kept["songs"], strict=True):
        ax.annotate(
            code,
            (x, y),
            xytext=(3, 2),
            textcoords="offset points",
            color=ps.POINT_LABEL_COLOR,
            fontsize=ps.POINT_LABEL_FONT_SIZE,
        )
    ends = np.array([kept[column].min(), kept[column].max()], dtype=float)
    ax.plot(ends, np.exp(fit["intercept"]) * ends ** fit["slope"], color=ps.PAPER_TEXT_COLOR)
    ps.log_axes(ax, x=True, y=True)
    source = canonical(concept or "World region")
    against = (
        f"{variable} in {MACRO_YEAR} ({source.unit})"
        if concept
        else f"{variable} with an eligible song"
    )
    ax.set_xlabel(f"Log {variable}")
    ax.set_ylabel("Log songs")
    ax.text(
        0.02,
        0.97,
        f"N = {len(kept)}; slope = {fit['slope']:.2f} ({fit['standard_error']:.2f}); "
        f"R$^2$ = {fit['r_squared']:.2f}",
        transform=ax.transAxes,
        va="top",
    )
    ps.legend_below(ax)
    ps.save_figure(
        fig,
        folder,
        name,
        data=f"Each point is one country: its eligible songs of all years, and songs with "
        f"no year, against its {against}. Both axes have a "
        f"log scale. The line is a least-squares fit of log songs on log {variable}. The plot "
        "gives the number of countries, the slope with its standard error in parentheses, "
        "and R squared.",
        source=f"analysis release {release}; {source.source} ({source.version})",
        sample=sample,
        values={
            "x": f"Log {variable}",
            **({"x_year": MACRO_YEAR, "x_unit": source.unit} if concept else {}),
            "y": "Log songs",
            "points": kept[["country_iso3", "region_name", column, "songs"]],
            "fit": fit,
        },
        more=[
            "The standard error is robust. With one row for each country, this is the same "
            "as a cluster for each country."
        ],
    )
    return _report(name, countries, sample) | fit


def decade_bars(
    decades: pd.DataFrame, column: str, folder: Path, release: str, *, shares: bool = False
) -> dict:
    """Draw the songs or the artists of each decade as bars stacked by region.

    `shares` adds a panel on the left: the share of each region in the decade.
    """
    kept, left_out = split_sample(
        decades,
        {"no song with a year": decades["decade"].isna(), NO_REGION: decades["region_name"].isna()},
    )
    sample = _sample(decades, kept, left_out)
    no_year = int(decades.loc[decades["decade"].isna(), "songs"].sum())

    table = kept.pivot_table(index="decade", columns="region_name", values=column, aggfunc="sum")
    table = table.reindex(columns=list(ps.REGION_COLORS)).fillna(0)
    table.index = [
        f"Before {FIRST_DECADE}" if decade < FIRST_DECADE else f"{int(decade)}s"
        for decade in table.index
    ]
    name = SHARES if shares else BARS[column]
    share = table.div(table.sum(axis=1), axis=0)
    panels = {f"% of the {column} of the decade": (share, ps.percent)} if shares else {}
    panels[column.capitalize()] = (table, ps.thousands)
    fig = Figure(figsize=ps.SIZE_WIDE if shares else ps.SIZE_STANDARD, layout="constrained")
    axes = fig.subplots(1, len(panels), squeeze=False)[0]
    for ax, (label, (frame, text)) in zip(axes, panels.items(), strict=True):
        bottom = np.zeros(len(frame))
        for region, color in ps.REGION_COLORS.items():
            ax.bar(frame.index, frame[region], bottom=bottom, color=color, label=region)
            bottom += frame[region].to_numpy()
        ax.yaxis.set_major_formatter(FuncFormatter(lambda value, _, text=text: text(value)))
        ax.set_ylabel(label)
    unit = (
        "eligible songs"
        if column == "songs"
        else "artists with an eligible song; an artist counts one time for each country and decade"
    )
    legend_below_figure(axes)
    ps.save_figure(
        fig,
        folder,
        name,
        data=f"Each bar is one decade. Left: the share of each World Bank region in its {unit}. "
        f"Right: its {unit}, by region."
        if shares
        else f"Each bar is one decade: its {unit}, by World Bank region.",
        source=f"analysis release {release}; {canonical('World region').source}",
        sample=sample,
        values={
            "y": column.capitalize(),
            "bars": table.rename_axis("decade").reset_index(),
            **({"shares": share.rename_axis("decade").reset_index()} if shares else {}),
            "songs_with_no_year": no_year,
        },
        more=[f"{ps.thousands(no_year)} songs with no year are left out."],
    )
    return _report(name, decades, sample) | {"songs_with_no_year": no_year}


def largest_countries(countries: pd.DataFrame, folder: Path, release: str) -> dict:
    """Draw the songs of the `TOP_COUNTRIES` countries with the most songs, as bars."""
    kept, left_out = split_sample(countries, {NO_REGION: countries["region_name"].isna()})
    sample = _sample(countries, kept, left_out)
    top = kept.nlargest(TOP_COUNTRIES, "songs")
    top = top.assign(share=top["songs"] / sample["songs"], rank=range(len(top)))

    fig = Figure(figsize=ps.SIZE_TALL, layout="constrained")
    ax = fig.subplots()
    for region, color in ps.REGION_COLORS.items():
        part = top[top["region_name"] == region]
        if not part.empty:
            ax.barh(part["rank"], part["songs"], color=color, label=region)
    for rank, songs, share in zip(top["rank"], top["songs"], top["share"], strict=True):
        ax.annotate(
            ps.percent(share), (songs, rank), xytext=(3, 0), textcoords="offset points", va="center"
        )
    ax.set_yticks(top["rank"], top["country_iso3"])
    ax.invert_yaxis()
    ax.xaxis.set_major_formatter(FuncFormatter(lambda value, _: ps.thousands(value)))
    ax.set_xlabel("Songs")
    ax.margins(x=0.08)
    ps.legend_below(ax, columns=2)
    ps.save_figure(
        fig,
        folder,
        LARGEST,
        data=f"Each bar is one of the {len(top)} countries with the most eligible songs, of all "
        "years and with no year. The number at the end of a bar is the share of the country "
        "in the songs of all countries. The color shows the World Bank region.",
        source=f"analysis release {release}; {canonical('World region').source}",
        sample=sample,
        values={
            "x": "Songs",
            "bars": top[["country_iso3", "region_name", "songs", "share"]],
        },
        more=[f"The {len(top)} countries have {ps.percent(top['share'].sum())} of the songs."],
    )
    return _report(LARGEST, countries, sample)


def songs_map(
    countries: pd.DataFrame, shapes: list[tuple[str, Outline]], folder: Path, release: str
) -> dict:
    """Draw a map of the world with the songs of each country as a color, on a log scale."""
    on_map = {code for code, _ in shapes}
    kept, left_out = split_sample(countries, {NO_SHAPE: ~countries["country_iso3"].isin(on_map)})
    sample = _sample(countries, kept, left_out)
    songs = kept.set_index("country_iso3")["songs"]
    norm = LogNorm(1, songs.max())
    colors = LinearSegmentedColormap.from_list(MAP, ps.MAP_SCALE)

    fig = Figure(figsize=ps.SIZE_WIDE, layout="constrained")
    ax = fig.subplots()
    ax.add_collection(
        PatchCollection(
            [PathPatch(outline) for _, outline in shapes],
            facecolor=[
                colors(norm(songs[code])) if code in songs.index else ps.MAP_MISSING
                for code, _ in shapes
            ],
            edgecolor="white",
            linewidth=0.25,
        )
    )
    ax.set_xlim(-180, 180)
    ax.set_ylim(-60, 86)
    ax.set_aspect("equal")
    ax.axis("off")
    bar = fig.colorbar(
        ScalarMappable(norm=norm, cmap=colors), ax=ax, shrink=0.7, pad=0.01, label="Log songs"
    )
    ps.log_axes(bar.ax, y=True)
    bar.outline.set_visible(False)
    source = canonical(SHAPES)
    ps.save_figure(
        fig,
        folder,
        MAP,
        data="The map shows the eligible songs of each country, of all years and with no year, "
        "on a log scale. A gray country has no eligible song.",
        source=f"analysis release {release}; country shapes from {source.source} "
        f"({source.version})",
        sample=sample,
        values={"color": "Log songs", "countries": kept[["country_iso3", "songs"]]},
        more=["The map leaves out Antarctica."],
    )
    return _report(MAP, countries, sample)


def build(data: Path, folder: Path) -> list[dict]:
    """Write the figures to `folder` from the newest release; return their row counts."""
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
        decade_bars(decades, "songs", folder, release.name, shares=True),
        largest_countries(countries, folder, release.name),
        songs_map(countries, world_shapes(data), folder, release.name),
    ]
