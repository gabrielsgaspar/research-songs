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
    assert waits == [2]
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


def legacy(body, *, singer=ARTIST, title=TITLE):
    return (
        HEADER
        + "<div><strong>Judul Lirik Lagu</strong> : "
        + title
        + "<br>Artis Penyanyi : <span>"
        + singer
        + "</span><br>"
        + "<blockquote><a href='/'>Baca juga</a></blockquote>"
        + body
        + "</div></div>"
    )


def test_nested_fields_work_with_either_heading_order():
    html = legacy(f"<blockquote>{VERSE}</blockquote>").replace(
        f"{TITLE} - {ARTIST}", f"{ARTIST} - {TITLE}"
    )
    row, artists, reason = site.parse_song(html, URL)
    assert row and not reason and row["lyrics"] == EXPECTED
    assert row["song_name"] == TITLE
    assert artists == [(None, "First Singer"), (None, "Second Singer")]


@pytest.mark.parametrize("singer", ["Wrong Performer", "First Singer (live)"])
def test_conflicting_credits_stay_out(singer):
    page = legacy(f"<blockquote>{VERSE}</blockquote>", singer=singer)
    assert site.parse_song(page, URL)[2] == "artist_mismatch"


def test_named_performers_keep_their_order():
    artist = "Example Band (Ft. Another Singer)"
    page = legacy(f"<blockquote>{VERSE}</blockquote>", singer=artist).replace(ARTIST, artist)
    _, credits, reason = site.parse_song(page, URL)
    assert not reason and credits == [(None, "Example Band"), (None, "Another Singer")]


PREVIEW = f"<h2>Berikut Cuplikan : Lirik Lagu {ARTIST} {TITLE}</h2>"
REPEATED = VERSE + "<br><br>" + VERSE


def test_preview_template_needs_evidence_of_a_repeated_verse():
    page = legacy(f"<blockquote>{PREVIEW}{REPEATED}</blockquote>")
    row, _, reason = site.parse_song(page, URL)
    assert row and not reason and row["lyrics"] == EXPECTED + "\n\n" + EXPECTED
    assert site.parse_song(page.replace(REPEATED, VERSE), URL)[2] == "excerpt"
    assert site.parse_song(page.replace(REPEATED, REPEATED + "<br>[...]"), URL)[2] == "excerpt"
    assert site.parse_song(page.replace(PREVIEW, "Cuplikan"), URL)[2] == "excerpt"
    assert (
        site.parse_song(page.replace(REPEATED, REPEATED + "<br>Find full lyrics on Google"), URL)[2]
        == "referral"
    )


def test_repeated_single_lines_are_not_a_chorus():
    body = "<br><br>".join(["One invented line"] * 20)
    assert site.parse_song(legacy(f"<blockquote>{PREVIEW}{body}</blockquote>"), URL)[2] == "excerpt"


def test_a_separate_translation_never_enters_the_original():
    page = HEADER + f"Judul Lirik: {TITLE}<br>Penyanyi: {ARTIST}<br><b>{TITLE} | {ARTIST}</b>"
    page += VERSE + "<b>Terjemaahan lirik ke Bahasa Indonesia</b>Translated example</div>"
    row, _, reason = site.parse_song(page, URL)
    assert row and not reason and row["lyrics"] == EXPECTED


@pytest.mark.parametrize(
    "label",
    [
        "Kolom 1: Teks Lirik Panggung Resmi (Original)",
        "Kolom 1: Teks Lirik Asli (Bahasa Inggris)",
        "Kolom 1: Teks Lirik Resmi (Baku)",
    ],
)
def test_new_columns_and_explanatory_suffixes(label):
    page = (
        PAGE.replace("Kolom 1: Teks Lirik Asli Resmi", label)
        .replace(f">{TITLE}</td>", f">{TITLE} (An explanation)</td>")
        .replace("Nama Artis", "Nama Penyanyi")
    )
    row, _, reason = site.parse_song(page, URL)
    assert row and not reason and row["song_name"] == TITLE and row["lyrics"] == EXPECTED
    assert site.parse_song(page.replace(label, "Kolom 1: Lirik Asli (Arab-Latin)"), URL)[0] is None


@pytest.mark.parametrize("marker", ["[Am]", "C G Am F<br>"])
def test_chord_notation_needs_repeated_evidence(marker):
    sheet = REPEATED.replace("Invented", marker + "Invented")
    page = PAGE.replace(VERSE, "[Intro]<br>" + sheet + "<br>[Outro]")
    row, _, reason = site.parse_song(page, URL)
    assert row and not reason and row["lyrics"] == EXPECTED + "\n\n" + EXPECTED
    assert site.parse_song(page.replace(sheet, sheet.split("<br><br>")[0]), URL)[0] is None


@pytest.mark.parametrize(
    ("line", "reason"),
    [
        ("Lirik seterusnya diulang sesuai alur lagu", "excerpt"),
        ("example.blogspot.com", "commentary"),
        ("Kembali ke reff", "excerpt"),
    ],
)
def test_omitted_verses_and_site_notices_are_not_lyrics(line, reason):
    assert site.parse_song(PAGE.replace(VERSE, VERSE + "<br>" + line), URL)[2] == reason


def test_alternating_glosses_stay_out():
    text = "<br>".join(f"{line}<br>(Invented meaning)" for line in LINES)
    assert site.parse_song(PAGE.replace(VERSE, text), URL)[2] == "translation"


def test_a_preview_heading_cannot_hide_an_explicit_omission():
    page = legacy(f"<blockquote>{PREVIEW}{REPEATED}<br>Cuplikan</blockquote>")
    assert site.parse_song(page, URL)[2] == "excerpt"


def test_score_fallback_needs_an_ending_and_no_referral():
    score = REPEATED.replace("Invented", "Am G C<br>Invented")
    page = HEADER + FIELDS + f"<h2>Kunci Gitar</h2><pre>{score}<br>[Outro] C G Am</pre></div>"
    row, _, reason = site.parse_song(page, URL)
    assert row and not reason and row["lyrics"] == EXPECTED + "\n\n" + EXPECTED
    assert site.parse_song(page.replace("[Outro]", ""), URL)[2] == "no_lyric_block"
    assert (
        site.parse_song(page.replace("Kunci Gitar", "Kunci Gitar full lyrics on Google"), URL)[2]
        == "referral"
    )
    assert (
        site.parse_song(page.replace("Kunci Gitar", "Kunci Gitar Kutipan Pembuka"), URL)[2]
        == "excerpt"
    )


def test_title_and_singer_must_have_separate_evidence():
    page = legacy(f"<blockquote>{VERSE}</blockquote>", singer="Invented")
    assert site.parse_song(page, URL)[2] == "artist_mismatch"


def test_title_cannot_join_two_fragments_of_a_singer_name():
    page = legacy(f"<blockquote>{VERSE}</blockquote>", singer="One Two").replace(
        f"{TITLE} - {ARTIST}", f"One {TITLE} Two"
    )
    assert site.parse_song(page, URL)[2] == "artist_mismatch"


def test_guest_can_follow_a_title_between_two_performers():
    page = legacy(f"<blockquote>{VERSE}</blockquote>").replace(
        f"{TITLE} - {ARTIST}", f"First Singer - {TITLE} ft. Second Singer"
    )
    row, artists, reason = site.parse_song(page, URL)
    assert row and not reason and artists == [(None, "First Singer"), (None, "Second Singer")]
    assert (
        site.parse_song(page.replace("Second Singer</h1>", "Other</h1>"), URL)[2]
        == "artist_mismatch"
    )


@pytest.mark.parametrize("prefix", ["[First/Second] ", "Chorus: "])
def test_performer_cues_leave_words_in_place(prefix):
    row, _, reason = site.parse_song(PAGE.replace(VERSE, prefix + VERSE), URL)
    assert row and not reason and row["lyrics"] == EXPECTED


@pytest.mark.parametrize(
    ("fragment", "reason"),
    [
        ("Repeat 1 to 3", "excerpt"),
        ("CHORUS x3", "excerpt"),
        ("Arti dari Lirik Invented Title", "translation"),
        ("(Catatan untuk lirik Anda)", "commentary"),
        ("[Unresolved annotation] More text", "unclear_annotation"),
    ],
)
def test_review_signals_keep_ambiguous_posts_out(fragment, reason):
    assert site.parse_song(PAGE.replace(VERSE, VERSE + "<br>" + fragment), URL)[2] == reason


@pytest.mark.parametrize("label", ["Judul Lagu dan Tema", "Judul Lagu & Genre"])
def test_title_and_theme_need_heading_confirmation(label):
    page = PAGE.replace("Judul Lagu", label).replace(
        f">{TITLE}</td>", f">{TITLE} (Invented theme)</td>"
    )
    row, _, reason = site.parse_song(page, URL)
    assert row and not reason and row["song_name"] == TITLE
    assert site.parse_song(page.replace("Invented theme", "Live Version"), URL)[2] == "no_title"


@pytest.mark.parametrize(
    "label", ["Nama Artis / Band", "Nama Penyanyi / Trio", "Nama Penyanyi / Komponis"]
)
def test_singer_field_variants_still_need_the_performers_in_order(label):
    page = PAGE.replace("Nama Artis", label)
    _, artists, reason = site.parse_song(page, URL)
    assert not reason and artists == [(None, "First Singer"), (None, "Second Singer")]
    assert (
        site.parse_song(page.replace(f">{ARTIST}</td>", ">Another Singer</td>"), URL)[2]
        == "artist_mismatch"
    )


@pytest.mark.parametrize("name", ["Campursari", "Asli Budaya Sunda", "Religi", "/"])
def test_genre_and_placeholders_do_not_identify_a_performer(name):
    assert site.parse_song(PAGE.replace(ARTIST, name), URL)[2] == "no_artist"


def test_an_author_or_an_unlabeled_pair_is_insufficient():
    page = PAGE.replace("Nama Artis", "Nama Pencipta")
    assert site.parse_song(page, URL)[2] == "no_artist"
    page = HEADER + f"<b>Lirik Lagu {ARTIST} - {TITLE}</b><blockquote>{VERSE}</blockquote></div>"
    assert site.parse_song(page, URL)[2] == "no_title"


def test_slash_credits_require_a_clear_join_in_the_heading():
    page = PAGE.replace(" feat. ", " / ")
    assert site.parse_song(page, URL)[2] == "no_artist"
    _, artists, reason = site.parse_song(page.replace(" / ", " & ", 1), URL)
    assert not reason and artists == [(None, "First Singer"), (None, "Second Singer")]


def test_legacy_title_and_band_fields_and_a_separate_heading():
    page = HEADER + f"Lirik lagu: {TITLE}<br>Artis / Band: {ARTIST}<br>"
    page += f"<h2>Berikut : Lirik Lagu {TITLE} oleh {ARTIST}</h2>{VERSE}</div>"
    row, _, reason = site.parse_song(page, URL)
    assert row and not reason and row["lyrics"] == EXPECTED
    assert site.parse_song(page.replace(f"{TITLE} -", f"{TITLE} More -"), URL)[2] == "no_title"


@pytest.mark.parametrize("label", ["Lirik Asli Polos:", "Lirik Asli Tanpa Chord:"])
def test_use_the_full_paragraph_above_the_analysis_table(label):
    analysis = (
        "<table><tr><th>Bait Lirik Lagu Asli</th><th>Arti</th></tr>"
        "<tr><td>Fragment</td><td>Analysis</td></tr></table>"
    )
    original = f"<div><h4>{label}</h4><p>{VERSE}</p></div>"
    page = HEADER + FIELDS + original + analysis + "</div>"
    row, _, reason = site.parse_song(page, URL)
    assert row and not reason and row["lyrics"] == EXPECTED
    assert site.parse_song(page.replace(original, ""), URL)[2] == "no_lyric_block"
    assert site.parse_song(page.replace(original, original * 2), URL)[2] == "ambiguous_blocks"
    assert site.parse_song(page.replace("</p>", "</p><p>More text</p>"), URL)[0] is None


def test_only_a_standalone_lyric_quote_can_follow_an_information_table():
    quote = f"<blockquote>{VERSE}</blockquote>"
    page = HEADER + FIELDS + "<blockquote><a href='/'>Related</a></blockquote>" + quote + "</div>"
    row, _, reason = site.parse_song(page, URL)
    assert row and not reason and row["lyrics"] == EXPECTED
    nested = page.replace(quote, f"<table><tr><td>{quote}</td></tr></table>")
    assert site.parse_song(nested, URL)[2] == "no_lyric_block"
    assert site.parse_song(page.replace(quote, quote * 2), URL)[2] == "ambiguous_blocks"


def test_only_join_an_explicit_opening_and_ending_in_the_same_group():
    first, second = VERSE.split("<br><br>")
    page = HEADER + FIELDS + f"<h2>Teks Lirik Lengkap {TITLE} - {ARTIST}</h2>"
    page += "<div><div><div>Kolom 1: Bait Awal & Pengantar</div>"
    page += f"<div>{first}</div><div>Aside</div></div>"
    page += f"<div><div>Kolom 2: Bait Lanjutan & Penutup</div><div>{second}</div></div></div></div>"
    row, _, reason = site.parse_song(page, URL)
    assert row and not reason and row["lyrics"] == EXPECTED
    assert (
        site.parse_song(page.replace("Bait Lanjutan & Penutup", "Terjemahan"), URL)[2]
        == "no_lyric_block"
    )
    assert site.parse_song(page.replace("Lengkap", "Pilihan"), URL)[2] == "no_lyric_block"
    assert site.parse_song(page.replace(second, ""), URL)[2] == "no_lyric_block"
    assert site.parse_song(page.replace("Pengantar", "Terjemahan"), URL)[2] == "no_lyric_block"


def test_echoes_in_the_original_need_a_separate_translation_and_repeated_words():
    text = "<br>".join(
        f"Invented example wording {n}<br>(Invented example wording)" for n in range(8)
    )
    page = PAGE.replace(VERSE, text)
    assert site.parse_song(page, URL)[2] == "translation"
    page = page.replace("Commentary", "Kolom 2: Terjemahan")
    row, _, reason = site.parse_song(page, URL)
    assert row and not reason and row["lyrics"] == text.replace("<br>", "\n")
    assert (
        site.parse_song(page.replace("(Invented example wording)", "(Different words)", 1), URL)[2]
        == "translation"
    )


@pytest.mark.parametrize(
    "cue",
    [
        "Kembali ke II",
        "Kembali ke atas**",
        "(Ulangi Dari I, II, I)",
        "Back to III, I",
        "Kembali ke [II:]",
    ],
)
def test_explicit_verse_references_mean_the_post_omits_words(cue):
    assert site.parse_song(PAGE.replace(VERSE, VERSE + "<br>" + cue), URL)[2] == "excerpt"


def test_the_start_of_a_regular_sentence_is_not_an_editorial_note_or_instruction():
    words = "Ulangi invented example<br>Catatan invented example"
    row, _, reason = site.parse_song(PAGE.replace(VERSE, words + "<br>" + VERSE), URL)
    assert row and not reason and row["lyrics"].startswith(words.replace("<br>", "\n"))
    assert (
        site.parse_song(PAGE.replace(VERSE, "Catatan: example<br>" + VERSE), URL)[2] == "commentary"
    )


def test_only_strip_recognized_standalone_cues_and_credit_lines():
    markers = "[Bait 1 - Example]<br>[First Singer]<br>*Wanita<br>Courtesy of liriklagu.asia<br>"
    row, _, reason = site.parse_song(PAGE.replace(VERSE, markers + VERSE), URL)
    assert row and not reason and row["lyrics"] == EXPECTED
    assert (
        site.parse_song(PAGE.replace(VERSE, "[Other Singer]<br>" + VERSE), URL)[2]
        == "unclear_annotation"
    )
    assert (
        site.parse_song(PAGE.replace(VERSE, "Courtesy of other<br>" + VERSE), URL)[2]
        == "commentary"
    )
