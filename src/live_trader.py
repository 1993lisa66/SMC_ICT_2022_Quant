"""
实时交易引擎 — ICT 2022 SMC

核心功能：
- 按 5 分钟 K 线收盘时刻精准扫描，对齐市场节奏
- 拉取 1H + 5m 数据，计算指标并生成信号
- 信号写入日志文件 logs/signals_{date}.csv
- Telegram 推送信号供人工审核（首次运行自动绑定 Chat ID）
- 半自动/全自动下单
- 持仓监控与风控守护
- 默认使用 OKX 交易所，兼容 Binance
"""

import os
import sys
import time
import json
import signal
import logging
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Optional, Dict, List, Tuple

import pandas as pd
import numpy as np

from config.settings import (
    SYMBOL, MONITORED_SYMBOLS, HIGHER_TF, ENTRY_TF,
    SCAN_INTERVAL_SECONDS,
    ENABLE_AUTO_TRADE,
    MAX_OPEN_POSITIONS,
    INITIAL_CAPITAL,
    EXCHANGE_ID,
)
from src.data_loader import download_ohlcv, load_data, validate_ohlcv
from src.strategy.signal import generate_signals, signal_summary
from src.risk_guard import RiskContext, RiskViolation
from src.notifier import (
    is_enabled as notifier_enabled,
    has_bot_token,
    poll_chat_id,
    send_signal_alert,
    send_trade_opened,
    send_trade_closed,
    send_risk_alert,
    send_status_report,
    send_startup,
    send_shutdown,
)
from src.order_manager import (
    ExchangeManager,
    execute_entry,
    execute_exit,
    emergency_close_all,
)

# ============================================================
# 日志配置
# ============================================================

PROJECT_DIR = Path(__file__).parent.parent
LOG_DIR = PROJECT_DIR / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler(LOG_DIR / "live_trader.log", encoding="utf-8"),
        logging.StreamHandler(sys.stdout),
    ],
)
logger = logging.getLogger("LiveTrader")


# ============================================================
# 实时交易引擎
# ============================================================

class LiveTrader:
    """
    ICT 2022 SMC 实时交易引擎 — OKX 优先。

    每根 5m K 线收盘后立即扫描，对齐市场节奏而非盲目轮询。

    用法:
        trader = LiveTrader()
        trader.initialize()
        trader.run()  # 阻塞运行
    """

    def __init__(
        self,
        symbols: List[str] = None,
        scan_interval: int = SCAN_INTERVAL_SECONDS,
        auto_trade: bool = ENABLE_AUTO_TRADE,
        capital: float = INITIAL_CAPITAL,
        dry_run: bool = False,
        sandbox: bool = False,
        exchange_id: str = None,
    ):
        """
        Args:
            symbols: 监控交易对列表，默认 MONITORED_SYMBOLS
            scan_interval: 扫描间隔（秒，默认对齐5mK线收盘）
            auto_trade: 是否自动下单
            capital: 初始资金
            dry_run: 是否模拟运行（不下真实订单）
            sandbox: 是否使用交易所沙盒
            exchange_id: "okx" 或 "binance"
        """
        self.symbols = symbols or MONITORED_SYMBOLS
        self.symbol = self.symbols[0]  # 兼容旧接口
        self.scan_interval = scan_interval
        self.auto_trade = auto_trade
        self.capital = capital
        self.dry_run = dry_run or sandbox
        self.sandbox = sandbox
        self.exchange_id = exchange_id or EXCHANGE_ID

        # 状态
        self._running = False
        self._exchange: Optional[ExchangeManager] = None
        self._risk_ctx: Optional[RiskContext] = None
        self._trades: Dict[str, Optional[Dict]] = {}        # symbol → open_trade
        self._last_signal_ts: Dict[str, Optional[datetime]] = {}  # symbol → last_ts
        self._scan_count: int = 0
        self._start_time: Optional[datetime] = None

        # 信号日志 CSV
        self._signal_log_path = LOG_DIR / f"signals_{datetime.now().strftime('%Y%m%d')}.csv"
        self._trade_log_path = LOG_DIR / "trades.csv"

    # ============================================================
    # 初始化
    # ============================================================

    def initialize(self) -> bool:
        """
        初始化：连接交易所、加载历史数据、设置风控上下文、
        绑定 Telegram Chat ID。

        Returns:
            是否初始化成功
        """
        logger.info("=" * 60)
        logger.info("ICT 2022 SMC 实时交易引擎 — 初始化")
        logger.info("=" * 60)
        logger.info(f"交易所: {self.exchange_id.upper()}")
        logger.info(f"监控品种: {', '.join(self.symbols)}")
        logger.info(f"模式: {'自动交易' if self.auto_trade else '半自动（人工确认）'}")
        logger.info(f"模拟: {'是' if self.dry_run else '否'}")
        logger.info(f"扫描方式: 5m K线收盘对齐")
        logger.info(f"资金: ${self.capital:,.2f}")

        # 0. Telegram Chat ID — 首次运行时自动获取
        self._setup_telegram()

        # 1. 连接交易所
        if not self.dry_run:
            self._exchange = ExchangeManager(
                sandbox=self.sandbox,
                exchange_id=self.exchange_id,
            )
            connected = self._exchange.connect()
            if not connected:
                logger.error(f"{self.exchange_id.upper()} 连接失败！请检查 API 凭据。")
                return False
            logger.info(f"✅ {self.exchange_id.upper()} 连接成功")

            # 获取实际余额
            balance = self._exchange.get_balance()
            usdt_total = balance.get("total", 0)
            if usdt_total > 0:
                self.capital = usdt_total
                logger.info(f"账户余额: ${usdt_total:,.2f}")
            else:
                logger.warning(f"USDT 余额为 0，使用默认资金 ${self.capital:,.2f}")
        else:
            self._exchange = None
            logger.info("✅ 模拟模式（无真实交易所连接）")

        # 2. 初始化风控上下文
        self._risk_ctx = RiskContext(initial_capital=self.capital)
        logger.info("✅ 风控系统就绪")

        # 3. 初始化历史数据（预加载数据到本地缓存）
        logger.info("正在预加载历史数据...")
        try:
            df_1h, df_5m = self._fetch_data()
            if df_1h is None or df_5m is None or len(df_1h) < 50:
                logger.warning("⚠️ 历史数据不足，将在主循环中持续尝试")
            else:
                logger.info(f"✅ 1H: {len(df_1h)}条 | 5M: {len(df_5m)}条")
        except Exception as e:
            logger.error(f"❌ 数据加载失败: {e}")

        # 4. 发送启动通知
        if notifier_enabled():
            send_startup(symbols=self.symbols)

        logger.info("初始化完成，准备运行...")
        return True

    def _setup_telegram(self) -> None:
        """设定 Telegram：若有 Bot Token 但无 Chat ID，则轮询等待用户 /start。"""
        if not has_bot_token():
            logger.info("ℹ️  Telegram Bot 未配置，跳过通知")
            return

        if notifier_enabled():
            logger.info("✅ Telegram 通知就绪")
            return

        # 有 Token 但无 Chat ID → 等待用户发送 /start
        print("\n" + "=" * 60)
        print("📱 Telegram Bot 已配置 Token，但尚未绑定 Chat ID")
        print("=" * 60)
        print("请在 Telegram 找到你的 Bot 并发送 /start 来完成绑定。")
        print(f"等待 120 秒...（超时后将跳过通知功能，稍后重启可重新绑定）\n")

        chat_id = poll_chat_id(timeout=120.0, verbose=True)
        if chat_id:
            logger.info(f"✅ Telegram 已绑定 Chat ID: {chat_id}")
        else:
            logger.warning("⚠️  Chat ID 获取超时，本次运行不启用 Telegram 通知")

    # ============================================================
    # 主循环
    # ============================================================

    def run(self) -> None:
        """
        主循环：阻塞运行。

        按 Ctrl+C 可安全退出。
        """
        if self._risk_ctx is None:
            logger.error("请先调用 initialize() 初始化")
            return

        self._running = True
        self._start_time = datetime.now(timezone.utc)

        # 注册退出信号
        signal.signal(signal.SIGINT, self._handle_shutdown)
        signal.signal(signal.SIGTERM, self._handle_shutdown)

        logger.info("\n▶ 开始实时监控，按 Ctrl+C 退出...\n")

        while self._running:
            try:
                self._scan_count += 1
                cycle_start = time.time()

                logger.info(f"\n{'─' * 50}")
                logger.info(f"扫描 #{self._scan_count} | {datetime.now().strftime('%H:%M:%S UTC')}")
                logger.info(f"当前权益: ${self._risk_ctx.current_equity:,.2f} | "
                            f"持仓: {sum(1 for t in self._trades.values() if t)}/{MAX_OPEN_POSITIONS}")

                # --- Step 1: 风控预检 ---
                self._step_risk_check()

                # --- 遍历所有监控交易对 ---
                for symbol in self.symbols:
                    if not self._running:
                        break

                    # --- Step 2: 拉取数据 ---
                    df_1h, df_5m = self._step_fetch_data(symbol)
                    if df_1h is None or df_5m is None:
                        logger.warning(f"[{symbol}] 数据获取失败，跳过")
                        continue

                    # --- Step 3: 生成信号 ---
                    result = self._step_generate_signals(symbol, df_1h, df_5m)
                    if result is None:
                        continue

                    signals = result["signals"]

                    # --- Step 4: 处理信号 ---
                    self._step_process_signals(symbol, signals)

                    # --- Step 5: 监控持仓 ---
                    self._step_monitor_positions(symbol, df_5m)

                # --- Step 6: 定时状态报告 ---
                if self._scan_count % 24 == 0:
                    self._step_status_report()

                # --- 等待下一次扫描 ---
                self._wait_for_candle_close()

            except KeyboardInterrupt:
                break
            except Exception as e:
                logger.error(f"主循环异常: {e}", exc_info=True)
                time.sleep(5)  # 异常后短暂等待再继续

        self._cleanup()

    # ============================================================
    # 步骤函数
    # ============================================================

    def _step_risk_check(self) -> None:
        """风控预检：检查日亏损/回撤是否超限。"""
        can_trade, reason = self._risk_ctx.check_can_trade()
        if not can_trade:
            if "emergency_stop" in (reason or ""):
                logger.critical(f"🚨 紧急风控触发: {reason}")
                if notifier_enabled():
                    send_risk_alert("emergency", reason)
                # 紧急平仓所有品种
                for symbol in list(self._trades.keys()):
                    if self._trades.get(symbol):
                        logger.critical(f"紧急平仓 {symbol}！")
                        self._close_position(symbol, "risk_emergency")
                self._running = False
            elif "hard_stop" in (reason or ""):
                logger.warning(f"⚠️ 风控暂停: {reason}")
                if notifier_enabled():
                    send_risk_alert("daily_loss", reason)

    def _step_fetch_data(self, symbol: str) -> Tuple[Optional[pd.DataFrame], Optional[pd.DataFrame]]:
        """拉取最新数据。"""
        return self._fetch_data(symbol)

    def _step_generate_signals(
        self, symbol: str, df_1h: pd.DataFrame, df_5m: pd.DataFrame
    ) -> Optional[Dict]:
        """生成交易信号。"""
        try:
            result = generate_signals(
                df_1h, df_5m,
                capital=self._risk_ctx.current_equity,
                verbose=False,
            )
            bias = result["bias"]["bias"]
            score_dist = result.get("summary", {})
            logger.info(f"[{symbol}] Bias: {bias} | 信号数: {score_dist.get('total_signals', 0)} | "
                        f"原始入场: {score_dist.get('raw_entry_signals', 0)}")
            return result
        except Exception as e:
            logger.error(f"[{symbol}] 信号生成失败: {e}")
            return None

    def _step_process_signals(self, symbol: str, signals: pd.DataFrame) -> None:
        """
        处理最新的 signals：
        - 排除已处理过的信号（按K线时间去重）
        - 保存到 CSV 日志
        - 推送通知
        - 满足条件时下单
        """
        if signals.empty:
            return

        # 获取最近几个信号（最多 3 个）
        recent = signals.tail(3)
        last_ts = self._last_signal_ts.get(symbol)

        for idx, row in recent.iterrows():
            signal_dict = row.to_dict()
            signal_dict["timestamp"] = idx
            signal_dict["symbol"] = symbol

            # 去重：避免同一根K线重复处理
            if last_ts and idx <= last_ts:
                continue

            self._last_signal_ts[symbol] = idx
            self._risk_ctx.signals_today += 1

            # 保存信号到日志 CSV
            self._log_signal(signal_dict)

            logger.info(
                f"[{symbol}] 📡 新信号: {signal_dict['direction']} | "
                f"Entry={signal_dict['entry_price']} | "
                f"SL={signal_dict['stop_loss']} | "
                f"R:R={signal_dict.get('rr2', '-')} | "
                f"Score={signal_dict['confluence_score']}/5"
            )

            # 推送 Telegram 通知
            if notifier_enabled():
                send_signal_alert(signal_dict, symbol=symbol)

            # 自动下单
            if self.auto_trade and self._trades.get(symbol) is None:
                self._execute_entry(symbol, signal_dict)

    def _step_monitor_positions(self, symbol: str, df_5m: pd.DataFrame) -> None:
        """监控当前品种持仓的止损止盈状态。"""
        trade = self._trades.get(symbol)
        if trade is None:
            return

        # 确保持仓数同步
        self._risk_ctx.open_positions = sum(1 for t in self._trades.values() if t)

        current_price = df_5m["close"].iloc[-1]
        entry_price = trade["entry_price"]
        direction = trade["direction"]
        sl_price = trade["stop_loss"]
        tp1_price = trade["tp1"]
        tp2_price = trade["tp2"]
        tp1_hit = trade.get("tp1_hit", False)

        pnl_pct = 0.0
        if direction == "LONG":
            pnl_pct = (current_price - entry_price) / entry_price * 100
            sl_hit = current_price <= sl_price
            tp_hit = current_price >= tp2_price
            tp1_now = current_price >= tp1_price
        else:  # SHORT
            pnl_pct = (entry_price - current_price) / entry_price * 100
            sl_hit = current_price >= sl_price
            tp_hit = current_price <= tp2_price
            tp1_now = current_price <= tp1_price

        logger.debug(
            f"[{symbol}] 监控持仓 | 当前价={current_price:.4f} | "
            f"浮盈={pnl_pct:+.2f}% | "
            f"SL={sl_price:.4f} | TP1={tp1_price:.4f} | TP2={tp2_price:.4f}"
        )

        # 部分止盈 TP1
        if tp1_now and not tp1_hit:
            logger.info(f"[{symbol}] ✅ TP1 触发 @ {current_price:.4f} (部分止盈 50%)")
            trade["tp1_hit"] = True
            trade["tp1_price_filled"] = current_price
            if notifier_enabled():
                send_trade_closed(
                    direction, entry_price, current_price,
                    pnl_pct * self.capital / 100 * 0.5, pnl_pct * 0.5,
                    "TP1 部分止盈", symbol=symbol,
                )
            if not self.dry_run and self._exchange:
                half_amount = trade["position_size"] * 0.5
                self._exchange.place_market_order(
                    "sell" if direction == "LONG" else "buy", half_amount
                )

        # 最终止盈 TP2
        if tp_hit:
            logger.info(f"[{symbol}] 🎯 TP2 触发 @ {current_price:.4f} (全部止盈)")
            self._close_position(symbol, "tp2")

        # 止损
        if sl_hit:
            logger.warning(f"[{symbol}] 🛑 止损触发 @ {current_price:.4f}")
            self._close_position(symbol, "stop_loss")

        # 更新风控权益
        unrealized_pnl = pnl_pct / 100 * self.capital
        if trade.get("tp1_hit"):
            unrealized_pnl *= 0.5
        self._risk_ctx.update_equity(self.capital + unrealized_pnl)

    def _step_status_report(self) -> None:
        """发送定期状态报告。"""
        report = self._risk_ctx.get_report()
        logger.info(f"📊 状态报告 | 权益=${report['equity']:,.2f} | "
                    f"日盈={report['daily_pnl']:+,.2f} | "
                    f"回撤={report['drawdown_pct']:.2f}%")
        if notifier_enabled():
            send_status_report(report, symbols=self.symbols)

    # ============================================================
    # 交易执行
    # ============================================================

    def _execute_entry(self, symbol: str, signal_dict: Dict) -> None:
        """执行入场订单。"""
        # 1. 风控检查
        can_trade, reason = self._risk_ctx.check_new_trade(signal_dict)
        if not can_trade:
            logger.warning(f"[{symbol}] 风控拒绝: {reason}")
            if notifier_enabled():
                send_risk_alert("info", f"[{symbol}] 入场被风控拒绝: {reason}")
            return

        # 2. 执行订单
        logger.info(f"[{symbol}] ▶ 入场: {signal_dict['direction']} @ {signal_dict['entry_price']}")

        trade = execute_entry(
            self._exchange if not self.dry_run else None,
            signal_dict,
            dry_run=self.dry_run,
        )

        if trade is None:
            logger.error(f"[{symbol}] 订单执行失败！")
            return

        # 3. 记录持仓
        self._trades[symbol] = {
            **trade,
            "symbol": symbol,
            "entry_time": trade.get("entry_time", datetime.now(timezone.utc)),
            "tp1_hit": False,
            "tp1_price_filled": None,
        }
        self._risk_ctx.open_positions = sum(1 for t in self._trades.values() if t)
        self._risk_ctx.trades_today += 1

        # 4. 记录到交易日志
        self._log_trade("ENTRY", trade)

        # 5. 推送到 Telegram
        if notifier_enabled():
            send_trade_opened(trade, symbol=symbol)

        logger.info(f"[{symbol}] ✅ 入场成功: {trade['direction']} | "
                    f"成交价={trade.get('entry_price', '-')} | "
                    f"数量={trade.get('position_size', '-')} | "
                    f"订单ID={trade.get('order_id', 'N/A')}")

    def _close_position(self, symbol: str, reason: str) -> None:
        """平仓指定品种。"""
        trade = self._trades.get(symbol)
        if trade is None:
            return

        direction = trade["direction"]
        entry_price = trade["entry_price"]
        position_size = trade["position_size"]

        # 获取当前价格
        exit_price = entry_price
        if not self.dry_run and self._exchange:
            try:
                ticker = self._exchange.get_ticker(symbol)
                exit_price = ticker.get("last", entry_price)
            except Exception:
                pass

        # 计算盈亏
        if direction == "LONG":
            pnl = (exit_price - entry_price) * position_size
            pnl_pct = (exit_price - entry_price) / entry_price * 100
        else:
            pnl = (entry_price - exit_price) * position_size
            pnl_pct = (entry_price - exit_price) / entry_price * 100

        # 扣除手续费
        fee = exit_price * position_size * 0.0004 * 2
        pnl -= fee

        # 部分止盈时加回 TP1 盈利
        if reason == "tp2" and trade.get("tp1_hit"):
            if trade.get("tp1_price_filled"):
                tp1_pnl = (trade["tp1_price_filled"] - entry_price) * (position_size / 2)
                if direction == "SHORT":
                    tp1_pnl = (entry_price - trade["tp1_price_filled"]) * (position_size / 2)
                pnl += tp1_pnl

        # 执行平仓
        if not self.dry_run and self._exchange:
            execute_exit(self._exchange, trade, dry_run=False)
        else:
            pass

        # 更新账户权益
        self.capital += pnl
        self._risk_ctx.update_equity(self.capital)

        # 记录
        exit_record = {
            **trade,
            "exit_price": exit_price,
            "exit_reason": reason,
            "pnl": round(pnl, 2),
            "pnl_pct": round(pnl_pct, 2),
            "exit_time": datetime.now(timezone.utc),
        }
        self._log_trade("EXIT", exit_record)

        pnl_sign = "+" if pnl >= 0 else ""
        logger.info(
            f"[{symbol}] 📴 平仓: {direction} | {reason} | "
            f"盈亏={pnl_sign}${pnl:,.2f} ({pnl_sign}{pnl_pct:.2f}%) | "
            f"权益=${self.capital:,.2f}"
        )

        # 推送平仓通知
        if notifier_enabled():
            send_trade_closed(direction, entry_price, exit_price, pnl, pnl_pct, reason, symbol=symbol)

        # 风控告警
        if pnl_pct < -1.0:
            if notifier_enabled():
                send_risk_alert(
                    "daily_loss",
                    f"[{symbol}] 单笔亏损 ${abs(pnl):,.2f} ({abs(pnl_pct):.2f}%)"
                )

        # 清理
        self._trades[symbol] = None
        self._risk_ctx.open_positions = sum(1 for t in self._trades.values() if t)

    # ============================================================
    # 数据获取
    # ============================================================

    def _fetch_data(self, symbol: str = None) -> Tuple[Optional[pd.DataFrame], Optional[pd.DataFrame]]:
        """
        获取双时间框架数据。

        Args:
            symbol: 交易对，默认 self.symbol

        Returns:
            (df_1h, df_5m)
        """
        sym = symbol or self.symbol
        try:
            df_1h = download_ohlcv(
                symbol=sym,
                timeframe=HIGHER_TF,
                verbose=False,
            )
            # OKX 公开接口有频率限制，两个时间框架之间稍加延迟
            time.sleep(0.5)
            df_5m = download_ohlcv(
                symbol=sym,
                timeframe=ENTRY_TF,
                verbose=False,
            )

            if df_1h.empty or df_5m.empty:
                logger.warning(f"[{sym}] 下载到空数据")
                return None, None

            valid_1h, msg_1h = validate_ohlcv(df_1h)
            valid_5m, msg_5m = validate_ohlcv(df_5m)

            if not valid_1h:
                logger.warning(f"[{sym}] 1H 数据验证失败: {msg_1h}")
            if not valid_5m:
                logger.warning(f"[{sym}] 5M 数据验证失败: {msg_5m}")

            if df_1h.empty or df_5m.empty:
                return None, None

            return df_1h, df_5m

        except Exception as e:
            logger.error(f"[{sym}] 数据获取失败: {e}")
            return None, None

    # ============================================================
    # 日志记录
    # ============================================================

    def _log_signal(self, signal_dict: Dict) -> None:
        """将信号写入 CSV 日志。"""
        try:
            row = {
                "timestamp": signal_dict.get("timestamp"),
                "symbol": signal_dict.get("symbol", ""),
                "direction": signal_dict.get("direction"),
                "entry_price": signal_dict.get("entry_price"),
                "stop_loss": signal_dict.get("stop_loss"),
                "tp1": signal_dict.get("tp1"),
                "tp2": signal_dict.get("tp2"),
                "rr1": signal_dict.get("rr1"),
                "rr2": signal_dict.get("rr2"),
                "confluence_score": signal_dict.get("confluence_score"),
                "killzone_name": signal_dict.get("killzone_name"),
                "position_size": signal_dict.get("position_size"),
                "risk_amount": signal_dict.get("risk_amount"),
            }

            df = pd.DataFrame([row])
            write_header = not self._signal_log_path.exists()
            df.to_csv(
                self._signal_log_path,
                mode="a",
                header=write_header,
                index=False,
            )
        except Exception as e:
            logger.warning(f"信号日志写入失败: {e}")

    def _log_trade(self, event_type: str, trade_dict: Dict) -> None:
        """将交易记录写入 CSV。"""
        try:
            row = {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "event": event_type,
                "symbol": trade_dict.get("symbol", ""),
                "direction": trade_dict.get("direction"),
                "entry_price": trade_dict.get("entry_price"),
                "exit_price": trade_dict.get("exit_price", ""),
                "stop_loss": trade_dict.get("stop_loss"),
                "tp1": trade_dict.get("tp1"),
                "tp2": trade_dict.get("tp2"),
                "position_size": trade_dict.get("position_size"),
                "pnl": trade_dict.get("pnl", ""),
                "pnl_pct": trade_dict.get("pnl_pct", ""),
                "exit_reason": trade_dict.get("exit_reason", ""),
                "equity": round(self._risk_ctx.current_equity, 2) if self._risk_ctx else "",
                "order_id": trade_dict.get("order_id", ""),
            }

            df = pd.DataFrame([row])
            write_header = not self._trade_log_path.exists()
            df.to_csv(
                self._trade_log_path,
                mode="a",
                header=write_header,
                index=False,
            )
        except Exception as e:
            logger.warning(f"交易日志写入失败: {e}")

    # ============================================================
    # 辅助函数
    # ============================================================

    def _wait_for_candle_close(self) -> None:
        """
        等待到下一根 5m K 线收盘时刻。

        对齐 K 线收盘而非固定间隔轮询：
        - 5m 线收盘在 :00, :05, :10, :15 ... :55
        - 休眠到收盘时刻 + 2 秒（确保数据已更新）
        """
        now = datetime.now(timezone.utc)
        minute = now.minute
        second = now.second

        # 计算下一根 5m K 线收盘时刻
        next_close_minute = ((minute // 5) + 1) * 5
        if next_close_minute >= 60:
            next_close_minute = 0
            next_close = now.replace(minute=0, second=2, microsecond=0) + timedelta(hours=1)
        else:
            next_close = now.replace(minute=next_close_minute, second=2, microsecond=0)

        wait_seconds = (next_close - now).total_seconds()

        # 如果已经超过了收盘时间 30 秒以上，直接执行
        if wait_seconds < -30:
            logger.info("⏭️  已超过收盘时间 >30s，跳过等待直接扫描")
            return

        if wait_seconds <= 0:
            # 就在收盘时刻附近，等 3 秒让数据到位
            time.sleep(3)
        else:
            next_close_str = next_close.strftime("%H:%M:%S UTC")
            logger.info(f"⏳ 等待 5m K 线收盘 @ {next_close_str}（{wait_seconds:.0f}s）...")
            # 分段 sleep（每5秒检查一次运行状态，以便快速响应退出信号）
            while wait_seconds > 0 and self._running:
                chunk = min(wait_seconds, 5.0)
                time.sleep(chunk)
                wait_seconds -= chunk

    def _sleep(self, cycle_start: float) -> None:
        """
        等待下次扫描（旧版固定间隔模式，当 _candle_aligned 为 False 时使用）。
        """
        if not self._running:
            return
        elapsed = time.time() - cycle_start
        sleep_time = max(0, self.scan_interval - elapsed)
        logger.info(f"⏳ 等待 {sleep_time:.0f}s 后下次扫描...")
        time.sleep(sleep_time)

    def _handle_shutdown(self, signum, frame) -> None:
        """处理退出信号。"""
        logger.info("\n收到退出信号，正在安全关闭...")
        self._running = False

    def _cleanup(self) -> None:
        """清理资源。"""
        logger.info("\n清理资源...")

        # 关闭所有品种的持仓
        open_symbols = [s for s, t in self._trades.items() if t]
        if open_symbols:
            logger.warning("有未平仓持仓，请手动管理！")
            for symbol in open_symbols:
                trade = self._trades[symbol]
                logger.warning(
                    f"[{symbol}] 方向={trade['direction']} "
                    f"入场={trade['entry_price']} "
                    f"止损={trade['stop_loss']}"
                )

        # 发送关闭通知
        if notifier_enabled():
            uptime = (datetime.now(timezone.utc) - self._start_time) if self._start_time else timedelta(0)
            hours = uptime.total_seconds() / 3600
            send_shutdown(
                f"运行时间: {hours:.1f}小时 | "
                f"扫描: {self._scan_count}次 | "
                f"信号: {self._risk_ctx.signals_today}个 | "
                f"交易: {self._risk_ctx.trades_today}笔"
                if self._risk_ctx else ""
            )

        report = self._risk_ctx.get_report() if self._risk_ctx else {}
        logger.info(f"最终权益: ${report.get('equity', self.capital):,.2f}")
        logger.info(f"总收益: ${report.get('total_pnl', 0):,.2f} ({report.get('return_pct', 0):.2f}%)")
        logger.info(f"最大回撤: {report.get('drawdown_pct', 0):.2f}%")
        logger.info("实时交易引擎已关闭")


# ============================================================
# 便捷入口
# ============================================================

def run_live(
    symbols: List[str] = None,
    auto_trade: bool = ENABLE_AUTO_TRADE,
    scan_interval: int = SCAN_INTERVAL_SECONDS,
    capital: float = INITIAL_CAPITAL,
    dry_run: bool = True,
    sandbox: bool = False,
    exchange_id: str = None,
) -> None:
    """
    启动实时交易引擎。

    Args:
        symbols: 监控交易对列表，默认 MONITORED_SYMBOLS
        auto_trade: 是否自动下单
        scan_interval: 扫描间隔（秒）
        capital: 初始资金
        dry_run: 模拟运行
        sandbox: 交易所沙盒模式
        exchange_id: "okx"（默认）或 "binance"
    """
    trader = LiveTrader(
        symbols=symbols,
        scan_interval=scan_interval,
        auto_trade=auto_trade,
        capital=capital,
        dry_run=dry_run,
        sandbox=sandbox,
        exchange_id=exchange_id,
    )

    if not trader.initialize():
        logger.error("初始化失败，退出")
        return

    trader.run()


def print_summary(log_dir: str = None) -> None:
    """打印最近的交易摘要。"""
    if log_dir is None:
        log_dir = LOG_DIR

    trade_path = LOG_DIR / "trades.csv"
    signal_dir = list(LOG_DIR.glob("signals_*.csv"))

    print("=" * 60)
    print("SMC 实时交易摘要")
    print("=" * 60)

    if trade_path.exists():
        df = pd.read_csv(trade_path)
        exits = df[df["event"] == "EXIT"]

        if not exits.empty:
            print(f"\n交易记录: {len(exits)} 笔平仓")
            print(f"  总盈亏: ${exits['pnl'].sum():,.2f}")
            print(f"  盈利笔数: {(exits['pnl'] > 0).sum()}/{len(exits)}")
            print(f"  胜率: {(exits['pnl'] > 0).sum()/len(exits)*100:.0f}%")
            reasons = exits["exit_reason"].value_counts().to_dict()
            print(f"  出场原因: {reasons}")

    if signal_dir:
        total_signals = 0
        for f in signal_dir:
            try:
                df = pd.read_csv(f)
                total_signals += len(df)
            except Exception:
                pass
        print(f"\n信号总数: {total_signals}")
        print(f"信号文件: {len(signal_dir)} 个")

    print("=" * 60)
