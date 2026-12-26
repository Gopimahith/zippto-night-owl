"""Contribution margin engine.

Per the cost sheet:   net revenue = gross_margin * (GMV - discount) + delivery fee
Variable margin (cm1) = net revenue - rider cost for that IST hour - packaging
Contribution (cm)     = cm1 - night store cost

Night store cost: every night-enabled store costs a fixed amount for every night since launch. The full
store x night grid is built first, so nights with zero orders are charged too. A store-night's cost is spread over
that store-night's orders; the cost of an empty store-night cannot sit on an order, so it is returned separately
and added to every total.

Refunds: the cost sheet does not say how refunds hit margin, so `cm` follows the cost sheet exactly and two
sensitivities are reported beside it: cm_refund_margin (lose the 22% margin on refunded goods) and
cm_refund_full (goods are also written off, so the whole refund is lost).
"""

import json

import numpy as np
import pandas as pd

from . import config as C


def load_costs():
    sheet = json.loads((C.RAW / "cost_sheet.json").read_text(encoding="utf-8"))
    rider = pd.read_csv(C.RAW / "cost_rider_by_hour.csv").set_index("hour")["rider_cost_per_order"]
    assert sorted(rider.index) == list(range(24)), "rider cost must cover all 24 hours"
    return dict(
        margin=sheet["gross_margin_on_goods"],
        packaging=sheet["packaging_cost_per_order"],
        store_night=sheet["night_store_cost_per_store_per_night_inr"],
        rider=rider,
    )


def store_night_grid(orders, stores, costs):
    """All night-enabled stores x all nights since launch, whether or not they had orders."""
    nights = pd.date_range(C.LAUNCH, orders["order_date"].max(), freq="D")
    s = stores[stores["night_enabled"]][["store_id", "city"]]
    grid = s.merge(pd.DataFrame({"order_date": nights}), how="cross")
    n = orders[orders["is_night"]].groupby(["store_id", "order_date"]).size().rename("orders").reset_index()
    grid = grid.merge(n, how="left", on=["store_id", "order_date"]).fillna({"orders": 0})
    grid["orders"] = grid["orders"].astype(int)
    grid["store_cost"] = costs["store_night"]
    grid["unallocated_cost"] = np.where(grid["orders"] == 0, grid["store_cost"], 0.0)
    grid["week"] = (grid["order_date"] - C.DATA_START).dt.days // 7 + 1
    return grid


def add_margins(orders, stores, costs):
    grid = store_night_grid(orders, stores, costs)
    d = orders.copy()
    d["net_revenue"] = costs["margin"] * (d["gmv"] - d["discount"]) + d["delivery_fee"]
    d["rider_cost"] = d["hour"].map(costs["rider"])
    d["packaging_cost"] = costs["packaging"]
    d["cm1"] = d["net_revenue"] - d["rider_cost"] - d["packaging_cost"]
    per_order = grid[grid["orders"] > 0].assign(store_cost=lambda g: g["store_cost"] / g["orders"])
    d = d.merge(per_order[["store_id", "order_date", "store_cost"]], how="left", on=["store_id", "order_date"])
    d["store_cost"] = d["store_cost"].where(d["is_night"], 0.0).fillna(0.0)
    d["cm"] = d["cm1"] - d["store_cost"]
    d["cm_refund_margin"] = d["cm"] - costs["margin"] * d["refund_gmv"]
    d["cm_refund_full"] = d["cm"] - d["refund_gmv"]
    return d, grid


def summarise(d, by, grid=None):
    """Totals and per-order economics. Costs of empty store-nights are added where `by` can carry them."""
    by = [by] if isinstance(by, str) else list(by)
    g = d.groupby(by, observed=True)
    out = g.agg(
        orders=("order_id", "size"),
        customers=("customer_id", "nunique"),
        gmv=("gmv", "sum"),
        refund_gmv=("refund_gmv", "sum"),
        net_gmv=("net_gmv", "sum"),
        discount=("discount", "sum"),
        delivery_fee=("delivery_fee", "sum"),
        net_revenue=("net_revenue", "sum"),
        rider_cost=("rider_cost", "sum"),
        packaging_cost=("packaging_cost", "sum"),
        cm1=("cm1", "sum"),
        store_cost=("store_cost", "sum"),
        cm=("cm", "sum"),
        cm_refund_margin=("cm_refund_margin", "sum"),
        cm_refund_full=("cm_refund_full", "sum"),
        on_time_pct=("on_time", "mean"),
    ).reset_index()
    if grid is not None and grid["unallocated_cost"].sum() > 0:
        keys = [k for k in by if k in ("city", "week", "order_date", "store_id")]
        if keys:
            extra = grid.groupby(keys)["unallocated_cost"].sum().reset_index()
            out = out.merge(extra, on=keys, how="left").fillna({"unallocated_cost": 0})
            out["store_cost"] += out["unallocated_cost"]
            for c in ["cm", "cm_refund_margin", "cm_refund_full"]:
                out[c] -= out["unallocated_cost"]
            out = out.drop(columns="unallocated_cost")
    out["aov"] = out["gmv"] / out["orders"]
    out["refund_rate_pct"] = 100 * out["refund_gmv"] / out["gmv"]
    out["on_time_pct"] *= 100
    for c in [
        "net_revenue",
        "rider_cost",
        "packaging_cost",
        "cm1",
        "store_cost",
        "cm",
        "cm_refund_margin",
        "cm_refund_full",
    ]:
        out[f"{c}_per_order"] = out[c] / out["orders"]
    return out


def night_totals(d, grid):
    """Night P&L since launch, using the FULL store-night cost pool."""
    n = d[d["is_night"] & d["since_launch"]]
    fixed = grid["store_cost"].sum()
    return dict(
        orders=len(n),
        cm1=n["cm1"].sum(),
        store_cost=fixed,
        cm=n["cm1"].sum() - fixed,
        cm_per_order=(n["cm1"].sum() - fixed) / len(n),
        store_nights=len(grid),
        zero_order_store_nights=int((grid["orders"] == 0).sum()),
    )


def city_scenarios(d, grid, users, costs):
    """What each city's 8 night weeks would have earned under alternative policies.

    'No free delivery' uses the randomised control group's behaviour in that city, scaled to all its users: this is
    what the experiment identifies. 'Half the stores' additionally ASSUMES all demand moves to the remaining stores.
    """
    n = d[d["is_night"] & d["since_launch"]]
    u = users.set_index("customer_id")
    per_user = n.groupby("customer_id").agg(
        orders=("order_id", "size"), cm1=("cm1", "sum"), refund=("refund_gmv", "sum")
    )
    u = u.join(per_user).fillna({"orders": 0, "cm1": 0, "refund": 0})
    rows = []
    for city in C.CITIES:
        x, g = u[u["city"] == city], grid[grid["city"] == city]
        fixed, nights, stores = g["store_cost"].sum(), g["order_date"].nunique(), g["store_id"].nunique()
        ctl = x[x["experiment_group"] == "control"]
        N, m, se = len(x), ctl["cm1"].mean(), ctl["cm1"].std(ddof=1) / np.sqrt(len(ctl))
        cur, no_fee = x["cm1"].sum() - fixed, N * m - fixed
        cm1_now, cm1_ctl = x["cm1"].sum() / x["orders"].sum(), ctl["cm1"].sum() / ctl["orders"].sum()
        rows.append(
            dict(
                city=city,
                night_stores=stores,
                orders_per_store_night=x["orders"].sum() / len(g),
                cm1_per_order=cm1_now,
                cm_per_order=cur / x["orders"].sum(),
                break_even_orders_now=costs["store_night"] / cm1_now,
                control_cm1_per_order=cm1_ctl,
                break_even_orders_no_free=costs["store_night"] / cm1_ctl,
                orders_per_store_night_no_free=N * ctl["orders"].mean() / len(g),
                total_cm_now=cur,
                total_cm_no_free=no_fee,
                no_free_ci_low=no_fee - 1.96 * N * se,
                no_free_ci_high=no_fee + 1.96 * N * se,
                total_cm_no_free_after_refunds=no_fee - costs["margin"] * N * ctl["refund"].mean(),
                total_cm_no_free_half_stores=no_fee + fixed / 2,
                nights=nights,
            )
        )
    return pd.DataFrame(rows)


def policy_base(d, users):
    """Night orders, margin before store cost and refunds in each city under three delivery-fee policies.

    'today' is what happened. 'fee' and 'free' scale the randomised control and free-delivery groups to all users.
    """
    n = d[d["is_night"] & d["since_launch"]]
    per_user = n.groupby("customer_id").agg(
        orders=("order_id", "size"), cm1=("cm1", "sum"), refund=("refund_gmv", "sum")
    )
    u = users.set_index("customer_id").join(per_user).fillna({"orders": 0, "cm1": 0, "refund": 0})
    cols, rows = ["orders", "cm1", "refund"], []
    for city in C.CITIES:
        x = u[u["city"] == city]
        rows.append(dict(city=city, policy="today", **x[cols].sum()))
        for policy, group in [("fee", "control"), ("free", "free_delivery")]:
            rows.append(dict(city=city, policy=policy, **(x.loc[x["experiment_group"] == group, cols].mean() * len(x))))
    return pd.DataFrame(rows)


def simulate(base, grid, costs, policy="fee", stores=None, kept=1.0, store_cost_change=0.0, after_refunds=False):
    """Eight-week night result by city for a chosen policy.

    stores: night stores per city, e.g. {"Gurugram": 2}. Cities left out keep all of theirs.
    kept:   share of night orders kept in a city that closes some, but not all, of its night stores.
    """
    nights = grid["order_date"].nunique()
    out = base[base["policy"] == policy].drop(columns="policy").reset_index(drop=True)
    had = out["city"].map(grid.groupby("city")["store_id"].nunique())
    out["stores"] = out["city"].map(stores or {}).fillna(had).astype(int)
    share = np.where(out["stores"] == 0, 0.0, np.where(out["stores"] < had, kept, 1.0))
    for c in ["orders", "cm1", "refund"]:
        out[c] = out[c] * share
    out["store_cost"] = out["stores"] * nights * costs["store_night"] * (1 + store_cost_change)
    out["cm"] = out["cm1"] - out["store_cost"] - (costs["margin"] * out["refund"] if after_refunds else 0)
    out["orders_per_store_night"] = (out["orders"] / (out["stores"] * nights).where(out["stores"] > 0)).astype(float)
    return out


PLAN_STORES = {"Gurugram": 2, "Hyderabad": 2}


def plan_value(base, scenarios, grid, costs):
    """What the recommended plan would have been worth over the same eight weeks, step by step."""
    total = lambda **k: float(simulate(base, grid, costs, **k)["cm"].sum())
    today, fee, plan = total(policy="today"), total(), total(stores=PLAN_STORES)
    half_width = float(np.sqrt((((scenarios["no_free_ci_high"] - scenarios["no_free_ci_low"]) / 2) ** 2).sum()))
    z = simulate(base, grid, costs, stores=PLAN_STORES).set_index("city")
    return dict(
        today=today,
        fee_gain=fee - today,
        store_gain=plan - fee,
        plan=plan,
        ci_low=plan - half_width,
        ci_high=plan + half_width,
        plan_after_refunds=total(stores=PLAN_STORES, after_refunds=True),
        pause_instead=total(stores={c: 0 for c in PLAN_STORES}),
        orders_must_keep_pct={c: float(100 * z.loc[c, "store_cost"] / z.loc[c, "cm1"]) for c in PLAN_STORES},
    )


def store_cost_sensitivity(d, grid, multipliers=(0, 0.5, 0.8, 1, 1.1, 1.2, 1.5)):
    t = night_totals(d, grid)
    return pd.DataFrame(
        [
            dict(
                store_cost_multiplier=m,
                night_cm_per_order=(t["cm1"] - m * t["store_cost"]) / t["orders"],
                night_cm_total=t["cm1"] - m * t["store_cost"],
            )
            for m in multipliers
        ]
    )
