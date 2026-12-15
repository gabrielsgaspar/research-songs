---
id: "0022"
title: A dump artist named in another script can be a roster artist
status: proposed
date: 2026-12-15
supersedes: null
---

# A dump artist named in another script can be a roster artist

DRAFT for Gabriel. An agent wrote this file on 2026-12-15. Gabriel must accept or reject it.

## Context

The `mojimlyrics` dump of 2026-12-15 (1,031,932 songs, 28,541 artists) names Chinese artists in Chinese script. The rosters name them in Latin letters: 1,817 of the 1,857 roster names of MYS have no Chinese letter. A dump artist matches a roster artist only by `name_key`, so `songs dumps match mojimlyrics MYS` found 22 roster names, and almost all songs were `not_roster`.

Discogs already holds the link for most such artists. For the CJK dump names, the Discogs tables give 136,640 name variations, 32,038 credit names (`anv`) and 158,216 artist names in Han, kana or Hangul, and MusicBrainz gives 47,437 aliases. `variant_keys` did not use them: a variant key needs 4 characters or more, and most Chinese names have 2 or 3.

## Decision

`dump_match.script_bridges` identifies a dump artist as a roster artist when the dump name has a Han, kana or Hangul letter, the roster name has none, and the dump name is no roster key. The evidence of Discogs comes first. MusicBrainz counts only when Discogs gives no answer (decision 0018).

1. Name: every catalog artist whose name, name variation or credit name is the dump name is the roster artist or one of its Discogs aliases.
2. Titles: the catalog artist that shares the most titles in those scripts (`loose_key`) with the dump artist shares 5 or more (`MIN_SCRIPT_TITLES`) and twice the titles of any other catalog artist outside its alias group (`SCRIPT_DOMINANCE`). It is the roster artist or one of its aliases. The whole Discogs catalog takes part, so a cover singer or a compilation credit that shares many titles with another artist is no bridge.

Guards, all structural:

- A title that 50 or more catalog artists have (`MAX_TITLE_ARTISTS`) counts for nothing, and the placeholder artists ("Various", "Unknown Artist", "No Artist", MusicBrainz "Various Artists") take no part.
- When the dominant title artist is on no roster of the country, a name variation that points to a roster artist is refused (`other_artist`).
- Two roster artists for one dump name give no bridge (`more_than_one`).
- No stop list of generic names is needed: a generic name such as "album lyrics" or "various singers" shares titles with many artists, so no artist dominates.

The bridge only says which roster artist the dump artist is. Each song still passes the usual rules: a Discogs track, a MusicBrainz recording, or a confirmed credit (decision 0019), then `other_country`, the tag `source_profile_unverified`, text copies and one song per artist and loose title. The match method of a song of a bridged artist ends with `_artist_by_script` (before `_artist_by_name`). `--verified-catalog` turns the bridge off. The survey and the run record count the bridged artists, their songs and the refused artists.

Held songs of the country were tested as a third source of titles and not kept: of the 35 dump artists that only held titles bridged in MYS, SGP, HKG, TWN and CHN, most were singers whose cover versions the roster artist also sang (for example a Japanese enka singer bridged to Teresa Teng, or 青山 to another SGP singer).

The year that `mojimlyrics` prints is the date of the album page, and the dump has one page for each release of a song. So, for a confirmed-credit song, the printed year is now the earliest year of all dump songs with the same artist key and title key (`_credit_years`). For a dump with one page per song, nothing changes.

## Measurements

Precision of the bridge, 60 pairs judged by the agent from its knowledge of the artists: all 17 pairs of MYS, all 19 of SGP, and 24 of HKG, TWN and CHN (14 with fewer than 20 shared titles, 10 with more). 59 were the same artist. 1 is unverified: 季小薇 to Zee Avi (MYS, 1 song, a Discogs name variation only). 2 more are plausible but not certain: 鄭敬基 to Joe Tay (HKG, 4 songs) and 魏然 to Ice Paper (CHN, 13 songs, a MusicBrainz alias only). Even with all 3 counted wrong, the share is 95.0% of pairs and above 99% of the dump songs of the sample. Bars: 95% of pairs, 97% of songs.

A dump artist can have both kinds of Discogs evidence, so the two middle columns overlap.

| Country | Bridged artists | Discogs name | Discogs titles | MusicBrainz only | Dump songs of the artists |
| --- | --- | --- | --- | --- | --- |
| MYS | 17 | 16 | 12 | 0 | 2,446 |
| SGP | 19 | 16 | 8 | 1 | 1,645 |
| MAC | 0 | 0 | 0 | 0 | 0 |
| HKG | 128 | 106 | 102 | 0 | 36,723 |
| TWN | 218 | 187 | 160 | 0 | 30,909 |
| CHN | 98 | 70 | 64 | 9 | 18,046 |

Printed year against the earliest Discogs year of the same artist and title, for bridged songs with both (n counts dump pages):

| Country | n | Page year within 1 year | Earliest printed year within 1 year | Same decade (earliest) |
| --- | --- | --- | --- | --- |
| MYS | 860 | 75.9% | 90.6% | 91.6% |
| SGP | 1,097 | 69.7% | 92.5% | 94.2% |
| HKG | 16,977 | 51.1% | 75.8% | 82.2% |
| TWN | 12,324 | 49.2% | 64.1% | 68.8% |
| CHN | 8,235 | 51.8% | 81.7% | 86.1% |

Almost all errors of the page year are later years (re-releases): for example 7,895 later and 415 earlier in HKG. The earliest year passes the 75% bar in MYS, SGP, HKG and CHN, and fails in TWN. These songs have a Discogs track, so they are well-known songs with many re-releases; a song with no catalog track may have fewer pages.

Yield, read-only survey of `mojimlyrics` with the bridge and the earliest printed year (`dump_match.survey`, 2026-12-15). "Would add" is after one song per artist and loose title, text copies and the confirmed-credit rule. A song with no year enters only when it has a Discogs track; a confirmed-credit song with no year stays out (`confirmed_credit_no_year`).

| Country | Would add | With a year | By a bridged artist | Confirmed credit | Confirmed credit, no year (out) |
| --- | --- | --- | --- | --- | --- |
| MYS | 729 | 721 | 558 | 350 | 304 |
| SGP | 556 | 539 | 303 | 144 | 95 |
| MAC | no bridged artist | | 0 | | |
| HKG | 6,875 | 6,806 | 3,803 | 2,585 | 1,687 |
| TWN | 8,419 | 8,296 | 3,081 | 3,898 | 2,257 |
| CHN | 6,022 | 5,950 | 3,889 | 1,847 | 1,055 |

"By a bridged artist" counts the songs whose match method ends with `_artist_by_script`; the other songs come from Latin names, as before. One song per artist and loose title left out 1,654 songs in MYS, 1,121 in SGP and 28,310 in HKG: `mojimlyrics` has many pages for one song.

The bridge itself adds 1 to 70 seconds for each country (most of it is `discogs_ids`), plus about 61 seconds one time for each process to read the catalog evidence. The survey of one country took 250 to 800 seconds on a busy machine.

## Consequences

- MYS, SGP and MAC gain little: the rosters of these countries hold few Chinese-language artists with a Discogs or MusicBrainz link. The large gain is in HKG, TWN and CHN.
- Some artists are on the rosters of two countries (Alan Tam and Andy Lau on HKG and CHN, Poon Sow Keng on MYS and CHN). The bridge follows the roster; `songs lyrics roster-check` must judge these artists.
- Traditional and simplified Chinese are not folded: a dump name in traditional letters does not meet a catalog name in simplified letters. Folding needs a conversion table that the project does not have.
- TWN fails the year bar; an import of `mojimlyrics` for TWN needs a decision first.
