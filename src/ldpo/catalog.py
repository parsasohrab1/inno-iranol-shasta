"""Plant catalog for the relevant environment.

Parameters follow published descriptions of Iranol group blending and
packaging units. Volumes, stocks, and prices are planning assumptions for
a relevant-environment prototype. They are not Iranol's operational records
and not a price list.
"""

from __future__ import annotations

HORIZON_DAYS = 10
HOURS_PER_DAY = 14
HISTORY_WEEKS = 156
FORECAST_WEEKS = 8
HOLDOUT_WEEKS = 12
SERVICE_Z = 1.64485  # 95% cycle service
RNG_SEED = 42

# One real second equals this many simulated plant minutes (demo clock).
SIM_MINUTES_PER_REAL_SECOND = 20

CHANNELS = [
    {"id": "retail", "name": "توزیع مویرگی"},
    {"id": "workshop", "name": "تعویض روغنی"},
    {"id": "industrial", "name": "صنعتی و پروژه"},
    {"id": "export", "name": "صادرات"},
]

LINES = [
    {
        "id": "L-SM",
        "name": "خط ظروف کوچک ۱ و ۴ لیتری",
        "site": "الگوی مجتمع ظرف‌سازی و بسته‌بندی ری",
        "rate_lph": 2800,
        "ideal_lph": 3200,
        "current_sku": "ENG-10W40-4",
    },
    {
        "id": "L-20",
        "name": "خط سطلی ۲۰ لیتری",
        "site": "الگوی بسته‌بندی ۱ تا ۲۰۸ لیتر",
        "rate_lph": 2200,
        "ideal_lph": 2500,
        "current_sku": "HYD-46-20",
    },
    {
        "id": "L-DR",
        "name": "خط بشکه ۲۰۸ لیتری",
        "site": "الگوی بارگیری بشکه",
        "rate_lph": 4500,
        "ideal_lph": 5000,
        "current_sku": "TURB-46-208",
    },
    {
        "id": "L-BK",
        "name": "خط بارگیری بالک",
        "site": "الگوی بارگیری بالک",
        "rate_lph": 8000,
        "ideal_lph": 9000,
        "current_sku": "HYD-68-BK",
    },
]

# color: 1 lightest, 5 darkest. Wash when a lighter product follows a darker one.
# cover_weeks: finished-goods cover used to set opening stock from recent demand.
# due_day: customer promise, in productive days from the plan start (1 = end of day 1).
SKUS = [
    {
        "id": "ENG-10W40-1",
        "name": "روغن موتور بنزینی 10W-40، ظرف ۱ لیتر",
        "family": "engine_gas",
        "color": 2,
        "pack": "1L",
        "line": "L-SM",
        "weekly_mean": 52000,
        "cover_weeks": 0.55,
        "due_day": 4,
        "channels": {"retail": 0.50, "workshop": 0.32, "industrial": 0.03, "export": 0.15},
        "bom": {"SN150": 0.52, "SN500": 0.38, "VII": 0.045, "ZDDP": 0.012, "DET": 0.018, "PPD": 0.004, "AFOAM": 0.0004, "DYE": 0.0002},
    },
    {
        "id": "ENG-10W40-4",
        "name": "روغن موتور بنزینی 10W-40، ظرف ۴ لیتر",
        "family": "engine_gas",
        "color": 2,
        "pack": "4L",
        "line": "L-SM",
        "weekly_mean": 96000,
        "cover_weeks": 0.40,
        "due_day": 2,
        "channels": {"retail": 0.42, "workshop": 0.38, "industrial": 0.05, "export": 0.15},
        "bom": {"SN150": 0.52, "SN500": 0.38, "VII": 0.045, "ZDDP": 0.012, "DET": 0.018, "PPD": 0.004, "AFOAM": 0.0004, "DYE": 0.0002},
    },
    {
        "id": "ENG-20W50-4",
        "name": "روغن موتور بنزینی 20W-50، ظرف ۴ لیتر",
        "family": "engine_gas",
        "color": 3,
        "pack": "4L",
        "line": "L-SM",
        "weekly_mean": 38000,
        "cover_weeks": 9.5,
        "due_day": 6,
        "channels": {"retail": 0.55, "workshop": 0.30, "industrial": 0.05, "export": 0.10},
        "bom": {"SN500": 0.62, "BS": 0.28, "VII": 0.030, "ZDDP": 0.014, "DET": 0.020, "PPD": 0.003, "AFOAM": 0.0004},
    },
    {
        "id": "DSL-15W40-4",
        "name": "روغن موتور دیزلی 15W-40، ظرف ۴ لیتر",
        "family": "engine_diesel",
        "color": 4,
        "pack": "4L",
        "line": "L-SM",
        "weekly_mean": 44000,
        "cover_weeks": 0.35,
        "due_day": 3,
        "channels": {"retail": 0.22, "workshop": 0.48, "industrial": 0.15, "export": 0.15},
        "bom": {"SN500": 0.48, "BS": 0.40, "VII": 0.028, "ZDDP": 0.016, "DET": 0.030, "PPD": 0.004, "AFOAM": 0.0005},
    },
    {
        "id": "DSL-15W40-20",
        "name": "روغن موتور دیزلی 15W-40، سطلی ۲۰ لیتر",
        "family": "engine_diesel",
        "color": 4,
        "pack": "20L",
        "line": "L-20",
        "weekly_mean": 61000,
        "cover_weeks": 0.45,
        "due_day": 3,
        "channels": {"retail": 0.10, "workshop": 0.35, "industrial": 0.40, "export": 0.15},
        "bom": {"SN500": 0.48, "BS": 0.40, "VII": 0.028, "ZDDP": 0.016, "DET": 0.030, "PPD": 0.004, "AFOAM": 0.0005},
    },
    {
        "id": "DSL-20W50-20",
        "name": "روغن موتور دیزلی 20W-50، سطلی ۲۰ لیتر",
        "family": "engine_diesel",
        "color": 4,
        "pack": "20L",
        "line": "L-20",
        "weekly_mean": 27000,
        "cover_weeks": 0.70,
        "due_day": 5,
        "channels": {"retail": 0.12, "workshop": 0.40, "industrial": 0.33, "export": 0.15},
        "bom": {"SN500": 0.40, "BS": 0.48, "VII": 0.022, "ZDDP": 0.016, "DET": 0.028, "PPD": 0.003},
    },
    {
        "id": "GEAR-85W140-4",
        "name": "روغن دنده 85W-140، ظرف ۴ لیتر",
        "family": "gear",
        "color": 5,
        "pack": "4L",
        "line": "L-SM",
        "weekly_mean": 9000,
        "cover_weeks": 0.80,
        "due_day": 5,
        "channels": {"retail": 0.28, "workshop": 0.47, "industrial": 0.10, "export": 0.15},
        "bom": {"BS": 0.72, "SN500": 0.22, "ZDDP": 0.020, "AFOAM": 0.0006},
    },
    {
        "id": "GEAR-85W140-20",
        "name": "روغن دنده 85W-140، سطلی ۲۰ لیتر",
        "family": "gear",
        "color": 5,
        "pack": "20L",
        "line": "L-20",
        "weekly_mean": 16000,
        "cover_weeks": 0.90,
        "due_day": 4,
        "channels": {"retail": 0.08, "workshop": 0.22, "industrial": 0.50, "export": 0.20},
        "bom": {"BS": 0.72, "SN500": 0.22, "ZDDP": 0.020, "AFOAM": 0.0006},
    },
    {
        "id": "HYD-46-20",
        "name": "روغن هیدرولیک 46، سطلی ۲۰ لیتر",
        "family": "hydraulic",
        "color": 1,
        "pack": "20L",
        "line": "L-20",
        "weekly_mean": 24000,
        "cover_weeks": 0.50,
        "due_day": 2,
        "channels": {"retail": 0.10, "workshop": 0.08, "industrial": 0.72, "export": 0.10},
        "bom": {"SN500": 0.97, "ZDDP": 0.008, "PPD": 0.004, "AFOAM": 0.001},
    },
    {
        "id": "HYD-68-208",
        "name": "روغن هیدرولیک 68، بشکه ۲۰۸ لیتر",
        "family": "hydraulic",
        "color": 1,
        "pack": "208L",
        "line": "L-DR",
        "weekly_mean": 42000,
        "cover_weeks": 0.60,
        "due_day": 4,
        "channels": {"retail": 0.04, "workshop": 0.06, "industrial": 0.75, "export": 0.15},
        "bom": {"SN500": 0.97, "ZDDP": 0.008, "PPD": 0.004, "AFOAM": 0.001},
    },
    {
        "id": "HYD-68-BK",
        "name": "روغن هیدرولیک 68، بالک",
        "family": "hydraulic",
        "color": 1,
        "pack": "bulk",
        "line": "L-BK",
        "weekly_mean": 78000,
        "cover_weeks": 0.35,
        "due_day": 3,
        "channels": {"retail": 0.0, "workshop": 0.0, "industrial": 0.85, "export": 0.15},
        "bom": {"SN500": 0.97, "ZDDP": 0.008, "PPD": 0.004, "AFOAM": 0.001},
    },
    {
        "id": "IND-CIRC-208",
        "name": "روغن گردشی صنعتی، بشکه ۲۰۸ لیتر",
        "family": "industrial",
        "color": 2,
        "pack": "208L",
        "line": "L-DR",
        "weekly_mean": 26000,
        "cover_weeks": 1.1,
        "due_day": 6,
        "channels": {"retail": 0.0, "workshop": 0.0, "industrial": 0.90, "export": 0.10},
        "bom": {"SN500": 0.84, "BS": 0.14, "AFOAM": 0.001, "ZDDP": 0.004},
    },
    {
        "id": "TURB-46-208",
        "name": "روغن توربین 46، بشکه ۲۰۸ لیتر",
        "family": "industrial",
        "color": 1,
        "pack": "208L",
        "line": "L-DR",
        "weekly_mean": 14000,
        "cover_weeks": 0.75,
        "due_day": 5,
        "channels": {"retail": 0.0, "workshop": 0.0, "industrial": 0.95, "export": 0.05},
        "bom": {"SN500": 0.99, "AFOAM": 0.0012},
    },
    {
        "id": "COMP-100-208",
        "name": "روغن کمپرسور 100، بشکه ۲۰۸ لیتر",
        "family": "industrial",
        "color": 3,
        "pack": "208L",
        "line": "L-DR",
        "weekly_mean": 11000,
        "cover_weeks": 8.0,
        "due_day": 7,
        "channels": {"retail": 0.0, "workshop": 0.0, "industrial": 0.88, "export": 0.12},
        "bom": {"SN500": 0.68, "BS": 0.30, "ZDDP": 0.006, "AFOAM": 0.0008},
    },
    {
        "id": "AF-1",
        "name": "ضد یخ، ظرف ۱ لیتر",
        "family": "coolant",
        "color": 1,
        "pack": "1L",
        "line": "L-SM",
        "weekly_mean": 26000,
        "cover_weeks": 0.45,
        "due_day": 6,
        "channels": {"retail": 0.62, "workshop": 0.28, "industrial": 0.05, "export": 0.05},
        "bom": {"COOL": 0.48},
    },
    {
        "id": "AF-4",
        "name": "ضد یخ، ظرف ۴ لیتر",
        "family": "coolant",
        "color": 1,
        "pack": "4L",
        "line": "L-SM",
        "weekly_mean": 34000,
        "cover_weeks": 0.25,
        "due_day": 1,
        "channels": {"retail": 0.48, "workshop": 0.40, "industrial": 0.07, "export": 0.05},
        "bom": {"COOL": 0.48},
    },
]

MATERIALS = [
    {"id": "SN150", "name": "روغن پایه SN150", "unit": "لیتر", "lead_weeks": 2.0, "value": 1.0, "cover_weeks": 3.5, "kind": "base"},
    {"id": "SN500", "name": "روغن پایه SN500", "unit": "لیتر", "lead_weeks": 2.0, "value": 1.05, "cover_weeks": 4.0, "kind": "base"},
    {"id": "BS", "name": "برایت‌استاک", "unit": "لیتر", "lead_weeks": 3.0, "value": 1.45, "cover_weeks": 5.0, "kind": "base"},
    {"id": "VII", "name": "بهبوددهنده شاخص گرانروی", "unit": "کیلوگرم", "lead_weeks": 4.0, "value": 8.0, "cover_weeks": 2.4, "kind": "additive"},
    {"id": "ZDDP", "name": "افزودنی ضدسایش ZDDP", "unit": "کیلوگرم", "lead_weeks": 3.5, "value": 11.0, "cover_weeks": 2.6, "kind": "additive"},
    {"id": "DET", "name": "پاک‌کننده فلزی", "unit": "کیلوگرم", "lead_weeks": 4.0, "value": 9.0, "cover_weeks": 2.2, "kind": "additive"},
    {"id": "PPD", "name": "پایین‌آورنده نقطه ریزش", "unit": "کیلوگرم", "lead_weeks": 4.0, "value": 10.0, "cover_weeks": 3.0, "kind": "additive"},
    {"id": "AFOAM", "name": "ضد کف", "unit": "کیلوگرم", "lead_weeks": 3.0, "value": 14.0, "cover_weeks": 4.0, "kind": "additive"},
    {"id": "DYE", "name": "رنگ", "unit": "کیلوگرم", "lead_weeks": 3.0, "value": 16.0, "cover_weeks": 6.0, "kind": "additive"},
    {"id": "COOL", "name": "بسته ضدیخ", "unit": "کیلوگرم", "lead_weeks": 3.0, "value": 4.5, "cover_weeks": 2.2, "kind": "additive"},
]

FAMILY_NAME = {
    "engine_gas": "موتور بنزینی",
    "engine_diesel": "موتور دیزلی",
    "gear": "دنده",
    "hydraulic": "هیدرولیک",
    "industrial": "صنعتی",
    "coolant": "ضد یخ",
}

SOURCES = [
    {
        "id": "letter",
        "title": "نامه اعلام آمادگی پتروپالاتوس به مدیرعامل نفت ایرانول",
        "note": "چهار ماژول پیش‌بینی تقاضا، ترتیب پرکن، موجودی روغن پایه و افزودنی، و پایش اثربخشی خط",
    },
    {
        "id": "tehran-blend",
        "title": "پالایشگاه روغن‌سازی تهران، واحد بلندینگ",
        "url": "https://www.iranol.ir/fa/page/RefineryTehran.html",
        "note": "اختلاط افزودنی با روغن پایه؛ تولید برایت‌استاک در همین پالایشگاه",
    },
    {
        "id": "rey-fill",
        "title": "مجتمع ظرف‌سازی و بسته‌بندی",
        "url": "https://www.iranol.ir/fa/page/containerproductioncomplex.html",
        "note": "پرکن اتوماتیک ظروف ۱ تا ۴ لیتر و بسته‌بندی ضدیخ",
    },
    {
        "id": "resco",
        "title": "الگوی عمومی کارخانه بسته‌بندی گروه",
        "url": "https://www.resco.ir/fa/about.html",
        "note": "خطوط ۱ تا ۲۰۸ لیتر، بارگیری بالک، ذخیره مواد اولیه و تولید گریس؛ فقط برای شکل محیط مرتبط",
    },
    {
        "id": "eia",
        "title": "EIA محصول عرضه‌شده روانکار آمریکا",
        "url": "https://www.eia.gov/dnav/pet/pet_cons_psup_dc_nus_mbbl_m.htm",
        "note": "سری ماهانه MLUUPUS1، هزار بشکه، برای سنجش مدل پیش‌بینی روی داده واقعی",
    },
]


def sku_map() -> dict:
    return {s["id"]: s for s in SKUS}


def line_map() -> dict:
    return {ln["id"]: ln for ln in LINES}


def material_map() -> dict:
    return {m["id"]: m for m in MATERIALS}
