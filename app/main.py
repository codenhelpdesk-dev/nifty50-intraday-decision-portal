
from datetime import datetime
from zoneinfo import ZoneInfo
from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from config import NIFTY50, ACCOUNT_SIZE, MAX_RISK_PCT, PLANNED_RISK, REFRESH_MINUTES
from engine import regime, score
from providers.yahoo_provider import get_market_snapshot

IST=ZoneInfo("Asia/Kolkata")
app=FastAPI(title="NIFTY 50 Intraday Decision Portal v12")
app.mount("/static",StaticFiles(directory="static"),name="static")
cache={"status":"NOT_LOADED","stocks":{},"regime":{"name":"—","direction":"NONE","score":0},"updated":None}

def refresh():
    global cache
    snap=get_market_snapshot()
    nifty=snap["nifty"]
    stocks_data=snap["stocks"]
    if nifty.empty:
        cache={
            "status":"ERROR","provider":snap["provider"],"updated":snap["downloaded_at"],
            "latest_candle":None,"data_age_seconds":None,
            "error":"Yahoo Finance returned no NIFTY data. Do not trade.",
            "regime":{"name":"DATA ERROR","direction":"NONE","score":0},
            "stocks":{s:{"direction":"NONE","score":0,"classification":"REJECT",
                        "reason":"No current Yahoo data","factors":[]} for s in NIFTY50}
        }
        return cache

    rg=regime(nifty)
    out={}
    for symbol in NIFTY50:
        df=stocks_data.get(symbol)
        if df is None or df.empty:
            out[symbol]={"direction":"NONE","score":0,"classification":"REJECT",
                         "reason":"Yahoo data unavailable","factors":[]}
        else:
            try:
                out[symbol]=score(df,nifty,rg,ACCOUNT_SIZE,MAX_RISK_PCT,0.90)
            except Exception as exc:
                out[symbol]={"direction":"NONE","score":0,"classification":"REJECT",
                             "reason":f"Calculation error: {exc}","factors":[]}

    latest=snap["latest_candle"]
    age=None
    if latest:
        latest_dt=datetime.fromisoformat(latest)
        age=(datetime.now(IST)-latest_dt).total_seconds()
    # Market-state logic:
    # 09:15-15:30 IST = trading session.
    # Outside that window, an older last candle is NOT called "STALE"; the
    # portal explicitly says MARKET CLOSED and blocks trade instructions.
    now=datetime.now(IST)
    market_day=now.weekday()<5
    market_time=now.hour*60+now.minute

    if not market_day:
        market_state="WEEKEND"
    elif market_time < 9*60+15:
        market_state="PRE-MARKET"
    elif market_time <= 15*60+30:
        market_state="OPEN"
    else:
        market_state="CLOSED"

    # Yahoo can lag by one or two completed 5-minute candles. We allow 12
    # minutes during the session, but never allow a stale feed to generate
    # actionable trade instructions.
    stale = age is None or (market_state=="OPEN" and age > 12*60)
    if market_state in ("CLOSED","WEEKEND","PRE-MARKET"):
        status=market_state
    else:
        status="STALE" if stale else "OK"

    # When the feed is stale, force every stock to non-actionable.
    if status=="STALE":
        for symbol, item in out.items():
            item["actionable"]=False
            item["reason"]=f"Yahoo data stale ({round(age/60,1) if age is not None else 'unknown'} min old)"

    cache={
        "status":status,"market_state":market_state,"provider":snap["provider"],"updated":snap["downloaded_at"],
        "latest_candle":latest,"data_age_seconds":round(age,1) if age is not None else None,
        "refresh_minutes":REFRESH_MINUTES,"account_size":ACCOUNT_SIZE,
        "max_risk":ACCOUNT_SIZE*MAX_RISK_PCT,"planned_risk":PLANNED_RISK,
        "errors":snap["errors"],"regime":rg,"stocks":out,
        "data_period":snap.get("period"),"data_interval":snap.get("interval"),
        "diagnostics": {
            "nifty": rg.get("diagnostics", {}),
            "errors": snap["errors"],
            "stock_bars": {s: int(len(df)) for s, df in stocks_data.items()},
            "stock_status": {s: {"score": int(v.get("score",0)), "classification": v.get("classification"), "reason": v.get("reason"), "factor_count": len(v.get("factors",[]))} for s,v in out.items()}
        },
        "message": (
            "Live market data is current."
            if status=="OK" else
            "Yahoo data is temporarily behind the market."
            if status=="STALE" else
            f"Market is {market_state.lower()}. No intraday trade should be initiated."
        )
    }
    return cache

@app.on_event("startup")
def startup():
    assert "ADANIENTERPRISES" not in NIFTY50, "Obsolete symbol detected"
    print("PORTAL VERSION: v12")
    print("PROJECT DATA SOURCE: Yahoo Finance via yfinance")
    print("NIFTY 50 universe:", ", ".join(NIFTY50))
    print("Yahoo symbols:", ", ".join(f"{s}.NS" for s in NIFTY50))
    refresh()

@app.get("/")
def home():
    return FileResponse("static/index.html")

@app.get("/api/universe")
def universe():
    return {"symbols": NIFTY50, "count": len(NIFTY50)}

@app.get("/api/market")
def market():
    return cache

@app.post("/api/refresh")
def manual_refresh():
    global cache
    try:
        result=refresh()
        result["manual_refresh"]=True
        return result
    except Exception as exc:
        cache=dict(cache)
        cache.update({
            "status":"ERROR",
            "manual_refresh":True,
            "message":f"Refresh failed: {type(exc).__name__}: {exc}",
            "error":f"Refresh failed: {type(exc).__name__}: {exc}"
        })
        return cache
