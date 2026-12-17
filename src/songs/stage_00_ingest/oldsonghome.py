"""Read Old Song Home sheet music sitemaps and Thai lyric posts.

The sitemap URL identifies a request. The WordPress post ID identifies the
recording in the dump. Only explicit singing credits identify performers.
"""

import re
import sys
from urllib.parse import quote_from_bytes, unquote_to_bytes, urlsplit
from xml.etree import ElementTree

from songs.stage_00_ingest.site_pages import page_tree, song_row, verse_text

SOURCE = "oldsonghome"
BASE = "https://oldsonghome.com"
INDEX = BASE + "/sitemap_index.xml"
SEEDS = (INDEX,)
REQUIRE_REQUEST_LIMIT = True
LISTINGS_FIRST = True
ARTIST_URL = None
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
INSTRUMENTAL = frozenset({"instrumental", "บรรเลง"})
TITLE_KINDS = ()
_SHEET = re.compile(re.escape(BASE) + r"/crd_sheet_music-sitemap[0-9]*\.xml")
_SLUG = re.compile(r"[^/\\?#%.\s\x00-\x1f]+")
_CUT_ESCAPE = re.compile(rb"%[0-9a-fA-F]?$")
_BREAK = re.compile(r"<br\s*/?>[ \t]*(?:\r\n?|\n)", re.I)
_SINGER = re.compile(r"(?:ขับร้อง(?:โดย)?|ร้องโดย|ศิลปิน)[\s:：–—-]+(.+)")
_SUFFIX = re.compile(r"(.+?)[\s:：–—-]+(?:ขับร้อง|ร้อง)")
_WRITER = re.compile(r"^(?:คำร้อง|ทำนอง|เรียบเรียง|ผู้แต่ง|แต่งโดย|อัลบั้ม)(?:[\s:：/–—-]|$)")
_TRANSLATION = re.compile(r"^(?:แปลเพลง|คำแปล|เนื้อเพลงแปล|translation\b)", re.I)


def _valid_slug(raw: bytes) -> bool:
    """Some WordPress slugs end inside a percent escape or a Thai character at 200 bytes."""
    tail = _CUT_ESCAPE.search(raw)
    encoded_length = len(quote_from_bytes(raw)) - (2 if tail else 0)
    if tail and encoded_length != 200:
        return False
    prefix = raw[: tail.start()] if tail else raw
    try:
        text = prefix.decode("utf-8")
    except UnicodeDecodeError as error:
        if encoded_length != 200 or error.reason != "unexpected end of data":
            return False
        text = prefix[: error.start].decode("utf-8")
    return bool(_SLUG.fullmatch(text.removesuffix("\u00a0")))


def song_id(url: str) -> str | None:
    """Return the encoded section and slug without replacing incomplete characters."""
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.netloc != "oldsonghome.com" or parts.query:
        return None
    path = parts.path.removesuffix("/").split("/")
    if len(path) != 3 or path[0]:
        return None
    section = unquote_to_bytes(path[1])
    slug = unquote_to_bytes(path[2])
    if section not in (b"lyrics", "เนื้อเพลง".encode()) or not _valid_slug(slug):
        return None
    return quote_from_bytes(section + b"/" + slug)


def canonicalize(url: str) -> str | None:
    if url == INDEX or _SHEET.fullmatch(url):
        return url
    key = song_id(url)
    return f"{BASE}/{key}/" if key else None


def is_artist_page(url: str) -> bool:
    return False


def crawl_urls(html: str, page_url: str) -> list[str]:
    """Read only top-level locations. Ignore images, tags and unrelated sitemaps."""
    index = page_url == INDEX
    if not index and not _SHEET.fullmatch(page_url):
        return []
    try:
        root = ElementTree.fromstring(html)
    except ElementTree.ParseError as error:
        raise ValueError("Invalid Old Song Home sitemap XML") from error
    container, item = ("sitemapindex", "sitemap") if index else ("urlset", "url")
    if root.tag.split("}")[-1] != container:
        raise ValueError("Unexpected Old Song Home sitemap type")
    urls: list[str] = []
    for entry in root.findall(f"{{*}}{item}"):
        link = (entry.findtext("{*}loc") or "").strip()
        if not link:
            raise ValueError("Missing Old Song Home sitemap location")
        if index:
            if _SHEET.fullmatch(link):
                urls.append(link)
            continue
        key = song_id(link)
        if not key:
            raise ValueError("Unexpected song URL in the Old Song Home sitemap")
        urls.append(f"{BASE}/{key}/")
    if not urls:
        raise ValueError("No Old Song Home sitemap entries")
    return list(dict.fromkeys(urls))


def _performers(line: str) -> list[str]:
    match = _SINGER.fullmatch(line) or _SUFFIX.fullmatch(line)
    if not match:
        return []
    return [
        name.strip() for name in re.split(r"[,、]|\s+(?:และ|คู่กับ|&)\s+", match[1]) if name.strip()
    ]


def _title(text: str) -> str:
    return re.sub(r"^เนื้อเพลง[\s:：-]+", "", text).strip()


def parse_song(html: str, url: str) -> tuple[dict | None, list[tuple[None, str]], str]:
    """Separate the title and performer lines from the verses in the article."""
    key = song_id(url)
    if not key:
        return None, [], "not_song_page"
    root = page_tree(_BREAK.sub("<br>", html))
    canonical = [
        link.attrs.get("href", "")
        for link in root.find_all("link")
        if link.attrs.get("rel") == "canonical"
    ]
    if len(canonical) != 1 or song_id(canonical[0]) != key:
        return None, [], "unconfirmed_version"
    article = root.find("article", "type-crd_sheet_music")
    if not article:
        return None, [], "no_song_article"
    post = re.fullmatch(r"post-([1-9][0-9]*)", article.attrs.get("id", ""))
    if not post:
        return None, [], "no_post_id"
    body = root.find("body")
    if body and f"postid-{post[1]}" not in body.classes():
        return None, [], "unconfirmed_version"
    heading = article.find("h1", "oso-title")
    title = _title(heading.text()) if heading else ""
    if not title:
        return None, [], "no_title"
    entry = article.find("div", "oso-entry")
    if not entry:
        return None, [], "no_lyric_block"
    if _TRANSLATION.match(title) or any(
        _TRANSLATION.match(node.text()) for node in entry.find_all() if node.tag in {"h1", "h2"}
    ):
        return None, [], "translation_label"

    artists: list[str] = []
    lines: list[str] = []
    for paragraph in entry.find_all("p"):
        if "oso-meta" in paragraph.classes():
            continue
        verse = []
        for raw in verse_text(paragraph).strip().splitlines():
            line = " ".join(raw.split())
            if _TRANSLATION.match(line):
                return None, [], "translation_label"
            if not lines and not verse:
                if not line or _WRITER.match(line):
                    continue
                if names := _performers(line):
                    artists.extend(names)
                    continue
                if not artists and _title(line) == title:
                    continue
                if (
                    not artists
                    and title.startswith(_title(line) + " ")
                    and paragraph.find("strong")
                ):
                    title = _title(line)
                    continue
            verse.append(line)
        if verse:
            if lines:
                lines.append("")
            lines.extend(verse)
    if not artists:
        return None, [], "no_artist"
    for separator in (" - ", " – ", " "):
        suffix = separator + " ".join(artists)
        if title.endswith(suffix):
            title = title.removesuffix(suffix)
            break
    return song_row(
        sys.modules[__name__],
        url,
        title,
        [(None, artist) for artist in artists],
        lines,
        provider_song_id=post[1],
    )
