"""Read Old Song Home sheet music sitemaps and Thai lyric posts.

The sitemap URL identifies a request. The WordPress post ID identifies the
recording in the dump. Match a separate performer heading to the post metadata.
"""

import re
import sys
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass, field
from urllib.parse import quote_from_bytes, unquote, unquote_to_bytes, urlsplit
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
_SINGER = re.compile(
    r"(?:(?:ขับร้อง(?:\s*โดย)?|ร้องโดย|ศิลปิน)[\s:：.–—-]+|artist\s*[:：]\s*)(.+)", re.I
)
_SINGER_LIST = re.compile(r"ขับร้องโดย\s*[:：]")
_SUFFIX = re.compile(r"(.+?)[\s:：–—-]+(?:ขับร้อง|ร้อง|ร้องนำ)")
_METADATA = re.compile(
    r"^(?:(?:คําร้อง|เนื้อร้อง(?:โดย)?|ทํานอง(?:เพลง|โดย)?|เรียบเรียง(?:เสียงประสาน)?|ผู้แต่ง|แต่งโดย"
    r"|อัลบั้ม|ผลงาน(?:เพลง(?:ของ)?)?|จังหวะ|ค่าย|สังกัด|บทประพันธ์)(?:[\s:./–—-]|$)"
    r"|เพลงประกอบ|ผู้แต่งเนื้อเพลง|\(บันทึกเสียงครั้งแรก|ทํานองเพลง(?:จีน|ต่างประเทศ)"
    r"|(?:album|ablum|ประเภท)\s*:)",
    re.I,
)
_TITLE_FIELD = re.compile(r"title\s*[:：]\s*(.+)", re.I)
_TRANSLATION = re.compile(r"^(?:แปลเพลง|คำแปล|เนื้อเพลงแปล|translation\b)", re.I)
_THANKS = re.compile(r"^(?:[(<]ขอบคุณ\s*(?:\.{2,}|…|คุณ)|ขอบคุณ\s*\.{2,}\s*คุณ)")
_CHORD_LABEL = re.compile(r"^(?:เนื้อเพลง[\s/:：-]*)?คอร์ดเพลง")
_CHORD_LINE = re.compile(r"(?:[A-G][#b]?(?:maj|sus|dim|add)?m?\d*(?:/[A-G][#b]?)?\s*)+")
_SCORE_MARK = re.compile(
    r"(?i:intro|instru|solo|times?)|ซ้ำ|ดนตรี"
    r"|[A-G][#b]?(?:m?maj|sus|dim|add|m|M)?\d*(?:sus\d*|b\d+|\(add\d+\))?"
    r"|\((?:\*,[’']til )?fade\)|\(\d+ ครั้ง\)"
    r"|[\s/|*:.,+…()\[\]0-9–—\-{}]"
)
_CREDIT_WORD = re.compile(
    r"ศิลปิน|อัลบั้ม|ทำนอง|เนื้อร้อง|คำร้อง|คําร้อง|เพลงประกอบ|คอร์ดเพลง|เนื้อเพลง"
    r"|(?<![ก-๙])ขับร้อง|ขับร้อง(?![ก-๙])"
)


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
    if line.startswith("นักร้องรับเชิญ "):
        return _names(line.removeprefix("นักร้องรับเชิญ "))
    match = _SINGER.fullmatch(line) or _SUFFIX.fullmatch(line)
    return _names(match[1]) if match else []


def _title(text: str) -> str:
    return re.sub(r"^เนื้อเพลง[\s:：-]+", "", text).strip()


def _title_key(text: str) -> str:
    return unicodedata.normalize("NFKC", _title(text)).replace("“", "").replace("”", "")


def _sheet_title(text: str) -> str:
    if not _CHORD_LABEL.match(text):
        return text
    return _title(_CHORD_LABEL.sub("", text).lstrip(" /:：–—-"))


def _matches_title(title: str, given: str, fields: list[str]) -> bool:
    """Check extra title words against the credits in the same header."""
    outer, inner = _title_key(title), _title_key(given)
    if outer == inner or outer.startswith((inner + " เพลงประกอบ", "เพลง " + inner + " เพลงประกอบ")):
        return True
    if re.search(r" \(ประกอบภาพยนต(?:ร์|์) [^()]+\)$", inner):
        return outer == inner.replace(" (", " ", 1)[:-1]
    if outer.startswith(inner + " "):
        suffix = outer[len(inner) :].strip(" –-")
        if not suffix:
            return False
        for line in fields:
            if any(
                _name_key(suffix) == _name_key(name) or name.endswith("(" + suffix + ")")
                for name in _performers(line)
            ):
                return True
            album = re.fullmatch(r"Album\s*:\s*(.+)", line, re.I)
            if album and suffix == _title_key(album[1]):
                return True
    return inner == outer + " (เพลงโฆษณา)" and any(
        re.match(r"Album\s*:\s*เพลงโฆษณา", s, re.I) for s in fields
    )


def _metadata(line: str) -> bool:
    return (
        bool(_METADATA.match(unicodedata.normalize("NFKC", line)))
        or line.endswith(
            (" เรียบเรียง", " เรียบเรียงเสียงประสาน", " เรียบเรียง คำร้อง ทำนอง", " เนื้อร้อง-ทำนอง")
        )
        or line.startswith(
            ("ดนตรี:", "ดนตรี โดย ", "จากภาพยนตร์", "เพลงไตเติ้ล ", "รางวัลตุ๊กตาทอง ", "เพลงโฆษณา", "ชุด ")
        )
    )


def _bold(paragraph: Element, line: str) -> bool:
    return any(line in node.text() for node in paragraph.find_all("strong"))


def _name_key(name: str) -> str:
    """Compare band names with and without the Thai word for band."""
    name = re.sub(r"^วง(?:ดนตรี)?\s*", "", name)
    name = re.sub(r"\s+\([A-Za-z][^()]*\)$", "", name)
    return re.sub(r"[\s.–—-]", "", unicodedata.normalize("NFKC", name)).casefold()


def _artist_link(paragraph: Element, line: str, *, tagged: bool = False) -> bool:
    for link in paragraph.find_all("a"):
        if link.text() != line:
            continue
        href = unquote(link.attrs.get("href", "").removeprefix(BASE))
        if re.fullmatch(r"/(?:artist|ศิลปิน)/[^/?#]+/?", href):
            return True
        if tagged and re.fullmatch(r"/artist/[^/?#]+/[^/?#]+/?", href):
            return True
        if (
            _bold(paragraph, line)
            and re.fullmatch(r"/[^/?#]+/?", href)
            and _name_key(href.strip("/")) == _name_key(line)
            and _name_key(line)
        ):
            return True
    return False


def _separate_credit(
    article: Element, entry: Element, title: str, inner: str, paragraph: Element, line: str
) -> bool:
    """Check a separate name against the post title, artist field, artist link or tags."""
    if (
        not inner
        or not _names(line)
        or line.startswith("เพลง")
        or _title_key(line) == _title_key(inner)
    ):
        return False
    outer = _title_key(title)
    base = _title_key(inner)
    if not base or not (outer == base or outer.startswith(base + " ")):
        return False
    suffix = outer[len(base) :].strip()
    if suffix and _name_key(suffix) and _name_key(suffix) == _name_key(line):
        return True
    if _artist_link(paragraph, line):
        return True
    directive = entry.find("p", "directive")
    if directive and (names := _performers(directive.text())):
        if names == _names(line) or (
            len(names) == 1 and _bold(paragraph, line) and line.endswith(" " + names[0])
        ):
            return True
    marked = _bold(paragraph, line) or any(
        _name_key(node.text()) == _name_key(line)
        for node in paragraph.elements()
        if node.tag in {"a", "b", "span"}
    )
    if not marked or (suffix and not line.startswith(suffix + " ")):
        return False
    tags = {_name_key(tag.text()) for tag in article.find_all("a") if tag.attrs.get("rel") == "tag"}
    return all(_name_key(name) in tags for name in _names(line))


def _blocks(entry: Element, *, divisions: bool = False) -> Iterator[tuple[Element, str]]:
    """Read table headers and paragraphs once, even when a paragraph contains others."""
    block = Element("p", {}, None)
    containers = {"p", "td", "pre", "div"} if divisions else {"p", "td"}
    is_text = entry.tag == "p" or (
        divisions and entry.tag in {"div", "pre"} and "oso-entry" not in entry.classes()
    )
    for child in entry.children:
        if isinstance(child, Element) and child.tag in {"h1", "h2", "h3"}:
            if child.tag == "h3" and _performers(child.text()):
                yield child, child.text()
            elif child.tag == "h1" and child.find("br"):
                header = verse_text(child).splitlines()
                if any(_performers(line.strip()) for line in header[1:]):
                    yield child, "\n".join(header[1:])
            continue
        if isinstance(child, Element) and (
            child.tag in containers or child.find("p") or child.find("td")
        ):
            if is_text or (entry.tag == "td" and _SINGER.match(block.text())):
                yield entry, verse_text(block)
            block.children.clear()
            if not {"oso-meta", "post-thumbnail"}.intersection(child.classes()):
                yield from _blocks(child, divisions=divisions)
            continue
        if (
            entry.tag == "td"
            and isinstance(child, Element)
            and child.tag == "span"
            and block.children
            and isinstance(previous := block.children[-1], Element)
            and previous.tag == "span"
            and _TITLE_FIELD.fullmatch(previous.text())
        ):
            block.children.append(Element("br", {}, block))
        block.children.append(child)
    if is_text or (entry.tag == "td" and _SINGER.match(block.text())):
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


def _single_column(entry: Element, columns: Element) -> bool:
    """Require a singer above one text column and one empty column."""
    cells = columns.find_all("div", "two")
    if len(cells) != 2 or len(entry.find_all("div", "cols")) != 1:
        return False
    filled = [cell for cell in cells if cell.text()]
    if len(filled) != 1 or filled[0].text() != columns.text():
        return False
    paragraphs = filled[0].find_all("p")
    header = entry.find_all("p", "lyrics")
    if not paragraphs or not header or not _performers(header[-1].text()):
        return False
    text = "".join(verse_text(p) for p in header + paragraphs)
    return "".join(text.split()) == "".join(verse_text(entry).split())


def _layout(entry: Element) -> str:
    """Recognize verse divisions and plain Thai text. Hold mixed columns and chord notation."""
    columns = entry.find("div", "cols")
    if entry.find("hr") or (columns and not _single_column(entry, columns)):
        return "unsupported"
    pre = entry.find_all("pre")
    if pre:
        if (
            len(pre) != 1
            or not re.search(r"[ก-ฮ]", pre[0].text())
            or re.search(r"[a-zA-Z]", pre[0].text())
            or len(verse_text(pre[0]).splitlines()) < 2
        ):
            return "unsupported"
        return "divisions"
    extra = [
        child
        for child in entry.children
        if isinstance(child, Element)
        and child.tag == "div"
        and "post-thumbnail" not in child.classes()
        and child.text(lambda node: node.tag in {"p", "h1", "a", "td", "iframe"})
    ]
    if not extra:
        return "paragraphs"
    if not (len(extra) > 1 or extra[0].find("br")):
        return "unsupported"
    return "divisions"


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


@dataclass
class _Header:
    """Read the credits until the first line of the song."""

    article: Element
    entry: Element
    title: str
    inner: str = ""
    artists: list[str] = field(default_factory=list)
    directive: list[str] = field(default_factory=list)
    fields: list[str] = field(default_factory=list)

    def read_heading(self, first_block: Element | None) -> None:
        heading = self.entry.find("h1")
        if not heading:
            return
        self.inner = _title(verse_text(heading).strip().partition("\n")[0])
        if _CHORD_LABEL.match(self.inner):
            self.inner = _sheet_title(self.inner)
        if _title_key(self.inner) != _title_key(self.title):
            return
        directive = self.entry.find("p", "directive")
        if directive:
            self.directive = _performers(directive.text())
        elif (
            first_block
            and "song-title" in heading.classes()
            and "comment" in first_block.classes()
            and any(
                tag.attrs.get("rel") == "tag" and tag.text() == first_block.text()
                for tag in self.article.find_all("a")
            )
        ):
            self.directive = _names(first_block.text())

    def paired_names(self, paragraph: Element, names: list[str]) -> bool:
        if len(names) != 2 or not self.inner or not self.title.startswith(self.inner + " "):
            return False
        tags = {tag.text() for tag in self.article.find_all("a") if tag.attrs.get("rel") == "tag"}
        if not all(name and name in tags and _bold(paragraph, name) for name in names):
            return False
        suffix = self.title.removeprefix(self.inner + " ")
        return suffix in (" ".join(names), " ".join(name.split()[0] for name in names))

    def split_directive(self, paragraph: Element, block: list[str]) -> bool:
        """Check the order of two tagged singers against their joint credit."""
        if len(self.directive) != 1 or self.inner != self.title or len(block) != 2:
            return False
        names = [name.strip() for name in self.directive[0].split("#")]
        if len(names) != 2 or not all(names) or names[0] == names[1]:
            return False
        tags = {a.text() for a in self.article.find_all("a") if a.attrs.get("rel") == "tag"}
        if (
            block != [self.title, " ".join(names)]
            or tags != set(names)
            or not all(_bold(paragraph, line) for line in block)
        ):
            return False
        self.artists = names
        return True

    def read_block(self, paragraph: Element, block: list[str]) -> tuple[list[str], str]:
        """Return the part of the paragraph after the credits or a reason to hold the page."""
        if not self.artists and self.split_directive(paragraph, block):
            return [], ""
        for index, line in enumerate(block):
            if (
                not line
                or _metadata(line)
                or (self.directive and line == "ขับร้องโดย")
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
                    return [], "no_artist"
                self.artists.extend(names)
                break
            if names := _performers(line):
                if len(self.artists) == len(names) == 1 and _name_key(self.artists[0]) == _name_key(
                    names[0]
                ):
                    self.artists.clear()
                self.artists.extend(names)
                continue
            if label := _TITLE_FIELD.fullmatch(line):
                if not _matches_title(self.title, label[1], self.fields):
                    return [], "title_mismatch"
                self.title = label[1]
                continue
            if (
                self.artists
                and index
                and _bold(paragraph, line)
                and (
                    (block[index - 1].startswith("ขับร้อง") and _performers(block[index - 1]))
                    or (
                        block[0].startswith("ศิลปิน")
                        and any(link.text() == line for link in paragraph.find_all("a"))
                    )
                )
            ):
                self.artists.extend(_names(line))
                continue
            given = re.sub(r"^เพลง[\s:：.–—-]+", "", _title(line))
            if self.artists:
                if self.inner and given == self.inner and len(block) > 1 and _metadata(block[1]):
                    continue
                if (
                    line.startswith("วง")
                    and "lyrics" in paragraph.classes()
                    and " vs " in self.title
                ):
                    self.artists.extend(_names(line))
                    continue
                return block[index:], ""
            if _title_key(self.title) in {_title_key(line), _title_key(given)}:
                self.inner = given
                continue
            if not self.inner and given and self.title.startswith((given + " ", given + "-")):
                self.inner = given
                continue
            if self.paired_names(paragraph, block[index:]):
                self.artists.extend(block[index:])
                self.title = self.inner
                break
            if all(
                not rest or _metadata(rest) or _performers(rest) for rest in block[index + 1 :]
            ) and _separate_credit(
                self.article, self.entry, self.title, self.inner, paragraph, line
            ):
                names = line.split(" – ")
                self.artists.extend(
                    names
                    if len(names) == 2 and self.title == self.inner + " " + " ".join(names)
                    else _names(line)
                )
                self.title = self.inner
                continue
            if self.title.startswith(_title(line) + " ") and paragraph.find("strong"):
                self.title = _title(line)
                continue
            if self.directive and paragraph.find("strong"):
                return [], "unconfirmed_artist"
            return block[index:], ""
        return [], ""


def _score_text(line: str) -> bool:
    """A line of music notation can include a repeat or an instrumental cue."""
    return not re.search("[A-G]{2}", line) and not _SCORE_MARK.sub("", line)


def _table_verses(entry: Element, title: str) -> tuple[list[str], list[str]]:
    """Read only complete pairs of chord rows and lyric rows."""
    headings = entry.find_all("h1")
    credits = entry.find_all("p", "directive")
    if (
        len(headings) != 1
        or _title_key(headings[0].text()) != _title_key(title)
        or len(credits) != 1
    ):
        return [], []
    singers = _performers(credits[0].text())
    keys = [_name_key(name) for name in singers]
    verses = []
    for node in entry.children:
        if isinstance(node, str):
            if node.strip():
                return [], []
            continue
        if node is headings[0]:
            continue
        if node.tag == "p":
            for value in verse_text(node).splitlines():
                line = value.strip()
                if _metadata(line) or _THANKS.match(line) or _score_text(line):
                    continue
                if not singers or [_name_key(name) for name in _performers(line)] != keys:
                    return [], []
            continue
        if node.tag != "table" or "verse-line" not in node.classes():
            return [], []
        rows = node.find_all("tr")
        if len(rows) != 2 or node.find("br"):
            return [], []
        chords = rows[0].find_all("td", "chords")
        cells = rows[1].find_all("td", "lyrics")
        if not cells or len(chords) != len(cells) or len(node.find_all("td")) != 2 * len(cells):
            return [], []
        if any(not _score_text(cell.text()) for cell in chords):
            return [], []
        text = "".join(verse_text(d) for d in chords + cells)
        if "".join(verse_text(node).split()) != "".join(text.split()):
            return [], []
        verses.append("".join(verse_text(cell) for cell in cells).strip())
    return singers, verses


def _line_verses(
    article: Element, entry: Element, title: str, lines: list[str]
) -> tuple[list[str], list[str]]:
    """Read a singer field or a title and name pair confirmed by a post tag."""
    heading = entry.find("h1")
    if heading and _title_key(_sheet_title(heading.text())) != _title_key(title):
        return [], []
    text = (verse_text(heading) if heading else "") + "".join(lines)
    if "".join(verse_text(entry).split()) != "".join(text.split()):
        return [], []
    singers = _performers(lines[0])
    if singers:
        lines = lines[1:]
        while lines and (_metadata(lines[0]) or _TITLE_FIELD.fullmatch(lines[0])):
            field = _TITLE_FIELD.fullmatch(lines.pop(0))
            if field and _title_key(field[1]) != _title_key(title):
                return [], []
    else:
        pair = re.fullmatch(r"(.+?)\s*:\s*(.+)", lines[0])
        if pair:
            heading, singer = pair.groups()
            lines = lines[1:]
        else:
            heading, singer = lines[:2]
            lines = lines[2:]
        tags = {
            tag.text()
            for tag in article.find_all("a")
            if tag.attrs.get("rel") == "tag" and _name_key(tag.text()) == _name_key(singer)
        }
        if _title_key(heading) != _title_key(title) or not _name_key(singer) or len(tags) != 1:
            return [], []
        singers = _names(tags.pop())
    if lines and _THANKS.match(lines[-1]):
        lines.pop()
    return singers, [line for line in lines if not _score_text(line)]


def _clean_sheet(lines: list[str]) -> bool:
    return bool(lines) and all(
        not (
            _metadata(line)
            or _performers(line)
            or _CREDIT_WORD.search(line)
            or _TRANSLATION.match(line)
            or _THANKS.match(line)
            or _TITLE_FIELD.fullmatch(line)
        )
        for line in lines
        if line
    )


def _sheet_blocks(
    header: _Header, blocks: list[tuple[Element, list[str]]], labels: list[str]
) -> list[tuple[Element, list[str]]]:
    """Read a linked credit only when a post tag and a sheet title confirm it."""
    if not blocks:
        return blocks
    tags = {a.text() for a in header.article.find_all("a") if a.attrs.get("rel") == "tag"}
    if len(tags) != 1:
        return blocks
    singer = tags.pop()
    title = header.title
    first, lines = blocks[0]
    if (
        len(blocks) >= 5
        and lines == ["เพลง " + title]
        and blocks[1][1] == [singer]
        and all(_metadata(s) for s in blocks[2][1])
        and len(blocks[3][1]) == 1
        and _CHORD_LABEL.match(blocks[3][1][0])
        and _sheet_title(blocks[3][1][0]) == title
        and _performers(blocks[4][1][0]) == [singer]
        and _artist_link(blocks[4][0], singer)
    ):
        return blocks[3:]
    if [s for s in lines if not _metadata(s)] != [singer]:
        return blocks
    footer = blocks[-1][1]
    if title not in labels and not (
        len(footer) == 1 and _CHORD_LABEL.match(footer[0]) and _sheet_title(footer[0]) == title
    ):
        return blocks
    if header.directive and header.directive != [singer]:
        return blocks
    if _artist_link(first, singer, tagged=True):
        header.artists = [singer]
        return blocks[1:]
    return blocks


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
    if any(
        _TRANSLATION.match(h)
        or re.search(r"\sแปล(?:เพลง|ไทย|ภาษาไทย|เป็น|$)|คำแปลภาษา|เนื้อเพลงแปล", h)
        for h in headings
    ):
        return None, [], "translation_label"
    labels = [_sheet_title(h) for h in headings if _CHORD_LABEL.match(h)]
    if labels:
        title = _sheet_title(title)
        if any(not h or not (title == h or title.startswith(h + " ")) for h in labels):
            return None, [], "chord_sheet"
    layout = _layout(entry)
    blocks = [
        (p, [" ".join(s.split()) for s in t.strip().splitlines()])
        for p, t in _blocks(entry, divisions=layout != "paragraphs")
        if t.strip()
    ]
    if any(_TRANSLATION.match(line) for _, block in blocks for line in block):
        return None, [], "translation_label"
    flat = [s for _, block in blocks for s in block if s]
    table = entry.find("table", "verse-line")
    if table or sum(bool(_CHORD_LINE.fullmatch(line)) for line in flat) >= 2:
        if entry.find("hr") or entry.find("div", "cols"):
            return None, [], "chord_sheet"
        artists, verses = (
            _table_verses(entry, title) if table else _line_verses(article, entry, title, flat)
        )
        if (
            not artists
            or any("เพลงประกอบ" in name for name in artists)
            or not _clean_sheet(verses)
            or any(not re.search(r"[ก-ฮ]", s) or re.search("[a-zA-Z]", s) for s in verses)
        ):
            return None, [], "chord_sheet"
        return song_row(
            sys.modules[__name__],
            url,
            title,
            [(None, a) for a in artists],
            verses,
            provider_song_id=post[1],
        )
    illustrated = bool(labels or any(_CHORD_LABEL.match(s) for _, b in _content(blocks) for s in b))
    if illustrated and (not entry.find("img") or any(_CHORD_LINE.fullmatch(s) for s in flat)):
        return None, [], "chord_sheet"
    if layout == "unsupported":
        return None, [], "chord_sheet" if illustrated else "unsupported_layout"
    header = _Header(article, entry, title)
    for line in flat:
        if not (_performers(line) or _metadata(line) or _TITLE_FIELD.fullmatch(line)):
            break
        header.fields.append(line)
    header.read_heading(blocks[0][0] if blocks else None)
    if illustrated:
        blocks = _sheet_blocks(header, blocks, labels)
    lines: list[str] = []
    previous = None
    for paragraph, block in _content(blocks):
        if "directive" in paragraph.classes():
            if not lines:
                header.directive = _performers(paragraph.text())
            continue
        if (
            previous
            and previous.tag == "pre"
            and "lyrics" in paragraph.classes()
            and block == ["เพลง " + header.title]
        ):
            break
        if block and _CHORD_LABEL.match(block[0]):
            if _sheet_title(block[0]) != title:
                return None, [], "chord_sheet"
            if lines:
                if len(block) != 1:
                    return None, [], "chord_sheet"
                continue
            block[0] = title
        if any(_CHORD_LABEL.match(line) for line in block):
            return None, [], "chord_sheet"
        verse = block
        if not lines:
            verse, reason = header.read_block(paragraph, block)
            if reason:
                return None, [], "chord_sheet" if illustrated else reason
        if not verse:
            continue
        if previous and not (
            previous.tag == paragraph.tag == "div" and len(verse) == 1 and not previous.find("br")
        ):
            lines.append("")
        lines.extend(verse)
        previous = paragraph
    title = header.title
    artists = list(dict.fromkeys(header.artists or header.directive))
    if illustrated and (
        not artists
        or not _clean_sheet(lines)
        or any(re.search(r"\b[A-G][#b]?(?:maj|sus|dim|add)?m?\d*\b", s) for s in lines if s)
    ):
        return None, [], "chord_sheet"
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
