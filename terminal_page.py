"""Trang /terminal: theo dõi thị trường Binance (danh sách mã, biểu đồ nến, sổ lệnh, giao dịch gần nhất).

Dữ liệu lấy trực tiếp từ API công khai của Binance ngay trên trình duyệt (không cần khóa API),
nên máy chủ chỉ phục vụ file HTML và thư viện biểu đồ.
"""
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

router = APIRouter()

BASE_DIR = Path(__file__).resolve().parent
TERMINAL_HTML = BASE_DIR / "terminal.html"
# Thư viện biểu đồ: đặt ở thư mục gốc (hoặc static/ nếu có)
CHART_JS_CANDIDATES = [BASE_DIR / "lightweight-charts.js", BASE_DIR / "static" / "lightweight-charts.js"]


@router.get("/terminal", include_in_schema=False)
def terminal_page():
    if not TERMINAL_HTML.exists():
        raise HTTPException(status_code=404, detail="Không tìm thấy terminal.html")
    return FileResponse(TERMINAL_HTML, media_type="text/html", headers={"Cache-Control": "no-cache"})


@router.get("/static/lightweight-charts.js", include_in_schema=False)
def chart_library():
    # TradingView Lightweight Charts v4.2.3 — Apache License 2.0
    chart_js = next((p for p in CHART_JS_CANDIDATES if p.exists()), None)
    if chart_js is None:
        raise HTTPException(status_code=404, detail="Thiếu file lightweight-charts.js")
    return FileResponse(chart_js, media_type="application/javascript",
                        headers={"Cache-Control": "public, max-age=604800"})
