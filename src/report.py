"""
回测报告模块 — 生成可视化和报告文件

输出：
- 权益曲线图 (PNG/HTML)
- 月度收益热力图 (PNG/HTML)
- 交易明细 CSV
- 格式化的文本报告
"""

import os
from datetime import datetime
from pathlib import Path
from typing import Dict, Optional

import numpy as np
import pandas as pd

# 延迟导入绘图库（仅在需要时）
import matplotlib
matplotlib.use("Agg")  # 无 GUI 后端
import matplotlib.pyplot as plt
import matplotlib.dates as mdates

RESULTS_DIR = Path(__file__).parent.parent / "results"


# ============================================================
# 图表生成
# ============================================================

def plot_equity_curve(
    equity_curve: pd.DataFrame,
    trades: pd.DataFrame = None,
    title: str = "ICT 2022 SMC — Equity Curve",
    save_path: str = None,
) -> str:
    """
    绘制权益曲线。

    Args:
        equity_curve: 权益曲线 DataFrame（含 equity 列，DatetimeIndex）
        trades: 交易明细（可选，在上面标记盈亏）
        title: 图表标题
        save_path: 保存路径，None = results/equity_curve.png

    Returns:
        保存的文件路径
    """
    if equity_curve.empty:
        return ""

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(16, 8), gridspec_kw={"height_ratios": [3, 1]})

    # 上：权益曲线
    ax1.plot(equity_curve.index, equity_curve["equity"], color="#1f77b4", linewidth=1.2, label="Equity")
    ax1.fill_between(
        equity_curve.index,
        equity_curve["equity"].iloc[0],
        equity_curve["equity"],
        alpha=0.15,
        color="#1f77b4",
    )
    ax1.axhline(y=equity_curve["equity"].iloc[0], color="gray", linestyle="--", alpha=0.7, label="Initial Capital")
    ax1.set_title(title, fontsize=14, fontweight="bold")
    ax1.set_ylabel("Equity (USDT)")
    ax1.legend(loc="upper left")
    ax1.grid(True, alpha=0.3)

    # 标记交易盈亏点
    if trades is not None and not trades.empty:
        wins = trades[trades["pnl"] > 0]
        losses = trades[trades["pnl"] <= 0]
        # 在出场时间标记（如果有 exit_time 列的话需要索引到权益曲线）
        # 简化：在 entry_time 上做标记
        for _, t in wins.iterrows():
            entry_t = t.get("entry_time")
            if entry_t in equity_curve.index:
                eq = equity_curve.loc[entry_t, "equity"]
                if hasattr(eq, "iloc"):
                    eq = float(eq.iloc[0]) if len(eq) > 0 else float(eq)
                ax1.scatter(entry_t, eq, color="green", s=30, alpha=0.6, marker="^")
        for _, t in losses.iterrows():
            entry_t = t.get("entry_time")
            if entry_t in equity_curve.index:
                eq = equity_curve.loc[entry_t, "equity"]
                if hasattr(eq, "iloc"):
                    eq = float(eq.iloc[0]) if len(eq) > 0 else float(eq)
                ax1.scatter(entry_t, eq, color="red", s=30, alpha=0.6, marker="v")

    # 下：回撤曲线
    if len(equity_curve) > 1:
        running_max = equity_curve["equity"].cummax()
        drawdown = (equity_curve["equity"] - running_max) / running_max * 100
        ax2.fill_between(
            equity_curve.index, 0, drawdown,
            color="red", alpha=0.3, label="Drawdown %"
        )
        ax2.plot(equity_curve.index, drawdown, color="red", linewidth=0.8)
        ax2.set_ylabel("Drawdown (%)")
        ax2.set_xlabel("Date")
        ax2.grid(True, alpha=0.3)
        ax2.axhline(y=0, color="gray", linestyle="-", alpha=0.5)

    # X轴格式
    for ax in [ax1, ax2]:
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
        ax.xaxis.set_major_locator(mdates.MonthLocator(interval=1))
        plt.setp(ax.xaxis.get_majorticklabels(), rotation=45, ha="right")

    plt.tight_layout()

    if save_path is None:
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        save_path = str(RESULTS_DIR / f"equity_curve_{ts}.png")

    plt.savefig(save_path, dpi=150, bbox_inches="tight")
    plt.close()
    return save_path


def plot_monthly_heatmap(
    trades: pd.DataFrame,
    title: str = "ICT 2022 SMC — Monthly Returns",
    save_path: str = None,
) -> Optional[str]:
    """
    绘制月度收益热力图。

    Args:
        trades: 交易明细 DataFrame（需含 entry_time 和 pnl）
        title: 图表标题
        save_path: 保存路径

    Returns:
        保存的文件路径，无数据返回 None
    """
    if trades.empty:
        return None

    # 按月份汇总盈亏
    if "entry_time" not in trades.columns:
        return None

    trades_copy = trades.copy()
    trades_copy["month"] = trades_copy["entry_time"].dt.to_period("M")
    monthly = trades_copy.groupby("month")["pnl"].sum()

    if monthly.empty:
        return None

    # 构造月度矩阵（年 × 月）
    monthly_df = monthly.reset_index()
    monthly_df["year"] = monthly_df["month"].dt.year
    monthly_df["month_num"] = monthly_df["month"].dt.month
    pivot = monthly_df.pivot_table(
        values="pnl", index="year", columns="month_num", aggfunc="sum"
    )

    months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
              "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

    fig, ax = plt.subplots(figsize=(14, max(4, len(pivot) * 1.2)))

    # 填充缺失月份
    all_months = list(range(1, 13))
    pivot = pivot.reindex(columns=all_months)

    cmap = plt.cm.RdYlGn
    im = ax.imshow(pivot.values, aspect="auto", cmap=cmap, vmin=-abs(pivot.values).max() * 0.8, vmax=abs(pivot.values).max() * 0.8)

    # 标注数值
    for i in range(len(pivot)):
        for j in range(12):
            val = pivot.values[i, j]
            if not np.isnan(val):
                ax.text(j, i, f"{val:+.0f}", ha="center", va="center",
                        fontsize=9, fontweight="bold",
                        color="black" if abs(val) < abs(pivot.values).max() * 0.5 else "white")

    ax.set_xticks(range(12))
    ax.set_xticklabels(months, fontsize=10)
    ax.set_yticks(range(len(pivot)))
    ax.set_yticklabels(pivot.index, fontsize=10)
    ax.set_title(title, fontsize=14, fontweight="bold", pad=15)
    plt.colorbar(im, ax=ax, label="PnL (USDT)", shrink=0.8)

    plt.tight_layout()

    if save_path is None:
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        save_path = str(RESULTS_DIR / f"monthly_heatmap_{ts}.png")

    plt.savefig(save_path, dpi=150, bbox_inches="tight")
    plt.close()
    return save_path


def plot_trade_distribution(
    trades: pd.DataFrame,
    save_path: str = None,
) -> Optional[str]:
    """
    绘制交易盈亏分布图。
    """
    if trades.empty:
        return None

    fig, axes = plt.subplots(1, 3, figsize=(18, 5))

    # 1. 盈亏直方图
    _, bins, patches = axes[0].hist(trades["pnl"], bins=min(30, len(trades)),
                                     alpha=0.7, edgecolor="white")
    for bin_left, bin_right, patch in zip(bins[:-1], bins[1:], patches):
        patch.set_facecolor("red" if (bin_left + bin_right) / 2 <= 0 else "green")
    axes[0].axvline(x=0, color="black", linestyle="--", alpha=0.5)
    axes[0].set_title("PnL Distribution")
    axes[0].set_xlabel("PnL (USDT)")
    axes[0].set_ylabel("Count")

    # 2. 出场原因饼图
    exit_counts = trades["exit_reason"].value_counts()
    colors = {"tp2_hit": "#2ecc71", "stop_loss": "#e74c3c",
              "trailing_stop": "#3498db", "timeout": "#95a5a6", "tp1_hit": "#f39c12"}
    pie_colors = [colors.get(k, "#bdc3c7") for k in exit_counts.index]
    wedges, texts, autotexts = axes[1].pie(
        exit_counts.values, labels=exit_counts.index,
        autopct="%1.1f%%", colors=pie_colors, startangle=90,
    )
    axes[1].set_title("Exit Reasons")

    # 3. 累计盈亏曲线
    cum_pnl = trades["pnl"].cumsum()
    axes[2].fill_between(range(len(cum_pnl)), 0, cum_pnl.values,
                         where=cum_pnl.values >= 0, color="green", alpha=0.3)
    axes[2].fill_between(range(len(cum_pnl)), 0, cum_pnl.values,
                         where=cum_pnl.values < 0, color="red", alpha=0.3)
    axes[2].plot(cum_pnl.values, color="black", linewidth=1)
    axes[2].axhline(y=0, color="gray", linestyle="--", alpha=0.5)
    axes[2].set_title("Cumulative PnL")
    axes[2].set_xlabel("Trade #")
    axes[2].set_ylabel("Cumulative PnL (USDT)")

    plt.tight_layout()

    if save_path is None:
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        save_path = str(RESULTS_DIR / f"trade_dist_{ts}.png")

    plt.savefig(save_path, dpi=150, bbox_inches="tight")
    plt.close()
    return save_path


# ============================================================
# 完整报告生成
# ============================================================

def generate_report(
    backtest_result: Dict,
    output_dir: str = None,
    prefix: str = "",
) -> Dict[str, str]:
    """
    生成完整回测报告（图表 + 交易明细 CSV）。

    Args:
        backtest_result: run_backtest() 的返回值
        output_dir: 输出目录，默认 results/
        prefix: 文件名前缀

    Returns:
        {"equity_chart": path, "monthly_heatmap": path, "trade_dist": path, "trades_csv": path}
    """
    if output_dir is None:
        output_dir = RESULTS_DIR
    else:
        output_dir = Path(output_dir)

    output_dir.mkdir(parents=True, exist_ok=True)

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    name_prefix = f"{prefix}_{ts}" if prefix else ts

    files = {}

    # 权益曲线
    path = plot_equity_curve(
        backtest_result["equity_curve"],
        backtest_result.get("trades"),
        save_path=str(output_dir / f"equity_{name_prefix}.png"),
    )
    if path:
        files["equity_chart"] = path

    # 月度热力图
    path = plot_monthly_heatmap(
        backtest_result.get("trades", pd.DataFrame()),
        save_path=str(output_dir / f"monthly_{name_prefix}.png"),
    )
    if path:
        files["monthly_heatmap"] = path

    # 交易分布
    path = plot_trade_distribution(
        backtest_result.get("trades", pd.DataFrame()),
        save_path=str(output_dir / f"distribution_{name_prefix}.png"),
    )
    if path:
        files["trade_dist"] = path

    # 交易明细 CSV
    trades = backtest_result.get("trades")
    if trades is not None and not trades.empty:
        csv_path = str(output_dir / f"trades_{name_prefix}.csv")
        trades.to_csv(csv_path)
        files["trades_csv"] = csv_path

    return files


def format_text_report(backtest_result: Dict) -> str:
    """
    生成格式化的文本回测报告。
    """
    metrics = backtest_result["metrics"]
    config = backtest_result["config"]
    signals = backtest_result.get("signals", pd.DataFrame())

    lines = []
    lines.append("=" * 70)
    lines.append("  ICT 2022 SMC 量化策略 — 回测报告")
    lines.append("=" * 70)

    lines.append(f"\n📊 回测配置")
    lines.append(f"  初始资金: {config['capital']:,.0f} USDT")
    lines.append(f"  手续费: {config['commission']*100:.2f}%")
    lines.append(f"  最低Confluence: {config['min_confluence']}")
    lines.append(f"  最低R:R: {config['min_rr']}")

    # 如果结果是没有信号的
    if metrics.get("reason") == "NO_SIGNALS":
        lines.append(f"\n❌ 未生成交易信号（可能是Bias=NEUTRAL）")
        return "\n".join(lines)

    lines.append(f"\n📈 绩效指标")
    lines.append(f"  总交易数:     {metrics['total_trades']}")
    lines.append(f"  盈利 / 亏损:  {metrics['profitable_trades']} / {metrics['losing_trades']}")
    lines.append(f"  胜率:         {metrics['win_rate']}%")
    lines.append(f"  Profit Factor:{metrics['profit_factor']:.2f}")
    lines.append(f"  ─────────────────────────────────")
    lines.append(f"  总盈亏:       {metrics['total_pnl']:,.2f} USDT")
    lines.append(f"  总收益率:     {metrics['total_return_pct']:.2f}%")
    lines.append(f"  最大回撤:     {metrics['max_drawdown_pct']:.2f}%")
    lines.append(f"  Sharpe Ratio:  {metrics['sharpe_ratio']:.2f}")
    lines.append(f"  ─────────────────────────────────")
    lines.append(f"  平均盈亏:     {metrics['avg_pnl']:,.2f} USDT")
    lines.append(f"  平均盈利:     {metrics['avg_win']:,.2f} USDT")
    lines.append(f"  平均亏损:     {metrics['avg_loss']:,.2f} USDT")
    lines.append(f"  最大盈利:     {metrics['max_win']:,.2f} USDT")
    lines.append(f"  最大亏损:     {metrics['max_loss']:,.2f} USDT")
    lines.append(f"  平均持仓bar:  {metrics['avg_bars_held']}")

    if metrics.get("exit_reasons"):
        reasons = ", ".join(f"{k}: {v}" for k, v in metrics["exit_reasons"].items())
        lines.append(f"\n🎯 出场分布: {reasons}")

    if metrics.get("direction_breakdown"):
        lines.append(f"\n📐 方向明细:")
        for d, info in metrics["direction_breakdown"].items():
            lines.append(f"  {d}: {info['count']}笔, 胜率{info['win_rate']}%, "
                         f"盈亏{info['total_pnl']:,.2f}")

    # 评估
    lines.append(f"\n🏷️ 策略评估:")
    assessments = []
    if metrics["total_trades"] < 30:
        assessments.append("⚠️ 交易数量不足 30 笔，统计意义有限")
    if metrics["profit_factor"] > 1.5:
        assessments.append("✅ Profit Factor > 1.5，策略盈利能力良好")
    elif metrics["profit_factor"] > 1.0:
        assessments.append("⚠️ Profit Factor 偏低，需优化参数")
    else:
        assessments.append("❌ Profit Factor < 1.0，策略可能亏损")
    if metrics["max_drawdown_pct"] > 30:
        assessments.append("⚠️ 最大回撤 > 30%，风险偏高")
    elif metrics["max_drawdown_pct"] < 15:
        assessments.append("✅ 最大回撤 < 15%，风控良好")
    if metrics["win_rate"] > 50:
        assessments.append("✅ 胜率 > 50%")
    elif metrics["win_rate"] < 35:
        assessments.append("⚠️ 胜率偏低，依赖高盈亏比")
    for a in assessments:
        lines.append(f"  {a}")

    lines.append(f"\n{'=' * 70}")
    return "\n".join(lines)
