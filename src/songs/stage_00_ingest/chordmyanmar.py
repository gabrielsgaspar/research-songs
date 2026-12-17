"""Read the public song list and chord sheets on ChordMyanmar."""

import re

from songs.stage_00_ingest.site_pages import page_tree

SOURCE = "chordmyanmar"
BASE = "https://chordmyanmar.com"
INDEX = BASE + "/songs"
DIRECTORY = BASE + "/artists"
SEEDS = (INDEX, DIRECTORY)
REQUIRE_REQUEST_LIMIT = True
LISTINGS_FIRST = True
_PAGE = re.compile(re.escape(INDEX) + r"\?page=([1-9][0-9]*)")
_SONG = re.compile(re.escape(BASE) + r"/artists/([a-zA-Z0-9_-]+/[a-zA-Z0-9_-]+)")
_RANGE = re.compile(r"Showing (\d+) to (\d+) of (\d+) results")
_PAGE_SIZE = 50


def song_id(url: str) -> str | None:
    match = _SONG.fullmatch(url)
    return match[1] if match else None


def canonicalize(url: str) -> str | None:
    return url if url in (INDEX, DIRECTORY) or _PAGE.fullmatch(url) or song_id(url) else None


def is_artist_page(url: str) -> bool:
    return False


def crawl_urls(html: str, page_url: str) -> list[str]:
    """Check the range and next link before queuing a page of songs."""
    page = _PAGE.fullmatch(page_url)
    if not page and page_url != INDEX:
        return []
    number = int(page[1]) if page else 1
    main = page_tree(html).find("main")
    match = _RANGE.search(main.text()) if main else None
    if not main or not match:
        raise ValueError("Missing ChordMyanmar song list")
    start, end, total = map(int, match.groups())
    cards = main.find_all("a", "group")
    songs = [card.attrs.get("href", "") for card in cards]
    if (
        start != (number - 1) * _PAGE_SIZE + 1
        or end != min(total, number * _PAGE_SIZE)
        or len(songs) != end - start + 1
        or not songs
        or not all(song_id(url) for url in songs)
    ):
        raise ValueError("Unexpected ChordMyanmar song range or URL")
    next_urls = {a.attrs.get("href") for a in main.find_all("a") if a.attrs.get("rel") == "next"}
    following = [f"{INDEX}?page={number + 1}"] if end < total else []
    if next_urls != set(following):
        raise ValueError("Unexpected ChordMyanmar next page")
    return following + list(dict.fromkeys(songs))
