# SPDX-License-Identifier: MIT
"""Reusable SQL and accounting conservation assertions for pay_escrow_split_pipe_17348 tests."""

from __future__ import annotations

from decimal import Decimal
from typing import Any


def assert_all_splits_exact_and_within_one_cent(conn: Any, expected_count: int = 3600) -> None:
    """Verify 0 cent drift across all split_ledger rows and <1c distance from exact share."""
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM split_ledger")
    assert int(cur.fetchone()[0]) == expected_count
    cur.execute("SELECT COUNT(*) FROM reserve_holds")
    assert int(cur.fetchone()[0]) == expected_count
    cur.execute(
        "SELECT COUNT(*) FROM split_ledger "
        "WHERE platform_fee_cents + affiliate_fee_cents + reserve_hold_cents "
        "+ submerchant_net_cents != gross_cents"
    )
    assert int(cur.fetchone()[0]) == 0

    cur.execute(
        "SELECT s.gross_cents, s.platform_fee_cents, s.affiliate_fee_cents, "
        "s.reserve_hold_cents, s.submerchant_net_cents, m.platform_fee_bps, "
        "m.affiliate_fee_bps, m.reserve_bps, o.has_affiliate "
        "FROM split_ledger s "
        "JOIN sub_merchants m USING (merchant_id) "
        "JOIN staged_orders o USING (event_id, window_id)"
    )
    rows = cur.fetchall()
    cur.close()
    assert len(rows) == expected_count
    for g, pf, af, rh, sn, pb, ab, rb, has_aff in rows:
        eff_ab = int(ab) if bool(has_aff) else 0
        sb = 10_000 - int(pb) - eff_ab - int(rb)
        for paid, bps in ((pf, int(pb)), (af, eff_ab), (rh, int(rb)), (sn, sb)):
            exact = (Decimal(int(g)) * Decimal(bps)) / Decimal(10_000)
            assert abs(Decimal(int(paid)) - exact) < Decimal(1)


def assert_clawback_waterfall_and_fifo(conn: Any, expected_refunds: int = 280) -> None:
    """Verify all 4 clawback tiers, FIFO drain ordering, vestings, and 0 negative payouts."""
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM clawback_ledger")
    assert int(cur.fetchone()[0]) == expected_refunds
    cur.execute(
        "SELECT COUNT(*) FROM clawback_ledger "
        "WHERE from_order_reserve_cents + from_merchant_reserve_cents "
        "+ from_payout_offset_cents + carry_forward_deficit_cents != refund_cents"
    )
    assert int(cur.fetchone()[0]) == 0

    cur.execute(
        "SELECT SUM(from_order_reserve_cents), SUM(from_merchant_reserve_cents), "
        "SUM(from_payout_offset_cents), SUM(carry_forward_deficit_cents) FROM clawback_ledger"
    )
    t1, t2, t3, t4 = (int(v) for v in cur.fetchone())
    assert t1 > 0 and t2 > 0 and t3 > 0 and t4 > 0

    cur.execute("SELECT MIN(net_payout_cents) FROM merchant_payouts")
    assert int(cur.fetchone()[0]) >= 0
    cur.execute("SELECT COALESCE(SUM(repaid_cents), 0) FROM deficit_repayments")
    assert int(cur.fetchone()[0]) > 0
    cur.execute("SELECT COUNT(*) FROM reserve_vestings")
    assert int(cur.fetchone()[0]) > 0

    # Tier 2 FIFO invariant: no later non-Tier-1 hold drained while an earlier hold is untouched.
    cur.execute(
        "SELECT COUNT(*) FROM reserve_holds d "
        "JOIN reserve_holds u ON u.merchant_id = d.merchant_id "
        "WHERE d.remaining_cents < d.original_hold_cents "
        "AND d.order_id NOT IN (SELECT order_id FROM clawback_ledger) "
        "AND u.status = 'UNVESTED' AND u.remaining_cents = u.original_hold_cents "
        "AND (d.vest_at > u.vest_at OR (d.vest_at = u.vest_at AND d.hold_id > u.hold_id))"
    )
    assert int(cur.fetchone()[0]) == 0, "Tier 2 merchant reserve drain violated FIFO"
    cur.close()


def assert_per_merchant_conservation(conn: Any) -> None:
    """Verify exact cent conservation across all sub-merchants."""
    cur = conn.cursor()
    cur.execute(
        "SELECT m.merchant_id, "
        "COALESCE((SELECT SUM(submerchant_net_cents) "
        "  FROM split_ledger WHERE merchant_id = m.merchant_id), 0), "
        "COALESCE((SELECT SUM(reserve_hold_cents) "
        "  FROM split_ledger WHERE merchant_id = m.merchant_id), 0), "
        "COALESCE((SELECT SUM(refund_cents) "
        "  FROM clawback_ledger WHERE merchant_id = m.merchant_id), 0), "
        "COALESCE((SELECT SUM(net_payout_cents) "
        "  FROM merchant_payouts WHERE merchant_id = m.merchant_id), 0), "
        "COALESCE((SELECT SUM(remaining_cents) "
        "  FROM reserve_holds WHERE merchant_id = m.merchant_id AND status = 'UNVESTED'), 0), "
        "COALESCE((SELECT open_deficit_cents "
        "  FROM merchant_deficits WHERE merchant_id = m.merchant_id), 0) "
        "FROM sub_merchants m ORDER BY m.merchant_id ASC"
    )
    for mid, net_s, res_orig, ref_s, pay_s, unvest_rem, open_def in cur.fetchall():
        lhs = int(net_s) + int(res_orig) - int(ref_s)
        rhs = int(pay_s) + int(unvest_rem) - int(open_def)
        assert lhs == rhs, f"Conservation drift for {mid}: lhs={lhs} rhs={rhs}"
    cur.close()
