# SMA+LETF 回测系统 — AI 使用指南

> 本文档面向 AI 助手，读完后可独立完成「编写配置 → 运行回测 → 解读输出 → 给出策略建议」的完整工作流。

---

## 1. 快速开始

### 前置条件

```bash
# Python 3.11+
python3 --version

# 安装（开发模式）
pip install -e ".[dev]"

# 确认 data/full/ 目录存在且包含 .parquet 文件
ls data/full/*.parquet

# 如需更新到最新交易日
python3 -m smaetf update-data
```

### 一键运行

```bash
python3 -m smaetf configs/default.yaml --output-dir output/
```

### 输出物

运行后在 `output/<timestamp>/` 目录下生成 4 种格式：

| 文件 | 格式 | 用途 |
|------|------|------|
| `report.json` | JSON | 程序化分析首选，20+ 指标全量数据 |
| `summary.md` | Markdown | 快速概览，30 秒出结论 |
| `report.html` | HTML+Plotly | 交互式浏览，可缩放/hover |
| `images/*.png` | PNG | 视觉诊断，11 种图表 |

---

## 2. 核心概念

### 策略逻辑

以 SPY 的 200 日简单移动平均线 (200 SMA) 作为宏观状态过滤器：
- SPY 收盘价 **> 200 SMA + 4%** → 买入杠杆 ETF (Risk-on)
- SPY 收盘价 **< 200 SMA - 3%** → 切换至防御资产 (Risk-off)
- 中间地带 → 保持当前状态（滞后性减少反复横跳）

### Regime 三态

| Regime | 含义 | 触发条件 |
|--------|------|---------|
| `RISK_ON` | 全杠杆持仓 | 信号确认牛市 |
| `DOWNGRADE_TO_1X` | 降至同族 1x（如 TQQQ→QQQ） | bodyguard 偏离度警告 |
| `RISK_OFF` | 完全退出到防御资产 | 信号确认熊市 |

### 三个正交维度

策略由三个独立维度组合而成，可自由搭配：

```
信号方法 (signal.method)    ×    仓位模式 (position.method)    ×    过渡方式 (risk_off.transition)
────────────────────────         ───────────────────────            ────────────────────────────
bare / buffered /                binary / tiered / linear          immediate / dca_6mo / dca_12mo
bodyguard / composite
(vix_killswitch / macd_confirm 待实现)
```

### 可用资产表

| Ticker | 杠杆 | 底层指数 | 族 | 真实数据起始日 | 费率 |
|--------|------|---------|-----|---------------|------|
| SPY | 1x | ^GSPC | sp500 | 1993-01-29 | 0.09% |
| SSO | 2x | ^GSPC | sp500 | 2006-06-21 | 0.89% |
| UPRO | 3x | ^GSPC | sp500 | 2009-06-25 | 0.91% |
| QQQ | 1x | ^NDX | nasdaq100 | 1999-03-10 | 0.20% |
| QLD | 2x | ^NDX | nasdaq100 | 2006-06-21 | 0.95% |
| TQQQ | 3x | ^NDX | nasdaq100 | 2010-02-09 | 0.97% |
| SGOV | 1x | 短期国债 | treasury | 2020-05-26 | 0.12% |

> 真实数据起始日之前的数据为**合成数据**（用底层指数日收益率 × 杠杆倍数重建），结论需谨慎。

### 关键风险

- **波动率损耗 (Volatility Drag)**：日度重置的杠杆 ETF 在震荡市中持续亏损，方差随杠杆倍数呈二次方放大
- **合成数据局限**：合成 LETF 无法完全模拟真实杠杆 ETF 的再平衡机制和隐性成本
- **前视偏差防护**：系统使用 `close_signal_next_bar` 执行时序——当日信号、次日开盘执行

---

## 3. YAML 配置详解

### backtest 全局配置

| 字段 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `calendar` | str | `"XNYS"` | 交易日历 |
| `annual_trading_days` | int | `252` | 年化天数 |
| `price_field` | str | `"Adj Close"` | 价格字段 |
| `trade_timing` | str | `"close_signal_next_bar"` | 信号→执行时序 |
| `commission_bps` | float | `0.0` | 佣金（基点） |
| `slippage_bps` | float | `0.0` | 滑点（基点） |
| `use_total_return` | bool | `true` | 使用总回报指数 |

### signal 配置

| 字段 | 类型 | 默认值 | 适用 method |
|------|------|--------|------------|
| `method` | str | `"buffered"` | — |
| `ma.method` | str | 必填 | 全部（`sma`/`ema`/`wma`） |
| `ma.window` | int | `200` | 全部 |
| `signal_source` | str | `"SPY"` | bare, buffered, macd_confirm |
| `buy_buffer_pct` | float | `0.04` | buffered |
| `sell_buffer_pct` | float | `0.03` | buffered |
| `vix_rsi_period` | int | `14` | vix_killswitch |
| `vix_rsi_threshold` | float | `70.0` | vix_killswitch |
| `macd_fast` | int | `12` | macd_confirm |
| `macd_slow` | int | `26` | macd_confirm |
| `macd_signal` | int | `9` | macd_confirm |
| `macd_timeframe` | str | `"weekly"` | macd_confirm |
| `bodyguard_downgrade_pct` | float | `0.30` | bodyguard（推荐 0.35） |
| `bodyguard_exit_pct` | float | `0.40` | bodyguard（推荐 0.45） |
| `bodyguard_source` | str | null（自动推导） | bodyguard（参考资产，默认为 risk_on 的 1x 底层） |
| `sub_signals` | list | — | composite（子信号配置列表，每个元素为完整 signal 配置） |

### position 配置

**binary（二元切换）**：全仓或空仓，无需额外参数。

**tiered（阶梯式）**：按偏离度档位离散分配。

| 字段 | 类型 | 说明 |
|------|------|------|
| `tiers[].threshold_pct` | float | 偏离 MA 的百分比阈值（必须升序） |
| `tiers[].position_pct` | float | 该档位目标仓位 [0, 1] |

**linear（线性渐进）**：偏离度线性插值。

| 字段 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `linear_floor_pct` | float | `0.0` | 最低仓位 |
| `linear_ceil_pct` | float | `1.0` | 最高仓位 |
| `linear_start_threshold` | float | `-0.03` | 开始加仓的偏离度 |
| `linear_full_threshold` | float | `0.10` | 满仓的偏离度 |

### risk_off 配置

| 字段 | 类型 | 说明 |
|------|------|------|
| `asset` | str | Risk-off 资产：`"cash"` / `"SGOV"` / `"QQQ"` / `"SPY"` 等 |
| `transition` | str | 过渡方式：`"immediate"` / `"dca_6mo"` / `"dca_12mo"` |
| `cash_annual_rate` | float | 现金年化利率（默认 0.0） |

### 策略级配置

| 字段 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `name` | str | 必填 | 策略名称（出现在报告中） |
| `risk_on_asset` | str | 必填 | Risk-on 资产 ticker |
| `start_date` | str | `"1995-01-03"` | 回测起始日（会被真实数据日期覆盖） |
| `end_date` | str | null | 回测结束日（null=最新） |
| `initial_capital` | float | `10000.0` | 初始资金 |

### 自动 start_date 机制

系统会自动将 `start_date` 推迟到 `risk_on_asset` 的**真实数据起始日**。例如 TQQQ 的真实数据从 2010-02-09 开始，即使配置 `start_date: 1995-01-03`，实际回测也从 2010-02-09 起。

### 示例 1: 最简配置

```yaml
backtest: {}
benchmarks: [SPY]
strategies:
  - name: "TQQQ Binary"
    signal:
      ma: { method: sma, window: 200 }
      method: bare
    position:
      method: binary
    risk_on_asset: TQQQ
    risk_off: { asset: QQQ, transition: immediate }
```

### 示例 2: 带缓冲带

```yaml
backtest: {}
benchmarks: [SPY, QQQ]
strategies:
  - name: "TQQQ Buffered"
    signal:
      ma: { method: sma, window: 200 }
      signal_source: SPY
      method: buffered
      buy_buffer_pct: 0.04
      sell_buffer_pct: 0.03
    position:
      method: binary
    risk_on_asset: TQQQ
    risk_off: { asset: QQQ, transition: immediate }
```

### 示例 3: 阶梯仓位 + DCA 过渡

```yaml
backtest: {}
benchmarks: [SPY]
strategies:
  - name: "SSO Tiered DCA"
    signal:
      ma: { method: ema, window: 200 }
      method: buffered
      buy_buffer_pct: 0.04
      sell_buffer_pct: 0.03
    position:
      method: tiered
      tiers:
        - { threshold_pct: -0.08, position_pct: 0.0 }
        - { threshold_pct: -0.03, position_pct: 0.3 }
        - { threshold_pct: 0.0,   position_pct: 0.5 }
        - { threshold_pct: 0.05,  position_pct: 0.8 }
        - { threshold_pct: 0.10,  position_pct: 1.0 }
    risk_on_asset: SSO
    risk_off: { asset: SPY, transition: dca_6mo }
```

### 示例 4: Composite 信号 + Bodyguard（推荐配置）

基于实验 001-011 得出的最优策略：QLD + SPY SMA 200 + 缓冲带 +4/-3 + bodyguard 35/45 + binary + cash。

```yaml
backtest: {}
benchmarks: [SPY, QQQ]
strategies:
  - name: "QLD + bodyguard 35/45"
    signal:
      method: composite
      sub_signals:
        - ma: { method: sma, window: 200 }
          signal_source: SPY
          method: buffered
          buy_buffer_pct: 0.04
          sell_buffer_pct: 0.03
        - ma: { method: sma, window: 200 }
          method: bodyguard
          bodyguard_downgrade_pct: 0.35
          bodyguard_exit_pct: 0.45
    position:
      method: binary
    risk_on_asset: QLD
    risk_off: { asset: cash, transition: immediate, cash_annual_rate: 0.0 }
```

> `composite` 方法将多个子信号组合，每日取最保守的 Regime。上例中 buffered 信号控制 SMA 趋势，bodyguard 信号在泡沫过热时强制降级/退出。

---

## 4. CLI 命令参考

### Flag 表格

| Flag | 缩写 | 默认值 | 说明 |
|------|------|--------|------|
| `config_path` | — | 必填 (位置参数) | YAML 配置文件路径 |
| `--output` | `-o` | `report.html` | 简单 HTML 输出路径 |
| `--output-dir` | — | `None` | 完整报告输出目录（自动追加时间戳子目录） |
| `--data-dir` | — | 自动查找 `data/full/` | Parquet 数据目录 |
| `--verbose` | `-v` | `False` | 启用 DEBUG 日志 |
| `--terminal/--no-terminal` | — | `True` | 是否输出 Rich 终端表格 |
| `--allow-synthetic` | — | `False` | 允许使用合成数据（不自动推迟 start_date） |

### 常用命令

```bash
# 1. 完整报告（推荐）
python3 -m smaetf configs/default.yaml --output-dir output/

# 1b. 更新行情数据（Yahoo Finance → data/raw + data/full）
python3 -m smaetf update-data

# 2. 仅 HTML（快速查看）
python3 -m smaetf configs/default.yaml -o report.html

# 3. 静默运行（只要文件不要终端输出）
python3 -m smaetf configs/default.yaml --output-dir output/ --no-terminal

# 4. 调试模式
python3 -m smaetf configs/default.yaml --output-dir output/ -v
```

---

## 5. 输出文件解读

### report.json（程序化分析首选）

**顶层结构：**

```json
{
  "meta": { "generated_at", "data_range", "config_path", "strategy_count", "backtest_config" },
  "benchmarks": { "SPY": { ... }, "QQQ": { ... } },
  "strategies": { "<策略名>": { ... }, ... },
  "ranking": { "by_cagr": [...], "by_sharpe": [...], "by_max_drawdown": [...] },
  "images": ["01_nav_curves.png", ...]
}
```

**每个策略包含：**

| 键 | 内容 |
|----|------|
| `config_summary` | 信号方法、MA 配置、资产、过渡方式 |
| `metrics` | 20+ 标量指标（见下表） |
| `annual_returns` | `{ "2010": 0.35, "2011": -0.12, ... }` |
| `crisis_analysis` | 4 个预定义危机窗口的回报和最大回撤 |
| `top_drawdowns` | Top-10 回撤事件（峰值日、谷值日、恢复日、深度、天数） |
| `trades` | 完整交易记录（进出日期、持仓天数、盈亏百分比） |
| `regime_distribution` | Risk-on/Risk-off/Downgrade 天数及占比 |

**关键指标速查：**

| 指标 | 键名 | 说明 | 好的范围 |
|------|------|------|---------|
| 年化收益 | `cagr` | 复合年增长率 | > 10% |
| 最大回撤 | `max_drawdown` | 负值，越接近 0 越好 | > -50% |
| 夏普比率 | `sharpe_ratio` | 风险调整后收益 | > 0.5 |
| 索提诺比率 | `sortino_ratio` | 仅考虑下行风险 | > 0.8 |
| 卡尔马比率 | `calmar_ratio` | CAGR/\|MaxDD\| | > 0.3 |
| 欧米伽比率 | `omega_ratio` | 上行/下行之和 | > 1.0 |
| 年化波动率 | `annual_volatility` | 越低越好 | < 30% |
| 总回报 | `total_return` | 区间累计回报 | — |
| Alpha | `alpha` | 相对同族 1x 超额 | > 0 |
| Beta | `beta` | 相对 SPY 敏感度 | 参考值 |
| 信息比率 | `information_ratio` | 超额/跟踪误差 | > 0 |
| VaR 95% | `var_95` | 日度 5% 分位 | > -3% |
| CVaR 95% | `cvar_95` | 尾部平均亏损 | > -5% |
| 总交易数 | `total_trades` | 交易频率 | 越少越好 |
| 胜率 | `win_rate` | 盈利交易占比 | > 50% |
| 盈亏比 | `profit_loss_ratio` | 平均盈/平均亏 | > 2.0 |
| 最大单次盈利 | `max_win` | — | — |
| 最大单次亏损 | `max_loss` | 负值 | > -20% |
| 平均持仓天数 | `avg_holding_days` | — | — |
| 最大回撤持续期 | `max_drawdown_duration` | 交易日 | < 500 |

### summary.md（快速概览）

6 个 section：

1. **运行概况** — 数据范围、策略数、基准列表
2. **基准表现** — SPY/QQQ 的 CAGR、MaxDD、Sharpe
3. **最佳策略（按 Sharpe）** — 自动选出风险调整最优策略
4. **策略排名** — 按 Sharpe 降序的完整排名表
5. **危机表现** — 每个危机窗口中的最佳/最差策略
6. **关键发现** — 自动对比：2x vs 3x、bare vs buffered、immediate vs DCA
7. **风险提示** — MaxDD > -50%、最长水下期、未恢复回撤

### images/*.png（视觉分析）

| 编号 | 文件 | 看什么 | 解读要点 |
|------|------|--------|---------|
| 01 | `01_nav_curves.png` | 所有策略 + 基准的净值曲线 | 曲线斜率=长期收益，分离度=策略差异 |
| 02 | `02_underwater_<策略>.png` | 单策略水下图 | 图形越浅越好，恢复速度是关键 |
| 03 | `03_annual_returns_<策略>.png` | 年度回报柱状图 | 红色柱越少越好，关注连续亏损年 |
| 04 | `04_signal_timeline_<策略>.png` | 信号源价格 + MA + 缓冲带 + Regime | 观察信号切换时机是否合理 |
| 05 | `05_regime_distribution.png` | 各策略 Regime 占比 | Risk-on 占比过高可能意味信号钝化 |
| 06 | `06_rolling_cagr.png` | 滚动 1 年 CAGR | 收益的时间稳定性 |
| 07 | `07_rolling_sharpe.png` | 滚动 1 年 Sharpe | Sharpe < 0 的区间代表策略失效期 |
| 08 | `08_rolling_maxdd.png` | 滚动 1 年 MaxDD | 回撤是否集中在特定时期 |
| 09 | `09_crisis_comparison.png` | 各策略在 4 个危机中的回报对比 | 哪个策略在哪类危机中最脆弱 |
| 10 | `10_trade_pnl_<策略>.png` | 交易盈亏分布直方图 | 尾部是否有毁灭性单次亏损 |
| 11 | `11_drawdown_scatter.png` | 回撤深度 vs 持续天数散点图 | 右下角（深+久）是最危险的回撤 |

> 全局图（01, 05, 06, 07, 08, 09, 11）各 1 张；每策略图（02, 03, 04, 10）各 N 张。

### report.html（交互式浏览）

增强版 HTML 报告包含 11 个 section，所有 Plotly 图表支持缩放、hover 查看具体数值、导出为图片。适合人工浏览而非程序化分析。

---

## 6. AI 工作流程

### 流程 1: 快速评估（30 秒出结论）

```
1. 读取 output/<timestamp>/summary.md
2. 关注：最佳策略（按 Sharpe）→ CAGR + MaxDD + Sharpe
3. 关注：关键发现 section（自动生成的对比结论）
4. 关注：风险提示 section
5. 给出 1-2 句结论
```

### 流程 2: 深度分析（程序化比较）

```
1. 解析 output/<timestamp>/report.json
2. 提取 strategies.*.metrics 中的关键指标
3. 按维度对比:
   - 杠杆: 2x vs 3x → 比较 sharpe_ratio 和 max_drawdown
   - 信号: bare vs buffered → 比较 total_trades 和 sharpe_ratio
   - 过渡: immediate vs dca → 比较 max_drawdown
4. 检查 crisis_analysis 中 4 个危机窗口的表现
5. 查看 ranking.by_sharpe 确认最优策略
6. 输出结构化推荐
```

### 流程 3: 调参实验

```
1. 复制 configs/default.yaml → configs/experiment.yaml
2. 只改一个变量（如 ma.window: 200 → 150）
3. 运行: python3 -m smaetf configs/experiment.yaml --output-dir output/
4. 对比两次运行的 report.json:
   - diff metrics.cagr / metrics.sharpe_ratio / metrics.max_drawdown
5. 记录: 参数变化 → 指标变化方向和幅度
```

### 流程 4: 视觉诊断

```
1. 读取 images/01_nav_curves.png → 整体收益曲线是否合理
2. 读取 images/04_signal_timeline_*.png → 信号切换是否在合理位置
3. 读取 images/02_underwater_*.png → 是否有极长恢复期
4. 读取 images/09_crisis_comparison.png → 危机中哪个策略最脆弱
5. 识别异常: 净值断崖、信号反复横跳、永不恢复的回撤
```

---

## 7. 策略评估框架

### 指标优先级

```
Sharpe > CAGR > MaxDD > Calmar > Sortino > Omega
```

理由：Sharpe 综合了收益和风险；CAGR 高但 MaxDD 极深的策略在实际操作中无法坚持。

### 4 类危机评价

| 危机 | 时间窗口 | 类型 | 关注点 |
|------|---------|------|--------|
| 互联网泡沫 | 2000-03-24 ~ 2002-10-09 | 长期阴跌 | 200 SMA 表现最佳的场景 |
| 金融危机 | 2007-10-09 ~ 2009-03-09 | 系统性崩盘 | 深度有序下跌，信号有足够时间反应 |
| COVID V反 | 2020-02-19 ~ 2020-08-18 | 闪崩反转 | 200 SMA 的弱点（可能被震出） |
| 通胀熊市 | 2022-01-03 ~ 2022-10-12 | 通胀型 | 股债正相关，债券对冲失效 |

### 决策矩阵

| 条件 | 判断 |
|------|------|
| Sharpe > 0.5 **且** MaxDD > -70% | 可考虑部署 |
| Sharpe > 0.8 **且** MaxDD > -50% | 优秀策略 |
| Sharpe < 0.3 | 不如持有 SPY |
| MaxDD < -80% | 存在毁灭风险，不推荐 |
| 4 个危机全部存活（MaxDD > -60%） | 鲁棒性佳 |
| 任一危机 MaxDD < -90% | 该危机类型下不可用 |

### 常见陷阱

1. **合成数据高估**：真实数据起始日之前的回测结果偏乐观（无法模拟真实的融资成本波动和流动性摩擦）
2. **2010 后牛市偏差**：2010-2024 为史上最长牛市之一，3x 杠杆的 CAGR 被极端放大
3. **3x 杠杆幻觉**：3x 的 CAGR 最高≠最优，Sharpe 可能低于 2x（波动率损耗更重）
4. **信号源选择**：用 QQQ 自身均线作信号（自相关）vs 用 SPY 跨资产信号（更稳健），需在报告中对比

### 已验证结论（实验 001-011）

以下结论已通过系统实验验证，详见 `docs/实验记录.md`：

| 维度 | 最优选择 | 来源实验 |
|------|---------|---------|
| 杠杆倍数 | QLD (2x) 优于 TQQQ (3x)：Sharpe 0.67 vs 0.53 | 实验 005 |
| SMA 窗口期 | 200 日（无争议最优） | 实验 008 |
| 信号源 | SPY（跨资产，13 次交易 vs QQQ 的 25 次） | 实验 006 |
| 缓冲带 | +4%/-3%（综合最优，100% 胜率） | 实验 001, 002, 007 |
| Risk-off 资产 | cash（binary 策略下全面优于 1x 标的） | 实验 003, 004, 005, 010 |
| 过渡方式 | immediate（DCA 拖累收益和风控） | 实验 010 |
| Bodyguard | 有价值，35/45 为最佳低换手配置 | 实验 009 |
| 交易成本 | 可忽略（20bps 仅 -0.40pp CAGR） | 实验 011 |

---

## 8. 调参指南

### 高影响参数

| 参数 | 范围 | 影响 | 调参优先级 |
|------|------|------|-----------|
| `ma.window` | 50~300 | 信号灵敏度 vs 稳定性 | 高 |
| `buy_buffer_pct` | 0~0.10 | 入场延迟 vs 减少假信号 | 高 |
| `sell_buffer_pct` | 0~0.08 | 出场延迟 vs 减少假信号 | 高 |
| `position.method` | binary/tiered/linear | 全仓切换 vs 渐进调仓 | 高 |
| `risk_off.transition` | immediate/dca_6mo/dca_12mo | 切换速度 vs 平滑过渡 | 中 |
| `risk_off.asset` | QQQ/SPY/cash/SGOV | 防御期仍有收益 vs 纯安全 | 中（实验结论: binary+cash 最优） |
| `ma.method` | sma/ema/wma | 对近期价格的敏感度 | 低（实验结论: SMA 最优） |

### A/B 实验模板

**原则：只改一个变量，其余固定。**

```yaml
# ---- experiment_a.yaml ----
strategies:
  - name: "QLD-200"
    signal:
      ma: { method: sma, window: 200 }
      signal_source: SPY
      method: buffered
      buy_buffer_pct: 0.04
      sell_buffer_pct: 0.03
    position: { method: binary }
    risk_on_asset: QLD
    risk_off: { asset: cash, transition: immediate }

  - name: "QLD-150"    # 只改了 window
    signal:
      ma: { method: sma, window: 150 }
      signal_source: SPY
      method: buffered
      buy_buffer_pct: 0.04
      sell_buffer_pct: 0.03
    position: { method: binary }
    risk_on_asset: QLD
    risk_off: { asset: cash, transition: immediate }
```

```bash
python3 -m smaetf configs/experiment_a.yaml --output-dir output/ --allow-synthetic
# 然后对比 report.json 中两个策略的 metrics
```

### YAML 差异对比方法

两个配置文件跑完后，从 `report.json` 中提取指标对比：

```python
import json

with open("output/<ts_a>/report.json") as f:
    a = json.load(f)
with open("output/<ts_b>/report.json") as f:
    b = json.load(f)

for name in a["strategies"]:
    ma = a["strategies"][name]["metrics"]
    mb = b["strategies"].get(name, {}).get("metrics", {})
    print(f"{name}:")
    for k in ["cagr", "sharpe_ratio", "max_drawdown", "total_trades"]:
        print(f"  {k}: {ma.get(k, 'N/A')} → {mb.get(k, 'N/A')}")
```

或者在单个 YAML 中定义多个策略（如上 A/B 模板），直接在一次运行中完成对比——`summary.md` 的排名表和关键发现 section 会自动进行对比分析。
