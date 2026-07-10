"""
SMC Indicators Package — ICT 2022 Model

指标模块清单：
- fvg:         公允价值缺口 (Fair Value Gap)
- swings:      摆动高低点 (Swing Highs & Lows)
- bos_choch:   结构突破/转换 (BOS / CHOCH / MSS)
- ob:          订单块 (Order Block)
- liquidity:   流动性检测 (Equal Highs/Lows + Sweep)
- displacement: 强势移动 (Displacement)
- candles:     蜡烛形态确认 (Pin Bar / Engulfing / Rejection)
"""

from src.indicators.fvg import detect_fvg, get_active_fvgs, fvg_overlap_with_ob
from src.indicators.swings import (
    detect_swings, get_recent_swings, get_higher_lows, get_lower_highs,
)
from src.indicators.bos_choch import (
    detect_bos_choch, get_recent_bos, get_recent_choch, has_mss,
)
from src.indicators.ob import (
    detect_order_blocks, get_active_obs, get_nearest_ob,
)
from src.indicators.liquidity import (
    detect_equal_highs_lows, detect_liquidity_sweep, get_recent_sweep, has_recent_sweep,
)
from src.indicators.displacement import (
    detect_displacement, has_recent_displacement, get_displacement_magnitude,
)
from src.indicators.candles import (
    detect_pin_bars, detect_engulfing, detect_rejection, has_candle_confirmation,
)

__all__ = [
    # FVG
    "detect_fvg", "get_active_fvgs", "fvg_overlap_with_ob",
    # Swings
    "detect_swings", "get_recent_swings", "get_higher_lows", "get_lower_highs",
    # BOS/CHOCH
    "detect_bos_choch", "get_recent_bos", "get_recent_choch", "has_mss",
    # OB
    "detect_order_blocks", "get_active_obs", "get_nearest_ob",
    # Liquidity
    "detect_equal_highs_lows", "detect_liquidity_sweep", "get_recent_sweep", "has_recent_sweep",
    # Displacement
    "detect_displacement", "has_recent_displacement", "get_displacement_magnitude",
    # Candles
    "detect_pin_bars", "detect_engulfing", "detect_rejection", "has_candle_confirmation",
]
