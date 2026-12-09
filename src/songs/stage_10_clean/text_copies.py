"""Mark the songs whose lyric text is a copy of another song of the same country.

    in   lyrics/<ISO3>/songs/<run id>/            songs.parquet of the newest complete
                                                  folder of each country
    out  clean/quality/text_copies/<YYYYMMDD>/    text_copies.parquet, _MANIFEST.json

A song B is a text copy of a song A of the same country when one of three conditions
holds (the keys are those of `songs.common.lyric_hash`):

1. `same_text`: A and B have the same `text_key`, for any two artists.
2. `same_artist_start`: A and B have the same `artist_id` and the same `start_key`.
3. `same_artist_lines`: A and B have the same `artist_id` and share most of their long
   lines. A long line has `MIN_LINE_CHARS` kept characters or more, and each song
   counts a line one time. The two songs share `MIN_SHARED` long lines or more, and
   `MIN_SHARE` or more of the long lines of the song with fewer of them, and
   `MIN_SHARE_LONGER` or more of the long lines of the song with more of them. A song
   with fewer than `MIN_LINES` long lines is never such a copy. This finds a live
   version or a second release of a song, whose text differs in some lines. A song is
   not a copy of a medley that holds it: the medley has many other lines.

A text with no key is never a copy. A song of any route can be marked: a campaign
song (route `dump_name`) or an older song. The duplicate decisions of the old
pipeline (`canonical_song_id`, `duplicate_decision`, `re_release`) found only some
of the older copies, so the rule also reads the older songs.

The songs of one key are a group, and one song represents the group, in this order
(`ORDER`):

1. A song that the rule for eligible songs lets in before a song that it leaves
   out for another reason than `text_copy`
   (`songs.stage_50_analysis.eligible_songs.classify`, with no text copies and no
   text kinds of the scores, so a later score does not change which song is kept). A song
   left out that represents a group would leave out the whole text. The rule reads
   its lists as `eligible_songs.load_rule` does: the tracked files in
   `resources/lyrics/`, the newest song quarantine folder of the data folder (it
   must exist), and the newest artist country table when the data folder has one.
2. A complete Discogs track link before a verified MusicBrainz recording. Either
   link comes before a source-only or missing link.
3. An older song before a campaign song.
4. Of the older songs, the song with the earliest year, and a song with no year
   last. An analysis by country and year cannot use a song with no year, and the
   year of a re-release or of a cover is later than the year of the first release.
5. The smallest `run_id`, then the smallest `song_id`, so that the order is stable.

Every other song of the group gets one row, with that song as `kept_song_id`. The
reason is `same_text` when the song is not the first of its `same_text` group, else
`same_artist_start`. The first song in `ORDER` of a set of linked groups is never
marked, so each text keeps one song.

The condition `same_artist_lines` reads only the songs that the two keys did not
mark. It makes no chain: the songs are read in `ORDER`, and a song is a copy only
when a song that stays shares its lines directly.

The rule reads each text two times, on two threads, one country at a time. The data
folders are write-once, so the rule marks the copies and deletes nothing; the rule
for eligible songs leaves the marked songs out.

`drop_copies` writes a new songs folder of one country with no copy of a linked song,
so that a count of the rows of a songs folder does not count such a copy. The earlier
folders keep every row. It leaves out a copy only when three conditions hold:

1. The newest table of copies read the newest songs folder of the country.
2. The kept song of the copy is in the folder and is a linked song.
3. The kept song has a score of its text, or the copy has none. So no score is lost:
   `songs score prepare` first gives the kept song the score of its copy.

On 2026-11-29 a person checked 100 pairs of a copy with no link and its linked kept
song, from 8 countries: 40 where the page address of the copy held the title of the
kept song, 40 where it did not, and 20 with no page title. All 100 were the same song.
"""

import tempfile
from datetime import date
from pathlib import Path

import duckdb
import pandas as pd

from songs.common import lyric_hash, manifests, paths, run_records, schemas
from songs.common.schemas import SAME_ARTIST_LINES, SAME_ARTIST_START, SAME_TEXT
from songs.stage_50_analysis import eligible_songs

ROUTE = "dump_name"
# The order of the songs of a group; `campaign` is true for the route `ROUTE`.
ORDER = "left_out, linked DESC, campaign, old_year NULLS LAST, run_id, song_id"
MIN_LINE_CHARS, MIN_LINES, MIN_SHARED, MIN_SHARE, MIN_SHARE_LONGER = 20, 4, 3, 0.6, 0.4
DROP_ROUTE, DROP_SOURCE = "drop_copies", "text_copies"
# Why a copy stays in the new folder of `drop_copies`, in this order.
STAYS = ("kept_song_absent", "kept_song_no_link", "score_only_on_copy")
NO_COPIES = "SELECT NULL::VARCHAR AS country_iso3, NULL::VARCHAR AS song_id WHERE false"
NO_SCORES = (
    "SELECT NULL::VARCHAR AS country_iso3, NULL::VARCHAR AS song_id, "
    "NULL::VARCHAR AS lyrics_sha256 WHERE false"
)


def _linked_sql(folder: Path) -> str:
    """Rank a song by its strongest verified track link."""
    links = folder / schemas.COUNTRY_LINKS.file
    artists = folder / schemas.COUNTRY_ARTISTS.file
    if not (links.exists() and artists.exists()):
        return "0"
    return f"""CASE WHEN (song_id, artist_id) IN (
        SELECT l.song_id, l.artist_id FROM '{links.as_posix()}' l
        JOIN '{artists.as_posix()}' a USING (artist_id)
        WHERE a.discogs_artist_id IS NOT NULL AND l.discogs_release_id IS NOT NULL
        AND l.discogs_track_index IS NOT NULL
    ) THEN 2 WHEN (song_id, artist_id) IN (
        SELECT l.song_id, l.artist_id FROM (
            FROM '{links.as_posix()}' UNION ALL BY NAME
            SELECT NULL::VARCHAR AS musicbrainz_recording_id WHERE false
        ) l JOIN (
            FROM '{artists.as_posix()}' UNION ALL BY NAME
            SELECT NULL::VARCHAR AS musicbrainz_artist_id WHERE false
        ) a USING (artist_id)
        WHERE (l.musicbrainz_recording_id IS NOT NULL AND a.musicbrainz_artist_id IS NOT NULL)
        OR l.match_method IN ('dump_musicbrainz_title','dump_musicbrainz_title_artist_by_name')
    ) THEN 1 ELSE 0 END"""


def _line_copies(connection: duckdb.DuckDBPyConnection) -> list[tuple]:
    """Return (song id, kept song id, campaign) of the `same_artist_lines` copies.

    Reads the tables `keyed` and `marked` and the view `songs` of `country_copies`.
    """
    connection.execute(
        f"CREATE TEMP TABLE ranked AS SELECT song_id, artist_id, campaign, "
        f"row_number() OVER (ORDER BY {ORDER}) AS rank FROM keyed "
        "WHERE text_key IS NOT NULL AND song_id NOT IN (SELECT song_id FROM marked)"
    )
    connection.execute(
        rf"""
        CREATE TEMP TABLE lines AS SELECT DISTINCT rank, artist_id, hash(line) AS line
        FROM (
            SELECT rank, ranked.artist_id, regexp_replace(lower(nfc_normalize(
                unnest(string_split(lyrics, chr(10))))), '[^\p{{L}}\p{{N}}]', '', 'g') AS line
            FROM ranked JOIN songs USING (song_id)
        )
        WHERE length(line) >= {MIN_LINE_CHARS}
        """
    )
    connection.execute(
        "CREATE TEMP TABLE sizes AS SELECT rank, count(*) AS size FROM lines "
        f"GROUP BY rank HAVING count(*) >= {MIN_LINES}"
    )
    pairs = connection.execute(
        f"""
        SELECT a.rank, b.rank FROM lines a
        JOIN lines b ON a.artist_id = b.artist_id AND a.line = b.line AND b.rank < a.rank
        JOIN sizes x ON x.rank = a.rank JOIN sizes y ON y.rank = b.rank
        GROUP BY a.rank, b.rank, x.size, y.size
        HAVING count(*) >= {MIN_SHARED} AND count(*) >= {MIN_SHARE} * least(x.size, y.size)
            AND count(*) >= {MIN_SHARE_LONGER} * greatest(x.size, y.size)
        ORDER BY a.rank, b.rank
        """
    ).fetchall()
    # The pairs come in `ORDER`, so each earlier song is settled when a pair names it.
    kept: dict[int, int] = {}
    for rank, earlier in pairs:
        if rank not in kept and earlier not in kept:
            kept[rank] = earlier
    names = dict(connection.execute("SELECT rank, (song_id, campaign) FROM ranked").fetchall())
    return [(names[rank][0], names[kept[rank]][0], names[rank][1]) for rank in sorted(kept)]


def country_copies(folder: Path, iso3: str, data: Path) -> tuple[list[tuple], dict[str, int]]:
    """Return the rows of the table for one songs folder, and its counts.

    `data` is the data folder whose lists the rule for eligible songs reads.

    A row is (country, song id, kept song id, reason). The counts are the songs read
    (`songs_in`), the campaign songs, the songs whose text has no key, the rows by
    reason, and the rows of campaign songs (`campaign_copies`).
    """
    with duckdb.connect() as connection, tempfile.TemporaryDirectory() as spill:
        connection.execute(f"SET temp_directory = '{Path(spill).as_posix()}'")
        connection.execute("SET memory_limit = '4GB'")
        connection.execute("SET threads = 2")
        connection.execute("SET preserve_insertion_order = false")
        songs = schemas.read_table(schemas.COUNTRY_SONGS, folder, connection, fill_absent=True)
        exceptions, lists = eligible_songs.load_rule(connection, data)
        lists["text_copy"] = connection.sql(NO_COPIES)
        lists[eligible_songs.SCORE_LIST] = connection.sql(NO_SCORES)
        eligible_songs.classify(songs, exceptions, lists).create_view("songs")
        connection.execute(
            "CREATE TEMP TABLE keyed AS SELECT song_id, artist_id, run_id, "
            f"coalesce(route = '{ROUTE}', false) AS campaign, "
            f"ineligible_reason IS NOT NULL AS left_out, {_linked_sql(folder)} AS linked, "
            f"CASE WHEN NOT campaign THEN year END AS old_year, {lyric_hash.text_keys_sql()} "
            "FROM songs"
        )
        songs_in, campaign, no_key = connection.execute(
            "SELECT count(*), coalesce(count_if(campaign), 0), "
            "coalesce(count_if(text_key IS NULL), 0) FROM keyed"
        ).fetchall()[0]
        code = paths.check_iso3(iso3)
        connection.execute(
            f"""
            CREATE TEMP TABLE marked AS SELECT '{code}', song_id,
                CASE WHEN text_first <> song_id THEN text_first ELSE start_first END,
                CASE WHEN text_first <> song_id THEN '{SAME_TEXT}' ELSE '{SAME_ARTIST_START}' END,
                campaign
            FROM (
                SELECT song_id, campaign,
                    first_value(song_id) OVER (PARTITION BY text_key ORDER BY {ORDER})
                        AS text_first,
                    first_value(song_id) OVER (PARTITION BY artist_id, start_key ORDER BY {ORDER})
                        AS start_first
                FROM keyed WHERE text_key IS NOT NULL
            )
            WHERE text_first <> song_id OR start_first <> song_id
            """
        )
        rows = connection.execute("SELECT * FROM marked").fetchall()
        rows += [
            (code, song_id, kept, SAME_ARTIST_LINES, campaign)
            for song_id, kept, campaign in _line_copies(connection)
        ]
        rows.sort(key=lambda row: row[1])
    counts = {
        "songs_in": songs_in,
        "campaign_songs": campaign,
        "songs_no_key": no_key,
        SAME_TEXT: sum(row[3] == SAME_TEXT for row in rows),
        SAME_ARTIST_START: sum(row[3] == SAME_ARTIST_START for row in rows),
        SAME_ARTIST_LINES: sum(row[3] == SAME_ARTIST_LINES for row in rows),
        "campaign_copies": sum(row[4] for row in rows),
    }
    return [row[:4] for row in rows], counts


def check_copies(data: Path, *, write: bool = False, today: date | None = None) -> dict:
    """Apply the rule to the newest complete songs folder of every country. Return the counts.

    With `write`, write the folder of the day with the table and its manifest, and
    return it as `folder`. Raise FileExistsError when the folder of the day exists.
    `counts` holds the songs read (`songs_in`), the campaign songs, the songs with no
    key, the rows out (`copies`), the rows by reason and the rows of campaign songs.
    `by_country` gives, for each country with a copy, the copies and all songs.
    """
    out = paths.clean_text_copies_dir(data, today or date.today())
    if write and out.exists():
        raise FileExistsError(f"{out} exists; a version folder is never written over")
    names = (
        "songs_in",
        "campaign_songs",
        "songs_no_key",
        SAME_TEXT,
        SAME_ARTIST_START,
        SAME_ARTIST_LINES,
        "campaign_copies",
    )
    counts = dict.fromkeys(("countries", *names, "copies"), 0)
    rows, inputs, by_country = [], [], {}
    for parent in sorted((data / "lyrics").glob("*")):
        folder = (
            paths.latest_country_songs_dir(data, parent.name)
            if paths.ISO3.fullmatch(parent.name)
            else None
        )
        if folder is None:
            continue
        found, one = country_copies(folder, parent.name, data)
        counts["countries"] += 1
        for name in names:
            counts[name] += one[name]
        counts["copies"] += len(found)
        if found:
            by_country[parent.name] = (len(found), one["songs_in"])
        rows += found
        inputs.append(paths.data_relative(data, folder))
    result = {"counts": counts, "by_country": by_country, "folder": None}
    if write:
        columns = [column.name for column in schemas.TEXT_COPIES.columns]
        out.mkdir(parents=True)
        with duckdb.connect() as connection:
            frame = pd.DataFrame(rows, columns=columns)
            schemas.write_table(
                schemas.TEXT_COPIES,
                schemas.cast_to_schema(schemas.TEXT_COPIES, frame, connection),
                out,
            )
        manifests.write_manifest(
            data,
            out,
            "clean_text_copies",
            inputs=inputs,
            counts=counts,
            notes="The rule of songs.stage_10_clean.text_copies, with the text keys of "
            "songs.common.lyric_hash.",
        )
        result["folder"] = out
    return result


def drop_copies(
    data: Path,
    iso3: str,
    *,
    write: bool = False,
    countries: Path | None = None,
    repeat_reason: str | None = None,
) -> dict:
    """Count, and with `write` leave out, the copies of a linked song of one country.

    Return `copies` (the rows of the newest table of copies for the country), `dropped`,
    `stays` (the copies that stay, by reason of `STAYS`), the `songs` before, and `path`:
    the new folder `lyrics/<ISO3>/songs/<run id>/`, or None with no `write` or with no
    copy to leave out. The new folder holds the songs and the links of the earlier folder
    without the copies, and each artist with its new number of songs. The run record has
    the route `DROP_ROUTE`. Raise FileNotFoundError with no songs folder or no table of
    copies, and ValueError when the table did not read the newest songs folder.
    """
    code = paths.check_iso3(iso3)
    earlier = paths.latest_country_songs_dir(data, code)
    table = paths.latest_clean_text_copies_dir(data)
    if earlier is None or table is None:
        raise FileNotFoundError(f"no songs folder of {code}, or no table of text copies")
    if paths.data_relative(data, earlier) not in manifests.read_manifest(table).inputs:
        raise ValueError(
            f"{table.name} did not read {earlier.name} of {code}: "
            "run `songs lyrics copy-check --write` first"
        )
    scores = paths.latest_country_scores_dir(data, code)
    with duckdb.connect() as connection:
        connection.execute("SET preserve_insertion_order = false")
        songs = schemas.read_table(schemas.COUNTRY_SONGS, earlier, connection, fill_absent=True)
        songs.create_view("songs")
        schemas.read_table(schemas.COUNTRY_LINKS, earlier, connection).create_view("links")
        schemas.read_table(schemas.COUNTRY_ARTISTS, earlier, connection).create_view("artists")
        schemas.read_table(schemas.TEXT_COPIES, table, connection).filter(
            f"country_iso3 = '{code}'"
        ).create_view("copies")
        (
            schemas.read_table(schemas.SCORE_TOPICS, scores, connection)
            if scores
            else schemas.empty_table(schemas.SCORE_TOPICS, connection)
        ).project("song_id, lyrics_sha256").create_view("scores")
        connection.execute(
            f"""
            CREATE TEMP TABLE state AS SELECT song_id, {_linked_sql(earlier)} AS linked,
                EXISTS (SELECT 1 FROM scores WHERE scores.song_id = songs.song_id
                    AND scores.lyrics_sha256 = songs.lyrics_sha256) AS scored
            FROM songs
            """
        )
        connection.execute(
            """
            CREATE TEMP TABLE decided AS SELECT c.song_id, CASE
                WHEN k.song_id IS NULL THEN 'kept_song_absent'
                WHEN k.linked = 0 THEN 'kept_song_no_link'
                WHEN s.scored AND NOT k.scored THEN 'score_only_on_copy' END AS stays
            FROM copies AS c JOIN state AS s USING (song_id)
            LEFT JOIN state AS k ON k.song_id = c.kept_song_id
            """
        )
        stays = dict.fromkeys(STAYS, 0) | dict(
            connection.execute(
                "SELECT stays, count(*) FROM decided WHERE stays IS NOT NULL GROUP BY stays"
            ).fetchall()
        )
        copies, dropped, before = connection.execute(
            "SELECT (SELECT count(*) FROM copies), (SELECT count(*) FROM decided "
            "WHERE stays IS NULL), (SELECT count(*) FROM songs)"
        ).fetchall()[0]
        result = {"copies": copies, "dropped": dropped, "stays": stays, "songs": before}
        if not write or not dropped:
            return result | {"path": None}
        source = paths.data_relative(data, table)
        with run_records.record_run(
            code,
            DROP_ROUTE,
            DROP_SOURCE,
            countries=countries,
            bulk_file=source,
            repeat_reason=repeat_reason,
        ) as record:
            if earlier.name >= record.run_id:
                raise ValueError(f"{earlier} is not older than this run ({record.run_id})")
            out = paths.country_songs_dir(data, code, record.run_id)
            out.mkdir(parents=True, exist_ok=False)
            gone = "ANTI JOIN (SELECT song_id FROM decided WHERE stays IS NULL) USING (song_id)"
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
                inputs=[paths.data_relative(data, earlier), source],
                counts={
                    "songs_before": before,
                    "songs": before - dropped,
                    "songs_dropped": dropped,
                    "copies": copies,
                    **{f"copies_stay_{name}": number for name, number in stays.items()},
                },
                notes=(
                    "The earlier folder without the text copies of a linked song "
                    f"(songs.stage_10_clean.text_copies.drop_copies). Table of copies: {source}."
                ),
            )
            record.rows_added, record.requests_sent, record.limits_hit = 0, 0, {}
            record.songs_attempted, record.songs_accepted = copies, dropped
            record.songs_rejected = stays
            record.notes = (
                f"{dropped} text copies of a linked song were left out of the new folder. "
                "No song was added."
            )
    return result | {"path": out}
