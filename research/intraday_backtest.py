"""Kiểm thử bot giao dịch trong ngày (intraday_bot.py) trên dữ liệu QUÁ KHỨ.

Tải nến 15 phút từ kho dữ liệu công khai của Binance (data.binance.vision) cho các coin lớn, rồi chạy
ĐÚNG quy tắc của bot (dùng chung hàm ema/rsi/atr_pct/is_excluded và cùng các giới hạn), giả định bot
chạy đều 15 phút/lần ngay sau khi mỗi nến đóng.

So sánh nhiều cặp chốt lời/dừng lỗ, và chống "học thuộc quá khứ" bằng cách chọn cặp tốt nhất trên
2/3 thời gian đầu (giai đoạn HỌC) rồi đo kết quả trên 1/3 thời gian sau (giai đoạn KIỂM TRA, chưa thấy).

Chạy:  python research/intraday_backtest.py            (mặc định 6 tháng, 30 coin)
Biến môi trường: BT_MONTHS, BT_SYMBOLS (vd "BTC,ETH,SOL"), BT_OUT (thư mục kết quả), BT_DATA_URL.
"""
import csv
import io
import json
import os
import sys
import time
import urllib.request
import zipfile
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("STRATEGY", "classic")   # phần đầu báo cáo tái hiện quy tắc CŨ của bot
import intraday_bot as bot  # noqa: E402  (dùng chung quy tắc với bot thật)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import intraday_strategies as ideas  # noqa: E402  (các ý tưởng khác)

DATA_URL = os.environ.get("BT_DATA_URL", "https://data.binance.vision/data/spot/monthly/klines")
OUT = os.environ.get("BT_OUT", "intraday_data/backtest")
CACHE = os.environ.get("BT_CACHE", ".bt_cache")
MONTHS = int(os.environ.get("BT_MONTHS", "6"))
DEFAULT_SYMBOLS = ("BTC,ETH,BNB,SOL,XRP,DOGE,ADA,TRX,AVAX,LINK,DOT,LTC,BCH,NEAR,UNI,ATOM,XLM,ETC,APT,SUI,"
                   "ARB,OP,FIL,INJ,AAVE,PEPE,SHIB,WIF,ENA,FET")
SYMBOLS = [s.strip().upper() + "USDT" for s in os.environ.get("BT_SYMBOLS", DEFAULT_SYMBOLS).split(",") if s.strip()]
TF = bot.TF_MS
VN = bot.VN

# Các cặp (chốt lời %, dừng lỗ %) đem so sánh. Cặp đầu = cài đặt hiện tại của bot.
VARIANTS = [(bot.TP_PCT, bot.SL_PCT), (1.0, 1.0), (1.5, 1.0), (2.0, 1.0), (2.0, 1.5), (2.5, 1.5), (3.0, 1.5), (3.0, 2.0)]


# ------------------------------------------------------------------ dữ liệu
def months_back(n, today=None):
    d = (today or datetime.now(timezone.utc)).replace(day=1)
    out = []
    for _ in range(n):
        d = (d - timedelta(days=1)).replace(day=1)
        out.append(d.strftime("%Y-%m"))
    return sorted(out)


def load_month(sym, ym):
    os.makedirs(CACHE, exist_ok=True)
    path = os.path.join(CACHE, f"{sym}-15m-{ym}.csv")
    if not os.path.exists(path):
        url = f"{DATA_URL}/{sym}/15m/{sym}-15m-{ym}.zip"
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "intraday-backtest"}), timeout=60) as r:
                z = zipfile.ZipFile(io.BytesIO(r.read()))
            with open(path, "wb") as f:
                f.write(z.read(z.namelist()[0]))
        except Exception as e:
            print(f"  bỏ qua {sym} {ym}: {e}")
            return []
    rows = []
    with open(path, newline="") as f:
        for r in csv.reader(f):
            if not r or not r[0].isdigit():
                continue                      # dòng tiêu đề (nếu có)
            t = int(r[0])
            if t > 10 ** 14:                  # từ 2025 Binance ghi micro giây
                t //= 1000
            rows.append((t, float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[7])))
    return rows


def load_all(months):
    data = {}
    for sym in SYMBOLS:
        if bot.is_excluded(sym[:-4]):
            continue
        rows = []
        for ym in months:
            rows += load_month(sym, ym)
        rows.sort()
        if len(rows) > 200:
            data[sym] = rows
            print(f"  {sym}: {len(rows)} nến")
    return data


# ------------------------------------------------------------------ mô phỏng
def simulate(data, tp_pct, sl_pct, t_from=None, t_to=None, collect=False):
    """Chạy bot với chốt lời tp_pct / dừng lỗ sl_pct. Trả danh sách lệnh đã đóng."""
    fee, slip = bot.FEE_PCT / 100, bot.SLIPPAGE_PCT / 100
    # chỉ mục: thời điểm mở nến -> vị trí trong từng mã
    idx = {s: {r[0]: i for i, r in enumerate(rows)} for s, rows in data.items()}
    times = sorted({r[0] for rows in data.values() for r in rows})
    if t_from:
        times = [t for t in times if t >= t_from]
    if t_to:
        times = [t for t in times if t < t_to]

    cash, positions, trades = bot.CAPITAL, [], []
    day = {"date": None, "trades": 0, "pnl": 0.0, "closed": set()}

    def close(pos, px, reason, t_close):
        nonlocal cash
        out = pos["qty"] * px * (1 - fee)
        pnl = out - pos["usdt_in"]
        cash += out
        day["pnl"] += pnl
        day["closed"].add(pos["symbol"])
        trades.append(dict(symbol=pos["symbol"], open=pos["t"], close=t_close, entry=pos["entry"], exit=px,
                           pnl=pnl, pnl_pct=pnl / pos["usdt_in"] * 100, reason=reason))

    for t_open in times:
        now = t_open + TF + 60_000             # bot chạy ~1 phút sau khi nến đóng
        d = bot.vn(now)
        date = d.strftime("%Y-%m-%d")
        if day["date"] != date:
            day = {"date": date, "trades": 0, "pnl": 0.0, "closed": set()}
        mins = d.hour * 60 + d.minute

        # 1) quản lý vị thế: xét nến vừa đóng (nến bắt đầu sau lúc mua)
        keep = []
        for pos in positions:
            i = idx[pos["symbol"]].get(t_open)
            if i is not None and t_open >= pos["first"]:
                _, o, h, l, c, _ = data[pos["symbol"]][i]
                if l <= pos["sl"]:
                    close(pos, pos["sl"] * (1 - slip), "DỪNG LỖ", t_open + TF); continue
                if h >= pos["tp"]:
                    close(pos, pos["tp"], "CHỐT LỜI", t_open + TF); continue
                pos["last_close"] = c
            if mins >= bot.hm_to_min(bot.DAY_END) or (now - pos["t"]) / 3600000 >= bot.MAX_HOLD_H:
                close(pos, pos.get("last_close", pos["entry"]) * (1 - slip), "CUỐI NGÀY" if mins >= bot.hm_to_min(bot.DAY_END) else "HẾT GIỜ", now)
                continue
            keep.append(pos)
        positions = keep

        # 2) quét & mua (cùng điều kiện với intraday_bot.scan)
        if (mins >= bot.hm_to_min(bot.NO_NEW_AFTER) or day["pnl"] <= -bot.CAPITAL * bot.DAILY_LOSS_PCT / 100
                or day["trades"] >= bot.MAX_TRADES_DAY or len(positions) >= bot.MAX_POS or cash < bot.TRADE_USDT):
            continue
        held = {p["symbol"] for p in positions} | day["closed"]
        pre = []
        for s, rows in data.items():
            i = idx[s].get(t_open)
            if i is None or i < 96 or s in held:
                continue
            win = rows[i - 95:i + 1]
            last = win[-1][4]
            hi, lo = max(r[2] for r in win), min(r[3] for r in win)
            qv = sum(r[5] for r in win)
            chg = (last / win[0][1] - 1) * 100
            if qv < bot.MIN_VOL or lo <= 0 or hi <= lo:
                continue
            from_low = (last - lo) / lo * 100
            room = (hi - last) / last * 100
            if 1 <= from_low <= 12 and room >= tp_pct * 0.5 and -8 <= chg <= 15:
                pre.append((qv, s, i, from_low, chg))
        pre.sort(reverse=True)
        picks = []
        for qv, s, i, from_low, chg in pre[:bot.CANDIDATES]:
            win = data[s][max(0, i - 98):i + 1]          # 99 nến đã đóng, giống bot (limit=100)
            if len(win) < 60:
                continue
            c = [r[4] for r in win]
            ks = [dict(o=r[1], h=r[2], l=r[3], c=r[4]) for r in win]
            e9, e21 = bot.ema(c, 9)[-1], bot.ema(c, 21)[-1]
            r_ = bot.rsi(c)
            a = bot.atr_pct(ks)
            if e9 and e21 and e9 > e21 and c[-1] > e21 and r_ is not None and 50 <= r_ <= 68 and win[-1][4] > win[-1][1] and 0.35 <= a <= 3:
                picks.append(((e9 / e21 - 1), s, c[-1]))
        picks.sort(reverse=True)
        for score, s, px in picks:
            if len(positions) >= bot.MAX_POS or day["trades"] >= bot.MAX_TRADES_DAY or cash < bot.TRADE_USDT:
                break
            entry = px * (1 + slip)
            positions.append(dict(symbol=s, t=now, first=t_open + TF, entry=entry, qty=bot.TRADE_USDT * (1 - fee) / entry,
                                  usdt_in=bot.TRADE_USDT, tp=entry * (1 + tp_pct / 100), sl=entry * (1 - sl_pct / 100)))
            cash -= bot.TRADE_USDT
            day["trades"] += 1
    return trades


# ------------------------------------------------------------------ thống kê
def stats(trades):
    n = len(trades)
    if not n:
        return dict(trades=0, win_rate=None, pnl=0.0, ret_pct=0.0, avg=None, pf=None, max_dd=0.0, weeks=0, weeks_pos=None, by_reason={})
    pn = [t["pnl"] for t in trades]
    wins = [x for x in pn if x > 0]; loss = [x for x in pn if x <= 0]
    eq = peak = dd = 0.0
    for x in sorted(trades, key=lambda t: t["close"]):
        eq += x["pnl"]; peak = max(peak, eq); dd = min(dd, eq - peak)
    weeks = {}
    for t in trades:
        y, w, _ = bot.vn(t["close"]).isocalendar()
        weeks[(y, w)] = weeks.get((y, w), 0) + t["pnl"]
    reasons = {}
    for t in trades:
        reasons[t["reason"]] = reasons.get(t["reason"], 0) + 1
    return dict(trades=n, win_rate=round(len(wins) / n * 100, 1), pnl=round(sum(pn), 2), ret_pct=round(sum(pn) / bot.CAPITAL * 100, 2),
                avg=round(sum(pn) / n, 3), pf=round(sum(wins) / -sum(loss), 2) if loss and sum(loss) < 0 else None,
                max_dd=round(dd, 2), weeks=len(weeks), weeks_pos=round(sum(1 for v in weeks.values() if v > 0) / len(weeks) * 100, 0),
                by_reason=reasons)


def by_month(trades):
    m = {}
    for t in trades:
        k = bot.vn(t["close"]).strftime("%Y-%m")
        a = m.setdefault(k, [0, 0, 0.0]); a[0] += 1; a[1] += t["pnl"] > 0; a[2] += t["pnl"]
    return {k: dict(trades=v[0], win_rate=round(v[1] / v[0] * 100, 1), pnl=round(v[2], 2)) for k, v in sorted(m.items())}


def by_symbol(trades):
    m = {}
    for t in trades:
        a = m.setdefault(t["symbol"], [0, 0.0]); a[0] += 1; a[1] += t["pnl"]
    return dict(sorted(((k, dict(trades=v[0], pnl=round(v[1], 2))) for k, v in m.items()), key=lambda x: x[1]["pnl"]))


def fmt(s):
    if not s["trades"]:
        return "0 lệnh"
    return (f"{s['trades']} lệnh · thắng {s['win_rate']}% · lời/lỗ {s['pnl']:+.2f} USDT ({s['ret_pct']:+.2f}% vốn) · "
            f"TB {s['avg']:+.3f}/lệnh · PF {s['pf']} · sụt sâu nhất {s['max_dd']:.2f} · tuần dương {s['weeks_pos']}% ({s['weeks']} tuần)")


def main():
    t0 = time.time()
    months = months_back(MONTHS)
    if not load_month("BTCUSDT", months[-1]):        # Binance chưa công bố tháng gần nhất -> lùi thêm 1 tháng
        months = months_back(MONTHS + 1)[:-1]
    print(f"Tải dữ liệu 15 phút {months[0]} → {months[-1]} cho {len(SYMBOLS)} mã…")
    data = load_all(months)
    if not data:
        sys.exit("Không tải được dữ liệu nào.")
    all_t = sorted({r[0] for rows in data.values() for r in rows})
    split = all_t[int(len(all_t) * 2 / 3)]
    print(f"Giai đoạn HỌC: {bot.vn(all_t[0]):%d/%m/%Y} → {bot.vn(split):%d/%m/%Y} · KIỂM TRA: {bot.vn(split):%d/%m/%Y} → {bot.vn(all_t[-1]):%d/%m/%Y}")

    rows = []
    for tp, sl in VARIANTS:
        tr_all = simulate(data, tp, sl)
        tr_learn = [t for t in tr_all if t["open"] < split]
        tr_test = [t for t in tr_all if t["open"] >= split]
        rows.append(dict(tp=tp, sl=sl, current=(tp, sl) == (bot.TP_PCT, bot.SL_PCT), all=stats(tr_all), learn=stats(tr_learn),
                         test=stats(tr_test), by_month=by_month(tr_all), by_symbol=by_symbol(tr_all)))
        print(f"  +{tp}% / −{sl}%: {fmt(rows[-1]['all'])}")

    print("Thử các ý tưởng mới…")
    idea_results, ref = ideas.run_ideas(data, split, stats, by_month)
    cur = rows[0]
    best = max(rows, key=lambda r: (r["learn"]["pnl"] if r["learn"]["trades"] >= 30 else -1e9))
    result = dict(generated_vn=datetime.now(VN).strftime("%Y-%m-%d %H:%M"), months=months, symbols=sorted(data),
                  learn_period=[bot.vn(all_t[0]).strftime("%Y-%m-%d"), bot.vn(split).strftime("%Y-%m-%d")],
                  test_period=[bot.vn(split).strftime("%Y-%m-%d"), bot.vn(all_t[-1]).strftime("%Y-%m-%d")],
                  rules=dict(TRADE_USDT=bot.TRADE_USDT, MAX_POS=bot.MAX_POS, FEE_PCT=bot.FEE_PCT, SLIPPAGE_PCT=bot.SLIPPAGE_PCT,
                             MAX_TRADES_DAY=bot.MAX_TRADES_DAY, DAILY_LOSS_PCT=bot.DAILY_LOSS_PCT, MAX_HOLD_H=bot.MAX_HOLD_H,
                             NO_NEW_AFTER=bot.NO_NEW_AFTER, DAY_END=bot.DAY_END, MIN_VOL=bot.MIN_VOL),
                  variants=rows, best_on_learn=dict(tp=best["tp"], sl=best["sl"]), ideas=idea_results, btc_hold=ref,
                  seconds=round(time.time() - t0))
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "backtest.json"), "w") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)

    md = [f"# Kiểm thử bot trong ngày trên dữ liệu quá khứ", f"Tạo lúc {result['generated_vn']} (giờ VN) · {len(data)} mã · nến 15 phút · "
          f"{months[0]} → {months[-1]}", f"Giai đoạn HỌC {result['learn_period'][0]} → {result['learn_period'][1]} · "
          f"KIỂM TRA (chưa thấy) {result['test_period'][0]} → {result['test_period'][1]}", "",
          "| Chốt lời / Dừng lỗ | Toàn bộ | Giai đoạn học | Giai đoạn kiểm tra |", "|---|---|---|---|"]
    for r in rows:
        tag = " **(quy tắc cũ của bot)**" if r["current"] else (" **(tốt nhất giai đoạn học)**" if (r["tp"], r["sl"]) == (best["tp"], best["sl"]) else "")
        md.append(f"| +{r['tp']}% / −{r['sl']}%{tag} | {fmt(r['all'])} | {r['learn']['pnl']:+.2f} ({r['learn']['trades']} lệnh) | "
                  f"{r['test']['pnl']:+.2f} ({r['test']['trades']} lệnh, thắng {r['test']['win_rate']}%) |")
    md += ["", "## Quy tắc cũ của bot – theo tháng", "| Tháng | Lệnh | Thắng | Lời/lỗ |", "|---|---|---|---|"]
    md += [f"| {k} | {v['trades']} | {v['win_rate']}% | {v['pnl']:+.2f} |" for k, v in cur["by_month"].items()]
    md += ["", "## Quy tắc cũ của bot – theo mã (lỗ nhiều nhất trước)", "| Mã | Lệnh | Lời/lỗ |", "|---|---|---|"]
    md += [f"| {k} | {v['trades']} | {v['pnl']:+.2f} |" for k, v in cur["by_symbol"].items()]
    md += ideas.report_lines(idea_results, ref, fmt)
    with open(os.path.join(OUT, "REPORT.md"), "w") as f:
        f.write("\n".join(md) + "\n")
    print(f"Xong sau {result['seconds']} giây. Kết quả: {OUT}/REPORT.md")


if __name__ == "__main__":
    main()
