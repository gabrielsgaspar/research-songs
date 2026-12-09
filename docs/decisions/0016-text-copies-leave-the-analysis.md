---
id: "0016"
title: A song with the text of another song of its country leaves the analysis
status: accepted
date: 2026-12-03
supersedes: null
---

# A song with the text of another song of its country leaves the analysis

## Context

A country can hold the same lyrics two or more times. A campaign adds the same lyrics from a second source, with other punctuation or spacing. The old pipeline holds one row for each release of a song: the album, the single, the live record. On 2026-11-24, 554,752 of 4,295,956 older songs had the text of another older song of their country, and the old duplicate checks found only 51,443 of them. An analysis counted these songs two or more times. The data folders are write-once (decision 0010).

## Decision

1. Two songs of one country are text copies when one of three conditions holds. `same_text`: the same text in lower case with only letters and digits, for any two artists. `same_artist_start`: the same artist and the same first 300 such characters. `same_artist_lines`: the same artist, 3 long lines or more in common, 60% or more of the long lines of the shorter song, and 40% or more of the long lines of the longer song. A text of fewer than 30 kept characters is never a copy.
2. A song of any route can be a copy: a campaign song or an older song.
3. One song represents each group, in this order: a song that no other rule leaves out; a song with a Discogs link; an older song before a campaign song; the earliest year; the smallest run id and song id.
4. `songs lyrics copy-check --write` writes the table `clean/quality/text_copies/<YYYYMMDD>/`. The rule for eligible songs (decision 0007) leaves out each song of the newest table, with the reason `text_copy`. No person checks a row.
5. A cover by another artist with the same text is a copy. One song of the text stays.
6. `songs lyrics drop-copies` writes a new songs folder without a copy when its kept song has a Discogs link and no score is lost. The earlier folders keep every row.
7. An import of a dump holds back a new copy before it enters (`held_text`).

## Consequences

- On 2026-12-02 the rule marks 927,120 of 6,037,197 songs: 467,412 `same_text`, 60,627 `same_artist_start` and 399,081 `same_artist_lines`.
- Eligible songs were 5,048,744 with the table of 2026-11-30. They are 4,979,859 with the table of this rule.
- 50,526 `same_text` copies have another artist than their kept song. A study of covers needs another rule.
- Evidence: a person checked 100 pairs of a copy and its linked kept song from 8 countries, and all 100 were the same song. Of the `same_artist_lines` pairs with two titles, 72.0% have the same title; two random songs of one artist have the same title in 0.2% of pairs, and two songs with the same text in 84% to 88%.
- The 40% condition keeps a short song and a medley that holds it as two songs. Without it, 15,245 more pairs were copies, and 52.5% of those with two titles had the same title.
- No group loses its only eligible song: a song that another rule leaves out does not represent a group that has an eligible song.
- The table must be written again after a songs folder changes. A drop needs a table that read the newest folder.
- Two drop runs on 2026-11-30 left 531,930 copies out of the newest folders of 136 countries. A drop run on 2026-12-03 left 560,616 more copies out of the newest folders of 66 countries: 5,878,249 songs in and 5,317,633 songs out. No eligible song left. 318,208 copies stay because their kept song has no Discogs link, and 36,513 stay because only the copy has a score.
- The kept song of a copy can be a copy too, by another condition. On 2026-12-03 this was true for 261 dropped copies. For each one, the last song of the chain is in the new folder, and it has a score where the copy had one.
