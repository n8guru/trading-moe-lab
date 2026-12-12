"""H2 name cap: clip risky targets, sleeve remainder to BIL, not uninvested USD."""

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
from trading_moe_lab.frozen_specs import frozen_specs, h2_mapping
from trading_moe_lab.money import ONE, q_weight
from trading_moe_lab.spec import spec_from_mapping
from trading_moe_lab.store import Store
from trading_moe_lab.strategies import apply_name_caps_and_cash
from trading_moe_lab.universe import load_universe

from test_engine_invariants import fixtures


class H2NameCapTests(unittest.TestCase):
    def test_single_name_clipped_to_cap_remainder_in_bil(self) -> None:
        spec = spec_from_mapping(h2_mapping())
        out = apply_name_caps_and_cash({"QQQ": ONE}, spec)
        self.assertEqual(out["QQQ"], q_weight("0.55"))
        self.assertEqual(out["BIL"], q_weight("0.45"))

    def test_h2_warmup_holds_bil_from_2018_01_02(self) -> None:
        fx = fixtures()
        bars = load_barset(fx)
        uni = load_universe(fx / "universe.json")
        spec = frozen_specs()["H2"]
        day = date(2018, 1, 2)
        with tempfile.TemporaryDirectory() as td:
            store = Store(Path(td) / "h2.sqlite")
            result = run_engine(
                spec,
                bars,
                uni,
                store,
                run_id="h2-warmup",
                cost_multiple="1x",
                window=(day, date(2018, 1, 4)),
            )
            row = store.get_session(f"h2-warmup:{day.isoformat()}")
            store.close()
        self.assertIsNotNone(row)
        book = json.loads(row["result_json"])
        positions = {k: int(v) for k, v in book["positions"].items()}
        self.assertGreater(positions.get("BIL", 0), 0)
        bil_fills = [f for f in result.fills if f["symbol"] == "BIL" and f["session"] == "2018-01-02"]
        self.assertTrue(bil_fills)
        self.assertGreater(int(bil_fills[0]["qty"]), 0)
        rejected_bil = [r for r in result.rejected_orders if "name weight cap" in r]
        self.assertEqual(rejected_bil, [])


if __name__ == "__main__":
    unittest.main()
