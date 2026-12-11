"""Read original song pages in the saved Letras response archives."""

import hashlib
import json
import re
import sys

from songs.stage_00_ingest.dump_match import name_key
from songs.stage_00_ingest.site_pages import Element, page_tree, site_path, song_row, verse_text

SOURCE = "letras"
BASE = "https://www.letras.com"
ARTIST_URL = BASE
SEEDS = ()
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
_UNAVAILABLE = {
    "no lyrics",
    "no lyrics available",
    "lyrics not available",
    "not available",
    "letra indisponivel",
    "letra nao disponivel",
    "letra no disponible",
}


def song_id(url: str) -> str | None:
    path = site_path(BASE, url) or ""
    if not re.fullmatch(r"/[\w%-]+/[\w%-]+", path):
        return None
    return hashlib.sha256(f"{BASE}{path}/".encode()).hexdigest()


def is_artist_page(url: str) -> bool:
    return bool(re.fullmatch(r"/[\w%-]+", site_path(BASE, url) or ""))


def parse_song(html: str, url: str) -> tuple[dict | None, list[tuple[str, str]], str]:
    tree = page_tree(html)
    canonical = next(
        (
            e.attrs.get("href", "")
            for e in tree.find_all("link")
            if e.attrs.get("rel") == "canonical"
        ),
        "",
    )
    key = song_id(url)
    if key is None or not canonical or song_id(canonical) != key:
        return None, [], "wrong_canonical_url"
    artist_path = (site_path(BASE, canonical) or "").rsplit("/", 1)[0]
    title, artist = "", ""
    for element in tree.find_all("script"):
        if element.attrs.get("type") != "application/ld+json":
            continue
        try:
            record = json.loads("".join(s for s in element.children if isinstance(s, str)))
        except ValueError:
            continue
        if not isinstance(record, dict) or record.get("@type") not in (
            "MusicRecording",
            "MusicComposition",
        ):
            continue
        if song_id(str(record.get("url") or record.get("@id") or "")) != key:
            continue
        credits = record.get("byArtist", [])
        for credit in credits if isinstance(credits, list) else [credits]:
            if (
                isinstance(credit, dict)
                and site_path(BASE, str(credit.get("url") or credit.get("@id") or ""))
                == artist_path
            ):
                artist = str(credit.get("name") or "")
                title = str(record.get("name") or "")
                if artist and title:
                    break
        if artist and title:
            break
    if not artist or not title:
        heading = tree.find("h1")
        names = {
            h.text()
            for h in tree.find_all("h2")
            if h.parent is not None
            and h.parent.tag == "a"
            and site_path(BASE, h.parent.attrs.get("href", "")) == artist_path
            and h.text()
        }
        if heading is None or len(names) != 1:
            return None, [], "no_recording_credit"
        title, artist = heading.text(), names.pop()
    block = tree.find(cls="lyric-original") or tree.find(cls="cnt-letra")
    if block is None:
        return None, [], "no_lyric_block"
    paragraphs = [e for e in block.children if isinstance(e, Element) and e.tag == "p"]
    lines = "\n\n".join(verse_text(e) for e in paragraphs).splitlines()
    if name_key(" ".join(lines)) in _UNAVAILABLE:
        return None, [], "unavailable"
    return song_row(
        sys.modules[__name__],
        url,
        title,
        [(artist, artist)],
        lines,
        artist_url=f"{BASE}{artist_path}/",
    )
