# app/broker.py
import MetaTrader5 as mt5
import os
import logging

logger = logging.getLogger("uvicorn")

class MT5Broker:
    def __init__(self):
        self.connected = False
        self.connect()

    def connect(self):
        login = int(os.getenv("MT5_LOGIN", 0))
        password = os.getenv("MT5_PASSWORD", "")
        server = os.getenv("MT5_SERVER", "")

        if not mt5.initialize(login=login, password=password, server=server):
            logger.error(f"MT5 initialization failed: {mt5.last_error()}")
            self.connected = False
        else:
            logger.info("MT5 connected successfully")
            self.connected = True

    def calc_lot_size(self, balance, risk_pct, entry, sl, symbol):
        # Gold: 1 lot = 100 oz. A $1 move = $100 P&L. 
        # Risk amount = $10,000 * 0.5% = $50
        risk_amount = balance * (risk_pct / 100)
        sl_distance = abs(entry - sl)
        
        if sl_distance == 0:
            return 0.01 # Default minimum lot
            
        # Simplified Gold lot calculation: Risk / (SL Distance * 100)
        lot = risk_amount / (sl_distance * 100)
        lot = round(lot, 2)
        return max(0.01, min(lot, 10.0)) # Clamp between 0.01 and 10.0 lots

    def place_order(self, symbol, side, volume, sl, tp):
        if not self.connected:
            self.connect()
            if not self.connected: return False
            
        symbol_info = mt5.symbol_info(symbol)
        if symbol_info is None:
            logger.error(f"{symbol} not found")
            return False

        order_type = mt5.ORDER_TYPE_BUY if side.upper() == "BUY" else mt5.ORDER_TYPE_SELL
        price = mt5.symbol_info_tick(symbol).ask if side.upper() == "BUY" else mt5.symbol_info_tick(symbol).bid

        request = {
            "action": mt5.TRADE_ACTION_DEAL,
            "symbol": symbol,
            "volume": volume,
            "type": order_type,
            "price": price,
            "sl": sl,
            "tp": tp,
            "deviation": 20,
            "magic": 123456,
            "comment": "Sneaky Bot",
            "type_time": mt5.ORDER_TIME_GTC,
            "type_filling": mt5.ORDER_FILLING_IOC,
        }

        result = mt5.order_send(request)
        if result.retcode != mt5.TRADE_RETCODE_DONE:
            logger.error(f"Order failed: {result.comment}")
            return False
        return True

broker = MT5Broker()
