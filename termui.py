"""Terminal charts. Nothing here opens a browser or places a trade."""
import sys, threading, time
import numpy as np
import pandas as pd
from rich.console import Console, Group
from rich.live import Live
from rich.text import Text
import theme
from analysis import indicators
from app import view

LEFT = 11
STEP = {"5m": 5, "15m": 15, "1h": 60}
TOGGLES = {"e": "ema", "v": "vwap", "l": "levels", "b": "bollinger"}

def panel(title, w, h, index, candles=None, lines=(), bars=None, marks=()):
    """Draw one chart as h+2 rows of rich Text."""
    pw = max(10, w - LEFT - 1); n = len(index)
    head = Text(f"▌{title} ", style="bold bright_green" if title != "Drawdown %" else "bold bright_red", no_wrap=True, overflow="crop")
    parts = [candles.low, candles.high] if candles is not None else [s for _, s, _ in lines]
    if bars is not None: parts = [bars, pd.Series([0.0])]
    vals = np.concatenate([np.asarray(p, float) for p in parts]) if parts else np.array([])
    vals = vals[np.isfinite(vals)]
    if not n or not len(vals): return [head, Text("  No data yet")]
    lo, hi = vals.min(), vals.max()
    if hi == lo: lo, hi = lo - 1, hi + 1
    grid = [[(" ", "")] * pw for _ in range(h)]
    row = lambda v: int(round((hi - v) / (hi - lo) * (h - 1)))
    gap = 2 if n * 2 <= pw else 1
    # candles keep one column each; long line histories are sampled to fit
    pick = np.arange(n) if n <= pw else np.linspace(0, n - 1, pw).astype(int)
    col = {int(i): x * gap for x, i in enumerate(pick)}
    def put(x, v, ch, style, over=False):
        if np.isfinite(v) and lo <= v <= hi and (over or grid[row(v)][x][0] == " "):
            grid[row(v)][x] = (ch, style)
    for i, x in col.items():
        if candles is not None:
            c = candles.iloc[i]; style = "green" if c.close >= c.open else "red"
            top, bot = row(max(c.open, c.close)), row(min(c.open, c.close))
            for y in range(row(c.high), row(c.low) + 1):
                grid[y][x] = ("█" if top <= y <= bot else "│", style)
        if bars is not None and np.isfinite(bars.iloc[i]):
            v = bars.iloc[i]; a, z = sorted((row(v), row(0)))
            for y in range(a, z + 1):
                if v: grid[y][x] = ("█", "green" if v > 0 else "red")
        for _, s, style in lines:
            put(x, float(s.iloc[i]), "•", style)
    for i, side, price in marks:
        if i in col:
            put(col[i], min(max(price, lo), hi), "▲" if side == "BUY" else "▼",
                "bold black on " + ("bright_green" if side == "BUY" else "bright_red"), True)
    for name, _, style in lines: head.append(f"  • {name}", style=style)
    out = [head]
    for y in range(h):
        label = f"{hi - (hi - lo) * y / max(1, h - 1):>{LEFT - 1},.2f}┤"
        t = Text(label, style="green", no_wrap=True)
        for ch, style in grid[y]: t.append(ch, style)
        out.append(t)
    fmt = lambda x: f"{x:%d %b %H:%M}"
    out.append(Text(" " * LEFT + fmt(index[0]) + "  →  " + fmt(index[-1]), style="dim", no_wrap=True))
    return out

def trade_marks(pf, symbol, index, interval):
    out = []
    for ts, side, price in pf.db.execute("SELECT ts,side,price FROM trades WHERE symbol=?", (symbol,)):
        t = pd.Timestamp(ts); i = index.searchsorted(t, side="right") - 1
        if i >= 0 and (t - index[i]).total_seconds() < STEP[interval] * 60: out.append((i, side, price))
    return out

def stock_panels(st, pf, w, h):
    r = st["data"].get(st["tf"])
    if r is None or r.candles.empty:
        return [Text(st["error"] or "Loading market data...", style="yellow")]
    d = indicators(r.candles)
    visible = max(10, min(st["zoom"], w - LEFT - 1))
    st["offset"] = max(0, min(st["offset"], len(d) - visible))
    end = len(d) - st["offset"]; start = max(0, end - visible)
    part = d.iloc[start:end]; last = part.iloc[-1]
    line = lambda name, column, style: (name, part[column], style)
    trend = "BULLISH" if last.ema9 > last.ema21 > last.ema50 else "BEARISH" if last.ema9 < last.ema21 < last.ema50 else "MIXED"
    info = Text(f"Latest ₹{d.close.iloc[-1]:,.2f} | {st['tf']} | trend {trend} | signal {st['signal']}\n"
                f"O {last.open:,.2f}  H {last.high:,.2f}  L {last.low:,.2f}  C {last.close:,.2f}  "
                f"\nRSI {last.rsi:.1f}  MACD {last.macd:.2f}  "
                f"VWAP {last.vwap:,.2f}  S {last.support:,.2f}  R {last.resistance:,.2f}\n"
                f"EMA9 {last.ema9:,.2f}  EMA21 {last.ema21:,.2f}  EMA50 {last.ema50:,.2f}", no_wrap=True)
    for word in ("BULLISH", "BEARISH", "MIXED", "BUY", "SELL", "HOLD", "WAIT"):
        info.highlight_regex(rf"\b{word}\b", "bold " + theme.colour(word))
    if r.stale or r.from_cache or not r.market_open:
        info.append("\nNOT LIVE: market closed, or data is old/cached", style="bold bright_red")
    if st["view"] == "indicators":
        if h < 28: return [info, Text("Make the window taller (28+ rows) to see the indicator graphs.", style="yellow")]
        ph = max(3, (h - 16) // 4)
        return [info] + (
            panel("Bollinger Bands", w, ph, part.index, lines=[line("close", "close", "white"),
                  line("upper", "bb_up", "magenta"), line("lower", "bb_low", "cyan")])
            + panel("RSI", w, ph, part.index, lines=[line("rsi", "rsi", "yellow")])
            + panel("MACD", w, ph, part.index, lines=[line("macd", "macd", "cyan"), line("signal", "macd_signal", "magenta")])
            + panel("Volume", w, ph, part.index, bars=part.volume))
    lines = []
    if "ema" in st["on"]: lines += [line("EMA9", "ema9", "bright_yellow"), line("EMA21", "ema21", "bright_cyan"), line("EMA50", "ema50", "bright_magenta")]
    if "vwap" in st["on"]: lines.append(line("VWAP", "vwap", "bright_white"))
    if "bollinger" in st["on"]: lines += [line("BB up", "bb_up", "blue"), line("BB low", "bb_low", "blue")]
    if "levels" in st["on"]:
        for name, column, style in (("Support", "support", "green"), ("Resistance", "resistance", "red")):
            lines.append((name, pd.Series(last[column], index=part.index), style))
    marks = [(i - start, s, p) for i, s, p in trade_marks(pf, st["symbol"], d.index, st["tf"]) if start <= i < end]
    return [info] + panel(st["symbol"], w, max(8, h - 11), part.index, candles=part, lines=lines, marks=marks)

def portfolio_panels(st, pf, w, h):
    m = pf.summary()
    info = Text(f"Initial ₹{m['initial']:,.2f}  Cash ₹{m['cash']:,.2f}  Invested ₹{m['invested']:,.2f}\n"
                f"Value ₹{m['value']:,.2f}  Total P&L ₹{m['total_pnl']:+,.2f} (at last recorded prices)", no_wrap=True)
    info.highlight_regex(r"Total P&L ₹[-+][\d,.]+", "bold " + ("bright_green" if m["total_pnl"] >= 0 else "bright_red"))
    s = pd.read_sql("SELECT ts, value/100.0 AS value FROM snapshots ORDER BY ts", pf.db)
    if s.empty: return [info, Text("No history yet. Run: python main.py paper start", style="yellow")]
    idx = pd.DatetimeIndex(pd.to_datetime(s.ts, format="ISO8601")); value = pd.Series(s.value.to_numpy(), index=idx)
    if st["view"] == "drawdown":
        dd = 100 * (value / value.cummax().clip(lower=m["initial"]) - 1)
        return [info] + panel("Drawdown %", w, max(8, h - 7), idx, bars=dd)
    if st["view"] == "pnl":
        day = value.groupby(value.index.normalize()).last()
        daily = day.diff().fillna(day - m["initial"])
        sells = [x[0] for x in pf.db.execute("SELECT pnl FROM trades WHERE side='SELL'")]
        wins = sum(x > 0 for x in sells)
        ph = max(5, (h - 10) // 2)
        return ([info, Text(f"Winning trades {wins}  |  Losing or break-even {len(sells) - wins}")]
                + panel("Daily P&L ₹", w, ph, day.index, bars=daily)
                + panel("Cumulative P&L ₹", w, ph, idx, lines=[("P&L", value - m["initial"], "cyan")]))
    out = [info] + panel("Equity curve ₹", w, max(6, h - 13), idx, lines=[
        ("value", value, "bright_green"), ("initial", pd.Series(m["initial"], index=idx), "dim")])
    alloc = {k: p["qty"] * p["last"] for k, p in pf.positions().items()}; alloc["Cash"] = m["cash"]
    total = sum(alloc.values()) or 1
    out.append(Text("Allocation", style="bold"))
    out += [Text(f"{k:<14}{'█' * int(30 * v / total):<30} {100 * v / total:5.1f}%") for k, v in alloc.items()]
    return out

def render(st, pf, w, h):
    stock = st["view"] in ("price", "indicators")
    brand = Text(f" EL.DEE TRADING TERMINAL  |  {theme.BRAND} ".center(w), style="bold white on " + ("green" if stock else "red"), no_wrap=True, overflow="crop")
    body = (stock_panels if stock else portfolio_panels)(st, pf, w, h - 1)
    keys = ("1/2/3 timeframe  a/d older/newer  +/- zoom  e/v/l/b toggle\n" if stock else "") + \
           "s price  i indicators  p portfolio  n P&L  w drawdown  r refresh  q quit"
    if st["busy"]: keys += "  (updating...)"
    if st["error"] and st["data"]: keys += f"\nUpdate failed: {st['error']}"
    footer = Text(keys, style="white")
    footer.highlight_regex(r"1/2/3|a/d|\+/-|e/v/l/b|(?<![\w/])[sipnwr](?= )", "bold bright_green")
    footer.highlight_regex(r"q(?= quit)|Update failed.*", "bold bright_red")
    return Group(brand, *body, footer)

class Snapshot:
    """Already-downloaded data, so app.view() does no network work on the screen thread."""
    def __init__(self, engine, data): self.data, self.clock, self.cal = data, engine.clock, engine.cal
    def get(self, symbol, interval): return self.data[interval]

def fetch(engine, st):
    try:
        st["new"] = {i: engine.get(st["symbol"], i) for i in STEP}; st["error"] = ""
    except Exception as exc:
        st["error"] = str(exc)
    st["busy"] = False

def read_key():
    import msvcrt
    if not msvcrt.kbhit(): return None
    k = msvcrt.getwch()
    if k in ("\x00", "\xe0"):
        return {"K": "a", "M": "d", "H": "+", "P": "-"}.get(msvcrt.getwch())
    return k.lower()

def run(cfg, engine, pf, symbol, screen="price", tf=None):
    if hasattr(sys.stdout, "reconfigure"): sys.stdout.reconfigure(encoding="utf-8")
    console = Console()
    st = dict(symbol=symbol, view=screen, tf=tf or "15m", zoom=60, offset=0, signal="n/a",
              on={"ema", "vwap", "levels"}, data={}, new=None, busy=False, error="")
    interactive = sys.platform == "win32" and console.is_terminal
    def start():
        if not st["busy"]:
            st["busy"] = True
            threading.Thread(target=fetch, args=(engine, st), daemon=True).start()
    def apply():
        if st["new"]:
            st["data"], st["new"] = st["new"], None
            try: st["signal"] = view(Snapshot(engine, st["data"]), cfg, pf, symbol)[0]["signal"]
            except Exception: st["signal"] = "n/a"
    if not interactive:
        fetch(engine, st); apply()
        console.print(render(st, pf, console.width, max(30, console.height)))
        return 0
    try: return loop(console, st, cfg, pf, start, apply)
    except KeyboardInterrupt: return 0

def loop(console, st, cfg, pf, start, apply):
    start(); due = time.time() + cfg["watch_seconds"]; seen = None
    with Live(console=console, screen=True, auto_refresh=False) as live:
        while True:
            key = read_key()
            if key == "q": return 0
            if key in ("1", "2", "3"): st["tf"], st["offset"] = list(STEP)[int(key) - 1], 0
            elif key == "a": st["offset"] += 10
            elif key == "d": st["offset"] -= 10
            elif key in ("+", "="): st["zoom"] = max(20, min(st["zoom"], console.width) - 10)
            elif key == "-": st["zoom"] = min(st["zoom"] + 10, max(20, console.width - LEFT - 1))
            elif key in TOGGLES: st["on"] ^= {TOGGLES[key]}
            elif key in ("s", "i", "p", "n", "w"):
                st["view"] = dict(s="price", i="indicators", p="portfolio", n="pnl", w="drawdown")[key]
            if key == "r" or time.time() >= due:
                start(); due = time.time() + cfg["watch_seconds"]
            apply()
            now = (key, st["busy"], st["error"], tuple(console.size), int(time.time() // 10))
            if key or now[1:] != seen:  # redraw only on change, to limit flicker
                seen = now[1:]
                try: live.update(render(st, pf, console.width, console.height), refresh=True)
                except Exception as exc: live.update(Text(f"Cannot draw: {exc}"), refresh=True)
            time.sleep(0.05)
