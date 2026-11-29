"""The page reader of the Indonesian lyric site `kapanlagi`, for `site_pages.parse_folder`.

A song page is `/artis/<artist slug>/<song slug>/`. The first heading with the word
"Lirik" holds the title, and the `og:title` of the page is "Lirik <title> - <artist>".
Each text line is a `span` with the class `lirik-line`; a `br` with the class
`empty-line` ends a stanza. The page prints no release year.

The site lists its Indonesian artists by first letter under `/id/<letter>/`, 24 on a
page. The artists of other countries are under `/en/`, and the reader does not seed
them. An artist page lists the songs of the artist.
"""

import sys
from html.parser import HTMLParser
from string import ascii_lowercase
from urllib.parse import urlsplit

from songs.stage_00_ingest.site_pages import song_row

SOURCE = "kapanlagi"
BASE = "https://lirik.kapanlagi.com"
ARTIST_URL = BASE + "/artis/{}"
COLUMNS = (
    "provider_song_id",
    "song_url",
    "song_name",
    "artist_name",
    "artist_url",
    "lyrics",
    "text_kind",
    "language_label",
    "release_year_raw",
    "retrieved_at_utc",
)
INSTRUMENTAL = frozenset({"instrumental"})
TITLE_KINDS = ()
SEEDS = tuple(f"{BASE}/id/{letter}" for letter in ascii_lowercase)
SKIP_PREFIXES = ("/search", "/en/", "/infeed/", "/game/", "/teen/")
_PREFIX = "lirik "


class _Page(HTMLParser):
    """Read the heading, the `og:title` and the text lines of a song page."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.heading = ""
        self.og_title = ""
        self.lines: list[str] = []
        self._in_heading = False
        self._in_line = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        found = dict(attrs)
        classes = (found.get("class") or "").split()
        if tag == "meta" and found.get("property") == "og:title":
            self.og_title = found.get("content") or ""
        elif tag == "h1" and not self.heading.strip():
            self._in_heading, self.heading = True, ""
        elif tag == "span" and "lirik-line" in classes:
            self._in_line = True
            self.lines.append("")
        elif tag == "br" and "empty-line" in classes and self.lines:
            self.lines.append("")

    def handle_endtag(self, tag: str) -> None:
        if tag == "h1":
            self._in_heading = False
        elif tag == "span":
            self._in_line = False

    def handle_data(self, data: str) -> None:
        if self._in_heading:
            self.heading += data
        elif self._in_line:
            self.lines[-1] += data


def _parts(url: str) -> list[str]:
    return [part for part in urlsplit(url).path.split("/") if part]


def song_id(url: str) -> str | None:
    """Return the song id of a song page URL, or None."""
    parts = _parts(url)
    if len(parts) == 3 and parts[0] == "artis":
        return f"{parts[1]}/{parts[2]}"
    return None


def is_artist_page(url: str) -> bool:
    """Return True for an artist page."""
    parts = _parts(url)
    return len(parts) == 2 and parts[0] == "artis"


def is_listing(url: str) -> bool:
    """Return True for a page of the index of Indonesian artists, or an artist page."""
    parts = _parts(url)
    index = (
        len(parts) in (2, 3)
        and parts[0] == "id"
        and len(parts[1]) == 1
        and (len(parts) == 2 or (parts[2].startswith("index") and parts[2].endswith(".html")))
    )
    return index or is_artist_page(url)


def parse_song(html: str, url: str) -> tuple[dict | None, list[tuple[str, str]], str]:
    """Return the row and the artist (id, name) of a song page and '', or None, [] and why."""
    page = _Page()
    page.feed(html)
    page.close()
    if not page.lines:
        return None, [], "no_lyric_block"
    heading = " ".join(page.heading.split())
    title = heading[len(_PREFIX) :] if heading.lower().startswith(_PREFIX) else heading
    # The og:title is "Lirik <title> - <artist>": the artist is what follows the heading.
    og_title = " ".join(page.og_title.split())
    name = og_title[len(heading) :].removeprefix(" - ") if og_title.startswith(heading) else ""
    artists = [(_parts(url)[1], name)] if name and heading else []
    return song_row(sys.modules[__name__], url, title, artists, page.lines, language_label="id")
