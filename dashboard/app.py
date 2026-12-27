"""Zippto Night Owl dashboard.   streamlit run dashboard/app.py"""

import gc
import sys
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import (
    assistant,
    business_metrics as bm,
    config as C,
    experiment_analysis as xa,
    pipeline,
    unit_economics as ue,
)  # noqa: E402

inr = bm.inr
INK, MUTED, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
NIGHT, DAY, FREE, CTRL = "#257de0", "#f47230", "#6a4ce2", "#00b894"
POS, NEG = "#257de0", "#dc3c3d"
SHADE = {"Night": NIGHT, "Day": DAY, "free_delivery": FREE, "control": CTRL}
NAMES = {"free_delivery": "Free delivery", "control": "Control"}

st.set_page_config("Zippto Night Owl", "🦉", layout="wide")
st.markdown(
    """<style>
.block-container{padding-top:2.6rem;max-width:1320px}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(max(165px,var(--w)),1fr));gap:12px;margin:.4rem 0 1.2rem}
.kpi{background:#fff;border:1px solid rgba(11,11,11,.10);border-radius:12px;padding:14px 16px}
.kpi .l{color:#666;font-size:.82rem}.kpi .v{color:#191919;font-size:1.6rem;font-weight:650;line-height:1.3}
.kpi .n{color:#666;font-size:.78rem}.kpi.bad .v{color:#dc3c3d}
.verdict{background:#fff;border:1px solid rgba(11,11,11,.10);border-radius:12px;padding:16px 20px;margin-bottom:1rem;color:#191919;line-height:1.55}
.verdict b.h{font-size:1.15rem;display:block;margin-bottom:4px}
</style>""",
    unsafe_allow_html=True,
)


@st.cache_resource(show_spinner="Cleaning 340,249 raw rows and running the analysis (first load only)...")
def load():
    r = pipeline.compute()
    con = bm.connect()
    r["sql"], r["queries"] = bm.answers_sql(con)
    r["staging"] = r["staging"][["city", "city_raw", "is_duplicate", "is_utc", "is_test", "is_refund"]].copy()
    for k in ("raw", "clean", "refunds"):  # free memory: small hosts have about 1 GB
        del r[k]
    gc.collect()
    return r, con


@st.cache_data(show_spinner=False)
def experiment_for(cities):
    u = R["users"][R["users"]["city"].isin(cities)]
    return (
        (R["experiment"], R["weekly"], R["trend"])
        if len(cities) == 4
        else (xa.results(u, reps=400), *xa.weekly_novelty(u))
    )


R, CON = load()
ORD, GRIDN = R["orders"], R["grid"]


# ---------- helpers ----------
def kpis(items):
    w = {8: "22%", 6: "30%"}.get(len(items), "0px")  # full rows, no orphan cards
    st.markdown(
        f'<div class="kpis" style="--w:{w}">'
        + "".join(
            f'<div class="kpi{" bad" if len(i) > 3 and i[3] else ""}"><div class="l">{i[0]}</div><div class="v">{i[1]}</div><div class="n">{i[2]}</div></div>'
            for i in items
        )
        + "</div>",
        unsafe_allow_html=True,
    )


def style(f, title, y="", x="", h=340, legend=True, prefix="", suffix="", hover="x unified"):
    f.update_layout(
        title=dict(
            text=title,
            font=dict(size=15, color=INK),
            x=0,
            xanchor="left",
            y=1,
            yref="container",
            yanchor="top",
            pad=dict(t=12),
        ),
        height=h,
        margin=dict(l=8, r=16, t=84 if legend else 56, b=8),
        template="plotly_white",
        font=dict(family='system-ui,"Segoe UI",sans-serif', color=MUTED, size=12),
        hovermode=hover,
        bargap=0.35,
        bargroupgap=0.08,
        barcornerradius=4,
        showlegend=legend,
        legend=dict(orientation="h", y=1.02, yanchor="bottom", x=0, title=None),
        paper_bgcolor="#fff",
        plot_bgcolor="#fff",
    )
    f.update_xaxes(title=x, gridcolor=GRID, linecolor=AXIS, showgrid=hover == "y unified", automargin=True)
    f.update_yaxes(title=y, gridcolor=GRID, zerolinecolor=AXIS, showgrid=hover != "y unified", automargin=True)
    (f.update_xaxes if hover == "y unified" else f.update_yaxes)(tickprefix=prefix, ticksuffix=suffix)
    return f


def show(f, table=None, key=None, **kw):
    with st.container(border=True):
        ev = st.plotly_chart(f, width="stretch", key=key, config={"displayModeBar": False}, **kw)
        if table is not None:
            with st.expander("Table view"):
                st.dataframe(pretty(table), hide_index=True, width="stretch")
    return ev


def bars(df, xc, yc, title, fmt=inr, sign=False, horizontal=False, color=NIGHT, **kw):
    col = [(POS if v >= 0 else NEG) for v in df[yc]] if sign else color
    txt = [fmt(v) for v in df[yc]] if len(df) <= 8 else None
    args = dict(
        marker_color=col,
        text=txt,
        textposition="outside",
        cliponaxis=False,
        textfont_color=INK,
        hovertemplate="%{customdata}<extra></extra>",
        customdata=[fmt(v) for v in df[yc]],
    )
    f = go.Figure(
        go.Bar(y=df[xc], x=df[yc], orientation="h", **args) if horizontal else go.Bar(x=df[xc], y=df[yc], **args)
    )
    if horizontal:
        f.update_yaxes(autorange="reversed")
    return style(f, title, legend=False, hover="y unified" if horizontal else "x unified", **kw)


def grouped(df, xc, yc, by, title, order, fmt=lambda v: f"{v:,.1f}", **kw):
    f = go.Figure()
    for k in order:
        s = df[df[by] == k]
        if len(s):
            f.add_bar(
                x=s[xc],
                y=s[yc],
                name=NAMES.get(k, k),
                marker_color=SHADE[k],
                customdata=[fmt(v) for v in s[yc]],
                text=[fmt(v) for v in s[yc]] if df[xc].nunique() <= 5 else None,
                textposition="outside",
                cliponaxis=False,
                textfont_color=INK,
                hovertemplate="%{customdata}",
            )
    return style(f, title, **kw)


def lines(df, xc, yc, by, title, order, fmt=lambda v: f"{v:,.2f}", **kw):
    f = go.Figure()
    for k in order:
        s = df[df[by] == k]
        if len(s):
            f.add_scatter(
                x=s[xc],
                y=s[yc],
                name=NAMES.get(k, k),
                mode="lines+markers",
                line=dict(color=SHADE[k], width=2),
                marker=dict(size=8),
                customdata=[fmt(v) for v in s[yc]],
                hovertemplate="%{customdata}",
            )
    return style(f, title, **kw)


LABELS = {
    "cm": "Margin (₹)",
    "cm_per_order": "Margin / order (₹)",
    "cm1_per_order": "Margin before store cost / order (₹)",
    "store_cost_per_order": "Store cost / order (₹)",
    "aov": "AOV (₹)",
    "gmv": "GMV (₹)",
    "net_gmv": "Net GMV (₹)",
    "refund_gmv": "Refunds (₹)",
    "net_revenue_per_order": "Net revenue / order (₹)",
    "rider_cost_per_order": "Rider / order (₹)",
    "packaging_cost_per_order": "Packaging / order (₹)",
    "p_value": "p",
    "p_holm": "p (Holm)",
    "p_adjusted": "p (adjusted)",
    "ci_low": "CI low",
    "ci_high": "CI high",
    "lift_pct": "Lift %",
    "lift_ci_low": "Lift CI low",
    "lift_ci_high": "Lift CI high",
    "check_no": "#",
    "lo80": "80% low",
    "hi80": "80% high",
    "lo95": "95% low",
    "hi95": "95% high",
    "store_id": "Store",
    "stores": "Night stores",
    "orders_per_store_night": "Orders per store-night",
    "free_delivery": "Free delivery",
}


def pretty(df):
    """Readable column names. Only changes the display."""
    return df.rename(
        columns=lambda c: LABELS.get(
            c,
            str(c)
            .replace("_pct", " %")
            .replace("_", " ")
            .replace("total cm", "total margin")
            .replace(" cm ", " margin ")
            .capitalize()
            if str(c).islower()
            else c,
        )
    )


def round_df(df, k=2):
    return df.round({c: k for c in df.select_dtypes("number").columns})


# ---------- global filters ----------
with st.sidebar:
    st.markdown("### 🦉 Night Owl")
    st.caption("Filters apply to every page unless the page says otherwise.")
    lo, hi = ORD["order_date"].min().date(), ORD["order_date"].max().date()
    f_city = st.multiselect("City", C.CITIES, placeholder="All cities")
    f_date = st.date_input(
        "Date range",
        (C.LAUNCH.date(), hi),
        min_value=lo,
        max_value=hi,
        help="Opens on the 8 weeks since launch (28 Sep 2026).",
    )
    f_week = st.multiselect(
        "Week", list(range(1, 17)), placeholder="All weeks in range", help="Night delivery launched in week 9."
    )
    f_band = st.multiselect("Hour band", C.HOUR_BANDS, placeholder="All hours")
    f_per = st.segmented_control("Night or day", ["Night", "Day"], selection_mode="multi")
    f_grp = st.multiselect(
        "Experiment group", ["free_delivery", "control"], format_func=NAMES.get, placeholder="Both groups"
    )

cities = tuple(c for c in C.CITIES if not f_city or c in f_city)
if len(f_date) != 2:
    st.info("Choose an end date to continue.")
    st.stop()
mask = ORD["city"].isin(cities) & ORD["order_date"].between(pd.Timestamp(f_date[0]), pd.Timestamp(f_date[1]))
for sel, col in [(f_week, "week"), (f_band, "hour_band"), (f_per, "period"), (f_grp, "experiment_group")]:
    if sel:
        mask &= ORD[col].isin(sel)
D = ORD[mask]
default_view = len(cities) == 4 and f_date == (C.LAUNCH.date(), hi) and not (f_week or f_band or f_per or f_grp)
N, DY = D[D["is_night"]], D[~D["is_night"]]


def need(df, what="orders"):
    if df.empty:
        st.info(f"No {what} match these filters. Widen the date range or clear a filter in the sidebar.")
        st.stop()


def rep(n):
    v = n["customer_id"].value_counts()
    return 100 * (v >= 2).mean() if len(v) else None


def val(x, f):
    return "n/a" if x is None or pd.isna(x) else f(x)


pct = lambda v: f"{v:.1f}%"


# ---------- pages ----------
def bridge(v):
    """From today's loss to the plan's result, one step at a time."""
    x = ["Today", "Charge<br>₹25 fee", "Close 4 of<br>16 stores", "Our plan"]
    y = [v["today"], v["fee_gain"], v["store_gain"], v["plan"]]
    base = [0, v["today"], v["today"] + v["fee_gain"], 0]
    f = go.Figure(
        go.Bar(
            x=x,
            y=y,
            base=base,
            marker_color=[NEG, "#9c9c9c", "#9c9c9c", POS],
            text=[("+" if i else "") + inr(j, 0) for i, j in enumerate(y)],
            textposition="outside",
            textfont_color=INK,
            cliponaxis=False,
            hovertemplate="%{x}: %{text}<extra></extra>",
        )
    )
    f.add_hline(y=0, line_color=AXIS, line_width=1)
    f.update_yaxes(range=[v["today"] * 1.15, v["plan"] + 130000])
    return style(
        f, "What our plan is worth (night contribution, same 8 weeks)", legend=False, prefix="₹", hover="closest"
    ), pd.DataFrame({"Step": [i.replace("<br>", " ") for i in x], "₹": [round(j) for j in y]})


def overview():
    st.title("Is Night Owl making or losing money?")
    need(D)
    p, x, plan = R["night_pnl"], R["experiment"].set_index("metric"), R["plan"]
    st.markdown(
        f"""<div class="verdict"><b class="h">Losing {inr(-p["cm_per_order"])} per night order. Change it; do not expand it or shut it everywhere.</b>
    Each night order earns {inr(p["cm1"] / p["orders"])} before store costs, but keeping the stores open costs {inr(p["store_cost"] / p["orders"])} per order. Free delivery raised night orders
    by {x.loc["night_orders", "lift_pct"]:.1f}%, yet that gain faded to nothing by week 16 and cost more than it earned.
    <br><b>Decision:</b> charge the ₹25 fee, keep Bengaluru, review Mumbai in four weeks, and cut Gurugram and Hyderabad from four night stores to two.<br><span style="color:#666;font-size:.82rem">Whole programme, 28 Sep to 22 Nov 2026. Not affected by filters.</span></div>""",
        unsafe_allow_html=True,
    )
    P_ = R["store_plan"]
    two = P_["retention"].query("kept_pct == 100")
    two = two[two["city"].isin(list(ue.PLAN_STORES))]
    on_time_two = (two["on_time_pct"] * two["orders"]).sum() / two["orders"].sum()
    on_time_now = sum(P_["quality"]["by_city"][c] for c in ue.PLAN_STORES) / len(ue.PLAN_STORES)
    kpis(
        [
            ("Night result today", inr(plan["today"], 0), "8 weeks, measured", True),
            (
                "With our plan",
                "+" + inr(plan["plan"], 0),
                f"if all customers stay; {inr(plan['plan_after_refunds'], 0)} after refund margin",
            ),
            (
                "Orders two cities must keep",
                f"{P_['limits']['beats_pausing_pct']:.0f}%",
                "untested; below this, close both at night",
            ),
            (
                "On time in those two cities",
                pct(on_time_two),
                f"today {pct(on_time_now)}; estimate, longer trips not included",
            ),
        ]
    )
    st.subheader("In the current filters")
    kpis(
        [
            ("Delivered orders", f"{len(D):,}", "in current filters"),
            ("Net GMV", f"₹{D['net_gmv'].sum() / 1e7:,.2f} cr", "GMV minus refunds"),
            ("Night order share", pct(100 * D["is_night"].mean()), f"{len(N):,} night orders"),
            ("Night margin / order", val(N["cm"].mean(), inr), "after store cost", N["cm"].mean() < 0),
            ("Day margin / order", val(DY["cm"].mean(), inr), "no night store cost"),
            ("Night repeat rate", val(rep(N), pct), "2+ night orders"),
            ("On time, night", val(100 * N["on_time"].mean(), pct), "15 minute promise"),
            ("On time, day", val(100 * DY["on_time"].mean(), pct), "10 minute promise"),
        ]
    )
    a, b = st.columns(2)
    with b:
        show(*bridge(plan))
        st.caption("Whole programme, not affected by filters. Test other choices in the Decision simulator.")
    with a:
        if len(N):
            m = {c: N[c].mean() for c in ["net_revenue", "rider_cost", "packaging_cost", "store_cost", "cm"]}
            v = [m["net_revenue"], -m["rider_cost"], -m["packaging_cost"], -m["store_cost"], m["cm"]]
            f = go.Figure(
                go.Waterfall(
                    x=["Net revenue", "Rider", "Packaging", "Store cost", "Margin"],
                    y=v,
                    measure=["relative"] * 4 + ["total"],
                    text=[inr(i) for i in v],
                    textposition="outside",
                    textfont_color=INK,
                    cliponaxis=False,
                    connector_line=dict(color=AXIS, width=1),
                    increasing_marker_color=POS,
                    decreasing_marker_color="#9c9c9c",
                    totals_marker_color=NEG if m["cm"] < 0 else POS,
                    hovertemplate="%{x}: %{text}<extra></extra>",
                )
            )
            f.update_yaxes(range=[min(0, m["cm"]) - 25, m["net_revenue"] * 1.2])
            show(
                style(f, "Where a night order's revenue goes (₹ per order)", legend=False, prefix="₹", hover="closest"),
                pd.DataFrame(
                    {
                        "Step": ["Net revenue", "Rider", "Packaging", "Store cost", "Margin"],
                        "₹ per order": [round(i, 2) for i in v],
                    }
                ),
            )
        else:
            st.info("No night orders in this selection.")
    w = ue.summarise(D, ["week", "period"])
    show(
        lines(
            w,
            "week",
            "cm_per_order",
            "period",
            "Contribution margin per order by week",
            ["Night", "Day"],
            inr,
            x="Week",
            prefix="₹",
            h=300,
        ),
        round_df(w[["week", "period", "orders", "aov", "cm_per_order", "cm"]]),
    )
    st.subheader("The 12 answers")
    st.caption(
        "Fixed to the definitions in the brief. Not affected by filters. Each was calculated three separate ways, and a standalone program rechecked the main ones from the raw files."
    )
    t = bm.answer_table(R["py"], R["queries"], ORD, GRIDN)
    st.dataframe(t, hide_index=True, width="stretch", height=460)
    st.download_button("Download answer table (CSV)", t.to_csv(index=False).encode("utf-8-sig"), "answer_table.csv")


def night_day():
    st.title("Night versus day")
    need(D)
    s = ue.summarise(D, "period")
    a, b = st.columns(2)
    with a:
        h = ue.summarise(D, ["hour", "period"])
        show(
            grouped(
                h,
                "hour",
                "orders",
                "period",
                "Delivered orders by hour (IST)",
                ["Night", "Day"],
                lambda v: f"{v:,.0f}",
                x="Hour",
            ).update_layout(barmode="stack"),
            h[["hour", "period", "orders"]],
        )
    with b:
        show(
            bars(h, "hour", "cm_per_order", "Contribution margin per order by hour", sign=True, x="Hour", prefix="₹"),
            round_df(h[["hour", "orders", "cm1_per_order", "store_cost_per_order", "cm_per_order", "cm"]]),
        )
    cols = st.columns(4)
    for c, (m, t, f) in zip(
        cols,
        [
            ("gmv", "GMV (₹ crore)", lambda v: f"₹{v:.2f} cr"),
            ("aov", "Average order value", lambda v: inr(v, 0)),
            ("refund_rate_pct", "Refund rate", lambda v: f"{v:.2f}%"),
            ("on_time_pct", "On-time rate", pct),
        ],
    ):
        q = s.assign(v=s[m] / (1e7 if m == "gmv" else 1))
        with c:
            fg = go.Figure(
                go.Bar(
                    x=q["period"],
                    y=q["v"],
                    marker_color=[SHADE[i] for i in q["period"]],
                    text=[f(i) for i in q["v"]],
                    textposition="outside",
                    textfont_color=INK,
                    cliponaxis=False,
                    hoverinfo="skip",
                )
            )
            fg.update_yaxes(showticklabels=False)
            show(style(fg, t, legend=False, h=260, hover="closest"), key=m)
    st.caption(
        "On-time rates are not like for like: the promise is 15 minutes at night and 10 minutes by day. Refunds are assigned to the hour of the original order."
    )
    w = ue.summarise(D, ["week", "period"])
    a, b = st.columns(2)
    with a:
        show(
            lines(w, "week", "orders", "period", "Orders by week", ["Night", "Day"], lambda v: f"{v:,.0f}", x="Week"),
            w[["week", "period", "orders"]],
        )
    with b:
        show(
            lines(
                w, "week", "aov", "period", "Average order value by week", ["Night", "Day"], inr, x="Week", prefix="₹"
            ),
            round_df(w[["week", "period", "aov"]]),
        )
    st.subheader("Margin build-up by hour band and city")
    t = ue.summarise(D, ["hour_band", "city"])[
        [
            "hour_band",
            "city",
            "orders",
            "aov",
            "net_revenue_per_order",
            "rider_cost_per_order",
            "packaging_cost_per_order",
            "store_cost_per_order",
            "cm_per_order",
            "cm",
        ]
    ]
    st.dataframe(pretty(round_df(t)), hide_index=True, width="stretch")


def city_page():
    st.title("City profitability")
    need(D)
    c = ue.summarise(D, "city")
    a, b = st.columns(2)
    with a:
        q = c.sort_values("net_gmv", ascending=False)
        show(
            bars(
                q,
                "city",
                "net_gmv",
                "Net GMV by city",
                lambda v: f"₹{v / 1e7:.2f} cr",
                horizontal=True,
                h=300,
                color="#519ced",
            ).update_xaxes(range=[0, q["net_gmv"].max() * 1.2], showticklabels=False),
            round_df(q[["city", "orders", "gmv", "refund_gmv", "net_gmv"]]),
        )
    if len(N):
        n = ue.summarise(N, "city").sort_values("cm_per_order")
        with b:
            pad = max(8, n["cm_per_order"].abs().max() * 0.3)
            show(
                bars(
                    n,
                    "city",
                    "cm_per_order",
                    "Night margin per order, worst first",
                    sign=True,
                    horizontal=True,
                    h=300,
                    prefix="₹",
                ).update_xaxes(range=[min(0, n["cm_per_order"].min()) - pad, max(0, n["cm_per_order"].max()) + pad]),
                round_df(n[["city", "orders", "cm1_per_order", "store_cost_per_order", "cm_per_order", "cm"]]),
            )
        bad = n[n["cm"] < 0]
        if len(bad):
            st.warning(
                "Loss-making at night in this selection: "
                + ", ".join(f"**{r.city}** ({inr(r.cm, 0)})" for r in bad.itertuples()),
                icon="⚠️",
            )
    else:
        b.info("No night orders in this selection.")
    st.subheader("What would fix each city?")
    st.caption(
        "Eight weeks since launch, all users. Not affected by date or group filters. 'No free delivery' scales the randomised control group's behaviour to every user. "
        "'Half the stores' also assumes customers move to the remaining stores, which has not been tested."
    )
    s = R["scenarios"][R["scenarios"]["city"].isin(cities)]
    f = go.Figure()
    for col, name, k in [
        ("total_cm_now", "Today", "#9c9c9c"),
        ("total_cm_no_free", "No free delivery", NIGHT),
        ("total_cm_no_free_half_stores", "No free delivery, half the stores", DAY),
    ]:
        f.add_bar(
            x=s["city"],
            y=s[col],
            name=name,
            marker_color=k,
            customdata=[inr(v, 0) for v in s[col]],
            text=[f"{v / 1e3:,.0f}k" for v in s[col]],
            textposition="outside",
            textfont_color=INK,
            hovertemplate="%{customdata}",
        )
    show(style(f, "Night contribution over 8 weeks by policy (₹)", h=380, prefix="₹"), round_df(s))
    st.subheader("Drill down to stores")
    pick = st.selectbox("City", cities)
    q = N[N["city"] == pick]
    if len(q):
        z = ue.summarise(q, "store_id")
        nights = q["order_date"].nunique()
        z["orders_per_night"] = z["orders"] / nights
        a, b = st.columns(2)
        with a:
            show(
                bars(
                    z,
                    "store_id",
                    "orders_per_night",
                    f"{pick}: night orders per store-night",
                    lambda v: f"{v:.1f}",
                    h=300,
                ),
                round_df(z[["store_id", "orders", "orders_per_night", "cm_per_order", "cm"]]),
            )
        with b:
            show(
                bars(
                    z,
                    "store_id",
                    "cm",
                    f"{pick}: total night contribution by store",
                    lambda v: inr(v, 0),
                    sign=True,
                    h=300,
                    prefix="₹",
                )
            )
        be = R["costs"]["store_night"] / (q["cm1"].mean())
        st.caption(
            f"With today's order margin in {pick}, a store needs about {be:.0f} orders a night to cover its ₹{R['costs']['store_night']:,.0f} cost."
        )
    else:
        st.info(f"No night orders for {pick} in this selection.")


FULL = dict.fromkeys(C.CITIES, 4)
PRESETS = {
    "Our plan": ("fee", {**FULL, **ue.PLAN_STORES}),
    "Today": ("today", FULL),
    "Charge the fee only": ("fee", FULL),
    "Pause Gurugram and Hyderabad": ("fee", {**FULL, "Gurugram": 0, "Hyderabad": 0}),
    "Free delivery for all": ("free", FULL),
}
POLICIES = {"fee": "Everyone pays ₹25", "today": "Half pay, half free (today)", "free": "Free for everyone"}


def apply_preset():
    policy, stores = PRESETS[st.session_state["preset"]]
    st.session_state.update(
        sim_policy=policy, sim_kept=100, sim_cost=0, sim_refunds=False, **{f"sim_{c}": n for c, n in stores.items()}
    )


def simulator():
    st.title("Decision simulator")
    st.caption(
        "Change the plan and see what the same eight weeks would have earned. Fee choices use how the two randomised groups behaved. Sidebar filters do not apply."
    )
    if "preset" not in st.session_state:
        st.session_state["preset"] = "Our plan"
        apply_preset()
    with st.container(border=True):
        st.selectbox("Start from", list(PRESETS), key="preset", on_change=apply_preset)
        policy = st.radio(
            "Night delivery fee", list(POLICIES), format_func=POLICIES.get, key="sim_policy", horizontal=True
        )
        stores = {c: col.slider(f"{c} night stores", 0, 4, key=f"sim_{c}") for c, col in zip(C.CITIES, st.columns(4))}
        a, b = st.columns(2)
        closing = any(0 < n < 4 for n in stores.values())
        kept = a.slider(
            "Night orders kept where some stores close (%)",
            50,
            100,
            key="sim_kept",
            disabled=not closing,
            help="Nobody has tested this. It is the biggest unknown in the plan.",
        )
        cost = b.slider("Change in store cost per night (%)", -30, 30, key="sim_cost")
        refunds = st.toggle("Subtract the lost margin on refunded goods", key="sim_refunds")
    run = lambda **k: ue.simulate(
        R["policy_base"], GRIDN, R["costs"], policy, after_refunds=refunds, store_cost_change=cost / 100, **k
    )
    z = run(stores=stores, kept=kept / 100)
    now = ue.simulate(R["policy_base"], GRIDN, R["costs"], "today", after_refunds=refunds)
    total, orders = z["cm"].sum(), z["orders"].sum()
    kpis(
        [
            ("Night result, 8 weeks", inr(total, 0), "profit" if total >= 0 else "loss", total < 0),
            (
                "Change from today",
                ("+" if total >= now["cm"].sum() else "") + inr(total - now["cm"].sum(), 0),
                f"today: {inr(now['cm'].sum(), 0)}",
            ),
            (
                "Margin per night order",
                inr(total / orders) if orders else "n/a",
                f"{orders:,.0f} night orders",
                total < 0,
            ),
            ("Night stores open", f"{sum(stores.values())}", "of 16 today"),
        ]
    )
    est = on_time_estimate(z)
    kpis(
        [
            (
                "Orders lost to closures",
                f"{run(stores=FULL)['orders'].sum() - orders:,.0f}",
                "compared with the same fee and all 16 stores",
            ),
            (
                "On time, estimated",
                val(est["now"], pct),
                f"{val(est['low'], pct)} to {val(est['high'], pct)}; today {pct(est['today'])}",
            ),
        ]
    )
    st.caption(
        "The on-time estimate only reflects busier stores. It leaves out longer trips after a store closes, which the data cannot show, so the real figure could be lower."
    )
    f = go.Figure()
    for name, t, k in [("Today", now, "#9c9c9c"), ("Your plan", z, NIGHT)]:
        f.add_bar(
            x=t["city"],
            y=t["cm"],
            name=name,
            marker_color=k,
            text=[inr(i, 0) for i in t["cm"]],
            textposition="outside",
            textfont_color=INK,
            cliponaxis=False,
            hovertemplate="%{text}",
        )
    show(
        style(f, "Night contribution by city", h=360, prefix="₹"),
        round_df(z[["city", "stores", "orders", "orders_per_store_night", "store_cost", "cm"]]),
    )
    busiest = int(GRIDN["orders"].max())
    over = z[z["orders_per_store_night"] > busiest]
    if len(over):
        st.warning(
            f"{', '.join(over['city'])}: more than {busiest} orders per store per night, above the busiest night any store has had. The stores may not cope.",
            icon="⚠️",
        )
    full = run(stores=stores).set_index("city")
    limits = []
    for c in C.CITIES:
        if 0 < stores[c] < 4:
            need_ = 100 * full.loc[c, "store_cost"] / (full.loc[c, "store_cost"] + full.loc[c, "cm"])
            limits.append(
                f"**{c}** "
                + (
                    f"must keep {need_:.0f}% of its night orders to break even"
                    if need_ <= 100
                    else "loses money even if it keeps every order"
                )
            )
    if limits:
        st.markdown("On fewer stores, " + "; ".join(limits) + ".")
    st.divider()
    st.subheader("How many customers must stay?")
    st.markdown(
        "**This is the biggest assumption in our plan, and it is untested.** No store has been closed, so nobody knows how many customers would move to the stores left open. "
        "This section is fixed to our plan: everyone pays ₹25, and Gurugram and Hyderabad run two night stores each."
    )
    P_, tot, lim = R["store_plan"], R["store_plan"]["totals"], R["store_plan"]["limits"]
    f = go.Figure()
    f.add_scatter(
        x=list(tot["kept_pct"]) + list(tot["kept_pct"])[::-1],
        y=list(tot["profit_high"]) + list(tot["profit_low"])[::-1],
        fill="toself",
        fillcolor="rgba(37,125,224,.13)",
        mode="lines",
        line_width=0,
        name="95% range (sampling only)",
        hoverinfo="skip",
    )
    f.add_scatter(
        x=tot["kept_pct"],
        y=tot["profit"],
        mode="lines+markers",
        line=dict(color=NIGHT, width=2),
        marker_size=8,
        name="Our plan",
        customdata=[inr(i, 0) for i in tot["profit"]],
        hovertemplate="%{customdata}",
    )
    f.add_scatter(
        x=tot["kept_pct"],
        y=[R["plan"]["pause_instead"]] * len(tot),
        mode="lines",
        line=dict(color=MUTED, width=2, dash="dash"),
        name="Close both cities at night instead",
        customdata=[inr(R["plan"]["pause_instead"], 0)] * len(tot),
        hovertemplate="%{customdata}",
    )
    show(
        style(
            f, "Night result over 8 weeks, all cities", x="Night orders kept in the two cities", prefix="₹", h=360
        ).update_xaxes(ticksuffix="%"),
        round_df(tot, 1),
    )
    st.markdown(
        f"Above **{lim['beats_pausing_pct']:.0f}%** the plan beats closing both cities at night. Below **{lim['programme_zero_pct']:.0f}%** the whole night service loses money again."
    )
    pick = st.segmented_control("City", list(ue.PLAN_STORES), default="Gurugram", key="ret_city") or "Gurugram"
    t = P_["retention"][P_["retention"]["city"] == pick].copy()
    whole = ["orders", "lost_orders", "contribution_before_stores", "store_cost", "profit", "profit_after_refunds"]
    t[whole] = t[whole].round(0).astype(int)
    st.dataframe(
        pretty(
            round_df(
                t[
                    [
                        "kept_pct",
                        "orders",
                        "lost_orders",
                        "contribution_before_stores",
                        "store_cost",
                        "profit",
                        "profit_after_refunds",
                        "on_time_pct",
                        "on_time_low",
                        "on_time_high",
                    ]
                ],
                1,
            )
        ),
        hide_index=True,
        width="stretch",
    )
    st.subheader("Does the plan survive stricter accounting?")
    w = P_["views"]
    show(
        bars(
            w,
            "view",
            "plan",
            "Our plan's result under each view",
            lambda v: inr(v, 0),
            sign=True,
            horizontal=True,
            prefix="₹",
            h=360,
        ).update_xaxes(range=[w["plan"].min() * 1.35, w["plan"].max() * 1.35]),
        round_df(w, 0),
    )
    st.caption(
        f"The first bar follows the cost sheet. The others are sensitivities, not measurements. In each of them the plan is at least {inr(w['improvement'].min(), 0)} better than today."
    )


def on_time_estimate(z):
    """Order-weighted on-time rate at the new store load, with its 95% range. Longer trips are not included."""
    q, z = R["store_plan"]["quality"], z[z["orders"] > 0]
    today = ue.simulate(R["policy_base"], GRIDN, R["costs"], "today").set_index("city")
    base = sum(q["by_city"][c] * today.loc[c, "orders"] for c in C.CITIES) / today["orders"].sum()
    if z.empty:
        return dict(now=None, low=None, high=None, today=base)
    more = z["orders_per_store_night"].to_numpy() - today.loc[z["city"], "orders_per_store_night"].to_numpy()
    level = z["city"].map(q["by_city"]).to_numpy()
    mean = lambda k: float(((level + q[k] * more) * z["orders"].to_numpy()).sum() / z["orders"].sum())
    a, b = mean("slope_low"), mean("slope_high")
    return dict(now=mean("slope"), low=min(a, b), high=max(a, b), today=base)


def experiment_page():
    st.title("Free delivery experiment")
    st.caption(
        "Uses all 8 weeks since launch and every assigned user, because filtering by date, hour or group would break the randomised comparison. Only the city filter applies."
    )
    e, w, t = experiment_for(cities)
    x = e.set_index("metric")
    n, cv, m = x.loc["night_orders"], x.loc["conversion"], x.loc["night_cm1"]
    u = R["users"][R["users"]["city"].isin(cities)]
    sz = u["experiment_group"].value_counts()
    kpis(
        [
            ("Free delivery users", f"{sz['free_delivery']:,}", "assigned"),
            ("Control users", f"{sz['control']:,}", "assigned"),
            (
                "Night orders / user",
                f"+{n.lift_pct:.1f}%" if n.lift_pct > 0 else f"{n.lift_pct:.1f}%",
                f"{n.free_delivery:.3f} vs {n.control:.3f}",
            ),
            (
                "95% CI of lift",
                f"{n.lift_ci_low:.1f}% to {n.lift_ci_high:.1f}%",
                f"p {'< 0.001' if n.p_value < 0.001 else f'= {n.p_value:.3f}'}",
            ),
            ("Conversion lift", f"{cv.lift_pct:+.1f}%", f"p = {cv.p_value:.2f}"),
            ("Night margin / user", inr(m.abs_diff), "before store cost", m.abs_diff < 0),
        ]
    )
    sig = lambda z: "statistically significant" if z.p_value < 0.05 else "not statistically significant"
    st.markdown(
        f"**Reading:** the lift in night orders is {sig(n)}; the change in how many people try night delivery is {sig(cv)}. "
        f"The lift was {t['first2_lift_pct']:.0f}% in the first two weeks and {t['last2_lift_pct']:.0f}% in the last two (95% CI {t['last2_ci_pct'][0]:.0f}% to {t['last2_ci_pct'][1]:.0f}%), "
        "while delivery was still free. That is the pattern of a novelty effect, not a growing habit."
    )
    a, b = st.columns(2)
    with a:
        f = go.Figure(
            go.Scatter(
                x=w["week"],
                y=w["lift_pct"],
                mode="lines+markers",
                line=dict(color=FREE, width=2),
                marker_size=9,
                error_y=dict(
                    type="data",
                    symmetric=False,
                    array=w["lift_ci_high"] - w["lift_pct"],
                    arrayminus=w["lift_pct"] - w["lift_ci_low"],
                    color="#b7aaf0",
                    thickness=1.5,
                    width=4,
                ),
                hovertemplate="%{y:.1f}%<extra></extra>",
            )
        )
        f.add_hline(y=0, line_color=AXIS, line_width=1)
        show(
            style(f, "Lift in night orders per user by week, with 95% CI", x="Week", suffix="%", legend=False),
            round_df(w, 4),
        )
    with b:
        l_ = w.melt("week", ["free_delivery", "control"], "group", "v")
        show(
            lines(
                l_,
                "week",
                "v",
                "group",
                "Night orders per assigned user by week",
                ["free_delivery", "control"],
                lambda v: f"{v:.4f}",
                x="Week",
            ),
            round_df(w[["week", "free_delivery", "control"]], 4),
        )
    st.subheader("All metrics")
    st.caption(
        "Rows marked 'no' under randomised divide by something the treatment itself can change (such as night orders), so they describe the groups rather than prove cause. Holm-adjusted p-values correct for testing 13 metrics."
    )
    z = pipeline.hide_meaningless_lift(e)[
        [
            "label",
            "unit",
            "free_delivery",
            "control",
            "abs_diff",
            "ci_low",
            "ci_high",
            "lift_pct",
            "p_value",
            "p_holm",
            "method",
            "randomised_comparison",
        ]
    ].copy()
    z["randomised_comparison"] = z["randomised_comparison"].map({True: "yes", False: "no"})
    for c in ["p_value", "p_holm"]:
        z[c] = ["<0.001" if v < 0.001 else f"{v:.3f}" for v in z[c]]
    st.dataframe(
        pretty(
            round_df(z, 3).rename(
                columns={"randomised_comparison": "randomised", "abs_diff": "difference", "label": "metric"}
            )
        ),
        hide_index=True,
        width="stretch",
        height=492,
    )
    st.subheader("Was the randomisation sound?")
    st.markdown(
        "Group sizes, cities and prior orders per user match. Two small differences are larger than chance would usually give: the free-delivery group had slightly **more users active before launch** and slightly **shorter tenure**. "
        "The adjusted estimates below control for both, and the conclusions do not change. (All four cities.)"
    )
    a, b = st.columns(2)
    a.dataframe(pretty(round_df(R["randomisation"], 4)), hide_index=True, width="stretch")
    b.dataframe(pretty(round_df(R["adjusted"].drop(columns="metric"), 4)), hide_index=True, width="stretch")
    st.subheader("Is it worth it?")
    X_ = R["experiment"].set_index("metric")["abs_diff"]
    st.markdown(
        f"Statistically significant means an effect is probably real. It does not mean it is good for the business. The extra night orders are real, and each one lost **{inr(-X_['night_cm1'] / X_['night_orders'], 0)}**. "
        f"The reverse is also possible: the gain in day contribution is not proven (p = {R['store_plan']['day']['p']:.2f}, or {R['store_plan']['day']['p_adjusted']:.2f} after adjustment), but it could be worth about {inr(-R['store_plan']['day']['value'], 0)} over eight weeks, so we want to test it."
    )
    q = R["store_plan"]["quality"]
    st.markdown(
        f"**Shared stores and riders.** Both groups use the same ones, so each can affect the other. We found no sign that they did: {q['by_group']['free_delivery']:.1f}% of free orders and {q['by_group']['control']:.1f}% of control orders arrived on time. That is reassuring, not proof."
    )
    st.subheader("Proposed next test")
    d = R["followup"]
    st.info(
        f"**This test has not been run.** For four weeks, a random {d['free_users']:,} customers keep free night delivery and {d['paid_users']:,} pay ₹25. "
        f"It would show whether a habit remains after free delivery ends, and whether paying customers order less by day. Keeping that group free would cost about {inr(d['cost_of_free_group'], 0)}. The full design is in the experiment report.",
        icon="🧪",
    )
    t = (
        d["table"]
        .query("free_share_pct == 20")[["label", "paid_mean", "smallest_detectable", "smallest_detectable_pct"]]
        .rename(columns={"label": "outcome", "paid_mean": "paying customers now"})
    )
    st.dataframe(pretty(round_df(t, 3)), hide_index=True, width="stretch")
    st.caption("Smallest difference the test could reliably detect (80% power), based on the last 28 nights.")


def customers():
    st.title("Customer behaviour")
    st.caption(
        "Night customers are people with at least one night order since launch. Uses all 8 weeks; the city and group filters apply."
    )
    u = R["users"][R["users"]["city"].isin(cities)]
    u = u[u["experiment_group"].isin(f_grp)] if f_grp else u
    n = u[u["converted"] == 1]
    b, s = xa.day_behaviour(u), xa.segments(u)
    kpis(
        [
            ("Night customers", f"{len(n):,}", f"{100 * len(n) / len(u):.1f}% of assigned users"),
            ("Night repeat rate", pct(100 * n["repeat"].mean()), "2+ night orders"),
            ("Night orders per night customer", f"{n['night_orders'].mean():.2f}", "8 weeks"),
            ("Day orders, night customers", f"{b.iloc[1].night_customers:.2f}", "per user since launch"),
            (
                "Day orders, everyone else",
                f"{b.iloc[1].other_customers:.2f}",
                f"difference p = {b.iloc[1].p_value:.2f}",
            ),
        ]
    )
    a, c = st.columns(2)
    with a:
        show(bars(s, "segment", "customers", "Customers by number of night orders", lambda v: f"{v:,.0f}"), round_df(s))
    with c:
        show(
            bars(
                s,
                "segment",
                "day_orders_per_user",
                "Day orders per user, by night segment",
                lambda v: f"{v:.2f}",
                color=DAY,
            ),
            round_df(s),
        )
    st.subheader("Do night users order more by day?")
    st.markdown(
        "No sign of it. Night customers and everyone else order about the same by day, and their day ordering changed by about the same amount after launch. "
        "**This comparison is a correlation**: people choose to order at night. The causal test is the experiment, where free delivery raised night orders but did not significantly change day orders."
    )
    st.dataframe(pretty(round_df(b, 4)), hide_index=True, width="stretch")
    k = n["night_orders"].clip(upper=10).value_counts().sort_index()
    show(
        bars(
            pd.DataFrame({"n": [f"{int(i)}" if i < 10 else "10+" for i in k.index], "c": k.values}),
            "n",
            "c",
            "Night orders per night customer",
            lambda v: f"{v:,.0f} customers",
            x="Night orders in 8 weeks",
        )
    )


def forecast_page():
    st.title("Four-week night demand forecast")
    F = R["fc"]
    m = F["meta"]
    pick = st.selectbox("City", ["All cities"] + C.CITIES)
    st.caption(
        "Assumes today's policy continues, including free delivery. The forecast page has its own city picker; sidebar filters do not apply."
    )
    t = F["totals"].set_index("city").loc[pick]
    kpis(
        [
            ("Next 28 nights", f"{t.next_28_nights:,.0f}", f"95% range {t.lo95:,.0f} to {t.hi95:,.0f}"),
            ("Last 28 nights", f"{t.last_28_nights:,.0f}", "actual orders"),
            ("Expected change", f"{100 * (t.next_28_nights / t.last_28_nights - 1):+.1f}%", "next vs last 28 nights"),
            (
                "Holdout error (WAPE)",
                pct(m["holdout_total_wape"]),
                f"all cities; 14-night average {F['city_errors'].iloc[-1]['average_14_nights_wape_pct']:.1f}%, last week {m['naive_total_wape']:.1f}%",
            ),
            ("95% interval coverage", pct(m["coverage95"]), "of holdout points"),
        ]
    )
    if pick == "All cities":
        z = F["fee"]
        st.markdown(
            f"**If everyone paid the ₹25 fee**, we would expect about {z['orders']:,.0f} orders ({z['change_pct']:.1f}%), based on how the paying group behaved over the last 28 nights. Closing stores is not included."
        )

    def fan(h, f, title):
        g = go.Figure()
        g.add_scatter(
            x=list(f["date"]) + list(f["date"])[::-1],
            y=list(f["hi95"]) + list(f["lo95"])[::-1],
            fill="toself",
            fillcolor="rgba(37,125,224,.13)",
            line_width=0,
            name="95% range",
            hoverinfo="skip",
        )
        g.add_scatter(
            x=list(f["date"]) + list(f["date"])[::-1],
            y=list(f["hi80"]) + list(f["lo80"])[::-1],
            fill="toself",
            fillcolor="rgba(37,125,224,.20)",
            line_width=0,
            name="80% range",
            hoverinfo="skip",
        )
        g.add_scatter(
            x=h["date"],
            y=h["actual"],
            mode="lines",
            line=dict(color=INK, width=2),
            name="Actual",
            hovertemplate="%{y:,.0f}",
        )
        g.add_scatter(
            x=f["date"],
            y=f["forecast"],
            mode="lines",
            line=dict(color=NIGHT, width=2),
            name="Forecast",
            hovertemplate="%{y:,.0f}",
        )
        g.update_yaxes(rangemode="tozero")
        return style(g, title, h=380)

    h = F["history"][F["history"]["city"] == pick]
    fc_ = F["forecast"][F["forecast"]["city"] == pick]
    show(fan(h, fc_, f"{pick}: night orders per night"), round_df(fc_, 1))
    bt = F["backtest"][F["backtest"]["city"] == pick]
    show(
        fan(h[h["date"] >= "2026-10-26"], bt, f"{pick}: actual versus predicted on the 14 held-out nights"),
        round_df(bt, 1),
    )
    st.subheader("Is the model better than a simple rule?")
    st.markdown(
        "Not clearly. On the 14 nights we held back, a plain 14-night average did as well as the model. We use the model because it also gives a range."
    )
    st.dataframe(
        pretty(round_df(F["city_errors"], 1)).rename(
            columns={
                "Model wape %": "Model error %",
                "Average 14 nights wape %": "14-night average error %",
                "Last week wape %": "Repeat last week error %",
                "Inside 95 range %": "Nights inside 95% range %",
            }
        ),
        hide_index=True,
        width="stretch",
    )
    st.subheader("Model choice")
    st.markdown(
        f"**{m['model']}** had the lowest city-level error of the statistical models on validation folds that end before the holdout. "
        f"Weekday effects were tested and are not significant (p = {m['weekday_p']:.2f}), so night demand has no reliable weekly pattern in 56 nights of data. "
        f"On a harder 28-night test (train on 4 weeks, predict 4) the total error was {m['long_total_wape']:.1f}%."
    )
    st.dataframe(pretty(round_df(F["comparison"])), hide_index=True, width="stretch")


def quality():
    st.title("Data quality audit")
    st.caption("Covers the raw files. Not affected by filters.")
    a = R["audit"]
    removed = a[a["rows_removed"] > 0]
    stg = R["staging"]
    kpis(
        [
            ("Raw rows", f"{len(stg):,}", "orders.csv"),
            ("Clean delivered orders", f"{len(ORD):,}", "used everywhere"),
            ("Duplicate rows", f"{int(stg['is_duplicate'].sum()):,}", "removed"),
            ("UTC rows", f"{int(stg['is_utc'].sum()):,}", "converted to IST"),
            ("Test orders", f"{int(stg['is_test'].sum()):,}", "raw rows"),
            ("Refund rows", f"{int(stg['is_refund'].sum()):,}", "moved onto parent order"),
            (
                "Cancelled orders",
                f"{int(removed.set_index('issue').loc['Cancelled orders', 'rows_removed']):,}",
                "excluded, not delivered",
            ),
            ("City spellings", f"{stg['city_raw'].nunique()} → 4", "standardised"),
        ]
    )
    names = (
        ["Raw rows"]
        + [
            {
                "Duplicate order rows": "Duplicates",
                "Test orders": "Test orders",
                "Refunds stored as negative rows": "Refund rows",
                "Cancelled orders": "Cancelled",
            }[i]
            for i in removed["issue"]
        ]
        + ["Clean orders"]
    )
    v = [len(stg)] + [-i for i in removed["rows_removed"]] + [len(ORD)]
    f = go.Figure(
        go.Waterfall(
            x=names,
            y=v,
            measure=["absolute"] + ["relative"] * len(removed) + ["total"],
            text=[f"{i:,}" for i in v],
            textposition="outside",
            textfont_color=INK,
            cliponaxis=False,
            decreasing_marker_color=NEG,
            increasing_marker_color=NIGHT,
            totals_marker_color=NIGHT,
            connector_line=dict(color=AXIS, width=1),
            hovertemplate="%{x}: %{text}<extra></extra>",
        )
    )
    f.update_yaxes(range=[300000, 345000])
    show(style(f, "From raw rows to clean orders (axis starts at 300,000)", legend=False, hover="closest"))
    st.dataframe(pretty(a), hide_index=True, width="stretch", height=600)
    st.subheader("Independent checks")
    chk = pd.read_csv(C.OUTPUTS / "independent_checks.csv").fillna("")
    st.markdown(
        f"**{int(chk['passed'].sum())} of {len(chk)} pass.** `checks/independent_check.py` reads the raw files and shares no code with this project. SOURCE checks are facts in the raw data that support a cleaning rule. RECALC checks work out a published number again. "
        "The same AI wrote both programs, so a person still needs to confirm the definitions."
    )
    st.dataframe(pretty(chk), hide_index=True, width="stretch")
    st.subheader("Raw city spellings")
    st.dataframe(
        stg.groupby(["city", "city_raw"])
        .size()
        .rename("raw rows")
        .reset_index()
        .assign(city_raw=lambda d: "'" + d["city_raw"] + "'"),
        hide_index=True,
        width="stretch",
    )


def chat():
    st.title("Ask the data")
    st.caption(
        "Plain-English questions, answered by running a query on the validated tables. It matches keywords rather than using a language model, so it cannot make up a number. Sidebar filters do not apply: name the city or period in your question."
    )
    cols = st.columns(3)
    for i, e in enumerate(assistant.EXAMPLES[:6]):
        if cols[i % 3].button(e, width="stretch"):
            st.session_state.setdefault("log", []).append(e)
    if q := st.chat_input("Ask about margin, orders, refunds, cities, the experiment..."):
        st.session_state.setdefault("log", []).append(q)
    for q in st.session_state.get("log", []):
        st.chat_message("user").write(q)
        with st.chat_message("assistant"):
            a = assistant.ask(CON.cursor(), q, R)
            st.markdown(a["text"])
            if a["table"] is not None and len(a["table"]) > 1:
                st.dataframe(pretty(round_df(a["table"])), hide_index=True, width="stretch")
            if a["sql"]:
                with st.expander("Query used"):
                    st.code(a["sql"], language="sql")


PAGES = [
    (overview, "Executive overview", "📊", "Decide"),
    (simulator, "Decision simulator", "🎛️", "Decide"),
    (night_day, "Night vs day", "🌙", "Evidence"),
    (city_page, "City profitability", "🏙️", "Evidence"),
    (experiment_page, "Experiment", "🧪", "Evidence"),
    (customers, "Customers", "👥", "Evidence"),
    (forecast_page, "Forecast", "📈", "Evidence"),
    (quality, "Data quality", "🧹", "Check"),
    (chat, "Ask the data", "💬", "Check"),
]
menu = {}
for f, t, i, section in PAGES:
    menu.setdefault(section, []).append(st.Page(f, title=t, icon=i, url_path=f.__name__, default=f is overview))
st.navigation(menu).run()
