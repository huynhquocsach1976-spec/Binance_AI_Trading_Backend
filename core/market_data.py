"""Lấy dữ liệu nến: giá/lịch sử từ Kraken và file CSV trong thư mục historical/."""
import csv
import os
from datetime import datetime

import requests

KRAKEN_OHLC_URL = "https://api.kraken.com/0/public/OHLC"
KRAKEN_TICKER_URL = "https://api.kraken.com/0/public/Ticker"

PAIR_MAP = {
    "BTCUSDT": "XBTUSD",
    "ETHUSDT": "ETHUSD",
    "SOLUSDT": "SOLUSD",
}

ALLOWED_CANDLES = [720, 1440, 2160, 2880]

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HISTORICAL_DIR = os.path.join(PROJECT_DIR, "historical")


def validate_symbol(symbol: str) -> str:
    symbol = symbol.upper()
    if symbol not in PAIR_MAP:
        raise ValueError(
            f"Symbol không được hỗ trợ: {symbol}. "
            f"Hỗ trợ: {list(PAIR_MAP.keys())}"
        )
    return symbol


def validate_candles(candles: int) -> None:
    if candles not in ALLOWED_CANDLES:
        raise ValueError(f"candles phải là một trong: {ALLOWED_CANDLES}")


# ------------------------------------------------------------
# Kraken
# ------------------------------------------------------------

def get_kraken_ohlc(symbol: str, interval: int = 60):
    symbol = validate_symbol(symbol)
    pair = PAIR_MAP[symbol]

    response = requests.get(
        KRAKEN_OHLC_URL,
        params={"pair": pair, "interval": interval},
        timeout=30,
    )
    response.raise_for_status()
    result = response.json()

    if result.get("error"):
        raise ValueError(f"Kraken API error: {result['error']}")

    result_data = result.get("result", {})
    candles = result_data.get(pair)

    if candles is None:
        # Kraken đôi khi trả tên cặp khác (vd XXBTZUSD) -> lấy khóa đầu tiên
        possible_keys = [key for key in result_data.keys() if key != "last"]
        if possible_keys:
            candles = result_data[possible_keys[0]]

    if not candles:
        raise ValueError(f"Kraken không trả dữ liệu cho {symbol}")

    return candles


def convert_kraken_candles(candles):
    data = []
    for row in candles:
        if len(row) < 7:
            continue
        try:
            timestamp = int(float(row[0]))
            data.append({
                "time": datetime.utcfromtimestamp(timestamp).isoformat(),
                "timestamp": timestamp,
                "open": float(row[1]),
                "high": float(row[2]),
                "low": float(row[3]),
                "close": float(row[4]),
                "volume": float(row[6]),
                "trades": 1.0,
            })
        except Exception:
            continue
    return data


def get_history_data(symbol: str, candles: int = 720):
    symbol = validate_symbol(symbol)
    validate_candles(candles)

    data = convert_kraken_candles(get_kraken_ohlc(symbol, interval=60))
    if not data:
        raise ValueError("Không có dữ liệu lịch sử.")
    return data[-candles:]


def get_ticker_price(symbol: str) -> dict:
    """Giá khớp gần nhất trên Kraken. Trả dict giống endpoint /price."""
    symbol = validate_symbol(symbol)
    response = requests.get(KRAKEN_TICKER_URL, params={"pair": PAIR_MAP[symbol]}, timeout=20)
    response.raise_for_status()
    result = response.json()

    if result.get("error"):
        return {"status": "error", "message": result["error"]}

    ticker_data = result.get("result", {})
    if not ticker_data:
        raise ValueError("Kraken không trả ticker.")

    ticker = next(iter(ticker_data.values()))
    return {"status": "ok", "symbol": symbol, "price": float(ticker["c"][0]), "source": "Kraken"}


# ------------------------------------------------------------
# CSV trong historical/
# ------------------------------------------------------------

def _parse_time(timestamp):
    """Trả (timestamp_value, time_iso). Hỗ trợ giây, mili giây hoặc chuỗi ngày."""
    try:
        timestamp_value = float(timestamp)
    except Exception:
        timestamp_value = timestamp

    try:
        seconds = float(timestamp_value)
        if seconds > 10_000_000_000:  # mili giây
            seconds /= 1000
        time_value = datetime.utcfromtimestamp(seconds).isoformat()
    except Exception:
        time_value = str(timestamp)

    return timestamp_value, time_value


def load_csv_file(filepath: str):
    if not os.path.exists(filepath):
        raise FileNotFoundError(f"Không tìm thấy file CSV: {filepath}")

    data = []
    with open(filepath, "r", encoding="utf-8-sig", newline="") as file:
        for row in csv.DictReader(file):
            try:
                timestamp = row.get("timestamp") or row.get("time") or row.get("date")
                o, h, l, c = row.get("open"), row.get("high"), row.get("low"), row.get("close")
                if not all([timestamp, o, h, l, c]):
                    continue

                timestamp_value, time_value = _parse_time(timestamp)
                data.append({
                    "time": time_value,
                    "timestamp": timestamp_value,
                    "open": float(o),
                    "high": float(h),
                    "low": float(l),
                    "close": float(c),
                    "volume": float(row.get("volume") or 0),
                    "trades": float(row.get("trades") or row.get("count") or 1),
                })
            except Exception:
                continue

    if not data:
        raise ValueError(f"CSV không có dữ liệu hợp lệ: {filepath}")
    return data


def get_backtest_candles(symbol: str, candles: int = 2880):
    """720 nến lấy trực tiếp từ Kraken; nhiều hơn thì đọc historical/<PAIR>_60.csv."""
    symbol = validate_symbol(symbol)
    validate_candles(candles)

    if candles == 720:
        data = get_history_data(symbol, 720)
        if len(data) < 720:
            raise ValueError(f"Kraken chỉ trả {len(data)} candles, cần 720 candles")
        return data[-720:]

    filepath = os.path.join(HISTORICAL_DIR, f"{PAIR_MAP[symbol]}_60.csv")
    data = load_csv_file(filepath)
    if len(data) < candles:
        raise ValueError(f"CSV chỉ có {len(data)} candles, cần {candles} candles")
    return data[-candles:]
