"""
Confluence 评分系统 — ICT 2022 Model

基于5m时间框架，对每根K线计算Confluence评分（0-5分）：

| 条件                          | 权重 | 说明                              |
|------------------------------|------|-----------------------------------|
| Liquidity Sweep              | 1分  | 扫荡Equal Highs/Lows              |
| BOS/MSS + Displacement       | 1分  | 结构确认 + 强势移动                |
| 价格回撤到 OB+FVG 重叠区      | 1分  | 入场区域确认                       |
| Killzone 时段                | 1分  | London 或 NY Killzone            |
| 蜡烛确认                      | 1分  | Pin Bar / Engulfing / Rejection  |

总分 >= MIN_CONFLUENCE_SCORE 且方向匹配 1H Bias 时生成入场信号。
"""

import pandas as pd
import numpy as np
from typing import Optional, Tuple

from config.settings import CONFLUENCE_CONDITIONS, MIN_CONFLUENCE_SCORE
from src.utils import is_killzone
from src.indicators.fvg import fvg_overlap_with_ob


def score_confluence(df_5m: pd.DataFrame, bias_direction: str) -> pd.DataFrame:
    """
    对每根5m K线计算Confluence评分。

    注意：此函数假定 df_5m 已经计算了所有 SMC 指标和 Killzone 标注。

    Args:
        df_5m: 包含所有SMC指标列的5m DataFrame
        bias_direction: 1H Bias 方向 ("LONG" / "SHORT")

    Returns:
        新增列：
        - confluence_score: 0-5 的总分
        - confluence_details: 各项条件的命中情况（字典字符串）
        - c_liquidity_sweep: 条件1是否命中
        - c_bos_displacement: 条件2是否命中
        - c_ob_fvg_overlap: 条件3是否命中
        - c_killzone: 条件4是否命中
        - c_candle: 条件5是否命中
    """
    df = df_5m.copy()
    n = len(df)

    # 确定匹配方向
    sweep_direction = "sellside" if bias_direction == "LONG" else "buyside"
    bos_direction = "bullish" if bias_direction == "LONG" else "bearish"
    choch_direction = "bullish" if bias_direction == "LONG" else "bearish"
    candle_direction = "bullish" if bias_direction == "LONG" else "bearish"

    # 初始化评分列
    df["confluence_score"] = 0
    df["c_liquidity_sweep"] = False
    df["c_bos_displacement"] = False
    df["c_ob_fvg_overlap"] = False
    df["c_killzone"] = False
    df["c_candle"] = False
    df["confluence_details"] = ""

    for i in range(n):
        score = 0
        details = []
        row = df.iloc[i]
        current_idx = df.index[i]

        # ---- 条件1: Liquidity Sweep（回溯5根K线） ----
        lookback_start = max(0, i - 5)
        recent_window = df.iloc[lookback_start : i + 1]

        has_sweep = _check_recent_sweep(recent_window, sweep_direction)
        if has_sweep:
            score += CONFLUENCE_CONDITIONS["liquidity_sweep"]["weight"]
            df.at[current_idx, "c_liquidity_sweep"] = True
            details.append("liquidity_sweep")

        # ---- 条件2: BOS/MSS + Displacement（回溯5根K线） ----
        has_bos = _check_recent_bos(recent_window, bos_direction)
        has_choch = _check_recent_choch(recent_window, choch_direction)
        has_displacement = _check_recent_displacement(recent_window, bos_direction)

        if (has_bos or has_choch) and has_displacement:
            score += CONFLUENCE_CONDITIONS["bos_mss_displacement"]["weight"]
            df.at[current_idx, "c_bos_displacement"] = True
            details.append("bos_displacement")

        # ---- 条件3: OB+FVG 重叠区（当前K线附近） ----
        has_overlap = _check_ob_fvg_overlap(df, i)
        if has_overlap:
            score += CONFLUENCE_CONDITIONS["ob_fvg_overlap"]["weight"]
            df.at[current_idx, "c_ob_fvg_overlap"] = True
            details.append("ob_fvg_overlap")

        # ---- 条件4: Killzone 时段 ----
        in_kz = _check_killzone_at(df, i)
        if in_kz:
            score += CONFLUENCE_CONDITIONS["killzone"]["weight"]
            df.at[current_idx, "c_killzone"] = True
            details.append("killzone")

        # ---- 条件5: 蜡烛确认 ----
        has_candle = _check_candle_at(df, i, candle_direction)
        if has_candle:
            score += CONFLUENCE_CONDITIONS["candle_confirmation"]["weight"]
            df.at[current_idx, "c_candle"] = True
            details.append("candle_confirmation")

        df.at[current_idx, "confluence_score"] = score
        df.at[current_idx, "confluence_details"] = ",".join(details)

    return df


def generate_entry_signals(
    df_5m: pd.DataFrame,
    bias_direction: str,
    min_score: int = MIN_CONFLUENCE_SCORE,
) -> pd.DataFrame:
    """
    根据 Confluence 评分生成入场信号。

    Args:
        df_5m: 包含 confluence_score 列的 DataFrame
        bias_direction: 1H Bias方向
        min_score: 最低入场分数

    Returns:
        新增列：
        - entry_signal: 'LONG' / 'SHORT' / None
        - entry_valid: 是否为有效入场点
    """
    df = df_5m.copy()

    if bias_direction == "NEUTRAL":
        df["entry_signal"] = None
        df["entry_valid"] = False
        return df

    df["entry_signal"] = None
    df["entry_valid"] = False

    # 方向映射
    signal_label = bias_direction  # "LONG" or "SHORT"

    signal_mask = df["confluence_score"] >= min_score
    df.loc[signal_mask, "entry_signal"] = signal_label
    df.loc[signal_mask, "entry_valid"] = True

    return df


# ============================================================
# 内部辅助函数
# ============================================================

def _check_recent_sweep(window: pd.DataFrame, direction: str) -> bool:
    """检查窗口内是否有指定方向的Liquidity Sweep。"""
    if "liquidity_sweep" not in window.columns:
        return False
    return (window["liquidity_sweep"] == direction).any()


def _check_recent_bos(window: pd.DataFrame, direction: str) -> bool:
    """检查窗口内是否有指定方向的BOS。"""
    if "bos_signal" not in window.columns:
        return False
    return (window["bos_signal"] == direction).any()


def _check_recent_choch(window: pd.DataFrame, direction: str) -> bool:
    """检查窗口内是否有指定方向的CHOCH。"""
    if "choch_signal" not in window.columns:
        return False
    return (window["choch_signal"] == direction).any()


def _check_recent_displacement(window: pd.DataFrame, direction: str) -> bool:
    """检查窗口内是否有指定方向的Displacement。"""
    if "displacement" not in window.columns:
        return False
    return (window["displacement"] == direction).any()


def _check_ob_fvg_overlap(df: pd.DataFrame, i: int) -> bool:
    """
    检查当前位置是否有活跃 OB 与 FVG 重叠。
    活跃 = 未被触及(mitigated)的 OB 和 FVG。
    """
    current_idx = df.index[i]

    if "ob_active" not in df.columns or "fvg_active" not in df.columns:
        return False

    # 获取当前之前的活跃 OB
    before_idx = df.index[: i + 1]
    active_obs = df.loc[before_idx]
    active_obs = active_obs[active_obs["ob_active"] == True]

    if active_obs.empty:
        return False

    # 获取当前之前的活跃 FVG
    active_fvgs = df.loc[before_idx]
    active_fvgs = active_fvgs[active_fvgs["fvg_active"] == True]

    if active_fvgs.empty:
        return False

    # 检查是否有 OB 和 FVG 重叠
    for _, ob_row in active_obs.iterrows():
        ob_top = ob_row.get("ob_top", np.nan)
        ob_bottom = ob_row.get("ob_bottom", np.nan)
        if np.isnan(ob_top) or np.isnan(ob_bottom):
            continue

        for _, fvg_row in active_fvgs.iterrows():
            fvg_top = fvg_row.get("fvg_top", np.nan)
            fvg_bottom = fvg_row.get("fvg_bottom", np.nan)
            if np.isnan(fvg_top) or np.isnan(fvg_bottom):
                continue

            overlap_top = min(ob_top, fvg_top)
            overlap_bottom = max(ob_bottom, fvg_bottom)

            if overlap_top > overlap_bottom:
                return True

    return False


def _check_killzone_at(df: pd.DataFrame, i: int) -> bool:
    """检查当前K线是否在Killzone内。"""
    row = df.iloc[i]
    if "is_killzone" in df.columns:
        return bool(row.get("is_killzone", False))

    # fallback: 使用 timestamp
    if "timestamp" in df.columns or df.index.name == "timestamp":
        from src.utils import is_killzone as _is_kz
        ts = row.name if df.index.name == "timestamp" else row["timestamp"]
        in_zone, _, _ = _is_kz(pd.Timestamp(ts).to_pydatetime())
        return in_zone

    return False


def _check_candle_at(df: pd.DataFrame, i: int, direction: str) -> bool:
    """检查当前K线是否有蜡烛形态确认。"""
    row = df.iloc[i]

    checks = []
    if "pin_bar" in df.columns:
        checks.append(row.get("pin_bar") == direction)
    if "engulfing" in df.columns:
        checks.append(row.get("engulfing") == direction)
    if "rejection" in df.columns:
        checks.append(row.get("rejection") == direction)

    return any(checks)
