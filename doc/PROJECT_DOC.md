# ICT 2022 Model SMC 量化交易项目

**项目名称**：SMC_ICT_2022_Quant  
**版本**：v1.0 (完整系统)  
**目标**：将 ICT 2022 Model（Smart Money Concepts）标准化并量化，实现 1H Bias + 5m 入场 + Killzone 流动性猎杀 的规则化、回测与半/全自动交易系统。  
**适用品种**：BTCUSDT（优先），支持外汇、指数等。  
**状态**：可回测，可扩展至实时交易。

## 1. 项目概述

本项目旨在把主观性较强的 ICT/SMC 交易模型转化为**可重复、可量化、可优化**的规则驱动系统。

核心基于 **ICT 2022 Mentorship Model**（Power of 3 + Liquidity Hunt + OB/FVG + BOS/CHOCH + Killzones）。

- **多时间框架**：1H（Bias 判断） + 5m（精确入场）
- **关键过滤**：Killzone 时段 + 高 Confluence（≥3-4 分）
- **目标**：提升纪律性、消除情绪、提供客观绩效指标

## 2. 交易策略（标准化规则）

### 2.1 Higher Timeframe Bias (1H)
- 牛市 Bias：最近 BOS 向上 + Higher Lows
- 熊市 Bias：最近 BOS 向下 + Lower Highs
- 只顺 Bias 交易（CHOCH 出现时可能切换）

### 2.2 Killzone 时间过滤 (UTC)
- London：07:00 - 10:00
- New York（最高优先级）：13:30 - 16:30
- 只在 Killzone 内生成入场信号

### 2.3 入场 Confluence（5m 图）
必须满足至少 3 项（推荐 ≥4）：
1. Liquidity Sweep（扫荡 Equal Highs/Lows 或 Buyside/Sellside Liquidity）
2. BOS/MSS/CHOCH 结构确认 + Displacement（强势移动）
3. 价格回撤到 Order Block + Fair Value Gap 重叠区
4. Killzone 时段内
5. 蜡烛确认（Pin Bar / Engulfing / Rejection）

### 2.4 风险与出场
- 止损：入场点外 OB/FVG 之外（或 ATR × 1.5）
- 止盈：对侧 Liquidity 或 Fib 扩展（目标 R:R ≥ 1:2）
- 仓位：单笔风险 ≤ 账户 0.5-1%
- 部分止盈：50% 在 1:1.5，其余追踪

## 3. 技术栈

- **语言**：Python 3.10+
- **数据**：ccxt（Binance 等）
- **SMC 指标**：`smartmoneyconcepts` (joshyattridge/smart-money-concepts)
- **回测**：backtesting.py（推荐入门）或 backtrader / vectorbt
- **可视化**：plotly / matplotlib
- **实时**：ccxt + schedule / websocket + Telegram 通知
- **其他**：pandas, numpy, TA-Lib（可选）

## 4. 项目结构

```bash
SMC_ICT_2022_Quant/
├── data/                  # 历史数据 CSV
├── src/
│   ├── indicators/        # SMC 指标函数 (FVG, OB, BOS 等)
│   ├── strategy.py        # 核心交易逻辑
│   ├── backtest.py        # 回测脚本
│   ├── live_trader.py     # 实时交易 bot
│   └── utils.py           # 时间过滤、风险计算等
├── config/
│   ├── settings.py        # 参数配置 (swing length, killzones 等)
│   └── credentials.py     # API keys (gitignore)
├── logs/                  # 交易日志
├── notebooks/             # Jupyter 探索 & 分析
├── results/               # 回测报告、图表
├── README.md
├── requirements.txt
└── main.py