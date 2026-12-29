import json, os
from urllib.parse import urlencode
from urllib.request import Request, urlopen

def explain(cfg, symbol, sig):
    prompt = ("Explain this rule-based signal. Use only these facts; invent no prices. Mention risks. "
              'Reply as JSON {"summary":"","risks":""}. ' + json.dumps({"symbol": symbol, **sig}, default=float))
    body = json.dumps({"model": cfg["ollama"]["model"], "prompt": prompt, "stream": False, "format": "json"}).encode()
    try:
        req = Request(cfg["ollama"]["url"]+"/api/generate", body, {"Content-Type": "application/json"})
        with urlopen(req, timeout=120) as r: return json.loads(json.load(r)["response"])
    except Exception as exc:
        return {"summary": f"AI unavailable: {exc}", "risks": ""}

def notify(text):
    token, chat = os.getenv("TELEGRAM_BOT_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
    if not (token and chat): return
    try: urlopen(f"https://api.telegram.org/bot{token}/sendMessage", urlencode({"chat_id": chat, "text": text}).encode(), timeout=10)
    except Exception: print("Telegram send failed")

