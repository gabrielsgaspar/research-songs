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
_ARTIST = re.compile(re.escape(DIRECTORY) + rf"/({_SLUG})")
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
    next_urls = {a.attrs.get("href") for a in main.find_all("a") if a.attrs.get("rel") == "next"}
    following = [f"{BASE}/{page[1]}?page={number + 1}"] if end < total else []
    if next_urls != set(following):
        raise ValueError("Unexpected ChordMyanmar next page")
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
