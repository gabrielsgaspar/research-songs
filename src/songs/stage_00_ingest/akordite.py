"""The page reader of the Bulgarian chord and lyric site `akordite`.

A song page is `index.php?option=com_chordbase&Itemid=26&task=viewSong&song_id=<n>`.
The header block holds the title (`h2`) and the line "Изпълнител: <performer>". The
text is a `pre` block of lines; chords are in square brackets and are removed, and the
line "Изпратил: <user>" is dropped. The page prints no album and no release year.

The site has about 2,000 songs and asks for a crawl delay of 10 seconds in `robots.txt`.
The seeds are the song pages of roster artists, read from the seed list of the staging
folder (`seed_file`).
"""

import re
import sys
from urllib.parse import parse_qs, urlsplit

from songs.stage_00_ingest import seed_file
from songs.stage_00_ingest.site_pages import plain_text, song_row

SOURCE = "akordite"
BASE = "https://akordite.com"
SONG_URL = BASE + "/index.php?option=com_chordbase&Itemid=26&task=viewSong&song_id={}"
ARTIST_URL = None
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
SEEDS = seed_file.read_seeds(SOURCE)
_HEADER = re.compile(r'<div id="SongHeader">\s*<h2[^>]*>(.*?)</h2>(.*?)</div>', re.S)
_PERFORMER = re.compile(r"Изпълнител:\s*([^<\n]+)")
_TEXT = re.compile(r'<div class="Song"><pre>(.*?)</pre>', re.S)
_CHORD = re.compile(r"\[[^\]\n]*\]")
_SENDER = re.compile(r"^Изпратил:")


def song_id(url: str) -> str | None:
    """Return the song number of a song page URL, or None."""
    parts = urlsplit(url)
    if parts.hostname not in ("akordite.com", "www.akordite.com") or not parts.path.endswith(
        "index.php"
    ):
        return None
    query = parse_qs(parts.query)
    number = query.get("song_id", [""])[0]
    if query.get("task") != ["viewSong"] or not number.isdigit() or "key" in query:
        return None
    return number


def crawl_section(url: str) -> str:
    """Each song is its own section: a timeout on one page does not skip the others."""
    return song_id(url) or ""


def is_artist_page(url: str) -> bool:
    """The site has no artist pages."""
    return False


def is_listing(url: str) -> bool:
    """The crawl reads the seeded song pages only."""
    return False


def canonicalize(url: str) -> str | None:
    """Return the standard URL of a song page, or None."""
    number = song_id(url)
    return SONG_URL.format(number) if number else None


def crawl_urls(html: str, page_url: str) -> list[str]:
    """A song page links to no other song that the crawl needs."""
    return []


def parse_song(html: str, url: str) -> tuple[dict | None, list[tuple[None, str]], str]:
    """Return the row and the performer of a song page, or None, [] and the reason."""
    if song_id(url) is None:
        return None, [], "not_song_page"
    header = _HEADER.search(html)
    text = _TEXT.search(html)
    if header is None or text is None:
        return None, [], "no_lyric_block"
    performer = _PERFORMER.search(header[2])
    if performer is None:
        return None, [], "no_artist"
    lines = [
        _CHORD.sub("", line)
        for line in plain_text(text[1]).splitlines()
        if not _SENDER.match(line.strip())
    ]
    return song_row(
        sys.modules[__name__],
        url,
        plain_text(header[1]),
        [(None, plain_text(performer[1]))],
        lines,
        language_label="bg",
    )
