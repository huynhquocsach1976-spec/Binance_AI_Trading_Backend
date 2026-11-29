"""Danh sách theo dõi nhiều mã: mã nào đang giảm sâu (cân nhắc mua), mã nào đang giữ mà tăng cao (cân nhắc bán).
ĐÂY CHỈ LÀ GỢI Ý THAM KHẢO, CHƯA ĐƯỢC KIỂM CHỨNG BẰNG BACKTEST."""
import os
import numpy as np
import binance_bot as bb

WATCH = [x.strip().upper() for x in os.environ.get("WATCHLIST", "BTCUSDT,ETHUSDT,BNBUSDT,SOLUSDT,XRPUSDT,ADAUSDT,DOGEUSDT").split(",") if x.strip()]
DIP_FROM_HIGH = float(os.environ.get("DIP_FROM_HIGH", "20"))     # % giảm từ đỉnh 30 ngày
TAKE_PROFIT = float(os.environ.get("TAKE_PROFIT", "15"))         # % lãi để gợi ý chốt lời
CUT_LOSS = float(os.environ.get("CUT_LOSS", "10"))               # % lỗ để cảnh báo

def rsi14(c):
    d = np.diff(c); g = np.clip(d, 0, None)[-14:].mean(); l = (-np.clip(d, None, 0))[-14:].mean()
    return 100.0 if l == 0 else 100 - 100 / (1 + g / l)

def ema(c, n):
    out = [c[0]]; k = 2 / (n + 1)
    for x in c[1:]: out.append(x * k + out[-1] * (1 - k))
    return out[-1]

def avg_cost(trades):
    """Giá vốn trung bình ước tính từ lịch sử khớp lệnh. None nếu không có lệnh mua nào (ví dụ BTC tặng sẵn trên testnet)."""
    qty = cost = 0.0
    for t in sorted(trades, key=lambda x: x["time"]):
        q, quote = float(t["qty"]), float(t["quoteQty"])
        if t["isBuyer"]: qty += q; cost += quote
        elif qty > 0:
            a = cost / qty; sell = min(q, qty); cost -= a * sell; qty -= sell
            if qty < 1e-12: qty = cost = 0.0
    return (cost / qty) if qty > 0 else None

def analyze(cli=None):
    cli = cli or bb.Binance(os.environ["BINANCE_API_KEY"].strip(), os.environ["BINANCE_API_SECRET"].strip())
    tk = {t["symbol"]: t for t in cli.ticker24(WATCH)}
    held = {b["asset"]: float(b["free"]) + float(b["locked"]) for b in cli.balances()}
    rows = []
    for sym in WATCH:
        base = sym[:-4]; t = tk.get(sym)
        if not t: continue
        df = cli.daily(sym, 60); c = df.close.values; px = float(t["lastPrice"])
        high30 = df.high.values[-30:].max(); r = rsi14(c)
        ch7 = (c[-1] / c[-8] - 1) * 100 if len(c) > 8 else 0.0
        trend_up = ema(list(c), 5) > ema(list(c), 30)
        qty = held.get(base, 0.0); value = qty * px; cost = None; pnl = None
        if value >= 5:
            try: cost = avg_cost(cli.my_trades(sym))
            except Exception: cost = None
            if cost: pnl = (px / cost - 1) * 100
        from_high = (px / high30 - 1) * 100
        tips = []
        if from_high <= -DIP_FROM_HIGH and r <= 40:
            tips.append(("dip", f"Giảm {abs(from_high):.0f}% từ đỉnh 30 ngày, RSI {r:.0f} (quá bán): có thể cân nhắc mua" + (" - nhưng xu hướng vẫn GIẢM, rủi ro bắt dao rơi" if not trend_up else "")))
        if value >= 5:
            if pnl is not None and pnl >= TAKE_PROFIT: tips.append(("sell", f"Đang lãi {pnl:+.1f}% (>= {TAKE_PROFIT:.0f}%): có thể cân nhắc chốt lời một phần"))
            elif r >= 70 and (pnl is None or pnl > 0): tips.append(("sell", f"RSI {r:.0f} (quá mua): có thể cân nhắc chốt lời"))
            if pnl is not None and pnl <= -CUT_LOSS: tips.append(("warn", f"Đang lỗ {pnl:.1f}% (<= -{CUT_LOSS:.0f}%): xem lại kế hoạch/cắt lỗ"))
        rows.append(dict(symbol=sym, price=px, ch24=float(t["priceChangePercent"]), ch7=ch7, from_high=from_high, rsi=r, trend="TĂNG" if trend_up else "GIẢM",
                         qty=qty if value >= 5 else 0.0, value=value if value >= 5 else 0.0, cost=cost, pnl=pnl, tips=[dict(kind=k, text=x) for k, x in tips]))
    return dict(env=bb.ENV, dip_from_high=DIP_FROM_HIGH, take_profit=TAKE_PROFIT, cut_loss=CUT_LOSS, rows=rows)
