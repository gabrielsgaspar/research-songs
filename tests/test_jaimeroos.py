from songs.stage_00_ingest import jaimeroos


def test_archive_uses_only_performed_text():
    url = "https://jaimeroos.uy/letras/sample/"
    page = (
        "<title>Sample</title>"
        '<article class="letra--letra">'
        "<p>Invented verse<br>Second line</p></article><aside>Page credit</aside>"
    )
    row, credits, reason = jaimeroos.parse_song(page, url)
    assert row is not None and not reason
    assert (row["provider_song_id"], row["song_name"], row["lyrics"]) == (
        "sample",
        "Sample",
        "Invented verse\nSecond line",
    )
    assert credits == [("jaime-roos", "Jaime Roos")]
    assert jaimeroos.song_id("https://example.org/letras/sample/") is None
