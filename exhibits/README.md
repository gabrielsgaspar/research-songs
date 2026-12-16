# Exhibits

Every figure and table that the paper or the presentation uses ([decision 0004](../docs/decisions/0004-paper-presentation-and-exhibits.md)).

```
exhibits/
  figures/    one folder per figure: the PNG at 300 dpi, the note (`.tex`) and the data (`.json`)
  tables/     tables as text files (`.tex`)
```

## Rules

- Code writes every file here. Do not edit an exhibit by hand, and do not paste a number from one into a document.
- A figure follows [`docs/standards/figures.md`](../docs/standards/figures.md): it calls `apply_paper_matplotlib` and saves with `save_figure`.
- A name says what the exhibit shows, in lower case with underscores: `topic_shares_by_decade`. No dates and no version numbers in names; Git keeps the history.
- An exhibit holds no lyric text and no private identifier. This repository is public.
- Trial figures and other scratch results go to `outputs/`, which is local and not in Git.

The paper and the presentation live in `overleaf/`, which is local and not in Git. They read copies of these files.

[`exhibits.csv`](exhibits.csv) lists each exhibit: the folder or file, the command that makes it, and the document that uses it. A test checks that the list and the folders agree, and that each figure folder holds its three files.

`uv run songs figures validation` writes the figures and tables of the validation presentation from the newest analysis release. It adds the row of each new exhibit to `exhibits.csv`, with the document `validation presentation`. It skips a figure whose measure the release does not have, and it says why.

`uv run songs figures to-presentation` copies the folder of each figure of the presentation and of the validation presentation to `overleaf/00_resources/figures/`, and each of their tables to `overleaf/00_resources/tables/`. The slides load `figures/<name>/<name>.png` and read the short note `figures/<name>/<name>_slide.tex`, which the command writes from the data file. The command writes only in these two folders.

To write text about a figure, read its `.json` file. It holds the note, the sample and every number that the image shows.
