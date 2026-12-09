"""Read selected song pages from Besedilo.si."""

import re
import sys
from urllib.parse import urlsplit

from songs.stage_00_ingest.site_pages import plain_text, site_path, song_row

SOURCE = "besedilo"
BASE = "https://besedilo.si"
ARTIST_URL = BASE + "/avtorji/{}"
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
INSTRUMENTAL = frozenset({"instrumental", "brez besedila"})
TITLE_KINDS = (("prevod", "translation"),)
SEEDS: tuple[str, ...] = ()
_SONG = re.compile(r"/((?!avtorji/|wp-)[a-z0-9-]+/[a-z0-9-]+)")
_ARTIST = re.compile(r"/avtorji/[a-z0-9-]+")
_TITLE = re.compile(r"<h1\b[^>]*>(.*?)</h1>", re.I | re.S)
_CREDIT = re.compile(r"^(Izvajalec|Izvajalci|Avtor besedila|Avtor glasbe) *: *(.*)$", re.M)
_RIGHTS = "Vse pravice pripadajo avtorju besedila."


def song_id(url: str) -> str | None:
    """Return the two path slugs of a public song page."""
    parts = urlsplit(url)
    found = _SONG.fullmatch(site_path(BASE, url) or "")
    return found[1] if found and not (parts.query or parts.fragment) else None


def is_artist_page(url: str) -> bool:
    """Return whether the URL points to an artist listing."""
    return bool(_ARTIST.fullmatch(site_path(BASE, url) or ""))


def parse_song(html: str, url: str) -> tuple[dict | None, list[tuple[str, str]], str]:
    """Read the performer credit and the lyrics before the rights notice."""
    key = song_id(url)
    if key is None:
        return None, [], "not_song_page"
    heading = _TITLE.search(html)
    if heading is None:
        return None, [], "no_title"
    body, rights, _ = plain_text(html[heading.end() :]).partition(_RIGHTS)
    credits = list(_CREDIT.finditer(body))
    if not rights or not credits:
        return None, [], "no_lyric_block"
    performer = next(
        (
            value
            for label, value in (credit.groups() for credit in credits)
            if label in ("Izvajalec", "Izvajalci") and value
        ),
        "",
    )
    artists = [(key.split("/", 1)[0], performer)] if performer else []
    return song_row(
        sys.modules[__name__],
        url,
        plain_text(heading[1]),
        artists,
        body[credits[-1].end() :].splitlines(),
    )
