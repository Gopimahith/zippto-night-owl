"""pytest -q      Logic tests run on tiny hand-made data; the rest run on the real dataset."""

import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src import (
    assistant,
    business_metrics as bm,
    config as C,
    data_cleaning as dc,
    pipeline,
    unit_economics as ue,
    validation as va,
)  # noqa: E402

COSTS = dict(margin=0.22, packaging=7.0, store_night=2300.0, rider=pd.Series([58.0] * 4 + [34.0] * 20))


def raw_row(oid, ts, status="DELIVERED", city="Mumbai", gmv="100", test="False"):
    return dict(
        order_id=oid,
        customer_id="C1",
        store_id="S1",
        rider_id="R1",
        city=city,
        created_at=ts,
        source_system="x",
        status=status,
        gmv=gmv,
        discount="0",
        delivery_fee="25",
        promo_code="",
        promised_minutes="15",
        delivered_minutes="10" if status == "DELIVERED" else "",
        is_test=test,
    )


def tiny(rows):
    raw = {
        "orders": pd.DataFrame(rows),
        "experiment_assignment": pd.DataFrame({"customer_id": ["C1"], "experiment_group": ["control"]}),
    }
    return dc.build_clean(dc.build_staging(raw), raw)[0]


@pytest.mark.parametrize(
    "ts,night",
    [
        ("2026-10-01 23:59:59", False),
        ("2026-10-02 00:00:00", True),
        ("2026-10-02 03:59:59", True),
        ("2026-10-02 04:00:00", False),
        ("2026-10-01T18:29:59Z", False),
        ("2026-10-01T18:30:00Z", True),
        ("2026-10-01T22:29:59Z", True),
        ("2026-10-01T22:30:00Z", False),
        ("2026-10-02T01:00:00Z", False),
    ],
)
def test_night_boundary_in_ist(ts, night):
    assert tiny([raw_row("O1", ts)])["is_night"].iloc[0] == night


def test_launch_boundary_in_utc():
    d = tiny([raw_row("O1", "2026-09-27T18:29:59Z"), raw_row("O2", "2026-09-27T18:30:00Z")])
    assert d["since_launch"].tolist() == [False, True]


def test_disguised_duplicate_and_refund_and_test_rows():
    d = tiny(
        [
            raw_row("O1", "2026-10-02 01:00:00", city="Bombay"),
            raw_row("O1", "2026-10-01T19:30:00Z", city="mumbai "),
            raw_row("O1-R", "2026-10-02 07:00:00", "REFUNDED", gmv="-40"),
            raw_row("O1-R", "2026-10-02 07:00:00", "REFUNDED", gmv="-40"),
            raw_row("T1", "2026-10-02 01:00:00", test="True"),
            raw_row("O2", "2026-10-02 01:00:00", "CANCELLED"),
        ]
    )
    assert (
        len(d) == 1
        and d.loc[0, "refund_gmv"] == 40
        and d.loc[0, "net_gmv"] == 60
        and d.loc[0, "is_night"]
        and d.loc[0, "city"] == "Mumbai"
    )


def test_empty_store_night_is_still_charged():
    """Two open stores, two nights, orders on only one store-night: all four store-nights must be paid for."""
    d = tiny(
        [
            raw_row("O1", "2026-09-28 01:00:00"),
            raw_row("O2", "2026-09-28 02:00:00"),
            raw_row("O3", "2026-09-29 12:00:00"),
        ]
    )
    stores = pd.DataFrame({"store_id": ["S1", "S2", "S3"], "city": "Mumbai", "night_enabled": [True, True, False]})
    m, grid = ue.add_margins(d, stores, COSTS)
    assert len(grid) == 4 and grid["store_cost"].sum() == 9200 and (grid["orders"] == 0).sum() == 3
    assert m["store_cost"].tolist() == [1150, 1150, 0]  # allocated part only
    pnl = ue.night_totals(m, grid)
    cm1 = 0.22 * 100 + 25 - 58 - 7  # -18 per night order
    assert pnl["cm"] == pytest.approx(2 * cm1 - 9200)
    s = ue.summarise(m[m["is_night"]], "city", grid)
    assert s["cm"].iloc[0] == pytest.approx(pnl["cm"])  # city total includes the empty store-nights
    assert m["cm1"].iloc[2] == pytest.approx(0.22 * 100 + 25 - 34 - 7)  # daytime rider rate


# ---------- real data ----------
@pytest.fixture(scope="session")
def R():
    return pipeline.compute()


@pytest.fixture(scope="session")
def con():
    return bm.connect()


def test_all_validation_checks_pass(R, con):
    R["sql"], _ = bm.answers_sql(con)
    checks = va.run_checks(R, con)
    assert checks["passed"].all(), checks[~checks["passed"]].to_string()


def test_saved_outputs_match_a_fresh_run(R):
    import json

    saved = json.loads((C.OUTPUTS / "summary.json").read_text(encoding="utf-8"))
    assert va.same(json.loads(json.dumps(pipeline.summary(R), default=float)), saved)


def test_every_margin_view_sums_to_the_same_total(R):
    p = R["orders"][R["orders"]["since_launch"]]
    for by in ["hour", "hour_band", "city", "week", "experiment_group", "period", "store_id"]:
        assert ue.summarise(p, by, None)["cm"].sum() == pytest.approx(p["cm"].sum())


def test_simulator_costs_and_customer_loss(R):
    """Closing stores removes their cost and only the stated share of orders; closing a whole city removes both."""
    run = lambda **k: ue.simulate(R["policy_base"], R["grid"], R["costs"], **k).set_index("city")
    full, cut = run(), run(stores={"Gurugram": 2, "Hyderabad": 0}, kept=0.8)
    assert cut.loc["Gurugram", "cm"] == pytest.approx(0.8 * full.loc["Gurugram", "cm1"] - 2 * 56 * 2300)
    assert cut.loc["Hyderabad", "cm"] == 0 and cut.loc["Mumbai", "cm"] == pytest.approx(full.loc["Mumbai", "cm"])
    kept = R["plan"]["orders_must_keep_pct"]["Gurugram"] / 100  # exactly at the limit the city breaks even
    assert run(stores=ue.PLAN_STORES, kept=kept).loc["Gurugram", "cm"] == pytest.approx(0, abs=1e-6)


def test_readme_matches_the_results(R):
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    v = R["plan"]
    for n in [-R["night_pnl"]["cm"], v["plan"], v["ci_low"], v["ci_high"], v["plan_after_refunds"], v["pause_instead"]]:
        assert f"₹{n:,.0f}" in text, f"₹{n:,.0f} is not in the README"
    z = R["store_plan"]
    both = z["views"].set_index("view").loc["Refund margin and day orders together"]
    for n in [*z["totals"]["profit"], *z["totals"]["profit_after_refunds"], both["plan"], both["improvement"]]:
        assert f"₹{abs(n):,.0f}" in text, f"₹{n:,.0f} is not in the README"
    assert f"{R['fc']['fee']['orders']:,.0f}" in text


def test_experiment_keeps_users_with_no_orders(R):
    u = R["users"]
    assert (
        len(u) == 42000
        and (u["night_orders"] == 0).sum() > 30000
        and u["night_orders"].sum() == R["night_pnl"]["orders"]
    )


def test_forecast_shape_and_order(R):
    f = R["fc"]["forecast"]
    assert len(f) == 28 * 5 and f["date"].min() == pd.Timestamp("2026-11-23")
    assert (
        (f["lo95"] <= f["lo80"])
        & (f["lo80"] <= f["forecast"])
        & (f["forecast"] <= f["hi80"])
        & (f["hi80"] <= f["hi95"])
    ).all()


def test_plan_retention_matches_the_simulator(R):
    z, plan = R["store_plan"], R["plan"]
    t = z["totals"].set_index("kept_pct")
    assert list(t.index) == [70, 75, 80, 85, 90, 95, 100]
    assert t.loc[100, "profit"] == pytest.approx(plan["plan"]) and t.loc[100, "lost_orders"] == pytest.approx(0)
    assert t.loc[100, "profit_low"] == pytest.approx(plan["ci_low"]) and t["profit"].is_monotonic_increasing
    assert t.loc[100, "profit_after_refunds"] == pytest.approx(plan["plan_after_refunds"])
    k = z["limits"]["beats_pausing_pct"] / 100  # at the switch point both choices earn the same
    at = ue.simulate(R["policy_base"], R["grid"], R["costs"], stores=ue.PLAN_STORES, kept=k)["cm"].sum()
    assert at == pytest.approx(plan["pause_instead"])


def test_forecast_city_errors_match_the_headline(R):
    e = R["fc"]["city_errors"].set_index("city")
    assert e.loc["All cities", "model_wape_pct"] == pytest.approx(R["fc"]["meta"]["holdout_total_wape"])
    assert e.loc["All cities", "last_week_wape_pct"] == pytest.approx(R["fc"]["meta"]["naive_total_wape"])


def test_followup_design_uses_every_customer_once(R):
    d = R["followup"]
    assert d["free_users"] + d["paid_users"] == 42000 and (d["table"]["smallest_detectable"] > 0).all()


def test_standalone_audit_shares_no_code_and_catches_a_wrong_number(tmp_path, monkeypatch):
    import ast
    import json
    import runpy

    path = ROOT / "checks" / "independent_check.py"
    nodes = list(ast.walk(ast.parse(path.read_text(encoding="utf-8"))))
    used = {a.name for n in nodes if isinstance(n, ast.Import) for a in n.names}
    used |= {n.module for n in nodes if isinstance(n, ast.ImportFrom)}
    assert {m.split(".")[0] for m in used} <= sys.stdlib_module_names, used  # standard library only
    wrong = json.loads((C.OUTPUTS / "summary.json").read_text(encoding="utf-8"))
    wrong["answers"]["1"] += 1
    (tmp_path / "summary.json").write_text(json.dumps(wrong), encoding="utf-8")
    audit = runpy.run_path(str(path))["audit"]
    monkeypatch.setitem(audit.__globals__, "OUT", tmp_path)
    failed = [r["claim"] for r in audit()[0] if not r["passed"]]
    assert failed == ["Delivered orders after cleaning"]


def test_presentation_and_jury_answers_match_the_results(R):
    from pptx import Presentation

    slides = Presentation(ROOT / "reports" / "jury_presentation.pptx").slides
    text = " ".join(s.text_frame.text for x in slides for s in x.shapes if s.has_text_frame)
    assert len(slides) == 6 and all(x.notes_slide.notes_text_frame.text for x in slides)
    qa = (ROOT / "reports" / "jury_qa.md").read_text(encoding="utf-8")
    for n in [R["plan"]["plan"], R["plan"]["pause_instead"]]:
        assert f"₹{n:,.0f}" in text
    assert f"₹{R['plan']['plan_after_refunds']:,.0f}" in qa and "nan" not in qa.lower().split()


@pytest.mark.parametrize(
    "q,expect",
    [
        ("Which city loses the most money at night?", "Hyderabad"),
        ("What is the most profitable hour?", "12:00"),
        ("Does free delivery increase night orders?", "14.9%"),
        ("Which city has the highest repeat rate?", None),
        ("What happens if night store costs increase?", "+10%"),
        ("What if store costs fall by 50%?", "-50%"),
        ("Average order value in Bombay at night", "472.94"),
        ("Do night users order more during the day?", "No"),
        ("Forecast for BLR", "Bengaluru"),
        ("What is the plan worth?", "147,171"),
        ("How many duplicate penguins; DROP TABLE orders", None),
        ("What is the weather tomorrow?", "can't answer"),
        ("night orders by week", None),
    ],
)
def test_assistant(R, con, q, expect):
    a = assistant.ask(con, q, R)
    assert a["text"] and (expect is None or expect in a["text"]), a["text"]
    assert con.execute("select count(*) from orders").fetchone()[0] == R["py"][1]


def test_assistant_repeat_rate_matches_pandas(R, con):
    n = R["orders"].query("is_night and since_launch")
    top = (n.groupby(["city", "customer_id"]).size().ge(2).groupby("city").mean() * 100).sort_values().index[-1]
    assert top in assistant.ask(con, "Which city has the highest repeat rate?", R)["text"]


def dashboard(page):
    from streamlit.testing.v1 import AppTest

    src = (ROOT / "dashboard" / "app.py").read_text(encoding="utf-8")
    head, _ = src.split("PAGES = [")
    head = head.replace("Path(__file__).resolve().parents[1]", f"Path({str(ROOT)!r})")
    return AppTest.from_string(head + f"\n{page}()\n", default_timeout=240).run()


def test_simulator_page_reacts_when_customers_leave(R):
    at = dashboard("simulator")
    at.slider(key="sim_kept").set_value(70).run()
    assert not at.exception, at.exception
    t = R["store_plan"]["totals"].set_index("kept_pct").loc[70]
    cards = " ".join(m.value for m in at.markdown)
    assert bm.inr(t["profit"], 0) in cards and f"{t['lost_orders']:,.0f}" in cards


@pytest.mark.parametrize(
    "page",
    [
        "overview",
        "night_day",
        "city_page",
        "simulator",
        "experiment_page",
        "customers",
        "forecast_page",
        "quality",
        "chat",
    ],
)
def test_dashboard_page_renders(page):
    at = dashboard(page)
    assert not at.exception, at.exception
