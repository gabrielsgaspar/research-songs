"""The confirmed-credit rule of `dump_match`: songs of a roster artist with no catalog track."""

import json
from pathlib import Path

import duckdb
import pandas as pd
import pytest

from songs.common import manifests, paths, run_records, schemas
from songs.stage_00_ingest import dump_match

RUN = "20260101T000000Z"


def write(table: schemas.Table, folder: Path, rows: list[dict]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    names = [column.name for column in table.all_columns]
    schemas.write_table(
        table, schemas.cast_to_schema(table, pd.DataFrame(rows).reindex(columns=names)), folder
    )


def song(song_id: str, artist_id: str, title: str, year: int | None = None) -> dict:
    return {
        "source_song_id": song_id,
        "artist_name": "Anna Jons",
        "source_artist_id": artist_id,
        "credit_position": 1,
        "song_name": title,
        "lyrics": f"an invented line of text for the tests, song {song_id}",
        "lyrics_sha256": f"h{song_id}",
        "year": year,
    }


def make(
    data: Path,
    source: str = "example",
    tag: str | None = None,
    held: list | None = None,
    album: str | None = None,
) -> tuple[Path, Path]:
    """A dump with two dump artists of one name: x1 shares 3 of 6 titles, x2 3 of 16."""
    dump = paths.clean_dump_dir(data, source, "20260102")
    rows = [song(f"a{n}", "x1", title) for n, title in enumerate(("Alpha", "Beta", "Gamma"))]
    rows += [song("n1", "x1", "New One", 2001), song("n2", "x1", "New Two") | {"album": album}]
    rows += [song("n3", "x1", "New One (Live)", 2003)]
    rows += [song(f"b{n}", "x2", title) for n, title in enumerate(("Alpha", "Beta", "Gamma"))]
    rows += [song(f"o{n:02}", "x2", f"Other {n}", 2010) for n in range(13)]
    write(schemas.DUMP_SONGS, dump, [row | {"source": source} for row in rows])
    write(schemas.DUMP_ARTIST_NAMES, dump, [])
    country = paths.country_songs_dir(data, "ISL", RUN)
    write(schemas.COUNTRY_SONGS, country, held or [])
    roster = {
        "country_iso3": "ISL",
        "artist_id": "a1",
        "artist_name": "Anna Jons",
        "attempted": True,
        "songs": 1,
        "discogs_artist_id": "11",
        "country_tag": tag,
    }
    write(schemas.COUNTRY_ARTISTS, country, [roster])
    write(schemas.COUNTRY_LINKS, country, [])
    discogs = data / "discogs"
    discogs.mkdir()
    tables = {
        "release_artists": "SELECT * FROM (VALUES (100, 11), (101, 11), (102, 11), (103, 99), "
        "(104, 11)) AS t(release_id, artist_id)",
        "release_track_artists": "SELECT * FROM (VALUES (100, 1, 11)) "
        "AS t(release_id, track_index, artist_id)",
        "release_tracklist": "SELECT * FROM (VALUES (100, 1, 'Alpha'), (100, 2, 'Beta'), "
        "(100, 3, 'Gamma')) AS t(release_id, track_index, title)",
        "releases": "SELECT * FROM (VALUES (100, NULL, '1995', 'Iceland', 'Alpha Days', 'Album'), "
        "(101, NULL, '1993', 'Iceland', 'First Record', 'Album'), "
        "(102, NULL, '1990', 'Iceland', 'Second Record', 'Album'), "
        "(103, NULL, '1980', 'Iceland', 'Third Record', 'Album'), "
        "(104, NULL, '1985', 'Iceland', 'Fourth Record', 'Single')) "
        "AS t(release_id, master_id, released, country, title, estimated_release_type)",
        "release_formats": "SELECT * FROM (VALUES (102, 'CD', 1, 'Compilation')) "
        "AS t(release_id, format_name, qty, description)",
        "masters": "SELECT * FROM (VALUES (50, 1997)) AS t(master_id, year)",
    }
    for name, sql in tables.items():
        duckdb.execute(f"COPY ({sql}) TO '{(discogs / name).as_posix()}.parquet'")
    return dump, country


def plan(data: Path, source: str = "example", **options) -> dict:
    dump, country = (
        data / "clean" / "dumps" / source / "20260102",
        paths.country_songs_dir(data, "ISL", RUN),
    )
    other = options.pop("other_country", frozenset())
    return dump_match.would_add(
        dump, country, data / "discogs", source, "ISL", {}, other, **options
    )


def test_a_confirmed_credit_adds_its_songs_that_have_a_year(tmp_path):
    make(tmp_path)
    result = plan(tmp_path)
    credited = {
        k: v for k, v in result["chosen"].items() if v["discogs_class"] == "confirmed_credit"
    }
    assert set(credited) == {"n1"}
    assert (credited["n1"]["year"], credited["n1"]["year_source"]) == (2001, "example")
    assert credited["n1"]["year_basis"] == dump_match.SOURCE_YEAR_BASIS
    assert credited["n1"]["match_method"] == dump_match.CONFIRMED_METHOD
    assert result["by_confirmed_credit"] == 1
    # n2 has no year. x2 shares 3 titles of 16 songs, under `MIN_CREDIT_SHARE`.
    assert result["rejected"][dump_match.CONFIRMED_NO_YEAR] == 1
    assert result["rejected"]["no_track"] == 13
    # n3 is a live version: it has no first release that its year can describe.
    assert result["rejected"][dump_match.CONFIRMED_VARIANT] == 1
    assert result["rejected"]["held_loose_title"] == 0
    assert len(result["chosen"]) + sum(result["rejected"].values()) == result["songs_in"]


@pytest.mark.parametrize(
    "case",
    ["verified_catalog", "other_country", "unverified_tag", "composition_year"],
)
def test_the_rule_is_off_or_gives_no_year(tmp_path, monkeypatch, case):
    from songs.stage_00_ingest import catalog_comparison

    monkeypatch.setattr(catalog_comparison, "artist_origins", lambda *_: {})
    source = "todotango" if case == "composition_year" else "example"
    make(tmp_path, source, dump_match.UNVERIFIED_TAG if case == "unverified_tag" else None)
    options = {
        "verified_catalog": {"verified_catalog": True},
        "other_country": {"other_country": frozenset({"a1"})},
    }.get(case, {})
    result = plan(tmp_path, source, **options)
    assert result["by_confirmed_credit"] == 0
    no_year = 2 if case == "composition_year" else 0
    assert result["rejected"][dump_match.CONFIRMED_NO_YEAR] == no_year


def test_the_import_writes_the_year_basis_and_the_link_of_a_confirmed_credit(tmp_path):
    data, countries = tmp_path / "data", tmp_path / "countries"
    dump, country = make(data, "kasilyrics")
    manifests.write_manifest(data, dump, "clean_dump", source="kasilyrics", inputs=["raw/x/1/"])
    manifests.write_manifest(
        data, country, "country_songs", country_iso3="ISL", run_id=RUN, inputs=["lyrics/isl/"]
    )
    survey = dump_match.survey(data, "ISL", ["kasilyrics"], data / "discogs")[0]

    result = dump_match.import_dump(
        data, "kasilyrics", "ISL", data / "discogs", discogs_label="test", countries=countries
    )

    assert survey["would_add"] == result["songs_added"] == 4
    assert survey["would_add_by_confirmed_credit"] == 1
    out = result["path"].as_posix()
    assert duckdb.execute(
        f"SELECT year, year_source, year_basis FROM '{out}/songs.parquet' "
        "WHERE source_song_id = 'n1'"
    ).fetchall() == [(2001, "kasilyrics", "source_printed_unverified")]
    assert duckdb.execute(
        f"SELECT discogs_release_id, match_method FROM '{out}/links.parquet' "
        "WHERE source_song_id = 'n1'"
    ).fetchall() == [(None, "dump_confirmed_credit")]
    counts = manifests.read_manifest(result["path"]).counts
    assert counts["dump_songs_added_by_confirmed_credit"] == 1
    assert counts["dump_songs_confirmed_credit_no_year"] == 1
    assert counts["dump_songs_dated_by_album"] == 0
    (record,) = run_records.read_run_records("ISL", countries)
    assert "dump_confirmed_credit" in record.notes


def test_a_credit_needs_enough_matched_titles_and_share():
    found = [
        {"source_song_id": s, "roster_artist_id": "a", "discogs_class": c, "catalog_title": t}
        | {"discogs_artist_id": "1"}
        for s, c, t in [
            ("m1", "exact", True),
            ("m2", "held_loose_title", True),
            ("m3", dump_match.MUSICBRAINZ_CLASS, False),
            ("n1", "no_track", False),
            ("z1", "exact", True),
            ("z2", "no_track", False),
        ]
    ]
    songs = {s: {"credits": ["c1"]} for s in ("m1", "m2", "m3", "n1")}
    songs |= {s: {"credits": ["c2"]} for s in ("z1", "z2")}
    assert [r["source_song_id"] for r in dump_match.confirmed_credits(found, songs, set())] == [
        "n1"
    ]
    assert dump_match.confirmed_credits(found, songs, {"a"}) == []


def held_song(number: int, artist_id: str = "a1", **over) -> dict:
    return {
        "country_iso3": "ISL",
        "song_id": f"s{artist_id}{number}",
        "artist_id": artist_id,
        "artist_name": "Anna Jons",
        "song_name": f"Known {number}",
        "source": "invented",
        "lyrics": "invented line",
        "lyrics_sha256": f"k{artist_id}{number}",
        "year": 1980 + number,
        "year_source": "discogs",
        "route": "old_layout",
        "run_id": RUN,
    } | over


def test_itunes_dates_a_confirmed_song_when_held_songs_pass_the_gate(tmp_path):
    from songs.stage_00_ingest import year_lookup

    make(tmp_path, held=[held_song(number) for number in range(5)])
    make(tmp_path / "bare")
    known = [(f"Known {n}", f"{1980 + n}-01-01T12:00:00Z") for n in range(5)]
    results = [
        {"artistName": "Anna Jons", "trackName": title, "releaseDate": date}
        for title, date in [*known, ("New Two", "1999-01-01T12:00:00Z")]
    ]
    body = json.dumps({"results": results}).encode("utf-8")
    year_lookup.fetch_itunes(
        tmp_path,
        {"ISL": ["Anna Jons"]},
        "20260105",
        fetch=lambda _: (200, {}, body),
        sleep=lambda _: None,
    )

    chosen = plan(tmp_path)["chosen"]

    assert (chosen["n2"]["year"], chosen["n2"]["year_source"]) == (1999, "itunes")
    assert chosen["n2"]["year_basis"] == dump_match.TITLE_BASIS
    # Without the held songs, the 3 songs of the dump with a Discogs year are too few.
    year_lookup.fetch_itunes(
        tmp_path / "bare",
        {"ISL": ["Anna Jons"]},
        "20260105",
        fetch=lambda _: (200, {}, body),
        sleep=lambda _: None,
    )
    assert "n2" not in plan(tmp_path / "bare")["chosen"]


def test_confirmed_artists_have_a_catalog_id_and_most_linked_songs_first(tmp_path):
    country = paths.country_songs_dir(tmp_path, "ISL", RUN)
    roster = [
        ("a1", "Anna", "11", None, None, 4),
        ("a2", "Bara", "22", None, None, 2),
        ("a3", "Cecil", "33", None, dump_match.UNVERIFIED_TAG, 5),
        ("a4", "Dora", None, None, None, 5),
        ("a5", "Erla", None, "mb5", None, 6),
    ]
    write(
        schemas.COUNTRY_ARTISTS,
        country,
        [
            {"country_iso3": "ISL", "artist_id": a, "artist_name": name, "attempted": True}
            | {"songs": 1, "discogs_artist_id": dg, "musicbrainz_artist_id": mb, "country_tag": tag}
            for a, name, dg, mb, tag, _ in roster
        ],
    )
    write(schemas.COUNTRY_SONGS, country, [])
    links = [
        {"country_iso3": "ISL", "song_id": f"{a}{n}", "artist_id": a, "source": "invented"}
        | {"discogs_release_id": str(n), "discogs_track_index": "1", "run_id": RUN}
        for a, *_, number in roster
        for n in range(number)
    ]
    write(schemas.COUNTRY_LINKS, country, links)
    manifests.write_manifest(
        tmp_path, country, "country_songs", country_iso3="ISL", run_id=RUN, inputs=["lyrics/isl/"]
    )

    assert dump_match.confirmed_artists(tmp_path, "ISL") == ["Erla", "Anna"]
    assert dump_match.confirmed_artists(tmp_path, "ISL", 1) == ["Erla"]


@pytest.mark.parametrize(
    ("title", "text", "refused"),
    [
        ("New One (Live)", None, True),
        ("New One Live 2007", None, True),
        ("New One - En Vivo", None, True),
        ("New One Remix (feat. Bo Dee)", None, True),
        ("New One Versión Original", None, True),
        ("New One English Translation", None, True),
        ("New One Acoustic Room Session", None, True),
        ("New One snippet", None, True),
        ("New One", "[Unreleased take]\ninvented line", True),
        ("Live Forever", None, False),
        ("New One", "an invented line that leaks", False),
        (None, None, False),
    ],
)
def test_a_version_or_an_unreleased_take_is_not_a_first_release(title, text, refused):
    assert dump_match.not_first_release(title, text) is refused


def test_drop_confirmed_leaves_out_the_refused_songs_of_one_day(tmp_path):
    data, countries = tmp_path / "data", tmp_path / "countries"
    country = paths.country_songs_dir(data, "ISL", RUN)
    titles = {"c1": "New One", "c2": "New One Remix", "c3": "Old One (Demo)", "k1": "Kept (Live)"}
    write(
        schemas.COUNTRY_SONGS,
        country,
        [held_song(n, song_id=s, song_name=t) for n, (s, t) in enumerate(titles.items())],
    )
    days = {"c1": "20261215T010000Z", "c2": "20261215T020000Z", "c3": "20261214T010000Z"}
    links = [
        {"country_iso3": "ISL", "song_id": s, "artist_id": "a1", "source": "invented"}
        | {"match_method": "exact" if s == "k1" else dump_match.CONFIRMED_METHOD}
        | {"run_id": days.get(s, RUN), "discogs_release_id": s, "discogs_track_index": "1"}
        for s in titles
    ]
    write(schemas.COUNTRY_LINKS, country, links)
    roster = {"country_iso3": "ISL", "artist_id": "a1", "artist_name": "Anna Jons"}
    write(schemas.COUNTRY_ARTISTS, country, [roster | {"attempted": True, "songs": 4}])
    manifests.write_manifest(
        data, country, "country_songs", country_iso3="ISL", run_id=RUN, inputs=["lyrics/isl/"]
    )

    dry = dump_match.drop_confirmed(data, "ISL", "20261215", countries=countries)
    result = dump_match.drop_confirmed(data, "ISL", "20261215", write=True, countries=countries)

    assert dry == {"songs": 4, "confirmed": 2, "dropped": 1, "path": None}
    out = result["path"].as_posix()
    kept = duckdb.execute(f"SELECT song_id FROM '{out}/songs.parquet' ORDER BY 1").fetchall()
    assert kept == [("c1",), ("c3",), ("k1",)]
    assert duckdb.execute(f"SELECT count(*) FROM '{out}/links.parquet'").fetchall() == [(3,)]
    assert duckdb.execute(f"SELECT songs FROM '{out}/artists.parquet'").fetchall() == [(3,)]
    assert manifests.read_manifest(result["path"]).counts["songs_dropped"] == 1
    (record,) = run_records.read_run_records("ISL", countries)
    assert record.route == dump_match.CONFIRMED_DROP_ROUTE
    with pytest.raises(ValueError, match="day name"):
        dump_match.drop_confirmed(data, "ISL", "2026-12-15")


@pytest.mark.parametrize(
    ("album", "year"),
    [
        ("First Record", 1993),
        ("first record!", 1993),
        ("Second Record", None),
        ("Third Record", None),
        ("Fourth Record", None),
        (None, None),
    ],
)
def test_the_album_in_discogs_dates_a_confirmed_song_with_no_other_year(tmp_path, album, year):
    # 102 is a compilation, 103 a release of another artist with the same name, 104 a single.
    make(tmp_path, album=album)
    result = plan(tmp_path)
    if year is None:
        assert "n2" not in result["chosen"]
        assert result["by_album"] == 0
        return
    row = result["chosen"]["n2"]
    assert (row["year"], row["year_source"], row["year_basis"]) == (
        year,
        dump_match.ALBUM_SOURCE,
        dump_match.ALBUM_BASIS,
    )
    assert result["by_album"] == 1


def test_an_album_title_of_a_collection_or_a_live_record_gives_no_year():
    releases = [("Greatest Hits", 1999, False, True), ("Night Songs", 1987, False, True)]
    assert dump_match.album_year(releases, "Greatest Hits") is None
    assert dump_match.album_year(releases, "Greatest Hits", guard=False) == 1999
    assert dump_match.album_year(releases, "Night Songs (Remastered)") == 1987
