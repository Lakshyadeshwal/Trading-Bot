import argparse
import json
import os
import shutil
import sys
from pathlib import Path
from urllib.request import urlopen

from rich.console import Console
from rich.table import Table

import app
import theme
from data.market_data import MarketDataEngine, MarketDataError

ROOT = Path(__file__).resolve().parent
console = Console()


def check_environment() -> None:
    console.print(f"Python: {sys.version.split()[0]} ({sys.executable})")
    console.print(f"Virtual environment: {sys.prefix != sys.base_prefix}")
    console.print(f"Ollama on PATH: {shutil.which('ollama') or 'not found'}")
    try:
        with urlopen("http://127.0.0.1:11434/api/tags", timeout=3) as r:
            names = [m["name"] for m in json.load(r)["models"]]
        console.print(f"Ollama models: {', '.join(names) or 'none'}")
    except Exception as exc:
        console.print(f"Ollama server not reachable (not needed until Phase 4): {exc}")


def show(engine: MarketDataEngine, symbol: str, intervals: list[str]) -> bool:
    ok = True
    for interval in intervals:
        try:
            r = engine.get(symbol, interval)
        except MarketDataError as exc:
            console.print(f"[red]{symbol} {interval}: {exc}[/red]")
            ok = False
            continue
        df = r.candles
        table = Table(title=f"{symbol} {interval} (last 5 candles)", border_style="green", header_style="bold bright_red")
        for name in ("Time (IST)", "Open", "High", "Low", "Close", "Volume", "State"):
            table.add_column(name)
        for ts, row in df.tail(5).iterrows():
            table.add_row(f"{ts:%Y-%m-%d %H:%M}",
                          *(f"{row[c]:,.2f}" for c in ("open", "high", "low", "close")),
                          f"{int(row['volume']):,}",
                          "confirmed" if row["confirmed"] else "PROVISIONAL")
        console.print(table)
        session = df.index[-1].date()
        volume = int(df[df.index.date == session]["volume"].sum())
        console.print(f"Latest available price: ₹{df['close'].iloc[-1]:,.2f} "
                      f"(candle {df.index[-1]:%d %b %H:%M} IST)")
        console.print(f"Volume on {session}: {volume:,}")
        console.print(f"Source: {r.source} | downloaded {r.fetched_at:%d %b %H:%M:%S}")
        state = "STALE" if r.stale else "up to date"
        market = "open" if r.market_open else "closed"
        console.print(f"Market {market} | data {state} | "
                      f"signals allowed: {'yes' if r.signals_allowed else 'NO'}")
        rep = r.report
        console.print(f"Candles {len(df)} | missing {len(rep.missing)} | invalid {rep.invalid_rows} | "
                      f"duplicates {rep.duplicates} | off-session {rep.off_session} | "
                      f"zero-volume {rep.zero_volume}")
        if rep.missing:
            console.print("Recent gaps: " + ", ".join(f"{t:%d %b %H:%M}" for t in rep.missing[-5:]))
        if rep.unchecked_years:
            console.print(f"Gaps not checked for years without a holiday list: {rep.unchecked_years}")
        if r.from_cache:
            console.print(f"[yellow]Using CACHE because the download failed: {r.error}[/yellow]")
    return ok


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="NSE analysis and paper trading")
    parser.add_argument("command", nargs="?", default="fetch", choices=[
        "fetch", "check", "analyse", "watch", "chart", "portfolio", "balance", "history",
        "positions", "performance", "backtest", "paper", "buy", "sell"])
    parser.add_argument("symbol", nargs="?")
    parser.add_argument("--quantity", type=int)
    parser.add_argument("--timeframe", choices=["5m", "15m", "1h"])
    args = parser.parse_args(argv)
    os.chdir(ROOT)
    if args.command != "chart" and args.command != "performance":
        console.print(theme.banner(args.command.upper()))
    if args.command == "check":
        check_environment()
        return 0
    config = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    if args.command == "fetch":
        intervals = [args.timeframe] if args.timeframe else config["timeframes"]
        return 0 if show(MarketDataEngine(config), args.symbol or config["primary_symbol"], intervals) else 1
    try:
        return app.run(args, config, console)
    except (MarketDataError, ValueError) as exc:
        console.print(f"[red]{exc}[/red]")
        return 1
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
