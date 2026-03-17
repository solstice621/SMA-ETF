# SMA + 杠杆 ETF 轮动策略回测框架

以 SPY 200 日移动平均线作为宏观状态过滤器，在杠杆 ETF（Risk-on）与防御性资产（Risk-off）之间轮动，防止长期熊市中波动率损耗摧毁杠杆复利。

## 核心思路

```
SPY 收盘价 > 200 SMA × 1.04  →  买入杠杆 ETF（如 TQQQ / UPRO）
SPY 收盘价 < 200 SMA × 0.97  →  切换至防御资产（如 QQQ / SPY / SGOV）
中间地带                       →  维持当前仓位（减少 whipsaw）
```

## 功能特性

- **多均线算法**：SMA / EMA / WMA 可配置切换
- **非对称缓冲带**：买入阈值 +4%、卖出阈值 -3%，状态机实现减少反复交易
- **信号组合器**：多信号取最保守 Regime（RISK_OFF > DOWNGRADE_TO_1X > RISK_ON）
- **合成 LETF 数据**：基于底层指数日收益率重建 1993 年起的杠杆 ETF 价格（含融资成本建模）
- **全系列资产**：SPY/SSO/UPRO（标普系列）+ QQQ/QLD/TQQQ（纳指系列）

## 快速开始

```bash
# 安装
pip install -e ".[dev]"

# 运行单元测试
python3 -m pytest tests/ -m unit -v

# 运行集成测试
python3 -m pytest tests/ -m integration -v

# 运行全部测试
python3 -m pytest tests/ -m "unit or integration" -v
```

## 项目结构

```
src/smaetf/
  config.py              — 核心 dataclass (Regime, BacktestConfig, StrategyConfig 等)
  data/
    registry.py          — ETF 元数据注册表 (1x/2x/3x 全系列)
    downloader.py        — yfinance 下载封装
    cache.py             — Parquet 本地缓存
    synthetic.py         — 合成 LETF 价格重建
  signals/
    base.py              — SignalGenerator Protocol
    ma.py                — SMA / EMA / WMA 统一计算
    sma_bare.py          — 裸均线信号
    sma_buffered.py      — 非对称缓冲带信号
    composite.py         — 多信号组合器
  positioning/           — 仓位管理 (binary / tiered / linear)
  engine/                — 回测引擎
  analytics/             — 绩效分析
  reporting/             — 报告输出 (Rich 终端 + Plotly HTML)
data/
  raw/                   — 原始下载数据 (Parquet)
  full/                  — 合成+真实合并的完整序列 (1993~2026)
docs/
  需求.md               — 策略需求与回测框架规格
  开发文档.md            — 技术架构与实现计划
```

## 系统数据流

```
SignalGenerator  →  Regime 枚举
Regime + 偏离度  →  Allocator  →  多资产权重 dict
权重 dict        →  Transition  →  实际执行权重 (含 DCA)
执行权重         →  Engine      →  组合收益
组合收益         →  Analytics / Report
```

## 策略评估维度

| 维度 | 对比内容 |
|------|----------|
| 危机类型适配 | 2000 阴跌 / 2008 崩盘 / 2020 V反 / 2022 通胀熊市 |
| Risk-off 设计 | 现金 vs SGOV vs 1x 底层标的；即时切换 vs DCA 过渡 |
| 信号增强 | 裸 SMA / 缓冲带 / VIX 熔断 / 周线 MACD / 泡沫偏离保镖 |
| 杠杆档位 | 2x (SSO/QLD) vs 3x (TQQQ/UPRO) 收益/回撤/恢复期 |

## 输出指标

CAGR、最大回撤、Sharpe / Sortino / Calmar / Omega Ratio、VaR / CVaR、Alpha / Beta / Information Ratio、交易次数、胜率、盈亏比等。

## 实现进度

| Phase | 内容 | 状态 |
|-------|------|------|
| 1 | 基础设施 (配置 / 注册表 / 下载 / 缓存 / 合成) | ✅ 完成 |
| 2 | 均线与信号 (SMA/EMA/WMA / 裸均线 / 缓冲带 / 组合器) | ✅ 完成 |
| 3 | 仓位管理 (binary / tiered / linear) | 待开发 |
| 4 | 回测引擎 (主循环 / DCA 状态机) | 待开发 |
| 5 | 分析与报告 (指标 / 回撤 / 滚动 / 危机 / 图表) | 待开发 |
| 6 | 集成 (CLI / YAML 配置 / Golden File) | 待开发 |
| 7 | 高级信号 (VIX 熔断 / MACD 确认 / 泡沫偏离保镖) | 待开发 |

当前共 112 个测试通过（108 unit + 4 integration）。详见 [PROGRESS.md](PROGRESS.md)。

## 技术栈

Python >=3.11 | pandas | numpy | yfinance | plotly | rich | typer | PyYAML

## 文档

- [需求文档](docs/需求.md) — 策略需求与回测框架规格
- [开发文档](docs/开发文档.md) — 技术架构、7 阶段 34 步实现计划
- [进度跟踪](PROGRESS.md) — 各步骤完成状态
- [问题记录](ISSUES.md) — 实现过程中的技术决策
