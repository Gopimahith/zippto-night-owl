"""How safe is the plan to run two night stores instead of four in Gurugram and Hyderabad?

Measured:  orders, margins, store cost, on-time rates and which stores each customer used.
Estimated: the fee effect (from the randomised control group) and the link between store load and on-time delivery.
ASSUMED:   the share of night orders kept after stores close. Nobody has tested it, so it is shown from 70% to 100%.
"""

import numpy as np
import pandas as pd
import statsmodels.api as sm

from . import config as C
from . import unit_economics as ue

KEPT = [0.70, 0.75, 0.80, 0.85, 0.90, 0.95, 1.00]
CUT = list(ue.PLAN_STORES)


def service_quality(d, grid):
    """Does a busier store deliver late more often? Compares the same store on busier and quieter nights.

    Linear model of on-time (0/1) on that store-night's orders, with store, hour and date effects removed. Errors are
    clustered by store-night. This is an association: stores were not made busy at random.
    """
    n = d[d["is_night"] & d["since_launch"]].merge(
        grid[["store_id", "order_date", "orders"]].rename(columns={"orders": "load"}), on=["store_id", "order_date"]
    )
    X = pd.get_dummies(n[["store_id", "hour", "order_date"]].astype(str), drop_first=True, dtype=float)
    X.insert(0, "load", n["load"].astype(float))
    fit = sm.OLS(n["on_time"].astype(float), sm.add_constant(X)).fit(
        cov_type="cluster", cov_kwds={"groups": n.groupby(["store_id", "order_date"]).ngroup()}
    )
    lo, hi = fit.conf_int().loc["load"]
    bands = pd.cut(n["load"], [0, 20, 30, 40, 50, 100], labels=["1-20", "21-30", "31-40", "41-50", "51+"])
    by_load = (
        n.groupby(bands, observed=True)
        .agg(orders=("on_time", "size"), on_time_pct=("on_time", "mean"), minutes=("delivered_minutes", "mean"))
        .rename_axis("orders_per_store_night")
        .reset_index()
    )
    by_load["orders_per_store_night"] = by_load["orders_per_store_night"].astype(str)
    by_load["on_time_pct"] *= 100
    return dict(
        slope=100 * float(fit.params["load"]),  # percentage points of on-time per extra order that night
        slope_low=100 * float(lo),
        slope_high=100 * float(hi),
        p=float(fit.pvalues["load"]),
        by_load=by_load,
        by_city={k: 100 * float(v) for k, v in n.groupby("city")["on_time"].mean().items()},
        by_group={k: 100 * float(v) for k, v in n.groupby("experiment_group")["on_time"].mean().items()},
    )


def store_mixing(d):
    """Do night customers already get deliveries from more than one store? Measured, and relevant to closing stores."""
    n = d[d["is_night"] & d["since_launch"]]
    u = (
        n.groupby(["city", "customer_id"])
        .agg(orders=("order_id", "size"), stores=("store_id", "nunique"))
        .reset_index()
    )
    rows = []
    for city in C.CITIES:
        x = u[u["city"] == city]
        two, four = x[x["orders"] >= 2], x[x["orders"] >= 4]
        rows.append(
            dict(
                city=city,
                customers_2plus_orders=len(two),
                used_2plus_stores_pct=100 * (two["stores"] >= 2).mean(),
                customers_4plus_orders=len(four),
                used_2plus_stores_4plus_pct=100 * (four["stores"] >= 2).mean(),
            )
        )
    return pd.DataFrame(rows)


def retention(base, scenarios, grid, costs, quality, kept=KEPT):
    """The plan's result by city for each share of night orders kept in the two cities that close stores."""
    s = scenarios.set_index("city")
    full = ue.simulate(base, grid, costs).set_index("city")  # fee charged, all 16 stores
    today = ue.simulate(base, grid, costs, "today").set_index("city")
    rows = []
    for k in kept:
        z = ue.simulate(base, grid, costs, stores=ue.PLAN_STORES, kept=k).set_index("city")
        r = ue.simulate(base, grid, costs, stores=ue.PLAN_STORES, kept=k, after_refunds=True).set_index("city")
        for city in C.CITIES:
            share = k if city in CUT else 1.0
            half = share * (s.loc[city, "no_free_ci_high"] - s.loc[city, "no_free_ci_low"]) / 2
            more = z.loc[city, "orders_per_store_night"] - today.loc[city, "orders_per_store_night"]
            rows.append(
                dict(
                    kept_pct=round(100 * k),
                    city=city,
                    stores=int(z.loc[city, "stores"]),
                    orders=z.loc[city, "orders"],
                    lost_orders=full.loc[city, "orders"] - z.loc[city, "orders"],
                    orders_per_store_night=z.loc[city, "orders_per_store_night"],
                    contribution_before_stores=z.loc[city, "cm1"],
                    store_cost=z.loc[city, "store_cost"],
                    profit=z.loc[city, "cm"],
                    profit_low=z.loc[city, "cm"] - half,
                    profit_high=z.loc[city, "cm"] + half,
                    profit_after_refunds=r.loc[city, "cm"],
                    on_time_pct=quality["by_city"][city] + quality["slope"] * more,
                    on_time_low=quality["by_city"][city]
                    + min(quality["slope_low"] * more, quality["slope_high"] * more),
                    on_time_high=quality["by_city"][city]
                    + max(quality["slope_low"] * more, quality["slope_high"] * more),
                )
            )
    return pd.DataFrame(rows)


def totals(ret):
    """All four cities together, one row per retention level."""
    rows = []
    for k, x in ret.groupby("kept_pct"):
        half = np.sqrt((((x["profit_high"] - x["profit_low"]) / 2) ** 2).sum())
        p = x["profit"].sum()
        rows.append(
            dict(
                kept_pct=k,
                orders=x["orders"].sum(),
                lost_orders=x["lost_orders"].sum(),
                profit=p,
                profit_low=p - half,
                profit_high=p + half,
                profit_after_refunds=x["profit_after_refunds"].sum(),
                on_time_pct=(x["on_time_pct"] * x["orders"]).sum() / x["orders"].sum(),
            )
        )
    return pd.DataFrame(rows)


def limits(base, grid, costs, plan):
    """The retention at which each decision flips, for Gurugram and Hyderabad together."""
    full = ue.simulate(base, grid, costs).set_index("city")
    two = ue.simulate(base, grid, costs, stores=ue.PLAN_STORES).set_index("city")
    cm1, cost = full.loc[CUT, "cm1"].sum(), two.loc[CUT, "store_cost"].sum()
    return dict(
        beats_pausing_pct=100 * cost / cm1,  # below this, closing both cities at night earns more
        programme_zero_pct=100 * (cost - plan["pause_instead"]) / cm1,  # below this, the whole programme loses money
        beats_four_stores_pct=100 * (cm1 - (full.loc[CUT, "store_cost"].sum() - cost)) / cm1,
    )


def day_effect(experiment, users, adjusted):
    """What charging the fee might cost in DAY orders. Not proven: the range includes zero."""
    x = experiment.set_index("metric").loc["day_cm1"]
    n = int((users["experiment_group"] == "free_delivery").sum())
    return dict(
        users=n,
        value=-n * x["abs_diff"],
        low=-n * x["ci_high"],
        high=-n * x["ci_low"],
        p=x["p_value"],
        p_adjusted=adjusted.set_index("metric").loc["day_cm1", "p_value"],
    )


def views(d, base, grid, costs, plan, day):
    """The same plan under stricter accounting. Only the first row follows the cost sheet; the rest are sensitivities."""
    n = d[d["is_night"] & d["since_launch"]]
    m = costs["margin"]
    refund_now = n["refund_gmv"].sum()
    refund_plan = ue.simulate(base, grid, costs, stores=ue.PLAN_STORES)["refund"].sum()
    rows = [
        ("Cost sheet (headline)", "Follows the cost sheet", plan["today"], plan["plan"]),
        (
            "Refunds: 22% margin lost",
            "Sensitivity",
            plan["today"] - m * refund_now,
            plan["plan"] - m * refund_plan,
        ),
        ("Refunds: goods written off", "Sensitivity", plan["today"] - refund_now, plan["plan"] - refund_plan),
        ("Possible loss of day orders", "Sensitivity, not proven", plan["today"], plan["plan"] + day["value"]),
        (
            "Refund margin and day orders together",
            "Sensitivity, not proven",
            plan["today"] - m * refund_now,
            plan["plan"] - m * refund_plan + day["value"],
        ),
    ]
    low = ue.simulate(base, grid, costs, stores=ue.PLAN_STORES, kept=KEPT[0], after_refunds=True)["cm"].sum()
    rows.append(
        (
            f"Both, and only {100 * KEPT[0]:.0f}% of orders kept",
            "Sensitivity, not proven",
            plan["today"] - m * refund_now,
            low + day["value"],
        )
    )
    out = pd.DataFrame(rows, columns=["view", "status", "today", "plan"])
    out["improvement"] = out["plan"] - out["today"]
    return out


def refund_range(users, costs):
    """Night refunds are rare and lumpy, so give the lost margin with a 95% range (by customer, not by order)."""
    x = users["night_refund_gmv"]
    total, half = x.sum(), 1.96 * np.sqrt(len(x)) * x.std(ddof=1)
    orders = users["night_orders"].sum()
    f = lambda v: costs["margin"] * v / orders
    return dict(per_order=f(total), low=f(total - half), high=f(total + half))


def run(r):
    d, grid, costs, base = r["orders"], r["grid"], r["costs"], r["policy_base"]
    q = service_quality(d, grid)
    ret = retention(base, r["scenarios"], grid, costs, q)
    day = day_effect(r["experiment"], r["users"], r["adjusted"])
    return dict(
        quality=q,
        mixing=store_mixing(d),
        retention=ret,
        totals=totals(ret),
        limits=limits(base, grid, costs, r["plan"]),
        day=day,
        views=views(d, base, grid, costs, r["plan"], day),
        refund=refund_range(r["users"], costs),
    )
