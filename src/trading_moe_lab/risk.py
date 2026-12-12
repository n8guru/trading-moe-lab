"""Pre-trade risk gates. Unlevered, long-only, allowlisted, exposure <= 100%."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from trading_moe_lab.broker import Order
from trading_moe_lab.money import D, ONE, ZERO, conservative_buy_price, q_money, q_weight, shares_from_notional
from trading_moe_lab.spec import ExperimentSpec
from trading_moe_lab.universe import Universe


def portfolio_gross(positions: dict[str, int], prices: dict[str, object]):
    total = ZERO
    for s, q in positions.items():
        if not q:
            continue
        if s not in prices:
            continue
        total += D(q) * D(prices[s])
    return q_money(total)


def _with_qty(order: Order, qty: int) -> Order:
    return Order(
        order_id=order.order_id,
        session_id=order.session_id,
        symbol=order.symbol,
        side=order.side,
        qty=qty,
        tif=order.tif,
    )


def max_buy_qty(
    *,
    symbol: str,
    qty: int,
    spec: ExperimentSpec,
    positions: dict[str, int],
    prices: dict[str, object],
    nav,
    settled_cash,
    adverse_bps: int,
    cost_bps: int,
) -> int:
    """Whole shares of `symbol` that fit cash, name cap (risky names), and gross cap."""
    if qty <= 0 or symbol not in prices:
        return 0
    px = D(prices[symbol])
    sim_nav = D(nav)
    unit = conservative_buy_price(px, adverse_bps, cost_bps)
    cash_qty = shares_from_notional(settled_cash, unit)
    gross = portfolio_gross(positions, prices)
    max_gross = D(spec.risk.max_gross_exposure)
    gross_room = q_money(sim_nav * max_gross - gross) if sim_nav > 0 else ZERO
    gross_qty = shares_from_notional(gross_room, px) if gross_room > 0 else 0
    if symbol == spec.cash_vehicle:
        name_qty = cash_qty
        max_name = None
    else:
        max_name = D(spec.risk.max_name_weight)
        current_name = q_money(D(positions.get(symbol, 0)) * px)
        name_room = q_money(sim_nav * max_name - current_name) if sim_nav > 0 else ZERO
        name_qty = shares_from_notional(name_room, px) if name_room > 0 else 0
    qty_out = max(0, min(int(qty), cash_qty, gross_qty, name_qty))
    current_gross = gross
    held = int(positions.get(symbol, 0))
    # Walk back whole shares so open-marked notional cannot exceed the cap (floor
    # division plus sequential names can otherwise overshoot by a few bp).
    while qty_out > 0 and sim_nav > 0:
        next_gross = q_money(current_gross + D(qty_out) * px)
        if next_gross / sim_nav > max_gross:
            qty_out -= 1
            continue
        if max_name is not None:
            next_name = q_money(D(held + qty_out) * px)
            if next_name / sim_nav > max_name:
                qty_out -= 1
                continue
        break
    return qty_out


def gate_orders(
    orders: list[Order],
    *,
    spec: ExperimentSpec,
    universe: Universe,
    session: date,
    positions: dict[str, int],
    prices: dict[str, object],
    nav,
    settled_cash,
    adverse_bps: int = 0,
    cost_bps: int = 0,
) -> tuple[list[Order], list[str]]:
    """Return (accepted, reject_reasons). Never emits shorts or leverage.

    Does not assume sell orders fill in full. Callers that both sell and buy
    must execute/apply sells first, then gate buys against actual post-sell
    positions and settled cash (T+1 proceeds stay pending).

    Risky-name buys that would breach ``max_name_weight`` or ``max_gross_exposure``
    are **clipped** to remaining room rather than rejected wholesale. The cash
    vehicle is exempt from the single-name cap (see bakeoff/PROTOCOL.md).
    """
    accepted: list[Order] = []
    reasons: list[str] = []
    sim_pos = dict(positions)
    sim_cash = D(settled_cash)
    sim_nav = D(nav)
    allow = spec.universe
    cash = spec.cash_vehicle

    sells = [o for o in orders if o.side == "SELL"]
    buys = [o for o in orders if o.side == "BUY"]

    for order in sells:
        if order.qty > sim_pos.get(order.symbol, 0):
            reasons.append(f"{order.order_id}: short/oversell blocked")
            continue
        if order.symbol not in allow:
            reasons.append(f"{order.order_id}: {order.symbol} not in spec universe")
            continue
        if not universe.is_tradable(order.symbol, session):
            reasons.append(f"{order.order_id}: {order.symbol} not PIT-tradable on {session}")
            continue
        sim_pos[order.symbol] = sim_pos.get(order.symbol, 0) - order.qty
        accepted.append(order)

    # Buys are gated against the caller's `positions` (actual book), not against
    # simulated full sell fills. When the engine has already applied sell fills,
    # `positions` is the post-sell book. Mixed sell+buy lists therefore size
    # buys conservatively against the pre-sell book.
    buy_pos = dict(positions)
    for order in buys:
        if order.symbol not in allow:
            reasons.append(f"{order.order_id}: {order.symbol} not in spec universe")
            continue
        if not universe.is_tradable(order.symbol, session):
            reasons.append(f"{order.order_id}: {order.symbol} not PIT-tradable on {session}")
            continue
        if order.symbol not in prices:
            reasons.append(f"{order.order_id}: no price for {order.symbol}")
            continue
        px = D(prices[order.symbol])
        qty = max_buy_qty(
            symbol=order.symbol,
            qty=order.qty,
            spec=spec,
            positions=buy_pos,
            prices=prices,
            nav=sim_nav,
            settled_cash=sim_cash,
            adverse_bps=adverse_bps,
            cost_bps=cost_bps,
        )
        if qty <= 0:
            unit = conservative_buy_price(px, adverse_bps, cost_bps)
            cost = q_money(D(order.qty) * unit)
            if cost > sim_cash:
                reasons.append(f"{order.order_id}: insufficient settled cash")
            elif order.symbol != cash:
                reasons.append(f"{order.order_id}: name/gross cap (clipped to 0)")
            else:
                reasons.append(f"{order.order_id}: gross cap or cash (clipped to 0)")
            continue
        if qty < order.qty:
            reasons.append(f"{order.order_id}: clipped {order.qty}->{qty} to name/gross/cash room")
            order = _with_qty(order, qty)
        unit = conservative_buy_price(px, adverse_bps, cost_bps)
        cost = q_money(D(order.qty) * unit)
        sim_cash = q_money(sim_cash - cost)
        buy_pos[order.symbol] = buy_pos.get(order.symbol, 0) + order.qty
        accepted.append(order)
    return accepted, reasons


def scale_weights(weights: dict[str, Decimal], cap: Decimal = ONE) -> dict[str, Decimal]:
    total = sum(weights.values(), D(0))
    if total <= cap:
        return {k: q_weight(v) for k, v in weights.items() if v > 0}
    if total <= 0:
        return {}
    scale = cap / total
    return {k: q_weight(v * scale) for k, v in weights.items() if v > 0}
