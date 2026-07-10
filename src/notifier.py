"""
Telegram 通知模块 — ICT 2022 SMC

通过 Telegram Bot API 发送交易信号、成交通知和风控告警。
支持自动检测 /start 命令获取 Chat ID，无需手动配置。
"""

import time
import requests
import json
from datetime import datetime
from typing import Optional, Dict

from config.credentials import (
    TELEGRAM_BOT_TOKEN,
    get_telegram_chat_id,
    save_telegram_chat_id,
)
from config.settings import (
    SYMBOL, MONITORED_SYMBOLS, ENABLE_AUTO_TRADE, MAX_OPEN_POSITIONS,
    RISK_PER_TRADE_PCT, MAX_DAILY_LOSS_PCT, MAX_DRAWDOWN_PCT,
    MIN_CONFLUENCE_SCORE, MIN_RISK_REWARD_RATIO,
    INITIAL_CAPITAL, EXCHANGE_ID,
)

# ============================================================
# 核心发送函数
# ============================================================

def _get_chat_id() -> str:
    """获取当前有效的 Chat ID。"""
    return get_telegram_chat_id()


def _send_message(text: str, parse_mode: str = "HTML") -> bool:
    """发送 Telegram 消息。"""
    chat_id = _get_chat_id()
    if not TELEGRAM_BOT_TOKEN or not chat_id:
        return False

    try:
        url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
        resp = requests.post(
            url,
            json={
                "chat_id": chat_id,
                "text": text,
                "parse_mode": parse_mode,
                "disable_web_page_preview": True,
            },
            timeout=10,
        )
        return resp.status_code == 200
    except Exception:
        return False


def is_enabled() -> bool:
    """检查 Telegram 通知是否可用。"""
    return bool(TELEGRAM_BOT_TOKEN and _get_chat_id())


# ============================================================
# Chat ID 自动捕获（/start 指令）
# ============================================================

def poll_chat_id(
    timeout: float = 60.0,
    verbose: bool = True,
) -> Optional[str]:
    """
    轮询 Telegram getUpdates API，等待用户发送 /start 以获取 Chat ID。

    当 TELEGRAM_BOT_TOKEN 已配置但 Chat ID 未知时调用此函数。
    阻塞等待直到用户发送 /start 或超时。

    Args:
        timeout: 最长等待时间（秒），默认 60 秒
        verbose: 是否打印提示信息

    Returns:
        捕获到的 chat_id 字符串，超时返回 None
    """
    chat_id = _get_chat_id()
    if chat_id:
        return chat_id

    if not TELEGRAM_BOT_TOKEN:
        if verbose:
            print("⚠️  TELEGRAM_BOT_TOKEN 未配置，跳过 Telegram 通知")
        return None

    print("\n" + "=" * 50)
    print("📱 Telegram Bot — 等待获取 Chat ID")
    print("=" * 50)
    print("请在 Telegram 中找到你的 Bot，发送 /start 指令即可自动绑定。")
    print(f"等待时间: {timeout:.0f}秒...\n")

    # 先确认/清除旧 updates
    try:
        url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/getUpdates"
        resp = requests.get(url, params={"limit": 1, "timeout": 3}, timeout=5)
        if resp.status_code == 200:
            data = resp.json()
            results = data.get("result", [])
            if results:
                # 从已有 update 中提取 chat_id
                last_update_id = 0
                for upd in results:
                    msg = upd.get("message", {})
                    chat = msg.get("chat", {})
                    cid = chat.get("id")
                    text = msg.get("text", "")
                    if cid and "/start" in text:
                        save_telegram_chat_id(str(cid))
                        print(f"✅ 检测到已有 /start 指令，Chat ID: {cid}\n")
                        return str(cid)
                    last_update_id = upd.get("update_id", 0)
                # 标记已处理
                if last_update_id:
                    requests.get(
                        f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/getUpdates",
                        params={"offset": last_update_id + 1}, timeout=5,
                    )
    except Exception:
        pass

    # 轮询等待新的 /start
    start_time = time.time()
    while time.time() - start_time < timeout:
        try:
            url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/getUpdates"
            resp = requests.get(
                url,
                params={"timeout": 10, "allowed_updates": ["message"]},
                timeout=15,
            )
            if resp.status_code != 200:
                time.sleep(2)
                continue

            data = resp.json()
            results = data.get("result", [])
            for upd in results:
                msg = upd.get("message", {})
                chat = msg.get("chat", {})
                cid = chat.get("id")
                text = msg.get("text", "")
                username = chat.get("username", chat.get("first_name", "User"))

                if cid and "/start" in (text or ""):
                    save_telegram_chat_id(str(cid))
                    # 确认收到
                    requests.post(
                        f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage",
                        json={
                            "chat_id": str(cid),
                            "text": (
                                f"✅ <b>绑定成功！</b>\n\n"
                                f"欢迎使用 SMC 量化交易系统，{username}！\n\n"
                                f"Chat ID: <code>{cid}</code>\n"
                                f"初始资金: ${INITIAL_CAPITAL:,.0f}\n"
                                f"监控品种: {', '.join(MONITORED_SYMBOLS)}\n"
                                f"交易所: {EXCHANGE_ID.upper()}\n\n"
                                f"现在你将收到交易信号、开平仓通知和风控告警。\n"
                                f"使用 /status 随时查询运行状态。"
                            ),
                            "parse_mode": "HTML",
                        },
                        timeout=10,
                    )
                    print(f"✅ 绑定成功！Telegram Chat ID: {cid} (用户: {username})\n")
                    return str(cid)

        except requests.exceptions.ReadTimeout:
            continue
        except Exception:
            time.sleep(2)

    if verbose:
        print("⏱️  获取 Chat ID 超时，将跳过 Telegram 通知。（稍后可重启再试）\n")
    return None


def has_bot_token() -> bool:
    """检查 Bot Token 是否已配置（Chat ID 可能未获取）。"""
    return bool(TELEGRAM_BOT_TOKEN)


# ============================================================
# 交易信号推送
# ============================================================

def send_signal_alert(signal: Dict, symbol: str = None) -> bool:
    """
    推送新入场信号到 Telegram。

    Args:
        signal: 信号字典，包含 direction, entry_price, stop_loss,
                tp1, tp2, rr1, rr2, confluence_score 等
        symbol: 交易对，默认使用全局 SYMBOL
    """
    if not is_enabled():
        return False

    sym = symbol or signal.get("symbol") or SYMBOL
    direction = signal.get("direction", "UNKNOWN")
    emoji = "🟢" if direction == "LONG" else "🔴" if direction == "SHORT" else "⚪"
    tag = "LONG 📈" if direction == "LONG" else "SHORT 📉"

    lines = [
        f"{emoji} <b>ICT 2022 入场信号</b>",
        f"品种: <b>{sym}</b>",
        f"方向: <b>{tag}</b>",
        f"",
        f"📊 入场: <code>{signal.get('entry_price', '-')}</code>",
        f"🛑 止损: <code>{signal.get('stop_loss', '-')}</code>",
        f"✅ TP1: <code>{signal.get('tp1', '-')}</code> (R:R={signal.get('rr1', '-')})",
        f"✅ TP2: <code>{signal.get('tp2', '-')}</code> (R:R={signal.get('rr2', '-')})",
        f"",
        f"🎯 Confluence: <b>{signal.get('confluence_score', 0)}/5</b>",
        f"📝 详情: {signal.get('confluence_details', '-')}",
        f"⏱️ Killzone: {signal.get('killzone_name', 'N/A')}",
        f"",
        f"💵 风险: ${signal.get('risk_amount', 0):,.2f}",
        f"📐 仓位: {signal.get('position_size', 0):.4f}",
    ]

    if signal.get("timestamp"):
        ts = signal["timestamp"]
        if hasattr(ts, "strftime"):
            lines.insert(3, f"时间: {ts.strftime('%Y-%m-%d %H:%M UTC')}")

    if ENABLE_AUTO_TRADE:
        lines.append("\n⚡ 自动交易已启用，订单将自动执行。")
    else:
        lines.append("\n⚠️ 半自动模式，需要人工确认后下单。")

    return _send_message("\n".join(lines))


def send_trade_opened(trade_info: Dict, symbol: str = None) -> bool:
    """推送开仓成交通知。"""
    if not is_enabled():
        return False

    sym = symbol or trade_info.get("symbol") or SYMBOL
    direction = trade_info.get("direction", "")
    emoji = "🟢" if direction == "LONG" else "🔴"

    lines = [
        f"{emoji} <b>开仓成交</b>",
        f"品种: <b>{sym}</b> | {direction}",
        f"",
        f"📊 成交价: <code>{trade_info.get('entry_price', '-')}</code>",
        f"📐 数量: {trade_info.get('position_size', '-')}",
        f"🛑 止损: <code>{trade_info.get('stop_loss', '-')}</code>",
        f"✅ TP1: <code>{trade_info.get('tp1', '-')}</code>",
        f"✅ TP2: <code>{trade_info.get('tp2', '-')}</code>",
        f"",
        f"💵 风险: ${trade_info.get('risk_amount', 0):,.2f}",
        f"📊 订单ID: <code>{trade_info.get('order_id', 'N/A')}</code>",
    ]

    return _send_message("\n".join(lines))


def send_trade_closed(
    direction: str,
    entry: float,
    exit_price: float,
    pnl: float,
    pnl_pct: float,
    reason: str,
    symbol: str = None,
) -> bool:
    """推送平仓通知。"""
    if not is_enabled():
        return False

    sym = symbol or SYMBOL
    emoji = "🟢" if pnl > 0 else "🔴"
    pnl_sign = "+" if pnl >= 0 else ""

    lines = [
        f"{emoji} <b>平仓通知</b>",
        f"品种: <b>{sym}</b> | {direction}",
        f"原因: <b>{reason}</b>",
        f"",
        f"入场: <code>{entry}</code> → 出场: <code>{exit_price}</code>",
        f"盈亏: <b>{pnl_sign}${pnl:,.2f}</b> ({pnl_sign}{pnl_pct:.2f}%)",
    ]

    return _send_message("\n".join(lines))


# ============================================================
# 风控告警
# ============================================================

def send_risk_alert(alert_type: str, message: str, symbol: str = None) -> bool:
    """
    推送风控告警。

    Args:
        alert_type: 告警类型（daily_loss / drawdown / emergency）
        message: 告警详情
        symbol: 交易对
    """
    if not is_enabled():
        return False

    icon_map = {
        "daily_loss": "🚨 日亏损告警",
        "drawdown": "📉 回撤告警",
        "emergency": "🆘 紧急告警",
        "info": "ℹ️ 风控提示",
    }

    header = icon_map.get(alert_type, "⚠️ 风控告警")
    sym = symbol or SYMBOL

    lines = [
        f"<b>{header}</b>",
        f"品种: <b>{sym}</b>",
        f"时间: {datetime.now().strftime('%Y-%m-%d %H:%M UTC')}",
        f"",
        message,
    ]

    return _send_message("\n".join(lines))


def send_status_report(report: Dict, symbols: list = None) -> bool:
    """推送定时状态报告。"""
    if not is_enabled():
        return False

    syms = symbols or [SYMBOL]
    lines = [
        f"📊 <b>SMC 实时状态报告</b>",
        f"品种: <b>{', '.join(syms)}</b>",
        f"时间: {datetime.now().strftime('%Y-%m-%d %H:%M UTC')}",
        f"",
        f"💰 权益: ${report.get('equity', 0):,.2f}",
        f"📈 今日盈亏: ${report.get('daily_pnl', 0):,.2f} ({report.get('daily_pnl_pct', 0):.2f}%)",
        f"📉 总回撤: {report.get('drawdown_pct', 0):.2f}%",
        f"",
        f"🔄 当前持仓: {report.get('open_positions', 0)}/{MAX_OPEN_POSITIONS}",
        f"📊 今日信号: {report.get('signals_today', 0)}",
        f"✅ 今日开仓: {report.get('trades_today', 0)}",
        f"",
        f"⚙️ 自动交易: {'开启' if ENABLE_AUTO_TRADE else '关闭（半自动）'}",
    ]

    if report.get("open_positions", 0) > 0:
        lines.append(f"\n⚠️ <b>有未平仓持仓，请注意监控！</b>")

    return _send_message("\n".join(lines))


# ============================================================
# 启动/停止通知
# ============================================================

def send_startup(symbols: list = None) -> bool:
    """发送系统启动通知。"""
    if not is_enabled():
        return False

    syms = symbols or [SYMBOL]
    mode = "自动交易" if ENABLE_AUTO_TRADE else "半自动（人工确认）"
    lines = [
        f"🚀 <b>SMC 实时交易系统已启动</b>",
        f"",
        f"品种: <b>{', '.join(syms)}</b>",
        f"模式: <b>{mode}</b>",
        f"最低评分: {MIN_CONFLUENCE_SCORE}/5",
        f"最低R:R: 1:{MIN_RISK_REWARD_RATIO}",
        f"单笔风险: {RISK_PER_TRADE_PCT*100:.0f}%",
        f"日亏损上限: {MAX_DAILY_LOSS_PCT*100:.0f}%",
        f"总回撤上限: {MAX_DRAWDOWN_PCT*100:.0f}%",
        f"扫描间隔: 5分钟",
        f"",
        f"时间: {datetime.now().strftime('%Y-%m-%d %H:%M UTC')}",
    ]

    return _send_message("\n".join(lines))


def send_shutdown(reason: str = "") -> bool:
    """发送系统关闭通知。"""
    if not is_enabled():
        return False

    lines = [
        f"⏹️ <b>SMC 实时交易系统已关闭</b>",
        f"时间: {datetime.now().strftime('%Y-%m-%d %H:%M UTC')}",
    ]
    if reason:
        lines.append(f"原因: {reason}")

    return _send_message("\n".join(lines))


# ============================================================
# 测试连接
# ============================================================

def test_connection() -> str:
    """
    测试 Telegram Bot 连接。

    Returns:
        测试结果描述
    """
    if not TELEGRAM_BOT_TOKEN:
        return "❌ TELEGRAM_BOT_TOKEN 未配置"
    chat_id = _get_chat_id()
    if not chat_id:
        return "❌ TELEGRAM_CHAT_ID 未配置"

    success = _send_message(
        f"🔔 <b>SMC 系统测试消息</b>\n"
        f"时间: {datetime.now().strftime('%Y-%m-%d %H:%M UTC')}\n"
        f"如果你看到这条消息，说明 Telegram 通知已配置正确。"
    )

    return "✅ Telegram 消息发送成功" if success else "❌ 消息发送失败，请检查 Bot Token 和 Chat ID"
