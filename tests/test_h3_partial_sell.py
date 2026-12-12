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


def _open_gross(book: dict, bars, session: date):
    positions = {k: int(v) for k, v in book["positions"].items()}
    equity = D(0)
    for sym, qty in positions.items():
        if not qty:
            continue
        bar = bars.bar_on(sym, session)
        if bar is None:
            continue
        equity += D(qty) * D(bar.open)
    nav = equity + D(book["cash"]["total"])
    if nav <= 0:
        return D(0)
    return equity / nav


class H3PartialSellGrossTests(unittest.TestCase):
    def test_h3_partial_sell_days_gross_at_or_under_cap(self) -> None:
        raw = h3_mapping()
        risk = dict(raw["risk"])
        risk["max_gross_exposure"] = "0.60"
        raw["risk"] = risk
        spec = spec_from_mapping(raw)
        fx = fixtures()
        bars = load_barset(fx)
        uni = load_universe(fx / "universe.json")
        start, end = date(2018, 1, 2), date(2018, 3, 29)
        with tempfile.TemporaryDirectory() as td:
            store = Store(Path(td) / "h3.sqlite")
            result = run_engine(
                spec,
                bars,
                uni,
                store,
                run_id="h3-cap60",
                cost_multiple="1x",
                window=(start, end),
            )
            rows = store._cx.execute(
                "SELECT session_id, result_json FROM sessions WHERE run_id=?",
                ("h3-cap60",),
            ).fetchall()
            store.close()
        self.assertGreater(len(rows), 20)
        fill_sessions = {f["session"] for f in result.fills}
        self.assertIn("2018-02-20", fill_sessions)
        self.assertIn("2018-03-27", fill_sessions)
        checked = 0
        for row in rows:
            session_iso = row["session_id"].split(":", 1)[1]
            if session_iso not in fill_sessions:
                continue
            session = date.fromisoformat(session_iso)
            book = json.loads(row["result_json"])
            gross = _open_gross(book, bars, session)
            self.assertLessEqual(float(gross), 0.60 + 1e-9, msg=session_iso)
            checked += 1
        self.assertGreaterEqual(checked, 2)


if __name__ == "__main__":
    unittest.main()
