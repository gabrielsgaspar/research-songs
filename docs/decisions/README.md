# Decisions

One file per decision: `NNNN-short-title.md`. A decision records a real choice and its reason, so nobody has to ask again. Gabriel accepts every decision; this folder has a code owner.

Each file starts with this front matter:

```
---
id: "0001"
title: Short title
status: accepted
date: 2026-11-11
supersedes: null
---
```

`status` is `proposed`, `accepted` or `superseded`. A decision is never edited to mean something new. A new decision supersedes it.

Then three sections: **Context** (the problem), **Decision** (what we do), **Consequences** (what follows, including the costs).

| id | Title | Status | Date |
| --- | --- | --- | --- |
| 0001 | [Changes reach main only through pull requests](0001-pull-requests-only.md) | accepted | 2026-11-11 |
| 0002 | [A public repository with private data](0002-public-repository-private-data.md) | accepted | 2026-11-11 |
| 0003 | [One folder and one run history per country](0003-country-folders-and-run-records.md) | accepted | 2026-11-11 |
| 0004 | [The paper and the presentation share one exhibits folder](0004-paper-presentation-and-exhibits.md) | accepted | 2026-11-12 |
| 0005 | [Songs are scored on topics only, with one fixed model and prompt](0005-topic-scoring-model-and-prompt.md) | accepted | 2026-11-12 |
| 0006 | [One file says where every external variable comes from](0006-one-file-for-external-data-sources.md) | accepted | 2026-11-12 |
| 0007 | [One rule decides which songs enter an analysis, with named exceptions](0007-one-rule-for-eligible-songs.md) | accepted | 2026-11-12 |
| 0008 | [Analysis code is one module per method, in Python where possible](0008-analysis-code-shape.md) | accepted | 2026-11-12 |
| 0009 | [A campaign is an effort with a goal for one country, with its own record](0009-campaigns-have-a-goal-and-a-record.md) | accepted | 2026-11-18 |
| 0010 | [One layout for all data](0010-one-data-layout.md) | accepted | 2026-11-19 |
| 0011 | [Combined-prompt topic scores count as scored](0011-combined-prompt-scores.md) | accepted | 2026-11-25 |
| 0012 | [Each topic scoring run leaves a tracked record per country](0012-scoring-run-records.md) | accepted | 2026-11-25 |
| 0013 | [A weekly learner keeps the rules and the documentation current](0013-weekly-learner.md) | accepted | 2026-11-26 |
| 0014 | [ty checks types in CI, against a baseline of old errors](0014-ty-type-checker.md) | accepted | 2026-12-02 |
| 0016 | [A song with the text of another song of its country leaves the analysis](0016-text-copies-leave-the-analysis.md) | accepted | 2026-12-03 |
| 0017 | [A kept song with no score takes the score of its text copy](0017-a-kept-song-takes-the-score-of-its-copy.md) | accepted | 2026-12-03 |
| 0018 | [Use Discogs first and MusicBrainz second](0018-discogs-first-musicbrainz-second.md) | accepted | 2026-12-04 |
| 0019 | [A song of a confirmed dump credit enters with the year of a fallback source](0019-confirmed-credit-songs.md) | proposed | 2026-12-15 |
| 0020 | [Years for held songs across scripts and from page addresses](0020-years-across-scripts-and-from-page-addresses.md) | proposed | 2026-12-15 |
| 0021 | [A re-release tag leaves a song out only from 1990 on](0021-old-re-releases-enter.md) | proposed | 2026-12-15 |
| 0022 | [A dump artist named in another script can be a roster artist](0022-artists-named-in-another-script.md) | proposed | 2026-12-15 |
