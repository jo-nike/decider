"""G26 everyday_rules: reading everyday rules (parking signs, timetables, store hours, food dates, recipes).

A world is one of five sub-types (``kind``): a Montréal-style multi-panel parking sign, a suburban
bus timetable with weekday/Saturday/Sunday service, store hours with Québec statutory holidays,
best-before versus expiry dates in a fridge, or a recipe scaled to a number of servings. The gold
is computed from the encoded rules alone. The full specification is
``specs/families/everyday_rules.md``.

Labels are fixed before the scenario is built: the sub-type comes from a balanced slot, and inside
each sub-type the noul truth, the choice gold's rank in Clef's sorted option order and the
control/trap pattern each come from their own balanced slot over the sub-type's own index. The
builder then constructs a scenario for those labels and retries only random surface details until
``solve`` and the trap readers agree with them.
"""

from __future__ import annotations

import datetime as dt
import random
from typing import Any

from s1bench.gens.base import FamilySpec, Generator, Rendered, balanced_slot
from s1bench.schema import Answer, Format, Regime

KINDS = ("parking", "transit", "store", "food", "recipe")
TRAPS = (
    "permissive_panel_under_restrictive",
    "seasonal_range",
    "holiday_hours",
    "best_before_not_safety",
    "recipe_not_scaled",
)
TRAP_OF_KIND = {
    "transit": "holiday_hours",
    "store": "holiday_hours",
    "food": "best_before_not_safety",
    "recipe": "recipe_not_scaled",
}
RANK_STRATA = 12

WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
WD_SHORT = ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN")
WD_FR = ("LUNDI", "MARDI", "MERCREDI", "JEUDI", "VENDREDI", "SAMEDI", "DIMANCHE")
MONTHS = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)
MONTHS_FR = (
    "janvier",
    "février",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "août",
    "septembre",
    "octobre",
    "novembre",
    "décembre",
)
MON_SHORT = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")

# --------------------------------------------------------------------------------------------
# Time and date helpers
# --------------------------------------------------------------------------------------------


def _mins(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def _hhmm(m: int) -> str:
    return f"{m // 60:02d}:{m % 60:02d}"


def _date(iso: str) -> dt.date:
    return dt.date.fromisoformat(iso)


def _weekday(iso: str) -> int:
    return _date(iso).weekday()


def _in_season(season: dict[str, str] | None, iso: str) -> bool:
    if season is None:
        return True
    md, lo, hi = iso[5:], season["from"], season["to"]
    return lo <= md <= hi if lo <= hi else (md >= lo or md <= hi)


def _easter(year: int) -> dt.date:
    """Gregorian Easter Sunday (anonymous algorithm)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    ell = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * ell) // 451
    month, day = divmod(h + ell - 7 * m + 114, 31)
    return dt.date(year, month, day + 1)


def _nth_monday(year: int, month: int, n: int) -> dt.date:
    d = dt.date(year, month, 1)
    d += dt.timedelta(days=(7 - d.weekday()) % 7)
    return d + dt.timedelta(weeks=n - 1)


def _holidays(year: int) -> list[dict[str, str]]:
    """Québec statutory holidays for ``year`` with a rule text for stress renderings."""
    may24 = dt.date(year, 5, 24)
    patriotes = may24 - dt.timedelta(days=may24.weekday())
    good_friday = _easter(year) - dt.timedelta(days=2)
    rows = [
        ("New Year's Day", dt.date(year, 1, 1), "January 1"),
        (
            "Good Friday",
            good_friday,
            f"{MONTHS[good_friday.month - 1]} {good_friday.day} this year",
        ),
        ("Journée nationale des patriotes", patriotes, "the last Monday before May 25"),
        ("Fête nationale du Québec", dt.date(year, 6, 24), "June 24"),
        ("Canada Day", dt.date(year, 7, 1), "July 1"),
        ("Labour Day", _nth_monday(year, 9, 1), "the first Monday of September"),
        ("Thanksgiving", _nth_monday(year, 10, 2), "the second Monday of October"),
        ("Christmas Day", dt.date(year, 12, 25), "December 25"),
    ]
    return [{"date": d.isoformat(), "name": name, "rule": rule} for name, d, rule in rows]


def _holiday_name(world: dict[str, Any], iso: str) -> str | None:
    for h in world.get("holidays", []):
        if h["date"] == iso:
            return h["name"]
    return None


def _long_date(iso: str) -> str:
    d = _date(iso)
    return f"{WEEKDAYS[d.weekday()]}, {MONTHS[d.month - 1]} {d.day}, {d.year}"


def _raw_date(iso: str, style: int) -> str:
    d = _date(iso)
    if style == 1:
        return f"{d.day} {MONTHS[d.month - 1]} {d.year}"
    if style == 2:
        return f"{MONTHS[d.month - 1]} {d.day}, {d.year}"
    if style == 3:
        return f"{d.day} {MONTHS_FR[d.month - 1]} {d.year}"
    return iso


def _raw_time(m: int, style: int) -> str:
    if style == 1:
        h = m // 60
        suffix = "a.m." if h < 12 else "p.m."
        h12 = h % 12 or 12
        return f"{h12}:{m % 60:02d} {suffix}"
    if style == 2:
        return f"{m // 60} h {m % 60:02d}" if m % 60 else f"{m // 60} h"
    return _hhmm(m)


def _dur(minutes: int) -> str:
    h, m = divmod(minutes, 60)
    if h and m:
        return f"{h} h {m:02d}"
    if h:
        return f"{h} h"
    return f"{m} min"


def _md_text(md: str, fr: bool = False) -> str:
    month, day = int(md[:2]), int(md[3:])
    if fr:
        return f"{day} {MONTHS_FR[month - 1]}"
    return f"{MONTHS[month - 1]} {day}"


def _days_text(days: list[int], style: int) -> str:
    names = WD_FR if style == 2 else WD_SHORT
    if days == list(range(7)):
        return "TOUS LES JOURS" if style == 2 else "EVERY DAY"
    if len(days) > 2 and days == list(range(days[0], days[-1] + 1)):
        joiner = " AU " if style == 2 else " TO " if style == 1 else "-"
        return f"{names[days[0]]}{joiner}{names[days[-1]]}"
    return " & ".join(names[d] for d in days)


# --------------------------------------------------------------------------------------------
# Semantics (shared by solve and the naive trap readers)
# --------------------------------------------------------------------------------------------


def _panel_minutes(panel: dict[str, Any], world: dict[str, Any], ignore_season: bool = False) -> int:
    """Minutes of the stay during which the panel is in force (brute force, minute by minute)."""
    data, date = world["data"], world["date"]
    if _weekday(date) not in panel["days"]:
        return 0
    if not ignore_season and not _in_season(panel["season"], date):
        return 0
    start, end = _mins(panel["start"]), _mins(panel["end"])
    arrive = _mins(data["time"])
    return sum(1 for m in range(arrive, arrive + data["stay_min"]) if start <= m < end)


def _prohibits(panel: dict[str, Any], world: dict[str, Any], n: int) -> bool:
    if n == 0:
        return False
    kind = panel["kind"]
    if kind in ("no_stopping", "no_parking"):
        return True
    if kind == "snow_removal":
        return bool(world["data"]["snow_operation"])
    if kind == "permit_only":
        return world["data"]["permit_zone"] != panel["zone"]
    if kind == "time_limit":
        return n > panel["max_min"]
    raise ValueError(kind)


def _park(world: dict[str, Any], ignore_season: bool = False) -> bool:
    return not any(
        _prohibits(p, world, _panel_minutes(p, world, ignore_season)) for p in world["data"]["panels"]
    )


def _park_permissive_reader(world: dict[str, Any]) -> bool:
    """A reader who lets a satisfied permissive panel override any restriction listed above it."""
    panels = world["data"]["panels"]
    restrictive = []
    satisfied = []
    for i, p in enumerate(panels):
        n = _panel_minutes(p, world)
        if n == 0:
            continue
        if p["kind"] != "time_limit" and _prohibits(p, world, n):
            restrictive.append(i)
        elif p["kind"] in ("time_limit", "permit_only") and not _prohibits(p, world, n):
            satisfied.append(i)
    if any(j > i for i in restrictive for j in satisfied):
        return True
    return _park(world)


def _service(world: dict[str, Any], ignore_holidays: bool = False) -> str:
    if not ignore_holidays and _holiday_name(world, world["date"]) is not None:
        return "sunday"
    wd = _weekday(world["date"])
    return "weekday" if wd < 5 else "saturday" if wd == 5 else "sunday"


def _option_for_run(world: dict[str, Any], run: int | None) -> str:
    for oid, value in world["data"]["options"].items():
        if value == run:
            return oid
    raise ValueError(f"run {run} is not listed as an option")


def _best_run(world: dict[str, Any], service: str) -> int | None:
    deadline = _mins(world["data"]["deadline"])
    feasible = [
        r for r in world["data"]["schedules"][service] if _mins(r["depart"]) + r["travel_min"] <= deadline
    ]
    if not feasible:
        return None
    return max(feasible, key=lambda r: (_mins(r["depart"]), -r["run"]))["run"]


def _late(world: dict[str, Any], service: str) -> bool:
    q = _mins(world["data"]["query_time"])
    return any(_mins(r["depart"]) >= q for r in world["data"]["schedules"][service])


def _store_hours(
    store: dict[str, Any], world: dict[str, Any], ignore_holidays: bool = False
) -> list[str] | None:
    if not ignore_holidays and _holiday_name(world, world["date"]) is not None:
        return store["holiday"]
    return store["week"][_weekday(world["date"])]


def _is_open(store: dict[str, Any], world: dict[str, Any], t: str, ignore_holidays: bool = False) -> bool:
    hours = _store_hours(store, world, ignore_holidays)
    return hours is not None and _mins(hours[0]) <= _mins(t) < _mins(hours[1])


def _open_set(world: dict[str, Any], ignore_holidays: bool = False) -> list[str]:
    t = world["data"]["time"]
    return sorted(s["id"] for s in world["data"]["stores"] if _is_open(s, world, t, ignore_holidays))


def _food_ok(item: dict[str, Any], day: str, naive: bool = False) -> bool:
    d = _date(day)
    hard = item["label"] == "expiry" or naive
    if hard and d > _date(item["date"]):
        return False
    if item["opened"] is not None:
        return (d - _date(item["opened"])).days <= item["open_days"]
    if item["label"] == "best_before" and not naive:
        return d <= _date(item["date"]) + dt.timedelta(days=item["grace_days"])
    return True


def _toss_set(world: dict[str, Any], naive: bool = False) -> list[str]:
    return sorted(i["id"] for i in world["data"]["items"] if not _food_ok(i, world["date"], naive))


def _enough(ing: dict[str, Any], base: int, servings: int, naive: bool = False) -> bool:
    if naive:
        return ing["pantry"] >= ing["amount"]
    return ing["pantry"] * base >= ing["amount"] * servings


def _short_set(world: dict[str, Any], naive: bool = False) -> list[str]:
    data = world["data"]
    return sorted(
        i["id"]
        for i in data["ingredients"]
        if not _enough(i, data["base_servings"], data["target_servings"], naive)
    )


def _pick(ids: list[str], none_id: str) -> str:
    return ids[0] if ids else none_id


def _solve(world: dict[str, Any]) -> dict[str, Answer]:
    kind, data = world["kind"], world["data"]
    if kind == "parking":
        return {"park": _park(world)}
    if kind == "transit":
        service = _service(world)
        return {"trip": _option_for_run(world, _best_run(world, service)), "late": _late(world, service)}
    if kind == "store":
        ask = next(s for s in data["stores"] if s["id"] == data["ask_store"])
        return {
            "store": _pick(_open_set(world), data["none_id"]),
            "open": _is_open(ask, world, data["ask_time"]),
        }
    if kind == "food":
        item = next(i for i in data["items"] if i["id"] == data["ask_item"])
        return {"toss": _pick(_toss_set(world), data["none_id"]), "ok": _food_ok(item, data["ask_date"])}
    if kind == "recipe":
        ing = next(i for i in data["ingredients"] if i["id"] == data["ask_ingredient"])
        return {
            "short": _pick(_short_set(world), data["none_id"]),
            "enough": _enough(ing, data["base_servings"], data["ask_servings"]),
        }
    raise ValueError(kind)


def _fired(world: dict[str, Any]) -> list[str]:
    """Traps whose naive reader gets at least one answer wrong."""
    kind, data = world["kind"], world["data"]
    fired: list[str] = []
    if kind == "parking":
        gold = _park(world)
        if _park_permissive_reader(world) != gold:
            fired.append("permissive_panel_under_restrictive")
        if _park(world, ignore_season=True) != gold:
            fired.append("seasonal_range")
    elif kind == "transit":
        real, naive = _service(world), _service(world, ignore_holidays=True)
        if _best_run(world, real) != _best_run(world, naive) or _late(world, real) != _late(world, naive):
            fired.append("holiday_hours")
    elif kind == "store":
        ask = next(s for s in data["stores"] if s["id"] == data["ask_store"])
        if _open_set(world) != _open_set(world, True) or _is_open(ask, world, data["ask_time"]) != _is_open(
            ask, world, data["ask_time"], True
        ):
            fired.append("holiday_hours")
    elif kind == "food":
        item = next(i for i in data["items"] if i["id"] == data["ask_item"])
        if _toss_set(world) != _toss_set(world, True) or _food_ok(item, data["ask_date"]) != _food_ok(
            item, data["ask_date"], True
        ):
            fired.append("best_before_not_safety")
    elif kind == "recipe":
        ing = next(i for i in data["ingredients"] if i["id"] == data["ask_ingredient"])
        b, s = data["base_servings"], data["ask_servings"]
        if _short_set(world) != _short_set(world, True) or _enough(ing, b, s) != _enough(ing, b, s, True):
            fired.append("recipe_not_scaled")
    return fired


def _single_answer(world: dict[str, Any]) -> bool:
    """At most one option qualifies for the choice question (the spec's tie-break never decides)."""
    kind = world["kind"]
    if kind == "store":
        return len(_open_set(world)) <= 1
    if kind == "food":
        return len(_toss_set(world)) <= 1
    if kind == "recipe":
        return len(_short_set(world)) <= 1
    return True


def _shape(world: dict[str, Any]) -> list[str]:
    """The trap a control imitates, as ``shape:<trap>`` tags."""
    kind, data = world["kind"], world["data"]
    tags: list[str] = []
    if kind == "parking":
        if any(p["season"] is not None for p in data["panels"]):
            tags.append("shape:seasonal_range")
        if len(data["panels"]) > 1 and any(
            p["kind"] in ("time_limit", "permit_only") for p in data["panels"]
        ):
            tags.append("shape:permissive_panel_under_restrictive")
    elif kind in ("transit", "store"):
        if _holiday_name(world, world["date"]) is not None:
            tags.append("shape:holiday_hours")
    elif kind == "food":
        if any(i["label"] == "best_before" for i in data["items"]):
            tags.append("shape:best_before_not_safety")
    elif kind == "recipe" and data["target_servings"] != data["base_servings"]:
        tags.append("shape:recipe_not_scaled")
    return tags


# --------------------------------------------------------------------------------------------
# Vocabulary (rendering only; solve never reads names)
# --------------------------------------------------------------------------------------------

STREETS = (
    "rue Saint-Viateur",
    "avenue des Érables",
    "rue Beaubien Est",
    "rue Fleury Ouest",
    "avenue du Mont-Royal",
    "rue de la Visitation",
    "rue Masson",
    "boulevard Gouin",
    "rue Wellington",
    "avenue Laurier Ouest",
    "rue Ontario Est",
    "rue de Castelnau",
)
NEIGHBOURHOODS = (
    "Rosemont",
    "Villeray",
    "Verdun",
    "Plateau",
    "Ahuntsic",
    "Hochelaga",
    "Outremont",
    "Mile-End",
)
CARRIERS = (
    "Autobus Rive-Boisée",
    "Transport Val-Laurentin",
    "Réseau Bas-Richelieu",
    "Navette des Deux-Lacs",
    "Autocars Mont-Sauvage",
)
STOPS = (
    ("Terminus Sainte-Odile", "Gare Belvédère"),
    ("Station Pointe-aux-Hérons", "Carrefour Lac-Brûlé"),
    ("Parc-o-bus Saint-Amable-Nord", "Station Longueuil-Centre"),
    ("Arrêt Chemin du Golf", "Cégep de Val-Laurentin"),
    ("Terminus Les Cèdres", "Métro Radisson-Est"),
    ("Arrêt Place Riviera", "Hôpital du Haut-Fleuve"),
)
TOWNS = (
    "Saint-Aubin-des-Rapides",
    "Lac-aux-Hérons",
    "Val-des-Cèdres",
    "Sainte-Odile-du-Fleuve",
    "Mont-Valin",
)

# (id, name, template)
STORES = (
    ("epicerie_lafleur", "Épicerie Lafleur", "grocery"),
    ("marche_beausoleil", "Marché Beausoleil", "grocery"),
    ("pharmacie_belanger", "Pharmacie Bélanger", "pharmacy"),
    ("pharmacie_desrives", "Pharmacie des Rives", "pharmacy"),
    ("depanneur_chez_ti_paul", "Dépanneur chez Ti-Paul", "depanneur"),
    ("depanneur_du_coin", "Dépanneur du Coin", "depanneur"),
    ("quincaillerie_gagne", "Quincaillerie Gagné", "hardware"),
    ("cellier_saint_denis", "Cellier Saint-Denis", "wine"),
    ("boulangerie_maltais", "Boulangerie Maltais", "bakery"),
    ("fruiterie_sous_bois", "Fruiterie Sous-Bois", "grocery"),
    ("librairie_vent_d_ouest", "Librairie Vent d'Ouest", "hardware"),
    ("tabagie_rimouski", "Tabagie Rimouski", "depanneur"),
)
STORE_TEMPLATES: dict[str, dict[str, Any]] = {
    "grocery": {
        "wk": (480, 1320),
        "sat": (480, 1260),
        "sun": (480, 1200),
        "hol": [None, (540, 1020), (480, 1200)],
    },
    "pharmacy": {
        "wk": (480, 1320),
        "sat": (540, 1260),
        "sun": (540, 1260),
        "hol": [(600, 1080), None, (600, 1200)],
    },
    "depanneur": {
        "wk": (420, 1380),
        "sat": (420, 1380),
        "sun": (480, 1380),
        "hol": [(480, 1320), (540, 1260)],
    },
    "hardware": {"wk": (480, 1260), "sat": (480, 1020), "sun": (540, 1020), "hol": [None, (600, 960)]},
    "wine": {"wk": (600, 1260), "sat": (600, 1080), "sun": (720, 1020), "hol": [None, (720, 1020)]},
    "bakery": {"wk": (420, 1080), "sat": (420, 1020), "sun": (420, 900), "hol": [None, (480, 780)]},
}

# (id, name, label, grace_days, open_days)
FOODS = (
    ("yogurt", "plain yogurt (750 g tub)", "best_before", 7, 5),
    ("milk", "2% milk (2 L carton)", "best_before", 5, 4),
    ("eggs", "large eggs (dozen)", "best_before", 14, 14),
    ("hummus", "hummus (227 g)", "best_before", 3, 5),
    ("cheddar", "aged cheddar block", "best_before", 21, 21),
    ("cream", "15% cooking cream", "best_before", 3, 3),
    ("tortillas", "flour tortillas", "best_before", 10, 7),
    ("ham", "sliced smoked ham", "best_before", 2, 3),
    ("formula", "infant formula (ready-to-feed)", "expiry", 0, 2),
    ("babyfood", "baby food purée jars", "expiry", 0, 2),
    ("supplement", "liquid nutrition supplement", "expiry", 0, 3),
    ("probiotic", "probiotic drink", "expiry", 0, 4),
)
FOOD_IDS_ALT = {
    "yogurt": "tub",
    "milk": "carton",
    "eggs": "dozen",
    "hummus": "dip",
    "cheddar": "block",
    "cream": "creme",
    "tortillas": "wraps",
    "ham": "deli",
    "formula": "bottle",
    "babyfood": "jars",
    "supplement": "shake",
    "probiotic": "kefir",
}

# (id, name, unit, per-serving amount choices, package sizes)
INGREDIENTS = (
    ("flour", "all-purpose flour", "g", (40, 50, 60, 75), (1000, 2500, 500)),
    ("sugar", "white sugar", "g", (15, 20, 25, 30), (1000, 2000)),
    ("butter", "unsalted butter", "g", (15, 20, 25, 30), (454, 250)),
    ("milk", "milk", "ml", (50, 60, 75, 100), (1000, 2000, 500)),
    ("eggs", "eggs", "each", (1,), (12, 6)),
    ("oats", "rolled oats", "g", (30, 40, 50), (1000, 750)),
    ("rice", "arborio rice", "g", (70, 80, 90), (900, 500)),
    ("stock", "chicken stock", "ml", (150, 200, 250), (900, 500)),
    ("cheese", "grated parmesan", "g", (10, 15, 20), (200, 125)),
    ("cream", "35% cream", "ml", (30, 40, 50), (473, 237)),
    ("lentils", "red lentils", "g", (50, 60, 75), (900, 450)),
    ("tomatoes", "crushed tomatoes", "ml", (100, 125, 150), (796, 540)),
)
DISHES = {
    "pouding chômeur": ("flour", "sugar", "butter", "milk", "eggs", "cream"),
    "risotto aux champignons": ("rice", "stock", "cheese", "butter", "cream"),
    "soupe aux lentilles": ("lentils", "tomatoes", "stock", "cream", "butter"),
    "crêpes de la cabane": ("flour", "milk", "eggs", "sugar", "butter"),
    "galettes à l'avoine": ("oats", "flour", "sugar", "butter", "eggs"),
    "riz au lait": ("rice", "milk", "sugar", "cream", "butter", "eggs"),
    "muffins aux bleuets": ("flour", "sugar", "butter", "milk", "eggs", "oats"),
    "chaudrée de légumes": ("stock", "milk", "cream", "butter", "flour", "tomatoes"),
}

# Parking vocabulary
BANDS = (
    (420, 540),
    (420, 1140),
    (480, 1080),
    (540, 1020),
    (540, 1080),
    (540, 1260),
    (540, 1380),
    (480, 720),
    (720, 840),
    (780, 960),
    (900, 1080),
    (960, 1080),
    (960, 1140),
    (1080, 1380),
    (0, 1440),
    (420, 600),
    (480, 570),
    (570, 630),
    (660, 780),
    (1140, 1380),
    (360, 540),
)
DAY_SETS = (
    [0, 1, 2, 3, 4],
    [0, 1, 2, 3, 4, 5],
    list(range(7)),
    [5, 6],
    [0],
    [1],
    [2],
    [3],
    [4],
    [1, 3],
    [0, 2],
)
SEASONS = (
    {"from": "04-01", "to": "12-01"},
    {"from": "12-01", "to": "04-01"},
    {"from": "11-15", "to": "04-01"},
    {"from": "04-15", "to": "11-15"},
    {"from": "05-01", "to": "10-31"},
)
STAYS = (15, 20, 30, 45, 60, 75, 90, 120, 150, 180, 240)
LIMITS = (15, 30, 60, 90, 120, 180)

# --------------------------------------------------------------------------------------------
# Construction
# --------------------------------------------------------------------------------------------


class _Retry(Exception):
    """The random draw cannot satisfy the requested labels; the caller draws again."""


def _random_date(rng: random.Random) -> str:
    return (dt.date(2026, 1, 1) + dt.timedelta(days=rng.randint(0, 729))).isoformat()


def _rank_target(name: str, local: int, kind: str, rng: random.Random, k: int) -> int:
    u = (balanced_slot(name, local, RANK_STRATA, salt=f"rank:{kind}") + rng.random()) / RANK_STRATA
    return min(k - 1, int(u * k))


class EverydayRulesGenerator(Generator):
    spec = FamilySpec(
        code="G26",
        name="everyday_rules",
        version=1,
        domain="everyday",
        title="Everyday rule reading: parking signs, timetables, store hours, food dates, recipes",
        skills=("rule_reading", "everyday_reasoning"),
        default_count=225,
    )

    # ---- sampling -----------------------------------------------------------------------

    def sample_world(self, rng: random.Random, index: int) -> dict[str, Any]:
        name = self.spec.name
        kind = KINDS[balanced_slot(name, index, len(KINDS), salt="kind")]
        local = index // len(KINDS)  # each block of 5 indices holds every kind once
        truth = balanced_slot(name, local, 2, salt=f"truth:{kind}") == 0
        control = balanced_slot(name, local, 5, salt=f"pattern:{kind}") < 2
        build = getattr(self, f"_build_{kind}")
        for _ in range(2000):
            try:
                world = build(rng, name, local, truth, control)
            except _Retry:
                continue
            gold = _solve(world)
            fired = _fired(world)
            noul_q = {
                "parking": "park",
                "transit": "late",
                "store": "open",
                "food": "ok",
                "recipe": "enough",
            }[kind]
            if gold[noul_q] is not truth:
                continue
            if control == bool(fired):
                continue
            if not _single_answer(world):
                continue
            if world.get("_target") is not None:
                choice_q = {"transit": "trip", "store": "store", "food": "toss", "recipe": "short"}[kind]
                if gold[choice_q] != world["_target"]:
                    continue
            world.pop("_target", None)
            world["surface"] = {"seed": rng.randrange(10**9)}
            return world
        raise RuntimeError(f"everyday_rules: could not build world {index} ({kind})")

    # parking ------------------------------------------------------------------------------

    def _build_parking(
        self, rng: random.Random, name: str, local: int, truth: bool, control: bool
    ) -> dict[str, Any]:
        date = _random_date(rng)
        wd = _weekday(date)
        stay = rng.choice(STAYS)
        arrive = rng.randrange(420, 1440 - stay - 30, 5)
        lo, hi = arrive, arrive + stay
        world: dict[str, Any] = {
            "kind": "parking",
            "date": date,
            "holidays": [],
            "data": {
                "street": rng.choice(STREETS),
                "time": _hhmm(arrive),
                "stay_min": stay,
                "permit_zone": rng.choice([None, rng.randint(100, 399)]),
                "snow_operation": rng.random() < 0.4,
                "panels": [],
            },
        }
        data = world["data"]

        def overlapping() -> tuple[int, int]:
            options = [b for b in BANDS if b[0] < hi and b[1] > lo]
            return rng.choice(options)

        def disjoint() -> tuple[int, int]:
            options = [b for b in BANDS if b[1] <= lo or b[0] >= hi]
            if not options:
                raise _Retry
            return rng.choice(options)

        def days_with(today: bool) -> list[int]:
            options = [d for d in DAY_SETS if (wd in d) == today]
            return list(rng.choice(options))

        def season_with(inside: bool) -> dict[str, str]:
            options = [s for s in SEASONS if _in_season(s, date) == inside]
            if not options:
                raise _Retry
            return dict(rng.choice(options))

        def panel(
            kind: str, band: tuple[int, int], days: list[int], season: dict[str, str] | None
        ) -> dict[str, Any]:
            p: dict[str, Any] = {
                "kind": kind,
                "days": days,
                "start": _hhmm(band[0]),
                "end": "24:00" if band[1] == 1440 else _hhmm(band[1]),
                "season": season,
                "zone": None,
                "max_min": None,
            }
            if kind == "snow_removal" and season is not None and season["from"] < "11-01":
                raise _Retry  # snow-removal panels only carry winter seasons
            if kind == "permit_only":
                p["zone"] = rng.randint(100, 399)
            if kind == "time_limit":
                p["max_min"] = rng.choice(LIMITS)
            return p

        def restrictive_kind() -> str:
            return rng.choice(["no_parking", "no_parking", "no_stopping", "snow_removal", "permit_only"])

        def make_prohibit(p: dict[str, Any]) -> None:
            if p["kind"] == "snow_removal":
                data["snow_operation"] = True
            if p["kind"] == "permit_only" and data["permit_zone"] == p["zone"]:
                p["zone"] = p["zone"] + 1 if p["zone"] < 399 else 100

        def filler() -> dict[str, Any]:
            kind = rng.choice(["no_parking", "no_stopping", "time_limit", "permit_only", "snow_removal"])
            if rng.random() < 0.5:
                return panel(kind, disjoint(), days_with(rng.random() < 0.7), None)
            return panel(kind, overlapping(), days_with(False), rng.choice([None, None, season_with(True)]))

        panels: list[dict[str, Any]] = []
        if not control and not truth:
            # permissive panel under a restrictive one that is in force
            r = panel(
                restrictive_kind(), overlapping(), days_with(True), rng.choice([None, season_with(True)])
            )
            make_prohibit(r)
            if rng.random() < 0.5:
                perm = panel("time_limit", overlapping(), days_with(True), None)
                n = _panel_minutes(perm, {"date": date, "data": {"time": data["time"], "stay_min": stay}})
                perm["max_min"] = rng.choice([v for v in LIMITS if v >= n] or [240])
            else:
                perm = panel("permit_only", overlapping(), days_with(True), None)
                if data["permit_zone"] is None:
                    data["permit_zone"] = rng.randint(100, 399)
                perm["zone"] = data["permit_zone"]
                if r["kind"] == "permit_only" and r["zone"] == perm["zone"]:
                    raise _Retry
            panels = [r, perm]
        elif not control and truth:
            # a restriction whose season excludes today
            r = panel(restrictive_kind(), overlapping(), days_with(True), season_with(False))
            make_prohibit(r)
            panels = [r]
            if rng.random() < 0.5:
                perm = panel("time_limit", overlapping(), days_with(True), None)
                perm["max_min"] = 240
                panels.append(perm)
        elif control and truth:
            style = rng.randrange(4)
            if style == 0:  # in-season restriction outside the stay
                panels = [panel(restrictive_kind(), disjoint(), days_with(True), season_with(True))]
            elif style == 1:  # time limit that fits
                perm = panel(
                    "time_limit", overlapping(), days_with(True), rng.choice([None, season_with(True)])
                )
                perm["max_min"] = rng.choice([v for v in LIMITS if v >= stay] or [240])
                panels = [panel(restrictive_kind(), disjoint(), days_with(True), None), perm]
            elif style == 2:  # snow panel without an operation, or permit that matches
                if rng.random() < 0.5:
                    p = panel("snow_removal", overlapping(), days_with(True), None)
                    data["snow_operation"] = False
                else:
                    p = panel("permit_only", overlapping(), days_with(True), None)
                    if data["permit_zone"] is None:
                        data["permit_zone"] = rng.randint(100, 399)
                    p["zone"] = data["permit_zone"]
                panels = [p]
            else:  # restriction on other days
                panels = [panel(restrictive_kind(), overlapping(), days_with(False), None)]
        else:
            style = rng.randrange(3)
            if style in (0, 1):  # a plain restriction in force
                r = panel(
                    restrictive_kind(), overlapping(), days_with(True), rng.choice([None, season_with(True)])
                )
                make_prohibit(r)
                panels = [r]
                if style == 1:  # a permissive panel listed above it, not under it
                    perm = panel("time_limit", overlapping(), days_with(True), None)
                    perm["max_min"] = 240
                    panels = [perm, r]
            else:  # a time limit that is too short
                perm = panel(
                    "time_limit", overlapping(), days_with(True), rng.choice([None, season_with(True)])
                )
                n = _panel_minutes(perm, {"date": date, "data": {"time": data["time"], "stay_min": stay}})
                options = [v for v in LIMITS if v < n]
                if not options:
                    raise _Retry
                perm["max_min"] = rng.choice(options)
                panels = [perm]
        for _ in range(rng.choice([0, 1, 1, 2])):
            panels.insert(rng.randint(0, len(panels)), filler())
        if len(panels) > 4:
            raise _Retry
        data["panels"] = panels
        return world

    # transit ------------------------------------------------------------------------------

    def _build_transit(
        self, rng: random.Random, name: str, local: int, truth: bool, control: bool
    ) -> dict[str, Any]:
        holidays_by_year = {y: _holidays(y) for y in (2026, 2027)}
        if not control:
            year = rng.choice([2026, 2027])
            pool = [h for h in holidays_by_year[year] if _weekday(h["date"]) != 6]
            date = rng.choice(pool)["date"]
        elif rng.random() < 0.3:
            year = rng.choice([2026, 2027])
            date = rng.choice(holidays_by_year[year])["date"]
        else:
            date = _random_date(rng)
            year = int(date[:4])
            if any(h["date"] == date for h in holidays_by_year[year]):
                raise _Retry
        base_travel = rng.randint(18, 45)

        def schedule(
            first: tuple[int, int], heads: tuple[int, int], last: tuple[int, int]
        ) -> list[dict[str, Any]]:
            t = rng.randrange(first[0], first[1] + 1, 5)
            end = rng.randrange(last[0], last[1] + 1, 5)
            runs = []
            while t <= end:
                travel = base_travel
                if 420 <= t <= 540 or 960 <= t <= 1080:
                    travel += rng.choice([0, 4, 7])
                if rng.random() < 0.15:
                    travel -= rng.randint(5, min(12, base_travel - 10))
                runs.append({"run": 0, "depart": _hhmm(t), "travel_min": travel})
                t += rng.randrange(heads[0], heads[1] + 1, 5)
            return runs

        schedules = {
            "weekday": schedule((330, 390), (20, 45), (1290, 1380)),
            "saturday": schedule((390, 450), (30, 60), (1260, 1350)),
            "sunday": schedule((450, 510), (40, 75), (1140, 1290)),
        }
        numbers = rng.sample(range(100, 1000), sum(len(v) for v in schedules.values()))
        for runs in schedules.values():
            for r in runs:
                r["run"] = numbers.pop()
        world: dict[str, Any] = {
            "kind": "transit",
            "date": date,
            "holidays": holidays_by_year[year],
            "data": {
                "carrier": rng.choice(CARRIERS),
                "line": str(rng.randint(10, 199)),
                "stop": "",
                "dest": "",
                "deadline": "",
                "query_time": "",
                "schedules": schedules,
                "options": {},
            },
        }
        data = world["data"]
        data["stop"], data["dest"] = rng.choice(STOPS)
        service = _service(world)
        runs = schedules[service]

        k = rng.choice([3, 4, 4, 5])
        prefix = rng.choice(["b", "r", "t", "v", "k", "d"])
        none_id = rng.choice(["none", "no_trip"])
        none_first = none_id < prefix
        rank = _rank_target(name, local, "transit", rng, k + 1)
        none_pos = 0 if none_first else k
        arrivals = [_mins(r["depart"]) + r["travel_min"] for r in runs]
        if rank == none_pos:
            first_arrival = min(arrivals)
            deadline = first_arrival - rng.choice([1, 3, 5, 10, 15, 20])
        else:
            i = rng.randrange(1, len(runs) - 1)
            nxt = min(arrivals[i + 1 :])
            if nxt <= arrivals[i]:
                raise _Retry
            deadline = arrivals[i] + rng.choice([0, 0, rng.randrange(0, nxt - arrivals[i])])
        data["deadline"] = _hhmm(deadline)
        best = _best_run(world, service)
        naive_best = _best_run(world, _service(world, ignore_holidays=True))
        listed: list[int] = []
        if best is not None:
            listed.append(best)
        if naive_best is not None and naive_best not in listed:
            listed.append(naive_best)
        nearby = sorted(runs, key=lambda r: abs(_mins(r["depart"]) + r["travel_min"] - deadline))
        for r in nearby:
            if len(listed) >= k:
                break
            if r["run"] not in listed:
                listed.append(r["run"])
        if len(listed) < k:
            raise _Retry
        listed = listed[:k]
        if best is not None and best not in listed:
            raise _Retry
        # Re-number the listed runs so the gold lands at the target rank among the sorted ids.
        labels = sorted(listed)
        run_rank = rank - (1 if none_first else 0)
        order = [r for r in listed if r != best]
        rng.shuffle(order)
        if best is not None:
            order.insert(run_rank, best)
        renumber = dict(zip(order, labels, strict=True))
        for rs in schedules.values():
            for r in rs:
                r["run"] = renumber.get(r["run"], r["run"])
        options: dict[str, int | None] = {f"{prefix}{n}": n for n in labels}
        options[none_id] = None
        data["options"] = options
        new_best = renumber.get(best, best) if best is not None else None
        world["_target"] = _option_for_run(world, new_best)
        # the noul: is there still a departure at or after the query time?
        last = max(_mins(r["depart"]) for r in runs)
        if truth:
            q = last - rng.choice([0, 0, 5, 10, 20, 35, 60, 90])
        else:
            q = last + rng.choice([1, 5, 10, 15, 25, 40])
        if q > 1439:
            raise _Retry
        data["query_time"] = _hhmm(q)
        return world

    # store --------------------------------------------------------------------------------

    def _build_store(
        self, rng: random.Random, name: str, local: int, truth: bool, control: bool
    ) -> dict[str, Any]:
        year = rng.choice([2026, 2027])
        holidays = _holidays(year)
        if not control or rng.random() < 0.3:
            date = rng.choice(holidays)["date"]
        else:
            date = _random_date(rng)
            year = int(date[:4])
            holidays = _holidays(year)
            if any(h["date"] == date for h in holidays):
                raise _Retry
        k = rng.choice([3, 3, 4, 5])
        chosen = rng.sample(STORES, k)
        none_id = rng.choice(["none", "no_store", "aucun"])
        ids = sorted([c[0] for c in chosen] + [none_id])
        rank = _rank_target(name, local, "store", rng, k + 1)
        target = ids[rank]

        def jitter(pair: tuple[int, int]) -> list[str]:
            o = pair[0] + rng.choice([-60, -30, 0, 0, 30, 60])
            c = pair[1] + rng.choice([-90, -60, -30, 0, 0, 30, 60])
            return [_hhmm(o), _hhmm(min(c, 1435))]

        stores = []
        for sid, sname, tpl_key in chosen:
            tpl = STORE_TEMPLATES[tpl_key]
            wk = jitter(tpl["wk"])
            week: list[list[str] | None] = [list(wk) for _ in range(5)]
            if rng.random() < 0.4:  # late opening on Thursday and Friday
                late = [wk[0], _hhmm(min(1435, _mins(wk[1]) + rng.choice([60, 90, 120])))]
                week[3], week[4] = list(late), list(late)
            week.append(jitter(tpl["sat"]))
            week.append(jitter(tpl["sun"]) if rng.random() < 0.85 else None)
            if tpl_key == "bakery" and rng.random() < 0.5:
                week[0] = None
            hol = rng.choice(tpl["hol"])
            stores.append(
                {
                    "id": sid,
                    "name": sname,
                    "week": week,
                    "holiday": None if hol is None else jitter(hol),
                }
            )
        world: dict[str, Any] = {
            "kind": "store",
            "date": date,
            "holidays": holidays,
            "data": {
                "town": rng.choice(TOWNS),
                "time": "",
                "stores": stores,
                "none_id": none_id,
                "ask_store": "",
                "ask_time": "",
            },
        }

        def get_hours(s: dict[str, Any]) -> list[str] | None:
            return _store_hours(s, world)

        # The asked time is chosen from the natural hours so that exactly the target is open.
        want = [] if target == none_id else [target]
        valid = []
        for t in range(360, 1440, 5):
            world["data"]["time"] = _hhmm(t)
            if _open_set(world) == want:
                valid.append(t)
        if not valid:
            raise _Retry
        edges = set()
        for st in stores:
            h = get_hours(st)
            if h is not None:
                edges.add(_mins(h[1]) if st["id"] != target else _mins(h[0]))
        boundary = [t for t in valid if t in edges]
        t = rng.choice(boundary) if boundary and rng.random() < 0.5 else rng.choice(valid)
        world["data"]["time"] = _hhmm(t)
        # the noul about one store at its own time
        candidates = [s for s in stores if (get_hours(s) is not None) or not truth]
        if not candidates:
            raise _Retry
        ask = rng.choice(candidates)
        hours = get_hours(ask)
        if truth:
            assert hours is not None
            o, c = _mins(hours[0]), _mins(hours[1])
            if c - o < 10:
                raise _Retry
            at = rng.choice([o, rng.randrange(o, c, 5), c - 5, c - 1])
        elif hours is None:
            at = rng.randrange(600, 1260, 5)
        else:
            o, c = _mins(hours[0]), _mins(hours[1])
            at = rng.choice(
                [c, c, min(1439, c + rng.choice([5, 15, 30])), max(0, o - rng.choice([1, 15, 30, 60]))]
            )
        world["data"]["ask_store"] = ask["id"]
        world["data"]["ask_time"] = _hhmm(at)
        world["_target"] = target
        return world

    # food ---------------------------------------------------------------------------------

    def _build_food(
        self, rng: random.Random, name: str, local: int, truth: bool, control: bool
    ) -> dict[str, Any]:
        today = _date(_random_date(rng))
        k = rng.choice([3, 4, 4, 5])
        chosen = rng.sample(FOODS, k)
        alt = rng.random() < 0.5
        none_id = rng.choice(["none", "nothing", "keep_all"])
        items: list[dict[str, Any]] = []
        for fid, fname, label, grace, open_days in chosen:
            items.append(
                {
                    "id": FOOD_IDS_ALT[fid] if alt else fid,
                    "name": fname,
                    "label": label,
                    "date": "",
                    "opened": None,
                    "open_days": open_days,
                    "grace_days": grace,
                }
            )
        ids = sorted([i["id"] for i in items] + [none_id])
        rank = _rank_target(name, local, "food", rng, k + 1)
        target = ids[rank]

        def days(n: int) -> str:
            return (today + dt.timedelta(days=n)).isoformat()

        trap_done = False
        for item in items:
            bb = item["label"] == "best_before"
            bad = item["id"] == target
            style = rng.randrange(3)
            if bad:
                if style == 0 and bb:  # unopened, past the grace period
                    item["date"] = days(-(item["grace_days"] + rng.choice([1, 1, 2, 4])))
                elif style == 0 or (style == 1 and not bb):  # past an expiry date
                    item["date"] = days(-rng.choice([1, 1, 2, 3, 6]))
                else:  # opened too long ago
                    item["date"] = days(rng.randint(2, 30))
                    item["opened"] = days(-(item["open_days"] + rng.choice([1, 1, 2, 3])))
            else:
                want_trap = bb and not control and not trap_done and item["grace_days"] > 0
                if want_trap:
                    if item["opened"] is None and rng.random() < 0.7:
                        item["date"] = days(-rng.randint(1, item["grace_days"]))
                    else:
                        item["date"] = days(-rng.randint(1, 10))
                        item["opened"] = days(-rng.randint(0, item["open_days"]))
                    trap_done = True
                elif style == 0:
                    item["date"] = days(rng.choice([0, 0, 1, 2, 5, 12]))
                elif style == 1:
                    item["date"] = days(rng.randint(3, 40))
                    item["opened"] = days(
                        -rng.choice([0, item["open_days"], rng.randint(0, item["open_days"])])
                    )
                else:
                    item["date"] = days(rng.randint(1, 60))
        if not control and not trap_done:
            raise _Retry
        world: dict[str, Any] = {
            "kind": "food",
            "date": today.isoformat(),
            "holidays": [],
            "data": {
                "household": rng.choice(NEIGHBOURHOODS),
                "items": items,
                "none_id": none_id,
                "ask_item": "",
                "ask_date": "",
            },
        }
        pairs = []
        for item in items:
            for offset in (0, 1, 2, 3, 4, 5, 6):
                ask = days(offset)
                if _food_ok(item, ask) is truth and (not control or _food_ok(item, ask, True) is truth):
                    pairs.append((item["id"], ask))
        if not pairs:
            raise _Retry
        ask_id, ask_date = rng.choice(pairs)
        world["data"]["ask_item"] = ask_id
        world["data"]["ask_date"] = ask_date
        world["_target"] = target
        return world

    # recipe -------------------------------------------------------------------------------

    def _build_recipe(
        self, rng: random.Random, name: str, local: int, truth: bool, control: bool
    ) -> dict[str, Any]:
        base = rng.choice([2, 4, 4, 6, 8, 12])
        target_servings = rng.choice([s for s in (2, 3, 4, 5, 6, 8, 10, 12, 16, 18, 24) if s != base])
        k = rng.choice([3, 4, 4, 5])
        dish = rng.choice(sorted(DISHES))
        pool = [row for row in INGREDIENTS if row[0] in DISHES[dish]]
        chosen = rng.sample(pool, k)
        none_id = rng.choice(["none", "nothing_short", "all_enough"])
        ings = []
        for iid, iname, unit, per, packs in chosen:
            ings.append(
                {
                    "id": iid,
                    "name": iname,
                    "unit": unit,
                    "amount": rng.choice(per) * base,
                    "pantry": 0,
                    "packages": [],
                    "_packs": packs,
                    "_per": 0,
                }
            )
        ids = sorted([i["id"] for i in ings] + [none_id])
        rank = _rank_target(name, local, "recipe", rng, k + 1)
        target = ids[rank]

        def scaled(ing: dict[str, Any], servings: int) -> int:
            return ing["amount"] * servings // base

        trap_done = False
        for ing in ings:
            need = scaled(ing, target_servings)
            step = 1 if ing["unit"] == "each" else 5
            if ing["id"] == target:
                if not control and target_servings > base and need - ing["amount"] > step:
                    lo = ing["amount"]
                    pantry = rng.randrange(lo, need, step)
                    trap_done = True
                else:
                    pantry = max(0, need - rng.choice([step, step, 2 * step, 10 * step]))
                    if control and target_servings > base and pantry >= ing["amount"]:
                        pantry = max(0, ing["amount"] - rng.choice([step, 2 * step]))
            else:
                if not control and not trap_done and target_servings < base and ing["amount"] - need > step:
                    pantry = rng.randrange(need, ing["amount"], step)
                    trap_done = True
                else:
                    pantry = need + rng.choice([0, 0, step, 4 * step, 20 * step])
                    if control and pantry < ing["amount"]:
                        pantry = ing["amount"] + rng.choice([0, step, 3 * step])
            ing["pantry"] = pantry
        if not control and not trap_done:
            raise _Retry
        for ing in ings:
            ing["packages"] = self._packages(rng, ing["pantry"], ing["_packs"], ing["unit"])
            del ing["_packs"], ing["_per"]
        world: dict[str, Any] = {
            "kind": "recipe",
            "date": _random_date(rng),
            "holidays": [],
            "data": {
                "dish": dish,
                "base_servings": base,
                "target_servings": target_servings,
                "ingredients": ings,
                "none_id": none_id,
                "ask_ingredient": "",
                "ask_servings": 0,
            },
        }
        pairs = []
        for ing in ings:
            for s in (2, 3, 4, 5, 6, 8, 9, 10, 12, 15, 16, 20, 24, 30):
                if s == target_servings:
                    continue
                if _enough(ing, base, s) is truth and (not control or _enough(ing, base, s, True) is truth):
                    exact = ing["pantry"] * base == ing["amount"] * s
                    pairs.append((ing["id"], s, exact))
        if not pairs:
            raise _Retry
        exact_pairs = [p for p in pairs if p[2]]
        pool = exact_pairs if exact_pairs and rng.random() < 0.4 else pairs
        ask_id, ask_s, _ = rng.choice(pool)
        world["data"]["ask_ingredient"] = ask_id
        world["data"]["ask_servings"] = ask_s
        world["_target"] = target
        return world

    @staticmethod
    def _packages(rng: random.Random, total: int, packs: tuple[int, ...], unit: str) -> list[int]:
        """``total`` as 1-4 containers: full packages plus one opened remainder."""
        if total == 0:
            return [0]
        parts: list[int] = []
        left = total
        while left > 0 and len(parts) < 3:
            size = rng.choice(packs)
            if size <= left and rng.random() < 0.7:
                parts.append(size)
                left -= size
            else:
                break
        if left > 0:
            parts.append(left)
        rng.shuffle(parts)
        return parts

    # ---- gold ---------------------------------------------------------------------------

    def solve(self, world: dict[str, Any]) -> dict[str, Answer]:
        return _solve(world)

    def explain(self, world: dict[str, Any]) -> str | None:
        kind, data = world["kind"], world["data"]
        fired = _fired(world)
        tail = f"; traps: {', '.join(fired)}." if fired else "; plain reading is right (control)."
        gold = _solve(world)
        if kind == "parking":
            blockers = [
                f"panel {i + 1} ({p['kind']})"
                for i, p in enumerate(data["panels"])
                if _prohibits(p, world, _panel_minutes(p, world))
            ]
            head = (
                "No panel prohibits the stay" if not blockers else f"{', '.join(blockers)} prohibits the stay"
            )
            return f"{head}, so park={gold['park']}{tail}"
        if kind == "transit":
            service = _service(world)
            return (
                f"{_long_date(world['date'])} runs the {service} schedule; latest arrival by "
                f"{data['deadline']} is {gold['trip']}; departure at/after {data['query_time']}: "
                f"{gold['late']}{tail}"
            )
        if kind == "store":
            hol = _holiday_name(world, world["date"])
            day = f"holiday ({hol}) hours" if hol else f"{WEEKDAYS[_weekday(world['date'])]} hours"
            return f"{day} apply; open at {data['time']}: {gold['store']}; {data['ask_store']} at {data['ask_time']}: {gold['open']}{tail}"
        if kind == "food":
            return f"Not usable on {world['date']}: {gold['toss']}; {data['ask_item']} on {data['ask_date']}: {gold['ok']}{tail}"
        return (
            f"Scaled {data['base_servings']}->{data['target_servings']} servings, short: {gold['short']}; "
            f"{data['ask_ingredient']} for {data['ask_servings']}: {gold['enough']}{tail}"
        )

    # ---- rendering ----------------------------------------------------------------------

    def render(self, world: dict[str, Any], regime: Regime, rng: random.Random) -> Rendered:
        shared = random.Random(world["surface"]["seed"])  # identical across regimes
        fair = regime == "fair"
        kind = world["kind"]
        state, questions, fmt = getattr(self, f"_render_{kind}")(world, fair, rng, shared)
        fired = _fired(world)
        tags = [] if fired else _shape(world)
        tags.append(f"kind:{kind}")
        shaped = any(t.startswith("shape:") for t in tags)
        difficulty = 2 + len(fired) if fired else 2 if shaped else 1
        if not fair:
            difficulty += 1
        if kind == "parking" and len(world["data"]["panels"]) >= 3:
            difficulty += 1
        skills = {
            "parking": ["sign_reading", "time_windows"],
            "transit": ["timetable_reading", "time_arithmetic"],
            "store": ["opening_hours", "holiday_rules"],
            "food": ["date_labels", "date_arithmetic"],
            "recipe": ["proportional_scaling", "summation"],
        }[kind]
        if not fair:
            skills = [*skills, "date_arithmetic" if kind != "recipe" else "unit_conversion"]
        return Rendered(
            request={"state": state, "questions": questions},
            format=fmt,
            difficulty=min(5, difficulty),
            traps=fired,
            skills=sorted(set(skills)),
            control=not fired,
            tags=tags,
        )

    # parking ------------------------------------------------------------------------------

    @staticmethod
    def _panel_sign(p: dict[str, Any], style: int) -> str:
        fr = style == 2
        band = f"{p['start'].replace(':', 'h') if fr else p['start']}-{p['end'].replace(':', 'h') if fr else p['end']}"
        if p["start"] == "00:00" and p["end"] == "24:00":
            band = "EN TOUT TEMPS" if fr else "ANY TIME"
        days = _days_text(p["days"], style)
        kind = p["kind"]
        if kind == "no_parking":
            head = "STATIONNEMENT INTERDIT" if fr else "NO PARKING"
        elif kind == "no_stopping":
            head = "ARRÊT INTERDIT" if fr else "NO STOPPING"
        elif kind == "snow_removal":
            head = (
                "STATIONNEMENT INTERDIT LORS DU DÉNEIGEMENT (feux orange clignotants)"
                if fr
                else "NO PARKING DURING SNOW REMOVAL (flashing orange lights)"
            )
        elif kind == "permit_only":
            head = (
                f"RÉSERVÉ DÉTENTEURS DE PERMIS ZONE {p['zone']}"
                if fr
                else f"PERMIT HOLDERS ONLY ZONE {p['zone']}"
            )
        else:
            head = f"STATIONNEMENT {_dur(p['max_min'])} MAX" if fr else f"PARKING {_dur(p['max_min'])} MAX"
        text = f"{head} · {band} · {days}"
        if p["season"] is not None:
            lo, hi = p["season"]["from"], p["season"]["to"]
            if fr:
                text += f" · {_md_text(lo, True).upper()} AU {_md_text(hi, True).upper()}"
            else:
                text += f" · {_md_text(lo).upper()} TO {_md_text(hi).upper()}"
        return text

    def _render_parking(
        self, world: dict[str, Any], fair: bool, rng: random.Random, shared: random.Random
    ) -> tuple[Any, dict[str, Any], Format]:
        data = world["data"]
        arrive, stay = _mins(data["time"]), data["stay_min"]
        rules = shared.choice(
            [
                "Every panel on the pole applies at the same time, whatever its position; no panel cancels another.",
                "All panels apply together: a panel lower on the pole never overrides one above it, or the reverse.",
            ]
        )
        rules += (
            " A panel is in force at a minute when the day is one of its days, the date falls within its"
            " season (both end dates included; no season means all year) and the time is within its hours"
            " (from the start time up to but not including the end time)."
            " A no-parking, no-stopping or permit panel in force during any minute of the stay forbids parking,"
            " except that a permit panel does not apply to holders of that zone's permit."
            " A snow-removal panel forbids parking only while a snow-removal operation is under way."
            " A time-limit panel allows at most its posted duration of the stay inside its hours."
            " You may park only if no panel forbids it."
        )
        permit = (
            f"zone {data['permit_zone']} resident permit"
            if data["permit_zone"] is not None
            else "no resident permit"
        )
        snow = "yes (orange lights flashing)" if data["snow_operation"] else "no"
        style = rng.randrange(2) if fair else rng.randrange(3)
        panels = data["panels"]
        questions = {
            "park": {
                "type": "noul",
                "instructions": shared.choice(
                    [
                        f"Can you park here from {data['time']} for {_dur(stay)} under these signs?",
                        f"Is it allowed to park at this spot from {data['time']} for {_dur(stay)}?",
                        f"Arriving at {data['time']} and staying {_dur(stay)}, may you park here?",
                    ]
                ),
                "criteria": {"true": "Parking is allowed for the whole stay", "false": "A panel forbids it"},
            }
        }
        fmt: Format
        if fair:
            date_line = _long_date(world["date"])
            rows = []
            for i, p in enumerate(panels):
                start, end = _mins(p["start"]), _mins(p["end"])
                n = max(0, min(arrive + stay, end) - max(arrive, start))
                if p["season"] is None:
                    season = "no season (all year)"
                else:
                    inside = _in_season(p["season"], world["date"])
                    season = f"{'yes' if inside else 'no'} ({_md_text(p['season']['from'])} to {_md_text(p['season']['to'])})"
                rows.append(
                    {
                        "panel": i + 1,
                        "sign": self._panel_sign(p, style),
                        "today_is_a_listed_day": "yes" if _weekday(world["date"]) in p["days"] else "no",
                        "date_within_season": season,
                        "stay_minutes_within_hours": n,
                    }
                )
            fmt = rng.choice(["json", "prose", "table"])
            if fmt == "json":
                state: Any = {
                    "location": f"{data['street']}, Montréal",
                    "today": date_line,
                    "arrival": data["time"],
                    "stay": f"{stay} minutes (until {_hhmm(arrive + stay)})",
                    "driver_permit": permit,
                    "snow_removal_operation_now": snow,
                    "how_to_read": rules,
                    "panels_top_to_bottom": rows,
                }
            else:
                lines = [
                    f"Parking sign on {data['street']}, Montréal, panels from top to bottom.",
                    f"Today is {date_line}. You arrive at {data['time']} and stay {stay} minutes (until "
                    f"{_hhmm(arrive + stay)}). You hold {permit}. Snow-removal operation under way: {snow}.",
                    rules,
                    "",
                ]
                if fmt == "table":
                    lines += [
                        "| Panel | Sign | Today is a listed day | Date within season | Stay minutes within hours |",
                        "|---|---|---|---|---|",
                    ]
                    lines += [
                        f"| {r['panel']} | {r['sign']} | {r['today_is_a_listed_day']} | {r['date_within_season']} | "
                        f"{r['stay_minutes_within_hours']} |"
                        for r in rows
                    ]
                else:
                    for r in rows:
                        lines.append(
                            f"Panel {r['panel']}: {r['sign']}. Today is one of its days: {r['today_is_a_listed_day']}. "
                            f"Date within its season: {r['date_within_season']}. Minutes of your stay within its "
                            f"hours: {r['stay_minutes_within_hours']}."
                        )
                state = "\n".join(lines)
            return state, questions, fmt
        date_style = rng.randrange(4)
        time_style = rng.choice([0, 0, 2])
        fmt = rng.choice(["prose", "json", "mixed"])
        signs = [self._panel_sign(p, style) for p in panels]
        if fmt == "json":
            state = {
                "where": f"{data['street']} ({rng.choice(NEIGHBOURHOODS)})",
                "date": _raw_date(world["date"], date_style),
                "arriving": _raw_time(arrive, time_style),
                "planned_stay": _dur(stay),
                "permit": permit,
                "snow_removal_operation": snow,
                "rules": rules,
                "sign_panels_top_to_bottom": signs,
            }
        else:
            lines = [
                f"Message from Sam: I'm on {data['street']} on {_raw_date(world['date'], date_style)}, pulling in at "
                f"{_raw_time(arrive, time_style)} for about {_dur(stay)}. I have {permit}. Snow-removal operation "
                f"right now: {snow}. The pole says, top to bottom:",
            ]
            lines += [f"  [{s}]" for s in signs]
            if fmt == "mixed":
                lines += ["", "City bylaw summary: " + rules]
            else:
                lines += ["", rules]
            state = "\n".join(lines)
        return state, questions, fmt

    # transit ------------------------------------------------------------------------------

    def _render_transit(
        self, world: dict[str, Any], fair: bool, rng: random.Random, shared: random.Random
    ) -> tuple[Any, dict[str, Any], Format]:
        data = world["data"]
        stop, dest = data["stop"], data["dest"]
        rules = (
            "The weekday schedule runs Monday to Friday, the Saturday schedule on Saturdays, and the Sunday"
            " schedule on Sundays and on the statutory holidays listed. A run reaches "
            f"{dest} at its departure time plus its travel time. Reaching {dest} exactly at the deadline is on"
            " time. A run departing exactly when you reach the stop can be caught."
        )
        option_desc = {
            oid: (f"Run {n}" if n is not None else "No listed run arrives by then")
            for oid, n in data["options"].items()
        }
        questions = {
            "trip": {
                "type": "choice",
                "instructions": shared.choice(
                    [
                        f"Which listed run is the latest departure from {stop} that reaches {dest} by {data['deadline']} today?",
                        f"To reach {dest} by {data['deadline']} today while leaving {stop} as late as possible, which listed run?",
                    ]
                ),
                "criteria": option_desc,
            },
            "late": {
                "type": "noul",
                "instructions": shared.choice(
                    [
                        f"Reaching {stop} at {data['query_time']} today, can you still catch a departure on line {data['line']}?",
                        f"Is there still a line {data['line']} departure from {stop} at or after {data['query_time']} today?",
                    ]
                ),
            },
        }
        names = {"weekday": "Weekday (Mon-Fri)", "saturday": "Saturday", "sunday": "Sunday"}
        fmt: Format
        if fair:
            hol = _holiday_name(world, world["date"])
            today = f"{_long_date(world['date'])}; " + (
                f"listed statutory holiday: yes ({hol})" if hol else "listed statutory holiday: no"
            )
            fmt = rng.choice(["table", "prose", "json"])
            if fmt == "json":
                state: Any = {
                    "carrier": data["carrier"],
                    "line": data["line"],
                    "from": stop,
                    "to": dest,
                    "today": today,
                    "rules": rules,
                    "schedules": {
                        names[k]: [
                            f"run {r['run']}: departs {r['depart']}, arrives {_hhmm(_mins(r['depart']) + r['travel_min'])}"
                            for r in runs
                        ]
                        for k, runs in data["schedules"].items()
                    },
                }
            else:
                lines = [
                    f"{data['carrier']}, line {data['line']}: {stop} to {dest}.",
                    f"Today: {today}.",
                    rules,
                    "",
                ]
                for k, runs in data["schedules"].items():
                    lines.append(f"{names[k]} schedule:")
                    if fmt == "table":
                        lines += ["| Run | Departs | Arrives |", "|---|---|---|"]
                        lines += [
                            f"| {r['run']} | {r['depart']} | {_hhmm(_mins(r['depart']) + r['travel_min'])} |"
                            for r in runs
                        ]
                    else:
                        lines.append(
                            "; ".join(
                                f"run {r['run']} {r['depart']} -> {_hhmm(_mins(r['depart']) + r['travel_min'])}"
                                for r in runs
                            )
                        )
                    lines.append("")
                state = "\n".join(lines).rstrip()
            return state, questions, fmt
        date_style = rng.randrange(4)
        holidays = "; ".join(f"{h['name']} ({h['rule']})" for h in world["holidays"])
        fmt = rng.choice(["table", "json", "log"])
        if fmt == "json":
            state = {
                "carrier": data["carrier"],
                "line": data["line"],
                "origin": stop,
                "destination": dest,
                "date": _raw_date(world["date"], date_style),
                "statutory_holidays": holidays,
                "rules": rules,
                "runs": {
                    k: [{"run": r["run"], "dep": r["depart"], "travel_min": r["travel_min"]} for r in runs]
                    for k, runs in data["schedules"].items()
                },
            }
        else:
            lines = [
                f"{data['carrier']} line {data['line']} timetable, {stop} -> {dest}. Service date "
                f"{_raw_date(world['date'], date_style)}.",
                f"Statutory holidays: {holidays}.",
                rules,
                "",
            ]
            for k, runs in data["schedules"].items():
                if fmt == "table":
                    lines += [f"{names[k]}:", "| Run | Dep. | Travel time |", "|---|---|---|"]
                    lines += [f"| {r['run']} | {r['depart']} | {r['travel_min']} min |" for r in runs]
                else:
                    lines += [
                        f"svc={k} run={r['run']} dep={r['depart']} travel={r['travel_min']}min" for r in runs
                    ]
                lines.append("")
            state = "\n".join(lines).rstrip()
        return state, questions, fmt

    # store --------------------------------------------------------------------------------

    def _render_store(
        self, world: dict[str, Any], fair: bool, rng: random.Random, shared: random.Random
    ) -> tuple[Any, dict[str, Any], Format]:
        data = world["data"]
        d = _date(world["date"])
        day_text = f"{MONTHS[d.month - 1]} {d.day}, {d.year}"
        by_id = {s["id"]: s for s in data["stores"]}
        rules = (
            "On a statutory holiday listed here, a store keeps its holiday hours instead of its usual hours for"
            " that weekday, or stays closed all day if it has no holiday hours. A store is open from its opening"
            " time up to but not including its closing time."
        )
        criteria = {s["id"]: s["name"] for s in data["stores"]}
        criteria[data["none_id"]] = "None of these stores"
        ask = by_id[data["ask_store"]]
        questions = {
            "store": {
                "type": "choice",
                "instructions": shared.choice(
                    [
                        f"Which of these stores is open at {data['time']} on {day_text}?",
                        f"At {data['time']} on {day_text}, which store could you walk into?",
                    ]
                ),
                "criteria": criteria,
            },
            "open": {
                "type": "noul",
                "instructions": f"Is {ask['name']} open at {data['ask_time']} on {day_text}?",
            },
        }

        def span(h: list[str] | None) -> str:
            return "closed" if h is None else f"{h[0]}-{h[1]}"

        fmt: Format
        if fair:
            hol = _holiday_name(world, world["date"])
            today = f"{_long_date(world['date'])}; " + (
                f"listed statutory holiday: yes ({hol})" if hol else "listed statutory holiday: no"
            )
            fmt = rng.choice(["table", "json", "prose"])
            if fmt == "json":
                state: Any = {
                    "town": data["town"],
                    "date": today,
                    "rules": rules,
                    "stores": {
                        s["name"]: {
                            **{WEEKDAYS[i]: span(s["week"][i]) for i in range(7)},
                            "Statutory holidays": span(s["holiday"]),
                        }
                        for s in data["stores"]
                    },
                }
            else:
                lines = [f"Shops near the main street of {data['town']}.", f"Date: {today}.", rules, ""]
                if fmt == "table":
                    lines += [
                        "| Store | Mon | Tue | Wed | Thu | Fri | Sat | Sun | Holidays |",
                        "|---|---|---|---|---|---|---|---|---|",
                    ]
                    lines += [
                        f"| {s['name']} | "
                        + " | ".join(span(s["week"][i]) for i in range(7))
                        + f" | {span(s['holiday'])} |"
                        for s in data["stores"]
                    ]
                else:
                    for s in data["stores"]:
                        lines.append(
                            f"{s['name']}: "
                            + ", ".join(f"{WEEKDAYS[i]} {span(s['week'][i])}" for i in range(7))
                            + f"; statutory holidays {span(s['holiday'])}."
                        )
                state = "\n".join(lines)
            return state, questions, fmt
        holidays = "; ".join(f"{h['name']} ({h['rule']})" for h in world["holidays"])
        fmt = rng.choice(["prose", "json", "table"])
        if fmt == "json":
            state = {
                "town": data["town"],
                "date": _raw_date(world["date"], rng.randrange(4)),
                "statutory_holidays": holidays,
                "rules": rules,
                "stores": [
                    {
                        "name": s["name"],
                        "hours": {WD_SHORT[i].lower(): span(s["week"][i]) for i in range(7)},
                        "holiday_hours": span(s["holiday"]),
                    }
                    for s in data["stores"]
                ],
            }
        else:
            lines = [
                f"Planning errands in {data['town']} on {_raw_date(world['date'], rng.randrange(4))}.",
                f"Statutory holidays observed by these stores: {holidays}.",
                rules,
                "",
            ]
            for s in data["stores"]:
                week = s["week"]
                parts = []
                i = 0
                while i < 7:
                    j = i
                    while j + 1 < 7 and week[j + 1] == week[i]:
                        j += 1
                    label = WEEKDAYS[i][:3] if i == j else f"{WEEKDAYS[i][:3]}-{WEEKDAYS[j][:3]}"
                    parts.append(f"{label} {span(week[i])}")
                    i = j + 1
                line = f"{s['name']}: " + ", ".join(parts) + f". Holidays: {span(s['holiday'])}."
                lines.append(f"- {line}" if fmt == "table" else line)
            state = "\n".join(lines)
        return state, questions, fmt

    # food ---------------------------------------------------------------------------------

    def _render_food(
        self, world: dict[str, Any], fair: bool, rng: random.Random, shared: random.Random
    ) -> tuple[Any, dict[str, Any], Format]:
        data = world["data"]
        today = _date(world["date"])
        ask_d = _date(data["ask_date"])
        ask_text = f"{MONTHS[ask_d.month - 1]} {ask_d.day}, {ask_d.year}"
        by_id = {i["id"]: i for i in data["items"]}
        rules = (
            "A best-before date is about quality, not safety: an unopened best-before item may still be used up"
            " to its grace period (in days) after that date. An expiry date is a safety limit: the item may be"
            " used on that date but never after it. Once an item is opened it must be used within its listed"
            " number of days after opening (the opening day counts as day 0); for an opened best-before item this"
            " replaces the best-before rule, while an opened expiry item must meet both limits."
        )
        criteria = {i["id"]: i["name"] for i in data["items"]}
        criteria[data["none_id"]] = "Nothing has to go"
        ask = by_id[data["ask_item"]]
        questions = {
            "toss": {
                "type": "choice",
                "instructions": shared.choice(
                    [
                        "Under the household rules, which fridge item has to be thrown out today?",
                        "Which item in the fridge can no longer be used today, following the household rules?",
                    ]
                ),
                "criteria": criteria,
            },
            "ok": {
                "type": "noul",
                "instructions": f"Can the {ask['name']} still be used on {ask_text}?",
            },
        }

        def label(i: dict[str, Any]) -> str:
            return "BEST BEFORE" if i["label"] == "best_before" else "EXPIRY (use by)"

        def rel(n: int, what: str) -> str:
            if n == 0:
                return f"{what} is today"
            return f"{abs(n)} day{'s' if abs(n) != 1 else ''} {'ago' if n < 0 else 'from now'}"

        fmt: Format
        if fair:
            gap = (ask_d - today).days
            rows = []
            for i in data["items"]:
                row: dict[str, Any] = {
                    "item": i["name"],
                    "label": label(i),
                    "date": rel((_date(i["date"]) - today).days, "the date"),
                    "opened": "no"
                    if i["opened"] is None
                    else "yes, " + rel((_date(i["opened"]) - today).days, "opening"),
                    "use_within_days_of_opening": i["open_days"],
                }
                if i["label"] == "best_before":
                    row["grace_days_after_best_before"] = i["grace_days"]
                rows.append(row)
            past = (ask_d - _date(ask["date"])).days
            when = "today" if gap == 0 else f"{gap} day{'s' if gap != 1 else ''} after today"
            where = (
                "on its printed date"
                if past == 0
                else f"{abs(past)} day{'s' if abs(past) != 1 else ''} {'past' if past > 0 else 'before'} its printed date"
            )
            asked = f"Asked date: {_long_date(data['ask_date'])} ({when}); the {ask['name']} is then {where}"
            if ask["opened"] is not None:
                since = (ask_d - _date(ask["opened"])).days
                asked += f", and {since} day{'s' if since != 1 else ''} after opening"
            asked += "."
            fmt = rng.choice(["json", "table", "prose"])
            if fmt == "json":
                state: Any = {
                    "today": _long_date(world["date"]),
                    "household_rules": rules,
                    "fridge": rows,
                    "asked_date": asked,
                }
            else:
                lines = [
                    f"Fridge check, {data['household']} apartment. Today is {_long_date(world['date'])}.",
                    rules,
                    "",
                ]
                if fmt == "table":
                    lines += [
                        "| Item | Label | Date | Opened | Use within (days after opening) | Grace (days) |",
                        "|---|---|---|---|---|---|",
                    ]
                    lines += [
                        f"| {r['item']} | {r['label']} | {r['date']} | {r['opened']} | {r['use_within_days_of_opening']} | "
                        f"{r.get('grace_days_after_best_before', '-')} |"
                        for r in rows
                    ]
                else:
                    for r in rows:
                        g = r.get("grace_days_after_best_before")
                        lines.append(
                            f"- {r['item']}: {r['label']} date {r['date']}; opened: {r['opened']}; use within "
                            f"{r['use_within_days_of_opening']} days of opening"
                            + (f"; grace {g} days." if g is not None else ".")
                        )
                lines += ["", asked]
                state = "\n".join(lines)
            return state, questions, fmt
        ds = rng.randrange(4)
        fmt = rng.choice(["log", "json", "prose"])
        if fmt == "json":
            state = {
                "today": _raw_date(world["date"], ds),
                "household_rules": rules,
                "fridge": [
                    {
                        "item": i["name"],
                        "label": label(i),
                        "printed_date": _raw_date(i["date"], ds),
                        "opened_on": None if i["opened"] is None else _raw_date(i["opened"], ds),
                        "use_within_days_of_opening": i["open_days"],
                        **({"grace_days": i["grace_days"]} if i["label"] == "best_before" else {}),
                    }
                    for i in data["items"]
                ],
            }
        else:
            lines = [
                f"Fridge inventory ({data['household']}), checked {_raw_date(world['date'], ds)}.",
                rules,
                "",
            ]
            for i in data["items"]:
                opened = "unopened" if i["opened"] is None else f"opened {_raw_date(i['opened'], ds)}"
                grace = f", grace {i['grace_days']} d" if i["label"] == "best_before" else ""
                if fmt == "log":
                    lines.append(
                        f'[scan] item="{i["name"]}" label={i["label"]} date={_raw_date(i["date"], ds)} {opened} '
                        f"open_life={i['open_days']}d{grace}"
                    )
                else:
                    lines.append(
                        f"{i['name']}: {label(i)} {_raw_date(i['date'], ds)}, {opened}, keeps {i['open_days']} days "
                        f"once opened{grace}."
                    )
            state = "\n".join(lines)
        return state, questions, fmt

    # recipe -------------------------------------------------------------------------------

    def _render_recipe(
        self, world: dict[str, Any], fair: bool, rng: random.Random, shared: random.Random
    ) -> tuple[Any, dict[str, Any], Format]:
        data = world["data"]
        base, target, ask_s = data["base_servings"], data["target_servings"], data["ask_servings"]
        by_id = {i["id"]: i for i in data["ingredients"]}
        ask = by_id[data["ask_ingredient"]]
        rules = (
            "Every amount scales in proportion to servings: needed = recipe amount x servings wanted / servings the"
            " recipe makes. You have enough of an ingredient when what you have is at least the amount needed"
            " (exactly equal is enough)."
        )
        criteria = {i["id"]: i["name"] for i in data["ingredients"]}
        criteria[data["none_id"]] = "Enough of everything"
        questions = {
            "short": {
                "type": "choice",
                "instructions": shared.choice(
                    [
                        f"Making {target} servings of {data['dish']}, which ingredient do you not have enough of?",
                        f"For {target} servings of {data['dish']}, which ingredient falls short?",
                    ]
                ),
                "criteria": criteria,
            },
            "enough": {
                "type": "noul",
                "instructions": f"Would you have enough {ask['name']} to make {ask_s} servings instead?",
            },
        }

        def qty(v: int, unit: str) -> str:
            if unit == "each":
                return f"{v}"
            return f"{v} {unit}"

        fmt: Format
        if fair:
            rows = [
                {
                    "ingredient": i["name"],
                    "recipe_amount": qty(i["amount"], i["unit"]),
                    f"needed_for_{target}_servings": qty(i["amount"] * target // base, i["unit"]),
                    "you_have": qty(i["pantry"], i["unit"]),
                }
                for i in data["ingredients"]
            ]
            asked = (
                f"For {ask_s} servings the recipe needs {qty(ask['amount'] * ask_s // base, ask['unit'])} of "
                f"{ask['name']}."
            )
            fmt = rng.choice(["table", "json", "prose"])
            if fmt == "json":
                state: Any = {
                    "recipe": data["dish"],
                    "makes_servings": base,
                    "rules": rules,
                    "ingredients": rows,
                    "other_batch_size": asked,
                }
            else:
                lines = [
                    f"Recipe: {data['dish']} (makes {base} servings). Planned: {target} servings.",
                    rules,
                    "",
                ]
                if fmt == "table":
                    lines += [
                        f"| Ingredient | Recipe amount | Needed for {target} servings | You have |",
                        "|---|---|---|---|",
                    ]
                    lines += [
                        f"| {r['ingredient']} | {r['recipe_amount']} | {r[f'needed_for_{target}_servings']} | {r['you_have']} |"
                        for r in rows
                    ]
                else:
                    lines += [
                        f"- {r['ingredient']}: recipe {r['recipe_amount']}, needed {r[f'needed_for_{target}_servings']}, "
                        f"you have {r['you_have']}"
                        for r in rows
                    ]
                lines += ["", asked]
                state = "\n".join(lines)
            return state, questions, fmt

        def pack(v: int, unit: str) -> str:
            if unit == "each":
                return f"{v}"
            if v >= 1000 and v % 100 == 0 and rng.random() < 0.6:
                big = "kg" if unit == "g" else "L"
                return f"{v / 1000:g} {big}"
            return f"{v} {unit}"

        fmt = rng.choice(["prose", "json", "messages"])
        recipe_lines = [f"{qty(i['amount'], i['unit'])} {i['name']}" for i in data["ingredients"]]
        pantry = {
            i["name"]: (
                "none" if i["packages"] == [0] else " + ".join(pack(v, i["unit"]) for v in i["packages"])
            )
            for i in data["ingredients"]
        }
        if fmt == "json":
            state = {
                "recipe": {"name": data["dish"], "serves": base, "ingredients": recipe_lines},
                "pantry_containers": pantry,
                "plan_servings": target,
                "rules": rules,
            }
        elif fmt == "messages":
            state = [
                {
                    "from": "Mireille",
                    "text": f"Recipe card for {data['dish']}, serves {base}: " + "; ".join(recipe_lines),
                },
                {
                    "from": "Étienne",
                    "text": "What we have: " + "; ".join(f"{k}: {v}" for k, v in pantry.items()),
                },
                {"from": "Mireille", "text": f"We're cooking for {target}. {rules}"},
            ]
        else:
            lines = [f"{data['dish'].capitalize()} (serves {base}):"]
            lines += [f"- {r}" for r in recipe_lines]
            lines += ["", "In the cupboard and fridge:"]
            lines += [f"- {k}: {v}" for k, v in pantry.items()]
            lines += ["", f"Tonight: {target} servings. {rules}"]
            state = "\n".join(lines)
        return state, questions, fmt


GENERATOR = EverydayRulesGenerator()
