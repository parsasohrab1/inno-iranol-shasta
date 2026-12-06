"""Changeover rules and finite-capacity filling sequences."""

from __future__ import annotations

import itertools
from copy import deepcopy

from ldpo.catalog import FAMILY_NAME, HOURS_PER_DAY, sku_map


def changeover(prev: dict | None, nxt: dict) -> tuple[float, float]:
    """Return (minutes, wash liters).

    Light-after-dark and oil/coolant switches need a flush. Same recipe and
    same pack only needs a short label change when the pack differs.
    """
    if prev is None:
        return 20.0, 0.0
    if prev["id"] == nxt["id"]:
        return 0.0, 0.0
    minutes = 18.0
    wash = 0.0
    if prev["pack"] != nxt["pack"]:
        minutes += 22.0
    if prev["family"] != nxt["family"]:
        minutes += 16.0
    else:
        minutes += 8.0
    oil = {"engine_gas", "engine_diesel", "gear", "hydraulic", "industrial"}
    if (prev["family"] == "coolant") != (nxt["family"] == "coolant"):
        minutes += 35.0
        wash += 180.0
    elif nxt["color"] + 0.01 < prev["color"] and prev["family"] in oil and nxt["family"] in oil:
        steps = prev["color"] - nxt["color"]
        minutes += 12.0 * steps
        wash += 70.0 * steps
    elif prev["family"] != nxt["family"] and prev["family"] in oil and nxt["family"] in oil:
        minutes += 10.0
        wash += 40.0
    return minutes, wash


def _consume(materials: dict, sku: dict, liters: float, wash: float) -> bool:
    need: dict[str, float] = {}
    for mid, per in sku["bom"].items():
        need[mid] = need.get(mid, 0.0) + per * liters
    if wash > 0:
        need["SN500"] = need.get("SN500", 0.0) + wash
    for mid, qty in need.items():
        if materials.get(mid, 0.0) + 1e-6 < qty:
            return False
    for mid, qty in need.items():
        materials[mid] -= qty
    return True


def simulate(order: list[dict], start: dict | None, materials: dict) -> dict:
    mats = deepcopy(materials)
    t = 0.0
    prev = start
    batches = []
    change_min = 0.0
    wash_l = 0.0
    ontime_l = 0.0
    late_l = 0.0
    deferred_l = 0.0
    total_l = 0.0
    for job in order:
        sku = job["sku"]
        liters = float(job["liters"])
        total_l += liters
        if not _consume(mats, sku, liters, 0.0):
            deferred_l += liters
            batches.append(
                {
                    "sku": sku["id"],
                    "name": sku["name"],
                    "family": FAMILY_NAME[sku["family"]],
                    "liters": round(liters, 1),
                    "status": "منتظر مواد",
                    "start_h": None,
                    "finish_h": None,
                    "change_min": 0,
                    "wash_l": 0,
                    "on_time": False,
                }
            )
            continue
        # Wash oil is consumed with the changeover; roll back product BOM if
        # the flush itself cannot be covered, and defer the batch.
        minutes, wash = changeover(prev, sku)
        if wash > 0 and mats.get("SN500", 0.0) < wash:
            for mid, per in sku["bom"].items():
                mats[mid] += per * liters
            deferred_l += liters
            batches.append(
                {
                    "sku": sku["id"],
                    "name": sku["name"],
                    "family": FAMILY_NAME[sku["family"]],
                    "liters": round(liters, 1),
                    "status": "منتظر مواد",
                    "start_h": None,
                    "finish_h": None,
                    "change_min": 0,
                    "wash_l": 0,
                    "on_time": False,
                }
            )
            continue
        if wash > 0:
            mats["SN500"] -= wash
        t += minutes / 60.0
        run_h = liters / float(job["rate_lph"])
        start_h = t
        t += run_h
        on_time = t <= float(job["due_h"]) + 1e-9
        if on_time:
            ontime_l += liters
        else:
            late_l += liters
        change_min += minutes
        wash_l += wash
        batches.append(
            {
                "sku": sku["id"],
                "name": sku["name"],
                "family": FAMILY_NAME[sku["family"]],
                "liters": round(liters, 1),
                "status": "برنامه‌ریزی شد",
                "start_h": round(start_h, 2),
                "finish_h": round(t, 2),
                "change_min": round(minutes, 1),
                "wash_l": round(wash, 1),
                "on_time": on_time,
                "due_h": float(job["due_h"]),
            }
        )
        prev = sku
    produced = total_l - deferred_l
    score = change_min + wash_l * 0.05 + late_l * 0.003 + deferred_l * 0.01
    return {
        "batches": batches,
        "change_min": round(change_min, 1),
        "wash_l": round(wash_l, 1),
        "ontime_l": round(ontime_l, 1),
        "late_l": round(late_l, 1),
        "deferred_l": round(deferred_l, 1),
        "total_l": round(total_l, 1),
        "otif": round(ontime_l / total_l, 4) if total_l else 1.0,
        "score": round(score, 2),
        "makespan_h": round(t, 2),
        "produced_l": round(produced, 1),
    }


def _due_sequence(jobs: list[dict]) -> list[dict]:
    return sorted(jobs, key=lambda j: (j["due_h"], j["sku"]["id"]))


def _best_sequence(jobs: list[dict], start: dict | None, materials: dict) -> dict:
    if not jobs:
        return simulate([], start, materials)
    if len(jobs) > 7:
        # Construction heuristic: repeatedly pick the feasible neighbor with
        # the lowest incremental score. Exact search stops at 7! .
        remaining = list(jobs)
        chosen = []
        prev = start
        while remaining:
            best_j = None
            best_key = None
            for job in remaining:
                minutes, wash = changeover(prev, job["sku"])
                key = (minutes + wash * 0.04, job["due_h"], job["sku"]["id"])
                if best_key is None or key < best_key:
                    best_key = key
                    best_j = job
            chosen.append(best_j)
            prev = best_j["sku"]
            remaining.remove(best_j)
        return simulate(chosen, start, materials)
    best = None
    ordered = sorted(jobs, key=lambda j: j["sku"]["id"])
    for perm in itertools.permutations(ordered):
        result = simulate(list(perm), start, materials)
        key = (result["score"], tuple(b["sku"] for b in result["batches"]))
        if best is None or key < best[0]:
            best = (key, result)
    return best[1]


def plan_line(jobs: list[dict], start_sku_id: str | None, materials: dict | None = None) -> dict:
    """Sequence the line. Material gating is applied later on the shared pool."""
    del materials
    skus = sku_map()
    start = skus.get(start_sku_id) if start_sku_id else None
    infinite = {"SN150": 1e18, "SN500": 1e18, "BS": 1e18, "VII": 1e18, "ZDDP": 1e18,
                "DET": 1e18, "PPD": 1e18, "AFOAM": 1e18, "DYE": 1e18, "COOL": 1e18}
    base = simulate(_due_sequence(jobs), start, infinite)
    opt = _best_sequence(jobs, start, infinite)
    saved_min = round(base["change_min"] - opt["change_min"], 1)
    saved_wash = round(base["wash_l"] - opt["wash_l"], 1)
    return {
        "baseline": base,
        "optimized": opt,
        "saved_change_min": saved_min,
        "saved_wash_l": saved_wash,
        "hours_per_day": HOURS_PER_DAY,
    }


def apply_material_gate(result: dict, materials: dict) -> dict:
    """Drop batches the shared raw-material pool cannot cover. Fresh copy each call."""
    mats = deepcopy(materials)
    batches = []
    change_min = 0.0
    wash_l = 0.0
    ontime_l = 0.0
    late_l = 0.0
    deferred_l = 0.0
    total_l = 0.0
    for batch in result["batches"]:
        liters = float(batch["liters"])
        total_l += liters
        if batch["status"] != "برنامه‌ریزی شد":
            deferred_l += liters
            batches.append(batch)
            continue
        sku = sku_map()[batch["sku"]]
        probe = deepcopy(mats)
        wash = float(batch["wash_l"])
        if not _consume(probe, sku, liters, 0.0) or probe.get("SN500", 0.0) < wash:
            deferred_l += liters
            blocked = dict(batch)
            blocked["status"] = "منتظر مواد"
            blocked["on_time"] = False
            batches.append(blocked)
            continue
        if wash > 0:
            probe["SN500"] -= wash
        mats = probe
        change_min += float(batch["change_min"])
        wash_l += wash
        if batch["on_time"]:
            ontime_l += liters
        else:
            late_l += liters
        batches.append(batch)
    score = change_min + wash_l * 0.05 + late_l * 0.003 + deferred_l * 0.01
    gated = dict(result)
    gated.update(
        {
            "batches": batches,
            "change_min": round(change_min, 1),
            "wash_l": round(wash_l, 1),
            "ontime_l": round(ontime_l, 1),
            "late_l": round(late_l, 1),
            "deferred_l": round(deferred_l, 1),
            "total_l": round(total_l, 1),
            "otif": round(ontime_l / total_l, 4) if total_l else 1.0,
            "score": round(score, 2),
        }
    )
    return gated


def external_change_share(change_min: float, share: float = 0.35) -> dict:
    """SMED planning split. The share is an engineering assumption."""
    external = change_min * share
    return {
        "assumption": "۳۵٪ زمان تعویض، آماده‌سازی بیرون از خط فرض شده است (SMED). این عدد کرونومتر کارخانه ایرانول نیست.",
        "internal_min": round(change_min - external, 1),
        "external_min": round(external, 1),
    }
