"""Five-minute presentation (native PowerPoint charts, speaker notes) and the jury Q&A. Figures come from the results."""

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION, XL_TICK_LABEL_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

import pandas as pd

from . import config as C
from .business_metrics import inr

NAVY, AMBER, ICE, WHITE, INK, MUTED, RED, BLUE, GREY = (
    RGBColor.from_string(h)
    for h in ["141B3C", "F2B441", "E9EDF8", "FFFFFF", "1B1F33", "5A6078", "C8372D", "2F5BD0", "A3A8B8"]
)
FONT = "Calibri"


def text(slide, x, y, w, h, runs, size=16, color=INK, bold=False, gap=6):
    """runs: one string per paragraph; **x** at the start of a paragraph makes that part bold."""
    f = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h)).text_frame
    f.word_wrap = True
    f.margin_left = f.margin_right = f.margin_top = f.margin_bottom = 0
    for i, t in enumerate([runs] if isinstance(runs, str) else runs):
        p = f.paragraphs[0] if i == 0 else f.add_paragraph()
        p.space_after = Pt(gap)
        parts = t.split("**")
        for j, part in enumerate(parts):
            if part:
                r = p.add_run()
                r.text = part
                r.font.size, r.font.name, r.font.bold = Pt(size), FONT, bold or j % 2 == 1
                r.font.color.rgb = color
    return f


def card(slide, x, y, w, h, big, small, fill=ICE, color=NAVY, note=INK, size=32):
    s = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    s.adjustments[0] = 0.08
    s.fill.solid()
    s.fill.fore_color.rgb = fill
    s.line.fill.background()
    s.shadow.inherit = False
    text(slide, x + 0.25, y + 0.12, w - 0.5, 0.7, big, size, color, True)
    text(slide, x + 0.25, y + 0.14 + size / 50, w - 0.5, h - 0.5 - size / 50, small, 15, note)


def tidy(chart, title, fmt, legend=False):
    chart.has_title, chart.has_legend = True, legend
    chart.font.size, chart.font.name, chart.font.color.rgb = Pt(12), FONT, MUTED
    chart.chart_title.text_frame.text = title
    run = chart.chart_title.text_frame.paragraphs[0].runs[0]
    run.font.size, run.font.bold, run.font.color.rgb = Pt(14), True, INK
    if legend:
        chart.legend.position, chart.legend.include_in_layout = XL_LEGEND_POSITION.BOTTOM, False
    v, c = chart.value_axis, chart.category_axis
    v.major_gridlines.format.line.color.rgb = RGBColor.from_string("E1E4EC")
    v.format.line.fill.background()
    v.tick_labels.number_format, v.tick_labels.number_format_is_linked = fmt, False
    c.tick_label_position = XL_TICK_LABEL_POSITION.LOW
    c.format.line.color.rgb = GREY


def bar_chart(slide, x, y, w, h, title, cats, values, colors, fmt):
    data = CategoryChartData()
    data.categories = cats
    data.add_series(title, values)
    ch = slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(x), Inches(y), Inches(w), Inches(h), data).chart
    tidy(ch, title, fmt)
    p = ch.plots[0]
    p.gap_width, p.has_data_labels = 60, True
    p.data_labels.number_format, p.data_labels.number_format_is_linked = fmt, False
    p.data_labels.position, p.data_labels.font.size = XL_LABEL_POSITION.OUTSIDE_END, Pt(13)
    p.data_labels.font.color.rgb = INK
    p.series[0].invert_if_negative = False
    for i, c in enumerate(colors):
        pt = p.series[0].points[i]
        f = pt.format.fill
        f.solid()
        f.fore_color.rgb = c
    for dpt in p.series[0]._element.findall(qn("c:dPt")):  # otherwise PowerPoint draws negative bars hollow
        flag = dpt.find(qn("c:invertIfNegative"))
        if flag is None:
            flag = dpt.makeelement(qn("c:invertIfNegative"), {})
            dpt.insert(1, flag)
        flag.set("val", "0")
    ch.value_axis.visible = False
    ch.value_axis.has_major_gridlines = False
    return ch


def line_chart(slide, x, y, w, h, title, cats, series, fmt, legend=False):
    data = CategoryChartData()
    data.categories = cats
    for name, values, _ in series:
        data.add_series(name, values)
    ch = slide.shapes.add_chart(XL_CHART_TYPE.LINE_MARKERS, Inches(x), Inches(y), Inches(w), Inches(h), data).chart
    tidy(ch, title, fmt, legend)
    for s, (_, _, c) in zip(ch.plots[0].series, series):
        s.smooth = False
        s.format.line.color.rgb, s.format.line.width = c, Pt(2.5)
        s.marker.format.fill.solid()
        s.marker.format.fill.fore_color.rgb = c
        s.marker.format.line.color.rgb = c
    return ch


def deck(r, S_):
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    layout = prs.slide_layouts[5]  # title only; set its title once so every slide inherits the same position and font
    for ph in list(layout.placeholders):
        if ph.placeholder_format.type != 1 and ph.placeholder_format.idx != 0:
            ph._element.getparent().remove(ph._element)
    t = layout.placeholders[0]
    t.left, t.top, t.width, t.height = Inches(0.6), Inches(0.4), Inches(12.1), Inches(1.15)

    def slide(title, notes, dark=False):
        s = prs.slides.add_slide(layout)
        if dark:
            s.background.fill.solid()
            s.background.fill.fore_color.rgb = NAVY
        f = s.shapes.title.text_frame
        f.word_wrap, f.margin_left, f.text = True, 0, title
        p = f.paragraphs[0]
        p.alignment = 1
        p.runs[0].font.size, p.runs[0].font.bold, p.runs[0].font.name = Pt(36), True, FONT
        p.runs[0].font.color.rgb = WHITE if dark else NAVY
        s.notes_slide.notes_text_frame.text = notes
        return s

    p, x, v, z = r["night_pnl"], r["experiment"].set_index("metric"), r["plan"], r["store_plan"]
    n, m, t2, lim, q = x.loc["night_orders"], x.loc["night_cm1"], r["trend"], z["limits"], z["quality"]
    lost, share = S_["loss_per_extra_night_order"], S_["orders_per_store_night"]
    be = S_["break_even_orders_per_store_night"]
    fee = r["scenarios"]["break_even_orders_no_free"]
    views, f = z["views"].set_index("view"), r["followup"]
    both = views.loc["Refund margin and day orders together"]

    s = slide(
        "Night Owl loses money, but we can fix it",
        "(40 seconds) Zippto opened 16 stores at night, eight weeks ago. We were asked one question: is it making money? No. "
        f"It lost {inr(-p['cm'], 0)}, or {inr(-p['cm_per_order'])} on every night order. Our advice is to change it, not to expand it and not to shut it everywhere. "
        "I will show why it loses money, what the experiment proved, what the plan is worth, and what could go wrong.",
        dark=True,
    )
    text(s, 0.6, 1.7, 11, 0.5, "Zippto midnight delivery, 28 September to 22 November 2026", 18, ICE)
    dark_card = dict(fill=RGBColor.from_string("222B56"), color=AMBER, note=WHITE, size=40)
    card(s, 0.6, 2.7, 3.8, 2.3, inr(p["cm"], 0), "night result over eight weeks", **dark_card)
    card(
        s,
        4.75,
        2.7,
        3.8,
        2.3,
        inr(p["cm_per_order"]),
        f"per night order. Day orders make {inr(r['py'][6]['day'])}",
        **dark_card,
    )
    card(
        s,
        8.9,
        2.7,
        3.8,
        2.3,
        "+" + inr(v["plan"], 0),
        "with our plan, if customers move to the stores left open",
        **dark_card,
    )
    text(
        s,
        0.6,
        5.6,
        12,
        0.9,
        "**Decision:** charge the ₹25 fee, keep Bengaluru, review Mumbai, and cut Gurugram and Hyderabad from four night stores to two",
        20,
        WHITE,
    )

    sc = r["scenarios"]
    s = slide(
        "The orders are fine; the stores are too empty",
        f"(50 seconds) A night order earns {inr(S_['night_cm1_per_order'])} after the rider and packaging. The problem is the store. Each one costs 2,300 rupees a night and gets about {share:.0f} orders, so the store costs {inr(S_['night_store_cost_per_order'])} per order. "
        f"A store needs about {be:.0f} orders today to break even, or {fee.min():.0f} to {fee.max():.0f} if everyone pays the fee. Bengaluru is close. Gurugram and Hyderabad get about half of what they need and cause {100 * sc.set_index('city').loc[['Gurugram', 'Hyderabad'], 'total_cm_now'].sum() / p['cm']:.0f}% of the loss.",
    )
    bar_chart(
        s,
        0.6,
        1.7,
        7.3,
        5.1,
        "Night margin per order by city (₹)",
        list(sc["city"]),
        [round(i, 2) for i in sc["cm_per_order"]],
        [RED] * 4,
        "0.00",
    )
    card(s, 8.4, 1.8, 4.3, 1.45, inr(S_["night_cm1_per_order"]), "earned per order before store cost")
    card(s, 8.4, 3.5, 4.3, 1.45, inr(S_["night_store_cost_per_order"]), "store cost per order", color=RED)
    card(s, 8.4, 5.2, 4.3, 1.45, f"{share:.0f} orders", f"per store a night; about {be:.0f} needed today")

    w = r["weekly"]
    s = slide(
        "Free delivery bought orders at a loss, and the effect faded",
        f"(60 seconds) 42,000 customers were split at random. Free delivery raised night orders by {n.lift_pct:.1f}%, with a 95% range of {n.lift_ci_low:.0f} to {n.lift_ci_high:.0f}%. That is statistically solid. But it is not good business: each extra order lost {inr(lost, 0)}. "
        f"The lift also fell from {t2['first2_lift_pct']:.0f}% to {t2['last2_lift_pct']:.0f}% while delivery was still free, so we see no habit forming. We counted every customer, including those who never ordered, and corrected for testing 13 outcomes.",
    )
    line_chart(
        s,
        0.6,
        1.7,
        7.3,
        5.1,
        "Lift in night orders per customer, by week",
        [f"Week {i}" for i in w["week"]],
        [("Lift", [round(i / 100, 4) for i in w["lift_pct"]], BLUE)],
        "0%",
    )
    card(s, 8.4, 1.8, 4.3, 1.45, f"+{n.lift_pct:.1f}%", f"night orders ({n.lift_ci_low:.1f}% to {n.lift_ci_high:.1f}%)")
    card(s, 8.4, 3.5, 4.3, 1.45, "-" + inr(-m.abs_diff), "night contribution per customer", color=RED)
    card(s, 8.4, 5.2, 4.3, 1.45, "-" + inr(lost, 0), "on each extra order it produced", color=RED)

    tot = z["totals"]
    s = slide(
        f"The plan pays off if two cities keep {lim['beats_pausing_pct']:.0f}% of orders",
        f"(60 seconds) The fee adds {inr(v['fee_gain'], 0)}, and that rests on the randomised test. Closing four stores saves {inr(v['store_gain'], 0)}, and that rests on an assumption: customers move to the stores left open. Nobody has tested it. "
        f"So we show the whole range. Keep every order and we make {inr(v['plan'], 0)}. Below {lim['beats_pausing_pct']:.0f}%, closing both cities at night is the better choice. Regular customers there already get orders from more than one store, which helps, but it is not proof.",
    )
    line_chart(
        s, 0.6, 1.7, 7.3, 5.1, "Night result over eight weeks (₹ thousand)", [f"{k}%" for k in tot["kept_pct"]],
        [("Our plan", [round(i / 1e3, 1) for i in tot["profit"]], BLUE), ("Close both cities at night", [round(v["pause_instead"] / 1e3, 1)] * len(tot), GREY)],
        "#,##0", True,
    )  # fmt: skip
    text(
        s,
        0.6,
        6.85,
        7.3,
        0.4,
        "Horizontal axis: share of night orders kept in Gurugram and Hyderabad (assumed)",
        12,
        MUTED,
    )
    card(
        s,
        8.4,
        1.8,
        4.3,
        1.45,
        f"{v['orders_must_keep_pct']['Gurugram']:.0f}% / {v['orders_must_keep_pct']['Hyderabad']:.0f}%",
        "Gurugram / Hyderabad must keep to break even",
    )
    last = z["retention"].query("kept_pct == 100 and city == 'Hyderabad'").iloc[0]
    card(
        s,
        8.4,
        3.5,
        4.3,
        1.45,
        f"{q['by_city']['Hyderabad']:.0f}% to {last.on_time_pct:.0f}%",
        "on-time estimate in Hyderabad, not counting longer trips",
    )
    card(s, 8.4, 5.2, 4.3, 1.45, inr(v["pause_instead"], 0), "if we close both cities at night instead")

    s = slide(
        "The exact profit is uncertain, but every view beats today",
        f"(50 seconds) We tried to break our own answer. The cost sheet leaves out refunds. Take off the lost margin and the plan makes {inr(v['plan_after_refunds'], 0)}. The fee might also cost us some day orders. That is not proven, but if we count both, the plan loses {inr(-both.plan, 0)}. "
        f"Even if two cities also keep only 70% of their orders, we are still {inr(z['views']['improvement'].min(), 0)} better than today. So the direction holds in every view we tried, but the exact profit is not certain.",
    )
    labels = [
        "Cost sheet",
        "Refund margin",
        "Goods written off",
        "Day orders lost",
        "Refund margin + day",
        "Both, 70% kept",
    ]
    bar_chart(
        s,
        0.6,
        1.7,
        7.3,
        5.1,
        "The plan's result under each view (₹ thousand)",
        labels,
        [round(i / 1e3, 1) for i in z["views"]["plan"]],
        [BLUE if i > 0 else RED for i in z["views"]["plan"]],
        "#,##0",
    )
    card(
        s,
        8.4,
        1.8,
        4.3,
        1.75,
        inr(z["views"]["improvement"].min(), 0),
        "better than today in the weakest of these six views",
        size=32,
    )
    text(
        s, 8.4, 3.9, 4.3, 3,
        ["**Not proven:** the fee may cost day orders", "**Not tested:** customers moving to other stores", "**Not measured:** longer trips when a store closes"],
        16, INK, gap=10,
    )  # fmt: skip

    s = slide(
        "Next four weeks: charge, close, measure, decide",
        "(40 seconds) We ask for one decision today. Restore the fee, but keep a random 20% of customers on free delivery so we can measure what happens. Cut Gurugram and Hyderabad to two night stores each. After four weeks, pause a city if it keeps too few orders. "
        "This next test is a proposal; it has not been run. Thank you. I am happy to take questions.",
        dark=True,
    )
    steps = [
        ("Now", f"Bring back the ₹25 fee. Keep a random {f['free_users']:,} customers on free delivery."),
        ("This week", "Cut Gurugram and Hyderabad to two night stores each. Start logging who sees the fee."),
        ("Every week", "Track orders kept, on-time rate and refunds. Stop if on-time falls below 77%."),
        (
            "Week 4",
            f"Pause Gurugram below {v['orders_must_keep_pct']['Gurugram']:.0f}% of its orders, Hyderabad below {v['orders_must_keep_pct']['Hyderabad']:.0f}%.",
        ),
    ]
    for i, (a, b) in enumerate(steps):
        card(s, 0.6 + 3.08 * i, 2.2, 2.85, 2.9, a, b, **{**dark_card, "size": 26})
    text(
        s,
        0.6,
        5.7,
        12,
        0.8,
        "**We need from you:** approval to restore the fee and close four night stores for a four-week trial",
        20,
        WHITE,
    )
    prs.core_properties.title, prs.core_properties.author = "Zippto Night Owl", "Zippto Night Owl analysis"
    prs.core_properties.last_modified_by = "Zippto Night Owl analysis"
    prs.save(C.REPORTS / "jury_presentation.pptx")


def questions(r, S_, checks):
    p, a, x, v, z = r["night_pnl"], r["py"], r["experiment"].set_index("metric"), r["plan"], r["store_plan"]
    n, t, q, lim, F, fo = x.loc["night_orders"], r["trend"], z["quality"], z["limits"], r["fc"], r["followup"]
    views = z["views"].set_index("view")
    both, written = views.loc["Refund margin and day orders together"], views.loc["Refunds: goods written off"]
    dup = pd.read_csv(C.OUTPUTS / "duplicate_readings.csv")["rows_removed"]
    mumbai = z["retention"].query("city == 'Mumbai'")["orders"].iloc[0] / (2 * p["store_nights"] / 16)
    R_, bal = S_["refund_sensitivity"], r["randomisation"].set_index("check")
    act, days = bal.loc["Active before launch (%)"], bal.loc["Days since signup at launch"]
    ce = F["city_errors"].set_index("city")
    beaten = int((ce["average_14_nights_wape_pct"] < ce["model_wape_pct"])[C.CITIES].sum())
    must, mix, day = v["orders_must_keep_pct"], z["mixing"].set_index("city"), z["day"]
    fee = r["scenarios"].set_index("city")
    qa = [
        ("Unit economics", [
            ("How did you calculate margin?",
             f"22% of (GMV minus discount), plus the delivery fee, minus the rider cost for that hour, minus ₹7 packaging. Night orders also share ₹2,300 per store per night. Night orders make {inr(a[6]['night'])} and day orders {inr(a[6]['day'])}."),
            ("Why not use GMV minus discount as revenue?",
             f"Because the cost sheet says Zippto keeps 22% of it. Using the full amount would show a profit of {inr(S_['margin_if_net_revenue_were_gmv_less_discount'])} per night order and reverse the answer."),
            ("Break-even is 47 orders in one place and 38 in another. Which is right?",
             f"Both. It is {S_['break_even_orders_per_store_night']:.0f} today, while about half the customers get free delivery. Once everyone pays ₹25, each order earns more, so it falls to {fee['break_even_orders_no_free'].min():.0f} to {fee['break_even_orders_no_free'].max():.0f} depending on the city."),
        ]),
        ("Store costs", [
            ("What about store-nights with no orders?",
             f"They would still be charged. We start from all 16 stores and 56 nights, {p['store_nights']} store-nights, before looking at orders. In this data {p['zero_order_store_nights']} were empty, and a test covers the case."),
            ("Is the ₹2,300 really saved when a store closes?",
             "The cost sheet treats it as a cost per night-enabled store per night, so we assume it stops. If part of it is a fixed lease, the saving is smaller. The simulator has a slider for this. We would ask Finance to confirm it first."),
            ("Why close stores in Gurugram and Hyderabad but not Mumbai?",
             f"Mumbai has {fee.loc['Mumbai', 'orders_per_store_night']:.0f} orders per store-night and is near break-even once the fee is charged ({inr(fee.loc['Mumbai', 'total_cm_no_free'], 0)}, range {inr(fee.loc['Mumbai', 'no_free_ci_low'], 0)} to {inr(fee.loc['Mumbai', 'no_free_ci_high'], 0)}). Halving its stores would mean about {mumbai:.0f} orders per store-night, more than the busiest night we have seen ({S_['max_orders_in_a_store_night']})."),
        ]),
        ("The experiment", [
            ("Could the experiment result be wrong?",
             "Yes, in four ways. Two traits differed slightly before launch. We know who was offered free delivery, not who noticed. Free delivery never ended, so we did not see what happens after. And both groups share stores and riders."),
            ("Which traits were unbalanced, and does it matter?",
             f"Customers active before launch ({act.free_delivery:.1f}% against {act.control:.1f}%, p = {act.p_value:.3f}) and days since signup ({days.free_delivery:.0f} against {days.control:.0f}, p = {days.p_value:.3f}). After controlling for both, the lift in night orders goes from {n.abs_diff:.4f} to {r['adjusted'].set_index('metric').loc['night_orders', 'adjusted_diff']:.4f} per customer. The conclusion does not change."),
            ("Why count customers who never ordered?",
             "Because assignment was random, but ordering was a choice. Comparing only people who ordered would compare two groups that chose themselves."),
            ("The lift is significant. Why end free delivery?",
             f"Significant means the effect is probably real, not that it is good. Free delivery added orders, and each extra one lost {inr(S_['loss_per_extra_night_order'], 0)}."),
            ("You tested 13 outcomes. Is this a lucky find?",
             f"No. The night results survive the Holm correction by a wide margin. The drop in total contribution does not on its own (p = {x.loc['total_cm1', 'p_value']:.3f}, corrected {x.loc['total_cm1', 'p_holm']:.3f}), and we say so."),
            ("Do shared riders spoil the test?",
             f"We found no sign of it. On-time rates were {q['by_group']['free_delivery']:.1f}% for free orders and {q['by_group']['control']:.1f}% for control. We cannot rule it out."),
            ("Did free delivery create a habit?",
             f"We saw no sign of one. The lift fell from {t['first2_lift_pct']:.0f}% in the first two weeks to {t['last2_lift_pct']:.0f}% in the last two, and night customers do not order more by day. Only the next test can show what happens after free delivery ends."),
        ]),
        ("Refunds", [
            ("Why are refunds not in the headline margin?",
             f"The cost sheet does not say how they affect margin, so we follow it and show the alternatives. Losing the 22% margin gives {inr(R_['night_margin_lost'])} per night order. Writing off the goods too gives {inr(R_['night_full_loss'])}."),
            ("Does the plan still make money after refunds?",
             f"It makes {inr(v['plan_after_refunds'], 0)} if only the margin is lost. If every refunded item is written off, it loses {inr(-written.plan, 0)}. That is still {inr(written.improvement, 0)} better than today."),
            ("Why date refunds by the original order?",
             f"Every refund row is stamped exactly six hours after its order. Using that time would move evening refunds into the night and show {S_['naive_night_refund_rate']:.2f}% instead of {a[9]['night']:.2f}%."),
        ]),
        ("The recommendation", [
            ("What is the weakest part of your plan?",
             f"The assumption that customers move when stores close. It is worth {inr(v['store_gain'], 0)} and nobody has tested it. Gurugram must keep {must['Gurugram']:.0f}% of its night orders and Hyderabad {must['Hyderabad']:.0f}%. Below {lim['beats_pausing_pct']:.0f}% overall, closing both cities at night is better."),
            ("Do you have any evidence that they will move?",
             f"Only indirect. Of customers with four or more night orders, {mix.loc['Gurugram', 'used_2plus_stores_4plus_pct']:.0f}% in Gurugram and {mix.loc['Hyderabad', 'used_2plus_stores_4plus_pct']:.0f}% in Hyderabad already got orders from more than one store. We have no addresses, so we cannot check distances."),
            ("Why not just close those two cities at night?",
             f"It is the safer choice: {inr(v['pause_instead'], 0)} over the same period without relying on customers moving. We suggest a four-week trial first because it could earn up to {inr(v['plan'] - v['pause_instead'], 0)} more, with a clear point at which to stop."),
            ("Will charging the fee hurt day orders?",
             f"Possibly. Free-delivery customers brought in slightly more by day. It is not proven (p = {day['p']:.2f}, or {day['p_adjusted']:.2f} after adjusting for pre-launch differences), but losing it would cost about {inr(-day['value'], 0)}. With refund margin as well, the plan would lose {inr(-both.plan, 0)}, which is still {inr(both.improvement, 0)} better than today. The next test measures this."),
            ("What happens to service when stores close?",
             f"Busier store-nights were hardly slower: about {-10 * q['slope']:.1f} points less on time for every ten extra orders. That does not include longer trips, which we cannot measure. So on-time delivery is a stop condition."),
        ]),
        ("The forecast", [
            ("Is your model better than a simple average?",
             f"Not clearly. On the 14 nights we held back, the model's total error was {ce.loc['All cities', 'model_wape_pct']:.2f}% and a plain 14-night average's was {ce.loc['All cities', 'average_14_nights_wape_pct']:.2f}%. The average was better in {beaten} of 4 cities. The model's use is that it gives a range."),
            ("What if you charge the fee?",
             f"The main forecast of {F['totals'].set_index('city').loc['All cities', 'next_28_nights']:,.0f} night orders assumes today's policy. With everyone paying we would expect about {F['fee']['orders']:,.0f} ({F['fee']['change_pct']:.1f}%). It does not include closing stores."),
        ]),
        ("Trust", [
            ("AI wrote this. Why should we believe it?",
             f"Because you can check it. A separate program that shares no code with the project recalculates the main numbers from the raw files, and the raw data itself supports the cleaning rules. {len(checks)} internal checks also run every time. The remaining risk is a definition the AI misread everywhere, which only a person can catch. outputs/hand_check_sheet.csv is there for that."),
            (f"Why {a[10]:,} duplicates?",
             f"That is every repeated order ID in the raw file, including cancelled, refunded and test rows. Counting only delivered orders gives {dup.iloc[1]:,}, and only exact copies gives {dup.iloc[2]:,}. Our clean data is the same either way."),
            ("What would you do with more time or data?",
             f"Run the four-week test (a proposal: {fo['free_users']:,} customers stay on free delivery), get addresses and trip distances, confirm which store costs really stop, and log app visits so that we can measure conversion."),
        ]),
    ]  # fmt: skip
    out = [
        "# Jury questions and answers",
        "",
        "Short answers to the questions a judge is most likely to ask. The figures are filled in from the results when the pipeline runs.",
        "",
    ]
    for section, items in qa:
        out += [f"## {section}", ""]
        for ask, answer in items:
            out += [f"**{ask}**", "", answer, ""]
    (C.REPORTS / "jury_qa.md").write_text("\n".join(out), encoding="utf-8", newline="\n")


def build(r, checks, summary):
    deck(r, summary)
    questions(r, summary, checks)
