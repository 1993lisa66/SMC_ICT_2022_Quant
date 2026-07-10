"""
核心策略信号生成模块 — ICT 2022 Model

完整的入场/出场信号生成流水线：
1. 1H Bias 判断 → 市场偏向（LONG/SHORT/NEUTRAL）
2. 5m 指标计算 → 全部 SMC 指标
3. Killzone 标注 → 时间过滤
4. Confluence 评分 → 0-5 分综合评分
5. 入场信号生成 → 分数达标 + 方向匹配
6. 风险参数计算 → SL/TP/R:R/仓位
7. 信号过滤 → 满足最小 R:R 的信号
"""

import pandas as pd
import numpy as np
from typing import Optional, Dict, List

from src.utils import calc_atr, mark_killzone, calc_rr_ratio
from src.indicators import (
    detect_fvg,
    detect_swings,
    detect_bos_choch,
    detect_order_blocks,
    detect_equal_highs_lows,
    detect_liquidity_sweep,
    detect_displacement,
    detect_pin_bars,
    detect_engulfing,
    detect_rejection,
)
from src.strategy.bias import determine_bias, get_bias_details
from src.strategy.confluence import score_confluence, generate_entry_signals
from src.strategy.risk import calculate_trade_params, validate_trade

from config.settings import (
    SWING_LENGTH,
    FVG_MIN_GAP_PCT,
    DISPLACEMENT_MIN_BARS,
    DISPLACEMENT_ATR_MULT,
    EQUAL_HIGHS_LOWS_TOLERANCE,
    MIN_CONFLUENCE_SCORE,
    MIN_RISK_REWARD_RATIO,
    INITIAL_CAPITAL,
)


# ============================================================
# 完整流水线
# ============================================================

def generate_signals(
    df_1h: pd.DataFrame,
    df_5m: pd.DataFrame,
    capital: float = INITIAL_CAPITAL,
    min_confluence: int = MIN_CONFLUENCE_SCORE,
    min_rr: float = MIN_RISK_REWARD_RATIO,
    verbose: bool = True,
) -> Dict:
    """
    生成完整的入场/出场信号。

    这是 Phase 3 的核心函数，整合了所有子模块。

    Pipeline:
    1. 计算 5m 上所有 SMC 指标
    2. 计算 1H Bias
    3. 标注 Killzone
    4. Confluence 评分
    5. 生成入场信号
    6. 计算交易参数
    7. 过滤有效信号

    Args:
        df_1h: 1H OHLC DataFrame，索引为 DatetimeIndex
        df_5m: 5m OHLC DataFrame，索引为 DatetimeIndex
        capital: 账户资金
        min_confluence: 最低 Confluence 分数
        min_rr: 最低盈亏比
        verbose: 是否打印进度信息

    Returns:
        {
            "bias": 1H 偏向信息,
            "df_5m_enriched": 增强后的5m DataFrame（含所有指标+信号列）,
            "signals": 入场信号 DataFrame,
            "summary": 信号汇总信息,
        }
    """
    if verbose:
        print("=" * 60)
        print("Phase 3: 核心策略信号生成")
        print("=" * 60)

    # ========================================
    # Step 1: 计算 5m 全部 SMC 指标
    # ========================================
    if verbose:
        print("\n[Step 1] 计算 5m SMC 指标...")

    df_5m = df_5m.copy()

    # 1.1 ATR
    df_5m["atr"] = calc_atr(df_5m, period=14)
    if verbose:
        print(f"  ✓ ATR 计算完成")

    # 1.2 FVG
    df_5m = detect_fvg(df_5m, min_gap_pct=FVG_MIN_GAP_PCT)

    # 1.3 Swings
    df_5m = detect_swings(df_5m, swing_length=SWING_LENGTH)

    # 1.4 BOS/CHOCH
    df_5m = detect_bos_choch(df_5m)

    # 1.5 Order Blocks
    df_5m = detect_order_blocks(df_5m)

    # 1.6 Liquidity + Sweep
    df_5m = detect_equal_highs_lows(
        df_5m, tolerance=EQUAL_HIGHS_LOWS_TOLERANCE, min_bars=2, lookback=15
    )
    df_5m = detect_liquidity_sweep(df_5m, lookback=5)

    # 1.7 Displacement
    df_5m = detect_displacement(
        df_5m, atr_col="atr", min_bars=DISPLACEMENT_MIN_BARS,
        atr_mult=DISPLACEMENT_ATR_MULT,
    )

    # 1.8 Candles
    df_5m = detect_pin_bars(df_5m)
    df_5m = detect_engulfing(df_5m)
    df_5m = detect_rejection(df_5m)

    if verbose:
        print(f"  ✓ 全部 SMC 指标计算完成 ({len(df_5m.columns)} 列)")

    # ========================================
    # Step 2: 计算 1H Bias
    # ========================================
    if verbose:
        print("\n[Step 2] 计算 1H Bias...")

    bias_info = get_bias_details(df_1h.copy())
    bias_direction = bias_info["bias"]

    if verbose:
        print(f"  Bias 方向: {bias_direction}")
        print(f"  最近 BOS: {bias_info['recent_bos']}, 最近 CHOCH: {bias_info['recent_choch']}")
        print(f"  Higher Lows: {bias_info['higher_lows']}, Lower Highs: {bias_info['lower_highs']}")
        print(f"  Swings: H={bias_info['swing_high_count']} L={bias_info['swing_low_count']}")
        print(f"  BOS={bias_info['bos_count']}, CHOCH={bias_info['choch_count']}")

    if bias_direction == "NEUTRAL":
        if verbose:
            print("\n  ⚠️ Bias 为 NEUTRAL，不生成信号。")
        return {
            "bias": bias_info,
            "df_5m_enriched": df_5m,
            "signals": pd.DataFrame(),
            "summary": {"total_signals": 0, "reason": "BIAS_NEUTRAL"},
        }

    # ========================================
    # Step 3: 标注 Killzone
    # ========================================
    if verbose:
        print("\n[Step 3] 标注 Killzone...")

    # 确保有 timestamp 列供 mark_killzone 使用
    df_5m = _prepare_killzone(df_5m)

    killzone_count = df_5m["is_killzone"].sum()
    if verbose:
        print(f"  Killzone 内的 K 线: {killzone_count}/{len(df_5m)} "
              f"({killzone_count/len(df_5m)*100:.1f}%)")

    # ========================================
    # Step 4: Confluence 评分
    # ========================================
    if verbose:
        print("\n[Step 4] 计算 Confluence 评分...")

    df_5m = score_confluence(df_5m, bias_direction)

    score_dist = df_5m["confluence_score"].value_counts().sort_index()
    if verbose:
        print(f"  评分分布: {dict(score_dist)}")

    # ========================================
    # Step 5: 生成入场信号
    # ========================================
    if verbose:
        print(f"\n[Step 5] 生成入场信号 (阈值≥{min_confluence})...")

    df_5m = generate_entry_signals(df_5m, bias_direction, min_confluence)

    raw_signals = df_5m[df_5m["entry_valid"] == True]
    if verbose:
        print(f"  原始入场信号: {len(raw_signals)} 个")

    # ========================================
    # Step 6: 计算交易参数并过滤
    # ========================================
    if verbose:
        print(f"\n[Step 6] 计算 SL/TP/R:R 并过滤 (最低R:R={min_rr})...")

    signals_list = []

    for idx in raw_signals.index:
        entry_pos = df_5m.index.get_loc(idx)

        trade_params = calculate_trade_params(
            df_5m, entry_pos, bias_direction, capital,
        )

        if trade_params is None:
            continue  # R:R 不达标，或止损止盈不合法

        # 额外验证 R:R
        is_valid, msg = validate_trade(
            trade_params["entry_price"],
            trade_params["stop_loss"],
            trade_params["tp1"],
            trade_params["tp2"],
            bias_direction,
            min_rr,
        )

        if not is_valid:
            continue

        # 汇总信号信息
        row = df_5m.loc[idx]
        signals_list.append({
            "timestamp": idx,
            "direction": bias_direction,
            "entry_price": trade_params["entry_price"],
            "stop_loss": trade_params["stop_loss"],
            "tp1": trade_params["tp1"],
            "tp2": trade_params["tp2"],
            "rr1": trade_params["rr1"],
            "rr2": trade_params["rr2"],
            "risk_amount": trade_params["risk_amount"],
            "position_size": trade_params["position_size"],
            "confluence_score": int(row.get("confluence_score", 0)),
            "confluence_details": row.get("confluence_details", ""),
            "stop_type": trade_params["stop_type"],
            "tp_method": trade_params["tp_method"],
            "is_killzone": bool(row.get("is_killzone", False)),
            "killzone_name": row.get("killzone_name", ""),
        })

    if verbose:
        print(f"  有效信号: {len(signals_list)} 个（已过滤 R:R<{min_rr}）")

    # ========================================
    # Step 7: 构建信号 DataFrame
    # ========================================
    signals_df = pd.DataFrame(signals_list)
    if not signals_df.empty:
        signals_df.set_index("timestamp", inplace=True)
        signals_df.sort_index(inplace=True)

    # 汇总信息
    summary = {
        "total_signals": len(signals_list),
        "bias_direction": bias_direction,
        "min_confluence": min_confluence,
        "min_rr": min_rr,
        "capital": capital,
        "raw_entry_signals": len(raw_signals),
        "killzone_coverage": f"{killzone_count}/{len(df_5m)}",
    }

    if not signals_df.empty:
        summary.update({
            "avg_confluence": round(signals_df["confluence_score"].mean(), 2),
            "avg_rr_tp2": round(signals_df["rr2"].mean(), 2),
            "max_confluence": int(signals_df["confluence_score"].max()),
            "signals_in_killzone": int((signals_df["is_killzone"] == True).sum()),
            "stop_types": signals_df["stop_type"].value_counts().to_dict(),
            "tp_methods": signals_df["tp_method"].value_counts().to_dict(),
        })

    if verbose:
        if not signals_df.empty:
            avg_rr = signals_df['rr2'].mean()
            print(f"\n  信号方向: {signals_df['direction'].value_counts().to_dict()}")
            print(f"  平均 Confluence: {signals_df['confluence_score'].mean():.1f}")
            print(f"  平均 R:R (TP2): {avg_rr:.2f}")
            print(f"  Killzone 内: {(signals_df['is_killzone']==True).sum()}/{len(signals_df)}")

        print(f"\n{'=' * 60}")
        print(f"Phase 3 信号生成完成: {summary['total_signals']} 个有效信号")
        print(f"Bias: {bias_direction}, 平均评分: {summary.get('avg_confluence', 'N/A')}")
        print(f"{'=' * 60}")

    return {
        "bias": bias_info,
        "df_5m_enriched": df_5m,
        "signals": signals_df,
        "summary": summary,
    }


# ============================================================
# 便捷接口
# ============================================================

def quick_signals(
    df_1h: pd.DataFrame,
    df_5m: pd.DataFrame,
) -> pd.DataFrame:
    """
    快速获取信号 DataFrame，忽略详细信息。

    Returns:
        仅返回信号 DataFrame
    """
    result = generate_signals(df_1h, df_5m, verbose=False)
    return result["signals"]


def signal_summary(result: Dict) -> str:
    """
    将 generate_signals() 的结果格式化输出。
    """
    lines = []
    lines.append("=" * 70)
    lines.append("  ICT 2022 SMC 策略 — 信号报告")
    lines.append("=" * 70)

    bias = result["bias"]
    lines.append(f"\n  1H Bias: {bias['bias']}")
    lines.append(f"     - 最近 BOS: {bias['recent_bos']}")
    lines.append(f"     - 最近 CHOCH: {bias['recent_choch']}")
    lines.append(f"     - Higher Lows: {bias['higher_lows']}")
    lines.append(f"     - Lower Highs: {bias['lower_highs']}")

    summary = result["summary"]
    lines.append(f"\n  信号总数: {summary['total_signals']}")
    if summary["total_signals"] > 0:
        lines.append(f"     - 平均 Confluence: {summary.get('avg_confluence', 'N/A')}")
        lines.append(f"     - 平均 R:R (TP2): {summary.get('avg_rr_tp2', 'N/A')}")
        lines.append(f"     - Killzone 内: {summary.get('signals_in_killzone', 0)}")

    signals = result["signals"]
    if not signals.empty:
        lines.append(f"\n  --- 最近 10 个信号 ---")
        recent = signals.tail(10)
        for idx, row in recent.iterrows():
            lines.append(
                f"  {idx} | {row['direction']:>5} | "
                f"Entry={row['entry_price']:.2f} | "
                f"SL={row['stop_loss']:.2f} | "
                f"TP2={row['tp2']:.2f} | "
                f"R:R={row['rr2']:.1f} | "
                f"Score={row['confluence_score']}"
            )

    lines.append("\n" + "=" * 70)
    return "\n".join(lines)


# ============================================================
# 内部辅助
# ============================================================

def _prepare_killzone(df: pd.DataFrame) -> pd.DataFrame:
    """
    准备 Killzone 标记。
    如果 DataFrame 使用 DatetimeIndex 而非 timestamp 列，则先创建 timestamp 列。
    """
    if "is_killzone" in df.columns:
        return df

    # 如果有 timestamp 列，直接用
    if "timestamp" in df.columns:
        return mark_killzone(df, time_col="timestamp")

    # 使用 DatetimeIndex 作为时间源
    if isinstance(df.index, pd.DatetimeIndex):
        df = df.copy()
        df["timestamp"] = df.index
        df = mark_killzone(df, time_col="timestamp")
        # 不删除 timestamp 列，后续可能用到
        return df

    # 兜底：全部标记为非 Killzone
    df = df.copy()
    df["is_killzone"] = False
    df["killzone_name"] = ""
    df["killzone_priority"] = 0
    return df
