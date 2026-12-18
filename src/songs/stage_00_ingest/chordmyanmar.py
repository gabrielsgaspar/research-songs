"""Read the public song list and chord sheets on ChordMyanmar."""

import hashlib
import re
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable, Set
from functools import partial

from songs.stage_00_ingest.pesmarica import is_chord_line
from songs.stage_00_ingest.site_pages import Element, ParseSong, page_tree, song_row, verse_text

SOURCE = "chordmyanmar"
BASE = "https://chordmyanmar.com"
INDEX = BASE + "/songs"
DIRECTORY = BASE + "/artists"
SEEDS = (INDEX, DIRECTORY)
REQUIRE_REQUEST_LIMIT = True
LISTINGS_FIRST = True
_SLUG = r"[a-zA-Z0-9_-]+"
_ARTIST = re.compile(re.escape(DIRECTORY) + rf"/({_SLUG})(?:\?page=[1-9][0-9]*)?")
_SONG = re.compile(re.escape(DIRECTORY) + rf"/({_SLUG}/{_SLUG})")
_PAGE = re.compile(re.escape(BASE) + r"/(songs|artists)(?:\?page=([1-9][0-9]*))?")
_RANGE = re.compile(r"Showing (\d+) to (\d+) of (\d+) results")


def song_id(url: str) -> str | None:
    match = _SONG.fullmatch(url)
    return match[1] if match else None


def canonicalize(url: str) -> str | None:
    return url if _PAGE.fullmatch(url) or is_artist_page(url) or song_id(url) else None


def is_artist_page(url: str) -> bool:
    return bool(_ARTIST.fullmatch(url))


def crawl_urls(html: str, page_url: str, known: Set[str] = frozenset()) -> list[str]:
    """Read the next list first. Ties in the song list can hide some songs of a singer."""
    if is_artist_page(page_url):
        return _artist_links(html, page_url)
    page = _PAGE.fullmatch(page_url)
    if not page:
        return []
    directory = page[1] == "artists"
    size = 48 if directory else 50
    number = int(page[2] or 1)
    main = page_tree(html).find("main")
    match = _RANGE.search(main.text()) if main else None
    if not main or not match:
        raise ValueError("Missing ChordMyanmar list")
    start, end, total = map(int, match.groups())
    cards = main.find_all("a", "group")
    links = [card.attrs.get("href", "") for card in cards]
    if (
        start != (number - 1) * size + 1
        or end != min(total, number * size)
        or len(links) != end - start + 1
        or not links
        or not all(is_artist_page(url) if directory else song_id(url) for url in links)
    ):
        raise ValueError("Unexpected ChordMyanmar list range or URL")
    following = _next(main, f"{BASE}/{page[1]}", number, end < total)
    if directory:
        held = Counter(u.rsplit("/", 1)[0] for u in known if song_id(u))
        missing = []
        for link, card in zip(links, cards, strict=True):
            count = re.search(r"(\d+) songs?$", card.text())
            if not count:
                raise ValueError("Missing ChordMyanmar singer count")
            if held[link] < int(count[1]):
                missing.append(link)
        return missing + following
    return following + list(dict.fromkeys(links))


def _artist_links(html: str, page_url: str) -> list[str]:
    main = page_tree(html).find("main")
    if main is None:
        raise ValueError("Missing ChordMyanmar singer page")
    count = next(
        (m for p in main.find_all("p") if (m := re.fullmatch(r"(\d+) songs?", p.text()))), None
    )
    if not count:
        raise ValueError("Missing song count on ChordMyanmar singer page")
    total = int(count[1])
    artist, _, number = page_url.partition("?page=")
    start = (int(number or 1) - 1) * 50 + 1
    end = min(start + 49, total)
    links = [a.attrs.get("href", "") for a in main.find_all("a", "group")]
    if (
        len(links) != end - start + 1
        or not all(song_id(link) for link in links)
        or (total == 0 and "No songs here yet." not in main.text())
    ):
        raise ValueError("Unexpected ChordMyanmar singer song list")
    if total > 50 and f"Showing {start} to {end} of {total} results" not in main.text():
        raise ValueError("Unexpected ChordMyanmar singer page range")
    return _next(main, artist, int(number or 1), end < total) + list(dict.fromkeys(links))


def _next(main, base, number, more):
    next_urls = {a.attrs.get("href") for a in main.find_all("a") if a.attrs.get("rel") == "next"}
    following = [f"{base}?page={number + 1}"] if more else []
    if next_urls != set(following):
        raise ValueError("Unexpected ChordMyanmar next page")
    return following


ARTIST_URL = DIRECTORY + "/{}"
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
_NOTE = re.compile(r"^(?:(?:original\s+)?key\b\s*[:=-]|capo\b|tempo\b|tuning\b|bpm\b)", re.I)


def _lines(sheet: Element) -> list[str]:
    """Join syllables without inserting spaces. A section separates two stanzas."""
    lines = []
    for section in sheet.find_all("section") or [sheet]:
        if lines:
            lines.append("")
        for p in section.find_all("p", "sheet-line"):
            parts = p.find_all("span", "sheet-lyric")
            line = "".join(verse_text(t) for t in parts).strip()
            if not line or _NOTE.match(line) or is_chord_line(line):
                continue
            lines.append(line)
    return lines


def is_listing(url: str) -> bool:
    page = _PAGE.fullmatch(url)
    return bool(page and page[1] == "songs")


def parser_from_listings(listings: Iterable[tuple[str, str]]) -> ParseSong:
    """Match a song in both directions. A singer can have several versions of one title."""
    by_url: dict[str, set[tuple[str, str]]] = defaultdict(set)
    by_credit: dict[tuple[str, str], set[str]] = defaultdict(set)
    for url, html in listings:
        if not is_listing(url):
            continue
        main = page_tree(html).find("main")
        if main is None:
            continue
        for card in main.find_all("a", "group"):
            link = card.attrs.get("href", "")
            fields = card.find_all("span", "truncate")
            if song_id(link) and len(fields) == 2:
                credit = (fields[0].text(), fields[1].text())
                by_url[link].add(credit)
                by_credit[credit].add(link)
    confirmed = {
        link: credit
        for credit, links in by_credit.items()
        if len(links) == 1
        for link in links
        if len(by_url[link]) == 1
    }
    return partial(parse_song, confirmed=confirmed)


def parse_song(
    html: str, url: str, *, confirmed: dict[str, tuple[str, str]] | None = None
) -> tuple[dict | None, list[tuple[str, str]], str]:
    """Use a unique list entry only when the page has no transpose links."""
    main = page_tree(html).find("main")
    if main is None or not song_id(url):
        return None, [], "no_song_page"
    versions = {
        link.split("?")[0] for a in main.find_all("a") if "?t=" in (link := a.attrs.get("href", ""))
    }
    if versions and versions != {url}:
        return None, [], "unconfirmed_version"
    header = main.find("header")
    if header is None or (heading := header.find("h1")) is None or not heading.text():
        return None, [], "no_title"
    artists = []
    for a in header.find_all("a"):
        match = _ARTIST.fullmatch(a.attrs.get("href", ""))
        if match and a.text():
            if a.text().casefold() == "unknown" or match[1] == "unknown":
                return None, [], "unknown_artist"
            artists.append((match[1], a.text()))
    if not artists:
        return None, [], "no_artist"
    if not any(url.startswith(ARTIST_URL.format(key) + "/") for key, _ in artists):
        return None, [], "artist_mismatch"
    if not versions and (
        not confirmed or len(artists) != 1 or confirmed.get(url) != (heading.text(), artists[0][1])
    ):
        return None, [], "unconfirmed_version"
    sheets = [e for e in main.find_all("div", "sheet") if e.attrs.get("id") == "sheet"]
    if len(sheets) != 1:
        return None, [], "no_lyric_block"
    if any(re.search(r"\btranslation\b", p.text(), re.I) for p in sheets[0].find_all("p", "mb-1")):
        return None, [], "translation"
    lines = _lines(sheets[0])
    if not lines:
        return None, [], "no_lyric_lines"
    return song_row(
        sys.modules[__name__],
        url,
        heading.text(),
        artists,
        lines,
        provider_song_id=hashlib.sha256(url.encode("utf-8")).hexdigest()[:20],
    )
