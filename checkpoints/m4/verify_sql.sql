-- SPDX-License-Identifier: MIT
-- M4 SQL invariant check: 280 clawbacks, 4 closed sealed batches, 0 negative payouts.
SELECT
  (SELECT COUNT(*) FROM clawback_ledger) AS clawback_count,
  (SELECT COUNT(*) FROM payout_batches WHERE status = 'CLOSED' AND length(batch_sha256) = 64) AS sealed_batches,
  (SELECT COUNT(*) FROM merchant_payouts WHERE net_payout_cents < 0) AS negative_payouts;
