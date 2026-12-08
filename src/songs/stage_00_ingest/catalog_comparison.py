"""Compare country and year evidence on artists linked by a unique catalog ID."""

from pathlib import Path

import duckdb

from songs.common import data_sources, paths
from songs.stage_00_ingest import dump_match
from songs.stage_10_clean import population

URL_ID = r"^https?://(?:www\.)?discogs\.com/artist/([0-9]+)(?:[-/?#]|$)"


def artist_links(con: duckdb.DuckDBPyConnection, catalog: Path) -> None:
    """Keep all declared bridges for collision checks and the one-to-one bridges for use."""
    source = dump_match._quoted(catalog / "artist_urls.parquet")
    con.execute(f"""CREATE TEMP TABLE catalog_urls AS
        SELECT DISTINCT artist_mbid, try_cast(regexp_extract(url, '{URL_ID}', 1) AS BIGINT) dg
        FROM {source} WHERE regexp_matches(url, '{URL_ID}')""")
    con.execute("""CREATE TEMP TABLE catalog_ids AS SELECT * FROM catalog_urls
        WHERE dg IS NOT NULL QUALIFY count(*) OVER (PARTITION BY dg) = 1
        AND count(*) OVER (PARTITION BY artist_mbid) = 1""")


def codes_file(data: Path) -> Path:
    return data / data_sources.canonical(population.CONCEPT).raw_path / population.FILE_NAME


def artist_areas(con: duckdb.DuckDBPyConnection, data: Path, catalog: Path) -> None:
    """Resolve only the current area to a single country. UN WPP supplies ISO code pairs."""
    tables = {
        n: dump_match._quoted(catalog / f"{n}.parquet")
        for n in ("areas", "artist_area_links", "artists")
    }
    con.execute(f"""CREATE TEMP TABLE catalog_areas AS
        WITH codes AS (SELECT DISTINCT ISO2_code, ISO3_code FROM
            read_csv({dump_match._quoted(codes_file(data))}, all_varchar=true)
            WHERE length(ISO3_code)=3 AND length(ISO2_code)=2),
        evidence AS (
            SELECT artist_mbid, country AS code FROM {tables["artists"]}
            UNION ALL SELECT l.artist_mbid, unnest(a.iso_3166_1)
            FROM {tables["artist_area_links"]} l
            JOIN {tables["areas"]} a USING(area_mbid) WHERE l.link_type='area')
        SELECT artist_mbid, min(ISO3_code) iso FROM evidence LEFT JOIN codes ON code=ISO2_code
        WHERE code IS NOT NULL AND code<>'' GROUP BY 1
        HAVING count(DISTINCT code)=1 AND count(DISTINCT ISO3_code)=1""")


def discogs_countries(con: duckdb.DuckDBPyConnection, discogs: Path) -> None:
    """Find Discogs country evidence for the IDs in wanted_ids, including foreign countries.

    A dump name must still pass the source's credit and homonym checks before admission.
    """
    from songs.stage_00_ingest import discogs_roster as roster
    from songs.stage_10_clean import artist_country

    tables = {
        n: dump_match._quoted(discogs / f"{n}.parquet")
        for n in ("artists", "release_artists", "release_genres", "releases")
    }
    homes = dump_match.load_home_countries()
    shared = {
        name
        for code, names in homes.items()
        for name in names
        if any(name in other for k, other in homes.items() if k != code)
    }
    con.execute("CREATE TEMP TABLE exclusive_home(territory VARCHAR, iso VARCHAR)")
    con.executemany(
        "INSERT INTO exclusive_home VALUES (?,?)",
        [(name, code) for code, names in homes.items() for name in names - shared],
    )
    con.execute(f"""CREATE TEMP TABLE main_releases AS SELECT DISTINCT a.artist_id dg,
        r.release_id, r.country FROM {tables["release_artists"]} a JOIN {tables["releases"]} r
        USING(release_id) WHERE a.artist_id IN (SELECT dg FROM wanted_ids)""")
    con.create_function(
        "stated_origin",
        lambda p, n: artist_country.profile_evidence(p, frozenset(), (n,))[0],
        ["VARCHAR", "VARCHAR"],
        "VARCHAR",
    )
    compatible = {iso: artist_country.home_codes(iso) for iso in homes}
    con.create_function(
        "compatible_home",
        lambda stated, iso: not stated or stated in compatible[iso],
        ["VARCHAR", "VARCHAR"],
        "BOOLEAN",
    )
    con.execute(f"""CREATE TEMP TABLE discogs_evidence AS
        WITH totals AS (SELECT dg,count(*) n,count_if(country<>'') located,
            count_if(release_id IN (SELECT release_id FROM {tables["release_genres"]}
                WHERE genre IN {roster.NOT_SONG_GENRES})) bad FROM main_releases GROUP BY dg),
        territories AS (SELECT dg,country,count(*) n FROM main_releases WHERE country<>''
            GROUP BY dg,country),
        leader AS (SELECT dg,h.iso FROM territories t LEFT JOIN exclusive_home h
            ON h.territory=t.country QUALIFY row_number() OVER
            (PARTITION BY dg ORDER BY n DESC,country)=1),
        domestic AS (SELECT dg,h.iso,sum(n) n FROM territories JOIN exclusive_home h
            ON h.territory=country GROUP BY dg,h.iso),
        profile AS (SELECT artist_id dg,coalesce(stated_origin(profile,name),'') stated
            FROM {tables["artists"]} WHERE artist_id IN (SELECT dg FROM wanted_ids))
        SELECT p.dg,p.stated, h.iso home, l.iso market,
            p.dg IN {roster.NOT_ARTISTS} OR coalesce(t.bad,0)>=
                {roster.MAX_NOT_SONG_SHARE}*coalesce(t.n,1) AS excluded
        FROM profile p LEFT JOIN totals t USING(dg)
        LEFT JOIN domestic h ON p.dg=h.dg AND h.n>={roster.MIN_HOME_RELEASES}
            AND h.n>={roster.MIN_HOME_SHARE}*t.located AND compatible_home(p.stated,h.iso)
        LEFT JOIN (SELECT leader.dg,leader.iso FROM leader JOIN domestic USING(dg,iso)
            WHERE n>={roster.MIN_EVIDENCE_RELEASES}) l ON p.dg=l.dg""")


def artist_origins(
    data: Path,
    discogs: Path,
    musicbrainz: Path | None,
    identities: set[tuple[int | None, str | None]],
) -> dict[tuple[int | None, str | None], str]:
    """Find artist countries by catalog ID, using MusicBrainz when Discogs has no country."""
    if not identities:
        return {}
    numbers = {number for number, _ in identities if number is not None}
    mbids = {mbid for _, mbid in identities if mbid}
    bridges: dict[int, str] = {}
    areas: dict[str, str] = {}
    primary: dict[int, str] = {}
    with duckdb.connect(config={"memory_limit": "4GB", "threads": 2}) as con:
        if musicbrainz is not None:
            artist_links(con, musicbrainz)
            bridges = dict(
                con.execute(
                    """SELECT dg, artist_mbid FROM catalog_ids
                WHERE dg IN (SELECT unnest(?::BIGINT[]))
                OR artist_mbid IN (SELECT unnest(?::VARCHAR[]))""",
                    [list(numbers), list(mbids)],
                ).fetchall()
            )
            artist_areas(con, data, musicbrainz)
            areas = dict(
                con.execute(
                    """SELECT artist_mbid, iso FROM catalog_areas
                WHERE artist_mbid IN (SELECT unnest(?::VARCHAR[]))""",
                    [list(mbids | set(bridges.values()))],
                ).fetchall()
            )
        if numbers or bridges:
            con.execute(
                "CREATE TEMP TABLE wanted_ids AS SELECT unnest(?::BIGINT[]) dg",
                [list(numbers | set(bridges))],
            )
            discogs_countries(con, discogs)
            primary = dict(
                con.sql(
                    """SELECT dg, CASE WHEN excluded THEN 'excluded'
                ELSE coalesce(home, nullif(stated,'')) END FROM discogs_evidence"""
                ).fetchall()
            )
    reverse = {mbid: number for number, mbid in bridges.items()}
    result = {}
    for identity in identities:
        number, mbid = identity
        if number is not None:
            bridged = bridges.get(number)
            if mbid and mbid != bridged:
                continue
            mbid = bridged
        elif mbid:
            number = reverse.get(mbid)
        origin = primary.get(number) if number is not None else None
        origin = origin or (areas.get(mbid) if mbid else None)
        if origin:
            result[identity] = origin
    return result


def dump_country_ids(con: duckdb.DuckDBPyConnection, data: Path, keys: str) -> None:
    """Require ten distinct credits in a held dump and a name unique in Discogs."""
    from songs.stage_00_ingest import discogs_roster

    con.execute(f"""CREATE TEMP TABLE unique_names AS SELECT key,min(artist_id) dg FROM {keys}
        WHERE key IN (SELECT key FROM {keys} SEMI JOIN wanted_ids ON artist_id=dg)
        AND key<>'' GROUP BY key HAVING count(DISTINCT artist_id)=1""")
    con.execute("CREATE TEMP TABLE frequent(dg BIGINT PRIMARY KEY)")
    con.create_function("credit_key", dump_match.name_key, ["VARCHAR"], "VARCHAR")
    version = dump_match._keys_version()
    for manifest in sorted((data / "clean" / "dumps").glob("*/*/_MANIFEST.json")):
        dump = manifest.parent
        cache = (
            data
            / "cache"
            / "dump_keys"
            / dump.parent.name
            / dump.name
            / version
            / "credits.parquet"
        )
        raw = dump_match._quoted(dump / "songs.parquet")
        source = (
            f"SELECT source_song_id,artist_key AS key FROM {dump_match._quoted(cache)}"
            if cache.is_file()
            else f"SELECT source_song_id,credit_key(artist_name) AS key FROM {raw}"
        )
        con.execute(f"""INSERT OR IGNORE INTO frequent SELECT DISTINCT dg FROM (
            SELECT u.dg,u.key FROM ({source}) s JOIN unique_names u USING(key)
            GROUP BY u.dg,u.key
            HAVING count(DISTINCT source_song_id)>={discogs_roster.MIN_DUMP_SONGS})""")


def agreement(data: Path, release: Path) -> dict[str, list[tuple]]:
    """Measure agreement on unique artist bridges. Read only complete local snapshots."""
    from songs.common import manifests
    from songs.stage_00_ingest import discogs_roster

    mb = paths.latest_clean_catalog_dir(data, "musicbrainz")
    dg = paths.latest_clean_catalog_dir(data, "discogs")
    if mb is None or dg is None:
        raise FileNotFoundError("both catalog snapshots are required")
    inputs = manifests.read_manifest(release).inputs
    folders = [
        paths.latest_country_songs_dir(data, p.split("/")[1])
        for p in inputs
        if p.startswith("lyrics/") and "/songs/" in p
    ]
    folders = [p for p in folders if p is not None]
    quality = next(data / p for p in inputs if p.startswith("clean/quality/artist_country/"))
    with duckdb.connect() as con:
        con.execute("SET memory_limit='4GB'")
        con.execute("SET threads=3")
        con.execute("SET preserve_insertion_order=false")
        for table in ("songs", "artists", "links"):
            files = [
                str(p / f"{table}.parquet") for p in folders if (p / f"{table}.parquet").exists()
            ]
            con.read_parquet(files, union_by_name=True).create_view(table)
        con.read_parquet(str(quality / "artist_country.parquet")).create_view("quality")
        con.read_parquet(str(release / "songs.parquet")).create_view("eligible")
        artist_links(con, mb)
        artist_areas(con, data, mb)
        con.execute(
            "CREATE TEMP TABLE wanted_ids AS SELECT dg FROM catalog_ids "
            "JOIN catalog_areas USING(artist_mbid)"
        )
        discogs_countries(con, dg)
        keys = (
            data
            / "cache"
            / "discogs_keys"
            / "discogs"
            / dg.name
            / dump_match._keys_version()
            / "artist_keys.parquet"
        )
        if keys.is_file():
            key_table = dump_match._quoted(keys)
        else:
            import re

            con.create_function(
                "catalog_key",
                lambda n: dump_match.name_key(re.sub(dump_match._HOMONYM, "", n or "")),
                ["VARCHAR"],
                "VARCHAR",
            )
            artists = dump_match._quoted(dg / "artists.parquet")
            key_table = f"(SELECT artist_id,catalog_key(name) AS key FROM {artists})"
        dump_country_ids(con, data, key_table)
        con.execute("""CREATE TEMP TABLE roster AS SELECT a.country_iso3,a.artist_id,a.country_tag,
            try_cast(coalesce(a.discogs_artist_id,q.discogs_artist_id) AS BIGINT) dg
            FROM artists a LEFT JOIN quality q USING(country_iso3,artist_id)""")
        con.execute(f"""CREATE TEMP TABLE countries AS WITH tags AS (
            SELECT dg,min(country_iso3) iso FROM roster
            WHERE country_tag='{discogs_roster.COUNTRY_TAG}'
            GROUP BY dg HAVING count(DISTINCT country_iso3)=1)
            SELECT dg,m.iso mb_country,coalesce(tags.iso,e.home,
                CASE WHEN f.dg IS NOT NULL THEN coalesce(nullif(e.stated,''),e.market) END) country
            FROM catalog_ids JOIN catalog_areas m USING(artist_mbid)
            JOIN discogs_evidence e USING(dg)
            LEFT JOIN tags USING(dg) LEFT JOIN frequent f USING(dg) WHERE NOT e.excluded""")
        countries = con.sql("""SELECT coalesce(country,'ALL'),count(*),count_if(country=mb_country),
            count_if(country<>mb_country) FROM countries WHERE country IS NOT NULL
            GROUP BY GROUPING SETS((),(country)) ORDER BY 1""").fetchall()
        conflicts = con.sql(f"""WITH counts AS (SELECT dg,count(*) n FROM eligible JOIN roster
            USING(country_iso3,artist_id) GROUP BY dg) SELECT a.name,c.dg,c.country,c.mb_country,
            coalesce(n,0) n FROM countries c JOIN {dump_match._quoted(dg / "artists.parquet")} a
            ON a.artist_id=c.dg LEFT JOIN counts USING(dg) WHERE c.country<>c.mb_country
            ORDER BY n DESC,c.dg LIMIT 20""").fetchall()
        con.execute("""CREATE TEMP TABLE dated AS
            SELECT DISTINCT s.country_iso3,s.song_id,s.song_name,s.year,x.artist_mbid
            FROM songs s JOIN roster USING(country_iso3,artist_id) JOIN catalog_ids x USING(dg)
            SEMI JOIN (SELECT * FROM links WHERE discogs_release_id IS NOT NULL
            AND discogs_track_index IS NOT NULL) l
            USING(country_iso3,song_id,artist_id) WHERE s.year_source='discogs'
            AND s.song_name IS NOT NULL""")
        con.create_function("loose_title", dump_match.loose_key, ["VARCHAR"], "VARCHAR")
        con.execute(f"""CREATE TEMP TABLE mbtitles AS SELECT a.artist_mbid,r.recording_mbid,r.title,
            try_cast(left(r.first_release_date,4) AS INTEGER) yr
            FROM {dump_match._quoted(mb / "recording_artists.parquet")} a
            JOIN {dump_match._quoted(mb / "recordings.parquet")} r USING(recording_mbid)
            WHERE a.artist_mbid IN (SELECT artist_mbid FROM dated)""")
        con.execute("""CREATE TEMP TABLE titles AS SELECT title,loose_title(title) k
            FROM (SELECT title FROM mbtitles UNION SELECT song_name FROM dated)""")
        from songs.common.years import MAX_SONG_YEAR, MIN_SONG_YEAR

        years = con.sql(f"""WITH by_title AS (SELECT artist_mbid,k,min(yr) yr FROM mbtitles
            JOIN titles USING(title) WHERE k<>'' GROUP BY artist_mbid,k
            HAVING count(DISTINCT recording_mbid)=1),
            pairs AS (SELECT d.country_iso3,d.year,b.yr FROM dated d
            JOIN titles t ON d.song_name=t.title
            LEFT JOIN by_title b ON b.artist_mbid=d.artist_mbid AND b.k=t.k
            AND b.yr BETWEEN {MIN_SONG_YEAR} AND {MAX_SONG_YEAR}
            WHERE d.year BETWEEN {MIN_SONG_YEAR} AND {MAX_SONG_YEAR})
            SELECT coalesce(country_iso3,'ALL'),count(*),count(yr),count_if(year=yr),
            count_if(abs(year-yr)<=1) FROM pairs GROUP BY GROUPING SETS((),(country_iso3))
            ORDER BY 1""").fetchall()
        return {"countries": countries, "conflicts": conflicts, "years": years}
