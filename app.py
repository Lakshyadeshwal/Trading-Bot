import time
from analysis import signal, with_hour_trend, indicators
from data.market_data import MarketDataEngine
from extras import explain, notify
import theme
from trading import Portfolio, backtest, exit_check

def view(engine, cfg, pf, symbol):
    """Latest confirmed 15m signal, with 1h trend and 5m entry check."""
    r15, r1h, r5 = (engine.get(symbol, i) for i in ("15m", "1h", "5m"))
    d = with_hour_trend(r15.candles[r15.candles.confirmed], r1h.candles[r1h.candles.confirmed], engine.cal)
    s = signal(d.iloc[-1], d.hour_up.iloc[-1], symbol in pf.positions(), cfg["risk"])
    five = indicators(r5.candles[r5.candles.confirmed]).iloc[-1]
    if s["signal"] == "BUY" and not five.ema9 > five.ema21:
        s["signal"] = "WAIT"; s["against"].append("5m entry not confirmed")
    last = d.iloc[-1]
    s.update(symbol=symbol, price=float(r5.candles.close.iloc[-1]), data_time=str(r5.candles.index[-1]),
             signal_candle=str(d.index[-1]), tradable=all(r.signals_allowed for r in (r15, r1h, r5)),
             **{k: round(float(last[k]), 2) for k in ("rsi", "macd", "vwap", "ema9", "ema21", "ema50", "volume", "vol_sma")})
    return s, r5

def step(engine, cfg, pf, symbol, console):
    s, r5 = view(engine, cfg, pf, symbol)
    if not s["tradable"]:
        console.print(f"{r5.fetched_at:%H:%M} no signal: data stale/cached or market closed"); return
    now, ts = engine.clock(), engine.clock()
    pf.mark(symbol, s["price"], now)
    auto = cfg["auto_trade"] and pf.get("paper") == "on"
    p = pf.positions().get(symbol)
    if p and auto:
        # Uses the current price only, so earlier wicks cannot trigger a fill.
        bar = r5.candles.iloc[-1].copy(); bar["open"] = bar["high"] = bar["low"] = bar["close"] = s["price"]
        hit = exit_check(p, bar, now, cfg["risk"], s["signal"])
        if hit:
            pnl = pf.sell(symbol, p["qty"], hit[0], ts, hit[1])
            notify(f"PAPER SELL {symbol} ({hit[1]}) P&L ₹{pnl:.2f}. Cash ₹{pf.summary()['cash']:.2f}")
    elif s["signal"] == "BUY" and auto and pf.get("bought_"+symbol) != s["signal_candle"] and not pf.blocked(symbol, now):
        q = pf.size(s["price"], s["stop"])
        if q:
            pf.buy(symbol, q, s["price"], ts, s["stop"], s["target"], ", ".join(s["for"]))
            pf.set("bought_"+symbol, s["signal_candle"])
            notify(f"PAPER BUY {q} {symbol} @ {s['price']}. Cash ₹{pf.summary()['cash']:.2f}")
    console.print(f"{now:%H:%M} {symbol} ₹{s['price']:.2f} {s['signal']} score {s['confidence']}", style=theme.colour(s["signal"]))
    if pf.get("last_"+symbol) != s["signal"]:
        pf.set("last_"+symbol, s["signal"])
        notify(f"{symbol} {s['signal']} ₹{s['price']} entry {s.get('entry')} stop {s.get('stop')} target {s.get('target')} "
               f"score {s['confidence']}: {', '.join(s['for'])}. P&L ₹{pf.summary()['total_pnl']:.2f}")

def run(args, cfg, console):
    pf, engine = Portfolio(cfg), MarketDataEngine(cfg)
    cmd = args.command; symbol = args.symbol or cfg["primary_symbol"]
    if cmd == "paper":
        if args.symbol == "stop": pf.set("paper", "off"); console.print("✔ Paper trading stopped", style="bright_green"); return 0
        if args.symbol != "start": raise ValueError("Use: paper start | paper stop")
        pf.set("paper", "on"); cmd, symbol = "watch", cfg["primary_symbol"]
    if cmd == "watch":
        console.print("Watching. Ctrl+C to exit.")
        while True:
            try:
                for sym in dict.fromkeys([symbol, *pf.positions()]):
                    step(engine, cfg, pf, sym, console)
            except Exception as exc:
                console.print(f"[red]{exc}[/red]")
            time.sleep(cfg["watch_seconds"])
    if cmd == "analyse":
        s, _ = view(engine, cfg, pf, symbol)
        if not s["tradable"]: console.print("[yellow]NOT ACTIONABLE: stale, cached or market closed[/yellow]")
        console.print(theme.card(str(s), s["signal"], theme.colour(s["signal"]))); console.print(theme.card(str(explain(cfg, symbol, s)), "AI EXPLANATION"))
    elif cmd in ("chart", "performance"):
        import termui
        screen = "portfolio" if cmd == "performance" else symbol if symbol in ("portfolio", "pnl", "drawdown") else "price"
        if screen != "price" or cmd == "performance": symbol = cfg["primary_symbol"]
        return termui.run(cfg, engine, pf, symbol, screen, args.timeframe)
    elif cmd in ("portfolio", "balance"):
        for k, v in pf.summary().items():
            colour = "green" if k.endswith(("pnl", "realised", "return_pct")) and v > 0 else "red" if v < 0 else "white"
            console.print(f"{k:>12}: [{colour}]{v:,.2f}[/{colour}]")
    elif cmd == "positions": console.print(theme.card(str(pf.positions() or "No open positions"), "POSITIONS"))
    elif cmd == "history":
        for row in pf.db.execute("SELECT * FROM trades"):
            console.print(f"{row[0][:19]} {row[1]} {row[2]} {row[3]} @ {row[4]} pnl ₹{row[6]/100:.2f} ({row[7]})", style=theme.colour(row[2]))
    elif cmd == "backtest":
        r15, r1h = engine.get(symbol, "15m"), engine.get(symbol, "1h")
        d = with_hour_trend(r15.candles[r15.candles.confirmed], r1h.candles[r1h.candles.confirmed], engine.cal)
        n = len(d)
        for name, a, b in (("train", 0, .6), ("validation", .6, .8), ("test", .8, 1)):
            part = d.iloc[int(n*a):int(n*b)]
            console.print(name, f"{part.index[0]:%d %b} to {part.index[-1]:%d %b}", backtest(part, cfg))
    elif cmd in ("buy", "sell"):
        if not args.quantity: raise ValueError("--quantity is required")
        r = engine.get(symbol, "5m")
        if not r.signals_allowed: raise ValueError("Refused: price is stale/cached or market is closed")
        price, now = float(r.candles.close.iloc[-1]), engine.clock()
        if cmd == "buy":
            sig, _ = view(engine, cfg, pf, symbol)
            if "stop" not in sig: raise ValueError("Refused: not enough history to set a stop-loss")
            pf.buy(symbol, args.quantity, price, now, sig["stop"], sig["target"])
        else:
            pf.sell(symbol, args.quantity, price, now)
        pf.mark(symbol, price, now)
        notify(f"PAPER {cmd.upper()} {args.quantity} {symbol} near ₹{price}")
        console.print(theme.account(pf.summary()))
    return 0
