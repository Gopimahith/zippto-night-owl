-- Store plan. Run sql/cleaning.sql first. Checked against src/store_plan.py on every run.

-- name: retention
-- Fee charged everywhere, two night stores in Gurugram and Hyderabad. The share of orders kept is an ASSUMPTION.
WITH per_user AS (
  SELECT u.city, u.customer_id, u.experiment_group, count(m.customer_id) AS n, coalesce(sum(m.cm1), 0) AS cm1
  FROM dim_user u LEFT JOIN (SELECT * FROM order_margin WHERE is_night AND since_launch) m USING (customer_id) GROUP BY ALL),
fee AS (
  SELECT city, count(*) * avg(n) FILTER (experiment_group = 'control') AS orders,
         count(*) * avg(cm1) FILTER (experiment_group = 'control') AS cm1
  FROM per_user GROUP BY 1),
fixed AS (SELECT city, sum(store_cost) AS four_stores FROM store_nights GROUP BY 1),
grid AS (
  SELECT k AS kept_pct, f.*, CASE WHEN city IN ('Gurugram', 'Hyderabad') THEN k / 100.0 ELSE 1 END AS share,
         four_stores * CASE WHEN city IN ('Gurugram', 'Hyderabad') THEN 0.5 ELSE 1 END AS store_cost
  FROM fee f JOIN fixed USING (city) CROSS JOIN (SELECT unnest([70, 75, 80, 85, 90, 95, 100]) AS k))
SELECT kept_pct, city, orders * share AS orders, orders * (1 - share) AS lost_orders, store_cost, cm1 * share - store_cost AS profit
FROM grid ORDER BY 1, 2;

-- name: on_time_by_load
SELECT CASE WHEN s.orders <= 20 THEN '1-20' WHEN s.orders <= 30 THEN '21-30' WHEN s.orders <= 40 THEN '31-40'
            WHEN s.orders <= 50 THEN '41-50' ELSE '51+' END AS orders_per_store_night,
       count(*) AS orders, 100.0 * avg(m.on_time::INT) AS on_time_pct
FROM order_margin m JOIN store_nights s ON s.store_id = m.store_id AND s.order_date = m.order_date
WHERE m.is_night AND m.since_launch GROUP BY 1 ORDER BY 1;

-- name: store_mixing
WITH c AS (
  SELECT city, customer_id, count(*) AS n, count(DISTINCT store_id) AS stores
  FROM order_margin WHERE is_night AND since_launch GROUP BY 1, 2)
SELECT city, count(*) FILTER (n >= 4) AS customers_4plus_orders,
       100.0 * avg((stores >= 2)::INT) FILTER (n >= 4) AS used_2plus_stores_4plus_pct
FROM c GROUP BY 1 ORDER BY 1;
