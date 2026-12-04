"""Bot giao dịch TRONG NGÀY bằng TIỀN GIẢ (paper trading) – không đặt lệnh thật, không cần khóa API.

Mỗi lần chạy (GitHub Actions, khoảng 15 phút/lần):
  1. Kiểm tra các vị thế đang mở: chốt lời (+TP%), dừng lỗ (−SL%), hết giờ giữ, hoặc cuối ngày -> bán.
     Dùng nến 15 phút từ lúc mua để không bỏ sót việc chạm giá giữa 2 lần chạy (chạy trễ vẫn đúng).
  2. Nếu còn chỗ và chưa vượt giới hạn trong ngày -> quét thị trường, chọn mã phù hợp, mua.
  3. Ghi kết quả: state.json, trades.csv, summary.json (thống kê ngày/tuần), SUMMARY.md, report.txt (email).

Quy tắc chọn mã (mua):
  - Cặp /USDT, khối lượng 24h >= MIN_VOL, bỏ stablecoin / token đòn bẩy / mã ngừng giao dịch.
  - Đã bật lên 1–12% từ đáy 24h và chưa quá gần đỉnh 24h (còn chỗ cho +TP%).
  - Nến 15 phút: EMA9 > EMA21, giá > EMA21, RSI14 trong khoảng 50–68, nến vừa đóng là nến xanh,
    biên độ trung bình (ATR) đủ để có thể chạm +TP% trong vài giờ.
Giới hạn an toàn: tối đa MAX_POS mã cùng lúc, MAX_TRADES_DAY lệnh/ngày, lỗ quá DAILY_LOSS_PCT% vốn/ngày -> dừng
mua đến hôm sau, không mua lại mã vừa bán trong ngày, không mở lệnh mới sau NO_NEW_AFTER, bán hết sau DAY_END (giờ VN).
Phí: FEE_PCT% mỗi chiều + trượt giá SLIPPAGE_PCT% khi mua/bán giá thị trường.
"""
import csv
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

# ------------------------------------------------------------------ cấu hình
def _f(name, default):
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return float(default)

# STRATEGY: "breakout" (mặc định) = phá đỉnh 24h, 8 coin lớn, giữ qua đêm tối đa 24h
#           "classic"            = quy tắc cũ (bật lên từ đáy 24h, EMA9>EMA21, RSI 50–68), bán hết trong ngày
STRATEGY = os.environ.get("STRATEGY", "breakout").strip().lower()
BREAKOUT = STRATEGY == "breakout"
BIG_COINS = ["BTCUSDT", "ETHUSDT", "BNBUSDT", "SOLUSDT", "XRPUSDT", "DOGEUSDT", "ADAUSDT", "LINKUSDT"]

CAPITAL = _f("CAPITAL", 1000)            # vốn giả ban đầu (USDT)
TRADE_USDT = _f("TRADE_USDT", 100)       # tiền mỗi lệnh
MAX_POS = int(_f("MAX_POS", 2))          # số mã giữ cùng lúc
TP_PCT = _f("TP_PCT", 4.0 if BREAKOUT else 1.5)   # chốt lời %
SL_PCT = _f("SL_PCT", 2.0 if BREAKOUT else 1.5)   # dừng lỗ %
FEE_PCT = _f("FEE_PCT", 0.1)             # phí mỗi chiều %
SLIPPAGE_PCT = _f("SLIPPAGE_PCT", 0.05)  # trượt giá lệnh thị trường %
MIN_VOL = _f("MIN_VOL", 10e6)            # khối lượng 24h tối thiểu (USDT)
MAX_TRADES_DAY = int(_f("MAX_TRADES_DAY", 6))
DAILY_LOSS_PCT = _f("DAILY_LOSS_PCT", 3)  # % vốn
MAX_HOLD_H = _f("MAX_HOLD_H", 24 if BREAKOUT else 8)
OVERNIGHT = os.environ.get("OVERNIGHT", "1" if BREAKOUT else "0") == "1"   # 1 = được giữ qua đêm (không bán lúc DAY_END)
NO_NEW_AFTER = os.environ.get("NO_NEW_AFTER", "21:00")  # giờ VN
DAY_END = os.environ.get("DAY_END", "23:30")            # giờ VN: bán hết
CANDIDATES = int(_f("CANDIDATES", 25))   # số mã xem kỹ nến 15 phút mỗi lần

DIR = os.environ.get("INTRADAY_DIR", "intraday_data")
HOSTS = [h.strip() for h in os.environ.get("BINANCE_DATA_HOSTS", "https://data-api.binance.vision,https://api.binance.com").split(",") if h.strip()]
VN = timezone(timedelta(hours=7))
STABLE = {"USDT", "USDC", "FDUSD", "TUSD", "BUSD", "DAI", "USDP", "USDD", "PYUSD", "EUR", "TRY", "BRL", "GBP", "AUD", "UST",
          "XUSD", "USD1", "AEUR", "EURI", "BFUSD", "USDE", "RLUSD", "RWUSD", "U", "USDS", "USDG", "USDF", "EURC", "PAXG", "XAUT"}
TF_MS = 15 * 60 * 1000

# bStocks = cổ phiếu Mỹ token hóa trên Binance (CRCLB, TSLAB, MUB…): giá theo sàn chứng khoán Mỹ, hay nhảy giá
# khi sàn Mỹ mở/đóng cửa -> KHÔNG phù hợp với quy tắc của bot (thiết kế cho coin). Bot bỏ qua các mã này.
KNOWN_BSTOCKS = {"CRCLB", "MUB", "NVDAB", "SNDKB", "TSLAB", "SKHYB", "ANTB", "PLTRB", "FLNCB", "ARTYB", "FRHCB",
                 "IBITB", "IGVB", "SOXXB", "SPCXB", "AAPLB", "BOTB", "DJTB"}
# coin thật có tên kết thúc bằng B -> vẫn giao dịch; thêm coin khác qua biến ALLOW_BASES (vd "ABCB,XYZB")
CRYPTO_ENDING_B = {"BNB", "ARB", "BB", "SHIB"} | {x.strip().upper() for x in os.environ.get("ALLOW_BASES", "").split(",") if x.strip()}
EXTRA_EXCLUDE = {x.strip().upper() for x in os.environ.get("EXCLUDE_BASES", "").split(",") if x.strip()}


def is_excluded(base):
    """Bỏ qua: stablecoin, token đòn bẩy, bStocks (cổ phiếu token hóa), mã tự loại trong EXCLUDE_BASES."""
    if base in STABLE or base in EXTRA_EXCLUDE or base.endswith(("UP", "DOWN", "BULL", "BEAR")):
        return True
    if base in KNOWN_BSTOCKS:
        return True
    return len(base) >= 3 and base.endswith("B") and base not in CRYPTO_ENDING_B


def now_ms():
    return int(os.environ.get("INTRADAY_NOW_MS") or time.time() * 1000)   # INTRADAY_NOW_MS: chỉ dùng khi kiểm thử


def vn(ms):
    return datetime.fromtimestamp(ms / 1000, VN)


def hm_to_min(s):
    h, m = s.split(":")
    return int(h) * 60 + int(m)


# ------------------------------------------------------------------ dữ liệu Binance (công khai, không cần khóa)
def api(path, params=None):
    q = urllib.parse.urlencode(params or {})
    last = None
    for host in HOSTS:
        url = f"{host}{path}" + (f"?{q}" if q else "")
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "intraday-paper-bot"}), timeout=20) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            last = RuntimeError(f"{host}: HTTP {e.code} {e.read()[:150]!r}")
        except Exception as e:  # mạng / hết giờ
            last = RuntimeError(f"{host}: {e}")
    raise last


def klines(symbol, start_ms=None, limit=100):
    p = {"symbol": symbol, "interval": "15m", "limit": limit}
    if start_ms:
        p["startTime"] = int(start_ms)
    return [dict(t=int(k[0]), o=float(k[1]), h=float(k[2]), l=float(k[3]), c=float(k[4]), close_t=int(k[6]),
                 qv=float(k[7]) if len(k) > 7 else 0.0) for k in api("/api/v3/klines", p)]


# ------------------------------------------------------------------ chỉ báo
def ema(vals, n):
    k, e, out = 2 / (n + 1), None, []
    for i, v in enumerate(vals):
        e = (sum(vals[:n]) / n if i == n - 1 else None) if e is None else v * k + e * (1 - k)
        out.append(e)
    return out


def rsi(vals, n=14):
    if len(vals) <= n:
        return None
    g = sum(max(vals[i] - vals[i - 1], 0) for i in range(1, n + 1)) / n
    l = sum(max(vals[i - 1] - vals[i], 0) for i in range(1, n + 1)) / n
    for i in range(n + 1, len(vals)):
        d = vals[i] - vals[i - 1]
        g = (g * (n - 1) + max(d, 0)) / n
        l = (l * (n - 1) + max(-d, 0)) / n
    return 100.0 if l == 0 else 100 - 100 / (1 + g / l)


def atr_pct(ks, n=14):
    tr = [max(k["h"] - k["l"], abs(k["h"] - p["c"]), abs(k["l"] - p["c"])) for p, k in zip(ks, ks[1:])]
    tr = tr[-n:]
    return (sum(tr) / len(tr)) / ks[-1]["c"] * 100 if tr else 0


# ------------------------------------------------------------------ lưu trữ
def load_state():
    p = os.path.join(DIR, "state.json")
    if os.path.exists(p):
        with open(p) as f:
            return json.load(f)
    return dict(started=vn(now_ms()).strftime("%Y-%m-%d %H:%M"), cash=CAPITAL, positions=[], day={}, last_report_date="", runs=0)


def save_json(name, obj):
    with open(os.path.join(DIR, name), "w") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


TRADE_FIELDS = ["open_vn", "close_vn", "symbol", "entry", "exit", "qty", "usdt_in", "usdt_out", "pnl_usdt", "pnl_pct", "reason", "hold_min"]


def load_trades():
    p = os.path.join(DIR, "trades.csv")
    if not os.path.exists(p):
        return []
    with open(p, newline="") as f:
        return list(csv.DictReader(f))


def append_trade(t):
    p = os.path.join(DIR, "trades.csv")
    new = not os.path.exists(p)
    with open(p, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=TRADE_FIELDS)
        if new:
            w.writeheader()
        w.writerow({k: t[k] for k in TRADE_FIELDS})


# ------------------------------------------------------------------ bán
def close_position(state, pos, exit_px, reason, t_ms, events):
    fill = exit_px * (1 - SLIPPAGE_PCT / 100) if reason in ("HẾT GIỜ", "CUỐI NGÀY") else exit_px
    usdt_out = pos["qty"] * fill * (1 - FEE_PCT / 100)
    pnl = usdt_out - pos["usdt_in"]
    state["cash"] += usdt_out
    state["day"]["pnl"] = state["day"].get("pnl", 0) + pnl
    if not BREAKOUT:   # quy tắc cũ: không mua lại mã vừa bán trong ngày (phá đỉnh: chặn theo lần MUA trong ngày)
        state["day"].setdefault("closed_symbols", []).append(pos["symbol"])
    t = dict(open_vn=vn(pos["t"]).strftime("%Y-%m-%d %H:%M"), close_vn=vn(t_ms).strftime("%Y-%m-%d %H:%M"), symbol=pos["symbol"],
             entry=f"{pos['entry']:.10g}", exit=f"{fill:.10g}", qty=f"{pos['qty']:.10g}", usdt_in=f"{pos['usdt_in']:.4f}",
             usdt_out=f"{usdt_out:.4f}", pnl_usdt=f"{pnl:.4f}", pnl_pct=f"{pnl / pos['usdt_in'] * 100:.3f}", reason=reason,
             hold_min=str(int((t_ms - pos["t"]) / 60000)))
    append_trade(t)
    events.append(f"BÁN {pos['symbol']} giá {fill:.6g} ({reason}) -> {'LỜI' if pnl >= 0 else 'LỖ'} {pnl:+.2f} USDT ({float(t['pnl_pct']):+.2f}%)")


def manage_positions(state, now, events):
    day_end = (not OVERNIGHT) and vn(now).hour * 60 + vn(now).minute >= hm_to_min(DAY_END)
    keep = []
    for pos in state["positions"]:
        done = False
        # nến 15 phút BẮT ĐẦU sau lúc mua (nến chứa lúc mua bỏ qua để không tính giá trước khi mua)
        first = (pos["t"] // TF_MS + 1) * TF_MS
        start = max(first, pos.get("checked_until", first))
        ks = [k for k in klines(pos["symbol"], start_ms=start, limit=200) if k["close_t"] < now] if start < now else []
        for k in ks:
            if k["l"] <= pos["sl"]:   # chạm cả 2 trong 1 nến -> tính dừng lỗ trước (thận trọng)
                close_position(state, pos, pos["sl"] * (1 - SLIPPAGE_PCT / 100), "DỪNG LỖ", k["close_t"], events); done = True; break
            if k["h"] >= pos["tp"]:
                close_position(state, pos, pos["tp"], "CHỐT LỜI", k["close_t"], events); done = True; break
            pos["checked_until"] = k["close_t"] + 1
        if done:
            continue
        held_h = (now - pos["t"]) / 3600000
        if day_end or held_h >= MAX_HOLD_H:
            px = float(api("/api/v3/ticker/price", {"symbol": pos["symbol"]})["price"])
            close_position(state, pos, px, "CUỐI NGÀY" if day_end else "HẾT GIỜ", now, events)
            continue
        keep.append(pos)
    state["positions"] = keep


# ------------------------------------------------------------------ chọn mã & mua
def scan(state, now, events, notes):
    d = state["day"]
    mins = vn(now).hour * 60 + vn(now).minute
    if mins >= hm_to_min(NO_NEW_AFTER):
        notes.append(f"Sau {NO_NEW_AFTER} -> không mở lệnh mới."); return
    if d.get("pnl", 0) <= -CAPITAL * DAILY_LOSS_PCT / 100:
        notes.append(f"Đã lỗ {d['pnl']:.2f} USDT hôm nay (giới hạn {DAILY_LOSS_PCT}% vốn) -> dừng mua đến mai."); return
    if d.get("trades", 0) >= MAX_TRADES_DAY:
        notes.append(f"Đã đủ {MAX_TRADES_DAY} lệnh hôm nay."); return
    if len(state["positions"]) >= MAX_POS:
        return
    if state["cash"] < TRADE_USDT:
        notes.append("Không đủ tiền giả để mở lệnh."); return

    held = {p["symbol"] for p in state["positions"]} | set(d.get("closed_symbols", []))
    if BREAKOUT:
        return scan_breakout(state, now, events, notes, held)
    pre = []
    for t in api("/api/v3/ticker/24hr"):
        s = t["symbol"]
        if not s.endswith("USDT"):
            continue
        base = s[:-4]
        if not base or is_excluded(base) or s in held:
            continue
        last, hi, lo, qv = float(t["lastPrice"]), float(t["highPrice"]), float(t["lowPrice"]), float(t["quoteVolume"])
        if qv < MIN_VOL or last <= 0 or lo <= 0 or hi <= lo or int(t.get("count", 1)) == 0:
            continue
        if now - int(t.get("closeTime", now)) > 3600000:   # giá đứng -> mã ngừng giao dịch
            continue
        from_low = (last - lo) / lo * 100
        room = (hi - last) / last * 100                   # còn cách đỉnh 24h bao nhiêu %
        chg = float(t["priceChangePercent"])
        if 1 <= from_low <= 12 and room >= TP_PCT * 0.5 and -8 <= chg <= 15:
            pre.append((qv, s, from_low, chg))
    pre.sort(reverse=True)

    picks = []
    for qv, s, from_low, chg in pre[:CANDIDATES]:
        ks = [k for k in klines(s, limit=100) if k["close_t"] < now]
        if len(ks) < 60:
            continue
        c = [k["c"] for k in ks]
        e9, e21 = ema(c, 9)[-1], ema(c, 21)[-1]
        r = rsi(c)
        a = atr_pct(ks)
        last_k = ks[-1]
        if e9 and e21 and e9 > e21 and c[-1] > e21 and r is not None and 50 <= r <= 68 and last_k["c"] > last_k["o"] and 0.35 <= a <= 3:
            picks.append(dict(symbol=s, qv=qv, rsi=r, atr=a, from_low=from_low, chg=chg, score=(e9 / e21 - 1) * 100))
    picks.sort(key=lambda x: -x["score"])
    if not picks:
        notes.append(f"Quét {min(len(pre), CANDIDATES)} mã: chưa có mã đạt đủ điều kiện."); return

    for p in picks:
        if len(state["positions"]) >= MAX_POS or d.get("trades", 0) >= MAX_TRADES_DAY or state["cash"] < TRADE_USDT:
            break
        px = float(api("/api/v3/ticker/price", {"symbol": p["symbol"]})["price"])
        entry = px * (1 + SLIPPAGE_PCT / 100)
        qty = TRADE_USDT * (1 - FEE_PCT / 100) / entry
        pos = dict(symbol=p["symbol"], t=now, entry=entry, qty=qty, usdt_in=TRADE_USDT,
                   tp=entry * (1 + TP_PCT / 100), sl=entry * (1 - SL_PCT / 100),
                   why=f"RSI {p['rsi']:.0f}, ATR {p['atr']:.2f}%, từ đáy +{p['from_low']:.1f}%, 24h {p['chg']:+.1f}%")
        state["positions"].append(pos)
        state["cash"] -= TRADE_USDT
        d["trades"] = d.get("trades", 0) + 1
        events.append(f"MUA {p['symbol']} giá {entry:.6g} ({TRADE_USDT:.0f} USDT) | chốt lời {pos['tp']:.6g} (+{TP_PCT}%) | dừng lỗ {pos['sl']:.6g} (−{SL_PCT}%) | {pos['why']}")


def ema_full(v, n):
    """EMA trên toàn chuỗi (khởi tạo bằng giá đầu) – giống research/intraday_strategies.py."""
    k, e, out = 2 / (n + 1), v[0], []
    for x in v:
        e = x * k + e * (1 - k)
        out.append(e)
    return out


def scan_breakout(state, now, events, notes, held):
    """Phá đỉnh 24h, chỉ 8 coin lớn: nến 15 phút vừa đóng có giá đóng cửa > đỉnh 96 nến trước đó,
    khối lượng nến > 2 lần trung bình 96 nến trước, giá > EMA200; khối lượng 24h >= MIN_VOL."""
    d = state["day"]
    cands = []
    for s in BIG_COINS:
        if s in held:
            continue
        ks = [k for k in klines(s, limit=1000) if k["close_t"] < now]
        if len(ks) < 300:
            continue
        c = [k["c"] for k in ks]
        e200 = ema_full(c, 200)[-1]
        prev = ks[-97:-1]
        hh96 = max(k["h"] for k in prev)
        qv96 = sum(k["qv"] for k in prev) / 96
        qsum = sum(k["qv"] for k in ks[-96:])
        last = ks[-1]
        if qsum >= MIN_VOL and last["c"] > hh96 and last["qv"] > 2 * qv96 and last["c"] > e200:
            cands.append(dict(symbol=s, qsum=qsum, hh=hh96, vol_x=last["qv"] / qv96 if qv96 else 0))
    if not cands:
        notes.append(f"Quét {len([s for s in BIG_COINS if s not in held])} coin lớn: chưa có mã phá đỉnh 24h kèm khối lượng lớn.")
        return
    cands.sort(key=lambda x: -x["qsum"])
    for p in cands:
        if len(state["positions"]) >= MAX_POS or d.get("trades", 0) >= MAX_TRADES_DAY or state["cash"] < TRADE_USDT:
            break
        px = float(api("/api/v3/ticker/price", {"symbol": p["symbol"]})["price"])
        entry = px * (1 + SLIPPAGE_PCT / 100)
        qty = TRADE_USDT * (1 - FEE_PCT / 100) / entry
        pos = dict(symbol=p["symbol"], t=now, entry=entry, qty=qty, usdt_in=TRADE_USDT,
                   tp=entry * (1 + TP_PCT / 100), sl=entry * (1 - SL_PCT / 100),
                   why=f"phá đỉnh 24h {p['hh']:.6g}, khối lượng gấp {p['vol_x']:.1f} lần")
        state["positions"].append(pos)
        state["cash"] -= TRADE_USDT
        d["trades"] = d.get("trades", 0) + 1
        d.setdefault("closed_symbols", []).append(p["symbol"])   # mỗi coin tối đa 1 lần mua mỗi ngày
        events.append(f"MUA {p['symbol']} giá {entry:.6g} ({TRADE_USDT:.0f} USDT) | chốt lời {pos['tp']:.6g} (+{TP_PCT}%) | dừng lỗ {pos['sl']:.6g} (−{SL_PCT}%) | {pos['why']}")


# ------------------------------------------------------------------ thống kê
def summarize(state, now):
    trades = load_trades()
    def agg(rows):
        pn = [float(r["pnl_usdt"]) for r in rows]
        w = [x for x in pn if x > 0]; l = [x for x in pn if x <= 0]
        return dict(trades=len(pn), wins=len(w), losses=len(l), win_rate=round(len(w) / len(pn) * 100, 1) if pn else None,
                    pnl=round(sum(pn), 4), avg_win=round(sum(w) / len(w), 4) if w else None, avg_loss=round(sum(l) / len(l), 4) if l else None)
    by_day, by_week = {}, {}
    for r in trades:
        dt = datetime.strptime(r["close_vn"], "%Y-%m-%d %H:%M")
        by_day.setdefault(dt.strftime("%Y-%m-%d"), []).append(r)
        y, w, _ = dt.isocalendar()
        monday = (dt - timedelta(days=dt.weekday())).strftime("%d/%m")
        sunday = (dt + timedelta(days=6 - dt.weekday())).strftime("%d/%m/%Y")
        by_week.setdefault(f"{y}-W{w:02d}|{monday} – {sunday}", []).append(r)
    open_val = sum(p["usdt_in"] for p in state["positions"])
    s = dict(updated_vn=vn(now).strftime("%Y-%m-%d %H:%M"), started=state.get("started"), mode="TIỀN GIẢ (paper trading)",
             capital=CAPITAL, cash=round(state["cash"], 4), in_positions=round(open_val, 4),
             equity_at_cost=round(state["cash"] + open_val, 4), realized_pnl=round(sum(float(r["pnl_usdt"]) for r in trades), 4),
             all=agg(trades), today=dict(date=state["day"].get("date"), **agg(by_day.get(state["day"].get("date"), []))),
             by_day=[dict(date=k, **agg(v)) for k, v in sorted(by_day.items(), reverse=True)][:31],
             by_week=[dict(week=k.split("|")[0], range=k.split("|")[1], **agg(v)) for k, v in sorted(by_week.items(), reverse=True)],
             positions=state["positions"], recent=list(reversed(trades))[:100],
             config=dict(STRATEGY=STRATEGY, OVERNIGHT=OVERNIGHT, TRADE_USDT=TRADE_USDT, MAX_POS=MAX_POS, TP_PCT=TP_PCT, SL_PCT=SL_PCT, FEE_PCT=FEE_PCT, MIN_VOL=MIN_VOL,
                         MAX_TRADES_DAY=MAX_TRADES_DAY, DAILY_LOSS_PCT=DAILY_LOSS_PCT, MAX_HOLD_H=MAX_HOLD_H,
                         NO_NEW_AFTER=NO_NEW_AFTER, DAY_END=DAY_END),
             last_events=state.get("last_events", []), last_notes=state.get("last_notes", []), runs=state.get("runs", 0),
             run_log=list(reversed(state.get("run_log", [])))[:700])
    save_json("summary.json", s)
    a = s["all"]
    md = [f"# Bot trong ngày – {s['mode']}", f"Cập nhật: {s['updated_vn']} (giờ VN) · bắt đầu {s['started']}", "",
          f"- Vốn giả: {CAPITAL:.0f} USDT · Lời/lỗ đã chốt: **{s['realized_pnl']:+.2f} USDT** ({s['realized_pnl'] / CAPITAL * 100:+.2f}%)",
          f"- Số lệnh: {a['trades']} · thắng {a['wins']} · thua {a['losses']} · tỷ lệ thắng {a['win_rate'] if a['win_rate'] is not None else '-'}%",
          f"- Đang giữ: {len(state['positions'])} mã", "", "## Theo tuần", "| Tuần | Lệnh | Thắng | Lời/lỗ (USDT) |", "|---|---|---|---|"]
    md += [f"| {w['range']} | {w['trades']} | {w['win_rate']}% | {w['pnl']:+.2f} |" for w in s["by_week"]] or ["| - | 0 | - | 0 |"]
    md += ["", "## Theo ngày (gần nhất)", "| Ngày | Lệnh | Thắng | Lời/lỗ (USDT) |", "|---|---|---|---|"]
    md += [f"| {x['date']} | {x['trades']} | {x['win_rate']}% | {x['pnl']:+.2f} |" for x in s["by_day"][:7]] or ["| - | 0 | - | 0 |"]
    with open(os.path.join(DIR, "SUMMARY.md"), "w") as f:
        f.write("\n".join(md) + "\n")
    return s


# ------------------------------------------------------------------ chạy 1 vòng
def run():
    os.makedirs(DIR, exist_ok=True)
    now = now_ms()
    state = load_state()
    today = vn(now).strftime("%Y-%m-%d")
    if state["day"].get("date") != today:
        state["day"] = dict(date=today, trades=0, pnl=0.0, closed_symbols=[])
    events, notes = [], []
    manage_positions(state, now, events)
    scan(state, now, events, notes)
    state["runs"] = state.get("runs", 0) + 1
    state["last_run_vn"] = vn(now).strftime("%Y-%m-%d %H:%M")
    state["last_events"], state["last_notes"] = events, notes
    # Nhật ký từng lần chạy (giữ ~ 7 ngày gần nhất nếu chạy 15 phút/lần)
    log = state.setdefault("run_log", [])
    log.append(dict(t=state["last_run_vn"], events=events, notes=notes,
                    holding=[p["symbol"] for p in state["positions"]], cash=round(state["cash"], 2),
                    trades_today=state["day"].get("trades", 0), pnl_today=round(state["day"].get("pnl", 0), 4)))
    state["run_log"] = log[-700:]
    save_json("state.json", state)
    s = summarize(state, now)

    # Email tổng kết: 1 lần/ngày, lần chạy đầu tiên sau DAY_END (đã bán hết)
    report = ""
    if vn(now).hour * 60 + vn(now).minute >= hm_to_min(DAY_END) and state.get("last_report_date") != today:
        t = s["today"]
        report = (f"Tổng kết ngày {today} (TIỀN GIẢ):\n- Lệnh: {t['trades']} · thắng {t['wins']} · thua {t['losses']}\n"
                  f"- Lời/lỗ hôm nay: {t['pnl']:+.2f} USDT\n- Tổng từ đầu: {s['realized_pnl']:+.2f} USDT trên vốn {CAPITAL:.0f} USDT\n")
        state["last_report_date"] = today
        save_json("state.json", state)
    with open("intraday_report.txt", "w") as f:
        f.write(report)

    print(f"[{state['last_run_vn']}] tiền mặt {state['cash']:.2f} · đang giữ {len(state['positions'])} · hôm nay {state['day']['trades']} lệnh, {state['day']['pnl']:+.2f} USDT")
    for e in events + notes:
        print(" -", e)
    return state, s


if __name__ == "__main__":
    run()
