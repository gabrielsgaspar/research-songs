"""The one visual style of every paper figure. The rules are in docs/standards/figures.md."""

from __future__ import annotations

import json
import math
import shutil
import subprocess
import warnings
from collections.abc import Iterable, Mapping
from functools import lru_cache
from pathlib import Path
from typing import Any

from songs.stage_30_topics.topic_ids import FAMILY_TOPIC_IDS

PAPER_FONT_FAMILY = "Latin Modern Roman"
FALLBACK_FONT_FAMILY = "STIXGeneral"
PAPER_TEXT_COLOR = "black"
LATIN_MODERN_FILES: tuple[str, ...] = (
    "lmroman10-regular.otf",
    "lmroman10-bold.otf",
    "lmroman10-italic.otf",
    "lmroman10-bolditalic.otf",
)

DPI = 300

# Sizes in inches, width then height.
SIZE_STANDARD: tuple[float, float] = (8.0, 5.0)
SIZE_LARGE: tuple[float, float] = (8.5, 6.0)
SIZE_WIDE: tuple[float, float] = (12.0, 5.0)
SIZE_TALL: tuple[float, float] = (7.0, 8.0)

# One color and one marker per topic family. Seven colors cannot all be told apart,
# so the marker is a second, redundant code.
FAMILY_COLORS: dict[str, str] = {
    "A": "#2a78d6",
    "B": "#eb6834",
    "C": "#1baf7a",
    "D": "#eda100",
    "E": "#e87ba4",
    "F": "#008300",
    "G": "#7a4fa3",
}
FAMILY_MARKERS: dict[str, str] = {
    "A": "o",
    "B": "s",
    "C": "^",
    "D": "D",
    "E": "v",
    "F": "P",
    "G": "X",
}
# A topic shade mixes its family color with black (negative) or white (positive).
SHADE_MIX_RANGE = (-0.40, 0.55)


def topic_shades(color: str, n: int) -> tuple[str, ...]:
    """Return n shades of `color`, dark to light, evenly spaced over SHADE_MIX_RANGE.

    A step below zero mixes that share of black into the color; a step above zero
    mixes that share of white. One shade is the color itself.
    """
    if n == 1:
        return (color,)
    channels = [int(color[i : i + 2], 16) for i in (1, 3, 5)]
    darkest, lightest = SHADE_MIX_RANGE
    shades = []
    for step in range(n):
        mix = darkest + (lightest - darkest) * step / (n - 1)
        target = 255 if mix > 0 else 0
        rgb = [round(value + (target - value) * abs(mix)) for value in channels]
        shades.append("#" + "".join(f"{value:02x}" for value in rgb))
    return tuple(shades)


# One shade of the family color per topic, darkest first in display order.
TOPIC_COLORS: dict[str, str] = {
    topic_id: shade
    for family, topic_ids in FAMILY_TOPIC_IDS.items()
    for topic_id, shade in zip(
        topic_ids, topic_shades(FAMILY_COLORS[family], len(topic_ids)), strict=True
    )
}

CATEGORICAL: tuple[str, ...] = (
    "#2a78d6",
    "#eb6834",
    "#1baf7a",
    "#eda100",
    "#e87ba4",
    "#008300",
)

# One color per World Bank region (`region_name` of the country table), the same in every
# figure. Every region has the same marker.
REGION_COLORS: dict[str, str] = {
    "East Asia & Pacific": "#1f77b4",
    "Europe & Central Asia": "#ff7f0e",
    "Latin America & Caribbean": "#2ca02c",
    "Middle East & North Africa": "#d62728",
    "North America": "#9467bd",
    "South Asia": "#8c564b",
    "Sub-Saharan Africa": "#e377c2",
}
REGION_MARKER = "o"

# A map of a count: the colors from the smallest to the largest count, on a log scale, and
# the color of a country with no count.
MAP_SCALE = ("#c7e9f1", "#7fcdbb", "#41b6c4", "#2c7fb8", "#08306b")
MAP_MISSING = "#d9d9d9"

# Distance from the x-axis to the top of the legend under it.
LEGEND_OFFSET_POINTS = 36

# The ISO3 code next to each point of a scatter with one point for each country.
POINT_LABEL_FONT_SIZE = 6
POINT_LABEL_COLOR = "#8c8c8c"

# A note names the countries left out for a reason up to this number. Above it, the note
# gives the count and the data file of the figure holds the names.
LEFT_OUT_NAMES_LIMIT = 50

# The first sentences of a note that a slide shows have this number of characters or fewer.
SLIDE_NOTE_CHARACTERS = 330

# The keys of the sample of a figure, and the keys of its data file.
SAMPLE_KEYS = ("countries", "first_year", "last_year", "songs", "by_exception", "left_out")
FIGURE_KEYS = ("figure", "note", "source", "sample", "values")

LATEX_ESCAPES = str.maketrans({"&": r"\&", "%": r"\%", "_": r"\_", "#": r"\#", "$": r"\$"})

PAPER_MATPLOTLIB_RCPARAMS: dict[str, Any] = {
    "font.family": PAPER_FONT_FAMILY,
    "font.serif": [PAPER_FONT_FAMILY, "LM Roman 10", "Computer Modern Roman", "DejaVu Serif"],
    "mathtext.fontset": "cm",
    "font.size": 10,
    "axes.titlesize": 11,
    "axes.titleweight": "regular",
    "axes.labelsize": 10,
    "xtick.labelsize": 9,
    "ytick.labelsize": 9,
    "legend.fontsize": 9,
    "legend.frameon": False,
    "text.color": PAPER_TEXT_COLOR,
    "axes.labelcolor": PAPER_TEXT_COLOR,
    "axes.titlecolor": PAPER_TEXT_COLOR,
    "axes.edgecolor": PAPER_TEXT_COLOR,
    "xtick.color": PAPER_TEXT_COLOR,
    "ytick.color": PAPER_TEXT_COLOR,
    "legend.labelcolor": PAPER_TEXT_COLOR,
    "axes.facecolor": "white",
    "figure.facecolor": "white",
    "figure.dpi": DPI,
    "savefig.dpi": DPI,
    "savefig.facecolor": "white",
    "axes.formatter.useoffset": False,
    "axes.formatter.use_mathtext": False,
}


def _installed() -> bool:
    """Return True when matplotlib can find the paper font."""
    from matplotlib import font_manager

    try:
        font_manager.findfont(PAPER_FONT_FAMILY, fallback_to_default=False)
    except ValueError:
        return False
    return True


def _register_from_tex() -> None:
    """Add the Latin Modern files that a TeX installation reports, if there is one."""
    from matplotlib import font_manager

    kpsewhich = shutil.which("kpsewhich")
    if not kpsewhich:
        return
    for filename in LATIN_MODERN_FILES:
        try:
            result = subprocess.run(
                [kpsewhich, filename], check=False, capture_output=True, text=True, timeout=30
            )
        except OSError, subprocess.SubprocessError:
            return
        lines = result.stdout.strip().splitlines()
        if result.returncode == 0 and lines and Path(lines[0]).is_file():
            font_manager.fontManager.addfont(lines[0])


@lru_cache(maxsize=1)
def paper_font_family() -> str:
    """Return Latin Modern Roman when found, else STIX with one warning. Never raises."""
    if not _installed():
        _register_from_tex()
    if _installed():
        return PAPER_FONT_FAMILY
    warnings.warn(
        f"{PAPER_FONT_FAMILY} not found; figures use {FALLBACK_FONT_FAMILY}.",
        stacklevel=2,
    )
    return FALLBACK_FONT_FAMILY


def apply_paper_matplotlib(plt: Any, *, overrides: Mapping[str, Any] | None = None) -> None:
    """Apply the paper style to matplotlib. Call it once before you draw."""
    params = dict(PAPER_MATPLOTLIB_RCPARAMS)
    family = paper_font_family()
    params["font.family"] = family
    params["mathtext.fontset"] = "cm" if family == PAPER_FONT_FAMILY else "stix"
    if overrides:
        params.update(overrides)
    plt.rcParams.update(params)


def thousands(value: float) -> str:
    """Format a number as 1, 100, 1,000, 10,000."""
    return f"{value:,.0f}"


def percent(value: float) -> str:
    """Format a fraction as a whole percent: 0%, 10%, 100%."""
    return f"{round(value * 100)}%"


def figure_note(
    *,
    data: str,
    source: str,
    countries: int,
    first_year: int,
    last_year: int,
    songs: int,
    by_exception: int,
    left_out: Mapping[str, Iterable[str]] | None = None,
    more: Iterable[str] = (),
) -> str:
    """Return the note of a figure: the data, the source, the sample and the countries left out.

    `data` and each item of `more` are full sentences. `left_out` maps a reason to the
    ISO3 codes of the countries left out for it. The caller counts every number from
    the data at run time.
    """
    parts = [
        f"Notes: {data}",
        f"Source: {source}.",
        _sample_sentence(countries, first_year, last_year, songs, by_exception),
    ]
    reasons = {reason: sorted(codes) for reason, codes in (left_out or {}).items()}
    for reason, codes in reasons.items():
        if len(codes) > LEFT_OUT_NAMES_LIMIT:
            parts.append(
                f"Left out, {reason}: {thousands(len(codes))} countries; "
                "the data file of the figure names them."
            )
        elif codes:
            parts.append(f"Left out, {reason} ({thousands(len(codes))}): {', '.join(codes)}.")
    if not any(reasons.values()):
        parts.append("No country is left out.")
    return " ".join([*parts, *more])


def _sample_sentence(
    countries: int, first_year: int, last_year: int, songs: int, by_exception: int
) -> str:
    return (
        f"Sample: {thousands(countries)} countries, {first_year} to {last_year}, "
        f"{thousands(songs)} songs, of which {thousands(by_exception)} entered by exception."
    )


def slide_note(record: Mapping[str, Any]) -> str:
    """Return the short note of a figure for a slide, from the data file of the figure.

    It has the first sentences of the note (what the figure shows, up to
    `SLIDE_NOTE_CHARACTERS`), the sample, and the number of countries left out for
    each reason. The full note names the countries.
    """
    shows = record["note"].split(" Source: ")[0].split(". ")
    text = shows[0]
    for sentence in shows[1:]:
        if len(text) + len(sentence) + 2 > SLIDE_NOTE_CHARACTERS:
            break
        text += ". " + sentence
    sample = record["sample"]
    reasons = [
        f"{reason} ({thousands(len(codes))})"
        for reason, codes in sample["left_out"].items()
        if codes
    ]
    left_out = f"Left out: {'; '.join(reasons)}." if reasons else "No country is left out."
    numbers = {key: sample[key] for key in SAMPLE_KEYS if key != "left_out"}
    return " ".join([text.rstrip(".") + ".", _sample_sentence(**numbers), left_out])


def save_note(path: str | Path, note: str) -> Path:
    """Write the note of the figure at `path` as LaTeX text, to the same name with `.tex`.

    The note is not drawn in the PNG. The paper and the slides put it under the image.
    """
    target = Path(path).with_suffix(".tex")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(note.translate(LATEX_ESCAPES) + "\n", encoding="utf-8", newline="\n")
    return target


def legend_below(ax: Any, *, columns: int = 4) -> Any:
    """Draw the legend of `ax` under its x-axis, centered and outside the plot area."""
    from matplotlib.transforms import ScaledTranslation

    shift = ScaledTranslation(0, -LEGEND_OFFSET_POINTS / 72, ax.figure.dpi_scale_trans)
    return ax.legend(
        loc="upper center",
        bbox_to_anchor=(0.5, 0),
        bbox_transform=ax.transAxes + shift,
        ncol=columns,
    )


def log_axes(ax: Any, *, x: bool = False, y: bool = False) -> None:
    """Give the x-axis, the y-axis or both a log scale with a tick only at each number shown."""
    from matplotlib.ticker import FuncFormatter, NullLocator

    for axis, wanted, set_scale in ((ax.xaxis, x, ax.set_xscale), (ax.yaxis, y, ax.set_yscale)):
        if wanted:
            set_scale("log")
            axis.set_minor_locator(NullLocator())
            axis.set_major_formatter(FuncFormatter(lambda value, _: thousands(value)))


def _plain(value: Any) -> Any:
    """Return `value` in JSON types: a table as records, a numpy number as a number, NaN as null."""
    if hasattr(value, "to_json"):
        return json.loads(value.to_json(orient="records" if hasattr(value, "columns") else "index"))
    if isinstance(value, Mapping):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [_plain(item) for item in value]
    if hasattr(value, "tolist"):
        return _plain(value.tolist())
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def save_figure(
    fig: Any,
    folder: str | Path,
    name: str,
    *,
    data: str,
    source: str,
    sample: Mapping[str, Any],
    values: Mapping[str, Any],
    more: Iterable[str] = (),
) -> Path:
    """Write the folder of one figure: `<name>.png`, `<name>.tex` (the note) and `<name>.json`.

    `sample` has the keys of `SAMPLE_KEYS`, which are the arguments of `figure_note`.
    `values` holds every number that the figure shows: the points, lines or bars, the
    axis labels and the statistics. The data file has the keys of `FIGURE_KEYS`, so a
    reader can quote a number of the figure and does not run the code again.
    """
    if set(sample) != set(SAMPLE_KEYS):
        raise ValueError(f"the sample of a figure has the keys {SAMPLE_KEYS}; got {sorted(sample)}")
    more = list(more)
    note = figure_note(data=data, source=source, more=more, **sample)
    path = save_png(fig, Path(folder) / name / f"{name}.png")
    save_note(path, note)
    record = dict(zip(FIGURE_KEYS, (name, note, source, sample, values), strict=True))
    text = json.dumps(_plain(record), indent=1, allow_nan=False, ensure_ascii=False)
    path.with_suffix(".json").write_text(text + "\n", encoding="utf-8", newline="\n")
    return path.parent


def save_png(fig: Any, path: str | Path) -> Path:
    """Save a figure as PNG at DPI with a white background. Refuse any other suffix."""
    target = Path(path)
    if target.suffix.lower() != ".png":
        raise ValueError(f"Figures are PNG only; got {target.suffix or 'no suffix'}: {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(target, dpi=DPI, facecolor="white", bbox_inches="tight")
    return target
