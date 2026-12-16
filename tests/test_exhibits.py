"""The list of exhibits and the copy for the presentation."""

import json
from pathlib import Path

from songs.common import exhibits
from songs.common import plot_style as ps

ROOT = Path(__file__).resolve().parents[1]


def test_the_list_and_the_folders_agree():
    listed = {row["file"] for row in exhibits.load_exhibits(ROOT)}
    assert len(listed) == len(exhibits.load_exhibits(ROOT))
    on_disk = {
        path.relative_to(ROOT / "exhibits").as_posix()
        for folder in ("figures", "tables")
        for path in (ROOT / "exhibits" / folder).glob("*")
    }
    assert listed == on_disk


def test_each_figure_folder_holds_the_image_the_note_and_the_data():
    for folder in sorted((ROOT / "exhibits" / "figures").iterdir()):
        names = sorted(path.name for path in folder.iterdir())
        assert names == sorted(folder.name + suffix for suffix in exhibits.FIGURE_SUFFIXES)
        record = json.loads((folder / f"{folder.name}.json").read_text(encoding="utf-8"))
        assert tuple(record) == ps.FIGURE_KEYS
        assert set(record["sample"]) == set(ps.SAMPLE_KEYS)
        assert record["figure"] == folder.name
        assert record["values"]


def test_each_presentation_figure_fits_the_path_limit_of_overleaf():
    # Overleaf refused a push with 162-character paths ("invalid project") and holds 148.
    for row in exhibits.load_exhibits(ROOT):
        if row["document"] in exhibits.PRESENTATION_DOCUMENTS:
            name = Path(row["file"]).name
            path = f"00_resources/figures/{name}/{name}{exhibits.SLIDE_NOTE_SUFFIX}"
            assert len(path) <= 150, path


def test_copy_takes_the_presentation_folders_and_touches_no_other_file(tmp_path):
    for name in ("a", "b", "v"):
        (tmp_path / "exhibits" / "figures" / name).mkdir(parents=True)
        (tmp_path / "exhibits" / "figures" / name / f"{name}.png").write_bytes(name.encode())
    (tmp_path / "exhibits" / "tables").mkdir()
    (tmp_path / "exhibits" / "tables" / "t.tex").write_bytes(b"table")
    (tmp_path / "pyproject.toml").write_text("", encoding="utf-8")
    (tmp_path / exhibits.EXHIBITS_FILE).write_text(
        "file,command,document\nfigures/a,invented,presentation\nfigures/b,invented,paper\n"
        "figures/v,invented,validation presentation\n"
        "tables/t.tex,invented,validation presentation\n",
        encoding="utf-8",
    )
    target = tmp_path / "overleaf" / "figures"
    (target / "a").mkdir(parents=True)
    (target / "a" / "a.png").write_bytes(b"old")
    (target / "other.txt").write_bytes(b"keep")
    record = {
        "note": "Notes: Each point is one country. The line is a fit. Source: Invented.",
        "sample": {
            "countries": 2,
            "first_year": 1990,
            "last_year": 2000,
            "songs": 1234,
            "by_exception": 1,
            "left_out": {"no region": ["ZZZ"], "no GDP": []},
        },
    }
    for name in ("a", "v"):
        (tmp_path / "exhibits" / "figures" / name / f"{name}.json").write_text(
            json.dumps(record), encoding="utf-8"
        )
    assert exhibits.copy_to_presentation(target, tmp_path) == [
        target / "a",
        target / "v",
        target.parent / "tables" / "t.tex",
    ]
    assert (target / "v" / "v_slide.tex").read_text(encoding="utf-8").startswith("Notes:")
    assert (target.parent / "tables" / "t.tex").read_bytes() == b"table"
    assert (target / "a" / "a.png").read_bytes() == b"a"
    assert (target / "a" / "a_slide.tex").read_text(encoding="utf-8") == (
        "Notes: Each point is one country. The line is a fit. Sample: 2 countries, 1990 to 2000, "
        "1,234 songs, of which 1 entered by exception. Left out: no region (1).\n"
    )
    assert (target / "other.txt").read_bytes() == b"keep"
    assert not (target / "b").exists()
