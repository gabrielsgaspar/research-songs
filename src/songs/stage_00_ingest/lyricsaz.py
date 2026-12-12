"""Read the credited performer and marked lyric lines from saved Lyrics.az pages."""

import re
import sys

from songs.stage_00_ingest.site_pages import page_tree, site_path, song_row

SOURCE = "lyricsaz"
BASE = "https://lyrics.az"
ARTIST_URL = BASE + "/{}"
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


def song_id(url: str) -> str | None:
    path = site_path(BASE, url) or ""
    match = re.fullmatch(r"/([^/?#]+/[^/?#]+/[^/?#]+)\.html", path)
    return match[1] if match else None


def parse_song(markup: str, url: str) -> tuple[dict | None, list[tuple[str, str]], str]:
    key = song_id(url)
    if not key:
        return None, [], "not_song_page"
    tree = page_tree(markup)
    canonical = next(
        (e.attrs.get("href") for e in tree.find_all("link") if e.attrs.get("rel") == "canonical"),
        None,
    )
    if canonical != url:
        return None, [], "wrong_page"
    container = tree.find("div", "lyrics")
    if not container or tree.find(cls="empty-lyrics"):
        return None, [], "no_lyrics_on_page"
    heading = tree.find("h1")
    title = heading.text(lambda e: e.tag == "small") if heading else ""
    artist = key.split("/", 1)[0]
    page_title = tree.find("title")
    names = {e.text() for e in tree.find_all("a") if e.attrs.get("href") == "/" + artist}
    credits = [
        (artist, n)
        for n in sorted(names)
        if page_title and page_title.text() == f"{n} - {title} lyrics | AZ Lyrics.az"
    ]
    lines = []
    for paragraph in container.find_all("p"):
        verse = [span.text() for span in paragraph.find_all("span", "ln")]
        if verse:
            lines.extend([*verse, ""])
    return song_row(sys.modules[__name__], url, title, credits, lines)
