-- SPDX-License-Identifier: MIT
-- M2 SQL invariant check: verifies extract DLQ conservation and completed watermarks.
SELECT
  (SELECT COUNT(*) FROM raw_escrow_events) AS input_rows,
  (SELECT COUNT(*) FROM staged_orders) AS valid_rows,
  (SELECT COUNT(*) FROM split_dlq) AS dlq_rows,
  (SELECT COUNT(*) FROM batch_watermarks WHERE stage_name = 'extract' AND status = 'COMPLETED') AS done_wm;
