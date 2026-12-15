---
id: "0020"
title: Years for held songs across scripts and from page addresses
status: proposed
date: 2026-12-15
supersedes: null
---

DRAFT for Gabriel. An agent wrote this file during the thin-countries campaign of 2026-12-15. Gabriel accepts or rejects it.

## Context

On 2026-12-12, 82,080 eligible songs had no year, most of them in the Arabic-speaking countries and Iran. Two causes were large and fixable. First, iTunes holds most artists of Arabic or Persian script under a Latin name, and the iTunes rule kept a song only when its artist name had the key of the asked name: for EGY it threw away 197 of 274 answers with songs. Second, about 13,000 songs of `lyricstranslate` in these countries had no title, and no dump of that source exists, so no source could look them up.

## Decision

- For an asked name with no Latin letter and no song under that name, the songs of the one Latin artist name with more than half of the songs of the iTunes answer count as songs of the asked name (`year_lookup.answer_artist`).
- An iTunes title matches a song title by the same loose key, else by the one fold key, else by the one skeleton key in another script, as Discogs titles do (`year_lookup.title_lookup`). The gate of 5 known songs and 80% within 1 year stays.
- A `lyricstranslate` song with no title takes the title in its page address (`year_lookup.address_titles`). The year sources and their order do not change, and `year_source` and `year_basis` keep their values.

## Consequences

- Measured on 2026-12-15, with each song left out in turn: iTunes years within 1 year of the Discogs year for 89% of 1,184 songs (same decade 94%). Address titles: the found Discogs year was within 1 year for 82% of 1,302 dated songs (same decade 86%). Both meet the bar of the other sources (76% to 93%).
- A dated song from an address keeps a title in small letters without short words. A title of fewer than 4 letters is not taken.
- The yield is small: most songs that still have no year have an Arabic title that no catalog that we hold knows. The Deezer API terms forbid a local copy of its content, metadata included, so Deezer is not a source.
