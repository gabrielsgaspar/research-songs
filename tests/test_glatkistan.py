"""Check the Glatkistan song reader with invented page content."""

from songs.stage_00_ingest import glatkistan

URL = glatkistan.BASE + "/invented-song/"
PAGE = """
<article>
<h1 class="entry-title">Invented Song</h1>
<div class="entry-content">
<p><strong>Invented Song<br>(Lag / texti: Invented Writer)</strong></p>
<p>Flytjandi: Invented Band</p>
<p>First invented line<br>Second invented line</p>
<p>Next invented verse</p>
<p>[Af plötunni Invented Album.]</p>
<div class="sharedaddy"><p>Navigation stays outside the lyrics.</p></div>
</div></article>
"""


def test_reads_only_verses_and_the_performer():
    row, credits, reason = glatkistan.parse_song(PAGE, URL)
    assert reason == ""
    assert row is not None
    assert credits == [(None, "Invented Band")]
    assert row["lyrics"] == "First invented line\nSecond invented line\n\nNext invented verse"
    assert row["album_name"] == "Invented Album"


def test_songwriter_is_not_used_as_the_performer():
    page = PAGE.replace("<p>Flytjandi: Invented Band</p>", "")
    assert glatkistan.parse_song(page, URL) == (None, [], "no_verified_performer")
    row, _, _ = glatkistan.parse_song(
        page, URL, album_artists={("invented album", "invented song"): "Verified Band"}
    )
    assert row is not None
    assert row["artist_name"] == "Verified Band"


def test_explicit_translation_is_held():
    page = PAGE.replace("texti: Invented Writer", "texti: Invented Writer, þýðing")
    assert glatkistan.parse_song(page, URL) == (None, [], "translation")
