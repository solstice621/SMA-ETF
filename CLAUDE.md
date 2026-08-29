# CLAUDE.md

本文件为 Claude Code (claude.ai/code) 在本仓库中工作时提供指引。

## 项目概述

这是一个**SMA + 杠杆 ETF 轮动策略**的量化金融研究与回测项目。核心思路：以 SPY 的 200 日简单移动平均线（200 SMA）作为二元宏观状态过滤器，在杠杆 ETF 仓位（Risk-on）与防御性仓位（Risk-off）之间切换，防止长期熊市中波动率损耗摧毁杠杆复利。

## 领域背景

### 核心策略参数
- **信号源**：SPY 的 200 SMA（跨资产信号——永远不要用杠杆 ETF 自身价格作为信号源）
- **缓冲带进出场**：SPY 收盘价 > 200 SMA + 4% 时买入；SPY 收盘价 < 200 SMA - 3% 时卖出
- **Risk-on 资产**：TQQQ（3x QQQ）、QLD（2x QQQ）、UPRO（3x SPY）、SSO（2x SPY）
- **Risk-off 资产**：cash（0% 年化，回测表明 binary 策略下 cash 全面优于 1x 标的）；2010 后 1x 反超 cash，取决于对未来市场的假设
- **保镖信号**：参考资产（自动推导为 risk_on_asset 的 1x 底层）偏离自身 200 SMA 超过 35% → 降至 1x；超过 45% → 全部清仓为现金（推荐 bg 35/45 为默认低换手配置；bg 30/40 为保守选择；bg 20/35 为最强风控）

### 关键概念
- **波动率损耗（Volatility Drag）**：日度重置的杠杆 ETF 在震荡市中因复利数学而持续损耗价值（方差随杠杆倍数呈二次方放大）
- **状态过滤（Regime Filtering）**：200 SMA 将市场划分为扩张期（Risk-on）和收缩期（Risk-off）
- **2x vs 3x 取舍**：2x 杠杆（SSO/QLD）风险调整后收益更优；3x（TQQQ/UPRO）理论 CAGR 最高但对择时精度要求更苛刻

### 系统必须应对的危机类型
1. **2000 型（长期阴跌熊市）**：高波动长周期下跌——200 SMA 表现最佳
2. **2008 型（系统性崩盘）**：深度有序下跌——200 SMA 表现良好
3. **2020 型（V 型闪崩反转）**：急跌后极速反弹——200 SMA 的弱点（反复横跳）
4. **2022 型（通胀熊市）**：股债正相关——暴露债券对冲策略（HFEA）的缺陷

### 回测需求（来自 docs/需求.md）
系统需从四个维度进行评估：
1. **危机类型适配**：不同杠杆倍数在各类危机中的生存表现
2. **Risk-off 设计**：现金 vs SGOV vs 1x 底层标的；立即切换 vs DCA 过渡
3. **信号增强**：裸 200 SMA、带 +4/-3 缓冲、+VIX 熔断、+周线 MACD、+泡沫偏离保护
4. **杠杆档位对比**：2x vs 3x 在不同危机中的收益/回撤/恢复期对比

## 项目结构

```
pyproject.toml                   — 项目配置与依赖声明 (hatchling, src layout)
PROGRESS.md                      — 实现进度跟踪（与开发文档 §10 的 7 阶段 41 步对齐）
ISSUES.md                        — 实现过程中的问题与决策记录
docs/
  需求.md                        — 策略需求与回测框架规格说明
  趋势策略与杠杆ETF收益研究.md     — SMA + 杠杆 ETF 策略完整研究报告
  开发文档.md                     — 技术架构、实现计划与配置规范（实现时的主要参考）
  实验记录.md                     — 参数调优实验数据归档（缓冲带/信号/仓位等对比）
data/
  raw/                           — 原始下载数据 (指数 + ETF 的 Parquet 文件)
  full/                          — 合成+真实合并后的完整序列 (1993-01-05 ~ 2026-08-27, 回测直接读取)
configs/
  default.yaml                   — 推荐策略组合配置 (策略 A/B/C, 基于实验 001-011 结论)
  bodyguard_example.yaml         — 保镖信号示例配置 (2 策略, Phase 7)
  leverage_compare.yaml          — 杠杆倍数对比配置 (4%/4% 对称缓冲带)
  exp*.yaml                      — 实验用临时配置 (exp004~exp006, 未纳入版本控制)
scripts/
  exp007_buffers.py              — 实验 007: 缓冲带 16 组合全排列脚本
  exp008_sma_window.py           — 实验 008: SMA 窗口期对比脚本
  exp009_bodyguard.py            — 实验 009: Bodyguard 阈值对比脚本
  exp010_dca.py                  — 实验 010: DCA 过渡机制对比脚本
  exp011_cost.py                 — 实验 011: 佣金滑点敏感度脚本
  portfolio_mix.py               — 投资组合混合分析脚本
src/smaetf/
  __init__.py
  __main__.py                    — python -m smaetf 入口
  cli.py                         — CLI 主逻辑 (YAML 解析 + 回测编排 + 报告输出; 选项: -o/--output, --output-dir, --terminal/--no-terminal, --data-dir, -v/--verbose, --allow-synthetic; --output-dir 自动追加时间戳子目录)
  config.py                      — 核心 dataclass 定义 (Regime, BacktestConfig, StrategyConfig 等)
  data/
    registry.py                  — ETF 元数据注册表 (1x/2x/3x 全系列)
    downloader.py                — yfinance 下载封装（时区规范化；Adj Close 缺失回退 Close）
    cache.py                     — Parquet 本地缓存
    synthetic.py                 — 合成 LETF 价格重建
    pipeline.py                  — 数据集更新管线（python -m smaetf update-data）
    __main__.py                  — python -m smaetf.data 入口
  signals/
    __init__.py                  — 模块导出 (SignalGenerator, BareMASignal, BufferedMASignal, BodyguardSignal, CompositeSignal)
    base.py                      — SignalGenerator Protocol (runtime_checkable)
    ma.py                        — 均线计算: SMA / EMA / WMA 统一接口 compute_ma()
    sma_bare.py                  — 裸均线信号 (价格 > MA → RISK_ON)
    sma_buffered.py              — 非对称缓冲带信号 (状态机，滞后性减少 whipsaw)
    bodyguard.py                 — 保镖信号 (参考资产偏离 MA 过高时自动降级, Phase 7)
    composite.py                 — 信号组合器 (多信号取最保守 Regime)
  positioning/                   — 仓位管理模块 (Phase 3, 已完成)
    base.py                      — Allocator Protocol (runtime_checkable)
    binary.py                    — 二元切换 Allocator (RISK_ON/DOWNGRADE/RISK_OFF)
    tiered.py                    — 阶梯式 Allocator (离散偏离度档位)
    linear.py                    — 线性渐进 Allocator (clamp 插值)
    factory.py                   — 工厂函数 create_allocator()
  engine/                        — 回测引擎 (Phase 4, 已完成)
    portfolio.py                 — BacktestResult / Trade dataclass
    backtest.py                  — 回测主循环 run_backtest() + 信号工厂 create_signal()
    transition.py                — 过渡引擎 TransitionEngine (immediate/dca_6mo/dca_12mo)
  analytics/                     — 分析模块 (Phase 5, 已完成)
    metrics.py                   — 核心绩效指标 compute_metrics() (CAGR/Sharpe/Sortino/Calmar/Omega 等)
    drawdown.py                  — 回撤深度分析 (DrawdownEvent/Top-N/滚动MaxDD)
    rolling.py                   — 滚动窗口分析 (滚动CAGR/Sharpe/MaxDD/Beta/Correlation)
    crisis.py                    — 危机分析 (4个预定义窗口 + 自定义窗口)
    comparison.py                — 多策略对比表构建
  reporting/                     — 报告输出 (Phase 5 + Phase 6.5 增强)
    terminal.py                  — Rich 终端表格 (策略摘要/对比/危机/回撤)
    charts.py                    — Plotly 图表 (净值曲线/水下图/滚动指标/年度回报/信号时间线/Regime分布/危机对比/回撤散点)
    html_report.py               — 自包含 HTML 报告 (简单版 + 增强版 generate_full_html_report)
    static_charts.py             — matplotlib 静态 PNG 图片 (9 种图表)
    json_report.py               — 全量 JSON 结构化导出
    markdown_report.py           — Markdown 纯文本摘要 (含自动发现)
    report_engine.py             — 报告编排引擎 (一站式生成 HTML/JSON/MD/PNG)
tests/
  test_config.py                 — 配置 dataclass 单元测试 (29 tests)
  test_registry.py               — ETF 注册表单元测试 (13 tests)
  test_synthetic.py              — 合成 LETF 数学验证 (22 tests)
  test_ma.py                     — SMA/EMA/WMA 均线计算验证 (17 tests)
  test_signals.py                — 信号模块测试: 裸均线 + 缓冲带 + 保镖 + 组合器 + 集成验证 (37 unit + 4 integration)
  test_positioning.py             — 仓位管理模块测试 (33 unit + 2 integration)
  test_engine.py                  — 回测引擎测试 (26 unit + 2 integration + 6 property + 7 extreme)
  test_metrics.py                 — 绩效指标测试 (32 unit)
  test_drawdown.py                — 回撤分析测试 (11 unit)
  test_rolling.py                 — 滚动分析测试 (8 unit)
  test_crisis_comparison.py       — 危机分析+对比表测试 (11 unit)
  test_terminal.py                — 终端输出测试 (5 unit)
  test_charts_report.py           — 图表+HTML报告测试 (5 unit)
  test_static_charts.py           — 静态 PNG 图片测试 (12 unit)
  test_json_report.py             — JSON 报告测试 (6 unit)
  test_markdown_report.py         — Markdown 摘要测试 (5 unit)
  test_analytics_integration.py   — Phase 5 集成测试 (3 integration)
  test_e2e.py                     — Phase 6 端到端集成测试 (9 integration)
  test_report_integration.py      — Phase 6.5 报告集成测试 (5 integration)
  test_pipeline.py               — 数据更新管线单元测试
  test_golden.py                  — Golden File 回归测试 (3 golden)
  golden/                         — Golden File 基线数据 (binary/tiered/linear.json)
```

Phase 1（基础设施）、Phase 2（均线与信号）、Phase 3（仓位管理）、Phase 4（回测引擎）、Phase 5（分析与报告）、Phase 6（集成）和 Phase 6.5（详尽分析报告）已完成，Phase 7（高级信号）进行中。当前测试 324 项（283 unit + 25 integration + 6 property + 7 extreme + 3 golden）。开发文档（`docs/开发文档.md`）包含完整的核心架构设计、分析模块规格、YAML 配置示例、7 阶段 41 步实现顺序及验证方式，编码时应以此为蓝图。实现进度见 `PROGRESS.md`，问题记录见 `ISSUES.md`。

数据更新：`python3 -m smaetf update-data`（或 `python3 -m smaetf.data.pipeline`）。当前 `data/full/` 覆盖 1993-01-05 ~ 2026-08-27。

## 开发指引

- 文档使用中文；代码注释用中文，变量名使用英文
- 金融数据源：优先考虑 Yahoo Finance（yfinance）、FRED 或 Alpha Vantage
- 回测需要至少追溯到 1995 年的日线数据（理想情况下 SPY 等价数据追溯到 1928 年）
- TQQQ/QLD/SSO/UPRO 在发行日之前无真实数据——需使用底层指数日收益率通过杠杆乘数公式进行合成重建
- 输出指标应包含：CAGR、最大回撤、Sharpe 比率、Sortino 比率、Calmar 比率、交易次数、税负损耗估算

## 测试策略

采用分层测试体系，通过 pytest marker 控制运行范围（详见 `docs/开发文档.md` §11）：

- **单元测试**（`@pytest.mark.unit`）：每个步骤完成后立即运行，验证模块自身正确性
- **集成验证**（`@pytest.mark.integration`）：每个 Phase 结束后运行，确保上下游模块串通
- **属性测试**（`@pytest.mark.property`）：Phase 4 后加入，验证系统不变量（权重和为1、净值非负、无前视偏差等）
- **极端输入测试**（`@pytest.mark.extreme`）：Phase 4 后加入，覆盖横盘/暴跌/极短数据等边界场景
- **Golden File 回归**（`@pytest.mark.golden`）：Phase 6 建立基线，Phase 7 每新增信号必须跑回归

**开发节奏**：完成一个步骤 → 跑 `pytest -m unit`；完成一个 Phase → 跑 `pytest -m "unit or integration"`

## 实验流程

当用户要求调参对比或跑实验时，按以下流程操作，并将结果归档到 `docs/实验记录.md`：

1. **修改配置**：在 `configs/default.yaml`（或临时 YAML）中调整目标参数
2. **跑回测**：`python3 -m smaetf <config>.yaml --allow-synthetic`，记录终端输出的关键指标
3. **恢复配置**：如果修改了 `default.yaml`，跑完后必须还原到原始值
4. **归档到 `docs/实验记录.md`**：按模板追加新实验条目，包含：
   - 实验编号（递增）、日期、目的、变量、控制条件
   - 完整结果表（所有策略 × 所有参数组 × 核心指标：CAGR / 总回报 / MaxDD / Sharpe / Sortino / Calmar / 交易次数 / 胜率）
   - 如有必要，附危机期对比表
   - 观察（逐策略差异分析）和结论（推荐 / 不推荐及原因）
5. **如果实验结论改变了默认参数**：同步更新 `configs/default.yaml` 和本文件中的「核心策略参数」描述
