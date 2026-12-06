import numpy as np
from fastapi.testclient import TestClient

from ldpo.catalog import line_map, sku_map
from ldpo.inventory import position
from ldpo.live import live_state
from ldpo.oee import oee_from_totals
from ldpo.schedule import changeover, plan_line
from ldpo.series import tournament


def test_coolant_switch_costs_a_wash():
    skus = sku_map()
    same = changeover(skus["ENG-10W40-4"], skus["ENG-10W40-1"])
    cool = changeover(skus["ENG-10W40-4"], skus["AF-4"])
    assert cool[1] > same[1]
    assert cool[0] > same[0]


def test_light_after_dark_needs_more_wash():
    skus = sku_map()
    to_light = changeover(skus["GEAR-85W140-20"], skus["HYD-46-20"])
    to_dark = changeover(skus["HYD-46-20"], skus["GEAR-85W140-20"])
    assert to_light[1] > to_dark[1]


def test_sequence_search_cuts_wash_without_raising_score():
    skus = sku_map()
    rate = line_map()["L-SM"]["rate_lph"]

    def job(sku, due_day, liters):
        return {"sku": sku, "liters": liters, "due_h": due_day * 14, "rate_lph": rate}

    jobs = [
        job(skus["AF-4"], 2, 6000),
        job(skus["ENG-10W40-1"], 5, 8000),
        job(skus["AF-1"], 8, 6000),
    ]
    plan = plan_line(jobs, "ENG-10W40-4")
    assert plan["optimized"]["wash_l"] < plan["baseline"]["wash_l"]
    assert plan["optimized"]["score"] <= plan["baseline"]["score"]


def test_oee_identity():
    stats = oee_from_totals(600, {"setup": 60}, 1000, 9000, 8910)
    assert stats["availability"] == 0.9
    assert stats["performance"] == 1.0
    assert abs(stats["quality"] - 0.99) < 1e-9
    assert abs(stats["oee"] - 0.891) < 1e-6


def test_reorder_point_when_cover_is_short():
    material = {
        "id": "X",
        "name": "ماده آزمایشی",
        "unit": "لیتر",
        "lead_weeks": 4,
        "value": 1,
        "kind": "additive",
    }
    row = position(material, np.ones(24) * 100, on_hand=100, sku_ids=["a", "b", "c"])
    assert row["rop"] == 400
    assert row["status"] == "سفارش شود"
    assert row["sku_count"] == 3


def test_tournament_matches_or_beats_seasonal_naive():
    rng = np.random.default_rng(0)
    t = np.arange(96)
    series = 100 + 12 * np.sin(2 * np.pi * t / 12) + rng.normal(0, 1, 96)
    result = tournament(series, horizon=8, period=12, holdout=12)
    assert len(result["forecast"]) == 8
    assert result["holdout_wape"] <= result["naive_wape"] + 1e-9


def test_live_clock_moves():
    snap = {
        "schedule": {
            "lines": [
                {
                    "id": "L",
                    "name": "خط",
                    "optimized": {
                        "batches": [
                            {
                                "status": "برنامه‌ریزی شد",
                                "sku": "A",
                                "name": "الف",
                                "liters": 1000,
                                "change_min": 20,
                                "start_h": 0.4,
                                "finish_h": 3,
                                "on_time": True,
                            }
                        ]
                    },
                }
            ]
        },
        "inventory": {
            "materials": [
                {
                    "kind": "base",
                    "id": "SN500",
                    "name": "روغن پایه",
                    "unit": "لیتر",
                    "on_hand": 1000,
                    "cover_weeks": 2,
                    "status": "کافی",
                }
            ]
        },
        "live_seed": {"orders_today": 800},
    }
    early = live_state(snap, now_ts=0, started_ts=0)
    later = live_state(snap, now_ts=40, started_ts=0)
    assert later["sim_minutes"] > early["sim_minutes"]
    assert later["lines"][0]["filled_l"] != early["lines"][0]["filled_l"]


def test_api_snapshot_has_manager_tabs():
    from api.server import app

    client = TestClient(app)
    assert client.get("/api/health").json()["trl"] == 5
    snap = client.get("/api/snapshot").json()
    for key in (
        "overview",
        "forecast",
        "schedule",
        "inventory",
        "oee",
        "scenarios",
        "technologies",
        "benefits",
        "benchmark",
    ):
        assert snap[key]
    assert snap["metrics"]["otif_opt"] >= snap["metrics"]["otif_base"]
    assert snap["metrics"]["change_opt"] <= snap["metrics"]["change_base"]
    assert snap["metrics"]["plant_wape"] <= snap["metrics"]["naive_wape"]
    assert client.get("/api/live").json()["lines"]
    assert "LDPO" in client.get("/").text
