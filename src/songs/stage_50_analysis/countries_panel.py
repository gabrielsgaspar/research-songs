"""The country-year panel: one row per country of the registry and year, 1900 to 2026.

`build` reads every input, joins them, and writes `countries.parquet` and its manifest
to a new dated folder, `clean/countries/<YYYYMMDD>/`. It never writes over a panel that
exists. The manifest names every input file that the build read and counts the songs
in, out and left out (`docs/standards/data_layout.md`).

The registry is every country with a folder in `countries/`, named as in the World
Bank income workbook. The song and artist counts and the analysis tier come from the
eligible songs: `eligible_songs.classify` over the newest complete songs folder of
each country, with the same rule and counts as the analysis release. `sample_tiers`
gives the tier. Sources that are not lyrics are read from their raw files, at the
paths in `resources/data_sources.toml`. The survey columns and the Discogs columns
have no source, so they are empty and the build reports them absent (`NO_SOURCE`).

The measures of the validation exercises (`VALIDATION_COLUMNS`) come last: values
survey means by survey year, wellbeing, alcohol, cannabis use, drug deaths and
unemployment, then the Hofstede dimensions, Barro and McCleary and Gallup social
connection, repeated in every year of a country.
"""

import re
from collections.abc import Callable
from datetime import date
from pathlib import Path

import duckdb
import pandas as pd

from songs.common import manifests, paths, schemas
from songs.common.data_sources import canonical
from songs.common.years import MAX_SONG_YEAR, MIN_SONG_YEAR
from songs.stage_10_clean import (
    crises,
    democracy,
    family,
    fertility,
    gdp,
    labor,
    population,
    substance_use,
    surveys,
    world_bank_countries,
)
from songs.stage_50_analysis import eligible_songs, sample_tiers

FAMILIES = ("banking_crisis", "currency_crisis", "hyperinflation", "sovereign_default")
CRISIS_MEASURES = {
    "state": "max(state)",
    "onset": "max(onset)",
    "event_count": "max(event_count)",
    "clean_event": "bool_or(clean_event)",
}
CRISIS_COLUMNS = [f"{family}_{measure}" for family in FAMILIES for measure in CRISIS_MEASURES]

# Table -> columns and types. The order of the value columns is their order in the panel.
SCHEMAS = {
    "registry": "country_iso3 VARCHAR, country_name VARCHAR, in_wvs BOOLEAN, in_evs BOOLEAN",
    "regions": "country_iso3 VARCHAR, region_name VARCHAR",
    "income_groups": "country_iso3 VARCHAR, world_bank_income_group VARCHAR",
    "sample": "country_iso3 VARCHAR, analysis_tier VARCHAR, analysis_included BOOLEAN, "
    "analysis_exclusion_reason VARCHAR",
    "gdp": "country_iso3 VARCHAR, year INTEGER, gdp_per_capita DOUBLE, gdp_is_extended BOOLEAN",
    "population": "country_iso3 VARCHAR, year INTEGER, population_total DOUBLE, "
    "population_is_projected BOOLEAN, log_population DOUBLE",
    "labor": f"country_iso3 VARCHAR, year INTEGER, {labor.COLUMN} DOUBLE",
    "fertility": "country_iso3 VARCHAR, year INTEGER, "
    + ", ".join(f"{column} DOUBLE" for column in fertility.COLUMNS),
    "divorce": f"country_iso3 VARCHAR, year INTEGER, {family.DIVORCE_COLUMN} DOUBLE",
    "marriage_rate": f"country_iso3 VARCHAR, year INTEGER, {family.MARRIAGE_RATE_COLUMN} DOUBLE",
    "world_marriage": "country_iso3 VARCHAR, year INTEGER, "
    + ", ".join(f"{column} DOUBLE" for column in family.WORLD_MARRIAGE_COLUMNS),
    "democracy": "country_iso3 VARCHAR, year INTEGER, anrr_democracy DOUBLE",
    "songs": "country_iso3 VARCHAR, year INTEGER, num_songs BIGINT",
    "artists": "country_iso3 VARCHAR, year INTEGER, num_artists BIGINT, "
    "discogs_artists_available BIGINT, discogs_dump_date VARCHAR, artist_count_method VARCHAR",
    "populism": "country_iso3 VARCHAR, year INTEGER, populist BIGINT, populism_start TINYINT, "
    "independent BIGINT",
    "crises": "country_iso3 VARCHAR, year INTEGER, family VARCHAR, state BIGINT, onset BIGINT, "
    "event_count BIGINT, clean_event BOOLEAN",
}
YEARLY = [
    "gdp",
    "population",
    "labor",
    "fertility",
    "divorce",
    "marriage_rate",
    "world_marriage",
    "democracy",
    "songs",
    "artists",
    "populism",
]
# The survey and outcome measures of the validation exercises. They come last in the
# panel: the yearly tables, then the tables with one row per country (`COUNTRY_ONLY`).
VALIDATION_COLUMNS = {
    "ivs": surveys.IVS_COLUMNS,
    "whr": surveys.WHR_COLUMNS,
    "whr_life": [surveys.WHR_LIFE_COLUMN],
    "alcohol": [substance_use.ALCOHOL_COLUMN],
    "cannabis": [substance_use.CANNABIS_COLUMN],
    "drug_deaths": [substance_use.DRUG_DEATHS_COLUMN],
    "unemployment": [labor.UNEMPLOYMENT_COLUMN],
    "hofstede": surveys.HOFSTEDE_COLUMNS,
    "barro_mccleary": surveys.BARRO_COLUMNS,
    "gallup": surveys.GALLUP_COLUMNS,
}
COUNTRY_ONLY = ("hofstede", "barro_mccleary", "gallup")
VALIDATION_YEARLY = [name for name in VALIDATION_COLUMNS if name not in COUNTRY_ONLY]
SCHEMAS |= {
    name: "country_iso3 VARCHAR, "
    + ("year INTEGER, " if name in VALIDATION_YEARLY else "")
    + ", ".join(f"{column} DOUBLE" for column in columns)
    for name, columns in VALIDATION_COLUMNS.items()
}
COUNTRY_COLUMNS = (
    "country_iso3",
    "country_name",
    "year",
    "region_name",
    "world_bank_income_group",
    "analysis_tier",
    "analysis_included",
    "analysis_exclusion_reason",
    "in_wvs",
    "in_evs",
    "gdp_per_capita",
    "gdp_source_name",
    "population_total",
    "population_is_projected",
    "log_population",
    labor.COLUMN,
    *fertility.COLUMNS,
    *family.COLUMNS,
    "anrr_democracy",
    "num_songs",
    "num_artists",
    "discogs_artists_available",
    "discogs_dump_date",
    "artist_count_method",
    "populist",
    "populism_start",
    "independent",
    *CRISIS_COLUMNS,
    "any_crisis_state",
    "any_crisis_onset",
    *(column for columns in VALIDATION_COLUMNS.values() for column in columns),
)

# Codes that some sources still use for a country that has an ISO3 code.
# A row with an old code takes the ISO3 code, and the old code gets no rows of its own.
OLD_CODES = {
    "NAU": "NRU",
    "ROM": "ROU",
    "SER": "SRB",
    "SIN": "SGP",
    "UAE": "ARE",
    "ZAR": "COD",
}

# Columns that no input fills yet: they are empty, and the build reports them absent.
NO_SOURCE = [
    "artists.discogs_artists_available",
    "artists.discogs_dump_date",
    "registry.in_evs",
    "registry.in_wvs",
]
ARTIST_COUNT_METHOD = "distinct artist_id of the eligible songs"
# Raw files: (input name, concept in the data source file, file name in its raw folder).
RAW_FILES = {
    "gdp": (gdp.CONCEPT, gdp.FILE_NAME),
    "gdp_growth": (gdp.GROWTH_CONCEPT, gdp.GROWTH_FILE_NAME),
    "population": (population.CONCEPT, population.FILE_NAME),
    "labor": (labor.CONCEPT, labor.FILE_NAME),
    "fertility": (fertility.CONCEPT, ""),
    "divorce": (family.DIVORCE_CONCEPT, family.DIVORCE_FILE_NAME),
    "marriage_rate": (family.MARRIAGE_RATE_CONCEPT, family.MARRIAGE_RATE_FILE_NAME),
    "world_marriage": (family.WORLD_MARRIAGE_CONCEPT, family.WORLD_MARRIAGE_FILE_NAME),
    "democracy": (democracy.CONCEPT, democracy.FILE_NAME),
    "populism": (democracy.POPULISM_CONCEPT, democracy.POPULISM_FILE_NAME),
    "income_groups": (world_bank_countries.INCOME_CONCEPT, world_bank_countries.INCOME_FILE_NAME),
    "regions": (world_bank_countries.REGION_CONCEPT, world_bank_countries.REGION_FILE_NAME),
    "banking": (crises.BANKING_CONCEPT, crises.BANKING_FILE_NAME),
    "sovereign_default": (crises.DEFAULT_CONCEPT, crises.DEFAULT_FILE_NAME),
    "currency_episodes": (crises.CURRENCY_CONCEPT, crises.CURRENCY_EPISODES_FILE_NAME),
    "currency_monthly": (crises.CURRENCY_CONCEPT, crises.CURRENCY_MONTHLY_FILE_NAME),
    "ivs": (surveys.IVS_CONCEPT, surveys.IVS_FILE_NAME),
    "whr": (surveys.WHR_CONCEPT, surveys.WHR_FILE_NAME),
    "whr_life": (surveys.WHR_LIFE_CONCEPT, surveys.WHR_LIFE_FILE_NAME),
    "alcohol": (substance_use.ALCOHOL_CONCEPT, substance_use.ALCOHOL_FILE_NAME),
    "cannabis": (substance_use.CANNABIS_CONCEPT, substance_use.CANNABIS_FILE_NAME),
    "drug_deaths": (substance_use.DRUG_DEATHS_CONCEPT, substance_use.DRUG_DEATHS_FILE_NAME),
    "unemployment": (labor.UNEMPLOYMENT_CONCEPT, labor.UNEMPLOYMENT_FILE_NAME),
    "hofstede": (surveys.HOFSTEDE_CONCEPT, surveys.HOFSTEDE_FILE_NAME),
    "barro_mccleary": (surveys.BARRO_CONCEPT, surveys.BARRO_FILE_NAME),
    "gallup": (surveys.GALLUP_CONCEPT, ""),  # a folder of three files
}
# The currency table is read only when both of its files are present.
CURRENCY_INPUTS = {"currency_episodes", "currency_monthly"}


def default_inputs(data: Path) -> dict[str, Path | None]:
    """Return where each input is. None means that the input has no raw folder."""
    inputs: dict[str, Path | None] = {}
    for name, (concept, file_name) in RAW_FILES.items():
        raw_path = canonical(concept).raw_path
        inputs[name] = data / raw_path / file_name if raw_path else None
    return inputs


def _columns(table: str) -> list[str]:
    return [part.split()[0] for part in SCHEMAS[table].split(", ")]


def registry_from_countries(root: Path, names: Path | None) -> pd.DataFrame:
    """Return one row per country folder in `countries/` of `root`, less the old codes.

    The name comes from the World Bank income workbook at `names`. A country that the
    workbook lacks, or every country when `names` is None, has an empty name. The
    survey columns are empty (`NO_SOURCE`).
    """
    codes = sorted(
        folder.name
        for folder in (root / "countries").iterdir()
        if folder.is_dir()
        and re.fullmatch("[A-Z]{3}", folder.name)
        and folder.name not in OLD_CODES
    )
    registry = pd.DataFrame({"country_iso3": codes})
    if names is not None:
        registry = registry.merge(world_bank_countries.load_names(names), how="left")
    return registry.reindex(columns=_columns("registry"))


def song_inputs(data: Path) -> list[Path]:
    """Return the folders that the count of the eligible songs reads; none with no songs."""
    folders = [songs for _, songs, _ in eligible_songs.country_folders(data)]
    if not folders:
        return []
    found = (
        paths.latest_clean_song_quarantine_dir(data),
        paths.latest_clean_artist_country_dir(data),
        paths.latest_clean_text_copies_dir(data),
        paths.latest_clean_uncredited_songs_dir(data),
    )
    return folders + [folder for folder in found if folder is not None]


def song_tables(data: Path) -> tuple[dict[str, pd.DataFrame], dict[str, int]]:
    """Return the song, artist and sample tables from the eligible songs, and their counts.

    A country with a songs folder has 0 songs in a year with no eligible song. The
    tier comes from the eligible songs by decade (`sample_tiers.assign`). The counts
    give the songs read, the songs that enter, the songs left out for each reason
    and the countries of each tier. With no complete songs folder, there are no tables.
    """
    countries = eligible_songs.country_folders(data)
    if not countries:
        return {}, {"countries_with_songs": 0}
    connection = duckdb.connect()
    covered = pd.DataFrame({"country_iso3": [code for code, _, _ in countries]})
    connection.register("covered", covered)
    eligible_songs.read_country_tables(
        connection,
        "songs",
        schemas.COUNTRY_SONGS,
        [(code, folder) for code, folder, _ in countries],
        ", ".join(eligible_songs.SONG_COLUMNS),
    )
    exceptions, lists = eligible_songs.load_rule(connection, data)
    eligible_songs.classify(connection.table("songs"), exceptions, lists).create("classified")
    eligible = connection.table("classified").filter("ineligible_reason IS NULL")
    eligible_songs.year_counts(eligible).create("year_counts")
    yearly = connection.sql(
        f"""
        SELECT country_iso3, CAST(year AS INTEGER) AS year,
            coalesce(num_songs, 0) AS num_songs, coalesce(num_artists, 0) AS num_artists
        FROM covered
        CROSS JOIN range({MIN_SONG_YEAR}, {MAX_SONG_YEAR + 1}) AS years(year)
        LEFT JOIN year_counts USING (country_iso3, year)
        """
    ).df()
    decades = connection.sql(
        "SELECT country_iso3, year // 10 * 10 AS decade, "
        "count_if(ineligible_reason IS NULL) AS num_songs FROM classified GROUP BY ALL"
    ).df()
    tiers = sample_tiers.assign(decades)
    tables = {
        "songs": yearly[["country_iso3", "year", "num_songs"]],
        "artists": yearly[["country_iso3", "year", "num_artists"]].assign(
            discogs_artists_available=None,
            discogs_dump_date=None,
            artist_count_method=ARTIST_COUNT_METHOD,
        ),
        "sample": tiers,
    }
    counts = {"countries_with_songs": len(countries)}
    counts |= eligible_songs.reason_counts(connection.table("classified"))
    counts |= {f"sample_{name}": number for name, number in sample_tiers.row_counts(tiers).items()}
    return tables, counts


def read_tables(
    inputs: dict[str, Path | None],
    data: Path,
    *,
    allow_missing: bool = False,
    root: Path | None = None,
) -> tuple[dict[str, pd.DataFrame], list[str], dict[str, int]]:
    """Read every input. Return the tables, the names of the absent inputs, and the counts.

    The registry comes from `countries/` of `root` (default: the project root), and the
    songs from `data`. An absent input stops the build, unless `allow_missing` is set.
    Then its columns are empty in the panel, and the caller must report the names.
    The columns in `NO_SOURCE` are always absent.
    """
    absent = sorted(name for name, path in inputs.items() if path is None or not path.exists())
    registry = registry_from_countries(
        paths.resolve_project_root(root),
        None if "income_groups" in absent else inputs["income_groups"],
    )
    song, counts = song_tables(data)
    absent = sorted([*absent, *([] if song else ["songs"]), *NO_SOURCE])
    if not allow_missing:
        raise FileNotFoundError(f"inputs of the country panel are absent: {absent}")
    countries = set(registry["country_iso3"])
    lookup = crises.name_lookup(registry.dropna(subset=["country_name"]))
    present = {name: path for name, path in inputs.items() if path is not None}
    readers: dict[str, Callable[[], pd.DataFrame]] = {
        "regions": lambda: world_bank_countries.load_regions(inputs["regions"]),
        "income_groups": lambda: world_bank_countries.load_income_groups(inputs["income_groups"]),
        "gdp": lambda: gdp.extend_gdp(
            gdp.load_gdp(present["gdp"]),
            gdp.load_growth(present["gdp_growth"])
            if "gdp_growth" not in absent
            else pd.DataFrame(columns=["country_iso3", "year", "growth_percent"]),
        ),
        "population": lambda: population.load_population(inputs["population"]),
        "labor": lambda: labor.load_female_labor_force(inputs["labor"]),
        "fertility": lambda: fertility.load_fertility(inputs["fertility"]),
        "democracy": lambda: democracy.load_democracy(inputs["democracy"]),
        "populism": lambda: democracy.load_populism(present["populism"]),
    }
    tables = {"registry": registry, **song}
    tables |= {name: read() for name, read in readers.items() if name not in absent}
    if "gdp" in tables:
        extended = tables["gdp"][tables["gdp"]["gdp_is_extended"]]
        counts |= {
            "gdp_rows_extended": len(extended),
            "gdp_countries_extended": extended["country_iso3"].nunique(),
        }
    tables, absent, counts = _family_tables(inputs, tables, absent, counts)
    parts = [crises.load_hyperinflation(countries)]  # the episodes are a tracked file
    if "banking" not in absent:
        parts.append(crises.load_banking(inputs["banking"], countries, lookup))
    if "sovereign_default" not in absent:
        parts.append(crises.load_sovereign_default(inputs["sovereign_default"], lookup))
    if not CURRENCY_INPUTS & set(absent):
        parts.append(
            crises.load_currency(inputs["currency_episodes"], inputs["currency_monthly"], countries)
        )
    tables["crises"] = crises.combine(parts)
    if "regions" in absent:  # the IVS codes need the World Bank country list
        absent = sorted({*absent, "ivs"})
    if "population" in absent:  # the alcohol codes need the M49 codes of the population file
        absent = sorted({*absent, "alcohol"})
    validation, found = validation_tables(inputs, absent, lookup)
    tables |= validation
    counts |= found
    counts |= {
        "registry_countries": len(registry),
        "registry_no_name": int(registry["country_name"].isna().sum()),
    }
    return tables, absent, counts


def validation_tables(
    inputs: dict[str, Path | None], absent: list[str], lookup: dict[str, str]
) -> tuple[dict[str, pd.DataFrame], dict[str, int]]:
    """Read the survey and outcome measures that are present. Return the tables and counts.

    The IVS codes become ISO3 codes through the World Bank country list, so the IVS
    table needs the regions input too. The alcohol file gives UN M49 codes, which the
    population file turns into ISO3 codes. `lookup` turns country names into ISO3 codes.
    """
    loaders: dict[str, Callable[[Path], tuple[pd.DataFrame, dict[str, int]]]] = {
        "whr": lambda path: surveys.load_whr(path, lookup),
        "whr_life": lambda path: surveys.load_whr_life(path, lookup),
        "gallup": lambda path: surveys.load_gallup_connection(path, lookup),
        "hofstede": lambda path: surveys.load_hofstede(path, lookup),
        "barro_mccleary": lambda path: surveys.load_barro_mccleary(path, lookup),
        "cannabis": lambda path: substance_use.load_cannabis(path, lookup),
        "drug_deaths": lambda path: substance_use.load_owid(
            path, substance_use.DRUG_DEATHS_COLUMN, "drug_deaths"
        ),
        "unemployment": labor.load_unemployment,
    }
    regions = inputs["regions"]
    if "ivs" not in absent and regions is not None:
        alpha2 = world_bank_countries.load_alpha2_codes(regions)
        loaders["ivs"] = lambda path: surveys.load_ivs(path, alpha2)
    if "alcohol" not in absent and inputs["population"] is not None:
        m49 = population.load_m49_codes(inputs["population"])
        loaders["alcohol"] = lambda path: substance_use.load_who_alcohol(path, m49)
    tables, counts = {}, {}
    for name, load in loaders.items():
        path = inputs[name]
        if name not in absent and path is not None:
            tables[name], found = load(path)
            counts |= found
    return tables, counts


def _family_tables(
    inputs: dict[str, Path | None],
    tables: dict[str, pd.DataFrame],
    absent: list[str],
    counts: dict[str, int],
) -> tuple[dict[str, pd.DataFrame], list[str], dict[str, int]]:
    """Add the divorce and marriage tables and their counts.

    The UN files give M49 codes, which the population file turns into ISO3 codes, and
    the divorce rate needs the population. With no population file, both are absent.
    """
    files = {name: path for name, path in inputs.items() if path and name not in absent}
    if "marriage_rate" in files:
        tables["marriage_rate"], found = family.load_marriage_rate(files["marriage_rate"])
        counts = counts | found
    if "population" not in files:
        return tables, sorted({*absent, "divorce", "world_marriage"}), counts
    m49 = population.load_m49_codes(files["population"])
    if "divorce" in files:
        divorces, found = family.load_divorces(files["divorce"], m49)
        tables["divorce"], rates = family.divorce_rates(divorces, tables["population"])
        counts = counts | found | rates
    if "world_marriage" in files:
        tables["world_marriage"], found = family.load_world_marriage(files["world_marriage"], m49)
        counts = counts | found
    return tables, absent, counts


def join_panel(
    tables: dict[str, pd.DataFrame], gdp_source_name: str, extended_source_name: str = ""
) -> duckdb.DuckDBPyRelation:
    """Join the tables into the panel. A table that is not given leaves its columns empty.

    A GDP row past the last year of the GDP source names `extended_source_name`.
    """
    connection = duckdb.connect()
    old_codes = pd.DataFrame(OLD_CODES.items(), columns=["old", "iso3"])
    connection.register("old_codes", old_codes)
    for name, schema in SCHEMAS.items():
        connection.execute(f"CREATE TABLE {name} ({schema})")
        if name not in tables:
            continue
        connection.register("frame", tables[name])
        connection.execute(
            f"INSERT INTO {name} BY NAME SELECT {', '.join(_columns(name)[1:])}, "
            "coalesce(old_codes.iso3, upper(frame.country_iso3)) AS country_iso3 "
            "FROM frame LEFT JOIN old_codes ON upper(frame.country_iso3) = old_codes.old"
        )
        keys = (
            "country_iso3"
            + (", year" if "year" in schema else "")
            + (", family" if name == "crises" else "")
        )
        if connection.execute(
            f"SELECT 1 FROM {name} GROUP BY {keys} HAVING count(*) > 1"
        ).fetchall():
            raise ValueError(f"the {name} table has more than one row for one key ({keys})")
    crisis_wide = ", ".join(
        f"{aggregate} FILTER (WHERE family = '{family}') AS {family}_{measure}"
        for family in FAMILIES
        for measure, aggregate in CRISIS_MEASURES.items()
    )
    yearly_columns = ", ".join(f"{name}.* EXCLUDE (country_iso3, year)" for name in YEARLY[1:])
    yearly_joins = " ".join(f"LEFT JOIN {name} USING (country_iso3, year)" for name in YEARLY)
    validation_keys = {
        name: "country_iso3, year" if name in VALIDATION_YEARLY else "country_iso3"
        for name in VALIDATION_COLUMNS
    }
    validation_columns = ", ".join(
        f"{name}.* EXCLUDE ({keys})" for name, keys in validation_keys.items()
    )
    validation_joins = " ".join(
        f"LEFT JOIN {name} USING ({keys})" for name, keys in validation_keys.items()
    )

    def any_crisis(measure: str) -> str:
        # Empty when no family covers the row; otherwise 1 when any family has a 1.
        values = ", ".join(f"coalesce({family}_{measure}, 0)" for family in FAMILIES)
        some = ", ".join(f"{family}_{measure}" for family in FAMILIES)
        return f"CASE WHEN coalesce({some}) IS NULL THEN NULL ELSE greatest({values}) END"

    panel = connection.sql(
        f"""
        WITH crisis_wide AS (
            SELECT country_iso3, year, {crisis_wide} FROM crises GROUP BY country_iso3, year
        )
        SELECT
            country_iso3, registry.country_name, years.year, region_name,
            world_bank_income_group, sample.* EXCLUDE (country_iso3), in_wvs, in_evs,
            gdp_per_capita,
            CASE WHEN gdp_is_extended THEN $extended_source_name
                WHEN gdp_per_capita IS NOT NULL THEN $gdp_source_name END AS gdp_source_name,
            {yearly_columns},
            crisis_wide.* EXCLUDE (country_iso3, year),
            {any_crisis("state")} AS any_crisis_state,
            {any_crisis("onset")} AS any_crisis_onset,
            {validation_columns}
        FROM registry
        CROSS JOIN (
            SELECT CAST(year AS INTEGER) AS year
            FROM range({MIN_SONG_YEAR}, {MAX_SONG_YEAR + 1}) AS years(year)
        ) AS years
        LEFT JOIN regions USING (country_iso3)
        LEFT JOIN income_groups USING (country_iso3)
        LEFT JOIN sample USING (country_iso3)
        {yearly_joins}
        LEFT JOIN crisis_wide USING (country_iso3, year)
        {validation_joins}
        ORDER BY country_iso3, year
        """,
        params={
            "gdp_source_name": gdp_source_name,
            "extended_source_name": extended_source_name or gdp_source_name,
        },
    )
    if tuple(panel.columns) != COUNTRY_COLUMNS:
        raise ValueError(f"the panel columns differ from the contract: {panel.columns}")
    return panel


def codes_outside_registry(tables: dict[str, pd.DataFrame]) -> dict[str, list[str]]:
    """Return, per table, the country codes that the registry does not have. They get no rows."""
    known = set(tables["registry"]["country_iso3"])
    outside = {}
    for name, table in tables.items():
        codes = {OLD_CODES.get(code, code) for code in table["country_iso3"].str.upper()} - known
        if codes:
            outside[name] = sorted(codes)
    return outside


def files_read(data: Path, inputs: dict[str, Path | None], absent: list[str]) -> list[str]:
    """Return the input files that a build read, as paths relative to the data folder.

    An absent input is not read. The currency table needs both of its files, so when
    one is absent the other is not read. The fertility input is a folder of files.
    The count of the eligible songs reads the folders of `song_inputs`.
    """
    skipped = set(absent)
    if skipped & CURRENCY_INPUTS:
        skipped |= CURRENCY_INPUTS
    files = []
    for name, path in inputs.items():
        if name in skipped:
            continue
        files += [path / file for file in fertility.FILE_COLUMNS] if name == "fertility" else [path]
    files += song_inputs(data)
    return sorted({paths.data_relative(data, file) for file in files})


def build(data: Path, *, allow_missing: bool = False, today: date | None = None) -> dict:
    """Build the panel and write it, with its manifest, to `clean/countries/<YYYYMMDD>/`.

    The manifest names every input file that the build read. The folder is the
    version of the panel; a correction is a build on a later day.
    """
    folder = paths.clean_countries_dir(data, today or date.today())
    if folder.exists():
        raise FileExistsError(
            f"{folder} exists; a panel is never written over. "
            f"A folder without {paths.MANIFEST_NAME} is a build that did not end."
        )
    inputs = default_inputs(data)
    tables, absent, counts = read_tables(inputs, data, allow_missing=allow_missing)
    source = canonical(gdp.CONCEPT).source
    panel = join_panel(
        tables, source, f"{source} to its last year, then {canonical(gdp.GROWTH_CONCEPT).source}"
    )
    folder.mkdir(parents=True)
    out = folder / manifests.COUNTRIES_FILE
    panel.write_parquet(str(out), compression="zstd")
    notes = (
        "The tracked files in resources/ that the build reads are inputs too; "
        "code_commit names their version."
    )
    if absent:
        notes += f" Absent inputs, their columns are empty: {', '.join(absent)}."
    manifests.write_manifest(
        data,
        folder,
        "clean_countries",
        inputs=files_read(data, inputs, absent),
        counts={"rows": len(panel), "countries": len(tables["registry"]), **counts},
        notes=notes,
    )
    return {
        "path": out,
        "manifest": folder / paths.MANIFEST_NAME,
        "rows": len(panel),
        "absent_inputs": absent,
        "counts": counts,
        "codes_outside_registry": codes_outside_registry(tables),
    }
