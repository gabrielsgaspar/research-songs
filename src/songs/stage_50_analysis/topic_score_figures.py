"""The tables and the samples of the topic figures, and the figures that do not show years.

Most figures read one table, `cell_table`: one row per country and year, with the count,
the sum and the sum of squares of each measure of `MEASURES`. A mean and its interval
for any group of countries come from these three numbers, so no figure loads the songs.
The figures of a distribution across songs read `song_table`. Both tables hold the
scored songs with a year in `figure_data.SAMPLE_YEARS`. The release holds only eligible
songs, so this module leaves out no song by a rule of its own.

Every sample has a name in `SAMPLES`. `Run.sample` makes it with
`figure_data.sample_reasons` and `split_sample`, so a sample has the same countries in
every figure. `Run.save` writes the folder of a figure and returns its rows.

The figures here compare songs or groups of years: the breadth of topics across songs,
the highest scores of a song, and the topic scores of the late years against the early
years. `topic_trend_figures` draws the figures by year and builds all of them.
"""

from dataclasses import dataclass
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.ticker import FuncFormatter, MultipleLocator
from matplotlib.transforms import Bbox

from songs.common import plot_style as ps
from songs.common.data_sources import canonical
from songs.stage_30_topics import topic_ids
from songs.stage_50_analysis import figure_data as fd
from songs.stage_50_analysis.sample_tiers import CORE, TOTAL, split_sample

FIRST_YEAR, LAST_YEAR = fd.SAMPLE_YEARS
ERAS = ((1950, 1969), (1970, 1989), (1990, 2009), (2010, 2019))
EARLY, LATE = ERAS[0], ERAS[-1]
SMOOTH_YEARS, SMOOTH_MIN_YEARS = 5, 3
SHARE_SCORE = 10
SONG, COUNTRY = "song", "country"

SPIRITUALITY = "T13"
LOVE = topic_ids.FAMILY_TOPIC_IDS["A"]
LOVE_NARROW = ("T01", "T02")
SELFHOOD = ("T15", "T16", "T17", "T18")

USA, GBR = "USA", "GBR"
HIGH_INCOME = "High income"
MIN_SONGS = (
    f"no country-year with {fd.MIN_SONGS_COUNTRY_YEAR} or more scored songs "
    f"in {FIRST_YEAR} to {LAST_YEAR}"
)
NO_INCOME, NOT_HIGH, HIGH = "no income group", "not a high-income country", "a high-income country"
IS_USA, IS_GBR_USA = "USA is left out by design", "GBR and USA are left out by design"
NOT_USA, NOT_GBR_USA = "not the USA", "not GBR or the USA"
# Name of a sample: its sample of `figure_data`, and the reasons that it adds. `Run.sample`
# applies the reasons in one fixed order.
SAMPLES: dict[str, tuple[str, tuple[str, ...]]] = {
    "Core": (CORE, ()),
    "Extended": (fd.EXTENDED, ()),
    "USA": (CORE, (NOT_USA,)),
    "Core without USA": (CORE, (IS_USA,)),
    "Core without GBR and USA": (CORE, (IS_GBR_USA,)),
    "Core high income without USA": (CORE, (NOT_HIGH, IS_USA)),
    "Core not high income": (CORE, (NO_INCOME, HIGH)),
    "USA and GBR": (fd.EXTENDED, (MIN_SONGS, NOT_GBR_USA)),
    "Total with a region": (TOTAL, (fd.NO_REGION, MIN_SONGS)),
}

LARGEST_CHANGES = 10
LARGEST = "largest changes"
BREADTH_BIN, SCORE_BIN = 0.75, 5
RANK_LABELS = ("Highest score", "Second highest score", "Third highest score")
# Distance in points from a point to its label, for each side that a label can take.
LABEL_SIDES = ((8, 0), (-8, 0), (0, 8), (0, -8), (8, 8), (-8, 8), (8, -8), (-8, -8))
LABEL_DISTANCES = (1, 2, 3, 4, 6, 8, 11, 14)
LABEL_COST, LINE_COST = 10, 3
POINT_REACH = 5


def _mean_sql(topics: tuple[str, ...]) -> str:
    return f"({' + '.join(topics)}) / {len(topics)}"


def _share_sql(topics: tuple[str, ...]) -> str:
    return f"(greatest({', '.join(topics)}) >= {SHARE_SCORE})::DOUBLE"


_TOTAL = " + ".join(topic_ids.TOPIC_IDS)
_LOGS = " + ".join(f"CASE WHEN {t} > 0 THEN {t} * ln({t}) ELSE 0 END" for t in topic_ids.TOPIC_IDS)
# A measure of one song, in SQL. Breadth is the effective number of topics: the exponential
# of the entropy of the scores as shares of their sum. A share measure is 1 when one or
# more of its topics has a score of `SHARE_SCORE` or more.
MEASURES: dict[str, str] = {
    **{topic: topic for topic in topic_ids.TOPIC_IDS},
    "breadth": f"CASE WHEN {_TOTAL} > 0 THEN exp(ln({_TOTAL}) - ({_LOGS}) / ({_TOTAL})) END",
    "love": _mean_sql(LOVE),
    "selfhood": _mean_sql(SELFHOOD),
    "love_narrow_share": _share_sql(LOVE_NARROW),
    "selfhood_share": _share_sql(SELFHOOD),
    **{
        f"family_{family}_share": _share_sql(topics)
        for family, topics in topic_ids.FAMILY_TOPIC_IDS.items()
    },
}
_SONGS = (
    "SELECT country_iso3, year, by_exception, "
    + ", ".join(f"{topic}::DOUBLE AS {topic}" for topic in topic_ids.TOPIC_IDS)
    + " FROM read_parquet(?) WHERE scored AND year BETWEEN ? AND ?"
)


def cell_table(connection: duckdb.DuckDBPyConnection, release: Path) -> pd.DataFrame:
    """Return one row per country and year: its scored songs and the sums of each measure.

    For each measure of `MEASURES` the row has `<measure>_n` (the songs with a value),
    `<measure>_sum` and `<measure>_sq` (the sum of squares). The row also has the groups
    of its country from `figure_data.countries`.
    """
    measures = ", ".join(f"{sql} AS {name}" for name, sql in MEASURES.items())
    sums = ", ".join(
        f"count({name}) AS {name}_n, sum({name}) AS {name}_sum, sum({name} * {name}) AS {name}_sq"
        for name in MEASURES
    )
    cells = connection.execute(
        f"""
        SELECT country_iso3, year, count(*) AS songs,
               count(*) FILTER (by_exception) AS by_exception, {sums}
        FROM (SELECT country_iso3, year, by_exception, {measures} FROM ({_SONGS}))
        GROUP BY country_iso3, year ORDER BY country_iso3, year
        """,
        [str(release / "songs.parquet"), FIRST_YEAR, LAST_YEAR],
    ).df()
    groups = fd.countries(connection, release)[
        [
            "country_iso3",
            "country_name",
            "region_name",
            "world_bank_income_group",
            "analysis_tier",
            "scored_songs",
        ]
    ]
    return cells.merge(groups, on="country_iso3", how="left", validate="many_to_one")


def song_table(
    connection: duckdb.DuckDBPyConnection, release: Path, countries: list[str]
) -> pd.DataFrame:
    """Return one row per scored song of `countries`: year, breadth and three highest scores."""
    return connection.execute(
        f"""
        SELECT year, breadth, top[1] AS top_1, top[2] AS top_2, top[3] AS top_3
        FROM (
            SELECT year, {MEASURES["breadth"]} AS breadth,
                   list_reverse_sort([{", ".join(topic_ids.TOPIC_IDS)}]) AS top
            FROM ({_SONGS}) WHERE country_iso3 IN (SELECT unnest(?))
        )
        """,
        [str(release / "songs.parquet"), FIRST_YEAR, LAST_YEAR, countries],
    ).df()


def yearly(cells: pd.DataFrame, measure: str, weighting: str = SONG) -> pd.DataFrame:
    """Return the mean of `measure` for each year of `cells`, with its 95% interval.

    `song` gives each song the same weight. `country` is the mean of the country means,
    for the country-years with `figure_data.MIN_SONGS_COUNTRY_YEAR` scored songs or more.
    """
    count, total, squares = (cells[f"{measure}_{part}"] for part in ("n", "sum", "sq"))
    if weighting == COUNTRY:
        enough = cells["songs"] >= fd.MIN_SONGS_COUNTRY_YEAR
        means = (total / count)[enough].groupby(cells["year"][enough])
        mean, spread, number = means.mean(), means.std(ddof=1), means.count()
    else:
        sums = pd.DataFrame({"n": count, "sum": total, "sq": squares}).groupby(cells["year"]).sum()
        number, mean = sums["n"], sums["sum"] / sums["n"]
        spread = np.sqrt((sums["sq"] - number * mean**2).clip(lower=0) / (number - 1))
    error = 1.96 * spread / np.sqrt(number)
    return pd.DataFrame({"value": mean, "low": mean - error, "high": mean + error})


def series(cells: pd.DataFrame, measure: str, weighting: str = SONG) -> pd.DataFrame:
    """Return `yearly` for every sample year, as a centered moving average of the years."""
    table = yearly(cells, measure, weighting).reindex(range(FIRST_YEAR, LAST_YEAR + 1))
    smooth = table.rolling(SMOOTH_YEARS, center=True, min_periods=SMOOTH_MIN_YEARS).mean()
    return smooth.rename_axis("year").reset_index()


@dataclass(frozen=True)
class Run:
    """The cell table of one release and the folder of its figures."""

    cells: pd.DataFrame
    folder: Path
    release: str

    def sample(
        self, name: str, *, min_songs: bool = False
    ) -> tuple[pd.DataFrame, dict[str, list[str]]]:
        """Return the cells of the sample `name` and the countries left out for each reason.

        `min_songs` also leaves out the country-years with too few songs, for a figure
        that draws only means of country means.
        """
        base, extra = SAMPLES[name]
        cells = self.cells
        iso3, income = cells["country_iso3"], cells["world_bank_income_group"]
        reasons = {
            fd.NO_REGION: cells["region_name"].isna(),
            MIN_SONGS: cells["songs"] < fd.MIN_SONGS_COUNTRY_YEAR,
            NO_INCOME: income.isna(),
            NOT_HIGH: income != HIGH_INCOME,
            HIGH: income == HIGH_INCOME,
            IS_USA: iso3 == USA,
            IS_GBR_USA: iso3.isin([GBR, USA]),
            NOT_USA: iso3 != USA,
            NOT_GBR_USA: ~iso3.isin([GBR, USA]),
        }
        wanted = {*extra, MIN_SONGS} if min_songs else set(extra)
        return split_sample(
            cells,
            fd.sample_reasons(cells, base)
            | {reason: fails for reason, fails in reasons.items() if reason in wanted},
        )

    def save(
        self,
        fig: Figure,
        name: str,
        kept: pd.DataFrame,
        left_out: dict[str, list[str]],
        *,
        data: str,
        values: dict,
        more: list[str],
        sources: tuple[str, ...] = (),
    ) -> dict:
        """Write the folder of one figure and return its rows."""
        sample = fd.sample_of(kept, left_out, songs="songs", by_exception="by_exception")
        used = [canonical(concept) for concept in sources]
        named = [f"analysis release {self.release}", *(f"{s.source} ({s.version})" for s in used)]
        ps.save_figure(
            fig,
            self.folder,
            name,
            data=data,
            source="; ".join(named),
            sample=sample,
            values=values,
            more=more,
        )
        return {
            "figure": name,
            "countries_in": int(self.cells["country_iso3"].nunique()),
            "countries_out": sample["countries"],
            "left_out": left_out,
            "songs": sample["songs"],
            "songs_by_exception": sample["by_exception"],
        }


def slug(sample: str) -> str:
    """Return the name of a sample as a part of a figure name."""
    return sample.lower().replace(" and ", " ").replace(" ", "_")


def family_label(family: str) -> str:
    return f"{family} {topic_ids.FAMILY_LABELS[family]}"


def sources_of(sample: str) -> tuple[str, ...]:
    """Return the concepts of `data_sources.toml` that the sample reads."""
    return ("Income group",) if {NOT_HIGH, HIGH} & set(SAMPLES[sample][1]) else ()


def percent_axis(axis, step: float) -> None:
    """Write an axis of shares in percent, with a tick at each multiple of `step`."""
    axis.set_major_locator(MultipleLocator(step))
    axis.set_major_formatter(FuncFormatter(lambda value, _: ps.percent(value)))


def years_text(window: tuple[int, int]) -> str:
    return f"{window[0]} to {window[1]}"


def _sample_songs(run: Run, songs: pd.DataFrame, sample: str):
    """Return the cells of `sample`, after a check that `songs` holds exactly its songs."""
    kept, left_out = run.sample(sample)
    if len(songs) != kept["songs"].sum():
        raise ValueError(f"{len(songs)} songs for a sample of {kept['songs'].sum()} songs")
    return kept, left_out


def breadth_distribution(run: Run, songs: pd.DataFrame, sample: str = "Core") -> dict:
    """Draw the density of the effective number of topics across songs, one line per era."""
    kept, left_out = _sample_songs(run, songs, sample)
    edges = np.arange(1, len(topic_ids.TOPIC_IDS) + 1, BREADTH_BIN)
    fig = Figure(figsize=ps.SIZE_STANDARD, layout="constrained")
    ax = fig.subplots()
    bins, eras = [], []
    for window, color in zip(ERAS, ps.CATEGORICAL, strict=False):
        breadth = songs.loc[songs["year"].between(*window), "breadth"].dropna()
        if breadth.empty:
            continue
        density, _ = np.histogram(breadth, bins=edges, density=True)
        ax.plot((edges[:-1] + edges[1:]) / 2, density, color=color, label=years_text(window))
        bins.append(
            pd.DataFrame(
                {
                    "years": years_text(window),
                    "bin_low": edges[:-1],
                    "bin_high": edges[1:],
                    "density": density,
                }
            )
        )
        low, median, high = breadth.quantile([0.1, 0.5, 0.9])
        eras.append(
            {
                "years": years_text(window),
                "songs": len(breadth),
                "p10": low,
                "median": median,
                "p90": high,
            }
        )
    ax.set_xlabel("Effective topics")
    ax.set_ylabel("Density")
    ps.legend_below(ax)
    return run.save(
        fig,
        f"topic_breadth_distribution_{slug(sample)}",
        kept,
        left_out,
        data="Each line is the density of the effective number of topics across the songs of "
        f"one group of years, in the {sample} sample, in bins of {BREADTH_BIN}. The effective "
        "number of topics of a song is the exponential of the entropy of its "
        f"{len(topic_ids.TOPIC_IDS)} topic scores as shares of their sum.",
        values={
            "x": "Effective topics",
            "y": "Density",
            "bins": pd.concat(bins),
            "eras": eras,
        },
        more=[
            "Medians: "
            + "; ".join(f"{era['years']}, {era['median']:.1f} topics" for era in eras)
            + ".",
            f"{ps.thousands(int(songs['breadth'].isna().sum()))} songs with no score above 0 "
            "have no effective number.",
        ],
    )


def top_scores(run: Run, songs: pd.DataFrame, sample: str = "Core") -> dict:
    """Draw the shares of songs by their highest, second and third highest topic score."""
    kept, left_out = _sample_songs(run, songs, sample)
    edges = np.arange(0, 100 + SCORE_BIN, SCORE_BIN)
    width = SCORE_BIN / (len(RANK_LABELS) + 1)
    fig = Figure(figsize=ps.SIZE_STANDARD, layout="constrained")
    ax = fig.subplots()
    bars, means = [], {}
    ranks = zip(RANK_LABELS, ps.CATEGORICAL, strict=False)
    for rank, (label, color) in enumerate(ranks, start=1):
        scores = songs[f"top_{rank}"]
        share = np.histogram(scores, bins=edges)[0] / len(scores)
        ax.bar(edges[:-1] + width * rank, share, width=width, color=color, label=label)
        ax.axvline(scores.mean(), color=color, linestyle="--")
        means[label] = float(scores.mean())
        bars.append(
            pd.DataFrame(
                {"score": label, "bin_low": edges[:-1], "bin_high": edges[1:], "share": share}
            )
        )
    ax.set_xlim(0, 100)
    ax.set_xticks(edges)
    percent_axis(ax.yaxis, 0.05)
    ax.set_xlabel("Topic score")
    ax.set_ylabel("Share of songs")
    ps.legend_below(ax)
    return run.save(
        fig,
        f"top_topic_scores_histogram_{slug(sample)}",
        kept,
        left_out,
        data=f"Each song has {len(topic_ids.TOPIC_IDS)} topic scores from 0 to 100. The bars "
        "show the share of songs by the highest, the second highest and the third highest "
        f"score of the song, in bins of {SCORE_BIN} points, in the {sample} sample. Each bin "
        "has three bars. The last bin includes the score 100.",
        values={"x": "Topic score", "y": "Share of songs", "bars": pd.concat(bars), "means": means},
        more=[
            "The dashed lines are the means: "
            + "; ".join(f"{label.lower()}, {mean:.1f}" for label, mean in means.items())
            + ". Each song has the same weight."
        ],
    )


def _label_points(fig: Figure, ax, table: pd.DataFrame) -> None:
    """Write the label of each emphasized topic at the place that covers the least.

    The places are the sides of the point, near it and farther. A label that is not next
    to its point has a thin line to it. A place costs `LABEL_COST` for each point, text
    or earlier label that the label covers, `LINE_COST` for each that its line crosses,
    and a little for its distance. A label stays inside the plot.
    """
    FigureCanvasAgg(fig)
    fig.draw_without_rendering()
    scale = fig.dpi / 72

    def square(x: float, y: float, half: float) -> Bbox:
        return Bbox.from_extents(x - half, y - half, x + half, y + half)

    centers = ax.transData.transform(table[["early", "late"]].to_numpy())
    taken = [square(x, y, POINT_REACH * scale) for x, y in centers]
    taken += [text.get_window_extent() for text in ax.texts]
    places = [(dx * far, dy * far) for far in LABEL_DISTANCES for dx, dy in LABEL_SIDES]
    rows = table[table["emphasized"]].sort_values("late", ascending=False)
    for row in rows.itertuples():
        point, label = (row.early, row.late), f"{row.topic_id} {row.topic}"
        x, y = ax.transData.transform(point)
        probe = ax.annotate(label, point)
        size = probe.get_window_extent()
        probe.remove()
        tries = []
        for number, (dx, dy) in enumerate(places):
            box = Bbox.from_bounds(
                x + dx * scale - size.width * (0 if dx > 0 else 1 if dx < 0 else 0.5),
                y + dy * scale - size.height * (0 if dy > 0 else 1 if dy < 0 else 0.5),
                size.width,
                size.height,
            )
            if not all(ax.bbox.contains(*corner) for corner in box.get_points()):
                continue
            length = float(np.hypot(dx, dy))
            line = [
                square(x + dx * scale * step / length, y + dy * scale * step / length, scale)
                for step in np.arange(2 * POINT_REACH, length, POINT_REACH)
            ]
            cost = LABEL_COST * sum(box.overlaps(other) for other in taken)
            cost += LINE_COST * sum(part.overlaps(other) for part in line for other in taken)
            tries.append((cost + number / len(places), dx, dy, box, line))
        _, dx, dy, box, line = min(tries, key=lambda place: place[0])
        ax.annotate(
            label,
            point,
            xytext=(dx, dy),
            textcoords="offset points",
            ha="left" if dx > 0 else "right" if dx < 0 else "center",
            va="bottom" if dy > 0 else "top" if dy < 0 else "center",
            arrowprops={"arrowstyle": "-", "linewidth": 0.5, "shrinkB": POINT_REACH}
            if line
            else None,
        )
        taken += [box, *line]


def prevalence(run: Run, sample: str, emphasis: str | None = None) -> dict:
    """Draw the mean score of each topic in the late years against the early years.

    `emphasis` gives a black outline and a label to the `LARGEST_CHANGES` topics with
    the largest absolute change (`LARGEST`), or to the topics of one family (its letter).
    """
    kept, left_out = run.sample(sample)
    in_window = kept["year"].between(*EARLY) | kept["year"].between(*LATE)
    kept, no_window = split_sample(
        kept, {f"no scored song in {years_text(EARLY)} or in {years_text(LATE)}": ~in_window}
    )
    left_out |= no_window
    table = pd.DataFrame(
        {
            "topic_id": topic_ids.TOPIC_IDS,
            "topic": [topic_ids.TOPIC_LABELS[topic] for topic in topic_ids.TOPIC_IDS],
            "family": [topic_ids.FAMILY_BY_TOPIC_ID[topic] for topic in topic_ids.TOPIC_IDS],
        }
    )
    songs = {}
    for name, window in (("early", EARLY), ("late", LATE)):
        rows = kept[kept["year"].between(*window)]
        table[name] = [
            rows[f"{topic}_sum"].sum() / rows[f"{topic}_n"].sum() for topic in topic_ids.TOPIC_IDS
        ]
        songs[name] = int(rows["songs"].sum())
    table["change"] = table["late"] - table["early"]
    if emphasis == LARGEST:
        largest = table["change"].abs().sort_values(ascending=False).index[:LARGEST_CHANGES]
        table["emphasized"] = table.index.isin(largest)
    else:
        table["emphasized"] = table["family"] == emphasis

    fig = Figure(figsize=ps.SIZE_LARGE, layout="constrained")
    ax = fig.subplots()
    limit = 1.05 * float(table[["early", "late"]].max().max())
    ax.plot([0, limit], [0, limit], color=ps.PAPER_TEXT_COLOR, linestyle="--", linewidth=0.8)
    for family, color in ps.FAMILY_COLORS.items():
        part = table[table["family"] == family]
        marker = ps.FAMILY_MARKERS[family]
        plain, bold = part[~part["emphasized"]], part[part["emphasized"]]
        ax.scatter(
            plain["early"], plain["late"], label=family_label(family), color=color, marker=marker
        )
        ax.scatter(
            bold["early"],
            bold["late"],
            s=90,
            edgecolor=ps.PAPER_TEXT_COLOR,
            zorder=3,
            color=color,
            marker=marker,
        )
    for row in table[~table["emphasized"]].itertuples():
        ax.annotate(
            row.topic_id,
            (row.early, row.late),
            xytext=(4, 3),
            textcoords="offset points",
            color=ps.POINT_LABEL_COLOR,
            fontsize=ps.POINT_LABEL_FONT_SIZE,
        )
    ax.set_xlim(0, limit)
    ax.set_ylim(0, limit)
    ax.set_xlabel("Early mean score")
    ax.set_ylabel("Late mean score")
    ps.legend_below(ax, columns=2)
    _label_points(fig, ax, table)
    marked = {
        None: [],
        LARGEST: [
            "The points with a black outline and a label are the "
            f"{LARGEST_CHANGES} topics with the largest absolute change."
        ],
    }.get(
        emphasis,
        [f"The points with a black outline and a label are the topics of family {emphasis}."],
    )
    return run.save(
        fig,
        f"topic_scores_early_and_late_{slug(sample)}"
        + {None: "", LARGEST: "_largest_changes"}.get(emphasis, f"_family_{str(emphasis).lower()}"),
        kept,
        left_out,
        data=f"Each point is one topic: its mean score (0 to 100) over the songs of "
        f"{years_text(LATE)} (late) against its mean score over the songs of {years_text(EARLY)} "
        f"(early), in the sample {sample}. Each song has the same weight. The color and the "
        "marker show the family of the topic. The dashed line marks equal scores.",
        values={
            "x": "Early mean score",
            "x_years": years_text(EARLY),
            "y": "Late mean score",
            "y_years": years_text(LATE),
            "points": table,
            "songs_early": songs["early"],
            "songs_late": songs["late"],
        },
        more=[
            *marked,
            f"The early years have {ps.thousands(songs['early'])} songs and the late years "
            f"have {ps.thousands(songs['late'])} songs. The sample counts only these songs.",
        ],
        sources=sources_of(sample),
    )
