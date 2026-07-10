"""
ICT 2022 SMC 量化交易系统 — 工具函数模块
包含：Killzone 时间过滤、ATR 计算、仓位计算、斐波那契扩展等。
"""

from datetime import datetime, timezone
from typing import Optional, Tuple

import numpy as np
import pandas as pd

from config.settings import (
    KILLZONES,
    RISK_PER_TRADE_PCT,
    SL_ATR_MULT,
    MIN_RISK_REWARD_RATIO,
    TP_FIB_LEVELS,
)


# ============================================================
# 1. Killzone 时间过滤
# ============================================================

def is_killzone(dt: datetime) -> Tuple[bool, Optional[str], Optional[int]]:
    """
    判断给定的 UTC datetime 是否在 Killzone 时段内。

    Args:
        dt: UTC datetime 对象

    Returns:
        (in_zone, zone_name, priority)
        - in_zone: 是否在 Killzone 内
        - zone_name: Killzone 名称 ("London" / "New_York")，或 None
        - priority: 优先级 (1=最高)，或 None
    """
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)

    t = dt.time()
    for zone_name, cfg in KILLZONES.items():
        start = cfg["start_hour"] * 60 + cfg["start_minute"]
        end = cfg["end_hour"] * 60 + cfg["end_minute"]
        current = t.hour * 60 + t.minute

        if start <= current < end:
            return True, zone_name, cfg["priority"]

    return False, None, None


def mark_killzone(df: pd.DataFrame, time_col: str = "timestamp") -> pd.DataFrame:
    """
    为 DataFrame 中的每根 K 线标注是否在 Killzone 内。

    Args:
        df: 含时间列的 DataFrame
        time_col: 时间列名

    Returns:
        新增三列: is_killzone(bool), killzone_name(str), killzone_priority(int)
    """
    df = df.copy()
    results = df[time_col].apply(
        lambda ts: is_killzone(
            pd.Timestamp(ts).to_pydatetime()
        )
    )
    df["is_killzone"] = results.apply(lambda x: x[0])
    df["killzone_name"] = results.apply(lambda x: x[1] or "")
    df["killzone_priority"] = results.apply(lambda x: x[2] or 0)
    return df


# ============================================================
# 2. ATR 计算
# ============================================================

def calc_atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """
    计算 Average True Range (ATR)。

    Args:
        df: 含 high, low, close 列的 DataFrame
        period: ATR 周期

    Returns:
        ATR 值 Series
    """
    high = df["high"]
    low = df["low"]
    close = df["close"].shift(1)

    tr1 = high - low
    tr2 = (high - close).abs()
    tr3 = (low - close).abs()
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)

    atr = tr.ewm(span=period, adjust=False).mean()
    return atr


# ============================================================
# 3. 仓位计算
# ============================================================

def calc_position_size(
    capital: float,
    entry_price: float,
    stop_price: float,
    risk_pct: float = RISK_PER_TRADE_PCT,
) -> float:
    """
    根据风险百分比计算仓位大小。

    Args:
        capital: 当前账户权益
        entry_price: 入场价格
        stop_price: 止损价格
        risk_pct: 单笔风险比例 (0.01 = 1%)

    Returns:
        仓位大小 (数量单位)
    """
    risk_amount = capital * risk_pct
    stop_distance_pct = abs(entry_price - stop_price) / entry_price

    if stop_distance_pct == 0:
        return 0.0

    position_size = risk_amount / (entry_price * stop_distance_pct)
    return position_size


# ============================================================
# 4. 斐波那契扩展
# ============================================================

def fib_extension(
    start: float,
    end: float,
    retrace: float,
    levels: list = None,
) -> dict:
    """
    计算斐波那契扩展位。

    Args:
        start: 起点价格
        end: 终点价格
        retrace: 回撤点价格
        levels: 扩展位列表，默认 [1.618, 2.618]

    Returns:
        {level: price} 字典
    """
    if levels is None:
        levels = TP_FIB_LEVELS

    diff = abs(end - start)
    direction = 1 if end > start else -1

    result = {}
    for level in levels:
        result[level] = retrace + direction * diff * (level - 1.0)

    return result


# ============================================================
# 5. 风险收益率计算
# ============================================================

def calc_rr_ratio(
    entry_price: float,
    stop_price: float,
    target_price: float,
) -> float:
    """
    计算风险收益率 (Risk:Reward Ratio)。

    Args:
        entry_price: 入场价
        stop_price: 止损价
        target_price: 目标价

    Returns:
        R:R 比率（reward / risk），正数表示有利
    """
    risk = abs(entry_price - stop_price)
    reward = abs(target_price - entry_price)

    if risk == 0:
        return 0.0

    return reward / risk


# ============================================================
# 6. 回撤计算
# ============================================================

def calc_drawdown(equity_curve: pd.Series) -> pd.Series:
    """
    计算回撤序列。

    Args:
        equity_curve: 权益曲线 Series

    Returns:
        回撤百分比 Series（负值表示回撤）
    """
    running_max = equity_curve.cummax()
    drawdown = (equity_curve - running_max) / running_max
    return drawdown


def max_drawdown(equity_curve: pd.Series) -> float:
    """
    计算最大回撤。

    Returns:
        最大回撤百分比（正数）
    """
    dd = calc_drawdown(equity_curve)
    return abs(dd.min())


# ============================================================
# 7. 辅助函数
# ============================================================

def ensure_datetime_index(df: pd.DataFrame, time_col: str = "timestamp") -> pd.DataFrame:
    """确保 DataFrame 有正确的 DatetimeIndex。"""
    df = df.copy()
    if time_col in df.columns:
        df[time_col] = pd.to_datetime(df[time_col])
        df.set_index(time_col, inplace=True)
    return df


def filter_killzone_only(df: pd.DataFrame) -> pd.DataFrame:
    """只保留 Killzone 时段内的 K 线数据。"""
    if "is_killzone" not in df.columns:
        df = mark_killzone(df)
    return df[df["is_killzone"]].copy()
