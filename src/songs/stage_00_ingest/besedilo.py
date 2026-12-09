"""Read selected song pages from Besedilo.si."""

import re
import sys
from html.parser import HTMLParser
from urllib.parse import urlsplit

from songs.stage_00_ingest.site_pages import plain_text, site_path, song_row

SOURCE = "besedilo"
BASE = "https://besedilo.si"
ARTIST_URL = BASE + "/avtorji/{}"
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
INSTRUMENTAL = frozenset({"instrumental", "brez besedila"})
TITLE_KINDS = (("prevod", "translation"),)
SEEDS: tuple[str, ...] = ()
_SONG = re.compile(r"/((?!avtorji/|wp-)[a-z0-9-]+/[a-z0-9-]+)")
_ARTIST = re.compile(r"/avtorji/[a-z0-9-]+")
_TITLE = re.compile(r"<h1\b[^>]*>(.*?)</h1>", re.I | re.S)
_PERFORMER = re.compile(r"^Izvajal(?:ec|ci) *: *(.+)$", re.M)
_BREAK = re.compile(r"<br\b[^>]*>", re.I)


class _LyricBlock(HTMLParser):
    """Find the content and its rights notice inside the song post."""

    def __init__(self, html: str) -> None:
        super().__init__()
        self._line_starts = [0, *(match.end() for match in re.finditer("\n", html))]
        self._post_depth = 0
        self._content_depth = 0
        self.start: int | None = None
        self.end: int | None = None
        self.feed(html)
        self.close()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "div" or self.end is not None:
            return
        attributes = dict(attrs)
        if not self._post_depth:
            self._post_depth = int(attributes.get("id") == "ns_single_post_song")
            return
        self._post_depth += 1
        classes = (attributes.get("class") or "").split()
        line, column = self.getpos()
        offset = self._line_starts[line - 1] + column
        if self._content_depth and "pravice" in classes:
            self.end = offset
        elif not self._content_depth and "content" in classes:
            self.start = offset + len(self.get_starttag_text() or "")
            self._content_depth = self._post_depth

    def handle_endtag(self, tag: str) -> None:
        if tag == "div" and self._post_depth and self.end is None:
            if self._post_depth == self._content_depth:
                self._content_depth = 0
                self.start = None
            self._post_depth -= 1


def song_id(url: str) -> str | None:
    """Return the two path slugs of a public song page."""
    parts = urlsplit(url)
    found = _SONG.fullmatch(site_path(BASE, url) or "")
    return found[1] if found and not (parts.query or parts.fragment) else None


def is_artist_page(url: str) -> bool:
    """Return whether the URL points to an artist listing."""
    return bool(_ARTIST.fullmatch(site_path(BASE, url) or ""))


def parse_song(html: str, url: str) -> tuple[dict | None, list[tuple[str, str]], str]:
    """Read the performer credit and the lyrics before the rights notice."""
    key = song_id(url)
    if key is None:
        return None, [], "not_song_page"
    heading = _TITLE.search(html)
    if heading is None:
        return None, [], "no_title"
    block = _LyricBlock(html)
    if block.start is None or block.end is None:
        return None, [], "no_lyric_block"
    credit = _PERFORMER.search(plain_text(html[heading.end() : block.start]))
    if credit is None:
        return None, [], "no_artist"
    lines = plain_text(_BREAK.sub("\n", html[block.start : block.end])).splitlines()
    return song_row(
        sys.modules[__name__],
        url,
        plain_text(heading[1]),
        [(key.split("/", 1)[0], credit[1])],
        lines,
    )
