"""The page reader of satext, on an invented post. No test reads real data or the network."""

from songs.stage_00_ingest import satext as site

URL = f"{site.BASE}/post/901/slug.html"
PAGE = """<html><body><div class="post_content">
<p>متن آهنگ نام ساختگی</p>
<p>{بخش اول}<br />خط اول ساختگی<br />خط دوم ساختگی</p>
<p>تکست جدیدترین آهنگها در <a href="/">ساتکست</a> مهیا شده است</p></div>
<div class="tags"><a class="cat_post">متن آهنگ</a>
<a class="cat_post">تکست آهنگ خواننده ساختگی به نام آهنگ ساختگی</a></div>
</body></html>"""


def test_a_post_gives_its_lyric_lines_and_the_performer():
    row, artists, reason = site.parse_song(PAGE, URL)
    assert row is not None
    assert reason == ""
    assert artists == [(None, "خواننده ساختگی")]
    assert row["provider_song_id"] == "901"
    assert row["song_name"] == "آهنگ ساختگی"
    assert row["lyrics"] == "خط اول ساختگی\nخط دوم ساختگی"
    assert row["release_year_raw"] is None


def test_a_post_with_no_performer_tag_gives_no_song():
    page = PAGE.replace("به نام", "و")
    assert site.parse_song(page, URL) == (None, [], "no_performer_tag")


def test_only_posts_have_an_id():
    assert site.song_id(f"{site.BASE}/post/901") == "901"
    assert site.song_id(f"{site.BASE}/pages/2") is None
