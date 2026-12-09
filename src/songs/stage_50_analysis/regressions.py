"""Least squares for the regression figures: fixed effects, robust and clustered errors.

`least_squares` fits one model and returns a `Fit`. `long_run` gives the long-run
multiplier of a dynamic model, `partial_residuals` the two residuals of a
partial-regression plot, `add_lags` the lags by calendar year, and `interval` an
estimate with its 90% and 95% intervals. Every figure that shows a regression uses
these functions, so every figure has the same standard errors.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from functools import cache
from math import lgamma, pi, sqrt

import numpy as np
import pandas as pd

LEVELS = (0.90, 0.95)


@dataclass(frozen=True)
class Fit:
    """One fitted model: the regressors only, with no row for an intercept or a fixed effect."""

    names: tuple[str, ...]
    coefficients: np.ndarray
    covariance: np.ndarray
    n: int
    clusters: int | None
    r_squared: float
    degrees: int
    rows: pd.Index

    @property
    def standard_errors(self) -> np.ndarray:
        """Return the standard error of each coefficient."""
        return np.sqrt(np.diag(self.covariance))

    def row(self, name: str) -> dict[str, float]:
        """Return the estimate of one regressor with its standard error and intervals."""
        position = self.names.index(name)
        return interval(
            float(self.coefficients[position]),
            float(self.standard_errors[position]),
            self.degrees,
        )


@cache
def t_critical(level: float, degrees: int) -> float:
    """Return the two-sided critical value of Student's t: 0.95 gives the 97.5% point."""
    if not 0 < level < 1 or degrees < 1:
        raise ValueError(f"level must be in (0, 1) and degrees 1 or more; got {level}, {degrees}")
    grid = np.linspace(0.0, 200.0, 2_000_001)
    log_constant = lgamma((degrees + 1) / 2) - lgamma(degrees / 2) - 0.5 * np.log(degrees * pi)
    density = np.exp(log_constant - (degrees + 1) / 2 * np.log1p(grid**2 / degrees))
    step = grid[1] - grid[0]
    area = np.concatenate([[0.0], np.cumsum((density[1:] + density[:-1]) * step / 2)])
    if area[-1] < level / 2:
        raise ValueError(f"the critical value for {level} with {degrees} degrees is above 200")
    return float(np.interp(level / 2, area, grid))


def interval(estimate: float, standard_error: float, degrees: int) -> dict[str, float]:
    """Return an estimate with its standard error and its 90% and 95% t intervals."""
    row = {"estimate": estimate, "standard_error": standard_error}
    for level in LEVELS:
        width = t_critical(level, degrees) * standard_error
        row[f"ci{round(level * 100)}_low"] = estimate - width
        row[f"ci{round(level * 100)}_high"] = estimate + width
    return row


def _complete(frame: pd.DataFrame, numbers: Sequence[str], labels: Sequence[str]) -> pd.DataFrame:
    """Return the rows of `frame` with a finite value in `numbers` and a value in `labels`."""
    finite = np.isfinite(frame[list(numbers)].astype(float)).all(axis=1)
    return frame[finite & frame[list(labels)].notna().all(axis=1)]


def _design(
    frame: pd.DataFrame, regressors: Sequence[str], fixed_effects: Sequence[str]
) -> np.ndarray:
    """Return the design: the regressors, then an intercept, then the dummies of each effect.

    Each fixed effect leaves out its first level, so the design has full rank when the
    regressors vary inside the effects.
    """
    columns = [frame[list(regressors)].to_numpy(dtype=float), np.ones((len(frame), 1))]
    for effect in fixed_effects:
        codes = pd.factorize(frame[effect])[0]
        columns.append(np.eye(codes.max() + 1)[codes][:, 1:])
    design = np.column_stack(columns)
    if np.linalg.matrix_rank(design) < design.shape[1]:
        raise ValueError(
            f"the regressors {list(regressors)} do not vary inside the fixed effects "
            f"{list(fixed_effects)}, or the fixed effects repeat each other"
        )
    return design


def _nested_columns(frame: pd.DataFrame, fixed_effects: Sequence[str], cluster: str) -> int:
    """Return the dummy columns of the fixed effects that are nested in the clusters.

    A fixed effect is nested when each of its levels is in one cluster only. pyfixest
    does not count these columns in the small-sample correction of clustered errors.
    """
    return sum(
        frame[effect].nunique() - 1
        for effect in fixed_effects
        if (frame.groupby(effect)[cluster].nunique() == 1).all()
    )


# shortcut: numpy least squares with HC1 and CRV1 errors; use pyfixest when a person adds
# the package (decision 0008).
def least_squares(
    frame: pd.DataFrame,
    outcome: str,
    regressors: Sequence[str],
    *,
    fixed_effects: Sequence[str] = (),
    cluster: str | None = None,
) -> Fit:
    """Fit `outcome` on `regressors` and one dummy for each level of each fixed effect.

    The model uses the rows of `frame` with a finite outcome and regressors, and a value
    in each fixed effect and in `cluster`. With no `cluster` the errors are HC1. With a
    `cluster` they are CRV1, and the intervals of the fit use clusters minus 1 degrees
    of freedom. Both have the small-sample correction that pyfixest applies.
    """
    labels = [*fixed_effects, *([cluster] if cluster else [])]
    used = _complete(frame, [outcome, *regressors], labels)
    design = _design(used, regressors, fixed_effects)
    target = used[outcome].to_numpy(dtype=float)
    n, columns = design.shape
    bread = np.linalg.inv(design.T @ design)
    beta = bread @ design.T @ target
    residual = target - design @ beta
    scores = design * residual[:, None]
    if cluster is None:
        groups, degrees = None, n - columns
        meat = scores.T @ scores
        scale = n / (n - columns)
    else:
        codes = pd.factorize(used[cluster])[0]
        groups = int(codes.max() + 1)
        degrees = groups - 1
        sums = np.zeros((groups, columns))
        np.add.at(sums, codes, scores)
        meat = sums.T @ sums
        counted = columns - _nested_columns(used, fixed_effects, cluster)
        scale = groups / (groups - 1) * (n - 1) / (n - counted)
    covariance = (bread @ meat @ bread * scale)[: len(regressors), : len(regressors)]
    total = ((target - target.mean()) ** 2).sum()
    return Fit(
        names=tuple(regressors),
        coefficients=beta[: len(regressors)],
        covariance=covariance,
        n=n,
        clusters=groups,
        r_squared=float(1 - (residual**2).sum() / total),
        degrees=degrees,
        rows=used.index,
    )


def long_run(fit: Fit, regressor_terms: Sequence[str], lag_terms: Sequence[str]) -> dict:
    """Return the long-run multiplier of a dynamic model, with delta-method intervals.

    The multiplier is the sum of the coefficients of `regressor_terms` (the regressor and
    its lags) divided by one minus the sum of the coefficients of `lag_terms` (the lags
    of the outcome). The standard error uses the full covariance of these coefficients.
    """
    positions = [fit.names.index(term) for term in (*regressor_terms, *lag_terms)]
    beta = fit.coefficients[positions]
    numerator = float(beta[: len(regressor_terms)].sum())
    denominator = 1.0 - float(beta[len(regressor_terms) :].sum())
    if abs(denominator) < 1e-10:
        raise ValueError("the sum of the outcome lag coefficients is too close to one")
    gradient = np.r_[
        np.full(len(regressor_terms), 1 / denominator),
        np.full(len(lag_terms), numerator / denominator**2),
    ]
    variance = gradient @ fit.covariance[np.ix_(positions, positions)] @ gradient
    return interval(numerator / denominator, sqrt(max(0.0, float(variance))), fit.degrees)


def partial_residuals(
    frame: pd.DataFrame,
    outcome: str,
    regressor: str,
    controls: Sequence[str] = (),
    fixed_effects: Sequence[str] = (),
) -> pd.DataFrame:
    """Return the residuals of `outcome` and of `regressor` on the controls and the effects.

    The slope of the first residual on the second is the coefficient of `regressor` in
    the model with the controls and the fixed effects (Frisch-Waugh).
    """
    used = _complete(frame, [outcome, regressor, *controls], fixed_effects)
    design = _design(used, controls, fixed_effects)
    both = used[[outcome, regressor]].to_numpy(dtype=float)
    fitted = design @ np.linalg.lstsq(design, both, rcond=None)[0]
    return pd.DataFrame(both - fitted, index=used.index, columns=[outcome, regressor])


def add_lags(
    frame: pd.DataFrame,
    columns: Sequence[str],
    lags: int,
    *,
    unit: str = "country_iso3",
    time: str = "year",
) -> pd.DataFrame:
    """Return `frame` with `<column>_l<j>`: the value of the same unit j calendar years before.

    A unit with no row in that year has a missing lag. `frame` has one row per unit and time.
    """
    keyed = frame.set_index([unit, time])[list(columns)]
    if keyed.index.duplicated().any():
        raise ValueError(f"frame has more than one row for a {unit} and {time}")
    pieces = [frame]
    for lag in range(1, lags + 1):
        shifted = keyed.set_axis(
            pd.MultiIndex.from_arrays(
                [keyed.index.get_level_values(0), keyed.index.get_level_values(1) + lag]
            )
        )
        pieces.append(shifted.reindex(keyed.index).add_suffix(f"_l{lag}").set_axis(frame.index))
    return pd.concat(pieces, axis=1)
