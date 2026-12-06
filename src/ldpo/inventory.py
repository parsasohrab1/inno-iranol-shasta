"""Safety stock, reorder point, ABC-XYZ, and additive criticality."""

from __future__ import annotations

import math

import numpy as np

from ldpo.catalog import SERVICE_Z


def abc_xyz(rows: list[dict]) -> list[dict]:
    ordered = sorted(rows, key=lambda r: r["annual_value"], reverse=True)
    total = sum(r["annual_value"] for r in ordered) or 1.0
    running = 0.0
    cvs = [r["cv"] for r in ordered]
    for row in ordered:
        running += row["annual_value"]
        share = running / total
        if share <= 0.80 or row is ordered[0]:
            row["abc"] = "A"
        elif share <= 0.95:
            row["abc"] = "B"
        else:
            row["abc"] = "C"
        cv = row["cv"]
        if cv < 0.5:
            row["xyz"] = "X"
        elif cv < 1.0:
            row["xyz"] = "Y"
        else:
            row["xyz"] = "Z"
        row["abc_xyz"] = row["abc"] + row["xyz"]
    # If every item landed in A because of the first-item clause on a tiny
    # list, still fine. Recompute C only when share exceeded 0.95.
    _ = cvs
    return ordered


def position(
    material: dict,
    weekly: np.ndarray,
    on_hand: float,
    sku_ids: list[str],
) -> dict:
    series = np.asarray(weekly, dtype=float)
    mu = float(series.mean()) if len(series) else 0.0
    sigma = float(series.std(ddof=1)) if len(series) > 2 else 0.0
    cv = sigma / mu if mu > 1e-9 else 0.0
    lead = float(material["lead_weeks"])
    safety = SERVICE_Z * sigma * math.sqrt(lead)
    rop = mu * lead + safety
    cover_weeks = on_hand / mu if mu > 1e-9 else 99.0
    if on_hand <= 0:
        status = "کمبود"
    elif on_hand < rop:
        status = "سفارش شود"
    elif cover_weeks > lead * 3:
        status = "راکد نسبی"
    else:
        status = "کافی"
    order_qty = max(0.0, rop + mu * lead - on_hand) if status == "سفارش شود" else 0.0
    return {
        "id": material["id"],
        "name": material["name"],
        "unit": material["unit"],
        "kind": material["kind"],
        "on_hand": round(on_hand, 1),
        "weekly_mean": round(mu, 2),
        "sigma": round(sigma, 2),
        "cv": round(cv, 3),
        "lead_weeks": lead,
        "safety": round(safety, 1),
        "rop": round(rop, 1),
        "cover_weeks": round(cover_weeks, 2),
        "status": status,
        "order_qty": round(order_qty, 1),
        "sku_ids": sku_ids,
        "sku_count": len(sku_ids),
        "annual_value": round(mu * 52 * float(material["value"]), 1),
        "value_index": material["value"],
    }


def finished_goods(sku: dict, weekly: np.ndarray, on_hand: float, horizon_demand: float) -> dict:
    series = np.asarray(weekly, dtype=float)
    mu = float(series[-12:].mean()) if len(series) else 0.0
    cover_days = on_hand / (mu / 7.0) if mu > 1e-9 else 99.0
    net = max(0.0, horizon_demand - on_hand)
    if net <= 0 and cover_days > 45:
        status = "راکد"
    elif cover_days < 7:
        status = "کمبود محتمل"
    else:
        status = "عادی"
    return {
        "id": sku["id"],
        "name": sku["name"],
        "on_hand": round(on_hand, 1),
        "weekly_mean": round(mu, 1),
        "cover_days": round(cover_days, 1),
        "horizon_demand": round(horizon_demand, 1),
        "net": round(net, 1),
        "status": status,
        "value_index": round(on_hand * 2.2, 1),
    }
