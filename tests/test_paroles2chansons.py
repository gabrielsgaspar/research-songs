"""The Paroles2Chansons reader: page addresses, song pages and links, with invented pages."""

import json

import duckdb

from songs.stage_00_ingest import paroles2chansons, site_crawl, site_pages

BASE = paroles2chansons.BASE
ARTIST = BASE + "/paroles-invented-band"
SONG = ARTIST + "/paroles-blue-jar.html"
ALBUM = ARTIST + "/album-first-light.html"
COPY = BASE + "/paroles-second-singer/paroles-blue-jar.html"
FEATURED = (
    "<p class='text-sm'>feat. <a href='/paroles-second-singer'>Second Singer</a>, "
    "Third Voice et Fourth Voice</p>"
    "<p>Paroles de Invented Writer<br>© Invented Publishing - 2020</p>"
)
SPLIT_BY_ADS = (
    "<p class='text-center'><div>A blue jar<br>on a green shelf<br></div>"
    "<div class='flex justify-center'><div id='slot'></div></div>"
    "<div>A red door<br></div></p>"
    "<div class='border rounded'><h2>Explication des paroles</h2>An invented note</div>"
    "<h2>TRADUCTION OF Blue Jar</h2><p class='text-center'><div>Un bocal bleu<br></div></p>"
)


def _song_page(
    column: str,
    *,
    canonical: str = SONG,
    lines: str = "",
    album: str = "First Light",
    schema_text: str = "A blue jar",
) -> str:
    schema = {
        "@type": "MusicRecording",
        "name": "Blue Jar",
        "url": SONG,
        "inAlbum": {"@type": "MusicAlbum", "name": album},
        "lyrics": {"@type": "CreativeWork", "text": schema_text},
    }
    return (
        "<html><head><title>Invented Band - Blue Jar Lyrics</title>"
        f'<link rel="canonical" href="{canonical}">'
        f'<script type="application/ld+json">{json.dumps(schema)}</script></head>'
        "<body><div id='app' data-html='&lt;main&gt;&lt;h1&gt;Other&lt;/h1&gt;&lt;/main&gt;'>"
        "<main><div><h1 class='uppercase'><a href='/paroles-invented-band'>Invented Band</a>"
        f" - Blue Jar LYRICS\n   &amp; TRADUCTION</h1>{lines}</div>"
        f"<div><tonefuse>/* ad */</tonefuse>{column}"
        "<h2>Paroles de chansons de Invented Band</h2>"
        "<div><a href='/paroles-invented-band/paroles-red-door.html'>Red Door</a></div>"
        "</div></main></div></body></html>"
    )


def test_page_addresses_keep_one_form():
    assert (
        paroles2chansons.canonicalize("http://paroles2chansons.lemonde.fr" + SONG[len(BASE) :])
        == SONG
    )
    assert paroles2chansons.canonicalize(ARTIST + "/?page=2") == ARTIST + "?page=2"
    assert paroles2chansons.song_id(SONG) == "invented-band/blue-jar"
    assert paroles2chansons.song_id(ARTIST) is None and paroles2chansons.song_id(ALBUM) is None
    assert paroles2chansons.is_artist_page(ARTIST) and paroles2chansons.is_artist_page(
        ARTIST + "?page=3"
    )
    assert not paroles2chansons.is_artist_page(SONG)
    for listing in (
        BASE + "/sitemap.xml",
        BASE + "/sitemap_B.xml",
        BASE + "/sitemap_numbers.xml",
        BASE + "/paroles-artistes-a.html",
        BASE + "/paroles-artistes-0-9.html?page=4",
        ARTIST,
        ARTIST + "/discographie.html",
        ALBUM,
    ):
        assert paroles2chansons.is_listing(listing), listing
    assert not paroles2chansons.is_listing(SONG)
    for refused in (
        BASE + "/",
        BASE + "/search?q=jar",
        BASE + "/sitemap_site.xml",
        BASE + "/paroles-nouvelles-chansons",
        BASE + "/paroles-artistes-A.html",
        BASE + "/top-50-invented.html",
        BASE + "/paroles-Invented-Band",
        SONG + "?page=2",
        ARTIST + "?page=0",
        ARTIST + "?page=2&sort=name",
        ARTIST + "/../paroles-other",
        "https://other.example/paroles-invented-band",
    ):
        assert paroles2chansons.canonicalize(refused) is None, refused


def test_a_song_split_by_ads_with_a_translation():
    html = _song_page(SPLIT_BY_ADS, lines=FEATURED)
    row, artists, reason = paroles2chansons.parse_song(html, SONG)
    assert reason == "" and row is not None
    assert row["lyrics"] == "A blue jar\non a green shelf\nA red door"
    assert row["song_name"] == "Blue Jar"
    assert row["artist_name"] == "Invented Band" and row["artist_url"] == ARTIST
    assert row["album_name"] == "First Light" and row["release_year_raw"] is None
    assert row["provider_song_id"] == "invented-band/blue-jar"
    assert artists == [
        ("invented-band", "Invented Band"),
        ("second-singer", "Second Singer"),
        (None, "Third Voice"),
        (None, "Fourth Voice"),
    ]


def test_a_block_without_line_breaks_keeps_the_source_lines():
    column = "<p class='text-center'><div>First line\nSecond line\n\n\nThird line</div></p>"
    row, _artists, reason = paroles2chansons.parse_song(
        _song_page(column, album="Album inconnu"), SONG
    )
    assert reason == "" and row is not None
    assert row["lyrics"] == "First line\nSecond line\n\nThird line"
    assert row["album_name"] is None


def test_a_copy_under_a_second_artist_is_its_own_song():
    lines = "<p>feat. <a href='/paroles-invented-band'>Invented Band</a></p>"
    html = _song_page(SPLIT_BY_ADS, canonical=COPY, lines=lines)
    row, artists, reason = paroles2chansons.parse_song(html, SONG)
    assert reason == "" and row is not None
    assert row["provider_song_id"] == "invented-band/blue-jar"
    assert artists == [("invented-band", "Invented Band")]
    assert COPY in paroles2chansons.crawl_urls(html, SONG)


def test_pages_that_give_no_song():
    lyric = "<p class='text-center'><div>A blue jar</div></p>"
    empty = "<p class='text-center'><div></div></p>"
    cases = {
        "not_song_page": (_song_page(lyric), ARTIST),
        "error_page": ("<html><body>Error</body></html>", SONG),
        "not_found": (_song_page(lyric, canonical=BASE + "/"), SONG),
        "other_page": (_song_page(lyric, canonical=ARTIST + "/paroles-red-door.html"), SONG),
        "no_heading": (_song_page(lyric).replace("h1", "h3"), SONG),
        "no_title": (_song_page(lyric).replace(" LYRICS", ""), SONG),
        "no_lyric_yet": (_song_page(empty, schema_text=""), SONG),
        "lyric_text_empty": (_song_page(empty), SONG),
        "lyric_block_missing": (_song_page("<p>A blue jar</p>"), SONG),
        "lyric_block_ambiguous": (_song_page(lyric + lyric), SONG),
        "translation_block_missing": (_song_page(lyric + "<h2>TRADUCTION OF Blue Jar</h2>"), SONG),
        "instrumental": (_song_page("<p class='text-center'><div>Instrumental</div></p>"), SONG),
    }
    for expected, (html, url) in cases.items():
        assert paroles2chansons.parse_song(html, url) == (None, [], expected), expected


def test_links_of_a_sitemap_an_artist_page_and_an_album():
    sitemap = (
        f"<urlset><url><loc>{SONG}</loc></url><url><loc>{BASE}/search</loc></url>"
        f"<url><loc>{SONG}</loc></url></urlset>"
    )
    assert paroles2chansons.crawl_urls(sitemap, BASE + "/sitemap_I.xml") == [SONG]
    artist = (
        f"<link rel='canonical' href='{ARTIST}'>"
        "<a href='/paroles-invented-band/paroles-blue-jar.html'>Blue Jar</a>"
        "<a href='/paroles-invented-band/album-first-light.html'>First Light</a>"
        "<a href='/paroles-invented-band?page=1'>1</a><a href='/paroles-invented-band?page=3'>3</a>"
        "<a href='/paroles-invented-band?page=5'>Last</a>"
        "<a href='/search?q=x'>Search</a><a href='/paroles-nouvelles-chansons'>New</a>"
    )
    pages = [f"{ARTIST}?page={number}" for number in (1, 3, 5, 2, 4)]
    found = paroles2chansons.crawl_urls(artist, ARTIST + "?page=2")
    assert found == [SONG, ALBUM, *pages[:3], ARTIST, *pages[3:]]
    album = "<h1>First Light</h1><a href='/paroles-invented-band/paroles-blue-jar.html'>1</a>"
    assert paroles2chansons.crawl_urls(album, ALBUM) == [SONG, ARTIST]


def test_a_crawl_saves_the_song_and_the_parser_reads_it(tmp_path):
    asked = []
    directory = BASE + "/paroles-artistes-i.html"
    pages = {
        BASE + "/robots.txt": b"User-agent: *\nDisallow: /search\n",
        directory: (
            b"<a href='/paroles-invented-band'>Invented Band</a><a href='/search?q=x'>Search</a>"
        ),
        ARTIST: b"<a href='/paroles-invented-band/paroles-blue-jar.html'>Blue Jar</a>",
        SONG: _song_page(SPLIT_BY_ADS, lines=FEATURED).encode(),
    }

    def fetch(url: str) -> tuple[int, dict[str, str], bytes]:
        asked.append(url)
        if url in pages:
            return 200, {"Content-Type": "text/html; charset=UTF-8"}, pages[url]
        return 404, {"Content-Type": "text/html"}, b"<html>none</html>"

    data = tmp_path / "data"
    result = site_crawl.collect(
        data,
        "paroles2chansons",
        "FRA",
        fetch=fetch,
        sleep=lambda _seconds: None,
        countries=tmp_path / "countries",
        day="20261201",
    )
    assert result["state"] == "complete" and result["songs_written"] == 1
    assert asked.count(SONG) == 1
    assert not any("/search" in url for url in asked)
    parsed = site_pages.parse_folder(data, "paroles2chansons", result["path"], day="20261202")
    assert parsed["songs_out"] == 1 and parsed["credits_out"] == 4
    folder = data / "raw" / "paroles2chansons" / "20261202"
    with duckdb.connect() as connection:
        [(lyric, album)] = connection.execute(
            "SELECT lyrics, album_name FROM read_parquet(?)",
            [(folder / "paroles2chansons_lyrics.parquet").as_posix()],
        ).fetchall()
        credits = connection.execute(
            "SELECT provider_artist_id, artist_name FROM read_parquet(?) ORDER BY credit_position",
            [(folder / "paroles2chansons_artist_songs.parquet").as_posix()],
        ).fetchall()
    assert lyric == "A blue jar\non a green shelf\nA red door" and album == "First Light"
    assert credits == [
        ("invented-band", "Invented Band"),
        ("second-singer", "Second Singer"),
        (None, "Third Voice"),
        (None, "Fourth Voice"),
    ]
