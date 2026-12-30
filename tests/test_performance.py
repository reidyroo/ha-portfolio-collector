"""Hand-checked tests for the deposit-aware performance calculations."""

import pytest

import performance as perf


def day(n, month=6):
    return f"2026-{month:02d}-{n:02d}T20:00:00Z"


def test_deposit_in_flat_market_is_zero_return():
    # The old calculation reported +120% for exactly this case.
    points = [(day(1), 1000)] + [(day(1, 6 + i), 1000 + 200 * i) for i in range(1, 7)]
    flows = [(f"2026-{6 + i:02d}-01", 200) for i in range(1, 7)]
    prices = [("2026-06-01", 50.0)]
    last = perf.compute_performance(points, flows, prices)[-1]
    assert last["value"] == 2200
    assert last["strategy_return_pct"] == 0
    assert last["money_weighted_return_pct"] == 0
    assert last["benchmark_twin_value"] == 2200
    assert last["ahead_of_twin"] == 0
    assert last["net_deposits"] == 1200


def test_hand_checked_growth_and_twin():
    # +10%, then a 200 deposit just before a flat close, then +10%: 1.1 x 1.1 = +21%.
    points = [(day(1), 1000), (day(2), 1100), (day(3), 1300), (day(4), 1430)]
    flows = [("2026-06-03T20:00:00Z", 200)]
    # Benchmark 100 -> 105 -> 105 -> 110. Twin: 10 units + 200/105 = 11.90476 units.
    prices = [("2026-06-01", 100), ("2026-06-02", 105), ("2026-06-03", 105), ("2026-06-04", 110)]
    last = perf.compute_performance(points, flows, prices)[-1]
    assert last["strategy_return_pct"] == 21.0
    assert last["benchmark_return_pct"] == 10.0
    assert last["edge_pct"] == 11.0
    assert last["benchmark_twin_value"] == pytest.approx(1309.52)
    assert last["ahead_of_twin"] == pytest.approx(120.48)


def test_deposit_does_not_hide_a_drawdown():
    # Falls 20% while 200 is added: raw value is unchanged at 1000.
    rows = perf.compute_performance(
        [(day(1), 1000), (day(2), 1000)], [(day(2), 200)], [])
    assert rows[-1]["drawdown_pct"] == -20.0


def test_withdrawal_is_not_a_loss():
    rows = perf.compute_performance([(day(1), 1000), (day(2), 700)], [(day(2), -300)], [])
    assert rows[-1]["strategy_return_pct"] == 0
    assert rows[-1]["drawdown_pct"] == 0


def test_flows_before_first_snapshot_are_already_in_its_value():
    rows = perf.compute_performance([(day(5), 1000), (day(6), 1010)], [("2026-06-01", 500)], [])
    assert rows[-1]["strategy_return_pct"] == 1.0
    assert rows[-1]["net_deposits"] == 0


def test_money_weighted_differs_when_money_arrives_late():
    # +50% on 100, then -10% on 1050 after a 900 deposit: strategy up, money down.
    points = [(day(1), 100), (day(11), 150), (day(21), 945)]
    rows = perf.compute_performance(points, [("2026-06-11T20:00:01Z", 900)], [])
    assert rows[-1]["strategy_return_pct"] == pytest.approx(35.0, abs=0.1)
    assert rows[-1]["money_weighted_return_pct"] < 0


def test_missing_benchmark_and_weekend_prices():
    rows = perf.compute_performance([(day(1), 1000), (day(2), 1010)], [], [])
    assert rows[-1]["benchmark_twin_value"] is None and rows[-1]["edge_pct"] is None
    rows = perf.compute_performance([(day(5), 1000), (day(7), 1000)], [], [("2026-06-05", 10)])
    assert rows[-1]["benchmark_twin_value"] == 1000


def test_pence_glitch_is_repaired():
    prices = [("2026-06-01", 100), ("2026-06-02", 10100), ("2026-06-03", 102)]
    assert [p for _, p in perf.clean_prices(prices)] == [100, 101, 102]


def snap(ts, cash, *held):
    positions = [{"t212_ticker": t, "quantity": q, "current_price": p} for t, q, p in held]
    return {"as_of": ts, "cash": cash, "positions": positions,
            "value": cash + sum(q * p for _, q, p in held)}


def test_price_moves_and_trades_are_not_deposits():
    snaps = [snap(day(1), 0, ("A", 10, 100), ("B", 10, 50)),
             snap(day(2), 0, ("A", 10, 120), ("B", 10, 40)),
             # Sell all B at 40.2, buy A at 120.3.
             snap(day(3), 0, ("A", 13.3416, 120))]
    assert perf.find_unexplained_changes(snaps, []) == []


@pytest.mark.parametrize("after", [
    snap(day(2), 200, ("A", 100, 101)),              # sits as cash
    snap(day(2), 0, ("A", 100 + 200 / 101, 101)),    # invested the same day
])
def test_unrecorded_deposit_is_found_until_recorded(after):
    snaps = [snap(day(1), 0, ("A", 100, 100)), after]
    found = perf.find_unexplained_changes(snaps, [])
    assert len(found) == 1 and found[0]["amount"] == pytest.approx(200, abs=0.01)
    assert perf.find_unexplained_changes(snaps, [(found[0]["as_of"], 200)]) == []


def test_small_deposit_found_in_large_account():
    snaps = [snap(day(1), 0, ("A", 500, 100)), snap(day(2), 200, ("A", 500, 101))]
    assert perf.find_unexplained_changes(snaps, [])[0]["amount"] == 200


def test_pie_shares_match_the_approved_plan():
    positions = [{"symbol": s, "t212_ticker": s, "market_value": v}
                 for s, v in (("A", 600), ("B", 395), ("C", 5))]
    actions = [{"symbol": "A", "delta_value": -100}, {"symbol": "B", "delta_value": 100}]
    shares = perf.plan_pie_shares(positions, actions)
    assert shares == {"A": 0.5, "B": 0.49, "C": 0.01}  # tiny holding is kept, not sold
    assert round(sum(shares.values()), 6) == 1


def test_pie_shares_drop_a_holding_only_when_sold():
    positions = [{"symbol": s, "t212_ticker": s, "market_value": 500} for s in "AB"]
    actions = [{"symbol": "A", "delta_value": -500}, {"symbol": "B", "delta_value": 500}]
    assert perf.plan_pie_shares(positions, actions) == {"B": 1.0}
