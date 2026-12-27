"""End-to-end run:  python -m src.pipeline   (add --no-reports to skip the PDFs)."""

import json
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from . import business_metrics as bm
from . import config as C
from . import data_cleaning as dc
from . import experiment_analysis as xa
from . import followup as fu
from . import forecasting as fc
from . import store_plan as sp
from . import unit_economics as ue
from . import validation as va


def compute():
    """Everything in memory. Used by the CLI, the dashboard, the notebook and the tests."""
    r = dc.run()
    r["costs"] = ue.load_costs()
    r["orders"], r["grid"] = ue.add_margins(r["clean"], r["stores"], r["costs"])
    d, grid = r["orders"], r["grid"]
    r["py"] = bm.answers_python(d, grid, r["staging"], r["users"])
    r["users"] = xa.user_table(d, r["users"])
    r["randomisation"] = xa.randomisation_checks(r["users"])
    r["experiment"] = xa.results(r["users"])
    r["adjusted"] = xa.adjusted(r["users"])
    r["weekly"], r["trend"] = xa.weekly_novelty(r["users"])
    r["day_behaviour"], r["segments"] = xa.day_behaviour(r["users"]), xa.segments(r["users"])
    r["night_pnl"] = ue.night_totals(d, grid)
    groups = r["users"].reset_index()[["customer_id", "city", "experiment_group"]]
    r["scenarios"] = ue.city_scenarios(d, grid, groups, r["costs"])
    r["policy_base"] = ue.policy_base(d, groups)
    r["plan"] = ue.plan_value(r["policy_base"], r["scenarios"], grid, r["costs"])
    r["store_sensitivity"] = ue.store_cost_sensitivity(d, grid)
    r["store_plan"] = sp.run(r)
    r["followup"] = fu.design(d, r["users"])
    r["fc"] = fc.run(d)
    r["fc"]["fee"] = fc.with_fee(r["fc"]["totals"], fu.last_weeks(d, r["users"]))
    return r


def summary(r):
    d = r["orders"]
    p = d[d["since_launch"]]
    n, day = p[p["is_night"]], p[~p["is_night"]]
    f = lambda x: {k: (float(v) if isinstance(v, (np.floating, np.integer)) else v) for k, v in x.items()}
    s = r["scenarios"]
    keep = s[s["city"].isin(["Bengaluru", "Mumbai"])]
    return dict(
        answers={str(k): v for k, v in r["py"].items()},
        night_pnl=f(r["night_pnl"]),
        night_cm1_per_order=float(n["cm1"].mean()),
        night_store_cost_per_order=r["night_pnl"]["store_cost"] / len(n),
        night_components={
            c: float(n[c].mean())
            for c in ["gmv", "discount", "delivery_fee", "net_revenue", "rider_cost", "packaging_cost", "cm1"]
        },
        day_components={
            c: float(day[c].mean())
            for c in ["gmv", "discount", "delivery_fee", "net_revenue", "rider_cost", "packaging_cost", "cm1"]
        },
        refund_sensitivity={
            "night_margin_lost": float(n["cm_refund_margin"].mean()),
            "night_full_loss": float(n["cm_refund_full"].mean()),
            "day_margin_lost": float(day["cm_refund_margin"].mean()),
            "day_full_loss": float(day["cm_refund_full"].mean()),
        },
        discount_fully_funded_night=float((n["cm"] - (1 - r["costs"]["margin"]) * n["discount"]).mean()),
        break_even_orders_per_store_night=r["costs"]["store_night"] / float(n["cm1"].mean()),
        orders_per_store_night=len(n) / len(r["grid"]),
        break_even_store_cost=float(n["cm1"].sum()) / len(r["grid"]),
        no_free_total=float(s["total_cm_no_free"].sum()),
        no_free_ben_mum=float(keep["total_cm_no_free"].sum()),
        no_free_ben_mum_after_refunds=float(keep["total_cm_no_free_after_refunds"].sum()),
        naive_night_refund_rate=float(naive_refund_rate(r)),
        margin_if_net_revenue_were_gmv_less_discount=float(
            (n["gmv"] - n["discount"] - n["rider_cost"] - n["packaging_cost"] - n["store_cost"]).mean()
        ),
        pre_day_orders=int((~d["since_launch"]).sum()),
        post_day_orders=len(day),
        max_orders_in_a_store_night=int(r["grid"]["orders"].max()),
        no_free_consolidated_total=float(
            s[~s["city"].isin(["Bengaluru", "Mumbai"])]["total_cm_no_free_half_stores"].sum()
            + keep["total_cm_no_free"].sum()
        ),
        experiment={
            m: {k: float(v) for k, v in x.items() if isinstance(v, (float, np.floating))}
            for m, x in r["experiment"].set_index("metric").T.items()
        },
        adjusted={
            m: {k: float(v) for k, v in x.items() if isinstance(v, (float, np.floating))}
            for m, x in r["adjusted"].set_index("metric").T.items()
        },
        plan=r["plan"],
        loss_per_extra_night_order=loss_per_extra_order(r),
        trend=r["trend"],
        forecast=r["fc"]["meta"],
        forecast_if_fee_charged=f(r["fc"]["fee"]),
        retention_limits=f(r["store_plan"]["limits"]),
        possible_day_loss=f(r["store_plan"]["day"]),
        refund_margin_lost_per_night_order=f(r["store_plan"]["refund"]),
        on_time_vs_load={k: v for k, v in r["store_plan"]["quality"].items() if k != "by_load"},
        followup={k: v for k, v in r["followup"].items() if k != "table"},
        raw_rows=len(r["staging"]),
    )


def loss_per_extra_order(r):
    """Night contribution given up for each extra night order that free delivery produced."""
    x = r["experiment"].set_index("metric")["abs_diff"]
    return float(-x["night_cm1"] / x["night_orders"])


def naive_refund_rate(r):
    """The wrong answer to Q9: refunds classified by their own timestamp. Reported to show the size of the trap."""
    x = dc.add_time_fields(r["refunds"].copy())
    d = r["orders"]
    return 100 * -x[x["is_night"] & x["since_launch"]]["gmv"].sum() / d[d["is_night"] & d["since_launch"]]["gmv"].sum()


def hide_meaningless_lift(e):
    """A percentage change from a negative base has no meaning, so it is left blank."""
    e = e.copy()
    e.loc[e["control"] <= 0, [c for c in e.columns if c.startswith("lift")]] = np.nan
    return e


def write(r, answer_table, checks):
    C.OUTPUTS.mkdir(exist_ok=True)
    C.PROCESSED.mkdir(parents=True, exist_ok=True)
    r["staging"].to_parquet(C.PROCESSED / "orders_staging.parquet", index=False)
    r["orders"].to_parquet(C.PROCESSED / "orders_clean.parquet", index=False)
    r["grid"].to_parquet(C.PROCESSED / "store_nights.parquet", index=False)
    out = lambda df, name: df.to_csv(C.OUTPUTS / name, index=False, encoding="utf-8-sig")
    out(answer_table, "answer_table.csv")
    out(r["audit"], "data_quality_audit.csv")
    out(checks, "validation_report.csv")
    out(hide_meaningless_lift(r["experiment"]), "experiment_results.csv")
    out(r["randomisation"], "experiment_randomisation.csv")
    out(r["adjusted"], "experiment_adjusted.csv")
    out(r["weekly"], "experiment_weekly.csv")
    out(r["day_behaviour"], "day_behaviour.csv")
    p, g = r["orders"][r["orders"]["since_launch"]], r["grid"]
    city = ue.summarise(p, ["city", "period"], g).sort_values(["period", "cm_per_order"], ascending=[False, True])
    out(city, "city_profitability.csv")
    out(r["scenarios"], "city_scenarios.csv")
    out(r["store_sensitivity"], "store_cost_sensitivity.csv")
    for by, name in [
        ("hour", "margin_by_hour.csv"),
        ("hour_band", "margin_by_hour_band.csv"),
        (["week", "period"], "margin_by_week.csv"),
        (["experiment_group", "period"], "margin_by_group.csv"),
        (["hour_band", "city"], "margin_by_hour_band_city.csv"),
    ]:
        out(ue.summarise(p, by, None), name)
    out(r["fc"]["forecast"], "forecast.csv")
    out(r["fc"]["backtest"], "forecast_backtest.csv")
    out(r["fc"]["comparison"], "forecast_model_comparison.csv")
    out(r["fc"]["totals"], "forecast_totals.csv")
    out(r["fc"]["city_errors"], "forecast_city_errors.csv")
    out(r["store_plan"]["retention"], "store_plan_retention.csv")
    out(r["store_plan"]["totals"], "store_plan_totals.csv")
    out(r["store_plan"]["views"], "plan_under_stricter_accounting.csv")
    out(r["store_plan"]["quality"]["by_load"], "on_time_by_store_load.csv")
    out(r["store_plan"]["mixing"], "customers_using_several_stores.csv")
    out(r["followup"]["table"], "followup_test_sizes.csv")
    (C.OUTPUTS / "summary.json").write_text(
        json.dumps(summary(r), indent=1, ensure_ascii=False, default=float), encoding="utf-8"
    )


def main():
    C.ensure_raw()  # finish the download first: two processes read the files at once
    with ProcessPoolExecutor(1) as pool:  # the standard-library check runs alongside the pipeline
        std = pool.submit(va.answers_stdlib)
        r = compute()
        con = bm.connect()
        r["sql"], queries = bm.answers_sql(con)
        checks = va.run_checks(r, con, std.result())
    table = bm.answer_table(r["py"], queries, r["orders"], r["grid"])
    write(r, table, checks)
    print(table[["Question number", "Final answer"]].to_string(index=False))
    print(checks.to_string(index=False, max_colwidth=90))
    if not checks["passed"].all():
        sys.exit("VALIDATION FAILED")
    # the standalone audit shares no code with this package, so it runs as its own program
    if subprocess.run([sys.executable, str(C.ROOT / "checks" / "independent_check.py")]).returncode:
        sys.exit("INDEPENDENT CHECK FAILED")
    if "--no-reports" not in sys.argv:
        from . import extra_reports, jury, reports

        s = summary(r)
        reports.build(r, table, checks, s)
        extra_reports.build(r, checks)
        jury.build(r, checks, s)
        print("Reports written to", C.REPORTS)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
