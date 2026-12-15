"""The page reader of slolyrics, on invented pages. No test reads real data or the network."""

from songs.stage_00_ingest import slolyrics as site

URL = f"{site.BASE}/izmisljen-bend/izmisljena-pesem/"
SONG = """<html><body><div id="b"><div id="bb"><h1>Izmisljen Bend - Izmisljena Pesem</h1>
<p>Izvajalec besedila pesmi je <a href="izmisljen-bend/">Izmisljen Bend</a>.</p>
<p style="padding:30px 0;">Izmisljen Bend - Izmisljen Album &#40;2001&#41;<br />
[Refren]:<br />
Prva izmisljena vrstica<br />
<br />
Druga izmisljena vrstica<br />
http://example.invalid/x</p></div></div></body></html>"""
ARTIST = """<html><body><div id="a"><a href="drug-bend/pesem/">side</a></div><div id="b">
<a href="izmisljen-bend/pesem-1/">x</a><a href="izmisljen-bend/pesem-2/">y</a>
<a href="izmisljen-bend/">z</a></div></body></html>"""
LETTER = '<div id="b"><a href="izmisljen-bend/">X</a>, <a href="drug-bend/">Y</a></div>'


def test_a_song_page_gives_the_lines_and_no_year():
    row, artists, reason = site.parse_song(SONG, URL)
    assert row is not None
    assert reason == ""
    assert artists == [("izmisljen-bend", "Izmisljen Bend")]
    assert row["song_name"] == "Izmisljena Pesem"
    assert row["provider_song_id"] == "izmisljen-bend/izmisljena-pesem"
    assert row["lyrics"] == "Prva izmisljena vrstica\n\nDruga izmisljena vrstica"
    assert row["release_year_raw"] is None


def test_a_page_with_no_text_gives_no_song():
    assert site.parse_song("<html></html>", URL) == (None, [], "no_lyric_block")


def test_links_follow_the_page_kind():
    letter = site.crawl_urls(LETTER, f"{site.BASE}/izvajalci/i/")
    assert letter == [f"{site.BASE}/izmisljen-bend/", f"{site.BASE}/drug-bend/"]
    artist = site.crawl_urls(ARTIST, f"{site.BASE}/izmisljen-bend/")
    assert artist == [
        f"{site.BASE}/izmisljen-bend/pesem-1/",
        f"{site.BASE}/izmisljen-bend/pesem-2/",
    ]
    assert site.crawl_urls(SONG, URL) == []


def test_ids():
    assert site.song_id(f"{site.BASE}/izvajalci/k/") is None
    assert site.song_id(f"{site.BASE}/izmisljen-bend/") is None
    assert site.is_artist_page(f"{site.BASE}/izmisljen-bend/")
