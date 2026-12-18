"""Read the saved pages of a lyric site into one lyric table, with one page reader per site.

The pages are in a packed raw folder (`raw/<source>/<YYYYMMDD>/`, parts
`pages-*.tar.gz`). Each request of the crawl is one receipt
(`.../receipts/<id>.json`: URL, HTTP status, error, headers) and one response body
(`.../responses/[<day>/]<id>.body`, or `.body.gz` when the crawl stored it gzipped).
Crawls name the receipt fields in one of two ways (`status`, `headers`, `started_at`
or `http_status`, `response_headers`, `fetched_at_utc`). The packer writes members in
name order, so the receipts come before the responses.

A site module names `SOURCE`, `BASE`, `COLUMNS` (the lyric columns, with
`provider_song_id`, `song_url` and `retrieved_at_utc`), `ARTIST_URL` (the artist page
with `{}` for the artist id, or a function of the artist id), `INSTRUMENTAL` and
`TITLE_KINDS` (see `song_row`) and two functions: `song_id(url)` returns the song id of
a song page URL or None, and
`parse_song(html, url)` returns the row, the performers as (artist id, name) and '',
or None, [] and the reason the page gives no song. `song_row` makes that result from
what the page shows.

`parse_folder` reads the parts as a stream and extracts nothing to disk. It writes a
new folder `raw/<source>/<YYYYMMDD>/` with `<source>_lyrics.parquet` (the shape of the
family `site_snapshot` of `songs dumps build`), `<source>_artist_songs.parquet` (each
performer of each song, in page order) and a manifest whose input is the packed
folder. It never writes over a folder.
"""

import gzip
import importlib
import json
import re
import tarfile
from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from datetime import UTC, datetime
from html.parser import HTMLParser
from pathlib import Path
from types import ModuleType
from urllib.parse import urljoin, urlsplit

import duckdb
import pandas as pd

from songs.common import manifests, paths, run_records
from songs.stage_00_ingest.dump_match import name_key
from songs.stage_00_ingest.dumps import check_raw_input

# The sources that have a page reader: a module of the same name in this package.
SITES = (
    "aama",
    "akordite",
    "afghansonglyrics",
    "altkia",
    "besedilo",
    "chordmyanmar",
    "cuspajz",
    "geolyrics",
    "georgianlyrics",
    "gitimala",
    "glatkistan",
    "guitarparty",
    "hopamchuan",
    "hopamviet",
    "jaimeroos",
    "joinmyjam",
    "kapanlagi",
    "kyrgyzaudio",
    "lacoccinelle",
    "letras",
    "loibaihat",
    "lyricsaz",
    "lyricslk",
    "matinder",
    "mediastar",
    "mojimlyrics",
    "musiburma",
    "musica",
    "opmtunes",
    "paroles2chansons",
    "parolesnet",
    "pesmarica",
    "pesninet",
    "pisniua",
    "satext",
    "slolyrics",
    "solfegebohio",
    "songteksten",
    "tekstpesnionline",
    "textpesenok",
    "versurius",
)
CREDIT_COLUMNS = ("provider_song_id", "credit_position", "provider_artist_id", "artist_name")
ParseSong = Callable[[str, str], tuple[dict | None, list[tuple], str]]
_CHARSET = re.compile(rb"""charset\s*=\s*["']?([A-Za-z0-9_-]+)""")


class ParseError(ValueError):
    """The folder cannot be parsed."""


def site_module(source: str) -> ModuleType:
    """Return the page reader of a source. Raise ParseError when the source has none."""
    if source not in SITES:
        raise ParseError(f"no page parser for {source}; one exists for {', '.join(SITES)}")
    return importlib.import_module(f"songs.stage_00_ingest.{source}")


def decode(body: bytes, content_type: str | None) -> str | None:
    """Return the page as text, or None when its bytes do not decode.

    UTF-8 first. Then the charset of the header or of the page, when it names one.
    """
    try:
        return body.decode("utf-8-sig")
    except UnicodeDecodeError:
        pass
    named = _CHARSET.search((content_type or "").encode("ascii", "replace")) or _CHARSET.search(
        body[:4096]
    )
    if named is None:
        return None
    try:
        return body.decode(named[1].decode("ascii"))
    except LookupError, UnicodeDecodeError:
        return None


def song_row[Id: str | None](
    site: ModuleType,
    url: str,
    title: str,
    artists: Sequence[tuple[Id, str]],
    lines: list[str],
    **columns: str | None,
) -> tuple[dict | None, list[tuple[Id, str]], str]:
    """Return the row, the performers and '' of a song page, or None, [] and the reason.

    `lines` are the text lines as the page shows them; the text squeezes spaces and keeps
    at most one empty line between stanzas. A text that is a whole `site.INSTRUMENTAL`
    value gives no row. A title word of `site.TITLE_KINDS` sets `text_kind`. `columns`
    fill or replace other lyric columns, such as `release_year_raw` or `text_kind`. An
    artist with no id (None) has no `artist_url`.
    """
    artists = list(dict.fromkeys(artists))
    title = " ".join(title.split())
    text = "\n".join(" ".join(line.split()) for line in lines)
    lyrics = re.sub(r"\n{3,}", "\n\n", text).strip()
    if not artists:
        return None, [], "no_artist"
    if not title:
        return None, [], "no_title"
    if not name_key(lyrics):
        return None, [], "empty_text"
    if name_key(lyrics) in site.INSTRUMENTAL:
        return None, [], "instrumental"
    words = name_key(title).split()
    kind = next((kind for word, kind in site.TITLE_KINDS if word in words), "lyrics")
    artist_id = artists[0][0]
    if artist_id is None:
        artist_url = None
    elif callable(site.ARTIST_URL):
        artist_url = site.ARTIST_URL(artist_id)
    else:
        artist_url = site.ARTIST_URL.format(artist_id)
    row = dict.fromkeys(site.COLUMNS)
    row.update(
        provider_song_id=site.song_id(url),
        song_url=url,
        song_name=title,
        artist_name=artists[0][1],
        artist_url=artist_url,
        lyrics=lyrics,
        text_kind=kind,
    )
    row.update(columns)
    return row, artists, ""


def site_path(base: str, url: str) -> str | None:
    """Return the path of `url` when it is on the host of `base`, or None.

    `www` is ignored. The path has no trailing slash, except the root `/`.
    """
    parts = urlsplit(urljoin(base + "/", url))
    host = (parts.hostname or "").casefold().removeprefix("www.")
    expected = (urlsplit(base).hostname or "").casefold().removeprefix("www.")
    if not host or host != expected or parts.scheme not in ("http", "https"):
        return None
    path = parts.path or "/"
    return path if path == "/" else path.rstrip("/")


class _Anchors(HTMLParser):
    """The href and the text of each anchor, in page order."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.found: list[tuple[str, str]] = []
        self._href: str | None = None
        self._text = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a":
            self._href = dict(attrs).get("href") or ""
            self._text = ""

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._href is not None:
            self.found.append((self._href, " ".join(self._text.split())))
            self._href = None

    def handle_data(self, data: str) -> None:
        if self._href is not None:
            self._text += data


def page_links(html: str) -> list[tuple[str, str]]:
    """Return (href, text) of each anchor. The href is the raw value of the attribute."""
    parser = _Anchors()
    parser.feed(html)
    parser.close()
    return parser.found


VOID_TAGS = frozenset(
    {
        "area",
        "base",
        "basefont",
        "bgsound",
        "br",
        "col",
        "command",
        "embed",
        "frame",
        "hr",
        "image",
        "img",
        "input",
        "isindex",
        "keygen",
        "link",
        "menuitem",
        "meta",
        "nextid",
        "param",
        "source",
        "spacer",
        "track",
        "wbr",
    }
)
_HIDDEN_TEXT = frozenset({"script", "style", "template"})


class Element:
    """One element of a page: the tag, the attributes and the children in page order.

    A child is an `Element` or a text. `page_tree` makes the elements. An attribute
    without a value is ''. When an attribute is given twice, the last value counts.
    """

    __slots__ = ("attrs", "children", "parent", "tag")

    def __init__(self, tag: str, attrs: dict[str, str], parent: Element | None) -> None:
        self.tag = tag
        self.attrs = attrs
        self.parent = parent
        self.children: list[Element | str] = []

    def classes(self) -> list[str]:
        """Return the class names of the element."""
        return self.attrs.get("class", "").split()

    def elements(self) -> Iterator[Element]:
        """Return every element below this one, in page order."""
        stack = [iter(self.children)]
        while stack:
            child = next(stack[-1], None)
            if child is None:
                stack.pop()
            elif isinstance(child, Element):
                yield child
                stack.append(iter(child.children))

    def find_all(self, tag: str | None = None, cls: str | None = None) -> list[Element]:
        """Return the elements below this one that have the tag and the class name."""
        return [
            element
            for element in self.elements()
            if (tag is None or element.tag == tag) and (cls is None or cls in element.classes())
        ]

    def find(self, tag: str | None = None, cls: str | None = None) -> Element | None:
        """Return the first element below this one that has the tag and the class name, or None."""
        return next(iter(self.find_all(tag, cls)), None)

    def text(self, leave_out: Callable[[Element], bool] | None = None) -> str:
        """Return the visible text on one line: each text stripped, then joined with one space.

        The text of script, style and template elements is not visible. `leave_out` names
        other elements whose text does not count.
        """
        pieces: list[str] = []
        stack = [iter(self.children)]
        while stack:
            child = next(stack[-1], None)
            if child is None:
                stack.pop()
            elif isinstance(child, str):
                if child.strip():
                    pieces.append(child.strip())
            elif child.tag not in _HIDDEN_TEXT and not (leave_out and leave_out(child)):
                stack.append(iter(child.children))
        return " ".join(" ".join(pieces).split())


def verse_text(node: Element) -> str:
    """Return the inline text with one newline for each line break."""
    return "".join(
        child if isinstance(child, str) else "\n" if child.tag == "br" else verse_text(child)
        for child in node.children
        if isinstance(child, str) or child.tag not in {"script", "style"}
    )


class _Tree(HTMLParser):
    """Build the elements of a page.

    An end tag closes the nearest open element with that tag and every element opened
    after it. An end tag with no open element of its tag does nothing. Comments are left out.
    """

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = Element("", {}, None)
        self._open = [self.root]

    def _add(self, tag: str, attrs: list[tuple[str, str | None]]) -> Element:
        element = Element(tag, {name: value or "" for name, value in attrs}, self._open[-1])
        self._open[-1].children.append(element)
        return element

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        element = self._add(tag, attrs)
        if tag not in VOID_TAGS:
            self._open.append(element)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._add(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        for depth in range(len(self._open) - 1, 0, -1):
            if self._open[depth].tag == tag:
                del self._open[depth:]
                return

    def handle_data(self, data: str) -> None:
        children = self._open[-1].children
        if children and isinstance(children[-1], str):
            children[-1] += data
        else:
            children.append(data)


def page_tree(html: str) -> Element:
    """Return the root of the elements of a page. The root has no tag."""
    parser = _Tree()
    parser.feed(html)
    parser.close()
    return parser.root


class _Plain(HTMLParser):
    """The visible text of a page, without script or style."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("script", "style"):
            self._skip += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style") and self._skip:
            self._skip -= 1
        if tag in ("br", "p", "div", "tr", "h1", "h2", "li"):
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.parts.append(data)


def plain_text(html: str) -> str:
    """Return the visible text of a page, one block per line."""
    parser = _Plain()
    parser.feed(html)
    parser.close()
    return "\n".join(" ".join(line.split()) for line in "".join(parser.parts).splitlines())


def _member_kind(name: str) -> tuple[str, str]:
    """Return ('receipts' or 'responses', the request id) of a member, or ('', '')."""
    parts = name.split("/")
    for kind in ("receipts", "responses"):
        if kind in parts[-3:-1]:
            return kind, parts[-1].split(".", 1)[0]
    if parts[-4:-2] == ["raw", "song"]:  # mojimlyrics: <id>.html, then its receipt <id>.json
        extension = parts[-1].rsplit(".", 1)[-1]
        if extension in ("html", "json"):
            return ("responses" if extension == "html" else "receipts"), parts[-1].split(".", 1)[0]
    return "", ""


def _field(receipt: dict, *names: str):
    """Return the first field of a receipt that is set, under any of its names."""
    return next((receipt[name] for name in names if receipt.get(name) is not None), None)


def _content_type(receipt: dict) -> str | None:
    headers = _field(receipt, "headers", "response_headers") or {}
    found = {key.lower(): value for key, value in headers.items()}.get("content-type")
    return found or receipt.get("content_type")


def read_pages(
    folders: Sequence[Path], site: ModuleType, parse_song: ParseSong | None = None
) -> tuple[list[dict], list[tuple], Counter]:
    """Read the packed folders in order and keep the first page for each song."""
    rows: dict[str, dict] = {}
    credits: list[tuple] = []
    counts: Counter = Counter()
    if parse_song is None and hasattr(site, "parser_from_listings"):
        parse_song = site.parser_from_listings(_listings(folders, site))
    for receipt, body in _saved_pages(folders, site, counts):
        reason = _one_page(site, receipt, body, rows, credits, parse_song)
        counts[reason or "songs_out"] += 1
    return list(rows.values()), credits, counts


def _listings(folders: Sequence[Path], site: ModuleType) -> Iterator[tuple[str, str]]:
    """Read the index first, even when a song precedes its listing in the archive."""
    for receipt, body in _saved_pages(folders, site, Counter()):
        if not receipt or _field(receipt, "status", "http_status") != 200 or receipt.get("error"):
            continue
        url = receipt.get("url") or ""
        if site.is_listing(url):
            html = decode(body, _content_type(receipt))
            if html is not None:
                yield url, html


def _saved_pages(
    folders: Sequence[Path], site: ModuleType, counts: Counter
) -> Iterator[tuple[dict | None, bytes]]:
    for folder in folders:
        parts = sorted(folder.glob("pages-*.tar.gz"))
        if not parts:
            raise ParseError(f"{folder.name} has no pages-*.tar.gz parts")
        receipts: dict[str, dict] = {}
        waiting: dict[str, bytes] = {}
        for part in parts:
            with tarfile.open(part, mode="r|gz", encoding="utf-8") as tar:
                for member in tar:
                    kind, key = _member_kind(member.name)
                    if not member.isfile() or not kind:
                        continue
                    stream = tar.extractfile(member)
                    if stream is None:
                        raise ParseError(f"cannot read {member.name} in {part.name}")
                    data = stream.read()
                    if member.name.endswith(".gz"):
                        data = gzip.decompress(data)
                    if kind == "receipts":
                        receipts[key] = json.loads(data.decode("utf-8"))
                        if key in waiting:
                            yield receipts.pop(key), waiting.pop(key)
                        continue
                    counts["pages_in"] += 1
                    if getattr(site, "RECEIPT_AFTER_PAGE", False) and key not in receipts:
                        waiting[key] = data
                        continue
                    yield receipts.pop(key, None), data
        counts["receipts_without_page"] += len(receipts)
        counts["no_receipt"] += len(waiting)


def _one_page(
    site: ModuleType,
    receipt: dict | None,
    data: bytes,
    rows: dict[str, dict],
    credits: list,
    parse_song: ParseSong | None = None,
) -> str:
    """Add the song of one page to `rows` and `credits`. Return '' or the reason it gives none."""
    if receipt is None:
        return "no_receipt"
    if _field(receipt, "status", "http_status") != 200 or receipt.get("error"):
        return "error_status"
    url = receipt.get("url") or ""
    if site.song_id(url) is None:
        return "not_song_page"
    html = decode(data, _content_type(receipt))
    if html is None:
        return "bad_encoding"
    row, artists, reason = (parse_song or site.parse_song)(html, url)
    if row is None:
        return reason
    if row["provider_song_id"] in rows:
        return "duplicate_url"
    evidence = receipt.get("source_evidence") or {}
    row["retrieved_at_utc"] = evidence.get("requested_at") or _field(
        receipt, "started_at", "fetched_at_utc", "started_at_utc"
    )
    rows[row["provider_song_id"]] = row
    credits.extend(
        (row["provider_song_id"], position, artist_id, name)
        for position, (artist_id, name) in enumerate(artists, start=1)
    )
    return ""


def parse_folder(
    data: Path, source: str, raw_input: str, *, day: str | None = None, also: Sequence[str] = ()
) -> dict:
    """Parse a packed folder and write the new raw folder of the same source. Return the counts.

    `raw_input` is `raw/<source>/<YYYYMMDD>/`, relative to the data folder. The new
    folder has the date of today in UTC, or `day`.
    """
    site = site_module(source)
    inputs = list(dict.fromkeys(check_raw_input(item) for item in (raw_input, *also)))
    for item in inputs:
        if not item.startswith(f"raw/{source}/") or not (data / item).is_dir():
            raise ParseError(f"no folder raw/{source}/<YYYYMMDD>/ at {item}")
    folder = paths.raw_dir(data, source, day or datetime.now(UTC).strftime("%Y%m%d"))
    if folder.exists():
        raise FileExistsError(
            f"{paths.data_relative(data, folder)} exists; raw data is never written over"
        )
    parser, catalog_inputs = (
        site.prepare_parser(data) if hasattr(site, "prepare_parser") else (None, [])
    )
    rows, credits, counts = read_pages([data / item for item in inputs], site, parser)
    if not rows:
        raise ParseError(f"{raw_input} gave no song")
    folder.mkdir(parents=True)
    with duckdb.connect() as connection:
        connection.execute("SET memory_limit = '4GB'")
        connection.execute("SET threads = 2")
        lyric = pd.DataFrame(rows, columns=list(site.COLUMNS), dtype="string")
        credit = pd.DataFrame(credits, columns=list(CREDIT_COLUMNS))
        for frame, name in ((lyric, "lyrics"), (credit, "artist_songs")):
            connection.register("frame", frame)
            connection.execute(
                "COPY (SELECT * FROM frame) TO ? (FORMAT parquet, COMPRESSION zstd)",
                [(folder / f"{source}_{name}.parquet").as_posix()],
            )
            connection.unregister("frame")
    report = {"pages_in": counts["pages_in"], "songs_out": counts["songs_out"]}
    totals = ("pages_in", "songs_out", "receipts_without_page")
    left_out = sorted(name for name in counts if name not in totals)
    report.update({f"left_out_{name}": counts[name] for name in left_out if counts[name]})
    if counts["receipts_without_page"]:
        report["receipts_without_page"] = counts["receipts_without_page"]
    report["credits_out"] = len(credits)
    manifests.write_manifest(
        data,
        folder,
        "raw",
        source=source,
        inputs=[*inputs, *catalog_inputs],
        origin={"url": site.BASE, "retrieved_utc": None, "license": None},
        counts=report,
        notes=f"Parsed from the saved pages of {', '.join(inputs)} at {run_records.utc_now()}.",
    )
    return {"path": paths.data_relative(data, folder), **report}
