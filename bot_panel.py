"""Bảng điều khiển: xem số dư, lệnh đang chờ, lịch sử lệnh; đặt lệnh mua/bán và hủy lệnh bằng tay.
Mọi thao tác đều cần BOT_TOKEN. Trên TIỀN THẬT (BINANCE_ENV=live) lệnh tay bị KHÓA trừ khi đặt MANUAL_TRADING=1."""
import os, time
import binance_bot as bb

def _cli():
    key, sec = os.environ.get("BINANCE_API_KEY", "").strip(), os.environ.get("BINANCE_API_SECRET", "").strip()
    if not key or not sec: raise RuntimeError("Thiếu BINANCE_API_KEY / BINANCE_API_SECRET trên Render.")
    return bb.Binance(key, sec)

def _order(o):
    t = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(o["time"] / 1000)) if o.get("time") else ""
    return dict(id=o["orderId"], time=t, side=o["side"], type=o["type"], status=o["status"], price=o.get("price"), stop=o.get("stopPrice"),
                qty=o.get("origQty"), done=o.get("executedQty"), quote=o.get("cummulativeQuoteQty"))

_st = {}
def status(cli=None):
    cli = cli or _cli()
    if cli is not None and _st.get("t", 0) > time.time() - 10 and _st.get("sym") == cli.symbol: return _st["d"]   # tránh gọi sàn dồn dập
    op = cli.open_orders(); rc = cli.recent_orders(15); bal = {b["asset"]: float(b["free"]) for b in cli.balances()}
    d = dict(env=bb.ENV, symbol=bb.SYMBOL, max_usdt=bb.MAX_USDT, manual_allowed=(bb.ENV != "live" or os.environ.get("MANUAL_TRADING") == "1"),
             price=cli.price(), usdt=bal.get(bb.QUOTE, 0.0), btc=bal.get(bb.BASE_ASSET, 0.0),
             open_orders=[_order(o) for o in op], recent=[_order(o) for o in sorted(rc, key=lambda x: -x["time"])])
    _st.update(t=time.time(), sym=cli.symbol, d=d); return d

def _check_write():
    if bb.ENV == "live" and os.environ.get("MANUAL_TRADING") != "1":
        raise PermissionError("Lệnh tay đang KHÓA trên tiền thật. Muốn mở, đặt MANUAL_TRADING=1 trên Render.")

def place(p, cli=None):
    """p: side=BUY/SELL, type=MARKET/LIMIT, usdt (mua), qty (bán, số BTC hoặc 'all'), price (LIMIT)."""
    _check_write(); cli = cli or _cli()
    sym = str(p.get("symbol") or bb.SYMBOL).upper()
    import bot_watch
    import re
    if not re.fullmatch(r"[A-Z0-9]{2,15}USDT", sym): raise ValueError("Mã phải có dạng XXXUSDT")
    cli.symbol = sym; base = sym[:-4]
    side, typ = str(p.get("side", "")).upper(), str(p.get("type", "MARKET")).upper()
    if side not in ("BUY", "SELL") or typ not in ("MARKET", "LIMIT"): raise ValueError("side/type không hợp lệ")
    flt = cli.filters(); step = flt["LOT_SIZE"]["stepSize"]; tick = flt["PRICE_FILTER"]["tickSize"]
    min_n = float(flt.get("NOTIONAL", flt.get("MIN_NOTIONAL", {})).get("minNotional", 10))
    px = cli.price()
    if side == "BUY":
        usdt = float(p.get("usdt", 0))
        if usdt < min_n: raise ValueError(f"Số tiền tối thiểu {min_n} USDT")
        if usdt > bb.MAX_USDT: raise ValueError(f"Vượt giới hạn MAX_USDT = {bb.MAX_USDT:.0f} USDT/lệnh")
        if usdt > cli.free(bb.QUOTE): raise ValueError("Không đủ USDT")
        if typ == "MARKET": o = cli.market_buy(usdt)
        else:
            price = float(bb.floor_to(float(p["price"]), tick)); qty = bb.floor_to(usdt / price, step)
            o = cli.limit_order("BUY", qty, bb.floor_to(price, tick))
    else:
        free = cli.free(base); q = p.get("qty")
        qty_f = free if str(q).lower() == "all" else float(q)
        qty = bb.floor_to(min(qty_f, free), step)
        if float(qty) <= 0: raise ValueError("Không có BTC rảnh để bán (BTC đang bị lệnh dừng lỗ giữ? hãy hủy lệnh đó trước).")
        if float(qty) * px < min_n: raise ValueError(f"Giá trị lệnh nhỏ hơn tối thiểu {min_n} USDT")
        if qty_f > free + 1e-12 and str(q).lower() != "all": raise ValueError(f"Chỉ có {free} BTC rảnh (phần còn lại có thể đang bị lệnh dừng lỗ giữ)")
        o = cli.market_sell(qty) if typ == "MARKET" else cli.limit_order("SELL", qty, bb.floor_to(float(p["price"]), tick))
    print(f"[PANEL] {sym} {side} {typ} {p} -> order {o.get('orderId')} {o.get('status')}", flush=True)
    _st.clear()
    return dict(id=o.get("orderId"), status=o.get("status"), side=side, type=typ, symbol=sym)

def cancel(p, cli=None):
    _check_write(); cli = cli or _cli(); _st.clear()
    if p.get("all"): cli.cancel_all(); print("[PANEL] hủy TẤT CẢ lệnh", flush=True); return dict(cancelled="all")
    cli.cancel(int(p["orderId"])); print(f"[PANEL] hủy lệnh {p['orderId']}", flush=True); return dict(cancelled=int(p["orderId"]))
