"""One look for every screen."""
import sys
from rich import box
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

BRAND = "MADE BY El.Dee"
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

def colour(word):
    """Green for good news, red for selling and warnings."""
    return "bright_green" if word in ("BUY", "HOLD", "BULLISH") else "bright_red"

def money(v):
    return Text(f"₹{v:+,.2f}", style="bold bright_green" if v >= 0 else "bold bright_red")

def banner(subtitle=""):
    top = Text.assemble(("▲ ", "bright_green"), ("EL.DEE ", "bold bright_green"),
                        ("TRADING TERMINAL", "bold bright_red"), (" ▼", "bright_red"), justify="center")
    low = Text.assemble((subtitle + "  •  " if subtitle else "", "white"),
                        ("PRACTICE MONEY ONLY", "bold bright_red"), "  •  ", (BRAND, "bold bright_green"), justify="center")
    return Panel(Text("\n", justify="center").join([top, low]), box=box.DOUBLE, border_style="green")

def card(body, title, style="green"):
    return Panel(body, title=f"[bold {style}]{title}[/]", border_style=style, box=box.HEAVY)

def menu(symbol):
    t = Table(box=box.SIMPLE_HEAD, expand=True, header_style="bold bright_red")
    t.add_column("KEY", justify="center", width=5); t.add_column("ACTION"); t.add_column("DETAILS", style="dim")
    for key, name, detail, style in (
            ("1", "What should I do now?", "Latest signal", "bright_green"),
            ("2", "Live screen + live graph", "Candles and indicators", "bright_green"),
            ("3", "BUY (practice)", "Record a purchase", "bright_green"),
            ("4", "SELL (practice)", "Record a sale", "bright_red"),
            ("5", "My money", "Portfolio and graphs", "bright_green"),
            ("6", "Set how much money I have", "Starting capital", "bright_green"),
            ("7", "Start over", "Old records are backed up", "bright_red"),
            ("0", "Exit", "Close the terminal", "bright_red")):
        t.add_row(Text(f" {key} ", style=f"bold black on {style}"), Text(name, style=f"bold {style}"), detail)
    return card(t, f"{symbol} • MAIN MENU", "red")

def account(m):
    t = Table.grid(padding=(0, 4))
    for label, key in (("Cash", "cash"), ("In shares", "holdings"), ("Total", "value")):
        t.add_row(label, Text(f"₹{m[key]:,.2f}", style="bold"))
    t.add_row("Profit / loss", money(m["total_pnl"]))
    return card(t, "MY MONEY", "green" if m["total_pnl"] >= 0 else "red")
