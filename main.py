"""
ICT 2022 SMC 量化交易系统 — 主入口

用法：
    python main.py <command> [options]

命令：
    download        下载所有配置交易对的历史数据
    backtest        运行完整回测并生成报告
    optimize        参数网格搜索优化
    live            启动实时交易引擎
    test            运行全部验证测试
    signals         查看历史开仓信号记录

选项（live）：
    --real          使用真实 API 下单
    --auto          启用全自动交易
    --binance       使用 Binance（默认 OKX）
    --sandbox       使用沙盒环境
    --symbols=BTC,ETH  指定交易对

选项（signals）：
    --recent=N      最近 N 条（默认50）
    --symbol=BTC/USDT   交易对筛选
    --direction=LONG    方向筛选

示例：
    python main.py download
    python main.py backtest
    python main.py test
    python main.py live --real --auto
    python main.py signals --recent=20
"""

import os
import sys
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

PROJECT_DIR = Path(__file__).resolve().parent


# ============================================================
# 验证命令
# ============================================================

def run_test():
    """运行全部验证测试（Phase 2~6）。"""
    phases = [
        ("Phase 2 — 指标验证", "tests/test_indicators.py"),
        ("Phase 3 — 策略验证", "tests/test_strategy.py"),
        ("Phase 4 — 回测验证", "tests/test_phase4.py"),
        ("Phase 5 — 可视化验证", "tests/test_phase5.py"),
        ("Phase 6 — 实时交易验证", "tests/test_phase6.py"),
    ]

    passed = 0
    for name, script in phases:
        print(f"\n▶ 运行 {name}\n")
        result = subprocess.run(
            [sys.executable, script],
            cwd=str(PROJECT_DIR),
        )
        if result.returncode == 0:
            passed += 1
            print(f"\n✅ {name} 通过")
        else:
            print(f"\n❌ {name} 失败")

    print(f"\n{'=' * 60}")
    print(f"结果: {passed}/{len(phases)} 阶段通过")
    return passed == len(phases)


# ============================================================
# 功能命令
# ============================================================

def run_download():
    """下载所有配置交易对的历史数据。"""
    from src.data_loader import download_all_pairs
    from config.settings import MONITORED_SYMBOLS

    print(f"\n▶ 下载数据 — {len(MONITORED_SYMBOLS)} 个交易对")
    print(f"  品种: {', '.join(MONITORED_SYMBOLS)}")

    try:
        results = download_all_pairs(
            since=datetime(2025, 1, 1, tzinfo=timezone.utc),
            verbose=True,
        )
        print(f"\n✅ 下载完成: {len(results)}/{len(MONITORED_SYMBOLS)} 个交易对")
        for sym, (df_1h, df_5m) in results.items():
            print(f"  {sym}: 1H={len(df_1h)}条, 5M={len(df_5m)}条")
        return True
    except Exception as e:
        print(f"\n❌ 下载失败: {e}")
        return False


def run_backtest():
    """运行回测并生成报告。"""
    from src.data_loader import load_or_download
    from src.backtest import run_backtest as bt_run
    from src.report import generate_report, format_text_report
    from config.settings import SYMBOL, INITIAL_CAPITAL, COMMISSION_PCT

    print(f"\n▶ 运行回测 — {SYMBOL}")

    # 加载/增量更新数据
    print("加载数据...")
    df_1h = load_or_download(SYMBOL, "1h", verbose=False)
    df_5m = load_or_download(SYMBOL, "5m", verbose=False)

    if df_1h is None or df_5m is None or len(df_1h) < 100:
        print("❌ 数据不足，请先运行: python main.py download")
        return False

    print(f"  1H: {len(df_1h)} 条 | 5M: {len(df_5m)} 条")

    result = bt_run(
        df_1h, df_5m,
        capital=INITIAL_CAPITAL,
        commission=COMMISSION_PCT,
        min_confluence=2,
        min_rr=1.5,
        verbose=True,
    )

    # 生成报告
    try:
        files = generate_report(result)
        print(f"\n报告文件: {', '.join(str(v) for v in files.values())}")
    except Exception as e:
        print(f"⚠️ 图表生成失败: {e}")

    print(format_text_report(result))
    return True


def run_optimize():
    """运行参数网格搜索。"""
    from src.data_loader import load_or_download
    from src.optimize import grid_search
    from config.settings import SYMBOL

    print(f"\n▶ 参数优化 — {SYMBOL}")

    df_1h = load_or_download(SYMBOL, "1h", verbose=False)
    df_5m = load_or_download(SYMBOL, "5m", verbose=False)

    if df_1h is None or len(df_1h) < 500:
        print("❌ 数据不足，请先运行: python main.py download")
        return False

    param_grid = {
        "swing_length": [5, 10, 15],
        "fvg_min_gap_pct": [0.03, 0.05, 0.1],
        "min_confluence": [2, 3],
        "min_rr": [1.5, 2.0, 2.5],
    }

    results = grid_search(
        df_1h, df_5m,
        param_grid=param_grid,
        metric="profit_factor",
        verbose=True,
    )

    if not results.empty:
        results_dir = PROJECT_DIR / "results"
        results_dir.mkdir(parents=True, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        csv_path = results_dir / f"optimization_{ts}.csv"
        results.to_csv(csv_path)
        print(f"\n优化结果已保存: {csv_path}")

    return True


def run_live():
    """启动实时交易引擎。"""
    from src.live_trader import LiveTrader, print_summary
    from config.settings import EXCHANGE_ID, INITIAL_CAPITAL
    from config.credentials import check_credentials, has_credentials

    # 解析参数
    args = sys.argv[2:]
    dry_run = True
    auto_trade = False
    sandbox = False
    exchange_id = EXCHANGE_ID
    scan_interval = 300
    capital = INITIAL_CAPITAL
    symbols = None

    for arg in args:
        if arg == "--real":
            has_api = has_credentials(exchange_id)
            if not has_api:
                print(f"❌ 缺少 {exchange_id.upper()} API 凭据，无法启用实盘模式。")
                print("   请在 .env 中设置交易所 API 凭据")
                return False
            dry_run = False
        elif arg == "--auto":
            auto_trade = True
        elif arg == "--sandbox":
            dry_run = False
            sandbox = True
        elif arg == "--binance":
            exchange_id = "binance"
        elif arg.startswith("--interval="):
            try:
                scan_interval = int(arg.split("=")[1])
            except ValueError:
                pass
        elif arg.startswith("--capital="):
            try:
                capital = float(arg.split("=")[1])
            except ValueError:
                pass
        elif arg.startswith("--symbols="):
            symbols = [s.strip() for s in arg.split("=", 1)[1].split(",") if s.strip()]

    if auto_trade and dry_run:
        print("⚠️ 自动交易需要 --real 模式")
        auto_trade = False

    from config.settings import MONITORED_SYMBOLS as default_symbols
    syms = symbols or default_symbols

    print(f"\n▶ 启动 SMC 实时交易引擎")
    print(f"  交易所: {exchange_id.upper()}")
    print(f"  品种: {', '.join(syms)}")
    print(f"  模式: {'实盘' if not dry_run else '模拟'} | "
          f"{'全自动' if auto_trade else '半自动'}")
    print(f"  资金: ${capital:,.0f}")
    print("  Ctrl+C 安全退出\n")

    trader = LiveTrader(
        symbols=syms,
        scan_interval=scan_interval,
        auto_trade=auto_trade,
        capital=capital,
        dry_run=dry_run,
        sandbox=sandbox,
        exchange_id=exchange_id,
    )

    if not trader.initialize():
        print("初始化失败")
        return False

    try:
        trader.run()
    except KeyboardInterrupt:
        pass

    print_summary()
    return True


def run_signals():
    """查看历史开仓信号。"""
    args = sys.argv[2:]
    recent_n = 50
    filter_symbol = None
    filter_date = None
    filter_direction = None

    for arg in args:
        if arg.startswith("--recent="):
            recent_n = int(arg.split("=")[1])
        elif arg.startswith("--symbol="):
            filter_symbol = arg.split("=")[1]
        elif arg.startswith("--date="):
            filter_date = arg.split("=")[1]
        elif arg.startswith("--direction="):
            filter_direction = arg.split("=")[1].upper()

    logs_dir = PROJECT_DIR / "logs"
    signal_files = sorted(logs_dir.glob("signals_*.csv"), reverse=True)

    if not signal_files:
        print("\n暂无信号记录。运行 python main.py live 开始监控后会生成信号日志。")
        return False

    if filter_date:
        signal_files = [f for f in signal_files if filter_date in f.stem]

    if not signal_files:
        print(f"\n未找到匹配的信号文件（日期: {filter_date}）。")
        return False

    all_signals = []
    for f in signal_files:
        try:
            all_signals.append(pd.read_csv(f))
        except Exception:
            pass

    if not all_signals:
        print("\n未找到有效的信号数据。")
        return False

    df = pd.concat(all_signals, ignore_index=True)

    if filter_symbol:
        df = df[df["symbol"].astype(str).str.contains(filter_symbol, na=False)]
    if filter_direction:
        df = df[df["direction"].astype(str).str.upper() == filter_direction]

    if df.empty:
        print(f"\n暂无符合条件的信号（品种={filter_symbol or '全部'}, "
              f"方向={filter_direction or '全部'}）")
        return True

    if "timestamp" in df.columns:
        try:
            df["_ts"] = pd.to_datetime(df["timestamp"], utc=True)
            df = df.sort_values("_ts", ascending=False)
        except Exception:
            pass
    df = df.head(recent_n)

    total = len(df)
    long_count = (df["direction"].astype(str).str.upper() == "LONG").sum() if "direction" in df.columns else 0
    short_count = total - long_count
    syms = df["symbol"].unique() if "symbol" in df.columns else ["N/A"]
    avg_score = df["confluence_score"].mean() if "confluence_score" in df.columns else 0

    print(f"\n{'=' * 80}")
    print(f"📡 历史开仓信号")
    print(f"{'=' * 80}")
    print(f"品种: {', '.join(str(s) for s in syms)} | 共 {total} 条 | "
          f"LONG={long_count} / SHORT={short_count} | 平均评分: {avg_score:.1f}/5")
    print(f"{'─' * 80}")

    header = f"{'时间':<20} {'品种':<12} {'方向':<8} {'入场价':>10} {'止损':>10} {'TP2':>10} {'R:R':>6} {'评分':>4}"
    print(header)
    print(f"{'─' * len(header)}")

    for _, row in df.iterrows():
        ts = row.get("timestamp", "")
        if hasattr(ts, "strftime"):
            ts = ts.strftime("%Y-%m-%d %H:%M")
        elif isinstance(ts, str):
            ts = ts[:16]
        sym = str(row.get("symbol", ""))[:12]
        direction = str(row.get("direction", ""))
        entry = float(row.get("entry_price", 0))
        sl = float(row.get("stop_loss", 0))
        tp2 = float(row.get("tp2", 0))
        rr2 = float(row.get("rr2", 0))
        score = int(row.get("confluence_score", 0))

        icon = "🟢" if direction.upper() == "LONG" else "🔴"
        print(f"{ts:<20} {sym:<12} {icon} {direction:<5} "
              f"{entry:>10.2f} {sl:>10.2f} {tp2:>10.2f} "
              f"{rr2:>5.1f} {score:>4}")

    print(f"{'─' * 80}")
    print(f"共 {total} 条信号")
    return True


# ============================================================
# 命令分发
# ============================================================

COMMANDS = {
    "download":  (run_download,  "下载所有配置交易对的历史数据"),
    "backtest":  (run_backtest,  "运行完整回测并生成报告"),
    "optimize":  (run_optimize,  "参数网格搜索优化"),
    "live":      (run_live,      "启动实时交易引擎"),
    "test":      (run_test,      "运行全部验证测试 (Phase 2~6)"),
    "signals":   (run_signals,   "查看历史开仓信号记录"),
}

if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] in ("--help", "-h"):
        print(__doc__)
        print("可用命令:")
        for name, (_, desc) in COMMANDS.items():
            print(f"  {name:<14} {desc}")
        sys.exit(0)

    cmd = sys.argv[1].lower()

    if cmd not in COMMANDS:
        print(f"未知命令: {cmd}")
        print(f"可用命令: {', '.join(COMMANDS)}")
        sys.exit(1)

    fn, _ = COMMANDS[cmd]
    success = fn()
    sys.exit(0 if success else 1)
