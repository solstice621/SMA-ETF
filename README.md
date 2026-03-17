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
- **多种仓位管理**：二元切换 / 阶梯式 / 线性渐进，支持 DOWNGRADE_TO_1X 降档
- **回测引擎**：逐日主循环，shift(1) 前视偏差防护，DCA 过渡状态机（immediate/6mo/12mo）
- **完整绩效分析**：CAGR / MaxDD / Sharpe / Sortino / Calmar / Omega / Alpha / Beta / VaR / CVaR
- **回撤分析**：Top-N 回撤事件、水下图、滚动最大回撤
- **危机分析**：4 个预定义危机窗口（互联网泡沫 / 金融危机 / COVID / 通胀熊市）
- **报告输出**：Rich 终端表格 + Plotly 交互图表 + 自包含 HTML 报告

## 快速开始

```bash
# 克隆并安装
git clone <repo-url> && cd smaetf
pip install -e ".[dev]"

# 运行全部测试，确认安装正确
python3 -m pytest tests/ -m "unit or integration or property or extreme" -v
```

## 使用方法

> CLI 入口将在 Phase 6 实现。当前通过 Python API 使用。

### 1. 读取预置数据

项目内置 1993~2026 年的完整价格数据（合成 + 真实合并），位于 `data/full/`：

```python
import pandas as pd

# 读取 SPY 完整价格序列 (1993-01-05 ~ 2026-03-16)
spy = pd.read_parquet("data/full/SPY.parquet")
print(spy.head())
#                 price    return source_type
# 1993-01-05  99.778710 -0.002213   synthetic
# 1993-01-06  99.820995  0.000424   synthetic
# ...

# 可用资产: SPY, SSO, UPRO, QQQ, QLD, TQQQ
tqqq = pd.read_parquet("data/full/TQQQ.parquet")
```

### 2. 计算均线

```python
from smaetf.config import MAConfig
from smaetf.signals.ma import compute_ma

spy = pd.read_parquet("data/full/SPY.parquet")
prices = spy["price"]

# SMA 200
sma200 = compute_ma(prices, MAConfig(method="sma", window=200))

# EMA 200
ema200 = compute_ma(prices, MAConfig(method="ema", window=200))

# WMA 50 (线性加权)
wma50 = compute_ma(prices, MAConfig(method="wma", window=50))
```

### 3. 生成交易信号

```python
from smaetf.config import MAConfig, SignalConfig, SignalContext
from smaetf.signals import BareMASignal, BufferedMASignal

spy = pd.read_parquet("data/full/SPY.parquet")
market_data = pd.DataFrame({"SPY": spy["price"]})

ctx = SignalContext(
    signal_source="SPY",
    risk_on_asset="TQQQ",
    strategy_name="demo",
)

# 裸均线信号: 价格 > MA → RISK_ON, 否则 → RISK_OFF
bare = BareMASignal(SignalConfig(
    ma=MAConfig(method="sma", window=200),
    method="bare",
))
bare_signals = bare.generate(market_data, ctx)

# 缓冲带信号: +4% 买入 / -3% 卖出, 中间保持 (减少 whipsaw)
buffered = BufferedMASignal(SignalConfig(
    ma=MAConfig(method="sma", window=200),
    method="buffered",
    buy_buffer_pct=0.04,
    sell_buffer_pct=0.03,
))
buffered_signals = buffered.generate(market_data, ctx)

# 查看信号切换
print(buffered_signals.value_counts())
# risk_on     6082
# risk_off    2274
```

### 4. 组合多个信号

```python
from smaetf.signals import CompositeSignal

# 多信号取最保守: RISK_OFF > DOWNGRADE_TO_1X > RISK_ON
composite = CompositeSignal([bare, buffered])
combined = composite.generate(market_data, ctx)
```

### 5. 查看信号时间线

```python
from smaetf.config import Regime

signals = buffered_signals.loc["1995":"2025"]
transitions = signals[signals != signals.shift(1)].iloc[1:]

for date, regime in transitions.items():
    action = "买入" if regime == Regime.RISK_ON else "卖出"
    print(f"{date.strftime('%Y-%m-%d')}  {action}")

# 1995-10-16  买入
# 1998-08-31  卖出
# 1998-11-02  买入
# ...
# 2023-02-01  买入
# 2025-03-13  卖出
```

### 6. 下载最新数据

```python
from smaetf.data.downloader import download_prices

# 从 yfinance 下载 (自动 Parquet 缓存, 24h TTL)
spy_latest = download_prices("SPY", start="2020-01-01")
print(spy_latest.tail())
```

### 7. 合成杠杆 ETF 数据

```python
from smaetf.data.synthetic import compute_synthetic_returns, returns_to_prices

# 用标普指数日收益率合成 3x 杠杆 ETF
spy = pd.read_parquet("data/full/SPY.parquet")
synthetic_ret = compute_synthetic_returns(
    underlying_returns=spy["return"],
    leverage=3.0,
    expense_ratio=0.0091,       # UPRO 管理费
    financing_spread=0.012,     # UPRO 融资利差
)
synthetic_prices = returns_to_prices(synthetic_ret, initial_price=100.0)
```

### 8. 查询 ETF 元数据

```python
from smaetf.data.registry import ASSET_REGISTRY, get_asset, get_primary_benchmark

meta = get_asset("TQQQ")
print(f"{meta.ticker}: {meta.leverage}x {meta.underlying}, 费率 {meta.expense_ratio}")
# TQQQ: 3.0x ^NDX, 费率 0.0097

# 查询同族 1x 基准
benchmark = get_primary_benchmark("TQQQ")  # → "QQQ"
```

### 9. 运行回测

```python
from datetime import date
from smaetf.config import *
from smaetf.engine import run_backtest

# 构造市场数据 (各资产价格列)
spy = pd.read_parquet("data/full/SPY.parquet")
tqqq = pd.read_parquet("data/full/TQQQ.parquet")
qqq = pd.read_parquet("data/full/QQQ.parquet")

market_data = pd.DataFrame({
    "SPY": spy["price"],
    "TQQQ": tqqq["price"],
    "QQQ": qqq["price"],
}).dropna()

# 定义策略
strategy = StrategyConfig(
    name="TQQQ/QQQ Buffered Binary",
    signal=SignalConfig(
        ma=MAConfig(method="sma", window=200),
        method="buffered",
        buy_buffer_pct=0.04,
        sell_buffer_pct=0.03,
    ),
    position=PositionConfig(method="binary"),
    risk_on_asset="TQQQ",
    risk_off=RiskOffConfig(asset="QQQ", transition="immediate"),
    start_date=date(1995, 1, 3),
    initial_capital=10_000.0,
)

result = run_backtest(strategy, BacktestConfig(), market_data)
print(f"终值: ${result.nav.iloc[-1]:,.0f}")
print(f"交易次数: {len(result.trades)}")
```

### 10. 计算绩效指标

```python
from smaetf.analytics import compute_metrics

spy_returns = market_data["SPY"].pct_change().fillna(0.0)
qqq_returns = market_data["QQQ"].pct_change().fillna(0.0)

metrics = compute_metrics(
    result,
    benchmark_returns=qqq_returns,  # Alpha/IR 基准
    spy_returns=spy_returns,         # Beta 基准
    risk_free_rate=0.04,             # 无风险利率
)
print(f"CAGR: {metrics['cagr']:.2%}")
print(f"MaxDD: {metrics['max_drawdown']:.2%}")
print(f"Sharpe: {metrics['sharpe_ratio']:.2f}")
```

### 11. 回撤分析

```python
from smaetf.analytics import compute_drawdown_series, find_drawdown_events

dd = compute_drawdown_series(result.nav)
events = find_drawdown_events(result.nav, threshold=-0.10)
for e in events[:5]:
    print(f"{e.peak_date} → {e.trough_date}: {e.depth:.1%} (水下 {e.underwater_days} 天)")
```

### 12. 终端报告 + HTML 报告

```python
from smaetf.reporting import print_strategy_summary, generate_html_report

# Rich 终端表格
print_strategy_summary(metrics, strategy.name)

# 自包含 HTML 报告
generate_html_report([result], [metrics], "report.html")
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
  engine/
    portfolio.py         — BacktestResult / Trade dataclass
    backtest.py          — 回测主循环 run_backtest()
    transition.py        — 过渡引擎 (即时切换 / DCA 状态机)
  analytics/
    metrics.py           — 核心绩效指标 compute_metrics()
    drawdown.py          — 回撤深度分析 (DrawdownEvent / Top-N / 滚动 MaxDD)
    rolling.py           — 滚动窗口分析 (CAGR / Sharpe / Beta / 相关性)
    crisis.py            — 危机分析 (4 个预定义窗口)
    comparison.py        — 多策略对比表
  reporting/
    terminal.py          — Rich 终端表格
    charts.py            — Plotly 交互图表
    html_report.py       — 自包含 HTML 报告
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
| 3 | 仓位管理 (binary / tiered / linear) | ✅ 完成 |
| 4 | 回测引擎 (主循环 / DCA 状态机) | ✅ 完成 |
| 5 | 分析与报告 (指标 / 回撤 / 滚动 / 危机 / 图表) | ✅ 完成 |
| 6 | 集成 (CLI / YAML 配置 / Golden File) | 待开发 |
| 7 | 高级信号 (VIX 熔断 / MACD 确认 / 泡沫偏离保镖) | 待开发 |

当前共 263 个测试通过（239 unit + 11 integration + 6 property + 7 extreme）。详见 [PROGRESS.md](PROGRESS.md)。

## 技术栈

Python >=3.11 | pandas | numpy | yfinance | plotly | rich | typer | PyYAML

## 文档

- [需求文档](docs/需求.md) — 策略需求与回测框架规格
- [开发文档](docs/开发文档.md) — 技术架构、7 阶段 34 步实现计划
- [进度跟踪](PROGRESS.md) — 各步骤完成状态
- [问题记录](ISSUES.md) — 实现过程中的技术决策
