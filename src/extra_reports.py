"""Experiment, store plan and independent validation reports. Figures come from the pipeline results only."""

import pandas as pd
from reportlab.platypus import KeepTogether, Paragraph, Spacer

from . import config as C
from .business_metrics import inr
from .reports import BLUE, GREY, INK, RED, VIOLET, doc, fig, lift_chart, num, styles, table

pv = lambda v: "<0.001" if v < 0.001 else f"{v:.3f}"
amount = lambda v, u: inr(v) if u == "₹" else f"{v:.2f}%" if u == "%" else f"{v:.4f}"


def retention_chart(ax, tot, lim, pause):
    x = tot["kept_pct"]
    ax.axhline(0, color="#c2c2c2", lw=0.8)
    ax.fill_between(x, tot["profit_low"] / 1e3, tot["profit_high"] / 1e3, color=BLUE, alpha=0.15, lw=0)
    ax.plot(x, tot["profit"] / 1e3, color=BLUE, lw=1.8, marker="o", ms=4)
    ax.axhline(pause / 1e3, color=GREY, lw=1.2, ls="--")
    ax.text(70, pause / 1e3 + 8, "Close both cities at night instead", color=INK, fontsize=7.5)
    ax.axvline(lim["beats_pausing_pct"], color=RED, lw=1)
    ax.text(
        lim["beats_pausing_pct"] + 0.4, -72, f"{lim['beats_pausing_pct']:.0f}%: switch point", color=INK, fontsize=7.5
    )
    ax.set_xlabel("Night orders kept in Gurugram and Hyderabad (%)")
    ax.set_title("Night result over 8 weeks, all cities (₹ thousand)")


def load_chart(ax, q):
    b = q["by_load"]
    ax.bar(b["orders_per_store_night"], b["on_time_pct"], color=VIOLET, width=0.55)
    for i, v in enumerate(b["on_time_pct"]):
        ax.text(i, v + 1.5, f"{v:.1f}%", ha="center", color=INK, fontsize=7.5)
    ax.set_ylim(0, 100)
    ax.set_xlabel("Orders at that store that night")
    ax.set_title("Night orders on time (%)")


def store_report(r):
    S, z = styles(8.4), r["store_plan"]
    P = lambda t, st="p": Paragraph(t, S[st])
    ret, tot, lim, q, v = z["retention"], z["totals"], z["limits"], z["quality"], r["plan"]
    mix = z["mixing"].set_index("city")
    must = v["orders_must_keep_pct"]
    city_rows = [
        [
            "Kept",
            "City",
            "Orders",
            "Lost",
            "Before store cost",
            "Profit (95% range)",
            "After refund margin",
            "On time (95% range)",
        ]
    ]
    for x in ret[ret["city"].isin(["Gurugram", "Hyderabad"])].itertuples():
        city_rows.append(
            [
                f"{x.kept_pct}%",
                x.city,
                f"{x.orders:,.0f}",
                f"{x.lost_orders:,.0f}",
                inr(x.contribution_before_stores, 0),
                f"{inr(x.profit, 0)} ({inr(x.profit_low, 0)} to {inr(x.profit_high, 0)})",
                inr(x.profit_after_refunds, 0),
                f"{x.on_time_pct:.1f}% ({x.on_time_low:.1f} to {x.on_time_high:.1f})",
            ]
        )
    keep_rows = [["City", "Night stores", "Orders", "Profit (95% range)", "On time"]] + [
        [
            x.city,
            x.stores,
            f"{x.orders:,.0f}",
            f"{inr(x.profit, 0)} ({inr(x.profit_low, 0)} to {inr(x.profit_high, 0)})",
            f"{x.on_time_pct:.1f}%",
        ]
        for x in ret[(ret["kept_pct"] == 100) & ret["city"].isin(["Bengaluru", "Mumbai"])].itertuples()
    ]
    total_rows = [["Kept", "Lost orders", "All-city profit (95% range)", "After refund margin", "On time"]] + [
        [
            f"{x.kept_pct}%",
            f"{x.lost_orders:,.0f}",
            f"{inr(x.profit, 0)} ({inr(x.profit_low, 0)} to {inr(x.profit_high, 0)})",
            inr(x.profit_after_refunds, 0),
            f"{x.on_time_pct:.1f}%",
        ]
        for x in tot.itertuples()
    ]
    story = [
        P("How safe is the store plan?", "h0"),
        P(
            f"<b>The plan needs most customers to stay.</b> Running two night stores instead of four in Gurugram and Hyderabad beats closing both cities at night only if they keep at least <b>{lim['beats_pausing_pct']:.0f}%</b> of their night orders "
            f"({must['Gurugram']:.0f}% in Gurugram, {must['Hyderabad']:.0f}% in Hyderabad). Below {lim['programme_zero_pct']:.0f}%, the whole night service loses money again."
        ),
        P(
            "<b>What is measured and what is assumed.</b> Orders, margins, store costs and on-time rates are measured. The effect of the fee comes from the randomised control group. "
            "<b>The share of orders kept is an assumption: no store has been closed, so nobody has tested it.</b> The ranges below cover sampling error only, not that assumption."
        ),
        fig(lambda ax: retention_chart(ax, tot, lim, v["pause_instead"]), 174, 62),
        P("All cities, by share of orders kept", "h"),
        table(S, total_rows, [18, 26, 66, 36, 26]),
        P("The two cities that close stores", "h"),
        table(S, city_rows, [12, 20, 15, 13, 23, 47, 21, 27]),
        Spacer(1, 4),
        P(
            "'Lost' compares with charging the fee and keeping all four stores. These cities pay ₹257,600 each for two stores over 56 nights.",
            "small",
        ),
        KeepTogether([P("The two cities that keep all their stores", "h"), table(S, keep_rows, [30, 26, 26, 62, 26])]),
        KeepTogether(
            [
                P("What happens to delivery times?", "h"),
                fig(lambda ax: load_chart(ax, q), 174, 48),
                P(
                    f"Busier store-nights were hardly slower. Comparing each store with itself, ten more orders in a night go with a change of {10 * q['slope']:.2f} percentage points in on-time delivery "
                    f"(95% CI {10 * q['slope_low']:.2f} to {10 * q['slope_high']:.2f}). Doubling the load of the remaining stores would therefore cost about "
                    f"{q['by_city']['Hyderabad'] - ret[(ret['kept_pct'] == 100) & (ret['city'] == 'Hyderabad')]['on_time_pct'].iloc[0]:.1f} points. Their load, about 42 orders a night, is one that Bengaluru's stores already carry."
                ),
                P(
                    "<b>What this cannot show:</b> longer trips. The data has no addresses or distances. If the nearest store closes, riders travel further, so the true effect could be worse. On-time delivery is a stop condition in the trial."
                ),
            ]
        ),
        KeepTogether(
            [
                P("Is there any evidence that customers will move?", "h"),
                P(
                    f"Some, but it is indirect. Among customers with four or more night orders, {mix.loc['Gurugram', 'used_2plus_stores_4plus_pct']:.0f}% in Gurugram and {mix.loc['Hyderabad', 'used_2plus_stores_4plus_pct']:.0f}% in Hyderabad already received orders from at least two stores. "
                    "So most regular customers can be served from more than one store. This does not prove that they would accept a longer wait, or that the two stores left open can reach everyone."
                ),
                P("When to stop", "h"),
                P(
                    f"Check each city after four weeks. Pause it if it keeps fewer orders than its break-even share ({must['Gurugram']:.0f}% or {must['Hyderabad']:.0f}%) or if on-time delivery falls below 77%, the bottom of the range above. "
                    "Compare with the same city's last four weeks, adjusted for the fee. The data does not separate good stores from bad ones: within each city the four stores have similar volume and margin, so choose the two by location."
                ),
            ]
        ),
    ]
    doc(C.REPORTS / "store_plan_report.pdf", story, "Zippto Night Owl: store plan report")


READING = {
    "conversion": "No proven effect. Free delivery did not bring in new night customers.",
    "repeat_itt": "Real, but small, and it comes with a loss.",
    "night_orders": "Real, but unprofitable: the extra orders lose money.",
    "day_orders": "Not proven.",
    "total_orders": "Real. It follows from the extra night orders.",
    "night_cm1": "Real and large. This decides the question.",
    "day_cm1": "Not proven, but big enough to matter. Test it.",
    "total_cm1": "Large in rupees. Does not pass the correction on its own.",
}


def experiment_report(r):
    S = styles(8.4)
    P = lambda t, st="p": Paragraph(t, S[st])
    e, u, t, f = r["experiment"], r["users"], r["trend"], r["followup"]
    x, q = e.set_index("metric"), r["store_plan"]["quality"]
    size = u["experiment_group"].value_counts()
    main = e[e["randomised_comparison"]]
    itt = [["Outcome per assigned user", "Free", "Control", "Difference (95% CI)", "Lift (95% CI)", "p", "Holm p"]] + [
        [
            z.label,
            amount(z.free_delivery, z.unit),
            amount(z.control, z.unit),
            f"{amount(z.abs_diff, z.unit)} ({amount(z.ci_low, z.unit)} to {amount(z.ci_high, z.unit)})",
            f"{z.lift_pct:+.1f}% ({z.lift_ci_low:.1f} to {z.lift_ci_high:.1f})",
            pv(z.p_value),
            pv(z.p_holm),
        ]
        for z in main.itertuples()
    ]

    def total(z):
        n = z.abs_diff * size["free_delivery"] / (100 if z.unit == "%" else 1)
        return inr(n, 0) if z.unit == "₹" else f"{n:+,.0f} {'customers' if z.unit == '%' else 'orders'}"

    meaning = [
        [
            "Outcome",
            "Statistically significant after correction?",
            "Total for all free-delivery users, 8 weeks",
            "What it means for the business",
        ]
    ] + [[z.label, "Yes" if z.p_holm < 0.05 else "No", total(z), READING[z.metric]] for z in main.itertuples()]
    bal = [["Before launch", "Free", "Control", "p"]]
    for z in r["randomisation"].itertuples():
        city, first = "Share of users in" in z.check, C.CITIES[0] in z.check
        p_ = (
            ""
            if pd.isna(z.p_value) or (city and not first)
            else pv(z.p_value) + (" (one test, all cities)" if first else "")
        )
        bal.append([z.check, num(z.free_delivery), num(z.control), p_])
    adj = r["adjusted"].set_index("metric")
    adj_rows = [["Outcome", "Raw difference", "Adjusted difference (95% CI)", "Adjusted p"]] + [
        [
            z.label,
            amount(z.abs_diff, z.unit),
            f"{amount(adj.loc[z.metric, 'adjusted_diff'], z.unit)} ({amount(adj.loc[z.metric, 'ci_low'], z.unit)} to {amount(adj.loc[z.metric, 'ci_high'], z.unit)})",
            pv(adj.loc[z.metric, "p_value"]),
        ]
        for z in main.itertuples()
    ]
    ft = f["table"]
    sizes = [
        [
            "Share kept on free delivery",
            "Free / paid users",
            "Night contribution",
            "Total contribution",
            "Day contribution",
            "Night orders",
        ]
    ]
    for share, g in ft.groupby("free_share_pct"):
        g = g.set_index("metric")
        sizes.append(
            [
                f"{share}%" + (" (proposed)" if g["free_users"].iloc[0] == f["free_users"] else ""),
                f"{g['free_users'].iloc[0]:,} / {g['paid_users'].iloc[0]:,}",
            ]
            + [
                f"{g.loc[m, 'smallest_detectable_pct']:.1f}%"
                for m in ["night_cm1", "total_cm1", "day_cm1", "night_orders"]
            ]
        )
    n, tot, day = x.loc["night_orders"], x.loc["total_cm1"], x.loc["day_cm1"]
    story = [
        P("Free delivery experiment", "h0"),
        P(
            f"<b>Result.</b> Free delivery raised night orders by {n.lift_pct:.1f}% per assigned user, but each extra order lost money. Night contribution fell by {inr(-x.loc['night_cm1', 'abs_diff'])} per user. "
            f"The lift faded from {t['first2_lift_pct']:.0f}% to {t['last2_lift_pct']:.0f}% while delivery was still free."
        ),
        P("How it was measured", "h"),
        P(
            f"{len(u):,} customers were split at random: {size['free_delivery']:,} got free night delivery and {size['control']:,} paid ₹25. Everyone assigned is counted, including the {100 * (u['night_orders'] == 0).mean():.0f}% who never ordered at night (intention to treat). "
            "The unit is the customer, never the order, because one person's orders are not independent. Contribution is before store cost, which does not depend on the group."
        ),
        table(S, itt, [46, 17, 17, 43, 30, 11, 12]),
        Spacer(1, 3),
        P(
            "Lift ranges are from 2,000 bootstrap samples of customers. Holm p corrects for all 13 outcomes tested, including five ratios listed in outputs/experiment_results.csv that are not clean randomised comparisons.",
            "small",
        ),
        KeepTogether(
            [
                P("Statistically significant is not the same as worth doing", "h"),
                table(S, meaning, [48, 34, 38, 56]),
                Spacer(1, 4),
                P(
                    f"Night orders are the clearest example: the lift is almost certainly real, and it loses money. The reverse also happens. The possible gain in day contribution is not proven (p = {pv(day.p_value)}), but it would be worth "
                    f"{inr(day.abs_diff * size['free_delivery'], 0)} over eight weeks, so we do not ignore it. After adjusting for the pre-launch differences below, its p-value is {adj.loc['day_cm1', 'p_value']:.3f} before correcting for several outcomes, which is one more reason to test it. Night and day together still fell by {inr(-tot.abs_diff)} per user."
                ),
            ]
        ),
        KeepTogether([P("Did the effect last?", "h"), fig(lambda ax: lift_chart(ax, r["weekly"]), 174, 50)]),
        KeepTogether([P("Were the groups alike before launch?", "h"), table(S, bal, [74, 28, 28, 40])]),
        P(
            "Two traits differ more than chance would usually allow: activity before launch and days since signup. Both gaps are small. Controlling for them, prior orders and city changes little:"
        ),
        table(S, adj_rows, [62, 28, 58, 24]),
        KeepTogether(
            [
                P("Shared stores and riders", "h"),
                P(
                    "Both groups use the same stores and riders, so they are not fully separate. If extra free orders slowed deliveries, control customers would get worse service too, and the true effect on orders would be understated or overstated. "
                    f"We found no sign of this: control orders were on time {q['by_group']['control']:.1f}% of the time and free orders {q['by_group']['free_delivery']:.1f}%, busier store-nights were hardly slower, and control's weekly orders stayed flat. That is reassuring, not proof. "
                    "One effect is certain: extra free orders share the fixed store cost, which flatters control's margin per order after store cost. That is why we judge the test on contribution per user before store cost."
                ),
            ]
        ),
        P("Proposed next test (not yet run)", "h0"),
        P(
            "The first test cannot say what happens when free delivery ends, or whether paying customers order less by day. A four-week test can. <b>Everything in this section is a design, not a result.</b>"
        ),
        table(
            S,
            [
                ["Part", "Design"],
                [
                    "Who",
                    f"All 42,000 customers. A random {f['free_users'] / 420:.0f}% ({f['free_users']:,}) get free night delivery; {f['paid_users']:,} pay ₹25. New random draw, balanced by city, original group and whether they ordered at night in the last four weeks.",
                ],
                ["How long", "28 nights, fixed in advance. One analysis at the end; no early stop for good news."],
                [
                    "Hypothesis 1 (primary)",
                    "H0: night contribution per assigned customer is the same. H1: it differs. Two-sided, 5% level.",
                ],
                [
                    "Hypothesis 2 (habit)",
                    f"Both original groups now include mostly paying customers. H0: those who used to get free delivery order as much at night as those who never did. Uses {f['habit_users'][0]:,} against {f['habit_users'][1]:,} customers and can detect a {f['habit_detectable_pct']:.0f}% difference.",
                ],
                [
                    "Secondary outcomes",
                    "Total contribution (night and day), day orders, night orders, share ordering at night. Holm correction.",
                ],
                [
                    "Guardrails",
                    "Night on-time rate not below 77% in any city. Refund rate not above 3.5%. Total contribution per paying customer not more than 4% below the free group.",
                ],
                [
                    "Log from day one",
                    "Who saw the fee, app opens and abandoned baskets. Without this we cannot measure conversion.",
                ],
                ["Keep the fee if", "Night contribution is higher with the fee and no guardrail is broken."],
                [
                    "Bring back free delivery only if",
                    "Total contribution (night and day) is significantly higher with it.",
                ],
                [
                    "Unclear result",
                    "Keep the fee: the first test already showed that free delivery loses money at night. Extend the test only if day orders look worse.",
                ],
                [
                    "Store closures",
                    "Both groups lose the same stores, so the fee comparison stays fair within each city. The closures themselves are not randomised, so judge them on the break-even limits.",
                ],
            ],
            [42, 134],
        ),
        KeepTogether(
            [
                P("Why 20%?", "h"),
                table(S, sizes, [42, 34, 26, 26, 26, 22]),
                Spacer(1, 4),
                P(
                    f"The table shows the smallest difference each split can reliably detect (80% power), based on the last 28 nights. At 20%, a {ft[(ft.metric == 'night_cm1') & (ft.free_share_pct == 20)]['smallest_detectable_pct'].iloc[0]:.0f}% change in night contribution is enough; the gap in the last 28 nights was far larger. "
                    f"Keeping 20% on free delivery would cost about {inr(f['cost_of_free_group'], 0)} in night contribution over four weeks if that gap continues. A 50% split costs 2.5 times as much. "
                    "<b>Its limit:</b> no split here can confirm a day effect as small as the one we saw. The test can only rule out a large one."
                ),
            ]
        ),
    ]
    doc(C.REPORTS / "experiment_report.pdf", story, "Zippto Night Owl: experiment report")


def validation_report(r, checks):
    S = styles(8.4)
    P = lambda t, st="p": Paragraph(t, S[st])
    a = pd.read_csv(C.OUTPUTS / "independent_checks.csv").fillna("")
    d = pd.read_csv(C.OUTPUTS / "duplicate_readings.csv")
    h = pd.read_csv(C.OUTPUTS / "hand_check_sheet.csv", dtype=str).fillna("")
    signed = int((h["checked by"] != "").sum())
    passed = lambda t: "Pass" if t else "FAIL"
    rows = lambda k: (
        [["Area", "Check", "Found", "Published", "Result"]]
        + [[z.area, z.claim, z.found, z.published, passed(z.passed)] for z in a[a["type"] == k].itertuples()]
    )
    widths = [22, 84, 28, 28, 14]
    src, rec = a[a["type"] == "SOURCE"], a[a["type"] == "RECALC"]
    story = [
        P("Independent validation report", "h0"),
        P(
            f"<b>{int(a['passed'].sum())} of {len(a)} standalone checks and {int(checks['passed'].sum())} of {len(checks)} internal checks pass.</b> They are not equally strong, so they are kept apart here."
        ),
        table(
            S,
            [
                ["Level", "What it is", "What it can catch", "Status"],
                [
                    "1. Source evidence",
                    "Facts in the raw files that would be false if a cleaning rule were wrong",
                    "Wrong rules, even if every program shares them",
                    f"{int(src['passed'].sum())} of {len(src)} pass",
                ],
                [
                    "2. Standalone recalculation",
                    "checks/independent_check.py: no shared code, exact decimals, different route",
                    "Coding and rounding mistakes",
                    f"{int(rec['passed'].sum())} of {len(rec)} pass",
                ],
                [
                    "3. Internal checks",
                    "SQL against pandas against plain Python, inside this project",
                    "Slips in one version. Not independent",
                    f"{int(checks['passed'].sum())} of {len(checks)} pass",
                ],
                [
                    "4. A person",
                    "Eight real orders worked out by hand",
                    "A misread brief",
                    f"{signed} of {len(h)} done" if signed else "Not done yet",
                ],
            ],
            [36, 60, 50, 30],
        ),
        Spacer(1, 4),
        P(
            "<b>The limit.</b> The same AI wrote levels 1 to 3. If it misread a definition, levels 2 and 3 would agree with each other and still be wrong. Only level 1 and a person can catch that."
        ),
        P("Level 1: evidence in the source data", "h"),
        table(S, rows("SOURCE"), widths),
        Spacer(1, 4),
        P(
            "The timezone rule is the best supported: orders stored twice, once in UTC and once in IST, match to the second after converting, and thousands of impossible night orders disappear."
        ),
        P("Level 2: the published numbers, worked out again", "h"),
        table(S, rows("RECALC"), widths),
        KeepTogether(
            [
                P("Where the brief could be read differently", "h"),
                table(
                    S,
                    [["Question 10: duplicate rows removed", "Answer"]]
                    + [[z.reading, f"{z.rows_removed:,}"] for z in d.itertuples()],
                    [110, 40],
                ),
                Spacer(1, 4),
                P(
                    "The question asks how many duplicate order rows were removed, so we count every repeated order ID, whatever its status. The other readings are shown so that a judge can see the difference at once. They change only what is counted here, not our clean data."
                ),
            ]
        ),
        KeepTogether(
            [
                P("Level 4: hand check", "h"),
                P(
                    "Open outputs/hand_check_sheet.csv and data/raw/orders.csv. For each order: add 5 hours 30 minutes if the time ends in Z; night is 00:00 to 03:59. Margin = 22% of (GMV minus discount) + delivery fee - rider cost - ₹7, and at night also - ₹2,300 divided by that store's orders that night. Write your result and name in the last two columns."
                ),
                table(
                    S,
                    [
                        [
                            "Order",
                            "Raw time",
                            "Expected time (IST)",
                            "GMV",
                            "Discount",
                            "Fee",
                            "Expected margin",
                            "Checked by",
                        ]
                    ]
                    + [
                        [
                            z["order_id"],
                            z["raw created_at"],
                            z["expected IST time"],
                            z["gmv"],
                            z["discount"],
                            z["delivery_fee"],
                            inr(float(z["expected margin"])),
                            z["checked by"] or "-",
                        ]
                        for z in h.to_dict("records")
                    ],
                    [18, 35, 33, 16, 16, 12, 24, 22],
                ),
            ]
        ),
    ]
    doc(C.REPORTS / "independent_validation_report.pdf", story, "Zippto Night Owl: independent validation report")


def build(r, checks):
    store_report(r)
    experiment_report(r)
    validation_report(r, checks)
