"""
BOS / CHOCH / MSS — 结构突破与市场结构转换

基于 ICT 2022 Model：
- BOS (Break of Structure)：价格突破前一个 Swing 高低点，趋势延续
- CHOCH / MSS (Change of Character / Market Structure Shift)：突破上一个结构点后确认趋势反转
  CHoCH 需要价格突破后的一根 K 线收盘确认
"""

import pandas as pd
import numpy as np
from typing import Tuple, Optional


def detect_bos_choch(
    df: pd.DataFrame,
    shift: int = 1,
) -> pd.DataFrame:
    """
    检测 BOS (突破延续) 和 CHOCH (结构转换)。

    基于前一个已确认的摆动点判断：
    - BOS Bullish: 最新高点 > 前一个摆动高点 → 上升趋势延续
    - BOS Bearish: 最新低点 < 前一个摆动低点 → 下降趋势延续
    - CHOCH Bullish: 在下降趋势中，价格突破前摆动高点并收盘确认 → 趋势反转向上
    - CHOCH Bearish: 在上升趋势中，价格突破前摆动低点并收盘确认 → 趋势反转向下

    Args:
        df: 含 swing_high, swing_high_price, swing_low, swing_low_price, high, low, close 列的 DataFrame
        shift: 确认位移（shift=1 表示突破后下一根K线收盘确认）

    Returns:
        新增列：
        - bos_signal: 'bullish' / 'bearish' / None
        - bos_price: BOS 信号价格
        - choch_signal: 'bullish' / 'bearish' / None
        - choch_price: CHOCH 信号价格
    """
    df = df.copy()
    n = len(df)

    df["bos_signal"] = None
    df["bos_price"] = np.nan
    df["choch_signal"] = None
    df["choch_price"] = np.nan

    # 记录上一个 Swing High/Low 的价格
    last_swing_high = np.nan
    last_swing_low = np.nan

    for i in range(1, n):
        current_high = df["high"].iloc[i]
        current_low = df["low"].iloc[i]
        current_close = df["close"].iloc[i]

        # 更新最近摆动点
        if df["swing_high"].iloc[i]:
            last_swing_high = df["swing_high_price"].iloc[i]
        if df["swing_low"].iloc[i]:
            last_swing_low = df["swing_low_price"].iloc[i]

        # ---- BOS 检测 ----
        # BOS Bullish: 价格突破上一个 Swing High
        if not np.isnan(last_swing_high) and current_high > last_swing_high:
            df.at[df.index[i], "bos_signal"] = "bullish"
            df.at[df.index[i], "bos_price"] = current_high

        # BOS Bearish: 价格突破上一个 Swing Low
        if not np.isnan(last_swing_low) and current_low < last_swing_low:
            df.at[df.index[i], "bos_signal"] = "bearish"
            df.at[df.index[i], "bos_price"] = current_low

        # ---- CHOCH 检测（需要收盘确认） ----
        if i >= shift:
            # 检查前 shift 根是否有突破
            prev_idx = i - shift
            prev_high = df["high"].iloc[prev_idx]
            prev_low = df["low"].iloc[prev_idx]

            # Bullish CHOCH: 前 K 线突破前低后反转，当前收盘确认向上
            if (
                not np.isnan(last_swing_low)
                and prev_low < last_swing_low
                and current_close > last_swing_low
            ):
                df.at[df.index[i], "choch_signal"] = "bullish"
                df.at[df.index[i], "choch_price"] = current_close

            # Bearish CHOCH: 前 K 线突破前高后反转，当前收盘确认向下
            if (
                not np.isnan(last_swing_high)
                and prev_high > last_swing_high
                and current_close < last_swing_high
            ):
                df.at[df.index[i], "choch_signal"] = "bearish"
                df.at[df.index[i], "choch_price"] = current_close

    return df


def get_recent_bos(df: pd.DataFrame, lookback: int = 3) -> Optional[str]:
    """
    获取最近的 BOS 方向。

    Returns:
        'bullish' / 'bearish' / None
    """
    recent = df[df["bos_signal"].notna()].tail(lookback)
    if recent.empty:
        return None
    return recent["bos_signal"].iloc[-1]


def get_recent_choch(df: pd.DataFrame, lookback: int = 3) -> Optional[str]:
    """
    获取最近的 CHOCH/MSS 方向。

    Returns:
        'bullish' / 'bearish' / None
    """
    recent = df[df["choch_signal"].notna()].tail(lookback)
    if recent.empty:
        return None
    return recent["choch_signal"].iloc[-1]


def has_mss(df: pd.DataFrame, direction: str, lookback: int = 5) -> bool:
    """
    检查最近 N 根 K 线内是否有指定方向的 MSS (Market Structure Shift)。

    Args:
        direction: 'bullish' 或 'bearish'
        lookback: 回溯 K 线数
    """
    recent = df.tail(lookback)
    if recent.empty:
        return False
    return (recent["choch_signal"] == direction).any()
