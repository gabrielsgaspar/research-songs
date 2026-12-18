"""The Akkordlar reader: page addresses, lyric pages and links, with invented pages."""

import duckdb

from songs.stage_00_ingest import akkordlar, site_crawl, site_pages

BASE = akkordlar.BASE
SONG = BASE + "/mahnisozleri/invented-band-blue-jar"
SINGER = BASE + "/ifacilar/invented-band"
SECOND = BASE + "/ifacilar/second-voice"
LYRIC = "Invented Band - Blue Jar\nA blue jar\non a green shelf\n\nA red door"


def _record(language: str = "az") -> str:
    return (
        '<script type="application/ld+json">[{"@type": "BreadcrumbList"}, '
        f'{{"@type": "MusicComposition", "name": "Blue Jar", "inLanguage": "{language}"}}]'
        "</script>"
    )


def _song_page(
    *,
    canonical: str = SONG,
    credits: str = "<a href='/ifacilar/invented-band?role=performer'>Invented Band</a>",
    lyric: str = LYRIC,
    section: bool = True,
) -> str:
    block = (
        "<section aria-labelledby='lyrics-heading'><div><h2 id='lyrics-heading'>Lyric</h2>"
        "<span>az</span></div>"
        f"<p class='whitespace-pre-line text-foreground'>{lyric}</p></section>"
        if section
        else "<section><p>Nothing</p></section>"
    )
    return (
        f"<html><head><link rel='canonical' href='{canonical}'>{_record()}</head><body>"
        f"<div><h1 class='break-words'>Blue Jar</h1><p class='mt-2'>{credits}</p></div>"
        "<a href='/ifacilar/other-singer?role=performer'>Other Singer</a>"
        f"<div>{block}</div></body></html>"
    )


def test_page_addresses_keep_one_form():
    assert akkordlar.song_id(SONG) == "invented-band-blue-jar"
    assert akkordlar.song_id(SONG + "/") == "invented-band-blue-jar"
    assert akkordlar.song_id("http://www.akkordlar.az/mahnisozleri/invented-band-blue-jar")
    assert akkordlar.is_artist_page(SINGER) and akkordlar.is_artist_page(SINGER + "?page=2")
    assert akkordlar.is_listing(BASE + "/sitemap.xml") and akkordlar.is_listing(SINGER)
    for refused in (
        BASE + "/",
        BASE + "/akkordlar/invented-band-blue-jar",
        BASE + "/tercumeler/blue-jar",
        BASE + "/kateqoriyalar/language/russian",
        SONG + "?akkord=1",
        SONG + "#top",
        BASE + "/mahnisozleri/Invented_Band",
        "https://example.org/mahnisozleri/invented-band-blue-jar",
    ):
        assert akkordlar.song_id(refused) is None, refused
        assert not akkordlar.is_listing(refused), refused
    assert not akkordlar.is_listing(SINGER + "?role=performer")
    assert not akkordlar.is_listing(SONG)


def test_a_lyric_page_gives_the_song_without_the_heading_line():
    row, artists, reason = akkordlar.parse_song(_song_page(), SONG)
    assert reason == "" and artists == [("invented-band", "Invented Band")]
    assert row is not None
    assert row["provider_song_id"] == "invented-band-blue-jar"
    assert row["song_name"] == "Blue Jar" and row["artist_name"] == "Invented Band"
    assert row["artist_url"] == SINGER and row["language_label"] == "az"
    assert row["lyrics"] == "A blue jar\non a green shelf\n\nA red door"
    assert row["text_kind"] == "lyrics" and row["release_year_raw"] is None


def test_two_performers_and_a_first_line_that_is_a_lyric():
    credits = (
        "<a href='/ifacilar/invented-band?role=performer'>Invented Band</a>, "
        "<a href='/ifacilar/second-voice?role=performer'>Second Voice</a>"
    )
    page = _song_page(credits=credits, lyric="Invented Band Second Voice - Blue Jar\nA blue jar")
    row, artists, _reason = akkordlar.parse_song(page, SONG)
    assert artists == [("invented-band", "Invented Band"), ("second-voice", "Second Voice")]
    assert row is not None and row["lyrics"] == "A blue jar"
    row, _artists, _reason = akkordlar.parse_song(_song_page(lyric="Blue water\nA blue jar"), SONG)
    assert row is not None and row["lyrics"] == "Blue water\nA blue jar"


def test_pages_that_give_no_song():
    composer_only = "<dl><dd><a href='/ifacilar/folk-song?role=composer'>Folk song</a></dd></dl>"
    cases = {
        "wrong_canonical_url": (_song_page(canonical=BASE + "/mahnisozleri/other-song"), SONG),
        "no_performer": (_song_page(credits=composer_only), SONG),
        "no_lyric_block": (_song_page(section=False), SONG),
        "empty_text": (_song_page(lyric="Invented Band - Blue Jar\n"), SONG),
        "instrumental": (_song_page(lyric="Instrumental"), SONG),
    }
    for expected, (html, url) in cases.items():
        assert akkordlar.parse_song(html, url) == (None, [], expected), expected
    assert akkordlar.parse_song(_song_page(), SINGER) == (None, [], "wrong_canonical_url")


def test_a_crawl_saves_the_song_and_the_parser_reads_it(tmp_path):
    asked = []
    pages = {
        BASE + "/robots.txt": b"User-agent: OtherBot\nDisallow: /\n\nUser-agent: *\nAllow: /\n",
        BASE + "/sitemap.xml": (
            f"<urlset><url><loc>{BASE}/</loc></url><url><loc>{SONG}</loc></url>"
            f"<url><loc>{SINGER}</loc></url>"
            f"<url><loc>{BASE}/akkordlar/invented-band-blue-jar</loc></url></urlset>"
        ).encode(),
        SINGER: (
            b"<h1>Invented Band</h1><a href='/mahnisozleri/invented-band-blue-jar'>Blue Jar</a>"
            b"<a href='/tercumeler/blue-jar'>Translation</a>"
        ),
        SONG: _song_page().encode(),
    }

    def fetch(url: str) -> tuple[int, dict[str, str], bytes]:
        asked.append(url)
        if url in pages:
            return 200, {"Content-Type": "text/html; charset=utf-8"}, pages[url]
        return 404, {"Content-Type": "text/html"}, b"<html>none</html>"

    data = tmp_path / "data"
    result = site_crawl.collect(
        data,
        "akkordlar",
        "AZE",
        fetch=fetch,
        sleep=lambda _seconds: None,
        countries=tmp_path / "countries",
        day="20261212",
    )
    assert result["state"] == "complete" and result["songs_written"] == 1
    assert asked.count(SONG) == 1 and SINGER in asked
    assert not any("/akkordlar/" in url or "/tercumeler/" in url for url in asked)
    parsed = site_pages.parse_folder(data, "akkordlar", result["path"], day="20261213")
    assert parsed["songs_out"] == 1 and parsed["credits_out"] == 1
    folder = data / "raw" / "akkordlar" / "20261213"
    with duckdb.connect() as connection:
        [(lyric, language)] = connection.execute(
            "SELECT lyrics, language_label FROM read_parquet(?)",
            [(folder / "akkordlar_lyrics.parquet").as_posix()],
        ).fetchall()
    assert lyric == "A blue jar\non a green shelf\n\nA red door" and language == "az"
