# Changelog

All notable changes to the Portfolio Collector add-on are documented here.

---

## [3.1.0] — 2026-12-30

Returns you can trust, and safer trading. **Update the add-on and re-sync
`packages/portfolio.yaml` and `lovelace/dashboard.yaml` together**: the old
package approves "latest", which v3.1 refuses to execute.

### Added
- **Deposit ledger** — deposits and withdrawals are imported from Trading 212.
  Changes it doesn't report are shown as "Was this a deposit?" to confirm.
- **Benchmark twin** — what the same deposits would be worth in FTSE All-World
  (`VWRP.L`: accumulating, in GBP). Change it with `benchmark_symbol`.
- **Money-weighted return**, `/api/performance` and `/api/cash-flows`.
- Automated tests, run on every pull request.

### Fixed
- **Deposits counted as profit.** Returns are now time-weighted and existing
  history is recalculated. The old database is kept as
  `/data/portfolio.db.pre-v3.1.bak`.
- **Deposits hid falls** and looked like rallies to the defensive rules.
- **Pie updates sent different weights** from the plan on screen.
- **Pie updates never started the cooldown.**
- **Extreme VIX blocked all trades.** It now blocks adding risk only.
- **A timed-out order was resent** under other tickers, which could trade
  twice. The batch now stops and asks you to check Trading 212.
- **A failed cash lookup counted as £0.** The snapshot is now abandoned.
- Cash inside pies is included in the portfolio value.

### Changed
- Executing needs the exact plan you reviewed. Each plan works once and
  expires after 96 hours.
- **The API only accepts connections from the Home Assistant machine.**
  `http://<HA-IP>:8000` no longer works from other devices.
- `/api/push-to-pie` previews, or sends a plan by its `as_of`.

---

## [3.0.4] — 2026-12-30

### Fixed
- **Pie update with no goal** — a null `goal` is now sent as `0`, because
  T212's pie-update endpoint rejects null.
- **Pie update end date** — `endDate` is now sent as UTC with a `Z` suffix,
  because T212 can reject the timezone offset it returns. Unparseable dates
  are omitted and logged.

---

## [2.9.12] — 2026-05-14

### Fixed
- **Donut configuration error** — `ignore_history: true` is not valid on
  `chart_type: donut` and caused a configuration error. Reverted. The brief
  loading spinner on the donut is a known apexcharts-card behaviour for donut
  charts and is not configurable without switching to a different card type.

---

## [2.9.11] — 2026-05-14

### Fixed
- **Donut chart spinner** — apexcharts-card was querying the HA recorder for
  historical data on all 5 group-weight sensors before rendering the donut, causing
  a visible loading delay on every page load.  Added `ignore_history: true` to the
  Portfolio Composition card so it reads current sensor state only.

---

## [2.9.10] — 2026-05-14

### Fixed
- **Configuration errors resolved** — `span.start` only accepts keywords (`day`,
  `week`, `month`, `year`), not arbitrary date strings. Reverted all four charts
  to `graph_span: 90d`. The left side of the chart will show empty space until 90
  days of data has accumulated; x-axis tick spacing (`tickAmount: 6`) is retained.

---

## [2.9.9] — 2026-05-14

### Fixed
- **Configuration error from Jinja2 in span.start** — apexcharts-card processes
  `span.start` in JavaScript, not through HA's template engine, so the Jinja2
  template introduced in 2.9.8 was passed as a literal string and failed date
  parsing.  Replaced with a static `"2026-04-07"` date string.  The chart grows
  from purchase date; when the portfolio reaches 90 days old (2026-07-06) swap
  `span` for `graph_span: 90d` to switch to a rolling window.

---

## [2.9.8] — 2026-05-14

### Fixed
- **Chart start date now actually works** — `apex_config: xaxis: min` is overridden
  by apexcharts-card's internal time-range management and was being ignored.
  Switched all four history charts to use `span: start/end` instead of `graph_span`,
  which is the correct apexcharts-card mechanism for controlling the displayed range.
  `span.start` is a Jinja2 template that returns `purchase_date` while the portfolio
  is under 90 days old, then automatically switches to `now - 90d` so the rolling
  window kicks in without any config change.

---

## [2.9.7] — 2026-05-14

### Changed
- **Chart start date reads from config** — `purchase_date` is now included in the
  snapshot response.  A new `sensor.portfolio_chart_start_ms` template sensor
  converts it to epoch milliseconds, and all four history charts reference that
  sensor via `apex_config: xaxis: min` instead of a hardcoded timestamp.  Changing
  `purchase_date` in the add-on config takes effect on the next collect without
  touching the dashboard.

---

## [2.9.6] — 2026-05-14

### Fixed
- **Chart x-axis anchored to purchase date** — all four history charts (Portfolio
  Value, Return History, Alpha History, VIX) now set `apex_config: xaxis: min` to
  the portfolio purchase date (2026-04-07, epoch `1775520000000`).  For the first
  90 days the chart starts at April 7 and grows rightward; once the rolling 90-day
  window moves past that date the anchor becomes irrelevant and the charts
  automatically switch to a standard 90-day rolling view.

---

## [2.9.5] — 2026-05-14

### Fixed
- **Benchmarks tab x-axis** — Alpha History and VIX charts now render 6 evenly-spaced
  tick marks distributed across the full available width (`apex_config: xaxis:
  tickAmount: 6`), replacing the irregular calendar-driven ticks that clustered dates.
- **VIX chart fill visibility** — increased area-fill `opacity` from `0.2` to `0.55`
  so the red fill is clearly visible and the dashed grid lines no longer appear to
  render in front of the series.

---

## [2.9.4] — 2026-05-14

### Fixed
- **Portfolio Composition donut restored** — reverted erroneous removal of
  `_2` suffix from group-weight sensor `unique_id` values.  The suffix was
  intentional: those entities were already registered in HA under
  `sensor.portfolio_group_weight_*` (entity_id derived from name) and
  stripping the suffix orphaned them, causing the donut to show 0% for all
  groups.  The `_2` unique_ids are restored and the entities remain stable.

---

## [2.9.3] — 2026-05-14

### Fixed
- **Chart N/A and zoom cursor** — `apex_config: xaxis: min: ~` (YAML null)
  caused ApexCharts to treat the x-axis minimum as epoch 0 (1970), breaking
  the time-range calculation for all four history charts (Portfolio Value,
  Return History, Alpha History, VIX).  Removed the blocks; apexcharts-card
  auto-detects the window from `graph_span` correctly without them.

---

## [2.9.2] — 2026-05-14

### Fixed
- **Donut chart N/A** — group-weight template sensors (`portfolio_group_weight_*`)
  had `unique_id` values with a `_2` suffix.  When HA already held the base
  entity-ids from a previous install the new definitions were registered as
  `sensor.portfolio_group_weight_*_2`, a different entity-id from what the
  dashboard donut chart referenced, causing all five segments to show N/A.
  Reverted unique_ids to canonical names; a HA Core restart after syncing
  `packages/portfolio.yaml` resolves the mapping.
- **Stale `2.7.3` version strings** in `collector.py` (`FastAPI` constructor,
  snapshot dict, health endpoint) updated to match the running version.

---

## [2.0.0] — 2026-05-01

### Changed — breaking
- **T212 is now the source of truth.** The `holdings:` array has been removed
  from `config.yaml`. Positions, quantities and prices are fetched live from
  T212 on every snapshot. No manual holdings list is needed.
- `POST /api/sync-from-t212` endpoint removed — auto-sync happens on every
  `POST /api/collect`.
- Snapshot now raises HTTP 503 (rather than using stale fallback data) when
  the T212 API is unreachable.

### Added
- **Instrument catalog** — `GET /api/v0/equity/metadata/instruments` is fetched
  from T212 and cached in SQLite (`instrument_catalog` table). Used to derive
  Yahoo Finance symbols from exchange codes and to detect GBX (pence) instruments.
- **Reliable pence handling** — uses `currencyCode == "GBX"` from the catalog
  rather than heuristic price comparisons. Affects both T212 and Yahoo prices.
- **ISA compact ticker resolution** — handles both `VWRLl_EQ` and `VWRL_EQ`
  formats returned by T212 ISA accounts, resolving them to canonical tickers.
- **Group labels in SQLite** — new `instrument_groups` table stores group
  assignments. New instruments default to `unassigned` and trigger an HA
  notification prompting assignment.
- **Group manager UI** — FastAPI serves a HTML page at `/groups` (linked from
  the HA sidebar ingress panel). Dropdowns auto-save on change.
- **Snapshot sanity check** — new `max_snapshot_change_pct` option (default 20).
  Snapshots whose portfolio value deviates by more than this percentage from the
  previous snapshot are rejected and not written to the database.
- **Phase change** — `POST /api/set-phase` now auto-enables `use_group_weights`
  and resets the rebalance cooldown.
- `GET /api/groups` — list all instrument group assignments.
- `POST /api/groups/{ticker}` — update group label for an instrument.
- `GET /api/catalog/status` — catalog cache info (age, TTL, instrument count).
- `POST /api/catalog/refresh` — force catalog re-fetch bypassing TTL.
- `catalog_cache_ttl_sec` config option (default 3600).
- `unassigned_count` in snapshot response and `sensor.portfolio_value` attributes.

### Migration from v1.6.x
On first boot, `instrument_groups` is automatically seeded from any `holdings`
array still in options.json (preserving group labels). Historical snapshots are
untouched. The `holdings:` key in options.json is ignored by v2.0.0 and can be
removed from the add-on Configuration UI.

---

## [1.6.2] — 2026-04-28

### Added
- **`GET /api/snapshots?summary=true`** — lightweight list returning only
  `as_of` + `portfolio_value` for each snapshot; no JSON parsing overhead.
  Use this to quickly spot corrupt/rogue values in history.
- **`DELETE /api/snapshots?date=YYYY-MM-DD`** — delete all snapshots for a
  given date. Useful for removing corrupt records caused by bad syncs or
  data errors without needing direct database access.

---

## [1.4.0] — 2026-04-22

### Added
- **ETF group definitions** — holdings are tagged with one of five groups:
  `momentum_core`, `global_beta`, `regional_satellite`, `defensive`,
  `optional_factor`. Group allocations and labels are defined as module-level
  constants (`GROUP_ALLOCATIONS`, `GROUP_LABELS`).
- **Group-based weight derivation** — new `use_group_weights` option (default
  `false`). When enabled, individual target weights are derived from group
  allocations (equal split within each group) instead of per-holding
  `target_weight` values.
- **`group_summary` in snapshot** — every snapshot now includes a per-group
  summary of actual vs target allocation. Derived fresh from positions in
  `_row_to_dict` (no DB schema change required).
- **WMA trend score** (`trend_score`) — linearly-weighted moving-average
  momentum signal (dimensionless, 126-bar lookback) added to every holding's
  momentum dict.
- **9-month momentum** (`momentum_9m`) added alongside 12m, 6m, 3m.
- **Blended momentum score** — `mom_scores` now uses 50% WMA trend signal +
  30% 6m momentum + 20% 12m momentum instead of a simple average.
- **CVaR constraint** (`max_cvar_pct`, default 5%) — if portfolio historical
  tail risk exceeds the limit, non-defensive holdings are scaled back and
  weight redistributed to defensive ETFs before trade sizing.
- **Transaction cost filter** (`cost_rate_pct`, default 0.1%) — primary trades
  are skipped when the expected drift-correction benefit ≤ the estimated
  round-trip cost.
- **`numpy` import** added; required by `_wma_trend_score` and
  `_portfolio_cvar`.
- **Dashboard: Group allocation card** — new markdown card in the Holdings view
  shows group-level target vs actual weights with colour-coded delta.
- **Dashboard: Holdings table grouped** — rows are now grouped by
  `group_order` and show the group label in the first column.
- **Dashboard: Momentum table** — new `9m` and `Signal` (WMA trend) columns.

### Changed
- `_compute_rebalance` signature extended with `momentum` and `hist`
  parameters (both backwards-compatible with defaults).
- `load_config` returns four new keys: `use_group_weights`, `max_cvar_pct`,
  `cost_rate_pct`, `group_allocations`, `symbol_groups`.
- `sensor.portfolio_snapshot` `json_attributes` now includes `group_summary`.
- `config.yaml` schema updated with `use_group_weights`, `max_cvar_pct`,
  `cost_rate_pct`, and optional `group` field on each holding.

---

## [1.3.0] — 2026-04-21

### Changed
- **Integer target weights** — after normalising to 100%, target weights are rounded
  to whole numbers using the largest-remainder (Hamilton) method so totals always sum
  to exactly 100%. Eliminates sub-1% positional noise.
- **Integer-boundary rebalance rule** — a holding is queued for trading only when
  its rounded actual weight differs from its integer target by ≥ 2 points (normal)
  or ≥ 3 points (VIX elevated). Single-tick rounding noise never triggers a trade.
- **Self-funding trade list** — after building the primary (drifted) trades, the net
  cash surplus or deficit is absorbed by a single balancing trade on the most
  over/under-weighted untouched holding, so total buys ≈ total sells and no cash
  is left stranded. Balancing trades are flagged `balancing_trade: true` in the
  trade plan.
- **Trade plan shows base and adjusted targets** — table now shows the integer base
  target and the momentum-adjusted trade target separately so the two are not confused.
- **Rebalance reason now lists affected holdings** — e.g.
  `"2 holding(s) crossed integer target: MVOL (1.6%→1%), XDEM (11.2%→10%)"`

### Fixed
- Drift bar chart "Configuration error" — added `ignore_history: true`,
  `extend_to: false`, and `apex_config.xaxis.type: category` so apexcharts-card
  treats the series as categorical rather than time-series data.
- Drift chart now shows diverging vertical bars centred on zero with dotted
  threshold annotation lines at ±15% and per-bar colour coding (green/blue/red/orange).
- Holdings table Target % column now displays as a whole number (no decimal).

---

## [1.1.0] — 2026-04-20

### Added
- **Configurable holdings** — up to 20 ticker/weight pairs editable in the HA
  add-on UI; no file editing required
- **Configurable guard-rails** — drift threshold, VIX thresholds, and
  rebalance cooldown now exposed as add-on options
- **Auto-normalisation** — target weights no longer need to sum to exactly 100%;
  the add-on normalises automatically
- **Live config reload** — weight changes take effect on the next snapshot
  without restarting the add-on
- `GET /api/health` now reports holdings count and add-on version

### Changed
- `host_network: true` added to config — fixes `localhost:8000` connectivity
  from HA core
- Yahoo Finance fetcher now uses `threads=False` (batch) with per-ticker
  fallback and exponential back-off to avoid rate-limiting
- TzCache directed to `/data/yf_cache` — eliminates noisy cache warnings
- `yfinance` version pinned to `>=0.2.54`
- Dockerfile simplified to `python:3.12-slim` — removes dependency on HA
  base images which caused build failures on some hardware

### Fixed
- Add-on build failure caused by `ARG BUILD_FROM` + unavailable HA base image
- `JSONDecodeError` from Yahoo Finance on batch download with parallel threads
- `TzCache` race-condition log spam

---

## [1.0.0] — 2026-04-07

### Initial release
- Daily T212 portfolio snapshot via demo API
- Benchmark tracking: MSCI World (URTH), FTSE 100, S&P 500, DOW, VIX
- 12-1m / 6-1m / 3m price momentum scoring per holding
- EMA 20/50 trend classification (bullish / neutral / bearish)
- Relative strength vs MSCI World proxy
- Drift detection with relative threshold
- VIX regime filter (elevated / high / extreme)
- 21-day rebalance cooldown
- Momentum-adjusted target weights (±10% / ±20% tilt)
- Manual approval gate before any order submission
- SQLite persistence at `/data/portfolio.db`
- FastAPI service on port 8000
- HA REST sensors, input_booleans, automations via package file
- 4-view Lovelace dashboard (Overview, Holdings, Rebalance, Benchmarks)
- 13-ETF default portfolio: VWRL, IWFM, VAGP, XDEM, SSAC, VUSA,
  XWEM, IMEU, IJPN, VFEM, IGLS, IWFQ, MVOL
