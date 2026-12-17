"""Divorce and marriage loaders and their columns in the country panel, on invented inputs."""

from pathlib import Path

import pandas as pd
import pytest

from songs.stage_10_clean import family, population
from songs.stage_50_analysis import countries_panel as panel

FIXTURES = Path(__file__).parent / "fixtures" / "panel"
M49 = {76: "BRA", 620: "PRT"}
HEADER = (
    '"Table Code","Country or Area Code","Country or Area","Year","Reference Date","Area Code",'
    '"Area","Record Type Code","Record Type","Reliability Code","Reliability","Source Year",'
    '"Value","Value Footnotes"'
)


def divorce_row(code, year, area, record, reliability, source_year, value, notes=""):
    name = {76: "Brazil", 620: "Portugal", 248: "Åland Islands"}[code]
    return (
        f'"16","{code}","{name}","{year}","0 December {year}","0","{area}","{record}","x",'
        f'"{reliability}","x","{source_year}","{value}","{notes}"'
    )


def write_divorces(path: Path, value: str = "50") -> None:
    lines = [
        HEADER,
        divorce_row(76, 1990, "Total", 2, 0, 1995, 300),  # registration: second
        divorce_row(76, 1990, "Total", 1, 1, 1999, 200),  # occurrence, provisional
        divorce_row(76, 1990, "Total", 1, 0, 1991, 100, "16,2"),  # occurrence, final: kept
        divorce_row(76, 1990, "Urban", 1, 0, 1991, 60),
        divorce_row(76, 1991, "Total", 2, 0, 1992, 110),
        divorce_row(76, 1991, "Total", 2, 0, 1996, 120),  # the later source year: kept
        divorce_row(620, 1990, "Total", 1, 0, 1991, value),
        divorce_row(248, 1990, "Total", 1, 0, 1991, 5),  # no ISO3 code in the WPP file
        '"footnoteSeqID","Footnote"',
        '"2","Excluding “invented” region."',
        '"16","Data refer to invented petitions."',
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_divorces_keep_one_total_row_per_country_and_year(tmp_path):
    write_divorces(tmp_path / "divorces.csv")
    kept, counts = family.load_divorces(tmp_path / "divorces.csv", M49)
    assert kept[["country_iso3", "year", "divorces"]].values.tolist() == [
        ["BRA", 1990, 100.0],
        ["BRA", 1991, 120.0],
        ["PRT", 1990, 50.0],
    ]
    # The footnote numbers become their text, and the footnote table is not data.
    assert kept["footnote"].tolist() == [
        "Data refer to invented petitions. Excluding “invented” region.",
        "",
        "",
    ]
    assert counts == {
        "divorce_rows_in": 11,
        "divorce_left_out_footnote_table": 3,
        "divorce_left_out_not_total_area": 1,
        "divorce_left_out_code_outside_wpp": 1,
        "divorce_left_out_second_row_of_country_year": 3,
        "divorce_country_years": 3,
    }
    write_divorces(tmp_path / "divorces.csv", value="-1")
    with pytest.raises(ValueError, match="negative"):
        family.load_divorces(tmp_path / "divorces.csv", M49)


def test_the_divorce_rate_needs_the_population_and_leaves_out_unit_errors():
    divorces = pd.DataFrame(
        {
            "country_iso3": ["BRA", "BRA", "PRT"],
            "year": [1990, 1991, 1990],
            "divorces": [2000.0, 31_000.0, 10.0],
            "footnote": ["a note", "", ""],
        }
    )
    people = pd.DataFrame(
        {"country_iso3": ["BRA", "BRA"], "year": [1990, 1991], "population_total": [1e6, 1e6]}
    )
    rates, counts = family.divorce_rates(divorces, people)
    assert rates.values.tolist() == [["BRA", 1990, 2.0]]
    assert counts == {
        "divorce_left_out_no_population": 1,
        "divorce_left_out_above_30_per_1000": 1,
        "divorce_rows_out": 1,
        "divorce_rows_out_with_footnote": 1,
    }


def test_the_m49_codes_come_from_the_wpp_file():
    assert population.load_m49_codes(FIXTURES / "wpp.csv") == {76: "BRA"}


def test_the_marriage_rate_keeps_country_rows(tmp_path):
    path = tmp_path / "marriage.csv"
    lines = ["Entity,Code,Year,Crude marriage rate", "Brazil,BRA,1990,6.5", "World,OWID_WRL,1990,7"]
    path.write_text("\n".join([*lines, "Region,,1990,5"]) + "\n", encoding="utf-8")
    rates, counts = family.load_marriage_rate(path)
    assert rates.values.tolist() == [["BRA", 1990, 6.5]]
    assert counts["marriage_rate_left_out_not_a_country"] == 2
    path.write_text("\n".join([*lines[:1], "Brazil,BRA,1990,65"]) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="outside 0 to 50"):
        family.load_marriage_rate(path)


def observation(code, start, end, sex, value, process, catalog, source="UNSD", age="[25-29]"):
    return {
        "Country or area": "x",
        "ISO code": code,
        "YearStart": start,
        "YearEnd": end,
        "Sex": sex,
        "AgeGroup": age,
        "DataValue": value,
        "DataProcess": process,
        "DataCatalog ID": catalog,
        "Data Source": source,
    }


def write_world_marriage(path: Path, smam: list[dict], married: list[dict]) -> None:
    with pd.ExcelWriter(path) as writer:
        for sheet, rows in ((family.SMAM_SHEET, smam), (family.CURRENTLY_MARRIED_SHEET, married)):
            frame = pd.DataFrame(rows)
            frame.to_excel(writer, sheet_name=sheet, startrow=family.HEADER_ROW, index=False)


SMAM = [
    observation(76, 1999, 2000, "Women", 24.0, "Survey", 9),
    observation(76, 2000, 2000, "Women", 23.0, "Census", 1),  # census before survey: kept
    observation(76, 2000, 2000, "Men", 27.0, "Census", 1),
    observation(76, 2010, 2010, "Women", 25.0, "Survey", 3),
    observation(76, 2009, 2010, "Women", 26.0, "Survey", 4),  # the higher catalog id: kept
    observation(620, 2005, 2005, "Women", 28.0, "Survey", 5, "DHS_HH"),
    observation(620, 2005, 2005, "Women", 29.0, "Survey", 5, "DHS_STATcompiler"),  # kept
    observation(11578, 2011, 2011, "Women", 22.0, "Census", 6),  # Kosovo
    observation(830, 2011, 2011, "Women", 30.0, "Census", 7),  # no ISO3 code
]
MARRIED = [
    observation(76, 2000, 2000, "Women", 70.0, "Census", 1),
    observation(76, 2000, 2000, "Women", 90.0, "Census", 1, age="[20-24]"),
    observation(76, 2000, 2000, "Men", 60.0, "Census", 1),
    observation(76, 2015, 2015, "Women", 65.0, "Estimate", 8),
]


def test_world_marriage_keeps_one_observation_per_country_year_and_sex(tmp_path):
    path = tmp_path / "wmd.xlsx"
    write_world_marriage(path, SMAM, MARRIED)
    result, counts = family.load_world_marriage(path, M49)
    assert list(result.columns) == ["country_iso3", "year", *family.WORLD_MARRIAGE_COLUMNS]
    values = result.set_index(["country_iso3", "year"]).astype(object)
    values = values.where(values.notna(), None).values.tolist()
    assert result[["country_iso3", "year"]].values.tolist() == [
        ["BRA", 2000],
        ["BRA", 2010],
        ["BRA", 2015],
        ["PRT", 2005],
        ["XKX", 2011],
    ]
    assert values == [
        [23.0, 27.0, 70.0],
        [26.0, None, None],
        [None, None, 65.0],
        [29.0, None, None],
        [22.0, None, None],
    ]
    assert counts == {
        "smam_rows_in": 9,
        "smam_left_out_code_outside_wpp": 1,
        "smam_left_out_second_observation": 3,
        "smam_rows_out": 5,
        "currently_married_women_25_29_rows_in": 2,
        "currently_married_women_25_29_left_out_code_outside_wpp": 0,
        "currently_married_women_25_29_left_out_second_observation": 0,
        "currently_married_women_25_29_rows_out": 2,
        "world_marriage_country_years": 5,
    }
    write_world_marriage(path, [observation(76, 2000, 2000, "Men", 70.0, "Census", 1)], MARRIED)
    with pytest.raises(ValueError, match="outside 10 to 60"):
        family.load_world_marriage(path, M49)


def test_the_family_columns_follow_fertility_in_the_panel(tmp_path):
    write_divorces(tmp_path / "divorces.csv")
    write_world_marriage(tmp_path / "wmd.xlsx", SMAM, MARRIED)
    (tmp_path / "marriage.csv").write_text(
        "Entity,Code,Year,Crude marriage rate\nBrazil,BRA,1990,6.5\n", encoding="utf-8"
    )
    inputs: dict[str, Path | None] = {
        "population": FIXTURES / "wpp.csv",
        "divorce": tmp_path / "divorces.csv",
        "marriage_rate": tmp_path / "marriage.csv",
        "world_marriage": tmp_path / "wmd.xlsx",
    }
    people = pd.DataFrame(
        {"country_iso3": ["BRA", "BRA"], "year": [1990, 2000], "population_total": [1e5, 1e5]}
    )
    registry = pd.DataFrame({"country_iso3": ["BRA"], "country_name": ["Brazil"]}).assign(
        in_wvs=None, in_evs=None
    )
    tables, absent, counts = panel._family_tables(
        inputs, {"registry": registry, "population": people}, [], {}
    )
    assert absent == [] and counts["divorce_rows_out"] == 1  # M49 76 is BRA in the WPP file
    columns = list(panel.COUNTRY_COLUMNS)
    start = columns.index(panel.fertility.COLUMNS[-1]) + 1
    assert columns[start : start + len(family.COLUMNS)] == family.COLUMNS
    del tables["population"]  # its other columns are not needed here
    result = panel.join_panel(tables, "x")
    assert result.filter("country_iso3 = 'BRA' AND year = 1990").project(
        ", ".join(family.COLUMNS[:2])
    ).fetchall() == [(1.0, 6.5)]
    assert result.filter("country_iso3 = 'BRA' AND year = 2000").project(
        ", ".join(family.WORLD_MARRIAGE_COLUMNS)
    ).fetchall() == [(23.0, 27.0, 70.0)]
    # With no population file, the two UN inputs cannot be read.
    _, absent, _ = panel._family_tables({**inputs, "population": None}, {}, ["population"], {})
    assert absent == ["divorce", "population", "world_marriage"]
