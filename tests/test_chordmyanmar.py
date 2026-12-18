"""Use invented ChordMyanmar pages."""

import hashlib

import pytest

from songs.common import run_records
from songs.stage_00_ingest import chordmyanmar as site
from songs.stage_00_ingest import dumps, site_crawl, site_pages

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


def _line(*parts):
    pairs = "".join(
        f"""<span class="sheet-pair"><span class="sheet-chord">Am</span>
        <span class="sheet-lyric">{text}</span></span>"""
        for text in parts
    )
    return f'<p class="sheet-line">{pairs}</p>'


VERSE = _line("ဖန်", "တီး") + _line("Invented ", "words")
PAGE = f"""<main><header><h1>Invented Title</h1><p>Other title</p>
<a href="{BASE}/artists/first">First Artist</a>
<a href="{BASE}/artists/second">Second Artist</a></header>
<a href="{URL}?t=-1"></a>
<div class="sheet" id="sheet"><section><p class="mb-1">Verse</p>
{_line("Original Key - Db")}{_line("C Am Dm G")}{VERSE}</section>
<section>{_line("", "")}{_line(":||___")}</section>
<section>{VERSE}</section></div><a href="{OTHER}">Related</a></main>"""


def test_syllables_chords_and_stanzas():
    row, artists, reason = site.parse_song(PAGE, URL)
    assert row and not reason
    assert artists == [("first", "First Artist"), ("second", "Second Artist")]
    assert row["song_name"] == "Invented Title"
    assert row["lyrics"] == "ဖန်တီး\nInvented words\n\nဖန်တီး\nInvented words"
    assert row["release_year_raw"] is None
    assert row["provider_song_id"] == hashlib.sha256(URL.encode()).hexdigest()[:20]
    assert site.parse_song(PAGE, OTHER)[2] == "unconfirmed_version"


@pytest.mark.parametrize(
    ("old", "new", "reason"),
    [
        ("<h1>", "<strong>", "no_title"),
        ("<header>", "<header></header>", "no_title"),
        ('/artists/first"', '/artists/third"', "artist_mismatch"),
        ("First Artist", "Unknown", "unknown_artist"),
        ('id="sheet"', 'id="other"', "no_lyric_block"),
        (VERSE, "", "no_lyric_lines"),
        ("Verse", "Translation", "translation"),
        ("?t=-1", "?q=1", "unconfirmed_version"),
    ],
)
def test_missing_or_unconfirmed_songs(old, new, reason):
    assert site.parse_song(PAGE.replace(old, new), URL) == (None, [], reason)


def test_saved_lists_and_sheets_resume_to_a_dump(tmp_path, monkeypatch):
    ids = iter(f"20261201T00000{i}Z" for i in range(3))
    monkeypatch.setattr(run_records, "new_run_id", lambda now=None: next(ids))
    asked = []
    responses = {
        ROBOTS: RULES,
        INDEX: _listing(URL, OTHER),
        DIRECTORY: _listing(BASE + "/artists/first").replace("</a>", "2 songs</a>"),
        BASE + "/artists/first": _listing(URL).replace("<main>", "<main><p>1 song</p>"),
        URL: PAGE,
        OTHER: PAGE.replace(URL, OTHER),
    }
    first = _collect(tmp_path, responses, asked, request_limit=4, song_limit=0)
    assert asked == [ROBOTS, INDEX, DIRECTORY, BASE + "/artists/first"]
    assert first["state"] == "partial"
    asked.clear()
    pilot = _collect(tmp_path, responses, asked, request_limit=2, seed_urls=[URL, URL])
    assert asked == [ROBOTS, URL] and pilot["state"] == "partial"
    asked.clear()
    last = _collect(tmp_path, responses, asked, request_limit=2)
    assert asked == [ROBOTS, OTHER] and last["state"] == "complete"
    data = tmp_path / "data"
    parsed = site_pages.parse_folder(data, site.SOURCE, last["path"], day="20270101")
    assert parsed["pages_in"] == 8 and parsed["left_out_not_song_page"] == 6
    assert parsed["songs_out"] == 2 and parsed["credits_out"] == 4
    built = dumps.build_dump(
        site.SOURCE, data / parsed["path"], parsed["path"], data, day="20270102"
    )
    assert built["songs_out"] == 2 and built["rows_out"] == 4 and built["dropped"] == {}


@pytest.mark.parametrize("status", [404, 410])
def test_previous_missing_song_stays_partial(tmp_path, monkeypatch, status):
    ids = iter(["20261201T010000Z", "20261201T010001Z"])
    monkeypatch.setattr(run_records, "new_run_id", lambda now=None: next(ids))
    asked = []
    responses = {
        ROBOTS: RULES,
        INDEX: _listing(URL, OTHER),
        DIRECTORY: _listing(BASE + "/artists/first").replace("</a>", "1 song</a>"),
        URL: status,
        OTHER: PAGE.replace(URL, OTHER),
    }
    first = _collect(tmp_path, responses, asked, request_limit=4)
    assert first["state"] == "partial"
    assert first["songs_left_out"] == {"http_error": 1}
    asked.clear()
    last = _collect(tmp_path, responses, asked, request_limit=2)
    assert asked == [ROBOTS, OTHER]
    assert last["state"] == "partial" and last["songs_written"] == 1
    assert "1 earlier song" in last["known_gaps"][0]


def test_robots_blocks_a_song_before_a_request(tmp_path):
    asked = []
    result = _collect(
        tmp_path,
        {ROBOTS: RULES + "Disallow: /artists/first/\n"},
        asked,
        seed_urls=[URL],
        request_limit=2,
    )
    assert asked == [ROBOTS] and result["state"] == "partial"
    assert result["songs_left_out"] == {"robots_disallowed": 1}


def test_missing_artist_and_translation():
    assert site.parse_song(PAGE.replace("<a href=", "<em href=", 2), URL)[2] == "no_artist"
    assert site.parse_song(PAGE.replace("Verse", "Translation"), URL)[2] == "translation"


def _card(link=URL, title="Invented Title", artist="First Artist"):
    return f"""<a class="group" href="{link}">
    <span class="truncate">{title}</span><span class="truncate">{artist}</span></a>"""


NO_TRANSPOSE = PAGE.replace(f'<a href="{URL}?t=-1"></a>', "").replace(
    f'<a href="{BASE}/artists/second">Second Artist</a>', ""
)


def test_a_unique_list_entry_can_confirm_a_sheet_without_transpose_links():
    listing = "<main>" + _card() * 2 + "</main>"
    parse = site.parser_from_listings([(INDEX, listing)])
    row, artists, reason = parse(NO_TRANSPOSE, URL)
    assert row and not reason and artists == [("first", "First Artist")]
    assert (
        row
        == site.parse_song(
            NO_TRANSPOSE.replace("</main>", f'<a href="{URL}?t=1"></a></main>'), URL
        )[0]
    )
    conflict = NO_TRANSPOSE.replace("</main>", f'<a href="{URL}-other?t=1"></a></main>')
    assert parse(conflict, URL)[2] == "unconfirmed_version"
    assert parse(PAGE.replace("?t=-1", "?q=1"), URL)[2] == "unconfirmed_version"
    assert parse(NO_TRANSPOSE.replace(VERSE, ""), URL)[2] == "no_lyric_lines"


@pytest.mark.parametrize(
    "cards",
    [
        "",
        _card(URL + "-other"),
        _card(title="Another title"),
        _card(artist="Another singer"),
        _card() + _card(URL + "-live"),
        _card() + _card(title="Another title"),
        _card() + _card(artist="Another singer"),
    ],
)
def test_missing_conflicting_or_ambiguous_listings_stay_unconfirmed(cards):
    parse = site.parser_from_listings([(INDEX, "<main>" + cards + "</main>")])
    assert parse(NO_TRANSPOSE, URL) == (None, [], "unconfirmed_version")


def test_saved_song_can_precede_its_index(tmp_path, monkeypatch):
    ids = iter(["20261201T010000Z", "20261201T010001Z"])
    monkeypatch.setattr(run_records, "new_run_id", lambda now=None: next(ids))
    pilot = _collect(
        tmp_path, {ROBOTS: RULES, URL: NO_TRANSPOSE}, [], request_limit=2, seed_urls=[URL]
    )
    assert pilot["songs_left_out"] == {"unconfirmed_version": 1}
    listing = "<main>" + _card() + "Showing 1 to 1 of 1 results</main>"
    result = _collect(tmp_path, {ROBOTS: RULES, INDEX: listing}, [], request_limit=2)
    data = tmp_path / "data"
    rows, credits, counts = site_pages.read_pages([data / result["path"]], site)
    assert len(rows) == len(credits) == 1 and rows[0]["song_url"] == URL
    assert counts["pages_in"] == 4 and counts["not_song_page"] == 3
    assert site_pages.read_pages([data / pilot["path"]], site)[2]["unconfirmed_version"] == 1
