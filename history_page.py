# history_page.py

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pathlib import Path
import csv


# ============================================================
# CONFIG
# ============================================================

router = APIRouter()

BASE_DIR = Path(__file__).resolve().parent

HISTORICAL_DIR = BASE_DIR / "historical"

HISTORY_HTML = BASE_DIR / "history.html"


# ============================================================
# SYMBOL MAP
# ============================================================

SYMBOL_MAP = {
    "XBTUSD": "BTC",
    "XXBTZUSD": "BTC",

    "ETHUSD": "ETH",
    "XETHZUSD": "ETH",

    "BNBUSD": "BNB",
    "SOLUSD": "SOL",
    "XRPUSD": "XRP",
    "DOGEUSD": "DOGE",
    "ADAUSD": "ADA",
    "AVAXUSD": "AVAX",
    "LINKUSD": "LINK",
    "DOTUSD": "DOT",
    "TRXUSD": "TRX",
    "LTCUSD": "LTC",
    "BCHUSD": "BCH",
    "ATOMUSD": "ATOM",
    "UNIUSD": "UNI",
    "ETCUSD": "ETC",
    "XLMUSD": "XLM",
    "NEARUSD": "NEAR",
    "APTUSD": "APT",
    "SUIUSD": "SUI",
    "SHIBUSD": "SHIB",
}


# ============================================================
# HELPER
# ============================================================

def get_symbol_from_filename(filename: str) -> str:
    """
    Ví dụ:

    XBTUSD_60.csv -> BTC
    ETHUSD_60.csv -> ETH
    SOLUSD_60.csv -> SOL
    """

    name = Path(filename).stem

    if name.endswith("_60"):
        name = name[:-3]

    return SYMBOL_MAP.get(
        name.upper(),
        name.upper()
    )


def safe_float(value, default=0.0):
    try:
        if value is None:
            return float(default)

        value = float(value)

        if value != value:
            return float(default)

        return value

    except Exception:
        return float(default)


# ============================================================
# NORMALIZE CSV ROW
# ============================================================

def normalize_row(row: dict):
    """
    Chuẩn hóa dữ liệu CSV về dạng:

    timestamp
    open
    high
    low
    close
    volume
    """

    timestamp = (
        row.get("timestamp")
        or row.get("time")
        or row.get("date")
        or row.get("Date")
        or ""
    )

    open_price = (
        row.get("open")
        or row.get("Open")
        or ""
    )

    high_price = (
        row.get("high")
        or row.get("High")
        or ""
    )

    low_price = (
        row.get("low")
        or row.get("Low")
        or ""
    )

    close_price = (
        row.get("close")
        or row.get("Close")
        or ""
    )

    volume = (
        row.get("volume")
        or row.get("Volume")
        or ""
    )

    return {
        "timestamp": timestamp,
        "open": safe_float(open_price),
        "high": safe_float(high_price),
        "low": safe_float(low_price),
        "close": safe_float(close_price),
        "volume": safe_float(volume),
    }


# ============================================================
# READ CSV
# ============================================================

def read_csv_file(path: Path):

    if not path.exists():
        raise FileNotFoundError(
            f"Không tìm thấy file: {path.name}"
        )

    rows = []

    with path.open(
        "r",
        encoding="utf-8-sig",
        newline=""
    ) as f:

        reader = csv.DictReader(f)

        for row in reader:

            if not row:
                continue

            normalized = normalize_row(row)

            # Bỏ dòng không có giá đóng cửa
            if normalized["close"] == 0:
                continue

            rows.append(normalized)

    return rows


# ============================================================
# LIST HISTORY FILES
# ============================================================

@router.get("/history/api/files")
def get_history_files():

    HISTORICAL_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    files = sorted(
        HISTORICAL_DIR.glob("*.csv")
    )

    result = []

    for path in files:

        try:

            rows = read_csv_file(path)

            if not rows:
                continue

            first_close = rows[0]["close"]

            last_close = rows[-1]["close"]

            if first_close != 0:

                change_pct = (
                    (last_close - first_close)
                    / first_close
                    * 100
                )

            else:

                change_pct = 0.0

            max_volume = max(
                (
                    row["volume"]
                    for row in rows
                ),
                default=0.0
            )

            result.append({

                "file": path.name,

                "filename": path.name,

                "symbol": get_symbol_from_filename(
                    path.name
                ),

                "candles": len(rows),

                "first_close": first_close,

                "last_close": last_close,

                "change_pct": change_pct,

                "max_volume": max_volume,

            })

        except Exception:

            # File lỗi thì bỏ qua
            # Không làm hỏng toàn bộ trang

            continue

    return {
        "files": result,
        "count": len(result)
    }


# ============================================================
# GET DATA OF ONE CSV
# ============================================================

@router.get("/history/api/data")
def get_history_data(
    file: str,
    limit: int = 4000
):

    if not file:

        raise HTTPException(
            status_code=400,
            detail="Thiếu tên file"
        )

    # ========================================================
    # SECURITY
    # Không cho truy cập file ngoài historical/
    # ========================================================

    filename = Path(file).name

    if filename != file:

        raise HTTPException(
            status_code=400,
            detail="Tên file không hợp lệ"
        )

    if not filename.lower().endswith(".csv"):

        raise HTTPException(
            status_code=400,
            detail="Chỉ cho phép file CSV"
        )

    path = HISTORICAL_DIR / filename

    if not path.exists():

        raise HTTPException(
            status_code=404,
            detail=f"Không tìm thấy file: {filename}"
        )

    # ========================================================
    # READ
    # ========================================================

    try:

        rows = read_csv_file(path)

    except Exception as e:

        raise HTTPException(
            status_code=500,
            detail=f"Lỗi đọc CSV: {str(e)}"
        )

    # ========================================================
    # LIMIT
    # ========================================================

    try:

        limit = int(limit)

    except Exception:

        limit = 4000

    if limit < 1:
        limit = 1

    if limit > 10000:
        limit = 10000

    rows = rows[-limit:]

    # ========================================================
    # RESPONSE
    # ========================================================

    return {

        "file": filename,

        "symbol": get_symbol_from_filename(
            filename
        ),

        "count": len(rows),

        "data": rows

    }


# ============================================================
# HISTORY HTML PAGE
# ============================================================

@router.get("/history")
def history_page():

    if not HISTORY_HTML.exists():

        raise HTTPException(
            status_code=404,
            detail=(
                "Không tìm thấy history.html "
                "tại thư mục project"
            )
        )

    return FileResponse(
        HISTORY_HTML,
        media_type="text/html"
    )
