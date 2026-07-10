"""Phase 1 验证脚本 — 测试 utils.py 所有函数"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd
import numpy as np
from datetime import datetime, timezone

from src.utils import (
    is_killzone, mark_killzone, calc_atr, calc_position_size,
    fib_extension, calc_rr_ratio, calc_drawdown, max_drawdown,
    ensure_datetime_index, filter_killzone_only,
)

def test_is_killzone():
    # London: 07:00-10:00 UTC
    london = datetime(2026, 6, 25, 8, 0, tzinfo=timezone.utc)
    in_z, name, pri = is_killzone(london)
    assert in_z == True, f"8:00 应在 London Killzone: got {in_z}"
    assert name == "London", f"应为 London: got {name}"
    print(f"  [PASS] London Killzone 检测: {london}")

    # New York: 13:30-16:30 UTC
    ny = datetime(2026, 6, 25, 14, 0, tzinfo=timezone.utc)
    in_z, name, pri = is_killzone(ny)
    assert in_z == True, f"14:00 应在 NY Killzone: got {in_z}"
    assert name == "New_York", f"应为 New_York: got {name}"
    assert pri == 1, f"NY 优先级应为 1: got {pri}"
    print(f"  [PASS] New York Killzone 检测: {ny}")

    # 非 Killzone
    non_kz = datetime(2026, 6, 25, 12, 0, tzinfo=timezone.utc)
    in_z, name, pri = is_killzone(non_kz)
    assert in_z == False, f"12:00 不应在 Killzone: got {in_z}"
    print(f"  [PASS] 非 Killzone 检测: {non_kz}")

    # 边界: London 开始
    london_start = datetime(2026, 6, 25, 7, 0, tzinfo=timezone.utc)
    in_z, _, _ = is_killzone(london_start)
    assert in_z == True, "7:00 应在 London Killzone"
    print(f"  [PASS] London 开始边界: {london_start}")

    # 边界: London 结束前一刻
    london_end = datetime(2026, 6, 25, 9, 59, tzinfo=timezone.utc)
    in_z, _, _ = is_killzone(london_end)
    assert in_z == True, "9:59 应在 London Killzone"
    print(f"  [PASS] London 结束边界: {london_end}")


def test_mark_killzone():
    df = pd.DataFrame({
        "timestamp": pd.to_datetime([
            datetime(2026, 6, 25, 8, 0, tzinfo=timezone.utc),
            datetime(2026, 6, 25, 14, 0, tzinfo=timezone.utc),
            datetime(2026, 6, 25, 12, 0, tzinfo=timezone.utc),
        ])
    })
    df = mark_killzone(df)
    assert df["is_killzone"].tolist() == [True, True, False]
    assert df["killzone_name"].tolist() == ["London", "New_York", ""]
    print(f"  [PASS] mark_killzone: {df['is_killzone'].tolist()}")


def test_calc_atr():
    np.random.seed(42)
    n = 30
    prices = 100 + np.cumsum(np.random.randn(n) * 0.5)
    df = pd.DataFrame({
        "high": prices + np.abs(np.random.randn(n)) * 0.5,
        "low": prices - np.abs(np.random.randn(n)) * 0.5,
        "close": prices,
    })
    atr = calc_atr(df, period=14)
    assert atr.notna().sum() > 0, "ATR 应至少有一个非空值"
    assert (atr.dropna() > 0).all(), "ATR 必须全为正"
    print(f"  [PASS] calc_atr: 最后值={atr.iloc[-1]:.4f}, 非空={atr.notna().sum()}")


def test_position_size():
    size = calc_position_size(capital=10000, entry_price=50000, stop_price=49000, risk_pct=0.01)
    expected = 10000 * 0.01 / (50000 * 0.02)  # = 100 / 1000 = 0.1
    assert abs(size - expected) < 0.001, f"仓位应为 {expected}: got {size}"
    print(f"  [PASS] calc_position_size: {size:.4f}")

    # 零风险 = 零仓位
    size0 = calc_position_size(10000, 100, 100)
    assert size0 == 0.0, "止损=入场时仓位应为 0"
    print(f"  [PASS] calc_position_size 零风险: {size0}")


def test_fib_extension():
    fib = fib_extension(start=100, end=120, retrace=110)
    assert abs(fib[1.618] - 122.36) < 0.1, f"Fib 1.618 应为 122.36: got {fib[1.618]}"
    assert abs(fib[2.618] - 142.36) < 0.1, f"Fib 2.618 应为 142.36: got {fib[2.618]}"
    print(f"  [PASS] fib_extension: {fib}")

    # 下跌趋势
    fib_down = fib_extension(start=120, end=100, retrace=110)
    assert fib_down[1.618] < 110, "下跌趋势中 Fib 扩展应在回撤点下方"
    print(f"  [PASS] fib_extension 下跌趋势: {fib_down}")


def test_rr_ratio():
    rr = calc_rr_ratio(entry_price=100, stop_price=98, target_price=106)
    assert abs(rr - 3.0) < 0.01, f"R:R 应为 3.0: got {rr}"
    print(f"  [PASS] calc_rr_ratio: {rr:.2f}")

    rr_bad = calc_rr_ratio(100, 98, 101)
    assert rr_bad < 2.0, f"差 R:R 应 < 2: got {rr_bad}"
    print(f"  [PASS] calc_rr_ratio 差 R:R: {rr_bad:.2f}")


def test_drawdown():
    eq = pd.Series([100, 105, 103, 108, 102, 110], dtype=float)
    dd = max_drawdown(eq)
    # 峰值 108, 最低 102 → dd = (102-108)/108 = -0.0556
    assert abs(dd - 0.0556) < 0.01, f"最大回撤应为 ~5.56%: got {dd:.4f}"
    print(f"  [PASS] max_drawdown: {dd:.4f}")

    # 无回撤情况
    eq_up = pd.Series([100, 105, 110, 115], dtype=float)
    dd_up = max_drawdown(eq_up)
    assert dd_up == 0.0, f"持续上涨回撤应为 0: got {dd_up}"
    print(f"  [PASS] max_drawdown 无回撤: {dd_up}")


def test_filter_killzone():
    df = pd.DataFrame({
        "timestamp": pd.to_datetime([
            datetime(2026, 6, 25, 8, 0, tzinfo=timezone.utc),
            datetime(2026, 6, 25, 9, 0, tzinfo=timezone.utc),
            datetime(2026, 6, 25, 12, 0, tzinfo=timezone.utc),
            datetime(2026, 6, 25, 14, 0, tzinfo=timezone.utc),
        ]),
        "close": [100, 101, 102, 103],
    })
    filtered = filter_killzone_only(df)
    assert len(filtered) == 3, f"应保留 3 根 Killzone K 线: got {len(filtered)}"
    print(f"  [PASS] filter_killzone_only: 过滤后 {len(filtered)} 条")


if __name__ == "__main__":
    print("=== Phase 1 验证: src/utils.py ===\n")
    tests = [
        ("is_killzone", test_is_killzone),
        ("mark_killzone", test_mark_killzone),
        ("calc_atr", test_calc_atr),
        ("calc_position_size", test_position_size),
        ("fib_extension", test_fib_extension),
        ("calc_rr_ratio", test_rr_ratio),
        ("max_drawdown", test_drawdown),
        ("filter_killzone_only", test_filter_killzone),
    ]
    passed = 0
    for name, fn in tests:
        try:
            fn()
            passed += 1
        except Exception as e:
            print(f"  [FAIL] {name}: {e}")

    print(f"\n=== 结果: {passed}/{len(tests)} 测试通过 ===")
    if passed == len(tests):
        print("[PHASE 1 VERIFIED] 所有工具函数验证通过 ✅")
    else:
        print("[PHASE 1 FAILED] 存在未通过的测试 ❌")
        exit(1)
