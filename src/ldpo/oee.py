"""ISO 22400-style OEE and the six big losses for filling lines."""

from __future__ import annotations


LOSS_NAMES = {
    "breakdown": "خرابی اضطراری",
    "setup": "تعویض و تنظیم",
    "minor": "توقف کوتاه",
    "speed": "کاهش سرعت",
    "startup_reject": "ضایعات راه‌اندازی",
    "reject": "ضایعات تولید",
    "no_material": "نبود مواد",
}


def oee_from_totals(
    available_min: float,
    loss_min: dict[str, float],
    ideal_lph: float,
    output_l: float,
    good_l: float,
    extra_losses: dict[str, float] | None = None,
) -> dict:
    """loss_min reduces availability. extra_losses are shown in the Pareto only."""
    downtime = sum(loss_min.values())
    runtime = max(0.0, available_min - downtime)
    availability = runtime / available_min if available_min else 0.0
    runtime_h = runtime / 60.0
    if runtime_h > 0 and ideal_lph > 0:
        performance = (output_l / runtime_h) / ideal_lph
    else:
        performance = 0.0
    performance = max(0.0, min(performance, 1.0))
    quality = good_l / output_l if output_l else 1.0
    quality = max(0.0, min(quality, 1.0))
    oee = availability * performance * quality
    if oee >= 0.85:
        grade = "کلاس جهانی"
    elif oee >= 0.70:
        grade = "قابل قبول"
    elif oee >= 0.55:
        grade = "نیاز به بهبود"
    else:
        grade = "بحرانی"
    shown = dict(loss_min)
    for key, minutes in (extra_losses or {}).items():
        shown[key] = shown.get(key, 0.0) + minutes
    shown_total = sum(shown.values()) or 1.0
    losses = []
    for key, minutes in shown.items():
        losses.append(
            {
                "id": key,
                "name": LOSS_NAMES.get(key, key),
                "minutes": round(minutes, 1),
                "share": round(minutes / shown_total, 3),
            }
        )
    losses.sort(key=lambda r: r["minutes"], reverse=True)
    return {
        "available_min": round(available_min, 1),
        "downtime_min": round(downtime, 1),
        "runtime_min": round(runtime, 1),
        "availability": round(availability, 4),
        "performance": round(performance, 4),
        "quality": round(quality, 4),
        "oee": round(oee, 4),
        "grade": grade,
        "output_l": round(output_l, 1),
        "good_l": round(good_l, 1),
        "losses": losses,
        "top_loss": losses[0]["name"] if losses else "—",
    }
