"""
ICT 2022 SMC 量化交易系统 — config 包
自动加载 .env 环境变量。
"""

from dotenv import load_dotenv
from pathlib import Path

# 加载项目根目录的 .env 文件
_env_path = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(_env_path, override=False)
