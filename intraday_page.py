"""Trang /intraday: xem kết quả bot giao dịch trong ngày (tiền giả).

Kết quả do GitHub Actions ghi vào nhánh "intraday-data". Trang lấy file summary.json của nhánh đó
ngay trên trình duyệt (GitHub API công khai), nên máy chủ Render không phải làm gì thêm.
Đổi repo bằng biến môi trường GITHUB_REPO (mặc định: repo của dự án này).
"""
import os
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse

router = APIRouter()

INTRADAY_HTML = Path(__file__).resolve().parent / "intraday.html"
DEFAULT_REPO = "huynhquocsach1976-spec/Binance_AI_Trading_Backend"


@router.get("/intraday", include_in_schema=False)
def intraday_page():
    if not INTRADAY_HTML.exists():
        raise HTTPException(status_code=404, detail="Không tìm thấy intraday.html")
    repo = os.environ.get("GITHUB_REPO", DEFAULT_REPO).strip() or DEFAULT_REPO
    html = INTRADAY_HTML.read_text(encoding="utf-8").replace("__GITHUB_REPO__", repo)
    return HTMLResponse(html, headers={"Cache-Control": "no-cache"})
