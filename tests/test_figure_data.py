"""The release tables for figures and the country samples, on a small invented release."""

import duckdb
import pandas as pd
import pytest

from songs.common import paths
from songs.stage_50_analysis import figure_data
from songs.stage_50_analysis.sample_tiers import split_sample


def release(tmp_path):
    """Write an invented release: AAA is Core with 6,000 scored songs, BBB is Total with 2."""
    folder = paths.analysis_dir(tmp_path, "20260101")
    folder.mkdir(parents=True)
    songs = pd.DataFrame(
        [("AAA", 1990 + n % 2, n == 0, True) for n in range(6000)]
        + [("BBB", 1990, True, True), ("BBB", 1991, False, True), ("BBB", None, False, False)],
        columns=["country_iso3", "year", "by_exception", "scored"],
    ).astype({"year": "Int32"})
    panel = pd.DataFrame(
        [
            ("AAA", 1990, 3000, "Aland", "South Asia", "High income", "Core"),
            ("AAA", 1991, 3000, "Aland", "South Asia", "High income", "Core"),
            ("BBB", 1990, 1, "Bland", "North America", "Low income", "Total"),
            ("BBB", 1991, 1, "Bland", "North America", "Low income", "Total"),
            ("BBB", 1992, 0, "Bland", "North America", "Low income", "Total"),
        ],
        columns=[
            "country_iso3",
            "year",
            "num_songs_scored",
            "country_name",
            "region_name",
            "world_bank_income_group",
            "analysis_tier",
        ],
    )
    connection = duckdb.connect()
    for name, frame in (("songs", songs), ("country_year", panel)):
        connection.register("frame", frame)
        connection.execute(f"COPY frame TO '{(folder / name).as_posix()}.parquet' (FORMAT parquet)")
    (folder / paths.MANIFEST_NAME).write_text("{}", encoding="utf-8")
    return tmp_path


def test_countries_and_samples(tmp_path):
    folder = figure_data.latest_release(release(tmp_path))
    countries = figure_data.countries(duckdb.connect(), folder)
    assert countries["country_iso3"].tolist() == ["AAA", "BBB"]
    assert countries["songs"].tolist() == [6000, 3]
    assert countries["scored_songs"].tolist() == [6000, 2]
    assert countries["scored_by_exception"].tolist() == [1, 1]
    for sample, reason in (("Core", "not in the Core sample"), ("Extended", "under 5,000 scored")):
        kept, left_out = split_sample(countries, figure_data.sample_reasons(countries, sample))
        assert kept["country_iso3"].tolist() == ["AAA"]
        assert [(key[: len(reason)], codes) for key, codes in left_out.items()] == [
            (reason, ["BBB"])
        ]
        assert figure_data.sample_of(kept, left_out) == {
            "countries": 1,
            "first_year": 1990,
            "last_year": 1991,
            "songs": 6000,
            "by_exception": 1,
            "left_out": left_out,
        }
    assert figure_data.sample_reasons(countries, "Total") == {}
    with pytest.raises(ValueError):
        figure_data.sample_reasons(countries, "Other")


def test_country_years_keep_the_rows_with_scored_songs(tmp_path):
    folder = figure_data.latest_release(release(tmp_path))
    rows = figure_data.country_years(duckdb.connect(), folder, (1990, 1992))
    assert rows[["country_iso3", "year"]].values.tolist() == [
        ["AAA", 1990],
        ["AAA", 1991],
        ["BBB", 1990],
        ["BBB", 1991],
    ]
    assert rows["scored_by_exception"].tolist() == [1, 0, 1, 0]
    sample = figure_data.sample_of(rows, {}, songs="num_songs_scored")
    assert (sample["countries"], sample["first_year"], sample["songs"]) == (2, 1990, 6002)


def test_no_release_is_an_error(tmp_path):
    with pytest.raises(FileNotFoundError):
        figure_data.latest_release(tmp_path)
