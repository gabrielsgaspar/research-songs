"""Read Melovy's WordPress post sitemaps and public song pages."""

import re
import sys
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
ARTIST_URL = BASE + "/tag/{}/"
INSTRUMENTAL = frozenset({"instrumental", "بی کلام"})
TITLE_KINDS = ()
_CREDIT = re.compile(r"دانلود آهنگ (.+?) به نام (.+?) با لینک مستقیم")
_TAG = re.compile(re.escape(BASE) + r"/tag/([^/?#]+)/")
_TRANSLATION = re.compile(r"ترجمه|معنی (?:آهنگ|ترانه)|\btranslation\b", re.I)
_METADATA = re.compile(
    r"دانلود|https?://|www\.|melovy|ملووی|متن (?:آهنگ|ترانه)|"
    r"^(?:شاعر|ترانه[ ‌]?سرا|آهنگ[ ‌]?ساز|تنظیم|میکس|ترانه|موزیک|"
    r"خواننده|lyrics by|music by|composer|arrangement)\s*[:：\-]|"
    r"^(?:تکرار|ادامه مطلب|بخشی از متن|بزودی|به زودی)\b",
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


def _credits(root: Element, singer: str) -> list[tuple[str, str]]:
    """Match the credit line to tag names. One tag can name a group."""
    box = root.find("div", "tag-si")
    if not box:
        return []
    tags = {}
    for a in box.find_all("a"):
        tag = _TAG.fullmatch(a.attrs.get("href", ""))
        if tag and a.text():
            tags[a.text()] = quote(unquote(tag[1]), safe="")
    if singer in tags:
        return [(tags[singer], singer)]
    ordered = []
    while singer:
        matches = [name for name in tags if singer == name or singer.startswith(name + " و ")]
        if len(matches) != 1:
            return []
        name = matches[0]
        ordered.append((tags.pop(name), name))
        singer = singer.removeprefix(name).removeprefix(" و ")
    return ordered


def _verses(block: Element) -> tuple[list[str], str]:
    if not block.text():
        return [], "held_image_only" if block.find("img") else "no_lyrics"
    if _TRANSLATION.search(block.text()):
        return [], "held_translation"
    paragraphs = block.find_all("p")
    if not paragraphs or block.text(lambda node: node.tag == "p"):
        return [], "held_layout"
    lines = []
    for paragraph in paragraphs:
        if not paragraph.text():
            continue
        if any(a.text() for a in paragraph.find_all("a")) or any(
            e.tag not in {"br", "strong", "b", "i", "em", "span", "img", "a", "u"}
            for e in paragraph.elements()
        ):
            return [], "held_markup"
        text = verse_text(paragraph).strip()
        stanza = [" ".join(line.split()) for line in text.split("\n")]
        if any(_METADATA.search(line) for line in stanza):
            return [], "held_annotation"
        if lines:
            lines.append("")
        lines.extend(stanza)
    visible = [s for s in lines if s]
    if block.find("img") and len(visible) <= 4:
        return [], "held_possible_excerpt"
    if re.search("[A-Za-z]", block.text()) and re.search("[آ-ی]", block.text()):
        return [], "held_mixed_languages"
    return lines, ""


def parse_song(html: str, url: str) -> tuple[dict | None, list[tuple[str, str]], str]:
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
    context = " ".join(
        [headline.text(), category.text() if category else "", unquote(key).replace("-", " ")]
    )
    if re.search(r"بی[ ‌]?کلام|\binstrumental\b", context, re.I):
        return None, [], "instrumental"
    if re.search(r"ریمیکس|رمیکس|ورژن|نسخه|اجرای زنده|\b(?:remix|version|live)\b", context, re.I):
        return None, [], "held_version"
    if _TRANSLATION.search(context):
        return None, [], "held_translation"
    blocks = root.find_all("div", "matn-aa")
    if not blocks:
        if len(root.find_all("audio")) > 1:
            return None, [], "collection"
        return None, [], "no_lyric_block" if root.find("div", "name-faen") else "parse_layout"
    if len(blocks) != 1:
        return None, [], "held_multiple_blocks"
    block = blocks[0]
    lines, reason = _verses(block)
    if reason:
        return None, [], reason
    heading = block.parent.find("h3") if block.parent else None
    box = root.find("div", "name-faen")
    fields = (
        [m.groups() for h in box.find_all("h2") if (m := _CREDIT.fullmatch(h.text()))]
        if box
        else []
    )
    if len(fields) != 1:
        return None, [], "parse_credits"
    singer, title = fields[0]
    if not heading or heading.text() != f"متن آهنگ {title} {singer}":
        return None, [], "held_heading"
    artists = _credits(root, singer)
    if not artists:
        return None, [], "held_artist"
    return song_row(sys.modules[__name__], url, title, artists, lines, provider_song_id=post_ids[0])
