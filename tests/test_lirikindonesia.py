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
LINES = [f"Invented line {n}" for n in range(1, 9)]
VERSE = "<br>\n".join(LINES[:4]) + "<br><br>\n" + "<br>\n".join(LINES[4:])
TITLE = "Invented Title"
ARTIST = "First Singer feat. Second Singer"
HEADER = f"""<link rel="canonical" href="{URL}">
<h1>Lirik Lagu {TITLE} - {ARTIST}</h1>
<div class="post-body entry-content" data-id="123">"""
FIELDS = f"""<table>
<tr><td>Nama Artis</td><td>{ARTIST}</td></tr>
<tr><td>Judul Lagu</td><td>{TITLE}</td></tr>
<tr><td>Pencipta Lagu</td><td>Invented Writer</td></tr></table>"""
PAGE = (
    HEADER
    + FIELDS
    + f"""<div><div>Kolom 1: Teks Lirik Asli Resmi</div>
<div>{VERSE}</div><div>Commentary</div></div>
<div>Terjemahan</div><div>Invented translation</div></div>"""
)
EXPECTED = "\n".join(LINES[:4] + [""] + LINES[4:])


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
    assert row["lyrics"] == EXPECTED
    assert site.parse_song(PAGE, OTHER)[2] == "unconfirmed_version"
    assert site.parse_song(PAGE.replace(VERSE, "Cuplikan"), URL)[2] == "excerpt"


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
        seed_urls=[URL, URL],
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


@pytest.mark.parametrize("blocked", [False, True])
def test_resume_reuses_the_index_and_the_dump_counts_each_post_once(tmp_path, monkeypatch, blocked):
    ids = iter(["20261201T000001Z", "20261202T000001Z"])
    monkeypatch.setattr(run_records, "new_run_id", lambda now=None: next(ids))
    responses = {
        ROBOTS: RULES,
        INDEX: _xml(FIRST, SECOND, index=True),
        FIRST: _xml(URL, BASE + "/2020/03/blocked.html") if blocked else _xml(URL),
        SECOND: _xml(URL, OTHER),
        URL: PAGE,
        OTHER: PAGE.replace(URL, OTHER),
    }
    asked = []
    first = _collect(tmp_path, responses, asked, request_limit=5, day="20261201")
    assert asked == [ROBOTS, INDEX, FIRST, SECOND, URL]
    assert first["state"] == "partial"
    left_out = {"robots_disallowed": 1} if blocked else {}
    assert first["songs_left_out"] == left_out
    asked.clear()
    second = _collect(tmp_path, responses, asked, request_limit=2, day="20261202")
    assert asked == [ROBOTS, OTHER]
    assert second["state"] == ("partial" if blocked else "complete")
    assert second["songs_left_out"] == left_out
    data = tmp_path / "data"
    parsed = site_pages.parse_folder(data, "lirikindonesia", second["path"], day="20261203")
    assert parsed["pages_in"] == 7
    assert parsed["left_out_not_song_page"] == 5
    assert parsed["left_out_duplicate_url"] == 1
    assert parsed["songs_out"] == 1 and parsed["credits_out"] == 2
    built = dumps.build_dump(
        "lirikindonesia",
        data / parsed["path"],
        parsed["path"],
        data,
        day="20261204",
        incomplete=blocked,
    )
    assert built["incomplete"] == blocked
    assert built["rows_in"] == built["songs_out"] == 1
    assert built["rows_out"] == 2 and built["dropped"] == {}


def test_blogger_can_repeat_the_html_suffix():
    link = URL + ".html"
    assert site.crawl_urls(_xml(URL, link), FIRST) == [URL, link]
    assert site.song_id(link) != site.song_id(URL)


@pytest.mark.parametrize(
    ("fragment", "reason"),
    [
        ("Berikut cuplikan", "excerpt"),
        ("Untuk lirik lengkapnya silakan telusuri melalui Google Search.", "referral"),
        ("Find the full lyrics by searching for the song on Google.", "referral"),
        ("Terjemahan", "translation"),
        ("G Am C D", "chords"),
        ("[G]Invented", "chords"),
        ("Baca juga", "commentary"),
        ("<a href='/search'>Invented link</a>", "commentary"),
    ],
)
def test_exclusions_even_when_the_text_is_long(fragment, reason):
    assert site.parse_song(PAGE.replace(VERSE, VERSE + "<br>" + fragment), URL) == (
        None,
        [],
        reason,
    )


@pytest.mark.parametrize(
    ("before", "after", "reason"),
    [
        ("data-id", "id", "no_post_id"),
        ("Nama Artis", "Producer", "no_artist"),
        ("Judul Lagu", "Other", "no_title"),
        ("Lirik Lagu Invented Title", "Lirik Lagu Other", "title_mismatch"),
        ("Lirik Asli", "Aransemen", "no_lyric_block"),
        (VERSE, "Just a short line", "short_text"),
    ],
)
def test_missing_metadata_does_not_use_the_writer_or_another_column(before, after, reason):
    assert site.parse_song(PAGE.replace(before, after), URL) == (None, [], reason)


def test_table_uses_only_the_original_column():
    html = (
        HEADER
        + FIELDS
        + f"""<table>
    <tr><th>Kolom 1: Lirik Asli Panggung</th><th>Kolom 2: Terjemahan</th></tr>
    <tr><td>{VERSE}</td><td>Invented translation</td></tr></table></div>"""
    )
    row, _, reason = site.parse_song(html, URL)
    assert row and not reason and row["lyrics"] == EXPECTED


def test_combined_credit_needs_the_title_in_the_heading():
    html = PAGE.replace("Judul Lagu", "Judul Lagu dan Pencipta").replace(
        f">{TITLE}</td>", f">{TITLE} (Commentary)<br>(Pencipta: Invented Writer)</td>"
    )
    row, _, reason = site.parse_song(html, URL)
    assert row and not reason and row["song_name"] == TITLE
    assert (
        site.parse_song(html.replace("Lirik Lagu Invented", "Lirik Lagu Different"), URL)[2]
        == "no_title"
    )


@pytest.mark.parametrize("use_quote", [True, False])
def test_old_posts_keep_only_the_lyrics_after_the_credits(use_quote):
    text = (
        f"<blockquote>{VERSE}</blockquote>"
        if use_quote
        else f"<b>{TITLE} | {ARTIST}</b><br>{VERSE}"
    )
    html = (
        HEADER + f"Judul lagu: {TITLE}<br>Vocal : {ARTIST}<br>Commentary<br>{text}"
        "<div class='abottom'>Advertisement</div></div>"
    )
    row, _, reason = site.parse_song(html, URL)
    assert row and not reason and row["lyrics"] == EXPECTED


def test_repeated_paragraphs_and_line_breaks():
    verse = "\n".join(LINES)
    html = PAGE.replace(VERSE, f"<p>{verse}</p><p>Reff:</p><p>{verse}</p>")
    row, _, reason = site.parse_song(html, URL)
    assert row and not reason and row["lyrics"] == verse + "\n\n" + verse


def test_a_missing_post_keeps_the_run_partial(tmp_path):
    asked = []
    result = _collect(tmp_path, {ROBOTS: RULES, INDEX: _xml(URL), URL: 404}, asked, request_limit=3)
    assert result["state"] == "partial"
    assert result["songs_left_out"] == {"http_error": 1}


def test_exhausted_retries_stop_before_the_next_post(tmp_path):
    asked = []
    result = _collect(
        tmp_path, {ROBOTS: RULES, INDEX: _xml(URL, OTHER), URL: 503}, asked, request_limit=10
    )
    assert asked == [ROBOTS, INDEX] + [URL] * 4
    assert result["state"] == "partial"
    assert "503" in result["known_gaps"][0]
