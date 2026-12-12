"""The page reader of the lyric site `akkordlar` (Akkordlar.az), for `site_crawl` and `site_pages`.

Every page is on `https://akkordlar.az`, with no trailing slash. The sitemap `/sitemap.xml`
lists every lyric page and every singer page. A lyric page is `/mahnisozleri/<slug>`. A
singer page is `/ifacilar/<slug>`, and it links to the lyric pages of the singer. The crawl
does not read chord pages (`/akkordlar/<slug>`), translations (`/tercumeler/<slug>`) or
category pages.

A lyric page names the title in its `h1` and each performer in a link
`/ifacilar/<slug>?role=performer` next to the `h1`. A page with no performer, such as a folk
song with only a composer credit, gives no song. The lyric is the `p` element of the section
`lyrics-heading`, with one text line for each line of the page. A first line that only
repeats the performers and the title is not part of the lyric. The language label is the
`inLanguage` value of the MusicComposition record of the page. Lyric pages print no release
date. The reader gives no song for a page whose canonical link names another page.
"""

import json
import re
import sys
from urllib.parse import urlsplit

from songs.stage_00_ingest.dump_match import name_key
from songs.stage_00_ingest.site_pages import Element, page_tree, site_path, song_row, verse_text

SOURCE = "akkordlar"
BASE = "https://akkordlar.az"
ARTIST_URL = BASE + "/ifacilar/{}"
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
SEEDS = (BASE + "/sitemap.xml",)
_SLUG = r"[a-z0-9]+(?:-[a-z0-9]+)*"
_SONG = re.compile(r"/mahnisozleri/(" + _SLUG + ")")
_SINGER = re.compile(r"/ifacilar/(" + _SLUG + ")")
_PAGE = re.compile(r"page=[2-9]|page=[1-9][0-9]+")


def _path(url: str) -> str:
    """Return the path of a URL on the site, or '' when the URL is elsewhere or has a fragment."""
    if urlsplit(url).fragment:
        return ""
    return site_path(BASE, url) or ""


def song_id(url: str) -> str | None:
    """Return the slug of a lyric page with no query, or None."""
    found = _SONG.fullmatch(_path(url))
    return found[1] if found and not urlsplit(url).query else None


def is_artist_page(url: str) -> bool:
    """Return True for a singer page, also for a later page of its list."""
    query = urlsplit(url).query
    return bool(_SINGER.fullmatch(_path(url))) and (not query or bool(_PAGE.fullmatch(query)))


def is_listing(url: str) -> bool:
    """Return True for the sitemap and for a singer page."""
    return (_path(url) == "/sitemap.xml" and not urlsplit(url).query) or is_artist_page(url)


def _canonical(tree: Element) -> str:
    links = tree.find_all("link")
    return next((e.attrs.get("href", "") for e in links if e.attrs.get("rel") == "canonical"), "")


def _performers(heading: Element) -> list[tuple[str, str]]:
    """Return the slug and the name of each performer link next to the `h1`."""
    found = []
    for link in (heading.parent or heading).find_all("a"):
        path, _, query = link.attrs.get("href", "").partition("?")
        singer = _SINGER.fullmatch(_path(path))
        if singer and query == "role=performer" and link.text():
            found.append((singer[1], link.text()))
    return found


def _language(tree: Element) -> str | None:
    """Return the `inLanguage` value of the MusicComposition record, or None."""
    for element in tree.find_all("script"):
        if element.attrs.get("type") != "application/ld+json":
            continue
        try:
            records = json.loads("".join(s for s in element.children if isinstance(s, str)))
        except ValueError:
            continue
        for record in records if isinstance(records, list) else [records]:
            if isinstance(record, dict) and record.get("@type") == "MusicComposition":
                language = record.get("inLanguage")
                return language if isinstance(language, str) and language else None
    return None


def parse_song(html: str, url: str) -> tuple[dict | None, list[tuple[str, str]], str]:
    """Read the title, the performers and the lyric of a lyric page."""
    tree = page_tree(html)
    key = song_id(url)
    if key is None or song_id(_canonical(tree)) != key:
        return None, [], "wrong_canonical_url"
    heading = tree.find("h1")
    if heading is None or not heading.text():
        return None, [], "no_title"
    title = heading.text()
    performers = _performers(heading)
    if not performers:
        return None, [], "no_performer"
    section = next(
        (e for e in tree.find_all("section") if e.attrs.get("aria-labelledby") == "lyrics-heading"),
        None,
    )
    block = None if section is None else section.find("p", "whitespace-pre-line")
    if block is None:
        return None, [], "no_lyric_block"
    lines = verse_text(block).splitlines()
    first = next((i for i, line in enumerate(lines) if line.strip()), None)
    names = [" ".join(name for _, name in performers), *(name for _, name in performers)]
    header = {name_key(f"{name} {title}") for name in names}
    if first is not None and name_key(lines[first]) in header:
        lines = lines[first + 1 :]
    return song_row(
        sys.modules[__name__], url, title, performers, lines, language_label=_language(tree)
    )
