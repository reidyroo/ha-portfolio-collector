"""End-to-end tests of the collector against a fake Trading 212 and Yahoo."""

import json
import sqlite3
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

import collector

TICKERS = {"AAAl_EQ": "AAA.L", "BBBl_EQ": "BBB.L"}


class Response:
    def __init__(self, data, status=200):
        self.data, self.status_code, self.ok, self.text = data, status, status < 400, json.dumps(data)

    def json(self):
        return self.data

    def raise_for_status(self):
        if not self.ok:
            raise RuntimeError(f"HTTP {self.status_code}")


class FakeT212:
    """Two funds, 60/40 against a 50/50 target, plus optional pie and faults."""

    def __init__(self):
        self.qty = {"AAAl_EQ": 60.0, "BBBl_EQ": 40.0}
        self.price = 10.0
        self.cash, self.pie_cash = 0.0, 0.0
        self.in_pie = False
        self.transactions, self.orders, self.pie_updates = [], [], []
        self.order_error = None
        self.cash_ok = True

    def get(self, url, **kw):
        path = url.split("/equity/")[1]
        if path == "portfolio":
            return Response([{"ticker": t, "quantity": q, "averagePrice": 10, "currentPrice": self.price,
                              "pieQuantity": q if self.in_pie else 0} for t, q in self.qty.items() if q])
        if path == "account/summary":
            if not self.cash_ok:
                return Response({}, 500)
            return Response({"cash": {"availableToTrade": self.cash, "inPies": self.pie_cash,
                                      "reservedForOrders": 0}})
        if path == "history/transactions":
            cursor = int(kw["params"].get("cursor", 0))
            more = cursor + 1 < len(self.transactions)
            return Response({"items": self.transactions[cursor:cursor + 1],
                             "nextPagePath": f"limit=50&cursor={cursor + 1}" if more else None})
        if path == "metadata/instruments":
            return Response([{"ticker": t, "name": y, "currencyCode": "GBP", "shortName": y[:3]}
                             for t, y in TICKERS.items()])
        if path == "pies":
            return Response([{"id": 7}] if self.in_pie else [])
        if path == "pies/7":
            return Response({"settings": {"name": "Mine", "goal": None}, "instruments": [{"ownedQuantity": 1}]})
        return Response({}, 404)

    def post(self, url, json=None, **kw):
        if "/pies/" in url:
            self.pie_updates.append(json)
            return Response({})
        self.orders.append(json)
        if self.order_error == "timeout":
            raise TimeoutError("no answer")
        if self.order_error == "reject":
            return Response({"code": "insufficient"}, 400)
        return Response({"id": len(self.orders)})


@pytest.fixture
def env(tmp_path, monkeypatch):
    t212 = FakeT212()
    options = {"t212_token": "x", "portfolio_phase": "Custom", "weight_mode": "stored",
               "min_days_between_rebalance": 21, "max_cvar_pct": 0, "max_snapshot_change_pct": 50}
    vix = {"now": 15.0}
    clock = {"now": datetime.now(timezone.utc) - timedelta(days=3)}

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return clock["now"]

    def history(symbols, period="13mo"):
        index = pd.bdate_range(end=clock["now"].date(), periods=300)
        frame = pd.DataFrame({s: np.linspace(9.9, 10, 300) for s in symbols}, index=index)
        if "^VIX" in frame:
            frame["^VIX"] = vix["now"]
        return frame

    class Ticker:
        def __init__(self, symbol):
            pass

        def history(self, start, **kw):
            index = pd.date_range(start, clock["now"].date())
            return pd.DataFrame({"Close": [100.0] * len(index)}, index=index)

    monkeypatch.setattr(collector, "DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setattr(collector, "_read_options", lambda: dict(options))
    monkeypatch.setattr(collector, "fetch_yahoo_history", history)
    monkeypatch.setattr(collector, "_validate_yahoo_symbol", lambda sym, *a: sym)
    monkeypatch.setattr(collector.yf, "Ticker", Ticker)
    monkeypatch.setattr(collector.requests, "get", t212.get)
    monkeypatch.setattr(collector.requests, "post", t212.post)
    monkeypatch.setattr(collector.time, "sleep", lambda s: None)
    monkeypatch.setattr(collector, "datetime", Clock)
    collector.init_db()

    class Env:
        api = TestClient(collector.app)

        def collect(self, **advance):
            clock["now"] += timedelta(**(advance or {"hours": 1}))
            response = self.api.post("/api/collect")
            assert response.status_code == 200, response.text
            return self.api.get("/api/latest-snapshot").json()

        def plan(self, defensive=()):
            """First snapshot stores 60/40 as target; then targets become 50/50."""
            self.collect()
            conn = collector.get_db()
            conn.execute("UPDATE instrument_groups SET initial_weight_pct=50, group_label='global_beta'")
            for symbol in defensive:
                conn.execute("UPDATE instrument_groups SET group_label='defensive' WHERE yahoo_symbol=?", (symbol,))
            conn.commit()
            conn.close()
            return self.collect()

        def approve(self, as_of):
            return self.api.post(f"/api/approve/{as_of}?execute=true")

    e = Env()
    e.t212, e.options, e.vix, e.clock = t212, options, vix, clock
    return e


# ── Deposits ──────────────────────────────────────────────────────────────────

def test_reported_deposit_is_not_a_return(env):
    env.collect()
    env.t212.transactions = [
        {"type": "DEPOSIT", "amount": 200, "currency": "GBP", "reference": "d1",
         "dateTime": (env.clock["now"] + timedelta(minutes=5)).isoformat()},
        {"type": "INTEREST_ON_FREE_CASH", "amount": 1, "currency": "GBP", "reference": "i1",
         "dateTime": (env.clock["now"] + timedelta(minutes=6)).isoformat()},
    ]
    env.t212.cash = 201
    snap = env.collect()
    assert snap["portfolio_value"] == 1201
    assert snap["net_deposits"] == 200                     # second page is read too
    assert snap["portfolio_return_pct"] == 0.08   # 1 of interest on ~1,183
    assert snap["benchmark_twin_value"] == 1200
    assert snap["ahead_of_twin"] == 1
    assert snap["pending_cash_changes"] == []
    assert env.collect()["net_deposits"] == 200            # not imported twice


def test_unreported_deposit_is_asked_about(env):
    env.collect()
    env.t212.cash = 200
    snap = env.collect()
    assert snap["pending_cash_total"] == 200
    assert snap["drawdown_pct"] == 0
    assert env.api.post("/api/cash-flows/confirm", json={"expected_total": 150}).status_code == 409
    assert env.api.post("/api/cash-flows/confirm", json={}).status_code == 400
    assert env.api.post("/api/cash-flows/confirm", json={"expected_total": 200}).status_code == 200
    snap = env.api.get("/api/latest-snapshot").json()
    assert (snap["portfolio_return_pct"], snap["pending_cash_total"], snap["net_deposits"]) == (0, 0, 200)


def test_dismissed_change_counts_as_performance(env):
    env.collect()
    env.t212.cash = 200
    env.collect()
    env.api.post("/api/cash-flows/dismiss", json={"expected_total": 200})
    snap = env.api.get("/api/latest-snapshot").json()
    assert snap["portfolio_return_pct"] == 20 and snap["pending_cash_total"] == 0


def test_drawdown_respects_the_answer(env):
    env.collect()
    env.t212.qty["AAAl_EQ"] = 50.0              # 100 of value disappears
    assert env.collect()["drawdown_pct"] == 0   # might be a withdrawal
    env.api.post("/api/cash-flows/dismiss", json={"expected_total": -100})
    assert env.collect()["drawdown_pct"] == -10


def test_t212_record_replaces_manual_entry(env):
    env.collect()
    env.t212.cash = 200
    when = env.clock["now"] + timedelta(minutes=30)
    env.collect()
    env.api.post("/api/cash-flows/confirm", json={"expected_total": 200})
    env.t212.transactions = [{"type": "DEPOSIT", "amount": 200, "currency": "GBP",
                              "reference": "late", "dateTime": when.isoformat()}]
    assert env.collect()["net_deposits"] == 200


def test_manual_flow_validation_and_delete(env):
    env.collect()
    for bad in ({}, {"date": "x", "amount": 1}, {"date": "2026-01-01", "amount": 0},
                {"date": "2099-01-01", "amount": 5}, {"date": "2026-01-01", "amount": "nan"}):
        assert env.api.post("/api/cash-flows", json=bad).status_code == 400
    created = env.api.post("/api/cash-flows", json={"date": "2026-01-01", "amount": 5}).json()
    assert env.api.delete(f"/api/cash-flows/{created['id']}").status_code == 200
    assert env.api.delete(f"/api/cash-flows/{created['id']}").status_code == 404


def test_cash_failure_saves_nothing(env):
    env.t212.cash_ok = False
    assert env.api.post("/api/collect").status_code == 503
    assert env.api.get("/api/latest-snapshot").status_code == 404


def test_upgrade_backs_up_and_corrects_history(env, tmp_path, monkeypatch):
    path = tmp_path / "old.db"
    monkeypatch.setattr(collector, "DB_PATH", str(path))
    collector.init_db()
    conn = sqlite3.connect(path)
    for column in ("money_weighted_return_pct", "benchmark_return_pct", "benchmark_twin_value",
                   "net_deposits", "execution_started_at"):
        conn.execute(f"ALTER TABLE snapshots DROP COLUMN {column}")
    positions = [{"t212_ticker": "AAAl_EQ", "symbol": "AAA.L", "quantity": 100, "current_price": 10}]
    for i, (value, cash, pct) in enumerate([(1000, 0, 0), (1200, 200, 20)]):
        conn.execute("INSERT INTO snapshots (as_of, portfolio_value, cash, portfolio_return_pct, positions_json) "
                     "VALUES (?,?,?,?,?)", (f"2026-06-0{i + 1}T20:00:00Z", value, cash, pct, json.dumps(positions)))
    conn.commit()
    conn.close()

    collector.init_db()
    collector.rebuild_performance()
    backup = sqlite3.connect(f"{path}.pre-v3.1.bak")
    assert backup.execute("SELECT MAX(portfolio_return_pct) FROM snapshots").fetchone()[0] == 20
    backup.close()
    env.api.post("/api/cash-flows/confirm", json={"expected_total": 200})
    assert env.api.get("/api/latest-snapshot").json()["portfolio_return_pct"] == 0


def test_pie_cash_first_counted_is_not_a_gain(env):
    env.collect()
    conn = collector.get_db()
    conn.execute("UPDATE snapshots SET metadata_json='{}'")
    conn.commit()
    conn.close()
    env.t212.pie_cash = 50
    snap = env.collect()
    assert (snap["cash"], snap["portfolio_return_pct"], snap["pending_cash_total"]) == (50, 0, 0)


# ── Plans and approval ────────────────────────────────────────────────────────

def test_plan_executes_once_and_starts_cooldown(env):
    plan = env.plan()
    assert plan["rebalance_needed"] and plan["execution_mode"] == "direct"
    result = env.approve(plan["as_of"]).json()
    assert result["executed"] and [o["quantity"] for o in env.t212.orders] == [-10, 10]
    assert env.approve(plan["as_of"]).status_code == 409
    assert len(env.t212.orders) == 2
    assert "Cooldown" in env.collect()["rebalance_reason"]


def test_latest_and_replaced_and_old_plans_are_refused(env):
    plan = env.plan()
    assert env.approve("latest").status_code == 400
    newer = env.collect()
    assert env.approve(plan["as_of"]).status_code == 409
    env.clock["now"] += timedelta(hours=97)
    assert env.approve(newer["as_of"]).status_code == 409
    assert env.t212.orders == []


def test_dry_run_sends_nothing(env):
    env.plan()
    result = env.api.post("/api/approve/latest").json()
    assert result["approved"] and not result["executed"] and env.t212.orders == []


def test_timeout_stops_everything_and_cannot_be_repeated(env):
    plan = env.plan()
    env.t212.order_error = "timeout"
    result = env.approve(plan["as_of"]).json()
    assert len(env.t212.orders) == 1            # no retry, no further orders
    assert result["executed"] and "didn't confirm" in result["note"]
    assert env.approve(plan["as_of"]).status_code == 409


def test_rejected_orders_can_be_tried_again(env):
    plan = env.plan()
    env.t212.order_error = "reject"
    assert not env.approve(plan["as_of"]).json()["executed"]
    env.t212.order_error = None
    assert env.approve(plan["as_of"]).json()["executed"]


def test_pie_receives_the_plan_and_starts_cooldown(env):
    env.t212.in_pie = True
    plan = env.plan()
    assert plan["execution_mode"] == "pie"
    preview = env.api.post("/api/push-to-pie", json={"preview": True}).json()
    assert env.api.post("/api/push-to-pie", json={}).status_code == 400
    assert env.approve(plan["as_of"]).json()["executed"]
    sent = env.t212.pie_updates[0]
    assert sent["instrumentShares"] == plan["pie_shares"] == preview["shares"] == {"AAAl_EQ": 0.5, "BBBl_EQ": 0.5}
    assert sent["goal"] == 0 and "endDate" not in sent
    assert "Cooldown" in env.collect()["rebalance_reason"]


@pytest.mark.parametrize("held, expected", [
    ({"A": 10, "B": 10}, "pie"), ({"A": 10, "B": 0}, "blocked"),
    ({"A": 0, "B": 0}, "direct"), ({"A": None, "B": None}, "pie"),
])
def test_execution_mode(held, expected):
    positions = [{"symbol": s, "quantity": 10, "pie_quantity": q} for s, q in held.items()]
    actions = [{"symbol": "A"}, {"symbol": "B"}]
    assert collector._execution_mode(positions, actions, True, {}) == expected
    assert collector._execution_mode(positions, actions, False, {}) == "direct"


# ── Extreme volatility ────────────────────────────────────────────────────────

def test_extreme_vix_still_allows_reducing_risk(env):
    env.vix["now"] = 45
    plan = env.plan(defensive=["BBB.L"])        # overweight risk, underweight defensive
    assert [(a["action"], a["symbol"]) for a in plan["suggested_actions"]] == [("SELL", "AAA.L"), ("BUY", "BBB.L")]


def test_extreme_vix_blocks_adding_risk(env):
    env.vix["now"] = 45
    plan = env.plan(defensive=["AAA.L"])        # overweight defensive, underweight risk
    assert not plan["rebalance_needed"] and plan["suggested_actions"] == []
    assert "paused" in plan["rebalance_reason"]


def test_api_is_local_only():
    assert collector.BIND_HOST == "127.0.0.1"
