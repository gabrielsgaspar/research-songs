"""The page reader of opmtunes, on an invented page. No test reads real data or the network."""

from songs.stage_00_ingest import opmtunes as site

URL = f"{site.BASE}/songs/x/izmisljeni-bend-izmisljena-kanta.html"
PAGE = """<html><body>
<h1 class="song-title">Izmisljena Kanta</h1>
<p class="song-artist">by <a href="/listi.html#izmisljeni-bend">Izmisljeni Bend</a></p>
<pre class="chord-sheet" id="chordSheet"><span class="section-label">INTRO</span>
   <span class="ch">G</span>-<span class="ch">Am7</span>
  <span class="ch">G</span>        <span class="ch">C</span>
   Una kong invented line
  <span class="ch">D</span>   <span class="ch">C</span> hold
   Ikalawang &amp; invented line
</pre></body></html>"""


def test_a_chord_page_gives_its_lyric_lines_and_the_performer():
    row, artists, reason = site.parse_song(PAGE, URL)
    assert row is not None
    assert reason == ""
    assert artists == [("izmisljeni-bend", "Izmisljeni Bend")]
    assert row["provider_song_id"] == "izmisljeni-bend-izmisljena-kanta"
    assert row["song_name"] == "Izmisljena Kanta"
    assert row["artist_url"] == f"{site.BASE}/listi.html#izmisljeni-bend"
    assert row["lyrics"] == "Una kong invented line\nIkalawang & invented line"
    assert row["release_year_raw"] is None


def test_a_page_with_no_sheet_gives_no_song():
    assert site.parse_song("<html></html>", URL) == (None, [], "no_lyric_block")


def test_only_song_pages_have_an_id():
    assert site.song_id(f"{site.BASE}/lista.html") is None
    assert site.song_id(f"{site.BASE}/json/data-a.json") is None
