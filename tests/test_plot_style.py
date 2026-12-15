import ast
import json
import re
import warnings
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pytest

from songs.common import plot_style as ps
from songs.stage_10_clean import world_bank_countries
from songs.stage_30_topics import topic_ids

FIGURES_PAGE = Path(__file__).resolve().parents[1] / "docs" / "standards" / "figures.md"


@pytest.mark.parametrize(
    ("value", "text"), [(1, "1"), (100, "100"), (1000, "1,000"), (1234567, "1,234,567")]
)
def test_thousands(value, text):
    assert ps.thousands(value) == text


@pytest.mark.parametrize(("value", "text"), [(0, "0%"), (0.1, "10%"), (1, "100%"), (0.504, "50%")])
def test_percent(value, text):
    assert ps.percent(value) == text


def test_save_png(tmp_path):
    fig, ax = plt.subplots(figsize=ps.SIZE_STANDARD)
    ax.plot([0, 1], [0, 1])
    target = ps.save_png(fig, tmp_path / "new" / "a.png")
    assert target.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    with pytest.raises(ValueError):
        ps.save_png(fig, tmp_path / "a.pdf")
    plt.close(fig)


def test_font_family_warns_only_on_fallback(monkeypatch):
    monkeypatch.setattr(ps, "_installed", lambda: False)
    monkeypatch.setattr(ps, "_register_from_tex", lambda: None)
    ps.paper_font_family.cache_clear()
    try:
        with pytest.warns(UserWarning, match="not found"):
            assert ps.paper_font_family() == ps.FALLBACK_FONT_FAMILY
        monkeypatch.setattr(ps, "_installed", lambda: True)
        ps.paper_font_family.cache_clear()
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            assert ps.paper_font_family() == ps.PAPER_FONT_FAMILY
    finally:
        ps.paper_font_family.cache_clear()


def test_every_family_has_a_color_and_a_marker():
    families = set(topic_ids.FAMILY_LABELS)
    assert set(ps.FAMILY_COLORS) == families
    assert set(ps.FAMILY_MARKERS) == families
    assert len(set(ps.FAMILY_COLORS.values())) == len(families)
    assert len(set(ps.FAMILY_MARKERS.values())) == len(families)


def test_every_topic_has_a_distinct_shade_of_its_family_color():
    assert set(ps.TOPIC_COLORS) == set(topic_ids.TOPIC_IDS)
    assert len(set(ps.TOPIC_COLORS.values())) == len(topic_ids.TOPIC_IDS)
    for family, ids in topic_ids.FAMILY_TOPIC_IDS.items():
        shades = [ps.TOPIC_COLORS[topic_id] for topic_id in ids]
        assert shades == list(ps.topic_shades(ps.FAMILY_COLORS[family], len(ids)))
        brightness = [sum(int(s[i : i + 2], 16) for i in (1, 3, 5)) for s in shades]
        assert brightness == sorted(brightness)


def test_topic_shades_keep_the_family_color_at_the_ends_of_the_mix():
    assert ps.topic_shades("#2a78d6", 1) == ("#2a78d6",)
    dark, light = ps.topic_shades("#808080", 2)
    assert dark == "#4d4d4d"
    assert light == "#c6c6c6"


def test_rcparams_apply():
    ps.apply_paper_matplotlib(plt, overrides={"font.size": 12})
    assert plt.rcParams["font.size"] == 12
    assert plt.rcParams["savefig.dpi"] == ps.DPI
    assert plt.rcParams["text.color"] == ps.PAPER_TEXT_COLOR
    assert plt.rcParams["font.family"] == [ps.paper_font_family()]
    plt.rcdefaults()


def test_figures_page_matches_module():
    page = FIGURES_PAGE.read_text(encoding="utf-8")
    sizes = [name for name in vars(ps) if name.startswith("SIZE_")]
    assert len(sizes) == 4
    for name in sizes:
        assert f"`{name}`" in page
    for color in (*ps.FAMILY_COLORS.values(), *ps.CATEGORICAL):
        assert color in page
    for topic_id, color in ps.TOPIC_COLORS.items():
        assert f"| {topic_id} | {topic_ids.TOPIC_LABELS[topic_id]} | `{color}` |" in page
    for marker in ps.FAMILY_MARKERS.values():
        assert f"`{marker}`" in page
    assert str(ps.DPI) in page
    for region in ps.REGION_COLORS:
        assert f"| {region} | `{ps.REGION_COLORS[region]}` |" in page
    assert f"`{ps.REGION_MARKER}` (`REGION_MARKER`)" in page
    assert "`legend_below(ax)`" in page
    assert "`save_figure(fig, folder, name, ...)`" in page
    assert "`log_axes(ax, x=True, y=True)`" in page
    for key in (*ps.FIGURE_KEYS, *ps.SAMPLE_KEYS):
        assert f"`{key}`" in page
    assert f"more than {ps.LEFT_OUT_NAMES_LIMIT} countries" in page
    assert f"`{ps.POINT_LABEL_COLOR}` (`POINT_LABEL_COLOR`)" in page
    assert ", ".join(f"`{color}`" for color in ps.MAP_SCALE) in page
    assert f"`{ps.MAP_MISSING}` (`MAP_MISSING`)" in page
    assert f"{ps.POINT_LABEL_FONT_SIZE} pt (`POINT_LABEL_FONT_SIZE`)" in page


def test_every_region_has_a_color():
    assert len(ps.REGION_COLORS) == 7
    assert len(set(ps.REGION_COLORS.values())) == 7
    named = {*world_bank_countries.REGION_SHORT_NAMES.values()}
    named |= {*world_bank_countries.REGION_OVERRIDES.values()}
    assert named <= set(ps.REGION_COLORS)


def test_figure_note_states_the_sample_and_the_countries_left_out():
    note = ps.figure_note(
        data="Each point is one country.",
        source="Invented source",
        countries=120,
        first_year=1950,
        last_year=2019,
        songs=1234567,
        by_exception=12,
        left_out={"no region": ["XKX", "ANT"], "fewer than 100 songs": []},
        more=["Robust standard errors."],
    )
    assert note == (
        "Notes: Each point is one country. Source: Invented source. "
        "Sample: 120 countries, 1950 to 2019, 1,234,567 songs, "
        "of which 12 entered by exception. "
        "Left out, no region (2): ANT, XKX. Robust standard errors."
    )
    kept = ps.figure_note(
        data="A.", source="B", countries=1, first_year=2000, last_year=2001, songs=5, by_exception=0
    )
    assert kept.endswith("No country is left out.")


def test_legend_below_is_under_the_x_axis():
    fig, ax = plt.subplots(figsize=ps.SIZE_STANDARD, layout="constrained")
    ax.plot([0, 1], [0, 1], label="invented")
    ax.set_xlabel("invented")
    legend = ps.legend_below(ax)
    fig.draw_without_rendering()
    assert legend.get_window_extent().y1 < ax.xaxis.label.get_window_extent().y0
    assert legend.get_window_extent().y0 >= 0
    plt.close(fig)


def test_save_note_writes_latex_text_next_to_the_figure(tmp_path):
    target = ps.save_note(tmp_path / "new" / "a.png", "Europe & Central Asia: 50% of song_id.")
    assert target == tmp_path / "new" / "a.tex"
    text = target.read_text(encoding="utf-8")
    assert text == "Europe \\& Central Asia: 50\\% of song\\_id.\n"


def test_a_long_list_of_countries_left_out_goes_to_the_data_file():
    codes = [f"A{number:02d}" for number in range(ps.LEFT_OUT_NAMES_LIMIT + 1)]
    note = ps.figure_note(
        data="A.",
        source="B",
        countries=1,
        first_year=2000,
        last_year=2001,
        songs=5,
        by_exception=0,
        left_out={"under 500 scored songs": codes},
    )
    assert f"Left out, under 500 scored songs: {len(codes)} countries; the data file" in note
    assert "A00" not in note


SAMPLE = {
    "countries": 2,
    "first_year": 1990,
    "last_year": 2000,
    "songs": 10,
    "by_exception": 1,
    "left_out": {"no region": ["ZZZ"]},
}


def test_save_figure_writes_the_png_the_note_and_the_data(tmp_path):
    fig, ax = plt.subplots(figsize=ps.SIZE_STANDARD)
    ax.plot([0, 1], [0, 1])
    points = pd.DataFrame({"country_iso3": ["AAA", "BBB"], "value": [1.5, float("nan")]})
    folder = ps.save_figure(
        fig,
        tmp_path / "figures",
        "a_b",
        data="Each point is one country.",
        source="Invented source",
        sample=SAMPLE,
        values={"x": "Log x", "points": points, "n": np.int64(2), "slope": np.float64(0.5)},
        more=["Robust standard errors."],
    )
    assert folder == tmp_path / "figures" / "a_b"
    assert sorted(path.name for path in folder.iterdir()) == ["a_b.json", "a_b.png", "a_b.tex"]
    record = json.loads((folder / "a_b.json").read_text(encoding="utf-8"))
    assert tuple(record) == ps.FIGURE_KEYS
    assert record["figure"] == "a_b"
    assert record["sample"] == SAMPLE
    assert record["values"]["points"][1] == {"country_iso3": "BBB", "value": None}
    assert record["values"]["n"] == 2
    assert record["values"]["slope"] == 0.5
    assert "Sample: 2 countries, 1990 to 2000, 10 songs" in record["note"]
    assert record["note"].endswith("Left out, no region (1): ZZZ. Robust standard errors.")
    assert (folder / "a_b.tex").read_text(encoding="utf-8") == record["note"] + "\n"
    with pytest.raises(ValueError):
        ps.save_figure(
            fig, tmp_path, "c", data="A.", source="B", sample={"countries": 1}, values={}
        )
    plt.close(fig)


def test_log_axes_tick_only_at_the_numbers_shown():
    fig, ax = plt.subplots(figsize=ps.SIZE_STANDARD)
    ax.plot([1, 100000], [1, 1000])
    ps.log_axes(ax, x=True)
    fig.draw_without_rendering()
    assert (ax.get_xscale(), ax.get_yscale()) == ("log", "linear")
    assert len(ax.xaxis.get_minorticklocs()) == 0
    assert "10,000" in [label.get_text() for label in ax.get_xticklabels()]
    plt.close(fig)


def test_only_the_style_module_sets_a_log_scale():
    source = Path(__file__).resolve().parents[1] / "src"
    found = [
        path.relative_to(source).as_posix()
        for path in source.rglob("*.py")
        if path.name != "plot_style.py"
        and re.search(r"""scale\(\s*["']log""", path.read_text(encoding="utf-8"))
    ]
    assert found == []


def _calls(path: Path, name: str) -> list[int]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return [
        node.lineno
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and name in (getattr(node.func, "attr", None), getattr(node.func, "id", None))
    ]


def test_only_save_figure_calls_save_png():
    source = Path(__file__).resolve().parents[1] / "src"
    found = [
        f"{path.relative_to(source).as_posix()}:{line}"
        for path in sorted(source.rglob("*.py"))
        if path.name != "plot_style.py"
        for line in _calls(path, "save_png")
    ]
    assert found == [], "save a figure with plot_style.save_figure, not save_png"


def test_each_figure_group_calls_apply_paper_matplotlib():
    from songs.cli import FIGURE_GROUPS

    analysis = Path(__file__).resolve().parents[1] / "src" / "songs" / "stage_50_analysis"
    missing = [
        module
        for module in FIGURE_GROUPS.values()
        if not _calls(analysis / f"{module}.py", "apply_paper_matplotlib")
    ]
    assert missing == []
