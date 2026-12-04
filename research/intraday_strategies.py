"""Thử các Ý TƯỞNG giao dịch trong ngày khác trên cùng dữ liệu với research/intraday_backtest.py.

Mọi ý tưởng dùng CHUNG cách tính với bot: phí FEE_PCT mỗi chiều, trượt giá SLIPPAGE_PCT, tối đa MAX_POS mã,
MAX_TRADES_DAY lệnh/ngày, dừng mua khi lỗ DAILY_LOSS_PCT% vốn/ngày, không mở lệnh sau NO_NEW_AFTER,
bán hết sau DAY_END (giờ VN) – trừ khi biến thể ghi rõ "giữ qua đêm".
Tín hiệu ở nến i chỉ dùng dữ liệu tới hết nến i; giá mua = giá đóng nến i (+ trượt giá).
Với mỗi ý tưởng: thử vài bộ thông số, chọn bộ tốt nhất trên giai đoạn HỌC, rồi báo kết quả ở giai đoạn KIỂM TRA.
"""
import math

import intraday_bot as bot

TF = bot.TF_MS
BIG_COINS = {"BTCUSDT", "ETHUSDT", "BNBUSDT", "SOLUSDT", "XRPUSDT", "DOGEUSDT", "ADAUSDT", "LINKUSDT"}


# ------------------------------------------------------------------ chỉ báo trên toàn chuỗi (chỉ dùng quá khứ)
def ema_full(v, n):
    k, e, out = 2 / (n + 1), v[0], []
    for x in v:
        e = x * k + e * (1 - k)
        out.append(e)
    return out


def rsi_full(v, n=14):
    out = [None] * len(v)
    if len(v) <= n:
        return out
    g = sum(max(v[i] - v[i - 1], 0) for i in range(1, n + 1)) / n
    l = sum(max(v[i - 1] - v[i], 0) for i in range(1, n + 1)) / n
    out[n] = 100 if l == 0 else 100 - 100 / (1 + g / l)
    for i in range(n + 1, len(v)):
        d = v[i] - v[i - 1]
        g = (g * (n - 1) + max(d, 0)) / n
        l = (l * (n - 1) + max(-d, 0)) / n
        out[i] = 100 if l == 0 else 100 - 100 / (1 + g / l)
    return out


def rolling(v, n, fn):
    """fn trên cửa sổ n phần tử KẾT THÚC Ở i (gồm i)."""
    return [fn(v[i - n + 1:i + 1]) if i >= n - 1 else None for i in range(len(v))]


def prepare(rows):
    o = [r[1] for r in rows]; h = [r[2] for r in rows]; l = [r[3] for r in rows]; c = [r[4] for r in rows]; qv = [r[5] for r in rows]
    n = len(c)
    sma20 = rolling(c, 20, lambda w: sum(w) / 20)
    sd20 = [None] * n
    for i in range(19, n):
        m = sma20[i]
        sd20[i] = math.sqrt(sum((x - m) ** 2 for x in c[i - 19:i + 1]) / 20)
    hh96 = [None] * n                     # đỉnh 24h TRƯỚC nến i (không gồm nến i)
    qv96 = [None] * n                     # khối lượng TB 24h trước nến i
    qsum = [None] * n                     # khối lượng 24h gồm nến i (lọc thanh khoản như bot)
    for i in range(96, n):
        hh96[i] = max(h[i - 96:i])
        qv96[i] = sum(qv[i - 96:i]) / 96
        qsum[i] = sum(qv[i - 95:i + 1])
    return dict(t=[r[0] for r in rows], o=o, h=h, l=l, c=c, qv=qv, ema200=ema_full(c, 200), ema800=ema_full(c, 800),
                rsi=rsi_full(c), sma20=sma20, sd20=sd20, hh96=hh96, qv96=qv96, qsum=qsum)


# ------------------------------------------------------------------ các ý tưởng (tín hiệu mua)
def sig_trend(P, i, p):
    """Xu hướng nhiều ngày đang tăng + giá vừa điều chỉnh (RSI thấp)."""
    if i < 900 or P["rsi"][i] is None:
        return False
    return P["c"][i] > P["ema800"][i] and P["ema200"][i] > P["ema800"][i] and P["rsi"][i] < p["rsi"]


def sig_meanrev(P, i, p):
    """Giảm quá sâu: thủng dải Bollinger dưới (k độ lệch chuẩn) + RSI rất thấp, nhưng không phải sập >15%/24h."""
    if i < 100 or P["sd20"][i] is None or P["rsi"][i] is None:
        return False
    lower = P["sma20"][i] - p["k"] * P["sd20"][i]
    return P["c"][i] < lower and P["rsi"][i] < 25 and P["c"][i] / P["c"][i - 96] - 1 > -0.15


def sig_breakout(sym, P, i, p):
    """Chỉ coin lớn: đóng cửa vượt đỉnh 24h trước đó, khối lượng nến > 2 lần trung bình, trên EMA200."""
    if sym not in BIG_COINS or i < 300 or P["hh96"][i] is None:
        return False
    return P["c"][i] > P["hh96"][i] and P["qv"][i] > 2 * P["qv96"][i] and P["c"][i] > P["ema200"][i]


IDEAS = [
    dict(key="trend", name="Theo xu hướng lớn, mua nhịp chỉnh", sig=lambda s, P, i, p: sig_trend(P, i, p),
         grid=[dict(rsi=r, tp=tp, sl=sl, hold=8, overnight=False) for r in (30, 35) for tp, sl in ((1.5, 1.5), (2.0, 1.5), (3.0, 2.0))]
              + [dict(rsi=30, tp=3.0, sl=2.0, hold=24, overnight=True)]),
    dict(key="meanrev", name="Giảm quá sâu, chờ hồi về trung bình", sig=lambda s, P, i, p: sig_meanrev(P, i, p),
         grid=[dict(k=k, tp=None, sl=sl, hold=8, overnight=False) for k in (2.0, 2.5) for sl in (1.5, 2.5, 4.0)]),
    dict(key="breakout", name="Phá đỉnh 24h, chỉ 8 coin lớn", sig=lambda s, P, i, p: sig_breakout(s, P, i, p),
         grid=[dict(tp=tp, sl=sl, hold=8, overnight=False) for tp, sl in ((2.0, 1.0), (3.0, 1.5), (4.0, 2.0))]
              + [dict(tp=4.0, sl=2.0, hold=24, overnight=True)]),
]


# ------------------------------------------------------------------ mô phỏng chung
def simulate(prep, idea, p, t_from=None, t_to=None):
    fee, slip = bot.FEE_PCT / 100, bot.SLIPPAGE_PCT / 100
    idx = {s: {t: i for i, t in enumerate(P["t"])} for s, P in prep.items()}
    times = sorted({t for P in prep.values() for t in P["t"]})
    times = [t for t in times if (t_from is None or t >= t_from) and (t_to is None or t < t_to)]
    cash, pos, trades = bot.CAPITAL, [], []
    day = {"date": None, "trades": 0, "pnl": 0.0, "done": set()}

    def close(x, px, reason, t):
        nonlocal cash
        out = x["qty"] * px * (1 - fee)
        pnl = out - x["usdt"]
        cash += out
        day["pnl"] += pnl
        trades.append(dict(symbol=x["s"], open=x["t"], close=t, pnl=pnl, pnl_pct=pnl / x["usdt"] * 100, reason=reason))

    for t_open in times:
        now = t_open + TF + 60_000
        d = bot.vn(now); date = d.strftime("%Y-%m-%d"); mins = d.hour * 60 + d.minute
        if day["date"] != date:
            day = {"date": date, "trades": 0, "pnl": 0.0, "done": set()}
        keep = []
        for x in pos:
            P = prep[x["s"]]; i = idx[x["s"]].get(t_open)
            if i is not None and i > x["i"]:
                if P["l"][i] <= x["sl"]:
                    close(x, x["sl"] * (1 - slip), "DỪNG LỖ", t_open + TF); continue
                if x["tp"] and P["h"][i] >= x["tp"]:
                    close(x, x["tp"], "CHỐT LỜI", t_open + TF); continue
                if p.get("tp") is None and P["sma20"][i] and P["c"][i] >= P["sma20"][i]:
                    close(x, P["c"][i] * (1 - slip), "VỀ TRUNG BÌNH", t_open + TF); continue
                x["last"] = P["c"][i]
            end_day = (not p["overnight"]) and mins >= bot.hm_to_min(bot.DAY_END)
            if end_day or (now - x["t"]) / 3600000 >= p["hold"]:
                close(x, x.get("last", x["entry"]) * (1 - slip), "CUỐI NGÀY" if end_day else "HẾT GIỜ", now); continue
            keep.append(x)
        pos = keep
        if (mins >= bot.hm_to_min(bot.NO_NEW_AFTER) or day["pnl"] <= -bot.CAPITAL * bot.DAILY_LOSS_PCT / 100
                or day["trades"] >= bot.MAX_TRADES_DAY or len(pos) >= bot.MAX_POS or cash < bot.TRADE_USDT):
            continue
        held = {x["s"] for x in pos} | day["done"]
        cands = []
        for s, P in prep.items():
            i = idx[s].get(t_open)
            if i is None or s in held or P["qsum"][i] is None or P["qsum"][i] < bot.MIN_VOL:
                continue
            if idea["sig"](s, P, i, p):
                cands.append((P["qsum"][i], s, i))
        for _, s, i in sorted(cands, reverse=True):
            if len(pos) >= bot.MAX_POS or day["trades"] >= bot.MAX_TRADES_DAY or cash < bot.TRADE_USDT:
                break
            e = prep[s]["c"][i] * (1 + slip)
            pos.append(dict(s=s, i=i, t=now, entry=e, qty=bot.TRADE_USDT * (1 - fee) / e, usdt=bot.TRADE_USDT,
                            tp=e * (1 + p["tp"] / 100) if p.get("tp") else None, sl=e * (1 - p["sl"] / 100)))
            cash -= bot.TRADE_USDT
            day["trades"] += 1
            day["done"].add(s)
    return trades


def label(idea, p):
    parts = []
    if "rsi" in p: parts.append(f"RSI<{p['rsi']}")
    if "k" in p: parts.append(f"Bollinger {p['k']}σ")
    parts.append(f"chốt +{p['tp']}%" if p.get("tp") else "bán khi về trung bình")
    parts.append(f"dừng −{p['sl']}%")
    parts.append(f"giữ ≤{p['hold']}h" + (" qua đêm" if p["overnight"] else ""))
    return ", ".join(parts)


def run_ideas(data, split, stats, by_month):
    prep = {s: prepare(rows) for s, rows in data.items()}
    results = []
    for idea in IDEAS:
        tried = []
        for p in idea["grid"]:
            tr = simulate(prep, idea, p)
            tried.append(dict(params=label(idea, p), all=stats(tr), learn=stats([t for t in tr if t["open"] < split]),
                              test=stats([t for t in tr if t["open"] >= split]), by_month=by_month(tr)))
            print(f"  [{idea['key']}] {tried[-1]['params']}: {tried[-1]['all']['trades']} lệnh, {tried[-1]['all']['pnl']:+.2f} USDT")
        best = max(tried, key=lambda r: r["learn"]["pnl"] if r["learn"]["trades"] >= 20 else -1e9)
        results.append(dict(key=idea["key"], name=idea["name"], best=best, tried=tried))
    # Tham chiếu: mua BTC rồi giữ (100 USDT, trừ phí 2 chiều)
    ref = None
    if "BTCUSDT" in data:
        rows = data["BTCUSDT"]
        def hold(a, b):
            ra = [r for r in rows if a <= r[0] < b]
            return round((ra[-1][4] / ra[0][1] * (1 - bot.FEE_PCT / 100) ** 2 - 1) * bot.TRADE_USDT, 2) if ra else None
        ref = dict(all=hold(rows[0][0], rows[-1][0] + 1), learn=hold(rows[0][0], split), test=hold(split, rows[-1][0] + 1))
    return results, ref


def report_lines(results, ref, fmt):
    md = ["", "## Ý tưởng mới (cùng phí, cùng giới hạn an toàn)",
          "Mỗi ý tưởng: chọn bộ thông số tốt nhất ở giai đoạn HỌC → xem kết quả ở giai đoạn KIỂM TRA (chưa thấy).", "",
          "| Ý tưởng | Bộ thông số chọn được | Giai đoạn học | Giai đoạn kiểm tra | Toàn bộ |", "|---|---|---|---|---|"]
    for r in results:
        b = r["best"]
        few = " ⚠️ quá ít lệnh – chưa đủ tin cậy" if b["test"]["trades"] < 30 else ""
        md.append(f"| {r['name']} | {b['params']} | {b['learn']['pnl']:+.2f} ({b['learn']['trades']} lệnh) | "
                  f"**{b['test']['pnl']:+.2f}** ({b['test']['trades']} lệnh, thắng {b['test']['win_rate']}%){few} | {fmt(b['all'])} |")
    if ref:
        md.append(f"| *Tham chiếu: mua 100 USDT BTC rồi giữ* | – | {ref['learn']:+.2f} | {ref['test']:+.2f} | {ref['all']:+.2f} |")
    for r in results:
        md += ["", f"### {r['name']} – mọi bộ thông số đã thử", "| Thông số | Học | Kiểm tra | Toàn bộ |", "|---|---|---|---|"]
        md += [f"| {x['params']} | {x['learn']['pnl']:+.2f} ({x['learn']['trades']}) | {x['test']['pnl']:+.2f} ({x['test']['trades']}) | "
               f"{x['all']['pnl']:+.2f} ({x['all']['trades']} lệnh, thắng {x['all']['win_rate']}%) |" for x in r["tried"]]
    return md
