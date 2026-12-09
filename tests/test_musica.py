from songs.stage_00_ingest import musica


def test_song_requires_matching_credit_and_skips_non_lyrics():
    url = "https://www.musica.com/letras.asp?letra=123"
    page = (
        "<title>Example - Letra - Invented artist - Musica.com</title><h1>Example</h1>"
        '<a href="/letras.asp?letras=456">Invented artist</a>'
        '<div id="letra"><p><strong>Example</strong></p><p>First line<br>Second line</p>'
        "<div>Advertisement</div></div>"
    )
    row, artists, reason = musica.parse_song(page, url)
    assert row and not reason and row["lyrics"] == "First line\nSecond line"
    assert artists == [("456", "Invented artist")]
    assert (
        musica.parse_song(page.replace(">Invented artist</a>", ">Other</a>"), url)[2] == "no_artist"
    )
    assert (
        musica.parse_song(page.replace("<h1>Example", "<h1>Example en español"), url)[2]
        == "translation"
    )
