"""Check the Glatkistan song reader with invented page content."""

import duckdb

from songs.stage_00_ingest import glatkistan

URL = glatkistan.BASE + "/invented-song/"
PAGE = """
<article>
<h1 class="entry-title">Invented Song</h1>
<div class="entry-content">
<p><strong>Invented Song<br>(Lag / texti: Invented Writer)</strong></p>
<p>Flytjandi: Invented Band</p>
<p>First invented line<br>Second invented line</p>
<p>Next invented verse</p>
<p>[Af plötunni Invented Album.]</p>
<div class="sharedaddy"><p>Navigation stays outside the lyrics.</p></div>
</div></article>
"""


def test_reads_only_verses_and_the_performer():
    row, credits, reason = glatkistan.parse_song(PAGE, URL)
    assert reason == ""
    assert row is not None
    assert credits == [(None, "Invented Band")]
    assert row["lyrics"] == "First invented line\nSecond invented line\n\nNext invented verse"
    assert row["album_name"] == "Invented Album"


def test_songwriter_is_not_used_as_the_performer():
    page = PAGE.replace("<p>Flytjandi: Invented Band</p>", "")
    assert glatkistan.parse_song(page, URL) == (None, [], "no_verified_performer")
    row, _, _ = glatkistan.parse_song(
        page, URL, album_artists={("invented album", "invented song"): "Verified Band"}
    )
    assert row is not None
    assert row["artist_name"] == "Verified Band"


def test_explicit_translation_is_held():
    page = PAGE.replace("texti: Invented Writer", "texti: Invented Writer, þýðing")
    assert glatkistan.parse_song(page, URL) == (None, [], "translation")


def test_album_credit_uses_the_dated_issue_and_track_artist(tmp_path, monkeypatch):
    catalog = tmp_path / "catalog"
    catalog.mkdir()
    with duckdb.connect() as con:
        invented = {
            "release_artists": "SELECT 1 release_id, 900 artist_id",
            "release_track_artists": "SELECT 1 release_id, 1 track_index, 42 artist_id",
            "release_tracklist": (
                "SELECT 1 release_id, 1 track_index, 'track' track_type, 'Invented Song' title"
            ),
            "releases": (
                "SELECT 1 release_id, 'Invented Album' title, "
                "'2008-06' released, NULL::INT AS \"year\""
            ),
        }
        for table, query in invented.items():
            con.sql(query).write_parquet(str(catalog / f"{table}.parquet"))
    monkeypatch.setattr(glatkistan.paths, "latest_country_songs_dir", lambda *_: tmp_path / "songs")
    monkeypatch.setattr(
        glatkistan.paths,
        "latest_clean_catalog_dir",
        lambda _, source: catalog if source == "discogs" else None,
    )
    monkeypatch.setattr(
        glatkistan.catalog_comparison,
        "artist_origins",
        lambda *_: {(42, None): "ISL", (900, None): "ISL"},
    )
    monkeypatch.setattr(
        glatkistan.schemas,
        "read_table",
        lambda _, _folder, con: con.sql(
            "SELECT * FROM (VALUES ('Invented Band', '42', NULL::VARCHAR), "
            "('Other Artist', '900', NULL::VARCHAR)) "
            "t(artist_name,discogs_artist_id,musicbrainz_artist_id)"
        ),
    )
    parse, _ = glatkistan.prepare_parser(tmp_path)
    page = PAGE.replace("<p>Flytjandi: Invented Band</p>", "").replace(
        "Af plötunni Invented Album", "Af plötunni Invented Band – Invented Album"
    )
    row, credits, reason = parse(page, URL)
    assert row is not None
    assert credits == [(None, "Invented Band")]
    assert reason == ""
