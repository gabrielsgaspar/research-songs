# Data sources

This page is generated from `resources/data_sources.toml`. Do not edit it by hand.

To rebuild it, run `python -m songs.common.data_sources --write`.

It answers one question: where does a variable come from? Each concept has at most one canonical source, and every analysis uses that one.

| Status | Meaning |
| --- | --- |
| canonical | The source every analysis uses |
| robustness | A second source, for robustness checks only |
| supplementary | Used by one analysis only |
| retired | Was used before; no analysis may read it |

"Checked: no" means that the source or version comes from notes, not from the download itself.

## Summary

| Concept | Canonical source | Version |
| --- | --- | --- |
| GDP per capita | Maddison Project Database, through Our World in Data | 2023 |
| Income inequality (Gini) | World Bank, World Development Indicators, SI.POV.GINI | downloaded 2026-11-10 |
| Income group | World Bank country classification by income | fiscal year 2027 |
| Population | United Nations, World Population Prospects | 2024, medium variant |
| Fertility | Human Fertility Database | downloaded 2026-09-21 |
| Divorce rate | United Nations Statistics Division, Demographic Yearbook, table 16 | UNdata export of 2026-09-21 |
| Marriage rate | Our World in Data, crude marriage rate (OECD Family Database; US Census Bureau 1886-1945 and CDC 1946-1989 for the United States) | downloaded 2026-12-15, indicator updated 2026-10-09 |
| Age at marriage and share married | United Nations, Department of Economic and Social Affairs, Population Division, World Marriage Data | 2019 (POP/DB/Marr/Rev2019) |
| Female labor force participation | World Bank, World Development Indicators, SL.TLF.CACT.FE.ZS (ILO modeled estimate) | downloaded 2026-09-21 |
| Democracy | Acemoglu, Naidu, Restrepo and Robinson (2019), Democracy Does Cause Growth, replication data | Journal of Political Economy 2019 |
| Populist leaders | Funke, Schularick and Trebesch, Populist Leaders and the Economy | not stated |
| Banking crises | Laeven and Valencia, Systemic Banking Crises Database | 2026 edition, 1970 to 2025 |
| Sovereign defaults | Bank of Canada and Bank of England, Sovereign Default Database | 2024 |
| Hyperinflations | Hanke and Krus, World Hyperinflations, table of episodes | May 2013 |
| Currency crises | Culiuc and Park, Large Depreciations, IMF Working Paper 25/221 | November 2025 |
| World region | World Bank regions from the World Development Indicators country list (api.worldbank.org/v2/country), with a short list of project overrides | country list retrieved 2026-06-27 (296 records) |
| Independence year | Old songs pipeline, lyrics_country_outputs.py: POST_1950_INDEPENDENCE_YEARS and FORMER_USSR_OR_YUGOSLAVIA_COUNTRIES, typed by hand | old repository, commit d1cb5449 of 2026-11-14 |
| Country shapes | Natural Earth, Admin 0 - Countries, scale 1:110m | 5.1.2 |
| Artist and release catalog | Discogs monthly data dumps | 2026-06-01 |
| Artist aliases and rosters | MusicBrainz JSON data dumps | 2026-06-24 |

## GDP per capita

### `gdp_maddison` (canonical)

- Source: Maddison Project Database, through Our World in Data
- Version: 2023
- Unit: 2011 international dollars
- Columns: `gdp_per_capita`
- Link: <https://ourworldindata.org/grapher/gdp-per-capita-maddison-project-database>
- Raw files: `raw/gdp_maddison/20261013/`
- Checked: yes
- Notes: This is the GDP series in the country-year panel.

### `gdp_pwt` (robustness)

- Source: Penn World Table
- Version: 11.0
- Unit: expenditure-side real GDP (rgdpe) divided by population
- Columns: `gdp_per_capita_pwt`
- Link: <https://www.rug.nl/ggdc/productivity/pwt/>
- Checked: no
- Notes: The raw file was not found on the workstation when this entry was written.

### `gdp_wdi_current_usd` (retired)

- Source: World Bank, World Development Indicators, NY.GDP.PCAP.CD
- Version: not stated
- Unit: current US dollars
- Link: <https://data.worldbank.org/indicator/NY.GDP.PCAP.CD>
- Checked: no
- Notes: Current dollars are not comparable over long periods.

## Income inequality (Gini)

### `gini_wdi` (canonical)

- Source: World Bank, World Development Indicators, SI.POV.GINI
- Version: downloaded 2026-11-10
- Unit: index, 0 to 100
- Columns: `gini`
- Link: <https://data.worldbank.org/indicator/SI.POV.GINI>
- Raw files: `raw/gini_wdi/20261110/`
- Checked: yes
- Notes: Coverage is thin before 1980 and for low-income countries.

### `gini_swiid` (retired)

- Source: Standardized World Income Inequality Database (SWIID)
- Version: not stated
- Unit: index, 0 to 100, disposable income
- Link: <https://fsolt.org/swiid/>
- Checked: no
- Notes: Replaced by the World Bank series.

## Income group

### `income_group_world_bank` (canonical)

- Source: World Bank country classification by income
- Version: fiscal year 2027
- Columns: `world_bank_income_group`
- Link: <https://datahelpdesk.worldbank.org/knowledgebase/articles/906519>
- Raw files: `raw/income_group_world_bank/20260907/`
- Checked: yes

## Population

### `population_un_wpp` (canonical)

- Source: United Nations, World Population Prospects
- Version: 2024, medium variant
- Unit: persons
- Columns: `population_total`, `population_is_projected`, `log_population`
- Link: <https://population.un.org/wpp/>
- Raw files: `raw/population_un_wpp/20260920/`
- Checked: yes
- Notes: Years after the last estimate are projections; `population_is_projected` marks them.

## Fertility

### `fertility_hfd` (canonical)

- Source: Human Fertility Database
- Version: downloaded 2026-09-21
- Unit: children per woman, and related rates
- Columns: `hfd_*`
- Link: <https://www.humanfertility.org/>
- Raw files: `raw/fertility_hfd/20260921/`
- Checked: yes
- Notes: 14 columns with the prefix `hfd_`. The database covers a limited set of countries, mostly high-income.

### `fertility_owid` (retired)

- Source: Our World in Data, children born per woman (from UN World Population Prospects)
- Version: downloaded 2026-09-21
- Unit: children per woman
- Link: <https://ourworldindata.org/grapher/children-born-per-woman>
- Raw files: `raw/fertility_owid/20260921/`
- Checked: yes
- Notes: Covers more countries than the Human Fertility Database. Retired so that every analysis uses one fertility source.

## Divorce rate

### `divorce_unsd` (canonical)

- Source: United Nations Statistics Division, Demographic Yearbook, table 16
- Version: UNdata export of 2026-09-21
- Unit: divorces per 1,000 persons
- Columns: `divorce_rate_per_1000`
- Link: <https://unstats.un.org/unsd/demographic-social/products/dyb/>
- Raw files: `raw/divorce_unsd/20260921/`
- Checked: yes
- Notes: Divorce counts divided by `population_total` from `population_un_wpp`, times 1,000. The file is UTF-8 and ends with a table of footnotes; those rows are not data. Rule: area Total only. For each country and year, keep one row: year of occurrence before year of registration before other record types, then final figures before other figures, then the latest source year. The UN M49 code becomes an ISO3 code through the WPP file. A rate above 30 per 1,000 is a unit error and is left out (SEN 2013, MWI 2018); the highest real rate is about 25 per 1,000 (Maldives, 1970s). Many rows carry a footnote that limits the count, for example US years that leave out some states. The loader keeps the footnote text, and the panel build counts the rows that carry one. Codes with no ISO3 code in the WPP file are left out: 248 Åland Islands, 574 Norfolk Island, 612 Pitcairn, 653 Saint Helena without dependencies, 655 Ascension.

## Marriage rate

### `marriage_rate_owid` (canonical)

- Source: Our World in Data, crude marriage rate (OECD Family Database; US Census Bureau 1886-1945 and CDC 1946-1989 for the United States)
- Version: downloaded 2026-12-15, indicator updated 2026-10-09
- Unit: marriages per 1,000 persons
- Columns: `marriage_rate_per_1000`
- Link: <https://ourworldindata.org/grapher/marriage-rate-per-1000-inhabitants>
- Raw files: `raw/marriage_rate_owid/20261215/`
- Checked: yes
- Notes: 46 countries, mostly OECD members, 1886 to 2022. The file has ISO3 codes.

## Age at marriage and share married

### `marriage_unpd_wmd` (canonical)

- Source: United Nations, Department of Economic and Social Affairs, Population Division, World Marriage Data
- Version: 2019 (POP/DB/Marr/Rev2019)
- Unit: years (singulate mean age at marriage); percent of women aged 25 to 29 (currently married)
- Columns: `singulate_mean_age_at_marriage_women`, `singulate_mean_age_at_marriage_men`, `currently_married_women_25_29`
- Link: <https://www.un.org/development/desa/pd/data/world-marriage-data>
- Raw files: `raw/marriage_unpd_wmd/20261215/`
- Checked: yes
- Notes: Census and survey values for 229 countries, 1960 to 2019, in irregular years. License CC BY 3.0 IGO. Rule: an observation belongs to its `YearEnd`. When one country, year and sex has more than one observation, keep one: census before survey before estimate and other processes, then the higher `DataCatalog ID`, then a published tabulation before a value that the household file gives again (a `Data Source` that ends in `_HH`), then the first `Data Source` in alphabetical order. Some values of currently married women include consensual unions (`Including_consensual_unions`). Years with no observation stay empty; there is no interpolation. The UN M49 code becomes an ISO3 code through the WPP file; Kosovo has the code 11578 in this file. The Channel Islands (830) and the Netherlands Antilles (530) have no ISO3 code and are left out.

## Female labor force participation

### `female_labor_force_wdi` (canonical)

- Source: World Bank, World Development Indicators, SL.TLF.CACT.FE.ZS (ILO modeled estimate)
- Version: downloaded 2026-09-21
- Unit: percent of women aged 15 and over
- Columns: `female_labor_force_participation_rate`
- Link: <https://data.worldbank.org/indicator/SL.TLF.CACT.FE.ZS>
- Raw files: `raw/female_labor_force_wdi/20260921/`
- Checked: yes

## Democracy

### `democracy_anrr` (canonical)

- Source: Acemoglu, Naidu, Restrepo and Robinson (2019), Democracy Does Cause Growth, replication data
- Version: Journal of Political Economy 2019
- Unit: 0 or 1
- Columns: `anrr_democracy`
- Link: <https://www.journals.uchicago.edu/doi/10.1086/700936>
- Raw files: `raw/democracy_anrr/20260921/`
- Checked: no
- Notes: The series as published, 1960 to 2010, with no extension. The raw file was not found on the workstation when this entry was written.

### `democracy_vdem` (supplementary)

- Source: V-Dem electoral democracy and freedom of expression indices, through Our World in Data
- Version: not stated
- Unit: index, 0 to 1
- Columns: `democracy`, `expression`
- Link: <https://ourworldindata.org/grapher/electoral-democracy-index>
- Raw files: `raw/democracy_vdem/20261110/`
- Checked: no
- Notes: Used only in the review of crisis events, as context.

### `democracy_anrr_augmented` (retired)

- Source: The published democracy series, extended by the project
- Version: not stated
- Unit: 0 or 1
- Checked: no
- Notes: The source of the extension is not documented. Use `democracy_anrr`.

## Populist leaders

### `populism_fst` (canonical)

- Source: Funke, Schularick and Trebesch, Populist Leaders and the Economy
- Version: not stated
- Columns: `populist`, `populism_start`, `independent`
- Link: <https://www.aeaweb.org/articles?id=10.1257/aer.20202045>
- Checked: no
- Notes: The raw file and the code that cleans it were not found when this entry was written.

## Banking crises

### `banking_crises_laeven_valencia` (canonical)

- Source: Laeven and Valencia, Systemic Banking Crises Database
- Version: 2026 edition, 1970 to 2025
- Columns: `banking_crisis_*`
- Checked: no
- Notes: The raw file was not found on the workstation when this entry was written.

## Sovereign defaults

### `sovereign_default_boc_boe` (canonical)

- Source: Bank of Canada and Bank of England, Sovereign Default Database
- Version: 2024
- Columns: `sovereign_default_*`
- Raw files: `raw/sovereign_default_boc_boe/20261109/`
- Checked: yes

## Hyperinflations

### `hyperinflation_hanke_krus` (canonical)

- Source: Hanke and Krus, World Hyperinflations, table of episodes
- Version: May 2013
- Columns: `hyperinflation_*`
- Checked: no
- Notes: The raw file was not found on the workstation when this entry was written.

## Currency crises

### `currency_crises_culiuc_park` (canonical)

- Source: Culiuc and Park, Large Depreciations, IMF Working Paper 25/221
- Version: November 2025
- Columns: `currency_crisis_*`
- Raw files: `raw/currency_crises_culiuc_park/20261112/`
- Checked: yes

## United States recessions

### `us_recessions_nber` (supplementary)

- Source: National Bureau of Economic Research, business cycle dates
- Version: not stated
- Link: <https://www.nber.org/research/business-cycle-dating>
- Raw files: `raw/us_recessions_nber/20261110/`
- Checked: yes
- Notes: Used only for shading in time-series figures.

## Inflation

### `inflation_wdi` (supplementary)

- Source: World Bank, World Development Indicators, FP.CPI.TOTL.ZG
- Version: downloaded 2026-11-10
- Unit: percent per year
- Columns: `inflation`
- Link: <https://data.worldbank.org/indicator/FP.CPI.TOTL.ZG>
- Raw files: `raw/inflation_wdi/20261110/`
- Checked: yes
- Notes: Used only in the review of crisis events.

## Youth unemployment

### `youth_unemployment_wdi` (supplementary)

- Source: World Bank, World Development Indicators, SL.UEM.1524.ZS
- Version: downloaded 2026-11-10
- Unit: percent of the labor force aged 15 to 24
- Columns: `youth_unemployment`
- Link: <https://data.worldbank.org/indicator/SL.UEM.1524.ZS>
- Raw files: `raw/youth_unemployment_wdi/20261110/`
- Checked: yes
- Notes: Used only in the review of crisis events.

## World region

### `region_world_bank` (canonical)

- Source: World Bank regions from the World Development Indicators country list (api.worldbank.org/v2/country), with a short list of project overrides
- Version: country list retrieved 2026-06-27 (296 records)
- Columns: `region_name`
- Link: <https://datahelpdesk.worldbank.org/knowledgebase/articles/906519>
- Raw files: `raw/others/20260627/world_bank_wdi/20260627/`
- Checked: yes
- Notes: A region is the geographic group in which the World Bank places a country. There are 7 regions: East Asia & Pacific, Europe & Central Asia, Latin America & Caribbean, Middle East & North Africa, North America, South Asia and Sub-Saharan Africa. The World Bank now names one region 'Middle East, North Africa, Afghanistan & Pakistan'; the panel uses the shorter name 'Middle East & North Africa' (REGION_SHORT_NAMES). The 79 aggregate records (region id NA, for example World or Euro area) are left out. 11 economies and historical states that the list does not have get the region of their place on the map (REGION_OVERRIDES in songs.stage_10_clean.world_bank_countries: AIA, CSK, DDR, ESH, GGY, GLP, JEY, MTQ, SUN, TWN, YUG). The region does not change over time: a country has the same region in every year of the panel. The overrides must move to a tracked file with the code that applies them.

## Independence year

### `independence_years_old_pipeline` (canonical)

- Source: Old songs pipeline, lyrics_country_outputs.py: POST_1950_INDEPENDENCE_YEARS and FORMER_USSR_OR_YUGOSLAVIA_COUNTRIES, typed by hand
- Version: old repository, commit d1cb5449 of 2026-11-14
- Checked: no
- Notes: Tracked as resources/independence_years.csv. Only the sample tier (analysis_tier) reads it, through songs.stage_50_analysis.sample_tiers. The years were not checked against a published list.

## Land area

### `land_area_wdi` (supplementary)

- Source: World Bank, World Development Indicators, AG.LND.TOTL.K2
- Version: downloaded 2026-08-28
- Unit: square kilometers
- Link: <https://data.worldbank.org/indicator/AG.LND.TOTL.K2>
- Checked: no
- Notes: The raw file was not found on the workstation when this entry was written.

## Country shapes

### `country_shapes_natural_earth` (canonical)

- Source: Natural Earth, Admin 0 - Countries, scale 1:110m
- Version: 5.1.2
- Link: <https://github.com/nvkelso/natural-earth-vector/blob/v5.1.2/geojson/ne_110m_admin_0_countries.geojson>
- Raw files: `raw/country_shapes_natural_earth/20261212/`
- Checked: yes
- Notes: The outlines of 177 countries and territories, as GeoJSON, in the public domain. Only the map figures read it, through `world_shapes` in songs.stage_50_analysis.count_figures. The country code is the property ISO_A3_EH. Kosovo has no code in the file and gets XKX. Northern Cyprus and Somaliland have no ISO3 code and keep the code of the file (CYN, SOL). A country that is too small for this scale, and a state that no longer exists, has no shape.

## Artist and release catalog

### `catalog_discogs` (canonical)

- Source: Discogs monthly data dumps
- Version: 2026-06-01
- Link: <https://data.discogs.com/>
- Raw files: `raw/discogs/20260601/`
- Checked: no
- Notes: Artists, releases, release countries and years. The version is read from a folder name.

## Artist aliases and rosters

### `catalog_musicbrainz` (canonical)

- Source: MusicBrainz JSON data dumps
- Version: 2026-06-24
- Link: <https://metabrainz.org/datasets>
- Raw files: `clean/catalog/musicbrainz/20260624/`
- Checked: no
- Notes: Used for artist names in other scripts and for country rosters. `songs lyrics date-held` also reads the first release date of a recording, for a song with no Discogs year. The version is read from a folder name.

## Release year of a song with no catalog year

### `catalog_itunes` (supplementary)

- Source: iTunes Search API, one search for each artist name
- Version: not stated
- Link: <https://itunes.apple.com/search>
- Raw files: `raw/itunes/`
- Checked: no
- Notes: `songs lyrics itunes-years` writes one dated folder for each download. `songs lyrics date-held` reads every folder. A search returns at most 200 songs of an artist. The release date is often the date of a later release.
