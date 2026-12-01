"""Performance metrics. Engine remains Decimal; display_float64 is reporting-only."""

from __future__ import annotations

import math
from datetime import date
from decimal import Decimal
from typing import Any

from trading_moe_lab.bars import BarSet
from trading_moe_lab.money import D, ONE, ZERO, bps_to_fraction, decimal_power, q_money

TRADING_DAYS = D(252)
RF_DECLARATION = (
    "Sharpe uses excess daily total return versus the BIL cash-vehicle TR series "
    "on the same fixture calendar. When BIL is missing, RF = 0 (declared)."
)


def _nav_decimals(nav: list[tuple[str, str]]) -> list[tuple[date, Decimal]]:
    return [(date.fromisoformat(d), D(v)) for d, v in nav]


def max_drawdown(nav: list[tuple[str, str]]) -> Decimal:
    peak = None
    max_dd = ZERO
    for _, v in _nav_decimals(nav):
        if peak is None or v > peak:
            peak = v
        if peak > 0:
            dd = ONE - (v / peak)
            if dd > max_dd:
                max_dd = dd
    return max_dd


def cagr(nav: list[tuple[str, str]]) -> Decimal | None:
    series = _nav_decimals(nav)
    if len(series) < 2:
        return None
    start, end = series[0][1], series[-1][1]
    if start <= 0 or end <= 0:
        return None
    days = D((series[-1][0] - series[0][0]).days)
    if days <= 0:
        return None
    years = days / D("365.25")
    return decimal_power(end / start, ONE / years) - ONE


def daily_nav_returns(nav: list[tuple[str, str]]) -> list[Decimal]:
    series = _nav_decimals(nav)
    out = []
    for i in range(1, len(series)):
        a, b = series[i - 1][1], series[i][1]
        if a <= 0:
            continue
        out.append((b / a) - ONE)
    return out


def hit_rate(nav: list[tuple[str, str]]) -> Decimal | None:
    rets = daily_nav_returns(nav)
    if not rets:
        return None
    wins = sum(1 for r in rets if r > 0)
    return D(wins) / D(len(rets))


def sharpe(nav: list[tuple[str, str]], rf_daily: list[Decimal] | None) -> Decimal | None:
    rets = daily_nav_returns(nav)
    if len(rets) < 3:
        return None
    if rf_daily is None or len(rf_daily) != len(rets):
        excess = rets
    else:
        excess = [r - f for r, f in zip(rets, rf_daily)]
    mean = sum(excess, ZERO) / D(len(excess))
    var = sum((x - mean) * (x - mean) for x in excess) / D(len(excess) - 1)
    if var <= 0:
        return None
    std = decimal_power(var, D("0.5"))
    return (mean / std) * decimal_power(TRADING_DAYS, D("0.5"))


def bil_rf(bars: BarSet, nav: list[tuple[str, str]]) -> list[Decimal] | None:
    if "BIL" not in bars.by_symbol or len(nav) < 2:
        return None
    idx = bars.index("BIL")
    dates = [date.fromisoformat(d) for d, _ in nav]
    rets = []
    for i in range(1, len(dates)):
        a = idx.get(dates[i - 1])
        b = idx.get(dates[i])
        if a is None or b is None or D(a.close) <= 0:
            return None
        rets.append((D(b.close) / D(a.close)) - ONE)
    return rets


def turnover_annualized(fills: list[dict[str, Any]], nav: list[tuple[str, str]]) -> Decimal | None:
    if not nav:
        return None
    traded = ZERO
    for f in fills:
        traded += D(f["qty"]) * D(f["price"])
    avg_nav = sum((D(v) for _, v in nav), ZERO) / D(len(nav))
    if avg_nav <= 0:
        return None
    n = D(len(nav))
    # sum(traded)/avg_nav over the sample, annualized by 252/n
    return (traded / avg_nav) * (TRADING_DAYS / n)


def total_return(nav: list[tuple[str, str]]) -> Decimal | None:
    if len(nav) < 2:
        return None
    a, b = D(nav[0][1]), D(nav[-1][1])
    if a <= 0:
        return None
    return (b / a) - ONE


def slice_nav(nav: list[tuple[str, str]], start: str, end: str) -> list[tuple[str, str]]:
    return [(d, v) for d, v in nav if start <= d <= end]


def slice_fills(fills: list[dict[str, Any]], start: str, end: str) -> list[dict[str, Any]]:
    return [f for f in fills if start <= str(f.get("session", "")) <= end]


def same_tape_fee_overlay(
    nav: list[tuple[str, str]],
    fills: list[dict[str, Any]],
    extra_bps: int,
) -> list[tuple[str, str]]:
    """Official 2x: identical 1x fills, extra cash fee of `extra_bps` on notional.

    Positions are unchanged. Extra fees accumulate in cash, so restated NAV is
    monotone non-increasing vs the 1x tape (bit-stable Decimal).
    """
    extra_by: dict[str, Decimal] = {}
    for f in fills:
        extra = q_money(D(f["qty"]) * D(f["price"]) * bps_to_fraction(extra_bps))
        sess = str(f["session"])
        extra_by[sess] = q_money(extra_by.get(sess, ZERO) + extra)
    cum = ZERO
    out: list[tuple[str, str]] = []
    for d, v in nav:
        cum = q_money(cum + extra_by.get(d, ZERO))
        restated = q_money(D(v) - cum)
        out.append((d, str(restated)))
    return out


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _norm_ppf(p: float) -> float:
    """Beasley-Springer-Moro-style inverse CDF (central/tail rational approx)."""
    if p <= 0.0:
        return -8.0
    if p >= 1.0:
        return 8.0
    if p < 0.5:
        return -_norm_ppf(1.0 - p)
    t = math.sqrt(-2.0 * math.log(max(1e-16, 1.0 - p)))
    c0, c1, c2 = 2.515517, 0.802853, 0.010328
    d1, d2, d3 = 1.432788, 0.189269, 0.001308
    return t - (c0 + c1 * t + c2 * t * t) / (1.0 + d1 * t + d2 * t * t + d3 * t * t * t)


def deflated_sharpe_prob(sr: float | None, n_obs: int, n_trials: int) -> float | None:
    """Bailey / Borwein / López de Prado Deflated Sharpe *probability* (not a SR).

    Gaussian SR variance. ``n_trials`` is the pre-registered family count on the
    bake-off (or the research ledger size). This is a multiple-testing haircut,
    not a claim of skill.
    """
    if sr is None or n_obs < 3 or n_trials < 1:
        return None
    sigma = math.sqrt((1.0 + 0.5 * sr * sr) / float(n_obs - 1))
    if sigma <= 0:
        return None
    if n_trials == 1:
        sr0 = 0.0
    else:
        gamma = 0.5772156649015329
        z1 = _norm_ppf(1.0 - 1.0 / n_trials)
        z2 = _norm_ppf(1.0 - 1.0 / (n_trials * math.e))
        sr0 = sigma * ((1.0 - gamma) * z1 + gamma * z2)
    return _norm_cdf((sr - sr0) / sigma)


def cagr_gap(a: Decimal | None, b: Decimal | None) -> Decimal | None:
    if a is None or b is None:
        return None
    return a - b


def metrics_bundle(
    nav: list[tuple[str, str]],
    fills: list[dict[str, Any]],
    bars: BarSet,
) -> dict[str, Any]:
    rf = bil_rf(bars, nav)
    c = cagr(nav)
    dd = max_drawdown(nav)
    sh = sharpe(nav, rf)
    hr = hit_rate(nav)
    to = turnover_annualized(fills, nav)
    tr = total_return(nav)

    def fmt(x: Decimal | None) -> str | None:
        return None if x is None else str(q_money(x))

    return {
        "cagr": fmt(c),
        "max_drawdown": fmt(dd),
        "sharpe": None if sh is None else str(sh.quantize(D("0.00000001"))),
        "hit_rate": fmt(hr),
        "turnover_annualized": fmt(to),
        "total_return": fmt(tr),
        "n_sessions": len(nav),
        "n_obs": max(0, len(nav) - 1),
        "n_fills": len(fills),
        "rf_declaration": RF_DECLARATION,
        "rf_used": "BIL" if rf is not None else "ZERO",
        "display_float64": {
            "cagr": None if c is None else float(c),
            "max_drawdown": float(dd),
            "sharpe": None if sh is None else float(sh),
            "hit_rate": None if hr is None else float(hr),
            "turnover_annualized": None if to is None else float(to),
            "total_return": None if tr is None else float(tr),
        },
    }


def windowed_metrics(
    nav: list[tuple[str, str]],
    fills: list[dict[str, Any]],
    bars: BarSet,
    start: str,
    end: str,
) -> dict[str, Any]:
    return metrics_bundle(slice_nav(nav, start, end), slice_fills(fills, start, end), bars)
