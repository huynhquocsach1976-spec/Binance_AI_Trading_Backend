"""Các endpoint backtest. Mỗi endpoint lấy nến (Kraken hoặc CSV) rồi chạy một phiên bản engine/diagnostic."""
from fastapi import APIRouter

from core.market_data import get_backtest_candles, validate_symbol

from backtest.engine import run_backtest
from backtest.v12 import run_multi_backtest, run_symbol_backtest
from backtest.diagnostic import run_diagnostic
from backtest.diagnostic_v14 import run_diagnostic_v14
from backtest.diagnostic_v16 import run_diagnostic as run_diagnostic_v16
from backtest.filtered_v15 import run_filtered_diagnostic_v15
from backtest.parity_v15 import run_parity_check

STRATEGY = "Signal v1.6.1"

router = APIRouter()


def _run(symbol: str, candles: int, fn, **extra):
    """Khung chung: kiểm tra mã, lấy nến, chạy fn(data), gói kết quả. Lỗi -> {"status": "error"}."""
    try:
        symbol = validate_symbol(symbol)
        data = get_backtest_candles(symbol, candles)
        result = fn(symbol, data)
        return {"status": "ok", "symbol": symbol, "candles": candles, **extra, "strategy": STRATEGY, "result": result}
    except Exception as exc:
        return {"status": "error", "message": str(exc)}


@router.get("/backtest/{symbol}")
def backtest(symbol: str, candles: int = 720, initial_balance: float = 1000):
    return _run(symbol, candles, lambda s, d: run_backtest(d, initial_balance=initial_balance))


@router.get("/backtest-v12/{symbol}")
def backtest_v12(symbol: str, candles: int = 720, initial_balance: float = 1000):
    return _run(symbol, candles, lambda s, d: run_symbol_backtest(s, d, initial_balance))


@router.get("/backtest-all")
def backtest_all(candles: int = 720, initial_balance: float = 1000):
    # LƯU Ý: đang lỗi từ trước khi dọn code — run_multi_backtest() không nhận tham số candles.
    try:
        result = run_multi_backtest(candles=candles, initial_balance=initial_balance)
        return {"status": "ok", "candles": candles, "strategy": STRATEGY, "result": result}
    except Exception as exc:
        return {"status": "error", "message": str(exc)}


@router.get("/backtest-diagnostic/{symbol}")
def backtest_diagnostic(symbol: str, candles: int = 720):
    return _run(symbol, candles, lambda s, d: run_diagnostic(d))


@router.get("/backtest-diagnostic-v14/{symbol}")
def backtest_diagnostic_v14(symbol: str, candles: int = 720):
    # LƯU Ý: đang lỗi từ trước khi dọn code — run_diagnostic_v14() cần kết quả engine, không phải danh sách nến.
    return _run(symbol, candles, lambda s, d: run_diagnostic_v14(d))


@router.get("/backtest-filtered-v15/{symbol}")
def backtest_filtered_v15(symbol: str, candles: int = 720, mode: str = "BASELINE"):
    # LƯU Ý: đang lỗi từ trước khi dọn code — run_filtered_diagnostic_v15() không nhận tham số mode.
    return _run(symbol, candles, lambda s, d: run_filtered_diagnostic_v15(d, mode=mode), mode=mode)


@router.get("/backtest-parity-v15/{symbol}")
def backtest_parity_v15(symbol: str, candles: int = 720):
    return _run(symbol, candles, lambda s, d: run_parity_check(d))


@router.get("/backtest-diagnostic-v16/{symbol}")
def backtest_diagnostic_v16(symbol: str, candles: int = 720):
    return _run(symbol, candles, lambda s, d: run_diagnostic_v16(d))
