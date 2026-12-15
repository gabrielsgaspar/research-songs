"""The page reader of guitarparty, on an invented API answer. No test reads data or the network."""

import json

from songs.stage_00_ingest import guitarparty as site

URL = f"{site.BASE}/api/v3/core/songs/501/"


def author(name: str, kind: str) -> dict:
    return {
        "author": {"name": name, "slug": name.lower().replace(" ", "-")},
        "authorship_type": kind,
    }


SONG = {
    "title": "Izmisljad Lag (Izmisladur Flytjandi)",
    "song": "[C][]\r\n[F][C]\r\n[C]Fyrsta izmisladi [G]stihur\r\n\r\n[Am]annar izmisladi stihur",
    "authors": [
        author("Izmisladur Flytjandi", "cover"),
        author("Izmisladur Hofundur", "lyrics"),
        author("Izmisladur Hofundur", "melody"),
    ],
}


def test_a_song_gives_its_lyric_lines_and_the_performer():
    row, artists, reason = site.parse_song(json.dumps(SONG), URL)
    assert row is not None
    assert reason == ""
    assert artists == [("izmisladur-flytjandi", "Izmisladur Flytjandi")]
    assert row["provider_song_id"] == "501"
    assert row["song_name"] == "Izmisljad Lag"
    assert row["lyrics"] == "Fyrsta izmisladi stihur\n\nannar izmisladi stihur"
    assert row["release_year_raw"] is None


def test_a_song_with_only_writers_has_no_performer():
    song = {**SONG, "authors": [author("Izmisladur Hofundur", "lyrics")]}
    assert site.parse_song(json.dumps(song), URL) == (None, [], "no_performer")


def test_only_api_song_urls_have_an_id():
    assert site.song_id(URL) == "501"
    assert site.song_id(f"{site.BASE}/songs/izmisljad-lag/") is None
