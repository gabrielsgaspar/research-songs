"""Years for songs with no Discogs track: from MusicBrainz, a lyric dump and iTunes.

Each lookup takes songs as (song id, artist name, title) and returns {song id: year}.
MusicBrainz requires an identified artist and one recording. The other sources use
the artist and title keys and the earliest admissible year of the matching rows.
"""

import gzip
import http.client
import json
import os
import re
import time
import urllib.error
import urllib.request
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from urllib.parse import quote, unquote

import duckdb

from songs.common import manifests, paths, run_records, schemas
from songs.common.years import is_admissible_year
from songs.stage_00_ingest import site_crawl
from songs.stage_00_ingest.dump_match import (
    SOURCE_YEAR_BASIS,
    TITLE_BASIS,
    _keep,
    _keys_version,
    _quoted,
    _script,
    _table,
    _work_folder,
    dump_keys,
    fold_key,
    loose_key,
    name_key,
    skeleton_key,
)

Song = tuple[str, str, str]

MUSICBRAINZ = "musicbrainz"
GENIUS = "genius"
MUSICBRAINZ_TABLES = ("artists", "artist_aliases", "artist_urls", "recording_artists", "recordings")

ITUNES = "itunes"
ITUNES_BASE = "https://itunes.apple.com/search"
# One search returns at most this number of songs of an artist.
ITUNES_LIMIT = 200
# The search service allows about 20 requests in a minute.
ITUNES_MIN_DELAY = 3.1
# iTunes gives a year only for an artist with this number of songs with a Discogs year
# in its answers, of which this share has the Discogs year within 1 year.
ITUNES_MIN_KNOWN = 5
ITUNES_MIN_SHARE = 0.8
# The service answers with these when it refuses more requests.
ITUNES_REFUSED = (403, 429)


def _keys(songs: Iterable[Song]) -> dict[tuple[str, str], list[str]]:
    """Return the song ids by (artist key, title key). A song with an empty key is left out."""
    wanted: dict[tuple[str, str], list[str]] = {}
    for song_id, artist, title in songs:
        pair = (name_key(artist), loose_key(title))
        if all(pair):
            wanted.setdefault(pair, []).append(song_id)
    return wanted


def _years(
    wanted: dict[tuple[str, str], list[str]], rows: Iterable[tuple[str, str, object]]
) -> dict[str, int]:
    """Return {song id: earliest admissible year} from rows of (artist key, title key, year)."""
    found: dict[str, int] = {}
    for artist_key, title_key, year in rows:
        if not is_admissible_year(year):
            continue
        for song_id in wanted.get((artist_key, title_key), ()):
            found[song_id] = min(int(year), found.get(song_id, int(year)))
    return found


def dump_years(dump: Path, songs: Iterable[Song]) -> dict[str, int]:
    """Return the year that a dump prints for each song that it has by artist and title."""
    wanted = _keys(songs)
    if not wanted:
        return {}
    keys = dump_keys(dump)
    with duckdb.connect() as connection:
        _table(connection, "artists", "str", sorted({pair[0] for pair in wanted}))
        rows = connection.sql(
            f"""
            SELECT c.artist_key, s.song_name, d.year
            FROM {_quoted(keys / "credits.parquet")} AS c
            JOIN {_quoted(keys / "songs.parquet")} AS s USING (source_song_id)
            JOIN (
                SELECT source_song_id, min(year) AS year
                FROM {_quoted(dump / "songs.parquet")} WHERE year IS NOT NULL GROUP BY 1
            ) AS d USING (source_song_id)
            WHERE c.artist_key IN (SELECT value FROM artists)
            """
        ).fetchall()
    return _years(wanted, ((artist, loose_key(title), year) for artist, title, year in rows))


def _musicbrainz_keys(connection: duckdb.DuckDBPyConnection, folder: Path) -> str:
    """Return the SQL source of the MusicBrainz artist names with their key: artist_mbid, key.

    An artist has one row for its name and one for each alias. For a
    `clean/catalog/<source>/<YYYYMMDD>/` folder the table is built one time under
    `cache/musicbrainz_keys/` of the data folder, like `dump_keys`.
    """
    connection.create_function(
        "name_key", name_key, ["VARCHAR"], "VARCHAR", null_handling="special"
    )
    select = (
        "SELECT DISTINCT artist_mbid, name_key(name) AS key FROM ("
        f"SELECT artist_mbid, name FROM {_quoted(folder / 'artists.parquet')} UNION ALL "
        f"SELECT artist_mbid, alias FROM {_quoted(folder / 'artist_aliases.parquet')})"
    )
    if folder.parent.parent.name != "catalog" or folder.parents[2].name != "clean":
        return f"({select})"
    cache = folder.parents[3] / "cache" / "musicbrainz_keys" / folder.name / _keys_version()
    if not cache.is_dir():
        work = _work_folder(cache.parent)
        connection.execute(f"COPY ({select}) TO {_quoted(work / 'artist_keys.parquet')}")
        _keep(work, cache)
    return _quoted(cache / "artist_keys.parquet")


def musicbrainz_recordings(
    folder: Path,
    songs: Iterable[Song],
    discogs_ids: Mapping[str, int],
    artist_ids: Mapping[str, str],
) -> tuple[dict[str, tuple[str, str, int | None]], set[str]]:
    """Return one recording of the identified artist. Reject homonyms and ambiguous titles."""
    from songs.stage_00_ingest import catalog_comparison

    wanted = list(songs)
    if not wanted:
        return {}, set()
    missing = [name for name in MUSICBRAINZ_TABLES if not (folder / f"{name}.parquet").is_file()]
    if missing:
        raise FileNotFoundError(f"the MusicBrainz folder lacks {', '.join(missing)}")
    with duckdb.connect() as con:
        con.execute("SET memory_limit='4GB'")
        catalog_comparison.artist_links(con, folder)
        keys = _musicbrainz_keys(con, folder)
        con.create_function("loose_title", loose_key, ["VARCHAR"], "VARCHAR")
        con.execute(
            "CREATE TEMP TABLE wanted(song VARCHAR, name VARCHAR, title VARCHAR, "
            "dg BIGINT, mb VARCHAR)"
        )
        con.executemany(
            "INSERT INTO wanted VALUES (?,?,?,?,?)",
            [
                (
                    song,
                    name_key(name),
                    loose_key(title),
                    discogs_ids.get(song),
                    artist_ids.get(song),
                )
                for song, name, title in wanted
            ],
        )
        con.execute("""CREATE TEMP TABLE identities AS SELECT w.*, coalesce(w.mb,x.artist_mbid) own
            FROM wanted w LEFT JOIN catalog_ids x USING(dg) WHERE title<>''
            AND (w.dg IS NULL OR w.mb IS NULL OR w.mb=x.artist_mbid)""")
        con.execute(f"""CREATE TEMP TABLE candidates AS SELECT song,title,own,own artist_mbid
            FROM identities WHERE own IS NOT NULL UNION SELECT i.song,i.title,i.own,k.artist_mbid
            FROM identities i JOIN {keys} k ON i.name=k.key WHERE i.own IS NOT NULL""")
        con.execute(f"""CREATE TEMP TABLE credits AS SELECT DISTINCT artist_mbid,recording_mbid
            FROM {_quoted(folder / "recording_artists.parquet")}
            SEMI JOIN candidates USING(artist_mbid)""")
        rows = con.sql(f"""WITH recordings AS (SELECT a.artist_mbid,r.recording_mbid,
            loose_title(r.title) title,try_cast(left(r.first_release_date,4) AS INTEGER) yr
            FROM {_quoted(folder / "recordings.parquet")} r JOIN credits a USING(recording_mbid))
            SELECT c.song,c.own,c.artist_mbid,r.recording_mbid,r.yr FROM recordings r
            JOIN candidates c USING(artist_mbid,title)""").fetchall()
    found = {}
    blocked = set()
    for song, own, artist, record, year in rows:
        if own != artist or (song in found and found[song][1] != record):
            blocked.add(song)
        else:
            found[song] = (own, record, year if is_admissible_year(year) else None)
    return {song: value for song, value in found.items() if song not in blocked}, blocked


def fallback_years(
    data: Path,
    songs: list[Song],
    printed: dict[str, tuple[int, str]],
    known: list[tuple[str, str, int]],
    discogs_ids: Mapping[str, int],
    artist_ids: Mapping[str, str],
    *,
    catalog_only: bool = False,
) -> tuple[
    dict[str, tuple[int, str, str]], list[Path], set[str], dict[str, tuple[str, str, int | None]]
]:
    """Return the year of each song from the first source that has it, and the folders read.

    The value of a song is (year, year source, year basis). The order of the sources is:
    the newest MusicBrainz folder, the newest Genius dump, the year that the own source of
    the song prints (`printed`: year and source key by song id), then the kept iTunes
    answers, which `itunes_years` checks against `known`. A source with no folder in the
    data folder is left out. With `catalog_only`, only MusicBrainz supplies fallback years.

    The third value holds the songs that MusicBrainz gives to another artist with the
    name (`musicbrainz_recordings`, with `discogs_ids`). Such a song gets no year from any
    source: the other sources know an artist only by the name.
    """
    years: dict[str, tuple[int, str, str]] = {}
    read: list[Path] = []
    other: set[str] = set()

    def take(found: dict[str, int], source: str, folders: list[Path]) -> None:
        new = {song_id: year for song_id, year in found.items() if song_id not in years}
        years.update({song_id: (year, source, TITLE_BASIS) for song_id, year in new.items()})
        if new:
            read.extend(folders)

    def left() -> list[Song]:
        return [song for song in songs if song[0] not in years and song[0] not in other]

    recordings = {}
    musicbrainz = paths.latest_clean_catalog_dir(data, MUSICBRAINZ)
    if musicbrainz is not None:
        recordings, other = musicbrainz_recordings(musicbrainz, left(), discogs_ids, artist_ids)
        take(
            {song: year for song, (_, _, year) in recordings.items() if year is not None},
            MUSICBRAINZ,
            [],
        )
        read.append(musicbrainz)
    if catalog_only:
        return years, read, other, recordings
    genius = paths.latest_clean_dump_dir(data, GENIUS)
    if genius is not None:
        take(dump_years(genius, left()), GENIUS, [genius])
    for song_id, _, _ in left():
        if song_id in printed:
            years[song_id] = (*printed[song_id], SOURCE_YEAR_BASIS)
    folders = sorted({file.parent for file in _itunes_files(data)})
    take(itunes_years(data, left(), known), ITUNES, folders)
    return years, read, other, recordings


def artists_without_year(data: Path, iso3: str) -> list[str]:
    """Return the artist names of the songs of a country that have a title and no year."""
    folder = paths.latest_country_songs_dir(data, paths.check_iso3(iso3))
    if folder is None:
        raise FileNotFoundError(f"no songs folder of {iso3}")
    with duckdb.connect() as connection:
        rows = (
            schemas.read_table(schemas.COUNTRY_SONGS, folder, connection, fill_absent=True)
            .filter("year IS NULL AND song_name IS NOT NULL AND artist_name IS NOT NULL")
            .project("artist_name")
            .distinct()
            .order("artist_name")
            .fetchall()
        )
    return [row[0] for row in rows]


def itunes_url(artist: str) -> str:
    """Return the search address of the songs of an artist name."""
    return (
        f"{ITUNES_BASE}?entity=song&attribute=artistTerm&limit={ITUNES_LIMIT}"
        f"&term={quote(artist, safe='')}"
    )


def _itunes_files(data: Path) -> list[Path]:
    """Return the answer files of every complete iTunes folder, oldest first."""
    parent = data / "raw" / ITUNES
    folders = sorted(parent.iterdir()) if parent.is_dir() else []
    return [
        file
        for folder in folders
        if (folder / paths.MANIFEST_NAME).is_file()
        for file in sorted(folder.glob("*.jsonl.gz"))
    ]


def _itunes_lines(data: Path) -> Iterable[dict]:
    for file in _itunes_files(data):
        with gzip.open(file, "rt", encoding="utf-8") as lines:
            for line in lines:
                yield json.loads(line)


def itunes_fetch(url: str) -> tuple[int, dict[str, str], bytes]:
    """Send one GET that asks for a compressed answer. Return the status and the answer.

    An answer is about 300 KB as text and a tenth of it compressed. Status 0 means no answer.
    """
    headers = {"User-Agent": site_crawl.USER_AGENT, "Accept-Encoding": "gzip"}
    try:
        request = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(request, timeout=site_crawl.TIMEOUT_SECONDS) as response:
            body = response.read()
            if response.headers.get("Content-Encoding") == "gzip":
                body = gzip.decompress(body)
            return response.status, {}, body
    except urllib.error.HTTPError as error:
        return error.code, {}, b""
    except OSError, http.client.HTTPException, EOFError:
        return 0, {}, b""


def fetch_itunes(
    data: Path,
    artists: dict[str, list[str]],
    day: str,
    *,
    delay: float = ITUNES_MIN_DELAY,
    fetch: site_crawl.Fetch = itunes_fetch,
    sleep: Callable[[float], None] = time.sleep,
) -> dict:
    """Ask iTunes for the songs of each artist name, and keep each answer as received.

    `artists` has the artist names of each country code. The function writes
    `raw/itunes/<day>/<ISO3>.jsonl.gz`: one line for each request, with the name key of
    the artist, the address, the status, the time and the answer text. A name whose key
    has an answer with status 200 in an earlier folder is not asked again. The delay
    between two requests is `ITUNES_MIN_DELAY` or more. The run stops at the first
    answer with a status of `ITUNES_REFUSED`, and the manifest note states it.
    Return the counts of the run and `path`, which is None when no request was sent.
    """
    folder = paths.raw_dir(data, ITUNES, day)
    if folder.exists():
        raise FileExistsError(f"{folder} exists; a new download goes to a new dated folder")
    done = {line["artist_key"] for line in _itunes_lines(data) if line["status"] == 200}
    counts = {"artists_asked": 0, "artists_answered": 0, "artists_asked_before": 0}
    stopped = ""
    delay = max(delay, ITUNES_MIN_DELAY)
    for iso3, names in artists.items():
        paths.check_iso3(iso3)
        todo = {}
        for name in names:
            key = name_key(name)
            if key in done:
                counts["artists_asked_before"] += 1
            elif key:
                todo.setdefault(key, name)
        done |= todo.keys()
        if not todo or stopped:
            continue
        folder.mkdir(parents=True, exist_ok=True)
        with gzip.open(folder / f"{iso3}.jsonl.gz", "wt", encoding="utf-8") as out:
            for key, name in todo.items():
                if counts["artists_asked"]:
                    sleep(delay)
                url = itunes_url(name)
                status, _, body = fetch(url)
                counts["artists_asked"] += 1
                if status in ITUNES_REFUSED:
                    stopped = f"Stopped: iTunes answered with status {status} for {iso3}."
                    break
                counts["artists_answered"] += status == 200
                line = {
                    "artist_key": key,
                    "url": url,
                    "status": status,
                    "fetched_utc": run_records.utc_now(),
                    "body": body.decode("utf-8", errors="replace"),
                }
                out.write(json.dumps(line, ensure_ascii=False) + "\n")
    if not folder.exists():
        return counts | {"path": None, "stopped": stopped}
    manifests.write_manifest(
        data,
        folder,
        "raw",
        source=ITUNES,
        origin={"url": ITUNES_BASE, "retrieved_utc": run_records.utc_now(), "license": None},
        counts=counts,
        notes=f"One search for each artist name. {stopped}".strip(),
    )
    return counts | {"path": folder, "stopped": stopped}


def answer_artist(asked: str, results: list[dict]) -> str:
    """Return the artist key of the songs of an answer that count as songs of the asked name.

    iTunes holds most artists of Arabic or Persian script under a Latin name. So for an
    asked name with no Latin letter and no song under that name, the songs count of the one
    artist name that has more than half of the songs of the answer.
    """
    keys = Counter(name_key(result.get("artistName")) for result in results)
    if asked in keys or _script(asked) != "OTHER" or not keys:
        return asked
    top, number = keys.most_common(1)[0]
    return top if _script(top) == "LATIN" and 2 * number > len(results) else asked


def itunes_rows(data: Path) -> Iterable[tuple[str, str, int | None]]:
    """Yield (artist key, title key, year) for each song of each kept iTunes answer.

    A song counts only when the key of its artist name is the key that `answer_artist`
    gives. The artist key of the row is the key of the name asked for.
    """
    for line in _itunes_lines(data):
        if line["status"] != 200:
            continue
        try:
            results = json.loads(line["body"]).get("results", [])
        except ValueError:
            continue
        artist = answer_artist(line["artist_key"], results)
        for result in results:
            if name_key(result.get("artistName")) == artist:
                year = str(result.get("releaseDate") or "")[:4]
                yield (
                    line["artist_key"],
                    loose_key(result.get("trackName")),
                    int(year) if year.isdigit() else None,
                )


def itunes_years(
    data: Path, songs: Iterable[Song], known: Iterable[tuple[str, str, int]]
) -> dict[str, int]:
    """Return the earliest iTunes release year of each song of an artist that iTunes dates well.

    iTunes often has the date of a later release. `known` has the songs of the country
    with a Discogs year: (artist name, title, year). An artist counts only when iTunes has
    `ITUNES_MIN_KNOWN` or more of these songs of the artist, and its year is within 1 year
    of the Discogs year for the share `ITUNES_MIN_SHARE` of them or more.
    """
    wanted = _keys(songs)
    artists = {pair[0] for pair in wanted}
    earliest: dict[str, dict[str, int]] = {}
    for artist_key, title_key, year in itunes_rows(data) if wanted else ():
        if artist_key in artists and title_key and year and is_admissible_year(year):
            titles = earliest.setdefault(artist_key, {})
            titles[title_key] = min(int(year), titles.get(title_key, int(year)))
    lookups = {artist: title_lookup(titles) for artist, titles in earliest.items()}
    checked, right = Counter(), Counter()
    for artist, title, year in known:
        artist_key = name_key(artist)
        found = lookups[artist_key](title) if artist_key in lookups else None
        if found is not None:
            checked[artist_key] += 1
            right[artist_key] += abs(found - year) <= 1
    years = {}
    for (artist_key, title_key), song_ids in wanted.items():
        number = checked[artist_key]
        if number < ITUNES_MIN_KNOWN or right[artist_key] / number < ITUNES_MIN_SHARE:
            continue
        found = lookups[artist_key](title_key)
        years |= dict.fromkeys(song_ids, found) if found is not None else {}
    return years


ADDRESS_TITLE_SOURCES = ("lyricstranslate",)
# A page address of such a source ends with "<artist>-<title>-lyrics", in Latin letters.
_ADDRESS_END = re.compile(r"-lyrics(?:\.html)?(?:-\d+)?$")
# The artist part of the addresses of an artist is the start that they share when the
# artist has this number of addresses or more.
ADDRESS_MIN_PAGES = 3
# The address drops short words such as "of" and "with", so "With You" becomes "you". A
# shorter title names too many songs.
ADDRESS_MIN_LETTERS = 4


def address_titles(rows: Iterable[tuple[str, str, str, str | None]]) -> dict[str, str]:
    """Return a title for each song from the last part of its page address.

    `rows` holds (song id, artist id, artist name, page address) of every song of one source
    of `ADDRESS_TITLE_SOURCES` in a country. The artist part is the name key of the artist
    when it is in Latin letters and the address starts with it. Otherwise it is the words at
    the start that all addresses of the artist share, when the artist has
    `ADDRESS_MIN_PAGES` addresses or more. A song with no word after the artist part gets
    no title.
    """
    pages: dict[str, list[tuple[str, str, list[str]]]] = {}
    for song_id, artist_id, artist, url in rows:
        last = unquote(str(url or "").rstrip("/").rsplit("/", 1)[-1]).lower()
        if _ADDRESS_END.search(last):
            words = [word for word in _ADDRESS_END.sub("", last).split("-") if word]
            pages.setdefault(artist_id, []).append((song_id, artist, words))
    titles = {}
    for group in pages.values():
        many = len(group) >= ADDRESS_MIN_PAGES
        shared = os.path.commonprefix([words for _, _, words in group]) if many else []
        for song_id, artist, words in group:
            name = name_key(artist).split() if _script(artist) == "LATIN" else []
            start = name if name and words[: len(name)] == name else shared
            title = " ".join(words[len(start) :]) if start else ""
            if len(title.replace(" ", "")) >= ADDRESS_MIN_LETTERS:
                titles[song_id] = title
    return titles


def title_lookup(titles: Mapping[str, int]) -> Callable[[str], int | None]:
    """Return a lookup of a title among the years of one artist by loose title key.

    The lookup bridges titles as `dump_match.match_discogs` does: the same loose key first,
    then the one title with the same fold key, then the one title with the same skeleton
    key in another script, such as an Arabic title and its Latin spelling.
    """
    folds: dict[str, set[str]] = {}
    skeletons: dict[str, set[tuple[str, str]]] = {}
    for key in titles:
        folds.setdefault(fold_key(key), set()).add(key)
        script, letters = skeleton_key(key)
        if letters:
            skeletons.setdefault(letters, set()).add((script, key))

    def year(title: str) -> int | None:
        key = loose_key(title)
        if key in titles:
            return titles[key]
        same = folds.get(fold_key(title), set())
        if len(same) == 1:
            return titles[next(iter(same))]
        script, letters = skeleton_key(title)
        bridged = skeletons.get(letters, set()) if letters else set()
        if len(bridged) == 1 and next(iter(bridged))[0] != script:
            return titles[next(iter(bridged))[1]]
        return None

    return year
