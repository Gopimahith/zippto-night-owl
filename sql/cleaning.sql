-- DuckDB. Independent SQL implementation of the cleaning and margin logic (the Python one is in src/).
-- {raw} is replaced by the raw data folder. Run through src/business_metrics.py::connect().

CREATE OR REPLACE TABLE raw_orders AS
SELECT row_number() OVER () AS raw_row, * FROM read_csv('{raw}/orders.csv', header = true, all_varchar = true);
CREATE OR REPLACE TABLE dim_store AS
SELECT store_id, city, night_enabled = 'True' AS night_enabled FROM read_csv('{raw}/stores.csv', header = true, all_varchar = true);
CREATE OR REPLACE TABLE dim_user AS
SELECT c.customer_id, c.city, CAST(c.signup_date AS DATE) AS signup_date, e.experiment_group
FROM read_csv('{raw}/customers.csv', header = true, all_varchar = true) c
LEFT JOIN read_csv('{raw}/experiment_assignment.csv', header = true, all_varchar = true) e USING (customer_id);
CREATE OR REPLACE TABLE cost_rider AS
SELECT CAST(hour AS INT) AS hour, CAST(rider_cost_per_order AS DOUBLE) AS rider_cost FROM read_csv('{raw}/cost_rider_by_hour.csv', header = true);
CREATE OR REPLACE TABLE cost_sheet AS
SELECT CAST(gross_margin_on_goods AS DOUBLE) AS margin, CAST(packaging_cost_per_order AS DOUBLE) AS packaging,
       CAST(night_store_cost_per_store_per_night_inr AS DOUBLE) AS store_night
FROM read_json('{raw}/cost_sheet.json');

-- STAGING: one row per raw row, typed and flagged, nothing deleted.
CREATE OR REPLACE TABLE stg_orders AS
SELECT raw_row, order_id, regexp_replace(order_id, '-R$', '') AS parent_order_id, customer_id, store_id, rider_id,
       CASE lower(trim(city))
            WHEN 'bengaluru' THEN 'Bengaluru' WHEN 'bangalore' THEN 'Bengaluru' WHEN 'blr' THEN 'Bengaluru'
            WHEN 'mumbai' THEN 'Mumbai' WHEN 'bombay' THEN 'Mumbai'
            WHEN 'gurugram' THEN 'Gurugram' WHEN 'gurgaon' THEN 'Gurugram'
            WHEN 'hyderabad' THEN 'Hyderabad' WHEN 'hyd' THEN 'Hyderabad' END AS city,
       created_at LIKE '%Z' AS is_utc,
       CAST(replace(replace(created_at, 'T', ' '), 'Z', '') AS TIMESTAMP)
         + CASE WHEN created_at LIKE '%Z' THEN INTERVAL 330 MINUTE ELSE INTERVAL 0 MINUTE END AS created_ist,
       upper(trim(status)) AS status, CAST(gmv AS DOUBLE) AS gmv, CAST(discount AS DOUBLE) AS discount,
       CAST(delivery_fee AS DOUBLE) AS delivery_fee, promo_code, CAST(promised_minutes AS DOUBLE) AS promised_minutes,
       CAST(delivered_minutes AS DOUBLE) AS delivered_minutes, lower(is_test) = 'true' AS is_test,
       row_number() OVER (PARTITION BY order_id ORDER BY raw_row) AS copy_no
FROM raw_orders;

-- Refunds linked to their parent; the refund row's own timestamp (order + 6h) is deliberately not used.
CREATE OR REPLACE TABLE stg_refunds AS
SELECT parent_order_id AS order_id, -sum(gmv) AS refund_gmv
FROM stg_orders WHERE copy_no = 1 AND NOT is_test AND status = 'REFUNDED' GROUP BY 1;

-- CLEAN: delivered orders only.
CREATE OR REPLACE TABLE orders AS
SELECT s.* EXCLUDE (raw_row, parent_order_id, is_utc, is_test, copy_no, status),
       CAST(created_ist AS DATE) AS order_date, hour(created_ist) AS hour,
       hour(created_ist) < 4 AS is_night, created_ist >= TIMESTAMP '2026-09-28 00:00:00' AS since_launch,
       date_diff('day', DATE '2026-08-03', CAST(created_ist AS DATE)) // 7 + 1 AS week,
       coalesce(r.refund_gmv, 0) AS refund_gmv, delivered_minutes <= promised_minutes AS on_time, u.experiment_group
FROM stg_orders s LEFT JOIN stg_refunds r USING (order_id) LEFT JOIN dim_user u USING (customer_id)
WHERE copy_no = 1 AND NOT is_test AND status = 'DELIVERED';

-- STORE-NIGHTS: the full grid first, then orders, so an empty store-night still costs money.
CREATE OR REPLACE TABLE store_nights AS
WITH nights AS (SELECT DISTINCT order_date FROM orders WHERE since_launch),
     n AS (SELECT store_id, order_date, count(*) AS orders FROM orders WHERE is_night GROUP BY 1, 2)
SELECT s.store_id, s.city, d.order_date, coalesce(n.orders, 0) AS orders, c.store_night AS store_cost
FROM dim_store s CROSS JOIN nights d CROSS JOIN cost_sheet c LEFT JOIN n USING (store_id, order_date)
WHERE s.night_enabled;

-- MARGIN per order. cm1 = before night store cost, cm = after it.
CREATE OR REPLACE TABLE order_margin AS
SELECT o.*, c.margin * (o.gmv - o.discount) + o.delivery_fee AS net_revenue, r.rider_cost, c.packaging AS packaging_cost,
       c.margin * (o.gmv - o.discount) + o.delivery_fee - r.rider_cost - c.packaging AS cm1,
       CASE WHEN o.is_night THEN sn.store_cost / sn.orders ELSE 0 END AS store_cost,
       c.margin * (o.gmv - o.discount) + o.delivery_fee - r.rider_cost - c.packaging
         - CASE WHEN o.is_night THEN sn.store_cost / sn.orders ELSE 0 END AS cm
FROM orders o CROSS JOIN cost_sheet c JOIN cost_rider r USING (hour)
LEFT JOIN store_nights sn ON sn.store_id = o.store_id AND sn.order_date = o.order_date;
