"""PIT research-window features. Experts may only see bars through research end."""

from __future__ import annotations

from datetime import date
from typing import Any

from trading_moe_lab.bars import BarSet, daily_returns, lookback_return
from trading_moe_lab.money import D, ONE, ZERO, decimal_power, q_money
from trading_moe_lab.protocol_knobs import BPS_1X, BPS_2X, RESEARCH_END


def _through_exclusive(through: date) -> date:
    # close_series `before` is exclusive; include `through` by passing the next calendar day.
    return date.fromordinal(through.toordinal() + 1)


def compute_features(bars: BarSet, through: date | None = None) -> dict[str, Any]:
    """Descriptive stats using closes on or before `through` (default research end)."""
    through = through or date.fromisoformat(RESEARCH_END)
    before = _through_exclusive(through)
    out: dict[str, Any] = {
        "through": through.isoformat(),
        "holdout_peek": False,
        "n_spy_sessions": 0,
    }
    mx = bars.max_session()
    if mx is not None and mx > through:
        out["holdout_peek"] = True
        out["bars_max_session"] = mx.isoformat()

    def closes(sym: str):
        return bars.close_series(sym, before=before)

    spy = closes("SPY")
    out["n_spy_sessions"] = len(spy)
    if len(spy) >= 253:
        r_spy = lookback_return(spy, 252)
        r_efa = lookback_return(closes("EFA"), 252)
        r_bil = lookback_return(closes("BIL"), 252)
        r_tlt = lookback_return(closes("TLT"), 252)
        out["spy_12m_tr"] = None if r_spy is None else str(q_money(D(r_spy)))
        out["efa_12m_tr"] = None if r_efa is None else str(q_money(D(r_efa)))
        out["bil_12m_tr"] = None if r_bil is None else str(q_money(D(r_bil)))
        out["tlt_12m_tr"] = None if r_tlt is None else str(q_money(D(r_tlt)))
        if r_spy is not None and r_efa is not None:
            out["spy_efa_12m_spread"] = str(q_money(D(r_spy) - D(r_efa)))
    rets = daily_returns(spy)
    if len(rets) >= 20:
        mean = sum(rets, ZERO) / D(len(rets))
        var = sum((x - mean) * (x - mean) for x in rets) / D(len(rets) - 1)
        if var > 0:
            std = decimal_power(var, D("0.5"))
            ann = std * decimal_power(D(252), D("0.5"))
            out["spy_realized_vol_ann"] = str(q_money(ann))
    # Peak-to-trough of SPY TR on the research window (regime, not a trading signal).
    peak = None
    max_dd = ZERO
    for _, px in spy:
        v = D(px)
        if peak is None or v > peak:
            peak = v
        if peak and peak > 0:
            dd = ONE - (v / peak)
            if dd > max_dd:
                max_dd = dd
    out["spy_max_dd_research"] = str(q_money(max_dd))
    # Naive H3 cost drag: 5-day rebalance, two names, round-trip ~ 2 * bps one-way * 252/5.
    rt_1x = D(2) * D(BPS_1X) * D("0.0001") * (D(252) / D(5))
    rt_2x = D(2) * D(BPS_2X) * D("0.0001") * (D(252) / D(5))
    out["h3_naive_cost_drag_1x_ann"] = str(q_money(rt_1x))
    out["h3_naive_cost_drag_2x_ann"] = str(q_money(rt_2x))
    out["note"] = (
        "Features are descriptive of the research window only. They are not an edge claim "
        "and must not be computed on holdout bars."
    )
    return out
