"""The list of exhibits (`exhibits/exhibits.csv`) and the copy of the presentation figures."""

import csv
import shutil
from pathlib import Path

from songs.common.paths import resolve_project_root

EXHIBITS_FILE = Path("exhibits") / "exhibits.csv"
COLUMNS = ("file", "command", "document", "name_in_document")
PRESENTATION = "presentation"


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
    """Copy each presentation exhibit to the new folder `target`, with the name the slides use.

    The note of a figure (the `.tex` file with the same name) goes with it. Raise
    FileExistsError when `target` exists: a copy never writes over a file.
    """
    root = resolve_project_root(root)
    rows = [row for row in load_exhibits(root) if row["document"] == PRESENTATION]
    target.mkdir(parents=True)
    copies = []
    for row in rows:
        source, name = root / "exhibits" / row["file"], Path(row["name_in_document"])
        copies.append(Path(shutil.copyfile(source, target / name)))
        if source.with_suffix(".tex").is_file() and source.suffix != ".tex":
            note = target / name.with_suffix(".tex")
            copies.append(Path(shutil.copyfile(source.with_suffix(".tex"), note)))
    return copies
