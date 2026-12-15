"""Read an open lyric dataset, as downloaded, into a lyric table in a new raw folder.

Each dataset is one file that a person downloaded into `raw/<source>/<YYYYMMDD>/`
(never changed). `parse_dataset` reads it and writes a new folder
`raw/<source>/<YYYYMMDD>/` with `<source>_lyrics.parquet`, in the shape of the family
`site_snapshot` of `songs dumps build`, and a manifest whose input is the download.
`songs dumps build` reads that folder. A row with no artist, title or text is left
out and counted.

The datasets: the Eurovision lyrics (JSON), the English French songs of Hugging Face
(Parquet) and the WASABI song corpus (a tar file that holds `json.zip`; the reader
streams `song.json` and joins each song to its album, which names the performer).
"""

import html
import io
import json
import re
import tarfile
import zipfile
from collections import Counter
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import IO

import duckdb
import pandas as pd

from songs.common import manifests, paths
from songs.stage_00_ingest.dumps import check_raw_input

SOURCES = ("eurovision_lyrics_hf", "nicolas_bzrd_songs", "wasabi")
COLUMNS = (
    "provider_song_id",
    "text_kind",
    "language_label",
    "release_year_raw",
    "retrieved_at_utc",
    "song_name",
    "artist_name",
    "album_name",
    "lyrics",
    "song_url",
)
ORIGIN = {
    "eurovision_lyrics_hf": "https://huggingface.co/datasets/tsterbak/eurovision-lyrics-1956-2023",
    "nicolas_bzrd_songs": "https://huggingface.co/datasets/Nicolas-BZRD/English_French_Songs_Lyrics_Translation_Original",
    "wasabi": "https://zenodo.org/records/4312640",
}
YEAR = re.compile(r"(?<!\d)(\d{4})(?!\d)")
BREAK = re.compile(r"<br\s*/?>", re.IGNORECASE)
CHUNK = 1 << 22


def _text(value: object) -> str | None:
    if value is None or (isinstance(value, float) and value != value):
        return None
    return str(value).strip() or None


def _year(value: object) -> int | None:
    found = YEAR.search(_text(value) or "")
    return int(found.group(1)) if found else None


def _row(now: str, song_id: object, **fields: object) -> dict:
    row = dict.fromkeys(COLUMNS)
    row.update(provider_song_id=str(song_id), text_kind="lyrics", retrieved_at_utc=now)
    row.update(fields)
    return row


def _eurovision(path: Path, now: str) -> Iterator[dict]:
    for number, entry in enumerate(json.loads(path.read_text(encoding="utf-8"))):
        yield _row(
            now,
            f"{entry.get('year')}-{number}-{entry.get('country')}".replace(" ", "_"),
            language_label=_text(entry.get("language")),
            release_year_raw=_year(entry.get("year")),
            song_name=_text(entry.get("title")),
            artist_name=_text(entry.get("artist")),
            lyrics=_text(entry.get("lyrics")),
        )


def _nicolas(path: Path, now: str) -> Iterator[dict]:
    frame = duckdb.read_parquet(str(path)).df()
    for number, entry in enumerate(frame.to_dict("records")):
        yield _row(
            now,
            number,
            language_label=_text(entry.get("language")),
            release_year_raw=_year(entry.get("year")),
            song_name=_text(entry.get("title")),
            artist_name=_text(entry.get("artist_name")),
            album_name=_text(entry.get("album_name")),
            lyrics=_text(entry.get("original_version")),
        )


def json_objects(stream: IO[bytes]) -> Iterator[dict]:
    """Yield the objects of a JSON array that is read as a stream, one at a time."""
    reader = io.TextIOWrapper(stream, encoding="utf-8")
    decoder = json.JSONDecoder()
    buffer, pos = "", 0
    while True:
        while pos < len(buffer) and buffer[pos] in " \r\n\t,[":
            pos += 1
        if pos < len(buffer) and buffer[pos] == "]":
            return
        try:
            if pos >= len(buffer):
                raise json.JSONDecodeError("end of buffer", buffer, pos)
            value, end = decoder.raw_decode(buffer, pos)
        except json.JSONDecodeError:
            more = reader.read(CHUNK)
            if not more:
                if pos < len(buffer):
                    raise
                return
            buffer, pos = buffer[pos:] + more, 0
            continue
        pos = end
        yield value


def _oid(value: object) -> str | None:
    return value.get("$oid") if isinstance(value, dict) else _text(value)


def _lyrics_text(raw: object) -> str | None:
    text = _text(raw)
    return html.unescape(BREAK.sub("\n", text)).strip() or None if text else None


def _wasabi(path: Path, now: str) -> Iterator[dict]:
    with tarfile.open(path, encoding="utf-8") as tar:
        member = next(item for item in tar if item.name.endswith("json.zip"))
        handle = tar.extractfile(member)
        if handle is None:
            raise ValueError(f"{member.name} is not a file")
        with zipfile.ZipFile(handle) as archive:
            albums: dict[str | None, tuple[str | None, str | None, int | None]] = {}
            with zipfile.Path(archive, "album.json").open(mode="rb") as stream:
                for album in json_objects(stream):
                    albums[_oid(album["_id"])] = (
                        _text(album.get("name")),
                        _text(album.get("title")),
                        _year(album.get("publicationDate")),
                    )
            with zipfile.Path(archive, "song.json").open(mode="rb") as stream:
                for song in json_objects(stream):
                    artist, album_title, album_year = albums.get(
                        _oid(song.get("id_album")), (None, None, None)
                    )
                    years = [
                        year
                        for year in (
                            _year(song.get("publicationDateAlbum")),
                            album_year,
                            _year(song.get("publicationDate")),
                        )
                        if year
                    ]
                    yield _row(
                        now,
                        _oid(song["_id"]),
                        language_label=_text(song.get("language_detect")),
                        release_year_raw=min(years) if years else None,
                        song_name=_text(song.get("title")),
                        artist_name=artist,
                        album_name=_text(song.get("albumTitle")) or album_title,
                        lyrics=_lyrics_text(song.get("lyrics")),
                        song_url=_text(song.get("urlSong")),
                    )


READERS = {"eurovision_lyrics_hf": _eurovision, "nicolas_bzrd_songs": _nicolas, "wasabi": _wasabi}


def _download(folder: Path) -> Path:
    files = sorted(path for path in (folder / "download" / "files").glob("*") if path.is_file())
    if len(files) != 1:
        raise ValueError(f"{folder.name} must hold one file in download/files, found {len(files)}")
    return files[0]


def parse_dataset(data: Path, source: str, raw_input: str, *, day: str | None = None) -> dict:
    """Read the download of `source` and write the new raw folder. Return the counts."""
    if source not in READERS:
        raise ValueError(f"{source} is not an open dataset. Known: {', '.join(SOURCES)}")
    raw_input = check_raw_input(raw_input)
    if not raw_input.startswith(f"raw/{source}/") or not (data / raw_input).is_dir():
        raise ValueError(f"no folder raw/{source}/<YYYYMMDD>/ at {raw_input}")
    folder = paths.raw_dir(data, source, day or datetime.now(UTC).strftime("%Y%m%d"))
    if folder.exists():
        raise FileExistsError(
            f"{paths.data_relative(data, folder)} exists; raw data is never written over"
        )
    now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    counts: Counter[str] = Counter()
    rows: list[dict] = []
    for row in READERS[source](_download(data / raw_input), now):
        counts["rows_in"] += 1
        missing = next(
            (name for name in ("artist_name", "song_name", "lyrics") if not row[name]), ""
        )
        if missing:
            counts[f"left_out_no_{missing.split('_')[0]}"] += 1
            continue
        rows.append(row)
    counts["rows_out"] = len(rows)
    if not rows:
        raise ValueError(f"{raw_input} gave no song")
    folder.mkdir(parents=True)
    frame = pd.DataFrame(rows, columns=list(COLUMNS)).astype("string")
    with duckdb.connect() as connection:
        connection.register("frame", frame)
        connection.execute(
            "COPY (SELECT * FROM frame) TO ? (FORMAT parquet, COMPRESSION zstd)",
            [(folder / f"{source}_lyrics.parquet").as_posix()],
        )
    manifests.write_manifest(
        data,
        folder,
        "raw",
        source=source,
        inputs=[raw_input],
        origin={"url": ORIGIN[source], "retrieved_utc": None, "license": None},
        counts=dict(counts),
        notes=f"Read from the download of {raw_input}. The text is the original text only.",
    )
    return {"path": paths.data_relative(data, folder), **counts}
