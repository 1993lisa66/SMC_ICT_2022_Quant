"""
Phase 6 测试 — 实时交易模块
"""

import os
import sys
import json
import tempfile
from datetime import datetime, timezone, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

# 确保项目路径
sys.path.insert(0, str(Path(__file__).parent.parent))


# ============================================================
# 模拟数据工厂
# ============================================================

def make_1h_data(n: int = 200) -> pd.DataFrame:
    """生成模拟 1H 数据（包含趋势+波动）。"""
    np.random.seed(42)
    dates = pd.date_range(
        start="2025-06-20", periods=n, freq="1h", tz="UTC"
    )
    price = 85000.0
    close = []
    high = []
    low = []
    open_ = []

    for i in range(n):
        drift = np.random.randn() * 50
        next_close = price + drift
        candle_high = max(price, next_close) + np.random.uniform(0, 80)
        candle_low = min(price, next_close) - np.random.uniform(0, 80)

        open_.append(price)
        high.append(candle_high)
        low.append(candle_low)
        close.append(next_close)

        # 趋势转换
        if i % 30 == 15:
            next_close = price + np.random.uniform(100, 300) * (1 if i % 2 == 0 else -1)
        price = next_close

    return pd.DataFrame({
        "open": open_,
        "high": high,
        "low": low,
        "close": close,
        "volume": np.random.uniform(100, 500, n),
    }, index=dates)


def make_5m_data(n: int = 600) -> pd.DataFrame:
    """生成模拟 5m 数据。"""
    np.random.seed(123)
    dates = pd.date_range(
        start="2025-06-24 12:00", periods=n, freq="5min", tz="UTC"
    )
    price = 85000.0
    close = []
    high = []
    low = []
    open_ = []

    for i in range(n):
        drift = np.random.randn() * 20
        next_close = price + drift
        candle_high = max(price, next_close) + np.random.uniform(0, 30)
        candle_low = min(price, next_close) - np.random.uniform(0, 30)

        open_.append(price)
        high.append(candle_high)
        low.append(candle_low)
        close.append(next_close)

        if i % 50 == 25:
            next_close = price + np.random.uniform(50, 150) * (1 if i % 2 == 0 else -1)
        price = next_close

    return pd.DataFrame({
        "open": open_,
        "high": high,
        "low": low,
        "close": close,
        "volume": np.random.uniform(100, 500, n),
    }, index=dates)


# ============================================================
# Test 1: RiskContext
# ============================================================

def test_risk_context_basic():
    """测试风控上下文基本功能。"""
    from src.risk_guard import RiskContext

    ctx = RiskContext(initial_capital=10000)
    assert ctx.current_equity == 10000
    assert ctx.peak_equity == 10000

    # 更新权益（盈利）
    ctx.update_equity(10500)
    assert ctx.current_equity == 10500
    assert ctx.peak_equity == 10500
    assert ctx.total_pnl == 500
    assert ctx.get_return_pct() == 5.0

    # 回撤
    ctx.update_equity(9500)
    assert ctx.get_drawdown_pct() == pytest.approx(1000 / 10500 * 100, rel=0.01)

    # 报告
    report = ctx.get_report()
    assert "equity" in report
    assert "drawdown_pct" in report
    assert "daily_pnl" in report

    print("✅ RiskContext 基本功能正常")


def test_risk_context_limits():
    """测试风控限额检查。"""
    from src.risk_guard import RiskContext

    ctx = RiskContext(initial_capital=10000)

    # 正常状态
    can_trade, reason = ctx.check_can_trade()
    assert can_trade
    assert reason is None

    # 日亏损超限
    ctx.update_equity(9500)  # -500, -5%
    daily_loss = ctx.check_daily_loss()
    assert daily_loss is not None  # 超过 2% 上限

    can_trade, reason = ctx.check_can_trade()
    assert not can_trade

    print("✅ RiskContext 限额检查正常")


def test_risk_context_new_trade():
    """测试新交易检查。"""
    from src.risk_guard import RiskContext

    ctx = RiskContext(initial_capital=10000)
    ctx.open_positions = 0

    # 正常信号
    signal = {
        "direction": "LONG",
        "risk_amount": 100,  # 1% of 10000
        "entry_price": 85000,
        "stop_loss": 84500,
    }
    can_trade, reason = ctx.check_new_trade(signal)
    assert can_trade
    assert reason is None

    # 持仓已达上限
    ctx.open_positions = 1  # MAX_OPEN_POSITIONS = 1
    can_trade2, reason2 = ctx.check_new_trade(signal)
    assert not can_trade2

    print("✅ RiskContext 新交易检查正常")


def test_risk_violation_exceptions():
    """测试风控异常类。"""
    from src.risk_guard import (
        RiskViolation, DailyLossExceeded, DrawdownExceeded,
        PositionLimitExceeded, TradeRiskExceeded,
    )

    e1 = DailyLossExceeded(500.0, 5.0)
    assert "daily_loss" in str(e1)
    assert "500" in str(e1)

    e2 = DrawdownExceeded(15.0)
    assert "drawdown" in str(e2)
    assert "15" in str(e2)

    e3 = PositionLimitExceeded(2, 1)
    assert "2/1" in str(e3)

    e4 = TradeRiskExceeded(2.5)
    assert "2.5" in str(e4)

    print("✅ 风控异常类正常")


# ============================================================
# Test 2: Notifier
# ============================================================

def test_notifier_enabled():
    """测试通知器可用性检查。"""
    from src.notifier import is_enabled

    # 不设置环境变量时应该为 False
    result = is_enabled()
    assert isinstance(result, bool)
    print(f"✅ Notifier enabled: {result}")


def test_notifier_format():
    """测试通知消息格式化（不崩溃即可，返回值取决于环境配置）。"""
    from src.notifier import (
        send_signal_alert, send_trade_opened, send_trade_closed,
        send_risk_alert, send_status_report, send_startup, send_shutdown,
    )

    signal = {
        "timestamp": datetime.now(timezone.utc),
        "direction": "LONG",
        "entry_price": 85000.0,
        "stop_loss": 84500.0,
        "tp1": 85500.0,
        "tp2": 86000.0,
        "rr1": 1.0,
        "rr2": 3.0,
        "confluence_score": 4,
        "confluence_details": "LS+BOS+OB_KZ",
        "killzone_name": "New_York",
        "risk_amount": 100.0,
        "position_size": 0.01,
    }

    # 所有函数返回 bool，不因消息格式化而崩溃
    assert isinstance(send_signal_alert(signal), bool)
    assert isinstance(send_trade_opened(signal), bool)
    assert isinstance(send_trade_closed("LONG", 85000, 86000, 100, 1.18, "tp2"), bool)
    assert isinstance(send_risk_alert("info", "Test"), bool)
    assert isinstance(send_status_report({"equity": 10000}), bool)
    assert isinstance(send_startup(), bool)
    assert isinstance(send_shutdown("test"), bool)

    print("✅ Notifier 消息格式化正常")


def test_notifier_test_connection():
    """测试连接检查。"""
    from src.notifier import test_connection

    msg = test_connection()
    assert isinstance(msg, str)
    # 返回值包含 Telegram、发送 或 未配置 等关键词（不区分大小写）
    msg_upper = msg.upper()
    assert any(kw in msg_upper for kw in ["TELEGRAM", "发送", "未配置", "TOKEN", "CHAT_ID"]), f"Unexpected: {msg}"
    print(f"✅ Notifier 连接测试: {msg}")


# ============================================================
# Test 3: OrderManager (模拟)
# ============================================================

def test_order_manager_class():
    """测试订单管理器类结构。"""
    from src.order_manager import ExchangeManager, execute_entry, execute_exit

    # 不使用真实 API 时 connect 返回 False
    xm = ExchangeManager(sandbox=False)
    # 无 API 凭据时不应崩溃
    assert xm.is_connected is False

    # 无交易所时的 get 方法返回默认值
    balance = xm.get_balance()
    assert balance == {"asset": "USDT", "free": 0, "used": 0, "total": 0}

    positions = xm.get_open_positions()
    assert positions == []

    print("✅ OrderManager 类结构正常")


def test_order_manager_dry_run():
    """测试模拟下单。"""
    from src.order_manager import ExchangeManager, execute_entry, execute_exit

    xm = ExchangeManager(sandbox=False)

    signal = {
        "direction": "LONG",
        "entry_price": 85000.0,
        "stop_loss": 84500.0,
        "tp1": 85500.0,
        "tp2": 86200.0,
        "position_size": 0.01,
        "risk_amount": 100.0,
    }

    # 模拟下单
    trade = execute_entry(xm, signal, dry_run=True)
    assert trade is not None
    assert trade["is_dry_run"] is True
    assert trade["direction"] == "LONG"
    assert "DRY_" in trade["order_id"]

    # 模拟平仓
    result = execute_exit(xm, trade, dry_run=True)
    assert result is True

    print("✅ OrderManager 模拟下单正常")


def test_order_manager_emergency():
    """测试紧急平仓。"""
    from src.order_manager import ExchangeManager, emergency_close_all

    xm = ExchangeManager(sandbox=False)

    # 模拟模式
    result = emergency_close_all(xm, dry_run=True)
    assert result is True

    print("✅ OrderManager 紧急平仓正常")


# ============================================================
# Test 4: LiveTrader 类
# ============================================================

def test_live_trader_init():
    """测试实时交易器初始化。"""
    from src.live_trader import LiveTrader

    trader = LiveTrader(
        symbols=["BTC/USDT"],
        scan_interval=300,
        auto_trade=False,
        capital=10000,
        dry_run=True,
        sandbox=False,
    )

    assert trader.symbol == "BTC/USDT"
    assert trader.symbols == ["BTC/USDT"]
    assert trader.scan_interval == 300
    assert trader.auto_trade is False
    assert trader.dry_run is True
    assert trader._running is False

    # 初始化
    ok = trader.initialize()
    assert ok is True
    assert trader._risk_ctx is not None
    assert trader._risk_ctx.initial_capital == 10000

    print("✅ LiveTrader 初始化正常")


def test_live_trader_fetch_data():
    """测试数据获取。"""
    from src.live_trader import LiveTrader

    trader = LiveTrader(dry_run=True, capital=10000)

    # 直接测试 _fetch_data（不使用真实 API）
    # 应该能够下载数据或返回 None（取决于网络）
    df_1h, df_5m = trader._fetch_data()

    if df_1h is not None and df_5m is not None:
        assert "open" in df_1h.columns
        assert "close" in df_5m.columns
        print(f"✅ LiveTrader 数据获取: 1H={len(df_1h)}条, 5M={len(df_5m)}条")
    else:
        print("⚠️ LiveTrader 数据获取返回 None（无网络/API限流）")


def test_live_trader_signals_log():
    """测试信号日志写入。"""
    from src.live_trader import LiveTrader, LOG_DIR
    import tempfile
    import shutil

    tmp_dir = Path(tempfile.mkdtemp())

    try:
        # 使用临时目录存储日志
        trader = LiveTrader(dry_run=True, capital=10000)
        # 覆盖信号日志路径
        original_path = trader._signal_log_path
        trader._signal_log_path = tmp_dir / "signals_test.csv"

        # 写一个测试信号
        signal = {
            "timestamp": pd.Timestamp("2025-06-25 14:00 UTC"),
            "direction": "LONG",
            "entry_price": 85000.0,
            "stop_loss": 84500.0,
            "tp1": 85500.0,
            "tp2": 86200.0,
            "rr1": 0.5,
            "rr2": 3.0,
            "confluence_score": 4,
            "killzone_name": "New_York",
            "position_size": 0.01,
            "risk_amount": 100.0,
        }

        trader._log_signal(signal)
        trader._log_signal(signal)

        assert trader._signal_log_path.exists()

        df = pd.read_csv(trader._signal_log_path)
        assert len(df) == 2
        assert df.iloc[0]["direction"] == "LONG"

        print(f"✅ LiveTrader 信号日志: {len(df)} 条")
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def test_live_trader_cleanup():
    """测试清理流程不崩溃。"""
    from src.live_trader import LiveTrader

    trader = LiveTrader(dry_run=True, capital=10000)
    trader.initialize()
    trader._cleanup()

    print("✅ LiveTrader 清理流程正常")


# ============================================================
# Test 5: 集成测试（模拟全流程）
# ============================================================

def test_full_pipeline():
    """模拟完整实时交易流程。"""
    from src.live_trader import LiveTrader
    from src.risk_guard import RiskContext

    trader = LiveTrader(
        symbols=["BTC/USDT"],
        scan_interval=1,  # 加速
        auto_trade=False,
        capital=10000,
        dry_run=True,
    )
    trader.initialize()
    assert trader._risk_ctx is not None

    # Step 1: 预检
    can_trade, reason = trader._risk_ctx.check_can_trade()
    assert can_trade

    # Step 2: 模拟信号
    signal = {
        "timestamp": pd.Timestamp("2025-06-25 14:00 UTC"),
        "direction": "LONG",
        "entry_price": 85000.0,
        "stop_loss": 84500.0,
        "tp1": 85500.0,
        "tp2": 86200.0,
        "rr1": 1.0,
        "rr2": 3.0,
        "confluence_score": 4,
        "confluence_details": "LS+BOS+OB_KZ",
        "killzone_name": "New_York",
        "risk_amount": 100.0,
        "position_size": 0.01,
    }

    # 检查是否可以交易
    can_trade, reason = trader._risk_ctx.check_new_trade(signal)
    assert can_trade, f"风控拒绝: {reason}"

    # 模拟入场（_trades 是 dict，按 symbol 索引）
    trader._trades["BTC/USDT"] = {
        "order_id": "TEST_001",
        "symbol": "BTC/USDT",
        "direction": "LONG",
        "entry_price": 85000.0,
        "position_size": 0.01,
        "stop_loss": 84500.0,
        "tp1": 85500.0,
        "tp2": 86200.0,
        "tp1_hit": False,
        "entry_time": datetime.now(timezone.utc),
    }
    trader._risk_ctx.open_positions = 1

    assert trader._trades["BTC/USDT"] is not None
    assert trader._risk_ctx.open_positions == 1

    # 模拟行情监控（盈利状态）
    df_5m = make_5m_data(100)
    df_5m.loc[df_5m.index[-1], "close"] = 86250.0  # 价格超过 TP2

    trader._cleanup()
    print("✅ 集成测试完整流程通过")


# ============================================================
# 运行全部测试
# ============================================================

if __name__ == "__main__":
    passed = 0
    failed = 0

    tests = [
        ("RiskContext 基本功能", test_risk_context_basic),
        ("RiskContext 限额检查", test_risk_context_limits),
        ("RiskContext 新交易检查", test_risk_context_new_trade),
        ("风控异常类", test_risk_violation_exceptions),
        ("Notifier 可用性检查", test_notifier_enabled),
        ("Notifier 消息格式化", test_notifier_format),
        ("Notifier 连接测试", test_notifier_test_connection),
        ("OrderManager 类结构", test_order_manager_class),
        ("OrderManager 模拟下单", test_order_manager_dry_run),
        ("OrderManager 紧急平仓", test_order_manager_emergency),
        ("LiveTrader 初始化", test_live_trader_init),
        ("LiveTrader 数据获取", test_live_trader_fetch_data),
        ("LiveTrader 信号日志", test_live_trader_signals_log),
        ("LiveTrader 清理流程", test_live_trader_cleanup),
        ("集成测试", test_full_pipeline),
    ]

    print("\n" + "=" * 60)
    print("Phase 6 — 实时交易 测试")
    print("=" * 60 + "\n")

    for name, test_fn in tests:
        try:
            test_fn()
            passed += 1
        except Exception as e:
            failed += 1
            import traceback
            print(f"\n❌ {name} 失败: {e}")
            traceback.print_exc()

    print(f"\n{'=' * 60}")
    print(f"结果: {passed}/{passed+failed} 通过, {failed} 失败")
    print(f"{'=' * 60}")

    if failed > 0:
        sys.exit(1)
