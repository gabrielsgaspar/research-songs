"""Read Melovy's WordPress post sitemaps and public song pages."""

import re
from urllib.parse import quote, unquote
from xml.etree import ElementTree

from songs.stage_00_ingest.site_pages import page_tree

SOURCE = "melovy"
BASE = "https://melovy.ir"
INDEX = BASE + "/sitemap_index.xml"
SINGLES = BASE + "/newest-songs/"
SEEDS = (INDEX, SINGLES)
REQUIRE_REQUEST_LIMIT = True
_MAP = re.compile(re.escape(BASE) + r"/post(_tag)?-sitemap(\d*)\.xml")
_PAGE = re.compile(re.escape(SINGLES) + r"page/([1-9]\d*)/")
_POST = re.compile(re.escape(BASE) + r"/([^/\\?#\x00-\x1f]+)/")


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
        if not song_id(url):
            raise ValueError(f"Unexpected post URL {url}")
        urls.append(f"{BASE}/{song_id(url)}/")
    return list(dict.fromkeys(urls))


def parse_song(html: str, url: str) -> tuple[dict | None, list[tuple[str, str]], str]:
    return None, [], "pending_layout_review"
