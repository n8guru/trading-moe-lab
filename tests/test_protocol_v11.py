from __future__ import annotations

import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from trading_moe_lab.bars import load_barset
from trading_moe_lab.compare import compare_summaries
from trading_moe_lab.frozen_specs import h1_mapping
from trading_moe_lab.metrics import deflated_sharpe_prob, same_tape_fee_overlay
from trading_moe_lab.protocol_knobs import PROTOCOL_VERSION, RESEARCH_END, TWO_X_MODE, windows as protocol_windows
from trading_moe_lab.research import Proposal, ResearchContext
from trading_moe_lab.research.critique import CritiqueExpert
from trading_moe_lab.research.features import compute_features
from trading_moe_lab.research.orchestrator import Budget, Orchestrator
from trading_moe_lab.store import Store
from trading_moe_lab.universe import load_universe

from test_engine_invariants import fixtures


class OverlayTests(unittest.TestCase):
    def test_same_tape_is_monotone(self) -> None:
        nav = [("2018-01-02", "1000000.00"), ("2018-01-03", "1000100.00")]
        fills = [{"session": "2018-01-03", "qty": 10, "price": "100.0000"}]
        overlay = same_tape_fee_overlay(nav, fills, 10)
        self.assertEqual(overlay[0][1], "1000000.00000000")
        self.assertLess(float(overlay[1][1]), 1000100.00)


class DsrTests(unittest.TestCase):
    def test_zero_sharpe_one_trial_near_half(self) -> None:
        p = deflated_sharpe_prob(0.0, 500, 1)
        self.assertIsNotNone(p)
        self.assertGreater(p, 0.4)
        self.assertLess(p, 0.6)

    def test_more_trials_lowers_dsr(self) -> None:
        p1 = deflated_sharpe_prob(0.15, 60, 1)
        p10 = deflated_sharpe_prob(0.15, 60, 10)
        self.assertGreater(p1, p10)


class ResearchFenceTests(unittest.TestCase):
    def test_truncated_features_have_no_holdout(self) -> None:
        bars = load_barset(fixtures())
        cut = bars.truncated(date.fromisoformat(RESEARCH_END))
        self.assertLessEqual(cut.max_session(), date.fromisoformat(RESEARCH_END))
        feat = compute_features(cut, through=date.fromisoformat(RESEARCH_END))
        self.assertFalse(feat["holdout_peek"])
        self.assertEqual(feat["through"], RESEARCH_END)
        self.assertIsNotNone(feat.get("spy_12m_tr"))
        full = compute_features(bars, through=date.fromisoformat(RESEARCH_END))
        self.assertTrue(full["holdout_peek"])

    def test_orchestrator_uses_research_window_only(self) -> None:
        bars = load_barset(fixtures())
        uni = load_universe(fixtures() / "universe.json")
        with tempfile.TemporaryDirectory() as td:
            store = Store(Path(td) / "r.sqlite")
            report = Orchestrator(store, Budget(cycles=2)).run(bars, uni)
            store.close()
        self.assertEqual(report.research_end, RESEARCH_END)
        self.assertFalse(report.features["holdout_peek"])
        self.assertGreater(report.n_research_bars, 200)
        self.assertLess(report.n_research_bars, 1200)
        self.assertTrue(any("look-ahead" in r["title"] or "cheat" in r["title"].lower() for r in report.rejected))

    def test_critique_rejects_daily_h1_churn(self) -> None:
        bars = load_barset(fixtures())
        uni = load_universe(fixtures() / "universe.json")
        ctx = ResearchContext(
            bars=bars,
            universe=uni,
            allowlist=uni.allowlist(),
            cycle=0,
            prior_critiques=(),
            prior_proposals=(),
            family_quotas={"H1_DUAL_MOMENTUM": 8},
            family_used={},
        )
        draft = dict(h1_mapping())
        draft["rebalance"] = "DAILY"
        p = Proposal(
            expert_role="test",
            title="H1 daily churn",
            family="H1_DUAL_MOMENTUM",
            rationale="should be rejected",
            spec_draft=draft,
        )
        cs = CritiqueExpert().critique(ctx, [p])
        self.assertTrue(cs)
        self.assertFalse(cs[0].accept)
        self.assertTrue(any("daily rebalance" in i for i in cs[0].issues))


def _stub_summary(**overrides):
    stub = {
        "protocol_version": PROTOCOL_VERSION,
        "venue": "LOCAL_SIM",
        "float_policy_id": "decimal-v0-8dp-half-even",
        "digests_sha256": "abc",
        "initial_cash": "1000000.00",
        "return_semantic": "TOTAL_RETURN",
        "cost_model": {"two_x_mode": TWO_X_MODE},
        "windows": protocol_windows(),
        "runs": {
            k: {"metrics": {"cagr": "0.01", "max_drawdown": "0.1", "sharpe": "0.2",
                             "hit_rate": "0.5", "turnover_annualized": "1", "total_return": "0.05"}}
            for k in (
                "H1_1x", "H1_2x", "H2_1x", "H2_2x", "H3_1x", "H3_2x", "SPY_1x", "EW_1x", "CASH_1x"
            )
        },
        "outcomes": {"H1": "INCONCLUSIVE"},
    }
    stub.update(overrides)
    return stub


class CompareTests(unittest.TestCase):
    def test_self_compare_aligned(self) -> None:
        stub = _stub_summary()
        cmp = compare_summaries(stub, stub)
        self.assertTrue(cmp["aligned"])

    def test_digest_mismatch_flagged(self) -> None:
        a = _stub_summary(digests_sha256="aaa")
        b = _stub_summary(digests_sha256="bbb")
        cmp = compare_summaries(a, b)
        self.assertFalse(cmp["aligned"])
        self.assertTrue(any("digests_sha256" in i for i in cmp["knob_issues"]))

    def test_protocol_version_mismatch_flagged(self) -> None:
        a = _stub_summary()
        b = _stub_summary(protocol_version="1.0.0")
        cmp = compare_summaries(a, b)
        self.assertFalse(cmp["aligned"])
        self.assertTrue(any("protocol_version" in i for i in cmp["knob_issues"]))

    def test_missing_summary_keys_flagged(self) -> None:
        a = _stub_summary()
        b = _stub_summary()
        del b["windows"]
        cmp = compare_summaries(a, b)
        self.assertFalse(cmp["aligned"])
        self.assertTrue(any("missing summary keys" in i for i in cmp["knob_issues"]))


if __name__ == "__main__":
    unittest.main()
