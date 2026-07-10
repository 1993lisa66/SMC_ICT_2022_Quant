"""
Phase 5 验证测试 — 可视化与探索

测试项:
1. plot_smc_chart: 基本渲染无崩溃
2. plot_smc_chart: lookback 参数过滤
3. plot_smc_chart: 各图层开关控制
4. plot_entry_detail: 聚焦单笔信号
5. plot_signal_distribution: 信号分布图表
6. plot_confluence_heatmap: Confluence 热力图
7. plot_rr_distribution: R:R 分布直方图
8. save_chart: HTML/PNG 导出
9. 集成测试: 完整流水线生成图表
"""

import os
import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

# 确保项目根在 path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.visualizer import (
    plot_smc_chart,
    plot_quick,
    plot_entry_detail,
    plot_signal_distribution,
    plot_confluence_heatmap,
    plot_rr_distribution,
    save_chart,
)
from src.strategy.signal import generate_signals


# ============================================================
# 测试辅助
# ============================================================

_passed = 0
_failed = 0


def check(condition, msg):
    global _passed, _failed
    if condition:
        _passed += 1
        print(f"  [✓] {msg}")
    else:
        _failed += 1
        print(f"  [✗] {msg}")


def make_1h_data(n=200, seed=42):
    """生成 1H OHLC 模拟数据。"""
    rng = np.random.RandomState(seed)
    dates = pd.date_range("2025-01-01", periods=n, freq="h", tz="UTC")
    t = 4 + np.cumsum(rng.randn(n) * 0.15)
    t += np.sin(np.linspace(0, 4 * np.pi, n)) * 2
    price = 50000 + t * 100
    open_p = price + rng.randn(n) * 50
    close_p = price + rng.randn(n) * 50
    high_p = np.maximum(open_p, close_p) + np.abs(rng.randn(n)) * 80
    low_p = np.minimum(open_p, close_p) - np.abs(rng.randn(n)) * 80
    volume = np.abs(rng.randn(n)) * 500 + 50
    return pd.DataFrame(
        {"open": open_p, "high": high_p, "low": low_p, "close": close_p, "volume": volume},
        index=dates,
    )


def make_5m_data(n=600, seed=43, trend="mixed"):
    """生成 5M OHLC 模拟数据。"""
    rng = np.random.RandomState(seed)
    dates = pd.date_range("2025-01-01", periods=n, freq="5min", tz="UTC")
    if trend == "up":
        t = np.linspace(0, 8, n)
    elif trend == "down":
        t = np.linspace(8, 0, n)
    else:
        t = 4 + np.cumsum(rng.randn(n) * 0.2)
        t += np.sin(np.linspace(0, 8 * np.pi, n)) * 1.5
    price = 50000 + t * 100
    open_p = price + rng.randn(n) * 30
    close_p = price + rng.randn(n) * 30
    high_p = np.maximum(open_p, close_p) + np.abs(rng.randn(n)) * 40
    low_p = np.minimum(open_p, close_p) - np.abs(rng.randn(n)) * 40
    volume = np.abs(rng.randn(n)) * 100 + 10
    return pd.DataFrame(
        {"open": open_p, "high": high_p, "low": low_p, "close": close_p, "volume": volume},
        index=dates,
    )


def get_enriched_data():
    """获取增强后的 DataFrame（含所有 SMC 指标）。"""
    df_1h = make_1h_data(200)
    df_5m = make_5m_data(600)
    result = generate_signals(df_1h, df_5m, verbose=False)
    return result["df_5m_enriched"], result["signals"], result["bias"]


# ============================================================
# 测试用例
# ============================================================

def test_basic_chart():
    """验证基本 SMC 图表渲染无崩溃。"""
    print("\n▶ Test 1: 基本 SMC 图表渲染")
    df, signals, bias = get_enriched_data()

    fig = plot_smc_chart(
        df, signals=signals, bias=bias,
        lookback=200,
        title="Test SMC Chart",
    )

    check(fig is not None, "Figure 创建成功")
    check(hasattr(fig, "data"), "Figure 包含 data 属性")
    check(len(fig.data) > 0, "Figure 至少包含一个 trace")
    # K线 + 成交量 + 指标标记
    check(len(fig.data) >= 2, f"至少有 K 线 + 成交量 trace（实际: {len(fig.data)}）")


def test_lookback_filter():
    """验证 lookback 和日期过滤参数。"""
    print("\n▶ Test 2: 时间范围过滤")
    df, signals, bias = get_enriched_data()

    # lookback = 50
    fig1 = plot_smc_chart(df, lookback=50)
    check(fig1 is not None, "lookback=50 渲染成功")

    # start-end 过滤
    start = df.index[100].strftime("%Y-%m-%d")
    end = df.index[200].strftime("%Y-%m-%d")
    fig2 = plot_smc_chart(df, start=start, end=end)
    check(fig2 is not None, f"start-end 过滤渲染成功 ({start} ~ {end})")

    # 无 lookback 限制
    fig3 = plot_smc_chart(df)
    check(fig3 is not None, "无过滤限制渲染成功")


def test_layer_toggles():
    """验证各图层开关控制。"""
    print("\n▶ Test 3: 图层开关控制")
    df, signals, bias = get_enriched_data()

    # 逐个关闭图层
    toggles = [
        {"show_fvg": False},
        {"show_ob": False},
        {"show_swings": False},
        {"show_bos_choch": False},
        {"show_liquidity": False},
        {"show_killzone": False},
        {"show_signals": False},
        {},  # 全部默认
    ]

    for i, kwargs in enumerate(toggles):
        fig = plot_smc_chart(df, signals=signals, lookback=100, **kwargs)
        check(fig is not None, f"图层配置 {i+1}: {list(kwargs.keys())} 渲染成功")


def test_plot_quick():
    """验证快捷绘图函数。"""
    print("\n▶ Test 4: plot_quick 快捷函数")
    df, signals, bias = get_enriched_data()

    fig = plot_quick(df, lookback=150, title="Quick Preview")
    check(fig is not None, "plot_quick 渲染成功")
    check(len(fig.data) > 0, "plot_quick 包含数据")


def test_entry_detail():
    """验证聚焦单笔信号的图表。"""
    print("\n▶ Test 5: 单笔入场详情")
    df, signals, bias = get_enriched_data()

    if not signals.empty:
        fig = plot_entry_detail(df, signals, signal_idx=0, context_bars=80)
        check(fig is not None, "plot_entry_detail 渲染成功")

        # 超出范围的信号索引
        fig2 = plot_entry_detail(df, signals, signal_idx=999, context_bars=50)
        check(fig2 is not None, "无效信号索引不崩溃")
    else:
        check(True, "无信号跳过（预期）")
        check(True, "无信号跳过（预期）")


def test_signal_distribution_chart():
    """验证信号分布图表。"""
    print("\n▶ Test 6: 信号分布图表")
    df, signals, bias = get_enriched_data()

    fig = plot_signal_distribution(signals)
    check(fig is not None, "信号分布图渲染成功")

    # 空信号
    fig2 = plot_signal_distribution(pd.DataFrame())
    check(fig2 is not None, "空信号不崩溃")


def test_confluence_heatmap():
    """验证 Confluence 热力图。"""
    print("\n▶ Test 7: Confluence 条件热力图")
    df, signals, bias = get_enriched_data()

    fig = plot_confluence_heatmap(df)
    check(fig is not None, "Confluence 热力图渲染成功")

    # 无 Confluence 列
    empty_df = df[["open", "high", "low", "close"]].copy()
    fig2 = plot_confluence_heatmap(empty_df)
    check(fig2 is not None, "无 Confluence 列不崩溃")


def test_rr_distribution():
    """验证 R:R 分布直方图。"""
    print("\n▶ Test 8: R:R 分布图表")
    df, signals, bias = get_enriched_data()

    fig = plot_rr_distribution(signals)
    check(fig is not None, "R:R 分布图渲染成功")

    fig2 = plot_rr_distribution(pd.DataFrame())
    check(fig2 is not None, "空信号 R:R 分布不崩溃")


def test_save_chart():
    """验证图表保存为文件。"""
    print("\n▶ Test 9: 图表导出保存")
    df, signals, bias = get_enriched_data()

    fig = plot_smc_chart(df, signals=signals, lookback=100)

    with tempfile.TemporaryDirectory() as tmpdir:
        # 保存 HTML
        files = save_chart(fig, "test_smc", output_dir=tmpdir, formats=("html",))
        check("html" in files, "HTML 文件路径返回")
        check(os.path.exists(files["html"]), "HTML 文件已创建")
        check(os.path.getsize(files["html"]) > 0, "HTML 文件非空")

        # 验证 HTML 内容包含关键元素
        with open(files["html"]) as f:
            content = f.read()
        check("Plotly" in content, "HTML 含 Plotly 引用")
        check("smc" in content.lower() or "test" in content.lower(),
              "HTML 含标题信息")


def test_light_mode():
    """验证浅色主题切换。"""
    print("\n▶ Test 10: 浅色主题")
    df, signals, bias = get_enriched_data()

    fig = plot_smc_chart(df, signals=signals, lookback=100, dark_mode=False)
    check(fig is not None, "浅色模式渲染成功")


def test_integration():
    """集成测试：完整流水线。"""
    print("\n▶ Test 11: 集成测试 - 完整流水线")
    df_1h = make_1h_data(200, seed=99)
    df_5m = make_5m_data(500, seed=99, trend="up")

    result = generate_signals(df_1h, df_5m, verbose=False)
    enriched = result["df_5m_enriched"]
    signals = result["signals"]
    bias = result["bias"]

    # 1. 主图表
    fig1 = plot_smc_chart(enriched, signals=signals, bias=bias,
                          lookback=200, title="集成测试")
    check(fig1 is not None, "主图表渲染成功")

    # 2. 信号分布
    fig2 = plot_signal_distribution(signals)
    check(fig2 is not None, "信号分布渲染成功")

    # 3. R:R 分布
    fig3 = plot_rr_distribution(signals)
    check(fig3 is not None, "R:R 分布渲染成功")

    # 4. 保存全部图表
    with tempfile.TemporaryDirectory() as tmpdir:
        for name, fig in [
            ("integration_main", fig1),
            ("integration_signals", fig2),
            ("integration_rr", fig3),
        ]:
            files = save_chart(fig, name, output_dir=tmpdir, formats=("html",))
            check(os.path.exists(files["html"]), f"{name}.html 保存成功")


# ============================================================
# 主入口
# ============================================================

if __name__ == "__main__":
    print("=" * 60)
    print("Phase 5 验证 — 可视化与探索")
    print("=" * 60)

    test_basic_chart()
    test_lookback_filter()
    test_layer_toggles()
    test_plot_quick()
    test_entry_detail()
    test_signal_distribution_chart()
    test_confluence_heatmap()
    test_rr_distribution()
    test_save_chart()
    test_light_mode()
    test_integration()

    print(f"\n{'=' * 60}")
    print(f"结果: {_passed} 通过, {_failed} 失败")
    if _failed == 0:
        print("✅ Phase 5 所有测试通过！")
        sys.exit(0)
    else:
        print("❌ 存在失败测试")
        sys.exit(1)
