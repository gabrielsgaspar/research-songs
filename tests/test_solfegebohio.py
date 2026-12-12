from songs.stage_00_ingest import solfegebohio as site


def test_song_page_keeps_only_credited_performers_and_lyric_lines():
    url = site.BASE + "/songs/fixture"
    markup = (
        '<a href="/artists/unrelated">Another artist</a>'
        '<h1>Sample title</h1><a href="/artists/demo">Demo &amp; Co</a>'
        "<pre>Invented first line<br/>Invented second line</pre>"
        '<a href="/artists/also-unrelated">A third artist</a>'
    )
    row, credits, reason = site.parse_song(markup, url)
    assert row and not reason and credits == [("demo", "Demo & Co")]
    assert row["lyrics"] == "Invented first line\nInvented second line"
    assert not site.canonicalize("https://example.org/songs/fixture")
    assert site.parse_song(markup, site.BASE + "/songs")[0] is None
