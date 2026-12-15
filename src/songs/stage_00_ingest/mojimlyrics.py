"""The page reader of the Chinese lyric site `mojimlyrics`, for `site_pages.parse_folder`.

The archive holds song pages only (`/song/<id>`). The page carries its lyrics in a
JSON-LD block (the lyric box of the page is filled by a script). That text has the
plain lines first, then the same song again as an LRC file (time tags), then a thanks
line. The reader keeps the plain lines. Each archive member is a page (`.html`) with
its receipt (`.json`) after it, in a folder `raw/song/<prefix>/`.
"""

import json
import re
import sys

from songs.stage_00_ingest.dump_match import name_key
from songs.stage_00_ingest.site_pages import song_row

SOURCE = "mojimlyrics"
BASE = "https://mojimlyrics.com"
ARTIST_URL = BASE + "/artist/{}"
COLUMNS = (
    "provider_song_id",
    "song_url",
    "song_name",
    "artist_name",
    "artist_url",
    "lyrics",
    "text_kind",
    "language_label",
    "album_name",
    "release_year_raw",
    "retrieved_at_utc",
)
RECEIPT_AFTER_PAGE = True
INSTRUMENTAL = frozenset(
    name_key(text) for text in ("純音樂", "纯音乐", "純音樂，請欣賞", "此歌曲為純音樂")
)
TITLE_KINDS = ()
_SONG = re.compile(r"https://(?:www\.)?mojimlyrics\.com/song/(\d+)")
_ARTIST = re.compile(r"/artist/(\d+)")
_LD = re.compile(r'<script type="application/ld\+json">(.*?)</script>', re.S)
_LANG = re.compile(r'<span class="badge badge-lang"[^>]*>([^<]+)</span>')
_DATES = re.compile(r'class="mj-mo-only mj-dates">\s*發行\s*(\d{4})-')
_TAG = re.compile(r"^\s*\[(?:\d{1,3}:\d{2}|\d+,\s*\d+\]|[a-z]{2,6}:)")
MIN_LETTERS = 12  # a text with fewer letters is a credit or a title, not a song
_CREDIT = re.compile(
    r"^\s*(?:作詞|作词|作曲|編曲|编曲|監製|监制|填詞|詞|曲|Lyrics|Music|Arranger)\s*[：:]"
)
_PROMO = re.compile(r"魔鏡歌詞網|魔镜歌词网|MoJimLyrics", re.I)


def song_id(url: str) -> str | None:
    """Return the song id of a song page URL, or None."""
    found = _SONG.fullmatch(url)
    return found[1] if found else None


def clean_lines(text: str) -> list[str]:
    """Return the plain lyric lines: cut at the first LRC tag line, drop credits and promotion."""
    lines = []
    for line in text.replace("\r", "").replace("﻿", "").split("\n"):
        if _TAG.match(line):
            break
        if _PROMO.search(line):
            continue
        lines.append(line)
    while lines and (_CREDIT.match(lines[0]) or not lines[0].strip()):
        lines.pop(0)
    return lines


def _record(html: str) -> dict | None:
    for block in _LD.findall(html):
        try:
            data = json.loads(block)
        except ValueError:
            continue
        if isinstance(data, dict) and data.get("@type") == "MusicRecording":
            return data
    return None


def parse_song(html: str, url: str) -> tuple[dict | None, list[tuple[str | None, str]], str]:
    """Return the row and the performer (id, name) of a song page and '', or None, [] and why."""
    record = _record(html)
    if record is None:
        return None, [], "no_song_data"
    by = record.get("byArtist") or {}
    found = _ARTIST.search(by.get("url") or "")
    artists = [(found[1] if found else None, by.get("name") or "")] if by.get("name") else []
    lyrics = (record.get("lyrics") or {}).get("text") or ""
    lang = _LANG.search(html)
    year = _DATES.search(html)
    row, credits, reason = song_row(
        sys.modules[__name__],
        url,
        record.get("name") or "",
        artists,
        clean_lines(lyrics),
        language_label=lang[1].strip() if lang else None,
        album_name=(record.get("inAlbum") or {}).get("name"),
        release_year_raw=year[1] if year else None,
    )
    if row is not None and len(name_key(row["lyrics"]).replace(" ", "")) < MIN_LETTERS:
        return None, [], "short_text"
    return row, credits, reason
