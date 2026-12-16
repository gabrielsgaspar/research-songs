"""The list of exhibits (`exhibits/exhibits.csv`) and the copy of the presentation figures."""

import csv
import json
import shutil
from pathlib import Path

from songs.common.paths import resolve_project_root
from songs.common.plot_style import save_note, slide_note

EXHIBITS_FILE = Path("exhibits") / "exhibits.csv"
COLUMNS = ("file", "command", "document")
PRESENTATION = "presentation"
# The documents whose exhibits the slides read.
PRESENTATION_DOCUMENTS = frozenset({PRESENTATION, "validation presentation"})
# The files of the folder of a figure: the image, its note and its data. Each has the folder name.
FIGURE_SUFFIXES = (".png", ".tex", ".json")
# The short note for a slide, which the copy writes beside the three files.
SLIDE_NOTE_SUFFIX = "_slide.tex"


def load_exhibits(root: Path | None = None) -> list[dict[str, str]]:
    """Return the rows of the list of exhibits. `file` is relative to `exhibits/`."""
    path = resolve_project_root(root) / EXHIBITS_FILE
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        rows = list(reader)
    if tuple(reader.fieldnames or ()) != COLUMNS:
        raise ValueError(f"{EXHIBITS_FILE.as_posix()} must have the columns {COLUMNS}")
    return rows


def add_exhibits(rows: list[dict[str, str]], root: Path | None = None) -> int:
    """Add to the list each row whose file it does not hold yet; return the rows added.

    A command that writes exhibits adds their rows with this function, so the list and
    the folders agree once the command has run.
    """
    root = resolve_project_root(root)
    known = {row["file"] for row in load_exhibits(root)}
    new = [row for row in rows if row["file"] not in known]
    with (root / EXHIBITS_FILE).open("a", encoding="utf-8", newline="") as handle:
        csv.DictWriter(handle, COLUMNS, lineterminator="\n").writerows(new)
    return len(new)


def copy_to_presentation(target: Path, root: Path | None = None) -> list[Path]:
    """Copy the folder of each figure of a presentation into `target`, with the same name.

    A folder that `target` holds already under that name gets the new files. The copy
    also writes `<name>_slide.tex`, the short note for a slide, from the data file. A
    table of a presentation goes to the folder `tables` beside `target`. The copy touches
    no other file.
    """
    root = resolve_project_root(root)
    copies = []
    for row in load_exhibits(root):
        source = root / "exhibits" / row["file"]
        if row["document"] not in PRESENTATION_DOCUMENTS:
            continue
        if source.is_file():
            (target.parent / "tables").mkdir(parents=True, exist_ok=True)
            copies.append(Path(shutil.copy2(source, target.parent / "tables" / source.name)))
        elif source.is_dir():
            copy = Path(shutil.copytree(source, target / source.name, dirs_exist_ok=True))
            data = copy / f"{copy.name}.json"
            if data.is_file():
                record = json.loads(data.read_text(encoding="utf-8"))
                save_note(copy / f"{copy.name}{SLIDE_NOTE_SUFFIX}", slide_note(record))
            copies.append(copy)
    return copies
