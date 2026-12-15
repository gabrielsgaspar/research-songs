"""The page reader of the Persian lyric blog `satext`, for `site_pages.parse_folder`.

A song page is a blog post `/post/<id>/<slug>`. The post body is `div.post_content`. It
starts with heading lines that hold the words "متن آهنگ" (lyric of the song) and ends with
an advert line for the blog. The page has no field for the performer. Most posts carry a tag
`متن آهنگ <performer> به نام <title>` (or `تکست ...`), which splits the performer from the
title. A post with no such tag gives no row, because the post title has no separator. The
page prints no year and no album. A section label in braces (`{کورس}`) is not a lyric line.
"""

import re
import sys

from songs.stage_00_ingest.site_pages import page_tree, song_row, verse_text

SOURCE = "satext"
BASE = "https://satext.rozblog.com"
ARTIST_URL = BASE + "/tag/{}"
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
_POST = re.compile(r"https?://satext\.rozblog\.com/post/(\d+)(?:/[^?#]*)?")
_TAG = re.compile(r"^(?:متن|تکست)(?: آهنگ)? (.+?) به نام (.+)$")
_HEADING = ("متن آهنگ", "ساتکست", "تکست جدیدترین")
_SECTION = re.compile(r"\s*[{\[(].{0,20}[})\]]\s*")
INSTRUMENTAL: frozenset[str] = frozenset()
TITLE_KINDS: tuple[tuple[str, str], ...] = ()


def song_id(url: str) -> str | None:
    """Return the post id of a post URL, or None."""
    found = _POST.fullmatch(url)
    return found[1] if found else None


def parse_song(html: str, url: str) -> tuple[dict | None, list[tuple[None, str]], str]:
    """Return the row and the performers (no id, name) of a post and '', or None, [] and why."""
    root = page_tree(html)
    body = root.find("div", "post_content")
    if body is None:
        return None, [], "no_lyric_block"
    split = next(
        (found for tag in root.find_all("a", "cat_post") if (found := _TAG.match(tag.text()))),
        None,
    )
    if split is None:
        return None, [], "no_performer_tag"
    lines = [
        line
        for line in verse_text(body).replace("\xa0", " ").split("\n")
        if not any(word in line for word in _HEADING) and not _SECTION.fullmatch(line)
    ]
    return song_row(sys.modules[__name__], url, split[2], [(None, split[1])], lines)
