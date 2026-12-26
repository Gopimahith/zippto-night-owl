# Data

The dataset is not committed. `python -m src.pipeline` downloads the official v1.1 zip into `data/raw/` if the files are missing. To add it by hand, unzip it there.

- `raw/`: the original files. The code only reads them.
- `processed/`: written by the pipeline.

## Raw files

| File | Rows | One row is | Key | Used for |
|---|---|---|---|---|
| `orders.csv` | 340,249 | an order event, including refunds, cancellations, tests and duplicates | `order_id`, not unique | everything |
| `customers.csv` | 42,000 | a customer | `customer_id` | tenure, city |
| `stores.csv` | 28 | a store; 16 have `night_enabled` | `store_id` | night store cost |
| `riders.csv` | 240 | a rider | `rider_id` | checking links only |
| `experiment_assignment.csv` | 42,000 | a customer's group | `customer_id` | experiment denominators |
| `cost_rider_by_hour.csv` | 24 | rider cost for an hour (IST) | `hour` | margin |
| `cost_sheet.json` | n/a | margin rate, packaging, night store cost | n/a | margin |

## `orders.csv` columns that need care

| Column | What to know |
|---|---|
| `created_at` | IST for app orders. UTC, ending in `Z`, for all 102,224 `legacy_pos` rows. |
| `order_id` | 3,702 repeats. Refund rows are the parent id plus `-R`. |
| `status` | `DELIVERED`, `CANCELLED` or `REFUNDED`. |
| `gmv` | Negative on refund rows. |
| `city` | 13 spellings of 4 cities. |
| `delivered_minutes` | Blank on cancelled and refund rows only. |
| `promised_minutes` | 15 at night, 10 by day. |
| `promo_code` | Blank means no promo. |
| `is_test` | 917 raw rows, all from customer `C_TEST_QA`. |

## Processed files

| File | One row is |
|---|---|
| `orders_staging.parquet` | a raw row, typed and flagged, with nothing removed |
| `orders_clean.parquet` | a delivered order, with refunds and margin attached (316,981) |
| `store_nights.parquet` | a night store on a night since launch (16 x 56 = 896) |

## What the data does not contain

- App opens, visits or who saw the offer, so conversion per visitor cannot be measured. Here "conversion" is the share of assigned customers with at least one night order.
- Any period after free delivery ended, so habit after withdrawal cannot be observed.
- Daytime store cost, marketing cost, or what a refund costs Zippto.
