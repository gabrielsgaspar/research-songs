"""Read original song pages at Solfege Bohio."""

import html
import re
import sys

from songs.stage_00_ingest.site_pages import site_path, song_row

SOURCE = "solfegebohio"
BASE = "https://solfegebohio.com"
ARTIST_URL = BASE + "/artists/{}"
SEEDS = (BASE + "/songs", BASE + "/artists")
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
_SLUG = r"[a-z0-9]+(?:-[a-z0-9]+)*"
_SONG = re.compile(rf"/songs/({_SLUG})")
_ARTIST = re.compile(rf"/artists/({_SLUG})")
_PAGE = re.compile(r"<h1\b[^>]*>(.*?)</h1>(.*?)<pre\b[^>]*>(.*?)</pre>", re.S | re.I)
_CREDIT = re.compile(rf'<a\b[^>]*\bhref="/artists/({_SLUG})"[^>]*>(.*?)</a>', re.S | re.I)


def song_id(url: str) -> str | None:
    match = _SONG.fullmatch(site_path(BASE, url) or "")
    return match[1] if match else None


def is_artist_page(url: str) -> bool:
    return bool(_ARTIST.fullmatch(site_path(BASE, url) or ""))


def canonicalize(url: str) -> str | None:
    path = site_path(BASE, url)
    if path in {"/", "/songs", "/artists"} or song_id(url) or is_artist_page(url):
        return f"{BASE}{path}"
    return None


def is_listing(url: str) -> bool:
    return bool(canonicalize(url) and not song_id(url))


def _text(value: str) -> str:
    return html.unescape(re.sub(r"<[^>]*>", "", value)).strip()


def parse_song(markup: str, url: str) -> tuple[dict | None, list[tuple[str, str]], str]:
    page = _PAGE.search(markup)
    if page is None or not song_id(url):
        return None, [], "no_lyric_block"
    credits = [(slug, _text(name)) for slug, name in _CREDIT.findall(page[2]) if _text(name)]
    lines = re.split(r"<br\s*/?>|\r?\n", page[3], flags=re.I)
    return song_row(sys.modules[__name__], url, _text(page[1]), credits, [_text(x) for x in lines])
