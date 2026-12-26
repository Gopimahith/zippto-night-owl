"""The 12 answers, computed twice: SQL (DuckDB from raw CSVs) and pandas (src/data_cleaning + src/unit_economics)."""

import re

import duckdb
import pandas as pd

from . import config as C

QUESTIONS = {
    1: "How many delivered orders are there after cleaning (all 16 weeks)?",
    2: "Net GMV (GMV minus refunds) by city since launch, ranked",
    3: "Share of orders since launch that are night orders (%)",
    4: "Average order value (GMV) of night and day orders since launch",
    5: "On-time % for night and day orders since launch",
    6: "Contribution margin per order for night and day orders since launch",
    7: "Which city has the most negative contribution margin per night order?",
    8: "Night repeat rate: % of night customers with 2 or more night orders",
    9: "Refund rate (refunded GMV as % of GMV) for night and day orders since launch",
    10: "How many duplicate order rows were removed?",
    11: "How many raw rows have timestamps in UTC?",
    12: "Night orders per assigned user, free delivery vs control since launch, and % lift",
}


def parse_queries(path):
    parts = re.split(r"^-- name:\s*(\w+)\s*$", path.read_text(encoding="utf-8"), flags=re.M)
    return {parts[i]: parts[i + 1].strip().rstrip(";") for i in range(1, len(parts), 2)}


def connect():
    """In-memory DuckDB with raw, staging, clean and margin tables built from the raw CSVs by SQL alone."""
    C.ensure_raw()
    con = duckdb.connect()
    con.execute(
        (C.SQL / "cleaning.sql").read_text(encoding="utf-8").replace("{raw}", C.RAW.as_posix().replace("'", "''"))
    )
    return con


def answers_sql(con):
    q = parse_queries(C.SQL / "business_questions.sql")
    r = {i: con.execute(q[f"Q{i}"]).df() for i in range(1, 13)}
    nd = lambda i: {"night": float(r[i].night[0]), "day": float(r[i].day[0])}
    return {
        1: int(r[1].iloc[0, 0]),
        2: dict(zip(r[2].city, r[2].net_gmv.astype(float))),
        3: float(r[3].iloc[0, 0]),
        4: nd(4),
        5: nd(5),
        6: nd(6),
        7: dict(zip(r[7].city, r[7].cm_per_night_order.astype(float))),
        8: float(r[8].repeat_pct[0]),
        9: nd(9),
        10: int(r[10].iloc[0, 0]),
        11: int(r[11].iloc[0, 0]),
        12: {k: float(r[12][k][0]) for k in ["free_delivery", "control", "lift_pct"]},
    }, q


def answers_python(clean, grid, stg, users):
    """`clean` must already carry margins (unit_economics.add_margins)."""
    p = clean[clean["since_launch"]]
    n, d = p[p["is_night"]], p[~p["is_night"]]
    nd = lambda f: {"night": float(f(n)), "day": float(f(d))}
    per_cust = n["customer_id"].value_counts()
    fixed = grid.groupby("city")["store_cost"].sum()
    city = n.groupby("city").agg(cm1=("cm1", "sum"), k=("order_id", "size"))
    size = users["experiment_group"].value_counts()
    npu = n["experiment_group"].value_counts() / size
    f, c = float(npu["free_delivery"]), float(npu["control"])
    return {
        1: len(clean),
        2: p.groupby("city")["net_gmv"].sum().sort_values(ascending=False).to_dict(),
        3: float(100 * p["is_night"].mean()),
        4: nd(lambda x: x["gmv"].mean()),
        5: nd(lambda x: 100 * x["on_time"].mean()),
        6: {"night": float((n["cm1"].sum() - grid["store_cost"].sum()) / len(n)), "day": float(d["cm1"].mean())},
        7: ((city["cm1"] - fixed) / city["k"]).sort_values().to_dict(),
        8: float(100 * (per_cust >= 2).mean()),
        9: nd(lambda x: 100 * x["refund_gmv"].sum() / x["gmv"].sum()),
        10: int(stg["is_duplicate"].sum()),
        11: int(stg["is_utc"].sum()),
        12: {"free_delivery": f, "control": c, "lift_pct": 100 * (f / c - 1)},
    }


def inr(v, k=2):
    return f"{'-' if v < 0 else ''}₹{abs(v):,.{k}f}"


def answer_table(a, queries, clean, grid):
    """Human-readable table. Every number is formatted from `a`; none is typed in."""
    p = clean[clean["since_launch"]]
    nn, nday = int(p["is_night"].sum()), int((~p["is_night"]).sum())
    nc = p[p["is_night"]]["customer_id"].nunique()
    worst = next(iter(a[7]))
    nd = lambda i, f: f"Night {f(a[i]['night'])}; Day {f(a[i]['day'])}"
    pct = lambda v: f"{v:.2f}%"
    ans = {
        1: f"{a[1]:,} orders",
        2: "; ".join(f"{i}. {c} ₹{v:,.2f}" for i, (c, v) in enumerate(a[2].items(), 1)),
        3: f"{a[3]:.2f}%",
        4: nd(4, inr),
        5: nd(5, pct),
        6: nd(6, inr),
        7: f"{worst} ({inr(a[7][worst])} per night order). "
        + "; ".join(f"{c} {inr(v)}" for c, v in list(a[7].items())[1:]),
        8: f"{a[8]:.2f}%",
        9: nd(9, pct),
        10: f"{a[10]:,} rows",
        11: f"{a[11]:,} rows",
        12: f"Free delivery {a[12]['free_delivery']:.4f}; Control {a[12]['control']:.4f}; Lift +{a[12]['lift_pct']:.2f}%",
    }
    zero = int((grid["orders"] == 0).sum())
    why = {
        1: "Raw rows minus duplicates, test orders, refund rows and cancelled orders.",
        2: "GMV minus refunds, with each refund attributed to its parent order's city and time.",
        3: f"Denominator: all {len(p):,} delivered orders since launch; {nn:,} are night.",
        4: f"Mean GMV before discounts. Denominators: {nn:,} night and {nday:,} day orders.",
        5: "delivered_minutes <= promised_minutes. Note the promise is 15 minutes at night and 10 by day, so the two rates are not like for like.",
        6: f"22% x (GMV - discount) + delivery fee - rider - packaging - night store cost. Store cost: 16 stores x 56 nights = {len(grid)} store-nights at ₹2,300, "
        f"of which {zero} had no orders. As the cost sheet defines it, before refunds; refund sensitivities are in the report.",
        7: "Same margin by city; each city carries the full cost of its own store-nights.",
        8: f"Denominator: {nc:,} customers with at least one delivered night order since launch.",
        9: "Refunds follow the parent order's time. Using the refund row's own timestamp (always order + 6h) would wrongly give a much higher night rate.",
        10: "Raw rows minus distinct order_id. Includes duplicated refund, cancelled and test rows.",
        11: "created_at ends in 'Z' (exactly the legacy_pos rows). Counted on raw rows before de-duplication.",
        12: "Denominator: every assigned user, including the ~79% who never ordered at night (intention to treat).",
    }
    return pd.DataFrame(
        [
            {
                "Question number": i,
                "Business question": QUESTIONS[i],
                "Final answer": ans[i],
                "SQL/Python query": queries[f"Q{i}"],
                "Explanation": why[i],
            }
            for i in range(1, 13)
        ]
    )
