"""
蜡烛形态确认检测

基于 ICT 2022 Model 入场 Confluence 条件第 5 项：
- Pin Bar（锤子线/倒锤子线）：长影线，小实体
- Engulfing（吞没形态）：后一根完全吞没前一根
- Rejection（拒绝确认）：价格触及某区域后反向

这些形态在 OB/FVG 重叠区出现时作为入场确认信号。
"""

import pandas as pd
import numpy as np
from typing import Optional

from config.settings import PIN_BAR_BODY_RATIO, PIN_BAR_NOSE_RATIO


def detect_pin_bars(
    df: pd.DataFrame,
    body_ratio: float = PIN_BAR_BODY_RATIO,
    nose_ratio: float = PIN_BAR_NOSE_RATIO,
) -> pd.DataFrame:
    """
    检测 Pin Bar 形态。

    Bullish Pin Bar（锤子线）：
    - 下影线占总长度 ≥ nose_ratio
    - 实体 ≤ body_ratio × 总长度
    - 收盘 > 开盘（或接近）

    Bearish Pin Bar（倒锤子线）：
    - 上影线占总长度 ≥ nose_ratio
    - 实体 ≤ body_ratio × 总长度

    Args:
        df: 含 open, high, low, close 列的 DataFrame
        body_ratio: 实体占 K 线总长度的最大比例
        nose_ratio: 影线（鼻子）占 K 线总长度的最小比例

    Returns:
        新增列：
        - pin_bar: 'bullish' / 'bearish' / None
        - pin_bar_strength: 0-1 之间的质量评分
    """
    df = df.copy()

    total_range = df["high"] - df["low"]
    body = abs(df["close"] - df["open"])
    upper_wick = df["high"] - df[["open", "close"]].max(axis=1)
    lower_wick = df[["open", "close"]].min(axis=1) - df["low"]

    # 避免除零
    valid = total_range > 0
    df["pin_bar"] = None
    df["pin_bar_strength"] = 0.0

    if not valid.any():
        return df

    body_pct = body / total_range
    upper_wick_pct = upper_wick / total_range
    lower_wick_pct = lower_wick / total_range

    # Bullish Pin Bar (长下影线)
    bullish_mask = (
        valid
        & (body_pct <= body_ratio)
        & (lower_wick_pct >= nose_ratio)
    )
    df.loc[bullish_mask, "pin_bar"] = "bullish"
    df.loc[bullish_mask, "pin_bar_strength"] = lower_wick_pct[bullish_mask]

    # Bearish Pin Bar (长上影线)
    bearish_mask = (
        valid
        & (body_pct <= body_ratio)
        & (upper_wick_pct >= nose_ratio)
        & (~bullish_mask)  # 避免同时标记
    )
    df.loc[bearish_mask, "pin_bar"] = "bearish"
    df.loc[bearish_mask, "pin_bar_strength"] = upper_wick_pct[bearish_mask]

    return df


def detect_engulfing(df: pd.DataFrame) -> pd.DataFrame:
    """
    检测 Engulfing（吞没形态）。

    Bullish Engulfing：
    - 前一根: 阴线 (close < open)
    - 后一根: 阳线 (close > open)
    - 后一根的实体完全吞没前一根实体

    Bearish Engulfing：
    - 前一根: 阳线
    - 后一根: 阴线
    - 后一根实体完全吞没前一根实体

    Returns:
        新增列：
        - engulfing: 'bullish' / 'bearish' / None
    """
    df = df.copy()

    df["engulfing"] = None

    prev_close = df["close"].shift(1)
    prev_open = df["open"].shift(1)
    prev_body_bottom = df[["close", "open"]].shift(1).min(axis=1)
    prev_body_top = df[["close", "open"]].shift(1).max(axis=1)

    curr_body_bottom = df[["close", "open"]].min(axis=1)
    curr_body_top = df[["close", "open"]].max(axis=1)

    # Bullish Engulfing
    bullish_mask = (
        (prev_close < prev_open)  # 前一根阴线
        & (df["close"] > df["open"])  # 后一根阳线
        & (curr_body_bottom <= prev_body_bottom)  # 完全吞没
        & (curr_body_top >= prev_body_top)
    )

    # Bearish Engulfing
    bearish_mask = (
        (prev_close > prev_open)  # 前一根阳线
        & (df["close"] < df["open"])  # 后一根阴线
        & (curr_body_bottom <= prev_body_bottom)
        & (curr_body_top >= prev_body_top)
    )

    df.loc[bullish_mask, "engulfing"] = "bullish"
    df.loc[bearish_mask, "engulfing"] = "bearish"

    return df


def detect_rejection(
    df: pd.DataFrame,
    fvg_top_col: str = "fvg_top",
    fvg_bottom_col: str = "fvg_bottom",
    ob_top_col: str = "ob_top",
    ob_bottom_col: str = "ob_bottom",
    tolerance: float = 0.002,
) -> pd.DataFrame:
    """
    检测 Rejection（价格拒绝确认）。

    价格触及 OB/FVG 区域后，该 K 线收盘在该区域之外并表示反转方向。
    这是入场前最后的确认信号。

    Returns:
        新增列：
        - rejection: 'bullish' / 'bearish' / None
        - rejection_zone: 拒绝的区域类型（'fvg' / 'ob' / 'both'）
    """
    df = df.copy()

    df["rejection"] = None
    df["rejection_zone"] = None

    for i in range(len(df)):
        low = df["low"].iloc[i]
        high = df["high"].iloc[i]
        close = df["close"].iloc[i]
        open_ = df["open"].iloc[i]

        # 检查是否触及 OB 或 FVG 区域
        touching_zone = None
        zone_top, zone_bottom = np.nan, np.nan

        # FVG 区域
        fvg_t = df[fvg_top_col].iloc[i] if fvg_top_col in df.columns else np.nan
        fvg_b = df[fvg_bottom_col].iloc[i] if fvg_bottom_col in df.columns else np.nan

        if not np.isnan(fvg_t) and not np.isnan(fvg_b):
            if low <= fvg_t + (fvg_t * tolerance) and high >= fvg_b - (fvg_b * tolerance):
                touching_zone = "fvg"
                zone_top, zone_bottom = fvg_t, fvg_b

        # OB 区域
        ob_t = df[ob_top_col].iloc[i] if ob_top_col in df.columns else np.nan
        ob_b = df[ob_bottom_col].iloc[i] if ob_bottom_col in df.columns else np.nan

        if not np.isnan(ob_t) and not np.isnan(ob_b):
            if low <= ob_t and high >= ob_b:
                touching_zone = "ob" if touching_zone is None else "both"
                if touching_zone == "ob":
                    zone_top, zone_bottom = ob_t, ob_b

        if touching_zone is None:
            continue

        # 判断拒绝方向
        zone_mid = (zone_top + zone_bottom) / 2
        if close > zone_mid and close > open_:
            df.at[df.index[i], "rejection"] = "bullish"
            df.at[df.index[i], "rejection_zone"] = touching_zone
        elif close < zone_mid and close < open_:
            df.at[df.index[i], "rejection"] = "bearish"
            df.at[df.index[i], "rejection_zone"] = touching_zone

    return df


def has_candle_confirmation(
    df: pd.DataFrame,
    direction: str,
    idx=None,
) -> bool:
    """
    综合检查是否有蜡烛形态确认。

    Args:
        direction: 'bullish' / 'bearish'
        idx: 检查指定索引位置，None 则检查最后一根

    Returns:
        如 Pin Bar / Engulfing / Rejection 任一成立即返回 True
    """
    if idx is None:
        row = df.iloc[-1]
    elif isinstance(idx, int):
        row = df.iloc[idx]
    else:
        row = df.loc[idx]

    checks = []

    # Pin Bar
    if "pin_bar" in df.columns:
        checks.append(row.get("pin_bar") == direction)

    # Engulfing
    if "engulfing" in df.columns:
        checks.append(row.get("engulfing") == direction)

    # Rejection
    if "rejection" in df.columns:
        checks.append(row.get("rejection") == direction)

    return any(checks)
