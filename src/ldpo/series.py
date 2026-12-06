"""Forecast tournament: seasonal naive, moving average, Holt-Winters, gradient boosting."""

from __future__ import annotations

import math
from typing import Callable

import numpy as np


def wape(actual, pred) -> float:
    a = np.asarray(actual, dtype=float)
    p = np.asarray(pred, dtype=float)
    denom = float(np.abs(a).sum())
    if denom <= 1e-9:
        return 0.0
    return float(np.abs(a - p).sum() / denom)


def _seasonal_naive(train: np.ndarray, horizon: int, period: int) -> np.ndarray:
    if len(train) == 0:
        return np.zeros(horizon)
    out = []
    hist = list(train)
    for _ in range(horizon):
        src = hist[-period] if len(hist) >= period else hist[-1]
        out.append(max(0.0, float(src)))
        hist.append(out[-1])
    return np.asarray(out)


def _moving_average(train: np.ndarray, horizon: int, window: int = 8) -> np.ndarray:
    hist = list(np.asarray(train, dtype=float))
    out = []
    for _ in range(horizon):
        w = hist[-window:] if hist else [0.0]
        val = max(0.0, float(np.mean(w)))
        out.append(val)
        hist.append(val)
    return np.asarray(out)


def holt_winters(train: np.ndarray, horizon: int, period: int, alpha: float, beta: float, gamma: float) -> np.ndarray:
    y = np.asarray(train, dtype=float)
    n = len(y)
    if n < period * 2:
        return _seasonal_naive(y, horizon, period)
    means = []
    n_seasons = n // period
    for i in range(n_seasons):
        means.append(float(y[i * period:(i + 1) * period].mean()))
    season = np.zeros(period)
    for i in range(period):
        acc = 0.0
        for s in range(min(2, n_seasons)):
            acc += y[s * period + i] - means[s]
        season[i] = acc / min(2, n_seasons)
    level = means[1] if n_seasons > 1 else means[0]
    trend = (means[1] - means[0]) / period if n_seasons > 1 else 0.0
    start = period * 2 if n >= period * 2 else period
    # If the series is longer than two seasons, warm-start from season 2 mean
    # and walk the remaining observations.
    if n_seasons >= 2:
        level = means[1]
        trend = (means[1] - means[0]) / period
    for t in range(start, n):
        seas = season[t % period]
        last = level
        val = float(y[t])
        level = alpha * (val - seas) + (1 - alpha) * (level + trend)
        trend = beta * (level - last) + (1 - beta) * trend
        season[t % period] = gamma * (val - level) + (1 - gamma) * seas
    out = []
    for h in range(1, horizon + 1):
        out.append(max(0.0, float(level + h * trend + season[(n + h - 1) % period])))
    return np.asarray(out)


def _gb_forecast(train: np.ndarray, horizon: int, period: int) -> np.ndarray:
    from sklearn.ensemble import GradientBoostingRegressor

    y = np.asarray(train, dtype=float)
    if len(y) <= period + horizon:
        return _seasonal_naive(y, horizon, period)

    def row(hist, t):
        lag1 = hist[t - 1]
        lag4 = hist[t - 4] if t >= 4 else hist[0]
        lags = hist[t - period]
        ang = 2 * math.pi * ((t % period) / period)
        return [lag1, lag4, lags, math.sin(ang), math.cos(ang), lag1 - lags]

    X, target = [], []
    for t in range(period, len(y)):
        X.append(row(y, t))
        target.append(y[t])
    model = GradientBoostingRegressor(
        n_estimators=40,
        max_depth=2,
        learning_rate=0.08,
        random_state=42,
    )
    model.fit(np.asarray(X), np.asarray(target))
    hist = list(y)
    out = []
    for _ in range(horizon):
        t = len(hist)
        pred = float(model.predict(np.asarray([row(hist, t)]))[0])
        pred = max(0.0, pred)
        out.append(pred)
        hist.append(pred)
    return np.asarray(out)


def _candidates(period: int) -> list[tuple[str, Callable]]:
    models: list[tuple[str, Callable]] = [
        ("میانگین فصلی", lambda train, h: _seasonal_naive(train, h, period)),
        ("میانگین متحرک ۸", lambda train, h: _moving_average(train, h, 8)),
    ]
    for alpha, gamma in ((0.30, 0.20), (0.45, 0.35), (0.60, 0.25)):
        name = f"هولت-وینترز a{alpha:.2f}"
        models.append(
            (
                name,
                lambda train, h, a=alpha, g=gamma: holt_winters(train, h, period, a, 0.05, g),
            )
        )
    models.append(("درخت گرادیان", lambda train, h: _gb_forecast(train, h, period)))
    return models


def tournament(series: np.ndarray, horizon: int, period: int, holdout: int) -> dict:
    y = np.asarray(series, dtype=float)
    if len(y) <= holdout + period:
        pred = _seasonal_naive(y, horizon, period)
        return {
            "winner": "میانگین فصلی",
            "holdout_wape": None,
            "naive_wape": None,
            "forecast": pred.tolist(),
            "board": [],
        }
    train, actual = y[:-holdout], y[-holdout:]
    board = []
    best_name = None
    best_wape = 1e9
    for name, fn in _candidates(period):
        try:
            pred_h = fn(train, holdout)
        except Exception:
            continue
        score = wape(actual, pred_h)
        board.append({"model": name, "wape": round(score, 4)})
        if score < best_wape - 1e-12 or (abs(score - best_wape) <= 1e-12 and best_name and name < best_name):
            best_wape = score
            best_name = name
    naive = wape(actual, _seasonal_naive(train, holdout, period))
    winner_fn = dict(_candidates(period))[best_name]
    forward = winner_fn(y, horizon)
    board.sort(key=lambda r: r["wape"])
    return {
        "winner": best_name,
        "holdout_wape": round(float(best_wape), 4),
        "naive_wape": round(float(naive), 4),
        "forecast": [round(float(v), 2) for v in forward],
        "board": board,
    }


def residual_band(series: np.ndarray, forecast: list[float], period: int) -> list[float]:
    """Half-width of an 80% band from seasonal-naive residual scale."""
    y = np.asarray(series, dtype=float)
    if len(y) <= period + 2:
        scale = float(np.std(y)) if len(y) else 0.0
    else:
        err = y[period:] - y[:-period]
        scale = float(np.std(err))
    half = 1.28155 * scale
    return [round(half, 2) for _ in forecast]
