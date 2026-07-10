"""
风险与出场逻辑模块 — ICT 2022 Model

管理每笔交易的止损、止盈、仓位和风险控制：

止损规则：
1. 优先使用 OB 外边界（OB低点之下 / OB高点之上 + 缓冲区）
2. 次选 FVG 外边界
3. 兜底：ATR × SL_ATR_MULT

止盈规则：
1. 对侧流动性区域（Buyside/Sellside Liquidity level）
2. 斐波那契扩展位（161.8% / 261.8%）
3. 前一个 Swing High/Low

出场规则：
- 目标 R:R >= 1:2 才开仓
- 部分止盈：50% 仓位在 R:R=1:1.5 减仓
- 剩余仓位追踪止损
"""

import pandas as pd
import numpy as np
from typing import Optional, Tuple, Dict

from config.settings import (
    SL_ATR_MULT,
    SL_OB_BUFFER_PCT,
    MIN_RISK_REWARD_RATIO,
    TP_FIB_LEVELS,
    PARTIAL_TP_ENABLED,
    PARTIAL_TP_RATIO,
    PARTIAL_TP_RR,
    RISK_PER_TRADE_PCT,
    INITIAL_CAPITAL,
)
from src.utils import calc_rr_ratio, fib_extension, calc_position_size


def calculate_stop_loss(
    df_5m: pd.DataFrame,
    entry_idx: int,
    entry_price: float,
    direction: str,
) -> Tuple[float, str]:
    """
    计算止损价格。

    优先级：
    1. 最近的活跃 OB 区域
    2. 最近的活跃 FVG 区域
    3. ATR 止损

    Args:
        df_5m: 包含所有 SMC 指标的 5m DataFrame
        entry_idx: 入场K线的位置索引
        entry_price: 入场价格
        direction: "LONG" / "SHORT"

    Returns:
        (stop_price, stop_type) — 止损价格和类型说明
    """
    atr_val = _get_atr_at(df_5m, entry_idx)

    if direction == "LONG":
        # 多头止损：在入场价下方

        # 方法1: 最近的活跃 Bearish OB 下方
        ob_stop = _get_ob_stop(df_5m, entry_idx, "bearish", "below")
        if ob_stop is not None:
            return ob_stop, "OB_bearish"

        # 方法2: 最近的活跃 Bearish FVG 下方
        fvg_stop = _get_fvg_stop(df_5m, entry_idx, "bearish", "below")
        if fvg_stop is not None:
            return fvg_stop, "FVG_bearish"

        # 方法3: ATR 止损
        if atr_val is not None and not np.isnan(atr_val):
            return entry_price - atr_val * SL_ATR_MULT, "ATR"

        # 兜底：价格 1% 下方
        return entry_price * 0.99, "fallback_1pct"

    else:  # SHORT
        # 空头止损：在入场价上方

        ob_stop = _get_ob_stop(df_5m, entry_idx, "bullish", "above")
        if ob_stop is not None:
            return ob_stop, "OB_bullish"

        fvg_stop = _get_fvg_stop(df_5m, entry_idx, "bullish", "above")
        if fvg_stop is not None:
            return fvg_stop, "FVG_bullish"

        if atr_val is not None and not np.isnan(atr_val):
            return entry_price + atr_val * SL_ATR_MULT, "ATR"

        return entry_price * 1.01, "fallback_1pct"


def calculate_take_profit(
    df_5m: pd.DataFrame,
    entry_idx: int,
    entry_price: float,
    stop_price: float,
    direction: str,
) -> Dict[str, any]:
    """
    计算止盈目标。

    返回多个止盈位：
    - tp1: 第一目标（部分止盈）
    - tp2: 第二目标（最终止盈）

    Args:
        df_5m: 5m DataFrame
        entry_idx: 入场位置
        entry_price: 入场价
        stop_price: 止损价
        direction: "LONG" / "SHORT"

    Returns:
        {
            "tp1": 第一目标价,
            "tp2": 第二目标价,
            "tp1_rr": R:R to tp1,
            "tp2_rr": R:R to tp2,
            "tp_method": "liquidity" / "fib" / "swing"
        }
    """
    stop_distance = abs(entry_price - stop_price)

    if direction == "LONG":
        # 多头止盈目标在上方
        # 优先级：斐波那契扩展 > 远距离流动性 > 基于R:R兜底

        # 方法1: 斐波那契扩展（自然提供较大距离，优先使用）
        fib_levels = _calculate_fib_target(df_5m, entry_idx, "LONG", entry_price)
        if fib_levels:
            tp2 = fib_levels.get(TP_FIB_LEVELS[-1], entry_price + stop_distance * 2)
            tp_method = "fib"
        else:
            # 方法2: 对侧流动性（只取距离足够的，否则跳过）
            liq_tp = _get_distant_liquidity_target(df_5m, entry_idx, "above", entry_price, stop_distance)
            if liq_tp is not None and liq_tp > entry_price:
                tp2 = liq_tp
                tp_method = "liquidity"
            else:
                # 方法3: 基于 R:R 兜底
                tp2 = entry_price + stop_distance * MIN_RISK_REWARD_RATIO
                tp_method = "rr_ratio"
    else:
        # 空头止盈目标在下方
        fib_levels = _calculate_fib_target(df_5m, entry_idx, "SHORT", entry_price)
        if fib_levels:
            tp2 = fib_levels.get(TP_FIB_LEVELS[-1], entry_price - stop_distance * 2)
            tp_method = "fib"
        else:
            liq_tp = _get_distant_liquidity_target(df_5m, entry_idx, "below", entry_price, stop_distance)
            if liq_tp is not None and liq_tp < entry_price:
                tp2 = liq_tp
                tp_method = "liquidity"
            else:
                tp2 = entry_price - stop_distance * MIN_RISK_REWARD_RATIO
                tp_method = "rr_ratio"

    # 部分止盈目标
    if PARTIAL_TP_ENABLED:
        tp1 = entry_price + (tp2 - entry_price) * (PARTIAL_TP_RR / MIN_RISK_REWARD_RATIO)
    else:
        tp1 = tp2

    tp1_rr = calc_rr_ratio(entry_price, stop_price, tp1)
    tp2_rr = calc_rr_ratio(entry_price, stop_price, tp2)

    return {
        "tp1": round(tp1, 2),
        "tp2": round(tp2, 2),
        "tp1_rr": round(tp1_rr, 2),
        "tp2_rr": round(tp2_rr, 2),
        "tp_method": tp_method,
    }


def validate_trade(
    entry_price: float,
    stop_price: float,
    tp1: float,
    tp2: float,
    direction: str,
    min_rr: float = MIN_RISK_REWARD_RATIO,
) -> Tuple[bool, str]:
    """
    验证交易是否满足最低要求。

    Returns:
        (is_valid, reason)
    """
    # 检查止损方向
    if direction == "LONG" and stop_price >= entry_price:
        return False, "止损在入场价之上（多头）"
    if direction == "SHORT" and stop_price <= entry_price:
        return False, "止损在入场价之下（空头）"

    # 检查止盈方向
    if direction == "LONG" and tp2 <= entry_price:
        return False, "止盈在入场价之下（多头）"
    if direction == "SHORT" and tp2 >= entry_price:
        return False, "止盈在入场价之上（空头）"

    # 检查 R:R
    rr2 = calc_rr_ratio(entry_price, stop_price, tp2)
    if rr2 < min_rr:
        return False, f"R:R={rr2:.2f} < 最低要求 {min_rr}"

    return True, f"R:R={rr2:.2f} ✓"


def calculate_trade_params(
    df_5m: pd.DataFrame,
    entry_idx: int,
    direction: str,
    capital: float = INITIAL_CAPITAL,
) -> Optional[dict]:
    """
    为指定入场点计算完整交易参数。

    Args:
        df_5m: 5m DataFrame
        entry_idx: 入场位置
        direction: "LONG" / "SHORT"
        capital: 账户资金

    Returns:
        dict 包含 entry_price, stop_loss, tp1, tp2, rr1, rr2,
              position_size, risk_amount, is_valid, stop_type, tp_method
        或 None（无效交易）
    """
    entry_price = df_5m["close"].iloc[entry_idx]

    # 止损
    stop_price, stop_type = calculate_stop_loss(df_5m, entry_idx, entry_price, direction)

    # 止盈
    tp_info = calculate_take_profit(df_5m, entry_idx, entry_price, stop_price, direction)

    # 验证
    is_valid, reason = validate_trade(
        entry_price, stop_price, tp_info["tp1"], tp_info["tp2"], direction
    )

    if not is_valid:
        return None

    # 仓位计算
    position_size = calc_position_size(capital, entry_price, stop_price)
    risk_amount = capital * RISK_PER_TRADE_PCT

    return {
        "entry_price": round(entry_price, 2),
        "stop_loss": round(stop_price, 2),
        "tp1": tp_info["tp1"],
        "tp2": tp_info["tp2"],
        "rr1": tp_info["tp1_rr"],
        "rr2": tp_info["tp2_rr"],
        "position_size": round(position_size, 4),
        "risk_amount": round(risk_amount, 2),
        "is_valid": True,
        "stop_type": stop_type,
        "tp_method": tp_info["tp_method"],
        "validation_msg": reason,
    }


# ============================================================
# 内部辅助函数
# ============================================================

def _get_ob_stop(
    df: pd.DataFrame, idx: int, ob_type: str, position: str
) -> Optional[float]:
    """
    获取最近的活跃 OB 作为止损位。
    position: "above" (空头止损) 或 "below" (多头止损)
    """
    if "ob_active" not in df.columns or "ob_type" not in df.columns:
        return None

    before = df.iloc[: idx + 1]
    active_obs = before[(before["ob_active"] == True) & (before["ob_type"] == ob_type)]

    if active_obs.empty:
        return None

    nearest = active_obs.iloc[-1]
    ob_top = nearest.get("ob_top", np.nan)
    ob_bottom = nearest.get("ob_bottom", np.nan)

    if np.isnan(ob_top) or np.isnan(ob_bottom):
        return None

    if position == "below":
        return ob_bottom * (1 - SL_OB_BUFFER_PCT)
    else:
        return ob_top * (1 + SL_OB_BUFFER_PCT)


def _get_fvg_stop(
    df: pd.DataFrame, idx: int, fvg_type: str, position: str
) -> Optional[float]:
    """获取最近的活跃 FVG 作为止损位。"""
    if "fvg_active" not in df.columns or "fvg_type" not in df.columns:
        return None

    before = df.iloc[: idx + 1]
    active_fvgs = before[
        (before["fvg_active"] == True) & (before["fvg_type"] == fvg_type)
    ]

    if active_fvgs.empty:
        return None

    nearest = active_fvgs.iloc[-1]
    fvg_top = nearest.get("fvg_top", np.nan)
    fvg_bottom = nearest.get("fvg_bottom", np.nan)

    if np.isnan(fvg_top) or np.isnan(fvg_bottom):
        return None

    if position == "below":
        return fvg_bottom * (1 - SL_OB_BUFFER_PCT)
    else:
        return fvg_top * (1 + SL_OB_BUFFER_PCT)


def _get_liquidity_target(
    df: pd.DataFrame, idx: int, position: str
) -> Optional[float]:
    """获取对侧流动性区域作为止盈目标（最近的）。"""
    if "equal_high_level" not in df.columns or "equal_low_level" not in df.columns:
        return None

    current_price = df["close"].iloc[idx]

    if position == "above":
        # 找当前价格上方的 Equal Highs
        before = df.iloc[: idx + 1]
        highs = before[before["equal_high"] == True]
        if not highs.empty:
            above_highs = highs[highs["equal_high_level"] > current_price]
            if not above_highs.empty:
                return above_highs["equal_high_level"].iloc[-1]
    else:
        # 找当前价格下方的 Equal Lows
        before = df.iloc[: idx + 1]
        lows = before[before["equal_low"] == True]
        if not lows.empty:
            below_lows = lows[lows["equal_low_level"] < current_price]
            if not below_lows.empty:
                return below_lows["equal_low_level"].iloc[-1]

    return None


def _get_distant_liquidity_target(
    df: pd.DataFrame,
    idx: int,
    position: str,
    entry_price: float,
    stop_distance: float,
    min_reward_ratio: float = None,
) -> Optional[float]:
    """
    获取距离足够远的流动性区域作为止盈目标。

    只返回能够提供最低 R:R 的流动性位，避免因目标太近导致 R:R 不达标。

    Args:
        df: 5m DataFrame
        idx: 入场位置
        position: "above"（做多目标）或 "below"（做空目标）
        entry_price: 入场价
        stop_distance: 止损距离（入场价到止损的绝对值）
        min_reward_ratio: 最低盈亏比（reward/risk），默认 MIN_RISK_REWARD_RATIO

    Returns:
        符合最低R:R的距离最远的流动性价格，如果都不满足则返回 None
    """
    if min_reward_ratio is None:
        min_reward_ratio = MIN_RISK_REWARD_RATIO

    if "equal_high_level" not in df.columns or "equal_low_level" not in df.columns:
        return None

    min_reward_distance = stop_distance * min_reward_ratio

    if position == "above":
        before = df.iloc[: idx + 1]
        highs = before[before["equal_high"] == True]
        if highs.empty:
            return None
        # 筛选价格高于入场且距离足够远的目标
        above_highs = highs[
            (highs["equal_high_level"] > entry_price)
            & ((highs["equal_high_level"] - entry_price) >= min_reward_distance)
        ]
        if not above_highs.empty:
            # 返回距离最远的（收益最大）
            return above_highs["equal_high_level"].max()
    else:
        before = df.iloc[: idx + 1]
        lows = before[before["equal_low"] == True]
        if lows.empty:
            return None
        below_lows = lows[
            (lows["equal_low_level"] < entry_price)
            & ((entry_price - lows["equal_low_level"]) >= min_reward_distance)
        ]
        if not below_lows.empty:
            return below_lows["equal_low_level"].min()

    return None


def _calculate_fib_target(
    df: pd.DataFrame, idx: int, direction: str, entry_price: float
) -> Optional[dict]:
    """
    使用最近的 Swing 点计算斐波那契扩展位。
    """
    if "swing_high_price" not in df.columns or "swing_low_price" not in df.columns:
        return None

    before = df.iloc[: idx + 1]

    swing_highs = before[before["swing_high"] == True]
    swing_lows = before[before["swing_low"] == True]

    if swing_highs.empty or swing_lows.empty:
        return None

    if direction == "LONG":
        # 找到最近的 Swing Low 和前一个 Swing High
        if len(swing_lows) >= 1 and len(swing_highs) >= 1:
            start = swing_highs["swing_high_price"].iloc[-1]
            end = swing_lows["swing_low_price"].iloc[-1]
            # 确保 start < end（上升波段）
            if start < end:
                return fib_extension(start, end, entry_price)
    else:
        # 空头：找下降波段（高点到低点），扩展位在入场价下方
        if len(swing_highs) >= 1 and len(swing_lows) >= 1:
            start = swing_highs["swing_high_price"].iloc[-1]
            end = swing_lows["swing_low_price"].iloc[-1]
            if start > end:
                return fib_extension(start, end, entry_price)

    return None


def _get_atr_at(df: pd.DataFrame, idx: int) -> Optional[float]:
    """获取指定位置的ATR值。"""
    if "atr" in df.columns:
        val = df["atr"].iloc[idx]
        if not np.isnan(val):
            return val
    return None
