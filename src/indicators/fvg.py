"""
FVG (Fair Value Gap) — 公允价值缺口识别

基于 ICT 2022 Model：三根K线中，第一根和第三根之间有价格缺口未被第二根覆盖，
表示市场价格的低效区间，价格倾向于回补该缺口。

上 FVG（Bullish）：low[2] > high[0] — 缺口在价格上方
下 FVG（Bearish）：high[0] > low[2] — 缺口在价格下方
"""

import pandas as pd
import numpy as np
from typing import Tuple, Optional

from config.settings import FVG_MIN_GAP_PCT


def detect_fvg(df: pd.DataFrame, min_gap_pct: float = FVG_MIN_GAP_PCT) -> pd.DataFrame:
    """
    检测 Fair Value Gap。

    Args:
        df: 含 open, high, low, close 列的 DataFrame
        min_gap_pct: 最小缺口百分比，低于此值的缺口将被忽略

    Returns:
        新增列：
        - fvg_type: 'bullish' / 'bearish' / None
        - fvg_top, fvg_bottom: FVG 区域上下边界
        - fvg_gap_pct: 缺口百分比
        - fvg_active: 该 FVG 是否仍有效（未被价格触及）
    """
    df = df.copy()

    # 上 FVG (Bullish FVG): 第三根最低 > 第一根最高
    bullish_condition = df["low"].shift(0) > df["high"].shift(2)

    # 下 FVG (Bearish FVG): 第三根最高 < 第一根最低
    bearish_condition = df["high"].shift(0) < df["low"].shift(2)

    # 初始化
    df["fvg_type"] = None
    df["fvg_top"] = np.nan
    df["fvg_bottom"] = np.nan
    df["fvg_gap_pct"] = np.nan
    df["fvg_active"] = False

    # Bullish FVG: 缺口区域 = [low[0], high[2]] （价格下方区域）
    df.loc[bullish_condition, "fvg_type"] = "bullish"
    df.loc[bullish_condition, "fvg_top"] = df.loc[bullish_condition, "low"].shift(0)
    df.loc[bullish_condition, "fvg_bottom"] = df.loc[bullish_condition, "high"].shift(2)

    # Bearish FVG: 缺口区域 = [high[0], low[2]] （价格上方区域）
    df.loc[bearish_condition, "fvg_type"] = "bearish"
    df.loc[bearish_condition, "fvg_top"] = df.loc[bearish_condition, "low"].shift(2)
    df.loc[bearish_condition, "fvg_bottom"] = df.loc[bearish_condition, "high"].shift(0)

    # 计算缺口百分比
    valid_mask = df["fvg_type"].notna()
    if valid_mask.any():
        fvg_size = abs(df.loc[valid_mask, "fvg_top"] - df.loc[valid_mask, "fvg_bottom"])
        df.loc[valid_mask, "fvg_gap_pct"] = (
            fvg_size / df.loc[valid_mask, "fvg_bottom"] * 100
        )

    # 过滤最小缺口
    small_gap_mask = df["fvg_gap_pct"].notna() & (df["fvg_gap_pct"] < min_gap_pct)
    df.loc[small_gap_mask, ["fvg_type", "fvg_top", "fvg_bottom", "fvg_gap_pct"]] = (
        None, np.nan, np.nan, np.nan
    )

    # 标记 FVG 是否被价格触及（Mitigation）
    df = _mark_fvg_mitigation(df)

    return df


def _mark_fvg_mitigation(df: pd.DataFrame) -> pd.DataFrame:
    """
    标记每个 FVG 是否已被后续价格触及（Mitigated）。
    一旦价格进入 FVG 区域，该 FVG 即失效。
    """
    df = df.copy()
    df["fvg_active"] = False

    fvg_indices = df.index[df["fvg_type"].notna()]

    for idx in fvg_indices:
        fvg_top = df.at[idx, "fvg_top"]
        fvg_bottom = df.at[idx, "fvg_bottom"]
        fvg_type = df.at[idx, "fvg_type"]

        if np.isnan(fvg_top) or np.isnan(fvg_bottom):
            continue

        # 找该 FVG 之后的价格
        later_mask = df.index > idx
        later = df.loc[later_mask]

        if fvg_type == "bullish":
            # Bullish FVG 被价格下跌触及
            mitigated = (later["low"] <= fvg_top).any()
        else:
            # Bearish FVG 被价格上涨触及
            mitigated = (later["high"] >= fvg_bottom).any()

        df.at[idx, "fvg_active"] = not mitigated

    return df


def get_active_fvgs(df: pd.DataFrame, at_index=None) -> pd.DataFrame:
    """
    获取当前所有激活（未被触及）的 FVG。

    Args:
        df: 含 fvg_* 列的 DataFrame
        at_index: 若指定，只返回该索引之前且仍然有效的 FVG

    Returns:
        筛选后的 DataFrame
    """
    if at_index is not None:
        df = df.loc[:at_index]
    return df[df["fvg_active"] == True].copy()


def fvg_overlap_with_ob(
    df: pd.DataFrame, ob_top_col: str, ob_bottom_col: str, at_index=None
) -> Tuple[bool, Optional[float], Optional[float]]:
    """
    判断当前是否有 FVG 与 Order Block 重叠。

    Returns:
        (has_overlap, overlap_top, overlap_bottom)
    """
    active_fvgs = get_active_fvgs(df, at_index)
    if active_fvgs.empty:
        return False, None, None

    if at_index is not None and at_index in df.index:
        ob_top = df.at[at_index, ob_top_col] if ob_top_col in df.columns else np.nan
        ob_bottom = df.at[at_index, ob_bottom_col] if ob_bottom_col in df.columns else np.nan
    else:
        ob_top, ob_bottom = np.nan, np.nan

    if np.isnan(ob_top) or np.isnan(ob_bottom):
        return False, None, None

    # 检查每个活跃 FVG 是否与 OB 区间重叠
    for _, row in active_fvgs.iterrows():
        fvg_top = row["fvg_top"]
        fvg_bottom = row["fvg_bottom"]

        overlap_top = min(fvg_top, ob_top)
        overlap_bottom = max(fvg_bottom, ob_bottom)

        if overlap_top > overlap_bottom:
            return True, overlap_top, overlap_bottom

    return False, None, None
