# Countries

One folder per country, named by its ISO 3166-1 alpha-3 code (`BRA`, `NGA`, `JPN`). The folder is the history of lyric collection for that country ([decision 0003](../docs/decisions/0003-country-folders-and-run-records.md)).

```
countries/<ISO3>/
  runs/        one JSON file per collection run, written by the command that ran
  campaigns/   two JSON files per campaign: one when it opens, one when it closes
  scoring/     one JSON file per topic scoring run, written by `songs score collect`
  notes.md     known gaps and their causes (optional, written by people)
```

A folder appears with the first run of its country.

## Where the data of a country is

This folder holds only the history. The songs of a country are in the data folder, never in Git:

```
lyrics/<ISO3>/songs/<run id>/     artists.parquet, songs.parquet, links.parquet, _MANIFEST.json
```

Each run writes the full tables of the country to a new folder, and the name of the folder is the `run_id` of its run record. The newest folder that has a manifest is the current state of the country. [`docs/standards/data_layout.md`](../docs/standards/data_layout.md) gives the columns of each table and the fields of the manifest.

## Before a run

Read what already ran, so the same job does not run twice:

```bash
uv run songs lyrics plan BRA
```

The plan lists each source that can serve the country. For a source that already ran, it shows the last run: date, route, duration, delay, limits, requests sent, songs accepted of songs attempted, rejections by reason, and limits that were hit. Then it shows what the last closed campaign said to try next. `uv run songs lyrics history BRA` lists every run, with its duration and its campaign.

A run that repeats a complete run is refused before any work. The same job is the same country, route, source, bulk file, request delay, artist limit and song limit. To run it again, change a setting or give a reason; the reason goes to `notes` of the new record.

## Campaigns

A campaign is one effort with a goal for one country, for example "add songs before 1990". It is made of several runs. Open the campaign before its first run and close it after its last run:

```bash
uv run songs lyrics campaign open BRA --goal "Add songs before 1990"
uv run songs lyrics campaign close BRA --outcome complete --next-time "Raise the song limit from 5 to 20."
uv run songs lyrics campaign list BRA
```

Each run that starts while the campaign is open carries its id in `campaign_id`. Nobody types the list of runs. A country has at most one open campaign.

The close command refuses an empty `--next-time`. That text is what a later campaign reads first, so write what to try next, or why no more work is useful. The outcomes `stopped` and `abandoned` also need `--reason`.

Close a campaign as `stopped` when its songs failed a check after its runs, for example the roster check. While the newest campaign of a country is `stopped` and `songs_after` is more than `songs_before`, the rule for eligible songs leaves out every campaign song (route `dump_name`) of the country with the reason `held_country`. The older songs of the country stay eligible. A stopped campaign that added no songs holds nothing. To end the hold, fix the cause and close a later campaign as `complete` or `abandoned`. On 2026-11-24, 14 countries were held with 1,928 campaign songs. The rule gave 1,899 of them the reason `held_country`; the other 29 songs (PHL) have the earlier reason `artist_country`.

A campaign has two files in `countries/<ISO3>/campaigns/`: `<campaign id>_open.json` and `<campaign id>_close.json`. Each file is written one time and never changed. A campaign with no close file is open. The name of a campaign never appears in a folder name of the data.

| Field | File | Meaning |
| --- | --- | --- |
| `iso3` | both | Country code |
| `campaign_id` | both | Time the campaign opened in UTC, `YYYYMMDDTHHMMSSZ` |
| `goal` | open | What the campaign must reach |
| `opened_utc` | open | Time the campaign opened |
| `songs_before` | open | Songs of the country at the start. The command reads the newest songs folder; `--songs` gives the number by hand |
| `closed_utc` | close | Time the campaign closed |
| `songs_after` | close | Songs of the country at the end |
| `outcome` | close | `complete`, `stopped` or `abandoned` |
| `reason` | close | Why the campaign stopped |
| `next_time` | close | What the next campaign must try |

## Run a campaign

This is the order of steps for one country or for several. Each step is one command. A command that takes countries accepts a list, for example `BRA NGA`. The examples use `BRA`.

1. Read the plan. It shows the last run of each source and what the last campaign said to try next:

   ```bash
   uv run songs lyrics plan BRA
   ```

2. Pull the folders that the campaign needs: the songs of the country, its scores, the dump of each of its sources and the Discogs catalog. A folder that is complete on this disk is not downloaded again:

   ```bash
   uv run songs data pull BRA
   ```

3. Look at the thin decades. The command shows, by decade, the songs that the country holds and the Discogs tracks that it lacks. `--years` shows one year or one range of years:

   ```bash
   uv run songs lyrics gaps BRA --years 1960-1969
   ```

4. Estimate what each dump on this disk adds. The command writes nothing:

   ```bash
   uv run songs lyrics survey BRA --years 1960-1969
   ```

5. Run the campaign. It estimates each dump, opens a campaign, imports the dumps that add songs, and leaves the campaign open:

   ```bash
   uv run songs lyrics campaign run BRA --goal "Add songs before 1970" --years 1960-1969
   ```

6. Read the report. It holds counts only: the runs, the songs not added by reason, the songs by decade, and the songs that wait for scoring:

   ```bash
   uv run songs lyrics campaign report BRA --years 1960-1969
   ```

7. Close the campaign. Write what the next campaign must try:

   ```bash
   uv run songs lyrics campaign close BRA --outcome complete --next-time "Raise the Discogs coverage of the 1960s."
   ```

8. Publish the new songs folder and its inputs to the bucket:

   ```bash
   uv run songs lyrics publish BRA
   ```

9. Audit the run records against the bucket. It takes about 3 minutes:

   ```bash
   uv run songs lyrics audit
   ```

10. Open the pull request with the new run records, the campaign records and the coverage page. Each run writes the coverage page again, so it is already current. Use the report of step 6 as the body of the pull request.

What the commands do:

- A campaign run opens no campaign and writes nothing when the estimates of all dumps of the country sum to fewer than `--min-songs` songs. The default is 25 songs.
- When the country has an open campaign, the runs join it. The goal of the command is not used.
- A dump that ran before runs again when the estimate says that it adds songs. The estimate is the reason in the run record.
- A dump run adds every match. It cannot aim at a decade. `--years` changes only what the goal, the report and the survey show.
- After the first import, each remaining dump is estimated again on the new songs folder, because an earlier import can take its tracks.
- No command calls a model. A person starts topic scoring.
- Each import writes the full tables of the country to a new folder.
- A song is published when it is in the newest complete songs folder of its country, that folder passes `songs data check` in the bucket, and its run record is on `main`.

### Artists with no Discogs id

A roster name with a homonym mark of Discogs, such as "WizKid (4)", is the full name of one Discogs artist. A roster artist with such a name and no Discogs id gets the id of that artist (`by_mark`), with no other condition, and a dump credit "WizKid" is a credit of it. Every other roster artist with no Discogs id gets one when exactly one Discogs artist has the same name key. No other roster artist may hold that id. A release of the country must credit that Discogs artist, so an artist of another country with the same name gets no id. When several Discogs artists have the name key, the roster artist gets the id of the one that two or more releases of the country credit, when these are at least 0.5% of its releases and no other of them has a release of the country, or when the next of them has fewer than one fifth of its releases of the country (`DOMINANCE`). When neither holds, the roster artist gets the id of the only one whose Discogs profile starts by stating the country itself. When exactly one Discogs artist has the name key and no release of the country credits it, the roster artist still gets its id when the key has two words, or 8 letters or more (`by_only_name`): the roster gives the country and the name gives the artist. This rule does not apply to a roster artist with the tag `source_profile_unverified`. Only a lyric site gives the country of such an artist, and on 2026-11-29 the rule brought 361 songs of 4 artists of the USA into NGA through such names. Run `songs lyrics roster-check --write` after an import with this rule. Two roster artists of the country with the same name key get the same id. On 2026-11-25, in a sample of 50 artists of the Spanish-speaking countries that got an id by the last three rules, 48 were right and 2 doubtful. These rules brought in, for example, Luis Miguel, Alejandro Fernández, Mecano and Ricky Martin. The share keeps out a world star with a few local releases, such as Madonna for DZA. On 2026-11-24, in a sample of 100 such pairs in 22 countries, 1 was wrong and 4 were doubtful; with one release of the country as the minimum, 3 of 16 were wrong. The file `resources/lyrics/discogs_countries.csv` lists the release countries of Discogs that count for each country; a state that no longer exists, such as the USSR, counts for each country that followed it. The songs of the artist still need a title match with a track of that artist. The links of these songs carry a match method that ends with `_artist_by_name`. The import writes the Discogs id of such an artist to the roster of its new folder (`discogs_artist_id` in `artists.parquet`), for each artist that gets a song or that has a link of an earlier import. The match method of the links still shows that the id was found by name.

### Other names of an artist

A dump can credit a roster artist under another name: "Jesse y Joy" for the roster artist "Jesse & Joy", or "Camarón de la Isla" for "El Camarón De La Isla". A roster artist with a Discogs id also matches a dump credit under each name variation of that Discogs id, each name that a release credits it with, its name with or without a leading article (el, la, los, las), its name without an inner "y", "and" or "e", and its name without text in brackets (`dump_match.variant_keys`). Such a name must have 4 characters or more, must not be the name key of a roster artist of the country, and must come from one Discogs id only. A name of one word must also be the name key of no other Discogs artist, because a name such as "Soraya" is the name of many artists. A dump name whose `dump_match.spelling_key` is the spelling key of the names of one Discogs id only is a name of that artist too. The spelling key joins two transliterations of one name: it drops the apostrophes, writes Cyrillic in Latin letters, joins letter groups such as "kh" and "x", and keeps the consonants of each word, so "Sherali Jo'rayev", "Sherali Juraev" and "Шерали Жураев" share one key. A name of one word, or of fewer than 6 key letters, has no spelling key. The apostrophe letters of Uzbek Latin (ʻ, ʼ) count as apostrophes in every name key. A dump credit "A (B)" whose two parts are in two scripts, such as "Bird Thongchai (เบิร์ด ธงไชย)", gives A and B as other names of that dump artist: the dump build writes them to `artist_names.parquet` (`dumps._TWO_SCRIPT_ALIASES`). The songs still need a title match with a track of that Discogs id. On 2026-11-25 a sample of 40 artists of the Spanish-speaking countries with the most songs from these names gave 33 right and 7 doubtful; of the songs that MEX would add, 780 came under another name.

### Artists on no roster

A large artist of a country can be on no roster, and then no dump song of it can be added. At campaign time, `songs.stage_00_ingest.discogs_roster` finds Discogs artists with strong home evidence, and the survey and the import treat them as roster artists with a Discogs id. Such an artist has at least 5 releases as a main artist in a release country that is a home of this country only, these releases are at least 80% of its main releases with a release country, the start of its profile states no other country, and fewer than half of its main releases are Classical or Non-Music. A release of the USSR does not count, because the USSR is a home of 16 countries. An artist whose Discogs id is on any roster, or whose name key is on the roster of the country or on another roster without a Discogs id, is left out. Only an artist that gets a song joins the roster of the new folder, with the country tag `discogs_home_releases`. The manifest counts these artists (`artists_added_by_discogs_home_rule`), the run record names them in its notes, and the survey gives `would_add_new_artists`. On 2026-11-24 the rule would add about 4,900 songs of 392 artists to 16 of 22 thin countries; most are in TUR (3,476 songs) and UKR (1,108 songs). In a sample of 120 artists of the rule, 3 were of another country, 2 were doubtful, and 6 were not song artists (instrumental or DJ acts).

A second rule starts from the dump of the campaign (`discogs_roster.dump_artists`). It reads only the credited names and the song ids of the dump, never the lyric text. A credited name with at least 10 songs in the dump looks for a Discogs artist with the same name key, the same loose key, or the same spelling key (see "Other names of an artist") when no other credited name of the dump has that spelling key. The loose key is the key without text in brackets, without the words "y", "and", "e" and "et", and without spaces, so that "Alexis y Fido" finds "Alexis & Fido". The name is left out when its key is on the roster of the country, or on the roster of another country that the source of the dump serves, with a Discogs id. A roster of a country that the source does not serve does not count: the German electronic act "Olympic" does not stop the Czech band "Olympic (2)" in the Czech dump `karaoketexty`. A source of every country (`genius`, `lrclib`) keeps every roster. The name is also left out when its key is on another roster with no Discogs id and the Discogs artist has a release in a home of that country only, because that roster artist can get the id by name. A release in "Czechoslovakia" or "Yugoslavia" is in a home of several countries, so it does not stop a Slovak singer on the Czech roster. A Discogs artist gets a country when the start of its profile states exactly that country. It also gets a country when its profile states no country, its top release country is a home of that country only, and at least 3 of its main releases are there. The Classical and Non-Music filter, the list of entries that name no performer, and the rule that no roster may hold its id apply as above. When several Discogs artists get a country, the one with at least 5 times the home releases of the next wins. Otherwise the name gets no artist. The roster name is the credited spelling, so that the dump songs match it. Such an artist joins with the same country tag `discogs_home_releases`. On 2026-11-25, on the musica dump, the rule would add 2,444 songs to MEX, 2,142 to ARG, 1,341 to ESP, 143 to URY and 72 to ECU. In a sample of 80 artists of an earlier version in 8 countries, 69 were right, 11 were doubtful and 1 was of another country. Most wrong artists have a career in a large market, for example a Guatemalan band with most of its releases in Mexico.

### Artists of another country

Some rosters hold artists of other countries. `uv run songs lyrics roster-check` applies one automatic rule to every roster and prints the counts. It takes about 10 minutes and reads only. With `--write`, it writes the table `clean/quality/artist_country/<YYYYMMDD>/artist_country.parquet` in the data folder.

The rule looks at each roster artist with a Discogs id, also an id found by name. The artist gets the decision `other_country` only when three conditions hold: the start of the Discogs profile states another country, the same text has no word of a home country, and fewer than 20% of the releases of the artist are in a home release country while another country has the most releases. Every other artist gets `keep`. No person checks a row. The tracked list `resources/lyrics/artist_countries.csv` wins over the table for an artist that it names. For the rules of "Artists on no roster", an artist that the tracked list gives another country is on no roster, so the country that the list names can take its Discogs id. An import of a dump does not add a song of an artist with `other_country` in the newest table, or of an artist that the tracked list gives another country; the run record counts the song as `artist_other_country`. The rule for eligible songs leaves out the songs that the country already holds of such an artist, with the reason `artist_country`. The United States is a home of Puerto Rico for the profile words (`ALSO_HOME`), because many Puerto Rican artists live and record in New York. On 2026-11-25, without it, 2 of the 3 `other_country` decisions for PRI were wrong, among them De La Ghetto with 300 songs. [The data layout](../docs/standards/data_layout.md) gives the rule in full and the columns of the table. The country words are in `resources/lyrics/country_words.csv`.

### Copies of a held text

The same lyrics from a second source differ in punctuation, spacing or case, so their hash is not the hash of the held text. An import compares the texts on a key instead: the text in lower case with only its letters and digits, of any script (`songs.common.lyric_hash`). An import does not add a song that is a text copy of a song that the country holds, or of a song that the same import adds. A song is a text copy of another song when one of two conditions holds:

- The two kept texts are the same, for any two artists of the country.
- The two songs have the same roster artist, and the first 300 kept characters are the same.

A kept text of fewer than 30 characters has no key and is never a copy. Of two copies in one import, the import adds the song with the lower `source_song_id`. The run record counts each song that the import holds back as `held_text`. The survey estimate uses the same rule, so it does not count these songs. The rule reads the text of each held song of the country and of each song that the import would add, not the text of the whole dump. On 2026-11-24 this added about 35 seconds to an estimate of the `lrclib` dump, and the held songs of a country with 1.5 million songs take about 35 seconds more.

### Close title matches

A dump song can match a Discogs track of its artist only by close spelling: the loose title keys are 90% similar or more (`CLOSE_CUTOFF`), for example "Tu Tenias Razón" and "Tu Tenia Razon". An import adds such a song when both titles hold the same numbers in the same order (`dump_match.same_numbers`). A song whose numbers differ, such as "Saludo 2010 (En Vivo)" and "Saludo 2004", stays out with the class `close`. A decision in `resources/lyrics/reviewed_close_matches.csv` wins over the rule for its track: `reject` keeps a song out, and `accept` adds it. The link of such a song has the match method `dump_discogs_close_title` and its similarity as the score. On 2026-11-25, a sample of 130 close matches of the `musica` dump (70, in DOM, URY, ECU, PAN, CRI, NIC, PRY and SLV) and the `lrclib` dump (60, in ECU and URY) gave these counts: the rule added 126 songs, of which 2 were another song ("No hice nada" and "No dice nada") and 4 were doubtful. It kept out 4 songs, of which 2 were wrong and 2 were right with a track number in the dump title.

### Titles in two scripts or two spellings

A dump title and a Discogs title of one song can differ in script or in spelling: an Arabic title against its Latin transliteration, or two Arabic spellings of one word. When no exact or loose title key matches, an import looks for a track of the same artist in three steps (`bridge` in `dump_match.match_discogs`):

1. A dump title with two scripts around " / ", such as a Thai title and its Latin form, matches a track by one of its parts.
2. The fold key (`dump_match.fold_key`) is the loose key with no spaces and with one letter for each pair of Arabic letters that spellings exchange (ة and ه, ى and ي).
3. The skeleton key (`dump_match.skeleton_key`) joins a Latin title and a title in Arabic, Bengali, Devanagari, Sinhala or Ethiopic script. It keeps one letter for each group of consonants and drops the vowels. It needs 4 letters or more, and the two titles must be in different scripts.

A fold key or a skeleton key names a track only when one title of the artist has it. The link of such a song has the match method `dump_discogs_bridge_title` and the score 90. On 2026-11-28, a sample of 139 such songs (70 with an Arabic title, 12 Thai, 57 Latin to Ethiopic, Sinhala, Bengali or Devanagari) gave 135 right, 1 wrong and 3 doubtful. The wrong song had a skeleton of 4 letters. The key does not join artist names: in a test of 2026-11-27, 4 of 45 Arabic name pairs were right.

### MusicBrainz as the secondary catalog

Use Discogs first for each of three decisions.

| Decision | Use MusicBrainz when Discogs gives no answer |
| --- | --- |
| Artist country | Use one country from the current artist area. Ignore birth, formation, and end areas. Store the artist MBID and the country tag `musicbrainz_artist_area`. A one-to-one Discogs artist URL joins the two catalog names under the same roster ID. |
| Track | Match one recording of the identified artist by its loose title key. Reject ambiguous recordings and titles shared by artists of the same name. Store the recording MBID and the method `dump_musicbrainz_recording`. A recording can have no year. Existing text, artist, and track exclusions still apply. |
| Year | Use the first release year of the identified recording. Store `year_source=musicbrainz` and `year_basis=artist_title_match`. Keep the Discogs release and track index when only the year comes from MusicBrainz. |

Use `--discogs-only` for a dump import that must use Discogs alone. The roster check also reads the current area of MusicBrainz entrants. It reports unresolved areas separately. For text copies, the strongest verified link wins after the shared eligibility checks. A Discogs track ranks first, a verified MusicBrainz recording ranks second, and a source-only link ranks last. [Decision 0018](../docs/decisions/0018-discogs-first-musicbrainz-second.md)

Use `--verified-catalog` for a dump import that needs a confirmed artist country and a catalog year on every new song.

The estimate of 2026-11-30 (`songs.stage_00_ingest.dump_match.survey`, read only): BRA 9,905 songs from `letras`, TUR 2,255 from `lrclib` and 1,065 from `genius`, IDN 1,265 and 467, NGA 285 and 100. Most of them are from 2010 or later. Rule 4 left out 1 of 1,072 songs in a test with TUR and `genius`. The language of the text is an independent check: in TUR with `genius`, 92% of the 1,070 songs that the rule adds are in Turkish, against 51% of the 5,496 other songs with no track. In IDN with `genius`, 70% of the 469 songs are in Indonesian or Malay and 29% in English, against 3% and 73% of the 15,316 other songs.

### A year for songs that the country holds

A song from the old pipeline can have no year, and a song with no year enters no panel. `uv run songs lyrics date-held <ISO3>` gives a year to such songs. It writes a new songs folder and one run record with the route `held_title`. It adds no song and removes no song.

Use `--catalog-only` to take years from linked Discogs tracks and MusicBrainz recordings only.

A song takes the year of the first source in this list that has it. The columns `year_source` and `year_basis` of the song state the source.

| Order | Source of the year | `year_source` | `year_basis` | Agreement with the Discogs year |
| --- | --- | --- | --- | --- |
| 1 | A Discogs track of the roster artist, by the title rules of an import: the exact key, the loose key and the bridge. Only for a song with no Discogs link. The song gets a link with a match method that starts with `held_` | `discogs` | `discogs_earliest_release` | It is the Discogs year |
| 2 | The first release date of one recording under the identified MusicBrainz artist | `musicbrainz` | `artist_title_match` | See the comparison in decision 0018 |
| 3 | A song of the Genius dump with the same artist key and loose title key: the earliest year that the dump prints | `genius` | `artist_title_match` | Within 1 year for 82% of 6,145 songs in 53 countries, same decade for 86% |
| 4 | The year that the dump of the own source of the song prints for its `source_song_id` | the source key, for example `songnu` | `source_printed_unverified` | Within 1 year for 76% (`karaoketexty`, `nashe_com_ua`, `pisni_org_ua`) to 93% (`stixoi`) |
| 5 | A song of the same artist and title in the kept iTunes answers: the earliest release date. Only for an artist that iTunes dates well | `itunes` | `artist_title_match` | See below |

The agreement was measured on 2026-11-30 (sources 2, 3 and 5) and on 2026-11-29 (source 4), on the songs that have a Discogs year and a year of the source. A song with a Discogs link whose track has no year takes part in sources 2 to 5 and keeps its link. The sources `todotango` and `zemereshet` print the year of composition (`dump_match.COMPOSITION_YEAR_SOURCES`), so source 4 does not read them. Every analysis reads these years as it reads a Discogs year. An analysis that needs sure years can leave out the songs with the `year_basis` `source_printed_unverified` or `artist_title_match`.

**Musicdel page publication date.** The saved page gives the date of publication on the site. On 2026-12-09, the test compared it with 514 catalog-linked song dates in Iran. Ten dates were within 1 year and 16 were within 2 years. This date is outside the release-year source order.

A song from the old pipeline can also have no title, and a song with no title gets no year from sources 1, 2, 3 and 5. The command takes the title from the newest dump of the source of the song: the dump row with the same `source_song_id`. Some dumps keep other ids than the old pipeline did (`letras`, `fnanen`, `musica`, `parolesnet`). For them the dump row of the same page counts: the same path of `song_url` and the same name key of the artist. On 2026-11-30, 53,951 songs had no year and no title, and the page gave a title to 6,984 of them (`letras` 3,463, `fnanen` 3,073, `musica` 216, `parolesnet` 212). For 2,277 of 5,740 `letras` pages the artist of the page had another name key than the roster artist: such a song gets no title.

A name can belong to two artists, and the old pipeline took a song by the name of its artist. So source 2 checks the artist: MusicBrainz links an artist to its Discogs artist, and the roster has the Discogs id of most artists. When MusicBrainz has the title only under another artist with the name, the song gets no year from any source. Its reason in the run record is `other_artist_of_name`. `uv run songs lyrics date-held <ISO3> --recheck` also looks up again each song that has a MusicBrainz year: a song that gets no year now loses its year. On 2026-11-30, 22,790 songs in 87 countries had a MusicBrainz year by the name alone. For 18,191 of them an artist with the name had a link to the Discogs artist of the roster. The check took the year from 1,304 songs (ITA 893): for example, ITA held the songs of two Korean groups under Italian artists with the same names. On 181,017 songs with a Discogs year in 10 countries, the check kept 180,582 MusicBrainz years, and the agreement within 1 year was 88.5% without the check and 88.6% with it. Sources 3 and 5 know an artist only by the name.

`uv run songs lyrics itunes-years <ISO3> [<ISO3> ...]` asks the iTunes search service for the songs of each artist that has a song with a title and no year. It sends one request for each artist name, 3.1 seconds apart, and keeps each answer in a new `raw/itunes/<YYYYMMDD>/`. It asks no name twice. One answer has at most 200 songs. iTunes often has the date of a later release: in a test with 360 artists of 8 countries, its year was within 1 year of the Discogs year for 64% of 5,611 songs. So iTunes gives a year only for an artist that it dates well: iTunes has 5 or more songs of the artist that have a Discogs year, and its year is within 1 year for 80% of them or more (`year_lookup.ITUNES_MIN_KNOWN`, `ITUNES_MIN_SHARE`). With each song left out in turn, this rule kept 2,098 of the 5,611 songs. The year was within 1 year for 91% of them and in the same decade for 94%.

iTunes holds most artists of Arabic or Persian script under a Latin name: the search for "أحمد سعد" answers with the songs of "Ahmed Saad". So for an asked name with no Latin letter and no song under that name, the songs of the one Latin artist name that has more than half of the songs of the answer count (`year_lookup.answer_artist`). A title then finds an iTunes song as a title finds a Discogs track (see "Titles in two scripts or two spellings"): the same loose key, else the one title with the same fold key, else the one title in another script with the same skeleton key (`year_lookup.title_lookup`). The gate of 5 known songs and 80% stays. On 2026-12-15, with each song left out in turn, in 12 countries (EGY IRN LBN IRQ SAU MAR DZA UKR BGR PER THA KEN), the gate kept 1,184 songs with a Discogs year, against 346 before. The year was within 1 year for 89% of them and in the same decade for 94%. Before the change, the rule threw away 197 of the 274 EGY answers with songs.

A song of `lyricstranslate` from the old pipeline often has no title, and no dump of that source exists. Its page address holds the title in Latin letters: `<artist>-<title>-lyrics` (`year_lookup.address_titles`). The artist part is the name key of the artist when it is in Latin letters and the address starts with it, else the words at the start that all addresses of the artist share, when it has 3 addresses or more. A title of fewer than 4 letters is left out, because the address drops short words: "With You" becomes "you". The song keeps this title in small letters when it gets a year. On 2026-12-15, in 16 Arabic-speaking countries and Iran, the address gave a title to 10,749 of 13,116 such songs. Of 491 songs with a Latin title, the address title had the same fold key for 76%; most of the others lack a short word or the end of a long title. On 1,302 songs with a year (from any source) in 11 of the 12 countries above, the address title found a dated Discogs track of the artist, and its year was within 1 year for 82% and in the same decade for 86%.

`uv run songs lyrics date-held <ISO3> --re-release` gives an independent year to the songs that the old tagger flagged `re_release` because their one Discogs release is a compilation, a live album or a reissue. It reads the rows with `re_release` true, a year of 1990 or later (`dump_match.RE_RELEASE_FROM`) and `canonical_song_id` equal to `song_id`. It skips the Discogs match and the year that a source prints, because neither is independent of the row. MusicBrainz, the Genius dump and iTunes (through its gate) give the independent year, in that order. A row is written when that year is within 1 year of the row year (`confirmed`) or earlier (`earlier`): the new year is the earlier of the two, with the `year_basis` `independent_first_release`, and `re_release` stays true. A later year by 2 years or more writes nothing (`later_year`). The run record counts the rows by kind. On 2026-12-15 the eligibility rule left out 79,032 such rows; MusicBrainz and Genius gave an independent year to 29,798 of them: 18,740 within 1 year, 8,259 earlier by 2 years or more and 2,784 later. In hand checks of 50 rows each, 46 confirmed rows were right, and 42 earlier rows were right with the independent year, against 41 songs that were already eligible.

### Songs of a confirmed dump credit

Since 2026-12-15, an import also adds a song of a roster artist that has no catalog track (class `no_track`), when its dump credit is confirmed as that artist (`dump_match.confirmed_credits`). A dump credit is one artist id of the dump. A credit is confirmed when at least 3 of its songs of the roster artist (`MIN_CREDIT_MATCHES`), and at least 20% of them (`MIN_CREDIT_SHARE`), have the title of a Discogs track or of a MusicBrainz recording of the artist. A held song or a linked track with that title counts too. The share keeps out a large artist of another country that shares a few titles with a small local artist by chance. The roster artist needs a Discogs or MusicBrainz id. An artist with `other_country`, an artist that the tracked list gives another country, and an artist with the tag `source_profile_unverified` take no part.

The song takes its year from the sources of `date-held`, in the same order and with the same `year_source` and `year_basis`: MusicBrainz, the Genius dump by artist and title key, the year that the dump of the song prints (not for `todotango` and `zemereshet`), and the kept iTunes answers. For the iTunes gate (5 known songs, 80% within 1 year), the known songs of an artist are the songs of the dump with a Discogs track and the songs that the country holds with a Discogs year. A song with no year stays out with the class `confirmed_credit_no_year`. `uv run songs lyrics itunes-years <ISO3> --confirmed-artists 300` asks iTunes for the 300 roster artists that can have a confirmed credit: a Discogs or MusicBrainz id, 3 or more held songs with a catalog link, most linked songs first (`dump_match.confirmed_artists`). It reads no dump. The raw layout allows one folder for each source and day, so a second iTunes run of one day takes the next free day name with `--day`. Of the songs of one roster artist with one loose title key, only the first enters. The link of the song has no catalog track and the match method `dump_confirmed_credit`, so it ranks last for text copies. All other exclusions of an import still apply. `--verified-catalog` turns the rule off. The survey uses the same rule and reports `would_add_by_confirmed_credit`. The manifest counts `dump_songs_added_by_confirmed_credit` and `dump_songs_confirmed_credit_no_year`. [Decision 0019](../docs/decisions/0019-confirmed-credit-songs.md) (draft).

Most dumps print no year. On 2026-12-15 these dumps printed a year for some songs: `afrikalyrics`, `aghanylyrics`, `genius`, `giitaayan`, `hngn`, `jyrics`, `karaoketexty`, `kasilyrics`, `lacoccinelle`, `lieder_net`, `lingala_cd`, `loibaihat`, `musica`, `nashe_com_ua`, `paroles2chansons`, `parolesnet`, `pisni_org_ua`, `songnu`, `stixoi`, `tamil_songs_corpus`, `todotango`, `wikimizik` and `zemereshet`. `lrclib` and the local dumps such as `navahang`, `tkaraoke`, `altkia`, `kyrgyzaudio`, `matinder`, `uztext`, `hopamviet` and `lyricsmy` print none, so their songs need a Genius, MusicBrainz or iTunes year.

The read-only estimate of 2026-12-15 (`lrclib` in ROU, MYS and NIC, `genius` in MLT and NIC) gave these counts. ROU: 178 songs with a year, 2,062 confirmed songs with no year. MYS: 31 and 1,661. NIC: 0 and 18. MLT and NIC with `genius`: 0. A sample of 90 added songs (80 ROU, 10 MYS) gave 88 right, 2 doubtful (a cover version, an artist of unclear country) and 0 wrong. The year was compared on the songs of confirmed credits that have a Discogs year: the Genius year was within 1 year for 10 of 11 songs, and in the same decade for 11 of 11. The MusicBrainz year was within 1 year for 51 of 72 songs (71%) and in the same decade for 83%. No added song of the estimate took a MusicBrainz year. The sample was small because the processor was busy with imports.

A spot check of 40 of the 672 confirmed songs of the imports of 2026-12-15 passed the artist and country bars (36 right, 1 wrong, 3 doubtful) but failed the year bar: 8 of 11 years that could be judged were right (73%). Most wrong years were the Genius year of a later live version, translation or re-recording. Since then, a confirmed song whose title marks a version, or whose title or text marks an unreleased take, stays out as `confirmed_credit_variant` (`dump_match.not_first_release`). This refuses 702 of the 3,123 confirmed songs of 2026-12-15 (22%). `songs lyrics drop-confirmed <ISO3> --day 20261215 --write` removes them from the songs folders. A guard on years later than the last Discogs year of the artist was tested and not kept: the Discogs years of active artists stop early, so it refused many right years.

When no other source dates a confirmed song, the album that the dump prints for it gives a year: the earliest year of a Discogs release of the song's Discogs artist with that title (`year_source` `discogs_album`, `year_basis` `artist_album_match`, `dump_match.album_year`). A compilation, a title of a collection or a live record, and a title that a single or an EP of the artist also has give no year. On held songs with no Discogs track link and a year from another source, in ROU, PRI, EGY, THA, NGA and MYS, the album year was within 1 year for 87.7% of 171 songs, and for 92.6% of the 136 songs with a MusicBrainz year. PRI was lowest, at 77.9% of 77 songs. Draft 0019 gives the details.

### Artists named in another script

Since 2026-12-15, an import also matches a dump artist whose name has Han, kana or Hangul letters to a roster artist whose roster name has none (`dump_match.script_bridges`). The `mojimlyrics` dump names Chinese artists in Chinese script, and the rosters name them in Latin letters, so the name key alone found almost no roster artist. The evidence of Discogs comes first; MusicBrainz counts only when Discogs gives no answer. Name: every catalog artist whose name, name variation or credit name (`anv`) is the dump name is the roster artist or one of its aliases. Titles: of all catalog artists, the one that shares the most titles in those scripts with the dump artist shares 5 or more (`MIN_SCRIPT_TITLES`) and twice the titles of any other artist (`SCRIPT_DOMINANCE`), and it is the roster artist or one of its aliases. A title that 50 or more catalog artists have, and the placeholder artists "Various" and "Unknown Artist", count for nothing. A generic dump name such as "album lyrics" shares titles with many artists, so no artist dominates and no bridge forms. When the dominant artist is on no roster of the country, the dump artist is someone else, also when a name variation points to a roster artist (`other_artist`). Two roster artists for one dump name give no bridge (`more_than_one`). The bridge only names the roster artist: each song then passes the usual rules (a Discogs track, a MusicBrainz recording or a confirmed credit, `other_country`, text copies, one song per artist and loose title). The match method of such a song ends with `_artist_by_script` (before `_artist_by_name`). `--verified-catalog` turns the bridge off. The survey reports `would_add_by_script`, `artists_by_script` and `artists_refused_by_script`; the manifest counts `dump_songs_added_artist_by_script` and `dump_artists_by_script`. For a confirmed-credit song, the year that the dump prints is the earliest year of all dump songs with the same artist key and title key, because `mojimlyrics` has one page for each release of a song. [Decision 0022](../docs/decisions/0022-artists-named-in-another-script.md) (draft) gives the measurements.

### Limits of a campaign

An audit on 2026-11-24 read the 978,744 songs that campaigns added to 74 countries. It found these limits. Read them before you report the result of a campaign.

- `rows_added` is not the number of new lyrics. About 72% of the added songs were a new text with no doubt. About 19% had the same text as an older song of the same artist in the same country, when only letters and digits are compared.
- Until 2026-11-24, an import held back a text only when its hash was the same as the hash of a held text. The hash changes with punctuation and with small differences between two sources, so the same lyrics from a second source passed this check. Since then, an import also holds back a text copy (see "Copies of a held text"). The copies that earlier imports added stay in their folders. `uv run songs lyrics copy-check --write` lists them in `clean/quality/text_copies/<YYYYMMDD>/`, and the rule for eligible songs leaves them out with the reason `text_copy`. The check also lists the older songs that are copies, because the duplicate checks of the old pipeline found only some of them. A campaign song represents a group of copies only when another rule leaves out every older song of the group. On 2026-11-25 the dry check marked 215,006 of the 990,307 campaign songs and 604,711 of the 4,295,956 older songs.
- The title checks cannot see an older song that has no title. In the audit, 53% of the older songs had no title, and 95% of the older copies were such songs. The text copy check needs no title.
- A title with a suffix after a dash, such as "- Remastered" or "- Live", counts as a new title. In the audit, about 2% of the added songs repeated the text of another added song of the same artist. The text copy check now holds back such a song when its text is a copy.
- Until 2026-11-24, the match gave each dump song every name of its artist id. In the Genius dump, 4,086 ids hold the primary names of unrelated artists (282,810 songs). For example, id 353676 holds Nicki Minaj, Rosa Linn, KIDZ BOP Kids, Mura Masa, Magic System and Kygo. So a song could go to a roster artist that it does not credit: about 1,880 campaign songs did. Since then, the songs of an id with two or more primary names of different keys get only their credited name. `uv run songs lyrics credit-check --write` lists the songs that earlier imports added this way in `clean/quality/uncredited_songs/<YYYYMMDD>/`, and the rule for eligible songs leaves them out with the reason `uncredited_song`. On 2026-11-24 the dry check marked 1,870 of the 990,307 campaign songs.
- About 2% of the added songs have a text that another country also holds. Most are one artist on the rosters of two countries.
- About 78% of the added songs belong to an artist whose Discogs id was found by name. In a sample of 30 such artists, 27 were right for their country.
- The dumps `lrclib` and `genius` hold the lyrics of a song under each recording of it. An instrumental recording of a standard can get the lyrics of the song.
- A remaster or a live version can give a song a year that is too late, because the year comes from the matched Discogs track.
- A dump campaign adds little to a country with a small roster or with few Discogs ids. On 2026-11-24 the survey estimate for the 30 best countries with no campaign was about 16,600 songs in total. Such a country needs a new source first.

After a campaign, report the `held_text` count of each run record next to `rows_added`.

### Lessons of the musica campaigns of 2026-11-25

Four rounds of the `musica` dump for the 20 Spanish-speaking countries added 40,064 songs, about 6,460 of them from before 1990. A fifth survey added 0. Read these lessons before the next campaign with a dump that already ran.

- A rule change can make an old dump worth a new run. The first round only ran the import again with the rules of the week before, and it added 20,397 songs to 10 countries. After a change to the matching rules, run `songs lyrics survey` again for every country that a dump already served.
- The largest class of songs left out is `no_track`: the artist is on the roster with a Discogs id, but Discogs has no track with that title. A looser title match does not help. In DOM, 336 of 2,016 such songs had a Discogs title of the artist that was 50% similar or more, and almost all of them were another song.
- Most close title matches are the same song with a spelling error. A match whose numbers differ was the most common wrong match.
- A famous artist was often missing because its name had another form in the dump ("Jesse y Joy" against "Jesse & Joy"), because several Discogs artists had its name, or because it was on no roster. The rules of "Artists with no Discogs id", "Other names of an artist" and "Artists on no roster" now find most of them. Some are still blocked by a homonym on the roster of a country outside the Spanish-speaking world, for example Raphael (FRA), Yuri (JPN), Karina (KOR) and Lucero (USA).
- An artist with a career in a large market, such as Mexico or Spain, can get that country from its release counts. Such an artist goes to `resources/lyrics/artist_countries.csv`, which the import now reads.
- The small countries (BOL, CRI, ECU, GTM, HND, NIC, PAN, PRY, SLV) have large rosters with Discogs ids, but musica has songs for only a few of their artists. These countries need a new source, not new rules.
- 368 of the 39,986 songs of the first three rounds have a text that another of the 20 countries also holds. Most are duets, such as the songs of Leiva with artists of other countries.

### Lessons of the dump campaigns of 2026-11-26

Campaigns for 53 countries (the former USSR, the Balkans, Bulgaria, the Czech Republic, Slovakia, India, and the Portuguese- and Spanish-speaking countries) added 166,714 songs from the dumps we hold, in up to three rounds. A last round added 0 to 57 songs for each country. At least 32,500 of the new songs are from before 1990. BRA gained 70,113 songs (55,850 of them from `letras`), ESP 19,735, RUS 13,591 and MEX 9,080. Read these lessons before the next campaign.

- Clean every saved site first. Seven archives (`cuspajz`, `pesmarica`, `kyrgyzaudio`, `matinder`, `mediastar`, `georgianlyrics`, `geolyrics`) had raw pages only. Each now has a page reader in `site_pages.SITES` and a clean dump in the bucket. The `letras` clean dump (3.2 million songs) was in the bucket only and had never been matched.
- Check the countries that each source serves. The Russian dumps served only the Russian-language countries and the Balkan dumps did not serve MKD and SVN, so no campaign tried them there. A source entry must list every country with a real share of its songs.
- Transliteration was the largest gain after letras. The spelling key and the Discogs name variations brought in Cyrillic and Latin spellings of one artist: RUS gained 9,432 songs from `lrclib`, which had run before. A sample of 45 artists with the most songs under another name was right, except a band and its singer (Неприкасаемые and Гарик Сукачёв) and one cover version.
- The Uzbek apostrophe letter (ʻ) gave another name key than the plain apostrophe, so "Sherali Joʻrayev" of the roster never met "Sherali Jo'rayev" of the dump. Every apostrophe letter is now an apostrophe in a name key.
- A homonym on the roster of a country that a dump does not serve blocked a famous artist: the German act "Olympic" blocked the Czech band. Such rosters no longer block a dump name; Olympic joined CZE with 140 songs.
- Most songs of the Central Asian and Caucasian sites have no Discogs track, so the rule for songs with no year keeps them out: `uztext` added 2 songs of 3,841, `kyrgyzaudio` 25 of 7,062, `matinder` 293 of 6,562. These countries need another catalog of songs, not new matching rules. TJK, TKM, HND, PRY and TLS gained nothing.
- About 7% of the `letras` songs of BRA came through a close title match, and some of them are other songs ("Coração Vadio" matched "Coração Vazio"). A rule for close titles of letras is the next quality check.
- The famous-artist check of 1,236 artists in 30 countries found 709 covered. The gaps that remain are mostly in GEO, MOZ, UZB, ARM, MNE, MDA, AZE and KAZ, artists on the SUN or YUG roster (Ekatarina Velika, Агата Кристи), and roster artists that hold the Discogs id of a homonym (Rasta and Coby in SRB).

### Lessons of the new-rules pass of 2026-11-27

One round of `lrclib`, `genius` and the local dumps, with the rules of pull requests 108 to 136, added 180,423 songs to 14 countries whose last campaign came before those rules: GBR 61,495, DEU 37,025, JPN 19,594, ITA 18,836, POL 13,549, NLD 13,211, ISR 7,295, ROU 3,094, HUN 2,111, TUR 2,037, THA 661, IDN 631, MYS 502 and CYP 382. The USA was left out, because its estimate alone takes about 2 h 45 min. Read these lessons before the next campaign.

- Run a survey again after every change of the match rules, also for a country whose dumps are "used". The new rules found Hebrew, Japanese and Greek names of roster artists that carry a Latin name on Discogs: `hebrew_lyrics_hf` added 6,265 songs to ISR, where it had added 2,676 before.
- Most new songs are from after 2000. lrclib and genius add few songs before 1990 in any country.
- A sample of the largest groups of songs with another dump name was right, except a few cases: 13 songs of the Italian Nino D'Angelo went to the German Nino de Angelo, 53 songs of Yoko Ono to The Plastic Ono Band (GBR), and 38 Genius poem pages of A. E. Housman to song settings of his poems (GBR).
- `stixoi` serves CYP: it added 256 songs, all of Anna Vissi and Evridiki. `deungdutjai` added only 40 songs to THA. Its titles are in Thai script, and the Discogs tracks of Thai artists mostly have Latin titles, so 2,407 songs of roster artists find no track.

## Collect a lyric site

A site with no dump on this disk is collected first. Only a person starts the `dainutekstai` (LTU) collector:

```bash
uv run songs lyrics collect dainutekstai LTU --request-limit 200
```

What the command does:

- It reads `robots.txt` first. It sends no request that `robots.txt` disallows, and it counts each page that it skips.
- It waits 2 seconds or more between requests. `--delay` gives a longer wait. The delay of the source file and the crawl delay of `robots.txt` apply when they are longer.
- It retries a request when the site gives no answer or a server error. It waits 1 minute, then 5 minutes, then 15 minutes before the retries. A blank HTTP 200 page counts as `empty_page` and gets one request. It stops at HTTP 401, 403 or 429, a CAPTCHA, and after 3 pages in a row that still fail.
- `--artist-limit` and `--song-limit` bound new work. `--request-limit` counts all requests, including robots, indexes and retries.
- It writes `raw/dainutekstai/<YYYYMMDD>/` in the data folder: one lyric table and a manifest. It never writes over a folder, so a second run on the same day is refused.
- It writes one run record with the route `live`: the delay, the limits, the pages requested, the songs written, and the songs left out by reason. `rows_added` is 0, because the command adds no song to the country.
- A run that ends early keeps its songs. Its folder has a file `STOP`, so the dump is marked as incomplete.
- The next run continues a folder that has a file `STOP`. It reads only the songs that the folder lacks, and its new folder holds the songs of both runs. Its run record counts only the songs that it read.

The command prints the two commands that follow it. `songs dumps build` turns the raw folder into a dump, and `songs lyrics import-dump` adds the songs that match a Discogs track.

To collect a thin decade from a held dump, use the same year range for the survey and the import. For example, add `--years 1950-1959` to `songs lyrics import-dump`. The importer checks the catalog year after matching the track. The run record gives the requested range and counts matches with no year or a year outside that range.

## Read a saved site

Some sites are on this disk as saved pages, packed into `pages-*.tar.gz` parts. `songs dumps build` cannot read pages, so one command reads them first. `songs.stage_00_ingest.site_pages` reads the packed parts of every site, and one small module for each site reads its pages: `textpesenok`, `cuspajz`, `pesmarica`, `kyrgyzaudio`, `matinder`, `mediastar`, `georgianlyrics`, `geolyrics`, `gitimala`, `afghansonglyrics`, `aama` and `lyricslk` (`site_pages.SITES`). For example:

```bash
uv run songs dumps parse textpesenok raw/textpesenok/20261004/
```

- It reads the parts as a stream. It extracts no file to disk and sends no request.
- It writes a new folder `raw/<source>/<YYYYMMDD>/`: one lyric table, one table of the performers of each song, and a manifest whose input is the packed folder. It never writes over a folder.
- It prints the pages read, the songs written, and the pages left out by reason: an error status, a page that is not a song page, a page that does not decode, no lyric block, no artist, no title, an empty text, an instrumental marker, a second copy of a song.
- A title with the word "перевод" (translation) or "аккорды" (chords) gives the text kind `translation` or `chords`. `songs dumps build` leaves such a text out.

The command prints the `songs dumps build` command that follows it.

## Russian-language sites for other countries

Use the artist's country evidence to choose the country folder. Search the artist's local name and the names on their Discogs profile. On GeoLyrics, read both the Georgian song title and the Russian title on the artist index. Confirm the performer on the Discogs track. A sole release artist can supply the credit when the track has no separate performer. Keep a duet under review if its performers or country assignment are unclear.

For Naizust and Pesni.net, give the collector one `--seed-url` per selected song. It checks the site's robots file and reads only those song pages. Use the current Naizust host for the source key `tekstpesnionline`. Keep the original performed text. Compare the source URL, credited track, local title variants and normalized text against existing holdings. A later issue can verify a recording without establishing its first release year.

On 2026-11-27, six priority artists yielded 3 songs for Kyrgyzstan, 1 for Uzbekistan and 5 for Georgia. A second review of 64 GeoLyrics pages for Mgzavrebi and Nino Katamadze yielded 11 songs. The country already held 44 songs, and 9 pages still needed review.

## Run records

A collection command writes one record when it ends, also when it fails. Nobody writes or edits a record by hand, and a record is never overwritten. The file name is `<run id>_<route>_<source>.json`.

| Field | Meaning |
| --- | --- |
| `iso3` | Country code |
| `run_id` | Start of the run in UTC, `YYYYMMDDTHHMMSSZ` |
| `route` | How the lyrics were collected (list below) |
| `source` | Key of the site, archive or dataset |
| `state` | `complete`, `partial` or `failed` |
| `started_utc`, `ended_utc` | Start and end of the run |
| `code_commit` | Commit of the code that ran |
| `bulk_file` | Path of the bulk file inside the storage bucket, when one was used |
| `request_delay_seconds` | Wait between requests to the source |
| `artist_limit`, `song_limit` | Limits set for the run |
| `deadline_utc` | Time limit set for the run |
| `artists_attempted`, `rows_added` | What the run did |
| `known_gaps` | What the run could not get, one line each |
| `campaign_id` | The campaign that was open when the run started |
| `requests_sent` | Requests sent to the source. A run on a local copy sends 0 |
| `songs_attempted`, `songs_accepted` | Songs that the run looked at, and songs that passed its checks |
| `songs_rejected` | Songs that failed a check: the reason, then the count |
| `limits_hit` | Limits that stopped work early: the name of the limit, then the number of artists or a note. An empty value `{}` means that no limit was hit |
| `notes` | Anything else a later reader needs |
| `backfilled` | `true` when the record was rebuilt later from old run files |

An empty value means "not recorded". It never means zero.

The duration of a run has no field. The commands compute it from `started_utc` and `ended_utc`.

Records of schema version 1 do not have the fields from `campaign_id` to `limits_hit`. They still load, and each of these fields reads as "not recorded".

## Routes

| Route | Meaning |
| --- | --- |
| `live` | Requests to a lyric site for the artists of the country |
| `roster_update` | A live run for artists added to the country since the last run |
| `recover` | A second live run for artists or songs that failed before |
| `genius_local` | Match against a local copy of Genius data |
| `lrclib_local` | Match against a local copy of the LRCLIB database |
| `archive` | Import from a whole-site archive collected earlier |
| `dump_name` | Match by artist and title against a bulk file |
| `held_title` | A year for the songs that the country holds with no year: from the Discogs tracks of their artist, then from MusicBrainz, the Genius dump, their own source and iTunes. It adds no song |
| `drop_copies` | A new songs folder without the text copies of a song that has a Discogs link (`uv run songs lyrics drop-copies <ISO3>`). It adds no song |
| `local_source` | Import from a dataset that someone gave to the project |
| `manual_review` | Import of the songs that a person added to a country review workbook |
| `old_layout` | Import of the state of a country from the files of the old pipeline. The old files do not record how each song was first collected |

## Reviewer-selected songs

The November 27, 2026 campaign checked 13 country workbooks and added 7,374 songs in 12 countries. Benin had no additions. Each new song has `route=manual_review`. Its run record has `source=review_workbook` and names the frozen workbook in `bulk_file`. The song keeps the lyric provider and source URL. Its ID is derived from the URL. A local dump can supply or verify lyrics for a song that a reviewer selected.

The private crosswalk records the country, workbook hash, sheet row, song ID, artist ID, Discogs ID and run ID. The private review tables keep country disagreements and uncertain song matches out of the import. The campaign checked source IDs, artist and title, text hashes, and the first 300 normalized lyric characters against the stored songs. A matching prefix calls for review. It does not establish that two recordings are identical.

The checked selection writer in `songs.stage_00_ingest.review_selection` verifies the new country tables before it writes the manifest. It checks that the parent songs survive and that replay adds zero rows. An approved country in `resources/lyrics/eligibility_exceptions.csv` admits eligible reviewer selections by exception. A workbook run preserves any earlier hold on dump songs.

## Coverage page

[`docs/status/coverage.md`](../docs/status/coverage.md) has one row per country. It is generated from the records. Each collection run writes it again, and a test fails when it is out of date. After you merge `main` into a branch with new records, the page can conflict. Then write it again:

```bash
uv run songs lyrics coverage --write
```
