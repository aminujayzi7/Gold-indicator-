# SNEAKY PIVOT AI - XAUUSD 5M High-Accuracy Trading Bot

## ROLE
You are building an auto-trading bot for the wiolking/xauusd repository. 
This bot translates the TradingView Pine v5 indicator "SNEAKY PIVOT AI" perfectly. 
It is STRICTLY for XAUUSD (Gold) and STRICTLY on the 5-Minute timeframe.
Python is the HANDS. The logic below is the BRAIN.

## HOW THE PINE INDICATOR FINDS ACCURATE TRADES
The strategy waits for a 3-candle sequence after the New York session opens (09:30 NY).
- C1 (09:40-09:45 bar): Price tests a key level (Previous RTH High/Low or Daily Swing) and closes AGAINST the move.
- C2 (09:55-10:00 bar): The "Sneaky" reversal candle. It must NOT create a new extreme and must close in the direction of the trade.
- C3 (10:10-10:15 bar): The trigger candle. If it closes beyond the C2 extreme, we enter.

## NEW ACCURACY RULES (CRITICAL)
- Timeframe: 5-Minute ONLY.
- SL Multiplier: 1.2x standard (widens SL so wicks don't stop us out). Configurable to 1.5x for wickout-suspect days.
- TP Target: 3.0R Fixed. 
- TP Fallback: If "Opposite Range" (Prev High/Low) gives MORE than 3.0R, we take the Opposite Range. If it gives LESS than 3.0R, we fallback to Fixed 3.0R.
- Min RR: 2.0. (A 3.0R setup with a 1.5x SL still yields exactly 2.0R real risk, passing the filter).

## SETUP LOGIC (State Machine)
- 0=WAIT, 1=TESTED, 2=PENDING, 3=ACTIVE, 4=CLOSED, 5=FAILED.
- Only fire max 2 trades per day. Max daily loss 2.0%.

## EXECUTION
- Poll MT5 (via Wine on Railway) for 5M closed bars.
- Calculate levels, state machine, and SL/TP exactly as Pine does.
- Send order to MT5 with EXACT calculated SL/TP.
- Send Telegram alert: "SNEAKY BUY XAUUSD | Entry: X | SL: Y (1.2x) | TP: Z (3.0R)"
