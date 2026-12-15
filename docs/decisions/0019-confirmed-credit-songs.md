---
id: "0019"
title: A song of a confirmed dump credit enters with the year of a fallback source
status: proposed
date: 2026-12-15
supersedes: null
---

# A song of a confirmed dump credit enters with the year of a fallback source

DRAFT for Gabriel. An agent wrote this file on 2026-12-15. Gabriel approved the rule in chat on 2026-12-15; he must still accept this file.

## Context

An import of a dump adds a song only when a Discogs track or a MusicBrainz recording of its roster artist has its title. All other songs of roster artists get the class `no_track`. That class is the largest stock of lyrics that the project holds and does not use, for example 255,632 songs in ZAF and 145,059 in ROU at the last runs. Many of these songs belong to another artist with the same name, so a rule must confirm the artist first.

## Decision

1. A dump credit is one artist id of the dump. A credit is confirmed as a roster artist when at least `MIN_CREDIT_MATCHES` of its songs of that artist, and at least the share `MIN_CREDIT_SHARE` of them, have the title of a catalog track of the artist: a Discogs track (exact, loose or bridge title, also when the country holds the song or the track has a link) or a MusicBrainz recording.
2. A `no_track` song of a confirmed credit enters when its roster artist has a Discogs or MusicBrainz id, is not `other_country` in the newest artist-country table or the tracked list, and does not have the tag `source_profile_unverified`.
3. The song takes its year from the first source that has one, in the order of `date-held`: MusicBrainz, the Genius dump by artist and title key, the year that the dump of the song prints (never for `COMPOSITION_YEAR_SOURCES`), then the kept iTunes answers. `year_source` and `year_basis` state the source, as `date-held` writes them. A song with no year stays out as `confirmed_credit_no_year`.
4. The link has no catalog track and the match method `dump_confirmed_credit`. It ranks last for text copies, with the source-only links.
5. The iTunes gate of a confirmed song (5 known songs, 80% within 1 year) also counts the held songs of the artist with a Discogs year. `songs lyrics itunes-years <ISO3> --confirmed-artists N` asks iTunes for the roster artists that can have a confirmed credit. The raw layout allows one folder for each source and day, so a second iTunes run of one day takes the next free day name.
6. A confirmed song whose title marks a version (live, remix, demo, translation, cover and similar words, in brackets, after " - " or last in the title) or whose title or a part in brackets of its text marks an unreleased take (snippet, leak, unreleased) stays out as `confirmed_credit_variant` (`dump_match.not_first_release`). Such a song has no first release that a year can describe. `songs lyrics drop-confirmed <ISO3> --day YYYYMMDD --write` writes a new songs folder without the songs of one day of imports that the changed rule refuses.
7. Last in the year order comes the album. When no other source gives a year, the album that the dump prints for the song gives the earliest year of a Discogs release whose main artist is the Discogs artist of the song and whose title has the same title key, else the same loose key (`dump_match.album_year`). The year source is `discogs_album` and the year basis is `artist_album_match`. A release with the format description "Compilation", and an album or release title with a word of a collection or a live record (best of, greatest, hits, live, en vivo and similar), gives no year. A title that a release of another type than "Album" (`estimated_release_type`: a single, an EP) also has gives no year. A roster artist with only a MusicBrainz id gets no album year.
8. All other exclusions of an import still apply. `--verified-catalog` turns the rule off. The survey uses the same rule.

## Measurements

On 2026-12-15, `MIN_CREDIT_MATCHES` is 3 and `MIN_CREDIT_SHARE` is 0.2. A read-only estimate of `lrclib` in ROU, MYS and NIC and of `genius` in MLT and NIC gave 178, 31, 0, 0 and 0 songs with a year. A sample of 90 added songs gave 88 right, 2 doubtful and 0 wrong. The Genius year was within 1 year of the Discogs year for 10 of 11 songs. The MusicBrainz year was within 1 year for 51 of 72 songs (71%), but no added song took it. The section "Songs of a confirmed dump credit" in `countries/README.md` gives the details.

A spot check of 40 of the 672 songs that the imports of 2026-12-15 added first passed the artist and country bars (36 right, 1 wrong, 3 doubtful). It failed the year bar: 8 of 11 years that could be judged were right (73%). Most wrong years were the Genius year of a later version: a live version, a translation, a re-recording. Item 6 is the change. On the 3,123 confirmed songs that the imports of 2026-12-15 added by 04:00 UTC, it refuses 702 (22%). A year guard was tested and not kept: it refused a year later than the last Discogs year of the artist plus 2 for an artist with 10 or more Discogs-dated songs. It refused 322 songs, 219 of them in ISR, but most refused years of a hand sample of 20 looked right: the Discogs years of active artists stop early.

The iTunes gate with the held Discogs-dated songs, on the answers of 2026-12-16 for 200 artists each of ROU and MYS: ROU 92.8% within 1 year and 95.9% in the same decade (n = 1,251 songs, 123 artists); MYS 92.3% and 91.8% (n = 233, 74 artists). Both pass the bar of 75%.

The album year (item 7) was measured on 2026-12-15 in ROU, PRI, EGY, THA, NGA and MYS, with a bar of 85% within 1 year. On held `lrclib` and `genius` songs with a Discogs track year, it was within 1 year for 92.5% to 97.6% of 6,631 songs, but that check is partly circular: the track year often comes from the same release. The independent check used held songs with no Discogs track link and a year from another source (MusicBrainz, Genius, iTunes, a person). Without guards it gave 82.8% within 1 year (n = 204). With the guards it gave 87.7% within 1 year and 92.4% in the same decade (n = 171): ROU 95.2% (42), PRI 77.9% (77), EGY 100% (17), THA 85.7% (14), NGA 100% (11), MYS 100% (10). Against a MusicBrainz year it was 92.6% (136); against a Genius year it was 57.7% (26), and the spot check showed that the Genius year is often the date of a later version. The type guard lifted the result from 82.8% to 87.7%; the compilation format lifted the circular check of MYS from 84.5% to 93.9%.

## Consequences

- An analysis can leave these songs out by `year_basis` (`source_printed_unverified`, `artist_title_match`) or by the match method of the link.
- The rule adds songs of artists that the catalogs know only in part. Their years are less sure than a Discogs year.
- A credit that shares titles with a roster artist by chance can still pass. The share condition limits this for large foreign artists.
