import hashlib
import json

from songs.stage_00_ingest import letras

URL = "https://www.letras.com/invented-band/invented-song/"


def page(artist_url, lyric, canonical=URL):
    recording = {
        "@type": "MusicRecording",
        "url": URL,
        "name": "Invented song",
        "byArtist": {"url": artist_url, "name": "Invented band"},
    }
    return (
        f'<link rel="canonical" href="{canonical}"><script type="application/ld+json">'
        f'{json.dumps(recording)}</script><div class="lyric-original">{lyric}</div>'
    )


def test_saved_letras_page_keeps_the_existing_source_keys_and_original_text():
    artist_url = "https://www.letras.com/invented-band/"
    row, credits, reason = letras.parse_song(
        page(artist_url, "<p>Invented first<br>Invented next</p><p>Invented last</p>"), URL
    )
    assert row and not reason
    assert row["provider_song_id"] == hashlib.sha256(URL.encode()).hexdigest()
    assert row["artist_url"] == artist_url and credits == [("Invented band", "Invented band")]
    assert row["lyrics"] == "Invented first\nInvented next\n\nInvented last"


def test_saved_letras_page_requires_matching_artist_canonical_and_available_text():
    artist = "https://www.letras.com/invented-band/"
    assert letras.parse_song(page(artist, "<p>No lyrics available</p>"), URL)[2] == "unavailable"
    assert (
        letras.parse_song(page(artist + "wrong/", "<p>Invented</p>"), URL)[2]
        == "no_recording_credit"
    )
    assert (
        letras.parse_song(page(artist, "<p>Invented</p>", URL + "translation/"), URL)[2]
        == "wrong_canonical_url"
    )


def test_saved_letras_page_accepts_the_artist_heading_only_for_the_song_artist():
    html = (
        f'<link rel="canonical" href="{URL}"><h1>Invented tune</h1>'
        '<a href="/invented-band/"><h2>Invented band</h2></a>'
        '<div class="lyric-original"><p>Invented text</p></div>'
    )
    row, credits, reason = letras.parse_song(html, URL)
    assert row and not reason and credits == [("Invented band", "Invented band")]
    assert (
        letras.parse_song(html.replace("Invented text", "Letra não disponível"), URL)[2]
        == "unavailable"
    )
