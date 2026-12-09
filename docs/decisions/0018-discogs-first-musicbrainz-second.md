---
id: "0018"
title: Use Discogs first and MusicBrainz second
status: accepted
date: 2026-12-04
supersedes: null
---

# Use Discogs first and MusicBrainz second

## Decision

1. Decide the artist country, track link, and year independently. For each decision, use the Discogs answer when one exists.
2. Apply the existing Discogs home and dump country rules first. If they give no country, accept one country from the current MusicBrainz area of a person or group. A conflicting area, a birth area alone, and an end area alone give no answer. Store the artist MBID and the country tag `musicbrainz_artist_area`.
3. Join the catalogs only through a one-to-one Discogs artist URL. A unique MusicBrainz alias can identify a credit after that bridge or an independent area admission. Reject unresolved homonyms. Keep the roster ID across names.
4. If the artist has no matching Discogs track, use one MusicBrainz recording of the identified artist with the matching loose title key. Store the recording MBID and match method. An undated recording can supply a track link. Existing exclusions for used tracks, rejected matches, held titles, foreign artists, and copies still apply.
5. A valid Discogs release or master year takes priority. If it is missing, use the first release year of the identified recording. Store `year_source=musicbrainz`. Retain any Discogs track link. The later year sources retain their order.
6. Check MusicBrainz roster entrants against their current area. A missing or ambiguous area is unresolved. A positive Discogs country takes priority over a conflicting MusicBrainz area.

## Measured agreement

The comparison used Discogs `20260601`, MusicBrainz `20260624`, the December 4 analysis release and the latest complete local song folders for its 226 countries. The country benchmark used one-to-one artist IDs. It compared the MusicBrainz area with a recorded Discogs roster decision, the home release rule, or country evidence for a unique name credited on at least ten songs in a held dump. The year benchmark required a Discogs artist ID, track link, and admissible year. Within each identified artist, it required one MusicBrainz recording for the title key. It measures agreement where both catalogs answer. It cannot establish the accuracy of a MusicBrainz-only artist. Run `uv run songs lyrics catalog-agreement 20261204` to repeat the comparison on the available snapshots.

| Country | Artist pairs | Same country | Country conflicts | Discogs years | Paired years | Same year | Within one year |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| ALL | 148,685 | 142,486 (95.8%) | 6,199 | 1,911,903 | 964,158 | 831,022 (86.2%) | 894,836 (92.8%) |
| NGA | 92 | 80 (87.0%) | 12 | 757 | 288 | 225 (78.1%) | 249 (86.5%) |
| PAK | 51 | 40 (78.4%) | 11 | 648 | 206 | 121 (58.7%) | 151 (73.3%) |
| ETH | 15 | 11 (73.3%) | 4 | 80 | 23 | 14 (60.9%) | 14 (60.9%) |
| LKA | 12 | 12 (100.0%) | 0 | 53 | 13 | 12 (92.3%) | 12 (92.3%) |
| ZMB | 14 | 11 (78.6%) | 3 | 3 | 3 | 2 (66.7%) | 3 (100.0%) |
| MOZ | 2 | 1 (50.0%) | 1 | 31 | 6 | 3 (50.0%) | 4 (66.7%) |
| BGD | 10 | 10 (100.0%) | 0 | 93 | 30 | 24 (80.0%) | 30 (100.0%) |
| MMR | 2 | 2 (100.0%) | 0 | 3 | 2 | 2 (100.0%) | 2 (100.0%) |
| NPL | 9 | 7 (77.8%) | 2 | 46 | 15 | 13 (86.7%) | 13 (86.7%) |
| AFG | 2 | 1 (50.0%) | 1 | 0 | 0 | 0 (no pairs) | 0 (no pairs) |
| PRK | 3 | 3 (100.0%) | 0 | 0 | 0 | 0 (no pairs) | 0 (no pairs) |
| YEM | 1 | 1 (100.0%) | 0 | 32 | 15 | 15 (100.0%) | 15 (100.0%) |
| SDN | 13 | 10 (76.9%) | 3 | 12 | 6 | 5 (83.3%) | 6 (100.0%) |
| UGA | 9 | 4 (44.4%) | 5 | 4 | 1 | 1 (100.0%) | 1 (100.0%) |
| COD | 27 | 25 (92.6%) | 2 | 1,104 | 579 | 465 (80.3%) | 517 (89.3%) |

Of 1,911,903 songs with a Discogs year and track, 947,745 lacked a unique paired year. The initial assessment allowed multiple recordings and used the earliest admissible year. It found 1,571,321 pairs with 82.7% exact agreement and 90.5% agreement within one year. The country comparison in this decision uses the registered UN population source for ISO code pairs and the one-to-one URL rule. The initial assessment included one more conflicting pair.

### The 20 country conflicts with the most eligible songs

The country columns show what each catalog says. The song counts come from the analysis release. These conflicts retain their Discogs country.

| Artist | Discogs artist ID | Discogs country | MusicBrainz country | Eligible songs |
| --- | ---: | --- | --- | ---: |
| Anna Vissi | 124307 | CYP | GRC | 811 |
| Los Tigres Del Norte | 2745935 | MEX | USA | 777 |
| Frei.Wild | 968178 | DEU | ITA | 713 |
| Sentino | 296012 | POL | DEU | 707 |
| Hank Snow | 520761 | CAN | USA | 643 |
| Jay Chou | 1705275 | CHN | TWN | 615 |
| KMFDM | 11606 | USA | DEU | 593 |
| Perry Como | 27516 | ITA | USA | 570 |
| Kodak Black | 4019630 | HTI | USA | 568 |
| Trio Los Panchos | 294209 | USA | MEX | 565 |
| Farid Bang | 1252580 | MAR | DEU | 565 |
| CoCo Lee | 90445 | HKG | CHN | 563 |
| Fleetwood Mac | 47333 | USA | GBR | 553 |
| Chamillionaire | 192718 | NGA | USA | 536 |
| Julos Beaucarne | 812717 | FRA | BEL | 531 |
| Koffi Olomide | 401406 | FRA | COD | 515 |
| Shirley Bassey | 5492 | GBR | MCO | 458 |
| Sally Yeh | 3260299 | TWN | HKG | 457 |
| Lepa Brena | 915299 | YUG | BIH | 451 |
| Ricardo Arjona | 884724 | MEX | GTM | 441 |

## Effect on text copies

Decision 0016, step 3, now ranks a complete Discogs link first, a verified MusicBrainz recording second, and an unlinked song last. Eligibility under the other quality checks still comes first. A Discogs link requires the roster artist ID, release ID, and track index. A MusicBrainz link requires the artist and recording MBIDs. Two historical dump methods had already verified the artist bridge and retain their MusicBrainz rank. A source-only link gives no catalog rank.

In step 6, either verified catalog link can qualify the kept song for physical removal of its copy. The kept song must still exist and pass the score check. Steps 1, 2, 4, 5, and 7 retain their rules. Decision 0017 still requires compatible decades for score reuse.

A read-only replay across the 15 selected countries covered 29,713 songs and marked 1,230 copies under each rule. Sixteen copy rows changed their kept song. The eligible count stayed at 25,455 songs. The number of copies that could be removed without losing a score fell from 209 to 185. This replay removed zero songs and produced zero data versions.
