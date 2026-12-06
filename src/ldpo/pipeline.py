"""Build the LDPO decision snapshot from real and synthetic data."""

from __future__ import annotations

import json
from collections import defaultdict
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from ldpo.catalog import (
    CHANNELS,
    FORECAST_WEEKS,
    HISTORY_WEEKS,
    HOLDOUT_WEEKS,
    HOURS_PER_DAY,
    HORIZON_DAYS,
    LINES,
    MATERIALS,
    SKUS,
    SOURCES,
    line_map,
    sku_map,
)
from ldpo.inventory import abc_xyz, finished_goods, position
from ldpo.oee import oee_from_totals
from ldpo.schedule import apply_material_gate, external_change_share, plan_line
from ldpo.series import residual_band, tournament, wape
from ldpo.synthetic import (
    build_downtime,
    build_sales,
    extract_eia,
    material_weekly,
    opening_finished,
    opening_materials,
    week_ending,
    write_synthetic_files,
)

ROOT = Path(__file__).resolve().parents[2]
REPORTS = ROOT / "reports"


def _horizon_liters(weekly: list[float]) -> float:
    if not weekly:
        return 0.0
    first = weekly[0]
    second = weekly[1] if len(weekly) > 1 else weekly[0]
    extra_days = HORIZON_DAYS - 7
    return float(first + second * (extra_days / 7.0))


def _sense(forecast: list[float], orders: list[float]) -> list[float]:
    out = []
    for i, value in enumerate(forecast):
        if i < len(orders):
            out.append(round(0.55 * value + 0.45 * orders[i], 1))
        else:
            out.append(round(value, 1))
    return out


def _chart_history(dates: list[str], values: list[float], n: int = 36) -> list[dict]:
    return [
        {"date": d, "liters": round(float(v), 1)}
        for d, v in zip(dates[-n:], values[-n:])
    ]


def _jobs_for(skus_forecast: dict, stocks: dict, scales: dict | None = None) -> dict[str, list]:
    scales = scales or {}
    lines = line_map()
    grouped: dict[str, list] = defaultdict(list)
    for sku in SKUS:
        fid = sku["id"]
        weekly = skus_forecast[fid]["sensed"]
        scale = float(scales.get(fid, scales.get(sku["family"], 1.0)))
        horizon = _horizon_liters(weekly) * scale
        series = np.asarray(skus_forecast[fid]["history_full"], dtype=float)
        sigma = float(series[-12:].std(ddof=1)) if len(series) > 12 else 0.0
        safety = 0.25 * sigma
        net = max(0.0, horizon + safety - stocks[fid])
        if net < 2500:
            continue
        line = lines[sku["line"]]
        grouped[sku["line"]].append(
            {
                "sku": sku,
                "liters": round(net, 1),
                "due_h": sku["due_day"] * HOURS_PER_DAY,
                "rate_lph": line["rate_lph"],
            }
        )
    return grouped


def _totals(lines: list[dict], which: str) -> dict:
    change = wash = ontime = late = deferred = total = 0.0
    for line in lines:
        block = line[which]
        change += block["change_min"]
        wash += block["wash_l"]
        ontime += block["ontime_l"]
        late += block["late_l"]
        deferred += block["deferred_l"]
        total += block["total_l"]
    return {
        "change_min": round(change, 1),
        "wash_l": round(wash, 1),
        "ontime_l": round(ontime, 1),
        "late_l": round(late, 1),
        "deferred_l": round(deferred, 1),
        "total_l": round(total, 1),
        "otif": round(ontime / total, 4) if total else 1.0,
    }


def _gate_lines(raw_lines: list[dict], materials: dict) -> list[dict]:
    gated = []
    for row in raw_lines:
        base = apply_material_gate(row["baseline"], materials)
        opt = apply_material_gate(row["optimized"], materials)
        gated.append(
            {
                **row,
                "baseline": base,
                "optimized": opt,
                "saved_change_min": round(base["change_min"] - opt["change_min"], 1),
                "saved_wash_l": round(base["wash_l"] - opt["wash_l"], 1),
                "smed": external_change_share(opt["change_min"]),
            }
        )
    return gated


def _schedule(grouped: dict, materials: dict) -> list[dict]:
    lines = line_map()
    raw = []
    for line in LINES:
        jobs = grouped.get(line["id"], [])
        planned = plan_line(jobs, line["current_sku"])
        raw.append(
            {
                "id": line["id"],
                "name": line["name"],
                "site": line["site"],
                "rate_lph": line["rate_lph"],
                "current_sku": line["current_sku"],
                "baseline": planned["baseline"],
                "optimized": planned["optimized"],
            }
        )
    return _gate_lines(raw, materials)


def _shift_line_otif(lines: list[dict], line_id: str, delay_h: float) -> dict:
    """Capacity shock: every batch on one line finishes later. Materials stay as gated."""
    ontime = late = deferred = total = change = wash = 0.0
    for line in lines:
        block = line["optimized"]
        if line["id"] != line_id:
            ontime += block["ontime_l"]
            late += block["late_l"]
            deferred += block["deferred_l"]
            total += block["total_l"]
            change += block["change_min"]
            wash += block["wash_l"]
            continue
        for batch in block["batches"]:
            total += batch["liters"]
            if batch["status"] != "برنامه‌ریزی شد":
                deferred += batch["liters"]
                continue
            change += batch["change_min"]
            wash += batch["wash_l"]
            finish = float(batch["finish_h"]) + delay_h
            if finish <= float(batch["due_h"]) + 1e-9:
                ontime += batch["liters"]
            else:
                late += batch["liters"]
    return {
        "change_min": round(change, 1),
        "wash_l": round(wash, 1),
        "deferred_l": round(deferred, 1),
        "total_l": round(total, 1),
        "otif": round(ontime / total, 4) if total else 1.0,
    }


def _oee(downtime: list[dict]) -> dict:
    by_line: dict[str, dict[str, float]] = {ln["id"]: defaultdict(float) for ln in LINES}
    days = {ln["id"]: set() for ln in LINES}
    for event in downtime:
        by_line[event["line"]][event["loss"]] += float(event["minutes"])
        days[event["line"]].add(event["date"])
    rows = []
    for line in LINES:
        available = len(days[line["id"]]) * HOURS_PER_DAY * 60
        losses = dict(by_line[line["id"]])
        runtime = max(0.0, available - sum(losses.values()))
        runtime_h = runtime / 60.0
        output = runtime_h * line["ideal_lph"] * 0.96
        good = output * 0.992
        speed_min = runtime * 0.04
        reject_l = output - good
        reject_min = (reject_l / line["ideal_lph"]) * 60 if line["ideal_lph"] else 0.0
        stats = oee_from_totals(
            available,
            losses,
            line["ideal_lph"],
            output,
            good,
            extra_losses={
                "speed": max(0.0, speed_min),
                "startup_reject": reject_min * 0.35,
                "reject": reject_min * 0.65,
            },
        )
        stats["id"] = line["id"]
        stats["name"] = line["name"]
        rows.append(stats)
    avg = float(np.mean([r["oee"] for r in rows])) if rows else 0.0
    return {"lines": rows, "average_oee": round(avg, 4), "window_days": 28}


def _inventory(sales: dict, stocks_fg: dict, on_hand: dict, forecasts: dict) -> dict:
    weekly = material_weekly(sales)
    users: dict[str, list[str]] = defaultdict(list)
    for sku in SKUS:
        for mid in sku["bom"]:
            users[mid].append(sku["id"])
    materials = []
    for mat in MATERIALS:
        materials.append(position(mat, weekly[mat["id"]], on_hand[mat["id"]], users[mat["id"]]))
    materials = abc_xyz(materials)
    finished = []
    for sku in SKUS:
        horizon = _horizon_liters(forecasts[sku["id"]]["sensed"])
        finished.append(finished_goods(sku, np.asarray(sales[sku["id"]]["total"]), stocks_fg[sku["id"]], horizon))
    dead = [row for row in finished if row["status"] == "راکد"]
    return {
        "materials": materials,
        "finished": finished,
        "dead_liters": round(sum(r["on_hand"] for r in dead), 1),
        "dead_ids": [r["id"] for r in dead],
        "order_now": [m["id"] for m in materials if m["status"] in {"سفارش شود", "کمبود"}],
    }


def _forecasts(sales: dict) -> tuple[dict, dict]:
    per_sku = {}
    weighted_wape = 0.0
    weighted_naive = 0.0
    weight = 0.0
    forward_err = 0.0
    forward_w = 0.0
    for sku in SKUS:
        series = sales[sku["id"]]
        hist = np.asarray(series["total"], dtype=float)
        result = tournament(hist, FORECAST_WEEKS, 52, HOLDOUT_WEEKS)
        band = residual_band(hist, result["forecast"], 52)
        sensed = _sense(result["forecast"], series["orders_next"])
        truth = series["future_truth"]
        per_sku[sku["id"]] = {
            "winner": result["winner"],
            "wape": result["holdout_wape"],
            "naive_wape": result["naive_wape"],
            "board": result["board"],
            "forecast": result["forecast"],
            "band": band,
            "sensed": sensed,
            "history_full": series["total"],
            "dates": series["dates"],
        }
        hold_w = float(np.sum(hist[-HOLDOUT_WEEKS:]))
        if result["holdout_wape"] is not None:
            weighted_wape += result["holdout_wape"] * hold_w
            weighted_naive += result["naive_wape"] * hold_w
            weight += hold_w
        forward_err += wape(truth, result["forecast"]) * float(np.sum(truth))
        forward_w += float(np.sum(truth))
    eia = extract_eia()
    values = eia["thousand_barrels"].to_numpy(dtype=float)
    eia_result = tournament(values, 12, 12, 12)
    eia_band = residual_band(values, eia_result["forecast"], 12)
    tail = eia.tail(36)
    summary = {
        "plant_wape": round(weighted_wape / weight, 4) if weight else None,
        "naive_wape": round(weighted_naive / weight, 4) if weight else None,
        "forward_wape": round(forward_err / forward_w, 4) if forward_w else None,
        "eia": {
            "series_id": str(eia["series_id"].iloc[-1]),
            "from": eia["date"].iloc[0].date().isoformat(),
            "to": eia["date"].iloc[-1].date().isoformat(),
            "points": int(len(eia)),
            "winner": eia_result["winner"],
            "wape": eia_result["holdout_wape"],
            "naive_wape": eia_result["naive_wape"],
            "last": round(float(values[-1]), 1),
            "unit": "هزار بشکه در ماه",
            "history": [
                {"date": d.date().isoformat(), "value": round(float(v), 1)}
                for d, v in zip(tail["date"], tail["thousand_barrels"])
            ],
            "forecast": [
                {"value": v, "band": b}
                for v, b in zip(eia_result["forecast"], eia_band)
            ],
            "source": "EIA PET_CONS_PSUP، سری روانکار MLUUPUS1، انتشار ۲۰۲۶-۱۱-۳۰",
        },
    }
    return per_sku, summary


def _sku_cards(sales: dict, forecasts: dict) -> list[dict]:
    cards = []
    for sku in SKUS:
        block = forecasts[sku["id"]]
        series = sales[sku["id"]]
        future_dates = [week_ending(HISTORY_WEEKS + i).isoformat() for i in range(FORECAST_WEEKS)]
        recent = float(np.mean(series["total"][-12:]))
        ahead = float(np.mean(block["sensed"])) if block["sensed"] else recent
        if ahead > recent * 1.08:
            direction = "بالاتر از سه ماه اخیر"
        elif ahead < recent * 0.92:
            direction = "پایین‌تر از سه ماه اخیر"
        else:
            direction = "نزدیک به سه ماه اخیر"
        points = []
        for i, day in enumerate(future_dates):
            mid = block["sensed"][i]
            half = block["band"][i]
            points.append(
                {
                    "date": day,
                    "statistical": block["forecast"][i],
                    "sensed": mid,
                    "low": round(max(0.0, mid - half), 1),
                    "high": round(mid + half, 1),
                    "orders": series["orders_next"][i] if i < len(series["orders_next"]) else None,
                }
            )
        last12 = np.asarray(series["total"][-12:], dtype=float)
        channel_share = []
        denom = float(last12.sum()) or 1.0
        for ch in CHANNELS:
            channel_share.append(
                {
                    "id": ch["id"],
                    "name": ch["name"],
                    "share": round(float(np.sum(series["channels"][ch["id"]][-12:])) / denom, 3),
                }
            )
        cards.append(
            {
                "id": sku["id"],
                "name": sku["name"],
                "family": sku["family"],
                "line": sku["line"],
                "winner": block["winner"],
                "wape": block["wape"],
                "naive_wape": block["naive_wape"],
                "direction": direction,
                "history": _chart_history(series["dates"], series["total"]),
                "forecast": points,
                "channels": channel_share,
            }
        )
    return cards


def _actions(schedule_lines, inventory, oee, scenarios) -> list[dict]:
    actions = []
    base = _totals(schedule_lines, "baseline")
    opt = _totals(schedule_lines, "optimized")
    if opt["change_min"] + 5 < base["change_min"] or opt["wash_l"] + 20 < base["wash_l"] or opt["otif"] > base["otif"] + 0.02:
        actions.append(
            {
                "title": "ترتیب پرکن را عوض کنید",
                "text": (
                    f"نسبت به چیدن کارها فقط بر اساس تاریخ تعهد، زمان تعویض "
                    f"{round(base['change_min'] - opt['change_min']):.0f} دقیقه و شست‌وشو "
                    f"{round(base['wash_l'] - opt['wash_l']):.0f} لیتر کمتر می‌شود. "
                    f"سهم حجم به‌موقع از {base['otif'] * 100:.1f}٪ به {opt['otif'] * 100:.1f}٪ می‌رسد."
                ),
            }
        )
    for line in schedule_lines:
        rate = float(line["rate_lph"])
        for batch in line["optimized"]["batches"]:
            if batch["status"] != "برنامه‌ریزی شد" or batch["on_time"]:
                continue
            run_h = float(batch["liters"]) / rate
            if run_h <= float(batch["due_h"]):
                continue
            actions.append(
                {
                    "title": f"تعهد «{batch['name']}» با ظرفیت خط جور نیست",
                    "text": (
                        f"پر کردن این حجم حدود {run_h:.0f} ساعت طول می‌کشد، در حالی که مهلت آن {batch['due_h']:.0f} ساعت است. "
                        "حتی اگر اول صف بیاید به موعد نمی‌رسد. برنامه پیشنهادی آن را آخر خط می‌گذارد تا بقیه تعهدها نسوزند. "
                        "یا بچ باید شکسته شود یا تاریخ تعهد اصلاح شود."
                    ),
                }
            )
    for mat in inventory["materials"]:
        if mat["status"] == "سفارش شود":
            actions.append(
                {
                    "title": f"سفارش {mat['name']}",
                    "text": (
                        f"موجودی از نقطه سفارش کمتر است و حدود {mat['sku_count']} قلم به آن وابسته‌اند. "
                        f"پوشش فعلی {mat['cover_weeks']:.1f} هفته و زمان تأمین {mat['lead_weeks']:.1f} هفته است."
                    ),
                }
            )
    for row in inventory["finished"]:
        if row["status"] == "راکد":
            actions.append(
                {
                    "title": f"{row['name']} این دوره تولید نشود",
                    "text": f"پوشش موجودی حدود {row['cover_days']:.0f} روز است. تولید دوباره فقط سرمایه را در انبار می‌خواباند.",
                }
            )
    weak = min(oee["lines"], key=lambda r: r["oee"])
    actions.append(
        {
            "title": f"اولویت بهبود: {weak['name']}",
            "text": (
                f"اثربخشی این خط {round(weak['oee'] * 100, 1):.1f}٪ است و بزرگ‌ترین اتلاف آن «{weak['top_loss']}» است. "
                "کلاس جهانی متعارف ۸۵٪ است."
            ),
        }
    )
    shock = next(s for s in scenarios if s["id"] == "zddp")
    actions.append(
        {
            "title": "بدون ZDDP برنامه روغن می‌خوابد",
            "text": shock["note"],
        }
    )
    return actions


def _technologies(metrics: dict) -> list[dict]:
    return [
        {
            "name": "مسابقه مدل پیش‌بینی",
            "role": "برای هر قلم، میانگین فصلی، میانگین متحرک، هولت-وینترز و درخت گرادیان روی ۱۲ هفته نگهداشته مقایسه می‌شوند و مدل کم‌خطاتر جلو می‌رود.",
            "added_because": "در نامه پیش‌بینی آمده است. محصولات SAP IBP و o9 مدل را ثابت نمی‌گذارند و بین روش‌ها مسابقه می‌گذارند.",
            "peers": "SAP IBP، o9، Blue Yonder",
            "evidence": f"خطای وزنی نگهداشت کارخانه نمونه {metrics['plant_wape']:.1%} در برابر {metrics['naive_wape']:.1%} برای روش فصلی ساده.",
        },
        {
            "name": "فاصله اطمینان و حس سفارش باز",
            "role": "نوار ۸۰٪ از خطای فصل‌های قبل ساخته می‌شود. دو هفته اول با سفارش‌های باز ترکیب می‌شود تا برنامه فقط به تاریخچه تکیه نکند.",
            "added_because": "پیش‌بینی نقطه‌ای برای موجودی اطمینان کافی نیست. حسگر تقاضا در Blue Yonder و o9 استاندارد است.",
            "peers": "Blue Yonder Luminate، o9، Amazon Forecast",
            "evidence": "دو هفته اول هر قلم، ۵۵٪ مدل آماری و ۴۵٪ سفارش باز است.",
        },
        {
            "name": "اعتبارسنجی روی سری واقعی روانکار",
            "role": "همان مسابقه مدل روی سری ماهانه روانکار اداره‌ اطلاعات انرژی آمریکا اجرا می‌شود.",
            "added_because": "سطح بلوغ ۵ باید فراتر از داده ساختگی سنجیده شود.",
            "peers": "سری عمومی EIA، جدا از فروش ایرانول",
            "evidence": (
                f"سری {metrics['eia_id']} از {metrics['eia_from']} تا {metrics['eia_to']}؛ "
                f"خطای مدل {metrics['eia_wape']:.1%} و روش فصلی {metrics['eia_naive']:.1%}."
            ),
        },
        {
            "name": "توالی وابسته به رنگ، خانواده و ظرف",
            "role": "تعویض از تیره به روشن و از روغن به ضدیخ شست‌وشو دارد. ترتیب خط با جستجوی کامل (تا ۷ کار) کمترین زمان تعویض، شست‌وشو و دیرکرد را برمی‌گزیند.",
            "added_because": "ماژول دوم نامه. در صنعت، Honeywell Blending and Movement و Siemens Opcenter و DELMIA Quintiq همین قید را دارند.",
            "peers": "Honeywell BLM، Siemens Opcenter APS، DELMIA Quintiq",
            "evidence": (
                f"تعویض از {metrics['change_base']:.0f} به {metrics['change_opt']:.0f} دقیقه و "
                f"شست‌وشو از {metrics['wash_base']:.0f} به {metrics['wash_opt']:.0f} لیتر."
            ),
        },
        {
            "name": "تعهد قابل ساخت و دروازه مواد",
            "role": "بعد از چیدن خط، روغن پایه و افزودنی مشترک چک می‌شود. اگر ماده نرسد بچ کنار می‌رود و در تحویل به‌موقع حساب نمی‌شود.",
            "added_because": "برنامه‌ای که ماده ندارد تعهد الکی می‌سازد. ATP/CTP در SAP و Kinaxis برای همین است.",
            "peers": "SAP ATP/CTP، Kinaxis",
            "evidence": f"سهم حجم به‌موقع برنامه پیشنهادی {metrics['otif_opt']:.1%} است.",
        },
        {
            "name": "نقطه سفارش، ذخیره ایمنی و ABC-XYZ",
            "role": "ذخیره ایمنی با ضریب خدمت ۹۵٪ و انحراف تقاضای هفتگی حساب می‌شود. مواد بر اساس ارزش و نوسان رده می‌شوند.",
            "added_because": "ماژول سوم نامه. یک افزودنی مشترک می‌تواند چند محصول را با هم متوقف کند.",
            "peers": "SAP IBP Inventory، o9، Blue Yonder",
            "evidence": f"مواد در وضعیت سفارش: {metrics['order_now'] or 'هیچ' }.",
        },
        {
            "name": "اثربخشی خط و شش زیان بزرگ",
            "role": "دسترس‌پذیری، عملکرد و کیفیت جدا حساب می‌شود و اتلاف‌ها به خرابی، تعویض، توقف کوتاه، سرعت و ضایعات شکسته می‌شود.",
            "added_because": "ماژول چهارم نامه توقف کوتاه را هدف گرفته. Vorne و Sight Machine همین تصویر را به خط می‌دهند. استاندارد مرجع ISO 22400 است.",
            "peers": "Vorne XL، Sight Machine، ISO 22400",
            "evidence": f"میانگین اثربخشی چهار خط {metrics['oee_avg']:.1%} است.",
        },
        {
            "name": "SMED، بخشی از تعویض بیرون از توقف خط",
            "role": "فرض برنامه‌ریزی این است که ۳۵٪ زمان تعویض را می‌توان پیش از توقف خط آماده کرد.",
            "added_because": "Opcenter و ادبیات SMED تعویض را به داخلی و خارجی تقسیم می‌کنند. نامه فقط «کم شدن زمان تعویض» را خواسته بود.",
            "peers": "Siemens Opcenter، SMED",
            "evidence": metrics["smed_note"],
        },
        {
            "name": "سناریوی کارخانه",
            "role": "شوک تقاضای روغن موتور، توقف سه‌روزه خط کوچک، و نرسیدن ZDDP روی همان موتور برنامه دوباره حساب می‌شود.",
            "added_because": "نامه دوقلوی اختلاط و بسته‌بندی را زیرساخت بعدی خوانده. نسخه فعلی شبیه‌سازی سبک همان سؤال‌های مدیریتی است، نه مدل سه‌بعدی خط.",
            "peers": "Kinaxis، SAP IBP، AnyLogic",
            "evidence": metrics["scenario_note"],
        },
        {
            "name": "جریان زنده فشرده",
            "role": "وضعیت خط، پیشرفت بچ و سطح مخزن پایه با ساعت شبیه‌سازی جلو می‌رود تا جلسه، حرکت را ببیند.",
            "added_because": "اتصال به PLC و ERP ایرانول در این سطح بلوغ وجود ندارد. قرارداد داده همان است که بعداً به سیگنال واقعی وصل می‌شود.",
            "peers": "لایه MES / historian در استقرار بعدی",
            "evidence": "هر ثانیه واقعی برابر ۲۰ دقیقه کارخانه نمونه است.",
        },
    ]


def _benchmark() -> list[dict]:
    yes, part, no = "دارد", "ناقص", "ندارد"
    rows = [
        ("پیش‌بینی تقاضا", yes, yes, "SAP IBP، Blue Yonder، o9"),
        ("فاصله اطمینان", yes, part, "SAP IBP، Amazon Forecast"),
        ("مسابقه مدل", yes, yes, "o9، SAP IBP"),
        ("حس سفارش باز", yes, yes, "Blue Yonder، o9"),
        ("تعویض وابسته به توالی", yes, yes, "Quintiq، Opcenter"),
        ("شست‌وشو و رنگ روانکار", yes, part, "Honeywell Blending and Movement"),
        ("ظرفیت محدود خط", yes, yes, "Opcenter، Quintiq، Aspen Plant Scheduler"),
        ("قید روغن پایه و افزودنی", yes, yes, "Honeywell BLM، SAP PP"),
        ("نقطه سفارش و ذخیره ایمنی", yes, yes, "SAP IBP، Blue Yonder"),
        ("ABC-XYZ", yes, yes, "ابزارهای برنامه‌ریزی موجودی"),
        ("تعهد قابل ساخت", yes, yes, "SAP CTP، Kinaxis"),
        ("OEE و شش زیان", yes, no, "Vorne، Sight Machine"),
        ("SMED", yes, part, "Opcenter"),
        ("سناریو", yes, yes, "Kinaxis، SAP IBP"),
        ("داشبورد فارسی برای بهره‌بردار", yes, no, "محصولات جهانی این رابط را ندارند"),
        ("شکستن خودکار بچی که از مهلنش بلندتر است", "توصیه می‌کند", yes, "Siemens Opcenter"),
        ("اتصال به ERP و PLC ایرانول", no, yes, "لایه استقرار، خارج از این نمونه"),
    ]
    return [
        {"capability": cap, "ldpo": ldpo, "typical": typical, "where": where}
        for cap, ldpo, typical, where in rows
    ]


def _benefits(metrics: dict) -> dict:
    return {
        "lead": (
            "ایرانول گرید و اندازه بسته زیاد دارد. برنامه دستی و صفحه‌گسترده به ترتیب بهینه تعویض نمی‌رسد "
            "و نتیجه آن کمبود یک قلم و خواب سرمایه در قلم دیگر است. LDPO همان چهار ماژول نامه را در یک صفحه تصمیم جمع می‌کند "
            "و جاهایی را که محصولات جهانی جداگانه‌اند — پیش‌بینی، توالی خط، موجودی افزودنی و اثربخشی خط — به هم وصل می‌کند."
        ),
        "audiences": [
            {
                "who": "مدیرعامل و هیئت‌مدیره",
                "text": "یک تصویر از تحویل به‌موقع، شست‌وشوی کمتر، موجودی راکد و حساسیت برنامه به یک افزودنی. عددها مال کارخانه نمونه هم‌تراز واحدهای اعلام‌شده ایرانول است، نه صورت‌حساب واقعی شرکت.",
            },
            {
                "who": "برنامه‌ریز تولید",
                "text": "به جای چیدن سفارش فقط بر اساس تاریخ، ترتیب خط، قید رنگ و ضدیخ، و کمبود ماده را با هم می‌بیند و دلیل هر پیشنهاد را می‌خواند.",
            },
            {
                "who": "تأمین مواد",
                "text": "نقطه سفارش روغن پایه و افزودنی از تقاضای پیش‌بینی‌شده می‌آید و مشخص است کدام افزودنی چند محصول را با هم قفل می‌کند.",
            },
            {
                "who": "رئیس خط پرکن",
                "text": "می‌بیند وقت خط در تعویض می‌رود یا در خرابی، و کدام بخش از تعویض را می‌توان پیش از توقف آماده کرد.",
            },
        ],
        "measured": [
            f"خطای پیش‌بینی ۱۲ هفته نگهداشت، وزنی با حجم: {metrics['plant_wape']:.1%} در برابر {metrics['naive_wape']:.1%} برای تکرار فصل قبل.",
            f"روی سری واقعی روانکار EIA: {metrics['eia_wape']:.1%} در برابر {metrics['eia_naive']:.1%}.",
            f"زمان تعویض برنامه ده‌روزه: {metrics['change_base']:.0f} دقیقه در روش تاریخ‌محور و {metrics['change_opt']:.0f} دقیقه در برنامه پیشنهادی.",
            f"شست‌وشو: {metrics['wash_base']:.0f} لیتر در برابر {metrics['wash_opt']:.0f} لیتر.",
            f"سهم حجم به‌موقع: {metrics['otif_base']:.1%} در برابر {metrics['otif_opt']:.1%}.",
            f"میانگین اثربخشی خطوط در ۲۸ روز نمونه: {metrics['oee_avg']:.1%}.",
        ],
        "limits": [
            "به PLC، ترازو و ERP ایرانول وصل نیست. جریان زنده، ساعت فشرده همان برنامه نمونه است.",
            "قیمت‌ها شاخص برنامه‌ریزی‌اند، نه نرخ خرید شرکت.",
            "سهم ۳۵٪ آماده‌سازی بیرونی تعویض، فرض SMED است نه کرونومتر کارخانه.",
            "این سطح، اعتبارسنجی در محیط مرتبط است (بلوغ ۵). بلوغ ۶ یعنی همان موتور روی داده عملیاتی یک خط واقعی ایرانول.",
        ],
        "tax": (
            "نامه، مسیر تأمین بودجه را اعتبار مالیاتی تحقیق و توسعه ذیل قانون جهش تولید دانش‌بنیان و سامانه etebar14.ir نوشته است. "
            "خروجی این نمونه — مستند نیاز، مستند نرم‌افزار، داده، آزمون و گزارش سنجش — بسته شواهد همین مسیر است، نه تأیید معاونت علمی."
        ),
    }


def build_snapshot() -> dict:
    sales = build_sales()
    downtime = build_downtime()
    write_synthetic_files(sales, downtime)
    forecasts, summary = _forecasts(sales)
    stocks = opening_finished(sales)
    weekly_mat = material_weekly(sales)
    on_hand = opening_materials(weekly_mat)
    grouped = _jobs_for(forecasts, stocks)
    schedule_lines = _schedule(grouped, on_hand)
    inventory = _inventory(sales, stocks, on_hand, forecasts)
    oee = _oee(downtime)
    base = _totals(schedule_lines, "baseline")
    opt = _totals(schedule_lines, "optimized")

    scales = {sku["id"]: 1.2 for sku in SKUS if sku["family"] in {"engine_gas", "engine_diesel"}}
    busy = _schedule(_jobs_for(forecasts, stocks, scales), on_hand)
    busy_opt = _totals(busy, "optimized")
    down = _shift_line_otif(schedule_lines, "L-SM", 3 * HOURS_PER_DAY)
    dry = deepcopy(on_hand)
    dry["ZDDP"] = 0.0
    zddp_lines = _schedule(grouped, dry)
    zddp = _totals(zddp_lines, "optimized")

    scenarios = [
        {
            "id": "base",
            "name": "برنامه پایه",
            "question": "اگر همین ده روز را با موجودی فعلی ببندیم چه می‌شود؟",
            "otif": opt["otif"],
            "deferred_l": opt["deferred_l"],
            "change_min": opt["change_min"],
            "wash_l": opt["wash_l"],
            "note": "مرجع مقایسه بقیه سناریوها.",
        },
        {
            "id": "demand",
            "name": "تقاضای روغن موتور ۲۰٪ بیشتر",
            "question": "اگر بازار موتور بنزینی و دیزلی در این افق یک‌پنجم شلوغ‌تر شود؟",
            "otif": busy_opt["otif"],
            "deferred_l": busy_opt["deferred_l"],
            "change_min": busy_opt["change_min"],
            "wash_l": busy_opt["wash_l"],
            "note": "حجم برنامه موتور بالا می‌رود. اگر تحویل به‌موقع افت کرد، گلوگاه خط کوچک یا ماده است نه خطای پیش‌بینی.",
        },
        {
            "id": "line",
            "name": "توقف سه‌روزه خط ظروف کوچک",
            "question": "اگر خط ۱ و ۴ لیتری سه روز تولیدی نباشد؟",
            "otif": down["otif"],
            "deferred_l": down["deferred_l"],
            "change_min": down["change_min"],
            "wash_l": down["wash_l"],
            "note": "تعهدهای همان خط به اندازه سه روز کاری عقب می‌افتد. خطوط سطل، بشکه و بالک سر جایشان می‌مانند.",
        },
        {
            "id": "zddp",
            "name": "نرسیدن ZDDP",
            "question": "اگر افزودنی ضدسایش این دوره به کارخانه نرسد؟",
            "otif": zddp["otif"],
            "deferred_l": zddp["deferred_l"],
            "change_min": zddp["change_min"],
            "wash_l": zddp["wash_l"],
            "note": (
                f"حجم معطل‌مانده به {zddp['deferred_l']:.0f} لیتر می‌رسد و سهم به‌موقع {zddp['otif']:.1%} می‌شود. "
                "ضدیخ به ZDDP وابسته نیست؛ روغن‌ها چرا."
            ),
        },
    ]

    metrics = {
        "plant_wape": summary["plant_wape"],
        "naive_wape": summary["naive_wape"],
        "forward_wape": summary["forward_wape"],
        "eia_wape": summary["eia"]["wape"],
        "eia_naive": summary["eia"]["naive_wape"],
        "eia_id": summary["eia"]["series_id"],
        "eia_from": summary["eia"]["from"],
        "eia_to": summary["eia"]["to"],
        "change_base": base["change_min"],
        "change_opt": opt["change_min"],
        "wash_base": base["wash_l"],
        "wash_opt": opt["wash_l"],
        "otif_base": base["otif"],
        "otif_opt": opt["otif"],
        "oee_avg": oee["average_oee"],
        "order_now": "، ".join(inventory["order_now"]) or "هیچ",
        "dead_liters": inventory["dead_liters"],
        "smed_note": schedule_lines[0]["smed"]["assumption"] if schedule_lines else "",
        "scenario_note": (
            f"توقف سه‌روزه خط کوچک، تحویل به‌موقع را به {down['otif']:.1%} می‌رساند؛ "
            f"نرسیدن ZDDP آن را به {zddp['otif']:.1%} می‌رساند."
        ),
    }

    orders_today = 0.0
    for sku in SKUS:
        orders_today += sales[sku["id"]]["orders_next"][0] / 7.0

    snapshot = {
        "meta": {
            "product": "LDPO",
            "title": "سامانه پیش‌بینی تقاضا و برنامه‌ریزی خطوط پرکن روانکار",
            "customer": "شرکت نفت ایرانول",
            "addressee": "جواد نجم‌الدین، مدیرعامل",
            "developer": "شرکت پتروپالاتوس",
            "author": "فریده شفیعی، مدیرعامل پتروپالاتوس",
            "trl": 5,
            "trl_label": "بلوغ ۵ — اعتبارسنجی در محیط مرتبط",
            "generated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "horizon_days": HORIZON_DAYS,
            "sources": SOURCES,
            "data_note": (
                "فروش، موجودی، توقف و برنامه از کارخانه نمونه با قاعده ثابت ساخته شده‌اند و با توصیف عمومی "
                "واحد بلندینگ تهران، پرکن ری و الگوی بسته‌بندی ۱ تا ۲۰۸ لیتر هم‌خوان شده‌اند. "
                "سری ماهانه روانکار EIA داده واقعی است. هیچ‌کدام جایگزین داده عملیاتی ایرانول نیست."
            ),
        },
        "overview": {
            "kpis": [
                {"label": "تعویض کمتر", "value": round(base["change_min"] - opt["change_min"], 0), "unit": "دقیقه در ۱۰ روز", "hint": "نسبت به چیدن فقط با تاریخ تعهد"},
                {"label": "شست‌وشوی کمتر", "value": round(base["wash_l"] - opt["wash_l"], 0), "unit": "لیتر", "hint": "روغن دورریز تعویض رنگ و ضدیخ"},
                {"label": "حجم به‌موقع", "value": round(opt["otif"] * 100, 1), "unit": "درصد", "hint": f"روش تاریخ‌محور {round(base['otif'] * 100, 1)}٪"},
                {"label": "موجودی راکد", "value": round(inventory["dead_liters"] / 1000, 1), "unit": "هزار لیتر", "hint": "اقلامی که این دوره نباید تولید شوند"},
            ],
            "actions": _actions(schedule_lines, inventory, oee, scenarios),
            "compare": {"baseline": base, "optimized": opt},
        },
        "forecast": {
            **summary,
            "skus": _sku_cards(sales, forecasts),
            "sensing_note": "دو هفته اول: ۵۵٪ مدل آماری و ۴۵٪ سفارش باز. از هفته سوم فقط مدل آماری است.",
        },
        "schedule": {"lines": schedule_lines, "baseline": base, "optimized": opt},
        "inventory": inventory,
        "oee": oee,
        "scenarios": scenarios,
        "technologies": _technologies(metrics),
        "benchmark": _benchmark(),
        "benefits": _benefits(metrics),
        "live_seed": {"orders_today": round(orders_today, 1)},
        "metrics": metrics,
    }
    REPORTS.mkdir(parents=True, exist_ok=True)
    (REPORTS / "metrics.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
    (REPORTS / "snapshot.json").write_text(json.dumps(snapshot, ensure_ascii=False), encoding="utf-8")
    return snapshot


if __name__ == "__main__":
    snap = build_snapshot()
    print(json.dumps(snap["metrics"], ensure_ascii=False, indent=2))
