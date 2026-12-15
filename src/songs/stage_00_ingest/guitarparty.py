"""The page reader of the chord site `guitarparty`, for `site_pages.parse_folder`.

The crawl saved the JSON of the site API, `/api/v<N>/core/songs/<id>/`, and the HTML song
pages `/songs/<slug>/`. The reader uses the JSON only: the HTML pages hold the same songs
with the lyric split into chord markup. The JSON `song` is a chord sheet with chords in
brackets (`[C]`, `[C/G]`, `[]`). `authors` lists each credit with `authorship_type`:
`cover` is the performer, `lyrics` and `melody` are the writers. A song with no `cover`
credit has no performer and gives no row. The page prints no year and no album. A title
that ends in the performer name in brackets (`Kveðja (Elín Hall)`) loses that suffix.
"""

import json
import re
import sys

from songs.stage_00_ingest.dump_match import name_key
from songs.stage_00_ingest.site_pages import song_row

SOURCE = "guitarparty"
BASE = "https://www.guitarparty.com"
ARTIST_URL = BASE + "/artists/{}"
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
_SONG = re.compile(r"https?://(?:www\.)?guitarparty\.com/api/v\d+/core/songs/(\d+)/?")
_CHORD = re.compile(r"\[(?:[A-Ha-h][^\]\s]{0,8})?\]")
_SUFFIX = re.compile(r"\s*\(([^()]+)\)\s*$")
INSTRUMENTAL: frozenset[str] = frozenset()
TITLE_KINDS: tuple[tuple[str, str], ...] = ()


def song_id(url: str) -> str | None:
    """Return the song id of an API song URL, or None."""
    found = _SONG.fullmatch(url)
    return found[1] if found else None


def lyric_lines(sheet: str) -> list[str]:
    """Return the lyric lines of a sheet: chords removed, lines that held only chords dropped."""
    lines = []
    for raw in sheet.replace("\r", "").split("\n"):
        line = _CHORD.sub("", raw)
        if line.strip() or not _CHORD.search(raw):
            lines.append(line)
    return lines


def parse_song(text: str, url: str) -> tuple[dict | None, list[tuple[str, str]], str]:
    """Return the row and the performers (slug, name) of a song JSON and '', or None, [] and why."""
    try:
        song = json.loads(text)
    except ValueError:
        return None, [], "no_json"
    if not isinstance(song, dict) or not isinstance(song.get("song"), str):
        return None, [], "no_lyric_block"
    performers = [
        (credit["author"]["slug"], " ".join(credit["author"]["name"].split()))
        for credit in song.get("authors") or []
        if credit.get("authorship_type") == "cover" and credit["author"].get("slug")
    ]
    title = str(song.get("title") or "")
    suffix = _SUFFIX.search(title)
    if suffix and name_key(suffix[1]) in {name_key(name) for _, name in performers}:
        title = title[: suffix.start()]
    row, artists, reason = song_row(
        sys.modules[__name__], url, title, performers, lyric_lines(song["song"])
    )
    if reason == "no_artist":
        reason = "no_performer"
    return row, artists, reason
