"""H3 partial sells must not let subsequent buys breach max_gross_exposure."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from trading_moe_lab.bars import load_barset
from trading_moe_lab.engine import run_engine
from trading_moe_lab.frozen_specs import h3_mapping
from trading_moe_lab.money import D
from trading_moe_lab.spec import spec_from_mapping
from trading_moe_lab.store import Store
from trading_moe_lab.universe import load_universe

from test_engine_invariants import fixtures


class H3PartialSellGrossTests(unittest.TestCase):
    def test_h3_2018_03_27_gross_at_or_under_cap(self) -> None:
        raw = h3_mapping()
        risk = dict(raw["risk"])
        risk["max_gross_exposure"] = "0.60"
        raw["risk"] = risk
        spec = spec_from_mapping(raw)
        fx = fixtures()
        bars = load_barset(fx)
        uni = load_universe(fx / "universe.json")
        session = date(2018, 3, 27)
        with tempfile.TemporaryDirectory() as td:
            store = Store(Path(td) / "h3.sqlite")
            result = run_engine(
                spec,
                bars,
                uni,
                store,
                run_id="h3-cap60",
                cost_multiple="1x",
                window=(date(2018, 1, 2), date(2018, 3, 29)),
            )
            row = store.get_session(f"h3-cap60:{session.isoformat()}")
            store.close()
        self.assertIsNotNone(row)
        book = json.loads(row["result_json"])
        positions = {k: int(v) for k, v in book["positions"].items()}
        opens = {}
        for sym in set(positions) | set(spec.universe):
            bar = bars.bar_on(sym, session)
            if bar is not None:
                opens[sym] = bar.open
        equity = D(0)
        for sym, qty in positions.items():
            if qty and sym in opens:
                equity += D(qty) * D(opens[sym])
        nav_open = D(book["nav_open"])
        self.assertGreater(nav_open, 0)
        gross = equity / nav_open
        self.assertLessEqual(float(gross), 0.60 + 1e-9)
        self.assertTrue(any(f["session"] == session.isoformat() for f in result.fills))


if __name__ == "__main__":
    unittest.main()
