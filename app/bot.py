import os, time, logging
from app.strategy import SneakyPivotAI
from app.config import STRATEGY_PARAMS, STRATEGY_TIMEFRAME
from app.broker_mt5_wine import broker
import requests

logger = logging.getLogger(__name__)
SYMBOL = "XAUUSD"
strategy = SneakyPivotAI(STRATEGY_PARAMS, symbol=SYMBOL, timeframe=STRATEGY_TIMEFRAME, tick_size=broker.tick_size(SYMBOL))

def tg(t):
    requests.post(f"https://api.telegram.org/bot{os.getenv('TELEGRAM_TOKEN')}/sendMessage", 
                  json={"chat_id": os.getenv("TELEGRAM_CHAT_ID"), "text": t}, timeout=10)

_last_processed_bar = None

while True:
    try:
        bars5 = broker.get_bars(SYMBOL, "M5", 500)
        daily = broker.get_bars(SYMBOL, "D1", 60)
        
        if not bars5.empty and bars5.iloc[-1].name != _last_processed_bar and broker._is_bar_closed(bars5.iloc[-1]):
            prev_bar = bars5.iloc[-2]
            sig = strategy.on_bar_close(prev_bar, bars5.iloc[:-1], daily)
            
            if sig:
                size = broker.calc_lot_size(broker.account_balance(), STRATEGY_PARAMS.risk_pct, sig.entry, sig.sl, SYMBOL)
                broker.place_order(SYMBOL, sig.action, size, sig.sl, sig.tp, f"Sneaky {sig.level} R:{sig.rr:.1f}")
                tg(f"⚡ SNEAKY {sig.action} XAUUSD\nEntry: {sig.entry:.2f}\nSL: {sig.sl:.2f} (1.2x)\nTP: {sig.tp:.2f} ({sig.rr:.1f}R)")
            _last_processed_bar = bars5.iloc[-1].name

        # Check exit on 5M bars if active
        if strategy.state == strategy.STATE_ACTIVE:
            strategy._check_exit(bars5.iloc[-1])
            if strategy.state == strategy.STATE_CLOSED:
                tg(f"✅ XAUUSD {strategy.status_msg} | Daily P&L: {strategy.daily_pnl_pct:.2f}%")
                
    except Exception as e:
        logger.error(f"Loop error: {e}")
    time.sleep(5)
