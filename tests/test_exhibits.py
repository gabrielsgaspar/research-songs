"""The list of exhibits and the copy for the presentation."""

from pathlib import Path

import pytest

from songs.common import exhibits

ROOT = Path(__file__).resolve().parents[1]


def test_the_list_and_the_folders_agree():
    listed = {row["file"] for row in exhibits.load_exhibits(ROOT)}
    assert len(listed) == len(exhibits.load_exhibits(ROOT))
    on_disk = {
        path.relative_to(ROOT / "exhibits").as_posix()
        for folder in ("figures", "tables")
        for path in (ROOT / "exhibits" / folder).glob("*")
    }
    notes = {name for name in on_disk if name.startswith("figures/") and name.endswith(".tex")}
    assert listed == on_disk - notes
    assert notes == {name[:-4] + ".tex" for name in listed if name.startswith("figures/")}


def test_copy_uses_the_presentation_names_and_never_writes_over(tmp_path):
    (tmp_path / "exhibits" / "figures").mkdir(parents=True)
    (tmp_path / "pyproject.toml").write_text("", encoding="utf-8")
    (tmp_path / "exhibits" / "figures" / "a.png").write_bytes(b"a")
    (tmp_path / "exhibits" / "figures" / "a.tex").write_bytes(b"note")
    (tmp_path / "exhibits" / "figures" / "b.png").write_bytes(b"b")
    (tmp_path / exhibits.EXHIBITS_FILE).write_text(
        "file,command,document,name_in_document\n"
        "figures/a.png,invented,presentation,old_name.png\n"
        "figures/b.png,invented,paper,other.png\n",
        encoding="utf-8",
    )
    target = tmp_path / "overleaf" / "new"
    copies = exhibits.copy_to_presentation(target, tmp_path)
    assert copies == [target / "old_name.png", target / "old_name.tex"]
    assert (target / "old_name.png").read_bytes() == b"a"
    assert (target / "old_name.tex").read_bytes() == b"note"
    with pytest.raises(FileExistsError):
        exhibits.copy_to_presentation(target, tmp_path)
