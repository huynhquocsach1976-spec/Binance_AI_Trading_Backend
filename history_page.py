"""
BINANCE AI TRADING PRO
TRANG ĐỌC DỮ LIỆU LỊCH SỬ

CHỈ ĐỌC FILE TRONG historical/
KHÔNG GỌI BINANCE
KHÔNG ĐẶT LỆNH
KHÔNG HỦY LỆNH
KHÔNG ĐỤNG ĐẾN BOT ĐANG CHẠY
"""

import os
import csv
import math

from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse


router = APIRouter()


# ============================================================
# ĐƯỜNG DẪN
# ============================================================

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

HISTORY_DIR = os.path.join(
    BASE_DIR,
    "historical"
)

HTML_FILE = os.path.join(
    BASE_DIR,
    "history.html"
)


# ============================================================
# HỖ TRỢ
# ============================================================

def safe_float(value, default=0.0):

    try:

        if value is None or value == "":
            return default

        x = float(value)

        if not math.isfinite(x):
            return default

        return x

    except Exception:

        return default


def find_column(fieldnames, names):

    if not fieldnames:
        return None

    normalized = {
        str(x).strip().lower(): x
        for x in fieldnames
    }

    for name in names:

        if name.lower() in normalized:
            return normalized[name.lower()]

    return None


def read_csv_file(filename):

    path = os.path.join(
        HISTORY_DIR,
        filename
    )

    if not os.path.exists(path):
        raise FileNotFoundError(filename)

    rows = []

    with open(
        path,
        "r",
        encoding="utf-8-sig",
        newline=""
    ) as f:

        reader = csv.DictReader(f)

        if not reader.fieldnames:
            return []

        for row in reader:

            clean = {}

            for key, value in row.items():

                if key is None:
                    continue

                k = str(key).strip()

                clean[k] = (
                    ""
                    if value is None
                    else str(value).strip()
                )

            rows.append(clean)

    return rows


def normalize_row(row):

    fields = list(row.keys())

    date_col = find_column(
        fields,
        [
            "date",
            "datetime",
            "time",
            "timestamp",
            "open_time",
            "opentime"
        ]
    )

    open_col = find_column(
        fields,
        ["open"]
    )

    high_col = find_column(
        fields,
        ["high"]
    )

    low_col = find_column(
        fields,
        ["low"]
    )

    close_col = find_column(
        fields,
        ["close"]
    )

    volume_col = find_column(
        fields,
        [
            "volume",
            "vol",
            "v"
        ]
    )

    return {

        "date":
            row.get(date_col, "")
            if date_col else "",

        "open":
            safe_float(row.get(open_col, 0))
            if open_col else 0,

        "high":
            safe_float(row.get(high_col, 0))
            if high_col else 0,

        "low":
            safe_float(row.get(low_col, 0))
            if low_col else 0,

        "close":
            safe_float(row.get(close_col, 0))
            if close_col else 0,

        "volume":
            safe_float(row.get(volume_col, 0))
            if volume_col else 0
    }


def list_history_files():

    if not os.path.isdir(HISTORY_DIR):
        return []

    files = []

    for name in os.listdir(HISTORY_DIR):

        if name.lower().endswith(".csv"):
            files.append(name)

    return sorted(files)


def symbol_from_filename(filename):

    name = os.path.splitext(filename)[0]

    parts = name.split("_")

    return parts[0].upper()


def timeframe_from_filename(filename):

    name = os.path.splitext(filename)[0]

    parts = name.split("_")

    if len(parts) >= 2:
        return parts[-1]

    return ""


# ============================================================
# API: DANH SÁCH FILE
# ============================================================

@router.get("/history/api/files")
def history_files():

    files = list_history_files()

    result = []

    for filename in files:

        path = os.path.join(
            HISTORY_DIR,
            filename
        )

        try:

            rows = read_csv_file(filename)

            first_date = ""
            last_date = ""

            if rows:

                first_date = normalize_row(
                    rows[0]
                )["date"]

                last_date = normalize_row(
                    rows[-1]
                )["date"]

            result.append({

                "file": filename,

                "symbol":
                    symbol_from_filename(filename),

                "timeframe":
                    timeframe_from_filename(filename),

                "rows":
                    len(rows),

                "first_date":
                    first_date,

                "last_date":
                    last_date,

                "size_kb":
                    round(
                        os.path.getsize(path) / 1024,
                        2
                    )
            })

        except Exception as e:

            result.append({

                "file": filename,

                "symbol":
                    symbol_from_filename(filename),

                "timeframe":
                    timeframe_from_filename(filename),

                "rows": 0,

                "first_date": "",

                "last_date": "",

                "size_kb": 0,

                "error": str(e)
            })

    return {

        "status": "ok",

        "source":
            "PROJECT_LOCAL_HISTORY",

        "binance_called":
            False,

        "count":
            len(result),

        "files":
            result
    }


# ============================================================
# API: ĐỌC DỮ LIỆU
# ============================================================

@router.get("/history/api/data")
def history_data(
    file: str,
    limit: int = 500
):

    if not file:

        raise HTTPException(
            status_code=400,
            detail="Thiếu tên file"
        )

    filename = os.path.basename(file)

    if filename != file:

        raise HTTPException(
            status_code=400,
            detail="Tên file không hợp lệ"
        )

    if not filename.lower().endswith(".csv"):

        raise HTTPException(
            status_code=400,
            detail="Chỉ cho phép CSV"
        )

    try:

        rows = read_csv_file(
            filename
        )

    except FileNotFoundError:

        raise HTTPException(
            status_code=404,
            detail=f"Không tìm thấy {filename}"
        )

    except Exception as e:

        raise HTTPException(
            status_code=500,
            detail=str(e)
        )

    data = [
        normalize_row(row)
        for row in rows
    ]

    limit = max(
        10,
        min(int(limit), 5000)
    )

    if len(data) > limit:
        data = data[-limit:]

    return {

        "status": "ok",

        "source":
            "PROJECT_LOCAL_HISTORY",

        "binance_called":
            False,

        "file":
            filename,

        "symbol":
            symbol_from_filename(filename),

        "timeframe":
            timeframe_from_filename(filename),

        "count":
            len(data),

        "data":
            data
    }


# ============================================================
# TRANG HTML
# ============================================================

@router.get(
    "/history",
    response_class=HTMLResponse
)
def history_page():

    if not os.path.exists(HTML_FILE):

        raise HTTPException(
            status_code=500,
            detail="Không tìm thấy history.html"
        )

    with open(
        HTML_FILE,
        "r",
        encoding="utf-8"
    ) as f:

        return f.read()
