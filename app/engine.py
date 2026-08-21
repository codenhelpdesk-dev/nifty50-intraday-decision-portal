
from __future__ import annotations
import numpy as np
import pandas as pd

def ema(s, n):
    return s.ewm(span=n, adjust=False).mean()

def rsi(s, n=14):
    """Wilder RSI that remains valid when one side of movement is zero."""
    d=s.diff()
    up=d.clip(lower=0)
    dn=-d.clip(upper=0)
    au=up.ewm(alpha=1/n, adjust=False, min_periods=n).mean()
    ad=dn.ewm(alpha=1/n, adjust=False, min_periods=n).mean()
    rs=au/ad.replace(0, np.nan)
    out=100-(100/(1+rs))
    # If there were gains but no losses, RSI is 100; if losses but no gains, 0.
    out=out.where(~((ad==0)&(au>0)), 100.0)
    out=out.where(~((au==0)&(ad>0)), 0.0)
    return out

def atr(d,n=14):
    p=d.close.shift(1)
    tr=pd.concat([(d.high-d.low),(d.high-p).abs(),(d.low-p).abs()],axis=1).max(axis=1)
    return tr.ewm(alpha=1/n,adjust=False).mean()

def add_indicators(d):
    x=d.copy()
    x["ema20"]=ema(x.close,20); x["ema50"]=ema(x.close,50)
    x["rsi"]=rsi(x.close); x["atr"]=atr(x)
    up=x.high.diff(); dn=-x.low.diff()
    plus=pd.Series(np.where((up>dn)&(up>0),up,0.0),index=x.index)
    minus=pd.Series(np.where((dn>up)&(dn>0),dn,0.0),index=x.index)
    x["pdi"]=100*plus.ewm(alpha=1/14,adjust=False).mean()/x.atr.replace(0,np.nan)
    x["mdi"]=100*minus.ewm(alpha=1/14,adjust=False).mean()/x.atr.replace(0,np.nan)
    dx=100*(x.pdi-x.mdi).abs()/(x.pdi+x.mdi).replace(0,np.nan)
    x["adx"]=dx.ewm(alpha=1/14,adjust=False).mean()
    # Session VWAP, reset at each trading day.
    tp=(x.high+x.low+x.close)/3
    day=x.index.tz_convert("Asia/Kolkata").date
    pv=tp*x.volume
    vol_cum=x.volume.groupby(day).cumsum()
    x["vwap"]=pv.groupby(day).cumsum()/vol_cum.replace(0,np.nan)
    # Index feeds such as ^NSEI commonly have zero/blank volume. Use a
    # time-weighted session typical-price mean as the volume-free benchmark.
    x["session_mean"]=tp.groupby(day).expanding().mean().reset_index(level=0, drop=True)
    x["rv"]=x.volume/x.volume.rolling(20).mean().replace(0,np.nan)
    x["ret60"]=x.close.pct_change(12)
    x["z"]=(x.close-x.close.rolling(20).mean())/x.close.rolling(20).std()
    x["body_pct"]=(x.close-x.open)/(x.high-x.low).replace(0,np.nan)
    return x


def resample_15m(d):
    """Create completed 15-minute bars from completed 5-minute bars.

    We explicitly restrict to the NSE cash session so overnight/non-session
    gaps cannot create misleading resampled bars.
    """
    x=d.copy()
    if x.empty:
        return x

    idx=x.index.tz_convert("Asia/Kolkata")
    x=x.loc[(idx.hour*60+idx.minute >= 9*60+15) &
            (idx.hour*60+idx.minute <= 15*60+25)].copy()
    if x.empty:
        return x

    # Align to NSE's 09:15 session boundary. 10:00, 10:15 ... bars are
    # formed from their three completed 5-minute bars.
    out=x.resample(
        "15min", origin="start_day", offset="15min",
        label="right", closed="left"
    ).agg({"open":"first","high":"max","low":"min","close":"last","volume":"sum"}).dropna()

    # Keep only bars that have all three 5-minute observations. This prevents
    # the first/last partial bucket from entering the regime calculation.
    counts=x["close"].resample(
        "15min", origin="start_day", offset="15min",
        label="right", closed="left"
    ).count()
    out=out.loc[counts.reindex(out.index).fillna(0).eq(3)]
    return out


def regime(d):
    """15-minute NIFTY regime using volume-independent index signals.

    NIFTY (^NSEI) may have zero volume in Yahoo's index feed, so VWAP is not
    a valid regime input. Stock-level scoring still uses stock VWAP/volume.
    """
    raw15=resample_15m(d)
    m0=add_indicators(raw15)

    required=["close","ema20","ema50","adx","pdi","mdi","rsi"]
    missing=[c for c in required if c not in m0.columns]
    m=m0.dropna(subset=required)

    diag={
        "input_5m_bars": int(len(d)),
        "session_5m_bars": int(len(d.loc[
            (d.index.tz_convert("Asia/Kolkata").hour*60+
             d.index.tz_convert("Asia/Kolkata").minute >= 555) &
            (d.index.tz_convert("Asia/Kolkata").hour*60+
             d.index.tz_convert("Asia/Kolkata").minute <= 925)
        ])) if not d.empty else 0,
        "resampled_15m_bars": int(len(raw15)),
        "valid_15m_bars": int(len(m)),
        "required_columns": required,
        "missing_columns": missing,
        "latest_5m": d.index[-1].isoformat() if len(d) else None,
        "latest_15m": raw15.index[-1].isoformat() if len(raw15) else None,
        "nifty_volume_nonzero_bars": int((raw15.volume>0).sum()) if not raw15.empty else 0,
    }

    if missing or len(m)<35:
        return {
            "name":"INSUFFICIENT DATA","direction":"NONE","score":0,
            "reasons":[f"Need 35 valid 15-minute bars; got {len(m)}"],
            "diagnostics":diag
        }

    r=m.iloc[-1]
    long_score=short_score=0
    reasons=[]
    if r.close>r.ema20: long_score+=20
    if r.close<r.ema20: short_score+=20
    if r.ema20>r.ema50: long_score+=20
    if r.ema20<r.ema50: short_score+=20
    slope=(r.ema20-m.ema20.iloc[-4])/m.ema20.iloc[-4]
    if slope>0.001: long_score+=20
    if slope<-0.001: short_score+=20
    if r.adx>=20 and r.pdi>r.mdi: long_score+=20
    if r.adx>=20 and r.mdi>r.pdi: short_score+=20
    if r.rsi>=55: long_score+=20
    if r.rsi<=45: short_score+=20

    if max(long_score,short_score)>=60:
        direction="LONG" if long_score>short_score else "SHORT"
        name="BULL_TREND" if direction=="LONG" else "BEAR_TREND"
        return {"name":name,"direction":direction,"score":max(long_score,short_score),
                "reasons":reasons,"diagnostics":diag}
    return {"name":"RANGE / NO EDGE","direction":"NONE","score":max(long_score,short_score),
            "reasons":["15-minute trend filter is not decisive"],"diagnostics":diag}

def score(stock, nifty, reg, account_size=230000, risk_pct=0.01, risk_buffer=0.90):
    # Stock scoring needs the stock's volume-based VWAP. The NIFTY index feed
    # frequently has zero/blank volume on Yahoo, so do NOT drop NIFTY rows on
    # the index VWAP column. The relative-strength benchmark only needs close
    # returns. This was the reason every stock previously fell back to score 0.
    s=add_indicators(stock)
    n=add_indicators(nifty)

    stock_required=["close","ema20","ema50","rsi","atr","pdi","mdi","adx",
                    "vwap","rv","ret60","z","body_pct"]
    stock_valid=s.dropna(subset=stock_required)
    nifty_valid=n.dropna(subset=["close","ret60"])

    if len(stock_valid)<80 or len(nifty_valid)<80:
        return {
            "direction":"NONE","score":0,"classification":"REJECT",
            "reason":f"Insufficient Yahoo 5-minute data (stock valid={len(stock_valid)}, NIFTY benchmark valid={len(nifty_valid)})",
            "factors":[]
        }

    s=stock_valid
    n=nifty_valid
    r=s.iloc[-1]; nr=n.iloc[-1]
    L=S=0; factors=[]
    def add(name,value,ls,ss,max_score):
        nonlocal L,S
        L+=ls; S+=ss
        best=max(ls,ss)
        factors.append({"name":name,"value":value,"long_score":ls,"short_score":ss,"score":best,"max":max_score})
    vwap_value=float(r.vwap) if pd.notna(r.vwap) else float(r.session_mean)
    add("VWAP", "Above" if r.close>vwap_value else "Below", 10 if r.close>vwap_value else 0, 10 if r.close<vwap_value else 0,10)
    add("EMA alignment", "Bullish" if r.ema20>r.ema50 else "Bearish", 8 if r.ema20>r.ema50 else 0, 8 if r.ema20<r.ema50 else 0,8)
    slope=(r.ema20-s.ema20.iloc[-4])/s.ema20.iloc[-4]
    add("EMA slope",f"{slope*100:.2f}%",6 if slope>.0005 else 0,6 if slope<-.0005 else 0,6)
    add("ADX / DI",f"ADX {r.adx:.1f}",8 if r.adx>=20 and r.pdi>r.mdi else 0,8 if r.adx>=20 and r.mdi>r.pdi else 0,8)
    add("RSI momentum",f"{r.rsi:.1f}",6 if 52<=r.rsi<=72 else 0,6 if 28<=r.rsi<=48 else 0,6)
    rs=float(r.ret60-nr.ret60)
    add("Relative strength",f"{rs*100:.2f}%",10 if rs>.005 else 5 if rs>0 else 0,10 if rs<-.005 else 5 if rs<0 else 0,10)
    rv=float(r.rv)
    add("Relative volume",f"{rv:.2f}x",8 if rv>=1.5 else 5 if rv>=1.1 else 0,8 if rv>=1.5 else 5 if rv>=1.1 else 0,8)
    day=s.index.tz_convert("Asia/Kolkata").date[-1]
    today=s.loc[s.index.tz_convert("Asia/Kolkata").date==day]
    opening=today.iloc[:3]
    orh=float(opening.high.max()) if len(opening)>=3 else np.nan
    orl=float(opening.low.min()) if len(opening)>=3 else np.nan
    add("Opening-range breakout","Above ORH" if r.close>orh else "Below ORL" if r.close<orl else "Inside",
        8 if r.close>orh else 0,8 if r.close<orl else 0,8)
    add("Trigger volume","Confirmed" if rv>=1.5 else "Not confirmed",5 if rv>=1.5 else 0,5 if rv>=1.5 else 0,5)
    hh=r.high>s.high.iloc[-3] and r.low>s.low.iloc[-3]
    ll=r.high<s.high.iloc[-3] and r.low<s.low.iloc[-3]
    add("Market structure","HH/HL" if hh else "LH/LL" if ll else "Mixed",7 if hh else 0,7 if ll else 0,7)
    z=float(r.z)
    add("Mean deviation",f"Z {z:.2f}",5 if 0<=z<=1.8 else 0,5 if -1.8<=z<=0 else 0,5)
    atr_pct=float(r.atr/r.close)
    vol_score=4 if .0025<=atr_pct<=.012 else 0
    add("ATR volatility",f"{atr_pct*100:.2f}%",vol_score,vol_score,4)
    add("15m regime alignment",reg["name"],10 if reg["direction"]=="LONG" else 0,10 if reg["direction"]=="SHORT" else 0,10)
    candle=float(r.body_pct)
    add("Candle confirmation",f"Body {candle*100:.0f}%",3 if candle>=.45 else 0,3 if candle<=-.45 else 0,3)
    vwap_dist=float(abs(r.close-vwap_value)/r.atr) if r.atr else 999
    dist_score=2 if vwap_dist<=1.5 else 0
    add("VWAP distance",f"{vwap_dist:.2f} ATR",dist_score,dist_score,2)

    direction="LONG" if L>S else "SHORT" if S>L else "NONE"
    raw=max(L,S)
    if direction=="NONE": raw=0
    if reg["direction"] not in (direction,"NONE"):
        raw=max(0,raw-20)
    score_value=int(round(min(100,raw)))
    entry=float(r.close); a=float(r.atr)
    if direction=="LONG":
        stop=min(float(s.low.tail(6).min()),entry-.8*a)
        per_share=entry-stop
        t1=entry+1.5*per_share; t2=entry+2*per_share
    elif direction=="SHORT":
        stop=max(float(s.high.tail(6).max()),entry+.8*a)
        per_share=stop-entry
        t1=entry-1.5*per_share; t2=entry-2*per_share
    else:
        return {"direction":"NONE","score":score_value,"classification":"REJECT","reason":"No directional edge","factors":factors}
    if per_share<=0:
        return {"direction":direction,"score":0,"classification":"REJECT","reason":"Invalid stop distance","factors":factors}
    risk_budget=account_size*risk_pct*risk_buffer
    qty=max(0,int(risk_budget//per_share))
    rr=2.0
    if qty==0:
        score_value=min(score_value,69)
    # Require the regime to agree for actionable classifications.
    if reg["direction"]!=direction:
        score_value=min(score_value,69)
    cls="REJECT" if score_value<=59 else "WEAK" if score_value<=69 else "WATCH" if score_value<=77 else "TRADE CANDIDATE" if score_value<=89 else "HIGH-QUALITY CANDIDATE"
    return {"direction":direction,"score":score_value,"classification":cls,"entry":round(entry,2),"stop":round(stop,2),
            "target1":round(t1,2),"target2":round(t2,2),"rr":rr,"per_share_risk":round(per_share,2),
            "quantity":qty,"risk_amount":round(qty*per_share,2),"max_risk":round(account_size*risk_pct,2),
            "planned_risk":round(risk_budget,2),"rsi":round(float(r.rsi),1),"adx":round(float(r.adx),1),
            "rel_volume":round(rv,2),"atr":round(float(a),2),"vwap":round(vwap_value,2),
            "factors":factors}
