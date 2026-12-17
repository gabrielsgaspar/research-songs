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


_ORIGINAL = re.compile(
    r"(?:Kolom\s*1\s*:\s*)?(?:Teks )?Lirik (?:Asli(?: Resmi| Panggung)?|(?:Panggung )?Resmi)"
    r"(?: \([^()]{1,40}\))?",
    re.I,
)
_REFERRAL = re.compile(
    r"(?:full lyrics|lirik (?:lagu )?lengkap(?:nya)?).{0,95}"
    r"(?:searching|google|telusuri|cari di|kunjungi|spotify|youtube|joox|apple music)"
    r"|(?:search|cari|telusuri).{0,45}(?:full lyrics|lirik lengkap)",
    re.I,
)
_EXCERPT = re.compile(r"\b(?:cuplikan|penggalan|potongan|kutipan pembuka|excerpt|preview)\b", re.I)
_CUE = re.compile(
    r"[\[(#]?\s*(?:pre[- ]?|post[- ]?)?(?:ref{1,2}(?:rain)?|chorus|verse|bait|intro|outro|bridge|"
    r"hook|interlude|instrumental|drop|break|ending|coda|musik|solo|penutup|pria|wanita|duet|choir|all|jembatan)"
    r"(?:\s*\d+)?(?:\s*/\s*\w+)?\s*:?\s*[\])]?\s*:?|\*+|"
    r"\[(?:(?:rap |double |pre-|post-)?(?:verse|hook|chorus|bridge|intro|outro|"
    r"reff?|refrain|drop|vokal|breakdown)\b[^]]{0,70}|"
    r"[IVX*]+|[^\]]{1,45}:)\]",
    re.I,
)
_REPEAT = re.compile(
    r"^[\[(]?\s*(?:(?:back to|kemb?ali ke|ulang(?:i)?|repeat)\s*:?\s*"
    r"(?:reff?|chorus|verse|[＊*#])|"
    r"(?:lirik|teks)\s+(?:seterusnya|selanjutnya|resmi dilanjutkan)|(?:re[f]+|chorus)\s+\d+\s*x)\b",
    re.I,
)
_NOTE = r"[A-G][#b]?(?:maj|min|m|sus|dim|aug|add)?\d*(?:/[A-G][#b]?)?"
_CHORD_LINE = re.compile(rf"{_NOTE}(?:[\s.-]+{_NOTE})+[\s.-]*")
_INLINE = re.compile(rf"\[{_NOTE}\]")
_OMISSION = re.compile(r"(?:[. …]{3,}|…|\[\.{3}\]|bersambung|dst\.?|etc\.?)", re.I)
_UNRELATED = re.compile(
    r"blogspot\.|courtesy of|(?:lirik|lyrics)\S*\.(?:com|asia|id|net)|"
    r"https?://|www\.|lirikindonesia|baca juga|silah?kan|berikut ini|"
    r"spotify|youtube|google|itunes|joox|deezer|hak cipta|"
    r"^(?:makna|keterangan|pencipta|penyanyi|judul lagu|lirik lagu|artikel|catatan)\b",
    re.I,
)


_TRANSLATION = re.compile(
    r"\b(?:terjema+han|translation|translated|artinya|romanized|romanization)\b", re.I
)
_BREAK = re.compile(r"<br\s*/?>[ \t]*\r?\n", re.I)


def _key(text: str) -> str:
    return "".join(ch for ch in text.casefold() if ch.isalnum())


def _credits(body: Element, heading: str) -> tuple[str, str]:
    """Read label values across inline markup. Never use a writer as the singer."""
    fields = {}
    for row in body.find_all("tr"):
        cells = row.find_all("td")
        if len(cells) == 2:
            fields[cells[0].text().strip(" :").casefold()] = cells[1].text()
    if not fields:
        for line in _lines(body)[:30]:
            key, sep, value = line.replace("：", ":").partition(":")
            if sep and value.strip():
                fields.setdefault(key.strip().casefold(), value.strip().removeprefix(".").strip())

    def field(*names: str) -> str:
        return next((fields[k] for k in names if fields.get(k)), "")

    title = field("judul lagu", "judul lirik", "judul lirik lagu", "judul lagu / lirik")
    artist = field(
        "nama artis",
        "penyanyi",
        "artis penyanyi",
        "artis / penyanyi",
        "vocal",
        "vokal",
        "artis",
        "nama penyanyi",
        "nama artis / penyanyi",
        "nama penyanyi / artis",
        "nama artis / pelantun",
        "nama artis / vokalis",
    )
    combined = field(
        "judul lagu dan pencipta",
        "judul lagu & pencipta",
        "judul lagu dan informasi",
        "judul lagu dan album",
    )
    if not title and combined:
        candidate = _confirmed(combined, heading)
        if _key(candidate) in _key(heading):
            title = candidate
    title = re.sub(r"^Lirik Lagu\s+", "", title, flags=re.I)
    title = re.sub(r"\s+dan terjema+han$", "", title, flags=re.I)
    return _confirmed(title, heading), _confirmed(artist, heading)


def _confirmed(value: str, heading: str) -> str:
    """Drop explanatory parentheses only when the heading confirms the shorter value."""
    if not value or _key(value) in _key(heading):
        return value
    stem, sep, note = value.partition(" (")
    if (
        sep
        and note.endswith(")")
        and not re.search(
            r"\b(?:feat|ft|versi|version|remix|cover|live|duet|acoustic|instrumental)\b", note, re.I
        )
    ):
        if _key(stem) in _key(heading):
            return stem.strip()
    return value


def _tail(body: Element, title: str, singer: str) -> list[Element]:
    """Find a second heading after the credits, before any separate translation."""
    blocks = []
    for i, child in enumerate(body.children):
        if not isinstance(child, Element) or child.tag not in ("b", "strong", "h2"):
            continue
        label = child.text()
        if _TRANSLATION.search(label):
            continue
        key = _key(
            re.sub(
                r"^(?:Berikut\s*(?:Cuplikan)?\s*:?\s*)?(?:Lirik Lagu\s+)?", "", label, flags=re.I
            )
        )
        if key not in {_key(title + singer), _key(singer + title)}:
            continue
        tail = Element("div", {}, None)
        for x in body.children[i + 1 :]:
            if isinstance(x, Element):
                if (
                    "abottom" in x.classes()
                    or x.tag in ("b", "strong", "h2")
                    and _TRANSLATION.match(x.text())
                ):
                    break
            tail.children.append(x)
        if not any(
            re.match(r"^(?:judul|penyanyi|artis|vocal|vokal)\b.*:", line, re.I)
            for line in _lines(tail)
        ):
            blocks.append(tail)
    return blocks


def _original(label: str) -> bool:
    return bool(
        _ORIGINAL.fullmatch(label)
        and not re.search(r"terjem|latin|translit|romaniz|arti\b|cuplikan|kutipan", label, re.I)
    )


def _blocks(body: Element, title: str, singer: str) -> list[Element]:
    """Select the labeled original column, or an isolated verse block in older posts."""
    blocks = []
    for label in body.find_all("div"):
        if label.parent and _original(label.text()):
            siblings = label.parent.children
            following = siblings[siblings.index(label) + 1 :]
            block = next((x for x in following if isinstance(x, Element)), None)
            if block and block.tag == "div":
                blocks.append(block)
    for table in body.find_all("table"):
        for i, cell in enumerate(table.find_all("th")):
            if _original(cell.text()):
                for row in table.find_all("tr"):
                    cells = row.find_all("td")
                    if len(cells) > i:
                        blocks.append(cells[i])
    if blocks:
        return blocks
    if body.find("table"):
        return _scores(body)
    quotes = [q for q in body.find_all("blockquote") if q.find("br") and not q.find("a")]
    if quotes:
        return quotes
    return _tail(body, title, singer)


def _scores(body: Element) -> list[Element]:
    """Use a score only when there is no original column and the score has an ending."""
    if not any(re.search("kunci gitar|chord gitar", h.text(), re.I) for h in body.find_all("h2")):
        return []
    scores = []
    for node in body.elements():
        if node.tag not in ("div", "pre") or node.find("div") or node.find("table"):
            continue
        lines = _lines(node)
        if sum(bool(_CHORD_LINE.fullmatch(line)) for line in lines) < 3:
            continue
        if any(re.match(r"^[\[(]?(?:ending|coda|outro)\b", line, re.I) for line in lines):
            scores.append(node)
    return scores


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
                if child.tag in ("p", "div", "h2", "h3"):
                    chunks.append("\n\n")
                visit(child)
                if child.tag in ("p", "div", "h2", "h3"):
                    chunks.append("\n\n")

    visit(node)
    return [" ".join(line.split()) for line in "".join(chunks).splitlines()]


def _verses(block: Element, title: str, singer: str) -> tuple[list[str], str]:
    """Separate section labels from verses. Only strip chords in a consistent score."""
    raw = _lines(block)
    score = sum(bool(_CHORD_LINE.fullmatch(line)) for line in raw) >= 3
    inline = sum(bool(_INLINE.search(line)) for line in raw) >= 3
    lines = []
    for line in raw:
        if not line:
            if lines and lines[-1]:
                lines.append("")
            continue
        if re.match(
            r"^(?:repeat\b|chorus\s+(?:x\d|\()|(?:verse|chorus|reff)\s+\d+\s*x)", line, re.I
        ):
            return [], "excerpt"
        if re.search(r"\blirik anda\b", line, re.I):
            return [], "commentary"
        line = re.sub(r"^\[[A-Z][a-z]+/[A-Z][a-z]+\]\s+(?=\S)", "", line)
        line = re.sub(r"^Chorus:\s+(?=\S)", "", line, flags=re.I)
        line = re.sub(r"\s*[\[(]?\b\d+\s*x[\])]?\s*$", "", line, flags=re.I)
        if score:
            line = re.sub(
                r"^[\[(](?:intro|outro|ending|coda|interlude)[\])]\s*:?[ ]*", "", line, flags=re.I
            )
            if not line:
                continue
        if _CUE.fullmatch(line) and line.casefold() not in {
            "all",
            "solo",
            "musik",
            "pria",
            "wanita",
        }:
            continue
        if _REPEAT.search(line) or _OMISSION.fullmatch(line) or line.endswith("[...]"):
            return [], "excerpt"
        if re.match(r"^(?:Berikut\s*:?\s*)?(?:Cuplikan\s*:\s*)?Lirik Lagu\b", line, re.I):
            if not lines and _key(title) in _key(line) and _key(singer) in _key(line):
                continue
            return [], "commentary"
        if (
            re.match(r"^(?:terjema+han|translation)\b", line, re.I)
            and block.tag == "blockquote"
            and any(_TRANSLATION.match(x.text()) and x.text() == line for x in block.find_all("h2"))
        ):
            break
        if re.match(r"^(?:arti (?:dari )?lirik|arti lagu)\b", line, re.I):
            return [], "translation"
        if _TRANSLATION.search(line) or re.match(
            r"^(?:versi arab|hangul|transliterasi|terjemah)\b", line, re.I
        ):
            return [], "translation"
        if score and (re.fullmatch(_NOTE, line) or _CHORD_LINE.fullmatch(line)):
            continue
        if (
            score
            and re.search(rf"(?:^|\s){_NOTE}(?:\s|$)", line)
            and not re.search(r"[a-z]{3,}", line)
        ):
            return [], "chords"
        if inline:
            line = _INLINE.sub("", line).strip()
        if (
            _CHORD_LINE.fullmatch(line)
            or _INLINE.search(line)
            or re.search(r"\b(?:chord|kunci gitar|akor)\b", line, re.I)
        ):
            return [], "chords"
        if _EXCERPT.search(line) or line.casefold().startswith("cuplikan"):
            return [], "excerpt"
        if re.match(r"^(?:lirik|lyrics|terjem|verse |intro |outro |reff\b)", line, re.I):
            return [], "commentary"
        if _UNRELATED.search(line) or len(line) > 160 or re.fullmatch(r"[\w .'-]{1,35}:", line):
            return [], "commentary"
        if line.startswith("[") or re.match(r"^(?:intro|outro|chorus|hook|bridge)\b", line, re.I):
            return [], "unclear_annotation"
        if (
            re.search(r"\blirik\b", line, re.I)
            and _key(title) in _key(line)
            and _key(singer) in _key(line)
        ):
            return [], "commentary"
        if line:
            lines.append(line)
    if (
        sum(bool(re.fullmatch(r"\(.*\)", line)) for line in lines) >= 4
        and sum(
            bool(a and not a.startswith("(") and b.startswith("(") and b.endswith(")"))
            for a, b in zip(lines, lines[1:], strict=False)
        )
        >= 4
    ):
        return [], "translation"
    if block.find("a"):
        return [], "commentary"
    if sum(any(c.isalpha() for c in line) for line in lines) < 8:
        return [], "short_text"
    if (score or inline) and not _complete_repeat(lines):
        return [], "chords"
    return lines, ""


def _complete_repeat(lines: list[str]) -> bool:
    """Require a repeated line pair in separate stanzas on scores and preview posts."""
    stanzas = re.split(r"\n{2,}", "\n".join(lines).strip())
    if sum(bool(line) for line in lines) < 16 or len(stanzas) < 3:
        return False
    seen = set()
    for stanza in stanzas:
        keys = [_key(line) for line in stanza.splitlines()]
        pairs = {
            (a, b)
            for a, b in zip(keys, keys[1:], strict=False)
            if a != b and min(len(a), len(b)) >= 8
        }
        if pairs & seen:
            return True
        seen.update(pairs)
    return False


def _performers(singer: str) -> list[tuple[None, str]]:
    singer = re.sub(
        r",?\s*\(,?(?:feat(?:uring)?|ft)[.,]?\s*([^()]+)\)$", r" feat. \1", singer, flags=re.I
    )
    artists = [
        (None, name.strip())
        for name in re.split(r"\s+(?:feat\.?|ft\.?|featuring|&)\s+", singer, flags=re.I)
    ]
    if any(not _key(name) or name.count("(") != name.count(")") for _, name in artists):
        return []
    return artists


def _confirmed_credits(heading: str, title: str, artists: list[tuple[None, str]]) -> bool:
    """Check each name in order without joining text across the song title."""
    heading = re.sub(r"^Lirik Lagu\s+", "", heading, flags=re.I)
    remaining = _key(heading).replace(_key(title), " ", 1)
    for _, name in artists:
        _, match, remaining = remaining.partition(_key(name))
        if not match:
            return False
    return True


def parse_song(html: str, url: str) -> tuple[dict | None, list[tuple[None, str]], str]:
    if not song_id(url):
        return None, [], "not_song_page"
    root = page_tree(_BREAK.sub("<br>", html))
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
    h1 = root.find("h1")
    heading = h1.text() if h1 else ""
    text = body.text()
    if _REFERRAL.search(text):
        return None, [], "referral"
    preview = _EXCERPT.search(text)
    if preview and (
        body.find("table")
        or not re.search(r"Berikut\s+Cuplikan\s*:\s*Lirik Lagu\b", text, re.I)
        or re.search(r"\b(?:penggalan|potongan|kutipan|excerpt|preview)\b", text, re.I)
    ):
        return None, [], "excerpt"
    title, singer = _credits(body, heading)
    if not _key(title):
        return None, [], "no_title"
    if not _key(singer) or re.match(r"^lirik lagu\b", singer, re.I):
        return None, [], "no_artist"
    if _key(title) not in _key(heading):
        return None, [], "title_mismatch"
    if re.match(r"^(?:lagu\b|various artists|penyanyi\b|seperti\b|feat\b|\(feat\b)", singer, re.I):
        return None, [], "no_artist"
    artists = _performers(singer)
    if not artists:
        return None, [], "no_artist"
    if not _confirmed_credits(heading, title, artists) or _key(singer) == _key(title):
        return None, [], "artist_mismatch"
    blocks = _blocks(body, title, singer)
    if len(blocks) != 1:
        return None, [], "ambiguous_blocks" if blocks else "no_lyric_block"
    block = blocks[0]
    lines, reason = _verses(block, title, singer)
    if reason:
        return None, [], reason
    if preview and not _complete_repeat(lines):
        return None, [], "excerpt"
    return song_row(sys.modules[__name__], url, title, artists, lines, provider_song_id=post)
