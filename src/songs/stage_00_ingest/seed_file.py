"""Read the seed list of a live crawl from the staging folder of its source.

A crawl of selected artists needs more seeds than a command line holds. The list
is `staging/site_crawl/<source>/seeds.txt`: one URL for each line, in crawl order.
"""

from pathlib import Path

from songs.common import paths


def read_seeds(source: str, data: Path | None = None) -> tuple[str, ...]:
    """Return the URLs of the seed list of `source`, or () when there is none."""
    try:
        path = (data or paths.data_root()) / "staging" / "site_crawl" / source / "seeds.txt"
    except ValueError, FileNotFoundError:
        return ()
    if not path.is_file():
        return ()
    lines = (line.strip() for line in path.read_text(encoding="utf-8").splitlines())
    return tuple(dict.fromkeys(line for line in lines if line and not line.startswith("#")))
