"""Collect, parse and build an invented Besedilo.si song with no network."""

import duckdb
import pytest

from songs.stage_00_ingest import besedilo, dumps, site_crawl, site_pages

SONG = besedilo.BASE + "/invented-band/invented-song"
PAGE = """<div id="ns_single_post_song" class="prispevek">
<h1>Invented &amp; New</h1>
<div class="izvajalec">
<p>Izvajalec: <a href="/avtorji/invented-band">Invented Band</a><br>
Avtor besedila: Invented Writer<br>
Avtor glasbe: Invented Composer</p>
<p>Open the sheet music.</p></div>
<div class="content">
<p>I keep a paper moon in a wooden box.<br>It waits until the clocks have stopped.</p>
<div class="pravice">Vse pravice pripadajo avtorju besedila.</div>
<p>Another page</p></div></div>
"""


def test_selected_besedilo_song_enters_the_dump(tmp_path):
    asked = []

    def fetch(url):
        asked.append(url)
        if url.endswith("/robots.txt"):
            return 200, {"Content-Type": "text/plain"}, b"User-agent: *\nAllow: /\n"
        assert url == SONG
        return 200, {"Content-Type": "text/html"}, PAGE.encode("utf-8")

    data = tmp_path / "data"
    collected = site_crawl.collect(
        data,
        besedilo.SOURCE,
        "SVN",
        seed_urls=[SONG],
        fetch=fetch,
        sleep=lambda _seconds: None,
        countries=tmp_path / "countries",
        day="20261209",
    )
    assert asked == [besedilo.BASE + "/robots.txt", SONG]
    assert collected["songs_written"] == 1
    assert (data / "staging" / "site_crawl" / "besedilo" / "responses").is_dir()
    assert (data / collected["path"] / "_MANIFEST.json").is_file()
    parsed = site_pages.parse_folder(data, besedilo.SOURCE, collected["path"], day="20261210")
    assert parsed["songs_out"] == 1
    built = dumps.build_dump(
        besedilo.SOURCE, data / parsed["path"], parsed["path"], data, day="20261210"
    )
    with duckdb.connect() as connection:
        result = connection.read_parquet(str(data / built["path"] / "songs.parquet"))
        assert result.project("song_name, artist_name, lyrics, year").fetchall() == [
            (
                "Invented & New",
                "Invented Band",
                "I keep a paper moon in a wooden box.\nIt waits until the clocks have stopped.",
                None,
            )
        ]


@pytest.mark.parametrize("path", ["/avtorji/invented-band", "/wp-admin/edit", "/band/song?pdf="])
def test_besedilo_leaves_out_listings_admin_and_pdf_urls(path):
    assert besedilo.song_id(besedilo.BASE + path) is None


@pytest.mark.parametrize("marker", ['id="ns_single_post_song"', 'class="pravice"'])
def test_besedilo_requires_the_lyric_boundaries(marker):
    assert besedilo.parse_song(PAGE.replace(marker, ""), SONG) == (
        None,
        [],
        "no_lyric_block",
    )
