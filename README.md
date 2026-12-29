**Easiest way: double-click START_BOT.bat**

# NSE Analysis and Paper-Trading Bot 

No orders are placed. No real money is involved.

## Setup (PowerShell, inside this folder)
    powershell -ExecutionPolicy Bypass -File .\setup.ps1

## Use (after activating .venv: .\.venv\Scripts\Activate.ps1)
    python main.py                      # market data
    python main.py analyse RELIANCE.NS  # signal + Ollama explanation
    python main.py chart RELIANCE.NS --timeframe 15m   # also: chart portfolio | pnl | drawdown
    python main.py watch RELIANCE.NS    # alerts only unless paper is on
    python main.py paper start | paper stop
    python main.py buy RELIANCE.NS --quantity 5
    python main.py portfolio | positions | history | performance | backtest

Set ollama.model in config.json to the name shown by `ollama list`.
Telegram: set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID environment variables.

## Limitations
- Not built: Stochastic RSI, ROC, historical volatility, candlestick patterns, divergence, market structure,
  broker live feed, custom date-range buttons (use + and -), ADX/indicator checkboxes (use the e/v/l/b keys).
- Charts draw inside the terminal. Keys are listed at the bottom of the chart screen; q quits.
- Stops are checked once per watch cycle on the latest price, so moves between checks are missed.
- While data is stale there are no automatic exits either, including stop-loss and square-off.
- The strategy is untuned and unproven. Backtest periods are only reported, nothing is fitted.
- Charges are estimates.
- Yahoo Finance is unofficial and may be delayed. A delayed feed will often show STALE
  with signals blocked. That is deliberate; raise `stale_after_minutes` only knowingly.
- No broker feed yet: `MarketDataAdapter` is the interface for one.
- Holidays are listed for 2026 and 2027 only (copied from marketcalls.in; 2027 matches
  NSE circular CMTR78111). Update `config.json` for later changes.
- Muhurat and other special sessions are ignored.
- Gap counts may include candles Yahoo never published.
