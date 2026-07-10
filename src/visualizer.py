"""
SMC 策略可视化模块 — 交互式 K 线图表

功能：
- K 线图叠加 FVG / OB 半透明区域
- BOS / CHOCH 箭头标注
- Liquidity Sweep 点位标记
- 入场 / 止损 / 止盈水平线
- Killzone 时区背景高亮
- 支持任意时间范围缩放

依赖 plotly (pip install plotly)
"""

from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from config.settings import KILLZONES

RESULTS_DIR = Path(__file__).parent.parent / "results"

# ============================================================
# 颜色方案
# ============================================================
COLORS = {
    "bg": "#0e1117",
    "paper": "#161a22",
    "grid": "#2a2e3a",
    "text": "#c9d1d9",
    "bullish_candle": "rgba(38,166,154,0.85)",      # 涨: 绿色
    "bearish_candle": "rgba(239,83,80,0.85)",        # 跌: 红色
    "fvg_bullish": "rgba(0,200,83,0.18)",            # 看涨FVG
    "fvg_bearish": "rgba(255,82,82,0.18)",           # 看跌FVG
    "ob_bullish": "rgba(0,150,136,0.22)",            # 看涨OB
    "ob_bearish": "rgba(255,112,67,0.22)",           # 看跌OB
    "swing_high": "#ff7043",                          # 摆动高点
    "swing_low": "#26c6da",                           # 摆动低点
    "bos_bullish": "#00e676",                         # 看涨BOS
    "bos_bearish": "#ff1744",                         # 看跌BOS
    "choch_bullish": "#76ff03",                       # 看涨CHOCH
    "choch_bearish": "#ff9100",                       # 看跌CHOCH
    "sweep_buyside": "#ff5252",                       # 多头流动性被扫
    "sweep_sellside": "#69f0ae",                      # 空头流动性被扫
    "entry_long": "#00e676",                          # 做多入场
    "entry_short": "#ff1744",                         # 做空入场
    "sl_line": "rgba(255,255,255,0.7)",               # 止损线
    "tp_line": "rgba(0,230,118,0.6)",                 # 止盈线
    "killzone_london": "rgba(100,180,255,0.08)",      # London Killzone
    "killzone_ny": "rgba(255,200,100,0.10)",          # New York Killzone
}


# ============================================================
# 核心可视化函数
# ============================================================

def plot_smc_chart(
    df_5m: pd.DataFrame,
    signals: Optional[pd.DataFrame] = None,
    bias: Optional[Dict] = None,
    *,
    lookback: Optional[int] = None,
    start: Optional[str] = None,
    end: Optional[str] = None,
    title: str = "ICT 2022 SMC Chart",
    show_fvg: bool = True,
    show_ob: bool = True,
    show_swings: bool = True,
    show_bos_choch: bool = True,
    show_liquidity: bool = True,
    show_killzone: bool = True,
    show_signals: bool = True,
    height: int = 800,
    dark_mode: bool = True,
) -> go.Figure:
    """绘制完整的 SMC 分析图表。

    参数：
        df_5m: 增强后的 5m DataFrame（含所有 SMC 指标列）
        signals: 入场信号 DataFrame（来自 generate_signals）
        bias: 1H Bias 字典
        lookback: 只显示最近 N 根 K 线
        start/end: 日期范围过滤（如 "2025-03-01"）
        title: 图表标题
        show_*: 控制各元素的显示/隐藏
        height: 图表高度
        dark_mode: 深色模式

    返回：
        plotly Figure 对象，可调用 .show() 或 .write_html()
    """
    df = _prepare_df(df_5m, lookback, start, end)

    if df.empty:
        return _make_empty_figure("无数据可用于绘图")

    # 颜色主题
    c = COLORS.copy()
    if not dark_mode:
        _switch_light_theme(c)

    # 创建子图：主图 + 成交量
    fig = make_subplots(
        rows=2, cols=1,
        shared_xaxes=True,
        vertical_spacing=0.03,
        row_heights=[0.75, 0.25],
        subplot_titles=(title, "成交量"),
    )

    # ---- 主图：K 线 ----
    fig.add_trace(
        go.Candlestick(
            x=df.index,
            open=df["open"],
            high=df["high"],
            low=df["low"],
            close=df["close"],
            name="OHLC",
            increasing_line_color=c["bullish_candle"],
            decreasing_line_color=c["bearish_candle"],
            showlegend=True,
        ),
        row=1, col=1,
    )

    # ---- 成交量 ----
    if "volume" in df.columns:
        vol_colors = [
            c["bullish_candle"] if row["close"] >= row["open"]
            else c["bearish_candle"]
            for _, row in df.iterrows()
        ]
        fig.add_trace(
            go.Bar(x=df.index, y=df["volume"], name="Volume",
                   marker_color=vol_colors, showlegend=False,
                   opacity=0.5),
            row=2, col=1,
        )

    # ---- 叠加层 ----
    if show_killzone:
        _add_killzone_background(fig, df, c)

    if show_fvg:
        _add_fvg_zones(fig, df, c)

    if show_ob:
        _add_ob_zones(fig, df, c)

    if show_swings:
        _add_swings(fig, df, c)

    if show_bos_choch:
        _add_bos_choch(fig, df, c)

    if show_liquidity:
        _add_liquidity_sweeps(fig, df, c)

    if show_signals and signals is not None:
        _add_entry_signals(fig, df, signals, c)

    # ---- Bias 标注（标题补充） ----
    if bias is not None:
        bias_dir = bias.get("bias", "NEUTRAL")
        bos_info = bias.get("recent_bos", "")
        choch_info = bias.get("recent_choch", "")
        subtitle = f"Bias: {bias_dir}"
        if bos_info:
            subtitle += f" | BOS: {bos_info}"
        if choch_info:
            subtitle += f" | CHOCH: {choch_info}"
        fig.add_annotation(
            xref="paper", yref="paper",
            x=0.01, y=0.995,
            text=subtitle,
            showarrow=False,
            font=dict(size=12, color=c["text"]),
            bgcolor="rgba(0,0,0,0.35)",
            bordercolor=c["grid"],
            borderwidth=1,
            borderpad=6,
            align="left",
        )

    # ---- 布局 ----
    fig.update_layout(
        template="plotly_dark" if dark_mode else "plotly_white",
        height=height,
        hovermode="x unified",
        legend=dict(
            orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1,
            font=dict(size=10),
        ),
        xaxis=dict(rangeslider=dict(visible=False)),
        xaxis2=dict(title="时间"),
        yaxis=dict(title="价格 (USDT)", side="right"),
        yaxis2=dict(title="成交量"),
        margin=dict(l=10, r=80, t=60, b=10),
        paper_bgcolor=c["paper"],
        plot_bgcolor=c["bg"],
        font=dict(color=c["text"]),
    )

    fig.update_xaxes(showgrid=True, gridcolor=c["grid"], zeroline=False)
    fig.update_yaxes(showgrid=True, gridcolor=c["grid"], zeroline=False)

    return fig


def plot_quick(
    df_5m: pd.DataFrame,
    lookback: int = 200,
    **kwargs,
) -> go.Figure:
    """快速绘制最近 N 根 K 线的 SMC 图表（默认全部元素显示）。"""
    return plot_smc_chart(df_5m, lookback=lookback, **kwargs)


def plot_entry_detail(
    df_5m: pd.DataFrame,
    signals: pd.DataFrame,
    signal_idx: int = 0,
    context_bars: int = 100,
    **kwargs,
) -> go.Figure:
    """聚焦单笔入场信号，显示前后上下文。

    参数：
        df_5m: 增强后的 5m DataFrame
        signals: 入场信号 DataFrame
        signal_idx: 信号索引（0 表示第 1 个）
        context_bars: 入场前显示的 K 线数量
    """
    if signals.empty or signal_idx >= len(signals):
        return _make_empty_figure(f"信号 #{signal_idx} 不存在")

    sig_row = signals.iloc[signal_idx]
    entry_time = sig_row.name  # DatetimeIndex

    # 找到入场时间在 df_5m 中的位置
    try:
        entry_pos = df_5m.index.get_loc(entry_time)
        if isinstance(entry_pos, slice):
            entry_pos = entry_pos.start
    except KeyError:
        return _make_empty_figure(f"入场时间 {entry_time} 不在数据中")

    start_pos = max(0, entry_pos - context_bars)
    end_pos = min(len(df_5m) - 1, entry_pos + 30)

    df_slice = df_5m.iloc[start_pos:end_pos + 1]
    return plot_smc_chart(df_slice, signals=signals, **kwargs)


# ============================================================
# 分布分析图表
# ============================================================

def plot_signal_distribution(
    signals: pd.DataFrame,
    title: str = "信号分布分析",
) -> go.Figure:
    """绘制信号分布：方向饼图、Confluence 直方图、时段分布。"""
    if signals.empty:
        return _make_empty_figure("无信号数据")

    fig = make_subplots(
        rows=1, cols=3,
        subplot_titles=("信号方向", "Confluence 分数分布", "Killzone 时段分布"),
        specs=[[{"type": "pie"}, {"type": "bar"}, {"type": "bar"}]],
    )

    c = COLORS

    # 1. 方向饼图
    dir_counts = signals["direction"].value_counts()
    fig.add_trace(
        go.Pie(labels=dir_counts.index.tolist(),
               values=dir_counts.values.tolist(),
               marker_colors=[c["entry_long"] if d == "LONG" else c["entry_short"]
                              for d in dir_counts.index],
               hole=0.4, textinfo="label+percent"),
        row=1, col=1,
    )

    # 2. Confluence 分布
    if "confluence_score" in signals.columns:
        conf_counts = signals["confluence_score"].value_counts().sort_index()
        colors_conf = [
            "#ff5252" if s < 3 else "#ffab40" if s == 3 else "#69f0ae"
            for s in conf_counts.index
        ]
        fig.add_trace(
            go.Bar(x=[f"{v}分" for v in conf_counts.index],
                   y=conf_counts.values,
                   marker_color=colors_conf,
                   text=conf_counts.values, textposition="outside",
                   name="Confluence"),
            row=1, col=2,
        )

    # 3. Killzone 分布
    if "killzone_name" in signals.columns:
        kz = signals["killzone_name"].fillna("Non-Killzone").value_counts()
        fig.add_trace(
            go.Bar(x=kz.index.tolist(), y=kz.values.tolist(),
                   text=kz.values, textposition="outside",
                   marker_color=["#64b5f6", "#ffb74d", "#616161"],
                   name="Killzone"),
            row=1, col=3,
        )

    fig.update_layout(
        template="plotly_dark",
        height=450,
        paper_bgcolor=c["paper"],
        plot_bgcolor=c["bg"],
        font=dict(color=c["text"]),
        showlegend=False,
        margin=dict(l=10, r=10, t=50, b=10),
    )

    return fig


def plot_confluence_heatmap(
    df_5m: pd.DataFrame,
    title: str = "Confluence 条件命中热力图",
) -> go.Figure:
    """展示各 Confluence 条件在不同时间的命中情况。

    需要 df_5m 包含 c_liquidity_sweep, c_bos_displacement 等列。
    """
    cond_cols = ["c_liquidity_sweep", "c_bos_displacement",
                 "c_ob_fvg_overlap", "c_killzone", "c_candle"]
    cond_labels = ["Liquidity\nSweep", "BOS+\nDisplacement",
                   "OB+FVG\nOverlap", "Killzone", "Candle\nConfirm"]

    available = [c for c in cond_cols if c in df_5m.columns]
    if not available:
        return _make_empty_figure("无 Confluence 条件列")

    labels = [cond_labels[cond_cols.index(c)] for c in available]

    fig = go.Figure()

    for i, (col, label) in enumerate(zip(available, labels)):
        y_vals = df_5m[col].astype(int) * (i + 1)
        y_vals = y_vals.replace(0, np.nan)

        fig.add_trace(go.Scatter(
            x=df_5m.index,
            y=y_vals,
            mode="markers",
            marker=dict(size=3, symbol="square",
                        color=["#e91e63", "#9c27b0", "#2196f3",
                               "#ff9800", "#4caf50"][i]),
            name=label,
        ))

    fig.update_layout(
        template="plotly_dark",
        height=300,
        title=title,
        yaxis=dict(
            tickmode="array",
            tickvals=list(range(1, len(labels) + 1)),
            ticktext=labels,
            range=[0.5, len(labels) + 0.5],
        ),
        xaxis=dict(title="时间"),
        paper_bgcolor=COLORS["paper"],
        plot_bgcolor=COLORS["bg"],
        font=dict(color=COLORS["text"]),
        hovermode="x unified",
        margin=dict(l=10, r=10, t=50, b=10),
    )

    return fig


def plot_rr_distribution(
    signals: pd.DataFrame,
    title: str = "R:R 分布",
) -> go.Figure:
    """绘制入场信号的 R:R 分布直方图。"""
    if signals.empty:
        return _make_empty_figure("无信号数据")

    fig = go.Figure()

    for direction, color, label in [
        ("LONG", COLORS["entry_long"], "LONG"),
        ("SHORT", COLORS["entry_short"], "SHORT"),
    ]:
        subset = signals[signals["direction"] == direction]
        if subset.empty:
            continue
        fig.add_trace(go.Histogram(
            x=subset["rr2"],
            name=label,
            marker_color=color,
            opacity=0.7,
            xbins=dict(start=1.0, size=0.25),
        ))

    fig.update_layout(
        template="plotly_dark",
        height=400,
        title=title,
        xaxis=dict(title="Risk:Reward (TP2)"),
        yaxis=dict(title="信号数量"),
        barmode="overlay",
        paper_bgcolor=COLORS["paper"],
        plot_bgcolor=COLORS["bg"],
        font=dict(color=COLORS["text"]),
        margin=dict(l=10, r=10, t=50, b=10),
    )

    return fig


# ============================================================
# 内部辅助函数
# ============================================================

def _prepare_df(
    df: pd.DataFrame,
    lookback: Optional[int] = None,
    start: Optional[str] = None,
    end: Optional[str] = None,
) -> pd.DataFrame:
    """根据过滤参数截取 DataFrame。"""
    if lookback is not None:
        df = df.iloc[-lookback:]

    # 自动获取索引的时区
    tz = getattr(df.index, "tz", None)

    if start is not None:
        ts_start = pd.Timestamp(start)
        if tz is not None and ts_start.tz is None:
            ts_start = ts_start.tz_localize(tz)
        df = df.loc[df.index >= ts_start]

    if end is not None:
        ts_end = pd.Timestamp(end)
        if tz is not None and ts_end.tz is None:
            ts_end = ts_end.tz_localize(tz)
        df = df.loc[df.index <= ts_end]

    return df


def _add_killzone_background(fig: go.Figure, df: pd.DataFrame, c: dict):
    """在 K 线图上绘制 Killzone 时段背景。"""
    if "is_killzone" not in df.columns:
        return

    # 按连续 True/False 分组，找出 Killzone 区间
    kz_mask = df["is_killzone"].fillna(False)
    if not kz_mask.any():
        return

    # 找出连续 True 的区间
    groups = (kz_mask != kz_mask.shift()).cumsum()
    for gid, grp in df[kz_mask].groupby(groups):
        if len(grp) == 0:
            continue
        t0 = grp.index[0]
        t1 = grp.index[-1]
        y_min = df["low"].min() * 0.995
        y_max = df["high"].max() * 1.005

        # 判断是 London 还是 New York
        if "killzone_name" in df.columns:
            names = grp["killzone_name"].dropna().unique()
            is_ny = "New York" in names or "New_York" in names
        else:
            hour = t0.hour
            is_ny = 13 <= hour < 17

        kz_color = c["killzone_ny"] if is_ny else c["killzone_london"]
        kz_label = f"{'NY' if is_ny else 'London'} Killzone"

        fig.add_shape(
            type="rect", x0=t0, x1=t1, y0=y_min, y1=y_max,
            fillcolor=kz_color, line=dict(width=0),
            layer="below", name=kz_label,
            row=1, col=1,
        )


def _add_fvg_zones(fig: go.Figure, df: pd.DataFrame, c: dict):
    """添加 FVG 区域叠加。"""
    if "fvg_type" not in df.columns or "fvg_top" not in df.columns:
        return

    # 合并连续相同方向且重叠的活跃 FVG
    fvg_df = df[df["fvg_type"].notna() & (df["fvg_active"] == True)].copy()
    if fvg_df.empty:
        return

    seen_legends = set()
    for idx, row in fvg_df.iterrows():
        ftype = row["fvg_type"]
        top = row["fvg_top"]
        bottom = row["fvg_bottom"]

        if pd.isna(top) or pd.isna(bottom):
            continue

        color = c["fvg_bullish"] if ftype == "bullish" else c["fvg_bearish"]
        label = f"FVG {ftype}"
        showlegend = label not in seen_legends
        seen_legends.add(label)

        # 扩展到下一根 K 线
        next_idx = df.index[df.index.get_loc(idx) + 1] if (
            df.index.get_loc(idx) + 1 < len(df)
        ) else idx

        fig.add_shape(
            type="rect",
            x0=idx, x1=next_idx,
            y0=bottom, y1=top,
            fillcolor=color,
            line=dict(width=0),
            layer="below",
            row=1, col=1,
        )

        if showlegend:
            fig.add_trace(go.Scatter(
                x=[None], y=[None],
                mode="markers",
                marker=dict(size=10, color=color.replace("0.18", "0.6")),
                name=label,
                showlegend=True,
            ))


def _add_ob_zones(fig: go.Figure, df: pd.DataFrame, c: dict):
    """添加 Order Block 区域叠加。"""
    if "ob_type" not in df.columns or "ob_top" not in df.columns:
        return

    ob_df = df[df["ob_type"].notna() & (df["ob_active"] == True)].copy()
    if ob_df.empty:
        return

    seen_legends = set()
    for idx, row in ob_df.iterrows():
        ob_type = row["ob_type"]
        top = row["ob_top"]
        bottom = row["ob_bottom"]

        if pd.isna(top) or pd.isna(bottom):
            continue

        color = c["ob_bullish"] if ob_type == "bullish" else c["ob_bearish"]
        label = f"OB {ob_type}"
        showlegend = label not in seen_legends
        seen_legends.add(label)

        next_idx = df.index[df.index.get_loc(idx) + 1] if (
            df.index.get_loc(idx) + 1 < len(df)
        ) else idx

        fig.add_shape(
            type="rect",
            x0=idx, x1=next_idx,
            y0=bottom, y1=top,
            fillcolor=color,
            line=dict(width=1, color=color.replace("0.22", "0.5")),
            layer="below",
            row=1, col=1,
        )

        if showlegend:
            fig.add_trace(go.Scatter(
                x=[None], y=[None],
                mode="markers",
                marker=dict(size=10, color=color.replace("0.22", "0.7")),
                name=label,
                showlegend=True,
            ))


def _add_swings(fig: go.Figure, df: pd.DataFrame, c: dict):
    """添加摆动高低点标记。"""
    has_sh = "swing_high" in df.columns and "swing_high_price" in df.columns
    has_sl = "swing_low" in df.columns and "swing_low_price" in df.columns

    if not has_sh and not has_sl:
        return

    # Swing Highs
    if has_sh:
        sh_df = df[df["swing_high"] == True]
        if not sh_df.empty:
            fig.add_trace(go.Scatter(
                x=sh_df.index,
                y=sh_df["swing_high_price"] + (df["high"].max() - df["low"].min()) * 0.02,
                mode="markers",
                marker=dict(symbol="triangle-down", size=8, color=c["swing_high"]),
                name="Swing High",
                showlegend=True,
            ), row=1, col=1)

    # Swing Lows
    if has_sl:
        sl_df = df[df["swing_low"] == True]
        if not sl_df.empty:
            fig.add_trace(go.Scatter(
                x=sl_df.index,
                y=sl_df["swing_low_price"] - (df["high"].max() - df["low"].min()) * 0.02,
                mode="markers",
                marker=dict(symbol="triangle-up", size=8, color=c["swing_low"]),
                name="Swing Low",
                showlegend=True,
            ), row=1, col=1)


def _add_bos_choch(fig: go.Figure, df: pd.DataFrame, c: dict):
    """添加 BOS/CHOCH 标记（带方向文字标注）。"""
    has_bos = "bos_signal" in df.columns and "bos_price" in df.columns
    has_choch = "choch_signal" in df.columns and "choch_price" in df.columns

    price_range = df["high"].max() - df["low"].min()
    y_offset = price_range * 0.025

    # BOS
    if has_bos:
        bos_bull = df[df["bos_signal"] == "bullish"]
        bos_bear = df[df["bos_signal"] == "bearish"]

        for _df, color, label, y_dir in [
            (bos_bull, c["bos_bullish"], "BOS ▲", 1),
            (bos_bear, c["bos_bearish"], "BOS ▼", -1),
        ]:
            if _df.empty:
                continue
            fig.add_trace(go.Scatter(
                x=_df.index,
                y=_df["bos_price"] + y_offset * y_dir,
                mode="markers+text",
                marker=dict(symbol="circle", size=8, color=color,
                            line=dict(width=1.5, color="white")),
                text=label,
                textposition="top center" if y_dir > 0 else "bottom center",
                textfont=dict(size=9, color=color),
                name=label,
                showlegend=True,
            ), row=1, col=1)

    # CHOCH
    if has_choch:
        choch_bull = df[df["choch_signal"] == "bullish"]
        choch_bear = df[df["choch_signal"] == "bearish"]

        for _df, color, label, y_dir in [
            (choch_bull, c["choch_bullish"], "CHOCH ▲", 1),
            (choch_bear, c["choch_bearish"], "CHOCH ▼", -1),
        ]:
            if _df.empty:
                continue
            fig.add_trace(go.Scatter(
                x=_df.index,
                y=_df["choch_price"] + y_offset * y_dir,
                mode="markers+text",
                marker=dict(symbol="diamond", size=10, color=color,
                            line=dict(width=1.5, color="white")),
                text=label,
                textposition="top center" if y_dir > 0 else "bottom center",
                textfont=dict(size=9, color=color),
                name=label,
                showlegend=True,
            ), row=1, col=1)


def _add_liquidity_sweeps(fig: go.Figure, df: pd.DataFrame, c: dict):
    """添加流动性扫荡标记。"""
    if "liquidity_sweep" not in df.columns or "sweep_level" not in df.columns:
        return

    sweep_df = df[df["liquidity_sweep"].notna()]
    if sweep_df.empty:
        return

    price_range = df["high"].max() - df["low"].min()
    y_offset = price_range * 0.015

    for sweep_type, color, label, y_dir in [
        ("buyside", c["sweep_buyside"], "Buyside Sweep", -1),
        ("sellside", c["sweep_sellside"], "Sellside Sweep", 1),
    ]:
        subset = sweep_df[sweep_df["liquidity_sweep"] == sweep_type]
        if subset.empty:
            continue
        fig.add_trace(go.Scatter(
            x=subset.index,
            y=subset["sweep_level"] + y_offset * y_dir,
            mode="markers+text",
            marker=dict(symbol="x-thin", size=10, color=color,
                        line=dict(width=1.5, color=color)),
            text=label,
            textposition="top center" if y_dir > 0 else "bottom center",
            textfont=dict(size=8, color=color),
            name=label,
            showlegend=True,
        ), row=1, col=1)

    # Equal Highs / Lows 水平线
    if "equal_high" in df.columns and "equal_high_level" in df.columns:
        eh_df = df[df["equal_high"] == True]
        for level in eh_df["equal_high_level"].dropna().unique():
            fig.add_hline(
                y=level, line_dash="dot", line_color="rgba(255,82,82,0.3)",
                line_width=0.8, row=1, col=1,
            )

    if "equal_low" in df.columns and "equal_low_level" in df.columns:
        el_df = df[df["equal_low"] == True]
        for level in el_df["equal_low_level"].dropna().unique():
            fig.add_hline(
                y=level, line_dash="dot", line_color="rgba(0,230,118,0.3)",
                line_width=0.8, row=1, col=1,
            )


def _add_entry_signals(
    fig: go.Figure,
    df: pd.DataFrame,
    signals: pd.DataFrame,
    c: dict,
):
    """标注入场/止损/止盈点位。"""
    if signals.empty:
        return

    # 过滤当前视图内的信号
    view_start = df.index[0]
    view_end = df.index[-1]
    view_signals = signals[
        (signals.index >= view_start) & (signals.index <= view_end)
    ]

    if view_signals.empty:
        return

    for idx, sig in view_signals.iterrows():
        direction = sig["direction"]
        entry = sig["entry_price"]
        sl = sig["stop_loss"]
        tp1 = sig["tp1"]
        tp2 = sig["tp2"]
        is_long = direction == "LONG"

        color = c["entry_long"] if is_long else c["entry_short"]
        symbol = "▲" if is_long else "▼"
        label = f"{symbol} {direction}"

        # 入场标记
        fig.add_trace(go.Scatter(
            x=[idx],
            y=[entry],
            mode="markers+text",
            marker=dict(symbol="triangle-up" if is_long else "triangle-down",
                        size=14, color=color,
                        line=dict(width=2, color="white")),
            text=[label],
            textposition="top center" if is_long else "bottom center",
            textfont=dict(size=10, color=color),
            name=f"Entry {direction}",
            showlegend=False,
        ), row=1, col=1)

        # 入场水平线
        if color.startswith("rgba"):
            line_color = color.replace("rgba", "rgb").rsplit(",", 1)[0] + ")"
        else:
            line_color = color
        fig.add_hline(
            y=entry, line_dash="dash",
            line_color=line_color,
            line_width=1.2, opacity=0.4,
            row=1, col=1,
            annotation_text=f"Entry {entry:.0f}",
            annotation_position="top left" if is_long else "bottom left",
        )

        # 止损线
        fig.add_hline(
            y=sl, line_dash="dash",
            line_color="red", line_width=1,
            opacity=0.5, row=1, col=1,
            annotation_text=f"SL {sl:.0f}",
            annotation_position="bottom left" if is_long else "top left",
        )

        # TP1 线
        fig.add_hline(
            y=tp1, line_dash="dot",
            line_color="rgba(0,230,118,0.5)", line_width=1,
            row=1, col=1,
            annotation_text=f"TP1 {tp1:.0f}",
            annotation_position="top left" if is_long else "bottom left",
        )

        # TP2 线
        fig.add_hline(
            y=tp2, line_dash="dot",
            line_color="rgba(0,230,118,0.7)", line_width=1.2,
            row=1, col=1,
            annotation_text=f"TP2 {tp2:.0f}",
            annotation_position="top right" if is_long else "bottom right",
        )


def _switch_light_theme(c: dict):
    """切换为浅色主题的配色方案。"""
    c["bg"] = "#ffffff"
    c["paper"] = "#fafafa"
    c["grid"] = "#e0e0e0"
    c["text"] = "#333333"
    c["fvg_bullish"] = "rgba(0,200,83,0.12)"
    c["fvg_bearish"] = "rgba(255,82,82,0.12)"
    c["ob_bullish"] = "rgba(0,150,136,0.15)"
    c["ob_bearish"] = "rgba(255,112,67,0.15)"
    c["killzone_london"] = "rgba(100,150,200,0.06)"
    c["killzone_ny"] = "rgba(255,180,80,0.08)"


def _make_empty_figure(msg: str = "无数据") -> go.Figure:
    """创建一个带有提示信息的空图表。"""
    fig = go.Figure()
    fig.add_annotation(
        x=0.5, y=0.5, text=msg, showarrow=False,
        font=dict(size=18, color="#888"),
    )
    fig.update_layout(
        template="plotly_dark",
        height=400,
        paper_bgcolor=COLORS["paper"],
        plot_bgcolor=COLORS["bg"],
    )
    return fig


# ============================================================
# 导出 / 保存
# ============================================================

def save_chart(
    fig: go.Figure,
    filename: str,
    output_dir: Optional[str] = None,
    formats: Tuple[str, ...] = ("html",),
) -> Dict[str, str]:
    """保存图表到文件。

    参数：
        fig: plotly Figure 对象
        filename: 文件名（不含扩展名）
        output_dir: 输出目录，默认为 results/
        formats: 输出格式，可选 "html" / "png" / "svg"

    返回：
        {格式: 文件路径} 字典
    """
    out_dir = Path(output_dir) if output_dir else RESULTS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)

    saved = {}
    for fmt in formats:
        filepath = out_dir / f"{filename}.{fmt}"
        if fmt == "html":
            fig.write_html(str(filepath))
        elif fmt == "png":
            fig.write_image(str(filepath), scale=2)
        elif fmt == "svg":
            fig.write_image(str(filepath))
        saved[fmt] = str(filepath)

    return saved


# ============================================================
# 命令行入口（测试用）
# ============================================================

if __name__ == "__main__":
    """快速测试：生成一张示例图表并保存为 HTML。"""
    import sys
    sys.path.insert(0, str(Path(__file__).parent.parent))

    from src.strategy.signal import generate_signals
    from tests.test_phase4 import make_1h_data, make_5m_data

    print("▶ 生成模拟数据...")
    df_1h = make_1h_data(200)
    df_5m = make_5m_data(600)

    print("▶ 计算指标和信号...")
    result = generate_signals(df_1h, df_5m, verbose=False)

    print("▶ 绘制 SMC 图表...")
    fig = plot_smc_chart(
        result["df_5m_enriched"],
        signals=result["signals"],
        bias=result["bias"],
        lookback=300,
        title="ICT 2022 SMC — 模拟数据可视化",
    )

    # 保存
    files = save_chart(fig, "smc_test_chart", formats=("html",))
    print(f"✅ 图表已保存: {files['html']}")

    # 信号分布图
    if not result["signals"].empty:
        fig2 = plot_signal_distribution(result["signals"])
        files2 = save_chart(fig2, "smc_signal_dist", formats=("html",))
        print(f"✅ 信号分布图已保存: {files2['html']}")

    print("完成！在浏览器中打开 HTML 文件查看交互式图表。")
