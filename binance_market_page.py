# binance_market_page.py

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pathlib import Path


# ============================================================
# CONFIG
# ============================================================

router = APIRouter()

BASE_DIR = Path(__file__).resolve().parent

BINANCE_MARKET_HTML = (
    BASE_DIR / "binance_market.html"
)


# ============================================================
# PAGE
# ============================================================

@router.get("/binance-market")
def binance_market_page():

    if not BINANCE_MARKET_HTML.exists():

        raise HTTPException(
            status_code=404,
            detail=(
                "Không tìm thấy "
                "binance_market.html"
            )
        )

    return FileResponse(
        BINANCE_MARKET_HTML,
        media_type="text/html",
        # Luôn kiểm tra bản mới sau mỗi lần cập nhật (tránh trình duyệt giữ trang cũ)
        headers={"Cache-Control": "no-cache"}
    )
