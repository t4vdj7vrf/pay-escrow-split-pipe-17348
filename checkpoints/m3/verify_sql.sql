-- SPDX-License-Identifier: MIT
-- M3 SQL invariant check: verifies 3,600 splits, 3,600 reserve holds, and 0 cent drift rows.
SELECT
  (SELECT COUNT(*) FROM split_ledger) AS split_count,
  (SELECT COUNT(*) FROM reserve_holds) AS hold_count,
  (SELECT COUNT(*) FROM split_ledger
   WHERE platform_fee_cents + affiliate_fee_cents + reserve_hold_cents + submerchant_net_cents != gross_cents) AS drift_rows;
