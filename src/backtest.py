"""
回测引擎 — 自定义多时间框架 ICT 策略回测

与 backtesting.py 的差异：
- 本模块支持 1H + 5M 双时间框架
- SMC 指标预先计算（避免在每个 bar 上重复计算）
- 支持部分止盈、追踪止损等高级出场逻辑
- 多个信号不会重叠开仓
"""

import warnings
from datetime import datetime, timezone
from typing import Optional, Dict, List, Tuple

import numpy as np
import pandas as pd

from src.strategy.signal import generate_signals
from src.utils import calc_drawdown, max_drawdown
from config.settings import INITIAL_CAPITAL, COMMISSION_PCT

warnings.filterwarnings("ignore", category=FutureWarning)


# ============================================================
# 回测核心
# ============================================================

def run_backtest(
    df_1h: pd.DataFrame,
    df_5m: pd.DataFrame,
    capital: float = INITIAL_CAPITAL,
    commission: float = COMMISSION_PCT,
    min_confluence: int = 3,
    min_rr: float = 2.0,
    enable_trailing: bool = True,
    trailing_atr_mult: float = 1.0,
    verbose: bool = True,
) -> Dict:
    """
    运行完整的 ICT SMC 策略回测。

    Pipeline:
    1. 生成交易信号（1H Bias + 5M Confluence）
    2. 逐个信号模拟交易
    3. 执行止损/部分止盈/最终止盈/追踪止损
    4. 计算绩效指标

    Args:
        df_1h: 1H OHLC DataFrame
        df_5m: 5M OHLC DataFrame
        capital: 初始资金
        commission: 手续费比例（0.0004 = 0.04%）
        min_confluence: 最低 Confluence 分数
        min_rr: 最低盈亏比
        enable_trailing: 是否启用追踪止损
        trailing_atr_mult: 追踪止损 ATR 倍数
        verbose: 是否打印进度

    Returns:
        {
            "trades": 每笔交易明细 DataFrame,
            "equity_curve": 权益曲线 DataFrame,
            "metrics": 绩效指标字典,
            "signals": 原始信号 DataFrame,
            "config": 回测配置,
        }
    """
    if verbose:
        print("=" * 60)
        print("ICT 2022 SMC 策略回测")
        print("=" * 60)
        print(f"  1H K线: {len(df_1h)} 条")
        print(f"  5M K线: {len(df_5m)} 条")
        print(f"  初始资金: {capital:,.0f} USDT")
        print(f"  手续费: {commission*100:.2f}%")
        print(f"  最低Confluence: {min_confluence} | 最低R:R: {min_rr}")

    # Step 1: 生成信号
    if verbose:
        print("\n[Step 1] 生成交易信号...")

    result = generate_signals(
        df_1h, df_5m,
        capital=capital,
        min_confluence=min_confluence,
        min_rr=min_rr,
        verbose=False,
    )

    signals = result["signals"]
    df_5m_enriched = result["df_5m_enriched"]
    bias = result["bias"]["bias"]

    if verbose:
        print(f"  Bias: {bias} | 信号数: {len(signals)}")
        if not signals.empty:
            print(f"  信号时段: {signals.index[0]} ~ {signals.index[-1]}")
            print(f"  方向: {signals['direction'].value_counts().to_dict()}")

    if signals.empty:
        return {
            "trades": pd.DataFrame(),
            "equity_curve": pd.DataFrame(),
            "metrics": {
                "total_trades": 0, "win_rate": 0, "profit_factor": 0,
                "total_return_pct": 0, "max_drawdown_pct": 0,
                "avg_rr_achieved": 0, "sharpe_ratio": 0,
                "avg_win": 0, "avg_loss": 0, "avg_pnl": 0,
                "avg_bars_held": 0, "max_win": 0, "max_loss": 0,
                "profitable_trades": 0, "losing_trades": 0,
                "exit_reasons": {}, "direction_breakdown": {},
                "reason": "NO_SIGNALS",
            },
            "signals": signals,
            "config": {"capital": capital, "commission": commission,
                        "min_confluence": min_confluence, "min_rr": min_rr},
        }

    # Step 2: 模拟交易
    if verbose:
        print(f"\n[Step 2] 模拟 {len(signals)} 笔交易...")

    trades, equity_curve = _simulate_trades(
        df_5m=df_5m_enriched,
        signals=signals,
        capital=capital,
        commission=commission,
        enable_trailing=enable_trailing,
        trailing_atr_mult=trailing_atr_mult,
        verbose=verbose,
    )

    # Step 3: 计算指标
    if verbose:
        print(f"\n[Step 3] 计算绩效指标...")

    metrics = _calculate_metrics(trades, equity_curve, capital)

    if verbose:
        _print_metrics(metrics)

    return {
        "trades": trades,
        "equity_curve": equity_curve,
        "metrics": metrics,
        "signals": signals,
        "config": {
            "capital": capital,
            "commission": commission,
            "min_confluence": min_confluence,
            "min_rr": min_rr,
            "enable_trailing": enable_trailing,
            "trailing_atr_mult": trailing_atr_mult,
        },
    }


# ============================================================
# 交易模拟
# ============================================================

def _simulate_trades(
    df_5m: pd.DataFrame,
    signals: pd.DataFrame,
    capital: float,
    commission: float,
    enable_trailing: bool,
    trailing_atr_mult: float,
    verbose: bool = True,
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """
    逐个模拟每笔交易。

    对每笔交易：
    - 在信号 bar 收盘价入场
    - 下一根 bar 开始检查 SL/TP
    - 支持部分止盈 (TP1 平 50%)
    - 追踪止损可选

    Returns:
        (trades_df, equity_curve_df)
    """
    trades_list = []
    equity = capital
    equity_curve = [{"timestamp": df_5m.index[0], "equity": equity}]
    open_trade_idx = None  # 已开仓的信号在 signals 中的行号

    for i in range(len(signals)):
        sig_row = signals.iloc[i]
        sig_idx = signals.index[i]  # 信号的时间戳

        # 找到信号在 df_5m 中的位置
        try:
            entry_pos = df_5m.index.get_loc(sig_idx)
        except KeyError:
            continue

        # 检查是否与上一笔未平仓交易冲突
        if open_trade_idx is not None:
            prev_sig = signals.iloc[open_trade_idx]
            prev_exit_idx = prev_sig.get("exit_bar_pos", entry_pos)
            if entry_pos < prev_exit_idx:
                continue  # 与前一笔重叠，跳过

        # 执行这笔交易
        trade = _execute_single_trade(
            df_5m, entry_pos,
            sig_row["direction"],
            sig_row["entry_price"],
            sig_row["stop_loss"],
            sig_row["tp1"],
            sig_row["tp2"],
            sig_row.get("position_size", 0),
            commission,
            enable_trailing,
            trailing_atr_mult,
            df_5m["atr"].iloc[entry_pos]
            if "atr" in df_5m.columns else 0,
        )

        if trade is None:
            continue

        # 更新权益
        equity += trade["pnl"]
        open_trade_idx = i

        # 记录权益曲线上的关键点
        equity_curve.append({
            "timestamp": sig_idx,
            "equity": equity,
            "event": "entry",
        })

        # 出场点的权益记录
        exit_ts = df_5m.index[trade["exit_bar_pos"]]
        equity_curve.append({
            "timestamp": exit_ts,
            "equity": equity,
            "event": trade["exit_reason"],
        })

        trades_list.append({
            "entry_time": sig_idx,
            "exit_time": exit_ts,
            "direction": sig_row["direction"],
            "entry_price": sig_row["entry_price"],
            "stop_loss": sig_row["stop_loss"],
            "tp1": sig_row["tp1"],
            "tp2": sig_row["tp2"],
            "exit_price": trade["exit_price"],
            "exit_reason": trade["exit_reason"],
            "position_size": sig_row.get("position_size", 0),
            "pnl": trade["pnl"],
            "pnl_pct": trade["pnl_pct"],
            "confluence_score": sig_row.get("confluence_score", 0),
            "stop_type": sig_row.get("stop_type", ""),
            "bars_held": trade["bars_held"],
            "tp1_hit": trade["tp1_hit"],
        })

    trades_df = pd.DataFrame(trades_list)
    equity_df = pd.DataFrame(equity_curve)
    if not equity_df.empty:
        equity_df.set_index("timestamp", inplace=True)

    if verbose:
        print(f"  完成: {len(trades_df)} 笔交易已执行")

    return trades_df, equity_df


def _execute_single_trade(
    df_5m: pd.DataFrame,
    entry_pos: int,
    direction: str,
    entry_price: float,
    stop_loss: float,
    tp1: float,
    tp2: float,
    position_size: float,
    commission: float,
    enable_trailing: bool,
    trailing_atr_mult: float,
    entry_atr: float,
) -> Optional[Dict]:
    """
    模拟单笔交易，返回交易结果。

    遍历 entry_pos 之后的每根 bar，检查触发条件：
    1. 止损 → 全平
    2. TP1 → 平 50%
    3. TP2 → 平剩余
    4. 追踪止损 → 平剩余

    Returns:
        dict 或 None（无效交易）
    """
    if position_size <= 0:
        return None

    is_long = direction == "LONG"
    half_size = position_size * 0.5
    tp1_hit = False
    trailing_sl = None  # 追踪止损价
    trailing_activated = False

    for bar_offset in range(1, min(len(df_5m) - entry_pos, 500)):  # 最多 500 根 bar
        bar_idx = entry_pos + bar_offset
        bar = df_5m.iloc[bar_idx]
        bar_low = bar["low"]
        bar_high = bar["high"]
        bar_close = bar["close"]

        exit_price = None
        exit_reason = ""
        pnl = 0.0
        exit_pos = bar_idx

        if is_long:
            # === 多头 ===

            # 检查止损
            if bar_low <= stop_loss:
                exit_price = stop_loss  # 滑点假设
                exit_reason = "stop_loss"
                pnl = position_size * (exit_price - entry_price) - _commission_cost(
                    position_size, entry_price + exit_price, commission
                )
                break

            # 检查 TP1（部分止盈）
            if not tp1_hit and bar_high >= tp1:
                tp1_hit = True
                exit_price = tp1
                # 平 50% 仓位
                tp1_pnl = half_size * (tp1 - entry_price) - _commission_cost(
                    half_size, entry_price + tp1, commission
                )
                # 上移止损到入场价（保本止损）
                stop_loss = entry_price
                # 激活追踪止损
                if enable_trailing and entry_atr > 0:
                    trailing_activated = True
                    trailing_sl = bar_high - entry_atr * trailing_atr_mult
                continue  # 剩余仓位继续持仓

            # 检查 TP2
            if bar_high >= tp2:
                remaining_size = half_size if tp1_hit else position_size
                exit_price = tp2
                exit_reason = "tp2_hit"
                tp2_pnl = remaining_size * (tp2 - entry_price) - _commission_cost(
                    remaining_size, entry_price + tp2, commission
                )
                pnl = (tp1_pnl if tp1_hit else 0) + tp2_pnl
                break

            # 追踪止损更新
            if trailing_activated and trailing_sl is not None:
                new_trail = bar_high - entry_atr * trailing_atr_mult
                if new_trail > trailing_sl:
                    trailing_sl = new_trail
                # 检查是否触发追踪止损
                if bar_low <= trailing_sl:
                    remaining_size = half_size if tp1_hit else position_size
                    exit_price = trailing_sl
                    exit_reason = "trailing_stop"
                    trail_pnl = remaining_size * (exit_price - entry_price) - _commission_cost(
                        remaining_size, entry_price + exit_price, commission
                    )
                    pnl = (tp1_pnl if tp1_hit else 0) + trail_pnl
                    break

        else:
            # === 空头 ===

            if bar_high >= stop_loss:
                exit_price = stop_loss
                exit_reason = "stop_loss"
                pnl = position_size * (entry_price - exit_price) - _commission_cost(
                    position_size, entry_price + exit_price, commission
                )
                break

            if not tp1_hit and bar_low <= tp1:
                tp1_hit = True
                exit_price = tp1
                tp1_pnl = half_size * (entry_price - tp1) - _commission_cost(
                    half_size, entry_price + tp1, commission
                )
                stop_loss = entry_price
                if enable_trailing and entry_atr > 0:
                    trailing_activated = True
                    trailing_sl = bar_low + entry_atr * trailing_atr_mult
                continue

            if bar_low <= tp2:
                remaining_size = half_size if tp1_hit else position_size
                exit_price = tp2
                exit_reason = "tp2_hit"
                tp2_pnl = remaining_size * (entry_price - tp2) - _commission_cost(
                    remaining_size, entry_price + tp2, commission
                )
                pnl = (tp1_pnl if tp1_hit else 0) + tp2_pnl
                break

            if trailing_activated and trailing_sl is not None:
                new_trail = bar_low + entry_atr * trailing_atr_mult
                if new_trail < trailing_sl:
                    trailing_sl = new_trail
                if bar_high >= trailing_sl:
                    remaining_size = half_size if tp1_hit else position_size
                    exit_price = trailing_sl
                    exit_reason = "trailing_stop"
                    trail_pnl = remaining_size * (entry_price - exit_price) - _commission_cost(
                        remaining_size, entry_price + exit_price, commission
                    )
                    pnl = (tp1_pnl if tp1_hit else 0) + trail_pnl
                    break

    else:
        # 循环结束仍未出场 → 强制收盘
        last_bar = df_5m.iloc[min(entry_pos + 499, len(df_5m) - 1)]
        exit_price = last_bar["close"]
        exit_reason = "timeout"
        remaining_size = half_size if tp1_hit else position_size
        if is_long:
            pnl = remaining_size * (exit_price - entry_price)
        else:
            pnl = remaining_size * (entry_price - exit_price)
        pnl -= _commission_cost(remaining_size, entry_price + exit_price, commission)
        if tp1_hit:
            pnl += tp1_pnl
        exit_pos = min(entry_pos + 499, len(df_5m) - 1)

    pnl_pct = pnl / (position_size * entry_price) if position_size * entry_price > 0 else 0

    return {
        "exit_price": round(exit_price, 2),
        "exit_reason": exit_reason,
        "pnl": round(pnl, 2),
        "pnl_pct": round(pnl_pct * 100, 4),
        "bars_held": exit_pos - entry_pos,
        "tp1_hit": tp1_hit,
        "exit_bar_pos": exit_pos,
    }


def _commission_cost(size: float, total_value: float, rate: float) -> float:
    """计算手续费。"""
    return total_value * rate


# ============================================================
# 绩效指标计算
# ============================================================

def _calculate_metrics(
    trades: pd.DataFrame,
    equity_curve: pd.DataFrame,
    capital: float,
) -> Dict:
    """
    从交易记录和权益曲线计算绩效指标。
    """
    if trades.empty:
        return {
            "total_trades": 0,
            "win_rate": 0,
            "profitable_trades": 0,
            "losing_trades": 0,
            "profit_factor": 0,
            "total_pnl": 0,
            "total_return_pct": 0,
            "max_drawdown_pct": 0,
            "avg_win": 0,
            "avg_loss": 0,
            "avg_pnl": 0,
            "avg_bars_held": 0,
            "max_win": 0,
            "max_loss": 0,
            "best_trade": None,
            "worst_trade": None,
            "sharpe_ratio": 0,
            "exit_reasons": {},
            "direction_breakdown": {},
        }

    total_trades = len(trades)
    wins = trades[trades["pnl"] > 0]
    losses = trades[trades["pnl"] <= 0]
    profitable = len(wins)
    losing = len(losses)
    win_rate = profitable / total_trades * 100 if total_trades > 0 else 0

    total_pnl = trades["pnl"].sum()
    total_return_pct = total_pnl / capital * 100

    # Profit Factor
    gross_profit = wins["pnl"].sum() if not wins.empty else 0
    gross_loss = abs(losses["pnl"].sum()) if not losses.empty else 1
    profit_factor = gross_profit / gross_loss if gross_loss > 0 else 0

    avg_win = wins["pnl"].mean() if not wins.empty else 0
    avg_loss = losses["pnl"].mean() if not losses.empty else 0
    avg_pnl = trades["pnl"].mean()
    max_win = trades["pnl"].max() if not trades.empty else 0
    max_loss = trades["pnl"].min() if not trades.empty else 0
    avg_bars = trades["bars_held"].mean() if not trades.empty else 0

    # 最大回撤
    if not equity_curve.empty:
        mdd = max_drawdown(equity_curve["equity"]) * 100
    else:
        mdd = 0

    # Sharpe Ratio (简化：假设无风险利率 = 0)
    if len(trades) > 1 and trades["pnl_pct"].std() > 0:
        sharpe = trades["pnl_pct"].mean() / trades["pnl_pct"].std()
        sharpe = sharpe * np.sqrt(252 * 78)  # 年化（约 78 个 5m bar/天 × 252天）
    else:
        sharpe = 0

    # 出场原因分布
    exit_reasons = trades["exit_reason"].value_counts().to_dict()

    # 方向统计
    dir_breakdown = {}
    for d in ["LONG", "SHORT"]:
        d_trades = trades[trades["direction"] == d]
        if not d_trades.empty:
            dir_breakdown[d] = {
                "count": len(d_trades),
                "win_rate": round(len(d_trades[d_trades["pnl"] > 0]) / len(d_trades) * 100, 1),
                "total_pnl": round(d_trades["pnl"].sum(), 2),
            }

    return {
        "total_trades": total_trades,
        "win_rate": round(win_rate, 1),
        "profitable_trades": profitable,
        "losing_trades": losing,
        "profit_factor": round(profit_factor, 2),
        "total_pnl": round(total_pnl, 2),
        "total_return_pct": round(total_return_pct, 2),
        "max_drawdown_pct": round(mdd, 2),
        "avg_win": round(avg_win, 2),
        "avg_loss": round(avg_loss, 2),
        "avg_pnl": round(avg_pnl, 2),
        "avg_bars_held": round(avg_bars, 1),
        "max_win": round(max_win, 2),
        "max_loss": round(max_loss, 2),
        "sharpe_ratio": round(sharpe, 2),
        "exit_reasons": exit_reasons,
        "direction_breakdown": dir_breakdown,
    }


def _print_metrics(metrics: Dict):
    """打印格式化的绩效指标。"""
    print("\n" + "=" * 60)
    print("  回测结果")
    print("=" * 60)

    print(f"  总交易数:     {metrics['total_trades']}")
    print(f"  盈利/亏损:    {metrics['profitable_trades']}/{metrics['losing_trades']}")
    print(f"  胜率:         {metrics['win_rate']}%")
    print(f"  Profit Factor:{metrics['profit_factor']:.2f}")
    print(f"  总盈亏:       {metrics['total_pnl']:,.2f} USDT")
    print(f"  总收益率:     {metrics['total_return_pct']:.2f}%")
    print(f"  最大回撤:     {metrics['max_drawdown_pct']:.2f}%")
    print(f"  Sharpe Ratio: {metrics['sharpe_ratio']:.2f}")
    print(f"  平均盈亏:     {metrics['avg_pnl']:,.2f} USDT")
    print(f"  平均胜:       {metrics['avg_win']:,.2f} | 平均负: {metrics['avg_loss']:,.2f}")
    print(f"  最大盈:       {metrics['max_win']:,.2f} | 最大亏: {metrics['max_loss']:,.2f}")
    print(f"  平均持仓bar:  {metrics['avg_bars_held']}")

    if metrics["exit_reasons"]:
        reasons = ", ".join(f"{k}: {v}" for k, v in metrics["exit_reasons"].items())
        print(f"  出场分布:     {reasons}")

    if metrics["direction_breakdown"]:
        print(f"  方向明细:")
        for d, info in metrics["direction_breakdown"].items():
            print(f"    {d}: {info['count']}笔, 胜率{info['win_rate']}%, "
                  f"盈亏{info['total_pnl']:,.2f}")

    print("=" * 60)
