"""The Paroles.net reader: page addresses, song pages and links, with invented pages."""

import duckdb

from songs.stage_00_ingest import parolesnet, site_crawl, site_pages

BASE = parolesnet.BASE
ARTIST = BASE + "/invented-band"
SONG = ARTIST + "/paroles-blue-jar"
FEATURED = (
    "<h2 class='song-header-feat'>Featuring : <a href='/second-singer'>Second Singer</a>, "
    "<a href='/third-voice'>Third Voice</a></h2>"
)
SPLIT_BY_ADS = (
    "<h2 class='title'>Paroles de Blue Jar</h2>"
    "<div>A blue jar<br>on a green shelf<br></div>"
    "<div class='ad'><div id='slot'></div></div>"
    "<div>A red door<br></div>"
    "<div class='essay'><h3>Explanation</h3>An invented note</div>"
)


def _song_page(article: str, *, canonical: str = SONG, header: str = "") -> str:
    return (
        "<html><head><title>Paroles Blue Jar</title>"
        f'<link rel="canonical" href="{canonical}">'
        '<script type="application/ld+json">'
        f'{{"@type": "MusicRecording", "name": "Blue Jar", "url": "{canonical}"}}</script>'
        "</head><body><div id='holder-content'><div class='song-header'>"
        "<h1>Paroles de la chanson Blue Jar par "
        f"<a href='{ARTIST}' class='song-header-artist'>Invented Band</a></h1>{header}"
        "<p class='song-album'>Album : "
        "<a href='/paroles-invented-band/album-first-light'>First Light</a></p></div>"
        f"<article class='lyrics'>{article}</article></div></body></html>"
    )


def test_page_addresses_keep_one_form():
    assert parolesnet.canonicalize("http://paroles.net/invented-band/paroles-blue-jar/") == SONG
    assert parolesnet.canonicalize(BASE + "/Invented+Band") == BASE + "/Invented+Band"
    assert parolesnet.song_id(SONG) == "invented-band/paroles-blue-jar"
    assert parolesnet.song_id(SONG + "-traduction") == "invented-band/paroles-blue-jar-traduction"
    assert parolesnet.song_id(ARTIST) is None
    assert parolesnet.is_artist_page(ARTIST) and parolesnet.is_artist_page(ARTIST + "-2")
    assert not parolesnet.is_artist_page(SONG)
    for listing in (
        BASE + "/",
        BASE + "/paroles-artistes-en-a",
        BASE + "/paroles-artistes-en-ab",
        BASE + "/sitemap_B.xml",
        ARTIST + "/traduction-paroles",
        BASE + "/paroles-invented-band/album-first-light",
    ):
        assert parolesnet.is_listing(listing), listing
    assert not parolesnet.is_listing(SONG)
    for refused in (
        BASE + "/search",
        BASE + "/rap-francais",
        BASE + "/lib/style.css",
        SONG + "?page=2",
        ARTIST + "/../other",
        ARTIST + "/album-first-light",
        "https://other.example/invented-band",
        "javascript:suggestSong(1)",
    ):
        assert parolesnet.canonicalize(refused) is None, refused


def test_a_song_split_by_ads():
    row, artists, reason = parolesnet.parse_song(_song_page(SPLIT_BY_ADS, header=FEATURED), SONG)
    assert reason == "" and row is not None
    assert row["lyrics"] == "A blue jar\non a green shelf\nA red door"
    assert row["song_name"] == "Blue Jar"
    assert row["artist_name"] == "Invented Band" and row["artist_url"] == ARTIST
    assert row["album_name"] == "First Light"
    assert row["provider_song_id"] == "invented-band/paroles-blue-jar"
    assert row["text_kind"] == "lyrics" and row["release_year_raw"] is None
    assert artists == [
        ("invented-band", "Invented Band"),
        ("second-singer", "Second Singer"),
        ("third-voice", "Third Voice"),
    ]


def test_a_song_without_ad_slots():
    article = "<h2 class='t'>Title</h2>First line<br>Second <b>bold</b> line<br><br>Third line"
    row, _artists, reason = parolesnet.parse_song(_song_page(article), SONG)
    assert reason == "" and row is not None
    assert row["lyrics"] == "First line\nSecond bold line\n\nThird line"


def test_pages_that_give_no_song():
    lyric = "<div>A blue jar</div>"
    notice = (
        "<p class='notice'>Désolé nous n'avons pas encore les paroles</p>"
        "<form id='ss_missing_lyrics'></form>"
    )
    cases = {
        "translation": (_song_page(lyric), SONG + "-traduction"),
        "not_song_page": (_song_page(lyric), ARTIST),
        "not_found": (_song_page(lyric, canonical=BASE + "/"), SONG),
        "other_page": (_song_page(lyric, canonical=ARTIST + "/paroles-red-door"), SONG),
        "no_lyric_yet": (_song_page(notice), SONG),
        "instrumental": (_song_page("<div>Instrumental</div>"), SONG),
        "lyric_text_outside_blocks": (_song_page(lyric + "Loose text"), SONG),
        "lyric_block_layout_unknown": (_song_page("<section>A blue jar</section>"), SONG),
        "lyric_block_missing": (_song_page(lyric).replace("article", "aside"), SONG),
        "no_heading": (_song_page(lyric).replace("song-header-artist", "other"), SONG),
    }
    for expected, (html, url) in cases.items():
        assert parolesnet.parse_song(html, url) == (None, [], expected), expected


def test_links_of_a_sitemap_and_an_artist_page():
    sitemap = (
        f"<urlset><url><loc>{SONG}</loc></url><url><loc>{BASE}/search</loc></url>"
        f"<url><loc>{SONG}</loc></url></urlset>"
    )
    assert parolesnet.crawl_urls(sitemap, BASE + "/sitemap_I.xml") == [SONG]
    artist = (
        '<script type="application/ld+json">'
        f'{{"@type": "MusicGroup", "name": "Invented Band", "url": "{ARTIST}"}}</script>'
        "<a href='/invented-band/paroles-blue-jar'>Blue Jar</a>"
        "<a href='/invented-band-1'>1</a><a href='/invented-band-3'>3</a>"
        "<a href='javascript:suggestForArtist(1)'>Suggest</a>"
        "<a href='/rap-francais'>Rap</a><a href='/lib/app.css'>css</a>"
    )
    assert parolesnet.crawl_urls(artist, ARTIST + "-2") == [SONG, ARTIST, ARTIST + "-3"]


def test_a_crawl_saves_the_song_and_the_parser_reads_it(tmp_path):
    asked = []
    pages = {
        BASE + "/robots.txt": b"User-agent: *\nDisallow: /search\n",
        BASE + "/": f"<a href='{ARTIST}'>Invented Band</a>".encode(),
        ARTIST: (
            '<script type="application/ld+json">'
            f'{{"@type": "MusicGroup", "url": "{ARTIST}"}}</script>'
            "<a href='/invented-band/paroles-blue-jar'>Blue Jar</a>"
            "<a href='/search?q=x'>Search</a>"
        ).encode(),
        SONG: _song_page(SPLIT_BY_ADS, header=FEATURED).encode(),
    }

    def fetch(url: str) -> tuple[int, dict[str, str], bytes]:
        asked.append(url)
        if url in pages:
            return 200, {"Content-Type": "text/html; charset=UTF-8"}, pages[url]
        return 404, {"Content-Type": "text/html"}, b"<html>none</html>"

    data = tmp_path / "data"
    result = site_crawl.collect(
        data,
        "parolesnet",
        "FRA",
        fetch=fetch,
        sleep=lambda _seconds: None,
        countries=tmp_path / "countries",
        day="20261201",
    )
    assert result["state"] == "complete" and result["songs_written"] == 1
    assert asked.count(SONG) == 1
    assert not any("/search" in url for url in asked)
    parsed = site_pages.parse_folder(data, "parolesnet", result["path"], day="20261202")
    assert parsed["songs_out"] == 1 and parsed["credits_out"] == 3
    folder = data / "raw" / "parolesnet" / "20261202"
    with duckdb.connect() as connection:
        [(lyric, album)] = connection.execute(
            "SELECT lyrics, album_name FROM read_parquet(?)",
            [(folder / "parolesnet_lyrics.parquet").as_posix()],
        ).fetchall()
        names = connection.execute(
            "SELECT artist_name FROM read_parquet(?) ORDER BY credit_position",
            [(folder / "parolesnet_artist_songs.parquet").as_posix()],
        ).fetchall()
    assert lyric == "A blue jar\non a green shelf\nA red door" and album == "First Light"
    assert [name for (name,) in names] == ["Invented Band", "Second Singer", "Third Voice"]
