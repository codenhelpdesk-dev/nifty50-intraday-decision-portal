"""Robust Yahoo Finance / yfinance market-data provider.

Read-only decision-support feed.
- 5-minute candles
- 10 trading days of history so the 15-minute regime has enough bars
- completed 5-minute candles only
- batched downloads to reduce Yahoo request failures
"""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo
import pandas as pd
import yfinance as yf

from config import NIFTY50

IST = ZoneInfo("Asia/Kolkata")
YF_SUFFIX = ".NS"
INDEX_TICKER = "^NSEI"
PERIOD = "10d"
INTERVAL = "5m"
BATCH_SIZE = 10


# NSE/Yahoo symbol mapping. Display symbols are kept identical to NSE.
YAHOO_SYMBOL_MAP = {
    "ADANIENT": "ADANIENT",
    "ADANIPORTS": "ADANIPORTS",
    "BAJAJ-AUTO": "BAJAJ-AUTO",
    "M&M": "M&M",
}

def yf_symbol(symbol: str) -> str:
    return f"{YAHOO_SYMBOL_MAP.get(symbol, symbol)}{YF_SUFFIX}"


def _clean_one(df: pd.DataFrame) -> pd.DataFrame:
    empty = pd.DataFrame(columns=["open", "high", "low", "close", "volume"])
    if df is None or df.empty:
        return empty

    x = df.copy()

    # yfinance can return either:
    #   ticker -> OHLCV
    # or
    #   OHLCV -> ticker
    if isinstance(x.columns, pd.MultiIndex):
        # At this point the caller should already have selected one ticker.
        # If it still has one level, flatten it.
        if x.columns.nlevels > 1:
            x.columns = x.columns.get_level_values(-1)

    x.columns = [str(c).lower() for c in x.columns]
    needed = ["open", "high", "low", "close", "volume"]

    if not all(c in x.columns for c in needed):
        return empty

    x = x[needed].copy()
    x = x.dropna(subset=["open", "high", "low", "close"])
    x["volume"] = x["volume"].fillna(0)

    idx = pd.DatetimeIndex(x.index)
    if idx.tz is None:
        idx = idx.tz_localize("UTC")
    x.index = idx.tz_convert(IST)
    x = x[~x.index.duplicated(keep="last")].sort_index()

    return x


def _completed_only(x: pd.DataFrame) -> pd.DataFrame:
    if x.empty:
        return x

    now = datetime.now(IST).replace(second=0, microsecond=0)

    # If current time is 12:27, the latest fully completed candle is 12:20.
    current_bucket = (now.minute // 5) * 5
    cutoff = now.replace(minute=current_bucket) - pd.Timedelta(minutes=5)

    return x.loc[x.index <= cutoff]


def _extract_ticker(raw: pd.DataFrame, ticker: str) -> pd.DataFrame:
    if raw is None or raw.empty:
        return pd.DataFrame()

    if not isinstance(raw.columns, pd.MultiIndex):
        # Single ticker response.
        return _completed_only(_clean_one(raw))

    # Prefer ticker-first layout.
    for level in range(raw.columns.nlevels):
        vals = {str(v) for v in raw.columns.get_level_values(level)}
        if ticker in vals:
            try:
                sub = raw.xs(ticker, axis=1, level=level)
                return _completed_only(_clean_one(sub))
            except Exception:
                pass

    return pd.DataFrame()


def _download_batch(tickers: list[str]) -> dict[str, pd.DataFrame]:
    result = {}
    try:
        raw = yf.download(
            tickers=tickers,
            period=PERIOD,
            interval=INTERVAL,
            group_by="ticker",
            auto_adjust=False,
            progress=False,
            threads=True,
            prepost=False,
        )
        for ticker in tickers:
            result[ticker] = _extract_ticker(raw, ticker)
    except Exception:
        for ticker in tickers:
            try:
                raw = yf.download(
                    tickers=ticker,
                    period=PERIOD,
                    interval=INTERVAL,
                    auto_adjust=False,
                    progress=False,
                    threads=False,
                    prepost=False,
                )
                result[ticker] = _extract_ticker(raw, ticker)
            except Exception:
                result[ticker] = pd.DataFrame()

    return result


def download_all() -> dict[str, pd.DataFrame]:
    tickers = [INDEX_TICKER] + [yf_symbol(s) for s in NIFTY50]
    result = {}

    for i in range(0, len(tickers), BATCH_SIZE):
        result.update(_download_batch(tickers[i:i+BATCH_SIZE]))

    return result


def get_market_snapshot():
    data = download_all()

    nifty = data.get(INDEX_TICKER, pd.DataFrame())
    stocks = {}
    errors = []

    if nifty.empty:
        errors.append("NIFTY (^NSEI): no Yahoo 5-minute data returned")
    elif len(nifty) < 80:
        errors.append(f"NIFTY (^NSEI): only {len(nifty)} completed candles returned")

    for symbol in NIFTY50:
        ticker = yf_symbol(symbol)
        df = data.get(ticker, pd.DataFrame())

        if df.empty:
            errors.append(f"{symbol}: no Yahoo 5-minute data")
        elif len(df) < 80:
            errors.append(f"{symbol}: only {len(df)} completed candles")
        else:
            stocks[symbol] = df

    latest = []
    for df in [nifty] + list(stocks.values()):
        if not df.empty:
            latest.append(df.index[-1])

    latest_candle = max(latest).isoformat() if latest else None

    print(f"Yahoo diagnostic: NIFTY 5m completed bars={len(nifty)}, latest={nifty.index[-1].isoformat() if not nifty.empty else None}")
    for _s, _df in stocks.items():
        print(f"Yahoo diagnostic: {_s} 5m bars={len(_df)}, latest={_df.index[-1].isoformat() if not _df.empty else None}")

    return {
        "nifty": nifty,
        "stocks": stocks,
        "errors": errors,
        "latest_candle": latest_candle,
        "downloaded_at": datetime.now(IST).isoformat(),
        "provider": "Yahoo Finance via yfinance",
        "period": PERIOD,
        "interval": INTERVAL,
    }
