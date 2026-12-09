"""The figure of the songs needed for the Core sample, on a small invented release."""

import json

import numpy as np
import pandas as pd
from test_topic_correlation_figures import COUNTRIES, release

from songs.common import plot_style as ps
from songs.stage_50_analysis import core_gap_figures as figures
from songs.stage_50_analysis.sample_tiers import SAMPLE_DECADES


def test_songs_needed_counts_only_the_required_decades():
    songs = pd.DataFrame(
        [[30, 200, 200, 200, 200, 200, 100], [0, 0, 0, 40, 500, 99, 100]],
        index=["OLD", "NEW"],
        columns=list(SAMPLE_DECADES),
    )
    independence = pd.DataFrame(
        {"independence_year": [1975], "former_ussr_or_yugoslavia": [False]}, index=["NEW"]
    )
    needed = figures.songs_needed(songs, independence)
    assert needed.loc["OLD"].tolist() == [70, 0, 0, 0, 0, 0, 0]
    assert needed.loc["NEW"].isna().tolist() == [True, True, True, False, False, False, False]
    assert needed.loc["NEW"].dropna().tolist() == [60, 0, 1, 0]


def test_build_draws_the_extended_countries_that_are_not_core(tmp_path, monkeypatch):
    monkeypatch.setattr(ps, "DPI", 40)
    (report,) = figures.build(release(tmp_path), tmp_path / "out")
    assert report["figure"] == figures.NAME
    assert report["countries_in"] == len(COUNTRIES)
    assert (report["countries_out"], report["songs"], report["songs_by_exception"]) == (1, 6000, 1)
    assert report["left_out"] == {
        "under 5,000 scored songs": ["CCC", "DDD", "EEE", "ZZZ"],
        figures.IN_CORE: ["AAA", "BBB", "USA"],
    }
    figure = tmp_path / "out" / figures.NAME / figures.NAME
    assert figure.with_suffix(".png").read_bytes()[:4] == b"\x89PNG"
    assert "Sample: 1 countries" in figure.with_suffix(".tex").read_text(encoding="utf-8")
    values = json.loads(figure.with_suffix(".json").read_text(encoding="utf-8"))["values"]
    assert values["row_order"] == ["FFF"]
    cells = {cell["decade"]: (cell["songs"], cell["songs_needed"]) for cell in values["cells"]}
    assert cells == {
        decade: (3000, 0) if decade in (1960, 2010) else (0, 100) for decade in SAMPLE_DECADES
    }
    assert np.isfinite([needed for _, needed in cells.values()]).all()
