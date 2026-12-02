"""Kiểm chứng: 'mua mã giảm sâu, bán khi tăng' trên nhiều mã, khung ngày, 4 năm, có phí + trượt giá.
Quy tắc vào: đóng cửa <= (1 - dip%) so với đỉnh 30 ngày VÀ RSI14 <= rsi_max -> mua ở giá mở cửa ngày kế.
Quy tắc ra: chốt lời +tp%, dừng lỗ -sl% (hoặc không có dừng lỗ), hoặc hết số ngày giữ tối đa. Mỗi mã giữ tối đa 1 vị thế.
Tham số chọn trên đoạn CŨ (chung cho mọi mã), chỉ chấm điểm trên đoạn MỚI (walk-forward)."""
import os, itertools, warnings
import numpy as np, pandas as pd
warnings.filterwarnings("ignore")
FEE, SLIP = 0.001, 0.0005                 # phí 0,1% + trượt giá 0,05% mỗi chiều (mức spot)
SYMS = os.environ.get("SYMBOLS", "BTCUSDT,ETHUSDT,BNBUSDT,SOLUSDT,XRPUSDT,ADAUSDT,DOGEUSDT").split(",")
TRAIN, TEST = 540, 180

class Coin:
    def __init__(s, sym):
        raw = pd.read_csv(f"historical/{sym}_1h.csv"); raw["t"] = pd.to_datetime(raw.timestamp, unit="s")
        d = raw.set_index("t").resample("1D").agg({"open":"first","high":"max","low":"min","close":"last"}).dropna().reset_index()
        s.sym = sym; s.O, s.H, s.L, s.C = [d[k].values for k in ("open","high","low","close")]; s.t = d.t.values; s.N = len(d)
        c = pd.Series(s.C); dl = c.diff(); g = dl.clip(lower=0).rolling(14).mean(); l = (-dl.clip(upper=0)).rolling(14).mean()
        s.rsi = (100 - 100 / (1 + g / l.replace(0, np.nan))).fillna(50).values
        s.hi30 = pd.Series(s.H).rolling(30).max().values

def sim(D, p, a, b):
    dip, rsi_max, tp, sl, hold = p; tr = []; i = max(a, 30)
    while i < b - 1:
        if D.C[i] <= D.hi30[i] * (1 - dip / 100) and D.rsi[i] <= rsi_max:
            ep = D.O[i+1] * (1 + SLIP); tpp = ep * (1 + tp / 100); slp = ep * (1 - sl / 100) if sl else 0; j = i + 1; xp = None
            while j < b:
                if sl and D.L[j] <= slp: xp = slp; break
                if D.H[j] >= tpp: xp = tpp; break
                if j - (i + 1) >= hold: xp = D.C[j]; break
                j += 1
            if xp is None: j = b - 1; xp = D.C[j]
            tr.append(xp * (1 - SLIP) / ep - 1 - 2 * FEE); i = j + 1
        else: i += 1
    return tr

def stats(tr):
    if not tr: return dict(n=0, avg=0.0, wr=0, pf=0.0, comp=0.0, dd=0.0)
    p = np.array(tr); g = p[p > 0].sum(); l = -p[p < 0].sum(); eq = np.cumprod(1 + p)
    return dict(n=len(p), avg=round(p.mean() * 100, 2), wr=round((p > 0).mean() * 100), pf=round(g / l, 2) if l else 9.99,
                comp=round((eq[-1] - 1) * 100, 1), dd=round((1 - eq / np.maximum.accumulate(eq)).max() * 100, 1))

def grid():
    return [(d, r, tp, sl, h) for d in (10, 15, 20, 30) for r in (30, 35, 40) for tp in (8, 15, 25) for sl in (8, 15, None) for h in (15, 30, 60)]

if __name__ == "__main__":
    coins = [Coin(s) for s in SYMS if os.path.exists(f"historical/{s}_1h.csv")]
    for c in coins: print(f"{c.sym}: {c.N} ngày {str(c.t[0])[:10]} -> {str(c.t[-1])[:10]}  mua-giữ {(c.C[-1]/c.O[0]-1)*100:.0f}%")
    N = min(c.N for c in coins); G = grid(); a = 30; oos = {}; folds = []; fold_pf = []
    print("\n--- WALK-FORWARD (tham số chung cho mọi mã) ---")
    while a + TRAIN + TEST <= N:
        m, e = a + TRAIN, a + TRAIN + TEST; best = None
        for p in G:
            tr = [x for c in coins for x in sim(c, p, a, m)]; s = stats(tr)
            if s["n"] >= 40 and s["pf"] < 9 and (best is None or s["pf"] > best[1]["pf"]): best = (p, s)
        if best is None: a += TEST; continue
        tr_all = []; per = []
        for c in coins:
            t = sim(c, best[0], m, e); tr_all += t; oos.setdefault(c.sym, []).extend(t)
            per.append((stats(t)["comp"], (c.C[e-1] / c.O[m] - 1) * 100))
        s = stats(tr_all); fold_pf.append(s["pf"] >= 1.0)
        print(f"{str(coins[0].t[m])[:10]}..{str(coins[0].t[e-1])[:10]} train PF={best[1]['pf']} n={best[1]['n']} {best[0]} -> TEST n={s['n']} avg={s['avg']}%/lệnh PF={s['pf']} | trung bình mỗi mã: chiến lược {np.mean([x[0] for x in per]):.1f}% vs mua-giữ {np.mean([x[1] for x in per]):.1f}%")
        a += TEST
    allt = [x for v in oos.values() for x in v]; S = stats(allt)
    print("\n================ TỔNG KẾT (chỉ dữ liệu chưa thấy) ================")
    for sym, v in oos.items(): s = stats(v); print(f"{sym:9s} n={s['n']:3d} avg={s['avg']:6.2f}%/lệnh thắng={s['wr']}% PF={s['pf']} cộng dồn={s['comp']}% dd={s['dd']}%")
    print(f"TẤT CẢ    n={S['n']} avg={S['avg']}%/lệnh thắng={S['wr']}% PF={S['pf']} | lượt test có PF>=1: {sum(fold_pf)}/{len(fold_pf)}")
    print("\nSO SÁNH: không dừng lỗ (cố gắng giữ đến khi hồi) trên cùng tham số tốt nhất toàn kỳ:")
    for sl in (None, 8, 15):
        t = [x for c in coins for x in sim(c, (20, 35, 15, sl, 30), 30, N)]; s = stats(t); print(f"  dip20 RSI<=35 TP15 hold30 SL={sl}: n={s['n']} avg={s['avg']}% PF={s['pf']} dd={s['dd']}%")
    ok = S["n"] >= 100 and S["pf"] >= 1.3 and S["avg"] > 0 and sum(fold_pf) > len(fold_pf) / 2
    print("\nKẾT LUẬN:", "có dấu hiệu lợi thế, cần kiểm tra thêm bằng paper trading" if ok else "KHÔNG đạt tiêu chuẩn (>=100 lệnh, PF>=1.3, lãi trung bình>0, đa số lượt dương) -> không nên giao dịch tiền thật theo quy tắc này")
