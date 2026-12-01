"""Các đường dẫn (endpoint) để GitHub gọi bot chạy trên Render (máy chủ ngoài Mỹ).
  GET  /bot/check  : kiểm tra máy chủ Render có được Binance cho phép kết nối không (công khai, vô hại)
  POST /bot/run    : chạy bot 1 lần. BẮT BUỘC header X-Bot-Token khớp biến môi trường BOT_TOKEN.
Khóa Binance chỉ nằm trong biến môi trường của Render, không nằm trong code."""
import os, hmac, urllib.request, urllib.error
from fastapi import APIRouter, Body, Header, HTTPException
from fastapi.responses import HTMLResponse

router = APIRouter()

def _ping(url):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=15) as r: return r.status
    except urllib.error.HTTPError as e: return e.code
    except Exception as e: return f"lỗi: {e}"

@router.get("/bot/check")
def bot_check():
    t, l = _ping("https://testnet.binance.vision/api/v3/ping"), _ping("https://api.binance.com/api/v3/ping")
    return {"testnet": t, "live": l, "ket_luan": "OK, máy chủ này dùng được" if t == 200 else "Binance đang CHẶN khu vực của máy chủ này (451) -> cần đổi Region sang Singapore"}

@router.post("/bot/run")
def bot_run(payload: dict = Body(default={}), x_bot_token: str = Header(default="")):
    expected = os.environ.get("BOT_TOKEN", "")
    if not expected or not hmac.compare_digest(x_bot_token, expected): raise HTTPException(status_code=403, detail="forbidden")
    import binance_bot
    try: state, events, summary = binance_bot.run(payload.get("state"))
    except Exception as e: raise HTTPException(status_code=500, detail=str(e)[:600])
    return {"state": state, "events": events, "summary": summary}

@router.post("/bot/selftest")
def bot_selftest(x_bot_token: str = Header(default="")):
    """Thử toàn bộ đường đặt lệnh trên TESTNET (tiền giả). Cần X-Bot-Token."""
    expected = os.environ.get("BOT_TOKEN", "")
    if not expected or not hmac.compare_digest(x_bot_token, expected): raise HTTPException(status_code=403, detail="forbidden")
    import binance_bot
    try: return {"ok": True, "report": binance_bot.selftest()}
    except Exception as e: raise HTTPException(status_code=500, detail=str(e)[:1500])


# ---------------- Bảng điều khiển ----------------
_PANEL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "panel.html")

def _auth(tok):
    expected = os.environ.get("BOT_TOKEN", "")
    if not expected or not hmac.compare_digest(tok, expected): raise HTTPException(status_code=403, detail="Sai BOT_TOKEN")

def _call(fn, *a):
    import binance_bot as _bb
    try: return fn(*a)
    except HTTPException: raise
    except _bb.BinanceBan as e: raise HTTPException(status_code=429, detail=str(e))
    except PermissionError as e: raise HTTPException(status_code=403, detail=str(e))
    except (ValueError, KeyError) as e: raise HTTPException(status_code=400, detail=str(e))
    except Exception as e: raise HTTPException(status_code=500, detail=str(e)[:600])

@router.get("/bot/panel", response_class=HTMLResponse)
def bot_panel_page():
    return open(_PANEL, encoding="utf-8").read()

@router.get("/bot/api/status")
def api_status(x_bot_token: str = Header(default="")):
    _auth(x_bot_token); import bot_panel; return _call(bot_panel.status)

@router.post("/bot/api/order")
def api_order(payload: dict = Body(default={}), x_bot_token: str = Header(default="")):
    _auth(x_bot_token); import bot_panel; return _call(bot_panel.place, payload)

@router.post("/bot/api/cancel")
def api_cancel(payload: dict = Body(default={}), x_bot_token: str = Header(default="")):
    _auth(x_bot_token); import bot_panel; return _call(bot_panel.cancel, payload)

@router.get("/bot/api/watch")
def api_watch(x_bot_token: str = Header(default="")):
    _auth(x_bot_token); import bot_watch; return _call(bot_watch.analyze)

@router.get("/bot/api/market")
def api_market(top: int = 10, min_vol: float = None, x_bot_token: str = Header(default="")):
    _auth(x_bot_token); import bot_watch; return _call(lambda: bot_watch.market(top=top, min_vol=min_vol))

@router.get("/bot/api/portfolio")
def api_portfolio(x_bot_token: str = Header(default="")):
    _auth(x_bot_token); import bot_watch; return _call(bot_watch.portfolio)
