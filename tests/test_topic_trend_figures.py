"""The figures of topic scores, on a small invented release."""

import json

import duckdb
import numpy as np
import pandas as pd
import pytest

from songs.common import paths
from songs.common import plot_style as ps
from songs.stage_30_topics.topic_ids import TOPIC_IDS
from songs.stage_50_analysis import figure_data, topic_trend_figures
from songs.stage_50_analysis import topic_score_figures as scores

YEARS = [*range(1950, 1956), *range(1985, 1990), *range(2010, 2016)]
# Country: songs per year, region, income group, tier.
COUNTRIES = {
    "USA": (26, "North America", "High income", "Core"),
    "GBR": (26, "Europe & Central Asia", "High income", "Core"),
    "FRA": (26, "Europe & Central Asia", "High income", "Core"),
    "BRA": (26, "Latin America & Caribbean", "Upper middle income", "Core"),
    "MEX": (26, "Latin America & Caribbean", "Upper middle income", "Total"),
    "THN": (5, "South Asia", "Low income", "Total"),
    "ZZZ": (30, None, None, "Total"),
}
THIN = ("BRA", 1985, 10)
CORE_SONGS = 4 * 26 * len(YEARS) - (26 - THIN[2])


def release(tmp_path):
    """Write an invented release with random scores; BRA has one year with too few songs."""
    rows = [
        (iso3, year, iso3 == "BRA" and n == 0, True)
        for iso3, (count, *_) in COUNTRIES.items()
        for year in YEARS
        for n in range(THIN[2] if (iso3, year) == THIN[:2] else count)
    ]
    songs = pd.DataFrame(rows, columns=["country_iso3", "year", "by_exception", "scored"])
    values = np.random.default_rng(0).integers(0, 101, size=(len(songs), len(TOPIC_IDS)))
    values[0] = 0
    songs[list(TOPIC_IDS)] = values.astype("int16")
    unscored = songs.head(3).assign(scored=False)
    panel = pd.DataFrame(
        [
            (iso3, year, iso3.title(), *groups)
            for iso3, (_, *groups) in COUNTRIES.items()
            for year in YEARS
        ],
        columns=[
            "country_iso3",
            "year",
            "country_name",
            "region_name",
            "world_bank_income_group",
            "analysis_tier",
        ],
    )
    folder = paths.analysis_dir(tmp_path, "20260101")
    folder.mkdir(parents=True)
    connection = duckdb.connect()
    for name, frame in (("songs", pd.concat([songs, unscored])), ("country_year", panel)):
        connection.register("frame", frame)
        connection.execute(f"COPY frame TO '{(folder / name).as_posix()}.parquet' (FORMAT parquet)")
    (folder / paths.MANIFEST_NAME).write_text("{}", encoding="utf-8")
    return tmp_path, songs


def test_the_measures_of_one_song():
    columns = ", ".join(
        f"{50.0 if topic in ('T01', 'T02') else 0.0} AS {topic}" for topic in TOPIC_IDS
    )
    wanted = ("breadth", "love", "love_narrow_share", "selfhood_share", "family_A_share")
    measures = ", ".join(f"{scores.MEASURES[name]} AS {name}" for name in wanted)
    row = duckdb.connect().execute(f"SELECT {measures} FROM (SELECT {columns})").fetchone()
    assert row == pytest.approx((2, 100 / 6, 1, 0, 1))


def test_a_yearly_mean_and_its_interval_match_the_songs(tmp_path):
    data, songs = release(tmp_path)
    cells = scores.cell_table(duckdb.connect(), figure_data.latest_release(data))
    assert cells["songs"].sum() == len(songs)
    assert (cells["songs"] - cells["breadth_n"]).sum() == 1
    part = songs[songs["country_iso3"].isin(["BRA", "USA"]) & (songs["year"] == 1985)]
    kept = cells[cells["country_iso3"].isin(["BRA", "USA"])]
    by_song = scores.yearly(kept, "T05").loc[1985]
    error = 1.96 * part["T05"].std(ddof=1) / np.sqrt(len(part))
    assert by_song["value"] == pytest.approx(part["T05"].mean())
    assert by_song["high"] - by_song["value"] == pytest.approx(error)
    usa = part.loc[part["country_iso3"] == "USA", "T05"].mean()
    assert scores.yearly(kept, "T05", scores.COUNTRY).loc[1985, "value"] == pytest.approx(usa)
    smooth = scores.series(kept, "T05").set_index("year")["value"]
    assert smooth[1951] == pytest.approx(scores.yearly(kept, "T05").loc[1950:1953, "value"].mean())
    assert np.isnan(smooth[1970])


def test_build_writes_every_figure_with_one_sample_per_name(tmp_path, monkeypatch):
    monkeypatch.setattr(figure_data, "EXTENDED_MIN_SCORED_SONGS", 400)
    monkeypatch.setattr(ps, "DPI", 40)
    data, songs = release(tmp_path)
    reports = {
        report["figure"]: report for report in topic_trend_figures.build(data, tmp_path / "out")
    }
    assert len(reports) == 69
    for name, report in reports.items():
        figure = tmp_path / "out" / name / name
        assert figure.with_suffix(".png").read_bytes()[:4] == b"\x89PNG"
        note = figure.with_suffix(".tex").read_text(encoding="utf-8")
        assert f"Sample: {report['countries_out']} countries" in note
        assert json.loads(figure.with_suffix(".json").read_text(encoding="utf-8"))["values"]
        assert report["countries_in"] == len(COUNTRIES)

    countries = {name: report["countries_out"] for name, report in reports.items()}
    core = [
        name
        for name in reports
        if name.endswith(("_core", "_core_family_d", "_core_largest_changes"))
    ]
    assert len(core) == 23 and {countries[name] for name in core} == {4}
    by_year = [name for name in core if "early_and_late" not in name]
    assert {reports[name]["songs"] for name in by_year} == {CORE_SONGS}
    assert reports["topic_breadth_by_year_core"]["songs_by_exception"] == len(YEARS)
    assert reports["topic_turnover_family_a_core_country_means"]["songs"] == CORE_SONGS - THIN[2]
    assert countries["topic_scores_early_and_late_usa"] == 1
    assert countries["topic_scores_early_and_late_core_without_usa"] == 3
    assert countries["topic_scores_early_and_late_core_high_income_without_usa"] == 2
    assert countries["topic_scores_early_and_late_core_not_high_income"] == 1
    assert countries["topic_turnover_core_without_gbr_usa"] == 2
    assert countries["topic_trends_family_a_usa_gbr"] == 2
    assert countries["topic_trends_family_a_extended"] == 6
    early_late = reports["topic_scores_early_and_late_core"]
    assert early_late["songs"] == 4 * 26 * 12
    assert list(early_late["left_out"].values())[0] == ["MEX", "THN", "ZZZ"]

    region = reports["spirituality_by_region"]
    assert list(region["left_out"].values()) == [["ZZZ"], ["THN"], ["USA"]]
    assert region["countries_out"] == 4
    folder = tmp_path / "out" / "spirituality_by_region"
    assert "Left out, no region (1): ZZZ." in (folder / "spirituality_by_region.tex").read_text(
        encoding="utf-8"
    )
    values = json.loads((folder / "spirituality_by_region.json").read_text(encoding="utf-8"))[
        "values"
    ]
    assert [row["region"] for row in values["trends"]] == [
        "Europe & Central Asia",
        "Latin America & Caribbean",
    ]
    distance = reports["topic_scores_distance_to_usa"]
    assert distance["countries_out"] == 4
    assert distance["songs"] == CORE_SONGS - THIN[2]
    folder = tmp_path / "out" / "topic_scores_distance_to_usa"
    lines = pd.DataFrame(
        json.loads((folder / f"{folder.name}.json").read_text(encoding="utf-8"))["values"]["lines"]
    )
    assert lines["decade"].tolist() == [1950, 1980, 2010] * 2
    assert set(lines["countries"]) == {3}
    core = songs[songs["country_iso3"].isin(["USA", "GBR", "FRA", "BRA"]) & (songs["year"] < 1960)]
    years = core.groupby(["country_iso3", "year"])[list(TOPIC_IDS)].mean()
    decade = years.groupby("country_iso3").mean()
    others = decade.drop(index="USA")
    gap = (others - decade.loc["USA"]).abs().mean(axis=1)
    correlation = others.T.corrwith(decade.loc["USA"])
    first = lines[lines["decade"] == 1950].set_index("line")
    assert first.loc["Mean absolute gap to the USA", "value"] == pytest.approx(gap.mean())
    assert first.loc["Mean absolute gap to the USA", "low"] == pytest.approx(gap.quantile(0.25))
    assert first.loc["Correlation with the USA", "value"] == pytest.approx(correlation.mean())
    points = tmp_path / "out" / "topic_scores_early_and_late_core_family_d"
    values = json.loads((points / f"{points.name}.json").read_text(encoding="utf-8"))["values"]
    assert len(values["points"]) == len(TOPIC_IDS)
    assert sum(point["emphasized"] for point in values["points"]) == 6
