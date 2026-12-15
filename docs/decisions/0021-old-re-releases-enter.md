---
id: "0021"
title: A re-release tag leaves a song out only from 1990 on
status: proposed
date: 2026-12-15
supersedes: null
---

# A re-release tag leaves a song out only from 1990 on

DRAFT for Gabriel. An agent wrote this file on 2026-12-15. Gabriel must accept or reject it.

## Context

The rule for eligible songs (decision 0007) left out every row with `re_release` true. The old re-release check groups the rows of one artist by title and stamps the earliest row as `canonical_song_id`. It keeps `re_release` true on that representative row when its only Discogs appearance is a compilation, a live album, a remaster or a reissue. So the rule left out the only copy of a song, not a second copy: a second copy has another `canonical_song_id` and already gets the reason `not_canonical`.

In the 190 countries with 20,000 eligible songs or fewer, the rule left out 57,424 songs on 2026-12-15. Every one of them is its own `canonical_song_id`. For about 98%, the country holds no eligible row of the same artist and title. PRI lost 13,496 songs this way, HUN 8,837, PHL 3,978 and EGY 2,808.

The risk of such a row is its year: the year can be the year of the compilation, not the year of the first release. A check compared the year of each row with the earliest release year of its linked Discogs track (the same `song_key` on any release):

| Rows | Year within 1 year of the earliest release |
| --- | --- |
| Eligible songs with a Discogs link, thin countries | 97% |
| Left out as `re_release`, all years | 86% |
| Left out as `re_release`, year before 1990 | 98% |
| Left out as `re_release`, year 1990 to 1999 | 96% |
| Left out as `re_release`, year 2000 or later | 82% |

## Decision

A row with `re_release` true is left out only when its year is 1990 or later, or empty (`RE_RELEASE_KEPT_BEFORE` in `src/songs/stage_50_analysis/eligible_songs.py`). A tagged row with an earlier year enters, unless a later rule leaves it out.

A tagged row from 1990 on also enters when its `year_basis` is `independent_first_release` (`INDEPENDENT_YEAR` in the same file). `songs lyrics date-held --re-release` writes that basis: the year is the earlier of the row year and the first release year of a source that does not depend on the Discogs release that the old check saw (a MusicBrainz recording of the identified artist, or the Genius dump by artist and title). The mode writes a year only when that independent year is at most 1 year later than the row year. `re_release` stays true, so the old verdict stays visible.

## The `date-held --re-release` mode

Written by the agent `years` on 2026-12-15. Code: `dump_match.date_held_songs(..., re_release=True)` and `_re_release_years`; test: `tests/test_year_lookup.py::test_a_re_release_row_takes_an_independent_year_that_is_not_later`.

- Command: `uv run songs lyrics date-held <ISO3> --re-release --reason "<why>"`. It refuses `--recheck` and `--linked-master-year`. `--catalog-only` keeps only MusicBrainz.
- Rows read: `re_release` true, year 1990 or later (`RE_RELEASE_FROM`), `canonical_song_id` equal to `song_id`. The Discogs match and the year that a source prints are skipped. MusicBrainz, then the Genius dump, then iTunes through its gate give the independent year (`year_lookup.fallback_years`).
- Written: `confirmed` (within 1 year) and `earlier` rows, with the earlier of the two years, the `year_source` of the independent source and the `year_basis` `independent_first_release`. `re_release` and the links stay; a MusicBrainz recording id joins the link.
- Run record: route `held_title`, as other `date-held` runs. `songs_accepted` counts the written rows; `songs_rejected` counts `later_year`, `other_artist_of_name` and `no_independent_year`. The manifest and the notes give the rows by kind (`re_release_confirmed`, `re_release_earlier`, `re_release_later`).

## Measurements

- Gain in the thin countries: 7,993 rows lose the reason `re_release`. 1,074 of them are text copies of an eligible song and 14 are not song lyrics, so 6,905 songs enter, all with a year (388,032 to 394,937 eligible songs with a year). HUN gains 1,829, PRI 1,578, PHL 520, LBN 252 and EGY 212.
- A hand check of 50 songs that the new rule lets in: 40 right (the song of the artist, with the year of its first release), 5 doubtful (a cover, a carol, or a year that cannot be told), 5 wrong (the year is that of a later compilation). A hand check of 50 eligible songs of the old pipeline from before 2000 with the same questions: 41 right, 3 doubtful, 6 wrong. The new songs are as good as the songs that are already eligible.
- A hand check of 50 songs left out as `re_release` in all years found 8 that are rightly out: 7 with a late year and 1 with the text of another artist. All 8 are dated 2000 or later and stay out.
- By the Discogs check, 133 of 7,241 tagged rows before 1990 have a late year, and 7,029 of 7,162 late rows stay out (98%).

## Consequences

- The Discogs check is not independent: the old check tagged a row because its only Discogs release is a compilation, a live album or a reissue, so the earliest Discogs release can itself be late. The hand checks above are the stronger evidence.
- About 49,000 tagged rows from 1990 on stay out in the thin countries (79,032 rows in all countries are out for this reason alone). An independent year (a MusicBrainz first release of a recording of the identified artist, or the Genius dump year, as `date-held` looks them up) exists for 29,798 of the 79,032. It is within 1 year of the row year for 18,740 and earlier by 2 years or more for 8,259. A hand check of 50 confirmed rows found 46 right, 3 doubtful and 1 wrong; a hand check of 50 rows with an earlier independent year, judged with that year, found 42 right, 6 doubtful and 2 wrong. These rows enter through the `date-held --re-release` mode above: about 27,000 rows in all countries and about 15,250 in the thin countries before text copies (PRI 3,790, HUN 1,491, PHL 913, SVK 833, NGA 696, ZAF 689, CRI 583, EGY 278, CUB 253, LBN 161). The kept iTunes answers gave no year to these rows on 2026-12-15.
- A cut at 2000 instead of 1990 would add about 8,000 more songs, at 96% by the Discogs check, and would keep 94% of the late rows out.
- The rule now reads the year of a row twice: for `re_release` and for `year_out_of_range`.
