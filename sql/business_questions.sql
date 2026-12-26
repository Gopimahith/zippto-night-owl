-- The 12 business questions. Run sql/cleaning.sql first. Each query is parsed by its "-- name:" line.

-- name: Q1
SELECT count(*) AS delivered_orders FROM orders;

-- name: Q2
SELECT rank() OVER (ORDER BY sum(gmv - refund_gmv) DESC) AS rnk, city, sum(gmv - refund_gmv) AS net_gmv
FROM orders WHERE since_launch GROUP BY city ORDER BY rnk;

-- name: Q3
SELECT 100.0 * count(*) FILTER (is_night) / count(*) AS night_share_pct FROM orders WHERE since_launch;

-- name: Q4
SELECT avg(gmv) FILTER (is_night) AS night, avg(gmv) FILTER (NOT is_night) AS day FROM orders WHERE since_launch;

-- name: Q5
SELECT 100.0 * avg(on_time::INT) FILTER (is_night) AS night, 100.0 * avg(on_time::INT) FILTER (NOT is_night) AS day
FROM orders WHERE since_launch;

-- name: Q6
SELECT (sum(cm1) FILTER (is_night) - (SELECT sum(store_cost) FROM store_nights)) / count(*) FILTER (is_night) AS night,
       avg(cm1) FILTER (NOT is_night) AS day
FROM order_margin WHERE since_launch;

-- name: Q7
SELECT o.city, (o.cm1 - s.store_cost) / o.n AS cm_per_night_order
FROM (SELECT city, sum(cm1) AS cm1, count(*) AS n FROM order_margin WHERE since_launch AND is_night GROUP BY city) o
JOIN (SELECT city, sum(store_cost) AS store_cost FROM store_nights GROUP BY city) s USING (city)
ORDER BY cm_per_night_order;

-- name: Q8
SELECT 100.0 * count(*) FILTER (n >= 2) / count(*) AS repeat_pct, count(*) FILTER (n >= 2) AS repeaters, count(*) AS night_customers
FROM (SELECT customer_id, count(*) AS n FROM orders WHERE since_launch AND is_night GROUP BY customer_id);

-- name: Q9
SELECT 100.0 * sum(refund_gmv) FILTER (is_night) / sum(gmv) FILTER (is_night) AS night,
       100.0 * sum(refund_gmv) FILTER (NOT is_night) / sum(gmv) FILTER (NOT is_night) AS day
FROM orders WHERE since_launch;

-- name: Q10
SELECT count(*) - count(DISTINCT order_id) AS duplicate_rows FROM raw_orders;

-- name: Q11
SELECT count(*) AS utc_rows FROM raw_orders WHERE created_at LIKE '%Z';

-- name: Q12
WITH n AS (SELECT customer_id, count(*) AS n FROM orders WHERE since_launch AND is_night GROUP BY customer_id),
     g AS (SELECT u.experiment_group, count(*) AS users, sum(coalesce(n.n, 0)) AS night_orders
           FROM dim_user u LEFT JOIN n USING (customer_id) GROUP BY 1)
SELECT f.night_orders / f.users AS free_delivery, c.night_orders / c.users AS control,
       100.0 * ((f.night_orders / f.users) / (c.night_orders / c.users) - 1) AS lift_pct
FROM g f JOIN g c ON f.experiment_group = 'free_delivery' AND c.experiment_group = 'control';
