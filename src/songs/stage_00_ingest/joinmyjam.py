"""The page reader of the Hebrew chord site `joinmyjam`, for `site_pages.parse_folder`.

A song page is the API answer `/api/songs/<uuid>`: a JSON with `title`, `artist`, `lyrics`,
`album`, `release_year` and `language`. The JSON has no song address of its own, so the
song URL is the API address that the crawl saved. The performer has no id. The lyric text is
plain lines. An answer that is not a song (a rate-limit message) has no title.
"""

import json
import re
import sys

from songs.stage_00_ingest.site_pages import song_row

SOURCE = "joinmyjam"
BASE = "https://joinmyjam.com"
ARTIST_URL = BASE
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
    "album_name",
)
_SONG = re.compile(
    r"https?://(?:www\.)?joinmyjam\.com/api/songs/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}"
    r"-[0-9a-f]{4}-[0-9a-f]{12})/?",
    re.IGNORECASE,
)
INSTRUMENTAL: frozenset[str] = frozenset()
TITLE_KINDS: tuple[tuple[str, str], ...] = ()


def song_id(url: str) -> str | None:
    """Return the song uuid of an API song URL, or None."""
    found = _SONG.fullmatch(url)
    return found[1] if found else None


def parse_song(text: str, url: str) -> tuple[dict | None, list[tuple[None, str]], str]:
    """Return the row and the performers of a song JSON and '', or None, [] and why."""
    try:
        song = json.loads(text)
    except ValueError:
        return None, [], "no_json"
    if not isinstance(song, dict) or not isinstance(song.get("lyrics"), str):
        return None, [], "no_lyric_block"
    year = song.get("release_year")
    return song_row(
        sys.modules[__name__],
        url,
        str(song.get("title") or ""),
        [(None, str(song.get("artist") or "").strip())] if song.get("artist") else [],
        song["lyrics"].replace("\r", "").split("\n"),
        language_label=song.get("language") or None,
        release_year_raw=str(year) if year else None,
        album_name=" ".join(str(song.get("album") or "").split()) or None,
    )
