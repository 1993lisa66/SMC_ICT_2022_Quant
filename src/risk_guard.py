"""
风控守护模块 — ICT 2022 SMC

在实时交易中执行严格的资金保护：
- 单笔风险 ≤ 账户 1%
- 日亏损 > 2% 暂停交易
- 总回撤 > 10% 紧急平仓
- 最大持仓数限制
"""

from datetime import datetime, timezone
from typing import Dict, Optional, Tuple, List

from config.settings import (
    SYMBOL,
    RISK_PER_TRADE_PCT,
    MAX_DAILY_LOSS_PCT,
    MAX_DRAWDOWN_PCT,
    MAX_OPEN_POSITIONS,
    INITIAL_CAPITAL,
)


# ============================================================
# 异常类
# ============================================================

class RiskViolation(Exception):
    """风控违规异常。"""

    def __init__(self, rule: str, message: str):
        self.rule = rule
        self.message = message
        super().__init__(f"[{rule}] {message}")


class DailyLossExceeded(RiskViolation):
    """日亏损超限。"""

    def __init__(self, daily_loss: float, daily_loss_pct: float):
        super().__init__(
            "daily_loss",
            f"日亏损 ${daily_loss:,.2f} ({daily_loss_pct:.2f}%) 超过上限 "
            f"{MAX_DAILY_LOSS_PCT*100:.1f}%"
        )


class DrawdownExceeded(RiskViolation):
    """回撤超限。"""

    def __init__(self, drawdown_pct: float):
        super().__init__(
            "drawdown",
            f"总回撤 {drawdown_pct:.2f}% 超过上限 {MAX_DRAWDOWN_PCT*100:.1f}%，"
            f"建议紧急平仓"
        )


class PositionLimitExceeded(RiskViolation):
    """持仓数超限。"""

    def __init__(self, current: int, max_allowed: int):
        super().__init__(
            "position_limit",
            f"当前持仓 {current}/{max_allowed}，已达上限"
        )


class TradeRiskExceeded(RiskViolation):
    """单笔风险超限。"""

    def __init__(self, risk_pct: float):
        super().__init__(
            "trade_risk",
            f"单笔风险 {risk_pct:.2f}% 超过上限 {RISK_PER_TRADE_PCT*100:.1f}%"
        )


# ============================================================
# 风控上下文（保存每日初始权益）
# ============================================================

class RiskContext:
    """
    风控上下文，跟踪账户状态。

    用法:
        ctx = RiskContext(initial_capital=10000)
        ctx.update_equity(now)
        ctx.check_new_trade(signal)
    """

    def __init__(
        self,
        initial_capital: float = INITIAL_CAPITAL,
        peak_equity: Optional[float] = None,
    ):
        self.initial_capital = initial_capital
        self.current_equity = initial_capital
        self.peak_equity = peak_equity or initial_capital
        self.daily_start_equity = initial_capital
        self._last_date = datetime.now(timezone.utc).date()
        self.open_positions: int = 0
        self.trades_today: int = 0
        self.signals_today: int = 0
        self.daily_pnl: float = 0.0
        self.total_pnl: float = 0.0

    def update_equity(self, current_equity: float) -> None:
        """更新当前权益。"""
        now = datetime.now(timezone.utc)
        today = now.date()

        # 跨日时重置日统计数据
        if today != self._last_date:
            self._reset_daily(current_equity)
            self._last_date = today

        self.current_equity = current_equity
        self.total_pnl = current_equity - self.initial_capital
        self.daily_pnl = current_equity - self.daily_start_equity

        # 更新峰值权益
        if current_equity > self.peak_equity:
            self.peak_equity = current_equity

    def _reset_daily(self, new_equity: float) -> None:
        """重置日统计。"""
        self.daily_start_equity = new_equity
        self.daily_pnl = 0.0
        self.trades_today = 0
        self.signals_today = 0

    # === 查询方法 ===

    def get_daily_loss_pct(self) -> float:
        """获取当日亏损百分比。"""
        if self.daily_start_equity <= 0:
            return 0.0
        return -self.daily_pnl / self.daily_start_equity * 100

    def get_drawdown_pct(self) -> float:
        """获取从峰值权益的最大回撤百分比。"""
        if self.peak_equity <= 0:
            return 0.0
        return (self.peak_equity - self.current_equity) / self.peak_equity * 100

    def get_return_pct(self) -> float:
        """获取总收益率。"""
        if self.initial_capital <= 0:
            return 0.0
        return self.total_pnl / self.initial_capital * 100

    # === 检查方法 ===

    def check_daily_loss(self) -> Optional[str]:
        """检查日亏损是否超限。返回 None 表示正常，否则返回错误信息。"""
        loss_pct = self.get_daily_loss_pct()
        if loss_pct > MAX_DAILY_LOSS_PCT * 100:
            return (
                f"日亏损 {loss_pct:.2f}% 超过上限 {MAX_DAILY_LOSS_PCT*100:.1f}% "
                f"(${abs(self.daily_pnl):,.2f})"
            )
        return None

    def check_drawdown(self) -> Optional[str]:
        """检查总回撤是否超限。"""
        dd_pct = self.get_drawdown_pct()
        if dd_pct > MAX_DRAWDOWN_PCT * 100:
            return (
                f"总回撤 {dd_pct:.2f}% 超过上限 {MAX_DRAWDOWN_PCT*100:.1f}% "
                f"(峰值 ${self.peak_equity:,.2f} → 当前 ${self.current_equity:,.2f})"
            )
        return None

    def check_position_limit(self) -> Optional[str]:
        """检查持仓数是否超限。"""
        if self.open_positions >= MAX_OPEN_POSITIONS:
            return f"持仓数 {self.open_positions}/{MAX_OPEN_POSITIONS} 已达上限"
        return None

    def check_new_trade(self, signal: Dict) -> Tuple[bool, Optional[str]]:
        """
        检查是否可以执行新交易。

        Args:
            signal: 信号字典，需包含 risk_amount 和 direction

        Returns:
            (can_trade, reason)
        """
        # 1. 检查日亏损
        loss_issue = self.check_daily_loss()
        if loss_issue:
            return False, f"日亏损超限: {loss_issue}"

        # 2. 检查总回撤
        dd_issue = self.check_drawdown()
        if dd_issue:
            return False, f"回撤超限: {dd_issue}"

        # 3. 检查持仓数
        pos_issue = self.check_position_limit()
        if pos_issue:
            return False, pos_issue

        # 4. 检查单笔风险
        risk_amount = signal.get("risk_amount", 0)
        trade_risk_pct = (risk_amount / self.current_equity) * 100 if self.current_equity > 0 else 0
        if trade_risk_pct > RISK_PER_TRADE_PCT * 100 * 1.05:  # 5% tolerance
            return False, (
                f"单笔风险 {trade_risk_pct:.2f}% 超过上限 "
                f"{RISK_PER_TRADE_PCT*100:.1f}%"
            )

        return True, None

    def check_can_trade(self) -> Tuple[bool, Optional[str]]:
        """
        检查是否可以继续交易（综合检查）。

        Returns:
            (can_trade, reason)
        """
        # 最关键的两个硬限制
        loss_issue = self.check_daily_loss()
        if loss_issue:
            return False, f"hard_stop: {loss_issue}"

        dd_issue = self.check_drawdown()
        if dd_issue:
            return False, f"emergency_stop: {dd_issue}"

        return True, None

    def get_report(self) -> Dict:
        """生成风控状态报告。"""
        return {
            "equity": round(self.current_equity, 2),
            "initial_capital": round(self.initial_capital, 2),
            "peak_equity": round(self.peak_equity, 2),
            "daily_pnl": round(self.daily_pnl, 2),
            "daily_pnl_pct": round(self.get_daily_loss_pct() * (-1), 2),
            "total_pnl": round(self.total_pnl, 2),
            "return_pct": round(self.get_return_pct(), 2),
            "drawdown_pct": round(self.get_drawdown_pct(), 2),
            "open_positions": self.open_positions,
            "trades_today": self.trades_today,
            "signals_today": self.signals_today,
            "daily_loss_limit": f"{MAX_DAILY_LOSS_PCT*100:.0f}%",
            "drawdown_limit": f"{MAX_DRAWDOWN_PCT*100:.0f}%",
        }


# ============================================================
# 便捷函数（无状态，用于快速检查）
# ============================================================

def validate_position_size(
    capital: float,
    entry_price: float,
    stop_price: float,
    position_size: float,
) -> bool:
    """验证仓位大小是否在风险范围内。"""
    stop_distance = abs(entry_price - stop_price)
    loss_if_stopped = stop_distance * position_size
    risk_pct = (loss_if_stopped / capital) * 100 if capital > 0 else 999
    return risk_pct <= RISK_PER_TRADE_PCT * 100


def calculate_max_position(
    capital: float,
    entry_price: float,
    stop_price: float,
) -> float:
    """
    根据风控参数计算最大允许仓位。

    Returns:
        最大持仓数量
    """
    risk_amount = capital * RISK_PER_TRADE_PCT
    stop_distance = abs(entry_price - stop_price) / entry_price
    if stop_distance == 0:
        return 0.0
    return risk_amount / (entry_price * stop_distance)
