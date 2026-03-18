"""
Delta Exchange India — Trading Bot v1.0
========================================
Strategy: Bearish Engulfing + EMA9 Breakdown
- Previous candle: Green
- Current candle: Red
- Red candle close < Green candle low
- Red candle close < EMA 9
- Candle body >= 65% of total range
- Max 3 trades at a time
- TP: (High - Close) of red candle, projected downward from close
- SL: Red candle HIGH
- 1 contract per trade | 50x leverage | 15min timeframe
"""

import hashlib
import hmac
import time
import json
import logging
import os
import urllib.request
import urllib.error
import urllib.parse
from datetime import datetime

# ============================================================
# 🔧 CONFIGURATION — Set in Railway Environment Variables
# ============================================================

DELTA_API_KEY    = os.environ.get("DELTA_API_KEY", "")
DELTA_API_SECRET = os.environ.get("DELTA_API_SECRET", "")
DELTA_BASE_URL   = "https://api.india.delta.exchange"

TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID   = os.environ.get("TELEGRAM_CHAT_ID", "")

SYMBOL           = "BTCUSD"
ORDER_SIZE       = 1           # 1 contract per trade
LEVERAGE         = 50          # 50x margin
MAX_TRADES       = 3           # Max 3 open trades at once
CANDLE_TF        = "15"        # 15 minute candles
MIN_BODY_PCT     = 65.0        # Minimum candle body %
CHECK_INTERVAL   = 60          # Check every 60 seconds

# ============================================================
# Logging
# ============================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
)
log = logging.getLogger(__name__)

# ============================================================
# Delta Exchange API
# ============================================================

def generate_signature(secret, method, path, query, body, timestamp):
    message = method + timestamp + path + query + body
    return hmac.new(
        secret.encode("utf-8"),
        message.encode("utf-8"),
        hashlib.sha256
    ).hexdigest()

def delta_request(method, endpoint, params=None, body=None):
    path         = endpoint
    query_string = ("?" + urllib.parse.urlencode(params)) if params else ""
    body_string  = json.dumps(body, separators=(",", ":")) if body else ""
    timestamp    = str(int(time.time()))
    signature    = generate_signature(
        DELTA_API_SECRET, method.upper(), path, query_string, body_string, timestamp
    )
    url     = DELTA_BASE_URL + path + query_string
    headers = {
        "api-key"      : DELTA_API_KEY,
        "timestamp"    : timestamp,
        "signature"    : signature,
        "Content-Type" : "application/json",
        "Accept"       : "application/json",
        "User-Agent"   : "delta-bot/1.0",
    }
    req = urllib.request.Request(
        url,
        data=body_string.encode("utf-8") if body_string else None,
        headers=headers,
        method=method.upper(),
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8")), resp.status, None
    except urllib.error.HTTPError as e:
        return None, e.code, e.read().decode("utf-8")
    except urllib.error.URLError as e:
        return None, 0, str(e.reason)

# ============================================================
# Market Data
# ============================================================

def get_product_id():
    data, status, err = delta_request(
        "GET", "/v2/products",
        params={"contract_types": "perpetual_futures"}
    )
    if err or not data:
        log.error(f"Failed to fetch products: {err}")
        return None
    products = data.get("result", [])
    match = next((p for p in products if p.get("symbol") == SYMBOL), None)
    if match:
        log.info(f"Product ID for {SYMBOL}: {match.get('id')}")
        return match.get("id")
    log.error(f"Symbol {SYMBOL} not found")
    return None

def get_candles(product_id):
    """Fetch last 20 candles of 15min timeframe."""
    end_time   = int(time.time())
    start_time = end_time - (20 * 15 * 60)  # 20 candles back

    data, status, err = delta_request(
        "GET", "/v2/history/candles",
        params={
            "symbol"    : SYMBOL,
            "resolution": CANDLE_TF,
            "start"     : start_time,
            "end"       : end_time,
        }
    )
    if err or not data:
        log.error(f"Failed to fetch candles: {err}")
        return []

    candles = data.get("result", [])
    # Each candle: {time, open, high, low, close, volume}
    # Sort by time ascending
    candles.sort(key=lambda x: x.get("time", 0))
    return candles

def calculate_ema(candles, period=9):
    """Calculate EMA for given period using close prices."""
    if len(candles) < period:
        return None

    closes     = [float(c["close"]) for c in candles]
    multiplier = 2 / (period + 1)

    # Start EMA with SMA of first `period` candles
    ema = sum(closes[:period]) / period

    for price in closes[period:]:
        ema = (price - ema) * multiplier + ema

    return round(ema, 2)

# ============================================================
# Strategy Logic
# ============================================================

def check_strategy(candles):
    """
    Returns signal dict if all conditions met, else None.

    Conditions:
    1. Previous candle is GREEN (close > open)
    2. Current candle is RED (close < open)
    3. Red candle close < Green candle LOW
    4. Red candle close < EMA 9
    5. Red candle body >= 65% of total range
    """
    if len(candles) < 11:
        log.warning("Not enough candles for analysis")
        return None

    prev   = candles[-2]   # Previous candle (green)
    curr   = candles[-1]   # Current candle (red)

    prev_open  = float(prev["open"])
    prev_close = float(prev["close"])
    prev_low   = float(prev["low"])

    curr_open  = float(curr["open"])
    curr_close = float(curr["close"])
    curr_high  = float(curr["high"])
    curr_low   = float(curr["low"])

    # ── Condition 1: Previous candle GREEN
    is_prev_green = prev_close > prev_open
    log.info(f"C1 Previous GREEN : {is_prev_green} | open={prev_open} close={prev_close}")

    # ── Condition 2: Current candle RED
    is_curr_red = curr_close < curr_open
    log.info(f"C2 Current RED    : {is_curr_red} | open={curr_open} close={curr_close}")

    # ── Condition 3: Red close < Green low
    close_below_prev_low = curr_close < prev_low
    log.info(f"C3 Close < Prev Low : {close_below_prev_low} | close={curr_close} prev_low={prev_low}")

    # ── Condition 4: Red close < EMA9
    ema9 = calculate_ema(candles[:-1], period=9)   # EMA from candles before current
    if ema9 is None:
        log.warning("Could not calculate EMA9")
        return None
    close_below_ema = curr_close < ema9
    log.info(f"C4 Close < EMA9   : {close_below_ema} | close={curr_close} ema9={ema9}")

    # ── Condition 5: Body >= 65% of total range
    body      = abs(curr_open - curr_close)
    candle_range = curr_high - curr_low
    body_pct  = (body / candle_range * 100) if candle_range > 0 else 0
    strong_body = body_pct >= MIN_BODY_PCT
    log.info(f"C5 Body %         : {body_pct:.1f}% (min {MIN_BODY_PCT}%) : {strong_body}")

    # ── All conditions must be True
    if not all([is_prev_green, is_curr_red, close_below_prev_low, close_below_ema, strong_body]):
        log.info("❌ Signal conditions NOT met — no trade")
        return None

    # ── Calculate TP and SL
    # SL = Red candle HIGH
    sl_price = curr_high

    # TP = distance from Close to High of red candle, projected downward
    # i.e. TP = Close - (High - Close)
    candle_tp_range = curr_high - curr_close
    tp_price        = curr_close - candle_tp_range

    risk   = round(sl_price - curr_close, 2)
    reward = round(curr_close - tp_price, 2)
    rr     = round(reward / risk, 2) if risk > 0 else 0

    log.info(f"✅ SIGNAL FOUND!")
    log.info(f"   Entry : {curr_close}")
    log.info(f"   SL    : {sl_price}  (+{risk} pts risk)")
    log.info(f"   TP    : {tp_price}  ({reward} pts reward)")
    log.info(f"   R:R   : 1:{rr}")
    log.info(f"   EMA9  : {ema9}")
    log.info(f"   Body  : {body_pct:.1f}%")

    return {
        "side"      : "sell",       # SHORT trade
        "entry"     : curr_close,
        "sl"        : sl_price,
        "tp"        : tp_price,
        "ema9"      : ema9,
        "body_pct"  : round(body_pct, 1),
        "rr"        : rr,
        "candle_time": curr.get("time"),
    }

# ============================================================
# Order Management
# ============================================================

def get_open_trades_count():
    """Count current open positions for BTCUSD."""
    data, status, err = delta_request("GET", "/v2/orders", params={"state": "open"})
    if err or not data:
        log.error(f"Could not fetch open orders: {err}")
        return 0
    orders = data.get("result", [])
    btc_orders = [o for o in orders if o.get("product_symbol") == SYMBOL]
    return len(btc_orders)

def set_leverage(product_id):
    """Set leverage to 50x."""
    data, status, err = delta_request(
        "POST", "/v2/products/leverage",
        body={"product_id": product_id, "leverage": LEVERAGE}
    )
    if data and data.get("success"):
        log.info(f"Leverage set to {LEVERAGE}x")
    else:
        log.warning(f"Could not set leverage: {err} — set manually on dashboard")

def place_order(product_id, signal):
    """Place market SELL order with bracket TP/SL."""

    # Main market order
    order_body = {
        "product_id"        : product_id,
        "size"              : ORDER_SIZE,
        "side"              : signal["side"],
        "order_type"        : "market_order",
        "bracket_stop_loss_price"        : str(round(signal["sl"], 1)),
        "bracket_take_profit_price"      : str(round(signal["tp"], 1)),
        "bracket_stop_loss_limit_price"  : str(round(signal["sl"] + 10, 1)),   # small buffer
        "bracket_take_profit_limit_price": str(round(signal["tp"] - 10, 1)),   # small buffer
    }

    log.info(f"Placing order: {json.dumps(order_body, indent=2)}")
    data, status, err = delta_request("POST", "/v2/orders", body=order_body)

    if err:
        try:
            err_data   = json.loads(err)
            error_code = err_data.get("error", {}).get("code", "unknown")
            log.error(f"Order failed (HTTP {status}): {error_code}")
            return None, error_code
        except Exception:
            log.error(f"Order failed (HTTP {status}): {err}")
            return None, err

    if data and data.get("success"):
        order = data.get("result", {})
        log.info(f"✅ Order placed! ID={order.get('id')}")
        return order, None

    return None, str(data)

# ============================================================
# Telegram
# ============================================================

def send_telegram(message):
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        log.warning("Telegram not configured")
        return
    url  = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    body = json.dumps({
        "chat_id"   : TELEGRAM_CHAT_ID,
        "text"      : message,
        "parse_mode": "HTML",
    }).encode("utf-8")
    req = urllib.request.Request(
        url, data=body,
        headers={"Content-Type": "application/json"},
        method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=10):
            log.info("Telegram sent")
    except Exception as e:
        log.error(f"Telegram error: {e}")

def notify_trade(signal, order):
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    msg = (
        f"<b>🔴 SHORT TRADE OPENED</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"📌 Symbol  : <b>{SYMBOL}</b>\n"
        f"📉 Side    : <b>SELL (Short)</b>\n"
        f"💵 Entry   : <b>${signal['entry']}</b>\n"
        f"🛑 SL      : <b>${round(signal['sl'], 1)}</b>\n"
        f"🎯 TP      : <b>${round(signal['tp'], 1)}</b>\n"
        f"📊 R:R     : <b>1:{signal['rr']}</b>\n"
        f"📐 EMA9    : <b>{signal['ema9']}</b>\n"
        f"🕯 Body    : <b>{signal['body_pct']}%</b>\n"
        f"📦 Size    : <b>{ORDER_SIZE} contract</b>\n"
        f"⚡ Leverage: <b>{LEVERAGE}x</b>\n"
        f"🆔 Order ID: <code>{order.get('id')}</code>\n"
        f"🕐 Time    : {now}"
    )
    send_telegram(msg)

def notify_error(signal, error):
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    msg = (
        f"<b>❌ Order FAILED</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"Symbol : {SYMBOL}\n"
        f"Entry  : ${signal['entry']}\n"
        f"Error  : <code>{error}</code>\n"
        f"🕐 Time: {now}"
    )
    send_telegram(msg)

def notify_skipped(reason):
    log.info(f"Trade skipped: {reason}")

# ============================================================
# Candle Close Detection
# ============================================================

def seconds_to_next_candle():
    """Seconds remaining until next 15min candle closes."""
    now     = int(time.time())
    candle_seconds = 15 * 60
    elapsed = now % candle_seconds
    return candle_seconds - elapsed

def wait_for_candle_close():
    """Sleep until just after the next 15min candle closes."""
    wait = seconds_to_next_candle()
    log.info(f"Next candle closes in {wait}s — waiting...")
    time.sleep(wait + 3)   # +3 sec buffer for candle data to arrive

# ============================================================
# Main Bot Loop
# ============================================================

def main():
    log.info("=" * 55)
    log.info("  DELTA EXCHANGE BOT — Bearish Engulfing + EMA9")
    log.info("=" * 55)
    log.info(f"Symbol     : {SYMBOL}")
    log.info(f"Timeframe  : {CANDLE_TF} min")
    log.info(f"Max trades : {MAX_TRADES}")
    log.info(f"Lot size   : {ORDER_SIZE}")
    log.info(f"Leverage   : {LEVERAGE}x")
    log.info(f"Min body   : {MIN_BODY_PCT}%")

    # Check config
    if not DELTA_API_KEY or not DELTA_API_SECRET:
        log.error("DELTA_API_KEY and DELTA_API_SECRET must be set in Railway environment variables!")
        return

    # Auth check
    data, status, err = delta_request("GET", "/v2/profile")
    if not (data and data.get("success")):
        log.error(f"Authentication failed (HTTP {status}): {err}")
        return
    email = data["result"].get("email", "N/A")
    log.info(f"✅ Authenticated: {email}")

    # Get product ID
    product_id = get_product_id()
    if not product_id:
        log.error("Cannot find BTCUSD — exiting")
        return

    # Set leverage
    set_leverage(product_id)

    # Startup Telegram
    send_telegram(
        f"<b>🤖 Trading Bot Started!</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"📌 Symbol   : {SYMBOL}\n"
        f"⏱ Timeframe : {CANDLE_TF} min\n"
        f"📦 Lot size  : {ORDER_SIZE} contract\n"
        f"⚡ Leverage  : {LEVERAGE}x\n"
        f"🔢 Max trades: {MAX_TRADES}\n"
        f"📐 Strategy  : Bearish Engulfing + EMA9\n"
        f"✅ Running 24/7 on Railway"
    )

    log.info("Bot is LIVE — scanning every 15min candle close...")

    # ── Main loop
    while True:
        try:
            # Wait for next 15min candle to close
            wait_for_candle_close()

            now = datetime.now().strftime("%H:%M:%S")
            log.info(f"── Candle closed at {now} — running strategy check ──")

            # Check open trades count
            open_count = get_open_trades_count()
            log.info(f"Open trades: {open_count}/{MAX_TRADES}")

            if open_count >= MAX_TRADES:
                notify_skipped(f"Max trades reached ({MAX_TRADES}) — skipping")
                continue

            # Fetch candles
            candles = get_candles(product_id)
            if not candles:
                log.warning("No candles returned — retrying next cycle")
                continue

            log.info(f"Fetched {len(candles)} candles")

            # Run strategy
            signal = check_strategy(candles)

            if not signal:
                log.info("No signal this candle")
                continue

            # Place order
            order, error = place_order(product_id, signal)

            if order:
                notify_trade(signal, order)
                log.info(f"✅ Trade placed successfully — Order ID: {order.get('id')}")
            else:
                notify_error(signal, error)
                log.error(f"❌ Trade failed: {error}")

        except KeyboardInterrupt:
            log.info("Bot stopped by user")
            send_telegram("⚠️ <b>Bot stopped manually</b>")
            break
        except Exception as e:
            log.error(f"Unexpected error: {e}")
            send_telegram(f"⚠️ <b>Bot Error</b>\n<code>{str(e)}</code>")
            time.sleep(30)   # Wait 30s then continue


if __name__ == "__main__":
    main()
