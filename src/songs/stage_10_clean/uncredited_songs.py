"""Mark the campaign songs whose dump credit does not name their roster artist.

    in   lyrics/<ISO3>/songs/<run id>/                  songs.parquet, artists.parquet of the
                                                        newest complete folder of each country
    in   clean/dumps/<source>/<YYYYMMDD>/               songs.parquet, artist_names.parquet of
                                                        the newest complete dump of each source
    out  clean/quality/uncredited_songs/<YYYYMMDD>/     uncredited_songs.parquet, _MANIFEST.json

Before 2026-11-24, an import of a dump (`songs.stage_00_ingest.dump_match`) could give
a song a roster artist that the song does not credit. A song is credited when the
`name_key` of its roster artist is one of the keys that the match now gives the song
(`dump_match.credited_keys`). A campaign song (route `dump_name`) gets one row, with
the first reason that fits:

1. `merged_artist_id`: a name of the artist id of the credit has the key, but the id
   holds the primary names of unrelated artists.
2. `no_credit`: no credited name has the key, and no credited name starts with it.

A credited name that starts with the key at a place where `dump_match.lead_artist`
does not split it, such as "Crosby Stills Nash" for "Crosby", is a band name or a
joint credit with no joining word. Such a song gets no row; it is counted as
`credited_by_split`. A song with no such name is still credited when the match gave
it its own roster artist through another name of that artist: `name_key` of the
roster name, a key of `dump_match.variant_keys` (a Discogs name variation, a credit
name of a release, another spelling), or a MusicBrainz name of
`discogs_roster.secondary_artists`. Such a song gets no row; it is counted as
`credited_by_variant`. A song that the newest dump of its source lacks is not checked,
and is counted as `not_in_dump`. The data folders are write-once, so the rule marks
the songs and deletes nothing; the rule for eligible songs leaves the marked songs out.
"""

from datetime import date
from pathlib import Path

import duckdb
import pandas as pd

from songs.common import manifests, paths, schemas
from songs.common.schemas import MERGED_ARTIST_ID, NO_CREDIT
from songs.stage_00_ingest import discogs_roster, dump_match

ROUTE = dump_match.ROUTE
REASONS = (MERGED_ARTIST_ID, NO_CREDIT)
# The classes of a checked song with no row.
CREDITED, BY_SPLIT, BY_VARIANT = "credited", "credited_by_split", "credited_by_variant"


def _campaign_songs(folder: Path) -> list[tuple]:
    """Return the campaign songs of a songs folder.

    Each row has the song id, the source, the source song id, the roster name and the artist id.
    """
    with duckdb.connect() as connection:
        songs = schemas.read_table(schemas.COUNTRY_SONGS, folder, connection, fill_absent=True)
        artists = schemas.read_table(schemas.COUNTRY_ARTISTS, folder, connection)
        return (
            songs.filter(f"route = '{ROUTE}'")
            .join(artists.project("artist_id, artist_name AS roster_name"), "artist_id", how="left")
            .project("song_id, source, source_song_id, roster_name, artist_id")
            .order("song_id")
            .fetchall()
        )


def _class(key: str, credit: dict[str, set[str]]) -> str:
    """Return the class of a song with the roster key `key`: a reason, or a class with no row."""
    if key in credit["keys"]:
        return CREDITED
    if key in credit["merged"]:
        return MERGED_ARTIST_ID
    if key and any(name.startswith(key + " ") for name in credit["names"]):
        return BY_SPLIT
    return NO_CREDIT


def check_credits(data: Path, *, write: bool = False, today: date | None = None) -> dict:
    """Apply the rule to the newest complete songs folder of every country. Return the counts.

    With `write`, write the folder of the day with the table and its manifest, and
    return it as `folder`. Raise FileExistsError when the folder of the day exists.
    `counts` holds the campaign songs read, the songs left out as `not_in_dump`, the
    credited songs (`credited`, `credited_by_split`, `credited_by_variant`), the rows
    out (`uncredited`) and the rows by reason. `by_country`
    gives, for each country with a row, the rows by reason and the campaign songs.
    """
    out = paths.clean_uncredited_songs_dir(data, today or date.today())
    if write and out.exists():
        raise FileExistsError(f"{out} exists; a version folder is never written over")
    wanted: dict[str, list[tuple]] = {}
    inputs, campaign, folders = [], {}, {}
    for parent in sorted((data / "lyrics").glob("*")):
        folder = (
            paths.latest_country_songs_dir(data, parent.name)
            if paths.ISO3.fullmatch(parent.name)
            else None
        )
        if folder is None:
            continue
        songs = _campaign_songs(folder)
        campaign[parent.name] = len(songs)
        folders[parent.name] = folder
        inputs.append(paths.data_relative(data, folder))
        for song_id, source, *rest in songs:
            wanted.setdefault(source, []).append((parent.name, song_id, *rest))
    counts = dict.fromkeys(
        ("campaign_songs", "not_in_dump", CREDITED, BY_SPLIT, BY_VARIANT, *REASONS), 0
    )
    counts["campaign_songs"] = sum(campaign.values())
    rows, by_country = [], {}
    # The songs with no credited name, by country and dump: they need the other names.
    unnamed: dict[tuple[str, Path], list[tuple]] = {}

    def mark(iso3: str, song_id: str, reason: str) -> None:
        counts[reason] += 1
        if reason in REASONS:
            rows.append((iso3, song_id, reason))
            country = by_country.setdefault(iso3, {"campaign_songs": campaign[iso3]})
            country[reason] = country.get(reason, 0) + 1

    for source, songs in sorted(wanted.items()):
        dump = paths.latest_clean_dump_dir(data, source)
        credits = dump_match.credited_keys(dump, [song[2] for song in songs]) if dump else {}
        if dump:
            inputs.append(paths.data_relative(data, dump))
        for iso3, song_id, source_song_id, roster_name, artist_id in songs:
            credit = credits.get(source_song_id)
            reason = (
                "not_in_dump"
                if credit is None
                else _class(dump_match.roster_key(roster_name), credit)
            )
            if credit is not None and dump is not None and reason == NO_CREDIT:
                if dump_match.name_key(roster_name) in credit["keys"]:
                    reason = BY_VARIANT
                else:
                    unnamed.setdefault((iso3, dump), []).append((song_id, artist_id, credit))
                    continue
            mark(iso3, song_id, reason)
    discogs = paths.latest_clean_catalog_dir(data, "discogs")
    musicbrainz = paths.latest_clean_catalog_dir(data, "musicbrainz")
    inputs += [paths.data_relative(data, f) for f in (discogs, musicbrainz) if f and unnamed]
    by_musicbrainz: dict[str, dict[str, str]] = {}
    for (iso3, dump), songs in sorted(unnamed.items()):
        variants = dump_match.variant_keys(folders[iso3], discogs, iso3, dump) if discogs else {}
        if discogs and musicbrainz and iso3 not in by_musicbrainz:
            by_musicbrainz[iso3] = discogs_roster.secondary_artists(
                data, folders[iso3], iso3, discogs, musicbrainz, {}
            ).variants
        other = by_musicbrainz.get(iso3, {})
        for song_id, artist_id, credit in songs:
            own = any(artist_id in (variants.get(k), other.get(k)) for k in credit["keys"])
            mark(iso3, song_id, BY_VARIANT if own else NO_CREDIT)
    counts["uncredited"] = len(rows)
    counts["countries"] = len(campaign)
    classes = ("not_in_dump", CREDITED, BY_SPLIT, BY_VARIANT, *REASONS)
    if sum(counts[name] for name in classes) != counts["campaign_songs"]:
        raise ValueError("the rows out and the songs left out do not add up to the songs in")
    result = {"counts": counts, "by_country": by_country, "folder": None}
    if write:
        columns = [column.name for column in schemas.UNCREDITED_SONGS.columns]
        out.mkdir(parents=True)
        with duckdb.connect() as connection:
            frame = pd.DataFrame(sorted(rows), columns=columns)
            schemas.write_table(
                schemas.UNCREDITED_SONGS,
                schemas.cast_to_schema(schemas.UNCREDITED_SONGS, frame, connection),
                out,
            )
        manifests.write_manifest(
            data,
            out,
            "clean_uncredited_songs",
            inputs=inputs,
            counts=counts,
            notes="The rule of songs.stage_10_clean.uncredited_songs, with the keys of "
            "songs.stage_00_ingest.dump_match.credited_keys and the other names of each roster "
            "artist (dump_match.variant_keys, discogs_roster.secondary_artists).",
        )
        result["folder"] = out
    return result
