"""Collect one lyric site into a packed raw folder.

The collector is the same for every site that has a page reader. It reads
`robots.txt` first and does not request a page that file disallows. It waits
between requests. A request with no answer, a server error or an empty page is
sent again after each wait of `RETRY_WAITS`. Status 401, 403 or 429 stops the
crawl unless a Melovy run opts into bounded waits after HTTP 429.
Each response is one receipt and one body. At the end the collector packs
those files into `raw/<source>/<YYYYMMDD>/` (`pages-00001.tar.gz`,
`members.parquet` and the manifest). A folder that already has a manifest is
never rewritten. A stopped crawl writes `STOP`, and a later run continues in a
new dated folder: it does not request a URL the earlier folder already stored.

The page reader of the site names `SEEDS`. It names `crawl_urls(html, page_url)`
or `is_listing(url)`. `song_id` decides which pages are songs.
"""

import gzip
import http.client
import json
import os
import re
import socket
import tarfile
import threading
import time
import urllib.error
import urllib.request
from collections import Counter, deque
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from functools import partial
from pathlib import Path
from urllib.parse import parse_qs, quote_from_bytes, unquote_to_bytes, urljoin, urlsplit, urlunsplit

from songs.common import lyric_sources, manifests, paths, run_records, tar_parts
from songs.stage_00_ingest.site_pages import page_links, site_module, site_path

USER_AGENT = "research-songs-collector/1.0 (academic research project on song lyrics)"
MIN_DELAY_SECONDS = 2.0
TIMEOUT_SECONDS = 30
STOP_STATUSES = (401, 403, 429)
MAX_ERRORS_IN_A_ROW = 3
RETRY_WAITS = (60, 300, 900)
STOP_FILE = "STOP"
ROUTE = "live"
SOURCES = (
    "aama",
    "akordite",
    "afghansonglyrics",
    "akkordlar",
    "besedilo",
    "gitimala",
    "glatkistan",
    "hopamviet",
    "kapanlagi",
    "loibaihat",
    "lyricslk",
    "melovy",
    "musiburma",
    "musica",
    "oldsonghome",
    "paroles2chansons",
    "parolesnet",
    "pesninet",
    "pisniua",
    "slolyrics",
    "solfegebohio",
    "songteksten",
    "tekstpesnionline",
    "versurius",
)
PAGE_CAP = 5_000
OFFSET_CAP = 20_000
_NEXT_HREF = re.compile(r"""(?:rel="next"[^>]*href="([^"]+)"|href="([^"]+)"[^>]*rel="next")""")
_LOC = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>")

Fetch = Callable[[str], tuple[int, dict[str, str], bytes]]


class CollectError(ValueError):
    """The collection cannot start."""


class _Stop(Exception):
    """The crawl ends now. The text is the cause."""


class _RequestLimit(_Stop):
    """The next request would exceed the limit for this run."""


def request_url(url: str) -> str:
    """Return `url` with its path percent-encoded. Slashes stay slashes."""
    parts = urlsplit(url)
    path = quote_from_bytes(unquote_to_bytes(parts.path), safe="/")
    return urlunsplit((parts.scheme, parts.netloc, path, parts.query, parts.fragment))


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect would send an extra request outside the session's count."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _http_fetch(url: str, *, follow_redirects: bool = True) -> tuple[int, dict[str, str], bytes]:
    socket.setdefaulttimeout(TIMEOUT_SECONDS)
    try:
        request = urllib.request.Request(request_url(url), headers={"User-Agent": USER_AGENT})
    except UnicodeError:
        return 400, {}, b""
    try:
        send = urllib.request.urlopen
        if not follow_redirects:
            send = urllib.request.build_opener(_NoRedirect()).open
        with send(request, timeout=TIMEOUT_SECONDS) as response:
            kind = response.headers.get("Content-Type", "")
            return response.status, {"Content-Type": kind}, response.read()
    except UnicodeError:
        return 400, {}, b""
    except urllib.error.HTTPError as error:
        kind = error.headers.get("Content-Type", "") if error.headers else ""
        payload = error.read() if error.fp else b""
        return error.code, {"Content-Type": kind}, payload
    except OSError, http.client.HTTPException:
        return 0, {"X-Timeout": "1"}, b""


def http_fetch(url: str, *, follow_redirects: bool = True) -> tuple[int, dict[str, str], bytes]:
    """Send one GET. Return the status, a content-type header and the body.

    Status 0 means no answer. The body is the bytes the site sent. A path that
    `urllib` cannot send is a failed request, not a reason to stop the crawl.
    A request that is still open after the timeout returns status 0 as well.
    """
    box: dict = {}

    def run() -> None:
        box["result"] = _http_fetch(url, follow_redirects=follow_redirects)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    thread.join(TIMEOUT_SECONDS + 5)
    if thread.is_alive():
        return 0, {"X-Timeout": "1"}, b""
    return box.get("result", (0, {}, b""))


def _text(body: bytes) -> str:
    try:
        return body.decode("utf-8-sig")
    except UnicodeDecodeError:
        return body.decode("utf-8", errors="replace")


def _query_number(url: str, name: str) -> int | None:
    raw = parse_qs(urlsplit(url).query).get(name, [None])[0]
    return int(raw) if raw and raw.isdigit() else None


def _accept(site, url: str) -> str | None:
    """Return a canonical URL on the site that the crawl wants, or None."""
    if hasattr(site, "canonicalize"):
        return site.canonicalize(url)
    absolute = urljoin(site.BASE + "/", url)
    path = site_path(site.BASE, absolute)
    if path is None:
        return None
    for prefix in getattr(site, "SKIP_PREFIXES", ()):
        if path.startswith(prefix):
            return None
    kept = []
    query = parse_qs(urlsplit(absolute).query)
    page = _query_number(absolute, "page")
    offset = _query_number(absolute, "offset")
    letter = query.get("letter", [None])[0]
    if letter and re.fullmatch(r"[0-9A-Za-z-]{1,8}", letter):
        kept.append(f"letter={letter}")
    if page not in (None, 0, 1):
        kept.append(f"page={page}")
    if offset not in (None, 0):
        kept.append(f"offset={offset}")
    base = urlsplit(site.BASE)
    canon = urlunsplit((base.scheme, base.netloc, "/" if path == "/" else path, "&".join(kept), ""))
    for candidate in (canon, canon + "/"):
        if site.song_id(candidate) or site.is_listing(candidate):
            return candidate
    return None


def _linked(site, html: str, page_url: str) -> list[str]:
    """Return the song and listing URLs a page links to."""
    if hasattr(site, "crawl_urls"):
        try:
            return [url for url in site.crawl_urls(html, page_url) if url]
        except ValueError as error:
            if getattr(site, "REQUIRE_REQUEST_LIMIT", False):
                raise _Stop(str(error)) from error
            raise
    found: list[str] = []
    seen: set[str] = set()

    def add(href: str) -> None:
        canon = _accept(site, urljoin(page_url, href))
        if canon and canon not in seen:
            seen.add(canon)
            found.append(canon)

    for href, _text in page_links(html):
        add(href)
    for match in _NEXT_HREF.finditer(html):
        add(match.group(1) or match.group(2))
    for loc in _LOC.findall(html):
        add(loc)
    current = _accept(site, page_url) or ""
    on_first = _query_number(current, "page") in (None, 1) and _query_number(current, "offset") in (
        None,
        0,
    )
    if not on_first:
        return found
    pages: dict[str, int] = {}
    offsets: dict[str, list[int]] = {}
    for url in list(found):
        bare = urlunsplit(urlsplit(url)._replace(query="", fragment=""))
        page = _query_number(url, "page")
        offset = _query_number(url, "offset")
        if page:
            pages[bare] = max(pages.get(bare, 0), page)
        if offset:
            offsets.setdefault(bare, []).append(offset)
    for bare, last in pages.items():
        if 1 < last <= PAGE_CAP and site.is_listing(bare):
            for number in range(2, last + 1):
                add(f"{bare}?page={number}")
    for bare, values in offsets.items():
        step, end = min(values), max(values)
        if step and end // step <= OFFSET_CAP and site.is_listing(bare):
            for offset in range(step, end + 1, step):
                add(f"{bare}?offset={offset}")
    return found


def _seeds(site) -> list[str]:
    found = []
    for seed in site.SEEDS:
        url = seed if seed.startswith("http") else urljoin(site.BASE + "/", seed)
        canon = _accept(site, url) or url
        if canon not in found:
            found.append(canon)
    return found


class _Session:
    """One run: robots first, a wait between requests, a stop when the site refuses."""

    def __init__(
        self,
        fetch: Fetch,
        sleep: Callable[[float], None],
        delay: float,
        request_limit: int | None = None,
    ) -> None:
        self.fetch, self.sleep, self.delay = fetch, sleep, delay
        self.request_limit = request_limit
        self.requests = self.errors = self.errors_in_a_row = self.robots_disallowed = 0
        self.retries = 0
        self.robots_ready = False
        self._robots_url = ""

    def _send(self, url: str) -> tuple[int, dict[str, str], bytes]:
        waits = iter(RETRY_WAITS)
        wait = None
        while True:
            if self.request_limit is not None and self.requests >= self.request_limit:
                raise _RequestLimit(f"the run reached the request limit of {self.request_limit}")
            if wait is not None:
                self.retries += 1
                self.sleep(wait)
            if self.requests:
                self.sleep(self.delay)
            self.requests += 1
            try:
                status, headers, body = self.fetch(url)
            except UnicodeError:
                return 400, {}, b""
            self.requests += int(headers.get("X-Redirect-Requests", "0"))
            if self.request_limit is not None:
                if 300 <= status < 400:
                    raise _Stop(f"the site redirected the request with HTTP {status}")
                if b"challenge-form" in body or b"cf-chl-" in body:
                    raise _Stop("the site returned an access challenge")
            if headers.get("X-Timeout"):
                return status, headers, body
            empty = status == 200 and not body.strip()
            passing = status == 0 or status >= 500 or empty
            wait = next(waits, None) if passing else None
            if wait is None:
                return status, headers, body

    def read_robots(self, site, fetch_robots: Callable[[str, bytes], None]) -> None:
        from urllib.robotparser import RobotFileParser

        self.robots = RobotFileParser()
        self._robots_url = site.BASE + "/robots.txt"
        status, _headers, body = self._send(self._robots_url)
        self.robots_ready = True
        if status == 200 and body.strip():
            self.robots.parse(_text(body).splitlines())
            self.delay = max(self.delay, float(self.robots.crawl_delay(USER_AGENT) or 0))
            fetch_robots(self._robots_url, body)
        elif status in STOP_STATUSES:
            raise _Stop(f"the site answered with HTTP {status}")
        elif 400 <= status < 500:
            self.robots.allow_all = True
        else:
            raise _Stop(f"robots.txt was not read (status {status})")

    def allowed(self, url: str) -> bool:
        return bool(self.robots.can_fetch(USER_AGENT, url))

    def get(self, url: str) -> tuple[int, dict[str, str], bytes, str]:
        """Return status, headers, body and '' or a reason the page was not read."""
        if not self.allowed(url):
            self.robots_disallowed += 1
            return 0, {}, b"", "robots_disallowed"
        status, headers, body = self._send(url)
        if status in STOP_STATUSES:
            raise _Stop(f"the site answered with HTTP {status}")
        if status != 200 or not body.strip():
            self.errors += 1
            return status, headers, body, "http_error"
        self.errors_in_a_row = 0
        return status, headers, body, ""


_LIMIT_HEADERS = (
    "Retry-After",
    "RateLimit",
    "RateLimit-Policy",
    "RateLimit-Limit",
    "RateLimit-Remaining",
    "RateLimit-Reset",
    "X-RateLimit-Limit",
    "X-RateLimit-Remaining",
    "X-RateLimit-Reset",
)


_TRANSIENT_STATUSES = (500, 502, 503, 504)
_TRANSIENT_WAITS = (60, 300)
_MAX_TRANSIENT_RETRIES = 6


def _single_fetch(url: str) -> tuple[int, dict[str, str], bytes]:
    """Send one request without following redirects or reading media files."""
    parts = urlsplit(url)
    conn = http.client.HTTPSConnection(parts.netloc, timeout=TIMEOUT_SECONDS)
    status = 0
    headers = {}
    try:
        conn.request("GET", parts.path, headers={"User-Agent": USER_AGENT})
        with conn.getresponse() as response:
            status = response.status
            kind = response.getheader("Content-Type", "") or ""
            headers = {"Content-Type": kind}
            for name in ("Date", *_LIMIT_HEADERS):
                if (value := response.getheader(name)) is not None:
                    headers[name] = value
            if status not in (
                200,
                404,
                410,
                429,
                *_TRANSIENT_STATUSES,
            ) or not kind.lower().startswith(
                ("text/html", "text/plain", "text/xml", "application/xml")
            ):
                return response.status, headers, b""
            size = response.length
            body = response.read(8_000_001)
            if size is not None and len(body) < size:
                return status, {**headers, "X-Incomplete": "1"}, b""
            return status, headers, body
    except TimeoutError:
        return status, {**headers, "X-Timeout": "1"}, b""
    except OSError, http.client.HTTPException:
        return status, {**headers, "X-Incomplete": "1"}, b""
    finally:
        conn.close()


class _RateLimit(_Stop):
    def __init__(self, event: dict):
        super().__init__("HTTP 429")
        self.event = event


def _now() -> datetime:
    return datetime.now(UTC)


def _retry_deadline(event: dict) -> datetime:
    """Use the later of the local wait and the server's Retry-After time."""
    received = datetime.fromisoformat(event["utc"])
    if "wait_hours" in event:
        minimum = received + timedelta(hours=event["wait_hours"])
    else:
        minimum = received + timedelta(seconds=event.get("wait_seconds", 1800))
    value = event["headers"].get("Retry-After")
    if value is None:
        return minimum
    try:
        if re.fullmatch(r"[0-9]+", value.strip()):
            return max(minimum, received + timedelta(seconds=int(value)))
        target = parsedate_to_datetime(value)
        if target.tzinfo is None:
            target = target.replace(tzinfo=UTC)
        if event.get("server_date"):
            server = parsedate_to_datetime(event["server_date"])
            minimum = max(minimum, received + (target - server))
        return max(minimum, target.astimezone(UTC))
    except (ValueError, TypeError, OverflowError) as error:
        raise _Stop("invalid Retry-After or Date") from error


class _MelovySession(_Session):
    """Count each request and enforce a shared limit across waits and retries."""

    def __init__(self, fetch, sleep, delay, limit: int, staging: Path, site, max_resumes: int):
        super().__init__(fetch, sleep, delay)
        self.limit = limit
        self.site = site
        self.staging = staging
        self.pause = False
        self.max_resumes = max_resumes
        self.started_at = _now()
        self.waited = timedelta()
        self.transient_attempts: Counter[str] = Counter()
        self.transient_retries = 0
        self.short_repeats = 0
        self.resumed_at: datetime | None = None
        self.waits: list[str] = []
        self.last_429 = self.resume_at = ""
        self.remaining = self.fetched = 0

    def timing(self, fetched: int, remaining: int) -> str:
        now = _now()
        current = f"UTC {now:%Y-%m-%d %H:%M:%S}"
        if not fetched:
            return current
        active = now - self.started_at - self.waited
        seconds = max(self.delay, active.total_seconds() / fetched)
        start = datetime.fromisoformat(self.resume_at) if self.resume_at else now
        finish = start + timedelta(seconds=seconds * remaining)
        return f"{current} 終了予想 UTC {finish:%Y-%m-%d %H:%M:%S}"

    def progress(self, state: str, note: str = "") -> None:
        message = (
            f"state {state}\nrequests {self.requests}\nsongs {self.fetched}\n"
            f"queue {self.remaining}\nresumes {self.retries}\n"
            f"resumes_left {self.max_resumes - self.retries}\n"
            f"transient_retries {self.transient_retries}\n"
            f"{self.timing(self.fetched, self.remaining)}\n{note}\n"
        )
        if self.last_429:
            message += f"last_429 {self.last_429}\n"
        if self.resume_at:
            message += f"resume_at {self.resume_at}\n"
        temp = self.staging / "status.tmp"
        temp.write_text(message, encoding="utf-8", newline="\n")
        temp.replace(self.staging / "status.txt")

    def _sleep_until(self, event: dict, deadline: datetime, reason: str) -> None:
        start = _now()
        if deadline <= start:
            return
        if not self.max_resumes:
            raise _Stop(f"{reason} wait until {deadline.isoformat()}")
        self.resume_at = deadline.isoformat()
        self.progress("waiting", f"reason {reason}\nurl {event['url']}")
        print(
            f"{reason} 待機中 UTC {start:%Y-%m-%d %H:%M:%S} "
            f"再開予定 UTC {deadline:%Y-%m-%d %H:%M:%S}",
            flush=True,
        )
        self.sleep((deadline - start).total_seconds())
        self.waited += _now() - start
        self.resume_at = ""
        self.pause = False

    def _wait(self, event: dict, *, startup: bool = False) -> None:
        """Wait without polling. A fresh process also observes an unfinished wait."""
        self.last_429 = event["utc"]
        deadline = _retry_deadline(event)
        if startup and deadline <= _now():
            return
        if not startup:
            if self.short_repeats >= 2:
                raise _Stop("HTTP 429 twice within 30 minutes of resuming")
            if self.retries >= self.max_resumes:
                raise _Stop(f"HTTP 429 after {self.retries} automatic resumes")
            needed = 1 if event["url"] == self._robots_url else 2
            if self.limit - self.requests < needed:
                raise _Stop(f"request limit of {self.limit} leaves no retry after HTTP 429")
        else:
            self.short_repeats = int(
                event.get("wait_seconds") == 14400 or event.get("wait_hours") == 4
            )
        self.waits.append(f"{self.last_429} until {deadline.isoformat()}")
        self._sleep_until(event, deadline, "HTTP 429")
        if not startup:
            self.retries += 1
        self.resumed_at = _now()
        self.progress("running", f"url {self.site.BASE}/robots.txt")
        print(f"Checking robots.txt after HTTP 429. Resumes {self.retries}.", flush=True)

    def read_robots(self, site, fetch_robots: Callable[[str, bytes], None]) -> None:
        self.save_robots = fetch_robots
        log = self.staging / "rate_limits.jsonl"
        if not self.requests and log.exists():
            with log.open(encoding="utf-8") as stream:
                tail = deque(stream, maxlen=1)
            if tail:
                event = json.loads(tail[0])
                if event["status"] == 429 and (
                    self.max_resumes or "wait_hours" in event or "wait_seconds" in event
                ):
                    self._wait(event, startup=True)
                elif "wait_seconds" in event:
                    self._sleep_until(event, _retry_deadline(event), event["reason"])
        while True:
            try:
                super().read_robots(site, fetch_robots)
                return
            except _RateLimit as error:
                self._wait(error.event)

    def get(self, url: str) -> tuple[int, dict[str, str], bytes, str]:
        while True:
            try:
                return super().get(url)
            except _RateLimit as error:
                self._wait(error.event)
                self.read_robots(self.site, self.save_robots)
                self.progress("running", f"url {url}")

    def _record_limits(self, url: str, status: int, headers: dict[str, str], problem: str) -> dict:
        """Keep only timing and quota headers, including on refused requests."""
        lower = {key.lower(): value for key, value in headers.items()}
        limits = {k: lower[k.lower()] for k in _LIMIT_HEADERS if k.lower() in lower}
        now = _now()
        entry = {
            "utc": now.isoformat(),
            "url": url,
            "status": status,
            "server_date": lower.get("date"),
            "headers": limits,
        }
        if self.max_resumes and problem == "HTTP 429":
            if self.resumed_at and now - self.resumed_at <= timedelta(minutes=30):
                self.short_repeats += 1
            else:
                self.short_repeats = 0
            entry["wait_seconds"] = 14400 if self.short_repeats else 1800
        elif self.max_resumes and (
            problem == "timeout" or (status in _TRANSIENT_STATUSES and problem == f"HTTP {status}")
        ):
            attempt = self.transient_attempts[url]
            if attempt < len(_TRANSIENT_WAITS):
                entry.update(wait_seconds=_TRANSIENT_WAITS[attempt], reason=problem)
            elif "Retry-After" in limits:
                entry.update(wait_seconds=0, reason=problem)
        with (self.staging / "rate_limits.jsonl").open("a", encoding="utf-8") as log:
            log.write(json.dumps(entry, ensure_ascii=False) + "\n")
        self.quota_empty = any(
            limits.get(k, "").strip() == "0"
            for k in ("RateLimit-Remaining", "X-RateLimit-Remaining")
        )
        self.pause = "Retry-After" in limits or self.quota_empty
        if status == 429:
            self.last_429 = entry["utc"]
            print(f"HTTP 429 UTC {now:%Y-%m-%d %H:%M:%S}", flush=True)
        if self.requests <= 2 or status != 200 or self.pause:
            print(f"HTTP {status} rate limit headers {json.dumps(limits)}", flush=True)
        return entry

    def _send(self, url: str) -> tuple[int, dict[str, str], bytes]:
        while True:
            status, headers, body, problem = self._attempt(url)
            event = self._record_limits(url, status, headers, problem)
            if not problem:
                return status, headers, body
            with (self.staging / "errors.tsv").open("a", encoding="utf-8") as out:
                out.write(f"{event['utc']}\t{status}\t{url}\t{problem}\n")
            if status in (404, 410) and problem == f"HTTP {status}" and self.site.song_id(url):
                return status, headers, body
            if status == 429 and "wait_seconds" in event:
                raise _RateLimit(event)
            if self.transient_attempts[url] >= len(_TRANSIENT_WAITS):
                raise _Stop(f"{problem} after {len(_TRANSIENT_WAITS)} retries on this URL")
            if "wait_seconds" not in event:
                raise _Stop(problem)
            if self.quota_empty:
                raise _Stop("review the server quota in rate_limits.jsonl")
            if self.requests >= self.limit:
                raise _Stop(f"{problem} at the request limit of {self.limit}")
            if self.transient_retries >= _MAX_TRANSIENT_RETRIES:
                raise _Stop(f"{problem} at the retry limit of {_MAX_TRANSIENT_RETRIES}")
            self._sleep_until(event, _retry_deadline(event), problem)
            self.transient_attempts[url] += 1
            self.transient_retries += 1
            self.progress("running", f"url {url}")

    def _attempt(self, url: str) -> tuple[int, dict[str, str], bytes, str]:
        if self.pause:
            raise _Stop("review the server wait or quota in rate_limits.jsonl")
        if self.requests >= self.limit:
            raise _Stop(f"request limit of {self.limit}")
        if self.requests:
            self.sleep(self.delay)
        self.requests += 1
        status, headers, body = self.fetch(url)
        problem = ""
        if re.search(
            rb"captcha|cf-chl-|challenge-platform|challenge-form"
            rb"|<title>\s*(?:just a moment|access denied)|verify you are human"
            rb"|http-equiv=[\"']?refresh",
            body,
            re.I,
        ):
            problem = "access challenge or redirect"
        elif status in (0, 200, *_TRANSIENT_STATUSES) and headers.get("X-Timeout"):
            problem = "timeout"
        elif headers.get("X-Incomplete") or headers.get("X-Timeout") or len(body) > 8_000_000:
            problem = "incomplete or oversized response"
        elif status != 200:
            problem = f"HTTP {status}" if status else "connection failure"
        elif not body.strip():
            problem = "empty or non-text response"
        elif url == self._robots_url and not re.search(rb"(?im)^\s*user-agent\s*:", body):
            problem = "unexpected robots.txt"
        elif url == self._robots_url:
            for delay in re.findall(rb"(?im)^\s*crawl-delay\s*:\s*(\d+(?:\.\d+)?)", body):
                self.delay = max(self.delay, float(delay))
        return status, headers, body, problem


def _alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def _lock(staging: Path) -> None:
    path = staging / "RUNNING"
    staging.mkdir(parents=True, exist_ok=True)
    if path.is_file():
        pid = int(path.read_text(encoding="utf-8").strip() or "0")
        if _alive(pid):
            raise CollectError(f"a crawl of this source is already running (process {pid})")
        path.unlink()
    path.write_text(str(os.getpid()) + "\n", encoding="utf-8", newline="\n")


def _unlock(staging: Path) -> None:
    path = staging / "RUNNING"
    if path.is_file():
        path.unlink()


def _replay(staging: Path, site, seen: set[str], queue: deque[str], queued: set[str]) -> None:
    """Add links from listing pages already saved, so a later run can continue."""
    folder = staging / "receipts"
    if not folder.is_dir():
        return
    for path in sorted(folder.glob("*.json")):
        receipt = json.loads(path.read_text(encoding="utf-8"))
        url = receipt.get("url") or ""
        if url not in seen or (getattr(site, "LISTINGS_FIRST", False) and site.song_id(url)):
            continue
        body = staging / "responses" / f"{receipt.get('receipt_id', '')}.body.gz"
        if not body.is_file():
            continue
        html = _text(gzip.decompress(body.read_bytes()))
        for link in _linked(site, html, url):
            if link not in queued:
                queued.add(link)
                if site.song_id(link) and not getattr(site, "LISTINGS_FIRST", False):
                    queue.appendleft(link)
                else:
                    queue.append(link)


def _load_seen(staging: Path) -> set[str]:
    path = staging / "seen.txt"
    if not path.is_file():
        return set()
    return {line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()}


def _urls_in_tar(path: Path) -> set[str]:
    """Return the page URLs stored in one packed raw part."""
    found: set[str] = set()
    try:
        with tarfile.open(path, "r:gz", encoding="utf-8") as archive:
            for member in archive:
                name = member.name.replace("\\", "/")
                receipt_name = f"/{name}"
                if not member.isfile() or "/receipts/" not in receipt_name:
                    continue
                if not name.endswith(".json"):
                    continue
                handle = archive.extractfile(member)
                if handle is None:
                    continue
                receipt = json.loads(handle.read().decode("utf-8"))
                url = receipt.get("url") or ""
                if url:
                    found.add(url)
    except OSError, tarfile.TarError, json.JSONDecodeError, UnicodeError:
        return found
    return found


def _stored_urls(data: Path, source: str, staging: Path) -> set[str]:
    """Return every page URL already stored for this source.

    A later run does not request these. They may be in the staging folder, or in
    any dated raw folder. A dated folder that already has a manifest is never
    rewritten; the new pages go to a new dated folder.
    """
    found = _load_seen(staging)
    receipts = staging / "receipts"
    if receipts.is_dir():
        for path in receipts.glob("*.json"):
            try:
                receipt = json.loads(path.read_text(encoding="utf-8"))
            except OSError, json.JSONDecodeError, UnicodeError:
                continue
            url = receipt.get("url") or ""
            if url:
                found.add(url)
    root = data / "raw" / source
    if root.is_dir():
        for folder in root.iterdir():
            if folder.is_dir():
                for tar_path in folder.glob("pages-*.tar.gz"):
                    found.update(_urls_in_tar(tar_path))
    return found


def _append_seen(staging: Path, url: str) -> None:
    with (staging / "seen.txt").open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(url + "\n")


def _next_id(staging: Path) -> int:
    path = staging / "next_id.txt"
    if path.is_file() and path.read_text(encoding="utf-8").strip().isdigit():
        return int(path.read_text(encoding="utf-8").strip())
    return 1


def _store_id(staging: Path, number: int) -> None:
    (staging / "next_id.txt").write_text(str(number) + "\n", encoding="utf-8", newline="\n")


def _save_page(
    staging: Path,
    number: int,
    url: str,
    status: int,
    headers: dict[str, str],
    body: bytes,
    error: str,
) -> None:
    key = f"{number:08d}"
    receipt = {
        "receipt_id": key,
        "url": url,
        "http_status": status,
        "error": error,
        "content_type": headers.get("Content-Type", ""),
        "response_headers": {"Content-Type": headers.get("Content-Type", "")},
        "started_at_utc": run_records.utc_now(),
        "fetched_at_utc": run_records.utc_now(),
    }
    receipt_path = staging / "receipts" / f"{key}.json"
    body_path = staging / "responses" / f"{key}.body.gz"
    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    body_path.parent.mkdir(parents=True, exist_ok=True)
    receipt_path.write_text(
        json.dumps(receipt, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    body_path.write_bytes(gzip.compress(body))


def _destination(data: Path, source: str, day: str | None, *, move_forward: bool) -> Path:
    if day is not None:
        folder = paths.raw_dir(data, source, day)
        if folder.exists():
            raise FileExistsError(
                f"{paths.data_relative(data, folder)} exists; raw data is never written over"
            )
        return folder
    today = datetime.now(UTC).date()
    folder = paths.raw_dir(data, source, today)
    if not folder.exists():
        return folder
    if not move_forward:
        raise FileExistsError(
            f"{paths.data_relative(data, folder)} exists; raw data is never written over"
        )
    while folder.exists():
        today += timedelta(days=1)
        folder = paths.raw_dir(data, source, today)
    return folder


def _pack(data: Path, staging: Path, folder: Path, site, stopped: str, counts: dict) -> str | None:
    receipts = staging / "receipts"
    has_pages = receipts.is_dir() and any(receipts.glob("*.json"))
    if not has_pages and not stopped:
        return None
    folder.mkdir(parents=True)
    if site.SOURCE == "melovy":
        for name in ("errors.tsv", "rate_limits.jsonl"):
            if (staging / name).is_file():
                (folder / name).write_bytes((staging / name).read_bytes())
    if not has_pages:
        (folder / STOP_FILE).write_text(stopped + "\n", encoding="utf-8", newline="\n")
        manifests.write_manifest(
            data,
            folder,
            "raw",
            source=site.SOURCE,
            origin={"url": site.BASE, "retrieved_utc": run_records.utc_now(), "license": None},
            counts=counts,
            notes=stopped,
        )
        return paths.data_relative(data, folder)
    work = staging / "work"
    parts = []
    for part in tar_parts.pack(staging, work, folders=("receipts", "responses")):
        part.path.replace(folder / part.name)
        parts.append(part)
    tar_parts.write_members(work, folder)
    if stopped:
        (folder / STOP_FILE).write_text(stopped + "\n", encoding="utf-8", newline="\n")
    manifests.write_manifest(
        data,
        folder,
        "raw",
        source=site.SOURCE,
        origin={"url": site.BASE, "retrieved_utc": run_records.utc_now(), "license": None},
        counts=counts,
        notes=f"Collected page by page. {stopped}".strip(),
    )
    return paths.data_relative(data, folder)


def _outcome(site, url: str, html: str, counts: Counter) -> None:
    if site.song_id(url) is None:
        counts["listings"] += 1
        return
    counts["songs_fetched"] += 1
    try:
        row, _artists, reason = site.parse_song(html, url)
    except Exception:
        counts["parse_error"] += 1
        return
    if row is None:
        counts[reason or "no_row"] += 1
    else:
        counts["songs_parsed"] += 1


def collect(
    data: Path,
    source: str,
    iso3: str,
    *,
    delay: float = MIN_DELAY_SECONDS,
    artist_limit: int | None = None,
    song_limit: int | None = None,
    request_limit: int | None = None,
    reason: str | None = None,
    seed_urls: list[str] | None = None,
    auto_resume_429: bool = False,
    max_resumes: int | None = None,
    fetch: Fetch | None = None,
    sleep: Callable[[float], None] = time.sleep,
    countries: Path | None = None,
    day: str | None = None,
) -> dict:
    """Collect one site. Write the packed raw folder and one run record.

    Return the counts: requests sent, songs whose pages parsed, and pages left
    out by reason. `day` replaces the date of the folder (for tests).
    """
    try:
        site = site_module(source)
    except Exception as error:
        raise CollectError(str(error)) from error
    listed = next(item for item in lyric_sources.load_lyric_sources() if item.id == source)
    if listed.access != "allowed":
        raise CollectError(f"requests to {source} are {listed.access} in the source file")
    if all(item.id != source for item in lyric_sources.sources_for(iso3)):
        raise CollectError(f"{source} does not serve {iso3} in the source file")
    if auto_resume_429 and source != "melovy":
        raise CollectError("automatic resumes are available for melovy only")
    if max_resumes is not None and (not auto_resume_429 or not 1 <= max_resumes <= 6):
        raise CollectError("use --max-resumes 1 to 6 with --auto-resume-429")
    resume_limit = (max_resumes or 6) if auto_resume_429 else 0
    is_melovy = source == "melovy"
    bounded = getattr(site, "REQUIRE_REQUEST_LIMIT", False)
    if request_limit is not None and not bounded:
        raise CollectError(f"--request-limit is not available for {source}")
    if bounded and (request_limit is None or request_limit < 1):
        raise CollectError(f"give a positive --request-limit for {source}")
    if seed_urls:
        seeds = []
        for url in seed_urls:
            parts = urlsplit(url)
            if (
                parts.netloc != urlsplit(site.BASE).netloc
                or parts.scheme != "https"
                or not site.song_id(url)
            ):
                raise CollectError(f"expected a song page on {site.BASE}: {url}")
            if bounded:
                url = site.canonicalize(url)
            if url not in seeds:
                seeds.append(url)
    else:
        seeds = _seeds(site)
        if not seeds:
            raise CollectError(f"give --seed-url for each {source} song page")
    staging = data / "staging" / "site_crawl" / source
    _lock(staging)
    seen = _stored_urls(data, source, staging)
    move_forward = bool(seen) or bool(reason)
    try:
        folder = _destination(data, source, day, move_forward=move_forward)
    except FileExistsError:
        _unlock(staging)
        raise
    delay = max(delay, MIN_DELAY_SECONDS, listed.request_delay_seconds or 0)
    if is_melovy and request_limit is not None:
        session = _MelovySession(
            fetch or _single_fetch, sleep, delay, request_limit, staging, site, resume_limit
        )
    else:
        if fetch is None:
            fetch = partial(http_fetch, follow_redirects=False) if bounded else http_fetch
        session = _Session(fetch, sleep, delay, request_limit)
    number = _next_id(staging)
    counts: Counter = Counter()
    queue: deque[str] = deque(url for url in seeds if url not in seen)
    queued = set(queue) | seen
    if is_melovy and not seed_urls:
        try:
            _replay(staging, site, seen, queue, queued)
        except BaseException:
            _unlock(staging)
            raise
    if isinstance(session, _MelovySession):
        session.remaining = len(queue)
        if auto_resume_429 and all(site.song_id(u) for u in queue):
            if not queue:
                _unlock(staging)
                raise CollectError("no pending Melovy URLs")
            session.limit = min(
                session.limit, len(queue) + 1 + 2 * resume_limit + _MAX_TRANSIENT_RETRIES
            )
    artists = 0
    stopped = ""
    limits: dict = {}
    saved: dict = {}
    current = ""
    try:
        with run_records.record_run(
            iso3,
            ROUTE,
            source,
            countries=countries,
            repeat_reason=reason,
            request_delay_seconds=delay,
            artist_limit=artist_limit,
            song_limit=song_limit,
        ) as record:
            if seed_urls:
                record.notes = (record.notes + f" Selected {len(seeds)} song URLs.").strip()
            if bounded and not is_melovy:
                record.notes = (record.notes + f" Limit of {request_limit} requests.").strip()
            try:
                if not is_melovy and not seed_urls:
                    _replay(staging, site, seen, queue, queued)

                def remember_robots(url: str, body: bytes) -> None:
                    nonlocal number
                    _save_page(staging, number, url, 200, {"Content-Type": "text/plain"}, body, "")
                    number += 1
                    _store_id(staging, number)

                if isinstance(session, _MelovySession):
                    record.notes = f"{record.notes} Request limit {session.limit}.".strip()
                    session.progress("running", f"url {site.BASE}/robots.txt")
                session.read_robots(site, remember_robots)
                timed_prefix = ""
                timed_run = 0
                skip_prefixes: set[str] = set()
                while queue:
                    url = queue.popleft()
                    current = url
                    if url in seen:
                        continue
                    if is_melovy and song_limit == 0 and site.song_id(url):
                        limits["song_limit"] = 0
                        stopped = "Saved the lists only."
                        break
                    section = (
                        site.crawl_section(url)
                        if hasattr(site, "crawl_section")
                        else next((part for part in urlsplit(url).path.split("/") if part), "")
                    )
                    if section in skip_prefixes:
                        counts["section_timeout"] += 1
                        seen.add(url)
                        _append_seen(staging, url)
                        continue
                    if isinstance(session, _MelovySession):
                        session.remaining = len(queue) + 1
                        session.fetched = counts["songs_fetched"]
                        session.progress("running", f"url {url}")
                    else:
                        (staging / "status.txt").write_text(
                            f"requests {session.requests}\nsongs {counts['songs_fetched']}\n"
                            f"queue {len(queue)}\nurl {url}\n",
                            encoding="utf-8",
                            newline="\n",
                        )
                    if (
                        artist_limit is not None
                        and site.is_artist_page(url)
                        and artists >= artist_limit
                    ):
                        limits["artist_limit"] = artist_limit
                        continue
                    before = session.requests
                    try:
                        status, headers, body, problem = session.get(url)
                    except _Stop:
                        if is_melovy and session.requests > before and site.song_id(url):
                            counts["fetch_failed"] += 1
                        raise
                    except UnicodeError:
                        status, headers, body, problem = 400, {}, b"", "bad_url"
                    if problem == "robots_disallowed":
                        counts["robots_disallowed"] += 1
                        if bounded and not site.song_id(url):
                            raise _Stop("robots.txt disallows a sitemap")
                        continue
                    if headers.get("X-Timeout"):
                        counts["timeout"] += 1
                        if bounded:
                            raise _Stop("a request timed out")
                        timed_run = timed_run + 1 if section == timed_prefix else 1
                        timed_prefix = section
                        if timed_run >= 2 and section:
                            skip_prefixes.add(section)
                        continue
                    if problem:
                        counts["http_error"] += 1
                        if bounded and not site.song_id(url):
                            raise _Stop(f"a sitemap request failed with HTTP {status}")
                        if 400 <= status < 500:
                            seen.add(url)
                            _append_seen(staging, url)
                        continue
                    _save_page(staging, number, url, status, headers, body, "")
                    number += 1
                    _store_id(staging, number)
                    seen.add(url)
                    _append_seen(staging, url)
                    html = _text(body)
                    _outcome(site, url, html, counts)
                    if site.is_artist_page(url):
                        artists += 1
                    for link in () if seed_urls else _linked(site, html, url):
                        if link not in queued and session.allowed(link):
                            queued.add(link)
                            if site.song_id(link) and not getattr(site, "LISTINGS_FIRST", False):
                                queue.appendleft(link)
                            else:
                                queue.append(link)
                        elif link not in queued:
                            counts["robots_disallowed"] += 1
                            queued.add(link)
                            if bounded and not site.song_id(link):
                                raise _Stop("robots.txt disallows a sitemap")
                    if is_melovy and not site.song_id(url):
                        print(
                            f"{source} requests={session.requests} queue={len(queue)}", flush=True
                        )
                    fetched = counts["songs_fetched"]
                    if fetched and fetched % 25 == 0 and site.song_id(url):
                        timing = ""
                        if source == "melovy" and isinstance(session, _MelovySession):
                            remaining = (
                                len(queue)
                                if song_limit is None
                                else min(len(queue), song_limit - fetched)
                            )
                            timing = " " + session.timing(fetched, remaining)
                        try:
                            print(
                                f"{source} songs={fetched} "
                                f"parsed={counts['songs_parsed']} queue={len(queue)}{timing}",
                                flush=True,
                            )
                        except UnicodeError:
                            pass
                    if (
                        song_limit is not None
                        and (not is_melovy or song_limit != 0)
                        and counts["songs_fetched"] >= song_limit
                    ):
                        limits["song_limit"] = song_limit
                        stopped = f"The run reached the song limit of {song_limit}."
                        if bounded:
                            record.state = "partial"
                        break
            except _Stop as stop:
                stopped = f"The run stopped: {stop}."
                limits["stopped"] = str(stop)
                if isinstance(stop, _RequestLimit):
                    limits["request_limit"] = request_limit
                record.state = "partial"
            except BaseException as error:
                stopped = f"The run stopped: {type(error).__name__}."
                limits["stopped"] = type(error).__name__
                raise
            finally:
                if is_melovy and (stopped or counts["http_error"] or counts["robots_disallowed"]):
                    record.state = "partial"
                if stopped:
                    (staging / STOP_FILE).write_text(stopped + "\n", encoding="utf-8", newline="\n")
                left = {
                    name: value
                    for name, value in sorted(counts.items())
                    if name not in ("songs_fetched", "songs_parsed", "listings")
                }
                report = {
                    "pages_saved": number - 1,
                    "songs_fetched": counts["songs_fetched"],
                    "songs_parsed": counts["songs_parsed"],
                    "listings": counts["listings"],
                    **{f"left_out_{name}": value for name, value in left.items()},
                }
                if isinstance(session, _MelovySession) and auto_resume_429:
                    record.notes += (
                        f" HTTP 429 automatic resumes {session.retries} of {resume_limit}."
                    )
                    if session.waits:
                        record.notes += " HTTP 429 waits in UTC " + ", ".join(session.waits) + "."
                    report["resumes_429"] = session.retries
                    record.notes += (
                        f" Transient retries {session.transient_retries}"
                        f" of {_MAX_TRANSIENT_RETRIES}."
                    )
                    report["transient_retries"] = session.transient_retries
                record.request_delay_seconds = session.delay
                record.requests_sent = session.requests
                record.artists_attempted = artists
                record.songs_attempted = counts["songs_fetched"] + sum(
                    counts[name]
                    for name in (
                        "http_error",
                        "robots_disallowed",
                        "fetch_failed" if is_melovy else "parse_error",
                    )
                )
                record.songs_accepted = counts["songs_parsed"]
                record.songs_rejected = left
                record.limits_hit = limits
                record.rows_added = 0
                if is_melovy and counts["http_error"]:
                    record.known_gaps.append(
                        f"{counts['http_error']} pages returned HTTP 404 or 410."
                    )
                if session.robots_disallowed:
                    record.known_gaps.append(
                        "robots.txt disallows "
                        f"{session.robots_disallowed} pages; they were not read"
                    )
                if counts["timeout"]:
                    record.known_gaps.append(
                        f"{counts['timeout']} pages timed out and "
                        f"{counts['section_timeout']} later pages in those sections were skipped"
                    )
                if stopped:
                    record.known_gaps.append(stopped)
                path = _pack(data, staging, folder, site, stopped, report)
                saved.update(path=path, state=record.state, gaps=list(record.known_gaps))
                if path:
                    record.notes = f"{record.notes} Wrote {path}".strip()
                if isinstance(session, _MelovySession):
                    session.fetched = counts["songs_fetched"]
                    pending = bool(stopped and current and current not in seen)
                    session.remaining = len(queue) + int(pending) + counts["robots_disallowed"]
                    session.progress(
                        "stopped" if stopped else "finished",
                        f"saved {path}\n{stopped or 'Finished'}",
                    )
                if path and not stopped and not is_melovy:
                    for child in staging.rglob("*"):
                        if child.is_file() and child != staging / "RUNNING":
                            child.unlink(missing_ok=True)
    finally:
        _unlock(staging)
    return {
        "path": saved.get("path"),
        "state": saved.get("state", "failed"),
        "requests_sent": session.requests,
        "retries": session.retries,
        "songs_written": counts["songs_parsed"],
        "songs_left_out": {
            name: value
            for name, value in sorted(counts.items())
            if name not in ("songs_fetched", "songs_parsed", "listings")
        },
        "known_gaps": saved.get("gaps", []),
    }
