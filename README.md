# NIFTY 50 Intraday Decision Portal v2 — Yahoo Finance

This version replaces the demo market-data provider with **Yahoo Finance via `yfinance`**.

## Architecture

Yahoo Finance / yfinance
→ 5-minute OHLCV for NIFTY 50 + NIFTY index
→ completed-candle filter
→ 15-minute regime classification
→ 5-minute 15-factor scoring
→ risk/position sizing
→ 10×5 heatmap
→ read-only trade setup details

## Important data note

This is a decision-support/research tool, not an exchange-grade market-data terminal. Yahoo Finance data can be delayed, missing, rate-limited, or temporarily unavailable. The portal therefore fails closed:

**STALE / ERROR = DO NOT TRADE**

It never places orders.

## Strategy timeframes

- **15-minute:** market regime filter
- **5-minute:** setup and factor scoring
- **Completed 5-minute candle:** signal calculations
- Portal refresh: every 5 minutes

## 15 factors

1. VWAP
2. EMA 20/50 alignment
3. EMA slope
4. ADX / +DI / -DI
5. RSI momentum
6. Relative strength vs NIFTY
7. Relative volume
8. Opening-range breakout
9. Trigger volume
10. Market structure
11. Mean deviation / Z-score
12. ATR volatility quality
13. 15-minute regime alignment
14. Candle confirmation
15. VWAP distance in ATR

The weights total 100 before regime-conflict penalties.

## Risk

Account size: ₹2,30,000

Hard maximum account risk:
1% = ₹2,300 per trade

Planned scanner risk:
90% of maximum = ₹2,070

Position quantity is calculated from:
planned risk / per-share stop distance

If the calculated quantity is zero, the stock is prevented from becoming an actionable setup.

## Run on Windows

From the project folder:

```bat
run_portal.bat
```

Then open:

http://127.0.0.1:8030

Or manually:

```bat
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
cd app
python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

## Yahoo Finance ticker mapping

Indian equities are requested as `<SYMBOL>.NS`, e.g.:

- RELIANCE → RELIANCE.NS
- INFY → INFY.NS
- HDFCBANK → HDFCBANK.NS

NIFTY 50 index:
`^NSEI`

The project keeps the NIFTY 50 universe supplied in the original portal. If the official index constituent list changes, update `NIFTY50` in `app/config.py`.

## Production considerations

For a serious live intraday workflow, a broker/exchange market-data feed is preferable to Yahoo Finance because it provides better control over latency, continuity, and market-data entitlements. The strategy engine is separated from the provider so the feed can later be swapped without redesigning the portal.


## v3 fixes
- Increased Yahoo history from 5d to 10d. Five days can be insufficient for a 15-minute regime warm-up.
- 15-minute regime now requires 35 completed 15-minute bars rather than 55.
- Yahoo downloads are batched in groups of 10 with an individual-ticker fallback.
- UI now shows Yahoo interval/period and the count of feed errors.
- Stock detail shows the calculation/data reason when no trade setup is available.
- Still uses completed 5-minute candles only.

## v4 fix
- Corrected the NIFTY 50 symbol `ADANIENTERPRISES` to the official NSE/Yahoo symbol `ADANIENT`.
- Added an explicit NSE-to-Yahoo symbol map for symbols containing punctuation.
- The current NIFTY 50 universe matches the constituent symbols shown by NSE, including `ADANIENT` and `TMPV`.


## v5 critical launch fix
If the console still says `ADANIENTERPRISES.NS`, you are running an older copy/process. v5 uses `ADANIENT.NS` and prints the full Yahoo symbol list at startup. v5 runs on port 8010 specifically to prevent an old server on port 8000 from being mistaken for the new build.
Open http://127.0.0.1:8010/ after starting v5.


## v6 launch diagnostics

This build deliberately uses port **8030** so an older portal process on port 8000 cannot be mistaken for this version. `run_portal.bat` checks the project files for the obsolete `ADANIENTERPRISES` symbol, prints the exact project directory, and opens the correct URL automatically.

If the console ever reports `ADANIENTERPRISES.NS`, that message is not coming from v6; it means an older project/process is being launched.


## v7 refresh / market-state fixes
- Fixed the 15:30 IST boundary: the portal now reports MARKET CLOSED instead of incorrectly flagging the final Yahoo candle as stale.
- During the live session, Yahoo data is considered stale only after 12 minutes.
- Manual Refresh now visibly shows `Refreshing…`, disables the button while running, bypasses browser cache, catches HTTP/network failures, and restores the button.
- Automatic 5-minute polling bypasses browser cache.
- Outside market hours the portal blocks intraday trade interpretation rather than treating old data as live.

## v8
Fixed a JavaScript syntax error introduced in v7 that prevented the grid from rendering and made the refresh button appear non-functional. Runs on port 8040 to avoid stale old server instances.


## v13 data-pipeline diagnostics
- Explicit NSE-session 15-minute aggregation from completed 5-minute candles.
- Partial 15-minute buckets are excluded unless all 3 underlying 5-minute bars exist.
- Regime calculation reports 5m input, session 5m, resampled 15m, and valid 15m counts.
- Per-stock Yahoo 5m bar counts/latest timestamps are printed at refresh.
- Portal version corrected to v13.
- Runs on port 8050 to avoid old server collisions.

## v10 fix
- Fixed a frontend JavaScript error in v13: the script attempted to update `#diag`, but the element was missing from the HTML.
- Added the diagnostics display and defensive error reporting.
- Version marker corrected to v10.

## v11 regime fix
- Root cause: Yahoo's ^NSEI index feed can have zero volume. The v13/v10 regime required NIFTY VWAP, making every 15-minute row invalid.
- NIFTY regime no longer requires VWAP/volume. It uses close vs EMA20, EMA20/EMA50, EMA20 slope, ADX/DI, and RSI.
- RSI now handles zero-loss/zero-gain windows correctly instead of returning NaN.
- 15-minute aggregation uses left-closed 5-minute groups so 09:15/09:20/09:25 form the 09:30 candle and 15:15/15:20/15:25 form the 15:30 candle.
- Stock-level VWAP and relative-volume factors remain unchanged.


## v13 stock-scoring fix
- Fixed the critical bug where stock scoring dropped all NIFTY benchmark rows because Yahoo's ^NSEI feed can have zero volume and therefore NaN VWAP.
- NIFTY benchmark now drops only on `close`/`ret60`, which are the fields actually needed for relative strength.
- Stock rows still require the full indicator set needed by the 15-factor model.
- Stock VWAP falls back to session typical-price mean if a stock has zero-volume rows.
- Detail panel shows calculation notes when a stock cannot be scored.
- Frontend/backend version markers updated to v13.

## v13 auto-refresh fix
- The v12 browser timer called GET /api/market every 5 minutes, which only read the cached snapshot.
- v13 automatically calls POST /api/refresh every 5 minutes, which actually fetches fresh Yahoo Finance data, then reloads the grid.
- Uses a recursive timer so refresh requests cannot overlap if Yahoo takes longer than expected.
- UI now distinguishes Yahoo candle age from the last successful portal refresh.
