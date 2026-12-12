"""Read the lyric section of an archived Altkia article."""

import html
import re
import sys
from urllib.parse import unquote

from songs.stage_00_ingest.site_pages import site_path, song_row

SOURCE = "altkia"
BASE = "https://www.altkia.com"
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
INSTRUMENTAL = frozenset()
TITLE_KINDS = ()
_TITLE = re.compile(r"<title\b[^>]*>(.*?)</title>", re.I | re.S)
_SONG = re.compile(r"كلمات\s+(?:(?:[أا]غنية|مهرجان|شيلة|دعاء)\s+)?(.+?)\s+(?:[-–—]|لـ)\s+(.+)")
_SECTION = re.compile(r"<h2\b[^>]*>(.*?)</h2>(.*?)(?=<h[2-6]\b|</article>)", re.I | re.S)
_PARA = re.compile(r"<p\b[^>]*>(.*?)</p>", re.I | re.S)
_TAG = re.compile(r"<[^>]+>")
_BREAK = re.compile(r"<br\s*/?>", re.I)


def song_id(url: str) -> str | None:
    slug = unquote(site_path(BASE, url) or "").strip("/")
    return slug if "/" not in slug and slug.startswith(("lyrics-", "كلمات-")) else None


def _text(fragment: str) -> str:
    return html.unescape(_TAG.sub("", fragment)).strip()


def parse_song(markup: str, url: str) -> tuple[dict | None, list[tuple[None, str]], str]:
    title = _TITLE.search(markup)
    credit = _SONG.fullmatch(_text(title[1])) if title else None
    if not song_id(url) or not credit:
        return None, [], "no_song_credit"
    for section in _SECTION.finditer(markup):
        if not _text(section[1]).startswith("كلمات"):
            continue
        lines = []
        for paragraph in _PARA.findall(section[2]):
            if re.search(r"<(?:a|script|iframe)\b", paragraph, re.I):
                continue
            lines.extend(_text(line) for line in _BREAK.split(paragraph))
            lines.append("")
        return song_row(sys.modules[__name__], url, credit[1], [(None, credit[2])], lines)
    return None, [], "no_lyric_section"
