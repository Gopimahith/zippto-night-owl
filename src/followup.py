"""Design of a four-week free-versus-paid follow-up test. PROPOSED ONLY: it has not been run.

Sample sizes use the spread of the last 28 nights, because the first weeks contained the novelty effect.
"""

import numpy as np
import pandas as pd
from scipy import stats

NIGHTS = 28
SHARES = [0.10, 0.20, 0.50]
CHOSEN = 0.20
METRICS = [
    ("night_cm1", "Night contribution per user (₹)"),
    ("day_cm1", "Day contribution per user (₹)"),
    ("total_cm1", "Total contribution per user (₹)"),
    ("night_orders", "Night orders per user"),
]


def last_weeks(d, users):
    """One row per assigned user, zeros included, for the last 28 nights."""
    x = d[d["order_date"] > d["order_date"].max() - pd.Timedelta(days=NIGHTS)]
    u = users[["experiment_group"]].copy()
    n = x[x["is_night"]].groupby("customer_id")
    u["night_orders"], u["night_cm1"] = n.size(), n["cm1"].sum()
    u["day_cm1"] = x[~x["is_night"]].groupby("customer_id")["cm1"].sum()
    u = u.fillna({"night_orders": 0, "night_cm1": 0, "day_cm1": 0})
    u["total_cm1"] = u["night_cm1"] + u["day_cm1"]
    return u


def design(d, users, alpha=0.05, power=0.80):
    u = last_weeks(d, users)
    free, paid = u[u["experiment_group"] == "free_delivery"], u[u["experiment_group"] == "control"]
    k = stats.norm.ppf(1 - alpha / 2) + stats.norm.ppf(power)
    rows = []
    for share in SHARES:
        n_free = round(share * len(u))
        n_paid = len(u) - n_free
        for c, label in METRICS:
            sd, mean = u[c].std(ddof=1), paid[c].mean()
            se = sd * np.sqrt(1 / n_free + 1 / n_paid)
            gap = free[c].mean() - paid[c].mean()
            rows.append(
                dict(
                    free_share_pct=round(100 * share),
                    free_users=n_free,
                    paid_users=n_paid,
                    metric=c,
                    label=label,
                    paid_mean=mean,
                    smallest_detectable=k * se,
                    smallest_detectable_pct=100 * k * se / mean,
                    gap_last_28_nights=gap,
                    power_for_that_gap=float(stats.norm.sf(stats.norm.ppf(1 - alpha / 2) - abs(gap) / se)),
                )
            )
    t = pd.DataFrame(rows)
    # habit test: both ORIGINAL groups pay in the new test, so their difference is what free delivery left behind
    a, b = (1 - CHOSEN) * len(free), (1 - CHOSEN) * len(paid)
    habit = k * u["night_orders"].std(ddof=1) * np.sqrt(1 / a + 1 / b)
    night = t[(t["metric"] == "night_cm1") & (t["free_share_pct"] == round(100 * CHOSEN))].iloc[0]
    return dict(
        table=t,
        free_users=int(night["free_users"]),
        paid_users=int(night["paid_users"]),
        habit_detectable_pct=100 * habit / paid["night_orders"].mean(),
        habit_users=[round(a), round(b)],
        cost_of_free_group=-night["gap_last_28_nights"] * night["free_users"],
    )
