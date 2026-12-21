"""The `songs` command. Each stage adds its commands here as its code arrives."""

from pathlib import Path
from typing import Annotated

import typer

from songs.common import campaigns, lyric_sources, run_records
from songs.common.config import load_env_file
from songs.common.paths import resolve_project_root

app = typer.Typer(no_args_is_help=True, help="Song lyrics research dataset.")
lyrics_app = typer.Typer(no_args_is_help=True, help="Lyric collection by country.")
app.add_typer(lyrics_app, name="lyrics")


campaign_app = typer.Typer(no_args_is_help=True, help="Campaigns: a goal and its runs.")
lyrics_app.add_typer(campaign_app, name="campaign")

panel_app = typer.Typer(no_args_is_help=True, help="Country-year panels.")
app.add_typer(panel_app, name="panel")

analysis_app = typer.Typer(no_args_is_help=True, help="Analysis releases.")
app.add_typer(analysis_app, name="analysis")

figures_app = typer.Typer(no_args_is_help=True, help="Figures for the paper and the presentation.")
app.add_typer(figures_app, name="figures")

dumps_app = typer.Typer(no_args_is_help=True, help="Lyric dumps in the uniform format.")
app.add_typer(dumps_app, name="dumps")

data_app = typer.Typer(
    no_args_is_help=True, help="Copy version folders between the data folder and the bucket."
)
app.add_typer(data_app, name="data")

score_app = typer.Typer(
    no_args_is_help=True,
    help="Topic scoring through the Batch API: prepare, submit (a person only) and collect.",
)
app.add_typer(score_app, name="score")
YearsOption = Annotated[
    str | None, typer.Option("--years", help="A year or a range of years: 1965 or 1960-1969.")
]
FolderArgument = Annotated[
    str,
    typer.Argument(
        help="Version folder relative to the data folder, e.g. clean/countries/20261114/"
    ),
]


@app.callback()
def main() -> None:
    """Song lyrics research dataset."""
    # Settings such as SONGS_DATA_ROOT may live in `.env`; a set variable keeps its value.
    load_env_file(resolve_project_root() / ".env")


@lyrics_app.command("history")
def lyrics_history(
    iso3: Annotated[str, typer.Argument(help="Country code, three capital letters.")],
    route: Annotated[str | None, typer.Option(help="Show only this route.")] = None,
) -> None:
    """Show the collection runs already recorded for a country. Read this before a new run."""
    code = iso3.upper()
    if not run_records.ISO3.fullmatch(code):
        raise typer.BadParameter(f"not a three-letter country code: {iso3}")
    if route is not None and route not in run_records.ROUTES:
        raise typer.BadParameter(f"route must be one of: {', '.join(run_records.ROUTES)}")
    records = [
        record
        for record in run_records.read_run_records(code)
        if route is None or record.route == route
    ]
    typer.echo(run_records.format_history(records))


@lyrics_app.command("sources")
def lyrics_sources(
    iso3: Annotated[str, typer.Argument(help="Country code, three capital letters.")],
) -> None:
    """List the lyric sources that can serve a country, and the runs that already used each.

    Copies that we hold come first, because a run on them sends no requests.
    """
    code = iso3.upper()
    if not run_records.ISO3.fullmatch(code):
        raise typer.BadParameter(f"not a three-letter country code: {iso3}")
    typer.echo(
        lyric_sources.format_sources_for(
            code, lyric_sources.sources_for(code), run_records.read_run_records(code)
        )
    )


def _country(iso3: str) -> str:
    code = iso3.upper()
    if not run_records.ISO3.fullmatch(code):
        raise typer.BadParameter(f"not a three-letter country code: {iso3}")
    return code


def _songs_now(code: str) -> int | None:
    """Return the number of songs in the newest songs folder of a country, or None."""
    from songs.common import manifests
    from songs.common.paths import data_root, latest_country_songs_dir

    try:
        folder = latest_country_songs_dir(data_root(), code)
        return manifests.read_manifest(folder).counts.get("songs") if folder else None
    except OSError, ValueError:
        return None


SongsOption = Annotated[
    int | None,
    typer.Option(
        "--songs", help="Songs of the country now. The default reads the newest songs folder."
    ),
]


@campaign_app.command("open")
def campaign_open(
    iso3: Annotated[str, typer.Argument(help="Country code, three capital letters.")],
    goal: Annotated[str, typer.Option(help="What the campaign must reach, in one sentence.")],
    songs: SongsOption = None,
) -> None:
    """Open a campaign for a country. Each later run of the country joins it."""
    code = _country(iso3)
    try:
        campaign = campaigns.open_campaign(
            code, goal, songs_before=_songs_now(code) if songs is None else songs
        )
    except (FileExistsError, ValueError) as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(1) from error
    typer.echo(f"opened campaign {campaign.campaign_id} for {code}")
    typer.echo(_plan(code))


@campaign_app.command("close")
def campaign_close(
    iso3: Annotated[str, typer.Argument(help="Country code, three capital letters.")],
    outcome: Annotated[str, typer.Option(help="complete, stopped or abandoned.")],
    next_time: Annotated[str, typer.Option("--next-time", help="What the next campaign must try.")],
    reason: Annotated[
        str, typer.Option(help="Why the campaign stopped. Needed for stopped and abandoned.")
    ] = "",
    songs: SongsOption = None,
) -> None:
    """Close the open campaign of a country, with what the next campaign must try."""
    code = _country(iso3)
    try:
        campaign = campaigns.close_campaign(
            code,
            outcome,
            next_time,
            reason=reason,
            songs_after=_songs_now(code) if songs is None else songs,
        )
    except (FileNotFoundError, ValueError) as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(1) from error
    typer.echo(campaigns.format_campaigns([campaign], run_records.read_run_records(code)))


@campaign_app.command("list")
def campaign_list(
    iso3: Annotated[str, typer.Argument(help="Country code, three capital letters.")],
) -> None:
    """Show the campaigns of a country, each with its runs."""
    code = _country(iso3)
    typer.echo(
        campaigns.format_campaigns(
            campaigns.read_campaigns(code), run_records.read_run_records(code)
        )
    )


def _plan(code: str) -> str:
    return campaigns.format_plan(
        code,
        lyric_sources.sources_for(code),
        run_records.read_run_records(code),
        campaigns.read_campaigns(code),
    )


@lyrics_app.command("plan")
def lyrics_plan(
    iso3: Annotated[str, typer.Argument(help="Country code, three capital letters.")],
) -> None:
    """Show what a new campaign for a country must read first.

    For each source that can serve the country: never ran, or the settings and the
    results of its last run. Then what the last closed campaign said to try next.
    """
    typer.echo(_plan(_country(iso3)))


@lyrics_app.command("import-review")
def lyrics_import_review(
    iso3: Annotated[str, typer.Argument(help="Country code, three capital letters.")],
) -> None:
    """Add the songs of the reviewed workbook of a country to the songs of the country.

    The command writes a new folder lyrics/<ISO3>/songs/<run id>/ in the data folder, with
    the full tables of the country and a manifest. It never changes an earlier folder.
    """
    code = iso3.upper()
    if not run_records.ISO3.fullmatch(code):
        raise typer.BadParameter(f"not a three-letter country code: {iso3}")
    # Imported here so that the other lyrics commands do not load the data libraries.
    from songs.common.paths import data_root
    from songs.stage_00_ingest import review_workbooks

    result = review_workbooks.import_workbook(data_root(), code)
    typer.echo(
        f"wrote {result['path']} ({result['songs_added']} songs added, "
        f"{result['songs_replaced']} replaced, {result['songs']} songs in the country)"
    )
    for gap in result["gaps"]:
        typer.echo(f"note: {gap}")


@lyrics_app.command("import-old")
def lyrics_import_old(
    iso3: Annotated[str, typer.Argument(help="Country code, three capital letters.")],
    old_data: Annotated[
        Path,
        typer.Option(
            "--old-data",
            envvar="SONGS_OLD_DATA_ROOT",
            help="Data folder of the old pipeline. The command only reads it.",
        ),
    ],
    reason: Annotated[
        str | None,
        typer.Option(help="Why the country is imported again. Needed for a second import."),
    ] = None,
) -> None:
    """Import the state of a country from the files of the old pipeline.

    The command writes a new folder lyrics/<ISO3>/songs/<run id>/ in the data folder, with
    the full tables of the country and a manifest. It never changes an earlier folder.
    """
    code = iso3.upper()
    if not run_records.ISO3.fullmatch(code):
        raise typer.BadParameter(f"not a three-letter country code: {iso3}")
    typer.echo(run_records.format_history(run_records.read_run_records(code)))
    # Imported here so that the other lyrics commands do not load the data libraries.
    from songs.common.paths import data_root
    from songs.stage_00_ingest import old_layout

    result = old_layout.import_country(old_data, data_root(), code, reason=reason)
    typer.echo(
        f"wrote {result['path']} ({result['songs']} songs, {result['artists']} artists, "
        f"{result['links']} links)"
    )
    for name, value in result.items():
        if "_dropped_" in name and value:
            typer.echo(f"note: {name}: {value} rows")


@lyrics_app.command("import-dump")
def lyrics_import_dump(
    source: Annotated[str, typer.Argument(help="Source key of the dump, lower case.")],
    iso3: Annotated[str, typer.Argument(help="Country code, three capital letters.")],
    discogs: Annotated[
        Path | None,
        typer.Option(
            help="Folder of Discogs tables. The default is the newest clean/catalog/discogs/."
        ),
    ] = None,
    discogs_only: Annotated[bool, typer.Option(help="Use only the Discogs catalog.")] = False,
    verified_catalog: Annotated[
        bool,
        typer.Option("--verified-catalog", help="Require catalog evidence for country and year."),
    ] = False,
    repeat_reason: Annotated[
        str | None, typer.Option(help="Why this source needs another run.")
    ] = None,
    years: YearsOption = None,
) -> None:
    """Import songs from the newest held dump using the country roster and track rules.

    Use Discogs first for artist country, track and year. MusicBrainz can supply a
    missing answer unless --discogs-only is set. The import writes one country
    version and one run record. With --years, add only songs dated in that range.
    """
    import os

    from songs.common.paths import data_root
    from songs.stage_00_ingest import dump_match

    code = _country(iso3)
    typer.echo(run_records.format_history(run_records.read_run_records(code)))
    label = None
    if discogs is not None:
        old = os.environ.get("SONGS_OLD_DATA_ROOT", "").strip()
        folder = discogs.resolve()
        label = (
            f"{folder.relative_to(Path(old).resolve()).as_posix()}/ in the old data folder"
            if old and folder.is_relative_to(Path(old).resolve())
            else folder.name
        )
    try:
        result = dump_match.import_dump(
            data_root(),
            source,
            code,
            discogs,
            discogs_label=label,
            discogs_only=discogs_only,
            repeat_reason=repeat_reason,
            year_range=_years(years),
            verified_catalog=verified_catalog,
        )
    except FileNotFoundError as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(1) from error
    typer.echo(
        f"wrote {result['path']} ({result['songs_added']} songs added, "
        f"{result['songs']} songs in the country, {result['links']} links)"
    )
    for name, value in result["rejected"].items():
        if value:
            typer.echo(f"not added, {name}: {value}")


@lyrics_app.command("date-held")
def lyrics_date_held(
    iso3: Annotated[str, typer.Argument(help="Country code, three capital letters.")],
    reason: Annotated[
        str | None,
        typer.Option(help="Why the match runs again with the same Discogs folder."),
    ] = None,
    recheck: Annotated[
        bool,
        typer.Option(
            "--recheck",
            help="Look up again each song that has a year of MusicBrainz by artist and title.",
        ),
    ] = False,
    catalog_only: Annotated[
        bool,
        typer.Option(
            "--catalog-only", help="Use only Discogs track and MusicBrainz recording IDs."
        ),
    ] = False,
    linked_master_year: Annotated[
        list[int] | None,
        typer.Option(
            "--linked-master-year",
            help="Use only linked Discogs master dates in these years. Repeat for each year.",
        ),
    ] = None,
    re_release: Annotated[
        bool,
        typer.Option(
            "--re-release",
            help="Give an independent year to re_release rows with a year of 1990 or later.",
        ),
    ] = False,
) -> None:
    """Give a year to the songs of a country that have no year.

    The command looks up each such song with no Discogs link in the Discogs tracks of its
    roster artist, with the title rules of import-dump. A song with no such track takes
    the year of a song with the same artist and title in MusicBrainz, then in the Genius
    dump, then the year that its own source prints, then the year of iTunes. The command
    writes a new folder lyrics/<ISO3>/songs/<run id>/ and one run record with the route
    held_title. It adds no song.

    A song that MusicBrainz has under another artist with the same name gets no year. With
    --recheck, a song that got a MusicBrainz year in an earlier run and gets none now
    loses that year.
    """
    from songs.common.paths import data_root
    from songs.stage_00_ingest import dump_match

    code = _country(iso3)
    try:
        result = dump_match.date_held_songs(
            data_root(),
            code,
            repeat_reason=reason,
            recheck=recheck,
            catalog_only=catalog_only,
            linked_master_years=set(linked_master_year or ()),
            re_release=re_release,
        )
    except (FileNotFoundError, ValueError) as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(1) from error
    if result["path"] is None:
        typer.echo(f"wrote nothing: 0 of {result['songs_attempted']} songs with no year got a year")
    else:
        typer.echo(
            f"wrote {result['path']} ({result['songs_attempted']} songs with no year read, "
            f"{result['songs_dated']} got a year, {result['songs_dated_by_source_year']} of them "
            f"from the year that their source prints, {result['songs']} songs in the country)"
        )
        for name, value in result["songs_dated_by_title"].items():
            typer.echo(f"year from a song of {name} with the same artist and title: {value}")
        typer.echo(f"lost a MusicBrainz year: {result['songs_undated']}")
    for name, value in result["rejected"].items():
        typer.echo(f"no year, {name}: {value}")
    for name, value in result["re_release"].items():
        typer.echo(f"re-release rows, {name}: {value}")


@lyrics_app.command("itunes-years")
def lyrics_itunes_years(
    iso3: Annotated[list[str], typer.Argument(help="Country codes, three capital letters each.")],
    day: Annotated[
        str | None,
        typer.Option(
            "--day", help="Date of the new folder, YYYYMMDD. The default is today in UTC."
        ),
    ] = None,
    confirmed_artists: Annotated[
        int | None,
        typer.Option(
            "--confirmed-artists",
            help="Ask instead for this many artists that can have a confirmed dump credit.",
        ),
    ] = None,
) -> None:
    """Ask iTunes for the songs of each artist that has a song with a title and no year.

    The command sends one request for each artist name, 3.1 seconds apart, and keeps each
    answer in a new raw/itunes/<YYYYMMDD>/. It asks no name twice. It gives no year:
    date-held reads the answers. With --confirmed-artists, it asks for the roster artists
    with the most songs with a catalog link (dump_match.confirmed_artists).
    """
    from datetime import UTC, datetime

    from songs.common.paths import data_root
    from songs.stage_00_ingest import dump_match, year_lookup

    data = data_root()
    codes = [_country(code) for code in iso3]
    try:
        artists = {
            code: dump_match.confirmed_artists(data, code, confirmed_artists)
            if confirmed_artists
            else year_lookup.artists_without_year(data, code)
            for code in codes
        }
        result = year_lookup.fetch_itunes(
            data, artists, day or datetime.now(UTC).strftime("%Y%m%d")
        )
    except (FileExistsError, FileNotFoundError, ValueError) as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(1) from error
    path, stopped = result.pop("path"), result.pop("stopped")
    for name, number in result.items():
        typer.echo(f"{name}: {number}")
    typer.echo(f"wrote {path}" if path else "wrote nothing: no artist name is new")
    if stopped:
        typer.echo(stopped, err=True)
        raise typer.Exit(1)


@lyrics_app.command("collect")
def lyrics_collect(
    source: Annotated[str, typer.Argument(help="Source key of the site, lower case.")],
    iso3: Annotated[str, typer.Argument(help="Country code, three capital letters.")],
    delay: Annotated[
        float, typer.Option(help="Seconds between requests. The command uses 2 or more.")
    ] = 2.0,
    artist_limit: Annotated[
        int | None, typer.Option("--artist-limit", help="Read at most this number of artists.")
    ] = None,
    song_limit: Annotated[
        int | None, typer.Option("--song-limit", help="Read at most this number of songs.")
    ] = None,
    request_limit: Annotated[
        int | None,
        typer.Option(
            "--request-limit", help="Cap requests for Dainutekstai, Old Song Home or Melovy."
        ),
    ] = None,
    auto_resume_429: Annotated[
        bool,
        typer.Option(
            "--auto-resume-429",
            help="On Melovy, retry HTTP 429, timeouts and HTTP 500, 502, 503 or 504 within limits.",
        ),
    ] = False,
    max_resumes: Annotated[
        int | None,
        typer.Option(
            "--max-resumes", min=1, max=6, help="Limit automatic resumes to 1–6. Default 6."
        ),
    ] = None,
    reason: Annotated[
        str | None,
        typer.Option(help="Why the site is collected again. Needed to repeat a complete run."),
    ] = None,
    seed_url: Annotated[
        list[str] | None,
        typer.Option("--seed-url", help="Collect only these song pages. Repeat for each URL."),
    ] = None,
) -> None:
    """Collect the pages of a lyric site into a new folder raw/<source>/<YYYYMMDD>/.

    The command sends requests to the site. It obeys robots.txt, waits between requests
    and writes one run record with the route live. It adds no song to the country: build
    the dump and import it with the two commands that it prints.
    """
    from songs.common.paths import data_root
    from songs.stage_00_ingest import dainutekstai, site_crawl

    code = _country(iso3)
    known = (dainutekstai.SOURCE, *site_crawl.SOURCES)
    if source not in known:
        typer.echo(
            f"error: no collector for {source}; one exists for {', '.join(known)}",
            err=True,
        )
        raise typer.Exit(1)
    typer.echo(run_records.format_history(run_records.read_run_records(code)))
    data = data_root()
    try:
        if source == dainutekstai.SOURCE:
            if auto_resume_429 or max_resumes is not None:
                raise ValueError("automatic resumes are available for melovy only")
            if seed_url:
                raise ValueError("this collector does not accept --seed-url")
            result = dainutekstai.collect(
                data,
                code,
                delay=delay,
                artist_limit=artist_limit,
                song_limit=song_limit,
                request_limit=request_limit,
                reason=reason,
            )
        else:
            result = site_crawl.collect(
                data,
                source,
                code,
                seed_urls=seed_url,
                auto_resume_429=auto_resume_429,
                max_resumes=max_resumes,
                request_limit=request_limit,
                delay=delay,
                artist_limit=artist_limit,
                song_limit=song_limit,
                reason=reason,
            )
    except UnicodeError:
        raise
    except (FileExistsError, ValueError) as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(1) from error
    typer.echo(
        f"{result['state']}: {result['requests_sent']} pages requested, "
        f"{result['songs_written']} songs written"
    )
    for name, number in result["songs_left_out"].items():
        typer.echo(f"left out, {name}: {number}")
    for gap in result["known_gaps"]:
        typer.echo(f"note: {gap}")
    if result["path"] and source == dainutekstai.SOURCE:
        typer.echo(f"wrote {result['path']}. Next:")
        typer.echo(f'uv run songs dumps build {source} "{data / result["path"]}" {result["path"]}')
        typer.echo(f"uv run songs lyrics import-dump {source} {code}")
    elif result["path"]:
        typer.echo(f"wrote {result['path']}. Next:")
        typer.echo(f"uv run songs dumps parse {source} {result['path']}")


@lyrics_app.command("import-scores")
def lyrics_import_scores(
    iso3: Annotated[str, typer.Argument(help="Country code, three capital letters.")],
    old_data: Annotated[
        Path,
        typer.Option(
            "--old-data",
            envvar="SONGS_OLD_DATA_ROOT",
            help="Data folder of the old pipeline. The command only reads it.",
        ),
    ],
) -> None:
    """Import the topic scores of a country from the files of the old pipeline.

    The command writes a new folder lyrics/<ISO3>/scores/<run id>/ in the data folder.
    The scores join the newest songs folder of the country. The command calls no model.
    """
    code = iso3.upper()
    if not run_records.ISO3.fullmatch(code):
        raise typer.BadParameter(f"not a three-letter country code: {iso3}")
    from songs.common.paths import data_root
    from songs.stage_30_topics import old_scores

    result = old_scores.import_scores(old_data, data_root(), code)
    folder = result["path"].relative_to(data_root()).as_posix()
    typer.echo(
        f"wrote {folder}/ ({result['scores']} scores, "
        f"{result['scores_no_song']} with no song, "
        f"{result['scores_text_changed']} with changed text)"
    )


@lyrics_app.command("coverage")
def lyrics_coverage(
    write: Annotated[bool, typer.Option("--write", help="Write the coverage page.")] = False,
) -> None:
    """Print the coverage table for all countries, or write docs/status/coverage.md."""
    if write:
        typer.echo(f"wrote {run_records.write_coverage()}")
    else:
        typer.echo(run_records.render_coverage(run_records.read_run_records()))


@panel_app.command("countries")
def panel_countries(
    allow_missing: Annotated[
        bool,
        typer.Option(
            "--allow-missing", help="Build with empty columns for inputs that are absent."
        ),
    ] = False,
) -> None:
    """Build the country-year panel and write it to a new dated folder in the data folder.

    The folder is clean/countries/<YYYYMMDD>/. It holds countries.parquet and a manifest
    that names every input file.
    """
    # Imported here so that the lyrics commands do not load the data libraries.
    from songs.common.paths import data_root
    from songs.stage_50_analysis import countries_panel

    result = countries_panel.build(data_root(), allow_missing=allow_missing)
    typer.echo(f"wrote {result['path']} ({result['rows']} rows)")
    typer.echo(f"wrote {result['manifest']}")
    if result["absent_inputs"]:
        typer.echo(f"absent inputs, their columns are empty: {result['absent_inputs']}")
    for table, codes in result["codes_outside_registry"].items():
        typer.echo(f"{table}: codes outside the registry, left out: {codes}")


@analysis_app.command("release")
def analysis_release() -> None:
    """Build the analysis release and write it to a new dated folder in the data folder.

    The folder is analysis/<YYYYMMDD>/. It holds country_year.parquet, songs.parquet and a
    manifest that names every input folder and counts the songs in, out and left out.
    """
    # Imported here so that the lyrics commands do not load the data libraries.
    from songs.common.paths import data_root
    from songs.stage_50_analysis import release

    result = release.build(data_root())
    typer.echo(f"wrote {result['folder']}")
    for name, number in result["counts"].items():
        typer.echo(f"{name}: {number}")


# Group of figures: the module of songs.stage_50_analysis that draws it.
FIGURE_GROUPS = {
    "counts": "count_figures",
    "core-gap": "core_gap_figures",
    "trends": "topic_trend_figures",
    "correlations": "topic_correlation_figures",
    "topic-gdp": "topic_gdp_figures",
    "gdp-cross-section": "gdp_cross_section_figures",
    "gdp-panel": "gdp_panel_figures",
    "year-effects": "year_effect_figures",
}


@figures_app.command("draw")
def figures_draw(
    group: Annotated[
        str, typer.Argument(help=f"One of: {', '.join(FIGURE_GROUPS)}. The default draws all.")
    ] = "all",
) -> None:
    """Write the figures of a group to exhibits/figures/, from the newest analysis release."""
    # Imported here so that the lyrics commands do not load the data libraries.
    from importlib import import_module

    from songs.common.paths import data_root

    if group != "all" and group not in FIGURE_GROUPS:
        raise typer.BadParameter(f"group must be all or one of: {', '.join(FIGURE_GROUPS)}")
    folder = resolve_project_root() / "exhibits" / "figures"
    for name in FIGURE_GROUPS if group == "all" else [group]:
        module = import_module(f"songs.stage_50_analysis.{FIGURE_GROUPS[name]}")
        for report in module.build(data_root(), folder):
            typer.echo(
                f"{name}: wrote {report['figure']}: {report['countries_in']} countries in, "
                f"{report['countries_out']} out, {report['songs']} songs "
                f"({report['songs_by_exception']} by exception)"
            )
            for reason, codes in report["left_out"].items():
                typer.echo(f"  left out, {reason}: {len(codes)} {' '.join(codes)}")


@figures_app.command("validation")
def figures_validation() -> None:
    """Write the exhibits of the validation presentation to exhibits/ and list them.

    The command reads the newest analysis release. It skips a figure whose measure the
    release does not have, and it adds a row to exhibits/exhibits.csv for each new exhibit.
    """
    from songs.common import exhibits
    from songs.common.paths import data_root
    from songs.stage_50_analysis import validation_figures

    root = resolve_project_root()
    reports = validation_figures.build(data_root(), root / "exhibits")
    for report in reports:
        if "skipped" in report:
            typer.echo(f"skipped {report['figure']}: {report['skipped']}")
            continue
        typer.echo(
            f"wrote {report['file']}: {report['countries_out']} countries, {report['songs']} "
            f"songs ({report['songs_by_exception']} by exception)"
        )
        for reason, codes in report["left_out"].items():
            typer.echo(f"  left out, {reason}: {len(codes)} {' '.join(codes)}")
    rows = [
        {
            "file": report["file"],
            "command": validation_figures.COMMAND,
            "document": validation_figures.DOCUMENT,
        }
        for report in reports
        if "file" in report
    ]
    typer.echo(f"added {exhibits.add_exhibits(rows, root)} rows to {exhibits.EXHIBITS_FILE}")


@figures_app.command("to-presentation")
def figures_to_presentation() -> None:
    """Copy the figures and tables of the presentations to overleaf/00_resources/."""
    from songs.common import exhibits

    resources = resolve_project_root() / "overleaf" / "00_resources"
    if not resources.is_dir():
        raise typer.BadParameter(f"{resources} is not a folder; clone the Overleaf project first")
    for path in exhibits.copy_to_presentation(resources / "figures"):
        typer.echo(f"copied {path}")


def _bucket():
    """Return the storage module, a gcloud transport and the bucket name."""
    # Imported here so that the other commands do not load the data libraries.
    from songs.common import storage
    from songs.common.config import load_config

    return storage, storage.GcloudTransport(), load_config().require("gcs_bucket")


@data_app.command("upload")
def data_upload(folder: FolderArgument) -> None:
    """Copy one complete version folder to the bucket, create-only, with the manifest last.

    The command prints one line for each object: name, bytes, generation.
    """
    from songs.common.paths import data_root

    storage, transport, bucket = _bucket()
    try:
        storage.upload_folder(transport, bucket, data_root(), folder, echo=typer.echo)
    except storage.StorageError as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(1) from error


@data_app.command("download")
def data_download(folder: FolderArgument) -> None:
    """Copy one complete version folder from the bucket to the data folder, manifest last."""
    from songs.common.paths import data_root

    storage, transport, bucket = _bucket()
    try:
        storage.download_folder(transport, bucket, data_root(), folder, echo=typer.echo)
    except storage.StorageError as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(1) from error


@data_app.command("check")
def data_check(folder: FolderArgument) -> None:
    """Check a folder in the bucket against its manifest, from the listing only."""
    storage, transport, bucket = _bucket()
    try:
        problems = storage.check_folder(transport, bucket, folder)
    except storage.StorageError as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(1) from error
    for problem in problems:
        typer.echo(problem)
    if problems:
        raise typer.Exit(1)
    typer.echo(f"{storage.version_folder(folder)}: every object matches the manifest")


@dumps_app.command("build")
def dumps_build(
    source: Annotated[str, typer.Argument(help="Source key, lower case.")],
    folder: Annotated[
        Path, typer.Argument(help="Folder of the old dump. The command only reads it.")
    ],
    raw_input: Annotated[
        str,
        typer.Argument(help="raw/<source>/<YYYYMMDD>/ relative to the data folder."),
    ],
    family: Annotated[
        str | None,
        typer.Option(help="Format family. The command detects the family when this is omitted."),
    ] = None,
    day: Annotated[
        str | None,
        typer.Option(help="Build date as YYYYMMDD. The default is today, in UTC."),
    ] = None,
    extend: Annotated[bool, typer.Option(help="Keep songs from the previous clean dump.")] = False,
    incomplete: Annotated[
        bool,
        typer.Option("--incomplete", help="Mark the crawl as incomplete in the manifest."),
    ] = False,
) -> None:
    """Read one old dump and write clean/dumps/<source>/<YYYYMMDD>/.

    The date of the folder is the date of the build. The command reads the folder you name.
    It does not choose a snapshot.
    """
    from songs.common.paths import data_root
    from songs.stage_00_ingest.dumps import DumpError, build_dump

    try:
        result = build_dump(
            source,
            folder,
            raw_input,
            data_root(),
            family=family,
            day=day,
            incomplete=incomplete,
            extend=extend,
        )
    except DumpError as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(1) from error
    if result["skipped"]:
        typer.echo(f"skipped {result['source']}: {result['reason']}")
        return
    typer.echo(
        f"wrote {result['path']} ({result['songs_out']} songs, "
        f"{result['rows_out']} song credit rows, {result['artists_out']} artists, "
        f"family {result['family']})"
    )
    for reason, count in result["dropped"].items():
        typer.echo(f"dropped {reason}: {count}")
    if result["credits_not_performer"]:
        typer.echo(f"credits left out, not a performer: {result['credits_not_performer']}")
    if result["incomplete"]:
        typer.echo("note: the crawl is incomplete")


@dumps_app.command("parse")
def dumps_parse(
    source: Annotated[str, typer.Argument(help="Source key, lower case.")],
    raw_input: Annotated[
        str,
        typer.Argument(help="raw/<source>/<YYYYMMDD>/ of the saved pages, relative to the data."),
    ],
    day: Annotated[
        str | None,
        typer.Option(
            "--day", help="Date of the new folder, YYYYMMDD. The default is today in UTC."
        ),
    ] = None,
    also: Annotated[
        list[str] | None, typer.Option("--also", help="Read another packed folder of this source.")
    ] = None,
) -> None:
    """Read the saved pages of a site into a lyric table in a new raw/<source>/<YYYYMMDD>/.

    `songs dumps build` reads the new folder. The command only reads the pages folder.
    """
    from songs.common.paths import data_root
    from songs.stage_00_ingest import open_datasets, site_pages

    data = data_root()
    try:
        if source in open_datasets.SOURCES:
            result = open_datasets.parse_dataset(data, source, raw_input, day=day)
        else:
            result = site_pages.parse_folder(data, source, raw_input, day=day, also=also or ())
    except (FileExistsError, ValueError) as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(1) from error
    path = result.pop("path")
    for name, number in result.items():
        typer.echo(f"{name}: {number}")
    typer.echo(f"wrote {path}. Next:")
    typer.echo(f'uv run songs dumps build {source} "{data / path}" {path}')


@dumps_app.command("match")
def dumps_match(
    source: Annotated[str, typer.Argument(help="Source key of the dump, lower case.")],
    iso3: Annotated[str, typer.Argument(help="Country code, three capital letters.")],
    discogs: Annotated[
        Path | None,
        typer.Option(
            help="Folder of Discogs tables. The default is the newest clean/catalog/discogs/."
        ),
    ] = None,
) -> None:
    """Compare the newest dump of a source with the newest songs folder of a country.

    The command only reads. It prints the count of each class, the songs left out with
    their reasons, and up to 10 artist and title pairs of each new class. With
    --discogs, it also prints the count of each Discogs class, up to 10 exact and loose
    matches, and every close match. No lyric text.
    """
    from songs.common.paths import (
        data_relative,
        data_root,
        latest_clean_catalog_dir,
        latest_clean_dump_dir,
        latest_country_songs_dir,
    )
    from songs.stage_00_ingest.dump_match import DISCOGS_CLASSES, match_discogs, match_dump

    code = _country(iso3)
    data = data_root()
    dump, country = latest_clean_dump_dir(data, source), latest_country_songs_dir(data, code)
    if dump is None or country is None:
        typer.echo(f"error: no dump of {source} or no songs folder of {code}", err=True)
        raise typer.Exit(1)
    result = match_dump(dump, country)
    typer.echo(f"dump {data_relative(data, dump)} against {data_relative(data, country)}")
    typer.echo(f"credit rows in: {result['credit_rows_in']}")
    typer.echo(f"songs in: {result['songs_in']}, songs out: {result['songs_out']}")
    for name, number in result["counts"].items():
        typer.echo(f"  {name}: {number}")
    for name, number in result["left_out"].items():
        typer.echo(f"left out, {name}: {number}")
    typer.echo(
        f"roster_new with more than one roster artist: {result['roster_new_more_than_one_artist']}"
    )
    typer.echo(f"matched by the lead of a featuring credit: {result['matched_by_split']}")
    for name, pairs in result["examples"].items():
        typer.echo(f"examples of {name}:")
        for artist, title in pairs:
            typer.echo(f"  {artist} - {title}")
    discogs = discogs or latest_clean_catalog_dir(data, "discogs")
    if discogs is None:
        return
    found = match_discogs(result["songs"], country, discogs, code)
    typer.echo(f"roster_new songs looked up in Discogs: {len(found)}")
    for name in DISCOGS_CLASSES:
        typer.echo(f"  {name}: {sum(row['discogs_class'] == name for row in found)}")
    songs = {song["source_song_id"]: song for song in result["songs"]}
    for name, limit in (("exact", 10), ("loose", 10), ("close", None)):
        typer.echo(f"Discogs matches, {name} (artist | dump title | Discogs title | release):")
        for row in [row for row in found if row["discogs_class"] == name][:limit]:
            song = songs[row["source_song_id"]]
            typer.echo(
                f"  {song['artist_name']} | {song['song_name']} | {row['discogs_title']} | "
                f"{row['discogs_release_id']}"
            )


CountriesArgument = Annotated[
    list[str], typer.Argument(help="Country codes, three capital letters each.")
]


def _years(text: str | None) -> tuple[int, int] | None:
    """Return the first and the last year of `1960-1969` or `1965`, or None for no option."""
    if text is None:
        return None
    import re

    found = re.fullmatch(r"(\d{4})(?:-(\d{4}))?", text.strip())
    first, last = (int(found[1]), int(found[2] or found[1])) if found else (1, 0)
    if first > last:
        raise typer.BadParameter(f"--years is a year or a range such as 1960-1969, got {text!r}")
    return first, last


def _in_years(by_year: dict[int, int], years: tuple[int, int]) -> int:
    return sum(number for year, number in by_year.items() if years[0] <= year <= years[1])


def _decades(counts: dict[int, int]) -> str:
    return ", ".join(f"{decade}s: {number}" for decade, number in counts.items()) or "none"


@data_app.command("pull")
def data_pull(
    countries: CountriesArgument,
    no_catalog: Annotated[
        bool,
        typer.Option("--no-catalog", help="Leave out the Discogs catalog (17 GB, about 2 hours)."),
    ] = False,
) -> None:
    """Download the newest folders that a campaign for the countries needs.

    For each country: its songs, its scores and the dump of each of its sources. Then
    the Discogs catalog. A folder that is complete on this disk is not downloaded again.
    """
    from songs.common.paths import data_root
    from songs.stage_00_ingest.campaign_run import pull_parents

    parents = pull_parents([_country(code) for code in countries], catalog=not no_catalog)
    storage, transport, bucket = _bucket()
    try:
        done = storage.pull_newest(transport, bucket, data_root(), parents)
    except storage.StorageError as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(1) from error
    for parent, (outcome, folder) in done.items():
        typer.echo(f"{folder or parent}: {outcome}")


@data_app.command("sync")
def data_sync(
    write: Annotated[
        bool, typer.Option("--write", help="Upload. Without it, the command only prints.")
    ] = False,
) -> None:
    """Print a Markdown report of the complete local folders that the bucket lacks.

    With --write, the command uploads them, inputs first. A songs folder goes only when
    its run record is in countries/<ISO3>/runs/ and the country has no open campaign.
    The report also names each derived folder that is stale. The command builds nothing.
    """
    from songs.common import sync
    from songs.common.paths import data_root

    storage, transport, bucket = _bucket()
    try:
        result = sync.sync(transport, bucket, data_root(), write=write)
    except storage.StorageError as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(1) from error
    typer.echo(sync.report(data_root(), result, write=write))
    if result["missing_inputs"]:
        raise typer.Exit(1)


@lyrics_app.command("publish")
def lyrics_publish(countries: CountriesArgument) -> None:
    """Upload the songs folders of the countries that the bucket lacks, with their inputs.

    The inputs of a folder go first. Each uploaded folder is checked against its manifest.
    A folder is not uploaded when one of its inputs is a version folder that is neither on
    this disk nor in the bucket; the command then exits with 1 after the other uploads.
    """
    from songs.common.paths import data_root

    parents = [f"lyrics/{_country(code)}/songs/" for code in countries]
    storage, transport, bucket = _bucket()
    try:
        result = storage.publish(transport, bucket, data_root(), parents)
    except storage.StorageError as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(1) from error
    for folder in result["uploaded"]:
        typer.echo(f"uploaded: {folder}")
    for folder in result["present"]:
        typer.echo(f"in the bucket already: {folder}")
    for folder, name in result["old_inputs"]:
        typer.echo(f"note: {folder} has the input {name} from the old data folder")
    for folder, name in result["missing_inputs"]:
        typer.echo(f"problem: {folder} names the input {name}; it is not in the bucket")
    for folder in result["skipped"]:
        suffix = " (local scoring only)" if folder in result.get("local_only", ()) else ""
        typer.echo(f"not uploaded: {folder}{suffix}")
    typer.echo(
        f"{len(result['uploaded'])} uploaded, {len(result['present'])} in the bucket already, "
        f"{len(result['skipped'])} not uploaded"
    )
    if result["skipped"]:
        raise typer.Exit(1)


@lyrics_app.command("audit")
def lyrics_audit() -> None:
    """Compare the run records with the songs folders of the bucket. It takes about 3 minutes.

    The command prints each run record with no complete songs folder in the bucket, and
    each complete songs folder with no run record. It exits with 1 when it finds one.
    """
    from songs.stage_00_ingest.campaign_run import expected_songs_folders

    storage, transport, bucket = _bucket()
    expected = expected_songs_folders(run_records.read_run_records())
    try:
        result = storage.audit_songs(transport, bucket, expected)
    except storage.StorageError as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(1) from error
    for code, run_id in result["not_in_bucket"]:
        typer.echo(f"record with no folder in the bucket: lyrics/{code}/songs/{run_id}/")
    for code, run_id in result["no_record"]:
        typer.echo(f"folder in the bucket with no record: lyrics/{code}/songs/{run_id}/")
    typer.echo(
        f"{len(expected)} records, {len(result['not_in_bucket'])} with no folder, "
        f"{len(result['no_record'])} folders with no record"
    )
    if result["not_in_bucket"] or result["no_record"]:
        raise typer.Exit(1)


@lyrics_app.command("survey")
def lyrics_survey(countries: CountriesArgument, years: YearsOption = None) -> None:
    """Estimate what an import of each dump on this disk adds to each country. Read-only.

    One line for each country and source: the songs that the import would add, the
    seconds, and the songs by decade. Then one total line.
    """
    from songs.common.paths import data_root
    from songs.stage_00_ingest import dump_match

    span = _years(years)
    total = inside = 0
    for code in [_country(code) for code in countries]:
        sources = [source.id for source in lyric_sources.sources_for(code)]
        try:
            rows = dump_match.survey(data_root(), code, sources)
        except FileNotFoundError as error:
            typer.echo(f"error: {error}", err=True)
            raise typer.Exit(1) from error
        for row in rows:
            if row["dump"] is None:
                typer.echo(f"{code} {row['source']}: no dump on this disk")
                continue
            total += row["would_add"]
            line = (
                f"{code} {row['source']}: would add {row['would_add']} of {row['songs_in']} songs, "
                f"{row['seconds']} s; {_decades(dump_match.by_decade(row['by_year']))}; "
                f"no year: {row['no_year']}"
            )
            if row.get("would_add_by_confirmed_credit") is not None:
                line += (
                    f"; confirmed credit: {row['would_add_by_confirmed_credit']}, with no year "
                    f"{row['rejected'][dump_match.CONFIRMED_NO_YEAR]}"
                )
            if span:
                inside += _in_years(row["by_year"], span)
                line += f"; {span[0]}-{span[1]}: {_in_years(row['by_year'], span)}"
            typer.echo(line)
    # A song can be in two dumps, so the total is an upper limit.
    typer.echo(
        f"total: would add up to {total} songs"
        + (f", {inside} in {span[0]}-{span[1]}" if span else "")
    )


@lyrics_app.command("gaps")
def lyrics_gaps(
    iso3: Annotated[str, typer.Argument(help="Country code, three capital letters.")],
    years: YearsOption = None,
) -> None:
    """Show, by decade, the songs that a country holds and the Discogs tracks that it lacks.

    A wanted track is a track of a roster artist with a Discogs id that has no song in
    the country. Read-only.
    """
    from songs.common.paths import data_root
    from songs.stage_00_ingest import dump_match

    code, span = _country(iso3), _years(years)
    try:
        result = dump_match.gaps(data_root(), code)
    except FileNotFoundError as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(1) from error
    held = dump_match.by_decade(result["held_by_year"])
    wanted = dump_match.by_decade(result["wanted_by_year"])
    typer.echo(f"{code} {result['songs_folder']}")
    typer.echo("decade\tsongs held\ttracks wanted")
    for decade in sorted(set(held) | set(wanted)):
        typer.echo(f"{decade}s\t{held.get(decade, 0)}\t{wanted.get(decade, 0)}")
    typer.echo(f"no year\t{result['held_no_year']}\t{result['wanted_no_year']}")
    typer.echo(f"total\t{result['songs']}\t{result['wanted']}")
    if span:
        typer.echo(
            f"{span[0]}-{span[1]}\t{_in_years(result['held_by_year'], span)}"
            f"\t{_in_years(result['wanted_by_year'], span)}"
        )
    typer.echo(
        f"artists with no Discogs id: {result['artists_no_discogs_id']} of {result['artists']}"
    )


@lyrics_app.command("catalog-agreement")
def lyrics_catalog_agreement(day: str) -> None:
    """Compare catalog countries and years against a dated analysis release."""
    from songs.common import paths
    from songs.stage_00_ingest import catalog_comparison

    data = paths.data_root()
    tables = catalog_comparison.agreement(data, paths.analysis_dir(data, day))
    for name, columns in [
        ("countries", "country pairs agree conflict"),
        ("conflicts", "artist discogs_id discogs_country musicbrainz_country eligible_songs"),
        ("years", "country discogs_years paired exact within_one"),
    ]:
        typer.echo("\t".join(columns.split()))
        for row in tables[name]:
            typer.echo("\t".join(str(v or 0) for v in row))


@lyrics_app.command("roster-check")
def lyrics_roster_check(
    write: Annotated[
        bool, typer.Option("--write", help="Write the table. Without it, the command only prints.")
    ] = False,
) -> None:
    """Mark the roster artists of every country that belong to another country.

    The rule reads the Discogs profile and the release countries of each roster artist
    with a Discogs id. It takes about 10 minutes. With --write, the command writes
    clean/quality/artist_country/<YYYYMMDD>/ in the data folder.
    """
    from songs.common.paths import data_root
    from songs.stage_10_clean import artist_country

    try:
        result = artist_country.check_rosters(data_root(), write=write)
    except (FileNotFoundError, FileExistsError) as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(1) from error
    counts = result["counts"]
    typer.echo(f"countries: {counts['countries']}")
    typer.echo(f"roster artists in: {counts['artists_in']}")
    typer.echo(f"with a Discogs id (rows out): {counts['artists_with_discogs_id']}")
    typer.echo(f"checked from MusicBrainz: {counts['artists_checked_from_musicbrainz']}")
    typer.echo(f"unresolved MusicBrainz area: {counts['unresolved_musicbrainz_area']}")
    typer.echo(f"left out, no catalog id: {counts['left_out_no_catalog_id']}")
    typer.echo(
        f"other_country: {counts['other_country_artists']} artists, "
        f"{counts['other_country_artists_with_songs']} of them with songs"
    )
    share = 100 * counts["other_country_songs"] / max(counts["songs_in"], 1)
    typer.echo(
        f"songs of those artists: {counts['other_country_songs']} of {counts['songs_in']} "
        f"({share:.2f}%)"
    )
    typer.echo("country	songs of those artists	songs	share")
    by_share = sorted(result["by_country"].items(), key=lambda item: -item[1][0] / item[1][1])
    for code, (other, songs) in by_share[:15]:
        typer.echo(f"{code}	{other}	{songs}	{100 * other / songs:.1f}%")
    typer.echo(f"wrote {result['folder']}" if write else "dry run: nothing written")


@lyrics_app.command("copy-check")
def lyrics_copy_check(
    write: Annotated[
        bool, typer.Option("--write", help="Write the table. Without it, the command only prints.")
    ] = False,
) -> None:
    """Mark the songs of every country whose text is a copy of another song.

    The rule compares the letters and digits of each text. It takes about 25 minutes.
    With --write, the command writes clean/quality/text_copies/<YYYYMMDD>/ in the data folder.
    """
    from songs.common.paths import data_root
    from songs.common.schemas import SAME_ARTIST_LINES, SAME_ARTIST_START, SAME_TEXT
    from songs.stage_10_clean import text_copies

    try:
        result = text_copies.check_copies(data_root(), write=write)
    except FileExistsError as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(1) from error
    counts = result["counts"]
    typer.echo(f"countries: {counts['countries']}")
    typer.echo(f"songs in: {counts['songs_in']}, campaign songs: {counts['campaign_songs']}")
    typer.echo(f"left out, text with no key: {counts['songs_no_key']}")
    typer.echo(f"copies (rows out): {counts['copies']}")
    for reason in (SAME_TEXT, SAME_ARTIST_START, SAME_ARTIST_LINES):
        typer.echo(f"  {reason}: {counts[reason]}")
    typer.echo(f"  campaign songs: {counts['campaign_copies']}")
    typer.echo(f"  older songs: {counts['copies'] - counts['campaign_copies']}")
    typer.echo("country	copies	songs	share of songs")
    by_share = sorted(result["by_country"].items(), key=lambda item: -item[1][0] / item[1][1])
    for code, (copies, songs) in by_share[:15]:
        typer.echo(f"{code}	{copies}	{songs}	{100 * copies / songs:.1f}%")
    typer.echo(f"wrote {result['folder']}" if write else "dry run: nothing written")


@lyrics_app.command("drop-copies")
def lyrics_drop_copies(
    countries: Annotated[list[str], typer.Argument(help="Country codes, three capital letters.")],
    write: Annotated[
        bool,
        typer.Option("--write", help="Write the folders. Without it, the command only prints."),
    ] = False,
    reason: Annotated[
        str | None, typer.Option(help="Why the run repeats with the same table of copies.")
    ] = None,
) -> None:
    """Write a songs folder of each country without the text copies of a linked song.

    A copy stays when its kept song has no Discogs link, or when only the copy has a score.
    The earlier folders keep every row. Run `songs lyrics copy-check --write` first.
    """
    from songs.common.paths import data_root
    from songs.stage_10_clean import text_copies

    typer.echo("country	songs	copies	dropped	stay: " + ", ".join(text_copies.STAYS))
    for code in map(_country, countries):
        try:
            found = text_copies.drop_copies(data_root(), code, write=write, repeat_reason=reason)
        except (FileNotFoundError, ValueError) as error:
            typer.echo(f"error: {error}", err=True)
            raise typer.Exit(1) from error
        stays = ", ".join(str(found["stays"][name]) for name in text_copies.STAYS)
        typer.echo(
            f"{code}	{found['songs']}	{found['copies']}	{found['dropped']}	{stays}"
        )
        if found["path"] is not None:
            typer.echo(f"wrote {found['path']}")
    if not write:
        typer.echo("dry run: nothing written")


@lyrics_app.command("drop-confirmed")
def lyrics_drop_confirmed(
    countries: Annotated[list[str], typer.Argument(help="Country codes, three capital letters.")],
    day: Annotated[str, typer.Option(help="Day of the import runs, YYYYMMDD.")],
    write: Annotated[
        bool,
        typer.Option("--write", help="Write the folders. Without it, the command only prints."),
    ] = False,
) -> None:
    """Write a songs folder of each country without the confirmed-credit songs of the runs
    of one day that are a version or an unreleased take (dump_match.drop_confirmed).
    """
    from songs.common.paths import data_root
    from songs.stage_00_ingest import dump_match

    typer.echo("country	songs	confirmed	dropped")
    for code in map(_country, countries):
        try:
            found = dump_match.drop_confirmed(data_root(), code, day, write=write)
        except (FileNotFoundError, ValueError) as error:
            typer.echo(f"error: {error}", err=True)
            raise typer.Exit(1) from error
        typer.echo(f"{code}	{found['songs']}	{found['confirmed']}	{found['dropped']}")
        if found["path"] is not None:
            typer.echo(f"wrote {found['path']}")
    if not write:
        typer.echo("dry run: nothing written")


@lyrics_app.command("credit-check")
def lyrics_credit_check(
    write: Annotated[
        bool, typer.Option("--write", help="Write the table. Without it, the command only prints.")
    ] = False,
) -> None:
    """Mark the campaign songs of every country whose dump credit does not name their artist.

    With --write, the command writes clean/quality/uncredited_songs/<YYYYMMDD>/ in the data
    folder.
    """
    from songs.common.paths import data_root
    from songs.stage_10_clean import uncredited_songs

    try:
        result = uncredited_songs.check_credits(data_root(), write=write)
    except FileExistsError as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(1) from error
    counts = result["counts"]
    typer.echo(f"countries: {counts['countries']}, campaign songs: {counts['campaign_songs']}")
    typer.echo(f"left out, not in the newest dump: {counts['not_in_dump']}")
    typer.echo(f"credited: {counts['credited']}, by a split name: {counts['credited_by_split']}")
    typer.echo(f"credited by another name of the artist: {counts['credited_by_variant']}")
    typer.echo(f"uncredited (rows out): {counts['uncredited']}")
    for reason in uncredited_songs.REASONS:
        typer.echo(f"  {reason}: {counts[reason]}")
    typer.echo("country\tuncredited\tcampaign songs\t" + "\t".join(uncredited_songs.REASONS))
    rows = [
        (code, [one.get(reason, 0) for reason in uncredited_songs.REASONS], one["campaign_songs"])
        for code, one in result["by_country"].items()
    ]
    for code, found, campaign in sorted(rows, key=lambda row: -sum(row[1]))[:15]:
        typer.echo("\t".join(map(str, (code, sum(found), campaign, *found))))
    typer.echo(f"wrote {result['folder']}" if write else "dry run: nothing written")


@campaign_app.command("run")
def campaign_run_command(
    countries: CountriesArgument,
    goal: Annotated[str, typer.Option(help="What the campaign must reach, in one sentence.")],
    min_songs: Annotated[
        int,
        typer.Option(
            "--min-songs",
            help="Open no campaign when the estimates of all dumps of the country sum to "
            "fewer songs. The sum is an upper limit: two dumps can hold the same song.",
        ),
    ] = 25,
    years: YearsOption = None,
) -> None:
    """Run a campaign on the dumps of this disk for each country, one after the other.

    For each country: estimate each dump. When the dumps together would add --min-songs
    songs or more, import every dump that adds a song, and print the report. The campaign
    stays open. --years goes to the goal and the report;
    it does not limit the import. A country that fails does not stop the others.
    """
    from songs.common.paths import data_root
    from songs.stage_00_ingest import campaign_run

    span = _years(years)
    if span:
        goal = f"{goal} (years {span[0]}-{span[1]})"
    failed = []
    for code in [_country(code) for code in countries]:
        try:
            result = campaign_run.run_country(data_root(), code, goal=goal, min_songs=min_songs)
        except Exception as error:
            # One country that fails must not stop the others; the exit code reports it.
            failed.append(code)
            typer.echo(f"error: {code}: {type(error).__name__}: {error}", err=True)
            result = getattr(error, "ladder", None)
        if result is None:
            continue
        typer.echo(
            f"{code}: campaign {result['campaign_id'] or 'not opened'}, "
            f"songs {result['songs_before']} -> {result['songs_after']}"
        )
        for row in result["imported"]:
            typer.echo(
                f"  imported {row['source']}: {row['songs_added']} songs, "
                f"{row['seconds']} s, {row['folder']}"
            )
        absent = sum(row["would_add"] is None for row in result["skipped"])
        for row in result["skipped"]:
            if row["would_add"] is not None:
                typer.echo(
                    f"  skipped {row['source']}: {row['reason']} (would add {row['would_add']})"
                )
        if absent:
            typer.echo(f"  sources with no dump on this disk: {absent}")
        if result["campaign_id"]:
            typer.echo(campaign_run.report(data_root(), code, result["campaign_id"], years=span))
    if failed:
        typer.echo(f"failed: {', '.join(failed)}", err=True)
        raise typer.Exit(1)


@campaign_app.command("report")
def campaign_report(
    iso3: Annotated[str, typer.Argument(help="Country code, three capital letters.")],
    campaign: Annotated[
        str | None, typer.Option(help="Campaign id. The default is the newest campaign.")
    ] = None,
    years: YearsOption = None,
) -> None:
    """Print the report of a campaign of a country as Markdown, built from its records."""
    from songs.common.paths import data_root
    from songs.stage_00_ingest import campaign_run

    try:
        text = campaign_run.report(data_root(), _country(iso3), campaign, years=_years(years))
    except (FileNotFoundError, ValueError) as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(1) from error
    typer.echo(text)


@score_app.command("prepare")
def score_prepare(
    countries: Annotated[list[str], typer.Argument(help="Country codes, three letters each.")],
    max_requests: Annotated[
        int, typer.Option(help="Most requests in the batch. The other songs wait.")
    ] = 1_000,
    max_runs: Annotated[
        int,
        typer.Option(help="Most runs to write. Each run has at most --max-requests requests."),
    ] = 1,
    decade: Annotated[
        list[str] | None,
        typer.Option(help="Take only the songs of this decade, such as 1980s. Repeat for more."),
    ] = None,
    years_file: Annotated[
        Path | None,
        typer.Option(
            help="A CSV file with the columns iso3 and year, and the column take (the most "
            "songs of that year; empty for all). A country that it names takes only the "
            "songs of those years; the other countries keep all their years."
        ),
    ] = None,
) -> None:
    """Write the batch file of the eligible songs that have no current score. Sends nothing."""
    import csv

    from songs.common.paths import data_root
    from songs.stage_30_topics import scoring_run

    years: dict[str, dict[int, int | None]] = {}
    if years_file is not None:
        with years_file.open(encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                take = row.get("take") or None
                years.setdefault(row["iso3"].upper(), {})[int(row["year"])] = take and int(take)
    plan = scoring_run.prepare(
        data_root(),
        countries,
        max_requests,
        max_runs=max_runs,
        decades=decade,
        years=years or None,
    )
    plans = [plan, *plan["more_runs"]]
    for code, counts in plan["countries"].items():
        later = sum(other["countries"][code]["songs_to_score"] for other in plans[1:])
        counts = counts | {
            "requests": sum(found["countries"][code]["requests"] for found in plans),
            "songs_to_score": counts["songs_to_score"] + later,
            "left_for_next_run": counts["left_for_next_run"] - later,
        }
        typer.echo(
            f"{code}: "
            + ", ".join(f"{key} {value}" for key, value in counts.items() if isinstance(value, int))
        )
    for folder in plan["reused_written"]:
        typer.echo(f"wrote {folder} with the reused scores")
    if not plan["requests"]:
        typer.echo("nothing to score; no run was written")
        return
    for found in plans:
        estimate = found["estimate"]
        typer.echo(
            f"run {found['run_id']}: {found['requests']} requests, about {estimate['usd']} USD "
            f"({estimate['input_tokens']} input and {estimate['output_tokens']} output tokens)"
        )


@score_app.command("status")
def score_status(
    countries: Annotated[
        list[str] | None, typer.Argument(help="Country codes. All countries when absent.")
    ] = None,
    write: Annotated[
        bool, typer.Option("--write", help="Write docs/status/scoring.md for all countries.")
    ] = False,
) -> None:
    """Show how many eligible songs of each country have a current score. Sends nothing."""
    from songs.common.paths import data_root
    from songs.stage_30_topics import scoring_run

    if write and countries:
        typer.echo("error: --write takes all countries; give no country codes", err=True)
        raise typer.Exit(1)
    if write:
        typer.echo(f"wrote {scoring_run.write_status(data_root())}")
        return
    typer.echo(scoring_run.render_status(scoring_run.status(data_root(), countries)))


@score_app.command("agreement")
def score_agreement(
    write: Annotated[
        bool, typer.Option("--write", help="Write docs/status/prompt_agreement.md.")
    ] = False,
) -> None:
    """Compare the current scores with the scores of other prompts on the same requests."""
    from songs.common.paths import data_root
    from songs.stage_30_topics import prompt_agreement

    if write:
        typer.echo(f"wrote {prompt_agreement.write_agreement(data_root())}")
        return
    typer.echo(prompt_agreement.render_agreement(prompt_agreement.agreement(data_root())))


@score_app.command("submit")
def score_submit(
    run_id: Annotated[str, typer.Argument(help="Run id that `songs score prepare` printed.")],
    max_usd: Annotated[float, typer.Option(help="Stop when the estimate is above this.")],
) -> None:
    """Upload the batch file of a prepared run and start the batch. This costs money."""
    from songs.common.paths import data_root
    from songs.stage_30_topics import scoring_run

    plan = scoring_run.read_plan(data_root(), run_id)
    typer.echo(f"run {run_id}: {plan['requests']} requests, about {plan['estimate']['usd']} USD")
    if typer.prompt("Type the run id to send the batch", default="").strip() != run_id:
        typer.echo(f"The text typed is not {run_id}. Nothing was sent.", err=True)
        raise typer.Exit(1)
    batch = scoring_run.submit(data_root(), run_id, max_usd)
    typer.echo(f"started batch {batch['batch_id']}")


@score_app.command("collect")
def score_collect(
    run_id: Annotated[str, typer.Argument(help="Run id of a submitted run.")],
) -> None:
    """Read the answers of a submitted run and write one scores folder for each country."""
    from songs.common.paths import data_root
    from songs.stage_30_topics import scoring_run

    result = scoring_run.collect(data_root(), run_id)
    typer.echo(f"batch {result['status']}")
    for folder in result["written"]:
        typer.echo(f"wrote {folder}")
    for code, counts in result.get("counts", {}).items():
        typer.echo(f"{code}: " + ", ".join(f"{key} {value}" for key, value in counts.items()))
