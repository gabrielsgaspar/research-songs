"""The count figures, on a small invented release."""

import json

import duckdb
import pandas as pd
import pytest

from songs.common import paths
from songs.stage_50_analysis import count_figures


def release(tmp_path):
    """Write an invented release: 4 countries with a region and a macro year, and 1 without."""
    folder = paths.analysis_dir(tmp_path, "20260101")
    folder.mkdir(parents=True)
    songs = pd.DataFrame(
        [
            (iso3, f"{iso3}{n}", f"a{n % 2}", year, n == 0)
            for iso3, count, year in [
                ("AAA", 10, 1945),
                ("BBB", 100, 1985),
                ("CCC", 1000, 2015),
                ("DDD", 50, 2005),
            ]
            for n in range(count)
        ]
        + [
            ("ZZZ", "z0", "a0", 1985, False),
            ("AAA", "undated", "a0", None, False),
            ("EEE", "e0", "a0", None, False),
        ],
        columns=["country_iso3", "song_id", "artist_id", "year", "by_exception"],
    ).astype({"year": "Int32"})
    panel = pd.DataFrame(
        [
            ("AAA", 2010, "South Asia", 1e4, 1e3),
            ("BBB", 2010, "North America", 1e5, None),
            ("CCC", 2010, "Sub-Saharan Africa", 1e6, 3e3),
            ("DDD", 2010, "Europe & Central Asia", 5e4, 2e3),
            ("EEE", 2010, "South Asia", None, None),
            ("ZZZ", 2010, None, 1e6, 3e3),
        ],
        columns=["country_iso3", "year", "region_name", "population_total", "gdp_per_capita"],
    )
    connection = duckdb.connect()
    for name, frame in (("songs", songs), ("country_year", panel)):
        connection.register("frame", frame)
        connection.execute(f"COPY frame TO '{(folder / name).as_posix()}.parquet' (FORMAT parquet)")
    (folder / paths.MANIFEST_NAME).write_text("{}", encoding="utf-8")
    return tmp_path


def test_log_fit_finds_the_slope_and_a_robust_error():
    x = pd.Series([1.0, 10.0, 100.0, 1000.0])
    exact = count_figures.log_fit(x, x**2)
    assert exact["slope"] == pytest.approx(2)
    assert exact["r_squared"] == pytest.approx(1)
    assert exact["standard_error"] == pytest.approx(0, abs=1e-9)
    assert count_figures.log_fit(x, pd.Series([1.0, 30.0, 80.0, 1200.0]))["standard_error"] > 0


def test_build_writes_four_figures_and_reports_the_rows(tmp_path):
    population, gdp, songs, artists = count_figures.build(release(tmp_path), tmp_path / "out")
    for report in (population, gdp, songs, artists):
        folder = tmp_path / "out" / report["figure"]
        assert (folder / f"{report['figure']}.png").read_bytes()[:4] == b"\x89PNG"
        note = (folder / f"{report['figure']}.tex").read_text(encoding="utf-8")
        record = json.loads((folder / f"{report['figure']}.json").read_text(encoding="utf-8"))
        assert f"Sample: {report['countries_out']} countries" in note
        assert "Left out, no region (1): ZZZ." in note
        assert record["sample"]["countries"] == report["countries_out"]
        assert record["sample"]["songs"] == report["songs"]
        assert record["sample"]["left_out"] == report["left_out"]
        assert report["countries_in"] == 6
        assert report["left_out"]["no region"] == ["ZZZ"]
    record = json.loads(
        (tmp_path / "out" / "songs_and_gdp_per_capita" / "songs_and_gdp_per_capita.json").read_text(
            encoding="utf-8"
        )
    )
    assert [point["country_iso3"] for point in record["values"]["points"]] == ["AAA", "CCC", "DDD"]
    assert record["values"]["fit"]["slope"] == pytest.approx(gdp["slope"])
    assert population["countries_out"] == 4
    assert population["songs"] == 1161
    assert population["songs_by_exception"] == 4
    assert population["slope"] == pytest.approx(1, abs=0.05)
    assert gdp["left_out"]["no GDP per capita in 2010"] == ["BBB", "EEE"]
    assert gdp["countries_out"] == 3
    assert songs["songs"] == 1160
    assert songs["songs_with_no_year"] == 2
    assert songs["left_out"]["no song with a year"] == ["EEE"]
    assert population["left_out"]["no population in 2010"] == ["EEE"]


def test_years_before_the_first_decade_form_one_group(tmp_path):
    table = count_figures.decade_table(
        duckdb.connect(), release(tmp_path) / "analysis" / "20260101"
    )
    aaa = table[table["country_iso3"] == "AAA"]
    assert aaa["decade"].tolist()[0] == count_figures.FIRST_DECADE - 10
    assert aaa["decade"].isna().sum() == 1
    assert aaa["artists"].tolist()[0] == 2
