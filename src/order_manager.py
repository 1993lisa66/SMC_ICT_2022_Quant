"""
订单管理模块 — ICT 2022 SMC

通过 ccxt 执行 OKX 现货订单（兼容 Binance），支持：
- 市价/限价单
- 止损止盈单
- 持仓查询
- 紧急平仓
"""

import time
from datetime import datetime, timezone
from typing import Optional, Dict, List, Tuple

import ccxt

from config.settings import (
    SYMBOL,
    COMMISSION_PCT,
    ENABLE_AUTO_TRADE,
    EXCHANGE_ID,
)
from config.credentials import get_exchange_credentials, has_credentials


# ============================================================
# 交易所连接
# ============================================================

class ExchangeManager:
    """
    ccxt 交易所管理器。

    默认使用 OKX，支持 Binance 作为备选。

    用法:
        xm = ExchangeManager(sandbox=False)
        xm.connect()
        balance = xm.get_balance()
    """

    def __init__(
        self,
        sandbox: bool = False,
        exchange_id: str = None,
    ):
        self.sandbox = sandbox
        self.exchange_id = exchange_id or EXCHANGE_ID
        self._exchange: Optional[ccxt.Exchange] = None
        self._connected = False

    def connect(self) -> bool:
        """连接到交易所。"""
        creds = get_exchange_credentials(self.exchange_id)
        if not has_credentials(self.exchange_id):
            self._connected = False
            return False

        common_config = {
            "enableRateLimit": True,
            "options": {"defaultType": "spot"},
        }

        if self.exchange_id == "okx":
            self._exchange = ccxt.okx({
                **common_config,
                **creds,
            })
        else:
            self._exchange = ccxt.binance({
                **common_config,
                "apiKey": creds.get("apiKey", ""),
                "secret": creds.get("secret", ""),
            })

        if self.sandbox:
            self._exchange.set_sandbox_mode(True)

        # 验证连接
        try:
            self._exchange.load_markets()
            self._connected = True
            return True
        except Exception as e:
            self._connected = False
            return False

    @property
    def is_connected(self) -> bool:
        return self._connected

    @property
    def exchange(self) -> ccxt.Exchange:
        if self._exchange is None:
            raise RuntimeError("交易所未连接，请先调用 connect()")
        return self._exchange

    def get_balance(self, asset: str = "USDT") -> Dict:
        """获取账户余额。"""
        try:
            balance = self.exchange.fetch_balance()
            free = balance.get(asset, {}).get("free", 0)
            used = balance.get(asset, {}).get("used", 0)
            total = balance.get(asset, {}).get("total", 0)
            return {
                "asset": asset,
                "free": free,
                "used": used,
                "total": total,
            }
        except Exception:
            return {"asset": asset, "free": 0, "used": 0, "total": 0}

    def get_open_positions(self) -> List[Dict]:
        """获取当前持仓（现货余额非零即持仓）。"""
        positions = []
        try:
            balance = self.exchange.fetch_balance()
            base = SYMBOL.split("/")[0]
            base_balance = balance.get(base, {})
            total = base_balance.get("total", 0)
            if total and total > 0:
                # 获取当前市价
                ticker = self.exchange.fetch_ticker(SYMBOL)
                current_price = ticker.get("last", 0)
                positions.append({
                    "symbol": SYMBOL,
                    "side": "buy",  # 现货只有持有
                    "amount": total,
                    "entry_price": None,  # 需要外部记录
                    "current_price": current_price,
                    "unrealized_pnl": None,
                })
        except Exception:
            pass
        return positions

    def get_ticker(self) -> Dict:
        """获取当前行情。"""
        ticker = self.exchange.fetch_ticker(SYMBOL)
        return {
            "symbol": SYMBOL,
            "bid": ticker.get("bid"),
            "ask": ticker.get("ask"),
            "last": ticker.get("last"),
            "volume": ticker.get("baseVolume"),
            "timestamp": ticker.get("timestamp"),
        }

    def place_market_order(
        self, side: str, amount: float
    ) -> Optional[Dict]:
        """
        下市价单。

        Args:
            side: "buy" 或 "sell"
            amount: 数量（基础货币）

        Returns:
            订单信息字典或 None
        """
        try:
            order = self.exchange.create_market_buy_order if side == "buy" \
                else self.exchange.create_market_sell_order
            result = order(SYMBOL, amount)
            return {
                "order_id": result.get("id", ""),
                "symbol": SYMBOL,
                "side": side,
                "amount": amount,
                "price": result.get("price") or result.get("average", 0),
                "status": "filled",
                "timestamp": datetime.now(timezone.utc),
            }
        except Exception as e:
            return None

    def place_limit_order(
        self, side: str, amount: float, price: float
    ) -> Optional[Dict]:
        """
        下限价单。

        Args:
            side: "buy" 或 "sell"
            amount: 数量
            price: 限价

        Returns:
            订单信息字典或 None
        """
        try:
            result = self.exchange.create_limit_order(SYMBOL, side, amount, price)
            return {
                "order_id": result.get("id", ""),
                "symbol": SYMBOL,
                "side": side,
                "amount": amount,
                "price": price,
                "status": result.get("status", "open"),
                "timestamp": datetime.now(timezone.utc),
            }
        except Exception:
            return None

    def place_sl_order(
        self, side: str, amount: float, stop_price: float
    ) -> Optional[Dict]:
        """
        下止损单（市价止损）。
        现货中通过 stop-loss-limit 实现。

        Args:
            side: "sell"（多头止损）或 "buy"（空头止损）
            amount: 数量
            stop_price: 触发价
        """
        try:
            # Binance 现货: 止损限价单
            # 止损触发价 = stop_price，限价 = stop_price * 0.995 (sell) or * 1.005 (buy)
            limit_price = stop_price * (0.995 if side == "sell" else 1.005)

            result = self.exchange.create_order(
                SYMBOL, "STOP_LOSS_LIMIT", side, amount,
                stop_price, {"stopLossPrice": stop_price, "price": limit_price},
            )
            return {
                "order_id": result.get("id", ""),
                "type": "stop_loss",
                "symbol": SYMBOL,
                "side": side,
                "amount": amount,
                "stop_price": stop_price,
                "status": result.get("status", "open"),
                "timestamp": datetime.now(timezone.utc),
            }
        except Exception:
            return None

    def place_oco_order(
        self,
        side: str,
        amount: float,
        stop_price: float,
        tp_price: float,
        stop_limit_price: float = None,
    ) -> Optional[Dict]:
        """
        下 OCO 订单（止损 + 止盈，其中一个成交则另一个取消）。

        Binance 现货支持 OCO 订单：
        - stopLossPrice: 止损触发价
        - stopLossLimitPrice: 止损限价
        - takeProfitPrice: 止盈触发价
        - takeProfitLimitPrice: 止盈限价

        Args:
            side: "sell"（平多）或 "buy"（平空）
            amount: 数量
            stop_price: 止损触发价
            tp_price: 止盈触发价
            stop_limit_price: 止损限价（默认 = stop_price * 0.995/1.005）
        """
        try:
            if stop_limit_price is None:
                stop_limit_price = stop_price * (0.995 if side == "sell" else 1.005)
            tp_limit_price = tp_price * (0.995 if side == "sell" else 1.005)

            # Binance OCO 订单
            params = {
                "stopLossPrice": stop_price,
                "stopLossLimitPrice": round(stop_limit_price, 4),
                "stopLossLimitTimeInForce": "GTC",
                "takeProfitPrice": tp_price,
                "takeProfitLimitPrice": round(tp_limit_price, 4),
                "takeProfitLimitTimeInForce": "GTC",
            }

            result = self.exchange.create_order(
                SYMBOL, "OCO", side, amount, None, None, params,
            )

            ocos = result.get("orders", [result])
            return {
                "order_id": result.get("id", ""),
                "type": "oco",
                "symbol": SYMBOL,
                "side": side,
                "amount": amount,
                "stop_loss": stop_price,
                "take_profit": tp_price,
                "status": result.get("status", "new"),
                "timestamp": datetime.now(timezone.utc),
                "sub_orders": [
                    {"id": o.get("id"), "type": o.get("type")} for o in ocos
                ],
            }
        except Exception:
            return None

    def cancel_order(self, order_id: str) -> bool:
        """取消订单。"""
        try:
            self.exchange.cancel_order(order_id, SYMBOL)
            return True
        except Exception:
            return False

    def cancel_all_orders(self) -> bool:
        """取消所有挂单。"""
        try:
            self.exchange.cancel_all_orders(SYMBOL)
            return True
        except Exception:
            return False

    def check_order(self, order_id: str) -> Optional[Dict]:
        """查询订单状态。"""
        try:
            order = self.exchange.fetch_order(order_id, SYMBOL)
            return {
                "order_id": order.get("id"),
                "status": order.get("status"),
                "filled": order.get("filled", 0),
                "remaining": order.get("remaining", 0),
                "price": order.get("price") or order.get("average", 0),
            }
        except Exception:
            return None


# ============================================================
# 便捷下单函数（无状态）
# ============================================================

def execute_entry(
    xm: ExchangeManager,
    signal: Dict,
    dry_run: bool = True,
) -> Optional[Dict]:
    """
    执行入场订单。

    Args:
        xm: ExchangeManager 实例
        signal: 信号字典（来自 generate_signals）
        dry_run: 是否为模拟执行

    Returns:
        交易记录字典或 None
    """
    if dry_run:
        return {
            "order_id": f"DRY_{datetime.now().strftime('%H%M%S')}",
            "symbol": SYMBOL,
            "direction": signal["direction"],
            "entry_price": signal["entry_price"],
            "position_size": signal["position_size"],
            "stop_loss": signal["stop_loss"],
            "tp1": signal["tp1"],
            "tp2": signal["tp2"],
            "status": "simulated",
            "entry_time": datetime.now(timezone.utc),
            "is_dry_run": True,
        }

    if not xm.is_connected:
        return None

    direction = signal["direction"]
    side = "buy" if direction == "LONG" else "sell"

    # 对于现货，LONG = 买入，SHORT = 卖出（如果有持仓）
    # 这里简化处理，只支持 LONG 方向
    if direction == "SHORT":
        # 现货做空需要先确认无持仓再卖出
        pass

    order = xm.place_market_order(side, signal["position_size"])
    if order is None:
        return None

    # 下单成功后，下 OCO 止损止盈单
    oco_side = "sell" if direction == "LONG" else "buy"
    oco_result = xm.place_oco_order(
        oco_side,
        signal["position_size"],
        signal["stop_loss"],
        signal["tp2"],
        signal["tp1"],
    )

    return {
        "order_id": order["order_id"],
        "symbol": SYMBOL,
        "direction": signal["direction"],
        "entry_price": order.get("price", signal["entry_price"]),
        "position_size": signal["position_size"],
        "stop_loss": signal["stop_loss"],
        "tp1": signal["tp1"],
        "tp2": signal["tp2"],
        "oco_order_id": oco_result["order_id"] if oco_result else None,
        "status": "filled",
        "entry_time": datetime.now(timezone.utc),
        "is_dry_run": False,
    }


def execute_exit(
    xm: ExchangeManager,
    position: Dict,
    dry_run: bool = True,
) -> bool:
    """
    执行平仓（市价卖出全部持仓）。

    Args:
        xm: ExchangeManager 实例
        position: 持仓记录
        dry_run: 是否为模拟

    Returns:
        是否成功
    """
    if dry_run:
        return True

    if not xm.is_connected:
        return False

    # 现货平仓 = 市价卖出全部持仓
    order = xm.place_market_order("sell", position["position_size"])
    return order is not None


def emergency_close_all(
    xm: ExchangeManager,
    dry_run: bool = True,
) -> bool:
    """
    紧急平仓：取消所有订单，市价卖出全部持仓。

    Returns:
        是否成功
    """
    if dry_run:
        return True

    if not xm.is_connected:
        return False

    # 1. 取消所有挂单
    xm.cancel_all_orders()

    # 2. 平掉所有持仓
    balance = xm.get_balance()
    base = SYMBOL.split("/")[0]
    base_balance = xm.get_balance(base).get("free", 0)

    if base_balance > 0:
        order = xm.place_market_order("sell", base_balance)
        return order is not None

    return True
