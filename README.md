# Delta Exchange India — Trading Bot
## Strategy: Bearish Engulfing + EMA9 Breakdown

### Entry Conditions (ALL must be true)
1. Previous candle is GREEN
2. Current candle is RED  
3. Red candle close < Green candle LOW
4. Red candle close < EMA 9
5. Red candle body >= 65% of total range

### Trade Settings
- Symbol    : BTCUSD (Perpetual)
- Side      : SHORT (Sell)
- Lot size  : 1 contract
- Leverage  : 50x
- Timeframe : 15 minutes
- Max trades: 3 at a time
- SL        : Red candle HIGH
- TP        : Close - (High - Close) of red candle

---

## Railway Setup — Step by Step

### Step 1: Add files to GitHub
Push these files to your GitHub repo:
- trading_bot.py
- Procfile
- requirements.txt

### Step 2: Set Environment Variables in Railway
Go to Railway → Your Project → Variables → Add these:

| Variable            | Value                        |
|---------------------|------------------------------|
| DELTA_API_KEY       | your_delta_api_key           |
| DELTA_API_SECRET    | your_delta_api_secret        |
| TELEGRAM_BOT_TOKEN  | your_telegram_bot_token      |
| TELEGRAM_CHAT_ID    | your_telegram_chat_id        |

### Step 3: Deploy
Railway will auto-deploy when you push to GitHub.
The bot runs as a background worker (not a web server).

---

## How to Get Telegram Bot Token & Chat ID

### Bot Token:
1. Open Telegram → search @BotFather
2. Send /newbot
3. Follow steps → copy the TOKEN given

### Chat ID:
1. Start your bot (send it any message)
2. Open browser: https://api.telegram.org/bot<YOUR_TOKEN>/getUpdates
3. Find "chat" → "id" in the response — that is your CHAT_ID

---

## Monitoring
- Railway logs: Railway dashboard → Deployments → Logs
- Telegram: You get a message on every trade and error
- Bot sends startup message when it begins

---

## Important Notes
- Bot checks at every 15min candle close automatically
- With 350 INR (~$4.2) and 50x leverage, margin per trade is very tight
- BTCUSD minimum margin may require more funds for some moves
- If order fails due to insufficient_margin → deposit more funds
