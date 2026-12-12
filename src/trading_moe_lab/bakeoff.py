"""Bake-off runner: LOCAL_SIM H1/H2/H3 + benchmarks on frozen fixtures."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from trading_moe_lab import __version__
from trading_moe_lab.bars import load_barset
from trading_moe_lab.charts import write_png, write_svg
from trading_moe_lab.engine import run_engine
from trading_moe_lab.frozen_specs import frozen_specs, write_frozen_specs
from trading_moe_lab.hashes import sha256_file, sha256_json
from trading_moe_lab.metrics import (
    deflated_sharpe_prob,
    metrics_bundle,
    same_tape_fee_overlay,
    windowed_metrics,
)
from trading_moe_lab.errors import ConfigError, DataFault
from trading_moe_lab.money import FLOAT_POLICY_ID
from trading_moe_lab.paths import default_fixtures, repo_root
from trading_moe_lab.protocol_knobs import (
    BPS_1X,
    BPS_2X,
    EVAL_END,
    EVAL_START,
    HOLDOUT_END,
    HOLDOUT_START,
    INITIAL_CASH,
    PRE_REGISTERED_FAMILIES,
    PROTOCOL_VERSION,
    RESEARCH_END,
    RESEARCH_START,
    TWO_X_MODE,
    cost_block,
    windows as protocol_windows,
)
from trading_moe_lab.store import Store, db_is_bakeoff_owned
from trading_moe_lab.universe import load_universe


def _unlink_sqlite(path: Path) -> None:
    path.unlink()
    for suffix in ("-wal", "-shm"):
        side = Path(str(path) + suffix)
        if side.exists():
            side.unlink()


def _prepare_bakeoff_db(db_path: Path, *, explicit: bool, replace_db: bool) -> None:
    """Replace an existing SQLite file only after the caller has validated fixtures.

    Default bake-off DBs under out_dir may be replaced when they carry the
    bake-off owner marker. An explicitly supplied path is refused unless
    ``replace_db`` is set AND the file is bake-off-owned.
    """
    if not db_path.exists():
        return
    owned = db_is_bakeoff_owned(db_path)
    if explicit:
        if not replace_db:
            raise ConfigError(
                f"refusing to replace existing --db {db_path}: pass --replace-db "
                "only for a bake-off-owned database"
            )
        if not owned:
            raise ConfigError(
                f"refusing to replace {db_path}: not a bake-off-owned database "
                "(missing bakeoff_owner marker). Workspace simulations, trials, "
                "and holdout leases are left intact."
            )
        _unlink_sqlite(db_path)
        return
    if not owned:
        raise ConfigError(
            f"refusing to replace default bake-off DB {db_path}: it is not "
            "bake-off-owned. Move it aside, or pass --db PATH --replace-db for "
            "a verified bake-off-owned file."
        )
    _unlink_sqlite(db_path)


def _float_nav(nav: list[tuple[str, str]]) -> list[tuple[str, float]]:
    return [(d, float(v)) for d, v in nav]


def run_bakeoff(
    fixtures_dir: Path | None = None,
    out_dir: Path | None = None,
    db_path: Path | None = None,
    replace_db: bool = False,
) -> dict[str, Any]:
    root = repo_root()
    fixtures_dir = Path(fixtures_dir or default_fixtures())
    out_dir = Path(out_dir or (root / "bakeoff" / "results"))
    explicit_db = db_path is not None
    db_path = Path(db_path) if explicit_db else (out_dir / "bakeoff.sqlite")

    # Validate fixtures/inputs BEFORE touching any database.
    if not fixtures_dir.is_dir():
        raise DataFault(f"fixtures dir missing: {fixtures_dir}")
    bars = load_barset(fixtures_dir, verify_digests=True)
    universe = load_universe(fixtures_dir / "universe.json")
    write_frozen_specs(fixtures_dir / "specs")

    out_dir.mkdir(parents=True, exist_ok=True)
    _prepare_bakeoff_db(db_path, explicit=explicit_db, replace_db=replace_db)
    store = Store(db_path)
    store.mark_bakeoff_owned()
    specs = frozen_specs()

    runs: dict[str, Any] = {}
    nav_chart: dict[str, list[tuple[str, float]]] = {}

    for label, spec in specs.items():
        run_id = f"bakeoff-{label}-1x"
        result = run_engine(spec, bars, universe, store, run_id=run_id, cost_multiple="1x")
        mets = metrics_bundle(result.nav, result.fills, bars)
        win = {
            "eval": mets,
            "research": windowed_metrics(result.nav, result.fills, bars, RESEARCH_START, RESEARCH_END),
            "holdout": windowed_metrics(result.nav, result.fills, bars, HOLDOUT_START, HOLDOUT_END),
        }
        key = f"{label}_1x"
        runs[key] = {
            "label": label,
            "spec_id": spec.spec_id,
            "spec_hash": spec.spec_hash(),
            "family": spec.family,
            "cost_multiple": "1x",
            "cost_bps": spec.cost_bps("1x"),
            "adverse_bps": spec.cost.adverse_bps,
            "two_x_mode": None,
            "metrics": mets,
            "windows": win,
            "final_nav": result.final_nav,
            "initial_cash": result.initial_cash,
            "n_sessions": result.n_sessions,
            "n_orders": len(result.orders),
            "n_fills": len(result.fills),
            "kill": result.kill,
            "run_id": run_id,
        }
        nav_chart[label] = _float_nav(result.nav)
        store.register_trial(
            trial_id=run_id,
            spec_hash=spec.spec_hash(),
            spec_json=spec.canonical_json(),
            family=spec.family,
            status="REGISTERED",
            split="bakeoff_eval",
            source="run_bakeoff",
            notes="pre-registered bake-off 1x",
            metrics=mets,
        )
        overlay_nav = same_tape_fee_overlay(result.nav, result.fills, BPS_2X - BPS_1X)
        overlay_mets = metrics_bundle(overlay_nav, result.fills, bars)
        overlay_win = {
            "eval": overlay_mets,
            "research": windowed_metrics(overlay_nav, result.fills, bars, RESEARCH_START, RESEARCH_END),
            "holdout": windowed_metrics(overlay_nav, result.fills, bars, HOLDOUT_START, HOLDOUT_END),
        }
        key2 = f"{label}_2x"
        runs[key2] = {
            "label": label,
            "spec_id": spec.spec_id,
            "spec_hash": spec.spec_hash(),
            "family": spec.family,
            "cost_multiple": "2x",
            "cost_bps": spec.cost_bps("2x"),
            "adverse_bps": spec.cost.adverse_bps,
            "two_x_mode": TWO_X_MODE,
            "metrics": overlay_mets,
            "windows": overlay_win,
            "final_nav": overlay_nav[-1][1] if overlay_nav else result.final_nav,
            "initial_cash": result.initial_cash,
            "n_sessions": len(overlay_nav),
            "n_orders": len(result.orders),
            "n_fills": len(result.fills),
            "kill": result.kill,
            "run_id": f"bakeoff-{label}-2x-overlay",
        }
        store.register_trial(
            trial_id=f"bakeoff-{label}-2x-overlay",
            spec_hash=spec.spec_hash(),
            spec_json=spec.canonical_json(),
            family=spec.family,
            status="REGISTERED",
            split="bakeoff_eval",
            source="run_bakeoff",
            notes="pre-registered bake-off 2x same-tape overlay",
            metrics=overlay_mets,
        )

    # Honest default outcomes for frozen families (science, not marketing).
    def _outcome(label: str) -> str:
        row_1 = runs[f"{label}_1x"]["metrics"]["display_float64"]
        row_2 = runs[f"{label}_2x"]["metrics"]["display_float64"]
        c1 = row_1.get("cagr")
        c2 = row_2.get("cagr")
        if label == "H3":
            return "INCONCLUSIVE"
        if c1 is None or c2 is None:
            return "INCONCLUSIVE"
        if c2 < -0.5:
            return "FAIL"
        if label in {"H1", "H2"}:
            if c1 > 0 and c2 > -0.05:
                return "SURVIVES_COSTS"
            return "INCONCLUSIVE"
        return "BENCHMARK"

    outcomes = {lab: _outcome(lab) for lab in ("H1", "H2", "H3")}

    def _cagr_gap(label: str, bench: str) -> float | None:
        a = runs[f"{label}_1x"]["metrics"]["display_float64"].get("cagr")
        b = runs[f"{bench}_1x"]["metrics"]["display_float64"].get("cagr")
        if a is None or b is None:
            return None
        return float(a) - float(b)

    versus = {
        lab: {
            "cagr_minus_spy": _cagr_gap(lab, "SPY"),
            "cagr_minus_ew": _cagr_gap(lab, "EW"),
            "cagr_minus_cash": _cagr_gap(lab, "CASH"),
        }
        for lab in ("H1", "H2", "H3")
    }
    dsr = {}
    for key, row in runs.items():
        sh = row["metrics"]["display_float64"].get("sharpe")
        n_obs = int(row["metrics"].get("n_obs") or 0)
        prob = deflated_sharpe_prob(sh, n_obs, PRE_REGISTERED_FAMILIES)
        dsr[key] = None if prob is None else round(prob, 8)

    write_svg(out_dir / "equity_curve.svg", nav_chart, "LOCAL_SIM NAV (1x costs) — fixture v0")
    write_png(out_dir / "equity_curve.png", nav_chart, "LOCAL_SIM NAV (1x costs)")

    summary = {
        "lab": "trading-moe-lab",
        "protocol_version": PROTOCOL_VERSION,
        "version": __version__,
        "venue": "LOCAL_SIM",
        "claim": (
            "Reproducible competitor artifact. This file is not a claim that the lab beats "
            "autonomous-trading-desk / ATD. Humans paste ATD summary.json into COMPARE.md "
            "or run `python3 tmoe compare --ours ... --theirs ...`."
        ),
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "float_policy_id": FLOAT_POLICY_ID,
        "fixtures_dir": str(fixtures_dir),
        "digests_sha256": sha256_file(fixtures_dir / "digests.json"),
        "universe_sha256": sha256_file(fixtures_dir / "universe.json"),
        "initial_cash": INITIAL_CASH,
        "date_range": {"start": EVAL_START, "end": EVAL_END},
        "windows": protocol_windows(),
        "return_semantic": "TOTAL_RETURN",
        "cost_model": cost_block(),
        "sharpe_rf": "BIL daily total return (fixture)",
        "vol_targeting": "scale-down only, cap 100%",
        "multiple_testing": {
            "pre_registered_families": PRE_REGISTERED_FAMILIES,
            "deflated_sharpe_prob": dsr,
            "note": (
                "DSR is Bailey/Borwein/López de Prado probability that observed Sharpe exceeds "
                "the expected max under N=3 pre-registered families (Gaussian SR variance). "
                "It is a haircut, not a skill claim. Research-ledger trials are counted separately."
            ),
        },
        "versus": versus,
        "runs": runs,
        "outcomes": outcomes,
        "audit_tip": store.audit_tip(),
        "registry": store.dump_registry(),
    }
    summary["summary_sha256"] = sha256_json({k: v for k, v in summary.items() if k != "summary_sha256"})
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    # Registry dump (human)
    (out_dir / "registry.json").write_text(
        json.dumps(store.dump_registry(), indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    (out_dir / "bakeoff_report.md").write_text(_markdown_report(summary), encoding="utf-8")
    store.close()
    return summary


def _markdown_report(summary: dict[str, Any]) -> str:
    lines = [
        "# Fixture bake-off report (trading-moe-lab)",
        "",
        "This is a **reproducible competitor artifact**, not a claim that this lab beats ATD.",
        "Paste ATD `summary.json` into `bakeoff/COMPARE.md` for a human A/B.",
        "",
        f"- Generated (UTC): `{summary['generated_utc']}`",
        f"- Venue: `{summary['venue']}`",
        f"- Float policy: `{summary['float_policy_id']}`",
        f"- Fixtures digest file: `{summary['digests_sha256']}`",
        f"- Eval window: {summary['date_range']['start']} .. {summary['date_range']['end']}",
        f"- Initial cash: {summary['initial_cash']}",
        f"- Protocol: `{summary.get('protocol_version')}`",
        f"- Costs: {summary['cost_model']['bps_1x']} bps 1x / {summary['cost_model']['bps_2x']} bps 2x + {summary['cost_model']['adverse_bps']} bps adverse",
        f"- 2x mode: `{summary['cost_model'].get('two_x_mode')}` (same 1x fills, extra cash fee)",
        f"- Sharpe RF: {summary['sharpe_rf']}",
        f"- Return semantic: {summary['return_semantic']}",
        "",
        "## Pre-registered family outcomes",
        "",
        "| Family | Outcome | Note |",
        "| --- | --- | --- |",
        f"| H1 dual momentum | `{summary['outcomes']['H1']}` | Honest label vs costs; not vs ATD |",
        f"| H2 CS momentum | `{summary['outcomes']['H2']}` | Honest label vs costs; not vs ATD |",
        f"| H3 2–5d reversal | `{summary['outcomes']['H3']}` | Pre-registered expected INCONCLUSIVE |",
        "",
        "## Metrics (Decimal strings; display_float64 is reporting-only)",
        "",
        "| Run | CAGR | Max DD | Sharpe | Hit rate | Turnover | Final NAV | Fills |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for key in sorted(summary["runs"]):
        r = summary["runs"][key]
        m = r["metrics"]
        lines.append(
            f"| {key} | {m.get('cagr')} | {m.get('max_drawdown')} | {m.get('sharpe')} | "
            f"{m.get('hit_rate')} | {m.get('turnover_annualized')} | {r['final_nav']} | {r['n_fills']} |"
        )
    lines.extend(
        [
            "",
            "## How to reproduce offline",
            "",
            "```bash",
            "python3 bakeoff/run_bakeoff.py",
            "```",
            "",
            "See `bakeoff/PROTOCOL.md`. Labeled equity curve: `equity_curve.svg` (PNG is a compact unlabeled companion).",
            "",
            "H3 high turnover plus costs is pre-registered INCONCLUSIVE. H1/H2 INCONCLUSIVE on this synthetic panel is an honest result, not a product failure.",
            "Official 2x is a same-tape fee overlay (identical fills, +10 bps extra cash fee), so 2x NAV cannot exceed 1x NAV.",
            "",
        ]
    )
    return "\n".join(lines) + "\n"
