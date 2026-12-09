"""Read the lyric pages in the official Jaime Roos archive."""

import re
import sys

from songs.stage_00_ingest.site_pages import plain_text, site_path, song_row

BASE = "https://jaimeroos.uy"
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
)
INSTRUMENTAL = frozenset({"instrumental"})
TITLE_KINDS = ()


def song_id(url: str) -> str | None:
    match = re.fullmatch(r"/letras/([^/]+)", site_path(BASE, url) or "")
    return match[1] if match else None


def parse_song(html: str, url: str) -> tuple[dict | None, list[tuple[str, str]], str]:
    article = re.search(r'<article class="letra--letra">(.*?)</article>', html, re.S)
    if not article:
        return None, [], "no_lyric_block"
    title = re.search(r"<title>(.*?)</title>", html, re.S)
    return song_row(
        sys.modules[__name__],
        url,
        plain_text(title[1]) if title else "",
        [("jaime-roos", "Jaime Roos")],
        plain_text(re.sub(r"<br\s*/?>", "\n", article[1], flags=re.I)).splitlines(),
    )
