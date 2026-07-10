"""
1H Bias 判断模块 — ICT 2022 Model

基于1H时间框架判断市场偏向：
- LONG: 最近BOS向上 + Higher Lows（上升趋势）
- SHORT: 最近BOS向下 + Lower Highs（下降趋势）
- NEUTRAL: 无明显偏向，或处于震荡/转换期

逻辑权重：
- BOS方向 > CHOCH反转 > 摆动结构
- 最近的BOS方向为主要判断依据
- CHOCH出现时反转Bias
"""

import pandas as pd
import numpy as np
from typing import Optional

from src.indicators.swings import detect_swings, get_higher_lows, get_lower_highs
from src.indicators.bos_choch import detect_bos_choch, get_recent_bos, get_recent_choch
from config.settings import SWING_LENGTH


def determine_bias(df_1h: pd.DataFrame) -> str:
    """
    判断1H时间框架的市场偏向。

    Args:
        df_1h: 1H OHLC DataFrame

    Returns:
        "LONG" / "SHORT" / "NEUTRAL"
    """
    df = df_1h.copy()

    # 步骤1: 计算 Swing + BOS/CHOCH
    df = detect_swings(df, swing_length=SWING_LENGTH)
    df = detect_bos_choch(df)

    # 步骤2: 获取最近的BOS和CHOCH
    recent_bos = get_recent_bos(df, lookback=5)
    recent_choch = get_recent_choch(df, lookback=5)

    # 步骤3: 获取趋势结构
    higher_lows = get_higher_lows(df)
    lower_highs = get_lower_highs(df)

    # ---- 判断 Bias ----

    # 如果有 CHOCH（结构转换），以 CHOCH 方向为准
    if recent_choch is not None:
        if recent_choch == "bullish":
            return "LONG"
        elif recent_choch == "bearish":
            return "SHORT"

    # 如果没有 CHOCH，以 BOS 方向 + 结构为准
    if recent_bos is not None:
        if recent_bos == "bullish" and higher_lows:
            return "LONG"
        elif recent_bos == "bearish" and lower_highs:
            return "SHORT"
        elif recent_bos == "bullish":
            # BOS向上但无Higher Lows确认，弱LONG
            return "LONG"
        elif recent_bos == "bearish":
            # BOS向下但无Lower Highs确认，弱SHORT
            return "SHORT"

    # 没有BOS也没有CHOCH，看纯结构
    if higher_lows and not lower_highs:
        return "LONG"
    if lower_highs and not higher_lows:
        return "SHORT"

    return "NEUTRAL"


def get_bias_details(df_1h: pd.DataFrame) -> dict:
    """
    返回Bias判断的详细信息，用于日志/调试。

    Returns:
        dict with keys: bias, recent_bos, recent_choch, higher_lows, lower_highs
    """
    df = df_1h.copy()
    df = detect_swings(df, swing_length=SWING_LENGTH)
    df = detect_bos_choch(df)

    recent_bos = get_recent_bos(df, lookback=5)
    recent_choch = get_recent_choch(df, lookback=5)
    higher_lows = get_higher_lows(df)
    lower_highs = get_lower_highs(df)

    bias = determine_bias(df_1h)

    return {
        "bias": bias,
        "recent_bos": recent_bos,
        "recent_choch": recent_choch,
        "higher_lows": higher_lows,
        "lower_highs": lower_highs,
        "swing_high_count": int(df["swing_high"].sum()),
        "swing_low_count": int(df["swing_low"].sum()),
        "bos_count": int(df["bos_signal"].notna().sum()),
        "choch_count": int(df["choch_signal"].notna().sum()),
    }
