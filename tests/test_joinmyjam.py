"""The page reader of joinmyjam, on an invented API answer. No test reads data or the network."""

import json

from songs.stage_00_ingest import joinmyjam as site

ID = "01234567-89ab-cdef-0123-456789abcdef"
URL = f"{site.BASE}/api/songs/{ID}"
SONG = {
    "title": "Shir Dimyoni",
    "artist": "Lahaka Dimyonit",
    "lyrics": "first invented line\r\nsecond invented line",
    "album": " Album  Dimyoni ",
    "release_year": 1994,
    "language": "he",
}


def test_a_song_gives_its_text_year_and_album():
    row, artists, reason = site.parse_song(json.dumps(SONG), URL)
    assert row is not None
    assert reason == ""
    assert artists == [(None, "Lahaka Dimyonit")]
    assert row["provider_song_id"] == ID
    assert row["lyrics"] == "first invented line\nsecond invented line"
    assert row["release_year_raw"] == "1994"
    assert row["album_name"] == "Album Dimyoni"
    assert row["language_label"] == "he"


def test_a_missing_year_stays_empty_and_a_message_is_no_song():
    row, _, _ = site.parse_song(json.dumps({**SONG, "release_year": None, "album": ""}), URL)
    assert row is not None
    assert row["release_year_raw"] is None and row["album_name"] is None
    assert site.parse_song('{"statusCode": 429}', URL) == (None, [], "no_lyric_block")


def test_only_api_song_urls_have_an_id():
    assert site.song_id(URL) == ID
    assert site.song_id(f"{site.BASE}/sitemap.xml") is None
