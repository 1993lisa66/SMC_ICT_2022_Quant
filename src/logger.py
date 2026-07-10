"""
通用日志工具包 — 可复用于任何项目

特性：
- 同时输出到控制台和文件
- 自动按天轮转日志文件
- 支持多级别日志（DEBUG/INFO/WARNING/ERROR/CRITICAL）
- 彩色控制台输出
- 保留最近 N 天的日志文件
- 零依赖（仅标准库）

用法：
    from src.logger import get_logger

    logger = get_logger("mymodule")           # 使用默认配置
    logger = get_logger("mymodule", log_dir="./logs", level="DEBUG")
    logger.info("这是一条日志")
"""

import logging
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

# ============================================================
# 全局状态
# ============================================================
_initialized = False
_LOG_DIR = None
_LOG_LEVEL = "INFO"
_MAX_DAYS = 30
_CONSOLE_ENABLED = True
_FILE_ENABLED = True

# ANSI 颜色码
_COLORS = {
    "DEBUG": "\033[36m",      # 青色
    "INFO": "\033[32m",       # 绿色
    "WARNING": "\033[33m",    # 黄色
    "ERROR": "\033[31m",      # 红色
    "CRITICAL": "\033[35m",   # 紫色
}
_RESET = "\033[0m"
_BOLD = "\033[1m"
_DIM = "\033[2m"


class ColoredFormatter(logging.Formatter):
    """带颜色的控制台日志格式化器。"""

    def format(self, record):
        # 保存原始值
        orig_levelname = record.levelname
        orig_msg = record.msg

        color = _COLORS.get(record.levelname, "")
        record.levelname = f"{color}{_BOLD}{record.levelname:<8}{_RESET}"

        if isinstance(record.msg, str):
            record.msg = f"{_DIM}{record.msg}{_RESET}"

        result = super().format(record)

        # 恢复原始值（避免影响文件 handler）
        record.levelname = orig_levelname
        record.msg = orig_msg

        return result


class PlainFormatter(logging.Formatter):
    """纯文本格式化器（用于文件输出）。"""
    pass


def _cleanup_old_logs(log_dir: Path, max_days: int):
    """清理超过 max_days 天的日志文件。"""
    cutoff = datetime.now() - timedelta(days=max_days)
    for f in log_dir.glob("*.log"):
        try:
            mtime = datetime.fromtimestamp(f.stat().st_mtime)
            if mtime < cutoff:
                f.unlink()
        except Exception:
            pass


def setup_logging(
    log_dir: str = "./logs",
    level: str = "INFO",
    max_days: int = 30,
    console: bool = True,
    file_output: bool = True,
    force: bool = False,
) -> None:
    """
    初始化日志系统（全局配置，只需调用一次）。

    Args:
        log_dir: 日志文件目录
        level: 日志级别 (DEBUG/INFO/WARNING/ERROR/CRITICAL)
        max_days: 日志文件保留天数
        console: 是否输出到控制台
        file_output: 是否输出到文件
        force: 是否强制重新初始化
    """
    global _initialized, _LOG_DIR, _LOG_LEVEL, _MAX_DAYS
    global _CONSOLE_ENABLED, _FILE_ENABLED

    if _initialized and not force:
        return

    _LOG_DIR = Path(log_dir)
    _LOG_LEVEL = level.upper()
    _MAX_DAYS = max_days
    _CONSOLE_ENABLED = console
    _FILE_ENABLED = file_output

    _LOG_DIR.mkdir(parents=True, exist_ok=True)

    # 获取 root logger
    root = logging.getLogger()

    # 清除已有 handler（避免重复）
    root.handlers.clear()

    log_level = getattr(logging, _LOG_LEVEL, logging.INFO)
    root.setLevel(log_level)

    # 控制台 handler — 彩色输出
    if console:
        console_handler = logging.StreamHandler(sys.stderr)
        console_handler.setLevel(log_level)
        console_fmt = ColoredFormatter(
            fmt="%(asctime)s  %(levelname)s  %(name)-15s  %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        console_handler.setFormatter(console_fmt)
        root.addHandler(console_handler)

    # 文件 handler — 每天一个文件
    if file_output:
        today = datetime.now().strftime("%Y%m%d")
        log_file = _LOG_DIR / f"app_{today}.log"
        file_handler = logging.FileHandler(str(log_file), encoding="utf-8")
        file_handler.setLevel(log_level)
        file_fmt = PlainFormatter(
            fmt="%(asctime)s  %(levelname)-8s  %(name)-15s  %(filename)s:%(lineno)d  %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        file_handler.setFormatter(file_fmt)
        root.addHandler(file_handler)

        # 清理过期日志
        _cleanup_old_logs(_LOG_DIR, max_days)

    # 抑制第三方库的 DEBUG 日志
    for lib in ("ccxt", "urllib3", "matplotlib"):
        logging.getLogger(lib).setLevel(logging.WARNING)

    _initialized = True


def get_logger(
    name: str,
    log_dir: Optional[str] = None,
    level: Optional[str] = None,
    max_days: int = 30,
    console: bool = True,
    file_output: bool = True,
) -> logging.Logger:
    """
    获取指定名称的 logger 实例。

    首次调用会自动初始化日志系统。

    Args:
        name: logger 名称（通常使用 __name__）
        log_dir: 日志目录，None 则使用上次 setup_logging 的设置
        level: 日志级别，None 则使用 setup_logging 的设置
        max_days: 日志保留天数
        console: 是否控制台输出
        file_output: 是否文件输出

    Returns:
        logging.Logger 实例

    Examples:
        logger = get_logger(__name__)
        logger.info("程序启动")
        logger.warning("注意")
        logger.error("出错", exc_info=True)
    """
    # 自动初始化
    if not _initialized:
        ld = log_dir or str(Path.cwd() / "logs")
        lv = level or "INFO"
        setup_logging(log_dir=ld, level=lv, max_days=max_days,
                      console=console, file_output=file_output)

    return logging.getLogger(name)


# ============================================================
# 便捷函数
# ============================================================

def shutdown():
    """安全关闭日志系统。"""
    logging.shutdown()
