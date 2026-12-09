"""Read original lyrics from numbered Música.com song pages."""

import re
import sys
from urllib.parse import urljoin

from songs.stage_00_ingest.site_pages import Element, page_tree, song_row

SOURCE = "musica"
BASE = "https://www.musica.com"
ARTIST_URL = BASE + "/letras.asp?letras={}"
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
SEEDS = ()


def song_id(url: str) -> str | None:
    match = re.fullmatch(re.escape(BASE) + r"/letras\.asp\?letra=(\d+)", url)
    return match[1] if match else None


def is_artist_page(url: str) -> bool:
    return bool(re.fullmatch(re.escape(BASE) + r"/letras\.asp\?letras=\d+(?:&orden=alf)?", url))


def _verse(node: Element) -> str:
    return "".join(
        child if isinstance(child, str) else "\n" if child.tag == "br" else _verse(child)
        for child in node.children
        if isinstance(child, str) or child.tag not in {"script", "style"}
    )


def parse_song(html: str, url: str) -> tuple[dict | None, list[tuple[str, str]], str]:
    tree = page_tree(html)
    heading = tree.find("h1")
    page_title = tree.find("title")
    if not heading or not page_title:
        return None, [], "no_title"
    title = heading.text()
    if re.search(r"\ben (español|inglés|portugués|francés)\b|\btraducida\b", title, re.I):
        return None, [], "translation"
    parts = page_title.text().removesuffix(" - Musica.com").rsplit(" - ", 1)
    if len(parts) != 2:
        return None, [], "no_artist"
    artist = parts[1]
    for link in tree.find_all("a"):
        href = urljoin(BASE, link.attrs.get("href", ""))
        match = re.fullmatch(re.escape(BASE) + r"/letras\.asp\?letras=(\d+)", href)
        if match and link.text() == artist:
            break
    else:
        return None, [], "no_artist"
    block = next((e for e in tree.elements() if e.attrs.get("id") == "letra"), None)
    if not block:
        return None, [], "no_lyric_block"
    paragraphs = [e for e in block.children if isinstance(e, Element) and e.tag == "p"]
    if paragraphs and paragraphs[0].find("strong") and paragraphs[0].text() == title:
        paragraphs.pop(0)
    lines = "\n\n".join(_verse(p) for p in paragraphs).splitlines()
    return song_row(sys.modules[__name__], url, title, [(match[1], artist)], lines)
