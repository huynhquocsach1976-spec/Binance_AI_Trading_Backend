"""BOT BTC khung ngày trên Binance SPOT: mua khi EMA5 cắt lên EMA30, thoát khi cắt xuống hoặc chạm dừng lỗ 3 ATR.
AN TOÀN MẶC ĐỊNH:
  - Mặc định chạy trên TESTNET (tiền giả). Muốn tiền thật phải đặt BINANCE_ENV=live VÀ CONFIRM_LIVE=YES_I_ACCEPT_LOSS.
  - Chỉ spot, không đòn bẩy, không rút tiền. Mỗi lệnh tối đa MAX_USDT (mặc định 50 USDT).
  - Rủi ro 1% vốn/lệnh. Dừng lỗ được đặt NGAY trên sàn sau khi mua.
  - Công tắc tắt: BOT_ENABLED=0 -> không mở lệnh mới (vẫn quản lý lệnh đang có).
Khóa API chỉ lấy từ biến môi trường BINANCE_API_KEY / BINANCE_API_SECRET (GitHub Secrets), KHÔNG ghi vào code.
"""
import os, re, json, hmac, hashlib, time, urllib.request, urllib.parse, urllib.error
from decimal import Decimal, ROUND_DOWN
import pandas as pd
from paper_trader import indicators, fetch_daily, STOP_ATR, RISK

SYMBOL = os.environ.get("SYMBOL", "BTCUSDT"); BASE_ASSET, QUOTE = "BTC", "USDT"
ENV = os.environ.get("BINANCE_ENV", "testnet").strip().lower()
MAX_USDT = float(os.environ.get("MAX_USDT", "50"))
BOT_ENABLED = os.environ.get("BOT_ENABLED", "1") != "0"
DATA_BASE = "https://data-api.binance.vision"      # dữ liệu thị trường công khai (không cần khóa)
ORDER_BASE = {"testnet": "https://testnet.binance.vision", "live": "https://api.binance.com"}
DIR = "bot_trading"; STATE = f"{DIR}/state_{ENV}.json"

# Binance giới hạn số lần gọi RIÊNG cho từng máy chủ (dữ liệu / testnet / tài khoản thật).
# Ghi thời điểm hết chặn theo từng máy chủ: một máy chủ bị chặn không khóa luôn các máy chủ khác (vd. đặt lệnh testnet).
BAN_UNTIL = {}    # base URL -> thời điểm hết chặn (giây)
_HOST_NAME = {DATA_BASE: "dữ liệu thị trường", ORDER_BASE["testnet"]: "testnet (đặt lệnh)", ORDER_BASE["live"]: "tài khoản thật"}
class BinanceBan(RuntimeError):
    def __init__(self, until, base=""):
        self.until, self.base = until, base
        super().__init__("Binance đang tạm chặn IP của máy chủ ở phần %s đến %s (giờ Việt Nam) vì gọi quá nhiều. Hãy đợi, không bấm làm mới liên tục."
                         % (_HOST_NAME.get(base, base), time.strftime("%H:%M:%S %d/%m", time.gmtime(until + 7 * 3600))))
def _set_ban(e, body, base):
    m = re.search(r"banned until (\d+)", body)
    until = int(m.group(1)) / 1000 if m else time.time() + float(e.headers.get("Retry-After", 60) or 60)
    BAN_UNTIL[base] = max(BAN_UNTIL.get(base, 0), until); raise BinanceBan(BAN_UNTIL[base], base)

class Binance:
    def __init__(s, key="", secret="", symbol=None, base=None): s.key, s.secret, s.symbol, s.base = key, secret, symbol or SYMBOL, base or ORDER_BASE[ENV]
    def _req(s, base, method, path, params=None, signed=False):
        if time.time() < BAN_UNTIL.get(base, 0): raise BinanceBan(BAN_UNTIL[base], base)
        p = dict(params or {})
        if signed:
            p["timestamp"] = int(time.time() * 1000); p["recvWindow"] = 10000
            q = urllib.parse.urlencode(p); q += "&signature=" + hmac.new(s.secret.encode(), q.encode(), hashlib.sha256).hexdigest()
        else: q = urllib.parse.urlencode(p)
        req = urllib.request.Request(base + path + ("?" + q if q else ""), method=method, headers={"X-MBX-APIKEY": s.key, "User-Agent": "Mozilla/5.0"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r: return json.load(r)
        except urllib.error.HTTPError as e:
            body = e.read().decode()[:400]
            if e.code in (418, 429): _set_ban(e, body, base)
            raise RuntimeError(f"Binance {e.code} tại {base}{path}: {body[:300]}")
    # --- dữ liệu công khai
    def klines(s, limit=400):
        df = fetch_daily()                                              # Kraken XBTUSD 1d (giống paper trading)
        today = time.strftime("%Y-%m-%d", time.gmtime())
        return df[df.date < today].reset_index(drop=True)               # chỉ nến đã đóng
    def price(s): return float(s._req(s.base, "GET", "/api/v3/ticker/price", dict(symbol=s.symbol))["price"])   # giá của chính sàn đặt lệnh
    # --- tài khoản + lệnh (testnet hoặc live)
    def filters(s):
        info = s._req(s.base, "GET", "/api/v3/exchangeInfo", dict(symbol=s.symbol))["symbols"][0]["filters"]
        return {f["filterType"]: f for f in info}
    def free(s, asset):
        for b in s._req(s.base, "GET", "/api/v3/account", signed=True)["balances"]:
            if b["asset"] == asset: return float(b["free"])
        return 0.0
    def market_buy(s, quote_usdt): return s._req(s.base, "POST", "/api/v3/order", dict(symbol=s.symbol, side="BUY", type="MARKET", quoteOrderQty=f"{quote_usdt:.2f}", newOrderRespType="FULL"), True)
    def market_sell(s, qty): return s._req(s.base, "POST", "/api/v3/order", dict(symbol=s.symbol, side="SELL", type="MARKET", quantity=qty, newOrderRespType="FULL"), True)
    def stop_order(s, qty, stop, limit): return s._req(s.base, "POST", "/api/v3/order", dict(symbol=s.symbol, side="SELL", type="STOP_LOSS_LIMIT", timeInForce="GTC", quantity=qty, stopPrice=stop, price=limit), True)
    def get_order(s, oid): return s._req(s.base, "GET", "/api/v3/order", dict(symbol=s.symbol, orderId=oid), True)
    def open_orders(s): return s._req(s.base, "GET", "/api/v3/openOrders", dict(symbol=s.symbol), True)
    def recent_orders(s, limit=15): return s._req(s.base, "GET", "/api/v3/allOrders", dict(symbol=s.symbol, limit=limit), True)
    def limit_order(s, side, qty, price): return s._req(s.base, "POST", "/api/v3/order", dict(symbol=s.symbol, side=side, type="LIMIT", timeInForce="GTC", quantity=qty, price=price), True)
    def cancel_all(s): return s._req(s.base, "DELETE", "/api/v3/openOrders", dict(symbol=s.symbol), True)
    def cancel(s, oid): return s._req(s.base, "DELETE", "/api/v3/order", dict(symbol=s.symbol, orderId=oid), True)
    # --- nhiều mã (theo dõi)
    def for_symbol(s, sym): return Binance(s.key, s.secret, sym, s.base)
    def all_prices(s): return s._req(DATA_BASE, "GET", "/api/v3/ticker/price")
    def all_tickers(s): return s._req(DATA_BASE, "GET", "/api/v3/ticker/24hr")
    def daily(s, sym, limit=60):
        k = s._req(DATA_BASE, "GET", "/api/v3/klines", dict(symbol=sym, interval="1d", limit=limit))
        df = pd.DataFrame(k).iloc[:, :6]; df.columns = ["t", "open", "high", "low", "close", "v"]
        for c in ["open", "high", "low", "close"]: df[c] = df[c].astype(float)
        return df
    def ticker24(s, syms): return s._req(DATA_BASE, "GET", "/api/v3/ticker/24hr", dict(symbols=json.dumps(syms, separators=(",", ":"))))
    def balances(s): return s._req(s.base, "GET", "/api/v3/account", signed=True)["balances"]
    def my_trades(s, sym): return s._req(s.base, "GET", "/api/v3/myTrades", dict(symbol=sym, limit=500), True)

def floor_to(x, step):
    st = Decimal(str(step)); return format((Decimal(str(x)) / st).to_integral_value(rounding=ROUND_DOWN) * st, "f")
def clamp_stop(flt, px, stop, limit, tick):
    """Sàn chỉ nhận lệnh bán có giá >= (giá TB x hệ số ask-down). Nếu dừng lỗ nằm quá xa thì kéo lại trong giới hạn."""
    f = flt.get("PERCENT_PRICE_BY_SIDE") or flt.get("PERCENT_PRICE") or {}
    mult = float(f.get("askMultiplierDown", f.get("multiplierDown", 0)) or 0)
    lo = px * mult * 1.02
    if lo and limit < lo:
        limit = lo; stop = max(stop, limit / 0.995)
        return float(floor_to(stop, tick)), float(floor_to(limit, tick)), True
    return stop, limit, False

def avg_fill(o):
    q = sum(float(f["qty"]) for f in o["fills"]); c = sum(float(f["price"]) * float(f["qty"]) for f in o["fills"])
    fee_base = sum(float(f["commission"]) for f in o["fills"] if f["commissionAsset"] == BASE_ASSET)
    return c / q, q - fee_base
def log(row):
    os.makedirs(DIR, exist_ok=True); new = not os.path.exists(f"{DIR}/log.csv")
    with open(f"{DIR}/log.csv", "a") as f:
        if new: f.write("time_utc,env,event,detail\n")
        f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S', time.gmtime())},{ENV},{row[0]},{row[1]}\n")

def step(cli, state, events):
    d = indicators(cli.klines()); last, prev = d.iloc[-1], d.iloc[-2]
    if state.get("last_date") == last.date:
        events_note = f"Ngày {last.date} đã xử lý rồi -> bỏ qua (chống chạy trùng)."; print(events_note); return state, d
    flt = cli.filters(); step_sz = flt["LOT_SIZE"]["stepSize"]; tick = flt["PRICE_FILTER"]["tickSize"]
    min_notional = float(flt.get("NOTIONAL", flt.get("MIN_NOTIONAL", {})).get("minNotional", 10))
    # 1) vị thế đang có: dừng lỗ đã khớp trên sàn chưa?
    if state["pos"] and state.get("stop_id"):
        o = cli.get_order(state["stop_id"])
        if o["status"] == "FILLED":
            xp = float(o["cummulativeQuoteQty"]) / float(o["executedQty"])
            pnl = (xp / state["entry"] - 1) * 100
            events.append(f"[{last.date}] DỪNG LỖ ĐÃ KHỚP trên sàn: bán giá {xp:,.0f} ({pnl:+.2f}%)"); log(("STOP_FILLED", f"{xp:.2f} {pnl:+.2f}%"))
            state.update(pos=0, qty=0, stop_id=None)
        elif o["status"] in ("CANCELED", "EXPIRED", "REJECTED"):
            events.append(f"[{last.date}] CẢNH BÁO: lệnh dừng lỗ trạng thái {o['status']} -> vị thế KHÔNG có dừng lỗ, hãy kiểm tra tay!"); log(("STOP_LOST", o["status"]))
    # 2) thoát theo tín hiệu
    if state["pos"] and last.ef < last.es:
        try: cli.cancel(state["stop_id"])
        except Exception as e: print("hủy dừng lỗ:", e)
        qty = floor_to(min(state["qty"], cli.free(BASE_ASSET)), step_sz)
        if float(qty) <= 0:   # đã bán/hủy bằng tay trước đó -> đồng bộ lại, không báo lỗi
            events.append(f"[{last.date}] Tín hiệu BÁN nhưng ví không còn BTC (có thể bạn đã bán tay) -> bot ghi nhận hết vị thế."); log(("SYNC", "không còn BTC"))
            state.update(pos=0, qty=0, stop_id=None); state["last_date"] = last.date; return state, d
        o = cli.market_sell(qty); q = sum(float(f["qty"]) for f in o["fills"]); xp = sum(float(f["price"]) * float(f["qty"]) for f in o["fills"]) / q
        pnl = (xp / state["entry"] - 1) * 100
        events.append(f"[{last.date}] ĐÃ BÁN theo tín hiệu (EMA cắt xuống): giá {xp:,.0f} ({pnl:+.2f}%)"); log(("SELL", f"{xp:.2f} {pnl:+.2f}%"))
        state.update(pos=0, qty=0, stop_id=None)
    # 3) vào lệnh theo tín hiệu
    elif not state["pos"] and last.ef > last.es and prev.ef <= prev.es:
        if not BOT_ENABLED: events.append(f"[{last.date}] Có tín hiệu MUA nhưng BOT_ENABLED=0 -> không mua."); log(("SKIP", "bot tắt"))
        elif ENV == "live" and cli.free(BASE_ASSET) * cli.price() > 20:
            events.append(f"[{last.date}] Có tín hiệu MUA nhưng ví đã có BTC (>20 USDT) mà bot không ghi vị thế -> KHÔNG mua thêm, hãy kiểm tra tay."); log(("SKIP", "ví có sẵn BTC"))
        else:
            px = cli.price(); stop = px - STOP_ATR * float(last.atr)
            frac = min(1.0, RISK / ((px - stop) / px)); usdt = cli.free(QUOTE)
            quote = min(usdt * frac, MAX_USDT, usdt * 0.99)
            if quote < min_notional: events.append(f"[{last.date}] Tín hiệu MUA nhưng số tiền {quote:.2f} USDT < tối thiểu {min_notional} -> bỏ qua."); log(("SKIP", "quá nhỏ"))
            else:
                o = cli.market_buy(quote); ep, qty_net = avg_fill(o); qty = floor_to(qty_net, step_sz)
                stop = float(floor_to(ep - STOP_ATR * float(last.atr), tick)); limit = float(floor_to(stop * 0.995, tick))
                stop, limit, moved = clamp_stop(flt, ep, stop, limit, tick)
                if moved: log(("STOP_ADJUSTED", f"dừng lỗ kéo gần lại {stop:.2f} do giới hạn giá của sàn"))
                try:
                    so = cli.stop_order(qty, floor_to(stop, tick), floor_to(limit, tick))
                    state.update(pos=1, qty=float(qty), entry=ep, stop=stop, stop_id=so["orderId"], entry_date=last.date)
                    events.append(f"[{last.date}] ĐÃ MUA {qty} BTC giá {ep:,.0f} ({quote:.2f} USDT) | dừng lỗ trên sàn tại {stop:,.0f}"); log(("BUY", f"{ep:.2f} qty={qty} stop={stop:.2f}"))
                except Exception as e:
                    cli.market_sell(qty)   # không đặt được dừng lỗ -> không giữ vị thế trần
                    events.append(f"[{last.date}] Mua xong nhưng KHÔNG đặt được dừng lỗ ({e}) -> đã BÁN LẠI ngay để an toàn."); log(("ABORT", str(e)[:100]))
    state["last_date"] = last.date
    return state, d

def selftest(cli=None):
    """Kiểm tra toàn bộ đường đặt lệnh BẰNG TIỀN GIẢ: đọc số dư -> mua nhỏ -> đặt dừng lỗ xa -> hủy -> bán lại. CHỈ chạy trên testnet."""
    if ENV != "testnet": raise RuntimeError("selftest chỉ chạy khi BINANCE_ENV=testnet (không bao giờ chạy trên tiền thật).")
    if cli is None:
        key, sec = os.environ.get("BINANCE_API_KEY", "").strip(), os.environ.get("BINANCE_API_SECRET", "").strip()
        if not key or not sec: raise RuntimeError("Thiếu BINANCE_API_KEY / BINANCE_API_SECRET trên Render.")
        cli = Binance(key, sec)
    rep = []; qty = None
    try:
        flt = cli.filters(); step_sz = flt["LOT_SIZE"]["stepSize"]; tick = flt["PRICE_FILTER"]["tickSize"]
        min_notional = float(flt.get("NOTIONAL", flt.get("MIN_NOTIONAL", {})).get("minNotional", 10))
        usdt, btc = cli.free(QUOTE), cli.free(BASE_ASSET); rep.append(f"1. Khóa API hợp lệ. Số dư testnet: {usdt:,.2f} USDT, {btc:.6f} BTC")
        px = cli.price(); quote = max(15.0, min_notional * 1.5)
        if usdt < quote: raise RuntimeError(f"Số dư USDT testnet ({usdt:.2f}) không đủ để thử ({quote:.2f}).")
        pf = {k: v for k, v in (flt.get("PERCENT_PRICE_BY_SIDE") or flt.get("PERCENT_PRICE") or {}).items() if "ultiplier" in k}
        rep.append(f"2. [selftest v3] Giá BTC trên testnet: {px:,.2f}. Bước lot={step_sz}, tick={tick}, tối thiểu={min_notional} USDT | giới hạn giá của sàn: {pf}")
        o = cli.market_buy(quote); ep, qty_net = avg_fill(o); qty = floor_to(qty_net, step_sz)
        rep.append(f"3. MUA thử {quote:.2f} USDT: khớp giá {ep:,.2f}, nhận {qty} BTC")
        so = None; tried = []
        for fac in (0.90, 0.95, 0.98, 0.995):          # thử từ xa đến gần, ghi lại mức nào sàn chấp nhận
            stop0 = float(floor_to(px * fac, tick)); limit0 = float(floor_to(stop0 * 0.995, tick))
            stop_f, limit_f, _ = clamp_stop(flt, px, stop0, limit0, tick); stop = floor_to(stop_f, tick); limit = floor_to(limit_f, tick)
            try:
                so = cli.stop_order(qty, stop, limit); break
            except Exception as e:
                tried.append(f"   - thử {fac*100:.1f}% giá (stop {stop}, limit {limit}): bị từ chối ({str(e)[-90:]})")
        rep.extend(tried)
        if so is None: raise RuntimeError("Sàn từ chối mọi mức dừng lỗ đã thử.")
        st = cli.get_order(so["orderId"])["status"]
        rep.append(f"4. Đặt DỪNG LỖ thử OK (stop {stop}, limit {limit} = {float(limit)/px*100:.1f}% giá): trạng thái {st}")
        cli.cancel(so["orderId"]); rep.append("5. Hủy lệnh dừng lỗ: OK")
        sold = floor_to(min(float(qty), cli.free(BASE_ASSET)), step_sz)
        o2 = cli.market_sell(sold); q = sum(float(f["qty"]) for f in o2["fills"]); xp = sum(float(f["price"]) * float(f["qty"]) for f in o2["fills"]) / q
        rep.append(f"6. BÁN lại {sold} BTC: khớp giá {xp:,.2f}"); qty = None
        rep.append(f"7. Số dư cuối: {cli.free(QUOTE):,.2f} USDT, {cli.free(BASE_ASSET):.6f} BTC")
        rep.append("KẾT LUẬN: ĐƯỜNG ĐẶT LỆNH HOẠT ĐỘNG TỐT (mua, dừng lỗ, hủy, bán).")
    except Exception as e:
        if qty is not None:
            try: cli.market_sell(qty); rep.append("(đã bán lại BTC thử để dọn dẹp)")
            except Exception as e2: rep.append(f"(không bán lại được: {e2})")
        rep.append(f"LỖI: {e}"); raise RuntimeError("\n".join(rep))
    return rep

def run(state=None, cli=None):
    """Chạy 1 lần, KHÔNG đọc/ghi file. Trả về (state mới, danh sách sự kiện, nội dung tóm tắt)."""
    if ENV not in ORDER_BASE: raise RuntimeError("BINANCE_ENV phải là testnet hoặc live")
    if ENV == "live" and os.environ.get("AUTO_TRADING") != "1":     # tiền thật: tự động mặc định TẮT, chỉ giao dịch tay
        return (state or dict(pos=0, qty=0, entry=0, stop=0, stop_id=None, last_date="")), [], "# Bot tự động: TẮT (tiền thật chỉ giao dịch tay)\nĐể bật tự động cần AUTO_TRADING=1 trên Render.\n"
    if ENV == "live" and os.environ.get("CONFIRM_LIVE") != "YES_I_ACCEPT_LOSS":
        raise RuntimeError("DỪNG: chạy tiền thật cần CONFIRM_LIVE=YES_I_ACCEPT_LOSS. Mặc định dùng testnet.")
    if cli is None:
        key, sec = os.environ.get("BINANCE_API_KEY", "").strip(), os.environ.get("BINANCE_API_SECRET", "").strip()
        if not key or not sec: raise RuntimeError("Thiếu BINANCE_API_KEY / BINANCE_API_SECRET.")
        cli = Binance(key, sec)
    state = state or dict(pos=0, qty=0, entry=0, stop=0, stop_id=None, last_date="")
    events = []
    state, d = step(cli, state, events)
    last = d.iloc[-1]
    mode = "TIỀN THẬT" if ENV == "live" else "tiền giả"
    if state["pos"]: vt = "ĐANG GIỮ %s BTC, vào %.0f, dừng lỗ %.0f" % (state["qty"], state["entry"], state["stop"])
    else: vt = "KHÔNG CÓ (tiền mặt)"
    bot = "BẬT" if BOT_ENABLED else "TẮT (không mở lệnh mới)"
    txt = "# Bot Binance (%s - %s)\nNgày dữ liệu: %s | giá %.0f | EMA5=%.0f EMA30=%.0f\n- Vị thế: %s\n- Bot: %s | tối đa %.0f USDT/lệnh\n" % (ENV.upper(), mode, last.date, last.close, last.ef, last.es, vt, bot, MAX_USDT)
    return state, events, txt

def main():   # chạy kiểu cũ (đọc/ghi file) - chỉ dùng khi chạy trực tiếp trên máy ở khu vực Binance cho phép
    os.makedirs(DIR, exist_ok=True)
    state = json.load(open(STATE)) if os.path.exists(STATE) else None
    try: state, events, txt = run(state)
    except RuntimeError as e: raise SystemExit(str(e))
    json.dump(state, open(STATE, "w"), indent=1)
    open(f"{DIR}/SUMMARY.md", "w").write(txt); print(txt)
    open("notify.txt", "w").write("\n".join(events)); print("\n".join(events) or "Không có sự kiện mới.")

if __name__ == "__main__": main()
