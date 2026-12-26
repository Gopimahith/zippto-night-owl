-- Experiment readout. Run sql/cleaning.sql first. The unit is always the ASSIGNED USER, including users with no orders.

-- name: user_level
SELECT u.customer_id, u.city, u.experiment_group, u.signup_date,
       count(m.customer_id) FILTER (NOT m.since_launch) AS pre_orders,
       coalesce(sum(m.gmv) FILTER (NOT m.since_launch), 0) AS pre_gmv,
       count(m.customer_id) FILTER (m.since_launch AND m.is_night) AS night_orders,
       count(m.customer_id) FILTER (m.since_launch AND NOT m.is_night) AS day_orders,
       coalesce(sum(m.cm1) FILTER (m.since_launch AND m.is_night), 0) AS night_cm1,
       coalesce(sum(m.cm1) FILTER (m.since_launch AND NOT m.is_night), 0) AS day_cm1
FROM dim_user u LEFT JOIN order_margin m USING (customer_id) GROUP BY ALL ORDER BY 1;

-- name: assignment
SELECT experiment_group, city, count(*) AS users FROM dim_user GROUP BY 1, 2 ORDER BY 1, 2;

-- name: weekly
SELECT m.week, u.experiment_group, count(*) AS night_orders, any_value(t.users) AS users, count(*) / any_value(t.users) AS night_orders_per_user
FROM order_margin m JOIN dim_user u USING (customer_id)
JOIN (SELECT experiment_group, count(*) AS users FROM dim_user GROUP BY 1) t ON t.experiment_group = u.experiment_group
WHERE m.since_launch AND m.is_night GROUP BY 1, 2 ORDER BY 1, 2;

-- name: summary
WITH x AS (SELECT u.experiment_group, u.customer_id, count(m.customer_id) FILTER (m.is_night) AS n,
                  coalesce(sum(m.cm1) FILTER (m.is_night), 0) AS night_cm1, coalesce(sum(m.cm1), 0) AS total_cm1,
                  count(m.customer_id) FILTER (NOT m.is_night) AS day_n
           FROM dim_user u LEFT JOIN (SELECT * FROM order_margin WHERE since_launch) m USING (customer_id) GROUP BY 1, 2)
SELECT experiment_group, count(*) AS users, avg((n > 0)::INT) AS conversion, avg((n >= 2)::INT) AS repeat_2plus,
       avg(n) AS night_orders_per_user, avg(day_n) AS day_orders_per_user, avg(night_cm1) AS night_cm1_per_user, avg(total_cm1) AS total_cm1_per_user
FROM x GROUP BY 1 ORDER BY 1;
