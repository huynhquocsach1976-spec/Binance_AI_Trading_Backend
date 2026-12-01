import os
import csv
import math

from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse


# ============================================================
# ROUTER
# ============================================================

router = APIRouter()


# ============================================================
# PATH
# ============================================================

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
HISTORY_DIR = os.path.join(BASE_DIR, "historical")
HTML_FILE = os.path.join(BASE_DIR, "history.html")


# ============================================================
# SYMBOL MAP
# Kraken pair -> tên coin dễ đọc
# ============================================================

SYMBOL_MAP = {
    "XBTUSD": "BTC",
    "BTCUSD": "BTC",
    "BTCUSDT": "BTC",

    "ETHUSD": "ETH",
    "ETHUSDT": "ETH",

    "BNBUSD": "BNB",
    "BNBUSDT": "BNB",

    "SOLUSD": "SOL",
    "SOLUSDT": "SOL",

    "XRPUSD": "XRP",
    "XRPUSDT": "XRP",

    "DOGEUSD": "DOGE",
    "DOGEUSDT": "DOGE",

    "ADAUSD": "ADA",
    "ADAUSDT": "ADA",

    "AVAXUSD": "AVAX",
    "AVAXUSDT": "AVAX",

    "LINKUSD": "LINK",
    "LINKUSDT": "LINK",

    "DOTUSD": "DOT",
    "DOTUSDT": "DOT",

    "TRXUSD": "TRX",
    "TRXUSDT": "TRX",

    "LTCUSD": "LTC",
    "LTCUSDT": "LTC",

    "BCHUSD": "BCH",
    "BCHUSDT": "BCH",

    "ATOMUSD": "ATOM",
    "ATOMUSDT": "ATOM",

    "UNIUSD": "UNI",
    "UNIUSDT": "UNI",

    "ETCUSD": "ETC",
    "ETCUSDT": "ETC",

    "XLMUSD": "XLM",
    "XLMUSDT": "XLM",

    "NEARUSD": "NEAR",
    "NEARUSDT": "NEAR",

    "APTUSD": "APT",
    "APTUSDT": "APT",

    "SUIUSD": "SUI",
    "SUIUSDT": "SUI",

    "SHIBUSD": "SHIB",
    "SHIBUSDT": "SHIB",
}


# ============================================================
# SAFE FLOAT
# ============================================================

def safe_float(value, default=0.0):
    try:
        if value is None:
            return float(default)

        value = str(value).strip()

        if value == "":
            return float(default)

        result = float(value)

        if not math.isfinite(result):
            return float(default)

        return result

    except Exception:
        return float(default)


# ============================================================
# FIND COLUMN
# ============================================================

def find_column(row, names):
    if not row:
        return None

    normalized = {}

    for key in row.keys():
        if key is None:
            continue

        normalized[str(key).strip().lower()] = key

    for name in names:
        key = normalized.get(name.lower())

        if key is not None:
            return key

    return None


# ============================================================
# READ CSV
# ============================================================

def read_csv_file(filepath):
    rows = []

    if not os.path.exists(filepath):
        return rows

    try:
        with open(
            filepath,
            "r",
            encoding="utf-8-sig",
            newline=""
        ) as f:

            reader = csv.DictReader(f)

            for row in reader:
                if row:
                    rows.append(row)

    except Exception:
        return []

    return rows


# ============================================================
# NORMALIZE ROW
# ============================================================

def normalize_row(row):
    date_col = find_column(
        row,
        [
            "date",
            "datetime",
            "time",
            "timestamp",
            "open_time",
            "opentime",
        ]
    )

    open_col = find_column(
        row,
        ["open", "open_price"]
    )

    high_col = find_column(
        row,
        ["high", "high_price"]
    )

    low_col = find_column(
        row,
        ["low", "low_price"]
    )

    close_col = find_column(
        row,
        ["close", "close_price"]
    )

    volume_col = find_column(
        row,
        ["volume", "vol"]
    )

    return {
        "date": str(row.get(date_col, "")) if date_col else "",
        "open": safe_float(row.get(open_col, 0)) if open_col else 0,
        "high": safe_float(row.get(high_col, 0)) if high_col else 0,
        "low": safe_float(row.get(low_col, 0)) if low_col else 0,
        "close": safe_float(row.get(close_col, 0)) if close_col else 0,
        "volume": safe_float(row.get(volume_col, 0)) if volume_col else 0,
    }


# ============================================================
# SYMBOL FROM FILE NAME
# ============================================================

def pair_from_filename(filename):
    name = os.path.splitext(filename)[0]

    parts = name.split("_")

    if len(parts) >= 1:
        return parts[0].upper()

    return name.upper()


def symbol_from_pair(pair):
    pair = str(pair).upper().strip()

    return SYMBOL_MAP.get(pair, pair)


def timeframe_from_filename(filename):
    name = os.path.splitext(filename)[0]

    parts = name.split("_")

    if len(parts) >= 2:
        return parts[-1]

    return "60"


# ============================================================
# LIST CSV FILES
# ============================================================

def list_history_files():

    if not os.path.exists(HISTORY_DIR):
        return []

    result = []

    for filename in os.listdir(HISTORY_DIR):

        if not filename.lower().endswith(".csv"):
            continue

        filepath = os.path.join(HISTORY_DIR, filename)

        if not os.path.isfile(filepath):
            continue

        pair = pair_from_filename(filename)
        symbol = symbol_from_pair(pair)
        timeframe = timeframe_from_filename(filename)

        rows = read_csv_file(filepath)

        first_date = ""
        last_date = ""

        if rows:
            first_normalized = normalize_row(rows[0])
            last_normalized = normalize_row(rows[-1])

            first_date = first_normalized["date"]
            last_date = last_normalized["date"]

        result.append(
            {
                "filename": filename,
                "pair": pair,
                "symbol": symbol,
                "display_name": f"{symbol} / {timeframe} / {len(rows)} nến",
                "timeframe": timeframe,
                "rows": len(rows),
                "first_date": first_date,
                "last_date": last_date,
                "size_kb": round(
                    os.path.getsize(filepath) / 1024,
                    2
                ),
                "source": "PROJECT_LOCAL_HISTORY",
                "binance_called": False,
            }
        )

    # BTC trước, sau đó alphabet
    result.sort(
        key=lambda x: (
            0 if x["symbol"] == "BTC" else 1,
            x["symbol"],
            x["timeframe"],
        )
    )

    return result


# ============================================================
# API: LIST FILES
# ============================================================

@router.get("/history/api/files")
def history_files():

    files = list_history_files()

    return {
        "success": True,
        "count": len(files),
        "files": files,
        "history_directory": "historical",
        "source": "PROJECT_LOCAL_HISTORY",
        "binance_called": False,
        "message": "Chỉ đọc file CSV lịch sử trong project.",
    }


# ============================================================
# API: READ DATA
# ============================================================

@router.get("/history/api/data")
def history_data(
    file: str,
    limit: int = 500
):

    if not file:
        raise HTTPException(
            status_code=400,
            detail="Thiếu tên file."
        )

    if "/" in file or "\\" in file or ".." in file:
        raise HTTPException(
            status_code=400,
            detail="Tên file không hợp lệ."
        )

    if not file.lower().endswith(".csv"):
        raise HTTPException(
            status_code=400,
            detail="Chỉ cho phép file CSV."
        )

    if limit < 1:
        limit = 1

    if limit > 5000:
        limit = 5000

    filepath = os.path.join(
        HISTORY_DIR,
        file
    )

    if not os.path.exists(filepath):
        raise HTTPException(
            status_code=404,
            detail=f"Không tìm thấy file {file}"
        )

    rows = read_csv_file(filepath)

    normalized_rows = [
        normalize_row(row)
        for row in rows
    ]

    selected_rows = normalized_rows[-limit:]

    pair = pair_from_filename(file)
    symbol = symbol_from_pair(pair)
    timeframe = timeframe_from_filename(file)

    return {
        "success": True,
        "filename": file,
        "pair": pair,
        "symbol": symbol,
        "timeframe": timeframe,
        "total_rows": len(normalized_rows),
        "returned_rows": len(selected_rows),
        "rows": selected_rows,
        "source": "PROJECT_LOCAL_HISTORY",
        "binance_called": False,
    }


# ============================================================
# PAGE
# ============================================================

@router.get(
    "/history",
    response_class=HTMLResponse
)
def history_page():

    if not os.path.exists(HTML_FILE):
        return HTMLResponse(
            "<h1>Không tìm thấy history.html</h1>",
            status_code=404
        )

    try:
        with open(
            HTML_FILE,
            "r",
            encoding="utf-8"
        ) as f:
            return HTMLResponse(
                f.read()
            )

    except Exception as e:

        return HTMLResponse(
            f"<h1>Lỗi đọc history.html</h1><p>{e}</p>",
            status_code=500
        )
