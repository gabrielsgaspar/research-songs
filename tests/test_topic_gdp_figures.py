"""The figures of topic scores against GDP per capita, on a small invented release."""

import json

import numpy as np
import pandas as pd
import pytest
from test_topic_correlation_figures import COUNTRIES, release

from songs.common import plot_style as ps
from songs.stage_30_topics.topic_ids import FAMILY_TOPIC_IDS
from songs.stage_50_analysis import topic_gdp_figures as figures


def test_fit_line_finds_the_slope_on_the_natural_log():
    log_gdp = np.array([6.0, 7.0, 9.0, 11.0])
    line = figures.fit_line(pd.Series(np.exp(log_gdp)), pd.Series(2 * log_gdp + 1))
    assert (line["slope"], line["intercept"]) == pytest.approx((2, 1))
    assert line["countries"] == 4


def test_build_writes_one_figure_per_family_with_the_same_countries(tmp_path, monkeypatch):
    monkeypatch.setattr(ps, "DPI", 40)
    reports = figures.build(release(tmp_path), tmp_path / "out")
    assert len(reports) == len(FAMILY_TOPIC_IDS)
    for report, family in zip(reports, FAMILY_TOPIC_IDS, strict=True):
        name = f"topic_scores_and_gdp_per_capita_family_{family.lower()}"
        assert report["figure"] == name
        assert report["countries_in"] == len(COUNTRIES)
        assert (report["countries_out"], report["songs"]) == (5, 24600)
        assert report["songs_by_exception"] == 5
        assert report["left_out"] == {
            "no region": ["ZZZ"],
            "under 500 scored songs": ["DDD"],
            "no GDP per capita in 2010": ["EEE"],
        }
        figure = tmp_path / "out" / name / name
        assert figure.with_suffix(".png").read_bytes()[:4] == b"\x89PNG"
        assert "Left out, no GDP per capita in 2010 (1): EEE." in figure.with_suffix(
            ".tex"
        ).read_text(encoding="utf-8")
        values = json.loads(figure.with_suffix(".json").read_text(encoding="utf-8"))["values"]
        assert list(values["lines"]) == list(FAMILY_TOPIC_IDS[family])
        assert [point["country_iso3"] for point in values["points"]] == [
            "AAA",
            "BBB",
            "CCC",
            "FFF",
            "USA",
        ]
        topic = FAMILY_TOPIC_IDS[family][0]
        line = figures.fit_line(
            pd.Series([point["gdp_per_capita"] for point in values["points"]]),
            pd.Series([point[topic] for point in values["points"]]),
        )
        assert values["lines"][topic] == pytest.approx(line)
