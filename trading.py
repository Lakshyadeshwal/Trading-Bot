"""Paper trading only. Money is stored as integer paise. No broker orders exist here."""
import sqlite3
from datetime import datetime, time
from analysis import signal

P = lambda rupees: round(rupees * 100)

def costs(side, value, c):
    """Estimated intraday charges; check your broker's current rates."""
    brok = min(c["brokerage_cap"], value*c["brokerage_pct"]); exch = value*c["exchange"]
    tax = value*(c["stamp_buy"] if side == "BUY" else c["stt_sell"])
    return round(brok + exch + c["gst"]*(brok+exch) + tax, 2)

class Portfolio:
    def __init__(self, cfg, path=None):
        self.cfg = cfg
        self.db = sqlite3.connect(path or cfg["db"])
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT);
        CREATE TABLE IF NOT EXISTS positions(symbol TEXT PRIMARY KEY, qty INT, basis INT, stop REAL, target REAL, last REAL);
        CREATE TABLE IF NOT EXISTS trades(ts TEXT, symbol TEXT, side TEXT, qty INT, price REAL, cost INT, pnl INT, reason TEXT);
        CREATE TABLE IF NOT EXISTS snapshots(ts TEXT, value INT, realised INT, unrealised INT);""")
        with self.db:
            for k, v in (("initial", P(cfg["capital"])), ("cash", P(cfg["capital"]))):
                self.db.execute("INSERT OR IGNORE INTO kv VALUES(?,?)", (k, str(v)))

    def get(self, k, default=None):
        row = self.db.execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
        return row[0] if row else default

    def set(self, k, v):
        with self.db: self.db.execute("INSERT OR REPLACE INTO kv VALUES(?,?)", (k, str(v)))

    def positions(self):
        return {r[0]: dict(qty=r[1], basis=r[2], stop=r[3], target=r[4], last=r[5])
                for r in self.db.execute("SELECT * FROM positions")}

    def summary(self):
        pos = self.positions().values()
        cash, initial = int(self.get("cash")), int(self.get("initial"))
        invested = sum(p["basis"] for p in pos); holdings = sum(P(p["last"])*p["qty"] for p in pos)
        realised = self.db.execute("SELECT COALESCE(SUM(pnl),0) FROM trades").fetchone()[0]
        value = cash + holdings
        out = dict(initial=initial, cash=cash, invested=invested, holdings=holdings, value=value,
                   realised=realised, unrealised=holdings-invested, total_pnl=value-initial)
        out = {k: v/100 for k, v in out.items()}
        out["return_pct"] = round(100*out["total_pnl"]/out["initial"], 3)
        return out

    def mark(self, symbol, price, ts):
        with self.db: self.db.execute("UPDATE positions SET last=? WHERE symbol=?", (price, symbol))
        s = self.summary()
        with self.db: self.db.execute("INSERT INTO snapshots VALUES(?,?,?,?)",
            (ts.isoformat(), P(s["value"]), P(s["realised"]), P(s["unrealised"])))

    def buy(self, symbol, qty, price, ts, stop=None, target=None, reason="manual"):
        price = round(price*(1+self.cfg["costs"]["slippage"]), 2)
        fee = costs("BUY", price*qty, self.cfg["costs"]); total = P(price)*qty + P(fee)
        cash = int(self.get("cash"))
        if qty <= 0 or total > cash: raise ValueError("Invalid quantity or not enough virtual cash")
        p = self.positions().get(symbol, dict(qty=0, basis=0, stop=None, target=None))
        with self.db:
            self.db.execute("UPDATE kv SET v=? WHERE k='cash'", (str(cash-total),))
            self.db.execute("INSERT OR REPLACE INTO positions VALUES(?,?,?,?,?,?)",
                (symbol, p["qty"]+qty, p["basis"]+total, stop or p["stop"], target or p["target"], price))
            self.db.execute("INSERT INTO trades VALUES(?,?,?,?,?,?,?,?)",
                (ts.isoformat(), symbol, "BUY", qty, price, P(fee), 0, reason))

    def sell(self, symbol, qty, price, ts, reason="manual"):
        p = self.positions().get(symbol)
        if not p or not 0 < qty <= p["qty"]: raise ValueError("Not enough shares held")
        price = round(price*(1-self.cfg["costs"]["slippage"]), 2)
        fee = costs("SELL", price*qty, self.cfg["costs"]); proceeds = P(price)*qty - P(fee)
        basis = p["basis"] if qty == p["qty"] else round(p["basis"]*qty/p["qty"])
        with self.db:
            self.db.execute("UPDATE kv SET v=? WHERE k='cash'", (str(int(self.get("cash"))+proceeds),))
            if qty == p["qty"]: self.db.execute("DELETE FROM positions WHERE symbol=?", (symbol,))
            else: self.db.execute("UPDATE positions SET qty=?, basis=? WHERE symbol=?", (p["qty"]-qty, p["basis"]-basis, symbol))
            self.db.execute("INSERT INTO trades VALUES(?,?,?,?,?,?,?,?)",
                (ts.isoformat(), symbol, "SELL", qty, price, P(fee), proceeds-basis, reason))
        return (proceeds-basis)/100

    def blocked(self, symbol, now):
        """Return why a new automatic entry is not allowed, or None."""
        r = self.cfg["risk"]; pos = self.positions()
        if now.time() >= time.fromisoformat(r["last_entry"]): return "past last entry time"
        if symbol in pos or len(pos) >= r["max_positions"]: return "position limit"
        today = [x[0] for x in self.db.execute("SELECT pnl FROM trades WHERE side='SELL' AND ts LIKE ?",
                 (now.date().isoformat()+"%",))]
        first = self.db.execute("SELECT value FROM snapshots WHERE ts LIKE ? LIMIT 1", (now.date().isoformat()+"%",)).fetchone()
        base = first[0]/100 if first else self.summary()["value"]
        if base - self.summary()["value"] >= r["max_daily_loss"]*base: return "daily loss limit"
        n = r["max_consecutive_losses"]
        if len(today) >= n and all(x < 0 for x in today[-n:]): return "consecutive losses"

    def size(self, price, stop):
        r = self.cfg["risk"]; s = self.summary()
        if price <= stop: return 0
        return int(max(0, min(r["per_trade"]*s["value"]/(price-stop),
                   r["max_alloc"]*s["value"]/price, s["cash"]*0.998/price)))

def exit_check(p, bar, now, risk, sig):
    """Returns (price, reason). Stop is checked first (conservative)."""
    if p["stop"] and bar.low <= p["stop"]: return min(bar.open, p["stop"]), "stop-loss"
    if p["target"] and bar.high >= p["target"]: return max(bar.open, p["target"]), "take-profit"
    if now.time() >= time.fromisoformat(risk["square_off"]): return bar.close, "intraday square-off"
    if sig == "SELL": return bar.close, "SELL signal"

def backtest(d, cfg):
    """Signal on a closed candle, fill at the next candle's open."""
    pf = Portfolio(cfg, ":memory:"); pending = None; sym = "BT"
    for ts, bar in d.iterrows():
        if pending:
            act, s = pending; pending = None
            if act == "BUY" and ts.date() == s["day"] and not pf.blocked(sym, ts):
                q = pf.size(bar.open, s["stop"])
                if q: pf.buy(sym, q, bar.open, ts, s["stop"], s["target"], "BUY signal")
            elif act == "SELL" and sym in pf.positions():
                pf.sell(sym, pf.positions()[sym]["qty"], bar.open, ts, "SELL signal")
        p = pf.positions().get(sym)
        if p:
            # 15m bars start 15:15 for the last one, so square-off happens there.
            hit = exit_check(p, bar, ts, cfg["risk"], None)
            if hit: pf.sell(sym, p["qty"], hit[0], ts, hit[1])
        s = signal(bar, bar.hour_up, sym in pf.positions(), cfg["risk"]); s["day"] = ts.date()
        if s["signal"] in ("BUY", "SELL"): pending = (s["signal"], s)
        pf.mark(sym, float(bar.close), ts)
    pnl = [x[0]/100 for x in pf.db.execute("SELECT pnl FROM trades WHERE side='SELL'")]
    eq = [x[0]/100 for x in pf.db.execute("SELECT value FROM snapshots")]
    peak, dd = 0, 0
    for v in eq: peak = max(peak, v); dd = max(dd, (peak-v)/peak)
    wins, losses = [x for x in pnl if x > 0], [x for x in pnl if x <= 0]
    return {"trades": len(pnl), "wins": len(wins), "losses": len(losses),
            "win_rate_pct": round(100*len(wins)/len(pnl), 1) if pnl else 0,
            "return_pct": pf.summary()["return_pct"], "max_drawdown_pct": round(100*dd, 2),
            "profit_factor": round(sum(wins)/-sum(losses), 2) if sum(losses) else None,
            "avg_trade_inr": round(sum(pnl)/len(pnl), 2) if pnl else 0}
