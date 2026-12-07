# app/webhook.py
from fastapi import FastAPI, Request, HTTPException
import uvicorn
import os
import requests
import logging
from app.broker import broker  # We will create this next

app = FastAPI()
logger = logging.getLogger("uvicorn")

def send_telegram(msg):
    token = os.getenv("TELEGRAM_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")
    if token and chat_id:
        requests.post(f"https://api.telegram.org/bot{token}/sendMessage", json={"chat_id": chat_id, "text": msg})

@app.post("/webhook")
async def receive_webhook(request: Request):
    try:
        data = await request.json()
        logger.info(f"Received signal: {data}")

        # Extract data from Pine Script JSON
        side = data.get("action")      # "BUY" or "SELL"
        symbol = data.get("symbol")    # "XAUUSD"
        entry = float(data.get("entry"))
        sl = float(data.get("sl"))
        tp = float(data.get("tp"))
        rr = data.get("rr")
        level = data.get("level")

        # 1. Send Telegram Alert
        msg = f"⚡ SNEAKY {side} {symbol}\nLevel: {level}\nEntry: {entry}\nSL: {sl}\nTP: {tp}\nRR: {rr}"
        send_telegram(msg)

        # 2. Execute on MT5
        # Calculate lot size based on 0.5% risk of $10,000 balance
        lot_size = broker.calc_lot_size(10000, 0.5, entry, sl, symbol)
        
        # Place the order
        result = broker.place_order(symbol, side, lot_size, sl, tp)
        
        if result:
            send_telegram(f"✅ Trade Executed: {side} {symbol} | Lots: {lot_size}")
            return {"status": "success", "message": "Trade executed"}
        else:
            send_telegram("❌ Trade Failed. Check MT5 connection.")
            return {"status": "error", "message": "MT5 execution failed"}

    except Exception as e:
        logger.error(f"Webhook Error: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/")
def health_check():
    return {"status": "ok", "bot": "SNEAKY PIVOT AI"}

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("PORT", 8000)))
