"""Preserve the exact saved response bytes from both local crawl stores."""

import gzip
import hashlib
import sqlite3

import duckdb
import pytest

from songs.stage_00_ingest.navahang_archive import _stage_pages


def test_stage_pages_keeps_file_and_database_responses(tmp_path):
    loose = "https://example.invalid/mp3/one/"
    discovered = "https://example.invalid/mp3/two/"
    first, second = b"<h1>Invented song</h1>", b"<h1>Another invented song</h1>"
    name = hashlib.sha256(loose.encode("utf-8")).hexdigest() + ".html.gz"
    (tmp_path / "pages").mkdir()
    archive = tmp_path / "pages" / name
    archive.write_bytes(gzip.compress(first))
    with sqlite3.connect(tmp_path / "queue.sqlite") as db:
        db.execute("CREATE TABLE discovered (url TEXT, html_gzip BLOB, state TEXT)")
        db.execute(
            "INSERT INTO discovered VALUES (?, ?, 'complete')", (discovered, gzip.compress(second))
        )
    interim = tmp_path / "interim" / "20261209"
    interim.mkdir(parents=True)
    with duckdb.connect() as db:
        db.sql(
            """
            SELECT * FROM (VALUES
                (?, 'complete', ?, ?, ?),
                (?, 'complete', 'queue.sqlite', ?, ?)
            ) AS t(requested_url, fetch_state, archive_ref, html_bytes, html_sha256)
        """,
            params=[
                loose,
                f"pages/{name}",
                len(first),
                hashlib.sha256(first).hexdigest(),
                discovered,
                len(second),
                hashlib.sha256(second).hexdigest(),
            ],
        ).write_parquet(str(interim / "archive_inventory.parquet"))

    staged = tmp_path / "staging"
    assert _stage_pages(tmp_path, "20261209", staged) == 2
    assert (staged / "pages" / name).read_bytes() == archive.read_bytes()
    assert {gzip.decompress(f.read_bytes()) for f in (staged / "pages").iterdir()} == {
        first,
        second,
    }

    archive.write_bytes(gzip.compress(b"A different archived response"))
    with pytest.raises(ValueError, match="differs from the audit"):
        _stage_pages(tmp_path, "20261209", tmp_path / "bad")
