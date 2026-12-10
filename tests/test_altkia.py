from songs.stage_00_ingest import altkia


def test_archive_reader_uses_the_lyric_section_only():
    markup = (
        "<title>كلمات اغنية Fixture title - Fixture singer</title><p>Introduction</p>"
        "<h2>كلمات Fixture title</h2><p>Invented line one<br>Invented line two</p>"
        '<p><a href="/related">Related article</a></p>'
        "<h2>Credits</h2><p>Other information</p>"
    )
    row, credits, reason = altkia.parse_song(markup, altkia.BASE + "/lyrics-fixture/")
    assert row and not reason and credits == [(None, "Fixture singer")]
    assert row["song_name"] == "Fixture title"
    assert row["lyrics"] == "Invented line one\nInvented line two"
    assert not altkia.song_id(altkia.BASE + "/lyrics/page/2/")
    assert not altkia.song_id("https://example.org/lyrics-fixture/")


def test_old_article_ends_lyrics_at_the_credit_heading():
    markup = (
        "<title>كلمات اغنية Sample لـ Sample artist</title>"
        "<h2>كلمات Sample</h2><p>An invented line</p>"
        "<h3>Information</h3><p>Producer details</p></article>"
    )
    row, credits, reason = altkia.parse_song(markup, altkia.BASE + "/lyrics-sample/")
    assert row and not reason and credits == [(None, "Sample artist")]
    assert row["lyrics"] == "An invented line"
