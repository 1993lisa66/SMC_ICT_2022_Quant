"""
Liquidity（流动性区域）检测

基于 ICT 2022 Model：
- Equal Highs: 两根或多根 K 线的高点在容差范围内接近相等 — Buyside Liquidity
- Equal Lows: 两根或多根 K 线的低点在容差范围内接近相等 — Sellside Liquidity
- Liquidity Sweep: 价格突破 Equal Highs/Lows 后迅速反转（猎杀流动性）

这是 ICT 策略中最重要的入场确认信号之一。
"""

import pandas as pd
import numpy as np
from typing import List, Tuple, Optional

from config.settings import EQUAL_HIGHS_LOWS_TOLERANCE


def detect_equal_highs_lows(
    df: pd.DataFrame,
    tolerance: float = EQUAL_HIGHS_LOWS_TOLERANCE,
    min_bars: int = 2,
    lookback: int = 20,
) -> pd.DataFrame:
    """
    检测 Equal Highs 和 Equal Lows。

    使用滑动窗口 + 聚类算法：在滑动窗口内对价格进行 1D 聚类（密度聚类），
    同一簇内的高/低点被视为 Equal Highs/Lows。每根 K 线最多归属一个簇。

    Args:
        df: 含 high, low 列的 DataFrame
        tolerance: 价格容差比例（默认 0.0005 = 0.05%）
        min_bars: 每簇最少需要的 K 线数量
        lookback: 滑动窗口大小

    Returns:
        新增列：
        - equal_high: 该 K 线是否属于某个 Equal Highs 组
        - equal_high_level: Equal Highs 的价格水平
        - equal_low: 该 K 线是否属于某个 Equal Lows 组
        - equal_low_level: Equal Lows 的价格水平
    """
    df = df.copy()
    n = len(df)

    df["equal_high"] = False
    df["equal_high_level"] = np.nan
    df["equal_low"] = False
    df["equal_low_level"] = np.nan

    for i in range(lookback, n):
        window_slice = slice(i - lookback, i + 1)
        window = df.iloc[window_slice]

        # ---- 检测 Equal Highs ----
        clusters = _cluster_prices(
            window["high"].values, tolerance, lookback + 1
        )
        for (cluster_val, members) in clusters:
            if len(members) >= min_bars:
                local_indices = list(members.keys())
                df_indices = window.index[local_indices]
                # 只标记尚未归属的 K 线
                unmarked = df_indices[~df.loc[df_indices, "equal_high"]]
                df.loc[unmarked, "equal_high"] = True
                df.loc[unmarked, "equal_high_level"] = cluster_val

        # ---- 检测 Equal Lows ----
        clusters = _cluster_prices(
            window["low"].values, tolerance, lookback + 1
        )
        for (cluster_val, members) in clusters:
            if len(members) >= min_bars:
                local_indices = list(members.keys())
                df_indices = window.index[local_indices]
                unmarked = df_indices[~df.loc[df_indices, "equal_low"]]
                df.loc[unmarked, "equal_low"] = True
                df.loc[unmarked, "equal_low_level"] = cluster_val

    return df


def _cluster_prices(
    prices: np.ndarray, tolerance: float, n_points: int
) -> list:
    """
    对价格数组进行 1D 密度聚类。

    从小到大排序后，相邻价格差距 ≤ tolerance × price 的归入同一簇。
    返回 [(cluster_median, {original_index: price}), ...]
    """
    # 记录原始位置
    indexed = list(enumerate(prices))
    # 按价格排序
    indexed.sort(key=lambda x: x[1])

    clusters = []
    current_cluster = [indexed[0]]

    for idx, price in indexed[1:]:
        prev_price = current_cluster[-1][1]
        # 用两者价格的均值做容差基准
        avg_price = (prev_price + price) / 2
        if abs(price - prev_price) / avg_price <= tolerance:
            current_cluster.append((idx, price))
        else:
            if len(current_cluster) >= 1:
                cluster_dict = {idx: p for idx, p in current_cluster}
                median_price = np.median([p for _, p in current_cluster])
                clusters.append((median_price, cluster_dict))
            current_cluster = [(idx, price)]

    # 最后一个簇
    if current_cluster:
        cluster_dict = {idx: p for idx, p in current_cluster}
        median_price = np.median([p for _, p in current_cluster])
        clusters.append((median_price, cluster_dict))

    return clusters


def detect_liquidity_sweep(
    df: pd.DataFrame,
    lookback: int = 5,
    confirmation_bars: int = 2,
) -> pd.DataFrame:
    """
    检测流动性扫荡（Liquidity Sweep）。

    定义：
    - Buyside Sweep: 价格突破 Equal Highs 后，在 confirmation_bars 内回落到该水平以下
    - Sellside Sweep: 价格跌破 Equal Lows 后，在 confirmation_bars 内回升到该水平以上

    这意味着机构利用散户的止损/挂单来填充自己的订单。

    Args:
        df: 含 high, low, equal_high, equal_low, equal_high_level, equal_low_level 列的 DataFrame
        lookback: 回溯查找之前 Equal Highs/Lows 的窗口
        confirmation_bars: 突破后确认反转的 K 线数

    Returns:
        新增列：
        - liquidity_sweep: 'buyside' / 'sellside' / None
        - sweep_level: 被扫荡的价格水平
    """
    df = df.copy()
    n = len(df)

    df["liquidity_sweep"] = None
    df["sweep_level"] = np.nan

    for i in range(lookback + confirmation_bars, n):
        current_idx = df.index[i]

        # 检查之前是否存在 Equal Highs
        prev_window = df.iloc[i - lookback - confirmation_bars : i - confirmation_bars]
        prev_equal_highs = prev_window[prev_window["equal_high"] == True]

        if not prev_equal_highs.empty:
            eq_high_level = prev_equal_highs["equal_high_level"].iloc[-1]
            # 是否在之前突破了该水平
            breakout_window = df.iloc[i - confirmation_bars : i + 1]
            broke_above = (breakout_window["high"] > eq_high_level).any()
            closed_below = df["close"].iloc[i] < eq_high_level

            if broke_above and closed_below:
                df.at[current_idx, "liquidity_sweep"] = "buyside"
                df.at[current_idx, "sweep_level"] = eq_high_level

        # 检查之前是否存在 Equal Lows
        prev_equal_lows = prev_window[prev_window["equal_low"] == True]
        if not prev_equal_lows.empty:
            eq_low_level = prev_equal_lows["equal_low_level"].iloc[-1]
            breakout_window = df.iloc[i - confirmation_bars : i + 1]
            broke_below = (breakout_window["low"] < eq_low_level).any()
            closed_above = df["close"].iloc[i] > eq_low_level

            if broke_below and closed_above:
                df.at[current_idx, "liquidity_sweep"] = "sellside"
                df.at[current_idx, "sweep_level"] = eq_low_level

    return df


def get_recent_sweep(df: pd.DataFrame, lookback: int = 10) -> Optional[str]:
    """
    获取最近一次流动性扫荡的方向。

    Returns:
        'buyside' / 'sellside' / None
    """
    recent = df[df["liquidity_sweep"].notna()].tail(lookback)
    if recent.empty:
        return None
    return recent["liquidity_sweep"].iloc[-1]


def has_recent_sweep(df: pd.DataFrame, direction: str, lookback: int = 10) -> bool:
    """
    检查最近是否有指定方向的流动性扫荡。
    """
    recent = df.tail(lookback)
    return (recent["liquidity_sweep"] == direction).any()
