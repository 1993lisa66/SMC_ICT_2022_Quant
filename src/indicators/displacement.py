"""
Displacement（强势移动）检测

基于 ICT 2022 Model：
Displacement 是一组连续的强势 K 线运动，通常伴随着 BOS/CHOCH 出现。
特征是：连续多根同向 K 线，且总体移动幅度超过近期 ATR 的一定倍数。

它是判断市场结构真正改变（而非假突破）的关键辅助条件。
"""

import pandas as pd
import numpy as np
from typing import Optional

from config.settings import DISPLACEMENT_MIN_BARS, DISPLACEMENT_ATR_MULT


def detect_displacement(
    df: pd.DataFrame,
    atr_col: str = "atr",
    min_bars: int = DISPLACEMENT_MIN_BARS,
    atr_mult: float = DISPLACEMENT_ATR_MULT,
) -> pd.DataFrame:
    """
    检测 Displacement（强势移动）。

    条件：
    1. 连续 min_bars 根同向收盘的 K 线（全部 bullish 或全部 bearish）
    2. 这组 K 线的总移动幅度 > ATR × atr_mult

    Args:
        df: 含 open, close, high, low, atr 列的 DataFrame
        atr_col: ATR 列名
        min_bars: 最少连续 K 线数
        atr_mult: ATR 倍率阈值

    Returns:
        新增列：
        - displacement: 'bullish' / 'bearish' / None
        - displacement_range: 移动的价格范围
        - displacement_strength: 移动幅度 / ATR
    """
    df = df.copy()
    n = len(df)

    df["displacement"] = None
    df["displacement_range"] = np.nan
    df["displacement_strength"] = np.nan

    if atr_col not in df.columns:
        # 如果没有 ATR，先计算一个简单的
        from src.utils import calc_atr
        df[atr_col] = calc_atr(df)

    i = 0
    while i < n:
        # 寻找连续 bullish 的起点
        if i < n and df["close"].iloc[i] > df["open"].iloc[i]:
            bullish_start = i
            while i < n and df["close"].iloc[i] > df["open"].iloc[i]:
                i += 1
            bullish_count = i - bullish_start

            if bullish_count >= min_bars:
                _evaluate_displacement(
                    df, bullish_start, i, "bullish", atr_col, atr_mult
                )
        # 寻找连续 bearish 的起点
        elif i < n and df["close"].iloc[i] < df["open"].iloc[i]:
            bearish_start = i
            while i < n and df["close"].iloc[i] < df["open"].iloc[i]:
                i += 1
            bearish_count = i - bearish_start

            if bearish_count >= min_bars:
                _evaluate_displacement(
                    df, bearish_start, i, "bearish", atr_col, atr_mult
                )
        else:
            i += 1

    return df


def _evaluate_displacement(
    df: pd.DataFrame, start: int, end: int,
    direction: str, atr_col: str, atr_mult: float,
) -> None:
    """评估一组连续 K 线是否构成 Displacement。"""
    if start >= end:
        return

    segment = df.iloc[start:end]

    if direction == "bullish":
        price_move = segment["close"].iloc[-1] - segment["open"].iloc[0]
    else:
        price_move = segment["open"].iloc[0] - segment["close"].iloc[-1]

    atr_val = df[atr_col].iloc[start] if start < len(df) else np.nan

    if np.isnan(atr_val) or atr_val == 0:
        return

    strength = abs(price_move) / atr_val

    if strength >= atr_mult:
        # 标记整组 K 线
        indices = df.index[start:end]
        df.loc[indices, "displacement"] = direction
        df.loc[indices, "displacement_range"] = abs(price_move)
        df.loc[indices, "displacement_strength"] = strength


def has_recent_displacement(
    df: pd.DataFrame, direction: str, lookback: int = 10
) -> bool:
    """
    检查最近 N 根 K 线内是否有指定方向的 Displacement。
    """
    recent = df.tail(lookback)
    if recent.empty:
        return False
    return (recent["displacement"] == direction).any()


def get_displacement_magnitude(df: pd.DataFrame, lookback: int = 5) -> float:
    """
    获取最近一次 Displacement 的强度值。
    """
    recent = df[df["displacement"].notna()].tail(lookback)
    if recent.empty:
        return 0.0
    return recent["displacement_strength"].iloc[-1]
