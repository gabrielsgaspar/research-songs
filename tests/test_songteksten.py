from songs.stage_00_ingest import songteksten as site


def test_original_song_page_omits_ads_and_publisher_credit():
    url = site.BASE + "/lyric/1/22/my-band/fixture.html"
    markup = (
        f'<a href="{site.BASE}/artist/lyrics/1/my-band.html">My Band</a>'
        "<article><h1>My Band - A title - Part 2</h1><div>Invented first line<br/>"
        '<div id="ASTAGQ_slot"></div>Invented second line</div>'
        '<div class="uk-card">Publisher information</div></article>'
    )
    row, credits, reason = site.parse_song(markup, url)
    assert row and not reason and credits == [("1/my-band", "My Band")]
    assert row["song_name"] == "A title - Part 2"
    assert row["lyrics"] == "Invented first line\nInvented second line"
    assert not site.song_id(url.replace("/lyric/", "/translation/"))
    assert site.parse_song(markup.replace("My Band</a>", "Other</a>"), url)[0] is None


def test_metadata_and_artist_sections():
    url = site.BASE + "/lyric/3/4/sample/title.html"
    html = (
        f'<a href="{site.BASE}/artist/lyrics/3/sample.html">Sample</a>'
        '<article><h1>Sample - Song</h1><p class="uk-article-meta">Editor</p>'
        '<div>Invented line</div><p class="uk-article-meta">Credit: <a>Editor</a></p>'
        '<div class="uk-card">Publisher</div></article>'
    )
    row, _, _ = site.parse_song(html, url)
    assert row and row["lyrics"] == "Invented line"
    assert site.crawl_section(url) == site.crawl_section(url.replace("/4/", "/5/"))
    assert site.crawl_section(url) != site.crawl_section(url.replace("/3/", "/7/"))
