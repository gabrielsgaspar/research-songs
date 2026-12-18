"""Offline checks for Melovy. The page contents are invented."""

import json
from urllib.parse import quote

import pytest

from songs.common import run_records
from songs.stage_00_ingest import melovy as m
from songs.stage_00_ingest import site_crawl as crawl

MAP = m.BASE + "/post-sitemap.xml"
A = m.BASE + "/first/"
B = m.BASE + "/other/"
ROBOTS = m.BASE + "/robots.txt"


def test_sitemap_keeps_persian_and_ignores_images():
    slug = "نَوا‌ و ساز"
    url = m.BASE + "/" + slug + "/"
    encoded = m.BASE + "/" + quote(slug) + "/"
    xml = f""" <urlset xmlns="urn:map"><url><loc>{url}</loc>
    <image><loc>https://example.org/p.jpg</loc></image></url>
    <url><loc>{encoded}</loc></url></urlset>"""
    assert m.crawl_urls(xml, MAP) == [encoded]
    assert m.crawl_urls(xml, m.BASE + "/post_tag-sitemap.xml") == []
    assert m.song_id(url) != m.song_id(url.replace("‌", ""))


@pytest.mark.parametrize("slug", ["a?b", "x%2Fy", "wp-json", "a.mp3", "..", "video.mp4", "a#b"])
def test_unsafe_path(slug):
    assert m.song_id(f"{m.BASE}/{slug}/") is None


def test_limit_required(tmp_path):
    with pytest.raises(crawl.CollectError, match="request-limit"):
        crawl.collect(tmp_path, "melovy", "IRN", fetch=lambda _: pytest.fail("unexpected request"))


@pytest.mark.parametrize("status", [0, 301, 401, 403, 429, 503, 200])
def test_stop(tmp_path, status):
    def fetch(url):
        if url == ROBOTS:
            return 200, {}, b"User-agent: *\nAllow: /"
        assert url == A
        return status, {}, b"<title>CAPTCHA</title>" if status == 200 else b""

    result = crawl.collect(
        tmp_path,
        "melovy",
        "IRN",
        fetch=fetch,
        seed_urls=[A, B],
        request_limit=3,
        countries=tmp_path / "countries",
        sleep=lambda _: None,
    )
    assert result["state"] == "partial"
    assert result["requests_sent"] == 2
    stage = tmp_path / "staging/site_crawl/melovy"
    assert f"\t{status}\t{A}\t" in (stage / "errors.tsv").read_text(encoding="utf-8")
    assert A not in crawl._load_seen(stage)
    assert (tmp_path / result["path"] / "errors.tsv").read_bytes() == (
        stage / "errors.tsv"
    ).read_bytes()
    assert result["songs_left_out"] == {"fetch_failed": 1}


@pytest.mark.parametrize("permanent", [404, 410])
def test_lists_first_then_resume(tmp_path, monkeypatch, permanent):
    ids = iter(f"20261218T00000{i}Z" for i in range(6))
    monkeypatch.setattr(run_records, "new_run_id", lambda now=None: next(ids))
    last = m.SINGLES + "page/2/"
    pages = {
        ROBOTS: "User-agent: *\nCrawl-delay: 7\nDisallow: /skip/",
        m.INDEX: f"<sitemapindex><sitemap><loc>{MAP}</loc></sitemap></sitemapindex>",
        m.SINGLES: f'<a href="{last}" class="page-numbers">2</a>',
        MAP: "<urlset>"
        + "".join(f"<url><loc>{u}</loc></url>" for u in [A, A, m.BASE + "/skip/", B])
        + "</urlset>",
        last: "<html>last</html>",
        A: "missing",
        B: "<html>other</html>",
    }
    asked = []
    waits = []

    def fetch(url):
        asked.append(url)
        return (permanent if url == A else 200), {}, pages[url].encode()

    def collect(cap, limit=None):
        asked.clear()
        return crawl.collect(
            tmp_path,
            "melovy",
            "IRN",
            request_limit=cap,
            song_limit=limit,
            fetch=fetch,
            sleep=waits.append,
            countries=tmp_path / "countries",
        )

    assert collect(8, 0)["state"] == "partial"
    assert asked == [ROBOTS, m.INDEX, m.SINGLES, MAP, last]
    assert waits == [7] * 4
    assert collect(2)["requests_sent"] == 2
    assert asked == [ROBOTS, A]
    collect(5)
    assert asked == [ROBOTS, B]
    collect(5)
    assert asked == [ROBOTS]
    assert (tmp_path / "staging/site_crawl/melovy/status.txt").exists()


def _page(text="<p>واژه یک<br>\nواژه دو</p>", label="", tags=None):
    return f"""<link rel="canonical" href="{A}"><link rel="shortlink" href="{m.BASE}/?p=42">
    <h1>آهنگ ساختگی {label}</h1><div class="date-mi">2019</div>
    <div class="name-faen">
    <h2>دانلود آهنگ اول و دوم به نام ساختگی با لینک مستقیم</h2></div>
    <div class="tanzim">ترانه سرا: سوم</div>
    <div class="matn-a"><h3>متن آهنگ ساختگی اول و دوم</h3>
    <div class="matn-aa">{text}</div></div>
    <div class="dl-link">دانلود</div>
    <div class="tag-si">{tags if tags is not None else _tags()}</div>
    <div id="post-ratings-42"></div>"""


def _tags():
    return f'<a href="{m.BASE}/tag/two/">دوم</a><a href="{m.BASE}/tag/one/">اول</a>'


def test_title_artist_order_and_verse_spacing():
    html = _page("<p>واژه یک<br>\nواژه دو<br><br>نَوا‌ی نو</p><p>سطر <b>بعد</b></p>")
    row, artists, reason = m.parse_song(html, A)
    assert not reason and row
    assert artists == [("one", "اول"), ("two", "دوم")]
    assert row["lyrics"] == "واژه یک\nواژه دو\n\nنَوا‌ی نو\n\nسطر بعد"
    assert row["song_name"] == "ساختگی"
    assert row["song_url"] == A
    assert row["provider_song_id"] == "42"
    assert row["release_year_raw"] is None


def test_group_tag():
    _, artists, _ = m.parse_song(_page(tags=f'<a href="{m.BASE}/tag/band/">اول و دوم</a>'), A)
    assert artists == [("band", "اول و دوم")]


@pytest.mark.parametrize(
    ("html", "reason"),
    [
        (_page(label="بی کلام"), "instrumental"),
        (_page(label="ریمیکس"), "held_version"),
        (_page(label="ترجمه فارسی"), "held_translation"),
        (_page("<p>نمونه<br>Sample</p>"), "held_mixed_languages"),
        (_page("<p>واژه<br>تنظیم: سوم</p>"), "held_annotation"),
        (_page("<p>واژه<br>دانلود</p>"), "held_annotation"),
        (_page("<p>واژه</p><p><img></p>"), "held_possible_excerpt"),
        (_page("<img>"), "held_image_only"),
        (_page(""), "no_lyrics"),
        (_page(tags=""), "held_artist"),
        (_page().replace("post-ratings-42", "post-ratings-43"), "held_post_id"),
        (_page().replace(A, B), "held_canonical"),
        (_page().replace("shortlink", "other"), "parse_post_id"),
        (_page().replace("متن آهنگ", "other"), "held_heading"),
        (_page().replace("matn-aa", "other"), "no_lyric_block"),
    ],
)
def test_reasons(html, reason):
    assert m.parse_song(html, A) == (None, [], reason)


def test_distinct_urls_with_one_post_id(tmp_path):
    from songs.stage_00_ingest import site_pages

    def fetch(url):
        html = "User-agent: *\nAllow: /" if url == ROBOTS else _page().replace(A, url)
        return 200, {}, html.encode()

    result = crawl.collect(
        tmp_path,
        "melovy",
        "IRN",
        fetch=fetch,
        seed_urls=[A, A, B],
        request_limit=3,
        countries=tmp_path / "countries",
        sleep=lambda _: None,
        day="20261218",
    )
    assert result["requests_sent"] == 3
    parsed = site_pages.parse_folder(tmp_path, "melovy", result["path"], day="20261219")
    assert parsed["songs_out"] == 1
    assert parsed["credits_out"] == 2
    assert parsed["left_out_duplicate_url"] == 1


@pytest.mark.parametrize("failure", [ROBOTS, A])
def test_rate_headers_on_refusal(tmp_path, monkeypatch, failure):
    from email.message import Message
    from unittest.mock import MagicMock

    conn = MagicMock()
    monkeypatch.setattr(crawl.http.client, "HTTPSConnection", lambda *a, **kw: conn)
    headers = Message()
    headers["Date"] = "Fri, 18 Dec 2026 14:50:00 GMT"
    headers["retry-after"] = "Fri, 18 Dec 2026 15:50:00 GMT"
    headers["ratelimit-reset"] = "3600"
    headers["x-ratelimit-remaining"] = "0"
    headers["Set-Cookie"] = "private"
    response = conn.getresponse.return_value.__enter__.return_value
    response.status = 429
    response.getheader.side_effect = headers.get
    waits = []

    def fetch(url):
        if url == failure:
            return crawl._single_fetch(url)
        assert url == ROBOTS
        return 200, {"X-RateLimit-Remaining": "1"}, b"User-agent: *\nAllow: /"

    result = crawl.collect(
        tmp_path,
        "melovy",
        "IRN",
        fetch=fetch,
        seed_urls=[A, B],
        request_limit=3,
        countries=tmp_path / "countries",
        sleep=waits.append,
    )
    assert result["state"] == "partial"
    assert waits == ([] if failure == ROBOTS else [5])
    response.read.assert_not_called()
    raw = tmp_path / result["path"]
    contents = (raw / "rate_limits.jsonl").read_text(encoding="utf-8")
    assert "private" not in contents
    events = [json.loads(line) for line in contents.splitlines()]
    assert len(events) == result["requests_sent"]
    assert events[-1]["url"] == failure and events[-1]["status"] == 429
    assert events[-1]["server_date"] == headers["Date"]
    assert events[-1]["headers"] == {
        "Retry-After": headers["retry-after"],
        "RateLimit-Reset": "3600",
        "X-RateLimit-Remaining": "0",
    }
    if failure == A:
        assert events[0]["headers"] == {"X-RateLimit-Remaining": "1"}


@pytest.mark.parametrize("headers", [{"retry-after": "30"}, {"RateLimit-Remaining": "0"}])
def test_wait_signal_on_success_stops_before_next_page(tmp_path, headers):
    def fetch(url):
        assert url == ROBOTS
        return 200, headers, b"User-agent: *\nAllow: /"

    result = crawl.collect(
        tmp_path,
        "melovy",
        "IRN",
        fetch=fetch,
        seed_urls=[A],
        request_limit=2,
        countries=tmp_path / "countries",
        sleep=lambda _: pytest.fail("unexpected wait"),
    )
    assert result["state"] == "partial" and result["requests_sent"] == 1
    assert "rate_limits.jsonl" in result["known_gaps"][0]
