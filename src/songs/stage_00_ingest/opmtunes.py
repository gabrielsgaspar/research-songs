"""The page reader of the chord site `opmtunes`, for `site_pages.parse_folder`.

A song page is `/songs/<letter>/<slug>.html`. The `h1.song-title` is the title and the
`p.song-artist` link (`/list<letter>.html#<artist slug>`) is the performer. The chord sheet is
`pre.chord-sheet`: chords sit in `span.ch` and section labels in `span.section-label`. The
reader drops both, and the lines that held only chords. The page prints no year and no album.
"""

import re
import sys
from html import unescape

from songs.stage_00_ingest.site_pages import page_tree, song_row

SOURCE = "opmtunes"
BASE = "https://www.opmtunes.com"


def ARTIST_URL(slug: str) -> str:  # noqa: N802
    """Return the artist list entry, `/list<first letter>.html#<slug>`."""
    return f"{BASE}/list{slug[:1]}.html#{slug}"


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
_SONG = re.compile(r"https?://(?:www\.)?opmtunes\.com/songs/[a-z0-9]/([^/?#]+)\.html")
_SHEET = re.compile(r'<pre class="chord-sheet"[^>]*>(.*?)</pre>', re.S)
_CHORD = re.compile(r'<span class="(?:ch|section-label)">.*?</span>', re.S)
_TAG = re.compile(r"<[^>]+>")
_NOTE = re.compile(r"(?:hold|x\d+|\d+x|repeat|rpt)?", re.IGNORECASE)
INSTRUMENTAL: frozenset[str] = frozenset()
TITLE_KINDS: tuple[tuple[str, str], ...] = ()


def song_id(url: str) -> str | None:
    """Return the slug of a song page URL, or None."""
    found = _SONG.fullmatch(url)
    return found[1] if found else None


def lyric_lines(sheet: str) -> list[str]:
    """Return the lyric lines of the sheet html: no chords, no labels, no chord-only lines."""
    lines = []
    for raw in sheet.replace("\r", "").split("\n"):
        had_chord = bool(_CHORD.search(raw))
        line = unescape(_TAG.sub("", _CHORD.sub("", raw)))
        bare = re.sub(r"[\W_]+", " ", line).strip()
        if had_chord and _NOTE.fullmatch(bare):
            continue
        if not bare and line.strip():
            continue
        lines.append(line)
    return lines


def parse_song(html: str, url: str) -> tuple[dict | None, list[tuple], str]:
    """Return the row and the performers (slug, name) of a song page and '', or None, [] and why."""
    sheet = _SHEET.search(html)
    if sheet is None:
        return None, [], "no_lyric_block"
    root = page_tree(html)
    title = root.find("h1", "song-title")
    byline = root.find("p", "song-artist")
    link = byline.find("a") if byline else None
    artists = []
    if link is not None:
        name = link.text()
        slug = link.attrs.get("href", "").partition("#")[2]
        if name and slug:
            artists = [(slug, name)]
    return song_row(
        sys.modules[__name__], url, title.text() if title else "", artists, lyric_lines(sheet[1])
    )
