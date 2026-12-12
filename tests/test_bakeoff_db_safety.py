"""Bake-off must not wipe a workspace DB before fixtures validate."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from trading_moe_lab.bakeoff import run_bakeoff
from trading_moe_lab.errors import ConfigError, DataFault
from trading_moe_lab.store import Store, db_is_bakeoff_owned

from test_engine_invariants import fixtures


class BakeoffDbSafetyTests(unittest.TestCase):
    def _workspace_db(self, path: Path) -> None:
        store = Store(path)
        store.register_trial(
            trial_id="keep-me",
            spec_hash="abc",
            spec_json="{}",
            family="H1_DUAL_MOMENTUM",
            status="REGISTERED",
            split="research",
            source="run-sim",
        )
        store.consume_holdout("H1_DUAL_MOMENTUM", "2022-01-03", "2023-12-29", "keep-me")
        store.close()

    def test_missing_fixtures_do_not_delete_existing_db(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            db = td / "lab.sqlite"
            self._workspace_db(db)
            with self.assertRaises(DataFault):
                run_bakeoff(fixtures_dir=td / "missing-fx", out_dir=td / "out", db_path=db)
            store = Store(db)
            ids = [t.trial_id for t in store.list_trials()]
            store.close()
            self.assertIn("keep-me", ids)
            self.assertFalse(db_is_bakeoff_owned(db))

    def test_explicit_db_refused_without_replace_flag(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            db = td / "lab.sqlite"
            self._workspace_db(db)
            with self.assertRaises(ConfigError):
                run_bakeoff(fixtures_dir=fixtures(), out_dir=td / "out", db_path=db)
            store = Store(db)
            ids = [t.trial_id for t in store.list_trials()]
            store.close()
            self.assertIn("keep-me", ids)

    def test_replace_flag_refused_when_not_bakeoff_owned(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            db = td / "lab.sqlite"
            self._workspace_db(db)
            with self.assertRaises(ConfigError) as ctx:
                run_bakeoff(fixtures_dir=fixtures(), out_dir=td / "out", db_path=db, replace_db=True)
            self.assertIn("not a bake-off-owned", str(ctx.exception))
            store = Store(db)
            ids = [t.trial_id for t in store.list_trials()]
            store.close()
            self.assertIn("keep-me", ids)

    def test_replace_flag_rewrites_bakeoff_owned_db(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            out = td / "out"
            first = run_bakeoff(fixtures_dir=fixtures(), out_dir=out)
            db = out / "bakeoff.sqlite"
            self.assertTrue(db_is_bakeoff_owned(db))
            self.assertIn("H1_1x", first["runs"])
            second = run_bakeoff(fixtures_dir=fixtures(), out_dir=out, db_path=db, replace_db=True)
            self.assertIn("H1_1x", second["runs"])
            self.assertTrue(db_is_bakeoff_owned(db))

    def test_hash_in_filename_does_not_inherit_prefix_marker(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            owned = td / "lab.sqlite"
            store = Store(owned)
            store.mark_bakeoff_owned()
            store.close()
            self.assertTrue(db_is_bakeoff_owned(owned))
            other = td / "lab.sqlite#archive"
            self._workspace_db(other)
            self.assertFalse(db_is_bakeoff_owned(other))
            with self.assertRaises(ConfigError):
                run_bakeoff(fixtures_dir=fixtures(), out_dir=td / "out", db_path=other, replace_db=True)
            store2 = Store(other)
            ids = [t.trial_id for t in store2.list_trials()]
            store2.close()
            self.assertIn("keep-me", ids)
            self.assertTrue(other.exists())


if __name__ == "__main__":
    unittest.main()
