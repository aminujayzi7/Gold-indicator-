import os
from app.strategy import StrategyParams

STRATEGY_TIMEFRAME = "M5"

STRATEGY_PARAMS = StrategyParams(
    session_start=os.getenv("SNEAKY_SESSION_START", "09:30"),
    session_end=os.getenv("SNEAKY_SESSION_END", "16:00"),
    touch_tol_pct=float(os.getenv("SNEAKY_TOUCH_TOL_PCT", "0.05"))/100.0,
    entry_mode=os.getenv("SNEAKY_ENTRY_MODE", "Close"),
    sl_method=os.getenv("SNEAKY_SL_METHOD", "Setup Extreme"),
    sl_buf_type=os.getenv("SNEAKY_SL_BUF_TYPE", "Ticks"),
    sl_ticks=int(os.getenv("SNEAKY_SL_TICKS", "2")),
    sl_mult=float(os.getenv("SNEAKY_SL_MULT", "1.2")), # Change to 1.5 on wickout days
    tp_mode=os.getenv("SNEAKY_TP_MODE", "Opposite Range"),
    fixed_rr=float(os.getenv("SNEAKY_FIXED_RR", "3.0")), # New 3.0R target
    min_rr=float(os.getenv("SNEAKY_MIN_RR", "2.0")),
    use_quality=os.getenv("SNEAKY_USE_QUALITY", "false").lower()=="true",
    min_quality=int(os.getenv("SNEAKY_MIN_QUALITY", "70")),
    risk_pct=float(os.getenv("SNEAKY_RISK_PCT", "0.5")),
    max_daily_loss_pct=float(os.getenv("SNEAKY_MAX_DAILY_LOSS_PCT", "2.0")),
    max_trades_per_day=int(os.getenv("SNEAKY_MAX_TRADES", "2")),
)
