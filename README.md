# ICT 2022 SMC 量化交易系统

> 将 ICT 2022 Mentorship Model（Smart Money Concepts）标准化为可回测、可执行、可优化的量化交易系统。

**核心策略**：1H 时间框架判断 Bias → 5m 时间框架精确入场 → Killzone 流动性猎杀确认 → 严格风控出场

[![Python](https://img.shields.io/badge/Python-3.10%2B-blue)](https://python.org)
[![License](https://img.shields.io/badge/License-MIT-green)](LICENSE)

---

## 目录

- [策略概述](#策略概述)
- [项目结构](#项目结构)
- [快速开始](#快速开始)
- [CLI 命令](#cli-命令)
- [配置说明](#配置说明)
- [开发阶段](#开发阶段)
- [风控体系](#风控体系)
- [免责声明](#免责声明)

---

## 策略概述

### 多时间框架分析

| 时间框架 | 用途 | 关键元素 |
|----------|------|----------|
| **1H** | Bias 方向判断 | Swing Highs/Lows、BOS/CHOCH、市场结构 |
| **5m** | 精确入场 | FVG、Order Block、Liquidity Sweep、Displacement |

### Killzone 时间过滤（UTC）

| Killzone | 时段 | 优先级 |
|----------|------|--------|
| London | 07:00 — 10:00 | 普通 |
| **New York** | **13:30 — 16:30** | **最高** |

> 仅在 Killzone 时段内生成入场信号

### 入场 Confluence 评分（0-5 分）

| # | 条件 | 权重 |
|---|------|------|
| 1 | Liquidity Sweep（扫荡 Equal Highs/Lows） | 1 分 |
| 2 | BOS/MSS + Displacement（结构确认+强势移动） | 1 分 |
| 3 | 价格回撤至 OB+FVG 重叠区 | 1 分 |
| 4 | Killzone 时段内 | 1 分 |
| 5 | 蜡烛确认（Pin Bar / Engulfing / Rejection） | 1 分 |

> **≥ 3 分** 且方向与 1H Bias 一致才生成入场信号

### 出场规则

- **止损（SL）**：活跃 OB 边界 → FVG 边界 → ATR × 1.5（三级回退）
- **部分止盈（TP1）**：50% 仓位在 R:R = 1:1.5 处减仓
- **最终止盈（TP2）**：对侧 Liquidity 区域 / Fib 161.8% / 261.8%
- **最低盈亏比**：R:R ≥ 1:2 才开仓

---

## 项目结构

```
SMC_ICT_2022_Quant/
├── config/
│   ├── settings.py          # 全局参数（Killzone/风控/指标）
│   └── credentials.py       # API 密钥模板（环境变量注入）
├── data/                    # 历史 OHLCV 数据
├── doc/
│   └── DEVELOPMENT_PLAN.md  # 开发计划与验证清单
├── logs/                    # 信号日志、交易日志
├── notebooks/
│   ├── eda.ipynb            # 数据探索分析
│   ├── signal_analysis.ipynb # 信号质量分析
│   └── sensitivity.ipynb    # 参数敏感性分析
├── results/                 # 回测报告、图表
├── src/
│   ├── indicators/          # SMC 指标（7个子模块）
│   │   ├── fvg.py           # Fair Value Gap
│   │   ├── swings.py        # Swing Highs/Lows
│   │   ├── bos_choch.py     # BOS/CHOCH/MSS
│   │   ├── ob.py            # Order Block
│   │   ├── liquidity.py     # Liquidity 检测
│   │   ├── displacement.py  # Displacement 识别
│   │   └── candles.py       # 蜡烛形态确认
│   ├── strategy/
│   │   ├── bias.py          # 1H Bias 判断
│   │   ├── confluence.py    # Confluence 评分
│   │   ├── risk.py          # 交易参数计算
│   │   └── signal.py        # 信号生成整合
│   ├── data_loader.py       # ccxt 数据获取
│   ├── backtest.py          # 多TF回测引擎
│   ├── report.py            # 回测报告生成
│   ├── optimize.py          # 参数网格搜索
│   ├── visualizer.py        # SMC 可视化
│   ├── live_trader.py       # 实时交易引擎
│   ├── notifier.py          # Telegram 通知
│   ├── order_manager.py     # ccxt 订单管理
│   ├── risk_guard.py        # 风控守护
│   └── utils.py             # 工具函数
├── tests/                   # 单元测试（6个测试文件）
├── main.py                  # CLI 主入口
├── requirements.txt         # Python 依赖
├── README.md                # 项目文档
└── PROJECT_DOC.md           # 架构设计文档
```

---

## 快速开始

### 1. 环境准备

```bash
# Python 3.10+ 虚拟环境
python3 -m venv .venv
source .venv/bin/activate   # macOS/Linux
# .venv\Scripts\activate    # Windows

# 安装依赖
pip install -r requirements.txt
```

### 2. 下载历史数据

```bash
python main.py download
```

### 3. 运行完整回测

```bash
python main.py backtest
```

输出示例：
```
═══════════════════════════════════════════
回测摘要
───────────────────────────────────────────
  初始资金:     $10,000.00
  最终权益:     $12,450.30
  总收益率:     +24.50%
  交易总数:     87
  胜率:         58.6%
  Profit Factor: 1.82
  最大回撤:     -8.3%
  Sharpe Ratio:  1.15
  平均盈亏:     +$28.16
═══════════════════════════════════════════
```

### 4. 运行所有验证测试

```bash
python main.py all
```

### 5. 启动实时监控（模拟模式）

```bash
python main.py live
```

---

## CLI 命令

| 命令 | 用途 | 前置条件 |
|------|------|----------|
| `download` | 下载 BTC/USDT 1H+5M 数据 | 网络 |
| `backtest` | 运行完整回测 | 本地数据 |
| `optimize` | 参数网格搜索 | 本地数据 |
| `visualize` | 生成 SMC 图表 | 本地数据 |
| `report` | 从已有结果生成报告 | 回测结果 |
| `live` | 启动实时交易引擎 | 可选 API |
| `phase2` | SMC 指标验证（9项） | — |
| `phase3` | 策略逻辑验证（12项） | — |
| `phase4` | 回测验证（37项） | — |
| `phase5` | 可视化验证（11项） | — |
| `phase6` | 实时交易验证（15项） | — |
| `all` | 运行所有阶段验证 | — |

### 查看帮助

```bash
python main.py --help              # 总览
python main.py live --help         # 实时交易详细帮助
python main.py backtest --help     # 回测详细帮助
```

### 实时交易选项

```bash
# 模拟模式（默认，安全）
python main.py live

# Binance Testnet 沙盒
python main.py live --sandbox

# 实盘半自动（信号推送，人工确认下单）
python main.py live --real

# 全自动实盘（风险自负！）
python main.py live --real --auto

# 自定义参数
python main.py live --interval=60 --capital=5000
```

---

## 配置说明

所有可调参数集中在 `config/settings.py`，核心参数：

### Killzone 时段

```python
KILLZONES = {
    "London":   {"start": (7, 0),  "end": (10, 0),  "priority": 2},
    "New_York": {"start": (13, 30), "end": (16, 30), "priority": 1},
}
```

### SMC 指标

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `SWING_LENGTH` | 10 | Swing 检测窗口 |
| `FVG_MIN_GAP_PCT` | 0.05% | FVG 最小缺口 |
| `EQUAL_HIGHS_LOWS_TOLERANCE` | 0.05% | 等高点/低点容差 |
| `DISPLACEMENT_ATR_MULT` | 1.0 | 位移幅度 ATR 倍数 |

### 风控参数

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `RISK_PER_TRADE_PCT` | 1% | 单笔最大风险 |
| `MAX_DAILY_LOSS_PCT` | 2% | 日亏损上限 |
| `MAX_DRAWDOWN_PCT` | 10% | 最大回撤上限 |
| `MIN_RISK_REWARD_RATIO` | 2.0 | 最低盈亏比 |
| `INITIAL_CAPITAL` | $10,000 | 初始资金 |

### 通知配置

创建环境变量以启用 Telegram 通知：

```bash
export TELEGRAM_BOT_TOKEN="your_bot_token"
export TELEGRAM_CHAT_ID="your_chat_id"
export BINANCE_API_KEY="your_api_key"        # 实盘需要
export BINANCE_API_SECRET="your_api_secret"  # 实盘需要
```

---

## 开发阶段

| Phase | 内容 | 状态 |
|-------|------|------|
| Phase 1 | 项目基础设施、工具函数 | ✅ |
| Phase 2 | SMC 指标实现（7模块×20+函数） | ✅ |
| Phase 3 | 策略逻辑（Bias+Confluence+风险+信号） | ✅ |
| Phase 4 | 数据获取+回测+报告+优化 | ✅ |
| Phase 5 | 可视化+Jupyter Notebooks | ✅ |
| Phase 6 | 实时交易（监控+通知+下单+风控） | ✅ |
| Phase 7 | 主入口+文档 | 🔄 |

---

## 风控体系

```
                ┌──────────────────────┐
                │   交易信号生成        │
                └──────────┬───────────┘
                           ▼
        ┌──────────────────────────────────┐
        │  Level 1: 单笔风险 ≤ 1% 账户      │
        │  ↓ 通过                           │
        │  Level 2: 日亏损 ≤ 2% 账户         │
        │  ↓ 通过                           │
        │  Level 3: 总回撤 ≤ 10%            │
        │  ↓ 通过                           │
        │  Level 4: 持仓数 ≤ MAX (1)        │
        └──────────────────┬───────────────┘
                           ▼
                    执行交易 ✓
```

- **Level 1 触发** → 拒绝该笔交易
- **Level 2 触发** → 暂停当日所有交易 + Telegram 告警
- **Level 3 触发** → 紧急平仓全部持仓 + 停止引擎 + 告警
- **Level 4 触发** → 拒绝入场，等待现有持仓了结

---

## 技术栈

| 类别 | 工具 | 用途 |
|------|------|------|
| 语言 | Python 3.10+ | 全栈 |
| 数据 | ccxt | 多交易所 OHLCV |
| 指标 | smc 自定义实现 + smartmoneyconcepts | SMC 指标 |
| 回测 | 自定义多TF引擎 | 策略验证 |
| 可视化 | plotly + matplotlib | 图表+报告 |
| 通知 | python-telegram-bot | 信号推送 |
| 实时 | ccxt REST | 行情+下单 |
| 测试 | pytest | 单元测试 |

---

## 免责声明

> ⚠️ **重要提示**
>
> - 本项目仅供**教育和研究**目的使用
> - **历史回测结果不代表未来表现**
> - 加密货币交易存在**极高风险**，可能导致全部本金损失
> - 实盘交易前请充分测试，建议使用**小额资金**起步
> - 作者**不承担**因使用本项目代码产生的任何交易损失
> - 请确保你的交易活动符合**当地法律法规**

---

## 参考资源

- [ICT 2022 Mentorship](https://www.youtube.com/@InnerCircleTrader) — 原始教学内容
- [smart-money-concepts](https://github.com/joshyattridge/smart-money-concepts) — Python SMC 库
- [ccxt](https://github.com/ccxt/ccxt) — 加密货币交易库

---

**最后更新**：2026-06-25 · **版本**：v1.0
# SMC_ICT_2022_Quant
