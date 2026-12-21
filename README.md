# research-songs

A research dataset of song lyrics by country, scored on topics, built for one economics paper. Code, tests, run records and documentation live here. Data and the paper do not: data stays in local and cloud storage, and no lyric text is ever committed.

> Work in progress. Nothing here is a finding until it appears in the paper.

## The question

What do popular songs talk about, how does that differ across countries, and how does it change as countries grow richer, more democratic and demographically different? The project measures the topics of songs from many countries over several decades and relates them to economic and social outcomes.

## How the data is built

```mermaid
flowchart LR
  classDef store fill:#fff3cd,stroke:#b8860b,color:#1b1b1b
  classDef step fill:#d4edda,stroke:#2e7d32,color:#1b1b1b

  A["Artists by country<br/>(catalog of artists and releases)"]:::store
  B["Collect lyrics<br/>one country at a time"]:::step
  C["Match songs to the catalog<br/>and review a sample"]:::step
  D["Score each song<br/>on a fixed list of topics"]:::step
  E["Country-year panels"]:::step
  F["Figures and tables<br/>for the paper"]:::step
  R[("Run record<br/>countries/ISO3/runs/")]:::store
  A --> B --> C --> D --> E --> F
  B --> R
```

Every collection run leaves a run record: what was collected, from which source, with which limits, and when. The records are how people and agents know what exists, so no job runs twice.

## How a change reaches main

```mermaid
flowchart LR
  classDef human fill:#dbe9ff,stroke:#1f5fbf,color:#1b1b1b
  classDef auto fill:#d4edda,stroke:#2e7d32,color:#1b1b1b

  I["Issue from a template"]:::human
  B["Branch and commits"]:::human
  P["Pull request"]:::human
  C["CI: ruff check, ruff format, ty check, pytest"]:::auto
  M["Gabriel reads the diff and merges"]:::human
  I --> B --> P --> C --> M
```

`main` accepts only pull requests with passing checks. People and coding agents follow the same path and the same rules, which are in [`AGENTS.md`](AGENTS.md). Three agents can work on an issue: one plans, one builds, one reviews. A person starts each stage with a label, and a person merges. [`prompts/roles/`](prompts/roles/README.md) describes the flow.

## What exists

| Area | State |
| --- | --- |
| Repository rules, CI, templates | Working |
| Shared library (configuration, paths, storage) | Working |
| Data layout (paths, table schemas, manifests) | Working: [data layout](docs/standards/data_layout.md). The songs of all 226 countries were imported from the old pipeline (`songs lyrics import-old`). The undated inputs of the country-year table still have the old layout |
| Version folders in the bucket | Working: `songs data upload`, `songs data download`, `songs data check` and `songs data pull`. `songs lyrics publish` and `songs lyrics audit` upload and check the songs folders of the countries. On 2026-11-24 the objects from before the layout were deleted by list, except 267.941 GiB that stay by choice ([known gaps](docs/standards/data_layout.md#known-gaps)) |
| Country folders, run records and campaigns | Working: `songs lyrics history`, `songs lyrics plan`, `songs lyrics campaign`, and [coverage by country](docs/status/coverage.md) |
| Lyric collection and matching | Working for lyric dumps: `songs lyrics survey`, `songs lyrics import-dump`, and the campaign ladder (`songs lyrics campaign run`) in [countries/README.md](countries/README.md). For web sites: `songs lyrics collect` collects `dainutekstai` and the sites in `site_crawl.SOURCES`, and `songs dumps parse` reads the saved pages of the sites in `site_pages.SITES` into a lyric table that `songs dumps build` reads. `songs lyrics date-held` gives a year to held songs with no year, and `songs lyrics itunes-years` keeps the iTunes answers that it reads |
| Country-year panel | Working: `songs panel countries` builds `clean/countries/<YYYYMMDD>/` from current files. The song counts, artist counts and analysis tier come from the eligible songs. `gdp_per_capita` continues after the last Maddison year with World Bank growth rates. The measures of the validation exercises (`VALIDATION_COLUMNS`) come last. `in_wvs`, `in_evs` and the Discogs columns have no input yet, so they are empty and the build reports them absent (`NO_SOURCE`) |
| Topic scoring | Working: `songs score prepare`, `songs score submit` (a person only) and `songs score collect` score new songs through the Batch API. `songs score status` shows the state of the scores, and `songs score agreement` compares two prompts at no cost. `songs lyrics import-scores` imports the scores of the old pipeline |
| Figure and topic standards | Working: [figures](docs/standards/figures.md), [topics](docs/standards/topics.md) |
| Analysis release | Working: `songs analysis release` writes `analysis/<YYYYMMDD>/` from the eligible songs |
| Figures | Working: `songs figures draw <group>` writes the figures of a group to `exhibits/figures/` from the newest analysis release. `songs figures validation` writes the figures and tables of the validation presentation to `exhibits/figures/` and `exhibits/tables/`. `songs figures to-presentation` copies the figures and tables of both presentations to the Overleaf project. [`exhibits/exhibits.csv`](exhibits/exhibits.csv) lists each figure and table, its command and its document. The regression figures use `songs.stage_50_analysis.regressions`. No table for the paper yet |
| Agent workflows on GitHub (planner, builder, reviewer) | Workflow files are in `.github/workflows/`. A person starts each stage with a label |

## Layout

```
src/songs/                    importable, tested code, in these packages:
src/songs/common/             paths, schemas, manifests, storage, run and campaign records, rules
src/songs/stage_00_ingest/    collect lyrics and match them to the catalog: dumps, the campaign ladder, imports
src/songs/stage_10_clean/     clean the external data (GDP, democracy, fertility, population, crises, family, labor, surveys, substance use) and mark songs: artist countries, text copies, uncredited songs
src/songs/stage_30_topics/    topic ids, the scoring prompt, the scoring run, and the import of old scores
src/songs/stage_50_analysis/  eligible songs, the country-year panel and the analysis release
tests/            tests and small fixtures
docs/decisions/   why the project works the way it does
docs/status/      generated status pages
docs/standards/   figure, topic, data source and data layout standards
countries/        one folder per country (ISO3 code) with its run records and campaign records
resources/        small tracked files that code reads, such as the list of data sources
exhibits/         figures and tables for the paper and the presentation
prompts/roles/    instructions for the planner, builder and reviewer agents
prompts/scoring/  the model configuration and prompt for topic scoring
.github/          CI, agent workflows, code owners, issue and pull request templates
.claude/          Claude Code settings and the regression skills (reg-did, reg-fe, reg-lp, reg-var)
AGENTS.md         rules for agents and people
CONTRIBUTING.md   how to make a change
```

Every external variable (income, democracy, fertility and others) has its source in [`docs/standards/data_sources.md`](docs/standards/data_sources.md).

Every data file has its place, and every table has its columns, in [`docs/standards/data_layout.md`](docs/standards/data_layout.md). Read it before you write code that reads or writes data.

## Setup

You need [uv](https://docs.astral.sh/uv/) and Git. uv installs Python 3.14 for you.

```bash
git clone https://github.com/gabrielsgaspar/research-songs.git
cd research-songs
uv sync --all-groups
uv run pytest
```

The tests need no data and no credentials. To work with real data, copy `.env.example` to `.env` and set `SONGS_DATA_ROOT` to your local data folder. Ask Gabriel which data you need. [`docs/standards/data_layout.md`](docs/standards/data_layout.md) describes the folders inside the data folder.

To make a change, read [`CONTRIBUTING.md`](CONTRIBUTING.md).

### Work on another computer

All data is in the bucket, so a new computer needs no copy of an old disk. Git holds the code and the run records. The bucket holds the data.

1. Install the [Google Cloud CLI](https://cloud.google.com/sdk/docs/install) and sign in with `gcloud auth login`. The data commands call `gcloud`.
2. Clone the repository and run `uv sync --all-groups`, as above.
3. Put your `.env` at the root of the checkout. Git does not hold it, because it names the bucket and the keys. Set `SONGS_DATA_ROOT` in it to an empty folder on the new disk.
4. Download the data that the work needs. Each command checks every file against the manifest of its folder:
   - `uv run songs data pull <ISO3> ...` downloads, for each country, the newest songs and scores folders and the dump of each lyric source, then the Discogs catalog (17 GB). Add `--no-catalog` to leave the catalog out.
   - `uv run songs data download <version folder>` downloads one folder, for example `analysis/20261206/`, `clean/countries/20261114/` or `raw/hopamviet/20261127/`.
5. Run `uv run songs data sync` before you leave a computer. It lists the complete local folders that the bucket lacks. `uv run songs data sync --write` uploads them. The sync does not read `raw/`: upload a raw folder with `uv run songs data upload raw/<source>/<date>/`.

## License

MIT for code. Song lyrics belong to their owners and are not part of this repository. Other data keep the licenses of their sources.
