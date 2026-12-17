"""Read the public song list and chord sheets on ChordMyanmar."""

import re
from collections import Counter
from collections.abc import Set

from songs.stage_00_ingest.site_pages import page_tree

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


def parse_song(html: str, url: str) -> tuple[dict | None, list[tuple[str, str]], str]:
    """Hold the first sheets until their structure has been checked."""
    return None, [], "pending_sheet_review"
