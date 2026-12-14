"""The topic correlation figures, on a small invented release."""

import json

import duckdb
import numpy as np
import pandas as pd
import pytest

from songs.common import paths
from songs.common import plot_style as ps
from songs.stage_30_topics.topic_ids import TOPIC_DISPLAY_IDS, TOPIC_IDS
from songs.stage_50_analysis import figure_data
from songs.stage_50_analysis import topic_correlation_figures as figures

# Country: scored songs, years of its songs in turn, tier, income group, region, GDP per capita.
COUNTRIES = {
    "AAA": (6000, (1960, 2015), "Core", "High income", "South Asia", 1e3),
    "BBB": (6000, (1955, 2012, 1985), "Core", "Low income", "South Asia", 3e3),
    "USA": (6000, (1969, 2010), "Core", "High income", "North America", 5e4),
    "FFF": (6000, (1960, 2015), "Total", "High income", "Europe & Central Asia", 2e4),
    "CCC": (600, (2015,), "Total", "High income", "Sub-Saharan Africa", 8e3),
    "DDD": (10, (2015,), "Total", "Low income", "South Asia", 2e3),
    "EEE": (600, (2015,), "Total", "Low income", "South Asia", None),
    "ZZZ": (600, (2015,), "Total", "Low income", None, 1e4),
}


def songs_frame() -> pd.DataFrame:
    """Return invented songs: random scores from 0 to 100, and one song of DDD with no scores."""
    random = np.random.default_rng(0)
    parts = []
    for iso3, (count, years, *_) in COUNTRIES.items():
        part = pd.DataFrame(random.integers(0, 101, size=(count, 38)), columns=list(TOPIC_IDS))
        part.insert(0, "scored", True)
        part.insert(0, "by_exception", np.arange(count) == 0)
        part.insert(0, "year", [years[n % len(years)] for n in range(count)])
        part.insert(0, "country_iso3", iso3)
        parts.append(part)
    unscored = pd.DataFrame(
        [{"country_iso3": "DDD", "year": None, "by_exception": False, "scored": False}]
    )
    types = {"year": "Int32"} | dict.fromkeys(TOPIC_IDS, "Int16")
    return pd.concat([*parts, unscored], ignore_index=True).astype(types)


def release(tmp_path):
    """Write an invented release of 8 countries: 4 Extended, of which 3 Core."""
    folder = paths.analysis_dir(tmp_path, "20260101")
    folder.mkdir(parents=True)
    songs = songs_frame()
    panel = pd.DataFrame(
        [(iso3, 2010, f"Land {iso3}", *groups) for iso3, (_, _, *groups) in COUNTRIES.items()],
        columns=[
            "country_iso3",
            "year",
            "country_name",
            "analysis_tier",
            "world_bank_income_group",
            "region_name",
            "gdp_per_capita",
        ],
    )
    connection = duckdb.connect()
    for name, frame in (("songs", songs), ("country_year", panel)):
        connection.register("frame", frame)
        connection.execute(f"COPY frame TO '{(folder / name).as_posix()}.parquet' (FORMAT parquet)")
    (folder / paths.MANIFEST_NAME).write_text("{}", encoding="utf-8")
    return tmp_path


def test_percent_change_is_relative_to_the_size_of_the_early_value():
    early = np.array([[1.0, -0.2], [-0.2, 1.0]])
    late = np.array([[1.0, 0.1], [0.1, 1.0]])
    assert figures.percent_change(early, late) == pytest.approx(np.array([[0, 150], [150, 0]]))


def test_bundle_correlation_is_the_correlation_of_the_mean_score():
    scores = np.random.default_rng(1).normal(size=(200, 38))
    scores[:, 5] += scores[:, 0]
    found = figures.bundle_correlation(np.cov(scores, rowvar=False), [0, 1, 2])
    bundle = scores[:, :3].mean(axis=1)
    assert found == pytest.approx([np.corrcoef(bundle, scores[:, n])[0, 1] for n in range(38)])
    changes = figures.bundle_changes(np.eye(38), np.cov(scores, rowvar=False), ("T01", "T02"))
    assert len(changes) == 36
    assert changes["shown"].sum() == 2 * figures.BARS_PER_SIDE
    assert changes["change"].is_monotonic_increasing


def test_the_sums_give_the_correlation_of_the_songs_for_each_weight(tmp_path):
    folder = figure_data.latest_release(release(tmp_path))
    table = figures.moments(duckdb.connect(), folder)
    assert table.rows["country_iso3"].nunique() == len(COUNTRIES)
    kept, sample = figures.select(table.rows, "extended")
    assert sample["countries"] == 4
    assert (sample["songs"], sample["by_exception"]) == (24000, 4)
    assert (sample["first_year"], sample["last_year"]) == (1955, 2015)

    songs = songs_frame()
    songs = songs[songs["country_iso3"].isin(["AAA", "BBB", "USA", "FFF"])]
    scores = songs[list(TOPIC_IDS)].to_numpy(dtype=float)
    of_country = songs.groupby("country_iso3")["year"].transform("size").to_numpy()
    means = songs.groupby("country_iso3")[list(TOPIC_IDS)].mean().to_numpy(dtype=float)
    expected = {
        figures.SONGS: np.corrcoef(scores, rowvar=False),
        figures.EQUAL: figures.correlation(np.cov(scores, rowvar=False, aweights=1 / of_country)),
        figures.MEANS: np.corrcoef(means, rowvar=False),
    }
    for weight, matrix in expected.items():
        found = figures.correlation(figures.covariance(table, kept, weight))
        assert found == pytest.approx(matrix, abs=1e-9), weight

    early, _ = figures.select(table.rows, "core_without_usa", (figures.EARLY,))
    assert early["country_iso3"].tolist() == ["AAA", "BBB"]
    part = songs[songs["country_iso3"].isin(["AAA", "BBB"]) & songs["year"].between(1950, 1969)]
    assert figures.correlation(figures.covariance(table, early)) == pytest.approx(
        np.corrcoef(part[list(TOPIC_IDS)].to_numpy(dtype=float), rowvar=False), abs=1e-9
    )


def test_build_writes_the_figures_and_reports_the_rows(tmp_path, monkeypatch):
    monkeypatch.setattr(ps, "DPI", 40)
    reports = {r["figure"]: r for r in figures.build(release(tmp_path), tmp_path / "out")}
    assert len(reports) == 6 + 3 + 3 + len(figures.BUNDLES)
    for name, report in reports.items():
        figure = tmp_path / "out" / name / name
        assert figure.with_suffix(".png").read_bytes()[:4] == b"\x89PNG"
        note = figure.with_suffix(".tex").read_text(encoding="utf-8")
        assert f"Sample: {report['countries_out']} countries" in note
        assert report["countries_in"] == len(COUNTRIES)

    extended = reports["topic_correlation_extended"]
    assert (extended["countries_out"], extended["songs"]) == (4, 24000)
    assert extended["left_out"]["under 5,000 scored songs"] == ["CCC", "DDD", "EEE", "ZZZ"]
    assert (
        reports["topic_correlation_extended_equal_country_weight"]["left_out"]
        == (extended["left_out"])
    )
    without_usa = reports["topic_correlation_extended_without_usa"]
    assert without_usa["left_out"][figures.USA_BY_DESIGN] == ["USA"]
    assert (without_usa["countries_out"], without_usa["songs"]) == (3, 18000)
    high_income = reports["topic_correlation_core_high_income_without_usa"]
    assert high_income["left_out"][figures.NOT_HIGH_INCOME] == ["BBB"]
    assert high_income["countries_out"] == 1

    core = reports["topic_correlation_two_periods_core"]
    assert (core["countries_out"], core["songs"]) == (3, 16000)
    for name in ("topic_correlation_change_core", "family_a_correlation_change_by_topic"):
        assert reports[name]["left_out"] == core["left_out"]
        assert reports[name]["songs"] == core["songs"]

    path = tmp_path / "out" / "topic_correlation_extended" / "topic_correlation_extended.json"
    values = json.loads(path.read_text(encoding="utf-8"))["values"]
    assert sorted(values["topic_ids"]) == sorted(TOPIC_IDS)
    for name in reports:
        if name.startswith("topic_correlation"):
            path = tmp_path / "out" / name / f"{name}.json"
            shown = json.loads(path.read_text(encoding="utf-8"))["values"]
            parts = [v for v in shown.values() if isinstance(v, dict)]
            matrices = [shown] if "topic_ids" in shown else parts
            assert matrices, name
            assert all(m["topic_ids"] == list(TOPIC_DISPLAY_IDS) for m in matrices), name
    assert [row[n] for n, row in enumerate(values["rows"])] == [1] * 38
    path = tmp_path / "out" / "selfhood_correlation_change_by_topic"
    bars = json.loads((path / f"{path.name}.json").read_text(encoding="utf-8"))["values"]["bars"]
    assert len(bars) == 34
    assert {"T15", "T16", "T17", "T18"}.isdisjoint(bar["topic_id"] for bar in bars)
