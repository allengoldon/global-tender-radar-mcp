"""Unit tests for micro-USD PPE billing ledger and infinite-budget safety."""

from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

_PROJECT_ROOT = str(Path(__file__).resolve().parent.parent)
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

from src.billing import (
    BillingLedger,
    EVENT_ACTOR_START,
    EVENT_NOTICE_ENRICHED,
    EVENT_SOURCE_QUERY,
    normalize_budget_micro_usd,
)
from src.models import RadarConfig


class TestBillingLedger(unittest.TestCase):
    def test_infinite_and_nan_budgets_never_overflow(self) -> None:
        self.assertIsNone(normalize_budget_micro_usd(None))
        self.assertIsNone(normalize_budget_micro_usd(float("inf")))
        self.assertIsNone(normalize_budget_micro_usd(float("-inf")))
        self.assertIsNone(normalize_budget_micro_usd(float("nan")))

        ledger = BillingLedger(max_budget_usd=float("inf"))
        self.assertTrue(ledger.is_unlimited)
        self.assertIsNone(ledger.remaining_micro_usd())
        self.assertTrue(ledger.charge(EVENT_ACTOR_START, 1))
        self.assertTrue(ledger.charge(EVENT_SOURCE_QUERY, 4))
        self.assertTrue(ledger.charge(EVENT_NOTICE_ENRICHED, 20))
        self.assertFalse(ledger.budget_stopped)
        # 5000 + 40000 + 60000 = 105000 micro-USD = $0.105
        self.assertEqual(ledger.total_micro_usd, 105_000)
        self.assertEqual(ledger.total_usd, 0.105)

    def test_finite_budget_soft_stop_exact_micro_usd(self) -> None:
        callbacks = []
        # Budget: $0.020 -> allows start ($0.005) + 1 query ($0.010) + 1 notice ($0.003) = $0.018
        # Second notice ($0.003) would bring total to $0.021 > $0.020 -> soft stop!
        ledger = BillingLedger(
            max_budget_usd=0.02,
            charge_callback=lambda ev, cnt: callbacks.append((ev, cnt)),
        )
        self.assertFalse(ledger.is_unlimited)
        self.assertEqual(ledger.budget_micro_usd, 20_000)
        self.assertTrue(ledger.charge(EVENT_ACTOR_START, 1))
        self.assertTrue(ledger.charge(EVENT_SOURCE_QUERY, 1))
        self.assertTrue(ledger.charge(EVENT_NOTICE_ENRICHED, 1))
        self.assertEqual(ledger.remaining_micro_usd(), 2_000)
        self.assertFalse(ledger.can_afford(EVENT_NOTICE_ENRICHED, 1))
        self.assertFalse(ledger.charge(EVENT_NOTICE_ENRICHED, 1))
        self.assertTrue(ledger.budget_stopped)
        self.assertEqual(ledger.total_micro_usd, 18_000)
        self.assertEqual(ledger.total_usd, 0.018)
        self.assertEqual(
            callbacks,
            [
                (EVENT_ACTOR_START, 1),
                (EVENT_SOURCE_QUERY, 1),
                (EVENT_NOTICE_ENRICHED, 1),
            ],
        )

    def test_negative_budget_and_unknown_event_rejected(self) -> None:
        with self.assertRaises(ValueError):
            BillingLedger(max_budget_usd=-1.0)

        ledger = BillingLedger()
        with self.assertRaises(ValueError):
            ledger.charge("nonexistent-event", 1)

    def test_config_handles_apify_inf_env_budget(self) -> None:
        cfg_inf = RadarConfig.from_input({}, env_max_charge_usd="inf")
        self.assertIsNone(cfg_inf.max_budget_usd)

        cfg_infinity = RadarConfig.from_input({}, env_max_charge_usd="Infinity")
        self.assertIsNone(cfg_infinity.max_budget_usd)

        cfg_capped = RadarConfig.from_input(
            {"maxBudgetCents": 25}, env_max_charge_usd="0.15"
        )
        self.assertEqual(cfg_capped.max_budget_usd, 0.15)

        cfg_cents_only = RadarConfig.from_input(
            {"maxBudgetCents": 25}, env_max_charge_usd=str(math.inf)
        )
        self.assertEqual(cfg_cents_only.max_budget_usd, 0.25)


if __name__ == "__main__":
    unittest.main()
