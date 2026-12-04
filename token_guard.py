"""Chống dò mật khẩu BOT_TOKEN cho mọi endpoint /bot/... (trừ trang /bot/panel và /bot/check).

- Một địa chỉ IP nhập sai >= PER_IP_FAILS lần trong WINDOW giây -> khóa IP đó LOCK_SECONDS giây.
- Toàn hệ thống có >= GLOBAL_FAILS lần sai trong WINDOW giây (vd. kẻ dò đổi IP liên tục) -> khóa
  MỌI yêu cầu /bot/... trong LOCK_SECONDS giây, kể cả mật khẩu đúng (để kẻ dò không thể tiếp tục thử).
Khi bị khóa, máy chủ trả 429 và KHÔNG kiểm tra mật khẩu, nên việc dò không thu được thông tin gì.
Trạng thái nằm trong bộ nhớ: khởi động lại máy chủ (deploy lại) là xóa khóa.
"""
import hmac
import os
import time

from fastapi.responses import JSONResponse

PER_IP_FAILS = int(os.environ.get("GUARD_PER_IP_FAILS", "10"))
GLOBAL_FAILS = int(os.environ.get("GUARD_GLOBAL_FAILS", "60"))
WINDOW = 600          # 10 phút
LOCK_SECONDS = 900    # 15 phút
OPEN_PATHS = {"/bot/panel", "/bot/check"}

_fails = {}           # ip -> [thời điểm sai]
_locked = {}          # ip -> khóa đến
_global = []          # thời điểm sai (mọi IP)
_global_lock = [0.0]


def _client_ip(request):
    for h in ("true-client-ip", "cf-connecting-ip", "x-forwarded-for"):
        v = request.headers.get(h)
        if v:
            return v.split(",")[0].strip()
    return request.client.host if request.client else "?"


def _too_many(until, now):
    mins = int((until - now) // 60) + 1
    return JSONResponse(status_code=429, content={
        "detail": f"Nhập sai mật khẩu quá nhiều lần -> tạm khóa. Thử lại sau khoảng {mins} phút."})


async def bot_token_guard(request, call_next):
    path = request.url.path
    if not path.startswith("/bot/") or path in OPEN_PATHS:
        return await call_next(request)

    now = time.time()
    ip = _client_ip(request)
    if _global_lock[0] > now:
        return _too_many(_global_lock[0], now)
    if _locked.get(ip, 0) > now:
        return _too_many(_locked[ip], now)

    expected = os.environ.get("BOT_TOKEN", "")
    given = request.headers.get("x-bot-token", "")
    if expected and hmac.compare_digest(given, expected):
        _fails.pop(ip, None)
        return await call_next(request)

    # sai mật khẩu: ghi nhận rồi để endpoint tự trả 403 như cũ
    lst = [t for t in _fails.get(ip, []) if now - t < WINDOW] + [now]
    _fails[ip] = lst
    _global[:] = [t for t in _global if now - t < WINDOW] + [now]
    if len(lst) >= PER_IP_FAILS:
        _locked[ip] = now + LOCK_SECONDS
        _fails.pop(ip, None)
        print(f"[GUARD] Khóa IP {ip} {LOCK_SECONDS // 60} phút vì sai mật khẩu {len(lst)} lần", flush=True)
    if len(_global) >= GLOBAL_FAILS:
        _global_lock[0] = now + LOCK_SECONDS
        _global.clear()
        print(f"[GUARD] Khóa TOÀN BỘ /bot/ {LOCK_SECONDS // 60} phút: quá nhiều lần sai mật khẩu", flush=True)
    return await call_next(request)
