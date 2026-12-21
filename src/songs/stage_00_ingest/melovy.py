"""Read Melovy's WordPress post sitemaps and public song pages."""

import hashlib
import re
import sys
import unicodedata
from pathlib import Path
from urllib.parse import quote, unquote
from xml.etree import ElementTree

from songs.stage_00_ingest.site_pages import Element, page_tree, song_row, verse_text

SOURCE = "melovy"
BASE = "https://melovy.ir"
INDEX = BASE + "/sitemap_index.xml"
SINGLES = BASE + "/newest-songs/"
SEEDS = (INDEX, SINGLES)
REQUIRE_REQUEST_LIMIT = True
LISTINGS_FIRST = True
_MAP = re.compile(re.escape(BASE) + r"/post(_tag)?-sitemap(\d*)\.xml")
_PAGE = re.compile(re.escape(SINGLES) + r"page/([1-9]\d*)/")
_POST = re.compile(re.escape(BASE) + r"/([^/\\?#\x00-\x1f]+)/")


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
INSTRUMENTAL = frozenset({"instrumental", "بی کلام"})
TITLE_KINDS = ()
_CREDIT = re.compile(r"دانلود آهنگ (.+?) به نام (.+?) با لینک مستقیم")
_DEVOTIONAL = re.compile(r"دانلود مداحی (.+?) - (.+?) با لینک مستقیم")
_TAG = re.compile(re.escape(BASE) + r"/(tag|bands)/([^/?#]+)/")
_VERSION = re.compile(
    r"ریمی?کس|رمیکس|ورژن|نسخه|اجرای زنده|بازخوانی|آکوستیک|"
    r"\b(?:کاور|دمو|میکس)\b|\b(?:remix|version|live)\b",
    re.I,
)
_TRANSLATION = re.compile(r"ترجمه|معنی (?:آهنگ|ترانه)|معن[یي]\s*[:：]|\btranslation\b", re.I)
_METADATA = re.compile(
    r"دانلود|https?://|www\.|melovy|ملووی|متن (?:آهنگ|ترانه)|"
    r"^(?:شاعر|ترانه[ ‌]?سرا|آهنگ[ ‌]?ساز|تنظیم|میکس|ترانه|موزیک|"
    r"خواننده|lyrics by|music by|composer|arrangement)\s*[:：\-]|"
    r"^(?:ادامه مطلب|بخشی از متن|بزودی|به زودی)\b|^تکرار(?:\s*[:：]|$)|"
    r"^(?:تنظیم قطعه|آهنگسازی|شعر و ملودی|شعر و آهنگ|ترانه و ملودی|میکس و مستر)[^:：]*[:：]|"
    r"(?:منتشر می[ ‌]?شود|پخش (?:به زودی|بزودی))",
    re.I,
)


def song_id(url: str) -> str | None:
    """Canonical request key. Keep combining marks and joiners as encoded."""
    match = _POST.fullmatch(url)
    if not match or url == SINGLES:
        return None
    try:
        slug = unquote(match[1], errors="strict")
    except UnicodeDecodeError:
        return None
    if re.search(r"[/\\?#%.\x00-\x1f]", slug) or not slug.strip():
        return None
    if slug.lower().startswith(("wp-", "comment-page-")) or slug in {
        "feed",
        "search",
        "contact-us",
        "newest-songs",
    }:
        return None
    return quote(slug, safe="")


def canonicalize(url: str) -> str | None:
    if url in SEEDS or _MAP.fullmatch(url) or _PAGE.fullmatch(url):
        return url
    key = song_id(url)
    return f"{BASE}/{key}/" if key else None


def is_artist_page(url: str) -> bool:
    return False


def locations(xml: str, *, index: bool = False) -> list[str]:
    root = ElementTree.fromstring(xml.strip())
    tag, child = ("sitemapindex", "sitemap") if index else ("urlset", "url")
    if root.tag.split("}")[-1] != tag:
        raise ValueError("Unexpected sitemap type")
    links = [(item.findtext("{*}loc") or "").strip() for item in root.findall("{*}" + child)]
    if not links or not all(links):
        raise ValueError("Missing sitemap links")
    return links


def crawl_urls(html: str, page_url: str) -> list[str]:
    """Read post maps only. Tag maps and the two ends of the list check coverage."""
    if page_url == INDEX:
        maps = [u for u in locations(html, index=True) if _MAP.fullmatch(u)]
        if BASE + "/post-sitemap.xml" not in maps:
            raise ValueError("Missing post sitemap")
        return maps
    if page_url == SINGLES:
        pages = [
            int(m[1])
            for a in page_tree(html).find_all("a", "page-numbers")
            if (m := _PAGE.fullmatch(a.attrs.get("href", "")))
        ]
        return [f"{SINGLES}page/{max(pages)}/"]
    match = _MAP.fullmatch(page_url)
    if not match or match[1]:
        return []
    urls = []
    for url in locations(html):
        if url == BASE + "/":
            continue
        if not (key := song_id(url)):
            raise ValueError(f"Unexpected post URL {url}")
        urls.append(f"{BASE}/{key}/")
    return list(dict.fromkeys(urls))


def ARTIST_URL(artist: str) -> str:
    if artist.startswith("bands/"):
        return f"{BASE}/{artist}/"
    return f"{BASE}/tag/{artist}/"


def _name_key(name: str) -> str:
    """Compare tag spelling without changing the displayed credit or URL."""
    name = unicodedata.normalize("NFC", name).translate(str.maketrans("كي", "کی"))
    return re.sub(r"[\s‌]", "", name)


def _credits(root: Element, singer: str) -> list[tuple[str | None, str]]:
    box = root.find("div", "tag-si")
    if not box:
        return []
    tags: dict[str, set[str]] = {}
    for a in box.find_all("a"):
        tag = _TAG.fullmatch(a.attrs.get("href", ""))
        if tag and a.text():
            key = quote(unquote(tag[2]), safe="")
            if tag[1] == "bands":
                key = "bands/" + key
            tags.setdefault(_name_key(a.text()), set()).add(key)
    ordered: list[tuple[str | None, str]] = []
    while singer:
        names = [singer, *(singer[: m.start()] for m in re.finditer(" و ", singer))]
        matches = []
        for name in names:
            ids = tags.get(_name_key(name), set()).copy()
            if name.startswith("گروه "):
                ids.update(
                    i for i in tags.get(_name_key(name[5:]), set()) if i.startswith("bands/")
                )
            if ids:
                matches.append((ids, name))
                if name == singer:
                    break
        if len(matches) != 1 or len(matches[0][0]) != 1:
            return []
        ids, name = matches[0]
        artist = next(iter(ids))
        if any(previous == artist for previous, _ in ordered):
            return []
        ordered.append((artist, name))
        singer = singer.removeprefix(name).removeprefix(" و ")
    return ordered


def _paragraphs(block: Element, translated: bool) -> tuple[list[Element], str]:
    """Only separate a translation that follows its own heading."""
    headings = [child for child in block.elements() if child.tag in ("h2", "h3", "h4")]
    boundary = [
        h
        for h in headings
        if re.search(
            r"^ترجمه(?: فارسی|:|$)|\benglish\b.*\blyrics\b|\blyrics\b.*\benglish\b", h.text(), re.I
        )
    ]
    if translated and not boundary:
        return [], "held_translation"
    if not headings and not block.text(lambda node: node.tag == "p"):
        return block.find_all("p"), ""
    selected = []
    past_boundary = False
    for child in block.children:
        if isinstance(child, str):
            if child.strip():
                return [], "held_layout"
        elif child.tag == "p" or (
            child.tag == "div" and (not child.classes() or "lyrics" in child.classes())
        ):
            if not past_boundary:
                selected.append(child)
        elif child in boundary and len(boundary) == 1:
            past_boundary = True
        elif child.tag == "h2" and child.text().rstrip(":") == "متن آهنگ" and not selected:
            continue
        elif child.tag in ("h2", "h3", "h4") and (
            child.text().startswith(("دانلود آهنگ ", "متن آهنگ ")) or child.find("a")
        ):
            continue
        else:
            return [], "held_layout"
    if boundary and not selected:
        return [], "held_translation"
    return selected, ""


def _clean_line(line: str) -> str:
    """Remove stand-alone stage labels, credits and links inside the text."""
    line = re.sub(r"[♩♬♫♪♭♯]+", " ", line).strip()
    if not re.search(r"\w", line):
        return ""
    if re.fullmatch(r'[“"]?\[[^\]]{1,80}\][”"]?', line):
        return ""
    if re.match(r"^(?:ملودی|شعر|songwriters?)\s*[:：]", line, re.I):
        return ""
    if line.startswith(("دانلود آهنگ ", "دانلود اهنگ ", "دانلود مداحی ")):
        return ""
    if re.fullmatch(r"(?:کروس|کورس)\s*:\s*\d+ بار تکرار", line):
        return ""
    if re.fullmatch(r"[آ-ی ]{2,28}\s*:", line):
        return ""
    return re.sub(r"^(?:کروس|کورس|دکلمه)\s*:\s*", "", line)


def _verses(block: Element, translated: bool) -> tuple[list[str], str]:
    if not block.text():
        return [], "held_image_only" if block.find("img") else "no_lyrics"
    paragraphs, reason = _paragraphs(block, translated or bool(_TRANSLATION.search(block.text())))
    if reason:
        return [], reason
    lines: list[str] = []
    for paragraph in paragraphs:
        if not paragraph.text():
            continue
        if re.match(r"^توضیحات\b.*[:：]$", paragraph.text()):
            break
        if any(len(a.text()) > 1 for a in paragraph.find_all("a")) or any(
            e.tag not in {"br", "strong", "b", "i", "em", "span", "img", "a", "u"}
            for e in paragraph.elements()
        ):
            return [], "held_markup"
        stanza = []
        for raw in verse_text(paragraph).strip().split("\n"):
            line = " ".join(raw.split())
            if re.match(r"^گفتنی است\s*[:：]", line):
                return [], "held_annotation"
            line = _clean_line(line)
            if _METADATA.search(line):
                return [], "held_annotation"
            stanza.append(line)
        if lines:
            lines.append("")
        lines.extend(stanza)
    visible = [s for s in lines if s]
    if not visible:
        return [], "held_image_only" if block.find("img") else "no_lyrics"
    if block.find("img") and len(visible) <= 4:
        return [], "held_possible_excerpt"
    text = " ".join(visible)
    if re.search("[A-Za-zА-я一-龯가-힣]", text) and re.search("[آ-ی]", text):
        return [], "held_mixed_languages"
    return lines, ""


def parse_song(html: str, url: str) -> tuple[dict | None, list[tuple[str | None, str]], str]:
    """Read one WordPress post. Keep version and translation questions for review."""
    key = song_id(url)
    if not key:
        return None, [], "not_song_page"
    root = page_tree(re.sub(r"<br\s*/?>[ \t]*(?:\r\n?|\n)", "<br>", html, flags=re.I))
    links = root.find_all("link")
    canonical = [a for a in links if a.attrs.get("rel") == "canonical"]
    if len(canonical) != 1 or song_id(canonical[0].attrs.get("href", "")) != key:
        return None, [], "held_canonical"
    post_ids = [
        match[1]
        for a in links
        if a.attrs.get("rel") == "shortlink"
        and (match := re.fullmatch(re.escape(BASE) + r"/\?p=([1-9]\d*)", a.attrs.get("href", "")))
    ]
    if len(post_ids) != 1:
        return None, [], "parse_post_id"
    ratings = re.findall(r'\bid=["\x27]post-ratings-(\d+)["\x27]', html)
    if ratings and set(ratings) != set(post_ids):
        return None, [], "held_post_id"
    headline = root.find("h1")
    if not headline:
        return None, [], "parse_heading"
    category = root.find("div", "dsate-mi")
    kind = category.text() if category else ""
    if "وبلاگ ملووی" in kind or "قرائت قرآن" in kind:
        return None, [], "not_song"
    if "آلبوم" in kind:
        return None, [], "collection"
    context = " ".join([headline.text(), kind, unquote(key).replace("-", " ")])
    if re.search(r"بی[ ‌]?کلام|\binstrumental\b", context, re.I):
        return None, [], "instrumental"
    if _VERSION.search(context):
        return None, [], "held_version"
    if "بزودی" in kind:
        return None, [], "held_preview"
    blocks = root.find_all("div", "matn-aa")
    if not blocks:
        if len(root.find_all("audio")) > 1:
            return None, [], "collection"
        if root.find("div", "name-faen") or root.find("audio"):
            return None, [], "no_lyric_block"
        return None, [], "parse_layout"
    if len(blocks) != 1:
        return None, [], "held_multiple_blocks"
    block = blocks[0]
    lines, reason = _verses(block, bool(_TRANSLATION.search(context)))
    if reason:
        return None, [], reason
    if root.find("audio") and sum(bool(line) for line in lines) <= 4:
        return None, [], "held_possible_excerpt"
    heading = block.parent.find("h3") if block.parent else None
    box = root.find("div", "name-faen")
    headings = box.find_all("h2") if box else []
    fields = [
        match.groups()
        for h in headings
        if (match := _CREDIT.fullmatch(h.text()) or _DEVOTIONAL.fullmatch(h.text()))
    ]
    if not fields and heading:
        match = re.fullmatch(
            r"(?:دانلود )?(?:مولودی|آهنگ(?: کردی)?) (.+?) از (.+)", headline.text()
        )
        if match and heading.text() == f"متن آهنگ {match[1]} {match[2]}":
            fields.append((match[2], match[1]))
    if len(fields) != 1:
        return None, [], "held_missing_credit"
    singer, title = fields[0]
    if re.fullmatch(r"دعای روز .+ ماه رمضان", title):
        return None, [], "not_song"
    if _VERSION.search(title):
        return None, [], "held_version"
    if "دانلود" in title:
        return None, [], "held_heading"
    if not heading or heading.text() != f"متن آهنگ {title} {singer}":
        return None, [], "held_heading"
    if re.search(r"ناشناس|ناشناخته|نامشخص|اجرای گروهی|گروه کر$|^مختلف$", singer):
        return None, [], "held_unknown_artist"
    artists = _credits(root, singer)
    if not artists:
        box_tags = root.find("div", "tag-si")
        untagged = box_tags and not any(
            _TAG.fullmatch(a.attrs.get("href", "")) for a in box_tags.find_all("a")
        )
        if (
            untagged
            and re.search(r"(?<!\w)" + re.escape(singer) + r"(?!\w)", headline.text())
            and not re.search(r" و |[&,،/+]|\b(?:ft|feat)\b", singer, re.I)
        ):
            artists = [(None, singer)]
        else:
            return None, [], "held_artist"
    return song_row(sys.modules[__name__], url, title, artists, lines, provider_song_id=post_ids[0])


def _performance_keys(html: str, row: dict, artists: list[tuple[str | None, str]]) -> list[tuple]:
    """Compare whole texts with profile IDs, credit names or a second full credit."""
    text = " ".join(row["lyrics"].split())
    digest = hashlib.sha256(text.encode()).digest()
    keys = [(digest, "names", tuple(sorted(_name_key(name) for _, name in artists)))]
    if all(key for key, _ in artists):
        keys.append((digest, "profiles", tuple(sorted(key for key, _ in artists if key))))
    english = re.findall(r"<h4[^>]*>\s*Download New Music\s+([^<]+?)\s*</h4>", html, re.I)
    if len(english) == 1 and re.fullmatch(r".+? - .+", english[0]):
        keys.append(
            (
                digest,
                "alias",
                (_name_key(row["song_name"]), " ".join(english[0].casefold().split())),
            )
        )
    return keys


def prepare_parser(data: Path):
    """Keep the first post for each performance in the input archives."""
    seen: dict[tuple, str] = {}

    def parse(html: str, url: str):
        row, artists, reason = parse_song(html, url)
        if row is not None:
            keys = _performance_keys(html, row, artists)
            if any(key in seen and seen[key] != row["provider_song_id"] for key in keys):
                return None, [], "duplicate_performance"
            for key in keys:
                seen[key] = row["provider_song_id"]
        return row, artists, reason

    return parse, []
