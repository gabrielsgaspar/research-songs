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
| GDP per capita growth | World Bank, World Development Indicators, NY.GDP.PCAP.KD.ZG | last updated 2026-11-11, downloaded 2026-12-17 |
| Income inequality (Gini) | World Bank, World Development Indicators, SI.POV.GINI | downloaded 2026-11-10 |
| Income group | World Bank country classification by income | fiscal year 2027 |
| Population | United Nations, World Population Prospects | 2024, medium variant |
| Fertility | Human Fertility Database | downloaded 2026-09-21 |
| Divorce rate | United Nations Statistics Division, Demographic Yearbook, table 16 | UNdata export of 2026-09-21 |
| Marriage rate | Our World in Data, crude marriage rate (OECD Family Database; US Census Bureau 1886-1945 and CDC 1946-1989 for the United States) | downloaded 2026-12-15, indicator updated 2026-10-09 |
| Age at marriage and share married | United Nations, Department of Economic and Social Affairs, Population Division, World Marriage Data | 2019 (POP/DB/Marr/Rev2019) |
| Female labor force participation | World Bank, World Development Indicators, SL.TLF.CACT.FE.ZS (ILO modeled estimate) | downloaded 2026-09-21 |
| Democracy | Acemoglu, Naidu, Restrepo and Robinson (2019), Democracy Does Cause Growth, replication data | Journal of Political Economy 2019 |
| Populist leaders | Funke, Schularick and Trebesch, Populist Leaders and the Economy | PLE.xlsx, the data of CEPR Discussion Paper 15405 (January 2021); 60 countries, 1900 to 2018 |
| Banking crises | Laeven and Valencia, Systemic Banking Crises Database, IMF Economic Review 61(2), 2013 | 2013 database, crises from 1970 to 2011 |
| Sovereign defaults | Bank of Canada and Bank of England, Sovereign Default Database | 2024 |
| Hyperinflations | Hanke and Krus, World Hyperinflations, table of episodes | May 2013 |
| Currency crises | Culiuc and Park, Large Depreciations, IMF Working Paper 25/221 | November 2025 |
| World region | World Bank regions from the World Development Indicators country list (api.worldbank.org/v2/country), with a short list of project overrides | country list retrieved 2026-11-25 (296 records) |
| Independence year | Old songs pipeline, lyrics_country_outputs.py: POST_1950_INDEPENDENCE_YEARS and FORMER_USSR_OR_YUGOSLAVIA_COUNTRIES, typed by hand | old repository, commit d1cb5449 of 2026-11-14 |
| Country shapes | Natural Earth, Admin 0 - Countries, scale 1:110m | 5.1.2 |
| Artist and release catalog | Discogs monthly data dumps | 2026-06-01 |
| Artist aliases and rosters | MusicBrainz JSON data dumps | 2026-06-24 |
| Religion, trust and environmental values | Integrated Values Surveys: the World Values Survey trend file and the European Values Study trend file, appended by the project into one respondent file | WVS trend file 1981-2022, version 4-0-0 (2026-02-14); EVS trend file 1981-2017, ZA7503 version 3.0.0 (2022-12-14) |
| Cultural dimensions | Hofstede, Hofstede and Minkov, six dimensions of national culture, dimension data matrix | 2015-12-08, scale 0 to 100 |
| Subjective wellbeing | World Happiness Report 2024, data for Table 2.1 (Gallup World Poll), from a third-party copy on Hugging Face | World Happiness Report 2024, survey years 2005 to 2023 |
| Life evaluation | World Happiness Report 2026, data for Figure 2.1 (Gallup World Poll) | World Happiness Report 2026, 3-year averages ending 2011 to 2025 |
| Alcohol consumption | World Health Organization, alcohol consumption (age 15+), indicator EE6F72A of the WHO data portal | latest edition, downloaded 2026-12-16, years 2000 to 2022 |
| Social connection | Meta-Gallup, Global State of Social Connections (2023) | survey of 2022 and 2023, 142 countries |
| Drug use prevalence | UNODC, World Drug Report 2024, statistical annex table 1.1, prevalence of drug use in the general population, national data, sheet Cannabis | World Drug Report 2024 |
| Deaths from drug use disorders | World Health Organization, Global Health Estimates 2021, through Our World in Data | WHO (2024), indicator updated 2024-07-30, years 2000 to 2021 |
| Unemployment rate | OECD, infra-annual labour statistics, harmonised unemployment rate (DSD_LFS@DF_IALFS_UNE_M), annual, not seasonally adjusted | downloaded 2026-11-25, years 1955 to 2025 |
| Religious attendance and belief | Barro and McCleary, Religion Adherence Data | file 7_religion_adherence_data.xls, downloaded 2026-12-16 |

## GDP per capita

### `gdp_maddison` (canonical)

- Source: Maddison Project Database, through Our World in Data
- Version: 2023
- Unit: 2011 international dollars
- Columns: `gdp_per_capita`
- Link: <https://ourworldindata.org/grapher/gdp-per-capita-maddison-project-database>
- Raw files: `raw/gdp_maddison/20261013/`
- Checked: yes
- Notes: This is the GDP series in the country-year panel. It ends in 2022; the panel extends it with `gdp_growth_wdi`.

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

## GDP per capita growth

### `gdp_growth_wdi` (canonical)

- Source: World Bank, World Development Indicators, NY.GDP.PCAP.KD.ZG
- Version: last updated 2026-11-11, downloaded 2026-12-17
- Unit: percent per year, real GDP per capita in constant 2015 US dollars
- Link: <https://data.worldbank.org/indicator/NY.GDP.PCAP.KD.ZG>
- Raw files: `raw/gdp_growth_wdi/20261217/`
- Checked: yes
- Notes: Used only to carry `gdp_per_capita` past the last Maddison year: each later year is the year before times one plus the growth rate. The chain stops at the first year with no rate. `gdp_source_name` names the extension on those rows.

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
- Version: PLE.xlsx, the data of CEPR Discussion Paper 15405 (January 2021); 60 countries, 1900 to 2018
- Columns: `populist`, `populism_start`, `independent`
- Link: <https://www.aeaweb.org/articles?id=10.1257/aer.20202045>
- Raw files: `raw/populism_fst/20261216/`
- Checked: yes
- Notes: Downloaded by hand on 2026-12-16. The panel reads the sheet PLE_panel, which has ISO3 codes: `populist` is `pop`, `independent` is `ind`, and `populism_start` is 1 in the first year of a populist spell. The 60 countries are the sample of the authors; other countries have no value, not a 0.

## Banking crises

### `banking_crises_laeven_valencia` (canonical)

- Source: Laeven and Valencia, Systemic Banking Crises Database, IMF Economic Review 61(2), 2013
- Version: 2013 database, crises from 1970 to 2011
- Columns: `banking_crisis_*`
- Link: <https://link.springer.com/article/10.1057/imfer.2013.12>
- Raw files: `raw/banking_laeven_valencia/20261216/`
- Checked: yes
- Notes: The electronic supplementary material of the article, downloaded by hand on 2026-12-16. The panel reads the start and end years of the sheet Crisis Resolution and Outcomes; an end year is at most 5 years after the start. Years after 2011 have no value. The 2018 update (IMF Working Paper 18/206, crises to 2017) is not used.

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
- Version: country list retrieved 2026-11-25 (296 records)
- Columns: `region_name`
- Link: <https://datahelpdesk.worldbank.org/knowledgebase/articles/906519>
- Raw files: `raw/wdi_validation/20261125/`
- Checked: yes
- Notes: A region is the geographic group in which the World Bank places a country. There are 7 regions: East Asia & Pacific, Europe & Central Asia, Latin America & Caribbean, Middle East & North Africa, North America, South Asia and Sub-Saharan Africa. The World Bank now names one region 'Middle East, North Africa, Afghanistan & Pakistan'; the panel uses the shorter name 'Middle East & North Africa' (REGION_SHORT_NAMES). The 79 aggregate records (region id NA, for example World or Euro area) are left out. 11 economies and historical states that the list does not have get the region of their place on the map (REGION_OVERRIDES in songs.stage_10_clean.world_bank_countries: AIA, CSK, DDR, ESH, GGY, GLP, JEY, MTQ, SUN, TWN, YUG). The region does not change over time: a country has the same region in every year of the panel. The overrides must move to a tracked file with the code that applies them. The file is countries.json, the API answer stored with the WDI validation series. The copy of 2026-06-27 in raw/others/ has no manifest in the bucket, so the build cannot read it. A check on 2026-12-16 found the same region for all 218 economies of the World Bank classification workbook of 2026-10-08 (CLASS.xlsx).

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

## Religion, trust and environmental values

### `values_ivs` (canonical)

- Source: Integrated Values Surveys: the World Values Survey trend file and the European Values Study trend file, appended by the project into one respondent file
- Version: WVS trend file 1981-2022, version 4-0-0 (2026-02-14); EVS trend file 1981-2017, ZA7503 version 3.0.0 (2022-12-14)
- Unit: weighted mean of the answers, or weighted share of one answer, in a country and survey year
- Columns: `ivs_religion_important`, `ivs_god_important`, `ivs_attend_services`, `ivs_religious_person`, `ivs_trust_people`, `ivs_trust_neighborhood`, `ivs_trust_family`, `ivs_env_over_growth`, `ivs_env_give_income`, `ivs_env_pay_taxes`
- Link: <https://www.worldvaluessurvey.org/WVSEVStrend.jsp>
- Raw files: `raw/ivs/20261125/`
- Checked: yes
- Notes: The raw file is a copy of the project file of the old pipeline, not a web download; the version columns of the file name both trend files. songs.stage_10_clean.surveys.load_ivs makes one row per country and survey year (S020), with weight S017. Negative answers are missing codes and are left out. A mean of fewer than 100 answers is left out. When the WVS and the EVS surveyed a country in the same year (6 country-years), the answers of both make one mean. The country code S009 becomes ISO3 through the World Bank country list (region_world_bank); Northern Ireland and the Turkish Cypriot community are left out. Indonesia 2001 has no answer 1 to B008, so `ivs_env_over_growth` is 0 there.

## Cultural dimensions

### `culture_hofstede` (canonical)

- Source: Hofstede, Hofstede and Minkov, six dimensions of national culture, dimension data matrix
- Version: 2015-12-08, scale 0 to 100
- Unit: index, 0 to 100
- Columns: `hofstede_pdi`, `hofstede_idv`, `hofstede_mas`, `hofstede_uai`, `hofstede_lto`, `hofstede_ivr`
- Link: <https://geerthofstede.com/wp-content/uploads/2016/08/6-dimensions-for-website-2015-12-08-0-100.csv>
- Raw files: `raw/hofstede/20261125/`
- Checked: yes
- Notes: One value per country; the panel repeats it in every year of the country. `hofstede_lto` is the long-term orientation score from the World Values Survey (`ltowvs`). Many countries have only the long-term orientation and indulgence scores. 10 rows of regions and parts of countries (for example Arab countries, Belgium French) are left out.

## Subjective wellbeing

### `wellbeing_whr` (canonical)

- Source: World Happiness Report 2024, data for Table 2.1 (Gallup World Poll), from a third-party copy on Hugging Face
- Version: World Happiness Report 2024, survey years 2005 to 2023
- Unit: positive and negative affect, share 0 to 1
- Columns: `whr_negative_affect`, `whr_positive_affect`
- Link: <https://huggingface.co/datasets/antitheft159/eda.363/resolve/4096be9cd6ab642b0439766786cbcb2cdae6d737/World-happiness-report-updated_2024.csv>
- Raw files: `raw/whr_table21_hf_r2e/20261125/`
- Checked: no
- Notes: The official file returned HTTP 403 to the download script, so the raw file is a copy that a third party put on Hugging Face. Nobody compared it with the official file; the validation work of 2026-12 compared the life evaluation with the Cantril ladder of Our World in Data. The file is cp1252 text, not UTF-8. The year is the survey year. Since 2026-12-16 the life evaluation comes from the official file of the World Happiness Report 2026 (`life_evaluation_whr`); this copy gives only the affect columns, which the official data for Figure 2.1 does not have.

## Life evaluation

### `life_evaluation_whr` (canonical)

- Source: World Happiness Report 2026, data for Figure 2.1 (Gallup World Poll)
- Version: World Happiness Report 2026, 3-year averages ending 2011 to 2025
- Unit: life evaluation 0 to 10 (Cantril ladder)
- Columns: `whr_life_evaluation`
- Link: <https://worldhappiness.report/data-sharing/>
- Raw files: `raw/whr_figure21/20261216/`
- Checked: yes
- Notes: Downloaded by hand on 2026-12-16 (WHR26_Data_Figure_2.1.xlsx). Each value is the mean of 3 survey years; the year is the last of the 3. North Cyprus (9 rows) and Somaliland Region (4 rows) have no code and are left out.

## Alcohol consumption

### `alcohol_who` (canonical)

- Source: World Health Organization, alcohol consumption (age 15+), indicator EE6F72A of the WHO data portal
- Version: latest edition, downloaded 2026-12-16, years 2000 to 2022
- Unit: litres of pure alcohol per person aged 15 and over, per year
- Columns: `alcohol_litres_per_capita`
- Link: <https://data.who.int/indicators/i/EE6F72A>
- Raw files: `raw/who_alcohol/20261216/`
- Checked: yes
- Notes: Downloaded by hand (EE6F72A_ALL_LATEST.csv). A country carries its UN M49 code, which the M49 codes of the population source turn into an ISO3 code; all 188 codes have one, and the WHO names agree with the World Bank names. Rows of regions, income groups and the world are left out. Nauru, Niue, Solomon Islands and Tuvalu are not in the registry.

### `alcohol_who_owid` (retired)

- Source: World Health Organization, total alcohol consumption per capita, through the World Bank (SH.ALC.PCAP.LI) and Our World in Data
- Version: downloaded 2026-11-25, years 2000 to 2020
- Unit: litres of pure alcohol per person aged 15 and over, per year
- Columns: `alcohol_litres_per_capita`
- Link: <https://ourworldindata.org/grapher/total-alcohol-consumption-per-capita-litres-of-pure-alcohol>
- Raw files: `raw/owid_alcohol_who/20261125/`
- Checked: no
- Notes: The download has no metadata file. The value column is `sh_alc_pcap_li`, the World Bank code of the WHO series; the WHO edition is not stated. Rows of groups of countries (codes that start with OWID_, and rows with no code) are left out. Retired on 2026-12-16: the same WHO series now comes from the WHO data portal (`alcohol_who`).

## Social connection

### `social_connection_gallup` (canonical)

- Source: Meta-Gallup, Global State of Social Connections (2023)
- Version: survey of 2022 and 2023, 142 countries
- Unit: percent of people
- Columns: `gallup_connected`, `gallup_not_connected`, `gallup_connected_male`, `gallup_connected_female`
- Link: <https://www.gallup.com/analytics/509675/state-of-social-connections.aspx>
- Raw files: `raw/gallup_social_connection/20261216/`
- Checked: yes
- Notes: Downloaded by hand on 2026-12-16 as three files, for all people, men and women, stored as all_connected.csv, male_connected.csv and female_connected.csv. `gallup_connected` is the percent who feel very or fairly connected to others and `gallup_not_connected` the percent who feel not at all connected, of all people; the male and female columns give the first percent. The files measure connection, not loneliness. One value per country; the panel repeats it in every year of the country. Northern Cyprus has no code and is left out.

## Drug use prevalence

### `drug_use_unodc` (canonical)

- Source: UNODC, World Drug Report 2024, statistical annex table 1.1, prevalence of drug use in the general population, national data, sheet Cannabis
- Version: World Drug Report 2024
- Unit: percent of the population that used cannabis in the past year (best estimate)
- Columns: `cannabis_use_prevalence`
- Link: <https://www.unodc.org/documents/data-and-analysis/WDR_2024/Annex/1.1_Prevalence_of_drug_use_in_the_general_population_national_data.xlsx>
- Raw files: `raw/unodc_wdr_prevalence_fbd/20261126/`
- Checked: yes
- Notes: The year is the survey year; a survey over two years (2022/23) gets the second year. The reference age range is 15-64, and a row with no age range is for 15-64. songs.stage_10_clean.substance_use.load_cannabis keeps one row per country and year: 15-64 before other age ranges, then a household survey before other methods, then the first row in the file. So a country-year with no 15-64 survey keeps a survey of other adult ages (12-65, 16-64, 18-64 and others). A range that starts below age 12 is left out. The rows of England and Wales, Scotland and Northern Ireland are parts of a country and are left out, so the United Kingdom has no value.

## Deaths from drug use disorders

### `drug_deaths_who_owid` (canonical)

- Source: World Health Organization, Global Health Estimates 2021, through Our World in Data
- Version: WHO (2024), indicator updated 2024-07-30, years 2000 to 2021
- Unit: deaths per 100,000 persons, all ages, both sexes
- Columns: `drug_use_death_rate`
- Link: <https://ourworldindata.org/grapher/death-rate-from-drug-use-disorders>
- Raw files: `raw/ghe_drugs_owid_r2s2/20261125/`
- Checked: yes
- Notes: A crude rate, not age-standardized. The IHME Global Burden of Disease series was the first choice, but its download returned HTTP 403. Rows of groups of countries are left out.

## Unemployment rate

### `unemployment_oecd` (canonical)

- Source: OECD, infra-annual labour statistics, harmonised unemployment rate (DSD_LFS@DF_IALFS_UNE_M), annual, not seasonally adjusted
- Version: downloaded 2026-11-25, years 1955 to 2025
- Unit: percent of the labor force aged 15 and over
- Columns: `unemployment_rate`
- Link: <https://sdmx.oecd.org/public/rest/data/OECD.SDD.TPS,DSD_LFS@DF_IALFS_UNE_M,1.0/.UNE_LF_M.PT_LF_SUB._Z.N._T.Y_GE15._Z.A?startPeriod=1950&format=csvfile>
- Raw files: `raw/oecd_unemployment_r2e/20261125/`
- Checked: yes
- Notes: OECD members and a few partner countries only (41 countries). Rows of groups of countries (euro area, EU, G7, OECD) are left out.

## Religious attendance and belief

### `religion_barro_mccleary` (canonical)

- Source: Barro and McCleary, Religion Adherence Data
- Version: file 7_religion_adherence_data.xls, downloaded 2026-12-16
- Unit: share of the adult population, 0 to 1
- Columns: `bm_attend_monthly`, `bm_believe_god`
- Link: <https://mccleary.scholars.harvard.edu/data-sets>
- Raw files: `raw/religion_barro_mccleary/20261216/`
- Checked: yes
- Notes: One value per country; the panel repeats it in every year of the country. `bm_attend_monthly` is the share that attends religious services at least monthly (CHMO) and `bm_believe_god` the share that believes in God (GOD). Each is the mean of the surveys of the file that have a value: the World Values Survey of 1981, 1990, 1995 and 2000, the ISSP of 1991 and 1998, and Gallup of 2000. Rows of East and West Germany (ISSP samples) and of four territories outside the registry are left out.
