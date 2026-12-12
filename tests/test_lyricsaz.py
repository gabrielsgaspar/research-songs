from songs.stage_00_ingest import lyricsaz


def test_saved_song_requires_consistent_credit_and_marked_lines():
    url = "https://lyrics.az/artist/-/example.html"
    html = (
        f'<link rel="canonical" href="{url}"><title>Artist - Example lyrics | AZ Lyrics.az</title>'
        '<h1><small>Lyrics</small>Example</h1><a href="/artist">Artist</a>'
        '<div class="lyrics"><p>Advertisement<span class="ln">Invented verse one</span>'
        '<br><span class="ln">Invented verse two</span></p></div>'
    )
    song, credits, reason = lyricsaz.parse_song(html, url)
    assert song and not reason and credits == [("artist", "Artist")]
    assert song["lyrics"] == "Invented verse one\nInvented verse two"
    assert lyricsaz.parse_song(html.replace('href="/artist"', 'href="/other"'), url)[0] is None
    assert (
        lyricsaz.parse_song(html.replace('class="lyrics"', 'class="empty-lyrics"'), url)[0] is None
    )
    assert lyricsaz.parse_song(html, url.replace("example", "other"))[0] is None
