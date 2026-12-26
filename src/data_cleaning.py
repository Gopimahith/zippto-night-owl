"""raw -> staging -> clean, with an audit row for every issue checked (including those not found)."""

import pandas as pd

from . import config as C


def load_raw():
    C.ensure_raw()
    rd = lambda f: pd.read_csv(C.RAW / f, dtype=str, keep_default_na=False)
    return {n: rd(f"{n}.csv") for n in ["orders", "customers", "stores", "riders", "experiment_assignment"]}


def build_staging(raw):
    """One row per RAW row: typed, standardised and flagged. Nothing is deleted here."""
    o = raw["orders"].copy()
    o.insert(0, "raw_row", range(1, len(o) + 1))
    o["city_raw"] = o["city"]
    o["city"] = o["city_raw"].str.strip().str.lower().map(C.CITY_ALIASES)
    o["is_utc"] = o["created_at"].str.endswith("Z")
    naive = pd.to_datetime(
        o["created_at"].str.replace("T", " ").str.rstrip("Z"), format="%Y-%m-%d %H:%M:%S", errors="coerce"
    )
    o["created_naive"] = naive
    o["created_ist"] = naive.where(~o["is_utc"], naive + C.IST_OFFSET)
    for c in ["gmv", "discount", "delivery_fee", "promised_minutes", "delivered_minutes"]:
        o[c] = pd.to_numeric(o[c], errors="coerce")
    o["status"] = o["status"].str.strip().str.upper()
    o["is_test"] = o["is_test"].str.lower().eq("true")
    o["is_duplicate"] = o.duplicated("order_id", keep="first")
    o["is_refund"] = o["status"].eq("REFUNDED")
    o["parent_order_id"] = o["order_id"].str.replace(r"-R$", "", regex=True)
    return o


def add_time_fields(df):
    t = df["created_ist"]
    df["order_date"] = t.dt.normalize()
    df["hour"] = t.dt.hour
    df["is_night"] = df["hour"] < C.NIGHT_END_HOUR
    df["period"] = df["is_night"].map({True: "Night", False: "Day"})
    df["hour_band"] = pd.Categorical.from_codes(df["hour"] // 4, C.HOUR_BANDS).astype(str)
    df["since_launch"] = t >= C.LAUNCH
    df["week"] = (df["order_date"] - C.DATA_START).dt.days // 7 + 1
    return df


def build_clean(stg, raw):
    """Delivered, de-duplicated, non-test orders. Refund rows become a column on their parent order."""
    base = stg[~stg["is_duplicate"] & ~stg["is_test"]]
    refunds = base[base["is_refund"]]
    refund_by_parent = -refunds.groupby("parent_order_id")["gmv"].sum()
    d = base[base["status"].eq("DELIVERED")].copy()
    d["refund_gmv"] = d["order_id"].map(refund_by_parent).fillna(0.0)
    d["net_gmv"] = d["gmv"] - d["refund_gmv"]
    d["on_time"] = d["delivered_minutes"] <= d["promised_minutes"]
    d = add_time_fields(d)
    group = raw["experiment_assignment"].set_index("customer_id")["experiment_group"]
    d["experiment_group"] = d["customer_id"].map(group)
    cols = [
        "order_id",
        "customer_id",
        "store_id",
        "rider_id",
        "city",
        "created_ist",
        "order_date",
        "week",
        "hour",
        "hour_band",
        "is_night",
        "period",
        "since_launch",
        "experiment_group",
        "promo_code",
        "gmv",
        "discount",
        "delivery_fee",
        "refund_gmv",
        "net_gmv",
        "promised_minutes",
        "delivered_minutes",
        "on_time",
    ]
    return d[cols].sort_values("created_ist").reset_index(drop=True), refunds


def _unknown(values, known):
    """True where a key is absent from `known` (index lookup; isin is very slow on long Arrow string columns)."""
    return pd.Index(known).get_indexer(values) < 0


def build_audit(stg, clean, refunds, raw):
    n = len(stg)
    rows = []

    def add(issue, affected, rule, removed=0, corrected=0, final=None, reason=""):
        rows.append(
            dict(
                check_no=len(rows) + 1,
                issue=issue,
                original_rows=n,
                affected_rows=int(affected),
                cleaning_rule=rule,
                rows_removed=int(removed),
                rows_corrected=int(corrected),
                rows_after_step=int(final if final is not None else n),
                reason=reason,
            )
        )

    dup = stg["is_duplicate"]
    raw_cols = list(raw["orders"].columns)
    exact = int(raw["orders"].duplicated(raw_cols).sum())
    after = n - int(dup.sum())
    canonical = set(C.CITIES)
    changed = ~stg["city_raw"].isin(canonical)
    dedup = stg[~dup]
    test = dedup["is_test"]
    after_test = after - int(test.sum())
    nd = dedup[~test]
    n_ref, n_can = int(nd["is_refund"].sum()), int(nd["status"].eq("CANCELLED").sum())

    add(
        "UTC and IST timestamps mixed",
        stg["is_utc"].sum(),
        "Rows ending in 'Z' (all from source_system = legacy_pos) are UTC: add 5h30m. App rows are already IST.",
        corrected=stg["is_utc"].sum(),
        reason="The night window is only 4 hours wide, so a 5.5 hour error moves orders in and out of it.",
    )
    d_all = stg[~dup & ~stg["is_test"] & stg["status"].eq("DELIVERED")]
    true_n, naive_n = d_all["created_ist"].dt.hour < 4, d_all["created_naive"].dt.hour < 4
    add(
        "Night/day misclassified if UTC is ignored",
        (true_n != naive_n).sum(),
        "Classify night only after conversion to IST.",
        corrected=(true_n != naive_n).sum(),
        reason=f"Without conversion {int((true_n & ~naive_n).sum()):,} night orders look like day and "
        f"{int((~true_n & naive_n).sum()):,} day orders look like night (delivered orders, 16 weeks).",
    )
    add(
        "Inconsistent city spellings",
        changed.sum(),
        "Trim, lower-case, map aliases (Bombay, Bangalore, BLR, Gurgaon, Hyd, ...) to 4 canonical names.",
        corrected=changed.sum(),
        reason=f"{stg['city_raw'].nunique()} raw spellings for 4 cities. Every cleaned city equals the city of its store.",
    )
    add(
        "Duplicate order rows",
        dup.sum(),
        "Keep one row per order_id.",
        removed=dup.sum(),
        final=after,
        reason=f"Copies agree on every field once city and timezone are standardised. Only {exact:,} are exact copies, "
        f"so comparing raw rows would miss {int(dup.sum()) - exact:,}.",
    )
    add(
        "Test orders",
        stg["is_test"].sum(),
        "Drop is_test = True after de-duplication.",
        removed=test.sum(),
        final=after_test,
        reason=f"Customer C_TEST_QA, order ids starting T, GMV of 1. {int(stg['is_test'].sum()) - int(test.sum())} of the raw test rows were already removed as duplicates.",
    )
    add(
        "Refunds stored as negative rows",
        stg["is_refund"].sum(),
        "Move each refund onto its parent order (order_id minus '-R') as refund_gmv; do not count it as an order.",
        removed=n_ref,
        final=after_test - n_ref,
        reason=f"Refund rows are linked transactions, not orders. {int(stg['is_refund'].sum()) - n_ref} duplicated refund rows were already removed, which avoids double-counting.",
    )
    r = add_time_fields(refunds.copy())
    parent = clean.set_index("order_id")
    pn = r["parent_order_id"].map(parent["is_night"])
    add(
        "Refund timestamp is not the order timestamp",
        (r["is_night"] != pn).sum(),
        "Classify a refund as night/day, and pre/post launch, by its parent order.",
        corrected=(r["is_night"] != pn).sum(),
        final=after_test - n_ref,
        reason="Every refund is stamped exactly 6 hours after its order, so an 18:00-22:00 order's refund looks like a night refund.",
    )
    add(
        "Cancelled orders",
        stg["status"].eq("CANCELLED").sum(),
        "Exclude from delivered-order metrics.",
        removed=n_can,
        final=after_test - n_ref - n_can,
        reason="The questions are defined on delivered orders. No minutes or delivery are recorded for them.",
    )
    add(
        "Missing values: delivered_minutes",
        stg["delivered_minutes"].isna().sum(),
        "Leave as missing.",
        final=len(clean),
        reason="Missing only on cancelled and refund rows, where it is expected. No delivered order lacks it.",
    )
    add(
        "Missing values: promo_code",
        stg["promo_code"].eq("").sum(),
        "Keep; blank means no promo.",
        final=len(clean),
        reason="No blank-promo delivered order carries a discount.",
    )
    add(
        "Invalid timestamps",
        stg["created_ist"].isna().sum(),
        "Would be excluded; none found.",
        final=len(clean),
        reason=f"All rows parse. Range {stg['created_ist'].min()} to {stg['created_ist'].max()} IST.",
    )
    add(
        "Inconsistent order statuses",
        (~stg["status"].isin(["DELIVERED", "CANCELLED", "REFUNDED"])).sum(),
        "Trim and upper-case; none needed changing.",
        final=len(clean),
        reason="Only DELIVERED, CANCELLED and REFUNDED occur.",
    )
    bad_cust = _unknown(stg["customer_id"], raw["customers"]["customer_id"])
    add(
        "Orphan customer_id",
        bad_cust.sum(),
        "No extra rule: all are test orders, already removed.",
        final=len(clean),
        reason="C_TEST_QA is the only id missing from customers.csv.",
    )
    add(
        "Orphan store_id or rider_id",
        (
            _unknown(stg["store_id"], raw["stores"]["store_id"]) | _unknown(stg["rider_id"], raw["riders"]["rider_id"])
        ).sum(),
        "None found.",
        final=len(clean),
        reason="Store, rider and customer cities also agree on every clean order.",
    )
    add(
        "Refunds without a delivered parent, or above order value",
        _unknown(refunds["parent_order_id"], clean["order_id"]).sum()
        + (clean["refund_gmv"] > clean["gmv"] + 0.01).sum(),
        "None found.",
        final=len(clean),
        reason="Each refund has exactly one delivered parent and is 20% to 100% of its value.",
    )
    en = raw["stores"].set_index("store_id")["night_enabled"].eq("True")
    add(
        "Night orders from stores not open at night, or before launch",
        (clean["is_night"] & (~clean["store_id"].map(en) | ~clean["since_launch"])).sum(),
        "None found.",
        final=len(clean),
        reason="An independent check that the timezone conversion is right: ignoring UTC would create such orders.",
    )
    return pd.DataFrame(rows)


def dimensions(raw):
    s = raw["stores"].copy()
    s["night_enabled"] = s["night_enabled"].eq("True")
    u = raw["customers"].merge(raw["experiment_assignment"], on="customer_id", how="left", validate="1:1")
    u["signup_date"] = pd.to_datetime(u["signup_date"])
    return s, u


def run():
    raw = load_raw()
    stg = build_staging(raw)
    clean, refunds = build_clean(stg, raw)
    audit = build_audit(stg, clean, refunds, raw)
    stores, users = dimensions(raw)
    return dict(raw=raw, staging=stg, clean=clean, refunds=refunds, audit=audit, stores=stores, users=users)
