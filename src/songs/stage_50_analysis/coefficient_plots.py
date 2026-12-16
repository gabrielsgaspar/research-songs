"""Coefficient plots: one row for each topic, one mark for each series, with two intervals.

The regression figures share this drawing, the row of one estimate and the report of
one figure. So every coefficient plot looks the same and holds the same numbers.
"""

from collections.abc import Mapping

import numpy as np
import pandas as pd
from matplotlib.figure import Figure
from matplotlib.transforms import ScaledTranslation, blended_transform_factory

from songs.common import plot_style as ps
from songs.stage_30_topics.topic_ids import TOPIC_LABELS
from songs.stage_50_analysis.regressions import Fit

INTERVALS = "The thick bar is the 90% interval and the thin bar is the 95% interval."
CLUSTERED = "The standard errors have one cluster for each country."
ROBUST = (
    "The standard errors are robust. With one row for each country, this is the same as "
    "a cluster for each country."
)
# The distance between two series of one topic, and the widest distance between the first
# and the last series, in rows. One row is the distance between two topics.
SERIES_STEP = 0.25
SERIES_SPREAD = 0.6
# The legend has one row when its labels have this number of characters or fewer.
LEGEND_ROW_CHARACTERS = 90


def estimate_row(topic: str, series: str, estimate: Mapping[str, float], fit: Fit) -> dict:
    """Return one row of a coefficient plot: the topic, the series, the estimate and its model."""
    return {
        "topic": topic,
        "topic_label": TOPIC_LABELS[topic],
        "series": series,
        **estimate,
        "n": fit.n,
        "clusters": fit.clusters,
        "r_squared": fit.r_squared,
    }


def legend_below_figure(axes: np.ndarray, *, columns: int = 4):
    """Draw the legend of the first axis under the x-axis, in the center of the figure.

    With several panels the layout places the panels first, and then the legend goes
    under them. So the layout leaves no room for the legend between two panels.
    """
    legend = ps.legend_below(axes[0], columns=columns)
    if len(axes) > 1:
        figure = axes[0].figure
        shift = ScaledTranslation(0, -ps.LEGEND_OFFSET_POINTS / 72, figure.dpi_scale_trans)
        across = blended_transform_factory(figure.transFigure, axes[0].transAxes + shift)
        legend.set_bbox_to_anchor((0.5, 0), transform=across)
        legend.set_in_layout(False)
        figure.draw_without_rendering()
        figure.set_layout_engine("none")
        legend.set_in_layout(True)
    return legend


def draw(
    estimates: pd.DataFrame,
    topics: tuple[str, ...],
    x_label: str,
    *,
    panels: str | None = None,
    labels: Mapping[str, str] = TOPIC_LABELS,
) -> Figure:
    """Draw the rows of `estimates`: topics down, the series of each topic as marks with bars.

    `estimates` has the columns of `estimate_row`. `panels` names a column: each of its
    values gets one panel, and the value follows `x_label` under the panel. `labels` gives
    the text of each row; a row that is not a topic needs its own text.
    """
    series = list(dict.fromkeys(estimates["series"]))
    if len(series) > len(ps.CATEGORICAL):
        raise ValueError(f"a panel holds {len(ps.CATEGORICAL)} series at most; got {len(series)}")
    groups = [("", estimates)] if panels is None else list(estimates.groupby(panels, sort=False))
    size = ps.SIZE_STANDARD if len(groups) == 1 else ps.SIZE_WIDE
    fig = Figure(figsize=size, layout="constrained")
    axes = np.atleast_1d(fig.subplots(1, len(groups), sharex=True, sharey=True))
    step = min(SERIES_STEP, SERIES_SPREAD / max(len(series) - 1, 1))
    offsets = (np.arange(len(series)) - (len(series) - 1) / 2) * step
    for ax, (panel, rows) in zip(axes, groups, strict=True):
        ax.axvline(0, color=ps.PAPER_TEXT_COLOR, linewidth=0.6)
        for name, color, offset in zip(series, ps.CATEGORICAL, offsets, strict=False):
            part = rows[rows["series"] == name].set_index("topic").reindex(list(topics))
            y = np.arange(len(topics)) + offset
            ax.hlines(y, part["ci95_low"], part["ci95_high"], color=color, linewidth=1.0)
            ax.hlines(y, part["ci90_low"], part["ci90_high"], color=color, linewidth=3.0)
            ax.plot(part["estimate"], y, "o", color=color, markersize=4, label=name)
        ax.set_xlabel(f"{x_label} {panel}".strip())
    axes[0].set_yticks(np.arange(len(topics)), [labels[topic] for topic in topics])
    axes[0].invert_yaxis()
    legend_below_figure(
        axes, columns=len(series) if sum(map(len, series)) <= LEGEND_ROW_CHARACTERS else 2
    )
    return fig


def report(name: str, frame: pd.DataFrame, sample: Mapping, **more) -> dict:
    """Return the rows of one figure: the countries in, the countries out and the songs."""
    return {
        "figure": name,
        "countries_in": int(frame["country_iso3"].nunique()),
        "countries_out": sample["countries"],
        "left_out": sample["left_out"],
        "songs": sample["songs"],
        "songs_by_exception": sample["by_exception"],
        **more,
    }
