import numpy as np
import pandas as pd

def indicators(df):
    d = df.copy(); c, h, l, v = d.close, d.high, d.low, d.volume
    ema = lambda s, n: s.ewm(span=n, adjust=False, min_periods=n).mean()
    wilder = lambda s, n=14: s.ewm(alpha=1/n, adjust=False, min_periods=n).mean()
    for n in (9, 21, 50, 200): d[f"ema{n}"] = ema(c, n)
    for n in (20, 50): d[f"sma{n}"] = c.rolling(n).mean()
    delta = c.diff()
    up, down = wilder(delta.clip(lower=0)), wilder(-delta.clip(upper=0))
    d["rsi"] = 100 * up / (up + down)
    d["macd"] = ema(c, 12) - ema(c, 26)
    d["macd_signal"] = d.macd.ewm(span=9, adjust=False, min_periods=9).mean()
    d["macd_hist"] = d.macd - d.macd_signal
    tr = pd.concat([h-l, (h-c.shift()).abs(), (l-c.shift()).abs()], axis=1).max(axis=1)
    d["atr"] = wilder(tr)
    um, dm = h.diff(), -l.diff()
    pdi = 100*wilder(um.where((um > dm) & (um > 0), 0.0))/d.atr
    mdi = 100*wilder(dm.where((dm > um) & (dm > 0), 0.0))/d.atr
    d["adx"] = wilder(100*(pdi-mdi).abs()/(pdi+mdi))
    sd = c.rolling(20).std(ddof=0)
    d["bb_up"], d["bb_low"] = d.sma20+2*sd, d.sma20-2*sd
    day = d.index.date
    d["vwap"] = ((h+l+c)/3*v).groupby(day).cumsum() / v.groupby(day).cumsum().replace(0, np.nan)
    d["obv"] = (np.sign(delta).fillna(0)*v).cumsum()
    d["vol_sma"] = v.rolling(20).mean()
    d["support"], d["resistance"] = l.shift().rolling(20).min(), h.shift().rolling(20).max()
    return d

# Confidence is a rule score (sum of weights met), NOT a probability of profit.
RULES = [("EMA9 > EMA21", 20, lambda r: r.ema9 > r.ema21),
         ("Close > EMA50", 15, lambda r: r.close > r.ema50),
         ("MACD histogram > 0", 20, lambda r: r.macd_hist > 0),
         ("Close > VWAP", 15, lambda r: r.close > r.vwap),
         ("RSI 50-70", 15, lambda r: 50 <= r.rsi <= 70),
         ("Volume > 20-bar average", 15, lambda r: r.volume > r.vol_sma)]

def signal(row, hour_up, holding, risk):
    if pd.isna([row.ema50, row.atr, row.adx, row.vol_sma, row.rsi]).any():
        return {"signal": "WAIT", "confidence": 0, "for": [], "against": ["Not enough history"]}
    yes = [n for n, w, f in RULES if f(row)]
    score = sum(w for n, w, f in RULES if n in yes)
    against = [n + " not met" for n, w, f in RULES if n not in yes]
    if not hour_up: against.append("1h trend not up")
    if row.adx < 20: against.append("ADX below 20 (weak trend)")
    if holding: name = "SELL" if score <= 30 else "HOLD"
    else: name = "BUY" if score >= 70 and hour_up and row.adx >= 20 else "WAIT"
    entry = float(row.close)
    stop, target = entry-risk["stop_atr"]*row.atr, entry+risk["target_atr"]*row.atr
    return {"signal": name, "confidence": 100-score if name == "SELL" else score,
            "entry": round(entry, 2), "stop": round(float(stop), 2), "target": round(float(target), 2),
            "rr": round(risk["target_atr"]/risk["stop_atr"], 2), "for": yes, "against": against}

def with_hour_trend(df15, df1h, cal):
    """Attach the 1h trend using only hourly candles that had already closed (no look-ahead)."""
    h = indicators(df1h)
    ends = pd.DatetimeIndex([cal.candle_end(t, "1h") for t in h.index])
    up = pd.Series((h.ema21 > h.ema50).to_numpy(), index=ends)
    d = indicators(df15)
    seen = pd.DatetimeIndex([cal.candle_end(t, "15m") for t in d.index])
    d["hour_up"] = up.reindex(seen, method="ffill").fillna(False).to_numpy(dtype=bool)
    return d
