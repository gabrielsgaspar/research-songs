"""Read the dated Blogger posts listed by LirikIndonesia.id."""

import re
import sys
from xml.etree import ElementTree

from songs.stage_00_ingest.site_pages import page_tree, song_row, verse_text

SOURCE = "lirikindonesia"
BASE = "https://www.lirikindonesia.id"
INDEX = BASE + "/sitemap.xml"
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
INSTRUMENTAL = frozenset({"instrumental"})
TITLE_KINDS = ()
_POST = re.compile(re.escape(BASE) + r"/([0-9]{4}/(?:0[1-9]|1[0-2])/[a-zA-Z0-9_-]+(?:\.html){1,2})")
_MAP = re.compile(re.escape(INDEX) + r"\?page=([1-9][0-9]*)")


def song_id(url: str) -> str | None:
    match = _POST.fullmatch(url)
    return match[1] if match else None


def canonicalize(url: str) -> str | None:
    return url if url == INDEX or _MAP.fullmatch(url) or song_id(url) else None


def is_artist_page(url: str) -> bool:
    return False


def crawl_urls(html: str, page_url: str) -> list[str]:
    """Read only direct sitemap locations. Stop on an unknown path or a missing page."""
    if page_url != INDEX and not _MAP.fullmatch(page_url):
        return []
    try:
        root = ElementTree.fromstring(html)
    except ElementTree.ParseError as error:
        raise ValueError("Invalid LirikIndonesia sitemap XML") from error
    index = root.tag.split("}")[-1] == "sitemapindex"
    if (index and page_url != INDEX) or (not index and root.tag.split("}")[-1] != "urlset"):
        raise ValueError("Unexpected LirikIndonesia sitemap type")
    entries = root.findall("{*}sitemap" if index else "{*}url")
    links = [(entry.findtext("{*}loc") or "").strip() for entry in entries]
    if not links or len(entries) != len(root):
        raise ValueError("Missing LirikIndonesia sitemap entries")
    if index:
        if links != [f"{INDEX}?page={n}" for n in range(1, len(links) + 1)]:
            raise ValueError("Unexpected LirikIndonesia sitemap sequence")
    elif not all(song_id(url) for url in links):
        raise ValueError("Unexpected post URL in LirikIndonesia sitemap")
    return list(dict.fromkeys(links))


def parse_song(html: str, url: str) -> tuple[dict | None, list[tuple[None, str]], str]:
    if not song_id(url):
        return None, [], "not_song_page"
    root = page_tree(re.sub(r"<br\s*/?>[ \t]*\r?\n", "<br>", html, flags=re.I))
    canonical = [
        a.attrs.get("href") for a in root.find_all("link") if a.attrs.get("rel") == "canonical"
    ]
    if canonical != [url]:
        return None, [], "unconfirmed_version"
    body = root.find("div", "post-body")
    if not body:
        return None, [], "no_lyric_block"
    post = re.fullmatch(r"post-body-([0-9]+)", body.attrs.get("id", ""))
    if not post:
        return None, [], "no_post_id"
    lines = [" ".join(line.split()) for line in verse_text(body).splitlines()]
    if any(re.search(r"\b(?:cuplikan|potongan|penggalan)\b", line, re.I) for line in lines):
        return None, [], "excerpt"
    title = next(
        (
            m[1]
            for line in lines
            if (m := re.fullmatch(r"Judul (?:Lirik|Lagu)\s*:\s*(.+)", line, re.I))
        ),
        "",
    )
    singer = next(
        (m[1] for line in lines if (m := re.fullmatch(r"Penyanyi\s*:\s*(.+)", line, re.I))), ""
    )
    blocks = body.find_all("div", "lyrics")
    if len(blocks) != 1:
        return None, [], "no_lyric_block"
    artists = [
        (None, name) for name in re.split(r"\s+(?:feat\.?|ft\.?|&)\s+", singer, flags=re.I) if name
    ]
    return song_row(
        sys.modules[__name__],
        url,
        title,
        artists,
        verse_text(blocks[0]).splitlines(),
        provider_song_id=post[1],
    )
