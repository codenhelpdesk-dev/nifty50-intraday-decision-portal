
import numpy as np,pandas as pd
from datetime import datetime
from zoneinfo import ZoneInfo
def mk(seed):
 rng=np.random.default_rng(seed); end=datetime.now(ZoneInfo("Asia/Kolkata")).replace(second=0,microsecond=0); idx=pd.date_range(end=end,periods=180,freq="5min",tz="Asia/Kolkata")
 ret=.00015+rng.normal(0,.003,180); close=(500+seed%200)*np.exp(np.cumsum(ret)); op=np.r_[close[0],close[:-1]]
 return pd.DataFrame({"open":op,"high":np.maximum(op,close)*1.002,"low":np.minimum(op,close)*.998,"close":close,"volume":rng.integers(50000,500000,180)},index=idx)
def get_data(symbol): return mk(abs(hash(symbol))%10000)
def get_nifty(): return mk(50)
