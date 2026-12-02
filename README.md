# Binance AI Trading Backend

Máy chủ FastAPI (chạy trên Render) gồm: xem giá/lịch sử, phân tích kỹ thuật, các bài backtest, và một bot BTC khung ngày trên Binance Spot (**mặc định TESTNET – tiền giả**).

> "AI" ở đây là bộ quy tắc chỉ báo kỹ thuật (EMA, RSI, ATR, VWAP) trong `ai_analyzer.py`, không phải mô hình học máy.

## Cấu trúc thư mục

```
main.py                 Ứng dụng FastAPI: /, /health, /price, /history, /ai/analyze + gắn các router
ai_analyzer.py          Chấm điểm thị trường bằng chỉ báo kỹ thuật
core/market_data.py     Lấy nến từ Kraken và đọc CSV trong historical/

backtest/               Các engine/diagnostic backtest + endpoint /backtest*
  routes.py             Toàn bộ endpoint backtest
  engine.py             Engine chính (run_backtest)
  v12.py, diagnostic*.py, filtered_v15.py, parity_v15.py   Các phiên bản thử nghiệm

binance_bot.py          Bot EMA5/EMA30 + dừng lỗ 3 ATR (testnet/live)
bot_routes.py           Endpoint /bot/* (cần header X-Bot-Token)
bot_panel.py, panel.html        Bảng điều khiển /bot/panel
bot_watch.py            Theo dõi danh mục, quét thị trường
paper_trader.py         Paper trading (lệnh giả) – chạy hằng ngày bằng GitHub Actions
send_email.py           Gửi email báo cáo

history_page.py, history.html               Trang /history
binance_market_page.py, binance_market.html Trang /binance-market
terminal_page.py, terminal.html             Trang /terminal – bảng theo dõi thị trường
lightweight-charts.js                       Thư viện biểu đồ TradingView Lightweight Charts v4.2.3 (Apache-2.0)

research/               Script nghiên cứu chạy tay hoặc bằng GitHub Actions
  download_history.py, download_binance_vision.py   Tải dữ liệu lịch sử
  walk_forward.py, walk_forward_multi.py, unified_backtest.py, dip_backtest.py

archive/                Code cũ không còn được dùng (giữ lại để tham khảo)
historical/             Dữ liệu nến 1 giờ (CSV)
bot_trading/, paper_trading/, reports/      Trạng thái & báo cáo do GitHub Actions ghi lại
```

## Chạy trên máy

```bash
pip install -r requirements.txt
uvicorn main:app --reload
# mở http://127.0.0.1:8000/docs
```

Các script nghiên cứu chạy từ **thư mục gốc** của dự án, ví dụ: `python research/walk_forward.py`.

## Trang theo dõi thị trường `/terminal`

Mở `https://<tên-app>.onrender.com/terminal` (có thể thêm mã và khung thời gian: `/terminal#ETHUSDT/4h`).

- Danh sách toàn bộ cặp `/USDT` (bỏ stablecoin, token đòn bẩy), giá và % 24h cập nhật trực tiếp; tab ★ Yêu thích, Top tăng, Top giảm, KL lớn; tìm mã (phím `/`); sắp xếp theo cột.
- Biểu đồ nến 1m → 1 tháng, kiểu Nến / Heikin Ashi / Đường / Vùng; kéo về trái để tải thêm lịch sử.
- Chỉ báo: MA20, EMA50, EMA200, Bollinger (20,2), Khối lượng, RSI 14 hoặc MACD (12,26,9) ở khung dưới.
- Sổ lệnh (độ sâu, chênh lệch, tỷ lệ mua/bán) và giao dịch gần nhất theo thời gian thực.
- Dữ liệu lấy thẳng từ API công khai của Binance trên trình duyệt người xem (không dùng khóa API). Dự phòng: `data-api.binance.vision` nếu `api.binance.com` bị chặn; nếu WebSocket hỏng thì tự làm mới mỗi 5 giây.
- Mã yêu thích và tùy chọn được lưu trong trình duyệt.

## Biến môi trường (đặt trên Render)

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `BINANCE_ENV` | `testnet` | `testnet` hoặc `live` |
| `CONFIRM_LIVE` | – | Phải là `YES_I_ACCEPT_LOSS` thì mới chạy `live` |
| `AUTO_TRADING` | – | Trên `live`, phải là `1` thì bot mới tự giao dịch |
| `MANUAL_TRADING` | – | Trên `live`, phải là `1` thì mới đặt lệnh tay từ bảng điều khiển |
| `BINANCE_API_KEY`, `BINANCE_API_SECRET` | – | Khóa giao dịch |
| `READ_API_KEY`, `READ_API_SECRET` | – | Khóa chỉ-đọc để xem danh mục thật (tùy chọn) |
| `BOT_TOKEN` | – | Mật khẩu cho mọi endpoint `/bot/*` ghi/đặt lệnh |
| `BOT_ENABLED` | `1` | `0` = không mở lệnh mới |
| `MAX_USDT` | `50` | Số tiền tối đa mỗi lệnh |
| `SYMBOL` | `BTCUSDT` | Cặp giao dịch của bot |
| `WATCHLIST`, `DIP_FROM_HIGH`, `TAKE_PROFIT`, `CUT_LOSS`, `MIN_VOLUME_USDT`, `DUST_USD` | xem `bot_watch.py` | Thiết lập theo dõi/quét thị trường |

GitHub Secrets dùng trong `.github/workflows/`: `BOT_URL`, `BOT_TOKEN`, `EMAIL_USER`, `EMAIL_APP_PASSWORD`, `EMAIL_TO`.

## Lịch chạy tự động (GitHub Actions)

- `paper-trading.yml` – 07:10 giờ VN mỗi ngày: paper trading, gửi email.
- `binance-bot.yml` – 07:20 giờ VN mỗi ngày: gọi `/bot/run` trên Render, lưu `bot_trading/state.json`, gửi email.
- `download-history-multi.yml` – mỗi 6 giờ: cập nhật `historical/`.
- Các workflow còn lại (`walk-forward`, `multi-year-test`, `dip-test`, `bot-selftest`, `download-history`) chạy tay.

## Vấn đề đã biết

Ba endpoint sau đã lỗi từ trước (giữ nguyên, chưa sửa):

- `/backtest-all` – `run_multi_backtest()` không nhận tham số `candles`.
- `/backtest-diagnostic-v14/{symbol}` – truyền danh sách nến trong khi hàm cần kết quả engine.
- `/backtest-filtered-v15/{symbol}` – `run_filtered_diagnostic_v15()` không nhận tham số `mode`.

Ngoài ra `historical/ETHUSD_60.csv` và `SOLUSD_60.csv` chỉ có ~720 nến nên backtest ETH/SOL với `candles` ≥ 1440 sẽ báo thiếu dữ liệu.
