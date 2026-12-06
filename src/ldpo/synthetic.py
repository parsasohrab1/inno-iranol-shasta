"""Synthetic plant history with a fixed seed, plus the EIA lubricant series."""

from __future__ import annotations

import math
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from ldpo.catalog import (
    CHANNELS,
    HISTORY_WEEKS,
    LINES,
    MATERIALS,
    RNG_SEED,
    SKUS,
    sku_map,
)

ROOT = Path(__file__).resolve().parents[2]
REAL_DIR = ROOT / "data" / "real"
SYN_DIR = ROOT / "data" / "synthetic"
EIA_XLS = REAL_DIR / "eia_pet_cons_psup.xls"
EIA_CSV = REAL_DIR / "eia_lubricants_monthly.csv"


def week_ending(index: int) -> date:
    """Week 0 ends on 2023-12-04; week 155 ends on 2026-11-30."""
    return date(2023, 12, 4) + timedelta(weeks=index)


def season_factor(family: str, iso_week: int) -> float:
    if family == "coolant":
        if iso_week >= 46 or iso_week <= 8:
            return 1.65
        if 18 <= iso_week <= 36:
            return 0.48
        return 0.85
    wave = 1.0 + 0.12 * math.sin(2 * math.pi * (iso_week - 14) / 52)
    if family in {"engine_gas", "engine_diesel"}:
        if iso_week in {12, 13, 14}:
            wave += 0.28
        if 25 <= iso_week <= 33:
            wave += 0.12
        return wave
    if family == "gear":
        return 1.0 + 0.06 * math.sin(2 * math.pi * (iso_week - 10) / 52)
    return 1.0 + 0.03 * math.sin(2 * math.pi * (iso_week - 8) / 52)


def build_sales(history_weeks: int = HISTORY_WEEKS, future_weeks: int = 8) -> dict:
    """Return sku -> {dates, total, by channel, future_truth, orders_next2}."""
    rng = np.random.default_rng(RNG_SEED)
    out = {}
    n = history_weeks + future_weeks
    for sku in SKUS:
        noise = rng.normal(0, 0.07, size=n)
        total = []
        dates = []
        for i in range(n):
            day = week_ending(i)
            factor = season_factor(sku["family"], day.isocalendar().week)
            level = sku["weekly_mean"] * (1 + 0.015 * (i / 52))
            val = max(0.0, level * factor * (1 + float(noise[i])))
            total.append(val)
            dates.append(day.isoformat())
        hist = np.asarray(total[:history_weeks])
        future = np.asarray(total[history_weeks:])
        by_channel = {}
        for ch in CHANNELS:
            share = sku["channels"][ch["id"]]
            by_channel[ch["id"]] = (hist * share).round(2).tolist()
        # Open orders cover part of the next two latent weeks. Observed by
        # the planner; not used to train the statistical model.
        orders = []
        for h in range(2):
            openness = 0.62 if h == 0 else 0.38
            orders.append(round(float(future[h]) * openness, 1))
        out[sku["id"]] = {
            "dates": dates[:history_weeks],
            "total": hist.round(2).tolist(),
            "future_truth": future.round(2).tolist(),
            "future_dates": dates[history_weeks:],
            "channels": by_channel,
            "orders_next": orders,
        }
    return out


def material_weekly(sales: dict) -> dict[str, np.ndarray]:
    skus = sku_map()
    length = len(next(iter(sales.values()))["total"])
    acc = {m["id"]: np.zeros(length) for m in MATERIALS}
    for sid, series in sales.items():
        hist = np.asarray(series["total"], dtype=float)
        for mid, per in skus[sid]["bom"].items():
            acc[mid] += hist * per
    return acc


def opening_materials(weekly: dict[str, np.ndarray]) -> dict[str, float]:
    on_hand = {}
    for mat in MATERIALS:
        tail = weekly[mat["id"]][-8:]
        mu = float(tail.mean()) if len(tail) else 0.0
        on_hand[mat["id"]] = mu * float(mat["cover_weeks"])
    return on_hand


def opening_finished(sales: dict) -> dict[str, float]:
    skus = sku_map()
    stock = {}
    for sid, series in sales.items():
        mu = float(np.mean(series["total"][-8:]))
        stock[sid] = mu * float(skus[sid]["cover_weeks"])
    return stock


def build_downtime(days: int = 28) -> list[dict]:
    rng = np.random.default_rng(RNG_SEED + 7)
    events = []
    start = date(2026, 11, 3)
    for line in LINES:
        for d in range(days):
            day = start + timedelta(days=d)
            if day.weekday() == 5:
                continue  # Friday shutdown in the relevant environment
            n_setup = int(rng.integers(1, 4))
            for _ in range(n_setup):
                events.append(
                    {
                        "line": line["id"],
                        "date": day.isoformat(),
                        "loss": "setup",
                        "minutes": float(rng.uniform(28, 62)),
                    }
                )
            events.append(
                {
                    "line": line["id"],
                    "date": day.isoformat(),
                    "loss": "minor",
                    "minutes": float(rng.uniform(12, 34)),
                }
            )
            if rng.random() < 0.10:
                events.append(
                    {
                        "line": line["id"],
                        "date": day.isoformat(),
                        "loss": "breakdown",
                        "minutes": float(rng.uniform(40, 160)),
                    }
                )
            if rng.random() < 0.05:
                events.append(
                    {
                        "line": line["id"],
                        "date": day.isoformat(),
                        "loss": "no_material",
                        "minutes": float(rng.uniform(30, 90)),
                    }
                )
    return events


def extract_eia() -> pd.DataFrame:
    REAL_DIR.mkdir(parents=True, exist_ok=True)
    if EIA_CSV.exists() and not EIA_XLS.exists():
        return pd.read_csv(EIA_CSV, parse_dates=["date"])
    if not EIA_XLS.exists():
        raise FileNotFoundError(
            "EIA workbook missing. Download "
            "https://www.eia.gov/dnav/pet/xls/PET_CONS_PSUP_DC_NUS_MBBL_M.xls "
            f"to {EIA_XLS}"
        )
    raw = pd.read_excel(EIA_XLS, sheet_name="Data 1", header=None)
    headers = raw.iloc[2].tolist()
    keys = raw.iloc[1].tolist()
    col = next(i for i, name in enumerate(headers) if isinstance(name, str) and "Lubricants" in name)
    frame = pd.DataFrame(
        {
            "date": pd.to_datetime(raw.iloc[3:, 0], errors="coerce"),
            "thousand_barrels": pd.to_numeric(raw.iloc[3:, col], errors="coerce"),
        }
    )
    frame["series_id"] = keys[col]
    frame = frame.dropna(subset=["date", "thousand_barrels"]).reset_index(drop=True)
    frame.to_csv(EIA_CSV, index=False)
    return frame


def write_synthetic_files(sales: dict, downtime: list[dict]) -> None:
    SYN_DIR.mkdir(parents=True, exist_ok=True)
    rows = []
    for sid, series in sales.items():
        for i, day in enumerate(series["dates"]):
            row = {"sku": sid, "week_ending": day, "liters": series["total"][i]}
            for ch, values in series["channels"].items():
                row[ch] = values[i]
            rows.append(row)
    pd.DataFrame(rows).to_csv(SYN_DIR / "sales_weekly.csv", index=False)
    pd.DataFrame(downtime).to_csv(SYN_DIR / "downtime.csv", index=False)
