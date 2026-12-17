"""Use invented Blogger posts and sitemap responses only."""

import pytest

from songs.common import run_records
from songs.stage_00_ingest import dumps, site_crawl, site_pages
from songs.stage_00_ingest import lirikindonesia as site

BASE = site.BASE
ROBOTS = BASE + "/robots.txt"
INDEX = site.INDEX
FIRST = INDEX + "?page=1"
SECOND = INDEX + "?page=2"
URL = BASE + "/2020/01/invented.html"
OTHER = BASE + "/2020/02/second.html"
RULES = "User-agent: *\nDisallow: /2020/03/\n"
PAGE = f"""<link rel="canonical" href="{URL}">
<div class="post-body" id="post-body-123">
Judul Lirik : Invented Title<br>
Penyanyi : First Singer feat. Second Singer<br>
<div class="lyrics">Invented opening<br>
Invented middle<br><br>Invented end</div>
</div>"""


def _xml(*urls, index=False):
    root, item = ("sitemapindex", "sitemap") if index else ("urlset", "url")
    entries = "".join(f"<{item}><loc>{url}</loc></{item}>" for url in urls)
    return f'<{root} xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{entries}</{root}>'


def _collect(tmp_path, responses, asked, *, waits=None, **options):
    def fetch(url):
        asked.append(url)
        value = responses[url]
        if isinstance(value, int):
            return value, {}, b""
        return 200, {}, value.encode("utf-8")

    return site_crawl.collect(
        tmp_path / "data",
        "lirikindonesia",
        "IDN",
        countries=tmp_path / "countries",
        fetch=fetch,
        sleep=waits.append if waits is not None else lambda seconds: None,
        **options,
    )


def test_only_indexed_posts_enter_the_queue():
    assert site.crawl_urls(_xml(FIRST, SECOND, index=True), INDEX) == [FIRST, SECOND]
    assert site.crawl_urls(_xml(URL, URL, OTHER), FIRST) == [URL, OTHER]
    assert site.crawl_urls(PAGE, URL) == []


@pytest.mark.parametrize(
    "bad",
    [
        BASE + "/search",
        URL + "?m=1",
        URL + "#a",
        URL.replace("www.", "other."),
        BASE + "/2020/13/x.html",
        "",
    ],
)
def test_unexpected_links_stop_the_crawl(bad):
    assert site.canonicalize(bad) is None
    with pytest.raises(ValueError):
        site.crawl_urls(_xml(URL, bad), FIRST)
    with pytest.raises(ValueError):
        site.crawl_urls(_xml(SECOND, index=True), INDEX)


def test_post_identity_and_line_breaks():
    row, artists, reason = site.parse_song(PAGE, URL)
    assert row and not reason
    assert row["provider_song_id"] == "123"
    assert row["song_name"] == "Invented Title"
    assert row["release_year_raw"] is None
    assert artists == [(None, "First Singer"), (None, "Second Singer")]
    assert row["lyrics"] == "Invented opening\nInvented middle\n\nInvented end"
    assert site.parse_song(PAGE, OTHER)[2] == "unconfirmed_version"
    assert site.parse_song(PAGE.replace("Invented opening", "Cuplikan"), URL)[2] == "excerpt"


@pytest.mark.parametrize("limit", [None, 0, -1])
def test_the_crawl_needs_a_positive_request_limit(tmp_path, limit):
    asked = []
    with pytest.raises(site_crawl.CollectError, match="--request-limit"):
        _collect(tmp_path, {}, asked, request_limit=limit)
    assert not asked


def test_a_selected_song_uses_one_request_after_robots_and_no_other_links(tmp_path):
    asked, waits = [], []
    result = _collect(
        tmp_path,
        {ROBOTS: RULES, URL: PAGE},
        asked,
        waits=waits,
        request_limit=2,
        seed_urls=[URL, URL, URL.lower()],
    )
    assert asked == [ROBOTS, URL]
    assert waits == [5]
    assert result["songs_written"] == 1
    assert result["state"] == "partial"
    assert (tmp_path / "data/staging/site_crawl/lirikindonesia/seen.txt").is_file()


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
    [record] = run_records.read_run_records("IDN", tmp_path / "countries")
    assert record.state == "partial"
    assert record.limits_hit is not None and record.limits_hit["request_limit"] == 3


def test_an_invalid_sitemap_does_not_end_as_a_complete_run(tmp_path):
    asked = []
    result = _collect(tmp_path, {ROBOTS: RULES, INDEX: "<html/>"}, asked, request_limit=4)
    assert asked == [ROBOTS, INDEX]
    assert result["state"] == "partial"
    assert "sitemap" in result["known_gaps"][0]


def test_resume_reuses_the_index_and_the_dump_counts_each_post_once(tmp_path, monkeypatch):
    ids = iter(["20261201T000001Z", "20261202T000001Z"])
    monkeypatch.setattr(run_records, "new_run_id", lambda now=None: next(ids))
    responses = {
        ROBOTS: RULES,
        INDEX: _xml(FIRST, SECOND, index=True),
        FIRST: _xml(URL, BASE + "/2020/03/blocked.html"),
        SECOND: _xml(URL, OTHER),
        URL: PAGE,
        OTHER: PAGE.replace(URL, OTHER),
    }
    asked = []
    first = _collect(tmp_path, responses, asked, request_limit=5, day="20261201")
    assert asked == [ROBOTS, INDEX, FIRST, SECOND, URL]
    assert first["state"] == "partial"
    assert first["songs_left_out"] == {"robots_disallowed": 1}
    asked.clear()
    second = _collect(tmp_path, responses, asked, request_limit=2, day="20261202")
    assert asked == [ROBOTS, OTHER]
    assert second["state"] == "complete"
    data = tmp_path / "data"
    parsed = site_pages.parse_folder(data, "lirikindonesia", second["path"], day="20261203")
    assert parsed["pages_in"] == 7
    assert parsed["left_out_not_song_page"] == 5
    assert parsed["left_out_duplicate_url"] == 1
    assert parsed["songs_out"] == 1 and parsed["credits_out"] == 2
    built = dumps.build_dump(
        "lirikindonesia", data / parsed["path"], parsed["path"], data, day="20261204"
    )
    assert built["rows_in"] == built["songs_out"] == 1
    assert built["rows_out"] == 2 and built["dropped"] == {}


def test_blogger_can_repeat_the_html_suffix():
    link = URL + ".html"
    assert site.crawl_urls(_xml(URL, link), FIRST) == [URL, link]
    assert site.song_id(link) != site.song_id(URL)
