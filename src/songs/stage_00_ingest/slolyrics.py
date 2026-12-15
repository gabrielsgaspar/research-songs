"""The page reader of the lyric site `slolyrics` (slolyrics.com), for `site_pages.parse_folder`.

An artist page is `/<artist>/` and lists the songs of the artist; a song page is
`/<artist>/<song>/`. The artists are listed by first letter under `/izvajalci/<letter>/`. A
song page has `<h1>Artist - Title</h1>`, the performer link, and the text in one `<p>` with
`<br>` between lines. Users post the text, so it may open with a line "Artist - Album (year)"
and carry marks such as "[Refren]:" and link lines; the reader drops them. The page prints no
release year. The reader does not keep the year of the posted header line.

The seed list is `staging/site_crawl/slolyrics/seeds.txt` (the artist pages of the roster
artists, see `seed_file`). Without it the crawl starts at the letter pages.
"""

import re
import sys
from urllib.parse import urlsplit

from songs.stage_00_ingest.seed_file import read_seeds
from songs.stage_00_ingest.site_pages import Element, page_tree, song_row, verse_text

SOURCE = "slolyrics"
BASE = "https://slolyrics.com"
ARTIST_URL = BASE + "/{}/"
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
SEEDS = read_seeds(SOURCE) or tuple(
    f"{BASE}/izvajalci/{letter}/" for letter in "abcdefghijklmnopqrstuvwxyz-"
)
_RESERVED = frozenset(
    {"izvajalci", "iskanje", "dodaj", "kontakt", "povezave", "najnovejse", "najboljse", "rss"}
)
_MARK = re.compile(r"\[[^\]]*\]:?")


def _parts(url: str) -> list[str]:
    return [part for part in urlsplit(url).path.split("/") if part]


def song_id(url: str) -> str | None:
    """Return `<artist>/<song>` of a song page URL, or None."""
    parts = _parts(url)
    if len(parts) == 2 and parts[0] not in _RESERVED and not urlsplit(url).query:
        return "/".join(parts)
    return None


def is_artist_page(url: str) -> bool:
    """Return True for `/<artist>/`."""
    parts = _parts(url)
    return len(parts) == 1 and parts[0] not in _RESERVED


def is_listing(url: str) -> bool:
    """Return True for a letter page or an artist page."""
    parts = _parts(url)
    return is_artist_page(url) or (len(parts) == 2 and parts[0] == "izvajalci")


def _links(html: str, page_url: str) -> list[str]:
    root = page_tree(html)
    box = next((e for e in root.find_all("div") if e.attrs.get("id") == "b"), root)
    return [
        f"{BASE}/{a.attrs['href'].strip('/')}/"
        for a in box.find_all("a")
        if a.attrs.get("href") and not a.attrs["href"].startswith(("http", "#"))
    ]


def crawl_urls(html: str, page_url: str) -> list[str]:
    """Return the artist links of a letter page, or the song links of an artist page."""
    parts = _parts(page_url)
    links = _links(html, page_url)
    if len(parts) == 2 and parts[0] == "izvajalci":
        return [url for url in dict.fromkeys(links) if is_artist_page(url)]
    if is_artist_page(page_url):
        found = (url for url in dict.fromkeys(links) if song_id(url))
        return [url for url in found if _parts(url)[0] == parts[0]]
    return []


def _box(root: Element) -> Element | None:
    return next((e for e in root.find_all("div") if e.attrs.get("id") == "bb"), None)


def parse_song(html: str, url: str) -> tuple[dict | None, list[tuple[str, str]], str]:
    """Return the row and the performer of a song page and '', or None, [] and why."""
    if song_id(url) is None:
        return None, [], "not_song_page"
    box = _box(page_tree(re.sub(r"\s*\n\s*", " ", html)))
    heading = box.find("h1") if box else None
    link = box.find("a") if box else None
    text = next(
        (p for p in (box.find_all("p") if box else []) if "padding" in p.attrs.get("style", "")),
        None,
    )
    if box is None or heading is None or link is None or text is None:
        return None, [], "no_lyric_block"
    name = link.text()
    title = heading.text().removeprefix(f"{name} - ")
    lines = [line.strip() for line in verse_text(text).splitlines()]
    lines = [line for line in lines if not _MARK.fullmatch(line) and "http" not in line]
    if lines and lines[0].startswith(f"{name} - "):
        lines = lines[1:]
    artist = link.attrs.get("href", "").strip("/")
    return song_row(sys.modules[__name__], url, title, [(artist, name)], lines, language_label="sl")
