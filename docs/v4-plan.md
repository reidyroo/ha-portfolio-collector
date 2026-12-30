# Portfolio Collector v4 plan

Status: v3.1 built, awaiting review. Based on v3.0.4.

## Goal

A savings-and-investing assistant that takes about ten minutes to set up, checks the portfolio daily, and only asks for attention when there is something to decide.

It should:

1. Beat one chosen benchmark after costs, measured fairly despite monthly deposits.
2. Keep regular investing (pound-cost averaging) as the engine of long-term growth.
3. Reduce exposure when trends break, and add to it when trends are strong.
4. Never trade without a person approving the exact trades.

Beating the benchmark is the objective, not something the design can promise. The app must therefore show plainly whether each part of the strategy is helping, and make it easy to switch off the parts that aren't.

## What has to be fixed first

These are in the current code, and v4 would inherit them.

| Problem | Effect | Where |
|---|---|---|
| Return is today's value against the first snapshot's value, ignoring deposits | Deposits count as profit. Start with £1,000, add £200 six times in a flat market, and the app reports +120% | `collector.py`, `compute_snapshot` |
| Drawdown and the 21-day rally use the same raw value | Deposits hide real falls and look like rallies, so the defensive rules can fail to trigger | same |
| A pie push sends the base targets, not the momentum and tail-risk adjusted weights in the trade plan | What you approve is not exactly what is sent | `_pie_target_shares_from_positions` |
| A pie rebalance returns before it is recorded as executed | The 21-day cooldown never starts for pie accounts | `approve_rebalance` |
| VIX above the "extreme" level blocks all rebalancing | The app cannot defend in the conditions where defence matters most | `_compute_rebalance` |
| Approval always acts on the "latest" snapshot | If a new snapshot arrives after you review, you approve a plan you haven't seen | `rest_command.approve_and_execute_rebalance` |
| The API has no login and is open on the host network | Any device on the home network can call it, including the trade endpoints | `config.yaml`, `collector.py` |
| S&P 500, FTSE and Dow figures are price-only, and US figures are in dollars | Not comparable with a sterling portfolio that receives dividends | `BENCHMARKS` |

**Outside constraint:** Trading 212 has [deprecated its Pies API](https://docs.trading212.com/api/pies-(deprecated)). It still works but "won't be further supported and updated". The app currently executes through a pie whenever it finds one, so v4 should trade holdings directly.

## Measuring performance fairly

Three numbers replace the current set of returns and alphas:

- **Strategy return (time-weighted):** removes the effect of deposits. This is the one to compare with the benchmark.
- **Your return (money-weighted):** what your money earned, given when you paid it in.
- **Benchmark twin, in pounds:** a virtual account that puts every deposit into the benchmark on the same day. "You have £X; the benchmark would have given you £Y."

The twin is the headline, because it gives a fair answer while you keep adding money every month.

How it works:

- Deposits and withdrawals come from T212's [transactions endpoint](https://docs.trading212.com/api/historical-events/transactions), stored in a new ledger. Interest and fees count as performance, not deposits.
- **To confirm:** whether practice-account top-ups appear in that endpoint. If not, the app spots an unexplained cash jump and asks "Was this a £200 deposit?" Past deposits can be entered in the wizard.
- History is rebuilt from existing snapshots and the ledger, so the current track record is kept.
- One benchmark, chosen in setup: an accumulating global equity ETF priced in pounds, so dividends and currency are included on both sides.

## Strategy: three layers

| Layer | Job | Starting size | Trades |
|---|---|---|---|
| **Core** | Long-term growth from broad ETFs | 80–100% | Mostly from deposits; rarely sells |
| **Swing** | Short-term gains and quick exits | 0% until proven, then at most 20% | When daily signals change |
| **Defence** | Limit large falls | Part of the risk level | When trends break |

All thresholds below are starting points for back-testing, not settled values.

**Deposits first.** Each month's deposit goes to whatever is furthest below target. This keeps the portfolio balanced with few or no sales. Rebalancing sales are suggested only when drift exceeds a band.

**Dip-buying without waiting.** The deposit is always invested on schedule, tilted toward holdings that have fallen below target. Money is not held back for a dip. [AQR's study](https://www.aqr.com/insights/research/alternative-thinking/hold-the-dip) found that buy-the-dip strategies don't beat simply holding, partly because they work against momentum. Falling prices increase what the deposit buys, provided the long-term trend isn't broken.

**Riding the wave.** The swing layer holds the strongest trending ETFs. It enters on trend and relative strength, and exits on a trailing stop or trend break. Losers are cut quickly and winners are left to run. Signals use daily closing prices, not intraday data.

**Defending.** A broken long-term trend, a real drawdown (deposits excluded) or a volatility spike moves the portfolio to a lower risk level in steps. High VIX will block *adding* risk but never block *reducing* it. Re-entry has its own rule, because getting back in late is the main cost of defence.

"Short action" is read here as short-term trades. Betting on falling prices is out of scope: this app works with T212 Invest and ISA accounts, so defence means moving to bonds or cash.

## Where AI helps

| Use | Tool | Role |
|---|---|---|
| Explain the daily review and each proposed trade in plain English | Ollama | On from v4.0, optional |
| Answer "why are you suggesting this?" from stored data | Ollama | v4.2 |
| Summarise news and flag risks for holdings | Ollama plus a news feed | v4.2, information only |
| Forecast volatility and returns | Separate time-series model (e.g. Chronos) on the AI server | v4.2, scored silently first |

- **Ollama runs language models, which should not predict prices.** Forecasting needs a dedicated time-series model running beside it.
- **Expect little from return forecasts.** [One study of global daily returns](https://arxiv.org/html/2511.18578v1) found off-the-shelf models did worse than conventional machine learning. [Another](https://arxiv.org/pdf/2606.27100) found only small, sparse gains over assuming no change. Volatility is a more promising target, and it feeds position sizing directly.
- **AI never creates or changes an order.** Fixed rules calculate every trade. AI output must follow a [set format](https://docs.ollama.com/capabilities/structured-outputs), and numbers in its text are checked against the data.
- **If the AI server is off, everything else keeps working** with template text.

## Setup wizard

The wizard opens inside Home Assistant (using [ingress](https://developers.home-assistant.io/docs/apps/presentation)), so Home Assistant handles the login. No YAML editing, terminal commands or manual group assignment.

1. **Connect:** paste the T212 key and secret, choose practice or live, and test the connection.
2. **When will you need this money?** Under 3 years, 3–7, or 7+.
3. **If it fell 20%, what would you do?** Sell, wait, or buy more.
4. **How much will you add, and when?** Amount and day of the month.
5. **How hands-on do you want to be?** Core only, or core plus swing.
6. **Choose a portfolio:** three ready-made options (Cautious, Balanced, Growth), each with its holdings, costs and worst historical fall. "Keep my current holdings" is a fourth option, grouped automatically.
7. **Notifications:** choose a phone and send a test message.

Answers 2 and 3 set one risk level, which replaces the phases, weight modes and guard-rail settings. The 23 add-on options drop to the T212 credentials plus an Advanced page.

## Daily use

```
After market close   Collect data, update the ledger, check signals
        |
Nothing to do?       No notification. The dashboard says "On track"
        |
Something to do?     Phone notification: what, why, cost, expiry
        |
You review           Approve / Skip / Remind me tomorrow
        |
Market open          Re-check prices, place orders, confirm the result
```

- **Four notification types:** deposit ready to invest, rebalance due, defensive move, and something is broken. A weekly summary is optional.
- **Approval is tied to one exact plan.** Each has its own ID, expires, and can be used only once. If prices have moved beyond a set limit at execution, the app asks again.
- **No accidental repeats.** T212 warns that repeated order requests [can create duplicate orders](https://docs.trading212.com/api/orders/placemarketorder). The app records each order before sending, and after a timeout checks T212 instead of resending.
- **Live trading is a separate switch** with limits on order size and daily turnover, plus a "pause everything" button.

**Three screens** replace five dashboard tabs: **Today** (status, you against the benchmark twin, pending decision), **Portfolio** (holdings against target), and **Results** (performance and whether each layer is helping). A small set of Home Assistant sensors remains for automations.

## Releases

Each release is usable by itself.

### v3.1 — Numbers you can trust
- Deposit ledger, time-weighted and money-weighted returns, benchmark twin, history rebuild.
- Fix the drawdown, cooldown, VIX, plan-matching and approval problems above.
- Close the open API.
- Automated tests on GitHub for returns, plans and orders. There are none today.

**Done when:** a deposit in a flat market shows a 0% strategy return, and results match a hand-checked example.

### v4.0 — Simple
- Setup wizard, three screens, phone approvals, one risk level.
- Deposit-first investing, and direct orders instead of pies.
- Split the single 3,800-line `collector.py` into data, performance, strategy, orders and web parts.
- Automatic migration that backs up the database first and keeps the old settings.
- Plain-English explanations from Ollama if it is configured.

**Done when:** a fresh install reaches its first daily review without YAML or a terminal, and a full cycle completes on the practice account.

### v4.1 — Swing and defence
- Back-testing with realistic costs, tested on periods not used for tuning.
- Swing and stepped defence run in **shadow mode**: tracked as virtual accounts, with no orders.

**Done when:** each layer has a back-test report and at least three months of shadow results.

### v4.2 — AI analysis
- News and risk summaries, "why?" questions, and volatility and return forecasts in shadow mode.

**Done when:** every forecast is scored against a simple baseline.

### Rule for switching a layer on
A layer can trade only if, after costs, it improved return or reduced the largest fall compared with core alone, in both the back-test and shadow mode. Three months is too short to prove skill, so a new layer starts small and is reviewed quarterly. If it falls behind, the app recommends turning it off.

## Risks

| Risk | Response |
|---|---|
| Swing trading loses to simply holding the benchmark | Shadow mode first, 20% cap, separate scorecard |
| Holdings inside a pie can't be sold directly | Guided one-time move out of the pie, tried on the practice account first |
| Yahoo prices are unofficial and can fail | Use T212 prices for valuation, check data age, make no plan from stale data |
| T212's API is in beta | Keep it behind one module, tested against recorded responses |
| Practice fills are better than live ones | Include spread and currency costs in all results |
| Smaller Home Assistant devices struggle with back-tests | Run back-tests and forecasts on the AI server |

## Decisions

1. **Benchmark:** FTSE All-World, measured with `VWRP.L` (accumulating, in pounds).
2. **Pies:** dropped. Holdings become direct ETF positions and this app manages the allocation. Trading 212 won't show it as a pie.
3. **AI server:** Ollama on Linux with an RTX 3060 (12 GB). That suits a quantised language model of roughly 7–14 billion parameters, with a small time-series model run beside it or in turn.

Still open:

4. **Swing cap:** 20% (recommended), or lower?
5. **Audience:** just you, or other people too? The repository is public, and wider use needs more setup testing.

This is a hobby project and not financial advice.
