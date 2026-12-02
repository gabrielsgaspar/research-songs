"""The page reader of the lyric site `paroles2chansons`, for `site_crawl` and `site_pages`.

Every catalog page is on `https://paroles2chansons.lemonde.fr`, with lowercase slugs and
no trailing slash. A letter directory is `/paroles-artistes-<a-z or 0-9>.html`, with 50
artists a page. An artist page is `/paroles-<artist>`: the profile and the most viewed
songs; `?page=N` lists every song, 50 a page. A discography is
`/paroles-<artist>/discographie.html`, an album page `/paroles-<artist>/album-<album>.html`
and a song page `/paroles-<artist>/paroles-<song>.html`. The sitemaps are `/sitemap.xml`,
`/sitemap_<A-Z>.xml` and `/sitemap_numbers.xml`; they miss songs, so the crawl also
reads the directories and the artist pages. `?page=N` is the only query, and only on
directories and artist pages. The pagination prints at most ten page numbers, so
`crawl_urls` gives every page up to the last one that a page links.

A song page names the artist (a link) and the title in its `h1`, then ` LYRICS` or
` LYRICS & TRADUCTION` (a template label). A `p` next to the `h1` that starts with
`feat.` names featured artists, with or without a link. The lyric is the first
`p.text-center` of the lyric column: `div` elements without attributes, split by ad
`div` elements at line ends. A translation follows a `TRADUCTION` heading in a second
`p.text-center`; it is not read. The JSON-LD names the album (`Album inconnu` when the
site has none). A song with no lyric yet has an empty block and an empty JSON-LD text.
A song listed under two artists has one copy under each, and the canonical link of one
copy names the other (the same song slug). The reader keeps each copy as its own song.
Song pages print no release date; a credit line can end in the year of the rights
(`© <publishers> - <year>`), which the reader leaves out.
"""

import json
import re
import sys
from urllib.parse import parse_qsl, unquote, urljoin, urlsplit

from songs.stage_00_ingest.site_pages import Element, page_links, page_tree, song_row

SOURCE = "paroles2chansons"
BASE = "https://paroles2chansons.lemonde.fr"
ARTIST_URL = BASE + "/paroles-{}"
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
INSTRUMENTAL = frozenset({"instrumental", "instrumentale"})
TITLE_KINDS = ()
SEEDS = (
    BASE + "/sitemap.xml",
    *(f"{BASE}/paroles-artistes-{part}.html" for part in (*"abcdefghijklmnopqrstuvwxyz", "0-9")),
)
_HOST = "paroles2chansons.lemonde.fr"
_SLUG = r"[a-z0-9-]+"
# `/paroles-<slug>` pages that are site listings, not artists.
_NOT_ARTISTS = frozenset({"nouvelles-chansons"})
_DIRECTORY = re.compile(r"/paroles-artistes-(?:[a-z]|0-9)\.html")
_ARTIST = re.compile(r"/paroles-(" + _SLUG + r")")
_ARTIST_PREFIX = re.compile(r"/paroles-(" + _SLUG + r")(?:/|$)")
_DISCOGRAPHY = re.compile(r"/paroles-" + _SLUG + r"/discographie\.html")
_ALBUM = re.compile(r"/paroles-" + _SLUG + r"/album-" + _SLUG + r"\.html")
_SONG = re.compile(r"/paroles-(" + _SLUG + r")/paroles-(" + _SLUG + r")\.html")
_SITEMAP = re.compile(r"/sitemap(?:_[A-Z]|_numbers)?\.xml")
_PAGE_NUMBER = re.compile(r"[1-9]\d{0,5}")
# As `site_crawl.PAGE_CAP`: a page that links a later page number gives no page list.
_PAGE_CAP = 5_000
_LOC = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>")
_TITLE = re.compile(r"\s*-\s*(.+?)\s+LYRICS(?:\s*&\s*TRADUCTION)?\s*")
_FEATURING = re.compile(r"(?:feat\.?|ft\.?|featuring)\s", re.I)
_FEATURING_WORD = re.compile(r"^(?:feat\.?|ft\.?|featuring)\s*", re.I)
_AND = re.compile(r"\s(?:et|and)\s", re.I)
_NAME_SEPARATOR = re.compile(r"\s*/\s*|\s*,\s*|\s+&\s+")
_TRANSLATION = re.compile(r"traduction\b", re.I)
_UNKNOWN_ALBUM = "Album inconnu"
_SPACES = re.compile(r"[ \t\f\v]+")
_SKIPPED = frozenset(
    {
        "script",
        "style",
        "noscript",
        "iframe",
        "ins",
        "button",
        "svg",
        "form",
        "tonefuse",
        "template",
    }
)
_COLUMN_SKIPPED = frozenset({"tonefuse", "br", "script", "ins", "style"})


def _page_number(query: str) -> str | None:
    """Return N of a `page=N` query, '' for no query, or None for any other query."""
    if not query:
        return ""
    pairs = parse_qsl(query, keep_blank_values=True)
    if len(pairs) != 1 or pairs[0][0] != "page" or not _PAGE_NUMBER.fullmatch(pairs[0][1]):
        return None
    return pairs[0][1]


def _split(url: str) -> tuple[str, str] | None:
    """Return the path, without a trailing slash, and the page number of a URL on the site."""
    try:
        parts = urlsplit(url)
        host = parts.hostname
    except TypeError, ValueError:
        return None
    if parts.scheme not in ("http", "https") or host != _HOST:
        return None
    if parts.username or parts.password:
        return None
    path = parts.path
    if "\\" in path or "//" in path or re.search(r"%2f|%5c", path, re.I):
        return None
    if any(part in {".", ".."} for part in unquote(path).split("/")):
        return None
    page = _page_number(parts.query)
    return None if page is None else (path.rstrip("/") or "/", page)


def _kind(path: str, page: str) -> str | None:
    """Return the kind of a catalog path: directory, artist, sitemap, discography, album or song."""
    if _DIRECTORY.fullmatch(path):
        return "directory"
    artist = _ARTIST.fullmatch(path)
    if artist and artist[1] not in _NOT_ARTISTS:
        return "artist"
    if page:
        return None
    if _SITEMAP.fullmatch(path):
        return "sitemap"
    if _DISCOGRAPHY.fullmatch(path):
        return "discography"
    if _ALBUM.fullmatch(path):
        return "album"
    return "song" if _SONG.fullmatch(path) else None


def _form(url: str) -> str | None:
    """Return the https form of a URL on the site, with its page number, or None."""
    found = _split(url)
    if found is None:
        return None
    path, page = found
    return BASE + path + ("?page=" + page if page else "")


def _page_kind(url: str | None) -> str | None:
    found = _split(url) if url else None
    return _kind(*found) if found else None


def canonicalize(url: str) -> str | None:
    """Return the one form of a catalog page that the crawl stores, or None."""
    return _form(url) if _page_kind(url) else None


def song_id(url: str) -> str | None:
    """Return `<artist>/<song>` of a song page, from `/paroles-<artist>/paroles-<song>.html`."""
    page = canonicalize(url)
    found = _SONG.fullmatch(page[len(BASE) :]) if page else None
    return f"{found[1]}/{found[2]}" if found else None


def is_listing(url: str) -> bool:
    """Return True for a directory, a sitemap, an artist page, a discography or an album."""
    return _page_kind(canonicalize(url)) in (
        "directory",
        "sitemap",
        "artist",
        "discography",
        "album",
    )


def is_artist_page(url: str) -> bool:
    """Return True for an artist page, the profile or a song list page."""
    return _page_kind(canonicalize(url)) == "artist"


def _artist_id(url: str | None) -> str | None:
    """Return the slug of an artist page URL, or None for another page."""
    found = _ARTIST.fullmatch(urlsplit(url).path) if url and _page_kind(url) == "artist" else None
    return found[1] if found else None


def _song_slug(url: str | None) -> str | None:
    """Return the song slug of a song page URL, or None for another page."""
    found = _SONG.fullmatch(url[len(BASE) :]) if url and url.startswith(BASE) else None
    return found[2] if found else None


def _path_artist(url: str) -> str | None:
    """Return the artist page that a catalog path starts with (`/paroles-<artist>/...`)."""
    found = _ARTIST_PREFIX.match(urlsplit(url).path)
    return canonicalize(BASE + "/paroles-" + found[1]) if found else None


def _canonical(tree: Element, page: str) -> str | None:
    """Return the canonical link of a page, absolute, or None."""
    for link in tree.find_all("link"):
        if " ".join(link.attrs.get("rel", "").split()) == "canonical" and "href" in link.attrs:
            return urljoin(page, link.attrs["href"].strip())
    return None


def _schemas(tree: Element) -> list[dict]:
    """Return every JSON-LD object of a page, with the objects of a `@graph`."""
    found: list[dict] = []
    for script in tree.find_all("script"):
        if script.attrs.get("type", "").strip().lower() != "application/ld+json":
            continue
        try:
            value = json.loads("".join(c for c in script.children if isinstance(c, str)))
        except ValueError:
            continue
        for item in value if isinstance(value, list) else [value]:
            if isinstance(item, dict) and "@graph" in item:
                found.extend(part for part in item["@graph"] if isinstance(part, dict))
            elif isinstance(item, dict):
                found.append(item)
    return found


def crawl_urls(html: str, page_url: str) -> list[str]:
    """Return the catalog pages that a page links to.

    A sitemap gives its `loc` entries. Any other page also gives the page that its
    canonical link names: the profile of an artist song list, or the other copy of a song.
    A directory or an artist page also gives every page from 1 to the last page it links.
    An album, a discography and a song page also give the artist page of their path.
    """
    page = canonicalize(page_url) or page_url
    kind = _page_kind(page)
    hrefs = _LOC.findall(html) if kind == "sitemap" else [href for href, _ in page_links(html)]
    found: dict[str, None] = {}
    for href in hrefs:
        link = canonicalize(urljoin(page, href.strip()))
        if link:
            found[link] = None
    if kind in ("discography", "album", "song"):
        artist = _path_artist(page)
        if artist:
            found[artist] = None
    if kind != "sitemap":
        other = _canonical(page_tree(html), page)
        other = canonicalize(other) if other else None
        if other and other != page:
            found[other] = None
    if kind in ("directory", "artist"):
        bare = page.split("?")[0]
        numbers = [
            int(link.rsplit("=", 1)[1]) for link in found if link.startswith(bare + "?page=")
        ]
        last = max(numbers, default=0)
        if last <= _PAGE_CAP:
            for number in range(1, last + 1):
                found.setdefault(f"{bare}?page={number}", None)
    return list(found)


def _fold(text: str) -> str:
    """Return the text with one kind of line end, single spaces and at most one empty line."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " ")
    text = text.replace("\u200b", "")
    lines = [_SPACES.sub(" ", line).strip() for line in text.split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip("\n")


def _block_text(block: Element) -> str:
    """Return the text of one `p.text-center` lyric block.

    An ad slot is a `div` with attributes. Only `br` ends a line, and a chunk border ends
    a line without adding an empty one. A block with no `br` keeps the line ends of the
    page source.
    """
    keep_line_ends = block.find("br") is None
    parts: list[str] = []

    def edge() -> None:
        written = "".join(parts)
        if written.strip() and not written.rstrip(" \t").endswith("\n"):
            parts.append("\n")

    stack = [iter(block.children)]
    closing: list[bool] = []
    while stack:
        child = next(stack[-1], None)
        if child is None:
            stack.pop()
            if closing and closing.pop():
                edge()
        elif isinstance(child, str):
            text = child.replace("\r\n", "\n").replace("\r", "\n")
            parts.append(text if keep_line_ends else text.replace("\n", " "))
        elif child.tag in _SKIPPED:
            continue
        elif child.tag == "br":
            parts.append("\n")
        elif child.tag == "div" and child.attrs:
            edge()
        else:
            block_edge = child.tag in ("div", "p")
            if block_edge:
                edge()
            stack.append(iter(child.children))
            closing.append(block_edge)
    return _fold("".join(parts))


def _lyric_blocks(main: Element) -> tuple[Element | None, Element | None, str]:
    """Return the lyric block, the translation block and '' or the reason to hold the page.

    The lyric column is the parent of the first `p.text-center`. It holds the lyric
    block, an optional explanation box, an optional `TRADUCTION` heading and block, then
    a heading of other songs that ends it.
    """
    first = main.find("p", "text-center")
    if first is None:
        return None, None, "lyric_block_missing"
    original = translation = None
    held = ""
    after_heading = False
    column = first.parent
    for child in column.children if column else ():
        if not isinstance(child, Element) or child.tag in _COLUMN_SKIPPED:
            continue
        if child.tag == "p" and child.classes() == ["text-center"]:
            if after_heading:
                translation, after_heading = child, False
            elif original is None:
                original = child
            else:
                held = held or "lyric_block_ambiguous"
        elif child.tag == "h2":
            if not _TRANSLATION.match(child.text()):
                break
            after_heading = True
    if after_heading:
        held = held or "translation_block_missing"
    if original is None:
        held = held or "lyric_block_missing"
    return original, translation, held


def _lyric(main: Element, recording: dict) -> tuple[str, str]:
    """Return the lyric text and '', or '' and the reason that the page gives no lyric."""
    original, translation, held = _lyric_blocks(main)
    text = _block_text(original) if original is not None else ""
    lyrics = recording.get("lyrics")
    schema_text = lyrics.get("text") if isinstance(lyrics, dict) else None
    schema_text = _fold(schema_text) if isinstance(schema_text, str) else ""
    if original is not None and not text and not schema_text and translation is None:
        return "", held or "no_lyric_yet"
    if not held and not text:
        held = "lyric_text_empty"
    if not held and "�" in text:
        held = "replacement_character_in_text"
    if not held and translation is not None and not _block_text(translation):
        held = "translation_text_empty"
    return ("", held) if held else (text, "")


def _featured(heading: Element, source: str) -> list[tuple[str | None, str]]:
    """Return the featured artists (artist id or None, name) of the lines next to the `h1`."""
    found: list[tuple[str | None, str]] = []
    block = heading.parent
    for line in block.children if block else ():
        if not isinstance(line, Element) or line.tag != "p":
            continue
        text = line.text()
        if not _FEATURING.match(text):
            continue
        linked = []
        for anchor in line.find_all("a"):
            if "href" not in anchor.attrs or not anchor.text():
                continue
            artist_id = _artist_id(canonicalize(urljoin(source, anchor.attrs["href"])))
            if artist_id:
                found.append((artist_id, anchor.text()))
                linked.append(anchor.text())
        rest = _FEATURING_WORD.sub("", text)
        for name in linked:
            rest = rest.replace(name, " ", 1)
        for name in _NAME_SEPARATOR.split(_AND.sub(",", rest)):
            if re.search(r"\w", name):
                found.append((None, name.strip()))
    return found


def _same_page(href: object, source: str) -> bool:
    return isinstance(href, str) and _form(urljoin(source, href.strip())) == source


def parse_song(html: str, url: str) -> tuple[dict | None, list[tuple[str | None, str]], str]:
    """Return the row, the performers (artist id, name) and '', or None, [] and the reason."""
    source = canonicalize(url)
    if source is None or _page_kind(source) != "song":
        return None, [], "not_song_page"
    tree = page_tree(html)
    if tree.find("title") is None:
        return None, [], "error_page"
    canonical = _canonical(tree, source)
    if canonical and urlsplit(canonical).path in ("", "/"):
        return None, [], "not_found"
    main = tree.find("main")
    if main is None:
        return None, [], "error_page"
    other = _form(canonical) if canonical else source
    if other != source and _song_slug(other) != _song_slug(source):
        return None, [], "other_page"
    heading = main.find("h1")
    if heading is None:
        return None, [], "no_heading"
    link = next((a for a in heading.find_all("a") if "href" in a.attrs), None)
    if link is None or not link.text():
        return None, [], "no_artist"
    artist = _artist_id(canonicalize(urljoin(source, link.attrs["href"])))
    if artist is None:
        return None, [], "no_artist"
    artist_name = link.text()
    printed = heading.text()
    rest = printed[len(artist_name) :] if printed.startswith(artist_name) else ""
    title = _TITLE.fullmatch(rest)
    if title is None or not title[1].strip():
        return None, [], "no_title"
    recordings = [item for item in _schemas(tree) if item.get("@type") == "MusicRecording"]
    recording = recordings[0] if len(recordings) == 1 else {}
    if recording.get("url") and not _same_page(recording["url"], source):
        return None, [], "other_page"
    text, reason = _lyric(main, recording)
    if reason:
        return None, [], reason
    album = recording.get("inAlbum")
    album_name = " ".join(str(album.get("name") or "").split()) if isinstance(album, dict) else ""
    artists: list[tuple[str | None, str]] = [(artist, artist_name)]
    artists += [item for item in _featured(heading, source) if item[0] != artist]
    return song_row(
        sys.modules[__name__],
        source,
        title[1].strip(),
        artists,
        text.split("\n"),
        album_name=album_name if album_name and album_name != _UNKNOWN_ALBUM else None,
    )
