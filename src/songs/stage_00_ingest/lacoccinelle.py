"""Read the marked original lines from saved La Coccinelle bilingual song pages."""

import html
import re
import sys
from html.parser import HTMLParser

from songs.stage_00_ingest.site_pages import site_path, song_row

SOURCE = "lacoccinelle"
BASE = "https://www.lacoccinelle.net"
ARTIST_URL = BASE + "/{}.html"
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
_PAGE = re.compile(r"/(\d{2,})(?:-[^/]*)?\.html")
_HEADING = re.compile(r"<h1\b[^>]*>[^<]*?«(.+?)»\s+par\s+(.+?)</h1>", re.S | re.I)
_CRUMBS = re.compile(r'<ol\b[^>]*\bid="breadcrumb"[^>]*>(.*?)</ol>', re.S | re.I)
_LINK = re.compile(r'<a\b[^>]*\bhref="([^"]+)"[^>]*>(.*?)</a>', re.S | re.I)


def song_id(url: str) -> str | None:
    match = _PAGE.fullmatch(site_path(BASE, url) or "")
    return match[1] if match else None


def _text(markup: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", "", markup)).split())


class _Original(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.depth = 0
        self.section = 0
        self.paragraph = False
        self.tag = ""
        self.line: list[str] = []
        self.lines: list[str] = []
        self.translated = False
        self.unmarked_text = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "div":
            self.depth += 1
            classes = (dict(attrs).get("class") or "").split()
            if "text" in classes and "col-xs-12" in classes:
                self.section = self.depth
        if self.section and self.depth == self.section + 1:
            if tag == "p":
                self.paragraph = True
            if self.paragraph and tag in {"strong", "em"}:
                self.tag = tag
            if self.paragraph and tag == "br" and self.tag == "strong":
                self.end_line()

    def end_line(self) -> None:
        if value := "".join(self.line).strip():
            self.lines.append(value)
        self.line.clear()

    def handle_data(self, data: str) -> None:
        if self.paragraph and self.section and self.depth == self.section + 1:
            if self.tag == "strong":
                self.line.append(data)
            elif self.tag == "em" and data.strip():
                self.translated = True
            elif data.strip():
                self.unmarked_text = True

    def handle_endtag(self, tag: str) -> None:
        if tag == self.tag:
            self.end_line()
            self.tag = ""
        if tag == "p" and self.paragraph:
            self.end_line()
            self.lines.append("")
            self.paragraph = False
            self.tag = ""
        if tag == "div":
            if self.depth == self.section:
                self.section = 0
            self.depth -= 1


def parse_song(markup: str, url: str) -> tuple[dict | None, list[tuple[str, str]], str]:
    number = song_id(url)
    heading = _HEADING.search(markup)
    crumbs = _CRUMBS.search(markup)
    if not number or f'id="content{number}"' not in markup or not heading or not crumbs:
        return None, [], "no_song_heading"
    name = _text(heading[2])
    credits = [
        (artist, name)
        for link, label in _LINK.findall(crumbs[1])
        if _text(label).casefold() == name.casefold() and (artist := song_id(link))
    ]
    if not credits:
        return None, [], "no_artist"
    original = _Original()
    original.feed(markup)
    monolingual = (
        bool(re.match(r"<h1\b[^>]*>\s*Paroles de la chanson\s*«", heading[0], re.I))
        and not original.unmarked_text
        and sum(bool(line) for line in original.lines) >= 2
    )
    if not (original.translated or monolingual):
        return None, [], "unverified_original"
    return song_row(sys.modules[__name__], url, _text(heading[1]), credits, original.lines)
