"""Offline checks for Melovy. The page contents are invented."""

import json
from datetime import UTC, datetime, timedelta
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


class _Clock:
    def __init__(self, tmp_path):
        self.stage = tmp_path / "staging/site_crawl/melovy"
        self.now = datetime(2026, 12, 19, 12, tzinfo=UTC)
        self.waits = []
        self.asked = []

    def sleep(self, seconds):
        if seconds >= 60:
            assert (self.stage / "RUNNING").is_file()
            status = (self.stage / "status.txt").read_text(encoding="utf-8")
            assert "state waiting" in status and "resume_at " in status
            self.waits.append(seconds)
        self.now += timedelta(seconds=seconds)


@pytest.fixture
def clock(tmp_path, monkeypatch):
    counter = _Clock(tmp_path)
    monkeypatch.setattr(crawl, "_now", lambda: counter.now)
    ids = iter(["20261219T120000Z", "20261219T130000Z"])
    monkeypatch.setattr(run_records, "new_run_id", lambda now=None: next(ids))
    return counter


def _auto(tmp_path, clock, answers, *, cap=30, maximum=None, urls=None):
    replies = iter(answers)

    def fetch(url):
        clock.asked.append(url)
        reply = next(replies)
        if callable(reply):
            reply = reply()
        if isinstance(reply, tuple):
            return reply
        if url == ROBOTS:
            return reply, {}, b"User-agent: *\nAllow: /"
        return reply, {}, _page().replace(A, url).encode()

    return crawl.collect(
        tmp_path,
        "melovy",
        "IRN",
        fetch=fetch,
        seed_urls=urls or [A],
        request_limit=cap,
        auto_resume_429=True,
        max_resumes=maximum,
        countries=tmp_path / "countries",
        sleep=clock.sleep,
    )


def test_wait_and_resume_same_post_without_repeating_saved_pages(tmp_path, clock):
    result = _auto(tmp_path, clock, [200, 200, 429, 200, 200], urls=[A, B])
    assert clock.asked == [ROBOTS, A, B, ROBOTS, B]
    assert clock.waits == [1800]
    assert result["requests_sent"] == 5 and result["retries"] == 1
    assert result["songs_written"] == 2 and result["songs_left_out"] == {}
    assert result["state"] == "complete"
    assert len(list((clock.stage / "receipts").glob("*.json"))) == 4
    assert not (clock.stage / "RUNNING").exists()
    (record,) = run_records.read_run_records("IRN", tmp_path / "countries")
    assert record.songs_attempted == 2 and record.requests_sent == 5
    assert "HTTP 429 waits" in record.notes
    assert "resumes 1 of 6" in record.notes
    assert "state finished" in (clock.stage / "status.txt").read_text(encoding="utf-8")


def test_two_close_repeats_stop(tmp_path, clock):
    result = _auto(tmp_path, clock, [200, 429, 200, 429, 200, 429])
    assert result["state"] == "partial"
    assert clock.waits == [1800, 14400]
    assert clock.asked == [ROBOTS, A] * 3
    assert result["requests_sent"] == 6 and result["retries"] == 2
    assert A not in crawl._load_seen(clock.stage)
    assert "30 minutes" in result["known_gaps"][0]
    assert len((clock.stage / "errors.tsv").read_text(encoding="utf-8").splitlines()) == 3


def test_stable_period_resets_wait_but_not_total_budget(tmp_path, clock):
    def stable():
        clock.now += timedelta(minutes=31)
        return 429

    result = _auto(tmp_path, clock, [200, 429, 200, stable, 200, stable], maximum=2)
    assert clock.waits == [1800, 1800]
    assert "2 automatic resumes" in result["known_gaps"][0]
    assert result["retries"] == 2 and result["requests_sent"] == 6


@pytest.mark.parametrize(
    ("value", "seconds"), [("30", 1800), ("10800", 10800), ("Sat, 19 Dec 2026 15:00:05 GMT", 10800)]
)
def test_wait_at_least_retry_after(tmp_path, clock, value, seconds):
    headers = {"retry-after": value, "Date": "Sat, 19 Dec 2026 12:00:05 GMT"}
    result = _auto(tmp_path, clock, [200, (429, headers, b""), 200, 200])
    assert clock.waits == [seconds]
    assert result["state"] == "complete"


def test_new_robots_rules_apply_to_retry_and_later_songs(tmp_path, clock):
    new_rules = b"User-agent: *\nDisallow: /first/\nCrawl-delay: 12"
    result = _auto(tmp_path, clock, [200, 429, (200, {}, new_rules), 200], urls=[A, B])
    assert clock.asked == [ROBOTS, A, ROBOTS, B]
    assert clock.now == datetime(2026, 12, 19, 12, 30, 22, tzinfo=UTC)
    assert result["songs_left_out"] == {"robots_disallowed": 1}


def test_robots_429_is_also_bounded(tmp_path, clock):
    result = _auto(tmp_path, clock, [429, 200, 200])
    assert clock.asked == [ROBOTS, ROBOTS, A]
    assert clock.waits == [1800] and result["state"] == "complete"


@pytest.mark.parametrize("cap", [2, 3, 4])
def test_robots_and_retries_share_the_request_limit(tmp_path, clock, cap):
    result = _auto(tmp_path, clock, [200, 429, 200, 200], cap=cap)
    assert clock.asked == ([ROBOTS, A] if cap < 4 else [ROBOTS, A, ROBOTS, A])
    assert clock.waits == ([] if cap < 4 else [1800])
    assert result["requests_sent"] == len(clock.asked) <= cap
    assert result["state"] == ("complete" if cap == 4 else "partial")


@pytest.mark.parametrize(
    "reply",
    [
        401,
        403,
        301,
        501,
        505,
        (503, {}, b"verify you are human"),
        (503, {"Retry-After": "invalid"}, b""),
        (502, {"RateLimit-Remaining": "0"}, b""),
        0,
        (200, {}, b"CAPTCHA"),
        (429, {}, b"CAPTCHA"),
        (429, {"Retry-After": "not a time"}, b""),
    ],
)
def test_auto_resume_stops_on_refusal_or_unexpected_response(tmp_path, clock, reply):
    result = _auto(tmp_path, clock, [200, reply])
    assert result["state"] == "partial"
    assert not clock.waits and clock.asked == [ROBOTS, A]


@pytest.mark.parametrize("status", [429, 503])
def test_deadline_survives_interrupted_sleep(tmp_path, clock, monkeypatch, status):
    normal_sleep = clock.sleep

    def interrupt(seconds):
        if seconds > 100:
            clock.now += timedelta(hours=1)
            raise KeyboardInterrupt
        normal_sleep(seconds)

    monkeypatch.setattr(clock, "sleep", interrupt)
    with pytest.raises(KeyboardInterrupt):
        _auto(tmp_path, clock, [200, (status, {"Retry-After": "14400"}, b"")])
    assert not (clock.stage / "RUNNING").exists()
    monkeypatch.setattr(clock, "sleep", normal_sleep)

    def check_time():
        assert clock.now == datetime(2026, 12, 19, 16, 0, 5, tzinfo=UTC)
        return 200

    result = _auto(tmp_path, clock, [check_time, 200])
    assert clock.waits == [10800] and result["state"] == "complete"


@pytest.mark.parametrize(
    "options",
    [
        {"max_resumes": 2},
        {"auto_resume_429": True, "max_resumes": 0},
        {"auto_resume_429": True, "max_resumes": 7},
    ],
)
def test_invalid_resume_options_fail_before_a_request(tmp_path, options):
    with pytest.raises(crawl.CollectError, match="max-resumes"):
        crawl.collect(tmp_path, "melovy", "IRN", request_limit=1, **options)
    assert not (tmp_path / "staging").exists()


def test_other_sites_cannot_opt_in(tmp_path):
    with pytest.raises(crawl.CollectError, match="melovy only"):
        crawl.collect(tmp_path, "hopamviet", "VNM", auto_resume_429=True)


def test_default_six_resumes_and_bound(tmp_path, clock):
    def stable():
        clock.now += timedelta(minutes=31)
        return 429

    result = _auto(tmp_path, clock, [200, stable] * 7)
    assert result["retries"] == 6 and result["requests_sent"] == 14
    assert "6 automatic resumes" in result["known_gaps"][0]
    assert clock.waits == [1800] * 6
    (record,) = run_records.read_run_records("IRN", tmp_path / "countries")
    assert "Request limit 20." in record.notes
    status = (clock.stage / "status.txt").read_text(encoding="utf-8")
    assert "state stopped" in status and "queue 1" in status and "resumes_left 0" in status


def test_first_request_honors_previous_collector_log(tmp_path, clock):
    clock.stage.mkdir(parents=True)
    entry = {"utc": "2026-12-19T11:45:00Z", "status": 429, "headers": {}, "url": A}
    (clock.stage / "rate_limits.jsonl").write_text(json.dumps(entry) + "\n", encoding="utf-8")

    def initial():
        assert clock.now == datetime(2026, 12, 19, 12, 15, tzinfo=UTC)
        return 200

    result = _auto(tmp_path, clock, [initial, 200])
    assert result["state"] == "complete" and result["requests_sent"] == 2


def test_no_retrieval_of_saved_urls_on_a_later_invocation(tmp_path, clock):
    result = _auto(tmp_path, clock, [200, 404, 200], urls=[A, B])
    assert result["requests_sent"] == 3
    with pytest.raises(crawl.CollectError, match="no pending"):
        _auto(tmp_path, clock, [], urls=[A, B])
    assert not (clock.stage / "RUNNING").exists()


def test_cli_selects_bounded_melovy_session(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from songs.cli import app

    captured = {}

    def collect(data, source, code, **kw):
        captured.update(kw)
        raise ValueError("checked offline")

    monkeypatch.setenv("SONGS_DATA_ROOT", str(tmp_path))
    monkeypatch.setattr(crawl, "collect", collect)
    result = CliRunner().invoke(
        app,
        [
            "lyrics",
            "collect",
            "melovy",
            "IRN",
            "--delay",
            "5",
            "--request-limit",
            "100",
            "--auto-resume-429",
            "--max-resumes",
            "6",
        ],
    )
    assert "checked offline" in result.output
    assert captured["auto_resume_429"] and captured["max_resumes"] == 6
    assert captured["request_limit"] == 100 and captured["delay"] == 5


@pytest.mark.parametrize("status", [500, 502, 503, 504])
def test_transient_retries_honor_server_delay_and_share_url_limit(tmp_path, clock, status):
    result = _auto(
        tmp_path,
        clock,
        [200, (status, {"retry-after": "120"}, b""), (0, {"X-Timeout": "1"}, b""), 200],
    )
    assert result["state"] == "complete" and result["retries"] == 0
    assert result["songs_left_out"] == {}
    assert clock.asked == [ROBOTS, A, A, A]
    assert clock.waits == [120, 300]
    (record,) = run_records.read_run_records("IRN", tmp_path / "countries")
    assert "Transient retries 2 of 6" in record.notes
    assert record.requests_sent == 4 and record.songs_attempted == 1
    errors = (clock.stage / "errors.tsv").read_text(encoding="utf-8").splitlines()
    assert len(errors) == 2 and errors[-1].endswith(f"0\t{A}\ttimeout")


def test_transport_timeout_is_distinct_from_other_failures(tmp_path, clock, monkeypatch):
    from unittest.mock import MagicMock

    conn = MagicMock()
    monkeypatch.setattr(crawl.http.client, "HTTPSConnection", lambda *a, **kw: conn)
    conn.getresponse.side_effect = TimeoutError
    result = _auto(tmp_path, clock, [200, lambda: crawl._single_fetch(A), 200])
    assert clock.asked == [ROBOTS, A, A] and clock.waits == [60]
    assert result["state"] == "complete"
    conn.close.assert_called_once()


@pytest.mark.parametrize("cap,waits", [(2, []), (3, [60]), (30, [60, 300])])
def test_repeated_transient_stops_without_marking_page_seen(tmp_path, clock, cap, waits):
    result = _auto(tmp_path, clock, [200, 503, 502, 500], cap=cap)
    assert clock.waits == waits
    assert result["requests_sent"] == len(waits) + 2
    assert result["songs_left_out"] == {"fetch_failed": 1}
    assert A not in crawl._load_seen(clock.stage)


def test_transient_limit_includes_robots_and_is_separate_from_429(tmp_path, clock):
    urls = [A, B, m.BASE + "/third/", m.BASE + "/fourth/"]
    result = _auto(
        tmp_path,
        clock,
        [503, 200, 429, 200, 503, 200, 502, 502, 200, 504, 504, 200, 503],
        urls=urls,
    )
    assert clock.waits == [60, 1800, 60, 60, 300, 60, 300]
    assert result["requests_sent"] == 13 and result["retries"] == 1
    assert result["state"] == "partial" and "retry limit" in result["known_gaps"][0]
    assert urls[-1] not in crawl._load_seen(clock.stage)


def test_terminal_times_include_stopping_429(tmp_path, clock, capsys):
    _auto(tmp_path, clock, [200, 429, 200, 429], maximum=1)
    text = capsys.readouterr().out
    assert "HTTP 429 UTC 2026-12-19 12:00:05" in text
    assert "待機中" in text and "再開予定 UTC 2026-12-19 12:30:05" in text
    assert "HTTP 429 UTC 2026-12-19 12:30:15" in text


def test_finish_estimate_excludes_wait_time(tmp_path, clock, capsys):
    urls = [m.BASE + f"/post-{i}/" for i in range(50)]
    result = _auto(tmp_path, clock, [200, 503] + [200] * 50, cap=60, urls=urls)
    assert result["state"] == "complete"
    lines = [line for line in capsys.readouterr().out.splitlines() if "終了予想" in line]
    assert len(lines) == 2
    assert (
        "songs=25 " in lines[0]
        and "UTC 2026-12-19 12:03:10 終了予想 UTC 2026-12-19 12:05:20" in lines[0]
    )
    assert (
        "songs=50 " in lines[1]
        and "UTC 2026-12-19 12:05:15 終了予想 UTC 2026-12-19 12:05:15" in lines[1]
    )


def test_legacy_wait_is_not_shortened(tmp_path, clock):
    clock.stage.mkdir(parents=True)
    entry = {"utc": "2026-12-19T11:45:00Z", "status": 429, "headers": {}, "url": A, "wait_hours": 2}
    (clock.stage / "rate_limits.jsonl").write_text(json.dumps(entry) + "\n", encoding="utf-8")
    result = _auto(tmp_path, clock, [200, 200])
    assert result["state"] == "complete" and clock.waits == [6300]


def test_retry_after_on_last_failure_cannot_extend_retry_budget(tmp_path, clock):
    result = _auto(tmp_path, clock, [200, 503, 503, (503, {"Retry-After": "900"}, b"")])
    assert clock.waits == [60, 300] and "after 2 retries" in result["known_gaps"][0]
    result = _auto(tmp_path, clock, [200, 200])
    assert clock.waits == [60, 300, 900] and result["state"] == "complete"


def test_devotional_credit_must_match_lyric_heading():
    page = _page().replace("دانلود آهنگ اول و دوم به نام", "دانلود مداحی اول و دوم -")
    row, artists, reason = m.parse_song(page, A)
    assert not reason and row and row["song_name"] == "ساختگی"
    assert artists == [("one", "اول"), ("two", "دوم")]
    assert m.parse_song(page.replace(" - ساختگی", " - دیگر"), A)[2] == "held_heading"


def test_band_path_and_credit_keep_source_spelling():
    group = f'<a href="{m.BASE}/bands/example/">آبی ها</a>'
    page = _page(tags=group).replace("اول و دوم", "گروه آبی‌ها")
    row, artists, reason = m.parse_song(page, A)
    assert not reason and row and row["artist_url"] == m.BASE + "/bands/example/"
    assert artists == [("bands/example", "گروه آبی‌ها")]


def test_ambiguous_tag_is_held():
    tags = _tags() + f'<a href="{m.BASE}/bands/another/">اول</a>'
    assert m.parse_song(_page(tags=tags), A)[2] == "held_artist"


def test_artist_without_a_profile_needs_the_headline_too():
    page = _page(tags="").replace("اول و دوم", "نمونه")
    assert m.parse_song(page, A)[2] == "held_artist"
    page = page.replace(" </h1>", " از نمونه</h1>")
    row, artists, reason = m.parse_song(page, A)
    assert not reason and row and row["artist_url"] is None
    assert artists == [(None, "نمونه")]
    assert m.parse_song(page.replace("نمونه", "خواننده ناشناس"), A)[2] == "held_unknown_artist"


def test_use_only_the_original_before_a_translation_heading():
    page = _page("<p>ساختگی یک<br>ساختگی دو</p><h2>ترجمه فارسی</h2><p>Example</p>", label="ترجمه")
    row, _, reason = m.parse_song(page, A)
    assert not reason and row and row["lyrics"] == "ساختگی یک\nساختگی دو"
    assert m.parse_song(page.replace("<h2>ترجمه فارسی</h2>", ""), A)[2] == "held_translation"
    assert m.parse_song(_page("<h2>ترجمه:</h2><p>Example</p>"), A)[2] == "held_translation"


def test_strip_music_dividers_and_standalone_download_labels():
    page = _page("<p>یک<br>───┤ ♩♬♫♪♭ ├───<br>دو<br>دانلود آهنگ ساختگی<br>سه</p>")
    row, _, reason = m.parse_song(page, A)
    assert not reason and row and row["lyrics"] == "یک\n\nدو\n\nسه"
    assert m.parse_song(_page("<p>یک<br>تنظیم قطعه : دو</p>"), A)[2] == "held_annotation"
    assert m.parse_song(_page("<p>یک<br>به زودی منتشر می شود</p>"), A)[2] == "held_annotation"


@pytest.mark.parametrize(
    ("kind", "reason"),
    [
        ("وبلاگ ملووی", "not_song"),
        ("قرائت قرآن صوتی", "not_song"),
        ("آلبوم", "collection"),
        ("بزودی", "held_preview"),
    ],
)
def test_category_exclusions(kind, reason):
    page = _page() + f'<div class="dsate-mi">{kind}</div>'
    assert m.parse_song(page, A)[2] == reason


def test_duplicate_text_needs_the_same_performers(tmp_path):
    parse, _ = m.prepare_parser(tmp_path)
    first = _page()
    second = first.replace(A, B).replace("42", "43").replace("ساختگی", "دیگر")
    assert parse(first, A)[0]
    assert parse(second, B)[2] == "duplicate_performance"
    other = second.replace("/tag/one/", "/tag/other/").replace("اول", "سوم")
    assert parse(other, B)[0]


def test_body_heading_can_mark_a_version_absent_from_the_headline():
    page = (
        _page()
        .replace("به نام ساختگی", "به نام ساختگی ریمیکس")
        .replace("متن آهنگ ساختگی", "متن آهنگ ساختگی ریمیکس")
    )
    assert m.parse_song(page, A)[2] == "held_version"


def test_block_translation_and_verse_labels():
    page = _page("<p>[Chorus]<br>Sample</p><h3>ترجمه فارسی</h3><p>نمونه</p>", label="ترجمه")
    row, _, reason = m.parse_song(page, A)
    assert not reason and row and row["lyrics"] == "Sample"
    assert m.parse_song(_page("<p>Пример<br>نمونه</p>"), A)[2] == "held_mixed_languages"


def test_direct_verse_blocks_preserve_blank_lines():
    page = _page("<div>نمونه یک</div><div>نمونه دو</div>")
    row, _, reason = m.parse_song(page, A)
    assert not reason and row and row["lyrics"] == "نمونه یک\n\nنمونه دو"


def test_full_second_credit_can_identify_an_alias(tmp_path):
    parse, _ = m.prepare_parser(tmp_path)
    page = _page() + "<h4>Download New Music Example - Sample</h4>"
    alias = page.replace("42", "43").replace("اول", "سوم").replace("/tag/one/", "/tag/three/")
    assert parse(page, A)[0]
    assert parse(alias, A)[2] == "duplicate_performance"
    assert parse(alias.replace("Sample", "Another"), A)[0]


def test_audio_post_with_four_lines_is_held_even_without_an_image():
    assert (
        m.parse_song(_page("<p>یک<br>دو<br>سه<br>چهار</p>") + "<audio></audio>", A)[2]
        == "held_possible_excerpt"
    )


def test_comment_after_a_stanza_and_writer_credit_are_not_lyrics():
    page = _page(
        "<p>یک<br>شعر : نمونه<br>دو<br>Songwriters: Example</p>"
        "<p>توضیحات جدید نمونه:</p><p>درباره نمونه</p>"
    )
    row, _, reason = m.parse_song(page, A)
    assert not reason and row and row["lyrics"] == "یک\n\nدو"


def test_inline_translation_is_held_even_with_a_parenthesis():
    page = _page("<p>نمونه<br>(معنی: نمونه دیگر)</p>")
    assert m.parse_song(page, A)[2] == "held_translation"


def test_section_markers_and_music_notes():
    page = _page("<p>[Solo]<br>♪ یک ♬<br>کروس : 2 بار تکرار<br>کورس : دو</p>")
    row, _, reason = m.parse_song(page, A)
    assert not reason and row and row["lyrics"] == "یک\n\nدو"


def test_daily_prayer_is_not_a_song():
    page = _page().replace("ساختگی", "دعای روز یکم ماه رمضان")
    assert m.parse_song(page, A)[2] == "not_song"
