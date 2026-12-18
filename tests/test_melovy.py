"""Offline checks for Melovy. The page contents are invented."""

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
        return status, {}, b"<title>CAPTCHA</title>"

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


def test_lists_first_then_resume(tmp_path, monkeypatch):
    ids = iter(f"20261218T00000{i}Z" for i in range(6))
    monkeypatch.setattr(run_records, "new_run_id", lambda now=None: next(ids))
    last = m.SINGLES + "page/2/"
    pages = {
        ROBOTS: "User-agent: *\nCrawl-delay: 4\nDisallow: /skip/",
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
        return (404 if url == A else 200), {}, pages[url].encode()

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
    assert waits == [4] * 4
    assert collect(2)["requests_sent"] == 2
    assert asked == [ROBOTS, A]
    collect(5)
    assert asked == [ROBOTS, B]
    assert (tmp_path / "staging/site_crawl/melovy/status.txt").exists()
