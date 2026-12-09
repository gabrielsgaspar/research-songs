"""The rule that marks the songs whose text another song of the country has."""

from datetime import date
from pathlib import Path

import duckdb
import pandas as pd
import pytest
from typer.testing import CliRunner

from songs.cli import app
from songs.common import manifests, paths, run_records, schemas, sync
from songs.common.paths import DATA_ROOT_ENV
from songs.stage_10_clean import text_copies
from songs.stage_50_analysis import eligible_songs

OLD, FIRST, LATER = "20260101T000000Z", "20260102T000000Z", "20260103T000000Z"
START = "an invented verse that comes back again " * 10
ONE = "The first invented text of these tests, with its words"
TWO = "A second invented text, which only campaigns hold"
THREE = "a third invented text, two times in one campaign"


def song(song_id: str, artist_id: str, lyrics: str, run_id: str) -> dict:
    return {
        "country_iso3": "TGO",
        "song_id": song_id,
        "artist_id": artist_id,
        "artist_name": "Invented Artist",
        "source": "invented",
        "lyrics_sha256": song_id,
        "lyrics": lyrics,
        "route": "old_layout" if run_id == OLD else "dump_name",
        "run_id": run_id,
    }


SONGS = [
    song("o2", "a2", ONE.upper() + "!", OLD),
    song("o1", "a1", ONE, OLD),
    song("o3", "a1", START + "and an old end", OLD),
    song("o4", "a1", START + "and an old end", OLD),
    # Any artist, the same text: an older song represents the group.
    song("c1", "a3", ONE.lower() + " ...", FIRST),
    # The same artist and the same start.
    song("c2", "a1", START + "and a new end", FIRST),
    # The same start, another artist: no copy.
    song("c3", "a4", START + "and a third end", FIRST),
    song("c4", "a5", TWO, LATER),
    song("c5", "a6", TWO + "?", FIRST),
    song("c7", "a7", THREE, FIRST),
    song("c6", "a7", THREE.title(), FIRST),
    song("c8", "a8", "a short text", FIRST),
    song("c9", "a8", "a short text", FIRST),
]
EXPECTED = [
    ("TGO", "c1", "o1", "same_text"),
    ("TGO", "c2", "o3", "same_artist_start"),
    ("TGO", "c4", "c5", "same_text"),
    ("TGO", "c7", "c6", "same_text"),
    ("TGO", "o2", "o1", "same_text"),
    ("TGO", "o4", "o3", "same_text"),
]


def make_country(data: Path, iso3: str, rows: list[dict]) -> Path:
    folder = paths.country_songs_dir(data, iso3, LATER)
    folder.mkdir(parents=True)
    table = schemas.COUNTRY_SONGS
    names = [column.name for column in table.all_columns]
    frame = pd.DataFrame([row | {"country_iso3": iso3} for row in rows]).reindex(columns=names)
    schemas.write_table(table, schemas.cast_to_schema(table, frame), folder)
    (folder / paths.MANIFEST_NAME).write_text("{}\n", encoding="utf-8")
    if paths.latest_clean_song_quarantine_dir(data) is None:
        quarantine = paths.clean_song_quarantine_dir(data, "20260101")
        quarantine.mkdir(parents=True)
        columns = ",".join(eligible_songs.QUARANTINE_COLUMNS)
        (quarantine / manifests.SONG_QUARANTINE_FILE).write_text(f"{columns}\n", encoding="utf-8")
        manifests.write_manifest(data, quarantine, "clean_song_quarantine", inputs=["z"])
    return folder


def test_a_song_that_another_rule_leaves_out_does_not_represent_the_group(tmp_path):
    rows = [
        song("o1", "a1", ONE, OLD) | {"year": 1899},
        song("o2", "a1", ONE, OLD) | {"year": 1950, "quality_status": "quarantine"},
        song("o3", "a1", ONE, OLD) | {"year": 1970},
        song("o4", "a1", ONE, OLD) | {"year": 1980},
        # Every older song is left out, so the campaign song represents the group.
        song("o5", "a2", TWO, OLD) | {"re_release": True, "year": 1990},
        song("c1", "a2", TWO, FIRST) | {"year": 1995},
        # Two campaign songs: the one that the rule lets in represents the group.
        song("c2", "a3", THREE, FIRST) | {"quality_status": "quarantine"},
        song("c3", "a3", THREE, LATER),
    ]
    folder = make_country(tmp_path, "TGO", rows)
    found, _ = text_copies.country_copies(folder, "TGO", tmp_path)
    assert {song_id: kept for _, song_id, kept, _ in found} == {
        "o1": "o3",
        "o2": "o3",
        "o4": "o3",
        "o5": "c1",
        "c2": "c3",
    }


def test_a_song_of_any_route_is_marked_and_the_order_chooses_the_kept_song(tmp_path):
    folder = make_country(tmp_path, "TGO", SONGS)
    rows, counts = text_copies.country_copies(folder, "TGO", tmp_path)
    assert rows == EXPECTED
    assert counts == {
        "songs_in": 13,
        "campaign_songs": 9,
        "songs_no_key": 2,
        "same_text": 5,
        "same_artist_start": 1,
        "same_artist_lines": 0,
        "campaign_copies": 4,
    }


def test_an_older_song_with_no_flag_and_the_earliest_year_represents_the_group(tmp_path):
    rows = [
        song("o1", "a1", ONE, OLD) | {"duplicate_decision": "suppress_duplicate", "year": 1990},
        song("o2", "a1", ONE, OLD) | {"canonical_song_id": "o9", "year": 1990},
        song("o3", "a1", ONE, OLD) | {"re_release": True, "year": 1990},
        song("o4", "a1", ONE, OLD),
        song("o5", "a1", ONE, OLD) | {"year": 1985},
        song("o6", "a1", ONE, OLD) | {"year": 1980, "canonical_song_id": "o6"},
        # A campaign song with a year never takes the place of an eligible older song.
        song("c1", "a1", ONE, FIRST) | {"year": 1970},
        song("o7", "a2", TWO, OLD) | {"duplicate_decision": "suppress_duplicate", "year": 1990},
        song("o8", "a2", TWO, OLD),
        # Of two campaign songs, the year does not decide: the run and the id do.
        song("c3", "a3", THREE, FIRST),
        song("c2", "a3", THREE, FIRST) | {"year": 1990},
    ]
    found, _ = text_copies.country_copies(make_country(tmp_path, "TGO", rows), "TGO", tmp_path)
    kept = {song_id: kept for _, song_id, kept, _ in found}
    assert kept == {
        "o1": "o6",
        "o2": "o6",
        "o3": "o6",
        "o4": "o6",
        "o5": "o6",
        "c1": "o6",
        "o7": "o8",
        "c3": "c2",
    }


def test_each_linked_set_of_groups_keeps_one_song(tmp_path):
    # c2 has the text of c1 and the start of c3, of the same artist: c1 stays.
    folder = make_country(
        tmp_path,
        "TGO",
        [
            song("c1", "a1", START + "and one end", FIRST),
            song("c2", "a1", START + "and one end!", FIRST),
            song("c3", "a1", START + "and another end", LATER),
        ],
    )
    rows, _ = text_copies.country_copies(folder, "TGO", tmp_path)
    assert rows == [("TGO", "c2", "c1", "same_text"), ("TGO", "c3", "c1", "same_artist_start")]


def test_a_dry_check_writes_nothing_and_a_write_makes_one_folder(tmp_path):
    folder = make_country(tmp_path, "TGO", SONGS)
    make_country(tmp_path, "BEN", [song("b1", "a1", ONE, FIRST)])
    result = text_copies.check_copies(tmp_path)
    counts = {
        "countries": 2,
        "songs_in": 14,
        "campaign_songs": 10,
        "songs_no_key": 2,
        "same_text": 5,
        "same_artist_start": 1,
        "same_artist_lines": 0,
        "campaign_copies": 4,
        "copies": 6,
    }
    assert result == {"counts": counts, "by_country": {"TGO": (6, 13)}, "folder": None}
    assert not (tmp_path / "clean" / "quality" / "text_copies").exists()

    result = text_copies.check_copies(tmp_path, write=True, today=date(2026, 1, 4))
    out = paths.clean_text_copies_dir(tmp_path, "20260104")
    assert result["folder"] == out == paths.latest_clean_text_copies_dir(tmp_path)
    manifest = manifests.read_manifest(out)
    assert (manifest.kind, manifest.counts) == ("clean_text_copies", counts)
    assert paths.data_relative(tmp_path, folder) in manifest.inputs
    table = schemas.read_table(schemas.TEXT_COPIES, out)
    assert sorted(table.fetchall()) == EXPECTED
    assert out.parent in sync._parents(tmp_path)
    with pytest.raises(FileExistsError, match="never written over"):
        text_copies.check_copies(tmp_path, write=True, today=date(2026, 1, 4))


def test_the_command_is_dry_without_write_and_prints_no_lyrics(tmp_path, monkeypatch):
    make_country(tmp_path, "TGO", SONGS)
    monkeypatch.setenv(DATA_ROOT_ENV, str(tmp_path))
    result = CliRunner().invoke(app, ["lyrics", "copy-check"])
    assert result.exit_code == 0, result.output
    assert "songs in: 13, campaign songs: 9" in result.output
    assert "copies (rows out): 6" in result.output
    assert "  same_artist_start: 1" in result.output
    assert "  campaign songs: 4\n  older songs: 2" in result.output
    assert "TGO\t6\t13\t46.2%" in result.output
    assert "dry run: nothing written" in result.output
    assert "invented" not in result.output
    assert paths.latest_clean_text_copies_dir(tmp_path) is None
    result = CliRunner().invoke(app, ["lyrics", "copy-check", "--write"])
    assert result.exit_code == 0, result.output
    assert paths.latest_clean_text_copies_dir(tmp_path) is not None


LINES = [f"invented line number {number} of a long made up verse" for number in range(10)]


def verse(*numbers: int, start: str = "") -> str:
    return "\n".join([start, *(LINES[number] for number in numbers)])


def write_links(folder: Path, links: dict[str, str], artist_ids: list[str]) -> None:
    frames = (
        (
            schemas.COUNTRY_LINKS,
            [
                {
                    "song_id": song_id,
                    "artist_id": artist,
                    "discogs_release_id": "10",
                    "discogs_track_index": "1",
                    "match_method": "exact",
                }
                for song_id, artist in links.items()
            ],
        ),
        (
            schemas.COUNTRY_ARTISTS,
            [{"artist_id": artist_id, "discogs_artist_id": "7"} for artist_id in artist_ids],
        ),
    )
    for table, rows in frames:
        frame = pd.DataFrame(rows)  # noqa: F841
        duckdb.sql("SELECT * FROM frame").write_parquet(str(folder / table.file))


def test_a_linked_song_represents_the_group_before_an_older_song(tmp_path):
    rows = [
        song("o1", "a1", ONE, OLD) | {"year": 1980},
        song("c1", "a1", ONE, FIRST),
        # The artist of c2 has no Discogs id, so its link does not count.
        song("o2", "a2", TWO, OLD),
        song("c2", "a2", TWO, FIRST),
    ]
    folder = make_country(tmp_path, "TGO", rows)
    write_links(folder, {"c1": "a1", "c2": "a2"}, ["a1"])
    found, _ = text_copies.country_copies(folder, "TGO", tmp_path)
    assert {song_id: kept for _, song_id, kept, _ in found} == {"o1": "c1", "c2": "o2"}


def test_a_song_with_most_lines_of_another_song_of_its_artist_is_a_copy(tmp_path):
    rows = [
        song("o1", "a1", verse(0, 1, 2, 3, 4, start="one"), OLD),
        # 4 of 5 long lines of o1, and another start.
        song("o2", "a1", verse(0, 1, 2, 3, 5, start="two"), OLD),
        # 2 of 5 long lines of o1: another song.
        song("o3", "a1", verse(0, 1, 6, 7, 8, start="three"), OLD),
        # The lines of o1, another artist: no copy.
        song("o4", "a2", verse(0, 1, 2, 3, 5, start="four"), OLD),
        # Fewer than 4 long lines: never such a copy.
        song("o5", "a1", verse(0, 1, 2, start="five"), OLD),
        # A chain: o7 has the lines of o6, and o8 has the lines of o7 but not of o6.
        # o7 is a copy of o6. o8 stays, because the song with its lines does not stay.
        song("o6", "a3", verse(0, 1, 2, 3, 4, start="six"), OLD),
        song("o7", "a3", verse(2, 3, 4, 5, 6, start="seven"), OLD),
        song("o8", "a3", verse(4, 5, 6, 7, 8, start="eight"), OLD),
        # The campaign song has the link, so it stays.
        song("o9", "a4", verse(0, 1, 2, 3, 4, start="nine"), OLD),
        song("c1", "a4", verse(0, 1, 2, 3, 9, start="ten"), FIRST),
    ]
    folder = make_country(tmp_path, "TGO", rows)
    write_links(folder, {"c1": "a4"}, ["a4"])
    found, counts = text_copies.country_copies(folder, "TGO", tmp_path)
    assert found == [
        ("TGO", "o2", "o1", "same_artist_lines"),
        ("TGO", "o7", "o6", "same_artist_lines"),
        ("TGO", "o9", "c1", "same_artist_lines"),
    ]
    assert (counts["same_artist_lines"], counts["campaign_copies"]) == (3, 0)


def test_a_song_is_not_a_copy_of_a_medley_that_holds_it(tmp_path):
    more = [f"another invented long line number {number} of a medley" for number in range(2)]
    rows = [
        # 4 of the 10 long lines of the longer song: a copy.
        song("o1", "a1", verse(*range(10), start="one"), OLD),
        song("o2", "a1", verse(0, 1, 2, 3, start="two"), OLD),
        # 4 of the 12 long lines of the medley: not a copy.
        song("o3", "a2", "\n".join([verse(*range(10), start="three"), *more]), OLD),
        song("o4", "a2", verse(0, 1, 2, 3, start="four"), OLD),
    ]
    folder = make_country(tmp_path, "TGO", rows)
    found, _ = text_copies.country_copies(folder, "TGO", tmp_path)
    assert found == [("TGO", "o2", "o1", "same_artist_lines")]


def scores_folder(data: Path, rows: list[tuple[str, str]]) -> None:
    folder = paths.country_scores_dir(data, "TGO", LATER)
    folder.mkdir(parents=True)
    for table in (schemas.SCORE_TOPICS, schemas.SCORE_PROVENANCE):
        names = [column.name for column in table.all_columns]
        frame = pd.DataFrame(
            [
                {"country_iso3": "TGO", "song_id": song_id, "lyrics_sha256": sha}
                | {"prompt_sha256": "p", "model": "m", "text_kind": "k", "status": "complete"}
                for song_id, sha in rows
            ]
        ).reindex(columns=names)
        schemas.write_table(table, schemas.cast_to_schema(table, frame), folder)
    manifests.write_manifest(
        data, folder, "country_scores", country_iso3="TGO", run_id=LATER, inputs=["y/"]
    )


def test_a_score_does_not_change_which_song_represents_the_group(tmp_path):
    rows = [
        song("o1", "a1", ONE, OLD) | {"year": 1950},
        song("o2", "a1", ONE, OLD) | {"year": 1970},
    ]
    folder = make_country(tmp_path, "TGO", rows)
    scores_folder(tmp_path, [("o1", "o1")])  # a score of o1 whose text kind is not `song_lyrics`
    found, _ = text_copies.country_copies(folder, "TGO", tmp_path)
    assert found == [("TGO", "o2", "o1", "same_text")]


def test_drop_copies_leaves_out_only_a_copy_of_a_linked_song_that_loses_no_score(tmp_path):
    data, countries = tmp_path / "data", tmp_path / "countries"
    rows = [
        # c1 has the link. o1 and o2 are its copies; only o2 has a score.
        song("c1", "a1", ONE, FIRST),
        song("o1", "a1", ONE, OLD),
        song("o2", "a1", ONE + "!", OLD),
        # o3 represents o4, and o3 has no link.
        song("o3", "a2", TWO, OLD),
        song("o4", "a2", TWO, OLD),
        # c2 has the link and a score, so its scored copy o5 goes.
        song("c2", "a3", THREE, FIRST),
        song("o5", "a3", THREE, OLD),
    ]
    folder = make_country(data, "TGO", rows)
    artists = [
        {"country_iso3": "TGO", "artist_id": f"a{number}", "artist_name": f"Invented {number}"}
        | {"discogs_artist_id": "7", "attempted": False, "songs": 9}
        for number in (1, 2, 3, 4)
    ]
    links = [
        {"country_iso3": "TGO", "song_id": song_id, "artist_id": artist_id, "source": "invented"}
        | {
            "source_song_id": song_id,
            "match_method": "m",
            "run_id": FIRST,
            "discogs_release_id": "10",
            "discogs_track_index": "1",
        }
        for song_id, artist_id in (("c1", "a1"), ("c2", "a3"))
    ]
    for table, found in ((schemas.COUNTRY_ARTISTS, artists), (schemas.COUNTRY_LINKS, links)):
        names = [column.name for column in table.all_columns]
        frame = pd.DataFrame(found).reindex(columns=names)
        schemas.write_table(table, schemas.cast_to_schema(table, frame), folder)
    scores_folder(data, [("o2", "o2"), ("c2", "c2"), ("o5", "o5")])

    with pytest.raises(FileNotFoundError, match="no table of text copies"):
        text_copies.drop_copies(data, "TGO", countries=countries)
    text_copies.check_copies(data, write=True, today=date(2026, 1, 4))
    expected = {
        "copies": 4,
        "dropped": 2,
        "stays": {"kept_song_absent": 0, "kept_song_no_link": 1, "score_only_on_copy": 1},
        "songs": 7,
    }
    assert text_copies.drop_copies(data, "TGO", countries=countries) == expected | {"path": None}
    assert paths.latest_country_songs_dir(data, "TGO") == folder

    result = text_copies.drop_copies(data, "TGO", write=True, countries=countries)
    out = paths.latest_country_songs_dir(data, "TGO")
    assert result == expected | {"path": out} and out != folder
    songs = schemas.read_table(schemas.COUNTRY_SONGS, out)
    assert [row[0] for row in songs.project("song_id").order("song_id").fetchall()] == [
        "c1",
        "c2",
        "o2",
        "o3",
        "o4",
    ]
    links = schemas.read_table(schemas.COUNTRY_LINKS, out)
    assert sorted(links.project("song_id").fetchall()) == [("c1",), ("c2",)]
    artists = schemas.read_table(schemas.COUNTRY_ARTISTS, out)
    assert artists.project("artist_id, songs").order("artist_id").fetchall() == [
        ("a1", 2),
        ("a2", 2),
        ("a3", 1),
        ("a4", 0),
    ]
    manifest = manifests.read_manifest(out)
    assert (manifest.counts["songs"], manifest.counts["songs_dropped"]) == (5, 2)
    assert schemas.read_table(schemas.COUNTRY_SONGS, folder).aggregate("count(*)").fetchall() == [
        (7,)
    ]
    (record,) = run_records.read_run_records("TGO", countries)
    assert (record.route, record.source, record.rows_added) == ("drop_copies", "text_copies", 0)
    assert (record.songs_accepted, record.songs_rejected) == (2, expected["stays"])
    # The table of copies did not read the new folder, so a second run stops.
    with pytest.raises(ValueError, match="copy-check --write"):
        text_copies.drop_copies(data, "TGO", write=True, countries=countries)


def test_discogs_then_musicbrainz_then_source_only_decides_which_copy_to_keep(tmp_path):
    rows = [
        song(s, "a", text, run)
        for s, text, run in (
            ("source", ONE, OLD),
            ("mb", ONE, FIRST),
            ("dg", ONE, LATER),
            ("unknown", TWO, OLD),
            ("recording", TWO, LATER),
        )
    ]
    folder = make_country(tmp_path, "TGO", rows)
    duckdb.default_connection().sql(
        "SELECT 'a' artist_id,'42' discogs_artist_id,'identified' musicbrainz_artist_id"
    ).write_parquet(str(folder / "artists.parquet"))
    duckdb.default_connection().sql("""SELECT *, 'a' artist_id,'match' match_method FROM (VALUES
        ('source',NULL,NULL,NULL),('mb',NULL,NULL,'r1'),('dg','10','1',NULL),
        ('unknown',NULL,NULL,NULL),('recording',NULL,NULL,'r2'))
        t(song_id,discogs_release_id,discogs_track_index,musicbrainz_recording_id)""").write_parquet(
        str(folder / "links.parquet")
    )
    copies, _ = text_copies.country_copies(folder, "TGO", tmp_path)
    assert {s: k for _, s, k, _ in copies} == {"source": "dg", "mb": "dg", "unknown": "recording"}
