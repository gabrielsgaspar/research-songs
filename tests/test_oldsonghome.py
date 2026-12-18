"""Old Song Home collection and dump tests use invented pages only."""

from urllib.parse import quote, unquote_to_bytes, urlsplit

import pytest

from songs.common import run_records
from songs.stage_00_ingest import dumps, oldsonghome, site_crawl, site_pages

BASE = oldsonghome.BASE
ROBOTS = BASE + "/robots.txt"
INDEX = oldsonghome.INDEX
FIRST = BASE + "/crd_sheet_music-sitemap.xml"
SECOND = BASE + "/crd_sheet_music-sitemap2.xml"
THAI = BASE + "/lyrics/ชื่อสมมุติ/"
URL = quote(THAI, safe=":/")
OTHER = BASE + "/lyrics/second/"
RULES = "User-agent: *\nDisallow: /lyrics/blocked/\n"
PAGE = f"""<link rel="canonical" href="{THAI}">
<body class="single postid-123">
<article id="post-123" class="oso-single type-crd_sheet_music">
<h1 class="oso-title">Invented Title</h1>
<p class="oso-meta">December 17, 2026</p>
<div class="oso-entry">
<p><strong>Invented Title</strong><br>
คำร้อง: Example Writer<br>
First Singer และ Second Singer-ขับร้อง</p>
<p><span>Invented line one</span><br>
Invented line two<br><br>Invented line three</p>
<p>Invented final line</p>
</div>
<p class="oso-meta"><a href="{OTHER}">Unrelated tag</a></p>
</article></body>"""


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
        "oldsonghome",
        "THA",
        countries=tmp_path / "countries",
        fetch=fetch,
        sleep=waits.append if waits is not None else lambda seconds: None,
        **options,
    )


def test_only_the_sheet_music_sitemaps_and_distinct_song_urls_enter_the_queue():
    index = _xml(BASE + "/post-sitemap.xml", FIRST, SECOND, FIRST, index=True)
    assert oldsonghome.crawl_urls(index, INDEX) == [FIRST, SECOND]
    entries = _xml(THAI, URL.lower(), URL.rstrip("/"), URL + "#share", OTHER)
    assert oldsonghome.crawl_urls(entries, FIRST) == [URL, OTHER]
    assert oldsonghome.crawl_urls(PAGE, URL) == []
    legacy = BASE + "/เนื้อเพลง/ชื่อสมมุติ/"
    assert oldsonghome.canonicalize(legacy) == quote(legacy, safe=":/")


@pytest.mark.parametrize("tail", ["%", "%e", "%e0", "%e0%b8", "%e0%b8%", "%e0%b8%b"])
def test_a_truncated_slug_keeps_its_bytes_in_the_queue_and_the_request(tail):
    slug = quote("ก" * 21).ljust(200 - len(tail), "x") + tail
    link = BASE + "/lyrics/" + slug + "/"
    [url] = oldsonghome.crawl_urls(_xml(link), FIRST)
    assert oldsonghome.canonicalize(url) == url
    assert site_crawl.request_url(url) == url
    assert unquote_to_bytes(urlsplit(url).path) == unquote_to_bytes(urlsplit(link).path)
    assert "%EF%BF%BD" not in url


def test_a_trailing_nonbreaking_space_is_part_of_the_url():
    other = URL.rstrip("/") + "%C2%A0/"
    assert oldsonghome.crawl_urls(_xml(URL, other), FIRST) == [URL, other]


@pytest.mark.parametrize(
    "link",
    [
        "https://other.example/lyrics/example/",
        "http://oldsonghome.com/lyrics/example/",
        BASE + "/tag/singer/",
        BASE + "/lyrics/a%2Fb/",
        BASE + "/lyrics/%FF/",
        BASE + "/lyrics/short%e0%b8/",
        BASE + "/lyrics/short%/",
        BASE + "/lyrics/unsafe%252fpath/",
        URL + "?page=2",
        FIRST,
    ],
)
def test_an_unexpected_song_link_stops_the_index_and_cannot_be_a_seed(tmp_path, link):
    with pytest.raises(ValueError, match="Unexpected song URL"):
        oldsonghome.crawl_urls(_xml(link), FIRST)
    asked = []
    with pytest.raises(site_crawl.CollectError, match="song page"):
        _collect(tmp_path, {}, asked, request_limit=2, seed_urls=[link])
    assert not asked


@pytest.mark.parametrize("br", ["<br>\n", "<br />\r\n", "<BR/> \n"])
def test_the_post_keeps_the_singers_and_verse_breaks(br):
    row, artists, reason = oldsonghome.parse_song(PAGE.replace("<br>\n", br), URL)
    assert row is not None and not reason
    assert row["provider_song_id"] == "123"
    assert row["song_name"] == "Invented Title"
    assert artists == [(None, "First Singer"), (None, "Second Singer")]
    assert row["lyrics"] == (
        "Invented line one\nInvented line two\n\nInvented line three\n\nInvented final line"
    )
    assert row["release_year_raw"] is None and row["language_label"] is None


def test_a_singer_credit_can_confirm_the_title_without_the_artist_suffix():
    page = PAGE.replace("Invented Title</h1>", "Invented Title First Singer</h1>")
    page = page.replace("First Singer และ Second Singer-ขับร้อง", "ศิลปิน: First Singer")
    row, artists, reason = oldsonghome.parse_song(page, URL)
    assert row is not None and not reason
    assert artists == [(None, "First Singer")]
    assert row["song_name"] == "Invented Title"


@pytest.mark.parametrize(
    ("original", "replacement", "reason"),
    [
        (THAI, OTHER, "unconfirmed_version"),
        ("canonical", "alternate", "unconfirmed_version"),
        ("postid-123", "postid-456", "unconfirmed_version"),
        ("post-123", "missing", "no_post_id"),
        ("oso-title", "other", "no_title"),
        ("oso-entry", "other", "no_lyric_block"),
        ("First Singer และ Second Singer-ขับร้อง", "", "no_artist"),
        ("Invented Title", "แปลเพลง Invented Title", "translation_label"),
    ],
)
def test_missing_fields_and_other_versions_have_reasons(original, replacement, reason):
    page = PAGE.replace(original, replacement)
    assert oldsonghome.parse_song(page, URL) == (None, [], reason)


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
        seed_urls=[THAI, URL, URL.lower()],
    )
    assert asked == [ROBOTS, URL]
    assert waits == [2]
    assert result["songs_written"] == 1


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
    [record] = run_records.read_run_records("THA", tmp_path / "countries")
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
        FIRST: _xml(THAI, BASE + "/lyrics/blocked/"),
        SECOND: _xml(URL, OTHER),
        URL: PAGE,
        OTHER: PAGE.replace(THAI, OTHER),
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
    parsed = site_pages.parse_folder(data, "oldsonghome", second["path"], day="20261203")
    assert parsed["pages_in"] == 7
    assert parsed["left_out_not_song_page"] == 5
    assert parsed["left_out_duplicate_url"] == 1
    assert parsed["songs_out"] == 1 and parsed["credits_out"] == 2
    built = dumps.build_dump(
        "oldsonghome", data / parsed["path"], parsed["path"], data, day="20261204"
    )
    assert built["rows_in"] == built["songs_out"] == 1
    assert built["rows_out"] == 2 and built["dropped"] == {}


def _article(content: str) -> str:
    start = PAGE.split('<div class="oso-entry">')[0]
    return start + '<div class="oso-entry">' + content + "</div></article></body>"


@pytest.mark.parametrize("in_table", [True, False])
def test_soundtrack_fields_supply_the_title_and_singers(in_table):
    fields = ["Artist : Singer A กับ Singer B", "Album : Example Series", "Title : Invented Title"]
    text = "<p>Invented opening<br>Invented ending</p>"
    if in_table:
        body = "<table><tr><td>" + "<br>".join(fields) + text + "</td></tr></table>"
    else:
        body = "".join(f"<p>{field}</p>" for field in fields) + text
    page = _article(body).replace("Title</h1>", "Title เพลงประกอบละคร Example Series</h1>")
    row, artists, reason = oldsonghome.parse_song(page, URL)
    assert row is not None and not reason
    assert artists == [(None, "Singer A"), (None, "Singer B")]
    assert row["song_name"] == "Invented Title"
    assert row["lyrics"] == "Invented opening\nInvented ending"


def test_a_soundtrack_label_is_not_a_singer():
    page = _article("<p>Artist: เพลงประกอบ Example Series</p><p>Invented line</p>")
    assert oldsonghome.parse_song(page, URL) == (None, [], "no_artist")


def test_a_conflicting_title_field_holds_the_song():
    page = _article("<p>Artist: Invented Singer<br>Title: Other Song</p><p>Invented line</p>")
    assert oldsonghome.parse_song(page, URL) == (None, [], "title_mismatch")


def test_writer_and_rhythm_fields_do_not_hide_the_performer_or_enter_the_text():
    page = _article(
        "<p>“Invented Title”<br>ผลงาน : Example<br>จังหวะ Example<br>"
        "Example Singer ขับร้อง<br>คําร้อง..Example Writer<br>ทำนอง-Example Composer</p>"
        "<p>Invented line</p>"
    )
    row, artists, reason = oldsonghome.parse_song(page, URL)
    assert row is not None and not reason
    assert artists == [(None, "Example Singer")]
    assert row["lyrics"] == "Invented line"


def test_nested_paragraphs_keep_each_line_once_in_order_and_preserve_repeated_verses():
    page = _article("<p>ขับร้อง Example Singer</p><p>First<p>Repeat</p><p>Repeat</p>Last</p>")
    row, _, reason = oldsonghome.parse_song(page, URL)
    assert row is not None and not reason
    assert row["lyrics"] == "First\n\nRepeat\n\nRepeat\n\nLast"


def _legacy_page():
    canonical = THAI.replace("/lyrics/", "/เนื้อเพลง/")
    return (
        f'<link rel="shortlink" href="{BASE}/?p=123">'
        f'<meta property="og:url" content="{canonical}">' + PAGE.replace(THAI, canonical)
    )


def test_the_thai_section_alias_keeps_the_request_url_and_post_id():
    row, _, reason = oldsonghome.parse_song(_legacy_page(), URL)
    assert row and not reason
    assert row["song_url"] == URL and row["provider_song_id"] == "123"


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("?p=123", "?p=124"),
        ("og:url", "other"),
        ("ชื่อสมมุติ", "ชื่ออื่น"),
        ("postid-123", "postid-124"),
        ("<body", "<section"),
        ("shortlink", "canonical"),
    ],
)
def test_only_the_section_can_change_and_all_links_must_confirm_it(before, after):
    page = _legacy_page().replace(before, after)
    assert oldsonghome.parse_song(page, URL) == (None, [], "unconfirmed_version")


@pytest.mark.parametrize("evidence", ["heading", "tag", "directive"])
def test_a_separate_name_needs_confirmation_and_stays_out_of_the_text(evidence):
    page = _article(
        "<h1>เนื้อเพลง Invented Title</h1>"
        "<p><strong>อัลบั้ม Example Album<br>Example Singer</strong></p>"
        "<p>Invented verse</p>"
    )
    if evidence == "heading":
        page = page.replace("Title</h1>", "Title Example Singer</h1>", 1)
    elif evidence == "tag":
        page = page.replace("</article>", '<a rel="tag">Example Singer</a></article>')
    else:
        page = page.replace("</div>", '<p class="directive">Artist: Example Singer</p></div>')
    row, artists, reason = oldsonghome.parse_song(page, URL)
    assert row and not reason and artists == [(None, "Example Singer")]
    assert row["song_name"] == "Invented Title" and row["lyrics"] == "Invented verse"


@pytest.mark.parametrize(
    "credit",
    [
        "Example Singer",
        "<strong>Different Name</strong>",
        "<strong>เนื้อร้อง Example Singer</strong>",
        "<strong>Example Singer</strong><br>Unverified",
        "Artist : -.",
        "ขับร้องโดย :<br>Unmarked line",
    ],
)
def test_a_tag_or_an_incomplete_field_alone_cannot_identify_the_singer(credit):
    page = _article(f"<h1>Invented Title</h1><p>{credit}</p><p>Invented verse</p>")
    page = page.replace("</article>", '<a rel="tag">Example Singer</a></article>')
    assert oldsonghome.parse_song(page, URL) == (None, [], "no_artist")


@pytest.mark.parametrize("label", ["ขับร้องโดย :<br>", "ขับร้องโดย : "])
def test_each_bold_singer_after_the_label_gets_one_credit(label):
    page = _article(
        f"<p><strong>อัลบั้ม Example<br>{label}Singer One<br>Singer Two</strong></p>"
        "<p>Invented verse</p>"
    )
    row, artists, reason = oldsonghome.parse_song(page, URL)
    assert row and not reason and artists == [(None, "Singer One"), (None, "Singer Two")]
    assert row["lyrics"] == "Invented verse"


def test_only_the_credit_header_and_footer_lose_their_metadata():
    page = _article(
        "<p>เพลงประกอบละคร Example Series<br>ศิลปิน: Example Singer<br>"
        "ประเภท : Example<br>เนื้อร้อง/ทำนอง Example Writer</p>"
        "<p>Invented verse<br>ขอบคุณ Example<br>(ขอบคุณ .. Example)</p>"
        '<p class="comment">Example Album</p><p class="directive">Artist: Example Singer</p>'
        "<p>คอร์ดเพลง Invented Title</p>"
    )
    row, artists, reason = oldsonghome.parse_song(page, URL)
    assert row and not reason and artists == [(None, "Example Singer")]
    assert row["lyrics"] == "Invented verse\nขอบคุณ Example"


def test_the_directive_can_follow_an_album_comment():
    page = _article(
        '<h1 class="song-title">Invented Title</h1><p class="comment">Example Album</p>'
        '<p class="directive">Artist: Example Singer</p><p>Invented verse</p>'
    )
    row, artists, reason = oldsonghome.parse_song(page, URL)
    assert row and not reason and artists == [(None, "Example Singer")]
    assert row["lyrics"] == "Invented verse"


@pytest.mark.parametrize(
    ("extra", "reason"),
    [
        ("<h1>Invented Title แปลไทย</h1>", "translation_label"),
        ("<h1>คอร์ดเพลง Invented Title</h1>", "chord_sheet"),
        ('<table class="verse-line"><tr><td>Example</td></tr></table>', "chord_sheet"),
        ("<pre>Example</pre>", "unsupported_layout"),
        ("<div>Example<p>Invented verse</p></div>", "unsupported_layout"),
        ("<p><strong>Unknown Name</strong></p>", "unconfirmed_artist"),
    ],
)
def test_partial_or_ambiguous_pages_do_not_enter_the_dump(extra, reason):
    page = _article(f'<p class="directive">Artist: Example Singer</p>{extra}<p>Invented verse</p>')
    assert oldsonghome.parse_song(page, URL) == (None, [], reason)


@pytest.mark.parametrize(
    "header",
    [
        "<p>เพลง : Invented Title</p><p>ดนตรี: Example Player<br>ขับร้อง โดย Example Singer</p>",
        "<h1>เนื้อเพลง Invented Title</h1><h3>ศิลปิน Example Singer</h3>",
        "<h1>เนื้อเพลง Invented Title<br>ผลงาน – Example Writer<br>Example Singer – ร้อง</h1>",
        '<h1>Invented Title</h1><p><a href="/artist/example/">Example Singer</a></p>',
        "<h1>Invented Title</h1>"
        '<p><strong><a href="/Example-Singer/">Example Singer</a></strong></p>',
        "<p>เพลง .. “Invented Title”<br>ศิลปิน.. Example Singer</p>",
        "<h1>Invented Title</h1><p>อัลบั้ม Example Album</p>"
        '<p class="directive">Artist: Example Singer</p>',
    ],
)
def test_the_credit_can_be_outside_the_first_paragraph(header):
    row, credits, reason = oldsonghome.parse_song(_article(header + "<p>Invented verse</p>"), URL)
    assert row and not reason and credits == [(None, "Example Singer")]
    assert row["song_name"] == "Invented Title" and row["lyrics"] == "Invented verse"


def test_two_named_tags_confirm_separate_performer_lines():
    page = _article(
        "<h1>Invented Title</h1><p><strong>First Singer<br>Second Singer</strong></p>"
        "<p>Invented verse</p>"
    ).replace("Title</h1>", "Title First Second</h1>", 1)
    tags = '<a rel="tag">First Singer</a><a rel="tag">Second Singer</a>'
    assert oldsonghome.parse_song(page, URL)[2] == "no_artist"
    row, credits, reason = oldsonghome.parse_song(
        page.replace("</article>", tags + "</article>"), URL
    )
    assert row and not reason and credits == [(None, "First Singer"), (None, "Second Singer")]
    assert row["song_name"] == "Invented Title" and row["lyrics"] == "Invented verse"


def test_an_artist_tag_must_confirm_the_comment_below_the_song_title():
    page = _article(
        '<h1 class="song-title">Invented Title</h1><p class="comment">Example Band</p>'
        "<p>Invented verse</p>"
    )
    assert oldsonghome.parse_song(page, URL)[2] == "no_artist"
    tagged = page.replace("</article>", '<a rel="tag">Example Band</a></article>')
    row, credits, reason = oldsonghome.parse_song(tagged, URL)
    assert row and not reason and credits == [(None, "Example Band")]
    assert row["lyrics"] == "Invented verse"


@pytest.mark.parametrize(
    "link", ["https://other.example/artist/x/", "/lyrics/x/", "/album/x/", "/artist/"]
)
def test_links_outside_the_artist_section_cannot_supply_a_credit(link):
    page = _article(
        f'<h1>Invented Title</h1><p><a href="{link}">Example Singer</a></p><p>Verse</p>'
    )
    assert oldsonghome.parse_song(page, URL) == (None, [], "no_artist")


def test_a_repeated_band_and_the_guest_singer_get_one_credit_each():
    page = _article(
        "<p>Invented Title</p><p>Example - Band</p><p>อัลบั้ม Example Album</p>"
        "<p>Invented Title<br>อัลบั้ม Example Album</p>"
        "<p>ศิลปิน Example Band<br>นักร้องรับเชิญ Example Guest</p><p>Invented verse</p>"
    ).replace("Title</h1>", "Title Example Band</h1>")
    row, credits, reason = oldsonghome.parse_song(page, URL)
    assert row and not reason
    assert credits == [(None, "Example Band"), (None, "Example Guest")]
    assert row["lyrics"] == "Invented verse"


@pytest.mark.parametrize(
    ("markup", "expected"),
    [
        ("<div>First<br>Second</div><div>Third<br>Last</div>", "First\nSecond\n\nThird\nLast"),
        ("<div>First<br>Second<p>Third</p>Last</div>", "First\nSecond\n\nThird\n\nLast"),
        ("<div>First</div><div>Second</div><div>Last</div>", "First\nSecond\nLast"),
        (
            "<div><div>First<br>Repeat</div><div>Repeat<br>Last</div></div>",
            "First\nRepeat\n\nRepeat\nLast",
        ),
        (
            '<pre>กขค\nงจฉ</pre><p class="lyrics">เพลง Invented Title</p>'
            '<p class="lyrics">Example Singer</p>',
            "กขค\nงจฉ",
        ),
    ],
)
def test_divisions_and_preformatted_lines_preserve_the_whole_song(markup, expected):
    page = _article("<p>ศิลปิน Example Singer</p>" + markup)
    row, _, reason = oldsonghome.parse_song(page, URL)
    assert row and not reason and row["lyrics"] == expected


@pytest.mark.parametrize(
    ("markup", "reason"),
    [
        ("<p>Am7<br>Example<br>C G D<br>Verse</p>", "chord_sheet"),
        ("<pre>กขค\nAm7/E\nงจฉ\nCadd9 G</pre>", "chord_sheet"),
        ("<h1>เนื้อเพลง / คอร์ดเพลง Invented Title</h1>", "chord_sheet"),
        ("<h1>เนื้อเพลง-คอร์ดเพลง Invented Title</h1>", "chord_sheet"),
        ("<h1>Invented Title เนื้อเพลงแปล</h1>", "translation_label"),
        ("<div>First<br>Second<hr>Another version</div>", "unsupported_layout"),
        ('<div class="cols">First<br>Second</div>', "unsupported_layout"),
    ],
)
def test_chords_or_a_second_version_hold_the_entire_page(markup, reason):
    page = _article("<p>ศิลปิน Example Singer</p><p>Invented verse</p>" + markup)
    assert oldsonghome.parse_song(page, URL) == (None, [], reason)


@pytest.mark.parametrize(
    ("suffix", "artist", "album"),
    [
        (" – Example Band", "Example Band", "Example Album"),
        (" Example Band", "วง Example Band", "Example Album"),
        (" Stage Name", "Example Singer (Stage Name)", "Example Album"),
        (" Example Album", "Example Singer", "“Example Album”"),
    ],
)
def test_title_suffix_needs_a_matching_field_in_the_header(suffix, artist, album):
    page = _article(
        f"<p>Title: Invented Title<br>Artist: {artist}<br>Album: {album}</p><p>First verse</p>"
    ).replace("Title</h1>", f"Title{suffix}</h1>")
    row, credits, reason = oldsonghome.parse_song(page, URL)
    assert row and not reason and credits == [(None, artist)]
    assert row["song_name"] == "Invented Title" and row["lyrics"] == "First verse"
    wrong = page.replace(suffix + "</h1>", " Unknown</h1>") + "<p>Album: Unknown</p>"
    assert oldsonghome.parse_song(wrong, URL)[2] == "title_mismatch"


def test_adjacent_title_and_verse_spans_keep_the_whole_first_line():
    page = _article(
        "<table><tr><td>Artist: Example Singer<br>Album: Example Album<br>"
        "<span>Title: Invented Title</span><span>First </span><span>line</span>"
        "<br>Next line</td></tr></table>"
    )
    row, _, reason = oldsonghome.parse_song(page, URL)
    assert row and not reason and row["lyrics"] == "First line\nNext line"
    merged = page.replace("Title</span><span>First", "TitleFirst")
    assert oldsonghome.parse_song(merged, URL)[2] == "title_mismatch"


@pytest.mark.parametrize(
    ("heading", "field", "album"),
    [
        ("เพลง Example เพลงประกอบละคร Series", "Example", "Series"),
        ("Example ประกอบภาพยนตร์ Series", "Example (ประกอบภาพยนตร์ Series)", "Series"),
        ("Example", "Example (เพลงโฆษณา)", "เพลงโฆษณา Series"),
    ],
)
def test_work_labels_allow_only_the_documented_title_variants(heading, field, album):
    page = _article(
        f"<p>Artist: Example Singer<br>Album: {album}<br>Title: {field}</p><p>First</p>"
    ).replace("Invented Title", heading)
    row, _, reason = oldsonghome.parse_song(page, URL)
    assert row and not reason and row["song_name"] == field and row["lyrics"] == "First"
    assert (
        oldsonghome.parse_song(page.replace("Title: Example", "Title: Other"), URL)[2]
        == "title_mismatch"
    )


def test_sheet_image_can_follow_separate_text_with_a_matching_heading():
    page = _article(
        "<p>Artist: Example Singer</p><p>First<br>Second</p>"
        "<h2>คอร์ดเพลง Invented Title</h2><img src='sheet.png'>"
    )
    row, _, reason = oldsonghome.parse_song(page, URL)
    assert row and not reason and row["lyrics"] == "First\nSecond"
    for bad in ("Other", "Invented Title Extra"):
        assert (
            oldsonghome.parse_song(page.replace("Invented Title</h2>", bad + "</h2>"), URL)[2]
            == "chord_sheet"
        )
    for bad in ("Am7", "G7 First", "Album: Example", "ศิลปิน Example"):
        assert oldsonghome.parse_song(page.replace("Second", bad), URL)[2] == "chord_sheet"


def test_image_label_in_the_outer_title_and_first_paragraph_is_not_a_verse():
    page = _article(
        "<p>คอร์ดเพลง Invented Title<br>Artist: Example Singer</p>"
        "<pre>กขค\nงจฉ</pre><p>คอร์ดเพลง Invented Title</p><img src='sheet.png'>"
    ).replace("Invented Title</h1>", "คอร์ดเพลง Invented Title</h1>")
    row, _, reason = oldsonghome.parse_song(page, URL)
    assert row and not reason and row["song_name"] == "Invented Title"
    assert row["lyrics"] == "กขค\nงจฉ"


@pytest.mark.parametrize(
    "header", ["Invented Title: Example Singer", "Invented Title<br>Example Singer"]
)
def test_only_a_matching_tag_confirms_the_singer_above_chord_lines(header):
    page = _article(
        f"<p>{header}</p><pre>Intro: C / D\nAm G\nกขค\nดนตรี: G / D\nDm7\nงจฉ\n(ซ้ำ *)\nกขค</pre>"
    )
    assert oldsonghome.parse_song(page, URL)[2] == "chord_sheet"
    page = page.replace("</article>", '<a rel="tag">Example Singer</a></article>')
    row, credits, reason = oldsonghome.parse_song(page, URL)
    assert row and not reason and credits == [(None, "Example Singer")]
    assert row["lyrics"] == "กขค\nงจฉ\nกขค"
    for bad in ("G7 กขค", "English line", "FACE", "Title: Other", "ศิลปิน Example"):
        assert oldsonghome.parse_song(page.replace("งจฉ", bad), URL)[2] == "chord_sheet"


def test_separate_chord_paragraphs_need_a_consistent_title_field():
    page = _article(
        "<p>Artist: Example Singer<br>Title: Invented Title</p><p>C G<br>กขค</p><p>Am7<br>งจฉ</p>"
    )
    row, _, reason = oldsonghome.parse_song(page, URL)
    assert row and not reason and row["lyrics"] == "กขค\nงจฉ"
    for extra in ("<h1>Other</h1>", "งจฉ", "<hr>"):
        assert (
            oldsonghome.parse_song(page.replace("</div>", extra + "</div>"), URL)[2]
            == "chord_sheet"
        )
    assert (
        oldsonghome.parse_song(page.replace("Title: Invented", "Title: Other"), URL)[2]
        == "chord_sheet"
    )


def test_notation_can_include_chord_extensions_and_performance_cues():
    page = _article(
        "<p>Invented Title: Example – BAND</p><pre>Am G\nกขค\nDm7\n"
        "C(add9) D7b9 Dmmaj7 Em7b5 A7sus4\nงจฉ\nSolo: A / E (4 ครั้ง)\n"
        "(*,’til fade)</pre>"
    ).replace("</article>", '<a rel="tag">Example Band</a></article>')
    row, credits, reason = oldsonghome.parse_song(page, URL)
    assert row and not reason and credits == [(None, "Example Band")]
    assert row["lyrics"] == "กขค\nงจฉ"
    ambiguous = page.replace("</article>", '<a rel="tag">Example-Band</a></article>')
    assert oldsonghome.parse_song(ambiguous, URL)[2] == "chord_sheet"
    assert oldsonghome.parse_song(page.replace("C(add9)", "Unknown"), URL)[2] == "chord_sheet"


def test_table_lyrics_rejoin_syllables_only_with_matching_rows_and_no_extra_verse():
    table = (
        '<table class="verse-line"><tr><td class="chords">C</td><td class="chords">Am</td></tr>'
        '<tr><td class="lyrics">กข</td><td class="lyrics">ค ง</td></tr></table>'
    )
    page = _article(
        '<h1>Invented Title</h1><p class="directive">Artist: Example Singer</p>'
        + table
        + "<p>(ซ้ำ *)</p>"
        + table
    )
    row, _, reason = oldsonghome.parse_song(page, URL)
    assert row and not reason and row["lyrics"] == "กขค ง\nกขค ง"
    for broken in (
        page.replace('<td class="chords">C</td>', ""),
        page.replace(">Am<", ">กข<"),
        page.replace("กข", "Em กข"),
        page.replace("(ซ้ำ *)", "กขค ง"),
        page.replace("(ซ้ำ *)", "Artist: Other Singer"),
        page.replace("</tr>", "<th>กขค</th></tr>"),
        page.replace("directive", "comment"),
    ):
        assert oldsonghome.parse_song(broken, URL)[2] == "chord_sheet"


def test_two_tagged_singers_keep_the_credit_order_in_a_joint_heading():
    page = _article(
        '<h1>Invented Title</h1><p class="directive">Artist: Singer A # Singer B</p>'
        "<p><strong>Invented Title<br>Singer A Singer B</strong></p>"
        "<p>First verse<br>Invented Title</p>"
    ).replace("</article>", '<a rel="tag">Singer B</a><a rel="tag">Singer A</a></article>')
    row, credits, reason = oldsonghome.parse_song(page, URL)
    assert row and not reason and credits == [(None, "Singer A"), (None, "Singer B")]
    assert row["lyrics"] == "First verse\nInvented Title"
    for broken in (
        page.replace("Singer A Singer B", "Singer B Singer A"),
        page.replace('rel="tag">Singer A', 'rel="tag">Other'),
        page.replace("Singer A # Singer B", "Singer A # Other"),
    ):
        assert oldsonghome.parse_song(broken, URL)[2] == "unconfirmed_artist"


def test_only_one_column_can_contain_text_below_an_explicit_singer():
    page = _article(
        '<p class="lyrics">เพลง Invented Title</p><p class="lyrics">Artist: Example Singer</p>'
        '<div class="cols"><div class="two"> </div><div class="two">'
        "<p>First<br>Second</p><p>Third</p></div></div>"
    )
    row, credits, reason = oldsonghome.parse_song(page, URL)
    assert row and not reason and credits == [(None, "Example Singer")]
    assert row["lyrics"] == "First\nSecond\n\nThird"
    for broken in (
        page.replace("> </div>", "><p>Another version</p></div>"),
        page.replace("<p>Third", "Extra text<p>Third"),
        page.replace("Artist:", "Album:"),
        page.replace("First", "<hr>First"),
    ):
        assert oldsonghome.parse_song(broken, URL)[2] == "unsupported_layout"


@pytest.mark.parametrize(
    ("head", "href", "footer"),
    [
        ("เนื้อเพลง-คอร์ดเพลง<br>Invented Title", "/Example-Singer/", ""),
        ("เนื้อเพลง / คอร์ดเพลง Invented Title", "/artist/group/example/", ""),
        ("", "/artist/example/", "<p>คอร์ดเพลง Invented Title</p>"),
    ],
)
def test_a_matching_sheet_title_link_and_tag_confirm_the_singer(head, href, footer):
    heading = f"<h1>{head}</h1>" if head else ""
    page = _article(
        f'{heading}<p><strong>Album: Example<br><a href="{href}">Example Singer</a></strong></p>'
        f'<p>First<br>Second</p>{footer}<img src="sheet.png">'
    ).replace("</article>", '<a rel="tag">Example Singer</a></article>')
    row, credits, reason = oldsonghome.parse_song(page, URL)
    assert row and not reason and credits == [(None, "Example Singer")]
    assert row["lyrics"] == "First\nSecond"
    for broken in (
        page.replace('rel="tag">Example Singer', 'rel="tag">Other'),
        page.replace(href, "/lyrics/other/"),
        page.replace(href, "https://other.example/artist/group/example/"),
        page.replace("First", "C G"),
    ):
        assert oldsonghome.parse_song(broken, URL)[2] == "chord_sheet"


def test_repeated_header_must_match_the_linked_singer_and_title():
    page = _article(
        "<p>เพลง Invented Title</p><p>Example Singer</p><p>Album: Demo</p>"
        "<p>คอร์ดเพลง Invented Title</p>"
        '<p>Artist: <a href="/artist/example/">Example Singer</a><br>Album: Demo</p>'
        '<p>First verse</p><img src="sheet.png">'
    ).replace("</article>", '<a rel="tag">Example Singer</a></article>')
    row, credits, reason = oldsonghome.parse_song(page, URL)
    assert row and not reason and credits == [(None, "Example Singer")]
    assert row["lyrics"] == "First verse"
    for broken in (
        page.replace("<p>Example Singer", "<p>Other"),
        page.replace("คอร์ดเพลง Invented", "คอร์ดเพลง Other"),
        page.replace("<p>Album: Demo", "<p>First line"),
    ):
        assert oldsonghome.parse_song(broken, URL)[2] == "chord_sheet"


def test_singing_word_inside_a_thai_phrase_is_not_a_standalone_credit():
    page = _article(
        '<p>Artist: Example Singer</p><p>กขับร้องข<br>คงจ</p><img src="sheet.png">'
    ).replace("Invented Title</h1>", "คอร์ดเพลง Invented Title</h1>")
    row, _, reason = oldsonghome.parse_song(page, URL)
    assert row and not reason and row["lyrics"] == "กขับร้องข\nคงจ"
    for credit in ("ก ขับร้อง ข", "กขับร้อง: ข", "กทำนองข"):
        assert oldsonghome.parse_song(page.replace("กขับร้องข", credit), URL)[2] == "chord_sheet"
