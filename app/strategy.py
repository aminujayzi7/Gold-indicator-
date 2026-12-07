"""
SNEAKY PIVOT AI — XAUUSD / M5 Hard-Locked Translation.
Implements: 1.2x/1.5x SL Widening, 3.0R TP Fallback, 5M timeframe.
"""
import logging
from dataclasses import dataclass, field
from datetime import datetime, time
from typing import Optional
from zoneinfo import ZoneInfo
import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)
NY_TZ = ZoneInfo("America/New_York")
STATE_NAMES = ["WAIT", "TESTED", "PENDING", "ACTIVE", "CLOSED", "FAILED"]

REQUIRED_TIMEFRAME = "M5"
XAUUSD_PREFIXES = ("XAUUSD", "GOLD")

# Evaluation times match the close of the specific 5M bars
# 09:45 (C1 close), 10:00 (C2 close), 10:15 (C3 close)
C1_TIME = (9, 40)   # The 09:40-09:45 bar
C2_TIME = (9, 55)   # The 09:55-10:00 bar
C3_TIME = (10, 10)  # The 10:10-10:15 bar
EXPIRY_TIME = (10, 15)

def _is_xauusd(s): return any(s.upper().replace("/", "").replace("_", "").startswith(p) for p in XAUUSD_PREFIXES)

@dataclass
class StrategyParams:
    session_start: str = "09:30"
    session_end: str = "16:00"
    lookback_days: int = 20
    left_bars: int = 2
    right_bars: int = 2
    touch_tol_pct: float = 0.05 / 100.0
    entry_mode: str = "Close"
    
    # SL / TP Rules
    sl_method: str = "Setup Extreme"
    sl_buf_type: str = "Ticks"
    sl_ticks: int = 2
    sl_pct: float = 0.05 / 100.0
    sl_atr_mult: float = 0.20
    sl_mult: float = 1.2              # 1.2 normal, 1.5 wickout
    tp_mode: str = "Opposite Range"   # Fallbacks to Fixed 3.0R if too close
    fixed_rr: float = 3.0
    min_rr: float = 2.0
    
    use_quality: bool = False
    min_quality: int = 70
    risk_pct: float = 0.5
    max_daily_loss_pct: float = 2.0
    max_trades_per_day: int = 2

@dataclass
class Signal:
    action: str; entry: float; sl: float; tp: float; rr: float; quality: int; reason: str; level: str; timestamp: datetime

class SneakyPivotAI:
    STATE_WAIT = 0; STATE_TESTED = 1; STATE_PENDING = 2; STATE_ACTIVE = 3; STATE_CLOSED = 4; STATE_FAILED = 5

    def __init__(self, params: Optional[StrategyParams] = None, symbol: str = "XAUUSD", timeframe: str = "M5", tick_size: float = 0.01, atr_period: int = 14):
        if timeframe != REQUIRED_TIMEFRAME: raise ValueError(f"M5 only, got {timeframe}")
        if not _is_xauusd(symbol): raise ValueError(f"XAUUSD only, got {symbol}")

        self.p = params or StrategyParams()
        self.symbol = symbol
        self.timeframe = timeframe
        self.tick_size = tick_size
        self.atr_period = atr_period

        self._reset_setup()
        self._reset_day()

        self._pivot_highs = []
        self._pivot_lows = []
        self._last_daily_pivot_idx = -1
        self._atr_value = 0.0

        self._cur_rth_hi = None; self._cur_rth_lo = None
        self._prev_rth_hi = None; self._prev_rth_lo = None
        self.swing_high = None; self.swing_low = None
        self.daily_pnl_pct = 0.0

    def _reset_setup(self):
        self.state = self.STATE_WAIT; self.dir = ""; self.lvl_name = ""
        self.c1_high = self.c1_low = self.c1_close = self.c1_open = None
        self.c2_high = self.c2_low = self.c2_close = self.c2_open = None
        self.entry_px = self.stop_px = self.tgt_px = self.rr_val = None
        self.quality = 0; self.status_msg = "WAITING"; self.last_touch_lvl = None

    def _reset_day(self): self.daily_trades = 0; self.daily_pnl_pct = 0.0

    def _in_session(self, ts_ny):
        sh, sm = map(int, self.p.session_start.split(":")); eh, em = map(int, self.p.session_end.split(":"))
        return time(sh, sm) <= ts_ny.time() < time(eh, em)

    def _update_atr(self, bars):
        if len(bars) < self.atr_period + 1: return
        h, l, c = bars["high"].values, bars["low"].values, bars["close"].values
        tr = np.maximum(h[1:] - l[1:], np.maximum(np.abs(h[1:] - c[:-1]), np.abs(l[1:] - c[:-1])))
        self._atr_value = float(tr[-self.atr_period:].mean())

    def _update_daily_pivots(self, daily):
        L, R = self.p.left_bars, self.p.right_bars; n = len(daily)
        if n < L + R + 1: return
        idx = n - 1 - R
        if idx < L or idx <= self._last_daily_pivot_idx: return
        ch = float(daily["high"].iloc[idx])
        if ch >= daily["high"].iloc[idx - L: idx + R + 1].max():
            if not self._pivot_highs or self._pivot_highs[0] != ch:
                self._pivot_highs.insert(0, ch); self._pivot_highs = self._pivot_highs[:25]
        cl = float(daily["low"].iloc[idx])
        if cl <= daily["low"].iloc[idx - L: idx + R + 1].min():
            if not self._pivot_lows or self._pivot_lows[0] != cl:
                self._pivot_lows.insert(0, cl); self._pivot_lows = self._pivot_lows[:25]
        self._last_daily_pivot_idx = idx

    def _compute_swings(self):
        self.swing_high = None; self.swing_low = None
        if self._prev_rth_hi is None or self._prev_rth_lo is None: return
        for v in self._pivot_highs:
            if v > self._prev_rth_hi: self.swing_high = v; break
        for v in self._pivot_lows:
            if v < self._prev_rth_lo: self.swing_low = v; break

    def _f_buffer(self, raw):
        if self.p.sl_buf_type == "Ticks": base = self.p.sl_ticks * self.tick_size
        elif self.p.sl_buf_type == "Percent": base = raw * self.p.sl_pct
        else: base = self.p.sl_atr_mult * self._atr_value
        return base * self.p.sl_mult  # <-- 1.2x or 1.5x multiplier applied here

    def _f_quality(self, ent, stp, tgt):
        if None in (self.c2_high, self.c2_low, self.c2_close, self.c2_open): return 0
        rng = max(abs(self.c2_high - self.c2_low), self.tick_size)
        body_q = abs(self.c2_close - self.c2_open) / rng * 100.0
        dist = abs(ent - (self.last_touch_lvl or ent)) / rng; dist_q = 90.0 if dist < 3 else 60.0
        rr = abs(tgt - ent) / max(abs(ent - stp), self.tick_size); rr_q = min(rr / 3.0 * 100.0, 100.0)
        return int(round(body_q * 0.3 + dist_q * 0.3 + rr_q * 0.4))

    def on_bar_close(self, bar, bars_history, daily_bars):
        ts = bar.name
        if not isinstance(ts, pd.Timestamp): ts = pd.Timestamp(ts)
        if ts.tz is None: ts = ts.tz_localize("UTC")
        ts_ny = ts.tz_convert(NY_TZ)

        self._update_atr(bars_history); self._update_daily_pivots(daily_bars)
        in_session = self._in_session(ts_ny); sh, sm = map(int, self.p.session_start.split(":"))
        is_open = (ts_ny.hour == sh and ts_ny.minute == sm)

        if is_open:
            if self._cur_rth_hi is not None: self._prev_rth_hi = self._cur_rth_hi; self._prev_rth_lo = self._cur_rth_lo
            self._cur_rth_hi = float(bar["high"]); self._cur_rth_lo = float(bar["low"])
            self._reset_setup(); self._reset_day(); self._compute_swings()
        elif in_session:
            if self._cur_rth_hi is None: self._cur_rth_hi = float(bar["high"]); self._cur_rth_lo = float(bar["low"])
            else: self._cur_rth_hi = max(self._cur_rth_hi, float(bar["high"])); self._cur_rth_lo = min(self._cur_rth_lo, float(bar["low"]))

        if not in_session: return None
        if self.state == self.STATE_ACTIVE: self._check_exit(bar); return None
        
        hm = (ts_ny.hour, ts_ny.minute)
        if hm == C1_TIME: return self._check_c1(bar)
        elif hm == C2_TIME: return self._check_c2(bar)
        elif hm == C3_TIME: return self._check_c3(bar)
        elif hm == EXPIRY_TIME:
            if self.state == self.STATE_PENDING: self.state = self.STATE_FAILED; self.status_msg = "SETUP EXPIRED"
        return None

    def _check_exit(self, bar):
        h = float(bar["high"]); l = float(bar["low"])
        if self.dir == "LONG":
            if l <= self.stop_px: self.state = self.STATE_CLOSED; self.status_msg = "STOP HIT"; self.daily_pnl_pct -= self.p.risk_pct
            elif h >= self.tgt_px: self.state = self.STATE_CLOSED; self.status_msg = "TARGET HIT"; self.daily_pnl_pct += self.p.risk_pct * self.rr_val
        else:
            if h >= self.stop_px: self.state = self.STATE_CLOSED; self.status_msg = "STOP HIT"; self.daily_pnl_pct -= self.p.risk_pct
            elif l <= self.tgt_px: self.state = self.STATE_CLOSED; self.status_msg = "TARGET HIT"; self.daily_pnl_pct += self.p.risk_pct * self.rr_val

    def _check_c1(self, c1):
        if self.state != self.STATE_WAIT: return None
        if self._prev_rth_hi is None: return None
        if self.daily_trades >= self.p.max_trades_per_day or self.daily_pnl_pct <= -self.p.max_daily_loss_pct: return None
        
        h1, l1 = float(c1["high"]), float(c1["low"]); c1c, o1 = float(c1["close"]), float(c1["open"]); tol = self.p.touch_tol_pct * c1c
        prh, prl = self._prev_rth_hi, self._prev_rth_lo
        hit_rl = (l1 <= prl + tol) and (l1 >= prl - tol); hit_rh = (h1 >= prh - tol) and (h1 <= prh + tol)
        hit_sl = (self.swing_low is not None) and (l1 <= self.swing_low + tol); hit_sh = (self.swing_high is not None) and (h1 >= self.swing_high - tol)
        
        buy = (hit_rl or hit_sl); sell = (hit_rh or hit_sh)
        if buy and sell: self.state = self.STATE_FAILED; self.status_msg = "FAILED — AMBIGUOUS TEST"; return None
        
        if buy and c1c < o1:
            self.dir, self.lvl_name = "LONG", ("RL" if hit_rl else "SL"); self.state = self.STATE_TESTED
            self.c1_high, self.c1_low, self.c1_close, self.c1_open = h1, l1, c1c, o1; self.last_touch_lvl = prl if hit_rl else self.swing_low; self.status_msg = f"LEVEL TESTED ({self.lvl_name})"
        elif sell and c1c > o1:
            self.dir, self.lvl_name = "SHORT", ("RH" if hit_rh else "SH"); self.state = self.STATE_TESTED
            self.c1_high, self.c1_low, self.c1_close, self.c1_open = h1, l1, c1c, o1; self.last_touch_lvl = prh if hit_rh else self.swing_high; self.status_msg = f"LEVEL TESTED ({self.lvl_name})"
        return None

    def _check_c2(self, c2):
        if self.state != self.STATE_TESTED: return None
        h2, l2 = float(c2["high"]), float(c2["low"]); c2c, o2 = float(c2["close"]), float(c2["open"])
        ok = (c2c > o2) and (l2 >= self.c1_low) and (c2c > self.c1_close) if self.dir == "LONG" else (c2c < o2) and (h2 <= self.c1_high) and (c2c < self.c1_close)
        if ok: self.state = self.STATE_PENDING; self.c2_high, self.c2_low, self.c2_close, self.c2_open = h2, l2, c2c, o2; self.status_msg = "SNEAKY CONFIRMED — ENTRY PENDING"
        else: self.state = self.STATE_FAILED; self.status_msg = "FAILED — CANDLE 2"
        return None

    def _check_c3(self, c3):
        if self.state != self.STATE_PENDING: return None
        if self.daily_trades >= self.p.max_trades_per_day or self.daily_pnl_pct <= -self.p.max_daily_loss_pct: return None
        
        c3h, c3l = float(c3["high"]), float(c3["low"]); c3c = float(c3["close"])
        if self.p.entry_mode == "Close":
            triggered, ent_raw = ((c3c > self.c2_high), c3c) if self.dir == "LONG" else ((c3c < self.c2_low), c3c)
        else:
            triggered, ent_raw = ((c3h > self.c2_high), self.c2_high + self.tick_size) if self.dir == "LONG" else ((c3l < self.c2_low), self.c2_low - self.tick_size)
            
        if not triggered: self.state = self.STATE_FAILED; self.status_msg = "SETUP EXPIRED"; return None

        if self.dir == "LONG":
            raw_sl = self.c2_low if self.p.sl_method == "Sneaky Candle Extreme" else min(self.c1_low, self.c2_low)
            stop = raw_sl - self._f_buffer(raw_sl)  # _f_buffer applies sl_mult
            risk = ent_raw - stop
            
            # TP Logic: Opposite Range primary, Fixed 3.0R fallback if Opposite Range is too close
            if self.p.tp_mode == "Opposite Range":
                potential_tgt = self._prev_rth_hi
                potential_rr = (potential_tgt - ent_raw) / risk if risk > 0 else 0
                tgt = potential_tgt if potential_rr >= self.p.fixed_rr else ent_raw + (risk * self.p.fixed_rr)
            else:
                tgt = ent_raw + (risk * self.p.fixed_rr)
            reward = tgt - ent_raw
        else:
            raw_sl = self.c2_high if self.p.sl_method == "Sneaky Candle Extreme" else max(self.c1_high, self.c2_high)
            stop = raw_sl + self._f_buffer(raw_sl)
            risk = stop - ent_raw
            
            if self.p.tp_mode == "Opposite Range":
                potential_tgt = self._prev_rth_lo
                potential_rr = (ent_raw - potential_tgt) / risk if risk > 0 else 0
                tgt = potential_tgt if potential_rr >= self.p.fixed_rr else ent_raw - (risk * self.p.fixed_rr)
            else:
                tgt = ent_raw - (risk * self.p.fixed_rr)
            reward = ent_raw - tgt

        rr = reward / risk if risk > 0 else 0.0
        q = self._f_quality(ent_raw, stop, tgt or ent_raw)
        target_ok = (tgt > ent_raw) if self.dir == "LONG" else (tgt < ent_raw)
        
        if risk > 0 and rr >= self.p.min_rr and tgt is not None and target_ok and (not self.p.use_quality or q >= self.p.min_quality):
            self.entry_px, self.stop_px, self.tgt_px = ent_raw, stop, tgt
            self.rr_val, self.quality = rr, q; self.state = self.STATE_ACTIVE; self.daily_trades += 1
            self.status_msg = f"SNEAKY {self.dir} SIGNAL"
            return Signal(self.dir, ent_raw, stop, tgt, rr, q, self.status_msg, self.lvl_name, c3.name.to_pydatetime() if isinstance(c3.name, pd.Timestamp) else datetime.utcnow())
        else:
            self.state = self.STATE_FAILED
            self.status_msg = "FAILED — POOR R:R" if rr < self.p.min_rr else "FAILED — LOW QUALITY" if self.p.use_quality and q < self.p.min_quality else "FAILED — INVALID TARGET"
        return None

    def get_status(self):
        return dict(state=STATE_NAMES[self.state], dir=self.dir, level=self.lvl_name, prevRH=self._prev_rth_hi, prevRL=self._prev_rth_lo, SH=self.swing_high, SL=self.swing_low, entry=self.entry_px, stop=self.stop_px, target=self.tgt_px, rr=self.rr_val, quality=self.quality, trades_today=self.daily_trades, message=self.status_msg, daily_pnl_pct=self.daily_pnl_pct)
