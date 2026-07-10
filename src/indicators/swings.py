"""
Swing Highs & Lows（摆动高点 & 低点）检测

基于 ICT 2022 Model：
- Swing High: 一根 K 线的高点，其前后 swing_length 根 K 线的高点都低于它
- Swing Low: 一根 K 线的低点，其前后 swing_length 根 K 线的低点都高于它
"""

import pandas as pd
import numpy as np
from typing import Tuple

from config.settings import SWING_LENGTH


def detect_swings(
    df: pd.DataFrame,
    swing_length: int = SWING_LENGTH,
) -> pd.DataFrame:
    """
    检测摆动高低点。

    Args:
        df: 含 high, low 列的 DataFrame
        swing_length: 前后检测窗口长度

    Returns:
        新增列：
        - swing_high: 是否为摆动高点 (bool)
        - swing_high_price: 摆动高点价格
        - swing_low: 是否为摆动低点 (bool)
        - swing_low_price: 摆动低点价格
    """
    df = df.copy()
    n = len(df)

    df["swing_high"] = False
    df["swing_high_price"] = np.nan
    df["swing_low"] = False
    df["swing_low_price"] = np.nan

    for i in range(swing_length, n - swing_length):
        # 检验 Swing High
        current_high = df["high"].iloc[i]
        left_highs = df["high"].iloc[max(0, i - swing_length) : i]
        right_highs = df["high"].iloc[i + 1 : i + 1 + swing_length]

        if current_high > left_highs.max() and current_high > right_highs.max():
            df.at[df.index[i], "swing_high"] = True
            df.at[df.index[i], "swing_high_price"] = current_high

        # 检验 Swing Low
        current_low = df["low"].iloc[i]
        left_lows = df["low"].iloc[max(0, i - swing_length) : i]
        right_lows = df["low"].iloc[i + 1 : i + 1 + swing_length]

        if current_low < left_lows.min() and current_low < right_lows.min():
            df.at[df.index[i], "swing_low"] = True
            df.at[df.index[i], "swing_low_price"] = current_low

    return df


def get_recent_swings(
    df: pd.DataFrame, n: int = 3
) -> Tuple[list, list]:
    """
    获取最近的 n 个摆动高点和低点价格（按时间排序）。

    Returns:
        (highs_list, lows_list) — 每个元素为 (index, price) 元组
    """
    swing_highs = df[df["swing_high"] == True]
    swing_lows = df[df["swing_low"] == True]

    recent_highs = list(zip(swing_highs.index[-n:], swing_highs["swing_high_price"].iloc[-n:]))
    recent_lows = list(zip(swing_lows.index[-n:], swing_lows["swing_low_price"].iloc[-n:]))

    return recent_highs, recent_lows


def get_higher_lows(df: pd.DataFrame) -> bool:
    """
    检查最近的摆动低点是否在抬高（Higher Lows），判断上升趋势。
    """
    swing_lows_df = df[df["swing_low"] == True]
    if len(swing_lows_df) < 2:
        return False

    last_two = swing_lows_df["swing_low_price"].tail(2)
    return last_two.iloc[-1] > last_two.iloc[-2]


def get_lower_highs(df: pd.DataFrame) -> bool:
    """
    检查最近的摆动高点是否在降低（Lower Highs），判断下降趋势。
    """
    swing_highs_df = df[df["swing_high"] == True]
    if len(swing_highs_df) < 2:
        return False

    last_two = swing_highs_df["swing_high_price"].tail(2)
    return last_two.iloc[-1] < last_two.iloc[-2]
