-- SPDX-License-Identifier: MIT
-- M1 SQL invariant check: verifies seeded dataset cardinalities for seed=417348.
SELECT
  (SELECT COUNT(*) FROM sub_merchants) AS merchant_count,
  (SELECT COUNT(*) FROM raw_escrow_events) AS raw_event_count,
  (SELECT COUNT(*) FROM raw_refund_events) AS raw_refund_count;
