"""The page reader of pisniua, on invented pages. No test reads real data or the network."""

from songs.stage_00_ingest import pisniua as site

URL = f"{site.BASE}/vymyshlenyi-gurt-vymyshlena-pisnia"
SONG = """<html><body><div class="title">
<a href="vymyshlena-pisnia">Вигаданий Гурт - Вигадана Пісня (слова, текст пісні)</a></div>
<ul class="article-authors"><li>Виконавці:</li>
<li><a href="vymyshlenyi-gurt">Вигаданий Гурт</a><i>,</i></li></ul>
<div class="desc desc-full">[Куплет 1]<br />
Перший вигаданий рядок<br />
Другий вигаданий рядок<br />
<br />
[Приспів]<br />
Третій вигаданий рядок</div></body></html>"""
ARTIST = """<html><body><a class="link article-title" href="vymyshlenyi-gurt-pisnia-1">A</a>
<a class="link article-title" href="vymyshlenyi-gurt-pisnia-2">B</a>
<a href="authors/a">A</a></body></html>"""
LETTER = '<a class="link author-name" href="vymyshlenyi-gurt">X</a><a href="authors/b">B</a>'


def test_a_song_page_gives_its_lines_without_section_marks():
    row, artists, reason = site.parse_song(SONG, URL)
    assert row is not None
    assert reason == ""
    assert artists == [("vymyshlenyi-gurt", "Вигаданий Гурт")]
    assert row["song_name"] == "Вигадана Пісня"
    assert (
        row["lyrics"] == "Перший вигаданий рядок\nДругий вигаданий рядок\n\nТретій вигаданий рядок"
    )
    assert row["release_year_raw"] is None


def test_an_artist_page_is_not_a_song():
    assert site.parse_song(ARTIST, URL) == (None, [], "not_song_page")


def test_links_follow_the_page_kind():
    assert site.crawl_urls(LETTER, f"{site.BASE}/authors/a") == [f"{site.BASE}/vymyshlenyi-gurt"]
    assert len(site.crawl_urls(ARTIST, URL)) == 2
    assert site.crawl_urls(SONG, URL) == []


def test_ids():
    assert site.song_id(f"{site.BASE}/authors/a") is None
    assert site.song_id(URL) == "vymyshlenyi-gurt-vymyshlena-pisnia"
