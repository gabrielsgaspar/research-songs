---
id: "0017"
title: A kept song with no score takes the score of its text copy
status: accepted
date: 2026-12-03
supersedes: null
---

# A kept song with no score takes the score of its text copy

## Context

The copy rule (decision 0016) keeps the song with the Discogs link. That song is often a new campaign song with no score. The score is on the older copy, which the rule leaves out. Without a rule, these songs have no score in the analysis until a paid run scores the same lyrics again.

## Decision

1. `songs score prepare` gives a kept song with no score the score of one of its text copies, when the two songs are of the same decade. It sends no request for that song.
2. The new score row has the status `reused_copy`, and the prompt hash and model of the score that it copies.
3. A kept song takes no score when every scored copy is of another decade, when the kept song has no year and the copy has one, or when a scoring run that is not collected holds the kept song.
4. A copy stays in the songs folder while only the copy has a score, so the drop loses no score.

## Consequences

- The text of a copy can differ in some lines. On 2026-11-29, for 130,113 pairs of the USA with two scores, the scores differed by 3.9 points on average for each topic. Two random songs of one artist differed by 12.4 points.
- On 2026-12-02, 20,344 scores in 18 countries had the status `reused_copy`. On 2026-12-03, `prepare` gave 396,192 more kept songs the score of a copy, with no request. The newest scores folders now hold 416,536 scores with the status `reused_copy`, in 110 countries.
- Left out on 2026-12-02: 28,215 kept songs whose scored copies are of another decade, 4,985 with no year, and 21,242 with no scored copy. A paid run scores them.
- An analysis that needs scores from one request for each song can leave out the rows with the status `reused_copy`.
- The command must run from code that has this rule. A `prepare` from older code sends paid requests for these songs.
