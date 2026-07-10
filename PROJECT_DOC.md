# ICT 2022 SMC 量化交易系统 — 项目架构与技术文档

> **版本**: v1.0 | **日期**: 2026-06-25 | **语言**: Python 3.10+  
> **核心理念**: 将 ICT 2022 Mentorship Model（Smart Money Concepts）标准化为可回测、可执行、可优化的多时间框架量化交易系统。

---

## 目录

1. [系统概览与核心流程](#1-系统概览与核心流程)
2. [项目结构与模块说明](#2-项目结构与模块说明)
3. [数据流 Pipeline（完整链路）](#3-数据流-pipeline完整链路)
4. [SMC 技术指标计算详解](#4-smc-技术指标计算详解)
5. [策略逻辑详解](#5-策略逻辑详解)
6. [回测引擎详解](#6-回测引擎详解)
7. [实时交易引擎详解](#7-实时交易引擎详解)
8. [风控体系详解](#8-风控体系详解)
9. [配置参数详解](#9-配置参数详解)
10. [可视化系统](#10-可视化系统)
11. [测试体系](#11-测试体系)
12. [使用指南](#12-使用指南)

---

## 1. 系统概览与核心流程

### 1.1 策略核心思想

ICT 2022 Mentorship Model 认为市场由"聪明钱"（机构/做市商）驱动，他们通过在特定时间窗口（Killzone）猎杀散户流动性来建仓。本系统将该理论量化为可回测的交易规则：

```
1H 时间框架 (Higher TF) → 判断市场偏向 (Bias: LONG/SHORT/NEUTRAL)
    ↓
5m 时间框架 (Entry TF) → 精确寻找入场点
    ↓
Killzone 时段过滤 → 只在 London (07:00-10:00 UTC) / New York (13:30-16:30 UTC) 开仓
    ↓
Confluence 评分 (0-5分) → 多项条件共振确认
    ↓
风险管理 → 止损/止盈/仓位/追踪止损
```

### 1.2 系统架构图

```
┌─────────────────────────────────────────────────────────────┐
│                      main.py (CLI入口)                      │
├─────────────────────────────────────────────────────────────┤
│  download │ backtest │ optimize │ visualize │ live │ signals│
└─────┬──────────┬──────────┬───────────┬──────────┬─────────┘
      │          │          │           │          │
      ▼          ▼          ▼           ▼          ▼
┌─────────────────────────────────────────────────────────────┐
│                    src/ (核心模块)                           │
│  ┌──────────┐  ┌──────────┐  ┌──────────────┐              │
│  │indicators│→│ strategy │→│  backtest.py  │              │
│  │ (7模块)  │  │ (4模块)  │  │  report.py    │              │
│  └──────────┘  └──────────┘  │  optimize.py  │              │
│                               └──────────────┘              │
│  ┌──────────────────────────────────────────┐              │
│  │  实时交易层 (Phase 6)                     │              │
│  │  live_trader.py ← → risk_guard.py        │              │
│  │  order_manager.py  ← → notifier.py       │              │
│  └──────────────────────────────────────────┘              │
└─────────────────────────────────────────────────────────────┘
```

### 1.3 多时间框架分析

| 时间框架 | 用途 | 关键元素 |
|----------|------|----------|
| **1H** | Bias 方向判断 | Swing Highs/Lows、BOS/CHOCH、市场结构 |
| **5m** | 精确入场 | FVG、Order Block、Liquidity Sweep、Displacement |

---

## 2. 项目结构与模块说明

```
SMC_ICT_2022_Quant/
├── config/                         # 全局配置
│   ├── settings.py                 # 所有可调参数集中管理
│   └── credentials.py              # API密钥管理（环境变量注入）
├── data/                           # 历史OHLCV数据CSV
├── doc/                            # 项目文档
├── logs/                           # 信号日志、交易日志、运行日志
├── notebooks/                      # Jupyter探索分析
│   ├── eda.ipynb                   # 数据探索分析
│   ├── signal_analysis.ipynb       # 信号质量分析
│   └── sensitivity.ipynb           # 参数敏感性分析
├── results/                        # 回测报告、图表输出
├── src/
│   ├── indicators/                 # ⭐ SMC指标包（7个模块, 20+函数）
│   │   ├── __init__.py             # 统一导出所有公开函数
│   │   ├── fvg.py                  # 公允价值缺口
│   │   ├── swings.py               # 摆动高低点
│   │   ├── bos_choch.py            # 结构突破/转换
│   │   ├── ob.py                   # 订单块
│   │   ├── liquidity.py            # 流动性检测
│   │   ├── displacement.py         # 强势移动
│   │   └── candles.py              # 蜡烛形态确认
│   ├── strategy/                   # ⭐ 策略包（4个模块）
│   │   ├── bias.py                 # 1H Bias 判断
│   │   ├── confluence.py           # Confluence 评分
│   │   ├── risk.py                 # 风控与出场
│   │   └── signal.py               # 信号生成整合
│   ├── data_loader.py              # ccxt 数据获取
│   ├── backtest.py                 # 多TF回测引擎
│   ├── report.py                   # 回测报告生成
│   ├── optimize.py                 # 参数网格搜索
│   ├── visualizer.py               # SMC可视化(plotly)
│   ├── live_trader.py              # 实时交易引擎
│   ├── notifier.py                 # Telegram通知
│   ├── order_manager.py            # ccxt订单管理
│   ├── risk_guard.py               # 风控守护
│   └── utils.py                    # 工具函数
├── tests/                          # 测试文件
│   ├── test_indicators.py          # Phase 2: 指标验证 (9项)
│   ├── test_strategy.py            # Phase 3: 策略验证 (12项)
│   ├── test_phase4.py              # Phase 4: 回测验证 (37项)
│   ├── test_phase5.py              # Phase 5: 可视化验证 (11项)
│   ├── test_phase6.py              # Phase 6: 实时交易验证 (15项)
│   └── test_utils.py               # 工具函数验证 (8项)
├── main.py                         # CLI 主入口 (12个命令)
├── requirements.txt                # 依赖清单
└── README.md                       # 项目说明
```

### 模块依赖关系

```
indicators/ ──┐
              ├──→ strategy/ ──→ backtest.py ──→ report.py
utils.py ─────┘                    │              optimize.py
                                   │
                                   └──→ live_trader.py ──→ risk_guard.py
                                        │                    notifier.py
                                        └──→ order_manager.py
```

---

## 3. 数据流 Pipeline（完整链路）

### 3.1 离线回测流程

```
[Step 1] 数据加载
    data_loader.download_pair("BTC/USDT")
    ├── 下载 1H OHLCV → data/BTCUSDT_1h.csv
    ├── 下载 5M OHLCV → data/BTCUSDT_5m.csv
    └── 增量更新（只下载缺失部分）

[Step 2] 指标计算
    indicators 模块依次计算 5m 数据：
    ├── 2.1 calc_atr(df, period=14)
    ├── 2.2 detect_fvg(df)
    ├── 2.3 detect_swings(df)
    ├── 2.4 detect_bos_choch(df)
    ├── 2.5 detect_order_blocks(df)
    ├── 2.6 detect_equal_highs_lows(df)
    ├── 2.7 detect_liquidity_sweep(df)
    ├── 2.8 detect_displacement(df)
    └── 2.9 detect_pin_bars(df) + detect_engulfing(df) + detect_rejection(df)
        输出: df_5m_enriched (含 37+ 列指标数据)

[Step 3] 1H Bias 判断
    strategy.bias.determine_bias(df_1h)
    ├── 计算 1H Swings + BOS/CHOCH
    ├── 判断方向: LONG / SHORT / NEUTRAL
    └── CHOCH 优先级 > BOS 优先级 > 纯结构

[Step 4] Killzone 标注
    utils.mark_killzone(df_5m)
    ├── London: 07:00-10:00 UTC
    └── New York: 13:30-16:30 UTC (最高优先级)

[Step 5] Confluence 评分
    strategy.confluence.score_confluence(df_5m, bias_direction)
    逐K线计算 0-5 分（5项条件各1分）

[Step 6] 信号生成
    筛选 confluence_score >= MIN_CONFLUENCE_SCORE (默认3) 的K线

[Step 7] 风险参数计算
    strategy.risk.calculate_trade_params()
    ├── 止损: OB边界 → FVG边界 → ATR×1.5 (三级回退)
    ├── 止盈: Fib扩展 → 对侧流动性 → R:R兜底
    └── 过滤: R:R < 2.0 则拒绝

[Step 8] 回测模拟
    backtest.run_backtest()
    ├── 逐笔交易模拟 (入场→SL/TP1/TP2/追踪止损/超时)
    ├── 手续费扣除 (0.04%双向)
    └── 计算绩效指标

[Step 9] 报告生成
    report.generate_report()
    ├── 权益曲线 + 回撤曲线
    ├── 月度收益热力图
    ├── 交易盈亏分布图
    └── 交易明细 CSV
```

### 3.2 实时交易流程

```
主循环 (每5分钟K线收盘执行):

┌─ Step 1: 风控预检 ──────────────────────────┐
│  check_can_trade()                           │
│  - 日亏损 > 2% → hard_stop                   │
│  - 总回撤 > 10% → emergency_stop            │
├─ Step 2: 拉取数据 ──────────────────────────┤
│  对每个监控品种 (BTC/ETH/SOL):               │
│  download_ohlcv(symbol, "1h")                │
│  download_ohlcv(symbol, "5m")                │
├─ Step 3: 生成信号 ──────────────────────────┤
│  generate_signals(df_1h, df_5m, verbose=False) │
├─ Step 4: 处理信号 ──────────────────────────┤
│  - 去重（按K线时间）                         │
│  - 写入 logs/signals_{date}.csv              │
│  - Telegram 推送信号                         │
│  - 自动/半自动下单                           │
├─ Step 5: 监控持仓 ──────────────────────────┤
│  - 检查 TP1/SL/TP2 是否触发                  │
│  - 追踪止损更新                              │
│  - 风控权益更新                              │
├─ Step 6: 状态报告 ──────────────────────────┤
│  每24次扫描: 推送权益/回撤/持仓摘要          │
└──────────────────────────────────────────────┘
```

---

## 4. SMC 技术指标计算详解

### 4.1 FVG（Fair Value Gap / 公允价值缺口）

**文件**: `src/indicators/fvg.py`

**理论基础**: 三根K线中，第一根和第三根之间有价格缺口未被第二根覆盖，表示市场价格的低效区间，价格倾向于回补该缺口。

**算法**:

```
Bullish FVG (上FVG):  low[当前] > high[前2根]
  → 缺口区域 = [high[前2根], low[当前]]
  → 价格下方支撑区域，多头关注

Bearish FVG (下FVG):  high[当前] < low[前2根]
  → 缺口区域 = [high[当前], low[前2根]]
  → 价格上方阻力区域，空头关注
```

**关键参数**:
- `FVG_MIN_GAP_PCT = 0.05%`: 最小缺口百分比，小于此值的缺口被忽略
- **Mitigation检测**: 价格一旦进入FVG区域，该FVG即失效（`fvg_active = False`）

**输出列**:
| 列名 | 说明 |
|------|------|
| `fvg_type` | 'bullish' / 'bearish' / None |
| `fvg_top` | FVG 区域上边界价格 |
| `fvg_bottom` | FVG 区域下边界价格 |
| `fvg_gap_pct` | 缺口百分比 |
| `fvg_active` | 是否仍有效（未被价格触及） |

**辅助函数**:
- `get_active_fvgs(df, at_index)`: 获取当前所有激活的FVG
- `fvg_overlap_with_ob(df, at_index)`: 判断FVG与Order Block是否重叠

---

### 4.2 Swing Highs & Lows（摆动高低点）

**文件**: `src/indicators/swings.py`

**理论基础**: 通过局部极值识别市场结构中的关键转折点。

**算法**:
```
Swing High: 当前K线高点 > 前后各 swing_length 根K线的高点
Swing Low:  当前K线低点 < 前后各 swing_length 根K线的低点
```

**关键参数**:
- `SWING_LENGTH = 10`: 前后检测窗口长度

**输出列**:
| 列名 | 说明 |
|------|------|
| `swing_high` | 是否为摆动高点 (bool) |
| `swing_high_price` | 摆动高点价格 |
| `swing_low` | 是否为摆动低点 (bool) |
| `swing_low_price` | 摆动低点价格 |

**趋势判断辅助**:
- `get_higher_lows(df)`: 检查最近两个Swing Low是否抬高 → 上升趋势
- `get_lower_highs(df)`: 检查最近两个Swing High是否降低 → 下降趋势
- `get_recent_swings(df, n)`: 获取最近n个摆动点

---

### 4.3 BOS / CHOCH / MSS（结构突破与市场结构转换）

**文件**: `src/indicators/bos_choch.py`

**理论基础**: 
- **BOS (Break of Structure)**: 价格突破前一个Swing High/Low，趋势延续
- **CHOCH/MSS (Change of Character / Market Structure Shift)**: 价格先突破结构点后反向收盘确认，趋势反转

**算法**:

```
BOS Bullish:
  当前高点 > 上一个 Swing High → 上升趋势延续

BOS Bearish:
  当前低点 < 上一个 Swing Low → 下降趋势延续

CHOCH Bullish:
  前提: 下降趋势中
  前1根K线低点 < 上一个Swing Low (向下假突破)
  AND 当前收盘 > 上一个Swing Low (反转确认)

CHOCH Bearish:
  前提: 上升趋势中
  前1根K线高点 > 上一个Swing High (向上假突破)
  AND 当前收盘 < 上一个Swing High (反转确认)
```

**关键参数**:
- `shift = 1`: 突破后第1根K线收盘确认

**输出列**:
| 列名 | 说明 |
|------|------|
| `bos_signal` | 'bullish' / 'bearish' / None |
| `bos_price` | BOS信号价格 |
| `choch_signal` | 'bullish' / 'bearish' / None |
| `choch_price` | CHOCH信号价格 |

---

### 4.4 Order Block（订单块）

**文件**: `src/indicators/ob.py`

**理论基础**: 在Swing High之前最近的阴线（Bearish OB）表示机构卖盘区域；在Swing Low之前最近的阳线（Bullish OB）表示机构买盘区域。

**算法**:
```
Bullish OB: Swing Low 前 5 根K线中最近的 bullish 收盘K线
  → OB区间 = [low, high]
  → Mitigated: 后续价格跌破 OB低位 × (1 + threshold)

Bearish OB: Swing High 前 5 根K线中最近的 bearish 收盘K线
  → OB区间 = [low, high]
  → Mitigated: 后续价格涨破 OB高位 × (1 - threshold)
```

**关键参数**:
- `OB_MITIGATION_THRESHOLD = 0.5 (50%)`: OB被触及的阈值比例

**输出列**:
| 列名 | 说明 |
|------|------|
| `ob_type` | 'bullish' / 'bearish' / None |
| `ob_top` | OB上边界 |
| `ob_bottom` | OB下边界 |
| `ob_price` | OB区间中值 |
| `ob_active` | 是否有效（未被触及） |

---

### 4.5 Liquidity（流动性检测）

**文件**: `src/indicators/liquidity.py`

这是ICT策略中**最重要的入场确认信号之一**。

#### 4.5.1 Equal Highs / Lows（等高点/低点）

**算法**: 使用滑动窗口（20根K线）+ 1D聚类算法

```
在 lookback=20 的滑动窗口内：
1. 对 high 价格进行排序后聚类
2. 相邻价格差距 ≤ tolerance × 均价 → 归入同一簇
3. 取每簇中位数作为该组 Equal High/Low 价格水平
4. 每簇至少 min_bars=2 根K线
```

**关键参数**:
- `EQUAL_HIGHS_LOWS_TOLERANCE = 0.0005` (0.05%)
- `lookback = 15`（信号生成时）或 `20`（独立调用时）
- `min_bars = 2`

**输出列**:
| 列名 | 说明 |
|------|------|
| `equal_high` | 是否属于某个Equal Highs组 |
| `equal_high_level` | Equal Highs的价格水平 |
| `equal_low` | 是否属于某个Equal Lows组 |
| `equal_low_level` | Equal Lows的价格水平 |

#### 4.5.2 Liquidity Sweep（流动性扫荡）

**定义**: 价格突破Equal Highs/Lows后迅速反转

```
Buyside Sweep:
  价格突破 Equal Highs 后，在 confirmation_bars=2 内回落到该水平以下
  → 机构利用多头止损单建空仓

Sellside Sweep:
  价格跌破 Equal Lows 后，在 confirmation_bars=2 内回升到该水平以上
  → 机构利用空头止损单建多仓
```

**输出列**:
| 列名 | 说明 |
|------|------|
| `liquidity_sweep` | 'buyside' / 'sellside' / None |
| `sweep_level` | 被扫荡的价格水平 |

---

### 4.6 Displacement（强势移动）

**文件**: `src/indicators/displacement.py`

**理论基础**: Displacement是一组连续的强势K线运动，通常伴随BOS/CHOCH出现，是判断市场结构真正改变（而非假突破）的关键辅助条件。

**算法**:
```
条件1: 连续 min_bars=2 根同向收盘K线 (全部阳线或全部阴线)
条件2: 整组K线总移动幅度 > ATR × atr_mult=1.0

满足双条件 → 整组K线标记为 displacement
```

**关键参数**:
- `DISPLACEMENT_MIN_BARS = 2`: 最少连续同向K线数
- `DISPLACEMENT_ATR_MULT = 1.0`: 移动幅度超过ATR的倍数

**输出列**:
| 列名 | 说明 |
|------|------|
| `displacement` | 'bullish' / 'bearish' / None |
| `displacement_range` | 移动的价格范围 |
| `displacement_strength` | 移动幅度 / ATR（强度值） |

---

### 4.7 蜡烛形态确认

**文件**: `src/indicators/candles.py`

在OB/FVG重叠区出现时作为入场确认信号。

#### 4.7.1 Pin Bar（锤子线/倒锤子线）

```
Bullish Pin Bar (锤子线):
  - 下影线 / 总长度 ≥ nose_ratio (0.6)
  - 实体 / 总长度 ≤ body_ratio (0.3)

Bearish Pin Bar (倒锤子线):
  - 上影线 / 总长度 ≥ nose_ratio (0.6)
  - 实体 / 总长度 ≤ body_ratio (0.3)
```

**关键参数**: `PIN_BAR_BODY_RATIO = 0.3`, `PIN_BAR_NOSE_RATIO = 0.6`

#### 4.7.2 Engulfing（吞没形态）

```
Bullish Engulfing:
  - 前一根: 阴线 (close < open)
  - 后一根: 阳线 (close > open)
  - 后一根实体完全吞没前一根实体

Bearish Engulfing:
  - 前一根: 阳线 → 后一根: 阴线
  - 后一根实体完全吞没前一份实体
```

#### 4.7.3 Rejection（价格拒绝确认）

```
价格触及 OB/FVG 区域后：
  - 该K线收盘在该区域之外
  - 且表示反转方向
  → 入场前最后的确认信号
```

**综合确认函数**: `has_candle_confirmation(df, direction, idx)`
- 检查 Pin Bar / Engulfing / Rejection 任一成立 → 返回 True

---

### 4.8 指标计算顺序（依赖关系）

```
Step 1:  ATR → 后续 Displacement 依赖
Step 2:  FVG → 独立，不依赖其他指标
Step 3:  Swings → 独立，被 BOS、OB 依赖
Step 4:  BOS/CHOCH → 依赖 Swings
Step 5:  Order Blocks → 依赖 Swings
Step 6:  Equal Highs/Lows → 独立
Step 7:  Liquidity Sweep → 依赖 Equal Highs/Lows
Step 8:  Displacement → 依赖 ATR
Step 9:  Pin Bars → 独立
Step 10: Engulfing → 独立
Step 11: Rejection → 依赖 FVG + OB 列
```

---

## 5. 策略逻辑详解

### 5.1 1H Bias 判断

**文件**: `src/strategy/bias.py`

**决策树**（优先级从高到低）:

```
1. 有 CHOCH (结构转换) 信号?
   ├── CHOCH bullish  → LONG
   └── CHOCH bearish → SHORT

2. 有 BOS (结构延续) 信号?
   ├── BOS bullish + Higher Lows  → LONG (强)
   ├── BOS bullish + 无Higher Lows → LONG (弱)
   ├── BOS bearish + Lower Highs  → SHORT (强)
   └── BOS bearish + 无Lower Highs → SHORT (弱)

3. 纯结构判断 (无BOS/CHOCH)
   ├── Higher Lows only  → LONG
   ├── Lower Highs only  → SHORT
   └── 混合/无结构       → NEUTRAL

4. NEUTRAL → 不生成任何入场信号
```

### 5.2 Confluence 评分系统

**文件**: `src/strategy/confluence.py`

逐根5m K线计算 0-5 分的综合评分：

| # | 条件 | 权重 | 实现逻辑 |
|---|------|------|----------|
| 1 | **Liquidity Sweep** | 1分 | 回溯5根K线，检查是否有与Bias方向匹配的Sweep |
| 2 | **BOS/MSS + Displacement** | 1分 | 回溯5根K线，(BOS或CHOCH) + Displacement 同时出现 |
| 3 | **OB+FVG 重叠区** | 1分 | 当前之前存在活跃OB与活跃FVG重叠 |
| 4 | **Killzone 时段** | 1分 | 当前K线在London或New York Killzone内 |
| 5 | **蜡烛确认** | 1分 | Pin Bar/Engulfing/Rejection中任一形态确认 |

**方向匹配规则**:

| Bias方向 | Sweep方向 | BOS/CHOCH方向 | 蜡烛方向 |
|----------|-----------|---------------|----------|
| LONG | sellside | bullish | bullish |
| SHORT | buyside | bearish | bearish |

**入场信号**: `confluence_score >= MIN_CONFLUENCE_SCORE (默认3)` 且方向与Bias一致

### 5.3 风险管理与出场逻辑

**文件**: `src/strategy/risk.py`

#### 5.3.1 止损计算（三级回退）

```
优先级1: 最近的活跃 Order Block
  - LONG: 活跃 Bearish OB 低点 × (1 - SL_OB_BUFFER_PCT)
  - SHORT: 活跃 Bullish OB 高点 × (1 + SL_OB_BUFFER_PCT)

优先级2: 最近的活跃 FVG
  - LONG: 活跃 Bearish FVG 低点 × (1 - buffer)
  - SHORT: 活跃 Bullish FVG 高点 × (1 + buffer)

优先级3: ATR 止损
  - LONG: entry_price - ATR × SL_ATR_MULT(1.5)
  - SHORT: entry_price + ATR × SL_ATR_MULT(1.5)

兜底: entry_price × 0.99 / 1.01 (1%止损)
```

#### 5.3.2 止盈计算

```
TP2 (最终止盈) 优先级：
  1. 斐波那契扩展 261.8% (使用最近Swing High/Low计算)
  2. 对侧流动性区域（距离满足最低R:R要求）
  3. 基于R:R兜底: entry ± stop_distance × 2.0

TP1 (部分止盈):
  entry + (tp2 - entry) × (1.5 / 2.0) = R:R 1:1.5
  平仓 50% 仓位，剩余仓位启用追踪止损
```

**斐波那契扩展公式**:
```
diff = |end_price - start_price|
direction = sign(end_price - start_price)
fib_level[L] = retrace_price + direction × diff × (L - 1.0)
```

**关键参数**:
- `MIN_RISK_REWARD_RATIO = 2.0`: 最低盈亏比
- `PARTIAL_TP_RATIO = 0.5`: 部分止盈比例
- `PARTIAL_TP_RR = 1.5`: 部分止盈R:R
- `SL_ATR_MULT = 1.5`: 止损ATR倍数
- `TP_FIB_LEVELS = [1.618, 2.618]`: 斐波那契扩展位

#### 5.3.3 交易验证

`validate_trade()` 检查：
1. 止损方向正确（LONG止损在入场价下方，SHORT在上方）
2. 止盈方向正确
3. TP2的R:R ≥ MIN_RISK_REWARD_RATIO (2.0)

#### 5.3.4 仓位计算

```python
risk_amount = capital × RISK_PER_TRADE_PCT  # 1% = $100
stop_distance_pct = abs(entry - stop) / entry
position_size = risk_amount / (entry × stop_distance_pct)
```

---

## 6. 回测引擎详解

**文件**: `src/backtest.py`

### 6.1 设计特点

- **多时间框架**: 支持 1H + 5M 双TF（区别于 backtesting.py 单TF限制）
- **预计算指标**: SMC指标预先计算，避免逐bar重复计算
- **信号不重叠**: 新信号与前一笔未平仓交易冲突时自动跳过

### 6.2 单笔交易模拟

```python
_execute_single_trade():
    for bar in range(entry_pos+1, entry_pos+500):  # 最多500根bar
        if is_long:
            1. 检查 stop_loss:  low <= sl → 全平，出场原因="stop_loss"
            2. 检查 TP1: high >= tp1 (且未触发过) → 平50%，上移止损至入场价
            3. 检查 TP2: high >= tp2 → 平剩余50%，出场原因="tp2_hit"
            4. 追踪止损: trailing_activated → 更新trailing_sl，检查触发
        else:  # SHORT
            1. 检查 stop_loss: high >= sl
            2. 检查 TP1: low <= tp1
            3. 检查 TP2: low <= tp2
            4. 追踪止损
    循环结束未出场 → 强制收盘 ("timeout")
```

### 6.3 绩效指标

| 指标 | 计算公式 |
|------|----------|
| **胜率** | 盈利笔数 / 总笔数 × 100% |
| **Profit Factor** | 总盈利 / 总亏损 |
| **总收益率** | 总盈亏 / 初始资金 × 100% |
| **最大回撤** | max((cummax(equity) - equity) / cummax(equity)) × 100% |
| **Sharpe Ratio** | (avg_return / std_return) × √(252×78) (年化) |
| **平均盈亏** | 总PnL / 交易总数 |
| **出场原因分布** | stop_loss / tp2_hit / trailing_stop / timeout 计数 |

---

## 7. 实时交易引擎详解

**文件**: `src/live_trader.py`

### 7.1 LiveTrader 类

```python
class LiveTrader:
    def __init__(symbols, scan_interval, auto_trade, capital, 
                 dry_run, sandbox, exchange_id):
        # symbols: ["BTC/USDT", "ETH/USDT", "SOL/USDT"]
        # auto_trade: False=半自动(需人工确认), True=全自动
        # dry_run: True=模拟模式(默认), False=真实下单
```

### 7.2 主循环 6 步

```
Step 1: 风控预检
  RiskContext.check_can_trade()
  ├── 日亏损硬限制 → 暂停交易
  └── 回撤紧急限制 → 紧急平仓全部持仓

Step 2: 拉取数据 (每个品种)
  交易所 API 实时获取 1H + 5M OHLCV

Step 3: 生成信号
  generate_signals(df_1h, df_5m, verbose=False)
  └── 复用 Phase 3 的完整策略流水线

Step 4: 处理信号
  - 按K线时间去重（last_signal_ts）
  - 写入 logs/signals_{date}.csv
  - Telegram 推送（含方向/价格/SL/TP/评分）
  - 自动模式下检查风控后下单

Step 5: 监控持仓
  逐分钟检查 TP1/SL/TP2 触发状态
  └── TP1触发: 平50% + 上移止损到入场价
  └── SL触发: 全平 + 告警
  └── TP2触发: 全平 + 通知

Step 6: 状态报告 (每24次扫描)
  └── Telegram 推送权益/回撤/持仓摘要
```

### 7.3 扫描对齐机制

```python
_wait_for_candle_close():
    # 对齐5m K线收盘时刻 (:00, :05, :10, ..., :55)
    # 而非盲目按固定间隔轮询
    next_close = ((current_minute // 5) + 1) * 5
    sleep 到 next_close + 2秒（确保数据已更新）
```

### 7.4 数据获取

**文件**: `src/data_loader.py`

```python
# 核心函数
download_ohlcv(symbol, timeframe, since)  # 分页下载
download_and_save(...)                     # 保存CSV + 增量更新
load_or_download(...)                      # 智能获取: 本地缓存优先
download_pair(symbol)                      # 一键下载1H+5M
validate_ohlcv(df)                         # 数据完整性验证
```

**支持的交易所**: OKX (默认), Binance  
**重试机制**: 指数退避 (5s→10s→20s→40s→60s), 最多6次  
**数据格式**: CSV 文件存储在 `data/` 目录 (如 `BTCUSDT_5m.csv`)

---

## 8. 风控体系详解

**文件**: `src/risk_guard.py`

### 8.1 四级防护体系

```
        信号生成
           │
           ▼
  ┌──────────────────────┐
  │ Level 1: 单笔风险控制  │  单笔风险 ≤ 账户 1%
  │       ↓ 通过          │  拒绝条件: risk_amount > capital × 1%
  ├──────────────────────┤
  │ Level 2: 日亏损限制   │  日亏损 ≤ 账户 2%
  │       ↓ 通过          │  触发: 暂停当日所有交易 + Telegram告警
  ├──────────────────────┤
  │ Level 3: 总回撤限制   │  最大回撤 ≤ 10%
  │       ↓ 通过          │  触发: 紧急平仓全部持仓 + 停止引擎 + 告警
  ├──────────────────────┤
  │ Level 4: 持仓数限制   │  同时持仓 ≤ MAX(1)
  │       ↓ 通过          │  触发: 拒绝入场，等待现有持仓了结
  └──────────────────────┘
           │
           ▼
       执行交易 ✓
```

### 8.2 RiskContext 类

```python
class RiskContext:
    # 核心状态
    current_equity: float     # 当前账户权益
    peak_equity: float        # 历史峰值权益
    daily_start_equity: float # 当日初始权益

    # 核心方法
    update_equity(value)      # 更新权益（自动跨日重置）
    check_can_trade()         # 综合风控检查 (日亏+回撤)
    check_new_trade(signal)   # 4级逐项检查
    get_report()              # 完整风控状态报告
```

### 8.3 5种风险异常类

- `RiskViolation`: 基类
- `DailyLossExceeded`: 日亏损超限
- `DrawdownExceeded`: 回撤超限
- `PositionLimitExceeded`: 持仓数超限
- `TradeRiskExceeded`: 单笔风险超限

---

## 9. 配置参数详解

### 9.1 完整参数表 (`config/settings.py`)

#### 交易所与品种

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `EXCHANGE_ID` | `"okx"` | 默认交易所 (okx/binance) |
| `MONITORED_SYMBOLS` | `["BTC/USDT", "ETH/USDT", "SOL/USDT"]` | 监控交易对列表 |
| `HIGHER_TF` | `"1h"` | 高时间框架（Bias判断） |
| `ENTRY_TF` | `"5m"` | 入场时间框架 |

#### Killzone 时段 (UTC)

| Killzone | 开始 | 结束 | 优先级 |
|----------|------|------|--------|
| London | 07:00 | 10:00 | 2 (普通) |
| New York | 13:30 | 16:30 | 1 (最高) |

#### SMC 指标参数

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `SWING_LENGTH` | 10 | 摆动高低点检测窗口 |
| `FVG_MIN_GAP_PCT` | 0.05 | FVG最小缺口百分比 |
| `OB_MITIGATION_THRESHOLD` | 0.5 | OB被触及阈值 |
| `EQUAL_HIGHS_LOWS_TOLERANCE` | 0.0005 | 等高点/低点容差 (0.05%) |
| `DISPLACEMENT_MIN_BARS` | 2 | 最少连续同向K线数 |
| `DISPLACEMENT_ATR_MULT` | 1.0 | 位移幅度ATR倍数 |
| `PIN_BAR_BODY_RATIO` | 0.3 | Pin Bar实体比例上限 |
| `PIN_BAR_NOSE_RATIO` | 0.6 | Pin Bar影线比例下限 |

#### Confluence 评分

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `CONFLUENCE_CONDITIONS` | 5项各1分 | 评分条件权重配置 |
| `MIN_CONFLUENCE_SCORE` | 3 | 最低入场分数 |

#### 风险管理

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `RISK_PER_TRADE_PCT` | 0.01 (1%) | 单笔最大风险 |
| `MAX_DAILY_LOSS_PCT` | 0.02 (2%) | 日亏损上限 |
| `MAX_DRAWDOWN_PCT` | 0.10 (10%) | 最大回撤上限 |
| `MIN_RISK_REWARD_RATIO` | 2.0 | 最低盈亏比 |
| `SL_ATR_MULT` | 1.5 | 止损ATR倍数 |
| `SL_OB_BUFFER_PCT` | 0.001 | OB外缓冲区 |
| `TP_FIB_LEVELS` | [1.618, 2.618] | 斐波那契扩展位 |
| `PARTIAL_TP_ENABLED` | True | 启用部分止盈 |
| `PARTIAL_TP_RATIO` | 0.5 | 部分止盈比例 |
| `PARTIAL_TP_RR` | 1.5 | 部分止盈R:R |
| `TRAILING_STOP_ENABLED` | True | 启用追踪止损 |

#### 回测

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `INITIAL_CAPITAL` | 10000 | 初始资金 (USDT) |
| `COMMISSION_PCT` | 0.0004 | 手续费 (0.04%) |
| `BACKTEST_START` | "2024-01-01" | 回测起始日期 |
| `BACKTEST_END` | "2025-12-31" | 回测结束日期 |

#### 实时交易

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `SCAN_INTERVAL_SECONDS` | 300 | 扫描间隔(对齐5m收盘) |
| `MAX_OPEN_POSITIONS` | 1 | 最大同时持仓数 |
| `ENABLE_AUTO_TRADE` | False | 自动下单开关 |

---

## 10. 可视化系统

**文件**: `src/visualizer.py`

### 10.1 图表类型

| 图表 | 函数 | 说明 |
|------|------|------|
| SMC完整分析主图 | `plot_smc_chart()` | K线 + FVG/OB/Swing/BOS/CHOCH/Liquidity/Killzone叠加 |
| 快速预览 | `plot_quick()` | 最近N根K线的SMC图表 |
| 入场详情 | `plot_entry_detail()` | 聚焦单笔信号的前后上下文 |
| 信号分布 | `plot_signal_distribution()` | 方向饼图 + Confluence直方图 + Killzone分布 |
| Confluence热力图 | `plot_confluence_heatmap()` | 5项条件时间轴命中标记 |
| R:R分布 | `plot_rr_distribution()` | TP2盈亏比直方图 |
| 权益曲线 | `report.plot_equity_curve()` | 权益曲线 + 回撤曲线双面板 |
| 月度热力图 | `report.plot_monthly_heatmap()` | 年×月PnL热力图 |
| 交易分布 | `report.plot_trade_distribution()` | 盈亏直方图 + 出场原因饼图 + 累计盈亏 |

### 10.2 功能特性

- 深色/浅色双主题（默认深色 Plotly Dark 主题）
- HTML 交互式图表（缩放/悬停/切换图层）
- 支持 PNG/SVG 导出
- Killzone 时段背景高亮（London: 蓝色, NY: 橙色）
- 入场/止损/止盈水平线标注

---

## 11. 测试体系

### 11.1 测试文件

| 文件 | Phase | 测试数 | 覆盖范围 |
|------|-------|--------|----------|
| `test_utils.py` | Phase 1 | 8项 | 工具函数（ATR/Killzone/仓位/Fib/回撤） |
| `test_indicators.py` | Phase 2 | 9项 | 7个SMC指标模块 |
| `test_strategy.py` | Phase 3 | 12项 | Bias/Confluence/风险/信号流水线 |
| `test_phase4.py` | Phase 4 | 37项 | 数据/回测/报告/优化 |
| `test_phase5.py` | Phase 5 | 11项 | 可视化图表 |
| `test_phase6.py` | Phase 6 | 15项 | 实时交易/风控/通知/订单 |

### 11.2 验证命令

```bash
python main.py phase2    # SMC指标验证
python main.py phase3    # 策略逻辑验证
python main.py phase4    # 回测验证
python main.py phase5    # 可视化验证
python main.py phase6    # 实时交易验证
python main.py all       # 全部验证
```

---

## 12. 使用指南

### 12.1 安装

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 12.2 CLI 命令一览

| 命令 | 用途 |
|------|------|
| `python main.py download` | 下载BTC/USDT 1H+5M数据 |
| `python main.py backtest` | 运行完整回测 |
| `python main.py optimize` | 参数网格搜索 |
| `python main.py visualize` | 生成SMC可视化图表 |
| `python main.py report` | 从已有结果生成报告 |
| `python main.py live` | 启动实时监控(模拟模式) |
| `python main.py live --real` | OKX实盘半自动 |
| `python main.py live --real --auto` | OKX全自动实盘 |
| `python main.py live --symbols=BTC,ETH` | 指定监控品种 |
| `python main.py signals` | 查看最近50条信号 |
| `python main.py signals --date=20260625` | 按日期筛选信号 |
| `python main.py phase2~6` | 各阶段验证测试 |
| `python main.py all` | 全部验证测试 |

### 12.3 环境变量

```bash
# OKX (默认交易所)
export OKX_API_KEY="your_key"
export OKX_API_SECRET="your_secret"
export OKX_PASSPHRASE="your_passphrase"

# Binance (备选)
export BINANCE_API_KEY="your_key"
export BINANCE_API_SECRET="your_secret"

# Telegram 通知 (可选)
export TELEGRAM_BOT_TOKEN="bot_token"
```

### 12.4 依赖清单

| 类别 | 包名 | 用途 |
|------|------|------|
| 数据计算 | pandas, numpy | 核心数据处理 |
| 交易所API | ccxt | 行情+下单 |
| SMC指标 | smartmoneyconcepts | 指标交叉验证 |
| 可视化 | plotly, matplotlib | 交互式图表+静态报告 |
| 通知 | python-telegram-bot | Telegram消息推送 |
| 环境 | python-dotenv | 环境变量管理 |
| 测试 | pytest | 单元测试框架 |
| 探索 | jupyter | Notebook分析 |

---

**文档版本**: v1.0 | **生成日期**: 2026-06-25 | **项目状态**: Phase 1~7 全部完成 ✅
