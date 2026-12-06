"""Compressed live plant clock over the optimized filling plan."""

from __future__ import annotations

from ldpo.catalog import SIM_MINUTES_PER_REAL_SECOND


def _batch_span_min(batch: dict) -> float:
    if batch.get("status") != "برنامه‌ریزی شد":
        return 0.0
    return float(batch["change_min"]) + max(0.0, (batch["finish_h"] - batch["start_h"])) * 60.0


def live_state(snapshot: dict, now_ts: float, started_ts: float) -> dict:
    elapsed_real = max(0.0, now_ts - started_ts)
    sim_min = elapsed_real * SIM_MINUTES_PER_REAL_SECOND
    lines = []
    for line in snapshot["schedule"]["lines"]:
        batches = [b for b in line["optimized"]["batches"] if b["status"] == "برنامه‌ریزی شد"]
        spans = [_batch_span_min(b) for b in batches]
        total = sum(spans) or 1.0
        pos = sim_min % total
        cursor = 0.0
        current = None
        into = 0.0
        for batch, span in zip(batches, spans):
            if cursor + span >= pos:
                current = batch
                into = pos - cursor
                break
            cursor += span
        if current is None and batches:
            current = batches[-1]
            into = spans[-1]
        frac = 0.0 if not current else min(1.0, into / max(_batch_span_min(current), 1e-6))
        filled = 0.0 if not current else current["liters"] * frac
        lines.append(
            {
                "id": line["id"],
                "name": line["name"],
                "sku": None if not current else current["sku"],
                "product": None if not current else current["name"],
                "filled_l": round(filled, 1),
                "batch_l": None if not current else current["liters"],
                "progress": round(frac, 3),
                "phase": "تعویض" if current and into < current["change_min"] else "پرکن",
            }
        )
    # Tank levels drift slightly around the planning on-hand so the board moves.
    tanks = []
    for mat in snapshot["inventory"]["materials"]:
        if mat["kind"] != "base":
            continue
        wave = 0.5 + 0.5 * math_sin(sim_min / 40.0 + len(mat["id"]))
        drift = 0.97 + 0.06 * wave
        tanks.append(
            {
                "id": mat["id"],
                "name": mat["name"],
                "unit": mat["unit"],
                "level": round(mat["on_hand"] * drift, 1),
                "cover_weeks": mat["cover_weeks"],
                "status": mat["status"],
            }
        )
    orders = snapshot["live_seed"]["orders_today"]
    arrived = round(orders * min(1.0, (sim_min % 180.0) / 180.0), 1)
    return {
        "mode": "compressed",
        "note": "هر ثانیه واقعی برابر ۲۰ دقیقه کارخانه نمونه است. این جریان به PLC ایرانول وصل نیست.",
        "sim_minutes": round(sim_min, 1),
        "lines": lines,
        "tanks": tanks,
        "orders_arrived_l": arrived,
        "orders_window_l": orders,
    }


def math_sin(x: float) -> float:
    import math

    return math.sin(x)
