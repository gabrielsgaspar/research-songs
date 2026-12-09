"""Read the lyric and explicit recording credits in a Glatkistan song post."""

import re
import sys
from collections import defaultdict
from functools import partial
from pathlib import Path
from urllib.parse import urlsplit

import duckdb

from songs.common import paths, schemas
from songs.stage_00_ingest import catalog_comparison, dump_match, site_pages
from songs.stage_00_ingest.dump_match import name_key

SOURCE = "glatkistan"
BASE = "https://glatkistan.com"
COLUMNS = (
    "provider_song_id",
    "song_url",
    "song_name",
    "artist_name",
    "artist_url",
    "lyrics",
    "text_kind",
    "language_label",
    "release_year_raw",
    "retrieved_at_utc",
    "album_name",
)
ARTIST_URL = BASE + "/gagnagrunnur/{}/"
INSTRUMENTAL = frozenset({"instrumental", "an texta"})
TITLE_KINDS = (("þyding", "translation"), ("hljomar", "chords"))
SEEDS: tuple[str, ...] = ()
_SLUG = re.compile(r"/(?:\d{4}/\d{2}/\d{2}/)?([a-z0-9-]+)")
_TITLE = re.compile(r'<h1\b[^>]*class="entry-title"[^>]*>(.*?)</h1>', re.I | re.S)
_BODY = re.compile(
    r'<div\b[^>]*class="entry-content"[^>]*>(.*?)(?:<div class="sharedaddy|</article>)',
    re.I | re.S,
)
_PARA = re.compile(r"<p\b[^>]*>(.*?)</p>", re.I | re.S)
_BR = re.compile(r"<br\b[^>]*>", re.I)
_PERFORMER = re.compile(r"^(?:flytjandi|flytjendur|í flutningi)\s*:?\s*(.+)", re.I)
_ALBUM = re.compile(r"^(?:af plötunni|af plötu|plata\s*:)\s*(.+)", re.I)
_CREDIT = re.compile(r"(?:\blag\s*(?:/|og)\s*texti\s*:|^texti\s*:|^lag\s*:)", re.I)
_TRANSLATION = re.compile(r"\b(?:þýðing|þýtt|íslenskur texti)\b", re.I)


def song_id(url: str) -> str | None:
    """Return the last slug of a selected public post URL."""
    parts = urlsplit(url)
    match = _SLUG.fullmatch(site_pages.site_path(BASE, url) or "")
    return match[1] if match and not (parts.query or parts.fragment) else None


def is_artist_page(url: str) -> bool:
    """Artist profiles are not part of a selected song capture."""
    return False


def read_song(html: str) -> tuple[str, str, str, list[str], str]:
    """Return title, performer, album, lyric lines, and a rejection reason."""
    title = _TITLE.search(html)
    entry = _BODY.search(html)
    if title is None or entry is None:
        return "", "", "", [], "not_song_page"
    name = site_pages.plain_text(title[1])
    artist = album = ""
    stanzas = []
    for paragraph in _PARA.findall(entry[1]):
        lines = site_pages.plain_text(_BR.sub("\n", paragraph)).splitlines()
        paragraph_text = " ".join(lines)
        metadata = paragraph_text.strip("[]() ")
        if _TRANSLATION.search(metadata) and (_CREDIT.search(metadata) or not stanzas):
            return name, "", "", [], "translation"
        if performer := _PERFORMER.fullmatch(metadata):
            artist = performer[1].strip(" .")
        elif release := _ALBUM.fullmatch(metadata):
            album = release[1].strip(' .„“”"')
        elif not _CREDIT.search(metadata) and not paragraph_text.startswith("["):
            stanzas.append(lines)
    lines = [line for stanza in stanzas for line in [*stanza, ""]]
    if not _CREDIT.search(site_pages.plain_text(entry[1])):
        return name, "", "", [], "no_song_credit"
    if not name_key(" ".join(lines)):
        return name, artist, album, [], "no_lyrics"
    return name, artist, album, lines, ""


def parse_song(
    html: str, url: str, *, album_artists: dict[tuple[str, str], str] | None = None
) -> tuple[dict | None, list[tuple[None, str]], str]:
    """Read a song with a printed performer or an artist verified by its album."""
    if song_id(url) is None:
        return None, [], "not_song_page"
    title, performer, album, lines, reason = read_song(html)
    if reason:
        return None, [], reason
    artist = performer or (album_artists or {}).get((name_key(album), name_key(title)))
    if not artist:
        return None, [], "no_verified_performer"
    return site_pages.song_row(
        sys.modules[__name__], url, title, [(None, artist)], lines, album_name=album or None
    )


def prepare_parser(data: Path) -> tuple[site_pages.ParseSong, list[str]]:
    """Verify an album and title under one Icelandic artist before supplying a missing credit."""
    country = paths.latest_country_songs_dir(data, "ISL")
    catalog = paths.latest_clean_catalog_dir(data, "discogs")
    musicbrainz = paths.latest_clean_catalog_dir(data, "musicbrainz")
    if country is None or catalog is None:
        raise FileNotFoundError("Glatkistan needs the Iceland roster and the held Discogs catalog")
    with duckdb.connect(config={"threads": 2, "memory_limit": "4GB"}) as con:
        roster = (
            schemas.read_table(schemas.COUNTRY_ARTISTS, country, con)
            .project("artist_name, try_cast(discogs_artist_id AS BIGINT), musicbrainz_artist_id")
            .fetchall()
        )
        origins = catalog_comparison.artist_origins(
            data, catalog, musicbrainz, {(artist, mb) for _, artist, mb in roster if artist}
        )
        names = {artist: name for name, artist, mb in roster if origins.get((artist, mb)) == "ISL"}
        dump_match._table(con, "wanted", "int64", list(names))
        for table in ("release_artists", "release_track_artists", "release_tracklist", "releases"):
            con.read_parquet(str(catalog / f"{table}.parquet")).create_view(table)
        con.execute("""CREATE TEMP TABLE relevant AS
            SELECT DISTINCT release_id FROM release_artists WHERE artist_id IN (FROM wanted)
            UNION SELECT DISTINCT release_id FROM release_track_artists
                  WHERE artist_id IN (FROM wanted)""")
        con.execute("""CREATE TEMP TABLE tracks AS
            SELECT t.release_id,t.track_index,t.title,g.title album FROM release_tracklist t
            SEMI JOIN relevant USING(release_id) JOIN releases g USING(release_id)
            WHERE coalesce(t.track_type,'track') NOT IN ('heading','index')
            AND try_cast(left(g.released,4) AS INTEGER) BETWEEN 1990 AND 2019""")
        con.execute("""CREATE TEMP TABLE explicit AS
            SELECT a.release_id,a.track_index,a.artist_id FROM release_track_artists a
            SEMI JOIN tracks USING(release_id,track_index)""")
        tracks = con.sql("""WITH credited AS (
                SELECT a.artist_id,t.title,t.album FROM tracks t
                JOIN explicit a USING(release_id,track_index)
                UNION ALL
                SELECT r.artist_id,t.title,t.album FROM tracks t
                ANTI JOIN explicit USING(release_id,track_index)
                JOIN release_artists r USING(release_id)
            )
            SELECT DISTINCT artist_id,title,album FROM credited WHERE artist_id IN (FROM wanted)
        """).fetchall()
    pairs = defaultdict(set)
    for artist, title, album in tracks:
        key = name_key(album), name_key(title)
        if all(key):
            pairs[key].add(artist)
            credit = name_key(f"{names[artist]} {album}")
            pairs[credit, key[1]].add(artist)
    exact = {key: names[next(iter(ids))] for key, ids in pairs.items() if len(ids) == 1}
    inputs = [paths.data_relative(data, item) for item in (country, catalog, musicbrainz) if item]
    return partial(parse_song, album_artists=exact), inputs
