"""
ICT 2022 SMC 量化交易系统 — 全局参数配置
所有配置均从 .env 环境变量读取，不在此文件中硬编码值。
"""

import os


def _bool(v: str, default: bool = False) -> bool:
    """将环境变量字符串转为布尔值。"""
    if not v:
        return default
    return v.strip().lower() in ("true", "1", "yes", "on")


def _float(v: str, default: float) -> float:
    try:
        return float(v)
    except (ValueError, TypeError):
        return default


def _int(v: str, default: int) -> int:
    try:
        return int(v)
    except (ValueError, TypeError):
        return default


def _list(v: str, default: list) -> list:
    """逗号分隔的字符串 → 列表。"""
    if not v:
        return default
    return [s.strip() for s in v.split(",") if s.strip()]


# ============================================================
# 交易所 & 交易品种
# ============================================================
EXCHANGE_ID = os.getenv("EXCHANGE_ID", "okx")
MONITORED_SYMBOLS = _list(os.getenv("MONITORED_SYMBOLS", ""),
                           ["BTC/USDT", "ETH/USDT", "SOL/USDT"])
SYMBOL = MONITORED_SYMBOLS[0]
HIGHER_TF = os.getenv("HIGHER_TF", "1h")
ENTRY_TF = os.getenv("ENTRY_TF", "5m")

# ============================================================
# Killzone 时段 (UTC)
# ============================================================
KILLZONES = {
    "London": {
        "start_hour": 7, "start_minute": 0,
        "end_hour": 10, "end_minute": 0,
        "priority": 2,
    },
    "New_York": {
        "start_hour": 13, "start_minute": 30,
        "end_hour": 16, "end_minute": 30,
        "priority": 1,
    },
}

# ============================================================
# SMC 指标参数
# ============================================================
SWING_LENGTH = _int(os.getenv("SWING_LENGTH"), 10)
FVG_MIN_GAP_PCT = _float(os.getenv("FVG_MIN_GAP_PCT"), 0.05)
OB_MITIGATION_THRESHOLD = _float(os.getenv("OB_MITIGATION_THRESHOLD"), 0.5)
EQUAL_HIGHS_LOWS_TOLERANCE = _float(os.getenv("EQUAL_HIGHS_LOWS_TOLERANCE"), 0.0005)
DISPLACEMENT_MIN_BARS = _int(os.getenv("DISPLACEMENT_MIN_BARS"), 2)
DISPLACEMENT_ATR_MULT = _float(os.getenv("DISPLACEMENT_ATR_MULT"), 1.0)
PIN_BAR_BODY_RATIO = _float(os.getenv("PIN_BAR_BODY_RATIO"), 0.3)
PIN_BAR_NOSE_RATIO = _float(os.getenv("PIN_BAR_NOSE_RATIO"), 0.6)

# ============================================================
# Confluence 评分
# ============================================================
CONFLUENCE_CONDITIONS = {
    "liquidity_sweep":        {"weight": 1, "name": "Liquidity Sweep"},
    "bos_mss_displacement":   {"weight": 1, "name": "BOS/MSS + Displacement"},
    "ob_fvg_overlap":         {"weight": 1, "name": "OB+FVG 重叠区"},
    "killzone":               {"weight": 1, "name": "Killzone 时段"},
    "candle_confirmation":    {"weight": 1, "name": "蜡烛确认"},
}
MIN_CONFLUENCE_SCORE = _int(os.getenv("MIN_CONFLUENCE_SCORE"), 3)

# ============================================================
# 风险管理
# ============================================================
RISK_PER_TRADE_PCT = _float(os.getenv("RISK_PER_TRADE_PCT"), 0.01)
MAX_DAILY_LOSS_PCT = _float(os.getenv("MAX_DAILY_LOSS_PCT"), 0.02)
MAX_DRAWDOWN_PCT = _float(os.getenv("MAX_DRAWDOWN_PCT"), 0.10)
SL_ATR_MULT = _float(os.getenv("SL_ATR_MULT"), 1.5)
SL_OB_BUFFER_PCT = _float(os.getenv("SL_OB_BUFFER_PCT"), 0.001)
MIN_RISK_REWARD_RATIO = _float(os.getenv("MIN_RISK_REWARD_RATIO"), 2.0)
TP_FIB_LEVELS = [1.618, 2.618]
PARTIAL_TP_ENABLED = _bool(os.getenv("PARTIAL_TP_ENABLED"), True)
PARTIAL_TP_RATIO = _float(os.getenv("PARTIAL_TP_RATIO"), 0.5)
PARTIAL_TP_RR = _float(os.getenv("PARTIAL_TP_RR"), 1.5)
TRAILING_STOP_ENABLED = _bool(os.getenv("TRAILING_STOP_ENABLED"), True)

# ============================================================
# 回测 & 数据
# ============================================================
BACKTEST_START = os.getenv("BACKTEST_START", "2024-01-01")
BACKTEST_END = os.getenv("BACKTEST_END", "2025-12-31")
INITIAL_CAPITAL = _float(os.getenv("INITIAL_CAPITAL"), 10000)
COMMISSION_PCT = _float(os.getenv("COMMISSION_PCT"), 0.0004)
WF_TRAIN_RATIO = _float(os.getenv("WF_TRAIN_RATIO"), 0.7)

# ============================================================
# 实盘交易
# ============================================================
SCAN_INTERVAL_SECONDS = _int(os.getenv("SCAN_INTERVAL_SECONDS"), 300)
MAX_OPEN_POSITIONS = _int(os.getenv("MAX_OPEN_POSITIONS"), 1)
ENABLE_AUTO_TRADE = _bool(os.getenv("ENABLE_AUTO_TRADE"), False)
