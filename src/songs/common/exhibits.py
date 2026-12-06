"""The list of exhibits (`exhibits/exhibits.csv`) and the copy of the presentation figures."""

import csv
import shutil
from pathlib import Path

from songs.common.paths import resolve_project_root

EXHIBITS_FILE = Path("exhibits") / "exhibits.csv"
COLUMNS = ("file", "command", "document")
PRESENTATION = "presentation"
# The files of the folder of a figure: the image, its note and its data. Each has the folder name.
FIGURE_SUFFIXES = (".png", ".tex", ".json")


def load_exhibits(root: Path | None = None) -> list[dict[str, str]]:
    """Return the rows of the list of exhibits. `file` is relative to `exhibits/`."""
    path = resolve_project_root(root) / EXHIBITS_FILE
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        rows = list(reader)
    if tuple(reader.fieldnames or ()) != COLUMNS:
        raise ValueError(f"{EXHIBITS_FILE.as_posix()} must have the columns {COLUMNS}")
    return rows


def copy_to_presentation(target: Path, root: Path | None = None) -> list[Path]:
    """Copy the folder of each presentation figure into `target`, with the same name.

    A folder that `target` holds already under that name gets the new files. The copy
    touches no other file of `target`.
    """
    root = resolve_project_root(root)
    copies = []
    for row in load_exhibits(root):
        source = root / "exhibits" / row["file"]
        if row["document"] == PRESENTATION and source.is_dir():
            copies.append(Path(shutil.copytree(source, target / source.name, dirs_exist_ok=True)))
    return copies
