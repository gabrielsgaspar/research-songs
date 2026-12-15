"""The page reader of the Ukrainian lyric site `pisniua` (pisni.ua), for `site_pages.parse_folder`.

Artists and songs are both one slug under the root, `/<slug>`. An artist page lists its songs
in `a.article-title` links. A song page has a performer list (`ul.article-authors`), the title
in `div.title` ("<artist> - <song> (слова, текст пісні)") and the text in `div.desc-full`,
with `<br>` between lines and section marks such as "[Куплет 1]". The page prints no album and
no release year. The artists are listed by first letter under `/authors/<letter>`.
"""

import re
import sys
from urllib.parse import urlsplit

from songs.stage_00_ingest.seed_file import read_seeds
from songs.stage_00_ingest.site_pages import Element, page_tree, song_row, verse_text

SOURCE = "pisniua"
BASE = "https://pisni.ua"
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
INSTRUMENTAL = frozenset({"instrumental", "інструментал"})
TITLE_KINDS = ()
LETTERS = "0-9 a b c d e f g h i j k l m n o p q r s t u v w x y z".split() + list(
    "абвгдеєжзйіклмнопрстуфхцчшюя"
)
SEEDS = read_seeds(SOURCE) or tuple(f"{BASE}/authors/{letter}" for letter in LETTERS)
_SLUG = re.compile(r"/([A-Za-z0-9][A-Za-z0-9_-]*)")
_RESERVED = frozenset(
    {"authors", "by-author", "cookie-policy", "privacy-policy", "muzychni-novyny"}
)
_SUFFIX = re.compile(r"\s*\(слова,? текст пісні\)\s*$")
_MARK = re.compile(r"\[[^\]]*\]")


def _slug(url: str) -> str | None:
    found = _SLUG.fullmatch(urlsplit(url).path.rstrip("/") or "/")
    return found[1] if found and found[1] not in _RESERVED else None


def song_id(url: str) -> str | None:
    """Return the slug of a page that may be a song page. Artist pages have the same shape."""
    return _slug(url)


def is_artist_page(url: str) -> bool:
    """The URL does not tell an artist page from a song page."""
    return False


def is_listing(url: str) -> bool:
    """Return True for the index of the artists of one letter."""
    return urlsplit(url).path.startswith("/authors/")


def _hrefs(html: str, cls: str) -> list[str]:
    root = page_tree(html)
    links = [a for a in root.find_all("a", cls) if a.attrs.get("href")]
    return [f"{BASE}/{a.attrs['href'].lstrip('/')}" for a in links]


def crawl_urls(html: str, page_url: str) -> list[str]:
    """Return the artist links of a letter page, or the song links of an artist page."""
    if is_listing(page_url):
        return _hrefs(html, "author-name")
    return _hrefs(html, "article-title")


def _performers(root: Element) -> list[tuple[str, str]]:
    block = root.find("ul", "article-authors")
    return [
        (a.attrs["href"].strip("/"), a.text())
        for a in (block.find_all("a") if block else [])
        if a.attrs.get("href")
    ]


def parse_song(html: str, url: str) -> tuple[dict | None, list[tuple[str, str]], str]:
    """Return the row and the performers of a song page and '', or None, [] and why."""
    root = page_tree(re.sub(r"\s*\n\s*", " ", html))  # only <br> breaks a line
    body = root.find("div", "desc-full")
    performers = _performers(root)
    if not performers:
        return None, [], "not_song_page"
    if body is None:
        return None, [], "no_lyric_block"
    box = root.find("div", "title")
    link = box.find("a") if box else None
    title = _SUFFIX.sub("", link.text() if link else "")
    prefix = performers[0][1] + " - "
    title = title.removeprefix(prefix)
    lines = [line for line in verse_text(body).splitlines() if not _MARK.fullmatch(line.strip())]
    return song_row(sys.modules[__name__], url, title, performers, lines, language_label="uk")
