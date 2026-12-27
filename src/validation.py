"""Internal checks run inside the pipeline. The third implementation below uses only the Python standard library.

These share this package and its author. The standalone audit is checks/independent_check.py.
"""

import csv
import json
import math
from collections import Counter, defaultdict
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from . import config as C
from . import business_metrics as bm


def answers_stdlib():
    """Recompute all 12 answers with csv + dicts: no pandas, no SQL, no shared code."""
    rd = lambda f: list(csv.DictReader(open(C.RAW / f, encoding="utf-8", newline="")))
    store = {r["store_id"]: r for r in rd("stores.csv")}
    group = {r["customer_id"]: r["experiment_group"] for r in rd("experiment_assignment.csv")}
    rider = {int(r["hour"]): float(r["rider_cost_per_order"]) for r in rd("cost_rider_by_hour.csv")}
    cost = json.loads((C.RAW / "cost_sheet.json").read_text(encoding="utf-8"))
    launch = datetime(2026, 9, 28)
    seen, refunds, orders, rows, utc = set(), defaultdict(float), {}, 0, 0
    for r in rd("orders.csv"):
        rows += 1
        z = r["created_at"].endswith("Z")
        utc += z
        if r["order_id"] in seen:
            continue
        seen.add(r["order_id"])
        if r["is_test"] == "True":
            continue
        if r["status"] == "REFUNDED":
            refunds[r["order_id"][:-2]] -= float(r["gmv"])
        elif r["status"] == "DELIVERED":
            t = datetime.strptime(r["created_at"].replace("T", " ").replace("Z", ""), "%Y-%m-%d %H:%M:%S")
            orders[r["order_id"]] = (t + timedelta(minutes=330) if z else t, store[r["store_id"]]["city"], r)
    S = {p: Counter() for p in ("night", "day")}
    net, ncity, ccity, cust, grp, last = Counter(), Counter(), Counter(), Counter(), Counter(), launch
    for oid, (t, city, r) in orders.items():
        if t < launch:
            continue
        last = max(last, t)
        p, gmv = ("night" if t.hour < 4 else "day"), float(r["gmv"])
        cm1 = (
            cost["gross_margin_on_goods"] * (gmv - float(r["discount"]))
            + float(r["delivery_fee"])
            - rider[t.hour]
            - cost["packaging_cost_per_order"]
        )
        S[p].update(
            n=1,
            gmv=gmv,
            ref=refunds.get(oid, 0.0),
            cm1=cm1,
            ok=float(r["delivered_minutes"]) <= float(r["promised_minutes"]),
        )
        net[city] += gmv - refunds.get(oid, 0.0)
        if p == "night":
            ncity[city] += 1
            ccity[city] += cm1
            cust[r["customer_id"]] += 1
            grp[group[r["customer_id"]]] += 1
    nights = (last.date() - launch.date()).days + 1
    unit = cost["night_store_cost_per_store_per_night_inr"] * nights
    n_st = Counter(s["city"] for s in store.values() if s["night_enabled"] == "True")
    N, D, sz = S["night"], S["day"], Counter(group.values())
    f, c = grp["free_delivery"] / sz["free_delivery"], grp["control"] / sz["control"]
    both = lambda fn: {"night": fn(N), "day": fn(D)}
    return {
        1: len(orders),
        2: dict(net.most_common()),
        3: 100 * N["n"] / (N["n"] + D["n"]),
        4: both(lambda x: x["gmv"] / x["n"]),
        5: both(lambda x: 100 * x["ok"] / x["n"]),
        6: {"night": (N["cm1"] - unit * sum(n_st.values())) / N["n"], "day": D["cm1"] / D["n"]},
        7: dict(sorted(((k, (ccity[k] - unit * n_st[k]) / ncity[k]) for k in ncity), key=lambda x: x[1])),
        8: 100 * sum(v >= 2 for v in cust.values()) / len(cust),
        9: both(lambda x: 100 * x["ref"] / x["gmv"]),
        10: rows - len(seen),
        11: utc,
        12: {"free_delivery": f, "control": c, "lift_pct": 100 * (f / c - 1)},
    }


def same(a, b, tol=1e-6):
    if isinstance(a, dict):
        return list(a) == list(b) and all(same(a[k], b[k], tol) for k in a)
    if isinstance(a, (list, tuple)):
        return len(a) == len(b) and all(same(i, j, tol) for i, j in zip(a, b))
    if isinstance(a, str):
        return a == b
    return math.isclose(a, b, rel_tol=tol, abs_tol=tol)


def run_checks(r, con, std=None):
    """r = pipeline results. Returns a table of named checks; the pipeline stops if any fails."""
    rows = []
    add = lambda name, ok, detail="": rows.append(dict(check=name, passed=bool(ok), detail=str(detail)))
    std = std or answers_stdlib()
    for i in range(1, 13):
        add(
            f"Q{i}: SQL = pandas = standard library",
            same(r["sql"][i], r["py"][i]) and same(r["sql"][i], std[i]),
            r["sql"][i],
        )

    d, grid, stg = r["orders"], r["grid"], r["staging"]
    add(
        "Row flow reconciles (raw = dup + test + refund + cancelled + delivered)",
        len(stg) == r["audit"]["rows_removed"].sum() + len(d),
        f"{len(stg)} raw, {len(d)} delivered",
    )
    t = (
        pd.Series(
            pd.to_datetime(["2026-10-01 18:29:59", "2026-10-01 18:30:00", "2026-10-01 22:29:59", "2026-10-01 22:30:00"])
        )
        + C.IST_OFFSET
    )
    add(
        "Midnight boundary: 18:30-22:30 UTC is night in IST",
        list(t.dt.hour < 4) == [False, True, True, False],
        list(t.dt.strftime("%H:%M:%S")),
    )
    same_t = stg.groupby("order_id")["created_ist"].nunique().max()
    add("Duplicate copies agree on time after IST conversion", same_t == 1, "proves 'Z' really means UTC")
    add("No night orders before launch or from stores closed at night", (d["is_night"] & ~d["since_launch"]).sum() == 0)
    add(
        "Store-night grid = 16 stores x 56 nights",
        len(grid) == 16 * 56 == con.execute("select count(*) from store_nights").fetchone()[0],
        len(grid),
    )
    add(
        "Allocated + unallocated store cost = full cost pool",
        math.isclose(d["store_cost"].sum() + grid["unallocated_cost"].sum(), grid["store_cost"].sum()),
        f"₹{grid['store_cost'].sum():,.0f}",
    )
    add(
        "Order-level margins equal SQL margins",
        math.isclose(d["cm"].sum(), con.execute("select sum(cm) from order_margin").fetchone()[0], rel_tol=1e-9),
    )
    add(
        "Refunds are not double counted",
        math.isclose(
            d["refund_gmv"].sum(), con.execute("select sum(refund_gmv) from stg_refunds").fetchone()[0], rel_tol=1e-9
        )
        and len(r["refunds"]) == (d["refund_gmv"] > 0).sum(),
    )

    u, x = r["users"], r["experiment"].set_index("metric")
    q = bm.parse_queries(C.SQL / "experiment_analysis.sql")
    s = con.execute(q["summary"]).df().set_index("experiment_group")
    for m, col, k in [
        ("conversion", "conversion", 100),
        ("repeat_itt", "repeat_2plus", 100),
        ("night_orders", "night_orders_per_user", 1),
        ("day_orders", "day_orders_per_user", 1),
        ("night_cm1", "night_cm1_per_user", 1),
        ("total_cm1", "total_cm1_per_user", 1),
    ]:
        add(
            f"Experiment {m}: SQL = pandas",
            all(math.isclose(x.loc[m, g], k * s.loc[g, col], rel_tol=1e-9) for g in s.index),
        )
    add("Experiment denominators = all assigned users", len(u) == 42000 == s["users"].sum(), s["users"].to_dict())
    w = r["weekly"]
    wq = con.execute(q["weekly"]).df().pivot(index="week", columns="experiment_group", values="night_orders_per_user")
    add(
        "Weekly lift: SQL = pandas",
        np.allclose(wq["free_delivery"].to_numpy(float), w["free_delivery"])
        and np.allclose(wq["control"].to_numpy(float), w["control"]),
    )
    width = (x["ci_high"] - x["ci_low"]) / (x["boot_ci_high"] - x["boot_ci_low"])
    add(
        "Analytic and bootstrap CIs agree (width within 10%)",
        width.between(0.9, 1.1).all(),
        f"width ratios {width.min():.3f}-{width.max():.3f}",
    )
    rng = np.random.default_rng(C.SEED)
    y, g = u["night_orders"].to_numpy(), (u["experiment_group"] == "free_delivery").to_numpy()
    obs, tot, nt = y[g].mean() - y[~g].mean(), y.sum(), g.sum()
    perm = []
    for _ in range(2000):
        a = y[rng.permutation(len(y))[:nt]].sum()
        perm.append(a / nt - (tot - a) / (len(y) - nt))
    p = (1 + (np.abs(perm) >= abs(obs)).sum()) / 2001
    add(
        "Permutation test confirms night-order lift",
        p < 0.01,
        f"p = {p:.4f} (2,000 shuffles; 0.0005 is the minimum possible)",
    )
    aa = _mean_p(u, "pre_orders")
    add("A/A check: orders per user did not differ before launch", aa > 0.05, f"p = {aa:.3f}")
    j = r["adjusted"].set_index("metric")
    ok = all(x.loc[m, "ci_low"] <= j.loc[m, "adjusted_diff"] <= x.loc[m, "ci_high"] for m in j.index)
    add(
        "Covariate-adjusted effects lie inside the unadjusted CIs",
        ok,
        "imbalance in tenure / prior activity does not drive results",
    )
    s, v = r["scenarios"].set_index("city"), r["plan"]
    keep, cut = ["Bengaluru", "Mumbai"], ["Gurugram", "Hyderabad"]
    by_hand = s.loc[keep, "total_cm_no_free"].sum() + s.loc[cut, "total_cm_no_free_half_stores"].sum()
    ok = math.isclose(v["today"], r["night_pnl"]["cm"]) and math.isclose(v["plan"], by_hand)
    ok = ok and math.isclose(v["today"] + v["fee_gain"] + v["store_gain"], v["plan"])
    add(
        "Plan value: simulator = city scenarios = night P&L",
        ok,
        f"₹{v['today']:,.0f} today, ₹{v['plan']:,.0f} under the plan",
    )
    q = bm.parse_queries(C.SQL / "store_plan.sql")
    z, k = con.execute(q["retention"]).df(), r["store_plan"]["retention"].sort_values(["kept_pct", "city"])
    add(
        "Store plan at 70% to 100% retention: SQL = pandas",
        all(np.allclose(z[c].to_numpy(float), k[c].to_numpy(float)) for c in ["orders", "lost_orders", "profit"]),
        f"{len(z)} city results",
    )
    z, k = con.execute(q["on_time_by_load"]).df(), r["store_plan"]["quality"]["by_load"]
    m, j = con.execute(q["store_mixing"]).df(), r["store_plan"]["mixing"].sort_values("city")
    c = "used_2plus_stores_4plus_pct"
    add(
        "On-time by store load and store mixing: SQL = pandas",
        np.allclose(z["on_time_pct"].to_numpy(float), k["on_time_pct"]) and np.allclose(m[c].to_numpy(float), j[c]),
    )
    return pd.DataFrame(rows)


def _mean_p(u, c):
    from scipy import stats

    return stats.ttest_ind(
        u.loc[u["experiment_group"] == "free_delivery", c],
        u.loc[u["experiment_group"] == "control", c],
        equal_var=False,
    ).pvalue
