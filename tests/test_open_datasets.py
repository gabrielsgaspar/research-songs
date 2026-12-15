"""Readers of the open lyric datasets, on small invented files. No lyric text from a real song."""

import io
import json
import tarfile
import zipfile
from pathlib import Path

import duckdb

from songs.common import manifests
from songs.stage_00_ingest import dumps, open_datasets

DAY = "20261216"


def download(data: Path, source: str, name: str, content: bytes) -> str:
    folder = data / "raw" / source / "20261215" / "download" / "files"
    folder.mkdir(parents=True)
    (folder / name).write_bytes(content)
    return f"raw/{source}/20261215/"


def songs(data: Path, source: str) -> list[dict]:
    path = data / "raw" / source / DAY / f"{source}_lyrics.parquet"
    relation = duckdb.read_parquet(str(path)).order("provider_song_id")
    return [dict(zip(relation.columns, row, strict=True)) for row in relation.fetchall()]


def test_eurovision_keeps_the_contest_year_and_drops_rows_without_text(tmp_path):
    rows = [
        {"country": "Utopia", "artist": "Ann", "title": "One", "year": "1999", "lyrics": "la la"},
        {"country": "Utopia", "artist": "Bo", "title": "Two", "year": "2001", "lyrics": ""},
    ]
    raw = download(tmp_path, "eurovision_lyrics_hf", "e.json", json.dumps(rows).encode("utf-8"))
    result = open_datasets.parse_dataset(tmp_path, "eurovision_lyrics_hf", raw, day=DAY)
    assert (result["rows_in"], result["rows_out"], result["left_out_no_lyrics"]) == (2, 1, 1)
    assert [
        (row["artist_name"], row["release_year_raw"])
        for row in songs(tmp_path, "eurovision_lyrics_hf")
    ] == [("Ann", "1999")]


def test_nicolas_keeps_the_original_text_album_and_year(tmp_path):
    connection = duckdb.connect()
    connection.execute(
        "CREATE TABLE t AS SELECT 'Cy' AS artist_name, 'Alb' AS album_name, 1987 AS year, "
        "'Tune' AS title, 'original line' AS original_version, 'ligne' AS french_version, "
        "'en' AS language"
    )
    path = tmp_path / "t.parquet"
    connection.execute(f"COPY t TO '{path.as_posix()}' (FORMAT parquet)")
    raw = download(tmp_path, "nicolas_bzrd_songs", "t.parquet", path.read_bytes())
    open_datasets.parse_dataset(tmp_path, "nicolas_bzrd_songs", raw, day=DAY)
    (row,) = songs(tmp_path, "nicolas_bzrd_songs")
    assert (row["lyrics"], row["album_name"], row["release_year_raw"]) == (
        "original line",
        "Alb",
        "1987",
    )


def test_wasabi_joins_a_song_to_its_album_and_takes_the_earliest_year(tmp_path):
    albums = [{"_id": {"$oid": "a1"}, "name": "Dee", "title": "Disc", "publicationDate": "1990"}]
    items = [
        {
            "_id": {"$oid": "s1"},
            "id_album": {"$oid": "a1"},
            "title": "Tune",
            "lyrics": "one<br>it&apos;s two",
            "publicationDate": "1995-05-05",
            "publicationDateAlbum": "1991",
            "language_detect": "english",
            "urlSong": "http://songs.example/s1",
        },
        {"_id": {"$oid": "s2"}, "id_album": {"$oid": "gone"}, "title": "Lost", "lyrics": "x"},
    ]
    inner = io.BytesIO()
    with zipfile.ZipFile(inner, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("album.json", json.dumps(albums, indent=2))
        archive.writestr("song.json", json.dumps(items, indent=2))
    tar_path = tmp_path / "w.tar"
    with tarfile.open(tar_path, "w", encoding="utf-8") as tar:
        info = tarfile.TarInfo("json/json.zip")
        info.size = len(inner.getvalue())
        tar.addfile(info, io.BytesIO(inner.getvalue()))
    raw = download(tmp_path, "wasabi", "w.tar", tar_path.read_bytes())
    result = open_datasets.parse_dataset(tmp_path, "wasabi", raw, day=DAY)
    assert (result["rows_in"], result["rows_out"], result["left_out_no_artist"]) == (2, 1, 1)
    (row,) = songs(tmp_path, "wasabi")
    assert (row["artist_name"], row["album_name"], row["release_year_raw"]) == (
        "Dee",
        "Disc",
        "1990",
    )
    assert row["lyrics"] == "one\nit's two"


def test_the_new_folder_builds_into_a_dump_with_the_year(tmp_path):
    rows = [{"country": "Utopia", "artist": "Ann", "title": "One", "year": "1999", "lyrics": "la"}]
    raw = download(tmp_path, "eurovision_lyrics_hf", "e.json", json.dumps(rows).encode("utf-8"))
    open_datasets.parse_dataset(tmp_path, "eurovision_lyrics_hf", raw, day=DAY)
    folder = tmp_path / "raw" / "eurovision_lyrics_hf" / DAY
    result = dumps.build_dump(
        "eurovision_lyrics_hf", folder, f"raw/eurovision_lyrics_hf/{DAY}/", tmp_path, day=DAY
    )
    assert result["family"] == "site_snapshot" and result["rows_out"] == 1
    manifest = manifests.read_manifest(tmp_path / "clean" / "dumps" / "eurovision_lyrics_hf" / DAY)
    assert manifest.counts["rows_out"] == 1


def test_json_objects_reads_across_chunks(monkeypatch):
    items = [{"n": number, "text": "x" * 50} for number in range(40)]
    data = json.dumps(items, indent=1).encode("utf-8")
    monkeypatch.setattr(open_datasets, "CHUNK", 64)
    assert list(open_datasets.json_objects(io.BytesIO(data))) == items
