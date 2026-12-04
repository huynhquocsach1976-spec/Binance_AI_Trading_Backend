"""Binance AI Trading Backend — máy chủ FastAPI (Render chạy: uvicorn main:app).

Các nhóm endpoint:
  - main.py              : /, /health, /price, /history, /ai/analyze
  - backtest/routes.py   : /backtest*, /backtest-diagnostic*, ...
  - bot_routes.py        : /bot/* (bot Binance, bảng điều khiển)
  - history_page.py      : /history (trang xem dữ liệu lịch sử)
  - binance_market_page.py: /binance-market (trang quét thị trường)
  - terminal_page.py     : /terminal (bảng theo dõi thị trường: biểu đồ nến, sổ lệnh)
  - intraday_page.py     : /intraday (kết quả bot giao dịch trong ngày – tiền giả)
"""
from datetime import datetime

from fastapi import FastAPI
from pydantic import BaseModel

from ai_analyzer import analyze_market
from core.market_data import get_history_data, get_ticker_price, validate_symbol

from backtest.routes import router as backtest_router, STRATEGY
from bot_routes import router as bot_router
from history_page import router as history_router
from binance_market_page import router as binance_market_router
from terminal_page import router as terminal_router
from intraday_page import router as intraday_router
from token_guard import bot_token_guard

VERSION = "1.6.0"

app = FastAPI(
    title="Binance AI Trading Backend",
    description=f"AI Trading Backend - {STRATEGY}",
    version=VERSION,
)


class AnalyzeRequest(BaseModel):
    symbol: str = "BTCUSDT"


@app.get("/")
def root():
    return {
        "status": "ok",
        "message": "Binance AI Trading Backend đang chạy!",
        "version": VERSION,
        "strategy": STRATEGY,
        "time": datetime.utcnow().isoformat(),
    }


@app.get("/health")
def health():
    return {"status": "ok", "message": "Backend hoạt động bình thường", "version": VERSION}


@app.get("/price/{symbol}")
def get_price(symbol: str):
    try:
        return get_ticker_price(symbol)
    except Exception as exc:
        return {"status": "error", "message": str(exc)}


@app.get("/history/{symbol}")
def history(symbol: str, candles: int = 720):
    try:
        data = get_history_data(symbol, candles)
        return {
            "status": "ok",
            "symbol": symbol.upper(),
            "timeframe": "1h",
            "candles": candles,
            "actual_candles": len(data),
            "source": "Kraken",
            "data": data,
        }
    except Exception as exc:
        return {"status": "error", "message": str(exc)}


@app.post("/ai/analyze")
def ai_analyze(request: AnalyzeRequest):
    """Phân tích bằng chỉ báo kỹ thuật (EMA/RSI/ATR/VWAP) — không dùng mô hình AI."""
    try:
        symbol = validate_symbol(request.symbol)
        result = analyze_market(get_history_data(symbol, 720))
        return {"status": "ok", "symbol": symbol, "strategy": STRATEGY, "result": result}
    except Exception as exc:
        return {"status": "error", "message": str(exc)}


# Chống dò mật khẩu BOT_TOKEN cho các endpoint /bot/...
app.middleware("http")(bot_token_guard)

# Thứ tự include: backtest -> bot -> history -> binance-market -> terminal -> intraday
app.include_router(backtest_router)
app.include_router(bot_router)
app.include_router(history_router)
app.include_router(binance_market_router)
app.include_router(terminal_router)
app.include_router(intraday_router)
