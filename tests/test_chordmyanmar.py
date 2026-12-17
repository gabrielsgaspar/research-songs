"""Use invented ChordMyanmar pages."""

import pytest

from songs.common import run_records
from songs.stage_00_ingest import chordmyanmar as site
from songs.stage_00_ingest import site_crawl

BASE = site.BASE
ROBOTS = BASE + "/robots.txt"
INDEX = site.INDEX
DIRECTORY = site.DIRECTORY
URL = BASE + "/artists/first/test"
OTHER = BASE + "/artists/second/test"
RULES = "User-agent: *\nDisallow: /private/\n"


def _listing(*urls, start=1, total=None, following=""):
    end = start + len(urls) - 1
    cards = "".join(f'<a class="group" href="{url}"></a>' for url in urls)
    link = f'<a rel="next" href="{following}"></a>' if following else ""
    return f"<main>{cards}Showing {start} to {end} of {total or end} results{link}</main>"


def test_only_song_links_and_the_next_page():
    second = INDEX + "?page=2"
    first = _listing(*([URL] * 50), total=51, following=second)
    assert site.crawl_urls(first, INDEX) == [second, URL]
    assert site.crawl_urls(_listing(OTHER, start=51), second) == [OTHER]
    assert not site.crawl_urls(first, URL)
    with pytest.raises(ValueError):
        site.crawl_urls(first, second)
    with pytest.raises(ValueError):
        site.crawl_urls(first.replace(second, URL), INDEX)


@pytest.mark.parametrize(
    "bad",
    [
        URL + "?x",
        URL + "#x",
        BASE + "/artists/first/",
        BASE + "/artists/../x",
        "https://other.invalid/artists/a/b",
    ],
)
def test_unexpected_url_stops_the_listing(bad):
    assert not site.canonicalize(bad)
    with pytest.raises(ValueError):
        site.crawl_urls(_listing(URL, bad), INDEX)


def test_list_only_stops_before_songs(tmp_path):
    asked = []
    second = INDEX + "?page=2"
    pages = {
        ROBOTS: RULES,
        DIRECTORY: _listing(BASE + "/artists/first").replace("</a>", "1 song</a>"),
        INDEX: _listing(*([URL] * 50), total=51, following=second),
        second: _listing(OTHER, start=51),
    }
    result = _collect(tmp_path, pages, asked, request_limit=10, song_limit=0)
    assert asked == [ROBOTS, INDEX, second, DIRECTORY]
    assert result["state"] == "partial"
    assert result["songs_written"] == 0


def _collect(tmp_path, responses, asked, *, waits=None, **options):
    def fetch(url):
        asked.append(url)
        value = responses[url]
        if isinstance(value, int):
            return value, {}, b""
        return 200, {}, value.encode("utf-8")

    return site_crawl.collect(
        tmp_path / "data",
        "chordmyanmar",
        "MMR",
        countries=tmp_path / "countries",
        fetch=fetch,
        sleep=waits.append if waits is not None else lambda seconds: None,
        **options,
    )


@pytest.mark.parametrize("limit", [None, 0, -1])
def test_the_crawl_needs_a_positive_request_limit(tmp_path, limit):
    asked = []
    with pytest.raises(site_crawl.CollectError, match="--request-limit"):
        _collect(tmp_path, {}, asked, request_limit=limit)
    assert not asked


@pytest.mark.parametrize("answer", [301, 401, 403, 429, '<form id="challenge-form">'])
def test_a_refusal_or_redirect_stops_before_the_next_song(tmp_path, answer):
    asked = []
    result = _collect(
        tmp_path,
        {ROBOTS: RULES, URL: answer},
        asked,
        request_limit=5,
        seed_urls=[URL, OTHER],
    )
    assert asked == [ROBOTS, URL]
    assert result["state"] == "partial" and result["retries"] == 0
    assert (tmp_path / "data" / result["path"] / "STOP").is_file()


def test_the_limit_counts_robots_and_retries(tmp_path):
    asked, waits = [], []
    result = _collect(
        tmp_path,
        {ROBOTS: RULES + "Crawl-delay: 15\n", INDEX: 503},
        asked,
        waits=waits,
        request_limit=3,
    )
    assert asked == [ROBOTS, INDEX, INDEX]
    assert waits == [15, 60, 15]
    assert result["requests_sent"] == 3 and result["retries"] == 1
    [record] = run_records.read_run_records("MMR", tmp_path / "countries")
    assert record.state == "partial"
    assert record.limits_hit is not None and record.limits_hit["request_limit"] == 3


def test_singers_are_requested_only_for_gaps():
    singer = BASE + "/artists/first"
    page = _listing(singer).replace("</a>", "1 song</a>")
    assert site.crawl_urls(page, DIRECTORY, {URL}) == []
    assert site.crawl_urls(page, DIRECTORY, {OTHER}) == [singer]
    with pytest.raises(ValueError):
        site.crawl_urls(_listing(singer), DIRECTORY)


def test_singer_pages_only_link_to_songs_and_the_next_page():
    singer = URL.rsplit("/", 1)[0]
    following = singer + "?page=2"
    html = _listing(*([URL] * 50), total=51, following=following).replace(
        "<main>", "<main><p>51 songs</p>"
    )
    assert site.crawl_urls(html, singer) == [following, URL]
    assert site.crawl_urls("<main><p>0 songs</p>No songs here yet.</main>", singer) == []
    with pytest.raises(ValueError):
        site.crawl_urls(html.replace(following, OTHER), singer)
    with pytest.raises(ValueError):
        site.crawl_urls(html.replace(URL, "https://other.invalid/song"), singer)
