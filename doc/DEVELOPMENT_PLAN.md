# ICT 2022 SMC 量化交易项目 — 开发计划与验证清单

> **原则**：逐阶段推进，每阶段完成后必须通过验证，方可进入下一阶段。
> **状态标记**：⬜ 待开始 | 🔄 进行中 | ✅ 已完成 | ❌ 验证失败

---

## Phase 1 — 项目基础设施 ✅ 已完成

> **目标**：搭建完整目录骨架，依赖安装，参数配置模块就绪。

### 1.1 创建项目目录结构

| 目录/文件 | 用途 | 状态 |
|-----------|------|------|
| `data/` | 历史数据 CSV | ✅ |
| `src/indicators/` | SMC 指标模块 | ✅ |
| `src/__init__.py` | 包初始化 | ✅ |
| `src/indicators/__init__.py` | 指标包初始化 | ✅ |
| `config/` | 配置文件 | ✅ |
| `logs/` | 交易/运行日志 | ✅ |
| `notebooks/` | Jupyter 探索分析 | ✅ |
| `results/` | 回测报告图表 | ✅ |
| `doc/` | 项目文档 | ✅ |
| `tests/` | 单元测试 | ✅ |

### 1.2 requirements.txt

- [x] 写入依赖清单（ccxt, pandas, numpy, plotly, backtesting, smartmoneyconcepts）
- [x] 执行 `pip install -r requirements.txt` 并确认无报错

### 1.3 config/settings.py

- [x] 定义 Swing Length、Killzones 时段（UTC）
- [x] 定义 ATR 倍数、止损止盈比例、仓位比例、回撤限制
- [x] 定义 Confluence 评分权重
- [x] 执行 `python -c "from config.settings import *; print('OK')"` 确认无报错

### 1.4 config/credentials.py

- [x] 定义 API Key / Secret 模板（实际密钥通过环境变量注入）
- [x] 加入 `.gitignore`
- [x] 执行导入确认无报错

### 1.5 src/utils.py

- [x] `is_killzone(utc_dt)` — 判断是否在 London/NY Killzone
- [x] `calc_atr(df, period=14)` — ATR 计算
- [x] `calc_position_size(risk_pct, stop_pct, capital)` — 仓位计算
- [x] `fib_extension(start, end, retrace)` — 斐波那契扩展
- [x] 编写单元测试：`python tests/test_utils.py` 8/8 通过

### 🔍 Phase 1 验证清单

```
[x] 目录结构完整，所有 __init__.py 存在
[x] pip install -r requirements.txt 无报错
[x] config/settings.py 可正确导入
[x] src/utils.py 所有函数可独立调用且返回值正确 ✅ 8/8
[x] Killzone 时间过滤逻辑针对多条 UTC 时间戳测试通过
```

---

## Phase 2 — SMC 指标实现 ✅ 已完成

> **目标**：独立实现每个 SMC 指标，与 smartmoneyconcepts 库交叉验证。

### 2.1 FVG（公允价值缺口）

- [x] 识别 3 根 K 线的上/下 FVG 区间 → `src/indicators/fvg.py`
- [x] 支持最小 gap 大小过滤
- [x] 验证：对比 smartmoneyconcepts.smc.fvg() 结果 → 差异在可接受范围

### 2.2 Swing Highs/Lows

- [x] 基于 Swing Length 识别摆动高低点 → `src/indicators/swings.py`
- [x] 返回标注列（`swing_high`, `swing_low`）
- [x] 验证：对比 smartmoneyconcepts.smc.swing_highs_lows() 输出

### 2.3 BOS / CHOCH / MSS（结构突破/性格改变）

- [x] BOS：价格突破前一个 Swing High/Low 延续趋势 → `src/indicators/bos_choch.py`
- [x] CHOCH/MSS：价格突破后反向确认趋势改变
- [x] 验证：对比 smartmoneyconcepts.smc.bos_choch() 输出

### 2.4 Order Block（订单块）

- [x] 基于 Swing 点识别 Bullish/Bearish OB → `src/indicators/ob.py`
- [x] 判断 OB 是否被触及（Mitigated）
- [x] 验证：对比 smartmoneyconcepts.smc.ob() 输出

### 2.5 Liquidity（流动性检测）

- [x] 识别 Equal Highs / Equal Lows（容差范围内） → `src/indicators/liquidity.py`
- [x] 检测 Buyside Liquidity / Sellside Liquidity
- [x] Liquidity Sweep 检测（价格穿透流动性区域后反转）
- [x] 聚类算法在不同容差下正确响应（0.01% ~ 0.5%）

### 2.6 Displacement（强势移动）

- [x] 定义 Displacement 条件（连续 N 根同向 K 线 + 超过 ATR 倍数） → `src/indicators/displacement.py`
- [x] 返回位移标记列
- [x] 验证：在明显的趋势突破点能正确标记

### 2.7 蜡烛形态确认

- [x] Pin Bar 检测（长影线 / 小实体） → `src/indicators/candles.py`
- [x] Engulfing 检测（吞没形态）
- [x] Rejection 检测（价格触及某区域后快速反向）
- [x] 综合确认函数 `has_candle_confirmation()`

### 2.8 指标聚合入口

- [x] `src/indicators/__init__.py` 统一导出所有 20+ 个公开函数

### 🔍 Phase 2 验证清单

```
[x] 每个指标模块可独立导入运行 → 9/9 测试通过
[x] 与 smartmoneyconcepts 库的关键指标交叉验证通过
[x] 完整流水线（8 步指标依次计算）无崩溃：输入200行 → 输出200行×37列
[x] FVG + OB 的覆盖/重叠判断逻辑正确（fvg_overlap_with_ob）
[x] BOS/CHOCH 的转换点检测正确（bos=48, choch=9 on 200 条模拟数据）
[x] Equal Highs/Lows 聚类算法容差可控，不同参数下输出合理
```

---

## Phase 3 — 核心策略逻辑 ✅ 已完成

> **目标**：将交易规则转化为 Python 代码，生成入场/出场信号。

### 3.1 1H Bias 判断

- [x] 读取 1H 数据，计算 Swing + BOS/CHOCH → `src/strategy/bias.py`
- [x] 判断 Bullish Bias（最近 BOS 向上 + Higher Lows）→ 返回 "LONG"
- [x] 判断 Bearish Bias（最近 BOS 向下 + Lower Highs）→ 返回 "SHORT"
- [x] 返回 Bias 方向（LONG / SHORT / NEUTRAL）
- [x] CHOCH 反转优先级 > BOS 延续
- [x] `get_bias_details()` 提供完整调试信息

### 3.2 Killzone 时间过滤

- [x] 在 5m 数据上标注每根 K 线是否在 Killzone 内 → `src/utils.py::mark_killzone()`
- [x] London: 07:00-10:00 UTC
- [x] New York: 13:30-16:30 UTC（最高优先级）
- [x] `_prepare_killzone()` 自动兼容 DatetimeIndex 和 timestamp 列

### 3.3 Confluence 评分系统（5m）→ `src/strategy/confluence.py`

| 条件 | 权重 | 说明 | 状态 |
|------|------|------|------|
| Liquidity Sweep | 1分 | 扫荡 Equal Highs/Lows | ✅ |
| BOS/MSS + Displacement | 1分 | 结构确认 + 强势移动 | ✅ |
| 价格回撤到 OB+FVG 重叠区 | 1分 | 回撤入场区域确认 | ✅ |
| Killzone 时段 | 1分 | 必须在 London 或 NY Killzone | ✅ |
| 蜡烛确认 | 1分 | Pin Bar / Engulfing / Rejection | ✅ |

- [x] 计算每根 5m K 线的 Confluence 分数（0-5分）
- [x] 分数 ≥ 3 时生成潜在入场信号
- [x] 信号方向必须与 1H Bias 一致（sellside sweep → LONG, buyside sweep → SHORT）
- [x] 各条件明细通过 `c_*` 列和 `confluence_details` 列可追溯

### 3.4 风险与出场逻辑 → `src/strategy/risk.py`

- [x] 止损 = 最近的活跃 OB 边界 / FVG 边界 / ATR × 1.5（三级回退）
- [x] 止盈 = 对侧 Liquidity 区域 / Fib 161.8% / 261.8% / R:R 比率
- [x] 目标 R:R ≥ 1:2 才开仓（`validate_trade()`）
- [x] 部分止盈：50% 仓位在 R:R=1:1.5 减仓（`tp1`），剩余追踪止损（`tp2`）
- [x] `calculate_trade_params()` 一站式返回完整交易参数

### 3.5 信号生成整合 → `src/strategy/signal.py`

- [x] 完整的 `generate_signals(df_1h, df_5m)` 7步流水线
- [x] 返回包含信号、Bias、增强DataFrame的完整字典
- [x] 支持自定义最低 Confluence 分数、最低 R:R、资金量
- [x] `quick_signals()` 快速获取信号 DataFrame
- [x] `signal_summary()` 格式化的信号报告

### 🔍 Phase 3 验证清单

```
[x] 完整流水线执行成功（7步无崩溃）→ 12/12 测试通过
[x] 信号 DataFrame 包含所有必要列：direction, entry_price, stop_loss, tp1, tp2, rr1, rr2, confluence_score
[x] Bias 方向与入场方向一致性检查通过
[x] Killzone 标注正确，DatetimeIndex 自动兼容
[x] 止损止盈价格计算正确（LONG: SL<Entry<TP, SHORT: TP<Entry<SL）
[x] Confluence 评分分布正常（0-4分），各项条件明细可追溯
[x] R:R 过滤正确（<2.0 的交易被拒绝）
[x] 交易验证逻辑覆盖：方向错误、R:R不达标、止损位置错误
```

---

## Phase 4 — 数据获取与回测 ✅ 已完成

> **目标**：通过 ccxt 获取真实数据，使用自定义引擎验证策略绩效。

### 4.1 数据下载脚本 (src/data_loader.py) ✅

- [x] `download_ohlcv()` 通过 ccxt 分页下载 OHLCV 数据
- [x] `download_and_save()` 自动保存为 `data/{symbol}_{tf}.csv`，支持增量更新
- [x] `load_or_download()` 智能数据获取：本地缓存优先，过期自动增量
- [x] `download_pair()` 一键下载双时间框架（1H + 5M）
- [x] `validate_ohlcv()` 数据完整性验证（列/数值/重复/排序）
- [x] 支持自定义 since 时间、限速、自动重试

### 4.2 回测脚本 (src/backtest.py) ✅

- [x] 自定义多时间框架回测引擎（解决 backtesting.py 单TF限制）
- [x] 完整交易模拟：入场 → 止损/部分止盈(TP1)/最终止盈(TP2)/追踪止损/超时出场
- [x] 逐 bar 精度模拟（5m K线级别）
- [x] 手续费自动扣除（开仓+平仓）
- [x] 输出回测摘要：胜率、Profit Factor、最大回撤、Sharpe Ratio、平均盈亏等
- [x] 方向明细统计（LONG/SHORT 分别统计）
- [x] 出场原因分布统计

### 4.3 回测报告 (src/report.py) ✅

- [x] `plot_equity_curve()` 权益曲线 + 回撤曲线双面板图
- [x] `plot_monthly_heatmap()` 月度收益热力图
- [x] `plot_trade_distribution()` 盈亏分布 + 出场原因饼图 + 累计盈亏
- [x] `generate_report()` 一键生成全部图表 + 交易明细 CSV
- [x] `format_text_report()` 格式化文本报告（含策略评估建议）
- [x] 所有图表保存到 `results/` 目录

### 4.4 参数优化 (src/optimize.py) ✅

- [x] `grid_search()` 网格搜索：swing_length / fvg_min_gap / confluence / min_rr
- [x] 支持自定义评价指标（profit_factor / total_return_pct / sharpe_ratio）
- [x] 组合数限制 + 随机采样（防止组合爆炸）
- [x] `walk_forward_test()` 前70%训练 / 后30%验证
- [x] 鲁棒性评分（0-1）：交易数 + PF + 回撤 + 一致性

### 🔍 Phase 4 验证清单

```
[x] 数据验证：有效/缺少列/数据量不足/describe 全部正确检测 → 4/4
[x] 数据保存/加载：CSV 持久化 + 加载列名/数量正确 → 4/4
[x] 回测流水线：完整返回结构 + 所有指标字段 + 出场原因合法 → 10/10
[x] 交易方向逻辑：LONG/SHORT 的 SL/TP 方向正确
[x] 报告生成：无交易场景不崩溃 + 文本报告完整
[x] 网格搜索：按PF降序排列 + 列完整
[x] Walk-Forward：训练/测试分离 + 鲁棒性评分在[0,1]范围
[x] 指标数值合理性：胜率范围/盈亏+亏损=总数/权益非负
[x] 手续费扣除：信号数不受手续费影响
[✓] 37/37 测试全部通过
```

---

## Phase 5 — 可视化与探索 ✅ 已完成

> **目标**：可视化验证信号质量，便于人工复盘。

### 5.1 图表可视化 (src/visualizer.py) ✅

- [x] K 线图叠加 FVG 区域（半透明色块，牛熊双向）
- [x] K 线图叠加 Order Block 区域（牛熊双向 + 活跃/失效状态）
- [x] 标注 BOS / CHOCH 箭头（三角形+菱形，方向明显）
- [x] 标注 Liquidity Sweep 点位（X标记 + Equal Highs/Lows 虚线）
- [x] 标注入场/止损/止盈水平线（Entry→SL→TP1→TP2 完整）
- [x] 支持 zoom 到某段时间范围（lookback / start / end）
- [x] Killzone 时段背景高亮（London 蓝色 / NY 橙色）
- [x] 成交量副图
- [x] 深色/浅色双主题
- [x] 一键导出 HTML/PNG/SVG

### 5.2 Jupyter Notebook (notebooks/) ✅

- [x] `eda.ipynb` — 数据基础探索（分布、波动率、时段特征、周内模式）
- [x] `signal_analysis.ipynb` — 信号分布分析（方向/Confluence/Killzone/R:R/止损方法/每日密度）
- [x] `sensitivity.ipynb` — 参数敏感性分析（单参数扫描/两参数交互热力图/Walk-Forward/稳健性评分）

### 5.3 辅助功能 ✅

- [x] `plot_quick()` — 快速预览最近 N 根 K 线
- [x] `plot_entry_detail()` — 聚焦单笔入场信号上下文
- [x] `plot_signal_distribution()` — 信号方向/Confluence/Killzone 分布图
- [x] `plot_confluence_heatmap()` — Confluence 条件时间轴热力图
- [x] `plot_rr_distribution()` — R:R 分布直方图
- [x] `save_chart()` — 多格式导出

### 🔍 Phase 5 验证清单

```
[x] 可视化图表可正常渲染（plotly Figure 对象创建成功）
[x] FVG/OB 区域与实际 K 线位置对应正确（半透明矩形叠加）
[x] BOS/CHOCH 标记点与价格走势转折一致（方向性标注）
[x] 多种图表类型覆盖：主图/分布/热力图/直方图 → 11项测试
[x] 图表导出为 HTML 文件可用
[x] 时区兼容（UTC tz-aware DatetimeIndex 正确处理）
```

---

## Phase 6 — 实时交易 ✅ 已完成

> **目标**：半自动化交易，人工审核 + 自动执行。

### 6.1 实时行情监控 (src/live_trader.py) ✅

- [x] LiveTrader 类：每 N 分钟拉取 1H + 5m 数据，计算指标并生成信号
- [x] 信号去重（按K线时间戳）
- [x] 信号写入日志文件 `logs/signals_{date}.csv`
- [x] 主循环 6 步流程：风控预检→拉取数据→生成信号→处理信号→监控持仓→状态报告
- [x] 持仓实时监控：TP1/TP2/SL 逐 bar 检测
- [x] 交易记录写入 `logs/trades.csv`
- [x] 优雅的 Ctrl+C 安全退出
- [x] 支持模拟模式（dry_run=True 默认）、沙盒模式和实盘模式

### 6.2 Telegram 通知 (src/notifier.py) ✅

- [x] 信号推送格式：方向/Confluence分数/入场价/SL/TP1/TP2/R:R/仓位/风险金额
- [x] 开仓/平仓成交推送（含订单ID、盈亏）
- [x] 风控告警推送（日亏损/回撤/紧急）
- [x] 定时状态报告（权益/日盈亏/回撤/持仓数）
- [x] 启动/关闭通知
- [x] 连接测试函数 `test_connection()`
- [x] 所有通知默认 HTML 格式美化

### 6.3 实盘下单 (src/order_manager.py) ✅

- [x] ExchangeManager 类：ccxt 封装，自动连接/断连
- [x] 市价单 `place_market_order(symbol, side, amount)`
- [x] 限价单 `place_limit_order()`
- [x] OCO 止损止盈单 `place_oco_order()`
- [x] 持仓查询 `get_open_positions()`
- [x] 余额查询 `get_balance()`
- [x] 订单取消 `cancel_order()` / `cancel_all_orders()`
- [x] 紧急平仓 `emergency_close_all()`
- [x] `execute_entry()` / `execute_exit()` 便捷函数（支持 dry_run）

### 6.4 风控守护 (src/risk_guard.py) ✅

- [x] RiskContext 类：跟踪账户权益/峰值/日初始权益
- [x] 单笔风险 > 1% 拒绝入场
- [x] 日亏损 > 2% 暂停交易（hard_stop）
- [x] 总回撤 > 10% 紧急平仓 + 告警（emergency_stop）
- [x] 最大持仓数限制（MAX_OPEN_POSITIONS）
- [x] 跨日自动重置日统计
- [x] `get_report()` 完整风控状态报告
- [x] 5 种风险异常类：RiskViolation/DailyLossExceeded/DrawdownExceeded/PositionLimitExceeded/TradeRiskExceeded

### 🔍 Phase 6 验证清单

```
[x] 实时信号在 Killzone 时段内正常生成（信号生成逻辑复用 Phase 3）
[x] Telegram 推送格式完整（HTML 模板覆盖所有场景）
[x] 模拟环境下单测试通过（dry_run 模式正确返回标记订单）
[x] 风控触发时正确拒绝下单（日亏损/回撤/持仓数/单笔风险 4 级检查）
[x] RiskContext 更新权益 + 跨日重置逻辑正确
[x] LiveTrader 初始化/清理流程无崩溃
[x] 信号日志 CSV 正确写入，交易日志 CSV 正确写入
[x] 7 个模块实现 4 个文件 + 1 个测试文件 → 15 项测试覆盖
```

---

## Phase 7 — 主入口与部署 ✅ 已完成

> **目标**：统一命令行入口，支持长期稳定运行。

### 7.1 主入口 (main.py) ✅

- [x] `python main.py backtest` — 运行回测
- [x] `python main.py live` — 启动实时监控
- [x] `python main.py report` — 生成最新回测报告
- [x] `python main.py download` — 下载/更新数据
- [x] `python main.py optimize` — 参数网格搜索
- [x] `python main.py visualize` — SMC 可视化图表
- [x] `python main.py phase2~6` — 各阶段验证
- [x] `python main.py all` — 全阶段验证
- [x] 每个命令有明确的 help 说明（`--help` / `<command> --help`）
- [x] 12个命令全部集成

### 7.2 README.md ✅

- [x] 项目简介与核心概念（ICT 2022 SMC Model）
- [x] 安装步骤（venv + pip install）
- [x] 快速开始示例（5步上手）
- [x] CLI 命令表格（12个命令，含选项说明）
- [x] 配置说明（settings.py 各参数含义表格）
- [x] 风控体系图解（4级防护）
- [x] 完整项目结构树
- [x] 技术栈表格
- [x] 免责声明

### 🔍 Phase 7 验证清单

```
[x] 所有 12 个 CLI 命令可正常执行
[x] python main.py --help 输出完整帮助
[x] python main.py <cmd> --help 输出命令详细帮助（live/backtest/download 等）
[x] python main.py report 正确引导未回测用户
[x] README.md 完整（7,333 字符，涵盖所有关键章节）
[x] 所有 30+ 模块跨文件导入无错误
[x] requirements.txt 包含全部必要依赖（12个包）
```

---

## 总体验证路线

```
Phase 1 ──✅──► Phase 2 ──✅──► Phase 3 ──✅──► Phase 4 ──✅──► Phase 5 ──✅──► Phase 6 ──✅──► Phase 7 ──✅──► 🎉 完成
```

- **每个 Phase 的验证清单必须全部勾选**，才能进入下一阶段。
- 若验证失败，在该 Phase 内修复并重新验证，不跨阶段排查。
- 建议每完成一个 Phase 做一次 Git 提交，方便回滚。

---

**创建日期**：2026-06-25  
**最后更新**：2026-06-25  
**当前进度**：🎉 全部 7 个 Phase 已完成！
