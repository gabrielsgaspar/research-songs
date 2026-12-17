"""The validation figures and tables, on a small invented release."""

import json
import re

import duckdb
import numpy as np
import pandas as pd
import pytest

from songs.common import exhibits, paths
from songs.common import plot_style as ps
from songs.common.data_sources import DataSource, load_sources
from songs.stage_30_topics.topic_ids import FAMILY_TOPIC_IDS, TOPIC_IDS
from songs.stage_50_analysis import figure_data as fd
from songs.stage_50_analysis import validation_figures as vf

REGIONS = list(ps.REGION_COLORS)[:3]
CODES = ["USA", "GBR", "IRL", "GRC", "PRT", "ITA", "ESP", "EGY", "TUN", "MAR", "JOR"]
CODES += [f"{letter * 3}" for letter in "ABCDEFGHIJKLM"]
# KKK has too few songs for the baseline, and ZZZ has no region.
FEW, NO_REGION = "KKK", "ZZZ"
ALL = [*CODES, NO_REGION]
LATENT = {code: index / len(ALL) for index, code in enumerate(ALL)}
NEW_COLUMNS = (
    "ivs_*",
    "hofstede_*",
    "whr_*",
    "alcohol_litres_per_capita",
    "cannabis_use_prevalence",
    "drug_use_death_rate",
    "unemployment_rate",
    "marriage_rate_per_1000",
    "singulate_mean_age_at_marriage_women",
    "currently_married_women_25_29",
)


def per_year(code: str, year: int) -> int:
    if year < vf.BASELINE_FIRST_YEAR:
        return 12
    return 40 if code == FEW else 60 if year < 1990 else 170


def songs_frame(rng: np.random.Generator) -> pd.DataFrame:
    """Invent the songs: love topics fall and faith rises with the latent value of a country."""
    keys = [
        (code, year)
        for code in ALL
        for year in range(1950, 2020)
        for _ in range(per_year(code, year))
    ]
    frame = pd.DataFrame(keys, columns=["country_iso3", "year"])
    latent = frame["country_iso3"].map(LATENT).to_numpy()
    chance = np.full((len(frame), len(TOPIC_IDS)), 0.15)
    for topic in FAMILY_TOPIC_IDS["A"]:
        chance[:, TOPIC_IDS.index(topic)] = 0.35 - 0.25 * latent
    chance[:, TOPIC_IDS.index("T13")] = 0.05 + 0.4 * latent
    scores = np.where(rng.random(chance.shape) < chance, 60.0, 5.0)
    frame = pd.concat([frame, pd.DataFrame(scores, columns=list(TOPIC_IDS))], axis=1)
    frame.insert(1, "song_id", [f"s{n}" for n in range(len(frame))])
    frame.insert(2, "artist_id", frame["song_id"])
    frame["by_exception"] = frame.index % 50 == 0
    frame["scored"] = frame.index % 97 != 0
    frame.loc[~frame["scored"], list(TOPIC_IDS)] = np.nan
    return frame.astype({"year": "Int32"})


def panel_frame(rng: np.random.Generator) -> pd.DataFrame:
    """Invent the country-year table, with measures in some years only, and no drug deaths."""
    rows = pd.DataFrame(
        [(code, year) for code in ALL for year in range(1950, 2023)],
        columns=["country_iso3", "year"],
    )
    index = rows["country_iso3"].map(ALL.index)
    latent = rows["country_iso3"].map(LATENT)
    noise = rng.normal(0, 0.1, (len(rows), 20))
    fixed = {code: rng.uniform(0, 100, 6) for code in ALL}
    rows["country_name"] = rows["country_iso3"]
    rows["region_name"] = [
        None if code == NO_REGION else REGIONS[i % 3]
        for code, i in zip(rows["country_iso3"], index, strict=True)
    ]
    rows["world_bank_income_group"] = np.where(index % 2 == 0, "High income", "Low income")
    rows["analysis_tier"] = "Core"
    rows["gdp_per_capita"] = np.exp(
        8 + 0.3 * (index % 5) + 0.02 * (rows["year"] - 1950) + noise[:, 0]
    )
    rows["population_total"] = np.exp(15 + index % 4 / 2 + noise[:, 1])
    rows["log_population"] = np.log(rows["population_total"])
    survey = rows["year"].isin([1990, 2000, 2010])
    for number, item in enumerate(vf.RELIGION_ITEMS):
        rows[item] = (latent + noise[:, 2 + number]).where(survey)
    for number, item in enumerate(
        ["ivs_trust_people", "ivs_trust_neighborhood", "ivs_trust_family", *vf.ENVIRONMENT]
    ):
        rows[item] = (rng.uniform(0, 1) + index % 5 + noise[:, 6 + number]).where(survey)
    for number, item in enumerate(vf.HOFSTEDE):
        rows[item] = rows["country_iso3"].map(lambda code, n=number: fixed[code][n])
    for item in vf.BARRO_MCCLEARY:
        rows[item] = rows["country_iso3"].map(lambda code: fixed[code][0] / 100)
    for item in vf.GALLUP:
        rows[item] = rows["country_iso3"].map(lambda code: fixed[code][1])
    for number, item in enumerate(vf.WHR):
        rows[item] = (index % 7 + noise[:, 12 + number]).where(rows["year"].between(2005, 2019))
    rows["alcohol_litres_per_capita"] = 5 + index % 4 + noise[:, 15]
    rows["cannabis_use_prevalence"] = 2 + (index * 7) % 5 + noise[:, 16]
    rows[vf.DIVORCE] = 1 + 3 * latent + 0.02 * (rows["year"] - 1970) + noise[:, 17]
    rows["marriage_rate_per_1000"] = np.nan
    rows["singulate_mean_age_at_marriage_women"] = 22 + 6 * latent + noise[:, 18]
    rows["currently_married_women_25_29"] = 70 - 30 * latent + noise[:, 19]
    rows["unemployment_rate"] = 5 + index % 6 + (rows["year"] - 2000).clip(0) / 10
    return rows


@pytest.fixture(scope="module")
def release_root(tmp_path_factory):
    root = tmp_path_factory.mktemp("data")
    folder = paths.analysis_dir(root, "20260101")
    folder.mkdir(parents=True)
    rng = np.random.default_rng(7)
    connection = duckdb.connect()
    for name, frame in (("songs", songs_frame(rng)), ("country_year", panel_frame(rng))):
        connection.register("frame", frame)
        connection.execute(f"COPY frame TO '{(folder / name).as_posix()}.parquet' (FORMAT parquet)")
    counts = {"counts": {"songs": 999_999, "countries": len(ALL)}}
    (folder / paths.MANIFEST_NAME).write_text(json.dumps(counts), encoding="utf-8")
    return root


def invented_sources():
    invented = DataSource(
        id="invented_validation",
        concept="Invented validation measures",
        status="canonical",
        columns=NEW_COLUMNS,
        source="Invented source",
        version="test",
        url="https://example.org",
        raw_path="raw/invented/",
        checked=True,
        unit="invented units",
    )
    return [*load_sources(), invented]


@pytest.fixture(scope="module")
def built(release_root, tmp_path_factory):
    """Run the whole build once; return the exhibits folder and the reports by name."""
    folder = tmp_path_factory.mktemp("exhibits")
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(vf, "load_sources", invented_sources)
        reports = vf.build(release_root, folder)
    return folder, {report["figure"]: report for report in reports}


@pytest.fixture
def release(release_root):
    return vf.read_release(duckdb.connect(), fd.latest_release(release_root))


def record(folder, name):
    return json.loads((folder / "figures" / name / f"{name}.json").read_text(encoding="utf-8"))


def test_the_definitions_are_fixed():
    assert (vf.BASELINE_FIRST_YEAR, vf.LAST_YEAR, vf.BASELINE_THRESHOLD) == (1970, 2019, 5000)
    assert vf.FIRST_YEARS == (1950, 1970, 1990) and vf.THRESHOLDS == (1000, 5000)
    assert vf.SCORE_CUTOFF == 20 and vf.PANEL_MIN_SONGS == 30
    assert vf.COMPONENT_INPUTS[vf.LOVE] == FAMILY_TOPIC_IDS["A"]
    assert vf.COMPONENT_INPUTS[vf.SELF] == FAMILY_TOPIC_IDS["C"]
    assert len(vf.RELIGION_ITEMS) == 4
    assert {"USA", "GBR"} <= set(vf.ENGLISH_SPEAKING)
    assert vf.GROUPS["high-income countries"] == ("world_bank_income_group", (vf.HIGH_INCOME,))
    assert set(ps.REGION_COLORS) <= set(vf.GROUPS)


def test_the_specifications_add_one_control_at_a_time():
    assert list(vf.SPECIFICATIONS) == ["(1)", "(2)", "(3)", "(4)", "(5)"]
    assert vf.SPECIFICATIONS["(1)"] == ((), ())
    controls = [vf.SPECIFICATIONS[key][0] for key in vf.SPECIFICATIONS]
    assert controls[1:] == [(), ("log_songs",), ("log_songs", "log_population"), vf.CONTROLS]
    assert all(effects == vf.REGION for _, effects in list(vf.SPECIFICATIONS.values())[1:])
    assert vf.MAIN_SPECIFICATION in vf.SPECIFICATIONS


def test_first_component_points_up_and_has_unit_spread():
    rng = np.random.default_rng(1)
    base = rng.normal(size=30)
    frame = pd.DataFrame({"a": base + rng.normal(0, 0.1, 30), "b": base + rng.normal(0, 0.1, 30)})
    component, info = vf.first_component(frame, ["a", "b"])
    assert component.std() == pytest.approx(1)
    assert np.corrcoef(component, base)[0, 1] > 0.9
    assert sum(info["loadings"].values()) > 0 and info["countries"] == 30
    assert 0.5 < info["variance_share"] <= 1
    few, info = vf.first_component(frame.head(vf.MIN_COUNTRIES - 1), ["a", "b"])
    assert few.isna().all() and info == {}


def test_first_component_gives_the_named_input_a_positive_loading():
    rng = np.random.default_rng(2)
    base = rng.normal(size=30)
    frame = pd.DataFrame({"up": base + rng.normal(0, 0.1, 30), "down": -base})
    for positive in ("up", "down"):
        component, info = vf.first_component(frame, ["up", "down"], positive)
        assert info["loadings"][positive] > 0
        assert np.corrcoef(component, frame[positive])[0, 1] > 0.9
    assert set(vf.COMPONENT_DIRECTION) <= set(vf.COMPONENT_INPUTS)
    for key, column in vf.COMPONENT_DIRECTION.items():
        assert column in vf.COMPONENT_INPUTS[key]


def test_the_country_table_counts_the_songs_of_the_window(release, release_root):
    frame, components = vf.country_table(release, 1990, 5000)
    path = fd.latest_release(release_root) / "songs.parquet"
    songs = duckdb.connect().execute("SELECT * FROM read_parquet(?)", [str(path)]).df()
    window = songs[songs["scored"] & songs["year"].between(1990, 2019)]
    usa = frame.set_index("country_iso3").loc["USA"]
    mine = window[window["country_iso3"] == "USA"]
    assert usa["scored_songs"] == len(mine)
    assert usa["T13"] == pytest.approx(100 * (mine["T13"] >= vf.SCORE_CUTOFF).mean())
    assert (usa["first_year"], usa["last_year"]) == (1990, 2019)
    mean, _ = vf.country_table(release, 1990, 5000, vf.MEAN)
    assert mean.set_index("country_iso3").loc["USA", "T13"] == pytest.approx(mine["T13"].mean())
    panel = release.panel[release.panel["country_iso3"] == "USA"]
    assert usa["ivs_religion_important"] == pytest.approx(panel["ivs_religion_important"].mean())
    assert usa["log_gdp"] == pytest.approx(
        np.log(panel.query("year >= 1990 and year <= 2019")["gdp_per_capita"].mean())
    )
    assert np.isnan(usa["drug_use_death_rate"])
    assert components[vf.LOVE]["countries"] == len(ALL) - 1
    love = frame.set_index("country_iso3")[vf.LOVE]
    assert love["AAA"] > love["MMM"]


def test_the_sample_names_each_country_under_its_first_reason(release):
    frame, _ = vf.country_table(release)
    kept, left_out = vf.sample(frame, ["T13", vf.RELIGIOSITY], 5000, 1970, ["the United States"])
    assert left_out["under 5,000 scored songs from 1970 to 2019"] == [FEW]
    assert left_out["no region"] == [NO_REGION]
    assert left_out["the United States, left out by design"] == ["USA"]
    assert len(kept) == len(ALL) - 3
    kept, _ = vf.sample(frame, [], 1000, 1970)
    assert FEW in set(kept["country_iso3"])


def test_estimate_without_controls_is_the_correlation(release):
    frame, _ = vf.country_table(release)
    kept, _ = vf.sample(frame, ["T13", vf.RELIGIOSITY], 5000, 1970)
    found = vf.estimate_for(release, "T13", vf.RELIGIOSITY, "(1)")
    assert found is not None
    assert found["estimate"] == pytest.approx(np.corrcoef(kept["T13"], kept[vf.RELIGIOSITY])[0, 1])
    assert found["estimate"] > 0.5 and found["countries"] == len(kept)
    assert found["ci95_low"] < found["ci90_low"] < found["estimate"] < found["ci90_high"]
    assert vf.estimate_for(release, "T38", "drug_use_death_rate", "(1)") is None


def test_every_exhibit_is_written_or_skipped_with_its_reason(built):
    folder, reports = built
    assert list(reports) == list(vf.figures())
    skipped = {name: report["skipped"] for name, report in reports.items() if "skipped" in report}
    # The test panel has no drug deaths and no marriage rate, and too few invented songs of
    # 2010 to 2019 for the social connection exhibits.
    unseen = ("validation_drug_deaths", "validation_love_marriage_rate")
    connection = (
        "validation_social_connection",
        "validation_social_connection_component",
        "validation_isolation_loadings",
    )
    assert set(skipped) == {
        name for figure in (*unseen, *connection) for name in (figure, f"{figure}_variables")
    } - {"validation_isolation_loadings_variables"}
    assert "fewer than" in skipped["validation_social_connection"]
    assert "drug_use_death_rate" in skipped["validation_drug_deaths"]
    for name, report in reports.items():
        if name in skipped:
            assert not (folder / "figures" / name).exists()
            continue
        path = folder / report["file"]
        if report["file"].startswith("tables/"):
            text = path.read_text(encoding="utf-8")
            assert text.startswith(r"\begin{tabular*}{\linewidth}") and "Notes:" in text
            continue
        names = sorted(item.name for item in path.iterdir())
        assert names == sorted(name + suffix for suffix in exhibits.FIGURE_SUFFIXES)
        data = record(folder, name)
        assert tuple(data) == ps.FIGURE_KEYS and data["values"]
        assert f"Sample: {report['countries_out']} countries" in data["note"]
        assert data["source"].startswith("analysis release 20260101")
        assert not re.search(r"\bT\d\d\b|validation_|_pc1|\(T\d", data["note"]), name


def test_the_scatters_use_one_sample_and_state_the_fit(built):
    folder, reports = built
    data = record(folder, "validation_loneliness_gallup")
    assert [panel["n"] for panel in data["values"]["panels"]] == [
        reports["validation_loneliness_gallup"]["countries_out"]
    ] * 3
    faith = record(folder, "validation_religiosity")["values"]["panels"][0]
    assert faith["correlation"] > 0.5 and faith["n"] == len(ALL) - 2
    assert "first principal component" in record(folder, "validation_religiosity")["note"]
    wider = record(folder, "validation_loneliness_gallup_1000")["values"]["panels"][0]
    assert wider["n"] == faith["n"] + 1


def test_the_specification_figures_hold_each_specification(built):
    folder, _ = built
    estimates = pd.DataFrame(
        record(folder, "validation_love_divorce_specifications")["values"]["estimates"]
    )
    assert sorted(estimates["topic"].unique()) == list(vf.SPECIFICATIONS)
    assert set(estimates["series"]) == {"Without religiosity", "With religiosity"}
    assert estimates.groupby("series")["countries"].nunique().eq(1).all()
    assert (estimates.query("series == 'Without religiosity'")["estimate"] < 0).all()
    hofstede = pd.DataFrame(
        record(folder, "validation_hofstede_specifications")["values"]["estimates"]
    )
    assert len(hofstede) == 2 * len(vf.HOFSTEDE_EXERCISES)
    topics = pd.DataFrame(record(folder, "validation_love_topics_divorce")["values"]["estimates"])
    assert len(topics) == 5 * (1 + len(FAMILY_TOPIC_IDS["A"]))


def test_the_panel_has_fixed_effects_and_long_differences(built):
    folder, reports = built
    data = record(folder, "validation_love_divorce_panel")
    estimates = pd.DataFrame(data["values"]["estimates"])
    assert set(estimates["series"]) == {"Country and year fixed effects", "Long differences"}
    fixed = estimates[estimates["series"] == "Country and year fixed effects"]
    assert (fixed["clusters"] == reports["validation_love_divorce_panel"]["countries_out"]).all()
    assert "one cluster for each country" in data["note"]


def test_the_robustness_figures_hold_each_variant(built):
    folder, _ = built
    windows = pd.DataFrame(record(folder, "validation_windows")["values"]["estimates"])
    assert set(windows["series"]) == {"1950 to 2019", "1970 to 2019", "1990 to 2019"}
    groups = pd.DataFrame(record(folder, "validation_groups")["values"]["estimates"])
    assert groups["series"].nunique() <= len(ps.CATEGORICAL)
    lowest = groups[groups["series"] == vf.LOWEST].set_index("topic")["estimate"]
    highest = groups[groups["series"] == vf.HIGHEST].set_index("topic")["estimate"]
    assert (lowest <= highest).all() and len(lowest) == len(vf.MAIN_EXERCISES)
    mean = pd.DataFrame(record(folder, "validation_mean_score")["values"]["estimates"])
    assert set(mean["series"]) == {"Share of songs (%)", "Mean score"}


def test_the_series_count_the_songs_of_each_year(built, release):
    folder, _ = built
    data = record(folder, "validation_debt_crisis")["values"]["pooled"]
    assert data["years"] == list(range(2000, 2020))
    expected = release.years[release.years["country_iso3"].isin(vf.CRISIS_COUNTRIES)]
    expected = expected[expected["year"].between(2000, 2019)].groupby("year")["songs"].sum()
    assert list(data["songs"].values()) == expected.tolist()
    assert set(data["macro"][0]) == {"year", "gdp_growth", "unemployment_rate"}
    countries = record(folder, "validation_arab_spring_others")["values"]
    assert set(countries) == set(vf.ARAB_SPRING_OTHERS)


def test_the_tables_count_the_samples_and_the_exercises(built):
    folder, _ = built
    counts = (folder / "tables" / "validation_sample_counts.tex").read_text(encoding="utf-8")
    assert f"Songs collected & {len(ALL)} & 999,999" in counts
    assert counts.count("countries with 5,000 or more &") == len(vf.FIRST_YEARS)
    summary = (folder / "tables" / "validation_summary.tex").read_text(encoding="utf-8")
    assert summary.count(r"\\") == len(vf.SUMMARY_EXERCISES) + 1
    assert "Religious faith \\& spirituality" in summary


def test_add_exhibits_adds_each_new_row_once(tmp_path):
    (tmp_path / "pyproject.toml").write_text("", encoding="utf-8")
    (tmp_path / "exhibits").mkdir()
    (tmp_path / exhibits.EXHIBITS_FILE).write_text(
        "file,command,document\nfigures/a,invented,presentation\n", encoding="utf-8"
    )
    rows = [
        {"file": name, "command": vf.COMMAND, "document": vf.DOCUMENT}
        for name in ("figures/a", "figures/b")
    ]
    assert exhibits.add_exhibits(rows, tmp_path) == 1
    assert exhibits.add_exhibits(rows, tmp_path) == 0
    assert [row["file"] for row in exhibits.load_exhibits(tmp_path)] == ["figures/a", "figures/b"]
    assert exhibits.load_exhibits(tmp_path)[1]["document"] == "validation presentation"


def test_the_window_table_lists_countries_and_the_loadings_table_has_both_inputs(built):
    folder, reports = built
    windows = (folder / "tables" / "validation_sample_windows.tex").read_text(encoding="utf-8")
    assert windows.startswith(
        r"\begin{tabular*}{\linewidth}{@{\extracolsep{\fill}}lrrrp{0.5\linewidth}}"
    )
    assert windows.count(" to 2019 &") == 6 and "plus" in windows
    assert windows.rstrip().endswith(r"\par}")  # the note ends its paragraph: justified
    loadings = (folder / "tables" / "validation_substance_loadings.tex").read_text(encoding="utf-8")
    assert "Alcohol &" in loadings and "Cannabis use &" in loadings
    assert "validation_hofstede_idv" in reports and "validation_individualism" not in reports
    variables = folder / "tables" / "validation_substance_component_variables.tex"
    text = variables.read_text(encoding="utf-8")
    assert "\u2013\u00a0Alcohol &" in text and "\u2013\u00a0Cannabis use &" in text
    assert "validation_religiosity_variables" in reports


def test_the_widths_of_the_variables_table_fill_the_line():
    assert sum(vf.VARIABLE_WIDTHS) == pytest.approx(1)
    assert vf.VARIABLE_COLUMNS.count("p{") == len(vf.VARIABLE_WIDTHS)


def test_every_measure_has_a_definition():
    assert set(vf.MEASURES) <= set(vf.DEFINITIONS)
    assert all(what and read for what, read in vf.DEFINITIONS.values())
