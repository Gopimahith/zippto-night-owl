"""Free delivery vs control. Unit of analysis = assigned user; all inference is at user level (never per order)."""

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import stats
from statsmodels.stats.multitest import multipletests
from statsmodels.stats.proportion import confint_proportions_2indep, proportions_ztest

from . import config as C

T, K = "free_delivery", "control"
Z = 1.959964


def user_table(orders, users):
    post, pre = orders[orders["since_launch"]], orders[~orders["since_launch"]]
    n, d = post[post["is_night"]], post[~post["is_night"]]
    u = users.set_index("customer_id").copy()
    by = lambda x, c=None: x.groupby("customer_id").size() if c is None else x.groupby("customer_id")[c].sum()
    u["pre_orders"], u["pre_gmv"] = by(pre), by(pre, "gmv")
    u["night_orders"], u["day_orders"] = by(n), by(d)
    for name, src in [("night", n), ("day", d)]:
        for c in ["gmv", "cm1", "refund_gmv"]:
            u[f"{name}_{c}"] = by(src, c)
    u["night_cm"] = by(n, "cm")
    for w in range(9, 17):
        u[f"w{w}"] = by(n[n["week"] == w])
    num = u.select_dtypes("number").columns
    u[num] = u[num].fillna(0.0)
    u["total_orders"] = u["night_orders"] + u["day_orders"]
    u["total_cm1"] = u["night_cm1"] + u["day_cm1"]
    u["converted"], u["repeat"] = (u["night_orders"] >= 1).astype(float), (u["night_orders"] >= 2).astype(float)
    u["tenure_days"] = (C.LAUNCH - u["signup_date"]).dt.days
    return u


def randomisation_checks(u):
    t, k = u[u["experiment_group"] == T], u[u["experiment_group"] == K]
    rows = [
        dict(
            check="Users per group (expect 50/50)",
            free_delivery=len(t),
            control=len(k),
            test="chi-square SRM",
            p_value=stats.chisquare([len(t), len(k)]).pvalue,
        ),
        dict(
            check="Users missing a group / in both groups",
            free_delivery=int(u["experiment_group"].isna().sum()),
            control=int(u.index.duplicated().sum()),
            test="integrity (count)",
            p_value=np.nan,
        ),
    ]
    ct = pd.crosstab(u["city"], u["experiment_group"])
    p_city = stats.chi2_contingency(ct).pvalue
    for city in C.CITIES:
        rows.append(
            dict(
                check=f"Share of users in {city} (%)",
                free_delivery=100 * ct.loc[city, T] / len(t),
                control=100 * ct.loc[city, K] / len(k),
                test="chi-square, all cities",
                p_value=p_city,
            )
        )
    for c, label in [
        ("pre_orders", "Orders per user, 8 weeks before launch"),
        ("pre_gmv", "GMV per user before launch (₹)"),
        ("tenure_days", "Days since signup at launch"),
    ]:
        rows.append(
            dict(
                check=label,
                free_delivery=t[c].mean(),
                control=k[c].mean(),
                test="Welch t",
                p_value=stats.ttest_ind(t[c], k[c], equal_var=False).pvalue,
            )
        )
    a, b = (t["pre_orders"] > 0), (k["pre_orders"] > 0)
    rows.append(
        dict(
            check="Active before launch (%)",
            free_delivery=100 * a.mean(),
            control=100 * b.mean(),
            test="two-proportion z",
            p_value=proportions_ztest([a.sum(), b.sum()], [len(a), len(b)])[1],
        )
    )
    return pd.DataFrame(rows)


def _mean_row(t, k):
    r = stats.ttest_ind(t, k, equal_var=False)
    ci = r.confidence_interval(0.95)
    return t.mean(), k.mean(), ci.low, ci.high, r.pvalue


def _ratio_row(tn, td, kn, kd):
    """Ratio of user-level sums. Delta method, i.e. orders clustered within user."""

    def one(n, d):
        r = n.sum() / d.sum()
        return r, (n - r * d).var(ddof=1) / (len(d) * d.mean() ** 2)

    (rt, vt), (rk, vk) = one(tn, td), one(kn, kd)
    se = np.sqrt(vt + vk)
    return rt, rk, rt - rk - Z * se, rt - rk + Z * se, 2 * stats.norm.sf(abs(rt - rk) / se)


# key, label, kind, numerator, denominator, unit, randomised comparison?
METRICS = [
    ("conversion", "Conversion: users with 1+ night order", "prop", "converted", None, "%", True),
    ("repeat_itt", "Users with 2+ night orders", "prop", "repeat", None, "%", True),
    ("night_orders", "Night orders per assigned user", "mean", "night_orders", None, "orders", True),
    ("day_orders", "Day orders per assigned user", "mean", "day_orders", None, "orders", True),
    ("total_orders", "All orders per assigned user", "mean", "total_orders", None, "orders", True),
    ("night_cm1", "Night contribution before store cost, per assigned user", "mean", "night_cm1", None, "₹", True),
    ("day_cm1", "Day contribution per assigned user", "mean", "day_cm1", None, "₹", True),
    ("total_cm1", "Total contribution before store cost, per assigned user", "mean", "total_cm1", None, "₹", True),
    ("aov_night", "Night AOV", "ratio", "night_gmv", "night_orders", "₹", False),
    ("cm1_order", "Contribution before store cost, per night order", "ratio", "night_cm1", "night_orders", "₹", False),
    (
        "cm_order",
        "Contribution after allocated store cost, per night order",
        "ratio",
        "night_cm",
        "night_orders",
        "₹",
        False,
    ),
    ("freq_converted", "Night orders per night customer", "ratio", "night_orders", "converted", "orders", False),
    ("repeat_rate", "Repeat rate among night customers", "ratio", "repeat", "converted", "%", False),
]


def bootstrap(u, reps=2000, seed=C.SEED):
    """Resample users within arm. Returns percentile CIs for the difference and the relative lift."""
    rng = np.random.default_rng(seed)
    cols = sorted({c for m in METRICS for c in (m[3], m[4]) if c})
    sums = {}
    for arm in (T, K):
        x = u.loc[u["experiment_group"] == arm, cols].to_numpy(float)
        # bincount of the drawn indices = how often each user is resampled; the same bootstrap, far fewer memory copies
        n = len(x)
        sums[arm] = np.stack([np.bincount(rng.integers(0, n, n), minlength=n) @ x for _ in range(reps)]), n
    out = {}
    for key, _, _, num, den, *_ in METRICS:
        v = {arm: s[:, cols.index(num)] / (s[:, cols.index(den)] if den else n) for arm, (s, n) in sums.items()}
        out[key] = np.concatenate(
            [np.percentile(v[T] - v[K], [2.5, 97.5]), np.percentile(100 * (v[T] / v[K] - 1), [2.5, 97.5])]
        )
    return out


def results(u, reps=2000):
    t, k = u[u["experiment_group"] == T], u[u["experiment_group"] == K]
    boot, rows = bootstrap(u, reps), []
    for key, label, kind, num, den, unit, itt in METRICS:
        if kind == "prop":
            a, b = int(t[num].sum()), int(k[num].sum())
            mt, mk = a / len(t), b / len(k)
            lo, hi = confint_proportions_2indep(a, len(t), b, len(k), method="wald")
            p, method = proportions_ztest([a, b], [len(t), len(k)])[1], "two-proportion z"
        elif kind == "mean":
            mt, mk, lo, hi, p = _mean_row(t[num], k[num])
            method = "Welch t on users"
        else:
            mt, mk, lo, hi, p = _ratio_row(t[num], t[den], k[num], k[den])
            method = "delta method, clustered by user"
        s = 100 if unit == "%" else 1
        b = boot[key]
        rows.append(
            dict(
                metric=key,
                label=label,
                unit=unit,
                free_delivery=mt * s,
                control=mk * s,
                abs_diff=(mt - mk) * s,
                ci_low=lo * s,
                ci_high=hi * s,
                boot_ci_low=b[0] * s,
                boot_ci_high=b[1] * s,
                lift_pct=100 * (mt / mk - 1),
                lift_ci_low=b[2],
                lift_ci_high=b[3],
                p_value=p,
                method=method,
                randomised_comparison=itt,
            )
        )
    r = pd.DataFrame(rows)
    r["p_holm"] = multipletests(r["p_value"], method="holm")[1]
    r["significant_5pct"] = r["p_holm"] < 0.05
    return r


def adjusted(u):
    """OLS with robust errors, adjusting for pre-launch traits. Guards against the small chance imbalances found above."""
    X = pd.DataFrame(
        {
            "const": 1.0,
            "treat": (u["experiment_group"] == T).astype(float),
            "pre_orders": u["pre_orders"],
            "active_before": (u["pre_orders"] > 0).astype(float),
            "tenure": u["tenure_days"] / 100,
        }
    )
    for c in C.CITIES[1:]:
        X[c] = (u["city"] == c).astype(float)
    rows = []
    for key, label, kind, num, _, unit, _ in METRICS:
        if kind == "ratio":
            continue
        s = 100 if unit == "%" else 1
        f = sm.OLS(u[num], X).fit(cov_type="HC1")
        lo, hi = f.conf_int().loc["treat"]
        rows.append(
            dict(
                metric=key,
                label=label,
                unit=unit,
                adjusted_diff=s * f.params["treat"],
                ci_low=s * lo,
                ci_high=s * hi,
                p_value=f.pvalues["treat"],
            )
        )
    return pd.DataFrame(rows)


def weekly_novelty(u):
    """Weekly ITT lift, plus user-level tests of whether the effect shrinks over time."""
    t, k = u[u["experiment_group"] == T], u[u["experiment_group"] == K]
    rows = []
    for w in range(9, 17):
        mt, mk, lo, hi, p = _mean_row(t[f"w{w}"], k[f"w{w}"])
        rows.append(
            dict(
                week=w,
                weeks_since_launch=w - 8,
                free_delivery=mt,
                control=mk,
                abs_diff=mt - mk,
                ci_low=lo,
                ci_high=hi,
                lift_pct=100 * (mt / mk - 1),
                lift_ci_low=100 * lo / mk,
                lift_ci_high=100 * hi / mk,
                p_value=p,
            )
        )
    wk = np.arange(9, 17)
    c = (wk - wk.mean()) / ((wk - wk.mean()) ** 2).sum()
    W = [f"w{w}" for w in wk]
    mt, mk, lo, hi, p = _mean_row(t[W] @ c, k[W] @ c)  # OLS slope per user, compared between arms
    first, last = ["w9", "w10"], ["w15", "w16"]
    e = _mean_row(t[first].sum(axis=1) - t[last].sum(axis=1), k[first].sum(axis=1) - k[last].sum(axis=1))
    l_ = _mean_row(t[last].sum(axis=1), k[last].sum(axis=1))
    f_ = _mean_row(t[first].sum(axis=1), k[first].sum(axis=1))
    trend = dict(
        slope_diff=mt - mk,
        slope_ci=[lo, hi],
        slope_p=p,
        control_slope=mk,
        treatment_slope=mt,
        first2_lift_pct=100 * (f_[0] / f_[1] - 1),
        first2_p=f_[4],
        last2_lift_pct=100 * (l_[0] / l_[1] - 1),
        last2_ci_pct=[100 * l_[2] / l_[1], 100 * l_[3] / l_[1]],
        last2_p=l_[4],
        decay_p=e[4],
    )
    return pd.DataFrame(rows), trend


def day_behaviour(u):
    """Bonus A: do night customers order more by day? Observational; night use is not randomised."""
    n, o = u[u["converted"] == 1], u[u["converted"] == 0]
    rows = []
    for c, label in [
        ("pre_orders", "All orders per user, 8 weeks before launch"),
        ("day_orders", "Day orders per user since launch"),
        ("day_gmv", "Day GMV per user since launch (₹)"),
    ]:
        a, b, lo, hi, p = _mean_row(n[c], o[c])
        rows.append(
            dict(
                measure=label, night_customers=a, other_customers=b, difference=a - b, ci_low=lo, ci_high=hi, p_value=p
            )
        )
    a, b, lo, hi, p = _mean_row(n["day_orders"] - n["pre_orders"], o["day_orders"] - o["pre_orders"])
    rows.append(
        dict(
            measure="Change in day orders per user, before vs after (diff-in-diff)",
            night_customers=a,
            other_customers=b,
            difference=a - b,
            ci_low=lo,
            ci_high=hi,
            p_value=p,
        )
    )
    return pd.DataFrame(rows)


def segments(u):
    lab = pd.cut(
        u["night_orders"],
        [-1, 0, 1, 3, 1e9],
        labels=["No night orders", "1 night order", "2-3 night orders", "4+ night orders"],
    )
    g = u.groupby(lab, observed=True)
    s = g.agg(
        customers=("night_orders", "size"),
        night_orders=("night_orders", "sum"),
        night_cm1=("night_cm1", "sum"),
        day_orders_per_user=("day_orders", "mean"),
        pre_orders_per_user=("pre_orders", "mean"),
    ).reset_index(names="segment")
    s["segment"] = s["segment"].astype(str)
    s["share_of_night_orders_pct"] = 100 * s["night_orders"] / s["night_orders"].sum()
    return s
