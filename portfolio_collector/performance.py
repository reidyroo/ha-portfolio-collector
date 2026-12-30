"""Deposit-aware performance calculations.

Pure functions only: no database, network or Home Assistant access. Everything
works on snapshots (portfolio value at a moment) and external cash flows
(deposits positive, withdrawals negative).

Three measures are produced:
  strategy return   time-weighted, so deposits have no effect. Compare this
                    with the benchmark.
  your return       money-weighted, reflecting when money was paid in.
  benchmark twin    what the same deposits would be worth in the benchmark.
"""

from bisect import bisect_right
from datetime import datetime, time, timezone
from typing import Optional

# An unexplained change below this is treated as noise, not a deposit.
MIN_UNEXPLAINED = 10.0


def parse_ts(value) -> datetime:
    """Parse an ISO date or timestamp to an aware UTC datetime.

    A bare date means noon UTC, so it falls before that evening's snapshot.
    """
    text = str(value).strip()
    if len(text) == 10:
        day = datetime.strptime(text, "%Y-%m-%d").date()
        return datetime.combine(day, time(12), tzinfo=timezone.utc)
    dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _period_return(start: float, end: float, flows: list, t0: datetime, t1: datetime) -> float:
    """Modified Dietz return for one interval. `flows` are (datetime, amount)."""
    span = (t1 - t0).total_seconds()
    net = sum(amount for _, amount in flows)
    weighted = sum(
        amount * ((t1 - ts).total_seconds() / span if span > 0 else 0.0)
        for ts, amount in flows
    )
    base = start + weighted
    return (end - start - net) / base if base > 0 else 0.0


def money_weighted_return(start_value: float, end_value: float, start: datetime,
                          end: datetime, flows: list) -> Optional[float]:
    """Money-weighted return over the whole period, in % (not annualised)."""
    span = (end - start).total_seconds()
    if span <= 0 or start_value <= 0:
        return None
    # Fraction of the period each flow was invested for.
    parts = [(start_value, 1.0)] + [
        (amount, (end - ts).total_seconds() / span) for ts, amount in flows
    ]

    def gap(growth: float) -> float:
        return sum(amount * growth ** frac for amount, frac in parts) - end_value

    low, high = 1e-6, 2.0
    while gap(high) < 0 and high < 1e6:
        high *= 2
    if gap(low) > 0 or gap(high) < 0:
        return None
    for _ in range(100):
        mid = (low + high) / 2
        if gap(mid) < 0:
            low = mid
        else:
            high = mid
    return ((low + high) / 2 - 1) * 100


def clean_prices(prices: list) -> list:
    """Sort (date, close) pairs and repair pence/pounds glitches.

    Yahoo occasionally returns a London price 100x too high or too low for a day.
    """
    rows = sorted((str(d)[:10], float(p)) for d, p in prices if p and float(p) > 0)
    if not rows:
        return []
    median = sorted(p for _, p in rows)[len(rows) // 2]
    fixed = []
    for day, price in rows:
        ratio = price / median
        if ratio > 20:
            price /= 100
        elif ratio < 0.05:
            price *= 100
        fixed.append((day, price))
    return fixed


def compute_performance(points: list, flows: list, prices: list) -> list:
    """Return one performance row per snapshot.

    points  [(as_of, value)]   in any order; non-positive values are skipped
    flows   [(as_of, amount)]  external flows; those up to and including the
                               first snapshot are already part of its value
    prices  [(date, close)]    benchmark closes, may be empty
    """
    pts = sorted(((parse_ts(ts), ts, float(v)) for ts, v in points if v and float(v) > 0),
                 key=lambda p: p[0])
    if not pts:
        return []
    first_ts, _, first_value = pts[0]
    all_flows = sorted((parse_ts(ts), float(a)) for ts, a in flows)
    all_flows = [f for f in all_flows if f[0] > first_ts]

    closes = clean_prices(prices)
    days = [d for d, _ in closes]

    def close_on(ts: datetime) -> Optional[float]:
        i = bisect_right(days, ts.date().isoformat()) - 1
        return closes[i][1] if i >= 0 else None

    start_close = close_on(first_ts)
    units = first_value / start_close if start_close else None

    rows, index, peak, net, used = [], 100.0, 100.0, 0.0, 0
    prev_ts, prev_value = first_ts, first_value
    for i, (ts, as_of, value) in enumerate(pts):
        period = []
        while used < len(all_flows) and all_flows[used][0] <= ts:
            flow_ts, amount = all_flows[used]
            period.append((flow_ts, amount))
            net += amount
            if units is not None:
                units += amount / close_on(flow_ts)
            used += 1
        if i:
            index *= 1 + _period_return(prev_value, value, period, prev_ts, ts)
        peak = max(peak, index)

        close = close_on(ts) if units is not None else None
        benchmark = (close / start_close - 1) * 100 if close else None
        twin = units * close if close else None
        strategy = index - 100
        mwr = money_weighted_return(first_value, value, first_ts, ts, all_flows[:used])
        rows.append({
            "as_of": as_of,
            "value": value,
            "index": index,
            "strategy_return_pct": round(strategy, 2),
            "money_weighted_return_pct": round(mwr, 2) if mwr is not None else None,
            "benchmark_return_pct": round(benchmark, 2) if benchmark is not None else None,
            "edge_pct": round(strategy - benchmark, 2) if benchmark is not None else None,
            "benchmark_twin_value": round(twin, 2) if twin is not None else None,
            "ahead_of_twin": round(value - twin, 2) if twin is not None else None,
            "net_deposits": round(net, 2),
            "drawdown_pct": round((index / peak - 1) * 100, 2),
        })
        prev_ts, prev_value = ts, value
    return rows


def return_over_days(rows: list, days: int) -> float:
    """Strategy return (%) over the last `days`, or 0 without enough history."""
    if not rows:
        return 0.0
    end = parse_ts(rows[-1]["as_of"])
    for row in reversed(rows):
        if (end - parse_ts(row["as_of"])).total_seconds() >= days * 86400:
            return (rows[-1]["index"] / row["index"] - 1) * 100
    return 0.0


def _holdings(positions: list) -> dict:
    held: dict = {}
    for p in positions or []:
        key = p.get("raw_t212_ticker") or p.get("t212_ticker") or p.get("symbol")
        qty, price = held.get(key, (0.0, 0.0))
        held[key] = (qty + float(p.get("quantity") or 0), float(p.get("current_price") or price))
    return held


def find_unexplained_changes(snapshots: list, flows: list) -> list:
    """Find value changes that prices, trades and recorded flows don't explain.

    snapshots: dicts with as_of, value, cash and positions (quantity and
    current_price). Practice-account top-ups may not be reported by T212, so
    these are shown to the user as possible deposits, never recorded silently.
    """
    snaps = sorted((s for s in snapshots if s.get("value")), key=lambda s: parse_ts(s["as_of"]))
    parsed = [(parse_ts(ts), float(a)) for ts, a in flows]
    found = []
    for before, after in zip(snaps, snaps[1:]):
        old, new = _holdings(before.get("positions")), _holdings(after.get("positions"))
        if not old or not new:
            continue  # value-only anchor rows can't be explained either way
        t0, t1 = parse_ts(before["as_of"]), parse_ts(after["as_of"])
        expected = float(before.get("cash") or 0)
        noise = 0.0
        for key, (qty, price) in old.items():
            new_qty, new_price = new.get(key, (0.0, price))
            expected += qty * (new_price or price)
            # Trades fill away from the snapshot price; sold-out holdings more so.
            noise += abs(new_qty - qty) * price * (0.01 if key in new else 0.03)
        for key, (qty, price) in new.items():
            if key not in old:
                noise += qty * price * 0.01
        known = sum(a for ts, a in parsed if t0 < ts <= t1)
        change = float(after["value"]) - expected - known
        tolerance = MIN_UNEXPLAINED + 0.0005 * float(before["value"]) + noise
        if abs(change) > tolerance:
            found.append({
                "as_of": after["as_of"],
                "since": before["as_of"],
                "date": str(after["as_of"])[:10],
                "amount": round(change, 2),
            })
    return found


def plan_pie_shares(positions: list, actions: list) -> dict:
    """Whole-percent pie shares that result from exactly the approved trades."""
    deltas = {a["symbol"]: float(a["delta_value"]) for a in actions}
    values: dict = {}
    for p in positions:
        value = max(float(p["market_value"]) + deltas.get(p["symbol"], 0.0), 0.0)
        # Keep every remaining holding: leaving one out would sell it.
        if value > 0.01:
            ticker = p.get("raw_t212_ticker") or p["t212_ticker"]
            values[ticker] = values.get(ticker, 0.0) + value
    total = sum(values.values())
    if total <= 0 or len(values) > 100:
        raise ValueError("No holdings to allocate")
    exact = {t: v / total * 100 for t, v in values.items()}
    shares = {t: max(1, int(x)) for t, x in exact.items()}
    while sum(shares.values()) < 100:
        t = max(shares, key=lambda k: exact[k] - shares[k])
        shares[t] += 1
    while sum(shares.values()) > 100:
        t = max((k for k in shares if shares[k] > 1), key=lambda k: shares[k] - exact[k])
        shares[t] -= 1
    return {t: round(s / 100, 2) for t, s in shares.items()}
