"""The page reader of kapanlagi and its crawl, on an invented page. No test uses the network."""

from pathlib import Path

from songs.stage_00_ingest import kapanlagi, site_crawl, site_pages

PAGE = (Path(__file__).parent / "fixtures" / "kapanlagi" / "song.html").read_text(encoding="utf-8")
ARTIST = f"{kapanlagi.BASE}/artis/penyanyi-rekaan"
URL = f"{ARTIST}/judul-rekaan"


def test_the_heading_gives_the_title_and_the_og_title_gives_the_artist():
    row, artists, reason = kapanlagi.parse_song(PAGE, URL)
    assert reason == ""
    assert artists == [("penyanyi-rekaan", "Penyanyi Rekaan")]
    assert row["provider_song_id"] == "penyanyi-rekaan/judul-rekaan"
    assert row["song_name"] == "Judul Rekaan"
    assert row["artist_name"] == "Penyanyi Rekaan"
    assert row["artist_url"] == ARTIST
    assert row["language_label"] == "id"
    assert row["release_year_raw"] is None
    assert row["lyrics"].splitlines() == [
        "baris rekaan pertama",
        "baris rekaan kedua",
        "",
        "baris rekaan ketiga",
    ]


def test_a_page_with_no_text_or_no_artist_gives_no_song():
    assert kapanlagi.parse_song(PAGE.replace("lirik-line", "other"), URL)[2] == "no_lyric_block"
    assert kapanlagi.parse_song(PAGE.replace("og:title", "og:other"), URL)[2] == "no_artist"


def test_song_ids_and_listings_come_from_the_url():
    assert kapanlagi.song_id(URL) == "penyanyi-rekaan/judul-rekaan"
    assert kapanlagi.song_id(ARTIST) is None
    assert kapanlagi.is_artist_page(ARTIST)
    assert kapanlagi.is_listing(f"{kapanlagi.BASE}/id/a/")
    assert kapanlagi.is_listing(f"{kapanlagi.BASE}/id/a/index7.html")
    assert not kapanlagi.is_listing(f"{kapanlagi.BASE}/en/a/")
    assert not kapanlagi.is_listing(URL)


def test_the_crawl_goes_from_the_index_to_the_artist_and_to_the_song(tmp_path):
    asked: list[str] = []
    index = f'<a href="{ARTIST}">x</a><a href="{kapanlagi.BASE}/en/a/">y</a>'
    artist = f'<a href="{URL}">x</a>'

    def fetch(url: str) -> tuple[int, dict[str, str], bytes]:
        asked.append(url)
        if url.endswith("/robots.txt"):
            return 200, {"Content-Type": "text/plain"}, b"User-agent: *\nDisallow: /search/\n"
        pages = {f"{kapanlagi.BASE}/id/a": index, ARTIST: artist, URL: PAGE}
        return 200, {"Content-Type": "text/html"}, pages.get(url, "<html></html>").encode("utf-8")

    result = site_crawl.collect(
        tmp_path / "data",
        "kapanlagi",
        "IDN",
        fetch=fetch,
        sleep=lambda _seconds: None,
        countries=tmp_path / "countries",
        day="20261129",
    )
    # The song page also links a song of another artist, and the crawl reads that page too.
    assert result["songs_written"] == 1
    assert not any("/en/" in url for url in asked)
    parsed = site_pages.parse_folder(tmp_path / "data", "kapanlagi", result["path"], day="20261130")
    assert parsed["songs_out"] == 1
