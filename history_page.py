<!DOCTYPE html>
<html lang="vi">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">

    <title>Crypto Market History# history_page.py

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
# HELPERS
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


def normalize_row(row: dict):
    """
    Chuẩn hóa một dòng CSV.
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


def read_csv_file(path: Path):
    """
    Đọc CSV từ historical/.
    """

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

            # Bỏ dòng không có close
            if normalized["close"] == 0:
                continue

            rows.append(normalized)

    return rows


# ============================================================
# GET ALL CSV FILES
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
            # File lỗi thì bỏ qua,
            # không làm hỏng toàn bộ trang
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

    # Chống truy cập ra ngoài historical/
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

    try:

        rows = read_csv_file(path)

    except Exception as e:

        raise HTTPException(
            status_code=500,
            detail=f"Lỗi đọc CSV: {str(e)}"
        )

    # Giới hạn số dòng
    try:
        limit = int(limit)
    except Exception:
        limit = 4000

    if limit < 1:
        limit = 1

    if limit > 10000:
        limit = 10000

    rows = rows[-limit:]

    return {
        "file": filename,
        "symbol": get_symbol_from_filename(
            filename
        ),
        "count": len(rows),
        "data": rows
    }


# ============================================================
# HISTORY PAGE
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
    )</title>

    <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>

    <style>
        * {
            box-sizing: border-box;
        }

        body {
            margin: 0;
            padding: 20px;
            font-family: Arial, sans-serif;
            background: #f4f6f8;
            color: #222;
        }

        .container {
            max-width: 1500px;
            margin: auto;
        }

        h1 {
            text-align: center;
            margin-bottom: 5px;
        }

        .subtitle {
            text-align: center;
            color: #666;
            margin-bottom: 20px;
        }

        /* =====================================================
           2 CỘT
        ===================================================== */

        .market-grid {
            display: grid;
            grid-template-columns: 1fr 1fr;
            gap: 20px;
            margin-bottom: 25px;
        }

        .market-box {
            background: white;
            border-radius: 12px;
            box-shadow: 0 3px 12px rgba(0,0,0,0.08);
            overflow: hidden;
        }

        .market-title {
            padding: 16px 20px;
            font-size: 20px;
            font-weight: bold;
            color: white;
        }

        .up-title {
            background: #159957;
        }

        .down-title {
            background: #d64545;
        }

        .coin-list {
            padding: 10px;
        }

        .coin {
            display: grid;
            grid-template-columns: 65px 1fr 110px 100px;
            align-items: center;
            gap: 10px;

            padding: 13px 12px;
            margin-bottom: 7px;

            border-radius: 8px;
            cursor: pointer;

            transition: 0.15s;
        }

        .coin:hover {
            transform: translateX(3px);
        }

        .coin-up {
            background: #edf9f1;
        }

        .coin-up:hover {
            background: #dff4e6;
        }

        .coin-down {
            background: #fff0f0;
        }

        .coin-down:hover {
            background: #ffe0e0;
        }

        .coin-symbol {
            font-size: 17px;
            font-weight: bold;
        }

        .coin-price {
            color: #555;
            font-size: 14px;
        }

        .coin-change {
            text-align: right;
            font-size: 17px;
            font-weight: bold;
        }

        .green {
            color: #119447;
        }

        .red {
            color: #d12d2d;
        }

        .coin-volume {
            text-align: right;
            color: #777;
            font-size: 12px;
        }

        .empty {
            padding: 30px;
            text-align: center;
            color: #888;
        }

        /* =====================================================
           CHI TIẾT
        ===================================================== */

        .detail {
            background: white;
            border-radius: 12px;
            box-shadow: 0 3px 12px rgba(0,0,0,0.08);
            padding: 20px;
        }

        .detail-header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            flex-wrap: wrap;
            gap: 10px;
            margin-bottom: 15px;
        }

        .detail-title {
            font-size: 25px;
            font-weight: bold;
        }

        .detail-subtitle {
            color: #777;
            font-size: 14px;
        }

        .stats {
            display: grid;
            grid-template-columns: repeat(5, 1fr);
            gap: 12px;
            margin-bottom: 20px;
        }

        .stat {
            background: #f6f7f8;
            border-radius: 8px;
            padding: 14px;
        }

        .stat-label {
            color: #777;
            font-size: 12px;
            margin-bottom: 5px;
        }

        .stat-value {
            font-size: 17px;
            font-weight: bold;
        }

        .chart-box {
            height: 420px;
            margin-bottom: 25px;
        }

        /* =====================================================
           BẢNG DỮ LIỆU
        ===================================================== */

        .table-title {
            font-size: 19px;
            font-weight: bold;
            margin-bottom: 10px;
        }

        .table-wrap {
            overflow-x: auto;
            max-height: 550px;
            overflow-y: auto;
        }

        table {
            width: 100%;
            border-collapse: collapse;
            font-size: 13px;
        }

        th {
            position: sticky;
            top: 0;
            background: #222;
            color: white;
            padding: 10px;
            text-align: right;
        }

        th:first-child {
            text-align: left;
        }

        td {
            padding: 9px;
            border-bottom: 1px solid #eee;
            text-align: right;
        }

        td:first-child {
            text-align: left;
        }

        tr:hover {
            background: #f5f5f5;
        }

        .loading {
            text-align: center;
            padding: 20px;
            color: #777;
        }

        .error {
            background: #ffe5e5;
            color: #a00000;
            padding: 15px;
            border-radius: 8px;
            margin-bottom: 15px;
        }

        .safe-mode {
            text-align: center;
            color: #777;
            font-size: 12px;
            margin-top: 20px;
        }

        /* =====================================================
           MOBILE
        ===================================================== */

        @media (max-width: 900px) {

            .market-grid {
                grid-template-columns: 1fr;
            }

            .stats {
                grid-template-columns: repeat(2, 1fr);
            }
        }

        @media (max-width: 600px) {

            body {
                padding: 10px;
            }

            .coin {
                grid-template-columns: 60px 1fr 90px;
            }

            .coin-volume {
                display: none;
            }

            .stats {
                grid-template-columns: 1fr 1fr;
            }

            .chart-box {
                height: 300px;
            }
        }
    </style>
</head>

<body>

<div class="container">

    <h1>📊 LỊCH SỬ THỊ TRƯỜNG CRYPTO</h1>

    <div class="subtitle">
        Quét nhiều mã • Mã tăng • Mã giảm • Click mã để xem dữ liệu lịch sử
    </div>

    <div id="errorBox"></div>

    <!-- =====================================================
         2 CỘT TĂNG / GIẢM
    ====================================================== -->

    <div class="market-grid">

        <!-- CỘT TĂNG -->

        <div class="market-box">

            <div class="market-title up-title">
                📈 MÃ ĐANG TĂNG
            </div>

            <div id="upList" class="coin-list">
                <div class="loading">
                    Đang đọc dữ liệu...
                </div>
            </div>

        </div>


        <!-- CỘT GIẢM -->

        <div class="market-box">

            <div class="market-title down-title">
                📉 MÃ ĐANG GIẢM
            </div>

            <div id="downList" class="coin-list">
                <div class="loading">
                    Đang đọc dữ liệu...
                </div>
            </div>

        </div>

    </div>


    <!-- =====================================================
         CHI TIẾT MÃ ĐƯỢC CLICK
    ====================================================== -->

    <div class="detail">

        <div class="detail-header">

            <div>
                <div id="detailTitle" class="detail-title">
                    📊 Chọn một mã
                </div>

                <div id="detailSubtitle" class="detail-subtitle">
                    Click vào BTC, ETH, SOL... ở phía trên để xem dữ liệu
                </div>
            </div>

        </div>


        <!-- THỐNG KÊ -->

        <div id="stats" class="stats">

            <div class="stat">
                <div class="stat-label">
                    Số nến
                </div>

                <div id="statCount" class="stat-value">
                    -
                </div>
            </div>


            <div class="stat">
                <div class="stat-label">
                    Giá đầu
                </div>

                <div id="statFirst" class="stat-value">
                    -
                </div>
            </div>


            <div class="stat">
                <div class="stat-label">
                    Giá hiện tại
                </div>

                <div id="statLast" class="stat-value">
                    -
                </div>
            </div>


            <div class="stat">
                <div class="stat-label">
                    Thay đổi
                </div>

                <div id="statChange" class="stat-value">
                    -
                </div>
            </div>


            <div class="stat">
                <div class="stat-label">
                    Volume lớn nhất
                </div>

                <div id="statVolume" class="stat-value">
                    -
                </div>
            </div>

        </div>


        <!-- BIỂU ĐỒ -->

        <div class="chart-box">
            <canvas id="priceChart"></canvas>
        </div>


        <!-- BẢNG -->

        <div class="table-title">
            📋 Dữ liệu nến lịch sử
        </div>

        <div class="table-wrap">

            <table>

                <thead>

                    <tr>
                        <th>Date / Giờ</th>
                        <th>Open</th>
                        <th>High</th>
                        <th>Low</th>
                        <th>Close</th>
                        <th>Volume</th>
                    </tr>

                </thead>

                <tbody id="dataTable">

                    <tr>
                        <td colspan="6" class="loading">
                            Chưa chọn mã
                        </td>
                    </tr>

                </tbody>

            </table>

        </div>

    </div>


    <div class="safe-mode">
        SAFE MODE — Chỉ đọc dữ liệu lịch sử • Không đặt lệnh • Không gọi Binance
    </div>

</div>


<script>

    let chart = null;

    let allFiles = [];


    // ============================================================
    // HELPER
    // ============================================================

    function number(value, digits = 4) {

        if (value === null || value === undefined || value === "") {
            return "-";
        }

        const n = Number(value);

        if (!Number.isFinite(n)) {
            return "-";
        }

        return n.toLocaleString(
            "en-US",
            {
                maximumFractionDigits: digits
            }
        );
    }


    function changePercent(first, last) {

        first = Number(first);
        last = Number(last);

        if (
            !Number.isFinite(first) ||
            !Number.isFinite(last) ||
            first === 0
        ) {
            return 0;
        }

        return ((last - first) / first) * 100;
    }


    function formatChange(value) {

        const n = Number(value);

        if (!Number.isFinite(n)) {
            return "-";
        }

        if (n >= 0) {
            return "+" + n.toFixed(2) + "%";
        }

        return n.toFixed(2) + "%";
    }


    function formatDate(timestamp) {

        if (
            timestamp === null ||
            timestamp === undefined ||
            timestamp === ""
        ) {
            return "-";
        }

        let date;

        const n = Number(timestamp);

        if (n > 100000000000) {
            date = new Date(n);
        } else {
            date = new Date(n * 1000);
        }

        if (isNaN(date.getTime())) {
            return String(timestamp);
        }

        return date.toLocaleString(
            "vi-VN",
            {
                timeZone: "Asia/Ho_Chi_Minh",
                year: "numeric",
                month: "2-digit",
                day: "2-digit",
                hour: "2-digit",
                minute: "2-digit"
            }
        );
    }


    function fileSymbol(filename) {

        let name = filename
            .replace(".csv", "")
            .replace("_60", "");

        const map = {

            "XBTUSD": "BTC",
            "XXBTZUSD": "BTC",

            "ETHUSD": "ETH",
            "XETHZUSD": "ETH",

            "SOLUSD": "SOL",
            "XRPUSD": "XRP",
            "DOGEUSD": "DOGE",
            "ADAUSD": "ADA",
            "AVAXUSD": "AVAX",
            "LINKUSD": "LINK",
            "DOTUSD": "DOT",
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
            "TRXUSD": "TRX"

        };

        return map[name] || name;
    }


    function getFilename(item) {

        if (typeof item === "string") {
            return item;
        }

        return (
            item.file ||
            item.filename ||
            item.name ||
            item.path ||
            ""
        );
    }


    // ============================================================
    // API - FILES
    // ============================================================

    async function loadFiles() {

        const response = await fetch(
            "/history/api/files"
        );

        if (!response.ok) {
            throw new Error(
                "Không đọc được danh sách dữ liệu"
            );
        }

        const data = await response.json();

        if (Array.isArray(data)) {
            return data;
        }

        if (Array.isArray(data.files)) {
            return data.files;
        }

        if (Array.isArray(data.data)) {
            return data.data;
        }

        return [];
    }


    // ============================================================
    // API - DATA
    // ============================================================

    async function loadFileData(filename) {

        const url =
            "/history/api/data?file=" +
            encodeURIComponent(filename) +
            "&limit=4000";

        const response = await fetch(url);

        if (!response.ok) {

            throw new Error(
                "Không đọc được dữ liệu " + filename
            );
        }

        const result = await response.json();

        if (Array.isArray(result)) {
            return result;
        }

        if (Array.isArray(result.data)) {
            return result.data;
        }

        if (Array.isArray(result.rows)) {
            return result.rows;
        }

        return [];
    }


    // ============================================================
    // TẠO THÔNG TIN CHO MỘT COIN
    // ============================================================

    async function buildCoinInfo(item) {

        const filename = getFilename(item);

        if (!filename) {
            return null;
        }

        try {

            const rows = await loadFileData(filename);

            if (!rows || rows.length < 2) {
                return null;
            }

            const first = rows[0];
            const last = rows[rows.length - 1];

            const firstClose =
                Number(
                    first.close ??
                    first.Close ??
                    first[4] ??
                    0
                );

            const lastClose =
                Number(
                    last.close ??
                    last.Close ??
                    last[4] ??
                    0
                );

            const volumeValues = rows.map(row => {

                return Number(
                    row.volume ??
                    row.Volume ??
                    row[6] ??
                    0
                );

            });

            const maxVolume =
                Math.max(
                    ...volumeValues.filter(
                        x => Number.isFinite(x)
                    )
                );

            const change =
                changePercent(
                    firstClose,
                    lastClose
                );

            return {

                filename: filename,

                symbol: fileSymbol(filename),

                rows: rows,

                firstClose: firstClose,

                lastClose: lastClose,

                change: change,

                maxVolume: maxVolume

            };

        } catch (error) {

            console.error(
                filename,
                error
            );

            return null;
        }
    }


    // ============================================================
    // HIỂN THỊ 2 CỘT
    // ============================================================

    function renderCoinList(
        containerId,
        coins,
        type
    ) {

        const container =
            document.getElementById(
                containerId
            );

        if (!coins.length) {

            container.innerHTML =
                `<div class="empty">
                    Không có dữ liệu
                </div>`;

            return;
        }


        container.innerHTML =
            coins.map(coin => {

                const color =
                    type === "up"
                        ? "green"
                        : "red";

                const coinClass =
                    type === "up"
                        ? "coin-up"
                        : "coin-down";

                return `

                    <div
                        class="coin ${coinClass}"
                        onclick="showDetail(
                            '${encodeURIComponent(coin.filename)}'
                        )"
                    >

                        <div class="coin-symbol">
                            ${coin.symbol}
                        </div>

                        <div class="coin-price">
                            ${number(
                                coin.lastClose,
                                8
                            )}
                        </div>

                        <div
                            class="coin-change ${color}"
                        >
                            ${formatChange(
                                coin.change
                            )}
                        </div>

                        <div class="coin-volume">
                            Vol:
                            ${number(
                                coin.maxVolume,
                                2
                            )}
                        </div>

                    </div>

                `;

            }).join("");
    }


    // ============================================================
    // LOAD MARKET
    // ============================================================

    async function loadMarket() {

        try {

            document.getElementById(
                "upList"
            ).innerHTML =
                `<div class="loading">
                    Đang phân tích...
                </div>`;

            document.getElementById(
                "downList"
            ).innerHTML =
                `<div class="loading">
                    Đang phân tích...
                </div>`;


            allFiles =
                await loadFiles();


            if (!allFiles.length) {

                throw new Error(
                    "Không tìm thấy file CSV trong historical/"
                );
            }


            const promises =
                allFiles.map(
                    item => buildCoinInfo(item)
                );


            const results =
                await Promise.all(
                    promises
                );


            const coins =
                results.filter(
                    x => x !== null
                );


            // ====================================================
            // TĂNG
            // ====================================================

            const upCoins =
                coins
                    .filter(
                        coin => coin.change > 0
                    )
                    .sort(
                        (a, b) =>
                            b.change - a.change
                    );


            // ====================================================
            // GIẢM
            // ====================================================

            const downCoins =
                coins
                    .filter(
                        coin => coin.change < 0
                    )
                    .sort(
                        (a, b) =>
                            a.change - b.change
                    );


            renderCoinList(
                "upList",
                upCoins,
                "up"
            );


            renderCoinList(
                "downList",
                downCoins,
                "down"
            );


            // ====================================================
            // TỰ ĐỘNG CHỌN COIN ĐẦU TIÊN
            // ====================================================

            if (upCoins.length) {

                showDetail(
                    encodeURIComponent(
                        upCoins[0].filename
                    )
                );

            } else if (downCoins.length) {

                showDetail(
                    encodeURIComponent(
                        downCoins[0].filename
                    )
                );
            }


        } catch (error) {

            console.error(error);

            document.getElementById(
                "errorBox"
            ).innerHTML =
                `<div class="error">
                    ❌ ${error.message}
                </div>`;

        }

    }


    // ============================================================
    // HIỂN THỊ CHI TIẾT
    // ============================================================

    async function showDetail(
        encodedFilename
    ) {

        const filename =
            decodeURIComponent(
                encodedFilename
            );


        try {

            document.getElementById(
                "detailTitle"
            ).innerText =
                "⏳ Đang đọc " +
                fileSymbol(filename);


            document.getElementById(
                "detailSubtitle"
            ).innerText =
                filename;


            const rows =
                await loadFileData(
                    filename
                );


            if (!rows.length) {

                throw new Error(
                    "File không có dữ liệu"
                );
            }


            const first = rows[0];

            const last =
                rows[rows.length - 1];


            const firstClose =
                Number(
                    first.close ??
                    first.Close ??
                    first[4] ??
                    0
                );


            const lastClose =
                Number(
                    last.close ??
                    last.Close ??
                    last[4] ??
                    0
                );


            const change =
                changePercent(
                    firstClose,
                    lastClose
                );


            const volumes =
                rows.map(row =>
                    Number(
                        row.volume ??
                        row.Volume ??
                        row[6] ??
                        0
                    )
                );


            const maxVolume =
                Math.max(
                    ...volumes
                );


            // ====================================================
            // TITLE
            // ====================================================

            document.getElementById(
                "detailTitle"
            ).innerText =
                "📊 " +
                fileSymbol(filename);


            document.getElementById(
                "detailSubtitle"
            ).innerText =
                filename +
                " • Dữ liệu nến 1H";


            // ====================================================
            // STATS
            // ====================================================

            document.getElementById(
                "statCount"
            ).innerText =
                rows.length.toLocaleString();


            document.getElementById(
                "statFirst"
            ).innerText =
                number(
                    firstClose,
                    8
                );


            document.getElementById(
                "statLast"
            ).innerText =
                number(
                    lastClose,
                    8
                );


            const changeElement =
                document.getElementById(
                    "statChange"
                );


            changeElement.innerText =
                formatChange(
                    change
                );


            changeElement.className =
                "stat-value " +
                (
                    change >= 0
                        ? "green"
                        : "red"
                );


            document.getElementById(
                "statVolume"
            ).innerText =
                number(
                    maxVolume,
                    2
                );


            // ====================================================
            // CHART
            // ====================================================

            const chartRows =
                rows.slice(-500);


            const labels =
                chartRows.map(row => {

                    return formatDate(
                        row.timestamp ??
                        row.time ??
                        row.date ??
                        row[0]
                    );

                });


            const prices =
                chartRows.map(row => {

                    return Number(
                        row.close ??
                        row.Close ??
                        row[4] ??
                        0
                    );

                });


            if (chart) {

                chart.destroy();

            }


            const ctx =
                document
                    .getElementById(
                        "priceChart"
                    )
                    .getContext("2d");


            chart =
                new Chart(
                    ctx,
                    {
                        type: "line",

                        data: {

                            labels: labels,

                            datasets: [

                                {
                                    label:
                                        fileSymbol(
                                            filename
                                        ) +
                                        " Close",

                                    data: prices,

                                    borderWidth: 2,

                                    pointRadius: 0,

                                    tension: 0.15
                                }

                            ]

                        },

                        options: {

                            responsive: true,

                            maintainAspectRatio: false,

                            interaction: {
                                mode: "index",
                                intersect: false
                            },

                            plugins: {

                                legend: {
                                    display: true
                                }

                            },

                            scales: {

                                x: {
                                    ticks: {
                                        maxTicksLimit: 12
                                    }
                                },

                                y: {
                                    beginAtZero: false
                                }

                            }

                        }

                    }
                );


            // ====================================================
            // TABLE
            // ====================================================

            const table =
                document.getElementById(
                    "dataTable"
                );


            const displayRows =
                rows
                    .slice()
                    .reverse()
                    .slice(0, 500);


            table.innerHTML =
                displayRows.map(row => {

                    const timestamp =
                        row.timestamp ??
                        row.time ??
                        row.date ??
                        row[0];


                    const open =
                        Number(
                            row.open ??
                            row.Open ??
                            row[1] ??
                            0
                        );


                    const high =
                        Number(
                            row.high ??
                            row.High ??
                            row[2] ??
                            0
                        );


                    const low =
                        Number(
                            row.low ??
                            row.Low ??
                            row[3] ??
                            0
                        );


                    const close =
                        Number(
                            row.close ??
                            row.Close ??
                            row[4] ??
                            0
                        );


                    const volume =
                        Number(
                            row.volume ??
                            row.Volume ??
                            row[6] ??
                            0
                        );


                    return `

                        <tr>

                            <td>
                                ${formatDate(
                                    timestamp
                                )}
                            </td>

                            <td>
                                ${number(
                                    open,
                                    8
                                )}
                            </td>

                            <td>
                                ${number(
                                    high,
                                    8
                                )}
                            </td>

                            <td>
                                ${number(
                                    low,
                                    8
                                )}
                            </td>

                            <td>
                                ${number(
                                    close,
                                    8
                                )}
                            </td>

                            <td>
                                ${number(
                                    volume,
                                    4
                                )}
                            </td>

                        </tr>

                    `;

                }).join("");


            // Cuộn xuống phần chi tiết
            document.querySelector(
                ".detail"
            ).scrollIntoView({
                behavior: "smooth",
                block: "start"
            });


        } catch (error) {

            console.error(error);

            document.getElementById(
                "detailTitle"
            ).innerText =
                "❌ Không đọc được dữ liệu";

            document.getElementById(
                "detailSubtitle"
            ).innerText =
                error.message;

        }

    }


    // ============================================================
    // START
    // ============================================================

    loadMarket();

</script>

</body>
</html>
