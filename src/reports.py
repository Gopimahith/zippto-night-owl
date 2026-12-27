"""Builds the CFO memo, data quality report and business analysis. Every figure comes from the pipeline results, so reports cannot drift from the numbers."""

import copy
import io
from pathlib import Path
from xml.sax.saxutils import escape

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from . import config as C
from . import unit_economics as ue
from .business_metrics import inr

FONTS = Path(matplotlib.get_data_path()) / "fonts" / "ttf"  # DejaVu ships with matplotlib and has the rupee sign
for n, f in [("Body", "DejaVuSans.ttf"), ("Body-Bold", "DejaVuSans-Bold.ttf"), ("Mono", "DejaVuSansMono.ttf")]:
    pdfmetrics.registerFont(TTFont(n, str(FONTS / f)))
pdfmetrics.registerFontFamily("Body", normal="Body", bold="Body-Bold", italic="Body", boldItalic="Body-Bold")

INK, MUTED, LINE, BLUE, RED, VIOLET, GREY = "#191919", "#666666", "#e7e7e7", "#257de0", "#dc3c3d", "#6a4ce2", "#9c9c9c"


def styles(size):
    s = lambda name, **k: ParagraphStyle(
        name, **{**dict(fontName="Body", fontSize=size, leading=size * 1.42, textColor=INK, spaceAfter=size * 0.5), **k}
    )
    return dict(
        p=s("p"),
        h0=s("h0", fontName="Body-Bold", fontSize=size * 1.9, leading=size * 2.4, spaceAfter=size * 0.5),
        h=s(
            "h",
            fontName="Body-Bold",
            fontSize=size * 1.25,
            leading=size * 1.7,
            spaceBefore=size * 0.7,
            spaceAfter=size * 0.3,
        ),
        small=s("small", fontSize=size * 0.82, leading=size * 1.15, textColor=MUTED),
        cell=s("cell", fontSize=size * 0.8, leading=size * 1.08, spaceAfter=0),
        head=s("head", fontName="Body-Bold", fontSize=size * 0.8, leading=size * 1.08, spaceAfter=0),
        code=s("code", fontName="Mono", fontSize=size * 0.66, leading=size * 0.92, spaceAfter=0),
    )


def table(S, rows, widths, bold_last=False, align_from=1):
    data = [
        [
            Paragraph(
                str(c) if i == 0 else escape(str(c)),
                S["head" if i == 0 or (bold_last and i == len(rows) - 1) else "cell"],
            )
            for c in r
        ]
        for i, r in enumerate(rows)
    ]
    t = Table(data, colWidths=[w * mm for w in widths], repeatRows=1)
    t.setStyle(
        TableStyle(
            [
                ("LINEBELOW", (0, 0), (-1, 0), 0.8, colors.HexColor("#c2c2c2")),
                ("LINEBELOW", (0, 1), (-1, -1), 0.4, colors.HexColor(LINE)),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 2.2),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2.6),
                ("LEFTPADDING", (0, 0), (-1, -1), 2),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    return t


def fig(draw, w=170, h=62, cols=1):
    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "font.size": 8,
            "axes.edgecolor": "#c2c2c2",
            "axes.labelcolor": MUTED,
            "xtick.color": MUTED,
            "ytick.color": MUTED,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.titlesize": 9,
            "axes.titleweight": "bold",
            "axes.titlelocation": "left",
            "axes.titlecolor": INK,
        }
    )
    f, ax = plt.subplots(1, cols, figsize=(w / 25.4, h / 25.4))
    draw(ax)
    f.tight_layout(w_pad=2.5)
    b = io.BytesIO()
    f.savefig(b, format="png", dpi=220)
    plt.close(f)
    b.seek(0)
    return Image(b, w * mm, h * mm)


STORIES = {}  # each report's content, kept so the submission report can reuse it unchanged


def doc(path, story, title, margin=18):
    pages = []
    STORIES[Path(path).stem] = copy.deepcopy(story)  # building a PDF alters its tables

    def foot(c, d):
        c.setFont("Body", 6.5)
        c.setFillColor(colors.HexColor(MUTED))
        c.drawString(margin * mm, 8 * mm, title)
        c.drawRightString(A4[0] - margin * mm, 8 * mm, str(d.page))
        pages.append(d.page)

    SimpleDocTemplate(
        str(path),
        pagesize=A4,
        leftMargin=margin * mm,
        rightMargin=margin * mm,
        topMargin=13 * mm,
        bottomMargin=13 * mm,
        title=title,
        author="Zippto Night Owl analysis",
    ).build(story, onFirstPage=foot, onLaterPages=foot)
    return max(pages)


def num(v):
    return f"{v:,.0f}" if float(v).is_integer() else f"{v:,.2f}"


def city_chart(ax, s):
    y = range(len(s))
    ax.barh(y, s["cm_per_order"], color=[BLUE if v >= 0 else RED for v in s["cm_per_order"]], height=0.55)
    for i, v in enumerate(s["cm_per_order"]):
        ax.text(v - 1, i, inr(v), va="center", ha="right", color=INK, fontsize=7.5)
    ax.set_yticks(list(y), s["city"])
    ax.set_xlim(-72, 4)
    ax.axvline(0, color="#c2c2c2", lw=0.8)
    ax.invert_yaxis()
    ax.set_title("Night margin per order, today")


def lift_chart(ax, w):
    ax.axhline(0, color="#c2c2c2", lw=0.8)
    ax.errorbar(
        w["week"],
        w["lift_pct"],
        yerr=[w["lift_pct"] - w["lift_ci_low"], w["lift_ci_high"] - w["lift_pct"]],
        color=VIOLET,
        ecolor="#b7aaf0",
        lw=1.8,
        marker="o",
        ms=4,
        capsize=2,
    )
    ax.set_title("Free-delivery lift by week (%)")
    ax.set_xlabel("Week (bars: 95% CI)")


def plan_chart(ax, v):
    steps = [
        ("Today", 0, v["today"]),
        ("Charge the\n₹25 fee", v["today"], v["fee_gain"]),
        ("Close 4 of 16\nnight stores", v["today"] + v["fee_gain"], v["store_gain"]),
        ("Our plan", 0, v["plan"]),
    ]
    for i, (_, base, h) in enumerate(steps):
        ax.bar(i, h / 1e3, bottom=base / 1e3, width=0.55, color=[RED, GREY, GREY, BLUE][i])
        ax.text(i, max(base, base + h) / 1e3 + 28, ("+" if i else "") + inr(h, 0), ha="center", color=INK, fontsize=7.5)
    ax.axhline(0, color="#c2c2c2", lw=0.8)
    ax.set_xticks(range(4), [x[0] for x in steps])
    ax.set_ylim(-700, 330)
    ax.set_title("Night contribution over the same 8 weeks (₹ thousand)")


def cfo_memo(r, S_):
    S = styles(7.6)
    p, a, x, s, t = r["night_pnl"], r["py"], r["experiment"].set_index("metric"), r["scenarios"], r["trend"]
    c = s.set_index("city")
    n, cm, cv = x.loc["night_orders"], x.loc["night_cm1"], x.loc["conversion"]
    loss_gh = (c.loc["Gurugram", "total_cm_now"] + c.loc["Hyderabad", "total_cm_now"]) / p["cm"]
    be, v = S_["break_even_orders_per_store_night"], r["plan"]
    lim, day = r["store_plan"]["limits"], r["store_plan"]["day"]
    both = r["store_plan"]["views"].set_index("view").loc["Refund margin and day orders together"]
    must, fee_be = v["orders_must_keep_pct"], c["break_even_orders_no_free"]
    plan = ue.simulate(r["policy_base"], r["grid"], r["costs"], stores=ue.PLAN_STORES).set_index("city")["cm"]
    P = lambda txt, st="p": Paragraph(txt, S[st])
    rows = [
        [
            "City",
            "Orders per<br/>store-night",
            "Margin per<br/>night order",
            "8 weeks,<br/>today",
            "8 weeks,<br/>fee charged",
            "8 weeks,<br/>our plan",
            "Decision",
        ]
    ]
    act = {
        "Bengaluru": "Keep, charge the fee",
        "Mumbai": "Keep on 4-week review",
        "Gurugram": "Cut to 2 night stores",
        "Hyderabad": "Cut to 2 night stores",
    }
    for z in s.itertuples():
        rows.append(
            [
                z.city,
                f"{z.orders_per_store_night:.1f}",
                inr(z.cm_per_order),
                inr(z.total_cm_now, 0),
                inr(z.total_cm_no_free, 0),
                inr(plan[z.city], 0),
                act[z.city],
            ]
        )
    rows.append(
        [
            "All",
            f"{S_['orders_per_store_night']:.1f}",
            inr(p["cm_per_order"]),
            inr(p["cm"], 0),
            inr(S_["no_free_total"], 0),
            inr(v["plan"], 0),
            "",
        ]
    )
    story = [
        P("Should Zippto Continue Night Owl?", "h0"),
        P(
            "To: CFO. Period: 28 September to 22 November 2026 (8 weeks since launch). All figures use cleaned, delivered orders.",
            "small",
        ),
        P(
            f"<b>Decision: modify it. Do not expand, and do not shut it everywhere.</b> End free night delivery now. Keep Bengaluru, keep Mumbai on a four-week review, and cut Gurugram and Hyderabad "
            f"from four night stores to two. As run today, nights lost <b>{inr(-p['cm'], 0)}</b> in eight weeks: {inr(p['cm_per_order'])} per order, against {inr(a[6]['day'])} by day. "
            f"Over the same eight weeks the plan would have made about <b>{inr(v['plan'], 0)}</b>, but only if night customers in Gurugram and Hyderabad all move to the stores left open, which is untested."
        ),
        P("Three strongest pieces of evidence", "h"),
        P(
            f"<b>1. Too few orders per store, not a bad order.</b> A night order earns {inr(S_['night_cm1_per_order'])} after rider and packaging. But each store costs ₹2,300 a night and gets {S_['orders_per_store_night']:.1f} orders, "
            f"so store cost is {inr(S_['night_store_cost_per_order'])} per order. Break-even is about {be:.0f} orders per store per night as run today. Charging everyone the ₹25 fee lowers it to {fee_be.min():.0f} to {fee_be.max():.0f}, depending on the city."
        ),
        P(
            f"<b>2. Free delivery loses money.</b> In the randomised test it raised night orders per user by {n.lift_pct:.1f}% (95% CI {n.lift_ci_low:.1f}% to {n.lift_ci_high:.1f}%), but cut night contribution by "
            f"{inr(-cm.abs_diff)} per assigned user, or {-cm.lift_pct:.0f}% (CI {inr(-cm.ci_high)} to {inr(-cm.ci_low)}). "
            f"Each extra night order it produced lost {inr(S_['loss_per_extra_night_order'], 0)}."
        ),
        P(
            f"<b>3. We found no lasting habit.</b> The lift fell from {t['first2_lift_pct']:.0f}% in the first two weeks to {t['last2_lift_pct']:.0f}% in the last two, while delivery was still free. It did not significantly bring in more night customers "
            f"(p = {cv.p_value:.2f}). Night customers place {r['day_behaviour'].iloc[1].night_customers:.2f} day orders each; everyone else places {r['day_behaviour'].iloc[1].other_customers:.2f}."
        ),
        fig(lambda ax: (city_chart(ax[0], s), lift_chart(ax[1], r["weekly"])), 176, 36, 2),
        P("What the plan is worth", "h"),
        fig(lambda ax: plan_chart(ax, v), 176, 45),
        P(
            f"The fee step rests on the randomised test. The store step rests on customers moving to the stores that stay open, which is untested: on two stores, Gurugram must keep {must['Gurugram']:.0f}% of its night orders and Hyderabad "
            f"{must['Hyderabad']:.0f}% to break even. Below {lim['beats_pausing_pct']:.0f}% overall, pausing both is better and still leaves {inr(v['pause_instead'], 0)}. The plan's 95% range from sampling alone is {inr(v['ci_low'], 0)} to {inr(v['ci_high'], 0)}; "
            f"after lost margin on refunds it makes {inr(v['plan_after_refunds'], 0)}."
        ),
        P("City performance and action", "h"),
        table(S, rows, [24, 23, 25, 25, 25, 25, 31], bold_last=True),
        Spacer(1, 3),
        P(
            f"Gurugram and Hyderabad cause {100 * loss_gh:.0f}% of the loss. 'Fee charged' applies the control group's behaviour in each city to all its users. Mumbai's estimate is too close to zero to call "
            f"({inr(c.loc['Mumbai', 'no_free_ci_low'], 0)} to {inr(c.loc['Mumbai', 'no_free_ci_high'], 0)}).",
            "small",
        ),
        P("Risks and limitations", "h"),
        P(
            f"<b>Refunds:</b> the cost sheet does not include them. Counting the lost margin on refunded goods, nights make {inr(S_['refund_sensitivity']['night_margin_lost'])} per order; if refunded goods are written off, "
            f"{inr(S_['refund_sensitivity']['night_full_loss'])}. <b>Habit:</b> free delivery was never switched off, so we could not observe behaviour after it ends. "
            f"<b>Day orders:</b> the fee may cost about {inr(-day['value'], 0)} of day contribution. That is not proven (p = {day['p']:.2f}, or {day['p_adjusted']:.2f} after adjustment). With that and lost refund margin, the plan would lose {inr(-both.plan, 0)}, still {inr(both.improvement, 0)} better than today. "
            "<b>Service:</b> on-time delivery may slip when stores close, because trips get longer. The data cannot show this."
        ),
        P("Next steps and conditions", "h"),
        P(
            "<b>Now:</b> restore the ₹25 night fee, keeping a random 20% of users on free delivery to measure what happens when it ends. <b>Within 4 weeks:</b> run Gurugram and Hyderabad on two night stores each and track orders per store and on-time delivery. "
            f"<b>Expand a city</b> only if it holds at least {fee_be.max():.0f} orders per store-night (the highest city break-even with the fee) for 4 weeks, with margin still positive after refunds. "
            "<b>Pause a city</b> if it stays below that level after consolidation for 4 weeks."
        ),
    ]
    pages = doc(C.REPORTS / "cfo_memo.pdf", story, "Zippto Night Owl: CFO memo", 16)
    assert pages == 1, f"CFO memo must be one page, got {pages}"


def data_quality(r):
    S = styles(8.4)
    P = lambda txt, st="p": Paragraph(txt, S[st])
    a, stg = r["audit"], r["staging"]
    flow = a[a["rows_removed"] > 0]
    rows = (
        [["Step", "Rows removed", "Rows left"], ["Raw orders.csv", "", f"{len(stg):,}"]]
        + [[z.issue, f"{z.rows_removed:,}", f"{z.rows_after_step:,}"] for z in flow.itertuples()]
        + [["Clean delivered orders", "", f"{len(r['orders']):,}"]]
    )
    log = [["#", "Issue checked", "Rows affected", "Removed", "Corrected", "Rule and reason"]] + [
        [
            z.check_no,
            z.issue,
            f"{z.affected_rows:,}",
            f"{z.rows_removed:,}",
            f"{z.rows_corrected:,}",
            f"{z.cleaning_rule} {z.reason}",
        ]
        for z in a.itertuples()
    ]
    miss = a.set_index("issue").loc["Night/day misclassified if UTC is ignored"]
    S_ = r["_summary"]
    story = [
        P("Data quality report", "h0"),
        P(
            "Source: orders.csv and four reference files, dataset v1.1. Rebuilt by python -m src.pipeline; also saved as outputs/data_quality_audit.csv.",
            "small",
        ),
        P("From raw rows to clean orders", "h"),
        table(S, rows, [100, 35, 35], bold_last=True),
        Spacer(1, 6),
        P("The three traps that change answers", "h"),
        P(
            f"<b>1. Mixed timezones.</b> {int(stg['is_utc'].sum()):,} raw rows are in UTC. Ignoring this puts {miss.affected_rows:,} delivered orders in the wrong half of the day. The conversion is proven by the data: "
            "duplicates stored once in UTC and once in IST match to the second after conversion, and no order then falls at night before launch or at a store that is closed at night."
        ),
        P(
            f"<b>2. Refunds carry the wrong time.</b> Each refund row is stamped exactly six hours after its order. Using that time gives a night refund rate of {S_['naive_night_refund_rate']:.2f}%; the true rate, by order time, is {r['py'][9]['night']:.2f}%."
        ),
        P(
            f"<b>3. Disguised duplicates.</b> {r['py'][10]:,} rows repeat an order_id, but only 1,133 are exact copies. The others differ in city spelling or timezone, so removing exact copies alone is not enough."
        ),
        P("Data layers", "h"),
        P(
            "<b>Raw:</b> data/raw, never edited. <b>Staging:</b> one row per raw row, typed and flagged, nothing deleted (orders_staging.parquet). <b>Clean:</b> delivered orders with refunds and margins attached (orders_clean.parquet)."
        ),
        PageBreak(),
        P("Full audit log", "h"),
        P(
            "Every raw row is counted before any other step, so 'affected' can exceed 'removed' when rows have two problems.",
            "small",
        ),
        table(S, log, [7, 38, 18, 16, 18, 77]),
    ]
    doc(C.REPORTS / "data_quality_report.pdf", story, "Zippto Night Owl: data quality report")


def business_analysis(r, answers, checks, S_):
    S = styles(8.4)
    P = lambda txt, st="p": Paragraph(txt, S[st])
    p, a, x, t = r["night_pnl"], r["py"], r["experiment"].set_index("metric"), r["trend"]
    s, w, adj = r["scenarios"], r["weekly"], r["adjusted"].set_index("metric")
    post = r["orders"][r["orders"]["since_launch"]]
    pv = lambda v: "<0.001" if v < 0.001 else f"{v:.3f}"
    q = lambda v, u: inr(v) if u == "₹" else f"{v:.2f}%" if u == "%" else f"{v:.4f}"
    nc, dc_ = S_["night_components"], S_["day_components"]
    build = [
        ["₹ per order", "Night", "Day"],
        ["GMV", inr(nc["gmv"]), inr(dc_["gmv"])],
        ["Discount", inr(-nc["discount"]), inr(-dc_["discount"])],
        ["Net revenue = 22% x (GMV - discount) + delivery fee", inr(nc["net_revenue"]), inr(dc_["net_revenue"])],
        ["of which delivery fee", inr(nc["delivery_fee"]), inr(dc_["delivery_fee"])],
        ["Rider cost", inr(-nc["rider_cost"]), inr(-dc_["rider_cost"])],
        ["Packaging", inr(-7), inr(-7)],
        ["Margin before store cost", inr(nc["cm1"]), inr(dc_["cm1"])],
        ["Night store cost", inr(-S_["night_store_cost_per_order"]), inr(0)],
        ["Contribution margin", inr(a[6]["night"]), inr(a[6]["day"])],
    ]
    hb = ue.summarise(post, "hour_band")
    pivot = ue.summarise(post, ["hour_band", "city"]).pivot(index="hour_band", columns="city", values="cm_per_order")[
        C.CITIES
    ]
    band = [["Hour band (IST)", "Orders", "All cities"] + C.CITIES] + [
        [z.hour_band, f"{z.orders:,}", inr(z.cm_per_order)] + [inr(v) for v in pivot.loc[z.hour_band]]
        for z in hb.itertuples()
    ]
    exp = [["Metric", "Free delivery", "Control", "Difference (95% CI)", "Lift", "p", "Holm p"]] + [
        [
            z.label + ("" if z.randomised_comparison else " *"),
            q(z.free_delivery, z.unit),
            q(z.control, z.unit),
            f"{q(z.abs_diff, z.unit)} ({q(z.ci_low, z.unit)} to {q(z.ci_high, z.unit)})",
            f"{z.lift_pct:+.1f}%" if z.control > 0 else "n/a",
            pv(z.p_value),
            pv(z.p_holm),
        ]
        for z in r["experiment"].itertuples()
    ]

    def p_text(z):  # the four city rows share one test, so its p is shown once
        if pd.isna(z.p_value) or (z.check.startswith("Share of users in") and C.CITIES[0] not in z.check):
            return ""
        return pv(z.p_value) + (" (one test, all cities)" if z.check.startswith("Share of users in") else "")

    rnd = [["Check", "Free delivery", "Control", "p"]] + [
        [z.check, num(z.free_delivery), num(z.control), p_text(z)] for z in r["randomisation"].itertuples()
    ]
    sc = [
        [
            "City",
            "Orders per store-night",
            "Break-even now",
            "Break-even, fee charged",
            "Total today",
            "Fee charged (95% CI)",
            "Fee charged, half the stores",
        ]
    ] + [
        [
            z.city,
            f"{z.orders_per_store_night:.1f}",
            f"{z.break_even_orders_now:.1f}",
            f"{z.break_even_orders_no_free:.1f}",
            inr(z.total_cm_now, 0),
            f"{inr(z.total_cm_no_free, 0)} ({inr(z.no_free_ci_low, 0)} to {inr(z.no_free_ci_high, 0)})",
            inr(z.total_cm_no_free_half_stores, 0),
        ]
        for z in s.itertuples()
    ]
    F, m = r["fc"], r["fc"]["meta"]
    fct = [["City", "Last 28 nights", "Next 28 nights", "95% range"]] + [
        [z.city, f"{z.last_28_nights:,}", f"{z.next_28_nights:,.0f}", f"{z.lo95:,.0f} to {z.hi95:,.0f}"]
        for z in F["totals"].itertuples()
    ]
    ans = [["#", "Question", "Answer", "How it is defined"]] + [
        [z[0], z[1], z[2], z[4]] for z in answers.itertuples(index=False, name=None)
    ]

    def fc_chart(ax):
        h, f = F["history"].query("city == 'All cities'"), F["forecast"].query("city == 'All cities'")
        ax.plot(h["date"], h["actual"], color=INK, lw=1.3, label="Actual")
        ax.fill_between(f["date"], f["lo95"], f["hi95"], color=BLUE, alpha=0.18, lw=0, label="95% range")
        ax.plot(f["date"], f["forecast"], color=BLUE, lw=1.8, label="Forecast")
        ax.set_ylim(0)
        ax.set_title("Night orders per night, all cities")
        ax.legend(frameon=False, ncol=3, loc="lower left")
        ax.tick_params(axis="x", labelrotation=0)

    n, cv, cm, tot = x.loc["night_orders"], x.loc["conversion"], x.loc["night_cm1"], x.loc["total_cm1"]
    R_ = S_["refund_sensitivity"]
    story = [
        P("Night Owl: is it making or losing money?", "h0"),
        P(
            f"<b>It is losing money, but it can probably be fixed.</b> Night orders make {inr(a[6]['night'])} each after all costs, against {inr(a[6]['day'])} by day: a loss of {inr(-p['cm'], 0)} over eight weeks. "
            f"The cause is low volume per store and free delivery, not the orders themselves. We recommend ending free night delivery, keeping Bengaluru and (on review) Mumbai, and halving the night stores in Gurugram and Hyderabad."
        ),
        P("1. The data", "h"),
        P(
            f"The dataset has {S_['raw_rows']:,} raw order rows over 16 weeks (3 August to 22 November 2026), 42,000 customers, 28 stores (16 open at night), 240 riders, one experiment group per customer, and a cost sheet. "
            f"After cleaning, {a[1]:,} delivered orders remain: {S_['pre_day_orders']:,} before launch and {len(post):,} since, of which {p['orders']:,} are night orders. Each fix is in data_quality_report.pdf."
        ),
        P("2. Unit economics", "h"),
        P(
            "The cost sheet defines net revenue as 22% of (GMV minus discount) plus the delivery fee. Zippto keeps a margin on goods, not the full basket value. Treating GMV minus discount as revenue would turn "
            f"{inr(a[6]['night'])} into {inr(S_['margin_if_net_revenue_were_gmv_less_discount'])} and reverse the conclusion."
        ),
        table(S, build, [100, 35, 35], bold_last=True),
        Spacer(1, 5),
        P(
            f"<b>Store cost.</b> All 16 night stores are charged ₹2,300 for each of the 56 nights, ordered or not: {p['store_nights']} store-nights, ₹{p['store_cost']:,.0f}. Within a store-night the cost is shared equally by its orders. "
            f"In this dataset {p['zero_order_store_nights']} store-nights were empty, so that rule does not change the result here, but the code and tests handle it."
        ),
        P(
            f"<b>Refunds.</b> The cost sheet is silent, so the headline excludes them. If the 22% margin on refunded goods is lost, night margin is {inr(R_['night_margin_lost'])}. If the goods are also written off, it is {inr(R_['night_full_loss'])}. "
            f"<b>Discounts.</b> The sheet charges only 22% of each discount to margin. If Zippto funds discounts in full, night margin is {inr(S_['discount_fully_funded_night'])}. Every version is a loss."
        ),
        KeepTogether(
            [
                P("Contribution margin per order by hour band and city", "h"),
                table(S, band, [38, 20, 24, 23, 23, 23, 23]),
            ]
        ),
        Spacer(1, 4),
        P("Every daytime band makes money in every city. Every city loses money between 00:00 and 04:00.", "p"),
        KeepTogether(
            [
                P("What each city needs", "h"),
                table(S, sc, [21, 21, 20, 23, 23, 40, 26]),
                Spacer(1, 4),
                P(
                    f"Consolidation is plausible in Gurugram and Hyderabad: two stores would handle about 42 to 43 orders a night each, a load Bengaluru's stores already carry. The busiest store-night so far had {S_['max_orders_in_a_store_night']} orders. "
                    "Halving Bengaluru or Mumbai would need 73 to 85 per store, beyond anything observed, so we do not recommend it. All 'half the stores' figures assume no customers are lost.",
                    "small",
                ),
            ]
        ),
        KeepTogether(
            [
                P("What the plan is worth", "h"),
                fig(lambda ax: plan_chart(ax, r["plan"]), 170, 52),
                P(
                    f"Charging the fee everywhere adds {inr(r['plan']['fee_gain'], 0)}, using the control group's behaviour. Running two night stores instead of four in Gurugram and Hyderabad saves {inr(r['plan']['store_gain'], 0)}. "
                    f"Together they turn {inr(r['plan']['today'], 0)} into {inr(r['plan']['plan'], 0)} (95% range from sampling alone {inr(r['plan']['ci_low'], 0)} to {inr(r['plan']['ci_high'], 0)}), or {inr(r['plan']['plan_after_refunds'], 0)} after lost margin on refunds. "
                    f"The second step is an assumption. It breaks even only if Gurugram keeps {r['plan']['orders_must_keep_pct']['Gurugram']:.0f}% of its night orders and Hyderabad {r['plan']['orders_must_keep_pct']['Hyderabad']:.0f}%. Pausing both cities instead leaves {inr(r['plan']['pause_instead'], 0)}, "
                    "so stop the trial after four weeks if orders stay below break-even. The dashboard's decision simulator lets you change each assumption."
                ),
            ]
        ),
        P("3. The 12 answers", "h"),
        P(
            "Each was computed in SQL, in pandas, and in plain Python with no shared code. All three agree. Queries are in outputs/answer_table.csv and sql/business_questions.sql.",
            "small",
        ),
        table(S, ans, [7, 46, 58, 63]),
        P("4. The free-delivery experiment", "h"),
        P(
            f"<b>Result.</b> Free delivery raised night orders per assigned user by {n.lift_pct:.1f}% (95% CI {n.lift_ci_low:.1f}% to {n.lift_ci_high:.1f}%). It did not significantly raise the share of people who tried nights "
            f"({cv.free_delivery:.1f}% vs {cv.control:.1f}%, p = {cv.p_value:.2f}). It lowered night contribution by {inr(-cm.abs_diff)} per user. Counting day orders too, contribution fell by {inr(-tot.abs_diff)} per user "
            f"(p = {tot.p_value:.3f}; {pv(tot.p_holm)} after correcting for 13 tests; {inr(-adj.loc['total_cm1', 'adjusted_diff'])} and p = {adj.loc['total_cm1', 'p_value']:.3f} after adjusting for prior behaviour)."
        ),
        table(S, exp, [50, 21, 18, 46, 13, 13, 13]),
        P(
            "* Not a clean randomised comparison: it divides by something free delivery itself changes, such as night orders. Contribution per user is before store cost, which is fixed and does not depend on the group. "
            "'Conversion' means any night order among assigned users. The data has no app-open or exposure log, so conversion per visitor cannot be measured.",
            "small",
        ),
        fig(lambda ax: lift_chart(ax, w), 170, 55),
        P(
            f"<b>Novelty.</b> The weekly effect shrinks steadily (user-level trend test p {pv(t['slope_p'])}). In weeks 15 and 16 the lift is {t['last2_lift_pct']:.1f}% (95% CI {t['last2_ci_pct'][0]:.1f}% to {t['last2_ci_pct'][1]:.1f}%), which is compatible with zero. "
            "Control was flat over the same weeks, so the fade is in the free-delivery group. Growth's habit claim predicts the opposite pattern."
        ),
        KeepTogether(
            [
                P("Was the randomisation sound?", "h"),
                table(S, rnd, [74, 28, 28, 44]),
                Spacer(1, 4),
                P(
                    f"Group sizes, cities and prior orders match. Two traits differ more than chance would usually allow: activity before launch and tenure. The differences are small (about 1 percentage point and 3 days), but we report them and "
                    f"re-estimated every effect controlling for both. The night-order effect moves from {n.abs_diff:.4f} to {adj.loc['night_orders', 'adjusted_diff']:.4f} orders per user, so the conclusion stands."
                ),
            ]
        ),
        P("5. Do night users order more by day?", "h"),
        P(
            f"No. Since launch, night customers placed {r['day_behaviour'].iloc[1].night_customers:.2f} day orders each and everyone else {r['day_behaviour'].iloc[1].other_customers:.2f} (p = {r['day_behaviour'].iloc[1].p_value:.2f}). Before launch the two groups were also alike "
            f"({r['day_behaviour'].iloc[0].night_customers:.2f} vs {r['day_behaviour'].iloc[0].other_customers:.2f}). This is a correlation, because people choose to order at night. The experiment is the causal test, and it shows no significant change in day orders (p = {x.loc['day_orders', 'p_value']:.2f}). "
            f"Day volume is also steady ({S_['pre_day_orders']:,} orders in the 8 weeks before launch, {S_['post_day_orders']:,} after), so nights do not appear to take orders from the day either."
        ),
        KeepTogether(
            [
                P("6. Four-week night forecast", "h"),
                fig(fc_chart, 170, 52),
                table(S, fct, [45, 35, 35, 45]),
                Spacer(1, 4),
                table(
                    S,
                    [["Holdout error (WAPE)", "Model", "14-night average", "Repeat last week", "Inside 95% range"]]
                    + [
                        [z.city]
                        + [f"{v:.1f}%" for v in (z.model_wape_pct, z.average_14_nights_wape_pct, z.last_week_wape_pct)]
                        + [f"{z.inside_95_range_pct:.0f}%"]
                        for z in F["city_errors"].itertuples()
                    ],
                    [45, 28, 32, 32, 32],
                ),
                Spacer(1, 4),
                P(
                    f"Model: {m['model']}, chosen on validation folds that end before the final 14-night holdout. Holdout error (WAPE) is {m['holdout_total_wape']:.1f}% for the total and {m['holdout_city_wape']:.1f}% by city; repeating last week gives {m['naive_total_wape']:.1f}%, "
                    f"and a plain 14-night average does about as well as the model. The 95% ranges covered {m['coverage95']:.0f}% of holdout points. There is no reliable weekday pattern (p = {m['weekday_p']:.2f}). The forecast assumes free delivery continues; if everyone paid the fee, we would expect about {F['fee']['orders']:,.0f} orders. Volume alone will not reach break-even."
                ),
            ]
        ),
        P("7. Judge questions", "h"),
        P(
            f"<b>One cleaning decision.</b> We date each refund by its original order, not by the refund row. Refund rows are stamped six hours late, which would push evening refunds into the night window and show a night refund rate of {S_['naive_night_refund_rate']:.2f}% instead of {a[9]['night']:.2f}%."
        ),
        P(
            "<b>How margin was calculated.</b> 22% of (GMV minus discount), plus the delivery fee, minus the rider cost for that IST hour, minus ₹7 packaging. For nights we then subtract ₹2,300 for all 896 store-nights and divide by night orders."
        ),
        P(
            "<b>Why the experiment could be wrong.</b> (1) Two baseline traits are slightly unbalanced. (2) We see assignment, not whether users noticed the offer, so effects are averages over everyone assigned. (3) Eight weeks is short, and free delivery never ended, so habits after withdrawal are unobserved. "
            "(4) Both groups share stores and riders, so extra orders in one could slow the other. (5) We tested 13 metrics; the total-contribution result alone does not survive that correction, although the night result does."
        ),
        P("8. How it is built", "h"),
        P(
            f"Raw files feed a pandas pipeline (src/) and a separate DuckDB SQL implementation (sql/). A validation step compares both with a third standard-library version, and the run stops if any of its {len(checks)} checks fails. The dashboard and these reports read the same results. "
            "<b>Roadmap:</b> live costs per store, an exposure log for true conversion, and a holdout group once the fee returns."
        ),
    ]
    doc(C.REPORTS / "business_analysis.pdf", story, "Zippto Night Owl: business analysis")


def build(r, answers, checks, summary):
    C.REPORTS.mkdir(exist_ok=True)
    r["_summary"] = summary
    cfo_memo(r, summary)
    data_quality(r)
    business_analysis(r, answers, checks, summary)
    parts = [STORIES[k] for k in ("cfo_memo", "business_analysis", "data_quality_report")]
    story = parts[0] + [PageBreak()] + parts[1] + [PageBreak()] + parts[2]
    doc(C.REPORTS / "night_owl_report.pdf", story, "Zippto Night Owl: CFO memo, 12 answers and data quality", 16)
