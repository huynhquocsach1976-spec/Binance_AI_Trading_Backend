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


# ======================= THỊ TRƯỜNG THẬT + DANH MỤC =======================
import time, datetime as _dt
STABLE = {"USDT","USDC","FDUSD","TUSD","BUSD","DAI","USDP","USDD","PYUSD","EUR","TRY","BRL","GBP","AUD","UST","XUSD","USD1","AEUR"}
LEV = ("UP", "DOWN", "BULL", "BEAR")
MIN_VOL = float(os.environ.get("MIN_VOLUME_USDT", "10000000"))     # chỉ liệt kê mã có khối lượng 24h >= 10 triệu USDT (loại mã rác)
DUST = float(os.environ.get("DUST_USD", "1"))
_cache = {}
_slow = {}   # cache cho dữ liệu chậm đổi: giá vốn, RSI/xu hướng (10 phút)
def _memo(key, ttl, fn):
    v = _slow.get(key)
    if v and v[0] > time.time() - ttl: return v[1]
    r = fn(); _slow[key] = (time.time(), r); return r

# ----- Tên đầy đủ của coin (CoinGecko, có bảng dự phòng khi không tải được) -----
_STATIC_NAMES = dict(BTC="Bitcoin", ETH="Ethereum", BNB="BNB", SOL="Solana", XRP="XRP", ADA="Cardano", DOGE="Dogecoin", AVAX="Avalanche", TRX="TRON", DOT="Polkadot",
 LINK="Chainlink", MATIC="Polygon", POL="Polygon Ecosystem Token", LTC="Litecoin", BCH="Bitcoin Cash", SHIB="Shiba Inu", UNI="Uniswap", ATOM="Cosmos", XLM="Stellar", ETC="Ethereum Classic",
 FIL="Filecoin", NEAR="NEAR Protocol", APT="Aptos", ARB="Arbitrum", OP="Optimism", INJ="Injective", SUI="Sui", TON="Toncoin", PEPE="Pepe", WIF="dogwifhat", BONK="Bonk", FET="Fetch.ai",
 RENDER="Render", RNDR="Render", AAVE="Aave", MKR="Maker", ALGO="Algorand", VET="VeChain", ICP="Internet Computer", HBAR="Hedera", SAND="The Sandbox", MANA="Decentraland",
 AXS="Axie Infinity", GRT="The Graph", EOS="EOS", XTZ="Tezos", THETA="Theta Network", FTM="Fantom", S="Sonic", CRV="Curve DAO", LDO="Lido DAO", SNX="Synthetix", COMP="Compound",
 SUSHI="SushiSwap", CAKE="PancakeSwap", GALA="Gala", ENJ="Enjin Coin", CHZ="Chiliz", KAVA="Kava", ZEC="Zcash", DASH="Dash", IOTA="IOTA", NEO="Neo", QTUM="Qtum", ZIL="Zilliqa",
 ENS="Ethereum Name Service", DYDX="dYdX", IMX="Immutable", STX="Stacks", TIA="Celestia", SEI="Sei", JUP="Jupiter", PYTH="Pyth Network", WLD="Worldcoin", ORDI="ORDI", FLOKI="FLOKI",
 ENA="Ethena", TAO="Bittensor", RUNE="THORChain", GMT="GMT (STEPN)", APE="ApeCoin", LUNC="Terra Luna Classic", LUNA="Terra", TRB="Tellor", WOO="WOO", AR="Arweave", KSM="Kusama",
 EGLD="MultiversX", FLOW="Flow", MINA="Mina", CELO="Celo", BAT="Basic Attention Token", ZRX="0x Protocol", YFI="yearn.finance", BAL="Balancer", LRC="Loopring", ANKR="Ankr",
 OM="MANTRA", PENDLE="Pendle", JTO="Jito", W="Wormhole", STRK="Starknet", ONDO="Ondo", NOT="Notcoin", TURBO="Turbo", NEIRO="Neiro", PNUT="Peanut the Squirrel", HYPE="Hyperliquid",
 TRUMP="Official Trump", VIRTUAL="Virtuals Protocol", AEVO="Aevo", ETHFI="Ether.fi", EIGEN="EigenLayer", PEOPLE="ConstitutionDAO", GLM="Golem", CFX="Conflux", ROSE="Oasis Network", ONE="Harmony")
_names = {"t": 0, "d": {}}

def coin_name(asset):
    if time.time() - _names["t"] > 86400 and time.time() - _names.get("fail", 0) > 600:
        try:
            import urllib.request, json as _j
            d = {}
            for page in (1, 2):
                u = f"https://api.coingecko.com/api/v3/coins/markets?vs_currency=usd&order=market_cap_desc&per_page=250&page={page}"
                with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=8) as r:
                    for c in _j.load(r): d.setdefault(c["symbol"].upper(), c["name"])
            _names.update(t=time.time(), d=d)
        except Exception: _names["fail"] = time.time()
    return _STATIC_NAMES.get(asset) or _names["d"].get(asset) or ""

def _read_client():
    """Danh mục THẬT: dùng khóa CHỈ-ĐỌC (READ_API_KEY/READ_API_SECRET) gọi api.binance.com. Không có thì dùng khóa đang dùng (testnet)."""
    k, sec = os.environ.get("READ_API_KEY", "").strip(), os.environ.get("READ_API_SECRET", "").strip()
    if k and sec: return bb.Binance(k, sec, base="https://api.binance.com"), "THẬT (khóa chỉ-đọc)"
    return bb.Binance(os.environ["BINANCE_API_KEY"].strip(), os.environ["BINANCE_API_SECRET"].strip()), ("THẬT (khóa giao dịch)" if bb.ENV == "live" else "TESTNET (chưa cài READ_API_KEY)")

def market(cli=None, rcli=None, source=None, ttl=30, top=10, min_vol=None):
    top = max(5, min(int(top), 100)); mv = MIN_VOL if min_vol is None else float(min_vol); key = (top, mv)
    if not cli and _cache.get("k") == key and _cache.get("t", 0) > time.time() - ttl: return _cache["d"]
    if rcli is None: rcli, source = _read_client()
    cli = cli or rcli
    allt = rcli.all_tickers(); tk = {}
    for t in allt:
        sy = t["symbol"]
        if not sy.endswith("USDT"): continue
        base = sy[:-4]
        if base in STABLE: continue
        tk[sy] = t
    # --- danh mục đã mua
    held = {}
    for b in _memo("bal", 15, rcli.balances):
        q = float(b["free"]) + float(b["locked"])
        if q > 0: held[b["asset"]] = q
    cash = held.get("USDT", 0.0); hold_rows = []
    for asset, q in held.items():
        if asset in STABLE: continue
        sym = asset + "USDT"; t = tk.get(sym)
        if not t: continue
        px = float(t["lastPrice"]); val = q * px
        if val < DUST: continue
        hold_rows.append((val, asset, sym, q, px, t))
    hold_rows.sort(reverse=True); H = []
    for val, asset, sym, q, px, t in hold_rows[:10]:
        cost = pnl = None
        try: cost = _memo(("cost", sym), 600, lambda: avg_cost(rcli.my_trades(sym)))
        except Exception: pass
        if cost: pnl = (px / cost - 1) * 100
        rsi = trend = None
        try:
            rsi, trend = _memo(("rsi", sym), 600, lambda: (lambda c: (rsi14(c), "TĂNG" if ema(list(c), 5) > ema(list(c), 30) else "GIẢM"))(cli.daily(sym, 60).close.values))
        except Exception: pass
        ch24 = float(t["priceChangePercent"]); tips = []
        if pnl is not None and pnl >= TAKE_PROFIT: tips.append(dict(kind="sell", text=f"Đang lãi {pnl:+.1f}% (>= {TAKE_PROFIT:.0f}%): có thể cân nhắc chốt lời một phần"))
        elif rsi is not None and rsi >= 70 and (pnl is None or pnl > 0): tips.append(dict(kind="sell", text=f"RSI {rsi:.0f} (quá mua): có thể cân nhắc chốt lời"))
        if pnl is not None and pnl <= -CUT_LOSS: tips.append(dict(kind="warn", text=f"Đang lỗ {pnl:.1f}% (<= -{CUT_LOSS:.0f}%): xem lại kế hoạch/cắt lỗ"))
        if ch24 <= -10: tips.append(dict(kind="dip", text=f"Hôm nay giảm {ch24:.1f}%: nếu muốn trung bình giá, chỉ nên khi xu hướng không còn GIẢM" if trend == "GIẢM" else f"Hôm nay giảm {ch24:.1f}%"))
        H.append(dict(asset=asset, name=coin_name(asset), symbol=sym, qty=q, price=px, value=val, cost=cost, pnl=pnl, ch24=ch24, rsi=rsi, trend=trend, tips=tips))
    heldset = {h["asset"] for h in H}
    liq = [t for t in tk.values() if float(t["quoteVolume"]) >= mv]
    def row(t): 
        sy = t["symbol"]; return dict(symbol=sy, asset=sy[:-4], name=coin_name(sy[:-4]), price=float(t["lastPrice"]), ch24=float(t["priceChangePercent"]), vol=float(t["quoteVolume"]), held=sy[:-4] in heldset)
    srt = sorted(liq, key=lambda t: float(t["priceChangePercent"]))
    d = dict(updated=_dt.datetime.utcnow().strftime("%H:%M:%S UTC"), portfolio_source=source, trade_env=bb.ENV, min_vol=mv, top=top, n_market=len(liq),
             cash_usdt=cash, holdings_value=sum(h["value"] for h in H), holdings=H,
             losers=[row(t) for t in srt[:top]], gainers=[row(t) for t in srt[::-1][:top]])
    _cache.update(t=time.time(), d=d, k=key)
    return d


def portfolio(cli=None, rcli=None, source=None, ttl=30):
    """Danh mục đã mua - gọi sàn RẤT NHẸ (số dư + bảng giá + 24h của vài mã đang giữ). Bảng tăng/giảm mạnh do trình duyệt tự lấy."""
    if rcli is None:
        if _cache.get("pk") and _cache["pk"][0] > time.time() - ttl: return _cache["pk"][1]
        rcli, source = _read_client()
    cli = cli or rcli
    held = {}
    for b in _memo("bal", 15, rcli.balances):
        q = float(b["free"]) + float(b["locked"])
        if q > 0: held[b["asset"]] = q
    cash = held.get("USDT", 0.0)
    cands = [a for a in held if a not in STABLE]
    prices = {p["symbol"]: float(p["price"]) for p in rcli.all_prices()} if cands else {}
    rows = sorted([(held[a] * prices[a + "USDT"], a) for a in cands if a + "USDT" in prices and held[a] * prices[a + "USDT"] >= DUST], reverse=True)[:10]
    ch = {}
    if rows:
        for t in rcli.ticker24([a + "USDT" for _, a in rows]): ch[t["symbol"]] = float(t["priceChangePercent"])
    H = []
    for val, asset in rows:
        sym = asset + "USDT"; px = prices[sym]; q = held[asset]; cost = pnl = None
        try: cost = _memo(("cost", sym), 600, lambda: avg_cost(rcli.my_trades(sym)))
        except Exception: pass
        if cost: pnl = (px / cost - 1) * 100
        rsi = trend = None
        try: rsi, trend = _memo(("rsi", sym), 600, lambda: (lambda c: (rsi14(c), "TĂNG" if ema(list(c), 5) > ema(list(c), 30) else "GIẢM"))(cli.daily(sym, 60).close.values))
        except Exception: pass
        c24 = ch.get(sym, 0.0); tips = []
        if pnl is not None and pnl >= TAKE_PROFIT: tips.append(dict(kind="sell", text=f"Đang lãi {pnl:+.1f}% (>= {TAKE_PROFIT:.0f}%): có thể cân nhắc chốt lời một phần"))
        elif rsi is not None and rsi >= 70 and (pnl is None or pnl > 0): tips.append(dict(kind="sell", text=f"RSI {rsi:.0f} (quá mua): có thể cân nhắc chốt lời"))
        if pnl is not None and pnl <= -CUT_LOSS: tips.append(dict(kind="warn", text=f"Đang lỗ {pnl:.1f}% (<= -{CUT_LOSS:.0f}%): xem lại kế hoạch/cắt lỗ"))
        if c24 <= -10: tips.append(dict(kind="dip", text=f"Hôm nay giảm {c24:.1f}%" + (": chỉ nên mua thêm khi xu hướng không còn GIẢM" if trend == "GIẢM" else "")))
        H.append(dict(asset=asset, name=coin_name(asset), symbol=sym, qty=q, price=px, value=val, cost=cost, pnl=pnl, ch24=c24, rsi=rsi, trend=trend, tips=tips))
    d = dict(updated=_dt.datetime.utcnow().strftime("%H:%M:%S UTC"), portfolio_source=source, trade_env=bb.ENV, cash_usdt=cash, holdings_value=sum(h["value"] for h in H), holdings=H)
    _cache["pk"] = (time.time(), d); return d
