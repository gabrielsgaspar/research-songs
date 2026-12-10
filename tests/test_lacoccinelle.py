from songs.stage_00_ingest import lacoccinelle as site


def test_saved_bilingual_page_separates_original_and_translation():
    markup = (
        '<ol id="breadcrumb"><a href="/22-artist.html"><span>Artist</span></a></ol>'
        '<div id="content33"><h1>Paroles de la chanson «Example» par Artist</h1>'
        '<div class="text col-xs-12"><div class="inner"><p>Editorial note</p>'
        "<p><strong>Invented first line</strong><br><em>Invented translation</em><br>"
        "<strong>Invented second line</strong></p></div></div></div>"
    )
    row, credits, reason = site.parse_song(markup, site.BASE + "/33-example.html")
    assert row and not reason and credits == [("22", "Artist")]
    assert row["lyrics"] == "Invented first line\nInvented second line"
    assert (
        site.parse_song(
            markup.replace("<em>Invented translation</em>", ""), site.BASE + "/33.html"
        )[0]
        is None
    )
    assert site.parse_song(markup, site.BASE + "/44.html")[0] is None


def test_marked_lines_on_an_explicit_original_only_page():
    markup = (
        '<ol id="breadcrumb"><a href="/22-artist.html">Artist</a></ol>'
        '<div id="content33"><h1>Paroles de la chanson «Example» par Artist</h1>'
        '<div class="text col-xs-12"><div class="inner"><p><strong>Invented line one'
        "<br>Invented line two</strong></p></div></div></div>"
    )
    url = site.BASE + "/33.html"
    row, _, _ = site.parse_song(markup, url)
    assert row and row["lyrics"] == "Invented line one\nInvented line two"
    assert site.parse_song(markup.replace("Paroles de", "Paroles et traduction de"), url)[0] is None
    assert site.parse_song(markup.replace("<p>", "<p>Editorial note"), url)[0] is None
