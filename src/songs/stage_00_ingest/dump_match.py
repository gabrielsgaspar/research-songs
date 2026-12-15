"""Compare one lyric dump with the songs of one country, and find the songs the country lacks.

    in   clean/dumps/<source>/<YYYYMMDD>/   songs.parquet, artist_names.parquet
    in   lyrics/<ISO3>/songs/<run id>/      songs.parquet, artists.parquet of the newest folder

Each song of the dump counts once, in the first class that it fits:

    held        the country holds a song with the same `lyrics_sha256`
    same_title  the country holds a song with the same artist key and title key, other text
    roster_new  an artist of the song is on the roster of the country
    not_roster  no artist of the song is on the roster

A song of the dump is one `source_song_id`; it can have more than one credited
artist. The artists of a song are its credited names and the other names of
those artists in `artist_names.parquet`. An artist id with two or more primary names
of different keys holds unrelated artists (`_ALIAS_SQL`), so a song of such an id has
only its credited name. A song that is not held, and whose lyric
text has fewer than `MIN_LYRICS_CHARS` characters, is left out as `short_lyrics`:
such a text is a placeholder, not a lyric. When no artist of a song gives
same_title or roster_new, the lead part of each credited name is tried next
(`lead_artist`: "A feat. B", "A x B" and "A & B" give A). A featured part alone
never makes a match. `matched_by_split` counts the songs that the lead parts
matched. A song that is not held, and whose title
or whose every artist name has no key, is left out with its reason. The
comparison reads no lyric text, only its hash and its length.

`match_discogs` then looks for each roster_new song in the Discogs tracks of its
artist:

    in   <Discogs folder>   release_artists, release_track_artists, release_tracklist,
                            releases, masters (Parquet, the column names of the Discogs dump)

Only a song with a roster artist that has a Discogs id is in scope. The tracks of
an artist are the tracks of the releases that credit it, and the tracks that
credit it. The first title step that finds a track wins:

    exact           the title keys are the same
    loose           the keys are the same without parts in brackets and featuring parts
    close           the loose keys are similar (`CLOSE_CUTOFF` or more)

A song is `held_loose_title` when the country holds a song of the same roster
artist with the same loose key. A song is `already_linked` when a track with its
title already has a link in the
country, and `track_taken` when an earlier song of the dump took the same track.
A song with more than one roster artist is looked up for each of them. A held or
linked title of one of them stops the song. If not, the artist with the best title
step gets the song, and the first artist by id when two are equal.
Of the releases that hold the track, the one with the earliest year wins, then the
lowest release id. The year is the earlier of the release date and the year of
its master.

A reviewed rejection blocks its exact catalog link even when the titles match.
`import_dump` adds the remaining `exact` and `loose` songs to the country, with the route
`dump_name`. It also adds a `close` song when both titles hold the same numbers in the
same order (`same_numbers`), unless `REVIEWED_FILE` rejects it for that track, and when
`REVIEWED_FILE` accepts it:

    out  lyrics/<ISO3>/songs/<run id>/   artists.parquet, songs.parquet, links.parquet,
                                         _MANIFEST.json

The new folder holds the earlier rows and the added songs, each with one link to
its Discogs track. Its run record counts every other song of the dump by class.
A song that the import would add is left out as `artist_other_country` when the
newest complete table of artist countries (`clean/quality/artist_country/<YYYYMMDD>/`,
written by `songs.stage_10_clean.artist_country`) gives its roster artist the
decision `other_country` for the country, or when `ARTIST_COUNTRIES_FILE` gives the
artist another country. The tracked list wins over the table for an artist that it names.
A song that the import would add is left out as `held_text` when it is a text copy
(`songs.common.lyric_hash`) of a song that the country holds, or of a song that the
same import adds: the two songs have the same `text_key`, for any artists, or the
same roster artist and the same `start_key`. Of two such songs of one import, the
one with the lower `source_song_id` is added. Only the added songs and the held
songs of the country are read for their text, never a whole dump.
The import reads the lyric text of the added songs from the dump; lyric text never
goes to Git, to a manifest or to a run record.

Without `verified_catalog`, an import also adds a `no_track` song when its dump credit is
confirmed as its roster artist (`confirmed_credits`) and a year source has a year for it
(`_credit_years`). Its link has no catalog track and the match method `CONFIRMED_METHOD`.
Such a song with no year is left out as `CONFIRMED_NO_YEAR`. Without `verified_catalog`, a
dump artist named in another script (Han, kana, Hangul) also counts as the roster artist that
`script_bridges` identifies from catalog names and shared titles; the match method of its
songs ends with `BY_SCRIPT`.

`would_add` decides which songs an import adds; `import_dump` and `survey` both use
it. `survey` and `gaps` only read:

    survey   for each source, what an import of its newest dump would add, by year
    gaps     for each year, the songs that the country holds and the Discogs tracks of
             its roster artists that have no song yet
"""

import csv
import difflib
import functools
import hashlib
import inspect
import re
import shutil
import tempfile
import time
import unicodedata
from collections import Counter
from pathlib import Path

import duckdb
import pandas as pd

from songs.common import lyric_hash, manifests, paths, run_records, schemas
from songs.common.years import MAX_SONG_YEAR, MIN_SONG_YEAR, is_admissible_year
from songs.stage_00_ingest import discogs_roster, review_workbooks
from songs.stage_50_analysis import eligible_songs

CLASSES = ("held", "same_title", "roster_new", "not_roster")
NEW_CLASSES = CLASSES[1:]
LEFT_OUT = ("no_title_key", "no_artist_key", "short_lyrics")
# A lyric text with fewer characters, without the spaces around it, is a placeholder.
MIN_LYRICS_CHARS = 30
DISCOGS_CLASSES = (
    "exact",
    "loose",
    "bridge",
    "close",
    "held_loose_title",
    "already_linked",
    "track_taken",
    "no_track",
    "out_of_scope",
)
# match_method and match_score of a link, for each title step that adds a song.
DISCOGS_METHODS = {
    "exact": ("dump_discogs_exact_title", 100.0),
    "loose": ("dump_discogs_loose_title", 95.0),
    "bridge": ("dump_discogs_bridge_title", 90.0),
}
CLOSE_CUTOFF = 0.9
# Added to the match method of a song whose artist got its Discogs id by name.
BY_NAME = "_artist_by_name"
# Of several Discogs artists with one name key, the one with this many home releases or
# more is taken when no other has one. In a sample of 100, 3 of the 16 artists with one
# home release were wrong, and 1 of the 84 with two or more (2026-11-24).
MIN_HOME_RELEASES = 2
# Its home releases must also be this share of its releases or more. Madonna, Michael
# Jackson, Mariah Carey and Céline Dion are below 0.1% for DZA; the lowest artist of the
# country above them, Trevor Jones for ZAF, is at 0.7% (2026-11-24).
MIN_HOME_SHARE = 0.005
# Of several Discogs artists with one key, one with this many times the home releases of
# the next is taken. Of 50 such or `_stated_artists` ids, 48 were right (2026-11-25).
DOMINANCE = 5
# The only Discogs artist of a name with no home release is taken when the name has two
# words or this many letters: a short name of one word is the name of many people.
MIN_ONLY_NAME_LETTERS = 8
# The roster tag of an artist that a lyric site listed for the country, with no check.
UNVERIFIED_TAG = "source_profile_unverified"
# Discogs marks the second artist of one name as "Name (2)".
_HOMONYM = r"\s\(\d+\)$"
# The order in which the result of one roster artist wins over that of another.
_ARTIST_ORDER = (
    "held_loose_title",
    "already_linked",
    "exact",
    "loose",
    "bridge",
    "close",
    "no_track",
)
# The Discogs classes that the import adds, and the route of its run.
ADDED = ("exact", "loose", "bridge")
# The class of a song with no Discogs track that MusicBrainz has under its roster artist
# (`_musicbrainz_class`), and the match method of its link. The import adds it.
MUSICBRAINZ_CLASS = "musicbrainz"
MUSICBRAINZ_METHOD = "dump_musicbrainz_recording"
# The class of a `no_track` song whose dump credit is confirmed as its roster artist
# (`confirmed_credits`), the match method of its link, and the class of such a song with
# no year. The import adds a song of the first class.
CONFIRMED_CLASS = "confirmed_credit"
CONFIRMED_METHOD = "dump_confirmed_credit"
CONFIRMED_NO_YEAR = "confirmed_credit_no_year"
# The class of such a song whose title or text marks a version or an unreleased take
# (`not_first_release`): it has no first release that a year can describe.
CONFIRMED_VARIANT = "confirmed_credit_variant"
# The route and source key of the run that leaves such songs out of a songs folder.
CONFIRMED_DROP_ROUTE, CONFIRMED_DROP_SOURCE = "drop_confirmed", "confirmed_credit_songs"
# A dump credit is confirmed as a roster artist when this many of its songs, and this share
# of its songs of that artist, have a title of a catalog track of the artist.
MIN_CREDIT_MATCHES = 3
MIN_CREDIT_SHARE = 0.2
# Added to the match method of a song whose dump artist is named in another script and
# `script_bridges` identifies as the roster artist.
BY_SCRIPT = "_artist_by_script"
# Han, kana and Hangul: a dump name with such a letter can name a roster artist in Latin letters.
_OTHER_SCRIPT = re.compile(r"[぀-ヿ㐀-鿿가-힯豈-﫿]")
_OTHER_SCRIPT_SQL = r"[\p{Han}\p{Hiragana}\p{Katakana}\p{Hangul}]"
# A title bridge needs this many shared titles, and this many times the titles that any other
# catalog artist shares. Of 60 bridged pairs, 59 were right and 1 unverified (2026-12-15).
MIN_SCRIPT_TITLES = 5
SCRIPT_DOMINANCE = 2
# A title that this many catalog artists or more have names no one artist.
MAX_TITLE_ARTISTS = 50
# Catalog artists that stand for no one artist: Discogs "Various", "Unknown Artist" and
# "No Artist", and MusicBrainz "Various Artists".
DISCOGS_PLACEHOLDERS = (194, 355, 118760)
MUSICBRAINZ_PLACEHOLDER = "89ad4ac3-39f7-470e-963a-56509c546377"
# The class of a song that the import would add, of a roster artist of another country.
ARTIST_OTHER_COUNTRY = "artist_other_country"
# The class of a song that the import would add, whose text the country holds or the import adds.
HELD_TEXT = "held_text"
ROUTE = "dump_name"
# The run that gives a year to songs that a country holds, and the source key of its record.
HELD_ROUTE = "held_title"
HELD_SOURCE = "held_songs"
# The `year_basis` of a year that a lyric source prints and no catalog confirms.
SOURCE_YEAR_BASIS = "source_printed_unverified"
# The `year_basis` of a year of a song with the same artist key and title key in another source.
TITLE_BASIS = "artist_title_match"
# The year source and `year_basis` of a year of the Discogs release, of the song's artist,
# whose title is the album that the dump prints for the song (`album_year`).
ALBUM_SOURCE, ALBUM_BASIS = "discogs_album", "artist_album_match"
# The sources that print the year of composition, not of a release. On 2026-11-29 their
# year was within 1 year of the Discogs year for 5% and 0% of the songs that have both.
# The year of every other source was within 1 year for 76% to 93%.
COMPOSITION_YEAR_SOURCES = frozenset({"todotango", "zemereshet"})
# A person's decision on a close match wins over `same_numbers`.
REVIEWED_FILE = Path("resources") / "lyrics" / "reviewed_close_matches.csv"
# The tracked country of an artist; it wins over the table of artist countries.
ARTIST_COUNTRIES_FILE = Path("resources") / "lyrics" / "artist_countries.csv"
REVIEW_COLUMNS = (
    "source",
    "country_iso3",
    "source_song_id",
    "discogs_release_id",
    "discogs_track_index",
    "decision",
    "decided",
    "reason",
)
DECISIONS = ("accept", "reject")
# The release countries of Discogs that count as the home of each country.
HOME_FILE = Path("resources") / "lyrics" / "discogs_countries.csv"
HOME_COLUMNS = ("discogs_country", "country_iso3")
DISCOGS_TABLES = (
    "release_artists",
    "release_track_artists",
    "release_tracklist",
    "releases",
    "masters",
)
_BRACKETS = re.compile(r"[(\[][^)\]]*[)\]]")
_FEATURING = re.compile(r"\b(?:ft|feat|featuring)\b.*$", re.IGNORECASE)
# Words of a version in a part in brackets, after " - ", or last in a title (a year can
# follow), and words of an unreleased take anywhere in a title or in brackets in a text.
_VERSION_WORDS = (
    r"live|en vivo|ao vivo|en directo|version|versi[oó]n|vers[aã]o|stripped|translat\w*|"
    r"traducci[oó]n|tradu[cç][aã]o|chorus|remix\w*|demo|acoustic|ac[uú]stic[oa]|"
    r"instrumental|karaoke|unplugged|edit|edition|mix|mixed|cover|remaster\w*|extended|"
    r"alternate|session"
)
_UNRELEASED_WORDS = r"snippet|leak|leaked|unreleased"
_VERSION_TITLE = re.compile(
    rf"[(\[][^)\]]*\b(?:{_VERSION_WORDS})\b|\s[-–]\s.*\b(?:{_VERSION_WORDS})\b"
    rf"|\s(?:{_VERSION_WORDS})(?:\s+\d{{1,4}})?\W*$|\b(?:remix\w*|version|versi[oó]n|vers[aã]o)\b",
    re.IGNORECASE,
)
_UNRELEASED_TITLE = re.compile(rf"\b(?:{_UNRELEASED_WORDS})\b", re.IGNORECASE)
_UNRELEASED_TEXT = re.compile(rf"[(\[][^)\]]*\b(?:{_UNRELEASED_WORDS})\b", re.IGNORECASE)
# Words that join a lead performer to other performers, in the languages of the dumps.
_JOINERS = r"x|and|with|vs\.?|e|y|i|et|con|avec|mit|und|og|ja|en|na|le|ve|va|и|і|та|و|/|\+"
_CREDIT_SPLIT = re.compile(
    rf"\s*(?:\(?(?<!\w)(?:feat|ft|featuring)(?!\w)\.?|[,&]|(?<=\s)(?:{_JOINERS})(?=\s))\s*",
    re.IGNORECASE,
)
# The SQL of the names that a credit of an artist id carries, from `named`
# (source_artist_id, name_type, key). An id with two primary keys holds unrelated artists.
_ALIAS_SQL = """
    SELECT DISTINCT source_artist_id, key FROM named
    WHERE key <> '' AND source_artist_id NOT IN (
        SELECT source_artist_id FROM named WHERE name_type = 'primary' AND key <> ''
        GROUP BY source_artist_id HAVING count(DISTINCT key) > 1
    )
"""


# Letters that Unicode does not split into a plain letter and an accent.
# The apostrophe letters of Uzbek and other Latin alphabets are apostrophes ("Joʻrayev").
_PLAIN = str.maketrans({"ı": "i", "đ": "d", "ł": "l", "ø": "o", "ʻ": "'", "ʼ": "'", "ʹ": "'"})


def _in_key(char: str) -> bool:
    """Return whether a character stays in a key: a letter, a digit, or a vowel sign.

    A vowel sign of a script such as Devanagari, Tamil or Thai is a mark, not a
    letter, but the word is another word without it.
    """
    if char.isalnum():
        return True
    mark = unicodedata.category(char) in ("Mn", "Mc")
    return mark and not unicodedata.name(char, "").startswith("VARIATION SELECTOR")


def name_key(text: str | None) -> str:
    """Return the matching key of an artist name or a title: folded case, no accents, no marks.

    Letters, digits and vowel signs of every script stay (`_in_key`). An accent is
    dropped, and a letter of `_PLAIN` becomes its plain letter. Every other character
    is a space, and runs of spaces become one.
    """
    if not text:
        return ""
    folded = unicodedata.normalize("NFKC", text).casefold().translate(_PLAIN)
    kept = "".join(
        char if _in_key(char) else " "
        for char in unicodedata.normalize("NFKD", folded)
        if not unicodedata.combining(char)
    )
    return " ".join(kept.split())


def roster_key(name: str | None) -> str:
    """Return `name_key` of a roster name without its homonym mark: "wizkid" for "WizKid (4)"."""
    return name_key(re.sub(_HOMONYM, "", name or ""))


# Cyrillic letters as the Latin letters of `spelling_key`.
_CYRILLIC = str.maketrans(
    {
        **dict(zip("абвгдезийклмнопрстуфхцыэ", "abvgdeziiklmnoprstufhsie", strict=True)),
        **dict(zip("ғёжқңөүұўһіїєә", "gejknouuuhiiea", strict=True)),
        "ч": "ch",
        "ш": "sh",
        "щ": "sh",
        "ю": "iu",
        "я": "ia",
        "ъ": "",
        "ь": "",
    }
)
# Letter groups that two transliterations of one name write in two ways, in this order.
_SPELLINGS = (("dzh", "j"), ("dj", "j"), ("zh", "j"), ("kh", "h"), ("x", "h"), ("q", "k"))
_SPELLINGS += (("gh", "g"), ("w", "v"), ("ph", "f"), ("ts", "s"), ("y", "i"))
MIN_SPELLING_CHARS = 6


def spelling_key(name: str | None) -> str:
    """Return a key that two spellings of one name share, or "" for a name that is too short.

    Transliterations write one name in several ways: "Sherali Jo'rayev" in Uzbek
    Latin letters, "Sherali Juraev" in Discogs, "Шерали Жураев" in Cyrillic. The key
    drops the apostrophes, writes Cyrillic in Latin letters, joins the letter groups of
    `_SPELLINGS`, and keeps of each word its first letter (a vowel becomes "a"), its
    consonants without doubles, and its last letter when that is a vowel ("o" becomes
    "a"). All three names above give "shrli jrv". A name of one word, or of fewer than
    `MIN_SPELLING_CHARS` key letters, gives "", because such keys join other names.
    """
    text = re.sub(r"[ʻʼ’‘'`]", "", unicodedata.normalize("NFKC", name or "").casefold())
    key = name_key(text.translate(_CYRILLIC))
    for written, spelled in _SPELLINGS:
        key = key.replace(written, spelled)
    words = []
    for word in key.split():
        if not word.isascii() or not word.isalpha():
            return ""
        head = "a" if word[0] in "aeiou" else word[0]
        body = re.sub(r"(.)\1+", r"\1", re.sub("[aeiou]", "", word[1:]))
        tail = {"o": "a"}.get(word[-1], word[-1]) if len(word) > 1 and word[-1] in "aeiou" else ""
        words.append(head + body + tail)
    if len(words) < 2 or len("".join(words)) < MIN_SPELLING_CHARS:
        return ""
    return " ".join(words)


def lead_artist(name: str | None) -> str:
    """Return the lead performer of a credit such as "A feat. B" or "A & B", or "" for no split.

    A name with no featuring or joining word, or with nothing on one side of it, has no split.
    The split also cuts band names ("As I Lay Dying" gives "As"). On 2026-11-24 about 42%
    of the 30,493 dump rows that reached a roster artist only through a split were wrong
    at the name step, and the Discogs title step removed them: 120 sampled of the 999
    added songs were all right.
    """
    parts = _CREDIT_SPLIT.split(name or "", maxsplit=1)
    return parts[0].strip() if len(parts) == 2 and name_key(parts[0]) and name_key(parts[1]) else ""


def _rows(relation: duckdb.DuckDBPyRelation, columns: str) -> list[tuple]:
    return relation.project(columns).fetchall()


def _table(connection: duckdb.DuckDBPyConnection, name: str, kind: str, values: list) -> None:
    """Create the one-column table `name` (column `value`) from a list, which can be empty."""
    frame = pd.DataFrame({"value": pd.Series(values, dtype=kind)})
    connection.register("frame", frame)
    connection.execute(f"CREATE TEMP TABLE {name} AS SELECT value FROM frame")
    connection.unregister("frame")


def _keys_text() -> str:
    """Return everything that decides the content of a key cache, as one text."""
    builders = (_in_key, name_key, lead_artist, dump_keys, _discogs_keys)
    constants = (
        _CREDIT_SPLIT.pattern,
        _CREDIT_SPLIT.flags,
        _ALIAS_SQL,
        _HOMONYM,
        sorted(_PLAIN.items()),
    )
    return "".join(inspect.getsource(part) for part in builders) + repr(
        (*constants, unicodedata.unidata_version)
    )


def _keys_version() -> str:
    """Return a short hash of `_keys_text`; a change of the key code gives a new key cache."""
    return hashlib.sha256(_keys_text().encode()).hexdigest()[:12]


def _work_folder(parent: Path) -> Path:
    """Return a new work folder in a cache folder, and remove the work folders of stopped builds.

    A work folder that is older than one day belongs to no build that still runs.
    """
    parent.mkdir(parents=True, exist_ok=True)
    for old in parent.glob("work-*"):
        if time.time() - old.stat().st_mtime > 86400:
            shutil.rmtree(old, ignore_errors=True)
    return Path(tempfile.mkdtemp(dir=parent, prefix="work-"))


def _keep(work: Path, folder: Path) -> None:
    """Give a finished work folder its final name. A stopped build leaves no such name."""
    try:
        work.rename(folder)
    except OSError:
        # Another process built the same folder first; its result is the same.
        shutil.rmtree(work, ignore_errors=True)
        if not folder.is_dir():
            raise


def _quoted(path: Path) -> str:
    return "'" + path.as_posix().replace("'", "''") + "'"


def dump_keys(dump: Path) -> Path:
    """Return the folder of the key tables of a dump, and build it when it is absent.

    The dump stores no key, so the keys of `name_key` and `lead_artist` are computed
    one time for each dump folder and kept under `cache/dump_keys/` of the data folder,
    which is never uploaded. The folder name is `_keys_version`, so a change of the
    key code gives a new folder. The build writes to a work folder and renames it
    last. DuckDB reads and writes Parquet in streams, so no table is held in Python.
    The lyric text is read one time, for its length, on two threads: each thread
    holds a row group of text, and more threads pass the memory limit on a large dump.

        credits.parquet     one row per credit: song id, source artist id, artist key, lead key
        alias_keys.parquet  one row per source artist id and key of one of its names;
                            an id with two or more primary keys has no row
        songs.parquet       one row per song: artist, title and hash of its first credit,
                            its title key, and `has_key` (an artist name of it has a key)
        lengths.parquet     one row per song: the length of the lyric text of its first
                            credit, without the spaces around it
    """
    dump = dump.resolve()
    if dump.parent.parent.name != "dumps" or dump.parents[2].name != "clean":
        raise ValueError(f"{dump} is not a clean/dumps/<source>/<YYYYMMDD>/ folder")
    folder = dump.parents[3] / "cache" / "dump_keys" / dump.parent.name / dump.name
    folder = folder / _keys_version()
    if folder.is_dir():
        return folder
    work = _work_folder(folder.parent)
    with duckdb.connect() as connection:
        connection.execute(f"SET temp_directory = {_quoted(work / 'spill')}")
        connection.execute("SET memory_limit = '4GB'")
        connection.execute("SET preserve_insertion_order = false")
        connection.create_function(
            "name_key", name_key, ["VARCHAR"], "VARCHAR", null_handling="special"
        )
        connection.create_function(
            "lead_key",
            lambda name: name_key(lead_artist(name)),
            ["VARCHAR"],
            "VARCHAR",
            null_handling="special",
        )
        schemas.read_table(schemas.DUMP_SONGS, dump, connection).create_view("d")
        schemas.read_table(schemas.DUMP_ARTIST_NAMES, dump, connection).create_view("a")
        connection.execute(
            "CREATE TEMP TABLE nk AS SELECT name, name_key(name) AS key, lead_key(name) AS lead "
            "FROM (SELECT artist_name AS name FROM d UNION SELECT artist_name FROM a)"
        )
        connection.execute(
            "CREATE TEMP TABLE tk AS SELECT title, name_key(title) AS key "
            "FROM (SELECT DISTINCT song_name AS title FROM d)"
        )
        connection.execute(
            "CREATE TEMP VIEW named AS SELECT a.source_artist_id, a.name_type, nk.key "
            "FROM a JOIN nk ON a.artist_name = nk.name"
        )
        connection.execute(f"CREATE TEMP TABLE alias AS {_ALIAS_SQL}")
        connection.execute(f"COPY alias TO {_quoted(work / 'alias_keys.parquet')}")
        connection.execute("SET threads = 2")
        connection.execute(
            "COPY (SELECT source_song_id, "
            "arg_min(coalesce(length(trim(lyrics)), 0), credit_position) AS lyrics_chars "
            f"FROM d GROUP BY source_song_id) TO {_quoted(work / 'lengths.parquet')}"
        )
        connection.execute("RESET threads")
        connection.execute(
            "COPY (SELECT d.source_song_id, d.source_artist_id, nk.key AS artist_key, "
            "nk.lead AS lead_key FROM d JOIN nk ON d.artist_name = nk.name) "
            f"TO {_quoted(work / 'credits.parquet')}"
        )
        connection.execute(
            "COPY (SELECT d.source_song_id, "
            "arg_min(d.artist_name, d.credit_position) AS artist_name, "
            "arg_min(d.song_name, d.credit_position) AS song_name, "
            "arg_min(d.lyrics_sha256, d.credit_position) AS lyrics_sha256, "
            "arg_min(tk.key, d.credit_position) AS title_key, "
            "bool_or(nk.key <> '' OR k.source_artist_id IS NOT NULL) AS has_key "
            "FROM d JOIN nk ON d.artist_name = nk.name JOIN tk ON d.song_name = tk.title "
            "LEFT JOIN (SELECT DISTINCT source_artist_id FROM alias) AS k "
            "ON d.source_artist_id = k.source_artist_id GROUP BY d.source_song_id) "
            f"TO {_quoted(work / 'songs.parquet')}"
        )
    _keep(work, folder)
    return folder


def _discogs_keys(connection: duckdb.DuckDBPyConnection, discogs: Path) -> str:
    """Return the SQL source of the Discogs artists with their name key: artist_id, name, key.

    The key is `name_key` of the name without the homonym mark, computed by `name_key`
    itself, so two Discogs names with one key are always seen as two. For a
    `clean/catalog/<source>/<YYYYMMDD>/` folder the table is built one time under
    `cache/discogs_keys/` of the data folder, like `dump_keys`. For any other folder
    it is computed in the query.
    """
    connection.create_function(
        "bare_key",
        lambda name: name_key(re.sub(_HOMONYM, "", name or "")),
        ["VARCHAR"],
        "VARCHAR",
        null_handling="special",
    )
    select = (
        f"SELECT artist_id, name, bare_key(name) AS key FROM {_quoted(discogs / 'artists.parquet')}"
    )
    if discogs.parent.parent.name != "catalog" or discogs.parents[2].name != "clean":
        return f"({select})"
    folder = discogs.parents[3] / "cache" / "discogs_keys" / discogs.parent.name / discogs.name
    folder = folder / _keys_version()
    if not folder.is_dir():
        work = _work_folder(folder.parent)
        connection.execute(f"COPY ({select}) TO {_quoted(work / 'artist_keys.parquet')}")
        _keep(work, folder)
    return _quoted(folder / "artist_keys.parquet")


def _discogs_spellings(connection: duckdb.DuckDBPyConnection, discogs: Path) -> str:
    """Return the SQL source of the Discogs artists with a spelling key: artist_id, name, spelling.

    Only names with a `spelling_key` are in it. Like `_discogs_keys`, the table is
    built one time under `cache/discogs_spellings/` for a catalog folder.
    """
    connection.create_function(
        "spelling_key",
        lambda name: spelling_key(re.sub(_HOMONYM, "", name or "")),
        ["VARCHAR"],
        "VARCHAR",
        null_handling="special",
    )
    select = (
        "SELECT artist_id, name, spelling FROM (SELECT artist_id, name, spelling_key(name) AS "
        f"spelling FROM {_quoted(discogs / 'artists.parquet')} WHERE name LIKE '% %') "
        "WHERE spelling <> ''"
    )
    if discogs.parent.parent.name != "catalog" or discogs.parents[2].name != "clean":
        return f"({select})"
    code = inspect.getsource(spelling_key) + repr((_SPELLINGS, sorted(_CYRILLIC.items())))
    version = hashlib.sha256((_keys_text() + code).encode()).hexdigest()[:12]
    folder = discogs.parents[3] / "cache" / "discogs_spellings" / discogs.parent.name
    folder = folder / discogs.name / version
    if not folder.is_dir():
        work = _work_folder(folder.parent)
        connection.execute(f"COPY ({select}) TO {_quoted(work / 'artist_spellings.parquet')}")
        _keep(work, folder)
    return _quoted(folder / "artist_spellings.parquet")


def match_dump(
    dump: Path,
    country: Path,
    *,
    examples: int = 10,
    new_artists: dict | None = None,
    variants: dict[str, str] | None = None,
    restricted: frozenset[str] = frozenset(),
) -> dict:
    """Classify each song of the dump folder `dump` against the country folder `country`.

    Return the counts, the songs left out with their reasons, up to `examples`
    artist and title pairs of each new class, and one row for each candidate song.
    A candidate is a song whose hash the country holds, or with an artist key or a
    lead key that is the key of a roster artist or of the artist of a held song.
    Only the candidates are read into Python. Every other song is counted in SQL as
    not_roster, no_title_key or no_artist_key, and has no row in `songs`.
    `new_artists` (`discogs_roster.new_artists`) counts as more roster artists.
    `variants` (`variant_keys`) gives more name keys of roster artists.
    """
    keys = dump_keys(dump)
    credits_file, alias_file, songs_file, lengths_file = (
        _quoted(keys / f"{name}.parquet") for name in ("credits", "alias_keys", "songs", "lengths")
    )
    with duckdb.connect() as connection:
        held_songs = schemas.read_table(
            schemas.COUNTRY_SONGS, country, connection, fill_absent=True
        )
        held = _rows(held_songs, "artist_id, artist_name, song_name")
        held_songs.project("lyrics_sha256").create_view("held_hashes")
        roster = _rows(
            schemas.read_table(schemas.COUNTRY_ARTISTS, country, connection),
            "artist_id, artist_name",
        ) + [(artist_id, pair[0]) for artist_id, pair in (new_artists or {}).items()]
        roster_ids: dict[str, set[str]] = {}
        roster_name: dict[str, str] = {}
        for artist_id, name in roster:
            for key in {name_key(name), roster_key(name)}:
                if artist_id not in restricted:
                    roster_ids.setdefault(key, set()).add(artist_id)
            roster_name[artist_id] = name
        for key, artist_id in (variants or {}).items():
            roster_ids.setdefault(key, set()).add(artist_id)
        held_pairs = set()
        for artist_id, artist, title in held:
            named = roster_name.get(artist_id)
            for key in (name_key(artist), name_key(named), roster_key(artist), roster_key(named)):
                held_pairs.add((key, name_key(title)))
        wanted = sorted(({*roster_ids} | {key for key, _ in held_pairs}) - {""})
        _table(connection, "wanted", "str", wanted)
        connection.execute(
            f"""
            CREATE TEMP TABLE candidates AS
            SELECT source_song_id FROM {credits_file}
            WHERE artist_key IN (SELECT value FROM wanted)
                OR lead_key IN (SELECT value FROM wanted)
                OR source_artist_id IN (
                    SELECT source_artist_id FROM {alias_file}
                    WHERE key IN (SELECT value FROM wanted)
                )
            UNION
            SELECT source_song_id FROM {songs_file}
            WHERE lyrics_sha256 IN (SELECT lyrics_sha256 FROM held_hashes)
            """
        )
        credit_rows_in = connection.sql(f"SELECT count(*) FROM {credits_file}").fetchall()[0][0]
        songs_in, no_title, no_artist, not_roster = connection.sql(
            f"""
            SELECT (SELECT count(*) FROM {songs_file}),
                coalesce(count_if(title_key = ''), 0),
                coalesce(count_if(title_key <> '' AND NOT has_key), 0),
                coalesce(count_if(title_key <> '' AND has_key), 0)
            FROM {songs_file} ANTI JOIN candidates USING (source_song_id)
            """
        ).fetchall()[0]
        other_examples = connection.sql(
            f"""
            SELECT artist_name, song_name
            FROM {songs_file} ANTI JOIN candidates USING (source_song_id)
            WHERE title_key <> '' AND has_key ORDER BY ALL LIMIT {int(examples)}
            """
        ).fetchall()
        songs = {
            row[0]: {
                "artist_name": row[1],
                "song_name": row[2],
                "held": row[3],
                "title": row[4],
                "chars": row[5],
                "keys": set(),
                "leads": set(),
                "credits": set(),
            }
            for row in connection.sql(
                f"""
                SELECT source_song_id, artist_name, song_name,
                    lyrics_sha256 IN (SELECT lyrics_sha256 FROM held_hashes), title_key,
                    lyrics_chars
                FROM {songs_file} SEMI JOIN candidates USING (source_song_id)
                JOIN {lengths_file} USING (source_song_id)
                ORDER BY source_song_id
                """
            ).fetchall()
        }
        connection.execute(
            f"CREATE TEMP TABLE chosen AS SELECT * FROM {credits_file} "
            "SEMI JOIN candidates USING (source_song_id)"
        )
        names_of: dict[str, set[str]] = {}
        for artist_id, key in connection.sql(
            f"SELECT source_artist_id, key FROM {alias_file} "
            "WHERE source_artist_id IN (SELECT source_artist_id FROM chosen)"
        ).fetchall():
            names_of.setdefault(artist_id, set()).add(key)
        for song_id, artist_id, artist_key, lead_key in connection.sql(
            "SELECT source_song_id, source_artist_id, artist_key, lead_key FROM chosen"
        ).fetchall():
            songs[song_id]["keys"] |= {artist_key, *names_of.get(artist_id, ())}
            songs[song_id]["leads"].add(lead_key)
            songs[song_id]["credits"].add(artist_id or f"key:{artist_key}")

    def on_roster(keys: set[str]) -> set[str]:
        return set().union(*(roster_ids.get(key, set()) for key in keys))

    counts = Counter({name: 0 for name in CLASSES})
    counts["not_roster"] = not_roster
    left_out = Counter({"no_title_key": no_title, "no_artist_key": no_artist, "short_lyrics": 0})
    ambiguous = split = 0
    rows = []
    for song_id, song in songs.items():
        keys = song["keys"] - {""}
        leads = song["leads"] - keys - {""}
        title = song["title"]
        artist_ids: set[str] = set()
        if song["held"]:
            kind = "held"
        elif not title:
            left_out["no_title_key"] += 1
            continue
        elif not keys:
            left_out["no_artist_key"] += 1
            continue
        elif song["chars"] < MIN_LYRICS_CHARS:
            left_out["short_lyrics"] += 1
            continue
        elif any((key, title) in held_pairs for key in keys):
            kind = "same_title"
        elif artist_ids := on_roster(keys):
            kind = "roster_new"
        elif any((key, title) in held_pairs for key in leads):
            kind, split = "same_title", split + 1
        else:
            artist_ids = on_roster(leads)
            kind = "roster_new" if artist_ids else "not_roster"
            split += bool(artist_ids)
        ambiguous += len(artist_ids) > 1
        counts[kind] += 1
        rows.append(
            {
                "source_song_id": song_id,
                "class": kind,
                "artist_name": song["artist_name"],
                "song_name": song["song_name"],
                "roster_artist_ids": sorted(artist_ids),
                "credits": sorted(song["credits"]),
            }
        )
    pairs = {
        kind: sorted((row["artist_name"], row["song_name"]) for row in rows if row["class"] == kind)
        for kind in NEW_CLASSES
    }
    pairs["not_roster"] = sorted(pairs["not_roster"] + other_examples)
    return {
        "credit_rows_in": credit_rows_in,
        "songs_in": songs_in,
        "songs_out": sum(counts.values()),
        "counts": dict(counts),
        "left_out": dict(left_out),
        "roster_new_more_than_one_artist": ambiguous,
        "matched_by_split": split,
        "examples": {kind: pairs[kind][:examples] for kind in NEW_CLASSES},
        "songs": rows,
    }


def credited_keys(dump: Path, song_ids: list[str]) -> dict[str, dict[str, set[str]]]:
    """Return the artist keys of each song of the dump folder `dump` that `song_ids` names.

    `keys` holds the keys through which `match_dump` can give the song a roster artist:
    the key and the lead key (`lead_artist`) of each credited name, and the keys of the
    names of its artist id (`_ALIAS_SQL`). `names` holds the keys of the credited
    names, and `merged` the keys of the names of an artist id with two or more primary
    keys. A song id that the dump lacks has no item.
    """
    found: dict[str, dict[str, set[str]]] = {}
    with duckdb.connect() as connection:
        connection.execute("SET memory_limit = '4GB'")
        connection.execute("SET threads = 2")
        connection.create_function(
            "name_key", name_key, ["VARCHAR"], "VARCHAR", null_handling="special"
        )
        _table(connection, "wanted", "str", sorted(set(song_ids)))
        schemas.read_table(schemas.DUMP_SONGS, dump, connection).filter(
            "source_song_id IN (SELECT value FROM wanted)"
        ).project("source_song_id, artist_name, source_artist_id").create("credits")
        schemas.read_table(schemas.DUMP_ARTIST_NAMES, dump, connection).filter(
            "source_artist_id IN (SELECT source_artist_id FROM credits)"
        ).project("source_artist_id, name_type, name_key(artist_name) AS key").create("named")
        names_of: dict[str, set[str]] = {}
        for artist_id, key in connection.execute(_ALIAS_SQL).fetchall():
            names_of.setdefault(artist_id, set()).add(key)
        merged: dict[str, set[str]] = {}
        for artist_id, key in connection.execute(
            "SELECT source_artist_id, key FROM named WHERE key <> '' "
            f"AND source_artist_id NOT IN (SELECT source_artist_id FROM ({_ALIAS_SQL}))"
        ).fetchall():
            merged.setdefault(artist_id, set()).add(key)
        credits = connection.execute("SELECT * FROM credits").fetchall()
    for song_id, name, artist_id in credits:
        song = found.setdefault(song_id, {"keys": set(), "names": set(), "merged": set()})
        song["names"].add(name_key(name))
        song["keys"] |= {name_key(name), name_key(lead_artist(name)), *names_of.get(artist_id, ())}
        song["merged"] |= merged.get(artist_id, set())
    for song in found.values():
        song["keys"].discard("")
    return found


def loose_key(title: str | None) -> str:
    """Return the title key without parts in brackets and without a featuring part.

    A title that is only such parts keeps its full key.
    """
    text = _FEATURING.sub("", _BRACKETS.sub(" ", title or ""))
    return name_key(text) or name_key(title)


# Arabic letters that two spellings of one word exchange.
_ARABIC_FOLD = str.maketrans({"ة": "ه", "ى": "ي", "ی": "ي", "ک": "ك", "ـ": ""})
# The scripts that `skeleton_key` reads next to Latin, as the first word of a Unicode name.
BRIDGE_SCRIPTS = ("ARABIC", "BENGALI", "DEVANAGARI", "SINHALA", "ETHIOPIC")
# A skeleton key with fewer letters names too many titles.
MIN_SKELETON_CHARS = 4
_DIGRAPHS = (("kh", "h"), ("gh", "k"), ("sh", "s"), ("ch", "s"), ("th", "t"), ("dh", "t"))
_DIGRAPHS += (("ph", "f"), ("ng", "n"), ("ts", "s"), ("tz", "s"))
# One letter for each group of consonants that transliterations exchange. A vowel and
# "w", "y" and "v" have no letter: Arabic script does not write most of them.
_SOUNDS = dict(zip("bpfvtdszckqgjhxlmnr", "bbf.ttssskkkkhhlmnr", strict=True))
_SILENT = frozenset({"ALEF", "WAW", "YEH", "AIN", "HAMZA", "MARBUTA"})
_QUALIFIERS = frozenset({"FARSI", "FINAL", "SMALL", "GLOTTAL", "PHARYNGEAL", "KHANDA"})


def fold_key(title: str | None) -> str:
    """Return `loose_key` with no spaces and with one letter for each pair of `_ARABIC_FOLD`."""
    return loose_key(title).translate(_ARABIC_FOLD).replace(" ", "")


def _sound(word: str) -> str:
    """Return the letter of `_SOUNDS` for the first consonants of a letter name or a word."""
    start = re.match(r"[^aeiou]+", word)
    cluster = start.group(0) if start else ""
    for pair, letter in _DIGRAPHS:
        cluster = cluster.replace(pair, letter)
    return _SOUNDS.get(cluster[:1], "").replace(".", "")


@functools.cache
def _letter_sound(char: str) -> str | None:
    """Return the letter of `_SOUNDS` for a character, '' for none, None for another script."""
    if char.isdigit():
        return str(unicodedata.digit(char, 0))
    if "a" <= char <= "z":
        return _SOUNDS.get(char, "").replace(".", "")
    words = unicodedata.name(char, "").split()
    if not words or words[0] not in BRIDGE_SCRIPTS:
        return None
    if words[-1] in ("ANUSVARA", "ANUSVARAYA", "CANDRABINDU"):
        return "n"
    if not {"LETTER", "SYLLABLE"} & set(words) or _SILENT & set(words):
        return ""
    rest = [word for word in words[2:] if word not in _QUALIFIERS]
    if not rest:
        return ""
    return _sound((rest[-1] if words[0] == "SINHALA" else rest[0]).lower())


def skeleton_key(title: str | None) -> tuple[str, str]:
    """Return the script and the consonant skeleton of a title, or two empty texts.

    The skeleton joins a title in Latin letters and the same title in a script of
    `BRIDGE_SCRIPTS`: it keeps one letter of `_SOUNDS` for each consonant, drops the
    vowels, and writes a double letter one time. The script is "LATIN" or the script of
    `BRIDGE_SCRIPTS`. A title in two scripts, in another script, or with fewer than
    `MIN_SKELETON_CHARS` letters has no skeleton.
    """
    text = loose_key(title)
    for pair, letter in _DIGRAPHS:
        text = text.replace(pair, letter)
    scripts, letters = set(), []
    for char in text.replace(" ", ""):
        sound = _letter_sound(char)
        if sound is None:
            return "", ""
        if not char.isdigit():
            scripts.add("LATIN" if "a" <= char <= "z" else unicodedata.name(char).split()[0])
        if sound and (not letters or letters[-1] != sound):
            letters.append(sound)
    if len(scripts) != 1 or len(letters) < MIN_SKELETON_CHARS:
        return "", ""
    return scripts.pop(), "".join(letters)


def _script(text: str) -> str:
    """Return "LATIN" for a text with only Latin letters, "" for no letter, else "OTHER"."""
    letters = [char for char in name_key(text) if char.isalpha()]
    if not letters:
        return ""
    return "LATIN" if all("a" <= char <= "z" for char in letters) else "OTHER"


def _discogs_tracks(discogs: Path, artist_ids: list[int]) -> dict[int, list[tuple]]:
    """Return, for each Discogs artist id, its tracks: (title, release id, track index, year)."""
    missing = [name for name in DISCOGS_TABLES if not (discogs / f"{name}.parquet").is_file()]
    if missing:
        raise FileNotFoundError(f"the Discogs folder lacks {', '.join(missing)}")
    table = {
        name: (discogs / f"{name}.parquet").as_posix().replace("'", "''") for name in DISCOGS_TABLES
    }
    if not artist_ids:
        return {}
    with duckdb.connect() as connection:
        # Each step is a small table, so DuckDB never builds a hash table of a whole Discogs table.
        connection.execute("SET memory_limit = '4GB'")
        _table(connection, "ids", "int64", artist_ids)
        connection.execute(
            f"""
            CREATE TEMP TABLE credited AS
            SELECT artist_id, release_id, CAST(NULL AS BIGINT) AS track_index
            FROM '{table["release_artists"]}' WHERE artist_id IN (SELECT value FROM ids)
            UNION
            SELECT artist_id, release_id, track_index
            FROM '{table["release_track_artists"]}' WHERE artist_id IN (SELECT value FROM ids)
            """
        )
        connection.execute(
            f"""
            CREATE TEMP TABLE found AS
            SELECT DISTINCT c.artist_id, t.title, t.release_id, t.track_index
            FROM '{table["release_tracklist"]}' AS t
            JOIN credited AS c
                ON t.release_id = c.release_id
                AND (c.track_index IS NULL OR c.track_index = t.track_index)
            WHERE t.title IS NOT NULL
                AND t.release_id IN (SELECT release_id FROM credited)
            """
        )
        connection.execute(
            f"""
            CREATE TEMP TABLE dated AS
            SELECT release_id, released, master_id FROM '{table["releases"]}'
            WHERE release_id IN (SELECT release_id FROM found)
            """
        )
        rows = connection.sql(
            f"""
            SELECT f.artist_id, f.title, f.release_id, f.track_index,
                least(
                    nullif(TRY_CAST(left(r.released, 4) AS INTEGER), 0),
                    nullif(CAST(m.year AS INTEGER), 0)
                ) AS year
            FROM found AS f
            LEFT JOIN dated AS r ON r.release_id = f.release_id
            LEFT JOIN (
                SELECT master_id, year FROM '{table["masters"]}'
                WHERE master_id IN (SELECT master_id FROM dated)
            ) AS m ON m.master_id = r.master_id
            """
        ).fetchall()
    tracks: dict[int, list[tuple]] = {}
    for artist_id, title, release_id, index, year in rows:
        year = year if year is not None and is_admissible_year(year) else None
        tracks.setdefault(artist_id, []).append((title, release_id, index, year))
    return tracks


def artist_releases(discogs: Path, artist_ids: list[int]) -> dict[int, list[tuple]]:
    """Return, for each Discogs artist id, the releases with it as main artist.

    Each item is (title, year, compilation, album): the year is the earlier of the release
    date and the master year (None when neither is admissible), `compilation` is True when a
    format description of the release is "Compilation", and `album` is True when the
    `estimated_release_type` of the release is "Album".
    """
    if not artist_ids:
        return {}
    table = {name: _quoted(discogs / f"{name}.parquet") for name in ("release_artists", "releases")}
    table |= {name: _quoted(discogs / f"{name}.parquet") for name in ("masters", "release_formats")}
    with duckdb.connect() as connection:
        connection.execute("SET memory_limit = '4GB'")
        _table(connection, "ids", "int64", sorted(set(artist_ids)))
        connection.execute(
            f"CREATE TEMP TABLE mine AS SELECT DISTINCT artist_id, release_id "
            f"FROM {table['release_artists']} WHERE artist_id IN (SELECT value FROM ids)"
        )
        connection.execute(
            f"CREATE TEMP TABLE dated AS SELECT release_id, title, released, master_id, "
            f"estimated_release_type FROM {table['releases']} "
            "WHERE release_id IN (SELECT release_id FROM mine)"
        )
        rows = connection.sql(
            f"""
            SELECT a.artist_id, r.title,
                least(nullif(TRY_CAST(left(r.released, 4) AS INTEGER), 0),
                    nullif(CAST(m.year AS INTEGER), 0)),
                r.release_id IN (SELECT release_id FROM {table["release_formats"]}
                    WHERE description = 'Compilation'
                    AND release_id IN (SELECT release_id FROM mine)),
                coalesce(r.estimated_release_type = 'Album', false)
            FROM mine AS a JOIN dated AS r USING (release_id)
            LEFT JOIN (SELECT master_id, year FROM {table["masters"]}
                WHERE master_id IN (SELECT master_id FROM dated)) AS m USING (master_id)
            WHERE r.title IS NOT NULL
            """
        ).fetchall()
    found: dict[int, list[tuple]] = {}
    for artist_id, title, year, compilation, album in rows:
        year = year if year is not None and is_admissible_year(year) else None
        found.setdefault(artist_id, []).append((title, year, bool(compilation), album))
    return found


# Words of a title of a release that collects songs of earlier releases.
_COLLECTION_TITLE = re.compile(
    r"\b(?:best of|greatest|grandes [eé]xitos|[eé]xitos|hits|collection|colecci[oó]n|"
    r"anthology|antolog[ií]a|essential|lo mejor|the very best|gold|platinum|"
    r"live|en vivo|ao vivo|en directo|in concert|remix\w*|karaoke)\b",
    re.IGNORECASE,
)


def album_year(releases: list[tuple], album: str | None, guard: bool = True) -> int | None:
    """Return the earliest year of a release in `releases` (`artist_releases`) with the title
    `album`: by title key, else by `loose_key`. With `guard`, a compilation or a release
    whose title has a word of a collection or a live record gives no year, and a title that
    any release of another type than "Album" (a single, an EP) also has gives no year.
    """
    if not album or (guard and _COLLECTION_TITLE.search(album)):
        return None
    for key in (name_key, loose_key):
        wanted = key(album)
        same = [item for item in releases if wanted and key(item[0]) == wanted]
        if guard and not all(is_album for *_, is_album in same):
            return None
        years = [
            year
            for title, year, compilation, _ in same
            if year is not None and not (guard and (compilation or _COLLECTION_TITLE.search(title)))
        ]
        if years:
            return min(years)
    return None


def _earliest(hits: list[tuple]) -> tuple:
    return min(hits, key=lambda hit: (hit[3] is None, hit[3] or 0, hit[1], hit[2]))


@functools.cache
def load_home_countries(root: Path | None = None) -> dict[str, frozenset[str]]:
    """Return, for each country code, the release countries of Discogs that are its home.

    `HOME_FILE` has one row for each pair. A state that no longer exists, such as
    the USSR, is a home of each country that followed it.
    """
    path = (root or paths.resolve_project_root()) / HOME_FILE
    home: dict[str, set[str]] = {}
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or ()) != HOME_COLUMNS:
            raise ValueError(f"{path.name} must have the columns {', '.join(HOME_COLUMNS)}")
        for line in reader:
            paths.check_iso3(line["country_iso3"])
            if line["discogs_country"] in home.setdefault(line["country_iso3"], set()):
                raise ValueError(f"{path.name} lists {tuple(line.values())} twice")
            home[line["country_iso3"]].add(line["discogs_country"])
    return {iso3: frozenset(names) for iso3, names in home.items()}


def _home_releases(
    discogs: Path, artist_ids: list[int], home: frozenset[str]
) -> dict[int, tuple[int, int]]:
    """Return, for each Discogs artist, the releases of a country in `home` and all releases.

    The releases are those that credit the artist, on the release or on one of its
    tracks. An artist with no release of a country in `home` has no item.
    """
    if not artist_ids or not home:
        return {}
    table = {
        name: _quoted(discogs / f"{name}.parquet")
        for name in ("release_artists", "release_track_artists", "releases")
    }
    with duckdb.connect() as connection:
        connection.execute("SET memory_limit = '4GB'")
        _table(connection, "ids", "int64", artist_ids)
        _table(connection, "home", "str", sorted(home))
        connection.execute(
            f"""
            CREATE TEMP TABLE credited AS
            SELECT artist_id, release_id FROM {table["release_artists"]}
            WHERE artist_id IN (SELECT value FROM ids)
            UNION
            SELECT artist_id, release_id FROM {table["release_track_artists"]}
            WHERE artist_id IN (SELECT value FROM ids)
            """
        )
        rows = connection.sql(
            f"""
            SELECT artist_id, count(DISTINCT release_id) FILTER (WHERE release_id IN (
                SELECT release_id FROM {table["releases"]}
                WHERE release_id IN (SELECT release_id FROM credited)
                    AND country IN (SELECT value FROM home)
            )), count(DISTINCT release_id)
            FROM credited GROUP BY artist_id
            """
        ).fetchall()
    return {artist: (number, total) for artist, number, total in rows if number}


def _stated_artists(discogs: Path, artist_ids: list[int], iso3: str) -> frozenset[int]:
    """Return the Discogs artists whose profile starts by stating exactly the country `iso3`."""
    from songs.stage_10_clean import artist_country

    if not artist_ids or not (discogs / "artists.parquet").is_file():
        return frozenset()
    codes = artist_country.home_codes(iso3)
    table = _quoted(discogs / "artists.parquet")
    with duckdb.connect() as connection:
        columns = {row[0] for row in connection.sql(f"DESCRIBE SELECT * FROM {table}").fetchall()}
        if not {"name", "profile"} <= columns:
            return frozenset()
        _table(connection, "ids", "int64", artist_ids)
        rows = connection.sql(
            f"SELECT artist_id, name, profile FROM {table} "
            "WHERE artist_id IN (SELECT value FROM ids)"
        ).fetchall()
    return frozenset(
        number
        for number, name, profile in rows
        if artist_country.profile_evidence(profile, codes, (re.sub(_HOMONYM, "", name),))[0] == iso3
    )


def _pick_by_name(
    hits: dict[int, str],
    at_home: dict[int, tuple[int, int]],
    stated: frozenset[int],
    rows: int,
) -> tuple[int | None, str]:
    """Choose the Discogs artist of a name key for the `rows` roster artists that have it.

    Return the Discogs id and the counter of `discogs_ids` that it adds to, or None and
    the reason of the failure.
    """
    homed = sorted(
        ((at_home[number][0], at_home[number][1], number) for number in hits if number in at_home),
        reverse=True,
    )
    if len(hits) == 1 and homed:
        return homed[0][2], ("by_same_key" if rows > 1 else "")
    if homed:
        number, total, best = homed[0]
        second = homed[1][0] if len(homed) > 1 else 0
        strong = number >= MIN_HOME_RELEASES and number >= MIN_HOME_SHARE * total
        if strong and not second:
            return best, "by_home_release"
        if strong and number >= DOMINANCE * second:
            return best, "by_dominance"
    named = [number for number in hits if number in stated]
    if len(named) == 1:
        return named[0], "by_stated"
    if len(hits) == 1:
        number, name = next(iter(hits.items()))
        key = name_key(re.sub(_HOMONYM, "", name))
        if " " in key or len(key) >= MIN_ONLY_NAME_LETTERS:
            return number, "by_only_name"
        return None, "no_home_release"
    return None, "more_than_one"


@functools.lru_cache(maxsize=8)
def discogs_ids(country: Path, discogs: Path, iso3: str) -> dict:
    """Return the Discogs id of each roster artist of a country folder, also found by name.

    A roster artist with no Discogs id gets the id of a Discogs artist with the same
    `name_key` (without the homonym mark " (2)") in `artists.parquet` of the Discogs
    folder. `_pick_by_name` chooses the artist of a key, in this order:

    1. Exactly one Discogs artist has the key, and a release of a home country of
       `iso3` credits it (`load_home_countries`). This keeps out an artist of another
       country with the same name.
    0. The roster name has a homonym mark, such as "WizKid (4)", and is the full name of a
       Discogs artist: the roster names that artist itself (`by_mark`).
    2. Several Discogs artists have the key. The one with the most home releases is
       taken when it has `MIN_HOME_RELEASES` or more, these are at least
       `MIN_HOME_SHARE` of its releases, and no other of them has a home release
       (`by_home_release`) or the next has fewer than 1 in `DOMINANCE` of its home
       releases (`by_dominance`).
    3. Exactly one of them has a profile that starts by stating the country `iso3`
       itself (`_stated_artists`, `by_stated`), with or without a home release. The
       profile of a Puerto Rican artist often names the United States, so the rule
       compares the stated country with `iso3`, not with its home codes.
    4. Exactly one Discogs artist has the key, no release of a home country credits it,
       and the key has two words or `MIN_ONLY_NAME_LETTERS` letters (`by_only_name`). The
       roster gives the country, and the name gives the artist. Many such artists work
       abroad, so `songs lyrics roster-check` must run after an import with this rule.
       A roster artist with the tag `UNVERIFIED_TAG` gets no id by this step: nothing
       but a lyric site gives its country, so the roster does not give the country.

    Two or more roster artists of the country with the same key all get the chosen id
    (`by_same_key` counts them when one Discogs artist has the key). No other roster
    artist may have the id already. The roster
    of the folder is not changed: `import_dump` writes the id of an artist that gets
    a song, or that has a link of an earlier import, to the roster of its new folder.
    Such an artist stays an artist found by name in each later folder, because a link
    of it has a match method that ends
    with `BY_NAME`. Return `ids` (roster artist id -> Discogs id), `by_name` (roster
    artist id -> Discogs id and name, for the ids found by name now or by an earlier
    import), the counters of the steps above, and the roster artists that stay without
    an id, counted by reason: `none_found`, `more_than_one`, `id_taken`,
    `no_home_release` and `no_name_key`. A Discogs folder with no `artists.parquet`
    finds no id by name. A folder is write-once, so the result of a folder is kept.
    """
    with duckdb.connect() as connection:
        roster = _rows(
            schemas.read_table(schemas.COUNTRY_ARTISTS, country, connection),
            "artist_id, artist_name, discogs_artist_id",
        )
        ids = {artist_id: int(number) for artist_id, _, number in roster if number}
        unverified = {
            row[0]
            for row in schemas.read_table(schemas.COUNTRY_ARTISTS, country, connection)
            .filter(f"country_tag = '{UNVERIFIED_TAG}'")
            .project("artist_id")
            .fetchall()
        }
        named_before = set()
        if (country / schemas.COUNTRY_LINKS.file).is_file():
            named_before = {
                row[0]
                for row in schemas.read_table(schemas.COUNTRY_LINKS, country, connection)
                .filter(f"match_method LIKE '%{BY_NAME}'")
                .project("artist_id")
                .fetchall()
            }
        stored = {
            artist_id: (int(number), name)
            for artist_id, name, number in roster
            if number and artist_id in named_before
        }
        secondary = {
            a
            for (a,) in schemas.read_table(schemas.COUNTRY_ARTISTS, country, connection)
            .filter(f"country_tag = '{discogs_roster.MUSICBRAINZ_TAG}'")
            .project("artist_id")
            .fetchall()
        }
        missing = {
            artist_id: name_key(name)
            for artist_id, name, number in roster
            if not number and artist_id not in secondary
        }
        marked = {
            artist_id: name
            for artist_id, name, number in roster
            if artist_id in missing and re.search(_HOMONYM, name)
        }
        keys = sorted(set(missing.values()) - {""})
        found: dict[str, dict[int, str]] = {}
        exact: dict[str, int] = {}
        if keys and (discogs / "artists.parquet").is_file():
            _table(connection, "names", "str", keys)
            _table(connection, "marked", "str", sorted(set(marked.values())))
            keyed = _discogs_keys(connection, discogs)
            exact = {
                name: number
                for number, name in connection.sql(
                    f"SELECT artist_id, name FROM {keyed} WHERE name IN (SELECT value FROM marked)"
                ).fetchall()
            }
            for number, name, key in connection.sql(
                f"SELECT artist_id, name, key FROM {keyed} WHERE key IN (SELECT value FROM names)"
            ).fetchall():
                found.setdefault(key, {})[number] = name
    result = {"none_found": 0, "more_than_one": 0, "id_taken": 0}
    result["no_name_key"] = sum(not key for key in missing.values())
    rows_of: dict[str, list[str]] = {}
    for artist_id, key in missing.items():
        if key:
            rows_of.setdefault(key, []).append(artist_id)
    taken = set(ids.values())
    found_now: dict[str, tuple[int, str]] = {}
    result["by_mark"] = 0
    for artist_id, name in marked.items():
        if exact.get(name) is not None and exact[name] not in taken:
            found_now[artist_id] = (exact[name], name)
            rows_of[missing[artist_id]].remove(artist_id)
            result["by_mark"] += 1
    rows_of = {key: artists for key, artists in rows_of.items() if artists}
    taken |= {number for number, _ in found_now.values()}
    home = load_home_countries().get(iso3, frozenset())
    wanted = sorted({number for key in rows_of for number in found.get(key, {})})
    at_home = _home_releases(discogs, wanted, home)
    stated = _stated_artists(discogs, wanted, iso3)
    for name in ("by_home_release", "by_dominance", "by_same_key", "by_stated", "by_only_name"):
        result[name] = 0
    result["no_home_release"] = 0
    for key, artists in rows_of.items():
        hits = found.get(key, {})
        if not hits:
            result["none_found"] += len(artists)
            continue
        if len(hits) == 1 and next(iter(hits)) in taken:
            result["id_taken"] += len(artists)
            continue
        pick, reason = _pick_by_name(hits, at_home, stated, len(artists))
        if pick is None or pick in taken:
            failed = "id_taken" if pick in taken else reason
            result[failed] += len(artists)
            continue
        if reason == "by_only_name":
            result["no_home_release"] += sum(artist_id in unverified for artist_id in artists)
            artists = [artist_id for artist_id in artists if artist_id not in unverified]
        if reason:
            result[reason] += len(artists)
        for artist_id in artists:
            found_now[artist_id] = (pick, hits[pick])
    result["by_name"] = stored | found_now
    result["ids"] = ids | {artist_id: pair[0] for artist_id, pair in found_now.items()}
    return result


# A leading article that a name can have or lack: "Los Temerarios" and "Temerarios".
ARTICLES = ("el", "la", "los", "las")
# A word that joins two names of a duo; "&" has no key.
JOINING_WORDS = ("y", "and", "e")
# A variant key needs this many characters.
MIN_VARIANT_CHARS = 4


@functools.lru_cache(maxsize=8)
def _dump_spellings(dump: Path) -> tuple[tuple[str, str], ...]:
    """Return `spelling_key` and `name_key` of each credited name of the dump with a spelling key.

    Only a name of two words or more can have a spelling key. The result stays in
    memory for each dump folder, because the keys of a large dump take minutes and each
    country of a campaign asks for the same dump. A dump folder is write-once
    (`schemas.write_table`), so the result does not go out of date.
    """
    with duckdb.connect() as connection:
        credited = connection.sql(
            f"SELECT DISTINCT artist_name FROM {_quoted(dump / 'songs.parquet')} "
            "WHERE artist_name LIKE '% %'"
        ).fetchall()
    return tuple(
        (spelling, name_key(name)) for (name,) in credited if (spelling := spelling_key(name))
    )


@functools.lru_cache(maxsize=8)
def variant_keys(
    country: Path, discogs: Path, iso3: str, dump: Path | None = None
) -> dict[str, str]:
    """Return more name keys of the roster artists with a Discogs id: key -> roster artist id.

    A roster artist with a Discogs id (`discogs_ids`) also matches a dump credit under
    each name variation of that id (`artist_namevariations.parquet`), each credit name
    of it on a release (`anv` of `release_artists.parquet`), its name with or without
    a leading article (`ARTICLES`), its name without `JOINING_WORDS` ("Alexis y Fido"
    matches "Alexis & Fido"), and its name without text in brackets. A variant key
    has `MIN_VARIANT_CHARS` or more characters, is the key of no roster artist of the
    country, and comes from one Discogs id only. A variant of one word must also be the
    key of no other Discogs artist, because a single name such as "Soraya" is often the
    name of several artists. With a `dump`, each credited name of the dump whose
    `spelling_key` is the spelling key of the names of one Discogs id only is a variant
    of that id too ("Sherali Jo'rayev" for "Sherali Juraev"). The songs still need a
    title match with a track of that Discogs id. In a sample of 40
    artists of the Spanish-speaking countries with the most songs added this way, 33
    were right and 7 doubtful (2026-11-25).
    """
    with duckdb.connect() as connection:
        roster = _rows(
            schemas.read_table(schemas.COUNTRY_ARTISTS, country, connection),
            "artist_id, artist_name",
        )
    ids = discogs_ids(country, discogs, iso3)["ids"]
    own = {key for _, name in roster for key in (name_key(name), roster_key(name))}
    first: dict[int, str] = {}
    found: dict[str, set[int]] = {}
    for artist_id, name in sorted(roster):
        if artist_id not in ids:
            continue
        first.setdefault(ids[artist_id], artist_id)
        key = name_key(name)
        article, _, rest = key.partition(" ")
        bare = {rest} if article in ARTICLES and rest else {f"{word} {key}" for word in ARTICLES}
        unbracketed = name_key(re.sub(r"\([^)]*\)|\[[^]]*\]", " ", name))
        # "&" has no key, so "Rakim & Ken-Y" gives "rakim ken y": drop an inner "y" too.
        words = unbracketed.split()
        inner = [word for word in words[1:-1] if word not in JOINING_WORDS]
        joined = " ".join(words[:1] + inner + words[-1:]) if len(words) > 2 else unbracketed
        for variant in {*bare, joined, unbracketed}:
            found.setdefault(variant, set()).add(ids[artist_id])
    names: list[tuple[int, str]] = []
    # The Discogs table and its column with another name of the artist.
    sources = {"artist_namevariations": "namevariation", "release_artists": "anv"}
    with duckdb.connect() as connection:
        _table(connection, "ids", "int64", sorted(first))
        for table, column in sources.items():
            path = _quoted(discogs / f"{table}.parquet")
            if not (discogs / f"{table}.parquet").is_file():
                continue
            columns = {
                row[0] for row in connection.sql(f"DESCRIBE SELECT * FROM {path}").fetchall()
            }
            if {"artist_id", column} <= columns:
                names += connection.sql(
                    f"SELECT DISTINCT artist_id, {column} FROM {path} "
                    f"WHERE artist_id IN (SELECT value FROM ids) AND {column} <> ''"
                ).fetchall()
    for number, name in names:
        found.setdefault(name_key(name), set()).add(number)
    if dump is not None:
        spelled: dict[str, set[int]] = {}
        for key, numbers in found.items():
            spelled.setdefault(spelling_key(key), set()).update(numbers)
        spelled.pop("", None)
        for spelling, key in _dump_spellings(dump):
            numbers = spelled.get(spelling, set())
            if len(numbers) == 1 and key not in found:
                found[key] = set(numbers)
    found = {
        key: numbers
        for key, numbers in found.items()
        if len(key) >= MIN_VARIANT_CHARS and key not in own
    }
    single = sorted(key for key, numbers in found.items() if len(numbers) == 1 and " " not in key)
    others: dict[str, set[int]] = {}
    if single and (discogs / "artists.parquet").is_file():
        with duckdb.connect() as connection:
            _table(connection, "single", "str", single)
            for number, key in connection.sql(
                f"SELECT artist_id, key FROM {_discogs_keys(connection, discogs)} "
                "WHERE key IN (SELECT value FROM single)"
            ).fetchall():
                others.setdefault(key, set()).add(number)
    return {
        key: first[next(iter(numbers))]
        for key, numbers in sorted(found.items())
        if len(numbers) == 1 and (" " in key or others.get(key, set()) <= numbers)
    }


def _best(shared: list[tuple[int, object]], group: dict) -> tuple[object, int, int]:
    """Return the catalog artist with the most shared titles, its count, and the best count of
    an artist outside its group (`group`: artist -> the artists that are the same person)."""
    count, artist = max(shared, key=lambda pair: (pair[0], str(pair[1])))
    same = group.get(artist, set()) | {artist}
    return artist, count, max((n for n, other in shared if other not in same), default=0)


@functools.lru_cache(maxsize=4)
def _script_evidence(dump: Path, discogs: Path, musicbrainz: Path | None) -> dict:
    """Return the catalog evidence for the dump artists whose name key has a letter of
    `_OTHER_SCRIPT`, read one time for each dump and catalog folder.

    `names`: Discogs (`discogs`) and MusicBrainz (`musicbrainz`) name keys -> artist ids. A
    Discogs name is the artist name, a name variation or a credit name (`anv`), and a
    MusicBrainz name is the artist name or an alias. `links`: Discogs id -> the ids of its
    aliases (`artist_aliases.parquet`). `titles`: dump artist key -> (catalog, best artist,
    shared titles, best count of another artist) of `_best`. A title is the `loose_key` of
    a title with a letter of `_OTHER_SCRIPT`; a title of `MAX_TITLE_ARTISTS` catalog
    artists or more, and a placeholder artist, count for nothing.
    """
    keys = dump_keys(dump)
    found: dict = {"artists": set(), "names": {}, "links": {}, "titles": {}}
    script = _OTHER_SCRIPT_SQL
    with duckdb.connect() as connection:
        connection.execute("SET memory_limit = '4GB'")
        connection.create_function("loose_key", loose_key, ["VARCHAR"], "VARCHAR")
        connection.create_function("name_key", name_key, ["VARCHAR"], "VARCHAR")
        connection.execute(
            "CREATE TEMP TABLE named AS SELECT DISTINCT c.artist_key AS artist, s.song_name "
            f"FROM {_quoted(keys / 'credits.parquet')} AS c "
            f"JOIN {_quoted(keys / 'songs.parquet')} AS s USING (source_song_id) "
            f"WHERE regexp_matches(c.artist_key, '{script}')"
        )
        found["artists"] = {
            a for (a,) in connection.sql("SELECT DISTINCT artist FROM named").fetchall()
        }
        if not found["artists"]:
            return found
        connection.execute(
            "CREATE TEMP TABLE dump_titles AS SELECT DISTINCT artist, title FROM named JOIN "
            "(SELECT song_name, loose_key(song_name) AS title FROM (SELECT DISTINCT song_name "
            f"FROM named WHERE regexp_matches(song_name, '{script}'))) USING (song_name) "
            "WHERE length(title) >= 2"
        )

        def table(folder: Path, name: str) -> str | None:
            path = folder / f"{name}.parquet"
            return _quoted(path) if path.is_file() else None

        def shared(catalog: str, select: str) -> None:
            """Count the titles that each dump artist shares with each artist of `select`."""
            connection.execute(f"CREATE OR REPLACE TEMP TABLE catalog_titles AS {select}")
            rows = connection.sql(
                "SELECT d.artist, c.artist_id, count(*) FROM dump_titles AS d "
                "JOIN catalog_titles AS c USING (title) WHERE title IN (SELECT title FROM "
                f"catalog_titles GROUP BY title HAVING count(*) < {MAX_TITLE_ARTISTS}) "
                "GROUP BY 1, 2"
            ).fetchall()
            pairs: dict[str, list] = {}
            for artist, other, count in rows:
                pairs.setdefault(artist, []).append((count, other))
            group = found["links"] if catalog == "discogs" else {}
            for artist, counts in pairs.items():
                found["titles"].setdefault(artist, {})[catalog] = _best(counts, group)

        def titled(tracks: str, columns: str) -> str:
            """Select `columns` and the title key of the tracks whose title a dump artist has."""
            return (
                f"SELECT {columns}, k.key AS title FROM {tracks} AS t JOIN (SELECT raw, "
                "loose_key(raw) AS key FROM (SELECT DISTINCT title AS raw FROM "
                f"{tracks} WHERE regexp_matches(title, '{script}'))) AS k ON t.title = k.raw "
                "WHERE k.key IN (SELECT title FROM dump_titles)"
            )

        names: dict[str, set] = {}
        sources = {"artists": "name", "artist_namevariations": "namevariation"}
        selects = [
            f"SELECT artist_id, {column} AS name FROM {path}"
            for name, column in sources.items()
            if (path := table(discogs, name))
        ]
        if (path := table(discogs, "release_artists")) and "anv" in {
            row[0] for row in connection.sql(f"DESCRIBE SELECT * FROM {path}").fetchall()
        }:
            selects.append(f"SELECT artist_id, anv FROM {path}")
        if selects:
            for number, key in connection.sql(
                f"SELECT DISTINCT artist_id, name_key(regexp_replace(name, '{_HOMONYM}', '')) "
                f"FROM ({' UNION ALL '.join(selects)}) WHERE regexp_matches(name, '{script}')"
            ).fetchall():
                names.setdefault(f"discogs:{key}", set()).add(number)
        if path := table(discogs, "artist_aliases"):
            for one, other in connection.sql(
                f"SELECT artist_id, alias_artist_id FROM {path}"
            ).fetchall():
                found["links"].setdefault(one, set()).add(other)
                found["links"].setdefault(other, set()).add(one)
        artists, track_artists, tracklist = (table(discogs, name) for name in DISCOGS_TABLES[:3])
        if artists and track_artists and tracklist:
            connection.execute(
                f"CREATE TEMP TABLE tracks AS {titled(tracklist, 't.release_id, t.track_index')}"
            )
            shared(
                "discogs",
                "SELECT DISTINCT c.artist_id, t.title FROM tracks AS t JOIN (SELECT artist_id, "
                f"release_id, CAST(NULL AS BIGINT) AS track_index FROM {artists} UNION "
                f"SELECT artist_id, release_id, track_index FROM {track_artists}) AS c "
                "ON t.release_id = c.release_id AND (c.track_index IS NULL OR "
                "c.track_index = t.track_index) WHERE c.release_id IN (SELECT release_id FROM "
                f"tracks) AND c.artist_id NOT IN {DISCOGS_PLACEHOLDERS}",
            )
        if musicbrainz is not None:
            selects = [
                f"SELECT artist_mbid, {column} AS name FROM {path}"
                for name, column in {"artists": "name", "artist_aliases": "alias"}.items()
                if (path := table(musicbrainz, name))
            ]
            if selects:
                for mbid, key in connection.sql(
                    f"SELECT DISTINCT artist_mbid, name_key(name) FROM "
                    f"({' UNION ALL '.join(selects)}) WHERE regexp_matches(name, '{script}')"
                ).fetchall():
                    names.setdefault(f"musicbrainz:{key}", set()).add(mbid)
            recordings = table(musicbrainz, "recordings")
            credits = table(musicbrainz, "recording_artists")
            if recordings and credits:
                shared(
                    "musicbrainz",
                    "SELECT DISTINCT a.artist_mbid AS artist_id, r.title FROM "
                    f"({titled(recordings, 't.recording_mbid')}) AS r JOIN {credits} AS a "
                    f"USING (recording_mbid) WHERE a.artist_mbid <> '{MUSICBRAINZ_PLACEHOLDER}'",
                )
        found["names"] = names
    return found


def script_bridges(
    dump: Path, country: Path, discogs: Path, iso3: str, musicbrainz: Path | None = None
) -> dict:
    """Identify dump artists named in another script as roster artists of the folder `country`.

    Only a dump artist key with a letter of `_OTHER_SCRIPT` that is no key of a roster
    artist is in scope, and only a roster artist whose name has no such letter. The
    evidence of Discogs comes first; MusicBrainz counts only when Discogs gives no answer:

    1. Name: every catalog artist whose name, name variation or credit name has the dump
       key is the roster artist or one of its aliases.
    2. Titles: the catalog artist that shares the most titles with the dump artist
       (`_best`) shares `MIN_SCRIPT_TITLES` or more, and `SCRIPT_DOMINANCE` times the titles
       of any other artist. That artist is the roster artist or one of its aliases. When it
       is no roster artist, the dump artist is someone else: `other_artist`.

    A dump artist is bridged when the evidence of the first catalog that answers names
    exactly one roster artist. Return `bridges` (dump key -> roster artist id) and
    `refused` (reason -> dump keys): `other_artist` and `more_than_one`.
    """
    evidence = _script_evidence(dump, discogs, musicbrainz)
    result: dict = {"bridges": {}, "refused": Counter()}
    if not evidence["artists"]:
        return result
    ids = discogs_ids(country.resolve(), discogs.resolve(), iso3)["ids"]
    with duckdb.connect() as connection:
        roster = _rows(
            schemas.read_table(schemas.COUNTRY_ARTISTS, country, connection, fill_absent=True),
            "artist_id, artist_name, musicbrainz_artist_id",
        )
    own = {key for _, name, _ in roster for key in (name_key(name), roster_key(name))}
    links = evidence["links"]
    of: dict[str, dict] = {"discogs": {}, "musicbrainz": {}}
    for artist_id, name, mbid in roster:
        if _OTHER_SCRIPT.search(name or ""):
            continue
        if artist_id in ids:
            for number in {ids[artist_id], *links.get(ids[artist_id], ())}:
                of["discogs"].setdefault(number, set()).add(artist_id)
        if mbid:
            of["musicbrainz"].setdefault(mbid, set()).add(artist_id)
    for key in sorted(evidence["artists"] - own):
        for catalog in ("discogs", "musicbrainz"):
            named = evidence["names"].get(f"{catalog}:{key}", set())
            answer: set[str] = set()
            for number in named:
                for artist_id in of[catalog].get(number, ()):
                    group = (
                        {ids[artist_id], *links.get(ids[artist_id], ())}
                        if catalog == "discogs"
                        else {number}
                    )
                    if named <= group:
                        answer.add(artist_id)
            other = False
            if catalog in evidence["titles"].get(key, {}):
                best, count, second = evidence["titles"][key][catalog]
                if count >= MIN_SCRIPT_TITLES and count >= SCRIPT_DOMINANCE * second:
                    answer |= of[catalog].get(best, set())
                    other = best not in of[catalog]
            if other:
                result["refused"]["other_artist"] += bool(answer)
            elif len(answer) > 1:
                result["refused"]["more_than_one"] += 1
            elif answer:
                result["bridges"][key] = next(iter(answer))
            if other or answer:
                break
    return result


def match_discogs(
    songs: list[dict],
    country: Path,
    discogs: Path,
    iso3: str,
    new_artists: dict | None = None,
    *,
    held: bool = False,
    identified: frozenset[str] = frozenset(),
) -> list[dict]:
    """Look for each roster_new song of `match_dump` in the Discogs tracks of its artist.

    `songs` is the `songs` list of `match_dump`. Return one row for each roster_new
    song, in the order of `songs`, with its Discogs class and, for a found track,
    the release id, track index, Discogs title, year, match method and score.
    The Discogs id of an artist is the id of the roster, or the id that `discogs_ids`
    finds by name for the country `iso3`. For such an id the row has `artist_by_name`
    true, and its match method ends with `BY_NAME`. A song is `held_loose_title` when
    the country holds a
    song of the same roster artist with the same loose title key, with or without a
    link, so one track never gets a second song under a longer title. The same holds
    inside one dump: of the songs of an artist with one loose title key, only the song
    with the shortest title is added, and the first one when two are equally short.
    A song with more than one roster artist is looked up for each artist that has a
    Discogs id; `_ARTIST_ORDER` chooses the artist, and `roster_artist_id` names it.
    An artist of `new_artists` has the Discogs id that it gives. With `held`, the songs
    are songs of the folder `country` itself (`date_held_songs`), so a song of the
    folder with the same loose title key does not hold them back.
    """
    resolved = discogs_ids(country.resolve(), discogs.resolve(), iso3)
    discogs_of, by_name = resolved["ids"], resolved["by_name"]
    discogs_of = discogs_of | {
        key: int(pair[1]) for key, pair in (new_artists or {}).items() if pair[1]
    }
    with duckdb.connect() as connection:
        held_loose = {
            (artist_id, loose_key(title))
            for artist_id, title in schemas.read_table(
                schemas.COUNTRY_SONGS, country, connection, fill_absent=True
            )
            .project("artist_id, song_name")
            .fetchall()
        }
        linked = set(
            schemas.read_table(schemas.COUNTRY_LINKS, country, connection)
            .filter("discogs_release_id IS NOT NULL")
            .project("discogs_release_id, discogs_track_index")
            .fetchall()
        )
    candidates = [song for song in songs if song["class"] == "roster_new"]
    wanted = {
        int(discogs_of[artist_id])
        for song in candidates
        for artist_id in song["roster_artist_ids"]
        if discogs_of.get(artist_id)
    }
    tracks = _discogs_tracks(discogs, sorted(wanted))
    taken: set[tuple] = set()
    indexes: dict[int, tuple[dict, dict, list[str], dict]] = {}

    def tracks_of(artist: int) -> tuple[dict, dict, list[str], dict]:
        """Return the tracks of an artist by exact key, by loose key and by bridge key."""
        if artist not in indexes:
            by_exact: dict[str, list[tuple]] = {}
            by_loose: dict[str, list[tuple]] = {}
            bridges: dict[tuple, set[str]] = {}
            for hit in tracks.get(artist, []):
                loose = loose_key(hit[0])
                by_exact.setdefault(name_key(hit[0]), []).append(hit)
                by_loose.setdefault(loose, []).append(hit)
                bridges.setdefault(("fold", fold_key(hit[0])), set()).add(loose)
                bridges.setdefault(skeleton_key(hit[0]), set()).add(loose)
            # A bridge key names a track only when one title of the artist has it.
            by_bridge = {
                key: by_loose[next(iter(titles))]
                for key, titles in bridges.items()
                if key[1] and len(titles) == 1
            }
            indexes[artist] = (by_exact, by_loose, sorted(by_loose), by_bridge)
        return indexes[artist]

    def bridge(title: str, by_exact: dict, by_loose: dict, by_bridge: dict) -> list[tuple]:
        """Return the tracks that a title meets in another spelling or script (`bridge` class)."""
        parts = [part for part in title.split(" / ") if _script(part)]
        if len(parts) > 1 and len({_script(part) for part in parts}) > 1:
            for part in parts:
                hits = by_exact.get(name_key(part)) or by_loose.get(loose_key(part))
                if hits:
                    return hits
        hits = by_bridge.get(("fold", fold_key(title)), [])
        script, skeleton = skeleton_key(title)
        if not hits and skeleton:
            others = [
                found
                for (other, key), found in by_bridge.items()
                if key == skeleton and other not in ("fold", script)
            ]
            hits = others[0] if len(others) == 1 else []
        return hits

    rows = [
        {"source_song_id": song["source_song_id"], "discogs_class": "out_of_scope"}
        for song in candidates
    ]
    added_loose: set[tuple] = set()
    # (song, roster artist) pairs whose title names a track of the artist (`catalog_title`).
    catalog: set[tuple[str, str]] = set()
    pairs = zip(candidates, rows, strict=True)

    def look(song: dict, artist_id: str) -> tuple:
        """Return the class, the hits and the close score of a song for one roster artist."""
        by_exact, by_loose, keys, by_bridge = tracks_of(int(discogs_of[artist_id]))
        exact, loose = name_key(song["song_name"]), loose_key(song["song_name"])
        kind, hits, score = "exact", by_exact.get(exact, []), None
        if not hits:
            kind, hits = "loose", by_loose.get(loose, [])
        if not hits:
            kind, hits = "bridge", bridge(song["song_name"], by_exact, by_loose, by_bridge)
        if hits:
            catalog.add((song["source_song_id"], artist_id))
        if not held and (artist_id, loose) in held_loose:
            return "held_loose_title", [], None
        if not hits:
            close = difflib.get_close_matches(loose, keys, n=1, cutoff=CLOSE_CUTOFF)
            kind, hits = "close", by_loose[close[0]] if close else []
            if close:
                score = round(100 * difflib.SequenceMatcher(None, loose, close[0]).ratio(), 1)
        if not hits:
            return "no_track", [], None
        if any((str(hit[1]), str(hit[2])) in linked for hit in hits):
            return "already_linked", [], None
        return kind, hits, score

    for song, row in sorted(pairs, key=lambda pair: len(pair[0]["song_name"])):
        looked = [
            (artist_id, *look(song, artist_id))
            for artist_id in song["roster_artist_ids"]
            if discogs_of.get(artist_id)
        ]
        if not looked:
            artists = song["roster_artist_ids"]
            if len(artists) == 1 and artists[0] in identified:
                artist = artists[0]
                kind = (
                    "held_loose_title"
                    if (artist, loose_key(song["song_name"])) in held_loose
                    else "no_track"
                )
                row.update(
                    roster_artist_id=artist,
                    discogs_artist_id=None,
                    artist_by_name=False,
                    discogs_class=kind,
                )
            continue
        artist_id, kind, hits, score = min(looked, key=lambda one: _ARTIST_ORDER.index(one[1]))
        row |= {"discogs_artist_id": str(discogs_of[artist_id]), "roster_artist_id": artist_id}
        row["artist_by_name"] = artist_id in by_name
        row["catalog_title"] = (song["source_song_id"], artist_id) in catalog
        if not hits:
            row["discogs_class"] = kind
            continue
        named = artist_id in by_name
        title, release_id, index, year = _earliest(hits)
        method, fixed = DISCOGS_METHODS.get(kind, ("dump_discogs_close_title", None))
        held_key = (artist_id, loose_key(song["song_name"]))
        if (release_id, index) in taken:
            kind = "track_taken"
        elif kind in ADDED and held_key in added_loose:
            kind = "held_loose_title"
        elif kind in ADDED:
            added_loose.add(held_key)
        row |= {
            "discogs_class": kind,
            "discogs_release_id": str(release_id),
            "discogs_track_index": str(index),
            "discogs_title": title,
            "year": year,
            "match_method": method + BY_NAME * named,
            "match_score": fixed if fixed is not None else score,
            "artist_by_name": named,
        }
        taken.add((release_id, index))
    return rows


def _musicbrainz_class(
    found: list[dict],
    songs: dict,
    country: Path,
    catalog: Path,
    secondary: discogs_roster.SecondaryArtists,
) -> None:
    """Fill missing track links and years independently, preserving Discogs evidence."""
    from songs.stage_00_ingest import year_lookup

    waiting = [
        r
        for r in found
        if r.get("roster_artist_id") in secondary.artist_ids
        and not r.get("year")
        and r["discogs_class"] in (*ADDED, "close", "no_track")
        and len(songs[r["source_song_id"]]["roster_artist_ids"]) == 1
    ]
    records, _ = year_lookup.musicbrainz_recordings(
        catalog,
        [
            (s, songs[s]["artist_name"], songs[s]["song_name"])
            for r in waiting
            if (s := r["source_song_id"])
        ],
        {},
        {r["source_song_id"]: secondary.artist_ids[r["roster_artist_id"]] for r in waiting},
    )
    with duckdb.connect() as con:
        taken = {
            x
            for (x,) in schemas.read_table(schemas.COUNTRY_LINKS, country, con)
            .filter("musicbrainz_recording_id IS NOT NULL")
            .project("musicbrainz_recording_id")
            .fetchall()
        }
    for r in sorted(
        waiting,
        key=lambda r: (
            r["discogs_class"] == "no_track",
            len(songs[r["source_song_id"]]["song_name"]),
        ),
    ):
        s = r["source_song_id"]
        if s not in records:
            continue
        _, record, year = records[s]
        if r["discogs_class"] == "no_track":
            if record in taken:
                r["discogs_class"] = "held_loose_title"
                continue
            r.update(
                discogs_class=MUSICBRAINZ_CLASS,
                discogs_release_id=None,
                discogs_track_index=None,
                discogs_title=None,
                match_method=MUSICBRAINZ_METHOD + BY_NAME * r["artist_by_name"],
                match_score=DISCOGS_METHODS["loose"][1],
            )
        taken.add(record)
        r.update(musicbrainz_recording_id=record, year=year, year_source="musicbrainz")


def _added_frames(
    dump: Path,
    country: Path,
    iso3: str,
    source: str,
    chosen: dict[str, dict],
    songs: dict,
    new_artists: dict | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return the rows of `songs.parquet` and of `links.parquet` for the chosen dump songs."""
    with duckdb.connect() as connection:
        roster = {
            row[0]: row[1:]
            for row in schemas.read_table(schemas.COUNTRY_ARTISTS, country, connection)
            .project("artist_id, artist_name, discogs_artist_id, country_tag")
            .fetchall()
        } | {
            key: (name, number, discogs_roster.COUNTRY_TAG)
            for key, (name, number) in (new_artists or {}).items()
        }
        _table(connection, "chosen_ids", "str", sorted(chosen))
        connection.execute(
            "CREATE TEMP TABLE chosen AS SELECT value AS source_song_id FROM chosen_ids"
        )
        dumped = (
            schemas.read_table(schemas.DUMP_SONGS, dump, connection)
            .filter("credit_position = 1")
            .join(connection.table("chosen"), "source_song_id")
            .project("source_song_id, song_url, song_name, lyrics, lyrics_sha256, language")
            .fetchall()
        )
    song_rows, link_rows = [], []
    for song_id, url, title, lyrics, sha, language in dumped:
        match = chosen[song_id]
        by_title = (
            (match["year_source"], match["year_basis"])
            if match.get("year_basis")
            else ("musicbrainz", TITLE_BASIS)
            if match.get("year_source") == "musicbrainz"
            else ("discogs", "discogs_earliest_release")
        )
        artist_id = match["roster_artist_id"]
        roster_name, discogs_id, tag = roster[artist_id]
        discogs_id = discogs_id or match["discogs_artist_id"]
        key = "dp_" + hashlib.sha256(f"{source}/{song_id}".encode()).hexdigest()[:20]
        shared = {
            "country_iso3": iso3,
            "song_id": key,
            "artist_id": artist_id,
            "source": source,
            "source_song_id": song_id,
            "song_url": url,
        }
        song_rows.append(
            shared
            | {
                "artist_name": roster_name,
                "song_name": title,
                "lyrics": lyrics,
                "lyrics_sha256": sha,
                "language": language,
                "year": match["year"],
                "year_source": by_title[0] if match["year"] else None,
                "year_basis": by_title[1] if match["year"] else None,
                "route": ROUTE,
                "discogs_artist_id": discogs_id,
                "country_tag": match.get("country_tag", tag),
                "musicbrainz_artist_id": match.get("musicbrainz_artist_id"),
            }
        )
        link_rows.append(
            shared
            | {
                "musicbrainz_recording_id": match.get("musicbrainz_recording_id"),
                "discogs_release_id": match["discogs_release_id"],
                "discogs_track_index": match["discogs_track_index"],
                "discogs_title": match["discogs_title"],
                "source_title": title,
                "match_method": match["match_method"],
                "match_score": match["match_score"],
            }
        )
    song_columns = [*(c.name for c in schemas.COUNTRY_SONGS.columns), "discogs_artist_id"]
    song_columns.extend(["country_tag", "musicbrainz_artist_id"])
    added = pd.DataFrame(song_rows, columns=song_columns).drop(columns=["run_id", "collected_utc"])
    links = pd.DataFrame(link_rows, columns=[c.name for c in schemas.COUNTRY_LINKS.columns])
    return added.astype({"year": "Int64"}), links.drop(columns=["run_id"])


def _ids_of_earlier_links(country: Path, named: dict[str, tuple]) -> dict[str, str]:
    """Return the Discogs id of each artist found by name that has a link in `country`.

    An import before this rule left the roster without these ids; the next import
    fills them.
    """
    with duckdb.connect() as connection:
        linked = (
            schemas.read_table(schemas.COUNTRY_LINKS, country, connection)
            .filter(f"match_method LIKE '%{BY_NAME}'")
            .project("artist_id")
            .distinct()
            .fetchall()
        )
    return {row[0]: str(named[row[0]][0]) for row in linked if row[0] in named}


_NUMBERS = re.compile(r"\d+")


def same_numbers(title: str, other: str) -> bool:
    """Return True when the two titles hold the same numbers in the same order.

    A close title match whose numbers differ ("Saludo 2010" and "Saludo 2004") was the
    most common wrong match in a sample of close matches of 2026-11-25.
    """
    return _NUMBERS.findall(title or "") == _NUMBERS.findall(other or "")


def load_reviewed_matches(root: Path | None = None) -> dict[tuple[str, ...], str]:
    """Return the decision on each reviewed catalog track.

    The key is source, country, source song id, Discogs release id and track index,
    so a decision holds only for the track that the person saw.
    """
    path = (root or paths.resolve_project_root()) / REVIEWED_FILE
    decisions: dict[tuple[str, ...], str] = {}
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or ()) != REVIEW_COLUMNS:
            raise ValueError(f"{path.name} must have the columns {', '.join(REVIEW_COLUMNS)}")
        for line in reader:
            key = tuple(line[name].strip() for name in REVIEW_COLUMNS[:5])
            if line["decision"] not in DECISIONS or not line["decided"] or not line["reason"]:
                raise ValueError(f"{path.name}: {key} needs a decision, a date and a reason")
            if key in decisions:
                raise ValueError(f"{path.name} lists {key} twice")
            decisions[key] = line["decision"]
    return decisions


def other_country_artists(
    data: Path, iso3: str, root: Path | None = None
) -> tuple[Path | None, frozenset[str]]:
    """Return the roster artists of a country that belong to another country.

    The first value is the newest complete table of artist countries of the data
    folder, or None. The second holds each `artist_id` with the decision `other_country`
    for `iso3` in that table, and each artist that `ARTIST_COUNTRIES_FILE` gives another
    country. The tracked list wins over the table for an artist that it names, as in the
    rule for eligible songs.
    """
    paths.check_iso3(iso3)
    path = (root or paths.resolve_project_root()) / ARTIST_COUNTRIES_FILE
    with path.open(encoding="utf-8", newline="") as handle:
        named = {line["artist_id"]: line["country_iso3"] for line in csv.DictReader(handle)}
    folder = paths.latest_clean_artist_country_dir(data)
    checked: set[str] = set()
    if folder is not None:
        with duckdb.connect() as connection:
            rows = (
                schemas.read_table(schemas.ARTIST_COUNTRY, folder, connection)
                .filter(f"country_iso3 = '{iso3}' AND decision = '{schemas.OTHER_COUNTRY}'")
                .project("artist_id")
                .fetchall()
            )
        checked = {row[0] for row in rows}
    tracked = {artist for artist, country in named.items() if country != iso3}
    return folder, frozenset((checked - named.keys()) | tracked)


def held_text(dump: Path, country: Path, artists: dict[str, str]) -> set[str]:
    """Return the songs of `artists` that are text copies of a held song or of an earlier song.

    `artists` maps a `source_song_id` of the dump folder `dump` to its roster artist.
    A song is a copy when a song of the folder `country` has its `text_key`, or its
    artist and its `start_key`. An earlier song is a song of `artists` with a lower
    `source_song_id` that is not a copy itself. The text of the held songs streams
    through two threads, and only the keys of the songs of `artists` stay in memory.
    """
    if not artists:
        return set()
    keys = lyric_hash.text_keys_sql()
    with duckdb.connect() as connection:
        connection.execute("SET memory_limit = '4GB'")
        connection.execute("SET threads = 2")
        connection.execute("SET preserve_insertion_order = false")
        frame = pd.DataFrame({"source_song_id": list(artists), "artist_id": list(artists.values())})
        connection.register("wanted", frame)
        schemas.read_table(schemas.DUMP_SONGS, dump, connection).filter(
            "credit_position = 1"
        ).create_view("dumped")
        connection.execute(
            f"CREATE TEMP TABLE new AS SELECT w.source_song_id, w.artist_id, {keys} "
            "FROM dumped JOIN wanted AS w USING (source_song_id)"
        )
        schemas.read_table(
            schemas.COUNTRY_SONGS, country, connection, fill_absent=True
        ).create_view("held")
        connection.execute(
            f"""
            CREATE TEMP TABLE held_keys AS
            SELECT * FROM (SELECT artist_id, {keys} FROM held)
            WHERE text_key IN (SELECT text_key FROM new)
                OR start_key IN (SELECT start_key FROM new)
            """
        )
        rows = connection.sql(
            """
            SELECT source_song_id, artist_id, text_key, start_key,
                text_key IN (SELECT text_key FROM held_keys)
                OR (artist_id, start_key) IN (SELECT (artist_id, start_key) FROM held_keys)
            FROM new ORDER BY source_song_id
            """
        ).fetchall()
    copies, texts, starts = set(), set(), set()
    for song_id, artist_id, text, start, held in rows:
        if text is None:
            continue
        if held or text in texts or (artist_id, start) in starts:
            copies.add(song_id)
        else:
            texts.add(text)
            starts.add((artist_id, start))
    return copies


def confirmed_credits(
    found: list[dict], songs: dict[str, dict], blocked: frozenset[str] | set[str]
) -> list[dict]:
    """Return the `no_track` rows of `found` whose dump credit is confirmed as the roster artist.

    `found` holds the rows of `match_discogs`, after `_musicbrainz_class`, and `songs` the
    songs of `match_dump` by `source_song_id`. A credit is one dump artist id of a song. A
    credit is confirmed as a roster artist when `MIN_CREDIT_MATCHES` or more of its songs
    of that artist, and the share `MIN_CREDIT_SHARE` of them or more, have a title of a
    catalog track of the artist: a Discogs track (`catalog_title`, also when the country
    holds the song or the track has a link) or a MusicBrainz recording. The roster artist
    needs a catalog id and must not be in `blocked`.
    """
    matched: Counter[tuple[str, str]] = Counter()
    total: Counter[tuple[str, str]] = Counter()
    for row in found:
        artist = row.get("roster_artist_id")
        if not artist:
            continue
        hit = bool(row.get("catalog_title")) or row["discogs_class"] == MUSICBRAINZ_CLASS
        for credit in songs[row["source_song_id"]].get("credits", ()):
            total[credit, artist] += 1
            matched[credit, artist] += hit

    def confirmed(credit: str, artist: str) -> bool:
        number = matched[credit, artist]
        return number >= MIN_CREDIT_MATCHES and number >= MIN_CREDIT_SHARE * total[credit, artist]

    return [
        row
        for row in found
        if row["discogs_class"] == "no_track"
        and (row.get("discogs_artist_id") or row.get("musicbrainz_artist_id"))
        and row["roster_artist_id"] not in blocked
        and any(
            confirmed(credit, row["roster_artist_id"])
            for credit in songs[row["source_song_id"]]["credits"]
        )
    ]


def not_first_release(title: str | None, text: str | None = None) -> bool:
    """Return True when a title marks a version (live, remix, demo, translation, ...) or an
    unreleased take, or a part in brackets of the text marks an unreleased take.

    A version word counts in a part in brackets, after " - ", or as the last word before a
    number or a featuring part, so "Live Forever" passes. "remix" and "version" count anywhere.
    """
    title = title or ""
    return bool(
        _VERSION_TITLE.search(title)
        or _VERSION_TITLE.search(_FEATURING.sub("", title))
        or _UNRELEASED_TITLE.search(title)
        or _UNRELEASED_TEXT.search(text or "")
    )


def _credit_years(
    data: Path,
    dump: Path,
    source: str,
    rows: list[dict],
    songs: dict,
    found: list[dict],
    country: Path,
    discogs: Path | None = None,
) -> dict[str, tuple[int, str, str]]:
    """Return (year, year source, year basis) of each row of `confirmed_credits` that has one.

    The sources and their order are those of `date_held_songs` (`year_lookup.fallback_years`):
    MusicBrainz, the Genius dump, the year that the dump prints for the song (never for
    `COMPOSITION_YEAR_SOURCES`), then the kept iTunes answers. iTunes checks an artist
    against its songs with a Discogs year: those of `found`, and those that the folder
    `country` holds. Last, with the Discogs folder `discogs`, the album that the dump
    prints for the song gives `album_year` of the Discogs artist of the row, with the year
    source `ALBUM_SOURCE` and the year basis `ALBUM_BASIS`.
    """
    from songs.stage_00_ingest import year_lookup

    if not rows:
        return {}
    ids = [row["source_song_id"] for row in rows]
    printed: dict[str, tuple[int, str]] = {}
    keys = dump_keys(dump)
    with duckdb.connect() as connection:
        _table(connection, "wanted", "str", sorted(ids))
        connection.execute(
            f"CREATE TEMP VIEW pairs AS SELECT c.source_song_id, c.artist_key, s.title_key "
            f"FROM {_quoted(keys / 'credits.parquet')} AS c "
            f"JOIN {_quoted(keys / 'songs.parquet')} AS s USING (source_song_id) "
            "WHERE c.artist_key <> '' AND s.title_key <> ''"
        )
        # The earliest year over all songs of the dump with the artist key and title key: a
        # later page of the same song is often a re-release.
        printed_rows = connection.sql(
            "SELECT w.source_song_id, min(d.year), any_value(o.album) "
            "FROM (SELECT * FROM pairs WHERE source_song_id IN (SELECT value FROM wanted)) AS w "
            "JOIN pairs AS p USING (artist_key, title_key) "
            f"JOIN {_quoted(dump / 'songs.parquet')} AS d ON d.source_song_id = p.source_song_id "
            f"JOIN {_quoted(dump / 'songs.parquet')} AS o ON o.source_song_id = w.source_song_id "
            "GROUP BY 1"
        ).fetchall()
    albums = {song_id: album for song_id, _, album in printed_rows if album}
    for song_id, year, _ in printed_rows:
        if source not in COMPOSITION_YEAR_SOURCES and year is not None:
            if is_admissible_year(year):
                printed[song_id] = (round(float(year)), source)
    known = [
        (songs[row["source_song_id"]]["artist_name"], songs[row["source_song_id"]]["song_name"], y)
        for row in found
        if row["discogs_class"] in ADDED and (y := row.get("year")) and not row.get("year_source")
    ]
    with duckdb.connect() as connection:
        _table(connection, "artists", "str", sorted({row["roster_artist_id"] for row in rows}))
        known += (
            schemas.read_table(schemas.COUNTRY_SONGS, country, connection, fill_absent=True)
            .filter(
                "year_source = 'discogs' AND year IS NOT NULL AND song_name IS NOT NULL "
                "AND artist_id IN (SELECT value FROM artists)"
            )
            .project("artist_name, song_name, year")
            .fetchall()
        )
    years, _, _, _ = year_lookup.fallback_years(
        data,
        [(s, songs[s]["artist_name"], songs[s]["song_name"]) for s in ids],
        printed,
        known,
        {r["source_song_id"]: int(r["discogs_artist_id"]) for r in rows if r["discogs_artist_id"]},
        {r["source_song_id"]: m for r in rows if (m := r.get("musicbrainz_artist_id"))},
    )
    left = [
        r
        for r in rows
        if r["source_song_id"] not in years
        and r["source_song_id"] in albums
        and r.get("discogs_artist_id")
    ]
    if discogs is not None and left:
        releases = artist_releases(discogs, [int(r["discogs_artist_id"]) for r in left])
        for row in left:
            song_id = row["source_song_id"]
            year = album_year(releases.get(int(row["discogs_artist_id"]), []), albums[song_id])
            if year is not None:
                years[song_id] = (year, ALBUM_SOURCE, ALBUM_BASIS)
    return years


def confirmed_artists(data: Path, iso3: str, limit: int = 300) -> list[str]:
    """Return the names of the roster artists of a country that can have a confirmed credit.

    Such an artist has a Discogs or MusicBrainz id, at least `MIN_CREDIT_MATCHES` held songs
    with a catalog link, no tag `UNVERIFIED_TAG`, and is not of another country
    (`other_country_artists`). The artists with the most linked songs come first; the
    list has at most `limit` names. It reads no dump.
    """
    country = paths.latest_country_songs_dir(data, paths.check_iso3(iso3))
    if country is None:
        raise FileNotFoundError(f"no songs folder of {iso3}")
    _, other = other_country_artists(data, iso3)
    with duckdb.connect() as connection:
        schemas.read_table(schemas.COUNTRY_ARTISTS, country, connection).create_view("roster")
        schemas.read_table(schemas.COUNTRY_LINKS, country, connection).create_view("links")
        rows = connection.sql(
            f"""
            SELECT r.artist_id, any_value(r.artist_name), count(DISTINCT l.song_id) AS n
            FROM roster r JOIN links l USING (artist_id)
            WHERE (r.discogs_artist_id IS NOT NULL OR r.musicbrainz_artist_id IS NOT NULL)
                AND coalesce(r.country_tag, '') <> '{UNVERIFIED_TAG}'
                AND (l.discogs_release_id IS NOT NULL OR l.musicbrainz_recording_id IS NOT NULL)
            GROUP BY 1 HAVING n >= {MIN_CREDIT_MATCHES} ORDER BY n DESC, 1
            """
        ).fetchall()
    return [name for artist, name, _ in rows if artist not in other][:limit]


def drop_confirmed(
    data: Path, iso3: str, day: str, *, write: bool = False, countries: Path | None = None
) -> dict:
    """Count, and with `write` leave out, the confirmed-credit songs that the rule now refuses.

    A song is left out when a link with the match method `CONFIRMED_METHOD` and a run id of
    the day `day` (YYYYMMDD) added it, and `not_first_release` holds for its title and text.
    Return `songs` (before), `confirmed` (the songs of such links), `dropped`, and `path`: the
    new folder `lyrics/<ISO3>/songs/<run id>/` without them and their links, or None with no
    `write` or nothing to leave out. The run record has the route `CONFIRMED_DROP_ROUTE`.
    """
    code = paths.check_iso3(iso3)
    if not re.fullmatch(r"\d{8}", day):
        raise ValueError(f"{day} is not a day name YYYYMMDD")
    earlier = paths.latest_country_songs_dir(data, code)
    if earlier is None:
        raise FileNotFoundError(f"no songs folder of {code}")
    with duckdb.connect() as connection:
        schemas.read_table(schemas.COUNTRY_SONGS, earlier, connection).create_view("songs")
        schemas.read_table(schemas.COUNTRY_LINKS, earlier, connection).create_view("links")
        schemas.read_table(schemas.COUNTRY_ARTISTS, earlier, connection).create_view("artists")
        rows = connection.execute(
            "SELECT song_id, song_name, lyrics FROM songs WHERE song_id IN (SELECT song_id FROM "
            f"links WHERE match_method = '{CONFIRMED_METHOD}' AND starts_with(run_id, '{day}'))"
        ).fetchall()
        refused = sorted(song for song, title, text in rows if not_first_release(title, text))
        _table(connection, "refused", "str", refused)
        (before,) = connection.execute("SELECT count(*) FROM songs").fetchall()[0]
        confirmed, dropped = len(rows), len(refused)
        result = {"songs": before, "confirmed": confirmed, "dropped": dropped}
        if not write or not dropped:
            return result | {"path": None}
        with run_records.record_run(
            code, CONFIRMED_DROP_ROUTE, CONFIRMED_DROP_SOURCE, countries=countries
        ) as record:
            if earlier.name >= record.run_id:
                raise ValueError(f"{earlier} is not older than this run ({record.run_id})")
            out = paths.country_songs_dir(data, code, record.run_id)
            out.mkdir(parents=True, exist_ok=False)
            gone = "ANTI JOIN (SELECT value AS song_id FROM refused) USING (song_id)"
            connection.sql(f"SELECT * FROM songs {gone}").create_view("new_songs")
            schemas.write_table(schemas.COUNTRY_SONGS, connection.table("new_songs"), out)
            schemas.write_table(
                schemas.COUNTRY_LINKS, connection.sql(f"SELECT * FROM links {gone}"), out
            )
            artists = connection.sql(
                "SELECT a.* REPLACE (CAST(coalesce(n.songs, 0) AS INTEGER) AS songs) "
                "FROM artists AS a LEFT JOIN (SELECT artist_id, count(*) AS songs "
                "FROM new_songs GROUP BY artist_id) AS n USING (artist_id)"
            )
            schemas.write_table(schemas.COUNTRY_ARTISTS, artists, out)
            manifests.write_manifest(
                data,
                out,
                "country_songs",
                country_iso3=code,
                run_id=record.run_id,
                inputs=[paths.data_relative(data, earlier)],
                counts={
                    "songs_before": before,
                    "songs": before - dropped,
                    "songs_dropped": dropped,
                    "confirmed_credit_songs": confirmed,
                },
                notes=(
                    f"The earlier folder without the songs of {CONFIRMED_METHOD} links of "
                    f"runs of {day} whose title or text marks a version or an unreleased take "
                    "(songs.stage_00_ingest.dump_match.drop_confirmed)."
                ),
            )
            record.rows_added, record.requests_sent, record.limits_hit = 0, 0, {}
            record.songs_attempted, record.songs_accepted = confirmed, dropped
            record.songs_rejected = {}
            record.notes = (
                f"{dropped} of {confirmed} confirmed-credit songs of runs of {day} were left "
                f"out as {CONFIRMED_VARIANT}. No song was added."
            )
    return result | {"path": out}


def would_add(
    dump: Path,
    country: Path,
    discogs: Path,
    source: str,
    iso3: str,
    reviewed: dict[tuple[str, ...], str] | None = None,
    other_country: frozenset[str] = frozenset(),
    new_artists: dict | None = None,
    musicbrainz: Path | None = None,
    *,
    year_range: tuple[int, int] | None = None,
    verified_catalog: bool = False,
) -> dict:
    """Decide which songs of the dump folder `dump` an import adds to the folder `country`.

    A song is added when `match_discogs` gives it the class `exact` or `loose`, or
    the class `close` and `REVIEWED_FILE` accepts it for the same Discogs track. A
    `close` song that `REVIEWED_FILE` does not name is added when `same_numbers` holds.
    `reviewed` replaces the decisions of that file (for tests). Such a song of a roster
    artist in `other_country` (`other_country_artists`) is not added; it gets the class
    `ARTIST_OTHER_COUNTRY`. Of the songs left, a text copy (`held_text`) gets the class
    `HELD_TEXT`. Return the songs read (`songs_in`), the chosen songs with
    their Discogs rows (`chosen`), every other song counted by class (`rejected`), and
    the chosen songs counted by
    year (`by_year`, and `no_year` for a song with no year). `by_name` counts the
    chosen songs whose artist got its Discogs id by name (`discogs_ids`). The chosen
    songs and the rejected songs add up to `songs_in`. The artists of `new_artists`
    (`discogs_roster.new_artists`) count as roster artists; `new_artists` of the result
    holds those of them that get a song.

    With a MusicBrainz folder `musicbrainz`, a song with no Discogs track is added too
    when `_musicbrainz_class` confirms it. Such a song has the class `MUSICBRAINZ_CLASS`,
    and `by_musicbrainz` of the result counts the chosen ones. With `year_range`, keep only
    matches whose catalog year falls between the two endpoints, inclusive.

    Without `verified_catalog`, a `no_track` song of `confirmed_credits` gets the class
    `CONFIRMED_CLASS` and the year, year source and year basis of `_credit_years`, or the
    class `CONFIRMED_NO_YEAR` when no source has a year. Such a song whose title or text marks
    a version or an unreleased take (`not_first_release`) gets the class `CONFIRMED_VARIANT`.
    The artists of `other_country` and
    the roster artists with the tag `UNVERIFIED_TAG` take no part. `by_confirmed_credit`
    counts the chosen songs of `CONFIRMED_CLASS`.
    """
    secondary = discogs_roster.SecondaryArtists()
    variants = variant_keys(country, discogs, iso3, dump)
    new_artists = dict(new_artists or {})
    restricted = set()
    if musicbrainz is not None:
        secondary = discogs_roster.secondary_artists(
            country.parents[3], country, iso3, discogs, musicbrainz, new_artists
        )
        new_artists.update(secondary.added)
        with duckdb.connect() as con:
            restricted = {
                a
                for (a,) in schemas.read_table(schemas.COUNTRY_ARTISTS, country, con)
                .filter(f"country_tag='{discogs_roster.MUSICBRAINZ_TAG}'")
                .project("artist_id")
                .fetchall()
            }
        restricted.update(secondary.added)
        variants = {k: v for k, v in variants.items() if v not in restricted}
        variants.update({k: v for k, v in secondary.variants.items() if variants.get(k, v) == v})
    scripts: dict = {"bridges": {}, "refused": Counter()}
    if not verified_catalog:
        scripts = script_bridges(dump, country, discogs, iso3, musicbrainz)
    bridges = {k: v for k, v in scripts["bridges"].items() if v not in restricted}
    variants = bridges | variants
    result = match_dump(
        dump, country, new_artists=new_artists, variants=variants, restricted=frozenset(restricted)
    )
    track_artists = new_artists | {a: (None, n) for a, n in secondary.discogs_ids.items()}
    found = match_discogs(
        result["songs"],
        country,
        discogs,
        iso3,
        track_artists,
        identified=frozenset(secondary.artist_ids),
    )
    reviewed = load_reviewed_matches() if reviewed is None else reviewed

    titles = {song["source_song_id"]: song["song_name"] for song in result["songs"]}
    if musicbrainz is not None:
        _musicbrainz_class(
            found,
            {s["source_song_id"]: s for s in result["songs"]},
            country,
            musicbrainz,
            secondary,
        )
        for row in found:
            artist = row.get("roster_artist_id")
            if artist in secondary.artist_ids:
                row["musicbrainz_artist_id"] = secondary.artist_ids[artist]
            if artist in secondary.added:
                row["country_tag"] = discogs_roster.MUSICBRAINZ_TAG

    def track_decision(row: dict) -> str | None:
        key = (source, iso3, row["source_song_id"], row.get("discogs_release_id", ""))
        return reviewed.get((*key, row.get("discogs_track_index", "")))

    def accepted(row: dict) -> bool:
        decision = track_decision(row)
        if decision is not None:
            return decision == "accept"
        return same_numbers(titles[row["source_song_id"]], row.get("discogs_title", ""))

    def adds(row: dict) -> bool:
        if row["discogs_class"] in (*ADDED, MUSICBRAINZ_CLASS, CONFIRMED_CLASS):
            return True
        return row["discogs_class"] == "close" and accepted(row)

    for row in found:
        if row["discogs_class"] in ADDED and track_decision(row) == "reject":
            row["discogs_class"] = "review_rejected"
        elif row.get("roster_artist_id") in other_country and adds(row):
            row["discogs_class"] = ARTIST_OTHER_COUNTRY
    if not verified_catalog:
        songs = {song["source_song_id"]: song for song in result["songs"]}
        with duckdb.connect() as con:
            unverified = {
                a
                for (a,) in schemas.read_table(schemas.COUNTRY_ARTISTS, country, con)
                .filter(f"country_tag = '{UNVERIFIED_TAG}'")
                .project("artist_id")
                .fetchall()
            }
        credited = confirmed_credits(found, songs, other_country | unverified)
        with duckdb.connect() as connection:
            _table(connection, "wanted", "str", sorted(r["source_song_id"] for r in credited))
            texts = dict(
                connection.sql(
                    "SELECT source_song_id, any_value(lyrics) FROM "
                    f"{_quoted(dump / 'songs.parquet')} "
                    "WHERE source_song_id IN (SELECT value FROM wanted) GROUP BY 1"
                ).fetchall()
            )
        for row in credited:
            if not_first_release(titles[row["source_song_id"]], texts.get(row["source_song_id"])):
                row["discogs_class"] = CONFIRMED_VARIANT
        credited = [row for row in credited if row["discogs_class"] != CONFIRMED_VARIANT]
        years = _credit_years(
            country.parents[3], dump, source, credited, songs, found, country, discogs
        )
        # One song per roster artist and loose title, as `match_discogs` keeps for a track.
        seen = {
            (row["roster_artist_id"], loose_key(titles[row["source_song_id"]]))
            for row in found
            if adds(row)
        }
        for row in sorted(credited, key=lambda row: row["source_song_id"]):
            title = (row["roster_artist_id"], loose_key(titles[row["source_song_id"]]))
            if title in seen:
                row["discogs_class"] = "held_loose_title"
                continue
            seen.add(title)
            if row["source_song_id"] not in years:
                row["discogs_class"] = CONFIRMED_NO_YEAR
                continue
            year, year_source, basis = years[row["source_song_id"]]
            row.update(
                discogs_class=CONFIRMED_CLASS,
                year=year,
                year_source=year_source,
                year_basis=basis,
                discogs_release_id=None,
                discogs_track_index=None,
                discogs_title=None,
                match_method=CONFIRMED_METHOD,
                match_score=None,
            )
    verified_rejections: Counter[str] = Counter()
    if verified_catalog:
        from songs.stage_00_ingest.catalog_comparison import artist_origins

        accepted_rows = [
            (
                row,
                (
                    int(row["discogs_artist_id"]) if row.get("discogs_artist_id") else None,
                    row.get("musicbrainz_artist_id"),
                ),
            )
            for row in found
            if adds(row)
        ]
        origins = artist_origins(
            country.parents[3], discogs, musicbrainz, {identity for _, identity in accepted_rows}
        )
        for row, identity in accepted_rows:
            if origins.get(identity) != iso3:
                row["discogs_class"] = "unverified_artist_country"
            elif not row.get("year"):
                row["discogs_class"] = "catalog_year_missing"
            else:
                continue
            verified_rejections[row["discogs_class"]] += 1
    names = {song["source_song_id"]: song["artist_name"] for song in result["songs"]}
    for row in found:
        name, method = names[row["source_song_id"]], row.get("match_method")
        keys = {name_key(name), name_key(lead_artist(name))}
        row["artist_by_script"] = bool(method) and any(
            bridges.get(key) == row.get("roster_artist_id") for key in keys
        )
        if row["artist_by_script"] and method:
            bare = method.removesuffix(BY_NAME)
            row["match_method"] = bare + BY_SCRIPT + (BY_NAME if bare != method else "")
    copies = held_text(
        dump,
        country,
        {row["source_song_id"]: row["roster_artist_id"] for row in found if adds(row)},
    )
    year_rejections: Counter[str] = Counter()
    for row in found:
        if row["source_song_id"] in copies:
            row["discogs_class"] = HELD_TEXT
        elif year_range is not None and adds(row):
            year = row["year"]
            if year is None or not year_range[0] <= year <= year_range[1]:
                reason = "no_catalog_year" if year is None else "outside_requested_years"
                row["discogs_class"] = reason
                year_rejections[reason] += 1
    chosen = {row["source_song_id"]: row for row in found if adds(row)}
    close_accepted = sum(row["discogs_class"] == "close" for row in chosen.values())
    discogs_counts = Counter(row["discogs_class"] for row in found)
    discogs_counts["close"] -= close_accepted
    years = Counter(row["year"] for row in chosen.values())
    no_year = years.pop(None, 0)
    return {
        "songs_in": result["songs_in"],
        "songs": {song["source_song_id"]: song for song in result["songs"]},
        "chosen": chosen,
        "close_accepted": close_accepted,
        "by_name": sum(row["artist_by_name"] for row in chosen.values()),
        "by_musicbrainz": sum(row["discogs_class"] == MUSICBRAINZ_CLASS for row in chosen.values()),
        "by_confirmed_credit": sum(
            row["discogs_class"] == CONFIRMED_CLASS for row in chosen.values()
        ),
        "by_album": sum(row.get("year_basis") == ALBUM_BASIS for row in chosen.values()),
        "by_script": sum(row["artist_by_script"] for row in chosen.values()),
        "script_artists": len(bridges),
        "script_refused": dict(scripts["refused"]),
        "new_artists": {
            row["roster_artist_id"]: new_artists[row["roster_artist_id"]]
            for row in chosen.values()
            if row["roster_artist_id"] in (new_artists or {})
        },
        "rejected": {
            **{name: result["counts"][name] for name in CLASSES if name != "roster_new"},
            **result["left_out"],
            **{name: discogs_counts[name] for name in DISCOGS_CLASSES if name not in ADDED},
            "review_rejected": discogs_counts["review_rejected"],
            ARTIST_OTHER_COUNTRY: discogs_counts[ARTIST_OTHER_COUNTRY],
            HELD_TEXT: discogs_counts[HELD_TEXT],
            CONFIRMED_NO_YEAR: discogs_counts[CONFIRMED_NO_YEAR],
            CONFIRMED_VARIANT: discogs_counts[CONFIRMED_VARIANT],
            **year_rejections,
            **verified_rejections,
        },
        "by_year": dict(sorted(years.items())),
        "no_year": no_year,
    }


def by_decade(by_year: dict[int, int]) -> dict[int, int]:
    """Return counts by decade from counts by year. The key is the first year of the decade."""
    decades: Counter = Counter()
    for year, number in by_year.items():
        decades[year // 10 * 10] += number
    return dict(sorted(decades.items()))


def _discogs_folder(data: Path, discogs: Path | None) -> Path:
    """Return the Discogs folder: the one given, or the newest complete catalog folder."""
    found = discogs or paths.latest_clean_catalog_dir(data, "discogs")
    if found is None:
        raise FileNotFoundError(
            "no Discogs tables: name a folder, or put a complete "
            "clean/catalog/discogs/<YYYYMMDD>/ in the data folder"
        )
    return found


def survey(
    data: Path,
    iso3: str,
    sources: list[str],
    discogs: Path | None = None,
    *,
    verified_catalog: bool = False,
) -> list[dict]:
    """Estimate, for each source, what an import of its newest dump adds to a country.

    The function only reads: it writes no folder and no run record. Return one row
    for each source, in the order given. A source with no complete dump in the data
    folder has `dump` None and no counts. Every other row has the dump folder, the
    songs read (`songs_in`), the songs that `import_dump` would add (`would_add`),
    how many of them have an artist whose Discogs id was found by name
    (`would_add_by_name`), how many have no Discogs track and a MusicBrainz recording of
    their roster artist (`would_add_by_musicbrainz`), how many have no catalog track and a
    confirmed dump credit (`would_add_by_confirmed_credit`), the artists of
    `discogs_roster.new_artists` that would join
    the roster (`would_add_new_artists`), those songs by year (`by_year`, `no_year`),
    every other song by class (`rejected`), and the seconds that the estimate took.
    `discogs` defaults to the newest complete `clean/catalog/discogs/<YYYYMMDD>/`.
    """
    country = paths.latest_country_songs_dir(data, iso3)
    if country is None:
        raise FileNotFoundError(f"no songs folder of {iso3}")
    discogs = _discogs_folder(data, discogs)
    _, other_country = other_country_artists(data, iso3)
    rows = []
    for source in sources:
        dump = paths.latest_clean_dump_dir(data, source)
        if dump is None:
            rows.append({"source": source, "dump": None})
            continue
        start = time.monotonic()
        new_artists = discogs_roster.new_artists(data, discogs, iso3, dump=dump)
        plan = would_add(
            dump,
            country,
            discogs,
            source,
            iso3,
            None,
            other_country,
            new_artists,
            paths.latest_clean_catalog_dir(data, "musicbrainz"),
            verified_catalog=verified_catalog,
        )
        rows.append(
            {
                "source": source,
                "dump": paths.data_relative(data, dump),
                "songs_in": plan["songs_in"],
                "would_add": len(plan["chosen"]),
                "would_add_by_name": plan["by_name"],
                "would_add_by_musicbrainz": plan["by_musicbrainz"],
                "would_add_by_confirmed_credit": plan["by_confirmed_credit"],
                "would_add_by_album": plan["by_album"],
                "would_add_by_script": plan["by_script"],
                "artists_by_script": plan["script_artists"],
                "artists_refused_by_script": plan["script_refused"],
                "would_add_new_artists": len(plan["new_artists"]),
                "by_year": plan["by_year"],
                "no_year": plan["no_year"],
                "rejected": plan["rejected"],
                "seconds": round(time.monotonic() - start, 1),
            }
        )
    return rows


def gaps(data: Path, iso3: str, discogs: Path | None = None) -> dict:
    """Count, for each year, the songs that a country holds and the tracks that it lacks.

    The function only reads the newest songs folder of the country and the Discogs
    tables. A wanted pair is one roster artist with a Discogs id and one loose title
    key of a Discogs track of that artist. A pair is left out as `pairs_linked` when
    a track of the pair has a link in the country, and as `pairs_held` when the
    country holds a song of the artist with that title key. The year of a pair is
    the earliest year of its tracks. Two roster rows with one Discogs id are one
    artist. The Discogs ids are those of `discogs_ids`: `artists_by_name` counts the
    roster artists whose id was found by name. `artists_no_discogs_id` counts the
    artists that stay without an id, which the dump route cannot serve, and
    `artists_no_id_reasons` counts them by reason. A track whose title has no key
    is counted in `tracks_no_title_key`.
    """
    country = paths.latest_country_songs_dir(data, iso3)
    if country is None:
        raise FileNotFoundError(f"no songs folder of {iso3}")
    discogs = _discogs_folder(data, discogs)
    with duckdb.connect() as connection:
        songs = schemas.read_table(schemas.COUNTRY_SONGS, country, connection, fill_absent=True)
        held_years = dict(songs.aggregate("year, count(*)").fetchall())
        held_titles = songs.project("artist_id, song_name").fetchall()
        artists = len(schemas.read_table(schemas.COUNTRY_ARTISTS, country, connection))
        linked = set(
            schemas.read_table(schemas.COUNTRY_LINKS, country, connection)
            .filter("discogs_release_id IS NOT NULL")
            .project("discogs_release_id, discogs_track_index")
            .fetchall()
        )
    resolved = discogs_ids(country.resolve(), discogs.resolve(), iso3)
    discogs_of = resolved["ids"]
    held = {
        (discogs_of[artist_id], loose_key(title))
        for artist_id, title in held_titles
        if artist_id in discogs_of
    }
    tracks = _discogs_tracks(discogs, sorted(set(discogs_of.values())))
    earliest: dict[tuple[int, str], int | None] = {}
    with_link: set[tuple[int, str]] = set()
    tracks_in = no_key = 0
    for artist, found in tracks.items():
        for title, release_id, index, year in found:
            tracks_in += 1
            pair = (artist, loose_key(title))
            if not pair[1]:
                no_key += 1
                continue
            years = [value for value in (earliest.get(pair), year) if value is not None]
            earliest[pair] = min(years, default=None)
            if (str(release_id), str(index)) in linked:
                with_link.add(pair)
    held_pairs = (held & set(earliest)) - with_link
    wanted = Counter(
        year for pair, year in earliest.items() if pair not in with_link and pair not in held_pairs
    )
    held_no_year = held_years.pop(None, 0)
    wanted_no_year = wanted.pop(None, 0)
    return {
        "songs_folder": paths.data_relative(data, country),
        "songs": sum(held_years.values()) + held_no_year,
        "held_by_year": dict(sorted(held_years.items())),
        "held_no_year": held_no_year,
        "artists": artists,
        "artists_by_name": len(resolved["by_name"]),
        "artists_no_discogs_id": artists - len(discogs_of),
        "artists_no_id_reasons": {
            name: resolved[name]
            for name in (
                "none_found",
                "more_than_one",
                "id_taken",
                "no_home_release",
                "no_name_key",
            )
        },
        "tracks_in": tracks_in,
        "tracks_no_title_key": no_key,
        "pairs": len(earliest),
        "pairs_linked": len(with_link),
        "pairs_held": len(held_pairs),
        "wanted": sum(wanted.values()) + wanted_no_year,
        "wanted_by_year": dict(sorted(wanted.items())),
        "wanted_no_year": wanted_no_year,
    }


def import_dump(
    data: Path,
    source: str,
    iso3: str,
    discogs: Path | None = None,
    *,
    discogs_label: str | None = None,
    discogs_only: bool = False,
    countries: Path | None = None,
    reviewed: dict[tuple[str, ...], str] | None = None,
    repeat_reason: str | None = None,
    year_range: tuple[int, int] | None = None,
    verified_catalog: bool = False,
) -> dict:
    """Add the songs of the newest dump that match a Discogs track of their roster artist.

    `would_add` chooses the songs. The command writes a new folder
    `lyrics/<ISO3>/songs/<run id>/` with the earlier rows and the added songs and
    links, its manifest, and the run record. `discogs` defaults to the newest
    complete `clean/catalog/discogs/<YYYYMMDD>/`. A Discogs folder inside the data
    folder is an input of the manifest. For a folder outside the data folder,
    `discogs_label` names it in the manifest notes. `reviewed` replaces the
    decisions of `REVIEWED_FILE` (for tests). Every other song of the dump is
    counted in the run record with its class. The manifest notes name the table of
    artist countries that the import read (`other_country_artists`). With a complete
    `clean/catalog/musicbrainz/<YYYYMMDD>/` in the data folder, the import also adds the
    songs that `would_add` gives the class `MUSICBRAINZ_CLASS`; that folder is then an
    input of the manifest. A second run of
    the same dump for the same country needs `repeat_reason`; the reason goes to the
    notes of the record.
    """
    if year_range is not None and year_range[0] > year_range[1]:
        raise ValueError("the first requested year must not exceed the last")
    paths.check_iso3(iso3)
    dump = paths.latest_clean_dump_dir(data, source)
    earlier = paths.latest_country_songs_dir(data, iso3)
    if dump is None or earlier is None:
        raise FileNotFoundError(f"no dump of {source} or no songs folder of {iso3}")
    discogs = _discogs_folder(data, discogs).resolve()
    catalog = (
        [paths.data_relative(data.resolve(), discogs)]
        if discogs.is_relative_to(data.resolve())
        else []
    )
    discogs_label = catalog[0] if catalog else discogs_label or discogs.name
    bulk_file = paths.data_relative(data, dump)
    with run_records.record_run(
        iso3,
        ROUTE,
        source,
        countries=countries,
        bulk_file=bulk_file,
        repeat_reason=repeat_reason,
    ) as record:
        if earlier.name >= record.run_id:
            raise ValueError(f"{earlier} is not older than this run ({record.run_id})")
        manifests.read_manifest(dump)
        manifests.read_manifest(earlier)
        table, other_country = other_country_artists(data, iso3)
        new_artists = discogs_roster.new_artists(data, discogs, iso3, dump=dump)
        musicbrainz = None if discogs_only else paths.latest_clean_catalog_dir(data, "musicbrainz")
        plan = would_add(
            dump,
            earlier,
            discogs,
            source,
            iso3,
            reviewed,
            other_country,
            new_artists,
            musicbrainz,
            year_range=year_range,
            verified_catalog=verified_catalog,
        )
        by_musicbrainz, by_credit = plan["by_musicbrainz"], plan["by_confirmed_credit"]
        if musicbrainz is not None:
            from songs.stage_00_ingest.catalog_comparison import codes_file

            catalog.append(paths.data_relative(data, musicbrainz))
            if (musicbrainz / "areas.parquet").is_file() and (
                musicbrainz / "artist_area_links.parquet"
            ).is_file():
                catalog.append(paths.data_relative(data, codes_file(data).parent))
        rejected, close_accepted, by_name = (
            plan["rejected"],
            plan["close_accepted"],
            plan["by_name"],
        )
        added, links = _added_frames(
            dump, earlier, iso3, source, plan["chosen"], plan["songs"], plan["new_artists"]
        )
        out = paths.country_songs_dir(data, iso3, record.run_id)
        out.mkdir(parents=True, exist_ok=False)
        named = discogs_ids(earlier.resolve(), discogs, iso3)["by_name"]
        counts = review_workbooks.write_country_songs(
            added,
            earlier,
            out,
            record.run_id,
            record.started_utc,
            links,
            _ids_of_earlier_links(earlier, named),
        )
        mb_new = {
            r["roster_artist_id"]
            for r in plan["chosen"].values()
            if r.get("country_tag") == discogs_roster.MUSICBRAINZ_TAG
        }
        dg_new = plan["new_artists"].keys() - mb_new
        year_note = f" Requested years: {year_range[0]}-{year_range[1]}." if year_range else ""
        if year_note:
            record.notes = (record.notes + year_note).strip()
        manifests.write_manifest(
            data,
            out,
            "country_songs",
            country_iso3=iso3,
            run_id=record.run_id,
            inputs=[bulk_file, paths.data_relative(data, earlier), *catalog],
            counts=counts
            | {f"dump_songs_{name}": value for name, value in rejected.items()}
            | {"dump_songs_close_accepted": close_accepted}
            | {"dump_songs_added_artist_by_name": by_name}
            | {"dump_songs_added_by_musicbrainz": by_musicbrainz}
            | {"dump_songs_added_by_confirmed_credit": by_credit}
            | {"dump_songs_dated_by_album": plan["by_album"]}
            | {"dump_songs_added_artist_by_script": plan["by_script"]}
            | {"dump_artists_by_script": plan["script_artists"]}
            | {f"dump_artists_refused_by_script_{k}": v for k, v in plan["script_refused"].items()}
            | {
                "artists_added_by_discogs_home_rule": len(dg_new),
                "artists_added_by_musicbrainz_area": len(mb_new),
            },
            notes=(
                f"Songs of {bulk_file} with a catalog track of their roster artist. "
                f"Discogs tables: {discogs_label}."
                + year_note
                + (f" Artist countries: {paths.data_relative(data, table)}." if table else "")
            ),
        )
        record.rows_added = counts["songs_added"]
        record.requests_sent, record.limits_hit = 0, {}
        record.songs_attempted = plan["songs_in"]
        record.songs_accepted = len(added)
        record.songs_rejected = {name: value for name, value in rejected.items() if value}
        record.artists_attempted = int(added["artist_id"].nunique())
        if verified_catalog:
            record.notes = f"{record.notes} Required catalog evidence for country and year.".strip()
        if rejected["close"]:
            record.known_gaps.append(
                f"close: {rejected['close']} songs match a Discogs title by close "
                "spelling, but the numbers of the titles differ or a person rejected them"
            )
        if by_musicbrainz:
            record.notes = (
                f"{record.notes} {by_musicbrainz} songs added with no Discogs track: "
                "MusicBrainz has their recording under the identified "
                f"roster artist (match method {MUSICBRAINZ_METHOD}, year_basis "
                f"{TITLE_BASIS})."
            ).strip()
        if by_credit or rejected[CONFIRMED_NO_YEAR]:
            record.notes = (
                f"{record.notes} {by_credit} songs added with no catalog track: their dump "
                f"credit is confirmed as the roster artist (match method {CONFIRMED_METHOD}); "
                f"{plan['by_album']} of them took the year of their album in Discogs "
                f"(year_basis {ALBUM_BASIS}). "
                f"{rejected[CONFIRMED_NO_YEAR]} such songs had no year "
                f"({CONFIRMED_NO_YEAR}), and {rejected[CONFIRMED_VARIANT]} were a version "
                f"or an unreleased take ({CONFIRMED_VARIANT})."
            ).strip()
        if by_name:
            record.notes = (
                f"{record.notes} {by_name} songs added for artists whose Discogs id was "
                f"found by name (their match method ends with {BY_NAME})."
            ).strip()
        if plan["script_artists"] or plan["script_refused"]:
            refused = ", ".join(f"{k} {v}" for k, v in sorted(plan["script_refused"].items()))
            record.notes = (
                f"{record.notes} {plan['script_artists']} dump artists named in another script "
                f"were identified as roster artists (script_bridges); {plan['by_script']} of the "
                f"added songs are theirs (match method with {BY_SCRIPT}). Dump artists refused: "
                f"{refused or 'none'}."
            ).strip()
        if plan["new_artists"]:
            record.notes = (
                f"{record.notes} New roster artists from Discogs: {len(dg_new)}. "
                f"New roster artists from the MusicBrainz area: {len(mb_new)}."
            ).strip()
        if close_accepted:
            record.notes = (
                f"{record.notes} {close_accepted} close matches added: the titles hold the "
                f"same numbers, or {REVIEWED_FILE.as_posix()} accepts them."
            ).strip()
    return {"path": out, "songs_attempted": plan["songs_in"], "rejected": rejected, **counts}


_PAGE_SQL = "rtrim(regexp_replace(lower(song_url), '^https?://[^/]+', ''), '/')"


def _page(url: object) -> str:
    """Return the path of a page address in small letters, as `_PAGE_SQL` does, or ""."""
    return re.sub(r"^https?://[^/]+", "", url.lower()).rstrip("/") if isinstance(url, str) else ""


def _linked_master_dates(
    discogs: Path,
    links: list[tuple],
    artist_ids: dict[str, int],
    years: set[int],
) -> dict[str, dict]:
    """Return a master date only for an exact, credited track on an undated release."""
    rows = [
        (s, int(r), int(t), artist_ids[s])
        for s, r, t in links
        if s in artist_ids and str(r).isdigit() and str(t).isdigit()
    ]
    if not rows:
        return {}
    with duckdb.connect(config={"memory_limit": "4GB", "threads": "2"}) as connection:
        connection.register(
            "links",
            pd.DataFrame(rows, columns=["song_id", "release_id", "track_index", "artist_id"]),
        )

        def q(table: str) -> str:
            return _quoted(discogs / f"{table}.parquet")

        found = connection.execute(
            f"""
            SELECT l.song_id, l.artist_id, min(m.year) AS year
            FROM links l
            LEFT JOIN {q("releases")} r USING (release_id)
            LEFT JOIN {q("masters")} m USING (master_id)
            LEFT JOIN {q("release_tracklist")} t USING (release_id, track_index)
            WHERE t.title IS NOT NULL AND (
                EXISTS (SELECT 1 FROM {q("release_artists")} a
                    WHERE a.release_id = l.release_id AND a.artist_id = l.artist_id)
                OR EXISTS (SELECT 1 FROM {q("release_track_artists")} a
                    WHERE a.release_id = l.release_id AND a.artist_id = l.artist_id
                    AND a.track_index = l.track_index))
            GROUP BY l.song_id, l.artist_id
            HAVING count(*) FILTER (WHERE try_cast(left(r.released, 4) AS INTEGER)
                BETWEEN ? AND ?) = 0 AND count(DISTINCT m.master_id) = 1
                AND min(m.year) IN (SELECT unnest(?::INTEGER[]))
            """,
            [MIN_SONG_YEAR, MAX_SONG_YEAR, sorted(years)],
        ).fetchall()
    return {
        s: {"year": y, "discogs_artist_id": str(a), "year_basis": "discogs_master_release"}
        for s, a, y in found
    }


# `date_held_songs --re-release` reads flagged rows of this year or later.
RE_RELEASE_FROM = eligible_songs.RE_RELEASE_KEPT_BEFORE
RE_RELEASE_BASIS = eligible_songs.INDEPENDENT_YEAR


def _re_release_years(
    rows: dict[str, int], found: dict[str, tuple[int, str, str]]
) -> tuple[dict[str, str], dict[str, tuple[int, str, str]]]:
    """Compare the independent year of each flagged row with the year of the row.

    Return the kind of each row with an independent year (`confirmed` within 1 year,
    `earlier`, or `later` by 2 years or more) and the years to write: the earlier of the two
    years, with the year basis `RE_RELEASE_BASIS`. A `later` row is not written.
    """
    kinds, years = {}, {}
    for song_id, (year, source, _) in found.items():
        row = rows[song_id]
        kinds[song_id] = (
            "confirmed" if abs(year - row) <= 1 else "earlier" if year < row else "later"
        )
        if kinds[song_id] != "later":
            years[song_id] = (min(year, row), source, RE_RELEASE_BASIS)
    return kinds, years


def date_held_songs(
    data: Path,
    iso3: str,
    discogs: Path | None = None,
    *,
    countries: Path | None = None,
    repeat_reason: str | None = None,
    recheck: bool = False,
    catalog_only: bool = False,
    linked_master_years: set[int] | None = None,
    re_release: bool = False,
) -> dict:
    """Give a year to the songs of a country that have no year.

    With `re_release`, the songs read are instead the rows flagged `re_release` with a year of
    `RE_RELEASE_FROM` or later that represent themselves (`canonical_song_id` = `song_id`).
    Only the sources of `year_lookup.fallback_years` give such a row an independent year;
    the Discogs match and the year that a source prints are left out. A row is written
    when the independent year is within 1 year of its year or earlier: its new year is the
    earlier of the two, with the `year_basis` `RE_RELEASE_BASIS`. A later independent year
    writes nothing.

    Each such song with no Discogs link is looked up in the Discogs tracks of its roster artist with
    `match_discogs`, as a dump song is. A song gets the year of its track when the class
    is one of `ADDED` and the track has a year. The command writes a new folder
    `lyrics/<ISO3>/songs/<run id>/`: each song that got a year replaces its earlier row
    and gets a link whose match method starts with `held_`. No song is added or removed,
    and the stored text hash of a song stays. The run record has the route `HELD_ROUTE`,
    the songs read (`songs_attempted`), the songs that got a year (`songs_accepted`) and
    every other song by reason. A song with no such track gets the year that the newest
    dump of its source prints for its `source_song_id`, when the dump prints one and the
    source is not one of `COMPOSITION_YEAR_SOURCES`: the
    `year_source` is then the source key, the `year_basis` is `SOURCE_YEAR_BASIS`, and the
    song gets no link. `year_lookup.fallback_years` states the other sources of a year
    and their order: MusicBrainz and the Genius dump come before the year that the source
    prints, and iTunes comes after it. Their `year_basis` is `TITLE_BASIS`, and the
    `year_source` names the source. A song with a Discogs link and no year takes part in
    these lookups too, and keeps its link. A song with no title gets the title that the newest dump
    of its source has for its `source_song_id`; a dated song keeps that title, and the
    dump is an input of the manifest. When the dump has no such id, the dump row of the
    same page counts, for the title and for the year: the same path of `song_url`
    (`_page`) and the same `name_key` of the artist. A song with no title key is not looked
    up. When no song gets a year, the command writes no folder and no run record, and `path`
    is None. A second run with the same Discogs folder needs `repeat_reason`.
    With `catalog_only`, a year needs a Discogs track or a MusicBrainz recording.
    With `linked_master_years`, check only existing Discogs track links in the given master years.

    MusicBrainz can have the title under another artist with the name of the roster
    artist (`year_lookup.musicbrainz_recordings`). Such a song gets no year, with the reason
    `other_artist_of_name`. With `recheck`, each song that has a MusicBrainz year with the
    basis `TITLE_BASIS` is looked up again: a song that gets no year now loses its year, and
    a song that gets the same year again is not written and not counted.
    """
    from songs.stage_00_ingest import year_lookup

    paths.check_iso3(iso3)
    if linked_master_years and (
        recheck or any(not is_admissible_year(y) for y in linked_master_years)
    ):
        raise ValueError("give admissible master years without --recheck")
    if re_release and (recheck or linked_master_years):
        raise ValueError("--re-release goes without --recheck and --linked-master-year")
    earlier = paths.latest_country_songs_dir(data, iso3)
    if earlier is None:
        raise FileNotFoundError(f"no songs folder of {iso3}")
    discogs = _discogs_folder(data, discogs).resolve()
    inside = discogs.is_relative_to(data.resolve())
    catalog = paths.data_relative(data.resolve(), discogs) if inside else discogs.name
    manifests.read_manifest(earlier)
    with duckdb.connect() as connection:
        connection.execute("SET memory_limit = '4GB'")
        songs = schemas.read_table(schemas.COUNTRY_SONGS, earlier, connection, fill_absent=True)
        schemas.read_table(schemas.COUNTRY_LINKS, earlier, connection).filter(
            "discogs_release_id IS NOT NULL"
        ).project("song_id, discogs_release_id, discogs_track_index").create_view("linked")
        again = f"year_source = '{year_lookup.MUSICBRAINZ}' AND year_basis = '{TITLE_BASIS}'"
        waiting = songs.filter(
            eligible_songs.RE_RELEASE_WAITING
            if re_release
            else f"year IS NULL OR ({again})"
            if recheck
            else "year IS NULL"
        ).df()
        _table(connection, "waiting_ids", "str", waiting["song_id"].tolist())
        # A re-release keeps its Discogs link; the Discogs year is the doubtful one.
        prior_tracks = (
            []
            if re_release
            else connection.sql("FROM linked WHERE song_id IN (FROM waiting_ids)").fetchall()
        )
        linked = {s for s, _, _ in prior_tracks}
        with_year = (
            songs.filter("year_source = 'discogs' AND year IS NOT NULL AND song_name IS NOT NULL")
            .project("artist_name, song_name, year")
            .fetchall()
        )
        roster = {
            row[0]: row[1:]
            for row in schemas.read_table(schemas.COUNTRY_ARTISTS, earlier, connection)
            .project("artist_id, discogs_artist_id, country_tag, musicbrainz_artist_id")
            .fetchall()
        }
        # A song of the old pipeline can have no title. The dump of its source has it,
        # and some dumps print a year.
        restored: dict[str, str] = {}
        source_years: dict[str, tuple[int, str]] = {}
        dumps: list[Path] = []
        for source, group in (
            ()
            if linked_master_years
            else waiting[waiting["source_song_id"].notna()].groupby("source")
        ):
            dump = (
                paths.latest_clean_dump_dir(data, source)
                if paths.SOURCE.fullmatch(source)
                else None
            )
            if dump is None:
                continue
            _table(connection, "untitled", "str", sorted(set(group["source_song_id"])))
            known = {
                row[0]: row[1:]
                for row in connection.sql(
                    f"SELECT source_song_id, any_value(song_name), any_value(year) FROM "
                    f"{_quoted(dump / 'songs.parquet')} WHERE source_song_id IN "
                    "(SELECT value FROM untitled) GROUP BY 1"
                ).fetchall()
            }
            connection.execute("DROP TABLE untitled")
            # Some dumps keep other ids than the old pipeline did. The page address joins them.
            absent = group[~group["source_song_id"].isin(list(known))]
            _table(connection, "pages", "str", sorted(set(map(_page, absent["song_url"])) - {""}))
            pages = {
                (row[0], name_key(row[1])): row[2:]
                for row in connection.sql(
                    f"SELECT {_PAGE_SQL}, artist_name, song_name, year FROM "
                    f"{_quoted(dump / 'songs.parquet')} WHERE {_PAGE_SQL} IN "
                    "(SELECT value FROM pages)"
                ).fetchall()
            }
            connection.execute("DROP TABLE pages")
            used = False
            for song_id, source_id, title, url, artist in zip(
                group["song_id"],
                group["source_song_id"],
                group["song_name"],
                group["song_url"],
                group["artist_name"],
                strict=True,
            ):
                dump_title, dump_year = known.get(source_id) or pages.get(
                    (_page(url), name_key(artist)), (None, None)
                )
                if pd.isna(title) and dump_title:
                    restored[song_id] = dump_title
                    used = True
                if (
                    not catalog_only
                    and not re_release
                    and source not in COMPOSITION_YEAR_SOURCES
                    and is_admissible_year(dump_year)
                ):
                    source_years[song_id] = (round(float(dump_year)), source)
                    used = True
            if used:
                dumps.append(dump)
        # A source with no dump can hold the title in the page address.
        untitled = set(waiting.loc[waiting["song_name"].isna(), "song_id"]) - restored.keys()
        sources = list(year_lookup.ADDRESS_TITLE_SOURCES)
        from_address = {
            song_id: title
            for song_id, title in year_lookup.address_titles(
                songs.filter(f"list_contains({sources}, source)")
                .project("song_id, artist_id, artist_name, song_url")
                .fetchall()
                if untitled and not linked_master_years
                else ()
            ).items()
            if song_id in untitled
        }
        restored |= from_address
    waiting["song_name"] = waiting["song_name"].where(
        waiting["song_name"].notna(), waiting["song_id"].map(restored)
    )
    candidates = [
        {
            "source_song_id": song_id,
            "class": "roster_new",
            "song_name": title,
            "roster_artist_ids": [artist_id],
        }
        for song_id, artist_id, title in zip(
            waiting["song_id"], waiting["artist_id"], waiting["song_name"].fillna(""), strict=True
        )
        if name_key(title) and song_id not in linked
    ]
    matches = (
        []
        if linked_master_years or re_release
        else match_discogs(candidates, earlier, discogs, iso3, held=True)
    )
    chosen = {
        row["source_song_id"]: row
        for row in matches
        if row["discogs_class"] in ADDED and row.get("year")
    }
    named = {} if linked_master_years else discogs_ids(earlier.resolve(), discogs, iso3)["by_name"]
    ids = {}
    for song_id, artist_id in zip(waiting["song_id"], waiting["artist_id"], strict=True):
        known_id = roster[artist_id][0]
        if known_id is None or pd.isna(known_id):
            known_id = named.get(artist_id, (None,))[0]
        if known_id is not None:
            ids[song_id] = int(known_id)
    if linked_master_years:
        from songs.stage_00_ingest import catalog_comparison

        chosen = _linked_master_dates(discogs, prior_tracks, ids, linked_master_years)
        identities = {
            sid: (ids[sid], roster[aid][2])
            for sid, aid in zip(waiting["song_id"], waiting["artist_id"], strict=True)
            if sid in chosen
        }
        checked = catalog_comparison.artist_origins(
            data,
            discogs,
            paths.latest_clean_catalog_dir(data, "musicbrainz"),
            set(identities.values()),
        )
        other_country = {
            sid for sid, identity in identities.items() if checked.get(identity) != iso3
        }
        chosen = {sid: row for sid, row in chosen.items() if sid not in other_country}
    elif prior_tracks:
        available = _discogs_tracks(discogs, sorted({ids[s] for s in linked if s in ids}))
        dates = {
            (artist, str(rel), str(idx)): year
            for artist, tracks in available.items()
            for _, rel, idx, year in tracks
            if year is not None
        }
        for song, rel, idx in prior_tracks:
            year = dates.get((ids.get(song), rel, idx))
            if year is not None and (song not in chosen or year < chosen[song]["year"]):
                chosen[song] = {"year": year, "discogs_artist_id": str(ids[song])}
    left = [
        row
        for row in zip(
            waiting["song_id"], waiting["artist_name"], waiting["song_name"].fillna(""), strict=True
        )
        if row[0] not in chosen
    ]
    mbids = {
        s: roster[a][2]
        for s, a in zip(waiting["song_id"], waiting["artist_id"], strict=True)
        if roster[a][2]
    }
    printed, read, other, recordings = (
        ({}, [], set(), {})
        if linked_master_years
        else year_lookup.fallback_years(
            data, left, source_years, with_year, ids, mbids, catalog_only=catalog_only
        )
    )
    dumps += [folder for folder in read if folder not in dumps]
    before = {
        song_id: int(year)
        for song_id, year in zip(waiting["song_id"], waiting["year"], strict=True)
        if not pd.isna(year)
    }
    same = {
        song_id
        for song_id, year in before.items()
        if printed.get(song_id) == (year, year_lookup.MUSICBRAINZ, TITLE_BASIS) and not re_release
    }
    waiting = waiting[~waiting["song_id"].isin(same)]
    printed = {song_id: value for song_id, value in printed.items() if song_id not in same}
    lost = set() if re_release else before.keys() - same - chosen.keys() - printed.keys()
    checks, printed = _re_release_years(before, printed) if re_release else ({}, printed)
    by_source = Counter(
        source for _, source, basis in printed.values() if basis in (TITLE_BASIS, RE_RELEASE_BASIS)
    )
    reasons = (
        {
            song_id: "linked_track_without_year" if song_id in linked else "no_title_key"
            for song_id in waiting["song_id"]
        }
        | {
            row["source_song_id"]: (
                "track_without_year" if row["discogs_class"] in ADDED else row["discogs_class"]
            )
            for row in matches
        }
        | dict.fromkeys(other, "other_artist_of_name")
    )
    if linked_master_years:
        reasons = {
            song_id: "no_master_date_in_selected_years" if song_id in linked else "no_discogs_link"
            for song_id in waiting["song_id"]
        } | dict.fromkeys(other_country, "unverified_artist_country")
    if re_release:
        reasons = (
            dict.fromkeys(waiting["song_id"], "no_independent_year")
            | dict.fromkeys(other, "other_artist_of_name")
            | {song_id: "later_year" for song_id, kind in checks.items() if kind == "later"}
        )
    rejected = Counter(
        reason
        for song_id, reason in reasons.items()
        if song_id not in chosen and song_id not in printed and song_id not in same
    )
    if not chosen and not printed and not lost:
        return {
            "path": None,
            "re_release": dict(Counter(checks.values())),
            "songs_attempted": len(waiting),
            "songs_dated": 0,
            "songs_undated": 0,
            "songs_dated_by_source_year": 0,
            "songs_dated_by_title": {},
            "rejected": dict(rejected),
        }
    with run_records.record_run(
        iso3,
        HELD_ROUTE,
        HELD_SOURCE,
        countries=countries,
        bulk_file=catalog,
        repeat_reason=repeat_reason,
    ) as record:
        if earlier.name >= record.run_id:
            raise ValueError(f"{earlier} is not older than this run ({record.run_id})")
        dated = waiting[waiting["song_id"].isin(chosen.keys() | printed.keys() | lost)].drop(
            columns=["run_id", "collected_utc"]
        )
        # (year, year source, year basis) of each row; a song that lost its year has none.
        new = [
            (
                chosen[song_id]["year"],
                "discogs",
                chosen[song_id].get("year_basis", "discogs_earliest_release"),
            )
            if song_id in chosen
            else printed.get(song_id, (None, None, None))
            for song_id in dated["song_id"]
        ]
        dated = dated.assign(
            year=[value[0] for value in new],
            year_source=[value[1] for value in new],
            year_basis=[value[2] for value in new],
            discogs_artist_id=[
                roster[artist_id][0]
                or (chosen[song_id]["discogs_artist_id"] if song_id in chosen else None)
                for song_id, artist_id in zip(dated["song_id"], dated["artist_id"], strict=True)
            ],
            musicbrainz_artist_id=[
                recordings[s][0] if s in recordings else roster[a][2]
                for s, a in zip(dated["song_id"], dated["artist_id"], strict=True)
            ],
            country_tag=[roster[artist_id][1] for artist_id in dated["artist_id"]],
        ).astype({"year": "Int64"})
        track_links = {r["source_song_id"]: r for r in matches if r["discogs_class"] in ADDED}
        linked_rows = dated[dated["song_id"].isin(track_links.keys() | recordings.keys())].copy()
        with duckdb.connect() as con:
            _table(con, "changed", "str", linked_rows["song_id"].tolist())
            prior = (
                schemas.read_table(schemas.COUNTRY_LINKS, earlier, con)
                .filter("song_id IN (FROM changed)")
                .df()
            )
        previous_links = {s: group for s, group in prior.groupby("song_id")}
        replacements = []
        for song in linked_rows.to_dict("records"):
            sid = song["song_id"]
            mb = recordings[sid][1] if sid in recordings else None
            previous = previous_links.get(sid)
            if sid in track_links:
                track = track_links[sid]
                replacements.append(
                    {
                        **song,
                        **{
                            k: track[k]
                            for k in (
                                "discogs_release_id",
                                "discogs_track_index",
                                "discogs_title",
                                "match_score",
                            )
                        },
                        "source_title": song["song_name"],
                        "match_method": track["match_method"].replace("dump_", "held_", 1),
                        "musicbrainz_recording_id": mb,
                    }
                )
            elif previous is not None:
                replacements.extend(previous.assign(musicbrainz_recording_id=mb).to_dict("records"))
            else:
                replacements.append(
                    {
                        **song,
                        "match_method": "held_musicbrainz_recording",
                        "source_title": song["song_name"],
                        "musicbrainz_recording_id": mb,
                    }
                )
        link_columns = [c.name for c in schemas.COUNTRY_LINKS.columns if c.name != "run_id"]
        new_links = pd.DataFrame(replacements, columns=link_columns)

        out = paths.country_songs_dir(data, iso3, record.run_id)
        out.mkdir(parents=True, exist_ok=False)
        counts = review_workbooks.write_country_songs(
            dated,
            earlier,
            out,
            record.run_id,
            record.started_utc,
            new_links,
            _ids_of_earlier_links(earlier, named),
            preserve_parent_hashes=True,
        )
        manifests.write_manifest(
            data,
            out,
            "country_songs",
            country_iso3=iso3,
            run_id=record.run_id,
            inputs=[
                paths.data_relative(data, earlier),
                *([catalog] if inside else []),
                *(paths.data_relative(data, dump) for dump in dumps),
            ],
            counts=counts
            | {"held_songs_with_no_year": len(waiting) - len(lost)}
            | {"held_songs_dated": len(dated) - len(lost), "held_songs_year_lost": len(lost)}
            | {"held_songs_year_from_source": len(printed) - sum(by_source.values())}
            | {f"held_songs_year_from_{name}_title": n for name, n in by_source.items()}
            | {
                "held_songs_title_from_dump": int(
                    dated["song_id"].isin(list(restored.keys() - from_address.keys())).sum()
                ),
                "held_songs_title_from_address": int(
                    dated["song_id"].isin(list(from_address)).sum()
                ),
            }
            | {f"held_songs_{name}": value for name, value in rejected.items()}
            | {f"re_release_{kind}": n for kind, n in Counter(checks.values()).items()},
            notes=(
                "Songs that the country held with no year, matched to a Discogs track of "
                f"their roster artist. Discogs tables: {catalog}."
            ),
        )
        record.rows_added = counts["songs_added"]
        record.requests_sent, record.limits_hit = 0, {}
        record.songs_attempted = len(waiting)
        record.songs_accepted = len(dated) - len(lost)
        record.songs_rejected = dict(rejected)
        record.artists_attempted = int(waiting["artist_id"].nunique())
        record.notes = (
            f"{len(dated) - len(lost)} songs that the country held got a year: {len(chosen)} "
            f"from a Discogs track, {dict(by_source)} from a song of the same artist and title "
            f"(year_basis {TITLE_BASIS}) and {len(printed) - sum(by_source.values())} from "
            f"the year that their source prints (year_basis {SOURCE_YEAR_BASIS}). "
            f"{len(lost)} songs lost a MusicBrainz year: the lookup gives them none now. "
            "No song was added."
            + (
                f" Discogs master dates used only for {sorted(linked_master_years)}."
                if linked_master_years
                else ""
            )
            + (
                f" Re-release rows checked against an independent year: "
                f"{dict(Counter(checks.values()))}; a later year was not written "
                f"(year_basis {RE_RELEASE_BASIS})."
                if re_release
                else ""
            )
        )
    return {
        "re_release": dict(Counter(checks.values())),
        "path": out,
        "songs_attempted": len(waiting),
        "songs_dated": len(dated) - len(lost),
        "songs_undated": len(lost),
        "songs_dated_by_source_year": len(printed) - sum(by_source.values()),
        "songs_dated_by_title": dict(by_source),
        "rejected": dict(rejected),
        **counts,
    }
