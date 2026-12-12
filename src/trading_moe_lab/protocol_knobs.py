"""Locked bake-off knobs. PROTOCOL.md and this module must stay in lockstep."""

from __future__ import annotations

PROTOCOL_VERSION = "1.1.0"
VENUE = "LOCAL_SIM"
INITIAL_CASH = "1000000.00"
EVAL_START = "2018-01-02"
EVAL_END = "2023-12-29"
RESEARCH_START = "2018-01-02"
RESEARCH_END = "2021-12-31"
HOLDOUT_START = "2022-01-03"
HOLDOUT_END = "2023-12-29"
BPS_1X = 10
BPS_2X = 20
ADVERSE_BPS = 5
SEED = 42
CASH_VEHICLE = "BIL"
BENCHMARK = "SPY"
RETURN_SEMANTIC = "TOTAL_RETURN"
SIGNAL_TIMING = "PREV_CLOSE"
EXECUTION_TIMING = "NEXT_OPEN"
# Official 2x is a same-tape restatement of 1x fills with +10 bps extra cash fee.
TWO_X_MODE = "same_tape_fee_overlay"
PRE_REGISTERED_FAMILIES = 3
REQUIRED_RUNS = (
    "H1_1x",
    "H1_2x",
    "H2_1x",
    "H2_2x",
    "H3_1x",
    "H3_2x",
    "SPY_1x",
    "EW_1x",
    "CASH_1x",
)
REQUIRED_METRIC_KEYS = (
    "cagr",
    "max_drawdown",
    "sharpe",
    "hit_rate",
    "turnover_annualized",
    "total_return",
)
REQUIRED_SUMMARY_KEYS = (
    "protocol_version",
    "venue",
    "float_policy_id",
    "digests_sha256",
    "initial_cash",
    "return_semantic",
    "cost_model",
    "runs",
    "outcomes",
    "windows",
)
# Engine places orders only on rebalance session + next session (T+1 buys).
ORDER_DAYS = "rebalance_session_plus_next_t1_buy_completion"


def windows() -> dict[str, dict[str, str]]:
    return {
        "eval": {"start": EVAL_START, "end": EVAL_END},
        "research": {"start": RESEARCH_START, "end": RESEARCH_END},
        "holdout": {"start": HOLDOUT_START, "end": HOLDOUT_END},
    }


def cost_block() -> dict[str, object]:
    return {
        "bps_1x": BPS_1X,
        "bps_2x": BPS_2X,
        "adverse_bps": ADVERSE_BPS,
        "fee_on": "one-way fill notional",
        "adverse_on": "open (+buy / -sell)",
        "settlement": "T+1 cash, no same-day reuse of sell proceeds",
        "two_x_mode": TWO_X_MODE,
        "two_x_extra_bps": BPS_2X - BPS_1X,
        "order_days": ORDER_DAYS,
    }
