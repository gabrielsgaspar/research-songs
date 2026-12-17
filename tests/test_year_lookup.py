"""Years from MusicBrainz, a lyric dump and iTunes. All names and titles are invented."""

import gzip
import json
from pathlib import Path

import duckdb
import pytest
from test_dump_match import RUN, artist, credit, held, make_folders, write, write_discogs

from songs.common import manifests, paths, run_records, schemas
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
        # m3 is another artist with the name of m1. Only m1 links to the Discogs artist 11.
        "artists": "SELECT * FROM (VALUES ('m1', 'A. Jons'), ('m2', 'Other Artist'), "
        "('m3', 'Anna Jons')) AS t(artist_mbid, name)",
        "artist_aliases": "SELECT * FROM (VALUES ('m1', 'Anna Jóns')) AS t(artist_mbid, alias)",
        "artist_urls": "SELECT * FROM (VALUES ('m1', 'https://www.discogs.com/artist/11'), "
        "('m1', 'https://example.test/artist/12'), ('m3', 'https://www.discogs.com/artist/77')) "
        "AS t(artist_mbid, url)",
        "recording_artists": "SELECT * FROM (VALUES ('r1', 'm1'), ('r2', 'm1'), ('r3', 'm2'), "
        "('r4', 'm1'), ('r5', 'm3'), ('r6', 'm1'), ('r7', 'm1'), ('r8', 'm3')) "
        "AS t(recording_mbid, artist_mbid)",
        "recordings": "SELECT * FROM (VALUES ('r1', 'Night Train', '1984-03-01'), "
        "('r2', 'Night Train (Remix)', '1979'), ('r3', 'Riverside', '1960'), "
        "('r4', 'Riverside', NULL), ('r5', 'Harbour Song', '1950'), ('r6', 'Lantern', '1988'), "
        "('r7', 'Shared Song', '1970'), ('r8', 'Shared Song', '1990')) "
        "AS t(recording_mbid, title, first_release_date)",
    }
    for name, sql in tables.items():
        duckdb.sql(sql).write_parquet(str(folder / f"{name}.parquet"))


def test_recording_requires_a_unique_artist_id_and_title(tmp_path):
    folder = tmp_path / "mb"
    write_musicbrainz(folder)
    songs = SONGS + [
        ("s5", "Anna Jons", "Harbour Song"),
        ("s6", "Anna Jons", "Shared Song"),
        ("s7", "An unrelated spelling", "Lantern"),
        ("s8", "Another spelling", "Lantern"),
    ]
    found, blocked = year_lookup.musicbrainz_recordings(
        folder, songs, {s: 11 for s in ("s1", "s2", "s5", "s6", "s7")}, {"s8": "m1"}
    )
    assert found == {"s2": ("m1", "r4", None), "s7": ("m1", "r6", 1988), "s8": ("m1", "r6", 1988)}
    assert blocked == {"s1", "s5", "s6"}
    assert year_lookup.musicbrainz_recordings(folder, songs, {}, {}) == ({}, set())


def test_musicbrainz_states_the_tables_that_a_folder_lacks(tmp_path):
    write_musicbrainz(tmp_path / "mb")
    (tmp_path / "mb" / "recordings.parquet").unlink()
    with pytest.raises(FileNotFoundError, match="recordings"):
        year_lookup.musicbrainz_recordings(tmp_path / "mb", SONGS, {}, {})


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


def test_itunes_takes_the_latin_artist_of_an_answer_for_a_name_in_arabic_script(tmp_path):
    name = "نديم قمر"
    known = [(name, f"Known {number}", 1980 + number) for number in range(5)]
    songs = [("Nadim Qamar", title, f"{year}-01-01T12:00:00Z") for _, title, year in known]
    songs += [("Nadim Qamar", "Nadim Qamar", "1999-01-01T12:00:00Z")]
    songs += [("Other Singer", "Lantern Song", "2001-01-01T12:00:00Z")]
    body = json.dumps(
        {"results": [{"artistName": a, "trackName": t, "releaseDate": d} for a, t, d in songs]}
    ).encode("utf-8")
    year_lookup.fetch_itunes(
        tmp_path, {"EGY": [name]}, "20260105", fetch=lambda url: (200, {}, body)
    )
    # The Arabic title has the skeleton of a Latin title of the artist. The song of the
    # other artist of the answer does not count.
    wanted = [("s1", name, "نديم قمر"), ("s2", name, "Lantern Song")]
    assert year_lookup.itunes_years(tmp_path, wanted, known) == {"s1": 1999}
    assert year_lookup.answer_artist("anna jons", [{"artistName": "Other"}]) == "anna jons"


def test_itunes_reads_the_answers_of_every_day_folder(tmp_path):
    def fetch(url: str) -> tuple[int, dict, bytes]:
        artist = "Anna Jons" if "Anna" in url else "Bara Lind"
        songs = [(artist, f"Known {n}", f"{1980 + n}-01-01T12:00:00Z") for n in range(5)]
        songs.append((artist, "Night Train", "1990-01-01T12:00:00Z"))
        results = [{"artistName": a, "trackName": t, "releaseDate": d} for a, t, d in songs]
        return 200, {}, json.dumps({"results": results}).encode("utf-8")

    year_lookup.fetch_itunes(tmp_path, {"ISL": ["Anna Jons"]}, "20260105", fetch=fetch)
    year_lookup.fetch_itunes(tmp_path, {"ISL": ["Bara Lind"]}, "20260106", fetch=fetch)
    known = KNOWN + [("Bara Lind", title, year) for _, title, year in KNOWN]
    songs = [("s1", "Anna Jons", "Night Train"), ("s2", "Bara Lind", "Night Train")]
    assert year_lookup.itunes_years(tmp_path, songs, known) == {"s1": 1990, "s2": 1990}


def test_a_title_comes_from_the_page_address():
    page = "https://lyricstranslate.com/en/{}"
    rows = [
        ("s1", "a1", "Anna Jons", page.format("anna-jons-night-train-lyrics.html")),
        ("s2", "a1", "Anna Jons", page.format("anna-jons-you-lyrics.html")),
        # The address does not start with the Latin name: the artist part is the start
        # that the three addresses of the artist share.
        ("s3", "a2", "نديم", page.format("nadim-q-ya-leil-lyrics")),
        ("s4", "a2", "نديم", page.format("nadim-q-sahar-lyrics.html")),
        ("s5", "a2", "نديم", page.format("Nadim-Q-bahri-lyrics-0")),
        ("s6", "a3", "سامي", page.format("sami-nour-lantern-lyrics")),
        ("s7", "a1", "Anna Jons", page.format("12345")),
    ]
    assert year_lookup.address_titles(rows) == {
        "s1": "night train",
        "s3": "ya leil",
        "s4": "sahar",
        "s5": "bahri",
    }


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


@pytest.mark.parametrize("catalog_only", [False, True])
def test_a_held_song_takes_the_year_of_the_first_source_that_has_it(tmp_path, catalog_only):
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
            held("s5", "a1", "Anna Jons", "Encore", "h5"),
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
    write(
        schemas.COUNTRY_LINKS,
        country,
        [link | {"discogs_release_id": 999}, link | {"song_id": "s5"}],
    )
    manifests.write_manifest(
        data, country, "country_songs", country_iso3="ISL", run_id=RUN, inputs=["lyrics/isl/"]
    )
    write_discogs(tmp_path / "discogs")

    result = dump_match.date_held_songs(
        data, "ISL", tmp_path / "discogs", countries=countries, catalog_only=catalog_only
    )

    assert result["songs_dated"] == (3 if catalog_only else 5)
    expected_sources = {"musicbrainz": 2}
    if not catalog_only:
        expected_sources["itunes"] = 1
    assert result["songs_dated_by_title"] == expected_sources
    assert (result["songs_dated_by_source_year"], result["links"]) == (int(not catalog_only), 3)
    songs = duckdb.sql(
        f"SELECT song_id, year, year_source, year_basis "
        f"FROM '{(result['path'] / 'songs.parquet').as_posix()}' WHERE song_id LIKE 's%' ORDER BY 1"
    ).fetchall()
    assert songs == [
        # MusicBrainz comes before the year that the source prints.
        ("s1", 1975, "musicbrainz", "artist_title_match"),
        # The year that the source prints comes before iTunes.
        ("s2", None, None, None)
        if catalog_only
        else ("s2", 1992, "other", "source_printed_unverified"),
        ("s3", None, None, None) if catalog_only else ("s3", 2001, "itunes", "artist_title_match"),
        # A song with a Discogs track that has no year keeps its link.
        ("s4", 1969, "musicbrainz", "artist_title_match"),
        ("s5", 1997, "discogs", "discogs_earliest_release"),
    ]
    inputs = manifests.read_manifest(result["path"]).inputs
    assert "clean/catalog/musicbrainz/20260103/" in inputs
    assert ("raw/itunes/20260105/" in inputs) is not catalog_only


def test_a_recheck_takes_back_the_year_of_a_song_of_another_artist(tmp_path):
    data, countries = tmp_path / "data", tmp_path / "countries"
    _, country = make_folders(data)
    catalog = paths.clean_catalog_dir(data, "musicbrainz", "20260103")
    write_musicbrainz(catalog)
    manifests.write_manifest(
        data, catalog, "clean_catalog", source="musicbrainz", inputs=["raw/musicbrainz/20260103/"]
    )
    (country / schemas.COUNTRY_SONGS.file).unlink()
    (country / schemas.COUNTRY_ARTISTS.file).unlink()
    write(
        schemas.COUNTRY_ARTISTS, country, [artist("a1", "Anna Jons") | {"discogs_artist_id": "11"}]
    )
    by_name = {"year_source": "musicbrainz", "year_basis": "artist_title_match"}
    write(
        schemas.COUNTRY_SONGS,
        country,
        [
            # An earlier run gave these years by the name of the artist.
            held("s1", "a1", "Anna Jons", "Harbour Song", "h1") | by_name | {"year": 1950},
            held("s2", "a1", "Anna Jons", "Lantern", "h2") | by_name | {"year": 1988},
            held("s3", "a1", "Anna Jons", "Harbour Song (Live)", "h3"),
        ],
    )
    manifests.write_manifest(
        data, country, "country_songs", country_iso3="ISL", run_id=RUN, inputs=["lyrics/isl/"]
    )
    write_discogs(tmp_path / "discogs")

    # Without the recheck only s3 is read: it is a song of the other artist with the name.
    plain = dump_match.date_held_songs(data, "ISL", tmp_path / "discogs", countries=countries)
    assert (plain["path"], plain["rejected"]) == (None, {"other_artist_of_name": 1})

    result = dump_match.date_held_songs(
        data, "ISL", tmp_path / "discogs", countries=countries, recheck=True
    )

    # s2 gets the same year again: it is not read as a song of this run.
    assert (result["songs_attempted"], result["songs_dated"], result["songs_undated"]) == (2, 0, 1)
    assert result["rejected"] == {"other_artist_of_name": 2}
    songs = duckdb.sql(
        f"SELECT song_id, year, year_source, year_basis, run_id = '{RUN}' "
        f"FROM '{(result['path'] / 'songs.parquet').as_posix()}' ORDER BY 1"
    ).fetchall()
    assert songs == [
        ("s1", None, None, None, False),
        ("s2", 1988, "musicbrainz", "artist_title_match", True),
        ("s3", None, None, None, True),
    ]
    (record,) = run_records.read_run_records("ISL", countries)
    assert record.songs_accepted + sum(record.songs_rejected.values()) == record.songs_attempted


def test_a_re_release_row_takes_an_independent_year_that_is_not_later(tmp_path):
    data, countries = tmp_path / "data", tmp_path / "countries"
    _, country = make_folders(data)
    catalog = paths.clean_catalog_dir(data, "musicbrainz", "20260103")
    write_musicbrainz(catalog)
    manifests.write_manifest(
        data, catalog, "clean_catalog", source="musicbrainz", inputs=["raw/musicbrainz/20260103/"]
    )
    genius = paths.clean_dump_dir(data, "genius", "20260103")
    write(
        schemas.DUMP_SONGS,
        genius,
        [
            credit("g1", "Anna Jons", "Riverside", "k1") | {"source": "genius", "year": 2005},
            credit("g2", "Anna Jons", "Morning Song", "k2") | {"source": "genius", "year": 1991},
        ],
    )
    write(schemas.DUMP_ARTIST_NAMES, genius, [])
    manifests.write_manifest(data, genius, "clean_dump", source="genius", inputs=["raw/g/1/"])
    (country / schemas.COUNTRY_SONGS.file).unlink()
    (country / schemas.COUNTRY_ARTISTS.file).unlink()
    write(
        schemas.COUNTRY_ARTISTS, country, [artist("a1", "Anna Jons") | {"discogs_artist_id": "11"}]
    )

    def flagged(song_id: str, title: str, year: int, canonical: str | None = None) -> dict:
        row = held(song_id, "a1", "Anna Jons", title, f"h{song_id}")
        return row | {"year": year, "re_release": True, "canonical_song_id": canonical or song_id}

    write(
        schemas.COUNTRY_SONGS,
        country,
        [
            flagged("s1", "Morning Song", 1992),  # Genius 1991: confirmed
            flagged("s2", "Lantern (Live)", 1995),  # 1988: earlier
            flagged("s3", "Harbour Song", 1991),  # only another artist with the name
            flagged("s4", "Riverside", 1995),  # Genius 2005: later, not written
            flagged("s5", "Lantern", 1980),  # before 1990: does not wait
            flagged("s6", "Lantern", 1995, canonical="s1"),  # a copy: does not wait
            flagged("s7", "Unknown Tune", 1992),  # no independent year
        ],
    )
    manifests.write_manifest(
        data, country, "country_songs", country_iso3="ISL", run_id=RUN, inputs=["lyrics/isl/"]
    )
    write_discogs(tmp_path / "discogs")

    result = dump_match.date_held_songs(
        data, "ISL", tmp_path / "discogs", countries=countries, re_release=True
    )

    assert result["songs_attempted"] == 5
    assert result["re_release"] == {"confirmed": 1, "earlier": 1, "later": 1}
    assert result["rejected"] == {
        "other_artist_of_name": 1,
        "later_year": 1,
        "no_independent_year": 1,
    }
    songs = (
        schemas.read_table(schemas.COUNTRY_SONGS, result["path"])
        .order("song_id")
        .project("song_id, year, year_source, year_basis, re_release")
        .fetchall()
    )
    basis = dump_match.RE_RELEASE_BASIS
    assert songs == [
        ("s1", 1991, "genius", basis, True),
        ("s2", 1988, "musicbrainz", basis, True),
        ("s3", 1991, None, None, True),
        ("s4", 1995, None, None, True),
        ("s5", 1980, None, None, True),
        ("s6", 1995, None, None, True),
        ("s7", 1992, None, None, True),
    ]
    (record,) = run_records.read_run_records("ISL", countries)
    assert (record.songs_accepted, record.songs_rejected) == (2, result["rejected"])
    with pytest.raises(ValueError, match="re-release"):
        dump_match.date_held_songs(data, "ISL", tmp_path / "discogs", re_release=True, recheck=True)


@pytest.mark.parametrize("discogs_only", [False, True])
def test_import_dump_adds_a_song_that_musicbrainz_has_under_the_roster_artist(
    tmp_path, discogs_only
):
    data, countries = tmp_path / "data", tmp_path / "countries"
    _, country = make_folders(data)
    lyrics = paths.clean_dump_dir(data, "kasilyrics", "20260102")
    rows = [
        # No Discogs track has these titles. m1 has "Lantern" and links to the Discogs artist 11.
        credit("o1", "Anna Jons", "Lantern (Live)", "k1"),
        credit("o2", "Anna Jons", "Lantern", "k2"),
        # Only m3 has this title: another artist with the name.
        credit("o3", "Anna Jons", "Harbour Song", "k3"),
    ]
    write(schemas.DUMP_SONGS, lyrics, [row | {"source": "kasilyrics"} for row in rows])
    write(schemas.DUMP_ARTIST_NAMES, lyrics, [])
    manifests.write_manifest(
        data, lyrics, "clean_dump", source="kasilyrics", inputs=["raw/y/20260101/"]
    )
    catalog = paths.clean_catalog_dir(data, "musicbrainz", "20260103")
    write_musicbrainz(catalog)
    manifests.write_manifest(
        data, catalog, "clean_catalog", source="musicbrainz", inputs=["raw/musicbrainz/20260103/"]
    )
    manifests.write_manifest(
        data, country, "country_songs", country_iso3="ISL", run_id=RUN, inputs=["lyrics/isl/"]
    )
    write_discogs(tmp_path / "discogs")

    result = dump_match.import_dump(
        data,
        "kasilyrics",
        "ISL",
        tmp_path / "discogs",
        countries=countries,
        discogs_only=discogs_only,
    )
    if discogs_only:
        assert result["songs_added"] == 0
        assert (
            "clean/catalog/musicbrainz/20260103/"
            not in manifests.read_manifest(result["path"]).inputs
        )
        return

    assert (result["songs_added"], result["links"]) == (1, 1)
    assert result["rejected"]["held_loose_title"] == result["rejected"]["no_track"] == 1
    out = result["path"]
    added = duckdb.sql(
        f"SELECT source_song_id, song_name, year, year_source, year_basis "
        f"FROM '{(out / 'songs.parquet').as_posix()}' WHERE route = 'dump_name'"
    ).fetchall()
    assert added == [("o2", "Lantern", 1988, "musicbrainz", "artist_title_match")]
    links = duckdb.sql(
        f"SELECT source_song_id, discogs_release_id, match_method "
        f"FROM '{(out / 'links.parquet').as_posix()}'"
    ).fetchall()
    assert links == [("o2", None, "dump_musicbrainz_recording")]
    assert "clean/catalog/musicbrainz/20260103/" in manifests.read_manifest(out).inputs
    (record,) = run_records.read_run_records("ISL", countries)
    assert record.songs_accepted + sum(record.songs_rejected.values()) == record.songs_attempted
    assert "dump_musicbrainz_recording" in record.notes


def test_import_keeps_the_discogs_link_and_fills_its_year_and_adds_an_undated_recording(tmp_path):
    from test_discogs_roster import area_catalog, roster
    from test_discogs_roster import write_discogs as catalog

    data = tmp_path / "data"
    earlier = roster(data, "ISL", [("Different Name", "11")])
    dg = tmp_path / "discogs"
    catalog(dg, [(11, "Different Name", None, "Pop")], {11: ["Iceland"]})
    duckdb.default_connection().sql(
        "SELECT 11000 AS release_id,NULL::INT AS master_id,NULL::VARCHAR AS released, "
        "'Iceland' AS country"
    ).write_parquet(str(dg / "releases.parquet"))
    mb = paths.clean_catalog_dir(data, "musicbrainz", "20260103")
    area_catalog(data, mb)
    manifests.write_manifest(
        data, mb, "clean_catalog", source="musicbrainz", inputs=["raw/musicbrainz/20260103/"]
    )
    dump = paths.clean_dump_dir(data, "genius", "20260103")
    rows = [
        credit("a", "Northern Elm", "Night Song", "h1"),
        credit("b", "Fallen Light", "Still Water", "h2"),
    ]
    write(schemas.DUMP_SONGS, dump, [r | {"source": "genius"} for r in rows])
    write(schemas.DUMP_ARTIST_NAMES, dump, [])
    manifests.write_manifest(
        data, dump, "clean_dump", source="genius", inputs=["raw/genius/20260103/"]
    )
    selected = dump_match.would_add(
        dump, earlier, dg, "genius", "ISL", musicbrainz=mb, year_range=(1960, 1969)
    )
    assert set(selected["chosen"]) == {"a"}
    assert selected["chosen"]["a"]["year_source"] == "musicbrainz"
    assert selected["rejected"]["no_catalog_year"] == 1

    result = dump_match.import_dump(data, "genius", "ISL", dg, countries=tmp_path / "countries")
    out = result["path"]
    assert result["songs_added"] == 2
    assert schemas.read_table(schemas.COUNTRY_LINKS, out).order("source_song_id").project(
        "discogs_release_id,musicbrainz_recording_id,match_method"
    ).fetchall() == [
        ("11000", "elm", "dump_discogs_exact_title"),
        (None, "r", "dump_musicbrainz_recording"),
    ]
    assert schemas.read_table(schemas.COUNTRY_SONGS, out).order("source_song_id").project(
        "year,year_source"
    ).fetchall() == [(1963, "musicbrainz"), (None, None)]
    assert schemas.read_table(schemas.COUNTRY_ARTISTS, out).filter(
        "musicbrainz_artist_id='local'"
    ).project("country_tag").fetchall() == [("musicbrainz_artist_area",)]
    assert len(schemas.read_table(schemas.COUNTRY_SONGS, earlier)) == 0
