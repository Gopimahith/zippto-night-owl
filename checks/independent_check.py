"""Standalone audit of the published numbers.    python checks/independent_check.py

Imports nothing from src/ or sql/. It reads the raw files with the Python standard library, uses exact decimal
arithmetic instead of floating point, and compares its results with outputs/summary.json.

Two kinds of check:
  SOURCE  a fact visible in the raw data that would be false if our cleaning rule were wrong.
  RECALC  the published number worked out again by a different route.

Limit: the same AI wrote this file and the pipeline. It catches coding mistakes, not a shared misreading of the brief.
outputs/hand_check_sheet.csv lists real orders for a person to work through by hand.
"""

import csv
import json
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal as Dec
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW, OUT = ROOT / "data" / "raw", ROOT / "outputs"
IST = timezone(timedelta(hours=5, minutes=30))
LAUNCH = datetime(2026, 9, 28, tzinfo=IST)


def read(name):
    with open(RAW / name, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def ist(text):
    t = datetime.fromisoformat(text)
    return t.astimezone(IST) if t.tzinfo else t.replace(tzinfo=IST)


def audit():
    published = json.loads((OUT / "summary.json").read_text(encoding="utf-8"))
    ans, pnl = published["answers"], published["night_pnl"]
    raw = read("orders.csv")
    stores = {r["store_id"]: r for r in read("stores.csv")}
    open_at_night = {s for s, r in stores.items() if r["night_enabled"] == "True"}
    group = {r["customer_id"]: r["experiment_group"] for r in read("experiment_assignment.csv")}
    rider = {int(r["hour"]): Dec(r["rider_cost_per_order"]) for r in read("cost_rider_by_hour.csv")}
    cost = json.loads((RAW / "cost_sheet.json").read_text(encoding="utf-8"), parse_float=Dec)
    rate, pack = cost["gross_margin_on_goods"], cost["packaging_cost_per_order"]
    per_night = cost["night_store_cost_per_store_per_night_inr"]
    rows = []

    def add(area, kind, claim, found, want=None, ok=None):
        good = ok if want is None else abs(float(found) - float(want)) <= 1e-6 * max(1, abs(float(want)))
        shown = lambda v: (
            "" if v is None else f"{float(v):,.4f}".rstrip("0").rstrip(".") if not isinstance(v, str) else v
        )
        rows.append(
            dict(area=area, type=kind, claim=claim, found=shown(found), published=shown(want), passed=bool(good))
        )

    # ---- duplicates
    copies = defaultdict(list)
    for r in raw:
        copies[r["order_id"]].append(r)
    repeated = [v for v in copies.values() if len(v) > 1]
    extra = sum(len(v) - 1 for v in repeated)
    fields = ["customer_id", "store_id", "rider_id", "status", "gmv", "discount", "delivery_fee", "is_test"]
    clash = sum(any(x[f] != v[0][f] for x in v for f in fields) for v in repeated)
    add("Duplicates", "RECALC", "Raw rows minus distinct order IDs", extra, ans["10"])
    add("Duplicates", "SOURCE", "Copies that disagree on customer, store, rider, status or money", clash, 0)

    # ---- timezone
    mixed = [v for v in repeated if len({x["created_at"].endswith("Z") for x in v}) == 2]
    off = sum(len({ist(x["created_at"]) for x in v}) != 1 for v in mixed)
    add(
        "Timezone",
        "RECALC",
        "Raw rows whose time ends in Z",
        sum(r["created_at"].endswith("Z") for r in raw),
        ans["11"],
    )
    add(
        "Timezone",
        "SOURCE",
        f"Of {len(mixed):,} orders stored in both UTC and IST, pairs that do not match after converting",
        off,
        0,
    )

    one = [v[0] for v in copies.values()]
    sales = [dict(r, t=ist(r["created_at"])) for r in one if r["status"] == "DELIVERED" and r["is_test"] != "True"]
    impossible = lambda hour_of, before: sum(
        hour_of(r).hour < 4 and (before(r) or r["store_id"] not in open_at_night) for r in sales
    )
    right = impossible(lambda r: r["t"], lambda r: r["t"] < LAUNCH)
    as_written = lambda r: datetime.fromisoformat(r["created_at"]).replace(tzinfo=IST)
    wrong = impossible(as_written, lambda r: as_written(r) < LAUNCH)
    add(
        "Timezone",
        "SOURCE",
        "Impossible night orders (before launch, or at a store closed at night) after converting",
        right,
        0,
    )
    add("Timezone", "SOURCE", "The same count if UTC were ignored: many, so the rule matters", wrong, ok=wrong > 1000)
    add("Timezone", "RECALC", "Delivered orders after cleaning", len(sales), ans["1"])

    # ---- refunds
    by_id = {r["order_id"]: r for r in sales}
    refunds = [r for r in one if r["status"] == "REFUNDED" and r["is_test"] != "True"]
    parent = lambda r: by_id.get(r["order_id"].removesuffix("-R"))
    add("Refunds", "SOURCE", "Refunds with no delivered parent order", sum(parent(r) is None for r in refunds), 0)
    late = sum(ist(r["created_at"]) - parent(r)["t"] != timedelta(hours=6) for r in refunds if parent(r))
    add(
        "Refunds", "SOURCE", f"Of {len(refunds):,} refunds, rows not stamped exactly six hours after the order", late, 0
    )
    too_big = sum(-Dec(r["gmv"]) > Dec(parent(r)["gmv"]) for r in refunds if parent(r))
    add("Refunds", "SOURCE", "Refunds larger than the order they belong to", too_big, 0)
    back = defaultdict(Dec)
    for r in refunds:
        back[r["order_id"].removesuffix("-R")] -= Dec(r["gmv"])

    # ---- revenue and margin, in exact decimals
    since = [r for r in sales if r["t"] >= LAUNCH]
    night = [r for r in since if r["t"].hour < 4]
    day = [r for r in since if r["t"].hour >= 4]
    total = lambda rs, f: sum((f(r) for r in rs), Dec(0))
    gmv = lambda r: Dec(r["gmv"])
    before_stores = lambda r: rate * (gmv(r) - Dec(r["discount"])) + Dec(r["delivery_fee"]) - rider[r["t"].hour] - pack
    for city, want in ans["2"].items():
        mine = [r for r in since if stores[r["store_id"]]["city"] == city]
        add(
            "Revenue",
            "RECALC",
            f"Net GMV, {city} (city taken from the store, not the typed name)",
            total(mine, lambda r: gmv(r) - back.get(r["order_id"], Dec(0))),
            want,
        )
    for name, rs in [("night", night), ("day", day)]:
        add(
            "Refunds",
            "RECALC",
            f"Refund rate, {name} (%)",
            100 * total(rs, lambda r: back.get(r["order_id"], Dec(0))) / total(rs, gmv),
            ans["9"][name],
        )
    add("Margin", "RECALC", "Night margin before store cost (₹)", total(night, before_stores), pnl["cm1"])
    add("Margin", "RECALC", "Day margin per order (₹)", total(day, before_stores) / len(day), ans["6"]["day"])

    # ---- store-nights, from the calendar rather than from the orders
    nights = (date(2026, 11, 22) - date(2026, 9, 28)).days + 1
    pool = per_night * nights * len(open_at_night)
    seen = Counter((r["store_id"], r["t"].date()) for r in night)
    add(
        "Store cost",
        "RECALC",
        f"{len(open_at_night)} stores x {nights} calendar nights x ₹{per_night} (₹)",
        pool,
        pnl["store_cost"],
    )
    add(
        "Store cost",
        "SOURCE",
        "Store-nights with no order (each would still be charged)",
        nights * len(open_at_night) - len(seen),
        pnl["zero_order_store_nights"],
    )
    shared = sum((per_night / n * n for n in seen.values()), Dec(0))
    add("Store cost", "RECALC", "Cost shared out order by order adds back to the full bill (₹)", shared, pool)
    add(
        "Margin",
        "RECALC",
        "Night margin per order after store cost (₹)",
        (total(night, before_stores) - pool) / len(night),
        ans["6"]["night"],
    )

    # ---- experiment
    size, placed = Counter(group.values()), Counter(group[r["customer_id"]] for r in night)
    for g in ("free_delivery", "control"):
        add(
            "Experiment",
            "RECALC",
            f"Night orders per assigned user, {g.replace('_', ' ')}",
            placed[g] / size[g],
            ans["12"][g],
        )
    paid = {g: {Dec(r["delivery_fee"]) for r in night if group[r["customer_id"]] == g} for g in size}
    ok = paid["free_delivery"] == {Dec(0)} and paid["control"] == {Dec(25)}
    add(
        "Experiment",
        "SOURCE",
        "Free group always paid ₹0 at night and control always paid ₹25",
        "yes" if ok else str({k: sorted(map(str, v)) for k, v in paid.items()}),
        ok=ok,
    )

    # ---- how the duplicate answer would change under other readings of the question
    exact = len(raw) - len({tuple(r.values()) for r in raw})
    kept_kind = lambda r: r["status"] == "DELIVERED" and r["is_test"] != "True"
    delivered_only = sum(len(v) - 1 for v in repeated if kept_kind(v[0]))
    readings = {
        "all rows (published)": extra,
        "delivered, non-test orders only": delivered_only,
        "exact copies only": exact,
    }
    return rows, readings, hand_sheet(night, day, copies, back, seen, rider, rate, pack, per_night, stores)


def hand_sheet(night, day, copies, back, seen, rider, rate, pack, per_night, stores):
    """Orders a person can check with the raw file and a calculator. Chosen by rule: the first by ID of each kind."""
    pick, night, day = [], sorted(night, key=lambda r: r["order_id"]), sorted(day, key=lambda r: r["order_id"])
    first = lambda rs, f: next(r for r in rs if f(r) and r not in pick)
    is_utc = lambda r: r["created_at"].endswith("Z")
    for rs, f in [
        (night, is_utc),
        (night, lambda r: not is_utc(r)),
        (night, lambda r: r["order_id"] in back),
        (night, lambda r: len(copies[r["order_id"]]) > 1),
        (night, lambda r: Dec(r["discount"]) > 0),
        (night, lambda r: r["delivery_fee"] == "25.0"),
        (day, is_utc),
        (day, lambda r: r["order_id"] in back),
    ]:
        pick.append(first(rs, f))
    out = []
    for r in pick:
        is_night, n = r["t"].hour < 4, seen.get((r["store_id"], r["t"].date()))
        share = per_night / n if is_night else Dec(0)
        margin = (
            rate * (Dec(r["gmv"]) - Dec(r["discount"])) + Dec(r["delivery_fee"]) - rider[r["t"].hour] - pack - share
        )
        out.append(
            {
                "order_id": r["order_id"],
                "raw created_at": r["created_at"],
                "raw city": r["city"],
                "store_id": r["store_id"],
                "gmv": r["gmv"],
                "discount": r["discount"],
                "delivery_fee": r["delivery_fee"],
                "expected IST time": r["t"].strftime("%Y-%m-%d %H:%M:%S"),
                "expected period": "night" if is_night else "day",
                "expected city": stores[r["store_id"]]["city"],
                "expected refund": str(back.get(r["order_id"], Dec(0))),
                "rider cost that hour": str(rider[r["t"].hour]),
                "orders at that store that night": n if is_night else "",
                "expected margin": f"{margin:.2f}",
                "my margin": "",
                "checked by": "",
            }
        )
    return out


def save(path, rows):
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, rows[0].keys())
        w.writeheader()
        w.writerows(rows)


def main():
    rows, readings, sheet = audit()
    save(OUT / "independent_checks.csv", rows)
    save(OUT / "duplicate_readings.csv", [dict(reading=k, rows_removed=v) for k, v in readings.items()])
    target = OUT / "hand_check_sheet.csv"
    done = target.exists() and any(r["checked by"] for r in csv.DictReader(open(target, encoding="utf-8-sig")))
    if not done:  # never overwrite a person's own notes
        save(target, sheet)
    for r in rows:
        print("ok  " if r["passed"] else "FAIL", f"{r['type']:6} {r['area']:11} {r['claim']}: {r['found']}")
    print("Duplicate rows by reading:", readings)
    print(f"{sum(r['passed'] for r in rows)} of {len(rows)} independent checks passed")
    return all(r["passed"] for r in rows)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(0 if main() else 1)
