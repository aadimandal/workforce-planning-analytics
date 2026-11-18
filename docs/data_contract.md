# Canonical Planning Data Contract

This project keeps source-system adapters separate from forecasting and scheduling. An adapter may understand an export from a booking, point-of-sale, HR, or scheduling system; every downstream module reads only the canonical tables below.

## `demand.csv` (required)

One row per `location_id` and open planning bucket.

| Column | Type | Rule |
| --- | --- | --- |
| `location_id` | string | Stable business/location identifier. |
| `bucket_start` | local timestamp | Start of the bucket; aligned to the configured bucket size. |
| `demand_units` | non-negative number | Demand measure selected by the business, such as active registrations or orders. |

A zero means no qualifying demand was observed in a bucket known to be open. It never means the business was closed.

## `operating_calendar.csv` (required)

One row per `location_id` and planning bucket.

| Column | Type | Rule |
| --- | --- | --- |
| `location_id` | string | Matches `demand.csv`. |
| `bucket_start` | local timestamp | Matches `demand.csv`. |
| `is_open` | integer | `1` when the business is scheduled to operate; `0` otherwise. |

Use the business's local wall-clock time in every input timestamp. The current reference implementation does not convert UTC or timestamps from another time zone; reviewers should confirm that operating hours use the same local time.

## Optional `workers.csv`

| Column | Meaning |
| --- | --- |
| `worker_id` | Stable internal worker identifier. |
| `eligible_role_id` | Role the worker can fill. |
| `available_start` / `available_end` | Local availability window. |

Worker availability is optional. Without it, an optimizer may create a role-level staffing requirement plan but must not present it as an employee roster.

## Source-mapping requirements

The source adapter must document the source field used for each canonical field and must explicitly define:

- included attendance/status values;
- included and excluded activity/event types;
- location mapping;
- the meaning of one demand unit;
- configured paid pre-shift and post-shift buffers, which add labor time but do not increase demand coverage;
- known missing data, duplicate records, and partial periods.

The adapter must fail or flag invalid timestamps, duplicate canonical keys, negative demand, and demand outside the confirmed operating calendar. It must not silently discard those records.
