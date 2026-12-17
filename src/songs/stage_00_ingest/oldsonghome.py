"""Read Old Song Home sheet music sitemaps and Thai lyric posts.

The sitemap URL identifies a request. The WordPress post ID identifies the
recording in the dump. Match a separate performer heading to the post metadata.
"""

import re
import sys
import unicodedata
from collections.abc import Iterator
from urllib.parse import quote_from_bytes, unquote_to_bytes, urlsplit
from xml.etree import ElementTree

from songs.stage_00_ingest.site_pages import Element, page_tree, song_row, verse_text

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
_SINGER = re.compile(r"(?:(?:ขับร้อง(?:โดย)?|ร้องโดย|ศิลปิน)[\s:：–—-]+|artist\s*[:：]\s*)(.+)", re.I)
_SINGER_LIST = re.compile(r"ขับร้องโดย\s*[:：]")
_SUFFIX = re.compile(r"(.+?)[\s:：–—-]+(?:ขับร้อง|ร้อง|ร้องนำ)")
_METADATA = re.compile(
    r"^(?:(?:คําร้อง|เนื้อร้อง|ทํานอง(?:เพลง|โดย)?|เรียบเรียง(?:เสียงประสาน)?|ผู้แต่ง|แต่งโดย"
    r"|อัลบั้ม|ผลงาน(?:เพลง)?|จังหวะ|ค่าย|สังกัด|บทประพันธ์)(?:[\s:./–—-]|$)"
    r"|เพลงประกอบ|จากภาพยนตร์เรื่อง|\(บันทึกเสียงครั้งแรก"
    r"|(?:album|ablum|ประเภท)\s*:)",
    re.I,
)
_TITLE_FIELD = re.compile(r"title\s*[:：]\s*(.+)", re.I)
_TRANSLATION = re.compile(r"^(?:แปลเพลง|คำแปล|เนื้อเพลงแปล|translation\b)", re.I)
_THANKS = re.compile(r"^[(<]ขอบคุณ\s*(?:\.{2,}|…|คุณ)")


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


def _names(text: str) -> list[str]:
    return [
        name.strip()
        for name in re.split(r"[,、]|\s+(?:และ|คู่กับ|กับ|&|ขับร้องโดย)\s+", text)
        if any(char.isalpha() for char in name)
    ]


def _performers(line: str) -> list[str]:
    match = _SINGER.fullmatch(line) or _SUFFIX.fullmatch(line)
    return _names(match[1]) if match else []


def _title(text: str) -> str:
    return re.sub(r"^เนื้อเพลง[\s:：-]+", "", text).strip()


def _title_key(text: str) -> str:
    return unicodedata.normalize("NFKC", _title(text)).replace("“", "").replace("”", "")


def _metadata(line: str) -> bool:
    return bool(_METADATA.match(unicodedata.normalize("NFKC", line)))


def _bold(paragraph: Element, line: str) -> bool:
    return any(line in node.text() for node in paragraph.find_all("strong"))


def _separate_credit(
    article: Element, entry: Element, title: str, paragraph: Element, line: str
) -> bool:
    """Check a separate name against the post title, artist field or tags."""
    heading = entry.find("h1")
    if not heading or line.startswith("เพลง") or _title_key(line) == _title_key(heading.text()):
        return False
    inner = _title_key(heading.text())
    outer = _title_key(title)
    if outer == inner + " " + unicodedata.normalize("NFKC", line):
        return True
    if inner != outer:
        return False
    directive = entry.find("p", "directive")
    if directive and _performers(directive.text()) == _names(line):
        return True
    return _bold(paragraph, line) and any(
        tag.attrs.get("rel") == "tag" and tag.text() == line for tag in article.find_all("a")
    )


def _blocks(entry: Element) -> Iterator[tuple[Element, str]]:
    """Read table headers and paragraphs once, even when a paragraph contains others."""
    block = Element("p", {}, None)
    for child in entry.children:
        if isinstance(child, Element) and (
            child.tag in {"p", "td"} or child.find("p") or child.find("td")
        ):
            if entry.tag == "p" or (entry.tag == "td" and _SINGER.match(block.text())):
                yield entry, verse_text(block)
            block.children.clear()
            if "oso-meta" not in child.classes():
                yield from _blocks(child)
            continue
        block.children.append(child)
    if entry.tag == "p" or (entry.tag == "td" and _SINGER.match(block.text())):
        yield entry, verse_text(block)


def _confirmed_url(root: Element, key: str, post_id: str) -> bool:
    """Accept a change to the Thai section only with matching post and sharing links."""
    body = root.find("body")
    if body and f"postid-{post_id}" not in body.classes():
        return False
    links = root.find_all("link")
    canonical = [n.attrs.get("href", "") for n in links if n.attrs.get("rel") == "canonical"]
    if len(canonical) != 1:
        return False
    target = song_id(canonical[0])
    if target == key:
        return True
    section, _, slug = key.partition("/")
    thai = quote_from_bytes("เนื้อเพลง/".encode())
    if not body or section != "lyrics" or target != thai + slug:
        return False
    short = [n.attrs.get("href") for n in links if n.attrs.get("rel") == "shortlink"]
    shared = [
        n.attrs.get("content") for n in root.find_all("meta") if n.attrs.get("property") == "og:url"
    ]
    return short == [f"{BASE}/?p={post_id}"] and shared == canonical


def _unsupported_layout(entry: Element) -> bool:
    """Hold pages where a paragraph reader would omit part of the song."""
    if entry.find("pre"):
        return True
    return any(
        child.text(lambda node: node.tag in {"p", "h1", "a", "td", "iframe"})
        for child in entry.children
        if isinstance(child, Element)
        and child.tag == "div"
        and "post-thumbnail" not in child.classes()
    )


def _content(blocks: list[tuple[Element, list[str]]]) -> Iterator[tuple[Element, list[str]]]:
    """Stop before the contributor note and the links and credits that follow it."""
    for paragraph, block in blocks:
        if "comment" in paragraph.classes():
            continue
        for index, line in enumerate(block):
            if _THANKS.match(line):
                yield paragraph, block[:index]
                return
        yield paragraph, block


def parse_song(html: str, url: str) -> tuple[dict | None, list[tuple[None, str]], str]:
    """Separate the title and performer lines from the verses in the article."""
    key = song_id(url)
    if not key:
        return None, [], "not_song_page"
    root = page_tree(_BREAK.sub("<br>", html))
    article = root.find("article", "type-crd_sheet_music")
    if not article:
        return None, [], "no_song_article"
    post = re.fullmatch(r"post-([1-9][0-9]*)", article.attrs.get("id", ""))
    if not post:
        return None, [], "no_post_id"
    if not _confirmed_url(root, key, post[1]):
        return None, [], "unconfirmed_version"
    heading = article.find("h1", "oso-title")
    title = _title(heading.text()) if heading else ""
    if not title:
        return None, [], "no_title"
    entry = article.find("div", "oso-entry")
    if not entry:
        return None, [], "no_lyric_block"
    headings = [title, *(node.text() for node in entry.elements() if node.tag in {"h1", "h2"})]
    if any(_TRANSLATION.match(h) or re.search(r"\sแปล(?:เพลง|ไทย|ภาษาไทย)", h) for h in headings):
        return None, [], "translation_label"
    if entry.find("table", "verse-line") or any(_title(h).startswith("คอร์ดเพลง") for h in headings):
        return None, [], "chord_sheet"
    if _unsupported_layout(entry):
        return None, [], "unsupported_layout"

    blocks = [(p, [" ".join(s.split()) for s in t.strip().splitlines()]) for p, t in _blocks(entry)]
    if any(_TRANSLATION.match(line) for _, block in blocks for line in block):
        return None, [], "translation_label"
    artists: list[str] = []
    directive: list[str] = []
    lines: list[str] = []
    for paragraph, block in _content(blocks):
        if "directive" in paragraph.classes():
            if not lines:
                directive = _performers(paragraph.text())
            continue
        verse = []
        for index, line in enumerate(block):
            if _title(line).startswith("คอร์ดเพลง"):
                return None, [], "chord_sheet"
            if not lines and not verse:
                if (
                    not line
                    or _metadata(line)
                    or (line.endswith(" กีตาร์") and _bold(paragraph, line))
                ):
                    continue
                if _SINGER_LIST.fullmatch(line):
                    names = [name for name in block[index + 1 :] if name]
                    if not names or any(
                        not _bold(paragraph, name)
                        or _metadata(name)
                        or _performers(name)
                        or not _names(name)
                        for name in names
                    ):
                        return None, [], "no_artist"
                    artists.extend(names)
                    break
                if names := _performers(line):
                    artists.extend(names)
                    continue
                if field := _TITLE_FIELD.fullmatch(line):
                    expected, given = _title_key(title), _title_key(field[1])
                    if expected != given and not expected.startswith(given + " เพลงประกอบ"):
                        return None, [], "title_mismatch"
                    title = field[1]
                    continue
                if (
                    index
                    and block[index - 1].startswith("ขับร้อง")
                    and _performers(block[index - 1])
                    and _bold(paragraph, line)
                ):
                    artists.extend(_names(line))
                    continue
                if not artists and _title_key(line) == _title_key(title):
                    continue
                if (
                    not artists
                    and all(
                        not rest or _metadata(rest) or _performers(rest)
                        for rest in block[index + 1 :]
                    )
                    and _separate_credit(article, entry, title, paragraph, line)
                ):
                    artists.extend(_names(line))
                    title = title.removesuffix(" " + line)
                    continue
                if (
                    not artists
                    and title.startswith(_title(line) + " ")
                    and paragraph.find("strong")
                ):
                    title = _title(line)
                    continue
                if directive and not artists and paragraph.find("strong"):
                    return None, [], "unconfirmed_artist"
            verse.append(line)
        if verse:
            if lines:
                lines.append("")
            lines.extend(verse)
    artists = list(dict.fromkeys(artists or directive))
    if not artists or any("เพลงประกอบ" in name for name in artists):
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
