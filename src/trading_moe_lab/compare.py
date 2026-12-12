"""Machine A/B of two bake-off summary.json files (lab vs ATD). Does not pick a winner."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from trading_moe_lab.protocol_knobs import (
    REQUIRED_METRIC_KEYS,
    REQUIRED_RUNS,
    REQUIRED_SUMMARY_KEYS,
    TWO_X_MODE,
)


def load_summary(path: Path | str) -> dict[str, Any]:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def compare_summaries(ours: dict[str, Any], theirs: dict[str, Any]) -> dict[str, Any]:
    issues: list[str] = []
    missing_keys = [k for k in REQUIRED_SUMMARY_KEYS if k not in theirs]
    if missing_keys:
        issues.append(f"theirs missing summary keys: {missing_keys}")
    for key in (
        "protocol_version",
        "venue",
        "float_policy_id",
        "digests_sha256",
        "initial_cash",
        "return_semantic",
    ):
        if ours.get(key) != theirs.get(key):
            issues.append(f"knob mismatch {key}: ours={ours.get(key)!r} theirs={theirs.get(key)!r}")
    if ours.get("windows") and theirs.get("windows") and ours["windows"] != theirs["windows"]:
        issues.append(f"windows mismatch: ours={ours['windows']!r} theirs={theirs['windows']!r}")
    ours_2x = (ours.get("cost_model") or {}).get("two_x_mode")
    theirs_2x = (theirs.get("cost_model") or {}).get("two_x_mode")
    if ours_2x and theirs_2x and ours_2x != theirs_2x:
        issues.append(f"two_x_mode mismatch: ours={ours_2x} theirs={theirs_2x}")
    elif theirs_2x and theirs_2x != TWO_X_MODE:
        issues.append(f"theirs two_x_mode {theirs_2x!r} is not the protocol overlay {TWO_X_MODE!r}")
    ours_od = (ours.get("cost_model") or {}).get("order_days")
    theirs_od = (theirs.get("cost_model") or {}).get("order_days")
    if ours_od and theirs_od and ours_od != theirs_od:
        issues.append(f"order_days mismatch: ours={ours_od!r} theirs={theirs_od!r}")

    missing_runs = [r for r in REQUIRED_RUNS if r not in (theirs.get("runs") or {})]
    if missing_runs:
        issues.append(f"theirs missing runs: {missing_runs}")

    rows: list[dict[str, Any]] = []
    for run_id in REQUIRED_RUNS:
        a = (ours.get("runs") or {}).get(run_id) or {}
        b = (theirs.get("runs") or {}).get(run_id) or {}
        am = a.get("metrics") or {}
        bm = b.get("metrics") or {}
        cell: dict[str, Any] = {"run": run_id}
        for mk in REQUIRED_METRIC_KEYS:
            av = am.get(mk)
            bv = bm.get(mk)
            cell[mk] = {"ours": av, "theirs": bv}
            try:
                if av is not None and bv is not None:
                    cell[mk]["diff"] = float(bv) - float(av)
            except (TypeError, ValueError):
                cell[mk]["diff"] = None
        rows.append(cell)

    return {
        "claim": "Diff only. This tool does not declare a bake-off winner.",
        "knob_issues": issues,
        "aligned": not issues,
        "metrics": rows,
        "outcomes": {"ours": ours.get("outcomes"), "theirs": theirs.get("outcomes")},
    }


def render_markdown(cmp: dict[str, Any]) -> str:
    lines = [
        "# summary.json diff (not a winner)",
        "",
        f"Knobs aligned: **{cmp['aligned']}**",
        "",
    ]
    if cmp["knob_issues"]:
        lines.append("## Knob issues")
        for i in cmp["knob_issues"]:
            lines.append(f"- {i}")
        lines.append("")
    lines += [
        "| Run | ours CAGR | theirs CAGR | Δ CAGR | ours Sharpe | theirs Sharpe |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for row in cmp["metrics"]:
        c = row["cagr"]
        s = row["sharpe"]
        diff = c.get("diff")
        diff_s = "" if diff is None else f"{diff:.6f}"
        lines.append(
            f"| {row['run']} | {c.get('ours')} | {c.get('theirs')} | {diff_s} | "
            f"{s.get('ours')} | {s.get('theirs')} |"
        )
    lines.append("")
    return "\n".join(lines) + "\n"
