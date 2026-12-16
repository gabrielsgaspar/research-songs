"""The survey and outcome measures of the validation exercises, on small invented inputs."""

from pathlib import Path

import duckdb
import pandas as pd
import pytest

from songs.stage_10_clean import labor, substance_use, surveys
from songs.stage_50_analysis import countries_panel as panel

LOOKUP = {"brazil": "BRA", "portugal": "PRT", "arab countries": "", "kosovo": "XKX"}


def respondents(code: str, year: int, study: int, count: int, **answers: int) -> pd.DataFrame:
    """Return `count` invented respondents with weight 1 and the same answers."""
    questions = {question: -4 for question, *_ in surveys.IVS_MEASURES.values()}  # not asked
    return pd.DataFrame(
        {"S001": study, "S009": code, "S020": year, "S017": 1.0, **questions, **answers},
        index=range(count),
    )


def write_ivs(path, *frames: pd.DataFrame) -> None:
    duckdb.from_df(pd.concat(frames, ignore_index=True)).write_parquet(path.as_posix())


def test_ivs_means_are_weighted_recoded_and_need_100_answers(tmp_path):
    path = tmp_path / surveys.IVS_FILE_NAME
    brazil_wvs = respondents("BR", 1991, 2, 100, A006=1, F028=8, A165=1, B008=3)
    brazil_wvs.loc[:49, "A006"] = 4
    brazil_wvs.loc[:49, "S017"] = 3.0  # these 50 answers weigh three times as much
    brazil_wvs.loc[0, "F028"] = -1  # don't know: left out
    write_ivs(
        path,
        brazil_wvs,
        respondents("BR", 1991, 1, 50, A006=4),  # the EVS in the same year joins the mean
        respondents("PT", 1990, 1, 99, A006=2),  # too few answers
        respondents("GB-NIR", 1990, 1, 200, A006=2),  # a part of a country
    )
    clean, counts = surveys.load_ivs(path, {"BR": "BRA", "PT": "PRT"})
    assert clean["country_iso3"].tolist() == ["BRA"] and clean["year"].tolist() == [1991]
    brazil = clean.iloc[0]
    # A006 = 1 is "very important", so it becomes 4. Weights: 150 at 1, 50 at 4, 50 at 1.
    assert brazil["ivs_religion_important"] == pytest.approx((150 * 1 + 50 * 4 + 50 * 1) / 250)
    assert pd.isna(brazil["ivs_attend_services"])  # 99 valid answers
    assert brazil["ivs_trust_people"] == 1.0
    assert brazil["ivs_env_over_growth"] == 0.0  # "other answer" counts as no
    assert pd.isna(brazil["ivs_god_important"])  # not asked
    assert counts["ivs_respondents_in"] == 449
    assert counts["ivs_respondents_left_out_part_of_country"] == 200
    assert counts["ivs_country_years"] == 2
    assert counts["ivs_country_years_with_wvs_and_evs"] == 1
    assert counts["ivs_religion_important_left_out_fewer_than_100_answers"] == 1
    assert counts["ivs_attend_services_left_out_fewer_than_100_answers"] == 1
    assert counts["ivs_country_years_left_out_no_measure"] == 1
    assert counts["ivs_rows_out"] == 1
    write_ivs(path, respondents("ZZ", 1990, 1, 100, A006=1))
    with pytest.raises(ValueError, match="ZZ"):
        surveys.load_ivs(path, {"BR": "BRA"})
    write_ivs(path, respondents("BR", 1990, 1, 100, F063=10))
    assert surveys.load_ivs(path, {"BR": "BRA"})[0]["ivs_god_important"].tolist() == [10.0]


def test_the_panel_repeats_hofstede_in_every_year_and_puts_the_measures_last():
    registry = pd.DataFrame(
        {"country_iso3": ["BRA", "PRT"], "country_name": ["Brazil", "Portugal"], "in_wvs": None}
    ).assign(in_evs=None)
    hofstede = pd.DataFrame(
        {"country_iso3": ["BRA"]}, columns=["country_iso3", *surveys.HOFSTEDE_COLUMNS]
    )
    hofstede = hofstede.assign(hofstede_idv=38.0)
    ivs = pd.DataFrame(
        {"country_iso3": ["BRA"]}, columns=["country_iso3", "year", *surveys.IVS_COLUMNS]
    )
    ivs = ivs.assign(year=1991, ivs_trust_people=0.25)
    tables = {"registry": registry, "hofstede": hofstede, "ivs": ivs}
    result = panel.join_panel(tables, "x")
    columns = [column for columns in panel.VALIDATION_COLUMNS.values() for column in columns]
    assert result.columns[-len(columns) :] == columns
    country_only = surveys.HOFSTEDE_COLUMNS + surveys.BARRO_COLUMNS + surveys.GALLUP_COLUMNS
    assert result.columns[-len(country_only) :] == country_only
    brazil = result.filter("country_iso3 = 'BRA'")
    assert brazil.aggregate("count(hofstede_idv), count(*)").fetchall() == [(127, 127)]
    assert brazil.filter("ivs_trust_people IS NOT NULL").project("year").fetchall() == [(1991,)]
    assert result.filter("country_iso3 = 'PRT'").aggregate("count(hofstede_idv)").fetchall() == [
        (0,)
    ]


def test_the_validation_inputs_are_read_with_their_counts(tmp_path):
    write_ivs(tmp_path / "ivs.parquet", respondents("BR", 1991, 2, 100, A165=2))
    pd.DataFrame({"REF_AREA": ["PRT"], "TIME_PERIOD": [1990], "OBS_VALUE": [5.0]}).to_csv(
        tmp_path / "oecd.csv", index=False, encoding="utf-8"
    )
    regions = Path(__file__).parent / "fixtures" / "panel" / "world_bank_countries.json"
    inputs = {name: None for name in panel.VALIDATION_COLUMNS} | {
        "ivs": tmp_path / "ivs.parquet",
        "unemployment": tmp_path / "oecd.csv",
        "regions": regions,
    }
    absent = sorted(name for name, path in inputs.items() if path is None)
    tables, counts = panel.validation_tables(inputs, absent, LOOKUP)
    assert set(tables) == {"ivs", "unemployment"}
    assert tables["ivs"].dropna(axis="columns").values.tolist() == [["BRA", 1991, 0.0]]
    assert counts["ivs_rows_out"] == 1 and counts["unemployment_rows_out"] == 1
    # With no World Bank country list, the IVS table is not read.
    tables, _ = panel.validation_tables(inputs, [*absent, "ivs"], LOOKUP)
    assert set(tables) == {"unemployment"}


def test_cannabis_keeps_one_adult_survey_per_country_and_year(tmp_path):
    path = tmp_path / substance_use.CANNABIS_FILE_NAME
    sheet = pd.DataFrame(
        [
            ["Brazil", 3.0, 2010, "16-64", "HHS"],
            ["Brazil", 4.0, 2010, None, "SS"],  # no age range: 15-64
            ["Brazil", 5.0, 2010, "15-64", "HHS"],  # 15-64 and a household survey
            ["Brazil", 6.0, "2011/12", "18-64", "HHS"],  # only survey of 2012
            ["Portugal", 7.0, 2010, "10-64", "HHS"],  # counts children
            ["Portugal", None, 2011, "15-64", "HHS"],
            ["United Kingdom (Scotland)", 8.0, 2010, "16-64", "HHS"],
        ],
        columns=["Country/Territory", "Best", "Year", "Age", "Method"],
    )
    with pd.ExcelWriter(path) as writer:
        sheet.to_excel(writer, sheet_name=substance_use.CANNABIS_SHEET, startrow=2, index=False)
    lookup = LOOKUP | {"united kingdom (scotland)": ""}
    clean, counts = substance_use.load_cannabis(path, lookup)
    assert clean.values.tolist() == [["BRA", 2010, 5.0], ["BRA", 2012, 6.0]]
    assert counts == {
        "cannabis_rows_in": 7,
        "cannabis_left_out_no_value": 1,
        "cannabis_left_out_part_of_country": 1,
        "cannabis_left_out_ages_below_12": 1,
        "cannabis_left_out_second_row_of_country_year": 2,
        "cannabis_rows_out": 2,
        "cannabis_rows_out_other_age_range": 1,
    }


def test_hofstede_keeps_countries_and_leaves_out_regions(tmp_path):
    path = tmp_path / surveys.HOFSTEDE_FILE_NAME
    lines = [
        "ctr;country;pdi;idv;mas;uai;ltowvs;ivr",
        "BRA;Brazil;69;38;49;76;44;59",
        "POR;Portugal;#NULL!;#NULL!;#NULL!;#NULL!;28;33",
        "ARA;Arab countries;80;38;53;68;23;34",
    ]
    path.write_text("\r\n".join(lines) + "\r\n", encoding="utf-8")
    clean, counts = surveys.load_hofstede(path, LOOKUP)
    assert list(clean.columns) == ["country_iso3", *surveys.HOFSTEDE_COLUMNS]
    assert clean["country_iso3"].tolist() == ["BRA", "PRT"]
    assert clean["hofstede_lto"].tolist() == [44.0, 28.0]
    assert pd.isna(clean.loc[1, "hofstede_pdi"])  # #NULL! is a missing value
    assert counts == {
        "hofstede_rows_in": 3,
        "hofstede_left_out_region_or_part_of_country": 1,
        "hofstede_rows_out": 2,
    }
    path.write_text(lines[0] + "\nBRA;Brazil;169;38;49;76;44;59\n", encoding="utf-8")
    with pytest.raises(ValueError, match="hofstede_pdi has a value outside 0 to 100"):
        surveys.load_hofstede(path, LOOKUP)
    path.write_text(lines[0] + "\nATL;Atlantis;1;1;1;1;1;1\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Atlantis"):
        surveys.load_hofstede(path, LOOKUP)


def test_the_whr_file_is_read_as_cp1252(tmp_path):
    path = tmp_path / surveys.WHR_FILE_NAME
    source = pd.DataFrame(
        {
            "Country name": ["Brazil", "Brazil", "Kosovo", "Arab countries"],
            "year": [2010, 2011, 2010, 2010],
            "Life Ladder": [6.5, None, 5.0, 4.0],
            "Log GDP per capita": [9.0, 9.1, 8.0, 8.0],
            "Positive affect": [0.7, None, 0.6, 0.5],
            "Negative affect": [0.2, None, 0.25, 0.3],
        }
    )
    source.to_csv(path, index=False, encoding="cp1252")
    clean, counts = surveys.load_whr(path, LOOKUP)
    assert list(clean.columns) == ["country_iso3", "year", *surveys.WHR_COLUMNS]
    assert clean.values.tolist() == [["BRA", 2010, 0.2, 0.7], ["XKX", 2010, 0.25, 0.6]]
    assert counts == {
        "whr_rows_in": 4,
        "whr_left_out_no_code": 1,
        "whr_left_out_no_value": 1,
        "whr_rows_out": 2,
    }
    source.assign(**{"Positive affect": 1.5}).to_csv(path, index=False, encoding="cp1252")
    with pytest.raises(ValueError, match="whr_positive_affect"):
        surveys.load_whr(path, LOOKUP)


def test_unemployment_keeps_countries_and_refuses_impossible_values(tmp_path):
    path = tmp_path / labor.UNEMPLOYMENT_FILE_NAME
    source = pd.DataFrame(
        {
            "REF_AREA": ["BRA", "BRA", "PRT", "EA20", "G7"],
            "TIME_PERIOD": [1990, 1991, 1990, 1990, 1990],
            "OBS_VALUE": [5.5, None, 7.25, 9.0, 6.0],
        }
    )
    source.to_csv(path, index=False, encoding="utf-8")
    clean, counts = labor.load_unemployment(path)
    assert clean.values.tolist() == [["BRA", 1990, 5.5], ["PRT", 1990, 7.25]]
    assert counts == {
        "unemployment_rows_in": 5,
        "unemployment_left_out_not_a_country": 2,
        "unemployment_left_out_no_value": 1,
        "unemployment_rows_out": 2,
    }
    source.assign(OBS_VALUE=101.0).to_csv(path, index=False, encoding="utf-8")
    with pytest.raises(ValueError, match="outside 0 to 100"):
        labor.load_unemployment(path)


def test_an_owid_file_keeps_countries_and_kosovo(tmp_path):
    path = tmp_path / "owid.csv"
    source = pd.DataFrame(
        {
            "entity": ["Brazil", "Kosovo", "World", "Africa (WHO)", "Brazil"],
            "code": ["BRA", "OWID_KOS", "OWID_WRL", None, "BRA"],
            "year": [2000, 2000, 2000, 2000, 2001],
            "invented_value": [7.5, 4.0, 6.0, 5.0, None],
        }
    )
    source.to_csv(path, index=False, encoding="utf-8")
    column = substance_use.ALCOHOL_COLUMN
    clean, counts = substance_use.load_owid(path, column, "alcohol")
    assert clean.values.tolist() == [["BRA", 2000, 7.5], ["XKX", 2000, 4.0]]
    assert counts == {
        "alcohol_rows_in": 5,
        "alcohol_left_out_not_a_country": 2,
        "alcohol_left_out_no_value": 1,
        "alcohol_rows_out": 2,
    }
    source.assign(invented_value=45.0).to_csv(path, index=False, encoding="utf-8")
    with pytest.raises(ValueError, match="outside 0 to 30"):
        substance_use.load_owid(path, column, "alcohol")
    source.assign(second=1.0).to_csv(path, index=False, encoding="utf-8")
    with pytest.raises(ValueError, match="2 value columns"):
        substance_use.load_owid(path, column, "alcohol")


def test_barro_mccleary_means_the_surveys_and_leaves_out_notes_and_parts(tmp_path):
    path = tmp_path / "religion.xlsx"
    columns = [f"{s}{i}" for i in surveys.BARRO_SOURCE for s in surveys.BARRO_SURVEYS]
    rows = pd.DataFrame(
        {
            "Ordering": [1, 2, 3, 4, None],
            "Country": ["Brazil", "Portugal", "Arab countries", "Kosovo", "CHMO is a note."],
        },
        columns=["Ordering", "Country", *columns],
    )
    rows.loc[0, ["WV90CHMO", "IS98CHMO", "WV90GOD"]] = [0.4, 0.6, 0.9]
    rows.loc[1, "GA00GOD"] = 0.8  # one survey only
    rows.loc[2, "WV00CHMO"] = 0.5  # a group of countries: left out
    rows.to_excel(path, sheet_name=surveys.BARRO_SHEET, index=False)  # Kosovo has no survey
    clean, counts = surveys.load_barro_mccleary(path, LOOKUP)
    assert clean["country_iso3"].tolist() == ["BRA", "PRT"]
    assert clean["bm_attend_monthly"].tolist()[0] == pytest.approx(0.5)
    assert pd.isna(clean.loc[1, "bm_attend_monthly"])
    assert clean["bm_believe_god"].tolist() == [0.9, 0.8]
    assert counts == {
        "barro_mccleary_rows_in": 4,
        "barro_mccleary_left_out_part_of_country_or_territory": 1,
        "barro_mccleary_left_out_no_survey": 1,
        "barro_mccleary_rows_out": 2,
    }
    rows.loc[0, "WV90GOD"] = 1.5
    rows.to_excel(path, sheet_name=surveys.BARRO_SHEET, index=False)
    with pytest.raises(ValueError, match="bm_believe_god has a value outside 0 to 1"):
        surveys.load_barro_mccleary(path, LOOKUP)


def test_whr_2026_gives_the_life_evaluation_by_last_survey_year(tmp_path):
    path = tmp_path / surveys.WHR_LIFE_FILE_NAME
    sheet = pd.DataFrame(
        {
            "Year": [2025, 2024, 2025, 2025],
            "Rank": [1, 2, 3, 4],
            "Country name": ["Brazil", "Brazil", "Arab countries", "Kosovo"],
            surveys.WHR_LIFE_SOURCE: [6.5, 6.25, 5.0, None],
        }
    )
    sheet.to_excel(path, sheet_name="Data for Figure 2.1", index=False)
    clean, counts = surveys.load_whr_life(path, LOOKUP)
    assert clean.values.tolist() == [["BRA", 2024, 6.25], ["BRA", 2025, 6.5]]
    assert counts == {
        "whr_life_rows_in": 4,
        "whr_life_left_out_no_code": 1,
        "whr_life_left_out_no_value": 1,
        "whr_life_rows_out": 2,
    }
    sheet.assign(**{surveys.WHR_LIFE_SOURCE: 11.0}).to_excel(path, index=False)
    with pytest.raises(ValueError, match="whr_life_evaluation has a value outside 0 to 10"):
        surveys.load_whr_life(path, LOOKUP)


def write_gallup(folder: Path, names: list[str]) -> None:
    """Write the three invented Gallup files, with a byte order mark like the download."""
    for number, name in enumerate(surveys.GALLUP_FILES.values()):
        rows = [f"{country},{60 + number + i}%,30%,{5 + i}%" for i, country in enumerate(names)]
        header = "Country,Very+Fairly,A little connected,Not at all connected"
        (folder / name).write_text("\n".join([header, *rows]) + "\n", encoding="utf-8-sig")


def test_gallup_joins_the_three_files_and_leaves_out_areas_with_no_code(tmp_path):
    write_gallup(tmp_path, ["Brazil", "Portugal", "Arab countries"])
    clean, counts = surveys.load_gallup_connection(tmp_path, LOOKUP)
    assert list(clean.columns) == ["country_iso3", *surveys.GALLUP_COLUMNS]
    assert clean.values.tolist() == [["BRA", 60, 5, 61, 62], ["PRT", 61, 6, 62, 63]]
    assert counts == {"gallup_rows_in": 3, "gallup_left_out_no_code": 1, "gallup_rows_out": 2}
    (tmp_path / surveys.GALLUP_FILES["_male"]).write_text(
        "Country,Very+Fairly,A little connected,Not at all connected\nBrazil,50%,40%,10%\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="do not name the same countries"):
        surveys.load_gallup_connection(tmp_path, LOOKUP)


def test_who_alcohol_maps_m49_codes_and_keeps_country_totals(tmp_path):
    path = tmp_path / substance_use.ALCOHOL_FILE_NAME
    source = pd.DataFrame(
        {
            "DIM_TIME": [2000, 2001, 2000, 2000, 2000],
            "DIM_GEO_CODE_M49": [76, 76, 202, 620, 76],
            "DIM_GEO_CODE_TYPE": ["COUNTRY", "COUNTRY", "REGION", "COUNTRY", "COUNTRY"],
            "DIM_SEX": ["TOTAL", "TOTAL", "TOTAL", "TOTAL", "MALE"],
            "GEO_NAME_SHORT": ["Brazil", "Brazil", "Sub-Saharan Africa", "Portugal", "Brazil"],
            "RATE_PER_CAPITA_N": [7.5, None, 3.0, 12.25, 12.0],
        }
    )
    source.to_csv(path, index=False, encoding="utf-8")
    m49 = {76: "BRA", 620: "PRT"}
    clean, counts = substance_use.load_who_alcohol(path, m49)
    assert clean.values.tolist() == [["BRA", 2000, 7.5], ["PRT", 2000, 12.25]]
    assert counts == {
        "alcohol_rows_in": 5,
        "alcohol_left_out_not_a_country": 1,
        "alcohol_left_out_one_sex": 1,
        "alcohol_left_out_no_value": 1,
        "alcohol_rows_out": 2,
    }
    with pytest.raises(ValueError, match=r"M49 codes with no ISO3 code: \[620\]"):
        substance_use.load_who_alcohol(path, {76: "BRA"})
