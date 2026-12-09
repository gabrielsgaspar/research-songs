"""The regression functions, on small tables with known answers."""

import dataclasses

import numpy as np
import pandas as pd
import pytest

from songs.stage_50_analysis import count_figures
from songs.stage_50_analysis import regressions as rg


def panel() -> pd.DataFrame:
    """Return 6 countries in 2 regions and 5 years, with whole numbers and no chance."""
    rows = [
        (
            f"C{c}",
            "ab"[c % 2],
            2000 + t,
            float((c * 7 + t * t * 3 + c * t) % 11),
            float((c * 5 + t * 2 + (c + 1) * t * t) % 13),
        )
        for c in range(6)
        for t in range(5)
    ]
    return pd.DataFrame(rows, columns=["country_iso3", "region", "year", "x", "y"])


# The answers of pyfixest 0.70.1 for `panel()`, with its default small-sample correction
# and all rows kept: the coefficient of x, its standard error, and R squared.
PYFIXEST = {
    ((), None): (-0.2084019769357494, 0.2022521195574645, 0.028549246547105),
    (("country_iso3", "year"), "country_iso3"): (
        -0.2774755168661589,
        0.24422785479418976,
        0.2887408664204696,
    ),
    (("region", "year"), "country_iso3"): (
        -0.3294266708900856,
        0.2123851756595594,
        0.2577571947885008,
    ),
}


@pytest.mark.parametrize("effects, cluster", list(PYFIXEST))
def test_least_squares_gives_the_answers_of_pyfixest(effects, cluster):
    fit = rg.least_squares(panel(), "y", ["x"], fixed_effects=effects, cluster=cluster)
    coefficient, error, r_squared = PYFIXEST[effects, cluster]
    assert fit.coefficients[0] == pytest.approx(coefficient, abs=1e-10)
    assert fit.standard_errors[0] == pytest.approx(error, abs=1e-10)
    assert fit.r_squared == pytest.approx(r_squared, abs=1e-10)
    assert fit.n == 30
    assert fit.clusters == (6 if cluster else None)
    assert fit.degrees == (5 if cluster else 28)


def test_least_squares_finds_an_exact_slope_under_fixed_effects():
    frame = panel()
    country = frame["country_iso3"].str[1].astype(float)
    frame["exact"] = 10 * country + (frame["year"] - 2000) ** 2 + 2 * frame["x"]
    fit = rg.least_squares(
        frame, "exact", ["x"], fixed_effects=["country_iso3", "year"], cluster="country_iso3"
    )
    assert fit.coefficients[0] == pytest.approx(2)
    assert fit.standard_errors[0] == pytest.approx(0, abs=1e-9)
    assert fit.r_squared == pytest.approx(1)


def test_robust_errors_agree_with_the_count_figures_and_with_one_cluster_per_row():
    frame = pd.DataFrame(
        {"x": [1.0, 10.0, 100.0, 1000.0, 50.0], "y": [1.0, 30.0, 80.0, 1200.0, 9.0]}
    )
    frame["log_x"], frame["log_y"], frame["row"] = np.log(frame["x"]), np.log(frame["y"]), range(5)
    robust = rg.least_squares(frame, "log_y", ["log_x"])
    old = count_figures.log_fit(frame["x"], frame["y"])
    assert robust.coefficients[0] == pytest.approx(old["slope"])
    assert robust.standard_errors[0] == pytest.approx(old["standard_error"])
    by_row = rg.least_squares(frame, "log_y", ["log_x"], cluster="row")
    assert by_row.standard_errors[0] == pytest.approx(robust.standard_errors[0])


def test_least_squares_returns_the_rows_it_used():
    frame = panel()
    frame.loc[[3, 7], "x"] = np.nan
    frame.loc[11, "y"] = np.inf
    frame.loc[20, "region"] = None
    fit = rg.least_squares(frame, "y", ["x"], fixed_effects=["region"], cluster="country_iso3")
    assert fit.n == 26
    assert set(frame.index) - set(fit.rows) == {3, 7, 11, 20}


def test_least_squares_refuses_a_regressor_that_the_fixed_effects_absorb():
    frame = panel().assign(constant_in_country=lambda f: f["country_iso3"].str[1].astype(float))
    with pytest.raises(ValueError, match="do not vary"):
        rg.least_squares(frame, "y", ["constant_in_country"], fixed_effects=["country_iso3"])


def test_long_run_divides_the_regressor_sum_and_uses_the_delta_method():
    fit = rg.Fit(
        names=("x", "x_l1", "y_l1", "other"),
        coefficients=np.array([0.5, 0.5, 0.5, 9.0]),
        covariance=np.eye(4),
        n=100,
        clusters=27,
        r_squared=0.5,
        degrees=26,
        rows=pd.RangeIndex(100),
    )
    result = rg.long_run(fit, ["x", "x_l1"], ["y_l1"])
    assert result["estimate"] == pytest.approx(2)
    assert result["standard_error"] == pytest.approx(np.sqrt(2**2 + 2**2 + 4**2))
    width = 2.0555 * result["standard_error"]
    assert result["ci95_high"] - result["estimate"] == pytest.approx(width, rel=1e-4)
    unit_root = dataclasses.replace(fit, coefficients=np.array([0.5, 0.5, 1.0, 9.0]))
    with pytest.raises(ValueError, match="too close to one"):
        rg.long_run(unit_root, ["x", "x_l1"], ["y_l1"])


def test_partial_residuals_have_the_slope_of_the_full_model():
    frame = panel().assign(control=lambda f: (f["year"] - 2000.0) ** 2)
    full = rg.least_squares(frame, "y", ["x", "control"], fixed_effects=["region"])
    residuals = rg.partial_residuals(frame, "y", "x", ["control"], ["region"])
    slope = (residuals["x"] * residuals["y"]).sum() / (residuals["x"] ** 2).sum()
    assert slope == pytest.approx(full.coefficients[0])
    assert residuals[["x", "y"]].mean().abs().max() == pytest.approx(0, abs=1e-9)


def test_add_lags_uses_the_calendar_year():
    frame = pd.DataFrame(
        {
            "country_iso3": ["A", "A", "A", "B"],
            "year": [2000, 2001, 2003, 2001],
            "x": [1.0, 2, 3, 4],
        }
    )
    lagged = rg.add_lags(frame, ["x"], 2)
    assert lagged["x_l1"].tolist() == pytest.approx([np.nan, 1, np.nan, np.nan], nan_ok=True)
    assert lagged["x_l2"].tolist() == pytest.approx([np.nan, np.nan, 2, np.nan], nan_ok=True)
    with pytest.raises(ValueError, match="more than one row"):
        rg.add_lags(pd.concat([frame, frame]), ["x"], 1)


@pytest.mark.parametrize(
    "level, degrees, value",
    [(0.95, 26, 2.05553), (0.90, 26, 1.70562), (0.95, 1, 12.7062), (0.95, 100000, 1.95999)],
)
def test_t_critical_gives_the_table_values(level, degrees, value):
    assert rg.t_critical(level, degrees) == pytest.approx(value, rel=1e-5)
