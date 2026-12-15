"""`dump_match.script_bridges`: a dump artist named in another script as a roster artist."""

from pathlib import Path

import duckdb
import pandas as pd

from songs.common import paths, schemas
from songs.stage_00_ingest import dump_match

RUN = "20260101T000000Z"
TITLES = ("第一歌", "第二歌", "第三歌", "第四歌", "第五歌")
SHARED = ("共同一", "共同二", "共同三", "共同四", "共同五")
GROUP = ("合唱一", "合唱二", "合唱三", "合唱四", "合唱五", "合唱六")


def write(table: schemas.Table, folder: Path, rows: list[dict]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    names = [column.name for column in table.all_columns]
    schemas.write_table(
        table, schemas.cast_to_schema(table, pd.DataFrame(rows).reindex(columns=names)), folder
    )


def song(song_id: str, artist: str, credit: str, title: str, year: int | None = None) -> dict:
    return {
        "source": "example",
        "source_song_id": song_id,
        "artist_name": artist,
        "source_artist_id": credit,
        "credit_position": 1,
        "song_name": title,
        "lyrics": f"an invented line of text for the tests, song {song_id}",
        "lyrics_sha256": f"h{song_id}",
        "year": year,
    }


def values(rows: list[tuple], columns: str) -> str:
    return f"SELECT * FROM (VALUES {', '.join(map(repr, rows))}) AS t({columns})"


def make(data: Path) -> tuple[Path, Path, Path]:
    """Invented names: 林小明 is a name variation of roster artist a1, 陳大文 shares five titles
    with a2, 王氏 shares five titles with a3 and with a4, and 群星 is a name variation of a1
    but shares six titles with a Discogs artist that is on no roster. "Chen Da Wen" is a
    Latin name with the titles of a2."""
    dump = paths.clean_dump_dir(data, "example", "20260102")
    rows = [song("l1", "林小明", "x1", "春日")]
    rows += [song(f"t{n}", "陳大文", "x2", title) for n, title in enumerate(TITLES, 1)]
    rows += [song("t6", "陳大文", "x2", "新的歌", 2005), song("t7", "陳大文", "x2", "新的歌", 1998)]
    rows += [song(f"u{n}", "王氏", "x3", title) for n, title in enumerate(SHARED)]
    rows += [song(f"v{n}", "群星", "x4", title) for n, title in enumerate(GROUP)]
    rows += [song(f"c{n}", "Chen Da Wen", "x5", title) for n, title in enumerate(TITLES)]
    write(schemas.DUMP_SONGS, dump, rows)
    write(schemas.DUMP_ARTIST_NAMES, dump, [])
    country = paths.country_songs_dir(data, "MYS", RUN)
    write(schemas.COUNTRY_SONGS, country, [])
    roster = [
        ("a1", "Lin Xiaoming", "11"),
        ("a2", "Chen Dawen", "12"),
        ("a3", "Wang Er", "13"),
        ("a4", "Wang San", "14"),
    ]
    write(
        schemas.COUNTRY_ARTISTS,
        country,
        [
            {"country_iso3": "MYS", "artist_id": a, "artist_name": n, "discogs_artist_id": d}
            | {"attempted": True, "songs": 0}
            for a, n, d in roster
        ],
    )
    write(schemas.COUNTRY_LINKS, country, [])
    discogs = data / "discogs"
    discogs.mkdir()
    tracks = [(100, 1, "春日")]
    tracks += [(200, n, title) for n, title in enumerate(TITLES, 1)]
    tracks += [(300, n, title) for n, title in enumerate(SHARED, 1)]
    tracks += [(301, n, title) for n, title in enumerate(SHARED, 1)]
    tracks += [(400, n, title) for n, title in enumerate(GROUP, 1)]
    tracks += [(401, n, title) for n, title in enumerate(GROUP[:2], 1)]
    releases = [
        (r, 0, "1995", "Malaysia", "Album", "Album") for r in (100, 200, 300, 301, 400, 401)
    ]
    tables = {
        "release_artists": values(
            [(100, 11), (200, 12), (300, 13), (301, 14), (400, 15), (401, 11)],
            "release_id, artist_id",
        ),
        "release_track_artists": values([(100, 1, 11)], "release_id, track_index, artist_id"),
        "release_tracklist": values(tracks, "release_id, track_index, title"),
        "releases": values(
            releases, "release_id, master_id, released, country, title, estimated_release_type"
        ),
        "masters": values([(50, 1997)], "master_id, year"),
        "artists": values(
            [(11, "Lin Xiaoming"), (12, "Chen Dawen"), (13, "Wang Er"), (14, "Wang San")]
            + [(15, "Someone Else")],
            "artist_id, name",
        ),
        "artist_namevariations": values([(11, "群星"), (11, "林小明")], "artist_id, namevariation"),
        "artist_aliases": values([(13, 99, "Er")], "artist_id, alias_artist_id, alias_name"),
    }
    for name, sql in tables.items():
        duckdb.execute(f"COPY ({sql}) TO '{(discogs / name).as_posix()}.parquet'")
    return dump, country, discogs


def test_a_name_variation_or_shared_titles_bridge_a_dump_artist(tmp_path):
    dump, country, discogs = make(tmp_path)
    result = dump_match.script_bridges(dump, country, discogs, "MYS")
    # 王氏 shares as many titles with a3 as with a4; "Chen Da Wen" is a Latin name.
    assert result["bridges"] == {"林小明": "a1", "陳大文": "a2"}
    # 群星 shares most titles with an artist on no roster: the name of a1 is refused.
    assert dict(result["refused"]) == {"other_artist": 1}


def test_the_songs_of_a_bridged_artist_say_so_and_take_the_earliest_printed_year(tmp_path):
    dump, country, discogs = make(tmp_path)
    plan = dump_match.would_add(dump, country, discogs, "example", "MYS", {}, frozenset())
    chosen = plan["chosen"]
    assert set(chosen) == {"l1", "t1", "t2", "t3", "t4", "t5", "t6"}
    assert chosen["l1"]["match_method"] == "dump_discogs_exact_title" + dump_match.BY_SCRIPT
    # t6 and t7 are two pages of one song; the earlier printed year is kept.
    assert chosen["t6"]["match_method"] == dump_match.CONFIRMED_METHOD + dump_match.BY_SCRIPT
    assert (chosen["t6"]["year"], chosen["t6"]["year_basis"]) == (1998, "source_printed_unverified")
    assert (plan["by_script"], plan["script_artists"]) == (7, 2)
    assert plan["script_refused"] == {"other_artist": 1}
    assert len(chosen) + sum(plan["rejected"].values()) == plan["songs_in"]


def test_a_bridged_artist_of_another_country_or_a_verified_import_adds_nothing(
    tmp_path, monkeypatch
):
    from songs.stage_00_ingest import catalog_comparison

    monkeypatch.setattr(catalog_comparison, "artist_origins", lambda *_: {})
    dump, country, discogs = make(tmp_path)
    plan = dump_match.would_add(dump, country, discogs, "example", "MYS", {}, frozenset({"a2"}))
    assert not {"t1", "t6", "t7"} & set(plan["chosen"])
    assert plan["rejected"][dump_match.ARTIST_OTHER_COUNTRY] == 5
    assert (
        dump_match.would_add(
            dump, country, discogs, "example", "MYS", {}, frozenset(), verified_catalog=True
        )["by_script"]
        == 0
    )
