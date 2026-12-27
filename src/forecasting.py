"""Four-week night demand forecast by city.

Models are chosen on validation folds that end before the final holdout, then scored once on the holdout.
Only 56 nights of history exist, so candidates are deliberately simple.
"""

import warnings

import numpy as np
import pandas as pd
import statsmodels.api as sm

from . import config as C

HORIZON = 28


def daily_night(orders):
    n = orders[orders["is_night"] & orders["since_launch"]]
    idx = pd.date_range(C.LAUNCH, orders["order_date"].max(), freq="D")
    return n.groupby(["order_date", "city"]).size().unstack(fill_value=0).reindex(idx, fill_value=0)[C.CITIES]


def _design(idx, dow, trend, damp=False):
    X = pd.DataFrame(index=idx)
    X["const"] = 1.0
    if trend:
        t = (idx - C.LAUNCH).days.to_numpy() / 7.0
        X["t"] = np.log1p(t) if damp else t
    if dow:
        for i in range(1, 7):
            X[f"d{i}"] = (idx.day_of_week == i).astype(float)
    return X


def _glm(dow, trend, damp=False):
    def fit(y, future):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            r = sm.GLM(y, _design(y.index, dow, trend, damp), family=sm.families.Poisson()).fit(scale="X2")
        return r, _design(future, dow, trend, damp)

    return fit


def _point(name, y, future):
    if name == "Seasonal naive (last week)":
        return np.tile(y.iloc[-7:].to_numpy(float), len(future) // 7 + 1)[: len(future)]
    if name == "Mean of last 14 nights":
        return np.full(len(future), y.iloc[-14:].mean())
    r, X = MODELS[name](y, future)
    return r.predict(X).to_numpy()


MODELS = {
    "Seasonal naive (last week)": None,
    "Mean of last 14 nights": None,
    "Poisson: level": _glm(False, False),
    "Poisson: level + weekday": _glm(True, False),
    "Poisson: trend": _glm(False, True),
    "Poisson: trend + weekday": _glm(True, True),
    "Poisson: damped trend": _glm(False, True, True),
    "Poisson: damped trend + weekday": _glm(True, True, True),
}


def _wape(a, f):
    return 100 * np.abs(a - f).sum() / a.sum()


def _score(df, train_n, h):
    fut = df.index[train_n : train_n + h]
    act = df.iloc[train_n : train_n + h]
    rows = []
    for m in MODELS:
        f = np.column_stack([_point(m, df[c].iloc[:train_n], fut) for c in df])
        rows.append(
            dict(
                model=m,
                city_wape_pct=_wape(act.to_numpy(), f),
                total_wape_pct=_wape(act.sum(axis=1).to_numpy(), f.sum(axis=1)),
                bias_pct=100 * (f.sum() / act.to_numpy().sum() - 1),
            )
        )
    return pd.DataFrame(rows)


def simulate(model, y, future, sims, rng):
    """Poisson GLM with parameter uncertainty and over-dispersion (gamma-Poisson when dispersion > 1)."""
    r, X = MODELS[model](y, future)
    phi = max(float(r.scale), 1.0)
    beta = rng.multivariate_normal(r.params.to_numpy(), r.cov_params().to_numpy(), sims)
    mu = np.exp(beta @ X.to_numpy().T)
    lam = rng.gamma(mu / (phi - 1), phi - 1) if phi > 1.0001 else mu
    return rng.poisson(lam)


def forecast_paths(df, model, train_n, h, sims=4000, seed=C.SEED):
    rng = np.random.default_rng(seed)
    fut = pd.date_range(df.index[train_n - 1] + pd.Timedelta(days=1), periods=h, freq="D")
    s = {c: simulate(model, df[c].iloc[:train_n], fut, sims, rng) for c in df}
    s["All cities"] = sum(s.values())
    p = {c: _point(model, df[c].iloc[:train_n], fut) for c in df}
    p["All cities"] = sum(p.values())
    return fut, s, p


def _table(fut, s, p):
    out = []
    for c in p:
        q = np.percentile(s[c], [2.5, 10, 90, 97.5], axis=0)
        out.append(pd.DataFrame(dict(date=fut, city=c, forecast=p[c], lo95=q[0], lo80=q[1], hi80=q[2], hi95=q[3])))
    return pd.concat(out, ignore_index=True)


def city_errors(df, model, train_n, h, bt):
    """Holdout error per city: the chosen model beside the two simple baselines, and how often its 95% range held."""
    fut, rows = df.index[train_n : train_n + h], []
    for c in [*df.columns, "All cities"]:
        y = df.sum(axis=1) if c == "All cities" else df[c]
        act = y.iloc[train_n : train_n + h].to_numpy(float)
        point = lambda m: (
            sum(_point(m, df[i].iloc[:train_n], fut) for i in df)
            if c == "All cities"
            else _point(m, y.iloc[:train_n], fut)
        )
        b = bt[bt["city"] == c]
        rows.append(
            dict(
                city=c,
                model_wape_pct=_wape(act, point(model)),
                average_14_nights_wape_pct=_wape(act, point("Mean of last 14 nights")),
                last_week_wape_pct=_wape(act, point("Seasonal naive (last week)")),
                bias_pct=100 * (point(model).sum() / act.sum() - 1),
                inside_95_range_pct=100 * b["actual"].between(b["lo95"], b["hi95"]).mean(),
            )
        )
    return pd.DataFrame(rows)


def with_fee(totals, u):
    """The same forecast if everyone paid the fee: scaled by control's orders over the last 28 nights.

    u: one row per user with experiment_group and night_orders (last 28 nights).
    """
    t, k = (u.loc[u["experiment_group"] == g, "night_orders"] for g in ("free_delivery", "control"))
    share, gap = len(t) / len(u), t.mean() - k.mean()
    half = 1.96 * np.sqrt(t.var(ddof=1) / len(t) + k.var(ddof=1) / len(k))
    base = float(totals.set_index("city").loc["All cities", "next_28_nights"])
    scale = lambda g: base * (1 - share * g / u["night_orders"].mean())
    return dict(
        orders=scale(gap), low=scale(gap + half), high=scale(gap - half), change_pct=100 * (scale(gap) / base - 1)
    )


def run(orders):
    df = daily_night(orders)
    n = len(df)
    # 1. selection: 14-night folds, all ending before the last 14 nights
    folds = [_score(df, tr, 14) for tr in (21, 28)]
    val = pd.concat(folds).groupby("model", sort=False).mean().add_prefix("val_").reset_index()
    # 2. one-shot holdout on the last 14 nights
    hold = _score(df, n - 14, 14).set_index("model").add_prefix("holdout_").reset_index()
    comp = val.merge(hold, on="model")
    glm = comp[comp["model"].str.startswith("Poisson")]
    best = glm.loc[glm["val_city_wape_pct"].idxmin(), "model"]
    comp["selected"] = comp["model"].eq(best)
    # 3. interval coverage on the same holdout, and a full 28-night stress test
    fut, s, p = forecast_paths(df, best, n - 14, 14)
    bt = _table(fut, s, p)
    act = (
        df.assign(**{"All cities": df.sum(axis=1)}).stack().rename("actual").rename_axis(["date", "city"]).reset_index()
    )
    bt = bt.merge(act, on=["date", "city"])
    cov95 = 100 * ((bt["actual"] >= bt["lo95"]) & (bt["actual"] <= bt["hi95"])).mean()
    cov80 = 100 * ((bt["actual"] >= bt["lo80"]) & (bt["actual"] <= bt["hi80"])).mean()
    by_city = city_errors(df, best, n - 14, 14, bt)
    long = _score(df, n - 28, 28).set_index("model").loc[best]
    # 4. refit on everything, forecast 28 nights
    fut, s, p = forecast_paths(df, best, n, HORIZON)
    fc = _table(fut, s, p)
    tot = []
    for c in p:
        q = np.percentile(s[c].sum(axis=1), [2.5, 97.5])
        tot.append(
            dict(
                city=c,
                last_28_nights=int(act[(act["city"] == c) & (act["date"] > df.index[-29])]["actual"].sum()),
                next_28_nights=p[c].sum(),
                lo95=q[0],
                hi95=q[1],
            )
        )
    wk = df.sum(axis=1)
    dow = (
        wk.groupby(wk.index.day_name())
        .mean()
        .reindex(["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"])
    )
    r_full = sm.GLM(wk, _design(wk.index, True, True), family=sm.families.Poisson()).fit(scale="X2")
    ft = r_full.f_test(np.eye(8)[2:])
    meta = dict(
        model=best,
        val_wape=float(comp.loc[comp.selected, "val_city_wape_pct"].iloc[0]),
        holdout_city_wape=float(comp.loc[comp.selected, "holdout_city_wape_pct"].iloc[0]),
        holdout_total_wape=float(comp.loc[comp.selected, "holdout_total_wape_pct"].iloc[0]),
        naive_total_wape=float(comp.loc[comp.model.str.startswith("Seasonal"), "holdout_total_wape_pct"].iloc[0]),
        coverage95=cov95,
        coverage80=cov80,
        long_total_wape=float(long["total_wape_pct"]),
        long_bias=float(long["bias_pct"]),
        weekday_p=float(ft.pvalue),
        weekday_mean=dow.round(1).to_dict(),
    )
    return dict(
        forecast=fc, backtest=bt, comparison=comp, totals=pd.DataFrame(tot), history=act, meta=meta, city_errors=by_city
    )
