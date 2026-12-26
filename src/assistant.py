"""Ask the Data: turns a plain-English question into a query on the validated tables.

This is a transparent rule-based parser, not a language model: it recognises metrics, cities, periods, groups and
breakdowns, builds SQL only from the fixed fragments below (user text is never placed in SQL), and says so when it
does not understand. It therefore cannot invent a number.
"""

import re

from . import config as C
from .business_metrics import inr

EXAMPLES = [
    "Which city loses the most money at night?",
    "What is the most profitable hour?",
    "Does free delivery increase night orders?",
    "Which city has the highest repeat rate?",
    "What happens if night store costs increase by 20%?",
    "What is the plan worth?",
    "Average order value by city at night",
    "Refund rate in Mumbai at night",
    "Do night users order more during the day?",
    "What is the night forecast for Bengaluru?",
    "Should we continue Night Owl?",
]

# name: (patterns, SQL, unit, label)
METRICS = {
    "repeat": (r"repeat|come back|loyal", None, "%", "Night repeat rate"),
    "refund": (r"refund", "100.0 * sum(refund_gmv) / sum(gmv)", "%", "Refund rate"),
    "ontime": (r"on.?time|late\b|delay|punctual", "100.0 * avg(on_time::INT)", "%", "On-time rate"),
    "aov": (r"\baov\b|average order value|basket|order size", "avg(gmv)", "₹", "Average order value"),
    "netgmv": (r"net gmv", "sum(gmv - refund_gmv)", "₹0", "Net GMV"),
    "gmv": (r"\bgmv\b|sales", "sum(gmv)", "₹0", "GMV"),
    "cm": (
        r"margin|profit|los(e|es|ing|s)\b|money|earn|contribution|worst|best",
        "sum(cm) / count(*)",
        "₹",
        "Contribution margin per order",
    ),
    "share": (r"share|proportion|percent.*night", "100.0 * avg(is_night::INT)", "%", "Night share of orders"),
    "orders": (r"orders?\b|demand|volume|how many", "count(*)", "n", "Delivered orders"),
}
DIMS = {
    "city": r"\bcit(y|ies)\b",
    "hour": r"\bhours?\b|time of (day|night)",
    "week": r"\bweek(s|ly)?\b",
    "hour_band": r"hour band",
    "store_id": r"\bstores?\b(?! cost)",
    "period": r"night (vs|versus|and|or) day|day (vs|versus|and|or) night",
    "experiment_group": r"\bgroups?\b|free delivery (vs|versus)|control",
}


def _fmt(v, unit):
    return {"%": f"{v:.2f}%", "₹": inr(v), "₹0": inr(v, 0), "n": f"{v:,.0f}"}[unit]


def _filters(q):
    where, said = ["since_launch"], []
    if re.search(r"all (16|sixteen) weeks|before launch|pre.?launch", q):
        where = ["NOT since_launch"] if "before" in q or "pre" in q else ["true"]
        said.append("before launch" if "NOT" in where[0] else "all 16 weeks")
    cities = sorted({v for k, v in C.CITY_ALIASES.items() if re.search(rf"\b{k}\b", q)})
    if cities:
        where.append("city IN (" + ", ".join(f"'{c}'" for c in cities) + ")")
        said.append(" and ".join(cities))
    if not re.search(DIMS["period"], q):
        if re.search(r"\bnights?\b|midnight|night owl", q):
            where.append("is_night")
            said.append("night orders")
        elif re.search(r"\b(day|daytime)\b", q):
            where.append("NOT is_night")
            said.append("day orders")
    m = re.search(r"\bweek (\d{1,2})\b", q)
    if m:
        where[0] = "true"
        where.append(f"week = {int(m[1])}")
        said.append(f"week {int(m[1])}")
    return where, said or ["all orders since launch"]


def ask(con, question, r):
    """Returns dict(text, table, sql). `r` is the pipeline result, for the experiment and the forecast."""
    q = re.sub(r"\s+", " ", question.lower().replace("’", "'")).strip()
    done = lambda text, table=None, sql=None: dict(text=text, table=table, sql=sql)
    x = r["experiment"].set_index("metric")
    pnl = r["night_pnl"]

    if re.search(r"\bplans?\b|\bfix\b|turn.?around", q):
        v = r["plan"]
        keep = v["orders_must_keep_pct"]
        return done(
            f"**About {inr(v['plan'], 0)} over eight weeks, instead of {inr(v['today'], 0)}.** Charging the fee everywhere adds {inr(v['fee_gain'], 0)}. Cutting Gurugram and Hyderabad to two night "
            f"stores each saves {inr(v['store_gain'], 0)}, if customers move to the stores that stay open. Gurugram must keep {keep['Gurugram']:.0f}% of its night orders and Hyderabad {keep['Hyderabad']:.0f}% "
            f"to break even. Pausing both cities instead would leave {inr(v['pause_instead'], 0)}.",
            r["scenarios"][["city", "total_cm_now", "total_cm_no_free", "total_cm_no_free_half_stores"]],
        )
    if re.search(r"should (we|zippto|i)|recommend|decision|continue|shut|expand", q):
        s = r["scenarios"].set_index("city")
        return done(
            f"**Modify it.** Night Owl loses {inr(-pnl['cm_per_order'])} per order as run today. Free delivery adds orders but costs more than it "
            f"earns, so end it. Bengaluru would then make {inr(s.loc['Bengaluru', 'total_cm_no_free'], 0)} over 8 weeks and Mumbai would sit near "
            f"break-even ({inr(s.loc['Mumbai', 'total_cm_no_free'], 0)}). Gurugram and Hyderabad stay loss-making with four night stores each: "
            "cut them to two, and pause a city if it cannot reach break-even within four weeks.",
            r["scenarios"][
                [
                    "city",
                    "orders_per_store_night",
                    "cm_per_order",
                    "total_cm_now",
                    "total_cm_no_free",
                    "total_cm_no_free_half_stores",
                ]
            ],
        )
    if re.search(r"forecast|predict|next (4|four|month|week)|future", q):
        t = r["fc"]["totals"]
        city = next((v for k, v in C.CITY_ALIASES.items() if re.search(rf"\b{k}\b", q)), "All cities")
        z = t[t["city"] == city].iloc[0]
        return done(
            f"**{city}:** about **{z.next_28_nights:,.0f}** night orders in the next 28 nights (95% range {z.lo95:,.0f} to {z.hi95:,.0f}), against "
            f"{z.last_28_nights:,} in the last 28. This assumes nothing changes, including free delivery.",
            t,
        )
    if re.search(r"break.?even", q):
        t = r["scenarios"][["city", "orders_per_store_night", "break_even_orders_now", "break_even_orders_no_free"]]
        return done(
            "Orders each store needs per night to cover its ₹%s cost, now and without free delivery:"
            % f"{r['costs']['store_night']:,.0f}",
            t,
        )
    if re.search(r"store.*cost|cost.*store", q) and re.search(
        r"what|if|increase|rise|decrease|fall|cut|drop|halv|doubl", q
    ):
        m = re.search(r"(\d+(?:\.\d+)?)\s*(%|percent)", q)
        pct = float(m[1]) if m else 100.0 if "doubl" in q else 50.0 if "halv" in q else 10.0
        if re.search(r"decrease|fall|cut|drop|reduc|halv|lower|cheaper", q):
            pct = -min(pct, 100.0)
        sql = (
            f"SELECT (sum(cm1) FILTER (is_night AND since_launch) - {1 + pct / 100:.4f} * (SELECT sum(store_cost) FROM store_nights))\n"
            "       / count(*) FILTER (is_night AND since_launch) AS night_cm_per_order FROM order_margin"
        )
        new = con.execute(sql).fetchone()[0]
        be = 100 * (pnl["cm1"] / pnl["store_cost"] - 1)
        note = "" if m or "doubl" in q or "halv" in q else " (you gave no figure, so I used 10%)"
        return done(
            f"If night store cost changes by **{pct:+.0f}%**{note}, night margin moves from {inr(pnl['cm_per_order'])} to **{inr(new)} per order**, or "
            f"{inr(new * pnl['orders'], 0)} over the 8 weeks. Nights break even only if store cost falls by {-be:.0f}%, with everything else unchanged.",
            sql=sql,
        )
    if re.search(r"(habit|more (during|by|in) (the )?day|daytime|also order)", q):
        b = r["day_behaviour"]
        z = b.iloc[1]
        return done(
            f"**No.** Night customers placed {z.night_customers:.2f} day orders each since launch; everyone else placed {z.other_customers:.2f} "
            f"(p = {z.p_value:.2f}). This is a comparison of self-selected groups. The randomised result agrees: free delivery did not "
            f"significantly change day orders (p = {x.loc['day_orders', 'p_value']:.2f}).",
            b,
        )
    if re.search(r"free.?delivery|experiment|a/?b test|lift|treatment|control", q):
        n, c, t, w = x.loc["night_orders"], x.loc["conversion"], x.loc["night_cm1"], r["trend"]
        return done(
            f"**Yes, but only for a while, and at a loss.** Night orders per assigned user were {n.free_delivery:.3f} with free delivery and {n.control:.3f} without: "
            f"**+{n.lift_pct:.1f}%** (95% CI {n.lift_ci_low:.1f}% to {n.lift_ci_high:.1f}%). It did not significantly bring in more night customers "
            f"(p = {c.p_value:.2f}). The lift fell from {w['first2_lift_pct']:.0f}% in the first two weeks to {w['last2_lift_pct']:.0f}% in the last two, "
            f"which is not distinguishable from zero. It cost {inr(-t.abs_diff)} of contribution per assigned user.",
            r["experiment"][["label", "unit", "free_delivery", "control", "lift_pct", "p_value"]],
        )

    metric = next((k for k, v in METRICS.items() if re.search(v[0], q)), None)
    dim = next(
        (
            k
            for k in ("hour_band", "period", "city", "store_id", "hour", "week", "experiment_group")
            if re.search(DIMS[k], q) and not (k == "week" and re.search(r"\bweek \d", q))
        ),
        None,
    )
    if metric is None:
        return done(
            "I can't answer that from this dataset. I understand questions about margin, orders, GMV, order value, refunds, on-time delivery, repeat "
            "rate, the free-delivery experiment, store-cost changes and the forecast, by city, hour, week, store or group. Try: *"
            + "*, *".join(EXAMPLES[:4])
            + "*"
        )
    where, said = _filters(q)
    _, expr, unit, label = METRICS[metric]
    if metric == "repeat":
        if dim not in (None, "city", "experiment_group"):
            dim = None
        if "is_night" not in where:
            where = [w for w in where if w != "NOT is_night"] + ["is_night"]
        said = [s for s in said if "orders" not in s] or ["since launch"]
        key = f"{dim}, " if dim else ""
        sql = (
            f"SELECT {key}100.0 * avg((n >= 2)::INT) AS value, count(*) AS night_customers\nFROM (SELECT {key}customer_id, count(*) AS n FROM order_margin\n"
            f"      WHERE {' AND '.join(where)} GROUP BY ALL)" + (f"\nGROUP BY {dim}" if dim else "")
        )
    else:
        extra = (
            ", sum(cm) AS total_margin, count(*) AS orders"
            if metric == "cm"
            else ""
            if metric == "orders"
            else ", count(*) AS orders"
        )
        sql = (
            f"SELECT {dim + ', ' if dim else ''}{expr} AS value{extra}\nFROM order_margin WHERE {' AND '.join(where)}"
            + (f"\nGROUP BY {dim}" if dim else "")
        )
    low = bool(re.search(r"los(e|es|ing|s)\b|worst|lowest|least|fewest|smallest|negative", q))
    if dim:
        sql += f"\nORDER BY {dim if dim == 'week' and not re.search('which|best|worst|highest|lowest', q) else 'value ' + ('ASC' if low else 'DESC')}"
    t = con.execute(sql).df()
    scope = ", ".join(said)
    if t.empty or t["value"].isna().all():
        return done(f"There are no matching orders for {scope}.", sql=sql)
    if not dim:
        text = f"**{label}** ({scope}): **{_fmt(t.value[0], unit)}**"
        if metric == "cm":
            text += f", a total of {inr(t.total_margin[0], 0)} over {t.orders[0]:,} orders"
        return done(text + ".", t, sql)
    name = lambda v: (
        f"{int(v):02d}:00-{int(v) + 1:02d}:00"
        if dim == "hour"
        else f"week {v}"
        if dim == "week"
        else str(v).replace("_", " ")
    )
    top = t.sort_values("value", ascending=low, kind="stable").iloc[0]
    text = f"**{name(top[dim])}** has the {'lowest' if low else 'highest'} {label[0].lower() + label[1:]} ({scope}): **{_fmt(top.value, unit)}**."
    if metric == "cm":
        tot = t.sort_values("total_margin", ascending=low).iloc[0]
        text += (
            f" It is also {'the biggest loss' if low else 'the biggest contributor'} in total ({inr(tot.total_margin, 0)})."
            if tot[dim] == top[dim]
            else f" In total rupees, **{name(tot[dim])}** is {'lowest' if low else 'highest'} ({inr(tot.total_margin, 0)})."
        )
    return done(text, t.rename(columns={"value": label}), sql)
