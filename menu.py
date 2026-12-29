"""Friendly menu. Suggestions are for PRACTICE; no real orders are ever placed."""
import json, os, time
from pathlib import Path
import termui
import theme
from app import view
from data.market_data import MarketDataEngine
from trading import Portfolio, exit_check

def advice(s, pf, cfg, now, latest_bar):
    """Turn a signal into (headline, colour, detail lines)."""
    sym, price = s["symbol"], s["price"]
    p = pf.positions().get(sym)
    seen = f"Price ₹{price:,.2f} (candle {s['data_time'][:16]})"
    if not s["tradable"]:
        lines = [seen, "Market is closed or the data is old, so there is nothing to act on."]
        if p and p["stop"]:
            lines.append(f"You hold {p['qty']}: check the live price yourself. Stop ₹{p['stop']:.2f}, target ₹{p['target']:.2f}.")
        return "NO ADVICE RIGHT NOW", "yellow", lines
    if p:
        bar = latest_bar.copy()
        bar["open"] = bar["high"] = bar["low"] = bar["close"] = price
        hit = exit_check(p, bar, now, cfg["risk"], s["signal"])
        gain = price*p["qty"] - p["basis"]/100
        lines = [seen, f"You hold {p['qty']} shares. Gain/loss before selling charges: ₹{gain:,.2f}"]
        if hit:
            return f"TAKE YOUR MONEY BACK: SELL {p['qty']} shares", "red", lines + [f"Why: {hit[1]}"]
        if p["stop"]:
            lines.append(f"Sell if price falls to ₹{p['stop']:.2f} or rises to ₹{p['target']:.2f}.")
        lines.append(f"Sell by {cfg['risk']['square_off']} at the latest.")
        return "HOLD", "cyan", lines
    if s["signal"] != "BUY":
        return "DO NOT INVEST YET: WAIT", "yellow", [seen] + ["Missing: " + x for x in s["against"][:4]]
    why_not = pf.blocked(sym, now)
    qty = pf.size(price, s["stop"])
    if why_not or qty < 1:
        return "DO NOT INVEST", "yellow", [seen, f"Safety rule: {why_not or 'your money is too small for a safe size'}"]
    return f"BUY {qty} shares (about ₹{qty*price:,.0f})", "green", [
        seen,
        f"Sell to limit loss at ₹{s['stop']:.2f} (about ₹{qty*(price-s['stop']):,.0f} loss, plus charges)",
        f"Sell to take profit at ₹{s['target']:.2f} (about ₹{qty*(s['target']-price):,.0f}, before charges)",
        f"Otherwise sell by {cfg['risk']['square_off']}.",
        f"Rule score {s['confidence']}/100 (not a chance of profit)"]

def set_money(pf, amount):
    if pf.db.execute("SELECT COUNT(*) FROM trades").fetchone()[0]:
        raise ValueError("You already have trades. Choose 'Start over' first.")
    pf.set("initial", round(amount*100)); pf.set("cash", round(amount*100))

def main():
    from rich.console import Console
    os.chdir(Path(__file__).resolve().parent)
    cfg = json.loads(Path("config.json").read_text(encoding="utf-8"))
    console, engine, pf = Console(), MarketDataEngine(cfg), Portfolio(cfg)
    sym = cfg["primary_symbol"]

    def show_advice():
        s, r5 = view(engine, cfg, pf, sym)
        now = engine.clock()
        if s["tradable"]:
            pf.mark(sym, s["price"], now)
        head, colour, lines = advice(s, pf, cfg, now, r5.candles.iloc[-1])
        colour = {"yellow": "bright_red", "cyan": "bright_green", "green": "bright_green", "red": "bright_red"}[colour]
        console.print(theme.card("\n".join(lines), head, colour))
        return s

    while True:
        console.print(theme.banner("NSE"))
        console.print(theme.menu(sym))
        choice = console.input("[bold bright_green]Type a number and press Enter ❯ [/]").strip()
        try:
            if choice == "0":
                return
            elif choice == "1":
                show_advice()
            elif choice == "2":
                termui.run(cfg, engine, pf, sym)
            elif choice in ("3", "4"):
                s = show_advice()
                if not s["tradable"]:
                    continue
                side = "buy" if choice == "3" else "sell"
                tone = "bright_green" if side == "buy" else "bright_red"
                console.print(theme.card(f"Price ₹{s['price']:,.2f}", f"{side.upper()} (PRACTICE)", tone))
                qty = int(console.input(f"[bold {tone}]How many shares to {side}? ❯ [/]"))
                if console.input(f"[bold {tone}]Record practice {side} of {qty}? (y/n) ❯ [/]").lower() != "y":
                    continue
                now = engine.clock()
                if side == "buy":
                    pf.buy(sym, qty, s["price"], now, s.get("stop"), s.get("target"))
                else:
                    pf.sell(sym, qty, s["price"], now)
                pf.mark(sym, s["price"], now)
                console.print("[bold bright_green]✔ Saved.[/]")
            elif choice == "5":
                m = pf.summary()
                console.print(theme.account(m))
                if console.input("[bold bright_green]Show graphs? (y/n) ❯ [/]").lower() == "y":
                    termui.run(cfg, engine, pf, sym, "portfolio")
            elif choice == "6":
                set_money(pf, float(console.input("[bold bright_green]Amount in rupees ❯ [/]").replace(",", "")))
                console.print("[bold bright_green]✔ Saved.[/]")
            elif choice == "7" and console.input("[bold bright_red]Start over? Old records are kept as a backup. (y/n) ❯ [/]").lower() == "y":
                pf.db.close()
                os.replace(cfg["db"], f"backup_{int(time.time())}_{cfg['db']}")
                pf = Portfolio(cfg)
        except Exception as exc:
            console.print(f"[bold bright_red]✖ Sorry: {exc}[/]")

if __name__ == "__main__":
    main()
