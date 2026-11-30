"""Years from MusicBrainz, a lyric dump and iTunes. All names and titles are invented."""

import gzip
import json
from pathlib import Path

import duckdb
import pytest
from test_dump_match import RUN, credit, held, make_folders, write, write_discogs

from songs.common import manifests, paths, schemas
from songs.stage_00_ingest import dump_match, year_lookup

SONGS = [
    ("s1", "Anna Jóns", "Night Train (Live)"),
    ("s2", "Anna Jons", "Riverside"),
    ("s3", "Someone Else", "Night Train"),
    ("s4", "Anna Jons", ""),
]


def write_musicbrainz(folder: Path) -> None:
    """Invented MusicBrainz tables with the column names of the catalog folder."""
    folder.mkdir(parents=True)
    tables = {
        "artists": "SELECT * FROM (VALUES ('m1', 'A. Jons'), ('m2', 'Other Artist')) "
        "AS t(artist_mbid, name)",
        "artist_aliases": "SELECT * FROM (VALUES ('m1', 'Anna Jóns')) AS t(artist_mbid, alias)",
        "recording_artists": "SELECT * FROM (VALUES ('r1', 'm1'), ('r2', 'm1'), ('r3', 'm2'), "
        "('r4', 'm1')) AS t(recording_mbid, artist_mbid)",
        "recordings": "SELECT * FROM (VALUES ('r1', 'Night Train', '1984-03-01'), "
        "('r2', 'Night Train (Remix)', '1979'), ('r3', 'Riverside', '1960'), "
        "('r4', 'Riverside', NULL)) AS t(recording_mbid, title, first_release_date)",
    }
    for name, sql in tables.items():
        duckdb.sql(sql).write_parquet(str(folder / f"{name}.parquet"))


def test_musicbrainz_gives_the_earliest_year_of_the_artist_and_title(tmp_path):
    write_musicbrainz(tmp_path / "mb")

    # The alias names the artist, and the title matches without its part in brackets.
    # "Riverside" of the artist has no date, and the dated one is of another artist.
    assert year_lookup.musicbrainz_years(tmp_path / "mb", SONGS) == {"s1": 1979}


def test_musicbrainz_states_the_tables_that_a_folder_lacks(tmp_path):
    write_musicbrainz(tmp_path / "mb")
    (tmp_path / "mb" / "recordings.parquet").unlink()

    with pytest.raises(FileNotFoundError, match="recordings"):
        year_lookup.musicbrainz_years(tmp_path / "mb", SONGS)


def test_a_dump_gives_the_year_that_it_prints_for_the_artist_and_title(tmp_path):
    dump = paths.clean_dump_dir(tmp_path, "example", "20260102")
    rows = [
        credit("d1", "ANNA JONS", "Night Train", "k1") | {"year": 1991},
        credit("d2", "Anna Jons", "Night Train (Remastered)", "k2") | {"year": 1985},
        credit("d3", "Anna Jons", "Riverside", "k3"),
        credit("d4", "Other Artist", "Riverside", "k4") | {"year": 1970},
    ]
    write(schemas.DUMP_SONGS, dump, rows)
    write(schemas.DUMP_ARTIST_NAMES, dump, [])

    assert year_lookup.dump_years(dump, SONGS) == {"s1": 1985}


KNOWN = [("Anna Jons", f"Known {number}", 1980 + number) for number in range(5)]


def answer(*songs: tuple[str, str, str]) -> bytes:
    """An invented iTunes answer: the songs, and the songs of `KNOWN` with their year."""
    songs += tuple((artist, title, f"{year}-01-01T12:00:00Z") for artist, title, year in KNOWN)
    results = [{"artistName": a, "trackName": t, "releaseDate": d} for a, t, d in songs]
    return json.dumps({"resultCount": len(results), "results": results}).encode("utf-8")


def test_itunes_answers_are_kept_and_an_artist_is_asked_one_time(tmp_path):
    asked, waits = [], []

    def fetch(url: str) -> tuple[int, dict, bytes]:
        asked.append(url)
        songs = [
            ("Anna Jons", "Night Train", "1990-01-01T12:00:00Z"),
            ("Anna Jons", "Night Train - Single", "1988-01-01T12:00:00Z"),
            ("Anna Jons & Friends", "Riverside", "1971-01-01T12:00:00Z"),
        ]
        return 200, {}, answer(*songs)

    first = year_lookup.fetch_itunes(
        tmp_path,
        {"ISL": ["Anna Jóns", "ANNA JONS", "Bára"]},
        "20260105",
        fetch=fetch,
        sleep=waits.append,
    )

    assert (first["artists_asked"], first["artists_answered"]) == (2, 2)
    assert "term=Anna%20J%C3%B3ns" in asked[0]
    assert waits == [year_lookup.ITUNES_MIN_DELAY]
    assert manifests.read_manifest(first["path"]).source == "itunes"
    with gzip.open(first["path"] / "ISL.jsonl.gz", "rt", encoding="utf-8") as lines:
        assert [json.loads(line)["artist_key"] for line in lines] == ["anna jons", "bara"]
    # A song of a joint credit is not a song of the artist.
    assert year_lookup.itunes_years(tmp_path, SONGS, KNOWN) == {"s1": 1990}
    # iTunes dates 4 of the 5 known songs well: the artist counts. With 3 of 5, or with
    # fewer than 5 known songs, the artist does not count.
    late = [(artist, title, year + 9) for artist, title, year in KNOWN]
    assert year_lookup.itunes_years(tmp_path, SONGS, KNOWN[:4] + late[4:]) == {"s1": 1990}
    assert year_lookup.itunes_years(tmp_path, SONGS, KNOWN[:3] + late[3:]) == {}
    assert year_lookup.itunes_years(tmp_path, SONGS, KNOWN[:4]) == {}

    second = year_lookup.fetch_itunes(
        tmp_path, {"ISL": ["Anna Jons"]}, "20260106", fetch=fetch, sleep=waits.append
    )

    assert (second["artists_asked"], second["artists_asked_before"]) == (0, 1)
    assert second["path"] is None and len(asked) == 2
    with pytest.raises(FileExistsError):
        year_lookup.fetch_itunes(tmp_path, {"ISL": ["New Name"]}, "20260105", fetch=fetch)


def test_itunes_stops_at_a_refusal_and_states_it(tmp_path):
    def fetch(url: str) -> tuple[int, dict, bytes]:
        return (403, {}, b"") if "Second" in url else (200, {}, answer())

    result = year_lookup.fetch_itunes(
        tmp_path,
        {"ISL": ["First", "Second", "Third"], "NOR": ["Fourth"]},
        "20260105",
        fetch=fetch,
        sleep=lambda seconds: None,
    )

    assert (result["artists_asked"], result["artists_answered"]) == (2, 1)
    assert "status 403" in result["stopped"]
    assert "status 403" in manifests.read_manifest(result["path"]).notes
    assert not (result["path"] / "NOR.jsonl.gz").exists()


def test_a_held_song_takes_the_year_of_the_first_source_that_has_it(tmp_path):
    data, countries = tmp_path / "data", tmp_path / "countries"
    _, country = make_folders(data)
    other = paths.clean_dump_dir(data, "other", "20260102")
    rows = [
        credit("o1", "Anna Jons", "Both Song", "k1") | {"source": "other", "year": 1987},
        credit("o2", "Anna Jons", "Printed Song", "k2") | {"source": "other", "year": 1992},
        credit("o3", "Anna Jons", "Store Song", "k3") | {"source": "other"},
    ]
    write(schemas.DUMP_SONGS, other, rows)
    write(schemas.DUMP_ARTIST_NAMES, other, [])
    manifests.write_manifest(data, other, "clean_dump", source="other", inputs=["raw/y/20260101/"])
    catalog = paths.clean_catalog_dir(data, "musicbrainz", "20260103")
    write_musicbrainz(catalog)
    duckdb.sql(
        "SELECT * FROM (VALUES ('r1', 'Both Song', '1975'), ('r2', 'Linked Song', '1969')) "
        "AS t(recording_mbid, title, first_release_date)"
    ).write_parquet(str(catalog / "recordings.parquet"))
    manifests.write_manifest(
        data, catalog, "clean_catalog", source="musicbrainz", inputs=["raw/musicbrainz/20260103/"]
    )
    year_lookup.fetch_itunes(
        data,
        {"ISL": ["Anna Jons"]},
        "20260105",
        fetch=lambda url: (
            200,
            {},
            answer(
                ("Anna Jons", "Store Song", "2001-05-05T12:00:00Z"),
                ("Anna Jons", "Printed Song", "2010-05-05T12:00:00Z"),
            ),
        ),
    )
    (country / schemas.COUNTRY_SONGS.file).unlink()
    (country / schemas.COUNTRY_LINKS.file).unlink()
    from_other = {"source": "other"}
    write(
        schemas.COUNTRY_SONGS,
        country,
        [
            held("s1", "a1", "Anna Jons", "Both Song", "h1")
            | from_other
            | {"source_song_id": "o1"},
            held("s2", "a1", "Anna Jons", "Printed Song", "h2")
            | from_other
            | {"source_song_id": "o2"},
            held("s3", "a1", "Anna Jons", "Store Song", "h3")
            | from_other
            | {"source_song_id": "o3"},
            held("s4", "a1", "Anna Jons", "Linked Song", "h4"),
            # iTunes dates these songs of the artist as Discogs does, so the artist counts.
            *(
                held(f"k{number}", "a1", artist, title, f"hk{number}")
                | {"year": year, "year_source": "discogs"}
                for number, (artist, title, year) in enumerate(KNOWN)
            ),
        ],
    )
    link = {
        "country_iso3": "ISL",
        "song_id": "s4",
        "artist_id": "a1",
        "source": "invented",
        "discogs_release_id": 100,
        "discogs_track_index": 4,
        "match_method": "old_layout",
        "run_id": RUN,
    }
    write(schemas.COUNTRY_LINKS, country, [link])
    manifests.write_manifest(
        data, country, "country_songs", country_iso3="ISL", run_id=RUN, inputs=["lyrics/isl/"]
    )
    write_discogs(tmp_path / "discogs")

    result = dump_match.date_held_songs(data, "ISL", tmp_path / "discogs", countries=countries)

    assert result["songs_dated"] == 4
    assert result["songs_dated_by_title"] == {"musicbrainz": 2, "itunes": 1}
    assert (result["songs_dated_by_source_year"], result["links"]) == (1, 1)
    songs = duckdb.sql(
        f"SELECT song_id, year, year_source, year_basis "
        f"FROM '{(result['path'] / 'songs.parquet').as_posix()}' WHERE song_id LIKE 's%' ORDER BY 1"
    ).fetchall()
    assert songs == [
        # MusicBrainz comes before the year that the source prints.
        ("s1", 1975, "musicbrainz", "artist_title_match"),
        # The year that the source prints comes before iTunes.
        ("s2", 1992, "other", "source_printed_unverified"),
        ("s3", 2001, "itunes", "artist_title_match"),
        # A song with a Discogs track that has no year keeps its link.
        ("s4", 1969, "musicbrainz", "artist_title_match"),
    ]
    inputs = manifests.read_manifest(result["path"]).inputs
    assert {"clean/catalog/musicbrainz/20260103/", "raw/itunes/20260105/"} <= set(inputs)
