"""Automated tests. ALL PRICES HERE ARE SYNTHETIC TEST DATA, not market data."""
import io, json, sys, types
from pathlib import Path
from types import SimpleNamespace as NS
import numpy as np, pandas as pd, pytest
from rich.console import Console
try:
    import data.market_data
except ImportError:
    m = types.ModuleType("data.market_data"); m.MarketDataEngine = m.MarketDataError = Exception
    sys.modules["data"] = types.ModuleType("data"); sys.modules["data.market_data"] = m
import analysis, app, termui, trading

CFG = json.loads((Path(__file__).parent / "config.json").read_text(encoding="utf-8"))
NOW = pd.Timestamp("2026-12-01 11:00", tz="Asia/Kolkata")

def candles(n=300):
    ix = pd.date_range("2026-11-20 09:15", periods=n, freq="15min", tz="Asia/Kolkata")
    c = pd.Series(1000 + np.random.default_rng(1).standard_normal(n).cumsum() * 3, index=ix)
    return pd.DataFrame(dict(open=c - 1, high=c + 4, low=c - 4, close=c, volume=500, confirmed=True), index=ix)

class Engine:
    cal = NS(candle_end=lambda t, i: t + pd.Timedelta(minutes=termui.STEP[i]))
    def clock(self): return NOW
    def get(self, symbol, interval):
        return NS(candles=candles(), stale=False, from_cache=False, market_open=True,
                  signals_allowed=True, fetched_at=NOW)

@pytest.fixture
def pf(tmp_path): return trading.Portfolio(CFG, str(tmp_path / "t.db"))

def test_buy_sell_accounting_and_persistence(pf, tmp_path):
    pf.buy("T", 10, 1000, NOW, 985, 1030)
    fee_in = trading.costs("BUY", 1000.5 * 10, CFG["costs"])
    assert pf.summary()["cash"] == pytest.approx(100000 - 10005 - fee_in)
    pnl = pf.sell("T", 10, 1010, NOW)
    fee_out = trading.costs("SELL", 1009.5 * 10, CFG["costs"])
    assert pnl == pytest.approx(10095 - fee_out - 10005 - fee_in, abs=0.02)
    again = trading.Portfolio(CFG, str(tmp_path / "t.db"))
    assert again.summary()["cash"] == pytest.approx(100000 + pnl) and not again.positions()

def test_partial_sell_and_rejections(pf):
    pf.buy("T", 10, 1000, NOW); pf.sell("T", 4, 1000, NOW)
    assert pf.positions()["T"]["qty"] == 6
    with pytest.raises(ValueError): pf.sell("T", 7, 1000, NOW)
    with pytest.raises(ValueError): pf.buy("T", 1000, 1000, NOW)

@pytest.mark.parametrize("o,h,l,expected", [(1000, 1005, 980, (985, "stop-loss")),
    (1000, 1040, 995, (1030, "take-profit")), (970, 975, 960, (970, "stop-loss"))])
def test_stop_and_target(o, h, l, expected):
    bar = NS(open=o, high=h, low=l, close=1000)
    assert trading.exit_check(dict(stop=985, target=1030), bar, NOW, CFG["risk"], None) == expected

def test_indicators_match_direct_calculation():
    df = candles(); d = analysis.indicators(df)
    assert d.sma20.iloc[-1] == pytest.approx(df.close.tail(20).mean())
    assert d.ema9.iloc[-1] == pytest.approx(df.close.ewm(span=9, adjust=False).mean().iloc[-1])
    assert d.resistance.iloc[-1] == df.high.iloc[-21:-1].max()
    assert d.rsi.dropna().between(0, 100).all()

def test_command_line_buy_sets_stop_and_target(pf, monkeypatch):
    monkeypatch.setattr(app, "Portfolio", lambda cfg: pf)
    monkeypatch.setattr(app, "MarketDataEngine", lambda cfg: Engine())
    app.run(NS(command="buy", symbol="T", quantity=2), CFG, Console(file=io.StringIO()))
    p = pf.positions()["T"]
    assert p["stop"] < p["last"] < p["target"]

def state(**kw):
    base = dict(symbol="T", view="price", tf="15m", zoom=60, offset=0, signal="WAIT",
                on={"ema", "vwap", "levels"}, data={"15m": Engine().get("T", "15m")}, busy=False, error="")
    return {**base, **kw}

def draw(st, pf, w, h):
    con = Console(width=w, height=h, record=True, file=io.StringIO(), force_terminal=True)
    con.print(termui.render(st, pf, w, h)); return con.export_text()

@pytest.mark.parametrize("screen", ["price", "indicators", "portfolio", "pnl", "drawdown"])
@pytest.mark.parametrize("w,h", [(80, 30), (120, 40), (200, 60)])
def test_screens_render_and_fit(pf, screen, w, h):
    pf.buy("T", 5, 1000, NOW); pf.mark("T", 1010, NOW); pf.sell("T", 2, 1010, NOW); pf.mark("T", 990, NOW)
    out = draw(state(view=screen), pf, w, h).rstrip().splitlines()
    assert 5 < len(out) <= h and max(map(len, out)) <= w

def test_missing_data_shows_message(pf):
    assert "download failed" in draw(state(data={}, error="download failed"), pf, 100, 30)

def test_keys_with_simulated_keyboard(pf, monkeypatch):
    seen = []
    keys = iter(["2", None, "1", "a", "-", "+", "e", "i", "p", "n", "w", "s", "r", "q"])
    monkeypatch.setattr(termui, "read_key", lambda: next(keys))
    monkeypatch.setattr(termui, "render", lambda st, *a: seen.append((st["view"], st["tf"], "ema" in st["on"])) or "")
    con = Console(file=io.StringIO(), force_terminal=True, width=100, height=30)
    assert termui.loop(con, state(), CFG, pf, lambda: None, lambda: None) == 0
    assert ("price", "15m", True) in seen and ("drawdown", "5m", False) in seen

def test_menu_theme_and_every_option(monkeypatch, tmp_path):
    import builtins, menu, rich.console
    out = io.StringIO(); keys = iter(["1", "3", "2", "y", "4", "1", "y", "2", "5", "y", "6", "50000", "7", "n", "0"])
    class Fake(rich.console.Console):
        def __init__(self): super().__init__(file=out, width=80, force_terminal=False)
        def input(self, prompt=""): self.print(prompt); return next(keys)
    monkeypatch.setattr(rich.console, "Console", Fake)
    monkeypatch.setattr(menu, "MarketDataEngine", lambda cfg: Engine())
    pf = trading.Portfolio(CFG, str(tmp_path / "m.db"))
    monkeypatch.setattr(menu, "Portfolio", lambda cfg: pf)
    monkeypatch.setattr(termui, "run", lambda *a: 0)
    menu.main()
    text = out.getvalue(); print(text)
    assert "MADE BY El.Dee" in text and "MAIN MENU" in text and "Sorry" not in text.split("6")[0]
    assert pf.db.execute("SELECT COUNT(*) FROM trades").fetchone()[0] == 2
