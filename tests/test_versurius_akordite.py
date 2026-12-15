"""Check the Versuri.us and Akordite page readers with small invented pages."""

from songs.stage_00_ingest import akordite, seed_file, versurius

SONG_URL = versurius.BASE + "/invented-band-first-song-lyrics"
SONG_PAGE = """
<div id="listwrapperright"><div id="posts-1" class="post"><div class="post_container">
<b><a href="/">Versuri</a> &gt; <a href="https://www.versuri.us/versuri/i/invented-band"
 rel="category tag">Invented Band</a></b>
<div class="post_inside">
<h1 class="post_titlu">Versuri Invented Band &#8211; First Song lyrics</h1>
<div class="single_title"><div class="content-ad"><ins></ins></div><strong>x</strong></div>
<p>Invented line one<br />
Invented line two</p>
<p>Second invented stanza</p><div class="content-ad"><ins></ins></div>
<p>Third invented stanza</p>
</p><div class="clear"></div>
<p>Footer text that is not a lyric</p>
</div></div></div></div>
"""
ARTIST_PAGE = """
<div id="posts-1" class="post">
<a href="https://www.versuri.us/invented-band-first-song-lyrics">First Song</a></div>
<div id="posts-2" class="post">
<a href="https://www.versuri.us/invented-band-second-song-lyrics">Invented Band - Second Song</a>
</div>
<ul><li><a href="https://www.versuri.us/other-band-trending-lyrics">Trending</a></li></ul>
<a class="nextpostslink" rel="next" href="https://www.versuri.us/versuri/i/invented-band/page/2">x</a>
"""
CHORD_URL = akordite.SONG_URL.format(7)
CHORD_PAGE = """
<div id="SongHeader"><h2 style="x">Invented Title </h2><br />
Изпълнител: Invented Singer<br /></div>
<div class="Song"><pre><span class="SongWords">Изпратил: someone</span>
<span class="">[Am]Invented line [E]one,</span>
<span class="SongWords"></span>
<span class="SongWords">Invented line two</span>
</pre></div>
"""


def test_versurius_reads_credit_title_and_lyrics():
    row, credits, reason = versurius.parse_song(SONG_PAGE, SONG_URL)
    assert reason == ""
    assert row is not None
    assert credits == [("invented-band", "Invented Band")]
    assert row["song_name"] == "First Song"
    assert row["lyrics"] == (
        "Invented line one\nInvented line two\n\nSecond invented stanza\n\nThird invented stanza"
    )
    assert row["release_year_raw"] is None


def test_versurius_crawl_follows_posts_and_next_page_only():
    artist = versurius.BASE + "/versuri/i/invented-band"
    assert versurius.is_artist_page(artist)
    assert versurius.song_id(SONG_URL) == "invented-band-first-song"
    assert versurius.crawl_urls(ARTIST_PAGE, artist) == [
        versurius.BASE + "/invented-band-first-song-lyrics",
        versurius.BASE + "/invented-band-second-song-lyrics",
        versurius.BASE + "/versuri/i/invented-band/page/2",
    ]
    assert versurius.crawl_urls(SONG_PAGE, SONG_URL) == []


def test_akordite_drops_chords_and_sender():
    assert akordite.song_id(CHORD_URL) == "7"
    row, credits, reason = akordite.parse_song(CHORD_PAGE, CHORD_URL)
    assert reason == ""
    assert row is not None
    assert credits == [(None, "Invented Singer")]
    assert row["song_name"] == "Invented Title"
    assert row["lyrics"] == "Invented line one,\n\nInvented line two"
    assert akordite.song_id(CHORD_URL + "&key=Am") is None
    assert akordite.crawl_section(CHORD_URL) != akordite.crawl_section(akordite.SONG_URL.format(8))


def test_seed_file_reads_urls_in_order(tmp_path):
    folder = tmp_path / "staging" / "site_crawl" / "invented"
    folder.mkdir(parents=True)
    (folder / "seeds.txt").write_text(
        "# note\nhttps://a.test/1\n\nhttps://a.test/1\nhttps://a.test/2\n", encoding="utf-8"
    )
    assert seed_file.read_seeds("invented", tmp_path) == ("https://a.test/1", "https://a.test/2")
    assert seed_file.read_seeds("none", tmp_path) == ()
