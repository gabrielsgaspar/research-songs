"""The regression figures (cross-section, panel and year effects), on a small invented release."""

import json

import duckdb
import numpy as np
import pandas as pd
import pytest

from songs.common import paths
from songs.common import plot_style as ps
from songs.stage_30_topics.topic_ids import (
    FAMILY_LABELS,
    FAMILY_TOPIC_IDS,
    TOPIC_IDS,
    TOPIC_LABELS,
)
from songs.stage_50_analysis import figure_data as fd
from songs.stage_50_analysis import gdp_cross_section_figures as cross
from songs.stage_50_analysis import gdp_panel_figures as panel_figures
from songs.stage_50_analysis import regressions as rg
from songs.stage_50_analysis import year_effect_figures as year_effects

CODES = ["AAA", "BBB", "CCC", "DDD", "EEE", "FFF", "GGG", "HHH", "III", "JJJ", "USA", "ZZZ"]
YEARS = range(1960, 1976)
ONE_FAMILY = {"E": FAMILY_TOPIC_IDS["E"]}
# The songs of each country in each year, and in all years.
PER_YEAR = {iso3: 3 if iso3 == "GGG" else 6 + index % 4 for index, iso3 in enumerate(CODES)}
SONGS = {iso3: len(YEARS) * count for iso3, count in PER_YEAR.items()}


@pytest.fixture(scope="module")
def data(tmp_path_factory):
    """Write an invented release of 12 countries and 16 years, with scores from a fixed seed.

    GGG has 3 songs in each year, the other countries have 6 to 9. HHH is not Core. ZZZ has no
    region, EEE no GDP per capita and III no income group. BBB has 12 scored songs in 1970
    and the other country-years have 60. T13 rises by 0.5 in each year in every country.
    """
    root = tmp_path_factory.mktemp("data")
    folder = paths.analysis_dir(root, "20260101")
    folder.mkdir(parents=True)
    rng = np.random.default_rng(0)
    songs = pd.DataFrame(
        [
            (iso3, f"{iso3}{year}{n}", f"{iso3}{n % (2 + i % 5)}", year, n + year == 1960, True)
            for i, iso3 in enumerate(CODES)
            for year in YEARS
            for n in range(PER_YEAR[iso3])
        ],
        columns=["country_iso3", "song_id", "artist_id", "year", "by_exception", "scored"],
    )
    scores = pd.DataFrame(rng.integers(20, 100, size=(len(songs), 38)), columns=list(TOPIC_IDS))
    songs = pd.concat([songs, scores.astype(float)], axis=1)
    rows = songs.groupby(["country_iso3", "year"], as_index=False)[list(TOPIC_IDS)].mean()
    rows = pd.concat([rows, pd.DataFrame({"country_iso3": CODES, "year": 2010})])
    index = rows["country_iso3"].map(CODES.index)
    regions = list(ps.REGION_COLORS)[:3]
    rows["T13"] = 20 + index + 0.5 * (rows["year"] - 1965)
    rows["num_songs_scored"] = np.where(rows["year"] == 2010, 0, 60)
    rows.loc[(rows["country_iso3"] == "BBB") & (rows["year"] == 1970), "num_songs_scored"] = 12
    rows["num_artists"] = 3 + (index + rows["year"]) % 5
    rows["country_name"] = rows["country_iso3"]
    rows["region_name"] = [None if i == 11 else regions[i % 3] for i in index]
    rows["world_bank_income_group"] = [
        None if i == 8 else ("High income", "Low income")[i % 2] for i in index
    ]
    rows["analysis_tier"] = np.where(rows["country_iso3"] == "HHH", "Total", "Core")
    trend = rows["year"] - 1960
    rows["gdp_per_capita"] = np.exp(8 + 0.2 * index + 0.03 * trend + rng.normal(0, 0.1, len(rows)))
    rows.loc[rows["country_iso3"] == "EEE", "gdp_per_capita"] = None
    rows["population_total"] = np.exp(
        14 + 0.3 * index + 0.01 * trend + rng.normal(0, 0.05, len(rows))
    )
    rows["log_population"] = np.log(rows["population_total"])
    undated = songs.iloc[[0]].assign(song_id="undated", year=None, scored=False)
    songs = pd.concat([songs, undated]).astype({"year": "Int32"})
    connection = duckdb.connect()
    for name, frame in (("songs", songs), ("country_year", rows)):
        connection.register("frame", frame)
        connection.execute(f"COPY frame TO '{(folder / name).as_posix()}.parquet' (FORMAT parquet)")
    (folder / paths.MANIFEST_NAME).write_text("{}", encoding="utf-8")
    return root


def figure_files(folder, report):
    """Check the three files of one figure; return its note and the values of its data file."""
    stem = folder / report["figure"] / report["figure"]
    assert stem.with_suffix(".png").read_bytes()[:4] == b"\x89PNG"
    note = stem.with_suffix(".tex").read_text(encoding="utf-8")
    assert f"Sample: {report['countries_out']} countries" in note
    record = json.loads(stem.with_suffix(".json").read_text(encoding="utf-8"))
    assert record["sample"]["songs"] == report["songs"]
    return note, record["values"]


def left_out(report):
    return {reason: codes for reason, codes in report["left_out"].items() if codes}


def test_year_effects_are_relative_to_the_base_year_in_base_decade_units(data, tmp_path):
    reports = {r["figure"]: r for r in year_effects.build(data, tmp_path)}
    assert list(reports) == list(year_effects.FIGURES)
    few = "no country-year with 25 scored songs or more"
    for report in reports.values():
        note, values = figure_files(tmp_path, report)
        assert f"The figure uses {report['country_years_out']:,} country-years" in note
        assert values["country_years"] == report["country_years_out"]
        assert few in report["left_out"]
    everything = reports["love_selfhood_and_spirituality_year_effects"]
    assert (everything["countries_out"], everything["country_years_out"]) == (12, 12 * 16 - 1)
    assert everything["songs"] == 60 * (12 * 16 - 1)
    _, values = figure_files(tmp_path, everything)
    assert list(values["measures"]) == [
        FAMILY_LABELS["A"],
        f"{FAMILY_LABELS['C']} (T15 to T18)",
        TOPIC_LABELS["T13"],
    ]
    faith = values["measures"][TOPIC_LABELS["T13"]]
    assert (faith["n"], faith["clusters"]) == (191, 12)
    for row in faith["effects"]:
        assert row["estimate"] * faith["base_sd"] == pytest.approx(0.5 * (row["year"] - 1965))
        assert row["standard_error"] == pytest.approx(0, abs=1e-6)
        assert row["ci95_low"] <= row["estimate"] <= row["ci95_high"]

    rich = reports["love_and_selfhood_year_effects_high_income_without_usa"]
    assert left_out(rich) == {
        "no World Bank income group": ["III"],
        "not a high-income country": ["BBB", "DDD", "FFF", "HHH", "JJJ", "ZZZ"],
        "USA is left out by design": ["USA"],
    }
    assert rich["countries_out"] == 4
    usa = reports["love_and_selfhood_year_effects_usa"]
    note, values = figure_files(tmp_path, usa)
    assert (usa["countries_out"], usa["country_years_out"]) == (1, 16)
    assert "there is no interval" in note and "cluster" not in note
    love = values["measures"][FAMILY_LABELS["A"]]
    assert set(love["effects"][0]) == {"year", "estimate"}
    assert [row["estimate"] for row in love["effects"] if row["year"] == 1965] == [0]


def test_year_effects_refuse_a_sample_with_no_base_year(data):
    rows = fd.country_years(duckdb.connect(), fd.latest_release(data))
    with pytest.raises(ValueError, match="1965"):
        year_effects.year_effects(rows[rows["year"] != 1965], ("T13",))


def test_cross_section_figures_use_one_sample_and_report_the_rows(data, tmp_path, monkeypatch):
    monkeypatch.setattr(fd, "EXTENDED_MIN_SCORED_SONGS", 50)
    monkeypatch.setattr(cross, "FAMILY_TOPIC_IDS", ONE_FAMILY)
    reports = cross.build(data, tmp_path)
    names = [report["figure"] for report in reports]
    assert names == [f"{stem}_family_e" for stem in (*cross.FIGURES, cross.CROSS_AND_PANEL)] + [
        cross.PARTIAL
    ]
    table = cross.country_table(duckdb.connect(), fd.latest_release(data))
    kept, _ = cross.sample_countries(table)
    for report in reports[:-1]:
        note, values = figure_files(tmp_path, report)
        assert left_out(report) == {
            "under 50 scored songs": ["GGG"],
            "no region": ["ZZZ"],
            "no GDP per capita in 2010": ["EEE"],
        }
        assert (report["countries_in"], report["countries_out"]) == (12, 9)
        assert report["songs"] == sum(SONGS.values()) - SONGS["GGG"] - SONGS["ZZZ"] - SONGS["EEE"]
        assert report["songs_by_exception"] == 9
        assert "the same 9 countries" in note and "same as a cluster for each country" in note
        estimates = pd.DataFrame(values["estimates"])
        assert set(estimates["topic"]) == set(ONE_FAMILY["E"])
        cross_rows = estimates[estimates["clusters"].isna()]
        assert set(cross_rows["n"]) == {9}
        assert (cross_rows["ci95_low"] < cross_rows["ci90_low"]).all()
        assert (cross_rows["ci90_high"] < cross_rows["ci95_high"]).all()

    _, values = figure_files(tmp_path, reports[0])
    first = values["estimates"][0]
    assert (first["topic"], first["series"]) == ("T28", "No fixed effects")
    slope = np.polyfit(kept[cross.GDP], kept["log_mean_T28"], 1)[0]
    assert first["estimate"] == pytest.approx(slope)

    _, values = figure_files(tmp_path, reports[2])
    shares = pd.DataFrame(values["estimates"])
    one = shares.iloc[0]
    assert one["estimate"] == pytest.approx(100 * slope / np.std(kept["log_mean_T28"]))
    assert one["outcome_sd"] == pytest.approx(np.std(kept["log_mean_T28"]))
    assert set(values["outcomes"]) == {"mean", "share"}

    both = reports[3]
    note, values = figure_files(tmp_path, both)
    assert (both["panel_countries_out"], both["country_years_out"]) == (9, 9 * 16)
    assert "The panel models use 144 country-years of 9 countries" in note
    assert set(pd.DataFrame(values["estimates"])["clusters"].dropna()) == {9}

    partial = reports[-1]
    note, values = figure_files(tmp_path, partial)
    assert left_out(partial) == {"no region": ["ZZZ"], "no GDP per capita in 2010": ["EEE"]}
    assert (partial["countries_out"], partial["songs"]) == (
        10,
        sum(SONGS.values()) - SONGS["ZZZ"] - SONGS["EEE"] + 1,
    )
    for mark, effects in cross.PARTIAL_PANELS.items():
        points = pd.DataFrame(values["panels"][mark]["points"])
        fit = values["panels"][mark]["fit"]
        assert fit["n"] == len(points) == 10
        residual_slope = (points[cross.GDP] * points["log_eligible_songs"]).sum() / (
            points[cross.GDP] ** 2
        ).sum()
        assert fit["estimate"] == pytest.approx(residual_slope)
        assert values["panels"][mark]["fixed_effects"] == list(effects)


def test_panel_figures_use_the_same_rows_in_each_model(data, tmp_path, monkeypatch):
    monkeypatch.setattr(panel_figures, "FAMILY_TOPIC_IDS", ONE_FAMILY)
    reports = {r["figure"]: r for r in panel_figures.build(data, tmp_path)}
    assert list(reports) == [
        *(f"{stem}_family_e" for stem in (*panel_figures.DYNAMIC, *panel_figures.STATIC)),
        *panel_figures.HEADLINE_FIGURES,
    ]
    reasons = {
        "not in the Core sample (under 100 songs in a required decade)": ["HHH"],
        "no region": ["ZZZ"],
        "no country-year with GDP per capita": ["EEE"],
    }
    lagged, static = 9 * 12, 9 * 16
    for name, report in reports.items():
        note, values = figure_files(tmp_path, report)
        estimates = pd.DataFrame(values["estimates"])
        assert "one cluster for each country" in note
        assert report["country_years_in"] == 12 * 16
        if name == "gdp_panel_mean_of_scores_of_20_or_more":
            continue
        assert left_out(report) == reasons
        assert report["countries_out"] == 9
        rows = static if name.split("_family")[0] in panel_figures.STATIC else lagged
        assert report["country_years_out"] == values["country_years"] == rows
        assert report["songs"] == 60 * rows - 48
        if name != "gdp_panel_sample_rules":
            assert set(estimates["n"]) == {rows}
            assert f"All models use the same {rows} country-years" in note
        assert set(estimates["clusters"]) == {9}

    table = panel_figures.panel_table(duckdb.connect(), fd.latest_release(data))
    kept, _ = panel_figures.sample_rows(table)
    name = "gdp_panel_count_controls_region_and_year_effects_family_e"
    estimates = pd.DataFrame(figure_files(tmp_path, reports[name])[1]["estimates"])
    row = estimates[(estimates["topic"] == "T28") & (estimates["series"] == "Log artists")].iloc[0]
    fit = rg.least_squares(
        kept,
        "log_mean_T28",
        [panel_figures.GDP, "log_artists"],
        fixed_effects=["region_name", "year"],
        cluster="country_iso3",
    )
    assert row["estimate"] == pytest.approx(fit.coefficients[0])
    assert row["standard_error"] == pytest.approx(fit.standard_errors[0])

    three = pd.DataFrame(
        figure_files(tmp_path, reports["gdp_panel_three_specifications_family_e"])[1]["estimates"]
    )
    assert len(three) == 3 * 2 * len(ONE_FAMILY["E"])
    assert set(three["specification"]) == {"(1)", "(2)", "(3)"}
    assert set(three["series"]) == {"Short run", "Long run"}

    note, values = figure_files(tmp_path, reports["gdp_panel_sample_rules"])
    counts = {label: sample["country_years"] for label, sample in values["samples"].items()}
    assert counts == {
        "1 song or more": lagged,
        "10 songs or more": lagged,
        "25 songs or more": lagged - 5,
        "50 songs or more": lagged - 5,
        "A row in each year": lagged,
    }
    assert "25 songs or more, 103 country-years of 9 countries" in note
    high = reports["gdp_panel_mean_of_scores_of_20_or_more"]
    assert left_out(high) == reasons | {
        "no country-year with 5 songs at a score of 20 or more for each topic of the figure": [
            "GGG"
        ]
    }
    assert (high["countries_out"], high["country_years_out"]) == (8, 8 * 12)


def test_a_country_with_a_missing_year_is_not_in_the_each_year_sample(data):
    table = panel_figures.panel_table(duckdb.connect(), fd.latest_release(data))
    gap = table[~((table["country_iso3"] == "CCC") & (table["year"] == 1968))]
    kept, out = panel_figures.sample_rows(gap, each_year=True)
    assert out["no row in one or more years from 1960 to 1975"] == ["CCC"]
    assert kept["country_iso3"].nunique() == 8
    lagged, _ = panel_figures.sample_rows(gap, lags=True)
    assert set(lagged.loc[lagged["country_iso3"] == "CCC", "year"]) == {
        1964,
        1965,
        1966,
        1967,
        *range(1973, 1976),
    }
