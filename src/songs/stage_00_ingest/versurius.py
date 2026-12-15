"""The page reader of the Romanian lyric site `versurius` (Versuri.us).

A song page is `/<slug>-lyrics`. The heading "Versuri <credit> - <title> lyrics" holds
the credit and the title, and the category link of the breadcrumb names the main artist.
The lyric is a run of paragraphs after the heading block, up to the first `clear` block.
The page prints no album and no release year.

The site lists its artists by first letter (`/versuri/<letter>/<artist slug>`) and each
artist page lists 50 songs, with `/page/<n>` for more. The seeds are the artist pages of
roster artists, read from the seed list of the staging folder (`seed_file`).
"""

import re
import sys
from urllib.parse import urlsplit

from songs.stage_00_ingest import seed_file
from songs.stage_00_ingest.site_pages import (
    Element,
    page_tree,
    site_path,
    song_row,
    verse_text,
)

SOURCE = "versurius"
BASE = "https://www.versuri.us"
ARTIST_URL = BASE + "/versuri/{}"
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
SEEDS = seed_file.read_seeds(SOURCE)
_SONG = re.compile(r"/([^/]+)-lyrics")
_ARTIST = re.compile(r"/versuri/[0-9a-z-]+/[^/]+(?:/page/\d+)?")
_POST_LINK = re.compile(r'id="posts-\d+"[^>]*>\s*<a href="([^"]+)"')
_NEXT_PAGE = re.compile(r'rel="next"[^>]*href="([^"]+)"|href="([^"]+)"[^>]*rel="next"')
_CREDIT = re.compile(r"^Versuri\s+(.+?)\s+[–-]\s+(.+?)\s+lyrics$", re.S)


def song_id(url: str) -> str | None:
    """Return the slug of a song page URL, or None."""
    parts = urlsplit(url)
    found = _SONG.fullmatch(site_path(BASE, url) or "")
    return found[1] if found and not (parts.query or parts.fragment) else None


def is_artist_page(url: str) -> bool:
    """Return whether the URL is a page of the song list of one artist."""
    return bool(_ARTIST.fullmatch(site_path(BASE, url) or ""))


def crawl_section(url: str) -> str:
    """Each page is its own section: a timeout on one page does not skip the others."""
    return site_path(BASE, url) or ""


def is_listing(url: str) -> bool:
    """The crawl follows artist pages only; the seed list names them."""
    return is_artist_page(url)


def canonicalize(url: str) -> str | None:
    """Return the URL without query or fragment when it is a song or an artist page."""
    path = site_path(BASE, url)
    if path is None:
        return None
    canon = BASE + path
    return canon if song_id(canon) or is_artist_page(canon) else None


def crawl_urls(html: str, page_url: str) -> list[str]:
    """Return the song links of the posts of an artist page and its next page."""
    if not is_artist_page(page_url):
        return []
    links = _POST_LINK.findall(html)
    links += [first or second for first, second in _NEXT_PAGE.findall(html)]
    return [url for link in links if (url := canonicalize(link))]


def _post(root: Element) -> Element | None:
    heading = root.find("h1", "post_titlu")
    node = heading.parent if heading else None
    return node if node and "post_inside" in node.classes() else None


def parse_song(html: str, url: str) -> tuple[dict | None, list[tuple[str | None, str]], str]:
    """Return the row and the credited artist (category slug, credit) of a song page."""
    if song_id(url) is None:
        return None, [], "not_song_page"
    root = page_tree(html)
    post = _post(root)
    if post is None:
        return None, [], "no_lyric_block"
    heading = post.find("h1", "post_titlu")
    found = _CREDIT.fullmatch(" ".join(heading.text().split())) if heading else None
    if found is None:
        return None, [], "no_title"
    category = next(
        (link for link in root.find_all("a") if link.attrs.get("rel") == "category tag"), None
    )
    href = category.attrs.get("href", "") if category else ""
    slug = urlsplit(href).path.rstrip("/").rsplit("/", 1)[-1]
    lines: list[str] = []
    started = False
    for child in post.children:
        if not isinstance(child, Element):
            continue
        if "single_title" in child.classes():
            started = True
        elif "clear" in child.classes():
            break
        elif started and child.tag == "p":
            lines += [*(line for line in verse_text(child).splitlines() if line.strip()), ""]
    return song_row(
        sys.modules[__name__],
        url,
        found[2],
        [(slug or None, found[1])],
        lines,
        language_label="ro",
    )
