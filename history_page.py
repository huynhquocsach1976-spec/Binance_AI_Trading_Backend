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

# Dữ liệu 1H
# 24 giờ = khoảng 24 cây nến
HOURS_24 = 24


# ============================================================
# SYMBOL MAP
# ============================================================

SYMBOL_MAP = {
    # BTC
    "XBTUSD": "BTC",
    "XXBTZUSD": "BTC",

    # ETH
    "ETHUSD": "ETH",
    "XETHZUSD": "ETH",

    # Các coin khác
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

    # Một số tên Kraken có thể gặp
    "XXRPZUSD": "XRP",
    "XXLMZUSD": "XLM",
    "XXMRZUSD": "XMR",
    "XZECZUSD": "ZEC",

    # BTC dạng khác
    "TBTCUSD": "TBTC",
}


# ============================================================
# SYMBOL FROM FILENAME
# ============================================================

def get_symbol_from_filename(filename: str) -> str:
    """
    Ví dụ:

    XBTUSD_60.csv  -> BTC
    ETHUSD_60.csv  -> ETH
    SOLUSD_60.csv  -> SOL
    """

    name = Path(filename).stem

    # Bỏ _60
    if name.upper().endswith("_60"):
        name = name[:-3]

    upper_name = name.upper()

    # Có trong danh sách chuẩn
    if upper_name in SYMBOL_MAP:
        return SYMBOL_MAP[upper_name]

    # Một số trường hợp Kraken đặt tên dạng Z...
    if upper_name.endswith("ZUSD"):
        base = upper_name[:-4]

        if base.startswith("X"):
            base = base[1:]

        return base

    # Nếu không nhận diện được
    return upper_name


# ============================================================
# SAFE FLOAT
# ============================================================

def safe_float(value, default=0.0):

    try:

        if value is None:
            return float(default)

        text = str(value).strip()

        if text == "":
            return float(default)

        value = float(text)

        if value != value:
            return float(default)

        return value

    except Exception:

        return float(default)


# ============================================================
# TIMESTAMP
# ============================================================

def safe_timestamp(value):

    try:

        return int(float(value))

    except Exception:

        return 0


# ============================================================
# NORMALIZE CSV ROW
# ============================================================

def normalize_row(row: dict):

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
        "timestamp_int": safe_timestamp(timestamp),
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

            # Không có close thì bỏ
            if normalized["close"] <= 0:
                continue

            # Không có timestamp thì vẫn cho phép
            # nhưng ưu tiên dữ liệu hợp lệ
            rows.append(normalized)

    # Sắp xếp theo thời gian
    rows.sort(
        key=lambda x: x["timestamp_int"]
    )

    return rows


# ============================================================
# CALCULATE 24H CHANGE
# ============================================================

def calculate_24h_change(rows):

    if not rows:
        return 0.0

    if len(rows) < 2:
        return 0.0

    # Giá hiện tại = close cuối cùng
    current_close = rows[-1]["close"]

    if current_close <= 0:
        return 0.0

    # ========================================================
    # Cách 1:
    # Nếu có timestamp chuẩn, tìm cây nến gần 24h trước
    # ========================================================

    last_timestamp = rows[-1]["timestamp_int"]

    target_timestamp = last_timestamp - (
        24 * 60 * 60
    )

    reference_row = None

    best_distance = None

    for row in rows:

        ts = row["timestamp_int"]

        if ts <= 0:
            continue

        distance = abs(
            ts - target_timestamp
        )

        if best_distance is None or distance < best_distance:

            best_distance = distance

            reference_row = row

    # ========================================================
    # Cách 2:
    # Nếu timestamp không đủ tốt,
    # lấy khoảng 24 cây nến trước
    # ========================================================

    if reference_row is None:

        index = max(
            0,
            len(rows) - HOURS_24 - 1
        )

        reference_row = rows[index]

    reference_close = reference_row["close"]

    if reference_close <= 0:
        return 0.0

    change_pct = (
        (current_close - reference_close)
        / reference_close
        * 100
    )

    return change_pct


# ============================================================
# GET MAX VOLUME
# ============================================================

def get_recent_volume(rows):

    if not rows:
        return 0.0

    recent_rows = rows[-24:]

    return sum(
        row["volume"]
        for row in recent_rows
    )


# ============================================================
# GET FILE INFORMATION
# ============================================================

def get_file_info(path: Path):

    rows = read_csv_file(path)

    if not rows:
        return None

    current_close = rows[-1]["close"]

    change_24h = calculate_24h_change(rows)

    volume_24h = get_recent_volume(rows)

    first_close = rows[0]["close"]

    last_close = rows[-1]["close"]

    # Toàn bộ lịch sử chỉ dùng tham khảo
    # Không dùng để phân loại tăng/giảm
    if first_close > 0:

        total_change_pct = (
            (last_close - first_close)
            / first_close
            * 100
        )

    else:

        total_change_pct = 0.0

    return {

        "file": path.name,

        "filename": path.name,

        "symbol": get_symbol_from_filename(
            path.name
        ),

        "candles": len(rows),

        "first_close": first_close,

        "last_close": last_close,

        # QUAN TRỌNG:
        # Đây là % thay đổi 24H
        "change_pct": change_24h,

        "change_24h": change_24h,

        "volume_24h": volume_24h,

        "max_volume": max(
            (
                row["volume"]
                for row in rows
            ),
            default=0.0
        ),

        "total_change_pct": total_change_pct,

    }


# ============================================================
# API: LIST ALL HISTORY FILES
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

            info = get_file_info(path)

            if info is None:
                continue

            result.append(info)

        except Exception as e:

            print(
                f"[HISTORY] Skip {path.name}: {e}"
            )

            continue

    # ========================================================
    # SORT:
    # Tăng mạnh nhất trước
    # Giảm mạnh nhất sau
    # ========================================================

    result.sort(
        key=lambda x: x["change_24h"],
        reverse=True
    )

    return {

        "files": result,

        "count": len(result),

        "period": "24H",

        "interval": "1H",

    }


# ============================================================
# API: GET DATA OF ONE CSV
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
    # 24H CHANGE
    # ========================================================

    change_24h = calculate_24h_change(rows)

    current_close = (
        rows[-1]["close"]
        if rows
        else 0.0
    )

    volume_24h = get_recent_volume(rows)

    # ========================================================
    # RESPONSE
    # ========================================================

    return {

        "file": filename,

        "symbol": get_symbol_from_filename(
            filename
        ),

        "count": len(rows),

        "change_24h": change_24h,

        "current_price": current_close,

        "volume_24h": volume_24h,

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
