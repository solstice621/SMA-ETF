# 实现进度跟踪

> 与 `docs/开发文档.md` §10 实现顺序对齐。每完成一步标记 ✅，进行中标记 🔄，未开始为空。

---

## Phase 1: 基础设施

| 步骤 | 内容 | 状态 | 备注 |
|------|------|------|------|
| 1 | `pyproject.toml` — 依赖声明 | ✅ | hatchling 构建，含 pytest markers |
| 2 | `config.py` — 全部 dataclass（BacktestConfig, MAConfig, SignalConfig, PositionConfig, PositionTier, PositionInput, Regime 枚举, RiskOffConfig, StrategyConfig, SignalContext） | ✅ | 含校验逻辑，29 个单元测试通过 |
| 3 | `data/registry.py` — 1x/2x/3x 全系列 ETF 元数据（含 financing_spread, total_return_index, fallback_dividend_yield） | ✅ | AssetMeta dataclass，13 个单元测试通过 |
| 4 | `data/downloader.py` + `data/cache.py` — 数据下载与 Parquet 缓存 | ✅ | 含版本化 cache key (D1_S1_TR1)，24h TTL |
| 5 | `data/synthetic.py` — LETF 合成重建（含融资成本建模、总回报口径处理） | ✅ | 三级口径处理，合成/真实合并，验证工具 |
| 6 | `test_synthetic.py` — 合成 vs 真实数据验证 | ✅ | 22 个单元测试通过（含波动率损耗特性测试） |
| 6.1 | **集成验证**：下载全系列指数+ETF，合成 1993~2026-03-16 完整序列，Parquet 读写正常，合成 vs 真实验证（相关系数 >0.995） | ✅ | 数据已持久化到 `data/raw/` + `data/full/`，详见 ISSUES.md #001 |

## Phase 2: 均线与信号

| 步骤 | 内容 | 状态 | 备注 |
|------|------|------|------|
| 7 | `signals/ma.py` — SMA/EMA/WMA 统一计算 + `test_ma.py` | ✅ | 17 个单元测试通过，与 pandas 内置函数交叉验证 |
| 8 | `signals/base.py` — SignalGenerator Protocol | ✅ | runtime_checkable Protocol |
| 9 | `signals/sma_bare.py` — 裸均线信号 | ✅ | 支持 SMA/EMA/WMA，预热期输出 RISK_OFF |
| 10 | `signals/sma_buffered.py` — 非对称缓冲带信号 | ✅ | 状态机实现，支持非对称 buy/sell buffer |
| 11 | `signals/composite.py` — 信号组合器 | ✅ | 多信号取最保守 Regime |
| 12 | `test_signals.py` | ✅ | 27 个单元测试通过（Protocol验证+BareMA+BufferedMA+Composite） |
| 12.1 | **集成验证**：用真实数据跑 SMA 信号，确认 1995-2025 产生约 7 次买卖循环 | ✅ | 4 个集成测试通过；实际 13 次买入循环（含 whipsaw），裸均线切换多于缓冲带 |

## Phase 3: 仓位管理

| 步骤 | 内容 | 状态 | 备注 |
|------|------|------|------|
| 13 | `positioning/base.py` — Allocator Protocol + PositionInput | ✅ | runtime_checkable Protocol |
| 14 | `positioning/binary.py` — 二元切换（多资产权重） | ✅ | 支持 RISK_ON/DOWNGRADE_TO_1X/RISK_OFF 三态 |
| 15 | `positioning/tiered.py` — 阶梯式（多资产权重） | ✅ | 离散阶梯状，RISK_OFF/DOWNGRADE 覆盖偏离度 |
| 16 | `positioning/linear.py` — 线性渐进（多资产权重） | ✅ | clamp 线性插值，RISK_OFF/DOWNGRADE 覆盖 |
| 17 | `positioning/factory.py` — 工厂函数 | ✅ | 自动从 registry 解析 primary_1x |
| 18 | `test_positioning.py` | ✅ | 33 个单元测试通过（Protocol+Binary+Tiered+Linear+Factory） |
| 18.1 | **集成验证**：信号 → Allocator → 权重 dict，端到端数据流通畅 | ✅ | 2 个集成测试通过；Binary + Tiered 均验证真实 SPY 数据流 |

## Phase 4: 回测引擎

| 步骤 | 内容 | 状态 | 备注 |
|------|------|------|------|
| 19 | `engine/portfolio.py` — BacktestResult / Trade dataclass | ✅ | Trade(买卖循环) + BacktestResult(完整输出容器) |
| 20 | `engine/backtest.py` — 回测主循环 | ✅ | run_backtest() + create_signal() 工厂，含 shift(1) 前视偏差防护 |
| 21 | `engine/transition.py` — 即时切换 / DCA 状态机 | ✅ | TransitionEngine 支持 immediate/dca_6mo/dca_12mo，含中途反转 |
| 22 | `test_engine.py` | ✅ | 26 个单元测试通过（dataclass+Transition+Signal工厂+回测主循环） |
| 22.1 | **集成验证**：单策略完整回测跑通，输出 BacktestResult，净值曲线合理 | ✅ | 2 个集成测试（真实数据需 data/full/ + 合成 V 型走势）；`@pytest.mark.integration` |
| 22.2 | **属性测试**：权重和为1、净值非负、无前视偏差等系统不变量 | ✅ | 6 个属性测试通过；`@pytest.mark.property` |
| 22.3 | **极端输入测试**：横盘/暴跌/极短数据/每日反转等边界场景 | ✅ | 7 个极端测试通过（含 DCA 过渡）；`@pytest.mark.extreme` |

## Phase 5: 分析与报告

| 步骤 | 内容 | 状态 | 备注 |
|------|------|------|------|
| 23 | `analytics/metrics.py` — 全套绩效指标 + `test_metrics.py` | ✅ | 32 个单元测试通过（收益/风险/风险调整/交易统计/基准比较） |
| 24 | `analytics/drawdown.py` — 回撤深度分析 | ✅ | 11 个单元测试通过（DrawdownEvent/回撤序列/Top-N/滚动MaxDD） |
| 25 | `analytics/rolling.py` — 滚动窗口分析 | ✅ | 8 个单元测试通过（滚动CAGR/Sharpe/MaxDD/Beta/Correlation） |
| 26 | `analytics/crisis.py` + `analytics/comparison.py` | ✅ | 11 个单元测试通过（4预定义危机窗口/对比表/DataFrame构建） |
| 27 | `reporting/terminal.py` — Rich 终端输出 | ✅ | 5 个单元测试通过（策略摘要/对比表/危机表/回撤表不崩溃） |
| 28 | `reporting/charts.py` + `reporting/html_report.py` | ✅ | 5 个单元测试通过（Plotly Figure生成/HTML文件写出） |
| 28.1 | **集成验证**：回测结果 → 全套指标 → 终端输出，数值与手算一致 | ✅ | 3 个集成测试通过（手算验证+终端输出+端到端全流程）；`@pytest.mark.integration` |

## Phase 6: 集成

| 步骤 | 内容 | 状态 | 备注 |
|------|------|------|------|
| 29 | `cli.py` — CLI 入口（typer）+ `__main__.py` | ✅ | YAML 解析 + 数据加载 + 回测编排 + 终端/HTML 输出 |
| 30 | `configs/default.yaml` — 完整策略组合配置 | ✅ | 5 个策略: binary/tiered/linear × buffered/bare × immediate/dca |
| 31 | 端到端测试 | ✅ | 9 个集成测试通过 (YAML解析6 + E2E回测3); `@pytest.mark.integration` |
| 31.1 | **建立 Golden File 基线**：固定数据+配置+预期输出，存入 `tests/golden/` | ✅ | 3 个 golden 测试通过 (binary/tiered/linear); `@pytest.mark.golden` |

## Phase 6.5: 详尽分析报告

| 步骤 | 内容 | 状态 | 备注 |
|------|------|------|------|
| 32 | `reporting/static_charts.py` — matplotlib 静态 PNG 图片 (9 函数) | ✅ | 12 个单元测试通过 |
| 33 | `reporting/json_report.py` — JSON 结构化导出 | ✅ | 6 个单元测试通过 |
| 34 | `reporting/markdown_report.py` — Markdown 摘要（含自动发现） | ✅ | 5 个单元测试通过 |
| 35 | `reporting/html_report.py` 增强 + `reporting/charts.py` 新增 Plotly 图表 | ✅ | generate_full_html_report() + 5 个新 Plotly 函数 |
| 36 | `reporting/report_engine.py` — 报告编排层 | ✅ | 一站式生成 HTML/JSON/MD/PNG |
| 37 | `cli.py` — 新增 `--output-dir` 参数 | ✅ | 向后兼容：无 --output-dir 时走旧流程 |
| 38 | 测试 | ✅ | 28 个新测试 (23 unit + 5 integration) |

## Phase 7: 高级信号

| 步骤 | 内容 | 状态 | 备注 |
|------|------|------|------|
| 32 | `signals/vix_killswitch.py` — VIX RSI 熔断 | | |
| 33 | `signals/macd_confirm.py` — 周线 MACD 确认 | | |
| 34 | `signals/bodyguard.py` — 泡沫偏离保镖 | ✅ | 10 个单元测试通过；支持自定义 bodyguard_source；Golden 回归通过 |
| 34.1 | **回归验证**：每新增信号后跑 Golden File 回归测试 | ✅ | 3 个 golden 测试不受影响（bodyguard 为新增信号类型） |

---

## 实验记录

> 参数调优实验归档于 `docs/实验记录.md`。每次实验完成后在此更新索引。

| 编号 | 日期 | 主题 | 结论 |
|------|------|------|------|
| 001 | 2026-03-17 | 缓冲带宽度：+4%/-3% vs 5%/5% | 保留 +4%/-3% 为默认；QQQ 信号源场景可考虑加宽 |
