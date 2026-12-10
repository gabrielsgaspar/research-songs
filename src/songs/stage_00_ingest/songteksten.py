"""Read original Dutch-site lyric pages and keep their performer credit."""

import html
import re
import sys

from songs.stage_00_ingest.site_pages import site_path, song_row

SOURCE = "songteksten"
BASE = "https://songteksten.net"
SEEDS = (BASE + "/",)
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
_PATH = re.compile(r"/lyric/(\d+)/(\d+)/([^/]+)/([^/]+)\.html")
_ARTIST = re.compile(r"/artist/lyrics/(\d+)/([^/]+)\.html")
_META = r'(?:<p class="uk-article-meta">(?:(?!</?(?:p|article)\b).)*</p>\s*)?'
_BODY = re.compile(
    rf"<article\b[^>]*>\s*<h1\b[^>]*>(.*?)</h1>\s*{_META}<div>(.*?)</div>\s*{_META}"
    r'<div\b[^>]*class="uk-card\b',
    re.S | re.I,
)
_AD = re.compile(r'<div\b[^>]*\bid="ASTAGQ_[^"]*"[^>]*>\s*</div>', re.I)
_LINK = re.compile(r'<a\b[^>]*\bhref="([^"]+)"[^>]*>(.*?)</a>', re.I | re.S)


def ARTIST_URL(artist: str) -> str:
    return f"{BASE}/artist/lyrics/{artist}.html"


def crawl_section(url: str) -> str:
    path = site_path(BASE, url) or ""
    song = _PATH.fullmatch(path)
    return f"artist/{song[1]}" if song else path


def song_id(url: str) -> str | None:
    match = _PATH.fullmatch(site_path(BASE, url) or "")
    return match[2] if match else None


def is_artist_page(url: str) -> bool:
    return bool(_ARTIST.fullmatch(site_path(BASE, url) or ""))


def canonicalize(url: str) -> str | None:
    path = site_path(BASE, url)
    if path == "/" or song_id(url) or is_artist_page(url):
        return f"{BASE}{path}"
    return None


def is_listing(url: str) -> bool:
    return bool(canonicalize(url) and not song_id(url))


def _text(markup: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", markup)).strip()


def parse_song(markup: str, url: str) -> tuple[dict | None, list[tuple[str, str]], str]:
    path = _PATH.fullmatch(site_path(BASE, url) or "")
    body = _BODY.search(markup)
    if path is None or body is None:
        return None, [], "no_lyric_block"
    credit = f"{path[1]}/{path[3]}"
    heading = _text(body[1])
    names = {
        _text(label)
        for href, label in _LINK.findall(markup)
        if site_path(BASE, href) == f"/artist/lyrics/{credit}.html"
    }
    name = next(
        (n for n in sorted(names, key=len, reverse=True) if heading.startswith(n + " - ")), ""
    )
    if not name:
        return None, [], "no_artist"
    block = _AD.sub("", body[2])
    if re.search(r"<(?:div|script|iframe|p|a)\b", block, re.I):
        return None, [], "mixed_content"
    lines = [_text(line) for line in re.split(r"<br\s*/?>", block, flags=re.I)]
    return song_row(sys.modules[__name__], url, heading[len(name) + 3 :], [(credit, name)], lines)
