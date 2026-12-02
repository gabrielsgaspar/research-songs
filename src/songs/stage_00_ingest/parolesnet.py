"""The page reader of the lyric site `parolesnet` (Paroles.net), for `site_crawl` and `site_pages`.

Every catalog page is on `https://www.paroles.net`, with no query and no trailing slash.
The directories are `/`, `/paroles-artistes-en-<letter or 0_9>`, their two-letter parts
and `/<artist>/traduction-paroles`. The sitemaps are `/sitemap.xml`, `/sitemap_<A-Z>.xml`
and `/sitemap_1_9.xml`. An artist page is `/<artist>`, and `/<artist>-<N>` is its page N.
An album page is `/paroles-<artist>/album-<album>`. A song page is
`/<artist>/paroles-<song>`; `/<artist>/paroles-<song>-traduction` is a translation.
Slugs keep the case of the site and can hold `+`. Search, service pages and theme
playlists share the artist route, so `_RESERVED` names them.

A song page names the title and the artist in its `h1`, featured artists in
`.song-header-feat` and the oldest album in `p.song-album`. The lyric is in
`article.lyrics`: `div` elements without attributes, split by ad blocks at line ends,
or text and `br` elements in the article when the page has no ad slot. The reader gives
no song for a translation, for a page whose canonical link names another page (the site
redirects removed songs), and for a lyric in an unknown layout. A song with no lyric yet
prints a notice. A note of one or two lines on an instrumental track is not a lyric.
Song pages print no release date.
"""

import json
import re
import sys
from urllib.parse import unquote, urljoin, urlsplit

from songs.stage_00_ingest.site_pages import Element, page_links, page_tree, song_row

SOURCE = "parolesnet"
BASE = "https://www.paroles.net"
ARTIST_URL = BASE + "/{}"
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
    BASE + "/",
    *(f"{BASE}/paroles-artistes-en-{part}" for part in (*"abcdefghijklmnopqrstuvwxyz", "0_9")),
)
_HOSTS = ("www.paroles.net", "paroles.net")
_SLUG = r"[A-Za-z0-9+][A-Za-z0-9+-]*"
_RESERVED = frozenset(
    {
        "account",
        "admin",
        "api",
        "chansons-guinguettes",
        "chansons-pour-faire-le-sexe",
        "chansons-rugby-3eme-mi-temps",
        "compte",
        "connexion",
        "contact",
        "inscription",
        "le-site-de-reference-des-paroles-francophones",
        "les-40-plus-grandes-chansons-francaises-de-tous-les-temps",
        "les-hymnes-nationaux",
        "les-plus-grands-succes-francophones",
        "lib",
        "login",
        "logout",
        "mentions-legales",
        "musique-qui-fait-du-bien",
        "parametres-cookies",
        "plan-du-site",
        "privacy",
        "rap-francais",
        "register",
        "robots",
        "search",
        "signup",
        "sitemap",
        "terms",
        "top-chansons-d-amour",
        "user",
        "users",
    }
)
_DIRECTORY = re.compile(r"/paroles-artistes-en-(?:[a-z]|0_9|[a-z]{2}|[a-z]-0-9|[a-z]-autres)")
_SITEMAP = re.compile(r"/sitemap(?:_[A-Z]|_1_9)?\.xml")
_PATH = re.compile(r"/(" + _SLUG + r")(?:/(.+))?")
_ALBUM = re.compile(r"album-" + _SLUG)
_SONG = re.compile(r"paroles-[A-Za-z0-9+-]+")
_HEADING = re.compile(r"Paroles de la chanson (.+?)\s+par")
_NO_LYRIC_YET = re.compile(r"n.avons pas encore les paroles", re.I)
_INSTRUMENTAL_NOTE = re.compile(r"\binstrumenta(?:l|le|les|ls)\b|\baucunes? paroles?\b", re.I)
_FEATURING = re.compile(r"^featuring\s*:?\s*", re.I)
_NAME_GLUE = re.compile(r"(?:[\s,&/+]|\bet\b|\band\b|\bfeat\.?|\bft\.?)*", re.I)
_LOC = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>")
_SCHEMA = re.compile(r"<script[^>]*application/ld\+json[^>]*>(.*?)</script>", re.S | re.I)
_SPACES = re.compile(r"[ \t\f\v]+")
_SKIPPED = frozenset({"script", "style", "noscript", "iframe", "ins", "button"})
_ARTICLE_SKIPPED = frozenset({"script", "style", "noscript", "iframe", "ins"})
_INLINE = frozenset({"br", "b", "strong", "i", "em", "u", "span", "font", "sup", "sub", "small"})


def _normalize(url: str) -> str | None:
    """Return the https form of a URL on the site, without a trailing slash, or None."""
    try:
        parts = urlsplit(url)
        host = parts.hostname
    except TypeError, ValueError:
        return None
    if parts.scheme not in ("http", "https") or host not in _HOSTS or parts.query:
        return None
    if parts.username or parts.password:
        return None
    path = parts.path or "/"
    if "\\" in path or "//" in path or re.search(r"%2f|%5c", path, re.I):
        return None
    if any(part in {".", ".."} for part in unquote(path).split("/")):
        return None
    return BASE + (path.rstrip("/") or "/")


def _kind(url: str | None) -> str | None:
    """Return 'directory', 'sitemap', 'artist', 'album' or 'song' for a normalized URL, or None."""
    if not url or not url.startswith(BASE + "/"):
        return None
    path = url[len(BASE) :]
    if path == "/" or _DIRECTORY.fullmatch(path):
        return "directory"
    if _SITEMAP.fullmatch(path):
        return "sitemap"
    found = _PATH.fullmatch(path)
    if found is None or found[1].lower() in _RESERVED:
        return None
    first, rest = found[1], found[2]
    if rest is None:
        return None if first.startswith("paroles-") else "artist"
    if first.startswith("paroles-"):
        return (
            "album" if _ALBUM.fullmatch(rest) and re.fullmatch("paroles-" + _SLUG, first) else None
        )
    if rest == "traduction-paroles":
        return "directory"
    return "song" if _SONG.fullmatch(rest) else None


def canonicalize(url: str) -> str | None:
    """Return the one form of a catalog page that the crawl stores, or None."""
    page = _normalize(url)
    return page if _kind(page) else None


def song_id(url: str) -> str | None:
    """Return `<artist>/paroles-<song>` for a song page, or None."""
    page = canonicalize(url)
    return page[len(BASE) + 1 :] if page and _kind(page) == "song" else None


def is_listing(url: str) -> bool:
    """Return True for a directory, a sitemap, an artist page or an album page."""
    return _kind(canonicalize(url)) in ("directory", "sitemap", "artist", "album")


def is_artist_page(url: str) -> bool:
    """Return True for an artist page, page 1 or a later page."""
    return _kind(canonicalize(url)) == "artist"


def _schemas(html: str) -> list[dict]:
    """Return every JSON-LD object of a page, with the objects of a `@graph`."""
    found: list[dict] = []
    for block in _SCHEMA.findall(html):
        try:
            value = json.loads(block)
        except ValueError:
            continue
        for item in value if isinstance(value, list) else [value]:
            if isinstance(item, dict) and "@graph" in item:
                found.extend(part for part in item["@graph"] if isinstance(part, dict))
            elif isinstance(item, dict):
                found.append(item)
    return found


def crawl_urls(html: str, page_url: str) -> list[str]:
    """Return the catalog pages that a page links to, in page order.

    A sitemap gives its `loc` entries. An artist page links its page 1 as `/<artist>-1`,
    which redirects to `/<artist>`, so the reader gives `/<artist>` (the JSON-LD url).
    """
    page = canonicalize(page_url) or page_url
    kind = _kind(page)
    hrefs = _LOC.findall(html) if kind == "sitemap" else [href for href, _ in page_links(html)]
    profile = None
    if kind == "artist":
        groups = [item for item in _schemas(html) if item.get("@type") in ("MusicGroup", "Person")]
        profile = canonicalize(str(groups[0].get("url") or "")) if groups else None
    found: dict[str, None] = {}
    for href in hrefs:
        link = canonicalize(urljoin(page, href.strip()))
        if link and profile and link == profile + "-1":
            link = profile
        if link:
            found[link] = None
    return list(found)


def _stream(nodes: list) -> str:
    """Return the text of nodes.

    A line ends only at `br` or at the edge of a `p` or `div`; a newline in the page
    source is a space.
    """
    parts: list[str] = []
    stack = [iter(nodes)]
    closing: list[str] = []
    while stack:
        child = next(stack[-1], None)
        if child is None:
            stack.pop()
            if closing:
                parts.append(closing.pop())
        elif isinstance(child, str):
            parts.append(child.replace("\r", " ").replace("\n", " "))
        elif child.tag == "br":
            parts.append("\n")
        elif child.tag not in _SKIPPED:
            end = "\n" if child.tag in ("p", "div") else ""
            parts.append(end)
            closing.append(end)
            stack.append(iter(child.children))
    return "".join(parts)


def _fold(text: str) -> str:
    """Return the text with one kind of line end, single spaces and at most one empty line."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " ")
    text = text.replace("\u200b", "")
    lines = [_SPACES.sub(" ", line).strip() for line in text.split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip("\n")


def _lyric_block(article: Element) -> tuple[str, str, int]:
    """Return the lyric text of `article.lyrics`, '' or the reason to hold it, and the chunk count.

    Ads, the title and the commentary carry attributes; they end a chunk. Text next to
    `div` chunks is an unknown layout.
    """
    held = ""
    parts: list[tuple[str, str]] = []
    bare: list = []
    chunks = 0

    def flush() -> None:
        if any(n.strip() if isinstance(n, str) else n.text() for n in bare):
            parts.append(("bare", _stream(bare)))
        bare.clear()

    for child in article.children:
        if isinstance(child, str) or (not child.attrs and child.tag in _INLINE):
            bare.append(child)
        elif child.attrs or child.tag in _ARTICLE_SKIPPED:
            flush()
        elif child.tag != "div":
            if child.text():
                held = held or "lyric_block_layout_unknown"
        else:
            flush()
            parts.append(("div", _stream(child.children)))
            chunks += 1
    flush()
    if chunks and any(kind == "bare" for kind, _ in parts):
        held = held or "lyric_text_outside_blocks"
    text = ""
    for _, raw in parts:
        text += raw if not text or text.rstrip(" \t").endswith("\n") else "\n" + raw
    return _fold(text), held, len(parts)


def _identity(tree: Element, source: str) -> str:
    """Return '' when the page is the requested page, or the reason it is not."""
    link = next(
        (
            item
            for item in tree.find_all("link")
            if " ".join(item.attrs.get("rel", "").split()) == "canonical" and "href" in item.attrs
        ),
        None,
    )
    if link is None:
        return ""
    page = urljoin(source, link.attrs["href"].strip())
    if urlsplit(page).path in ("", "/") and source != BASE + "/":
        return "not_found"
    host = urlsplit(page).hostname
    return "" if host in _HOSTS and _normalize(page) == source else "other_page"


def _featured(header: Element, source: str) -> list[tuple[str | None, str]]:
    """Return the featured artists (artist id or None, name) of a song header."""
    box = header.find(cls="song-header-feat")
    if box is None:
        return []
    found: list[tuple[str | None, str]] = []
    for anchor in box.find_all("a"):
        if "href" not in anchor.attrs or not anchor.text():
            continue
        target = canonicalize(urljoin(source, anchor.attrs["href"]))
        slug = target[len(BASE) + 1 :] if target and _kind(target) == "artist" else None
        found.append((slug, anchor.text()))
    rest = _FEATURING.sub("", box.text(lambda element: element.tag == "a")).strip()
    if rest and not _NAME_GLUE.fullmatch(rest):
        found.append((None, rest))
    return found


def _album(header: Element, source: str) -> str | None:
    """Return the album name that a song header links, or None."""
    for box in header.find_all("p", "song-album"):
        for anchor in box.find_all("a"):
            if "href" in anchor.attrs:
                target = canonicalize(urljoin(source, anchor.attrs["href"]))
                return (anchor.text() or None) if target else None
    return None


def _lyric(holder: Element) -> tuple[str, str]:
    """Return the lyric text and '', or '' and the reason that the page gives no lyric."""
    articles = holder.find_all("article", "lyrics")
    if len(articles) != 1:
        return "", "lyric_block_missing" if not articles else "lyric_block_ambiguous"
    article = articles[0]
    text, held, chunks = _lyric_block(article)
    if held:
        return "", held
    notice = any(element.attrs.get("id") == "ss_missing_lyrics" for element in article.elements())
    notice = notice or any(
        isinstance(child, Element) and child.tag == "p" and _NO_LYRIC_YET.search(child.text())
        for child in article.children
    )
    if not text:
        return "", "no_lyric_yet" if notice else "lyric_text_empty"
    if "�" in text:
        return "", "replacement_character_in_text"
    lines = [line for line in text.split("\n") if line.strip()]
    if len(lines) <= 2 and all(_INSTRUMENTAL_NOTE.search(line) for line in lines):
        return "", "instrumental"
    return text, ""


def parse_song(html: str, url: str) -> tuple[dict | None, list[tuple[str | None, str]], str]:
    """Return the row, the performers (artist id, name) and '', or None, [] and the reason."""
    source = canonicalize(url)
    if source is None or _kind(source) != "song":
        return None, [], "not_song_page"
    if source.endswith("-traduction"):
        return None, [], "translation"
    tree = page_tree(html)
    reason = _identity(tree, source)
    if reason:
        return None, [], reason
    holder = next((e for e in tree.elements() if e.attrs.get("id") == "holder-content"), None)
    if tree.find("title") is None or holder is None:
        return None, [], "error_page"
    header = holder.find("div", "song-header")
    heading = header.find("h1") if header is not None else None
    link = None
    if heading is not None:
        link = next(
            (a for a in heading.find_all("a", "song-header-artist") if "href" in a.attrs), None
        )
    if header is None or heading is None or link is None:
        return None, [], "no_heading"
    artist_url = canonicalize(urljoin(source, link.attrs["href"]))
    if artist_url is None or _kind(artist_url) != "artist" or not link.text():
        return None, [], "no_artist"
    title = _HEADING.fullmatch(heading.text(lambda element: element is link))
    if title is None:
        return None, [], "no_title"
    recordings = [item for item in _schemas(html) if item.get("@type") == "MusicRecording"]
    if len(recordings) > 1:
        return None, [], "json_ld_ambiguous"
    if recordings and _normalize(str(recordings[0].get("url") or "")) != source:
        return None, [], "other_page"
    text, reason = _lyric(holder)
    if reason:
        return None, [], reason
    date = recordings[0].get("datePublished") if recordings else None
    year = re.match(r"(\d{4})", date) if isinstance(date, str) else None
    artists = [(artist_url[len(BASE) + 1 :], link.text()), *_featured(header, source)]
    return song_row(
        sys.modules[__name__],
        source,
        title[1],
        artists,
        text.split("\n"),
        album_name=_album(header, source),
        release_year_raw=year[1] if year else None,
    )
