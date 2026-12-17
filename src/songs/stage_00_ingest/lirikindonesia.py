"""Read the dated Blogger posts listed by LirikIndonesia.id."""

import re
import sys
from xml.etree import ElementTree

from songs.stage_00_ingest.site_pages import Element, page_tree, song_row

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


_ORIGINAL = re.compile(r"(?:Kolom\s*1\s*:\s*)?(?:Teks )?Lirik Asli(?: Resmi| Panggung)?", re.I)
_REFERRAL = re.compile(
    r"(?:full lyrics|lirik (?:lagu )?lengkap(?:nya)?).{0,95}"
    r"(?:searching|google|telusuri|cari di|kunjungi|spotify|youtube|joox|apple music)"
    r"|(?:search|cari|telusuri).{0,45}(?:full lyrics|lirik lengkap)",
    re.I,
)
_EXCERPT = re.compile(r"\b(?:cuplikan|penggalan|potongan|kutipan pembuka|excerpt|preview)\b", re.I)
_CHORD = re.compile(r"(?:[A-G][#b]?(?:maj|min|m|sus|dim|add)?[0-9]*(?:/[A-G][#b]?)?[\s.-]*){2,}")
_SECTION = re.compile(
    r"[\[(]?(?:ref{1,2}(?:rain)?|chorus|verse|bait|intro|outro|bridge)(?: \d+)?[\])]?\s*:?|\*+",
    re.I,
)
_UNRELATED = re.compile(
    r"https?://|www\.|lirikindonesia|baca juga|silah?kan|berikut ini|"
    r"spotify|youtube|google|itunes|joox|deezer|hak cipta|"
    r"^(?:makna|keterangan|pencipta|penyanyi|judul lagu|lirik lagu|artikel|catatan)\b",
    re.I,
)


def _credits(body: Element, heading: str) -> tuple[str, str]:
    """Use named fields. A writer credit alone cannot identify the singer."""
    fields = {}
    for row in body.find_all("tr"):
        cells = row.find_all("td")
        if len(cells) == 2:
            fields[cells[0].text().strip(" :").casefold()] = cells[1].text()
    for child in body.children:
        if isinstance(child, str):
            key, sep, value = child.partition(":")
            if sep and value.strip():
                fields.setdefault(key.strip().casefold(), " ".join(value.split()))
    title = fields.get("judul lagu") or fields.get("judul lirik", "")
    artist = next(
        (fields[k] for k in ("nama artis", "penyanyi", "vocal", "vokal", "artis") if k in fields),
        "",
    )
    combined = fields.get("judul lagu dan pencipta")
    if combined and artist and not title:
        prefix, sep, suffix = heading.rpartition(" - ")
        if sep and suffix.casefold() == artist.casefold():
            candidate = re.sub(r"^.*?\bLagu\s+", "", prefix, flags=re.I)
            if combined.casefold().startswith(candidate.casefold() + " ("):
                title = candidate
    return title, artist


def _blocks(body: Element, title: str, singer: str) -> list[Element]:
    """Select the labeled original column, or an isolated verse block in older posts."""
    blocks = []
    for label in body.find_all("div"):
        if label.parent and _ORIGINAL.fullmatch(label.text()):
            siblings = label.parent.children
            following = siblings[siblings.index(label) + 1 :]
            block = next((x for x in following if isinstance(x, Element)), None)
            if block and block.tag == "div":
                blocks.append(block)
    for table in body.find_all("table"):
        for i, cell in enumerate(table.find_all("th")):
            if _ORIGINAL.fullmatch(cell.text()):
                for row in table.find_all("tr"):
                    cells = row.find_all("td")
                    if len(cells) > i:
                        blocks.append(cells[i])
    if blocks:
        return blocks
    if body.find("table"):
        return []
    quotes = [q for q in body.find_all("blockquote") if q.find("br") and not q.find("a")]
    if quotes:
        return quotes
    for i, child in enumerate(body.children):
        if not isinstance(child, Element) or child.tag not in ("b", "strong"):
            continue
        if child.text().casefold() not in {
            f"{title} {sep} {singer}".casefold() for sep in ("|", "-", "–")
        }:
            continue
        tail = Element("div", {}, None)
        for item in body.children[i + 1 :]:
            if isinstance(item, Element) and "abottom" in item.classes():
                break
            tail.children.append(item)
        blocks.append(tail)
    return blocks


def _lines(node: Element) -> list[str]:
    """Keep repeated verses and paragraph boundaries in document order."""
    chunks = []

    def visit(element: Element) -> None:
        for child in element.children:
            if isinstance(child, str):
                chunks.append(child)
            elif child.tag == "br":
                chunks.append("\n")
            elif child.tag not in ("script", "style", "template"):
                if child.tag in ("p", "div"):
                    chunks.append("\n\n")
                visit(child)
                if child.tag in ("p", "div"):
                    chunks.append("\n\n")

    visit(node)
    return [" ".join(line.split()) for line in "".join(chunks).splitlines()]


def _reject(block: Element, lines: list[str]) -> str:
    if any(
        re.search(r"\b(?:terjema+han|translation|translated|artinya)\b", line, re.I)
        for line in lines
    ):
        return "translation"
    if any(
        _CHORD.fullmatch(line)
        or re.search(r"\b(?:chord|kunci gitar|akor)\b|\[[A-G]m?#?\]", line, re.I)
        for line in lines
    ):
        return "chords"
    if block.find("a") or any(_UNRELATED.search(line) or len(line) > 160 for line in lines):
        return "commentary"
    if sum(any(c.isalpha() for c in line) for line in lines) < 8:
        return "short_text"
    return ""


def parse_song(html: str, url: str) -> tuple[dict | None, list[tuple[None, str]], str]:
    if not song_id(url):
        return None, [], "not_song_page"
    root = page_tree(re.sub(r"<br\s*/?>[ \t]*\r?\n", "<br>", html, flags=re.I))
    canonical = [
        a.attrs.get("href") for a in root.find_all("link") if a.attrs.get("rel") == "canonical"
    ]
    if canonical != [url]:
        return None, [], "unconfirmed_version"
    bodies = root.find_all("div", "post-body")
    if len(bodies) != 1:
        return None, [], "no_post_body"
    body = bodies[0]
    post = body.attrs.get("data-id", "")
    if not re.fullmatch(r"[0-9]+", post):
        return None, [], "no_post_id"
    heading = root.find("h1")
    text = body.text()
    if _REFERRAL.search(text):
        return None, [], "referral"
    if _EXCERPT.search(text):
        return None, [], "excerpt"
    title, singer = _credits(body, heading.text() if heading else "")
    if not title:
        return None, [], "no_title"
    if not singer or singer in {"-", "//", "?"}:
        return None, [], "no_artist"
    if not heading or title.casefold() not in heading.text().casefold():
        return None, [], "title_mismatch"
    blocks = _blocks(body, title, singer)
    if len(blocks) != 1:
        return None, [], "ambiguous_blocks" if blocks else "no_lyric_block"
    lines = [line for line in _lines(blocks[0]) if not _SECTION.fullmatch(line)]
    if reason := _reject(blocks[0], lines):
        return None, [], reason
    artists = [
        (None, name)
        for name in re.split(r"\s+(?:feat\.?|ft\.?|featuring|&)\s+", singer, flags=re.I)
        if name
    ]
    return song_row(sys.modules[__name__], url, title, artists, lines, provider_song_id=post)
