"""Forecast for evenly spaced values (one value per day, month, ...).

No Django imports. Three simple methods compete on the newest data points,
which are hidden from them. The one with the smallest error makes the forecast.
"""
import numpy as np

MIN_POINTS = 8
MAX_PERIODS = 24
Z_80 = 1.28  # about 80% of values fall inside the range, if errors are normal


def _last_value(y, steps, season):
    return np.full(steps, y[-1])


def _design(t, season):
    cols = [np.ones(len(t)), t]
    if season:
        cols += [(t % season == k).astype(float) for k in range(1, season)]
    return np.column_stack(cols)


def _regression(y, steps, season):
    n = len(y)
    coef = np.linalg.lstsq(_design(np.arange(n), season), y, rcond=None)[0]
    return _design(np.arange(n, n + steps), season) @ coef


def _trend(y, steps, season):
    return _regression(y, steps, None)


def forecast(values, periods, season=None):
    y = np.asarray(values, dtype=float)
    if y.ndim != 1 or not np.isfinite(y).all():
        raise ValueError('Forecast needs numbers with no gaps.')
    n = len(y)
    if n < MIN_POINTS:
        raise ValueError(f'Forecast needs at least {MIN_POINTS} data points.')
    periods = max(1, min(int(periods), MAX_PERIODS, n // 2))
    test = max(3, n // 5)
    train, actual = y[:-test], y[-test:]

    methods = {'last value': _last_value, 'trend': _trend}
    # a season needs two full cycles in the training part
    if season and season > 1 and len(train) >= 2 * season + 1:
        methods['trend + season'] = _regression

    errors = {name: fn(train, test, season) - actual for name, fn in methods.items()}
    best = min(errors, key=lambda name: np.abs(errors[name]).mean())
    future = methods[best](y, periods, season)

    sigma = np.sqrt((errors[best] ** 2).mean())
    spread = Z_80 * sigma * np.sqrt(1 + np.arange(periods) / test)  # wider further out
    low, high = future - spread, future + spread
    if (y >= 0).all():  # sales, counts: never show a negative value
        future, low, high = (np.maximum(a, 0) for a in (future, low, high))

    total = np.abs(actual).sum()
    return {
        'method': best,
        'values': [round(float(v), 4) for v in future],
        'low': [round(float(v), 4) for v in low],
        'high': [round(float(v), 4) for v in high],
        'error_pct': round(float(np.abs(errors[best]).sum() / total * 100), 1) if total else None,
        'tested_on': test,
    }
