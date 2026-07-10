"""
Order Block (订单块) 检测

基于 ICT 2022 Model：
- Bullish OB: 价格最后下跌的 K 线（在 Swing Low 之前），表示机构买盘区域
- Bearish OB: 价格最后上涨的 K 线（在 Swing High 之前），表示机构卖盘区域

OB 在其高/低点被价格触及后视为 "Mitigated"（已消耗）。
"""

import pandas as pd
import numpy as np
from typing import Optional

from config.settings import OB_MITIGATION_THRESHOLD


def detect_order_blocks(
    df: pd.DataFrame,
) -> pd.DataFrame:
    """
    检测 Order Block。

    逻辑：
    - 在每个 Swing High 之前找最近的 bearish 收盘 K 线 → Bearish OB
    - 在每个 Swing Low 之前找最近的 bullish 收盘 K 线 → Bullish OB

    Args:
        df: 含 open, high, low, close, swing_high, swing_low 列的 DataFrame

    Returns:
        新增列：
        - ob_type: 'bullish' / 'bearish' / None
        - ob_top: OB 上边界
        - ob_bottom: OB 下边界
        - ob_active: 是否有效
        - ob_price: OB 价格区间中值
    """
    df = df.copy()
    n = len(df)

    df["ob_type"] = None
    df["ob_top"] = np.nan
    df["ob_bottom"] = np.nan
    df["ob_price"] = np.nan
    df["ob_active"] = False

    # 找每个 Swing High 前的 Bearish OB
    swing_high_indices = df.index[df["swing_high"] == True]
    for sw_idx in swing_high_indices:
        pos = df.index.get_loc(sw_idx)
        if pos < 1:
            continue

        # 找 Swing High 之前最近的 bearish 收盘 K 线
        ob_idx = _find_prev_bearish_candle(df, pos)
        if ob_idx is not None:
            actual_idx = df.index[ob_idx]
            df.at[actual_idx, "ob_type"] = "bearish"
            df.at[actual_idx, "ob_top"] = df["high"].iloc[ob_idx]
            df.at[actual_idx, "ob_bottom"] = df["low"].iloc[ob_idx]
            df.at[actual_idx, "ob_price"] = (
                df["high"].iloc[ob_idx] + df["low"].iloc[ob_idx]
            ) / 2

    # 找每个 Swing Low 前的 Bullish OB
    swing_low_indices = df.index[df["swing_low"] == True]
    for sw_idx in swing_low_indices:
        pos = df.index.get_loc(sw_idx)
        if pos < 1:
            continue

        # 找 Swing Low 之前最近的 bullish 收盘 K 线
        ob_idx = _find_prev_bullish_candle(df, pos)
        if ob_idx is not None:
            actual_idx = df.index[ob_idx]
            df.at[actual_idx, "ob_type"] = "bullish"
            df.at[actual_idx, "ob_top"] = df["high"].iloc[ob_idx]
            df.at[actual_idx, "ob_bottom"] = df["low"].iloc[ob_idx]
            df.at[actual_idx, "ob_price"] = (
                df["high"].iloc[ob_idx] + df["low"].iloc[ob_idx]
            ) / 2

    # 标记 MITIGATION
    df = _mark_ob_mitigation(df)

    return df


def _find_prev_bearish_candle(df: pd.DataFrame, current_pos: int, lookback: int = 5) -> Optional[int]:
    """找当前位置之前最近的 bearish 收盘 K 线（收盘 < 开盘）。"""
    start = max(0, current_pos - lookback)
    for i in range(current_pos - 1, start - 1, -1):
        if df["close"].iloc[i] < df["open"].iloc[i]:
            return i
    return None


def _find_prev_bullish_candle(df: pd.DataFrame, current_pos: int, lookback: int = 5) -> Optional[int]:
    """找当前位置之前最近的 bullish 收盘 K 线（收盘 > 开盘）。"""
    start = max(0, current_pos - lookback)
    for i in range(current_pos - 1, start - 1, -1):
        if df["close"].iloc[i] > df["open"].iloc[i]:
            return i
    return None


def _mark_ob_mitigation(df: pd.DataFrame) -> pd.DataFrame:
    """
    标记每个 OB 是否已被价格触及（Mitigated）。

    Bullish OB: 价格跌破 OB 低点即被触及
    Bearish OB: 价格突破 OB 高点即被触及
    """
    df = df.copy()
    ob_indices = df.index[df["ob_type"].notna()]

    for idx in ob_indices:
        ob_top = df.at[idx, "ob_top"]
        ob_bottom = df.at[idx, "ob_bottom"]
        ob_type = df.at[idx, "ob_type"]

        if np.isnan(ob_top) or np.isnan(ob_bottom):
            continue

        later = df.loc[df.index > idx]

        if ob_type == "bullish":
            mitigated = (later["low"] <= ob_bottom * (1 + OB_MITIGATION_THRESHOLD)).any()
        else:
            mitigated = (later["high"] >= ob_top * (1 - OB_MITIGATION_THRESHOLD)).any()

        df.at[idx, "ob_active"] = not mitigated

    return df


def get_active_obs(df: pd.DataFrame, at_index=None) -> pd.DataFrame:
    """
    获取当前所有激活（未被触及）的 Order Block。

    Args:
        df: 含 ob_* 列的 DataFrame
        at_index: 只返回该索引之前且仍然有效的 OB
    """
    if at_index is not None:
        df = df.loc[:at_index]
    return df[df["ob_active"] == True].copy()


def get_nearest_ob(
    df: pd.DataFrame, current_price: float, ob_type: str, at_index=None
) -> Optional[dict]:
    """
    获取最接近当前价格的活跃 OB 信息。

    Args:
        df: 含 ob_* 列的 DataFrame
        current_price: 当前价格
        ob_type: 'bullish' / 'bearish'
        at_index: 只考虑该索引之前的 OB

    Returns:
        {'top': float, 'bottom': float, 'price': float, 'index': index} 或 None
    """
    active = get_active_obs(df, at_index)
    active = active[active["ob_type"] == ob_type]

    if active.empty:
        return None

    # 找距离当前价格最近的 OB
    active = active.copy()
    active["distance"] = abs(active["ob_price"] - current_price)
    nearest = active.loc[active["distance"].idxmin()]

    return {
        "top": nearest["ob_top"],
        "bottom": nearest["ob_bottom"],
        "price": nearest["ob_price"],
        "index": nearest.name,
    }
