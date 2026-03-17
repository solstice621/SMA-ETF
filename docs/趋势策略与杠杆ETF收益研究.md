# **系统性趋势跟踪与杠杆交易所交易产品：基于200日移动平均线策略在不同市场周期中的长期收益深度调研报告**

## **引言与研究背景**

在现代量化金融与资产配置的探索中，追求绝对收益的市场参与者越来越多地将目光投向了杠杆交易所交易基金（Leveraged Exchange-Traded Funds, LETFs）。此类金融衍生工具，如ProShares UltraPro QQQ（TQQQ，提供纳斯达克100指数的三倍日收益率）、ProShares Ultra S\&P500（SSO，提供标普500指数的两倍日收益率）以及ProShares UltraPro S\&P500（UPRO，提供标普500指数的三倍日收益率），在理论上为投资者提供了在长期牛市中实现资本指数级复利的强大工具1。然而，这些产品基于“每日重置”（Daily Reset）的机械结构，引入了一种被称为“波动率损耗”（Volatility Drag）或“方差消耗”（Variance Drain）的严重数学逆风2。这种结构性缺陷几乎可以确定，在长期的熊市或剧烈震荡的横盘市场中，静态持有杠杆ETF将导致灾难性的资本毁灭4。

为了在捕获杠杆ETF右尾指数级上涨潜力的同时，有效规避其致命的左尾极端回撤风险，量化研究人员和机构投资者广泛测试了各类宏观经济趋势跟踪叠加策略。其中，最为著名且被广泛应用的核心基准便是200日简单移动平均线（200-day Simple Moving Average, 200 SMA）策略6。该策略的核心逻辑并非预测市场，而是将长期移动平均线作为一个二元化的宏观状态过滤器（Regime Filter）：在价格运行于均线之上（扩张期）时持有杠杆多头头寸，在价格跌破均线时（收缩期）迅速轮动至防御性资产6。通过这种机制，趋势跟踪策略试图在数学上绕过那些足以摧毁几何复利效应的深度回撤期。

本研究报告旨在对“趋势跟踪指标+杠杆指数产品”的长期有效性、结构性参数优化机制以及真实世界中的交易摩擦成本进行详尽的实证评估。通过横跨自1928年以来的模拟数据、2000年互联网泡沫、2008年全球金融危机、2020年新冠疫情闪崩以及2022年高通胀熊市等多个截然不同的宏观周期，本报告为杠杆轮动策略的执行提供了一个全面、严谨的实证与理论框架9。

## **杠杆ETF的数学本质与波动率损耗机制**

要深刻理解为何必须在杠杆ETF的投资中引入趋势跟踪覆盖层，首先必须对其底层数学行为进行解构。杠杆ETF的设计初衷并非提供基础指数长期收益的固定倍数，而是精确提供该指数“每日”收益的固定倍数1。这种微小的定义差异，在时间的复利作用下，会产生巨大的路径依赖性偏差。

理解这一现象的关键在于区分算术平均收益率（Arithmetic Mean）与几何平均收益率（Geometric Mean）。算术收益率是多个周期收益的简单平均值，它完全忽略了资本复利的路径依赖特征3。例如，一个资产先下跌10%，随后上涨10%，其算术平均收益率为0%，但其实际的几何收益率（即投资者的真实账户余额变化）为-1%（(1-0.10) \* (1+0.10) \- 1）3。几何收益率，或称复合年化增长率（CAGR），才是衡量投资真实增长的唯一有效指标。

在金融数学中，资产的波动率会对几何收益率产生永久性的拖累。这种关系的一个简化近似公式可以表达为：几何收益率 ≈ 算术收益率 \- (波动率的平方 / 2\)3。这一公式揭示了波动率损耗的本质：波动率越大，算术收益与几何收益之间的缺口就越宽。

对于一个波动率为50%的无杠杆底层资产，其理论上的波动率损耗大约为12.5%（即0.50的平方除以2）3。然而，当引入杠杆时，资产的日波动率呈线性放大，但其方差（即波动率的平方，决定了损耗的幅度）却呈二次方级数放大。例如，对于一个追踪相同资产的两倍（2x）每日杠杆ETF，其波动率放大至100%，此时的波动率损耗将剧增至四倍，达到惊人的50%（即1.00的平方除以2）3。对于像TQQQ这样提供三倍（3x）杠杆的产品，在剧烈震荡的市场中，这种损耗将呈现指数级的破坏力11。

Aptus Capital Advisors的一项关于微策略公司（MicroStrategy, MSTR）的案例研究极其生动地揭示了这一现象。在截至2025年1月31日的五年模拟年化收益率中，无杠杆的MSTR实现了87%的惊人年化收益；然而，其两倍（2x）杠杆多头版本的年化收益率仅为44%，而两倍杠杆做空版本的年化收益率则暴跌至-98%3。尽管底层资产的算术收益极高，但由于单只高波动股票在两倍杠杆下的方差极大，波动率损耗直接削去了多头策略一半的长期年化收益，并几乎彻底清零了反向策略的本金3。

这种方差消耗的机械性衰减决定了，如果一个底层指数经历了剧烈的上下震荡但在一段时期后回到了原点（即收益为平），挂钩该指数的杠杆ETF将录得严重的实质性亏损2。这从根本上解释了为什么在没有趋势保护的情况下，对三倍杠杆股票进行长期的静态“买入并持有”（Buy and Hold）在统计学上是极其危险的。例如，如果投资者在2000年互联网泡沫的最高点将10,000美元一次性买入模拟的TQQQ，其本金将被近乎完全抹除，残值仅剩约1,000美元左右，甚至需要数十年极其罕见的超级牛市才能勉强回本（前提是期间没有进行任何定投操作）4。

## **200日移动平均线的理论基础与宏观状态过滤**

量化金融界对抗这种方差消耗的传统解药是“状态过滤”（Regime Filtering）。在所有趋势指标中，200日简单移动平均线（200 SMA）由于其被全球机构资金广泛关注，已经内化为一种具有自我实现预言特征的基准指标。迈克尔·盖伊德（Michael Gayed）在其著名的学术论文《长期的杠杆：在股票中管理风险并放大收益的系统性方法》（Leverage for the Long Run）中，极大地推动了该指标在杠杆ETF领域的理论普及6。

200 SMA策略的有效性并非源于某种神秘的预测魔法，而是根植于被现代金融学广泛记录的风险因子——“时间序列动量”（Time-Series Momentum）15。金融市场在历史长河中表现出显著的自相关性，即资产价格的趋势往往比随机游走理论（Random Walk Theory）所暗示的持续时间更长。通过以200 SMA为界限进行交易，投资者实际上是在系统性地剥削时间序列动量溢价：在资本积累阶段（多头排列）最大化Beta敞口，而在资金派发阶段（空头排列）果断切断风险敞口15。

历史宏观数据的统计也为均线策略的逻辑提供了坚实的支撑。自1928年以来，美国经济经历了多次衰退，大约有18%的时间处于经济收缩期。在这些宏观衰退期内，标普500指数有高达68.2%的时间运行在其200日移动平均线下方；相反，在经济扩张期内，标普500指数有80.6%的时间稳定运行在200日移动平均线上方8。由于宏观经济衰退预期、流动性危机以及急剧上升的市场波动率高度集中于指数跌破200 SMA的时期，当价格确认跌破该均线时离场，可以在统计学上极其精准地将投资者从方差消耗最严重的“绞肉机”行情中剥离出来6。

在迈克尔·盖伊德的回测模型中，涵盖了从1928年至2020年长达九十余年的极端时间跨度。测试结果表明，如果投资者仅在标普500指数位于200 SMA上方时持有三倍杠杆（模拟UPRO），而在均线下方时轮动至现金，该策略实现了27%的复合年化增长率（CAGR），远超标普500指数同期9%的自然增长率6。更为重要的是，该系统性策略的夏普比率（Sharpe Ratio）达到了0.6，是传统“买入并持有”策略（夏普比率0.3）的两倍，证明了其在承担更低单位风险的同时获取了数倍的超额收益6。

## **核心标的选择：指数特性与杠杆倍数的博弈**

趋势跟踪系统的成功不仅依赖于信号的准确性，还需要对底层指数及杠杆倍数进行极其审慎的选择。目前市场上主流的杠杆指数工具主要围绕标普500指数与纳斯达克100指数构建，代表性产品包括SSO（2倍标普500）、QLD（2倍纳斯达克100）、UPRO（3倍标普500）以及TQQQ（3倍纳斯达克100）1。

在杠杆倍数的博弈中，尽管3倍杠杆在持续、低波动的单边牛市中能提供最高的理论CAGR，但大量实证研究表明，2倍杠杆（如SSO和QLD）在长期持有或低频轮动中往往能提供更优的风险调整后收益16。原因在于2倍杠杆的回撤物理学更为宽容，不需要极其精确的逃顶信号即可存活。以SSO为例，其相对于标普500指数的Beta值为2.0，管理费率略低（0.88%，对比TQQQ的0.97%），并且具有显著低于3倍杠杆的历史最大回撤幅度1。

在底层指数的构成上，标普500指数提供了横跨美国500家最大型上市公司的广泛敞口，具有极好的行业分散性，有效对冲了单一板块衰退的风险。相比之下，纳斯达克100指数则高度集中于科技、半导体与通信服务行业（科技占比通常超过一半），这意味着做多该指数在本质上是做空了金融、能源等传统周期性板块1。虽然在过去十余年中，由大型科技股（Mega-cap Tech）引领的长期牛市使得TQQQ的绝对收益傲视群雄，但其内生的极度波动性同样会在科技股泡沫破裂时带来毁灭性的下杀动能12。

| 核心指标 (历史截面数据) | TQQQ (3倍 纳斯达克100) | SSO (2倍 标普500) |
| :---- | :---- | :---- |
| **发行商** | ProShares | ProShares |
| **目标敞口** | 3倍每日纳斯达克100回报 | 2倍每日标普500回报 |
| **管理费率 (Expense Ratio)** | 0.97% | 0.88% |
| **Beta值 (相对标普500)** | 3.59 | 2.00 |
| **尾随五年最大回撤 (Max Drawdown)** | \-81.65% | \-46.73% |
| **股息收益率 (Dividend Yield)** | 0.64% | 1.14% |

(注：表格数据反映特定时期的截面对比，用于突显不同杠杆产品相对风险敞口与成本特征的差异1。)

## **跨越极端市场周期的实证表现与回撤分析**

任何算法化或基于固定规则的宏观状态过滤器，都不能仅仅在长期单边牛市中自证其明；其真正的价值必须在性质迥异的宏观经济危机中接受极限压力测试7。以下是对200日均线策略在历史上四次重大市场危机中的详细实证分析。

### **2000年至2002年：互联网泡沫破裂与长期熊市**

对于挂钩纳斯达克指数的杠杆ETF而言，2000年初科技股泡沫的破裂代表了终极的生存级威胁。在泡沫破裂期间，无杠杆的纳斯达克100指数下跌幅度超过80%。如果在该时期持有一个模拟的TQQQ且不采取任何止损措施，其投资组合将面临高达99.9%的绝对深度回撤，资产实际上被彻底清零4。

然而，200日均线策略在这一纪元中展现了完美的防御机制。由于市场进入了一个持续数年、拾级而下的长期下降趋势，标普500指数和纳斯达克指数在危机初期就迅速且明确地跌破了200 SMA及其缓冲垫10。趋势系统在最具破坏性的波动率损耗发生之前，果断发出了清仓信号。投资者被安全地轮动至现金或单一倍数资产中，成功保全了核心本金，并为2003年新一轮牛市的底部建仓保留了充足的“弹药”7。

### **2007年至2009年：全球金融危机下的趋势防御**

由次级抵押贷款违约引发的全球金融危机（GFC），创造了一个极其适合移动平均线策略发挥效用的宏观环境。这场危机的特点是市场基本面的结构性崩塌，下跌趋势虽然深重但轨迹相对连贯且有秩序。在此期间，200 SMA形成了一个清晰的下降通道10。

趋势跟踪叠加系统在市场崩溃的早期阶段触发了风险规避（Risk-off）轮动。这避免了静态持有UPRO或SSO的投资者所必须承受的巨大右尾清算风险（即使是2倍杠杆的SSO，在不进行轮动的情况下，其最大回撤也高达84%）20。尽管因为均线的滞后性，该策略在2009年3月市场见底后的一段时间才发出重新入场的买入信号，错失了一部分反弹初期的利润，但通过规避主跌浪，该策略在整个周期的复利表现大幅超越了“买入并持有”策略10。

### **2020年：新冠疫情闪崩与V型反转的“反复横跳”困境**

2020年由COVID-19大流行引发的市场暴跌，可以说是200 SMA策略最大的“阿喀琉斯之踵”。2020年初，由于全球经济封锁的恐慌，市场以史无前例的速度垂直崩盘。这种极端的下行动能迅速将标普500指数砸穿了200 SMA，强制触发了趋势策略的系统性清仓信号22。

然而，美联储（Federal Reserve）及全球央行以前所未有的速度和规模注入了天量的量化宽松（QE）流动性。市场在极短的时间内完成了一个惊天动地的V型反转10。由于长期移动平均线在数学上具有不可避免的严重滞后性，当均线系统终于在2020年10月至11月间重新发出买入信号时，市场价格早已远远高于数月前的卖出点18。在这种特定的极速反转机制下，由于“低卖高买”的摩擦，SMA策略的收益被“买入并持有”策略远远甩在身后。这充分暴露了为防范系统性风险而购买均线“保险”所必须付出的高昂机会成本18。

### **2022年：通胀型熊市与股债双杀的宏观重置**

2022年的宏观经济环境呈现出典型的“滞胀”特征，恶性通货膨胀迫使美联储启动了激进的加息周期。市场陷入了一个漫长且充满剧烈波动的下行通道，TQQQ从其2021年的历史高点暴跌了约80%18。即使到了2025或2026年，许多在2021年顶点买入并持有的TQQQ投资者，尽管底层指数已创出新高，其账户依然处于严重亏损状态（跌幅仍达约45%），这再次印证了高位震荡中的方差消耗极其致命24。

在这一周期中，200 SMA策略在2022年初相对及时地发出了卖出信号。然而，2022年更是深刻揭示了资产配置策略中的另一个致命盲区：依赖长期国债（如TLT/TMF）作为避险资产的风险。在著名的HFEA（Hedgefundie's Excellent Adventure）策略中，投资者利用股票和债券的历史负相关性，在持有3倍股票（UPRO）的同时持有3倍长债（TMF）。但在通胀驱动的熊市中，股票与债券的相关性从负转正，导致HFEA组合遭遇了同时暴跌的“股债双杀”，其回撤甚至深达77%20。相比之下，使用超短期国债（SGOV/BIL）作为现金替代物，或通过定投（DCA）轮动至单倍QQQ的趋势策略表现大幅优异。这些优化的策略不仅成功避开了TQQQ的主跌浪和损耗，还享受到了高达4%至5%的无风险现金收益，体现了极强的宏观适应性7。

## **核心策略的结构性优化与参数迭代**

原始的《长期的杠杆》策略存在一个极其明显的实操漏洞：当价格在移动平均线附近上下剧烈拉锯时（被称为“反复横跳”或 Whipsaw），投资者将被迫在几天内频繁买入和卖出。这种高频的错误信号不仅带来极高的交易滑点，还会产生沉重的短期资本利得税，最终彻底侵蚀策略的超额Alpha22。为了克服这一数学缺陷，量化从业者通过大量的蒙特卡洛模拟和历史回测，开发了三项关键的结构性优化机制7。

### **1\. 跨资产信号源过滤（Cross-Asset Signaling）**

在交易TQQQ或QLD等科技属性极强、波动巨大的杠杆产品时，研究表明，不应使用纳斯达克指数本身的均线作为信号源，更不能使用杠杆ETF本身的均线（因为其价格已被波动率损耗严重扭曲）7。最优的策略是：始终使用标普500指数（SPY）的200 SMA作为主控信号，去指挥TQQQ的买卖7。标普500代表了更广泛、更稳定的全球流动性与美国宏观经济健康状况。纳斯达克100指数常常因为板块内的资金轮动而触发虚假的技术破位，而标普500的跌破则更可靠地表征着系统性金融压力的降临13。

### **2\. 百分比缓冲带框架（The Buffered Entry/Exit Framework）**

为了过滤掉均线附近日常的随机波动噪音，研究人员在信号触发机制中引入了非对称的百分比缓冲带（Buffer Zones）9。一个经过极其严格回测且表现优异的参数组合规定：

* **买入信号（BUY）：** 只有当作为基准的SPY收盘价站上其200 SMA的\*\*+4%（或+5%）上方\*\*时，才满仓买入杠杆ETF（如TQQQ或UPRO）7。  
* **卖出信号（SELL）：** 只有当SPY的价格向下跌穿其200 SMA的\*\*-3%下方\*\*时，才清仓杠杆头寸7。

这种非对称设计的逻辑非常精妙：要求价格向上突破均线4%，意味着策略主动放弃了熊市中那些缺乏资金确信度、容易夭折的“死猫跳”反弹；而要求价格跌破均线3%才止损，则允许系统硬扛牛市中常见的回调和洗盘，不至于被轻易甩下车7。历史回测数据证明，这种带缓冲区的逻辑将过去20多年间的交易频率压缩至仅约7次重大的买入/卖出循环。这种低频换手大幅削减了交易摩擦和税收损耗，同时自1995年和2010年起的模拟数据分别实现了高达29%和31%的优异复合年化增长率（CAGR）7。

### **3\. 应对极端泡沫的“保镖”信号（Bodyguard Signals）**

由于200日均线天生具有严重的滞后性，它在应对类似1999年互联网泡沫末期那种垂直拉升后的雪崩时反应相对迟缓。为了防止在极致的亢奋期站岗，策略优化中引入了基于偏离均线百分比的“保镖信号”（Bodyguard Signals）7。当QQQ指数的价格疯狂拉升，达到其自身200 SMA的**30%上方**时，策略将强制降杠杆，从TQQQ切换至单倍的QQQ；如果市场进入了完全非理性的狂热阶段，QQQ价格达到均线的**40%上方**（被称为"GTFO Level"），策略将无条件抛售所有权益头寸变现为现金7。这一前置防御机制成功克服了均线策略在“疯牛”末期的盲区。

## **避险资产的选择：现金、债券与单倍底仓的收益测算**

在杠杆趋势跟踪领域，争论最为激烈的参数之一是：当市场触发卖出信号进入“避险模式”（Risk-off）时，资金应当停泊在何种资产中？

**选项A：现金或短期国库券（SGOV/BIL）** 这是防守性最强、最符合直觉的路径。资金撤入零风险资产，赚取固定的无风险利率。这彻底根除了权益类资产的回撤风险，但在市场出现V型反转时，面临巨大的机会成本损失18。

**选项B：长期国债（TLT/TMF）** 这是传统全天候策略和HFEA策略的核心。其理论基石是在经济危机引发的通缩环境中，央行降息将导致长债价格暴涨，完美对冲股票的亏损。然而，正如上文所述，2022年的高通胀打破了这一负相关性假设，使得长期债券成为高风险的“价值陷阱”20。

**选项C：单倍标的指数基金（1x Equities, 如SPY/QQQ）** 极其反直觉的是，大规模的量化回测揭示了一个事实：当200 SMA发出卖出信号时，不退回现金，而是从3倍杠杆（TQQQ）降级至单倍底层指数（QQQ），能在极长的周期内产生最强大的复合收益7。

基于某大型社区量化研究者从2006年至今的测试数据：如果采用“SSO/SPY轮动”（均线上方持有SSO，下方持有SPY），策略产生了11.65%的CAGR；相比之下，“SSO/现金”轮动仅产生9.94%的CAGR。同理，从2010年开始计算，“TQQQ/QQQ轮动”的CAGR高达38.24%，远远击败了“TQQQ/现金”的27.75%20。

| 轮动策略设计 (200日均线过滤) | 风险资产配置 (Risk-On) | 避险资产配置 (Risk-Off) | 复合年化增长率 (CAGR) |
| :---- | :---- | :---- | :---- |
| **SSO/SPY 轮动 (自2006年)** | SSO (2x 标普500) | SPY (1x 标普500) | 11.65% |
| **SSO/现金 轮动 (自2006年)** | SSO (2x 标普500) | 现金 (Cash) | 9.94% |
| **TQQQ/QQQ 轮动 (自2010年)** | TQQQ (3x 纳斯达克100) | QQQ (1x 纳斯达克100) | 38.24% |
| **TQQQ/现金 轮动 (自2010年)** | TQQQ (3x 纳斯达克100) | 现金 (Cash) | 27.75% |
| **QLD/QQQ 轮动 (自2006年)** | QLD (2x 纳斯达克100) | QQQ (1x 纳斯达克100) | 24.31% |
| **QLD/现金 轮动 (自2006年)** | QLD (2x 纳斯达克100) | 现金 (Cash) | 19.27% |

(注：数据来源于长周期量化回测的对比研究，揭示了单倍指数作为避险底仓的长期超额收益现象20。)

这一现象的理论解释是：200日均线策略的根本目的，从来不是为了躲避市场10%或20%的普通回调，而是为了防止杠杆ETF在长达数年的熊市中蒸发90%以上的本金导致复利链条断裂20。在避险期持有单倍指数，虽然仍会承受诸如2008年那样24%的未杠杆化亏损，但它能够完美捕获熊市中的惊天反弹（Bear Market Rallies）以及在均线重新拐头向上前初期的巨大涨幅。数据统计显示，在所有均线以下的“卖出”周期内，持有QQQ的平均总回报率竟然是正的（+6.91%），这正是其大幅提升整体CAGR的奥秘7。

为了进一步平滑这种操作在熊市底部的波动，实战中常常引入平均成本法（DCA）。即在跌破-3%缓冲带触发卖出时，瞬间将TQQQ全部清仓为现金，并在随后的6到12个月内，分批、缓慢地将这些资金逢低定投至QQQ中。这种渐进式的资金部署，有效地将整个策略的历史最大回撤幅度控制在了55%左右的合理范围内，并确保了下一次牛市启动时弹药充足7。

## **替代性趋势过滤器与多重信号系统**

尽管缓冲型SPY 200 SMA提供了一个异常坚固的基准框架，但在追求更佳风险调整后收益的驱动下，量化交易机构和算法平台（如Composer）开发了更为复杂的多重信号过滤系统，以求在更小的延迟下捕捉趋势反转。

**双移动平均线交叉系统（Dual Moving Average Crossover）** 为了解决单根200日均线的迟钝问题，部分模型使用了一快一慢两根均线的交叉（例如经典的50日上穿200日“金叉”）。一项针对超过22万种参数组合的暴力回测研究指出，使用略快的均线有时能提供更好的风险收益比32。例如，在针对TQQQ的特定周期模拟中，48日与49日均线的极窄交叉曾录得理论上最高的CAGR33。另一项涵盖多资产的优化研究则发现，使用125日指数移动平均线（EMA）附加5%的缓冲区，在多头时加2倍杠杆，而在空头时满仓75%黄金的配置，其最终资本积累是单纯持有的12倍，且最大回撤改善了12.8%32。然而，必须高度警惕的是，这种过度精确的均线参数极容易陷入“过度拟合”（Curve-fitting）的陷阱。不同于200 SMA所具有的广泛市场心理共识，类似48/49日的交叉在未来的样本外（Out-of-sample）测试中极易失效7。

**波动率过滤器与动量确认指标**

更为科学的优化路径是叠加非价格类的技术指标来确认趋势的强度：

* **MACD（平滑异同移动平均线）：** 基于纳斯达克100指数的周线级别MACD信号来指挥TQQQ的操作，在回测中展示出了更为敏锐的顶部逃生能力和极高的复利利润，它能在趋势刚刚显现疲态时就发出警告，而无需等待价格跌破长周期均线12。  
* **真实波动幅度通道（ATR Breakout）与超级趋势（Supertrend）：** 市场的运行规律是在静水流深与波澜壮阔之间循环。基于ATR构建的通道突破系统，强制要求市场在波动率极度收缩之后再进行突破，才确认买入信号。这使得策略只参与具有高置信度的动量爆发期，主动放弃了在高波动无趋势（Choppy）行情中的建仓，从而在物理层面隔绝了杠杆ETF最大的敌人——方差消耗35。  
* **VIX 恐慌指数熔断机制（Volatility Kill-Switch）：** 在一些动态资产配置平台（如Composer上的 "Daily Grind" 或 "HEFA Risk-off" 策略）中，除了常规的趋势线外，还植入了基于恐慌指数的紧急熔断器。当衡量短期市场恐慌情绪的指标（如VIXM的RSI值突升至70以上）报警时，无论长期均线状态如何，系统将立即将仓位紧急降落至短期美债（BIL）等绝对安全资产中待命。这种设计试图以极小的机会成本，防范那些在几天内发生且长均线根本来不及反应的“黑天鹅”（Black Swan）事件37。

## **真实世界执行中的摩擦成本与行为金融学挑战**

无论基于历史数据的理论回测显得多么完美，甚至动辄展示出30%以上的惊人年化复合收益率9，将这些学术级别的Alpha转化为投资者账户中实打实的净收益，面临着真实金融市场中错综复杂的摩擦成本与人性挑战14。

**杠杆底层摩擦、滑点与跟踪误差** 首先，杠杆ETF为了维持每日固定的倍数敞口，基金经理必须在每日收盘前通过总收益互换（Total Return Swaps）和其他衍生品进行昂贵的再平衡操作11。这种高频的衍生品交易不可避免地产生了结构性的跟踪误差（Tracking Error）和内部损耗。在很长的投资期限内，即使排除了波动率拖累，这些隐性成本也会使ETF的表现落后于纯粹的理论数学模型41。此外，当零售投资者根据信号在市场中频繁进出时，不可避免地要支付买卖点差（Bid-Ask Spread）和交易滑点。如果在某个月份遇到数次虚假突破的“反复横跳”，这些看似微不足道的滑点将迅速堆积，严重侵蚀本金25。

**沉重的资本利得税负担（Tax Drag）** 在非税收优惠（Non-tax-advantaged）的普通证券账户中，趋势跟踪策略最具毁灭性的阻力来自于资本利得税的确认6。由于均线策略完全基于量化信号进行硬性买卖，它不可避免地会频繁触发应税事件。虽然在顺利的长牛市中，基于+4%/-3%缓冲区的策略有希望持仓超过一年，从而享受税率较低的长期资本利得税（最多可节省15-20%的税款）18，但在复杂的震荡市中，大量持仓时间不足12个月的强制止损和轮动，将面临极高的短期资本利得税重击43。

包含模拟税收的量化模型表明，假设短期资本利得税率为30%，高频轮动所产生的税收拖累（Tax Drag）将从策略的年化收益率中生生切掉很大一部分25。要使该策略在应税账户中在数学上成立，其创造的绝对超额收益必须大到足以填平这道每年重置的税收鸿沟44。因此，最成熟的机构或个人执行者，通常只在罗斯个人退休账户（Roth IRA）等具有高度税收庇护特性的载体中运行此类杠杆轮动系统28。

**行为金融学的极限施压** 撇开数学层面的摩擦不谈，执行杠杆趋势系统对投资者的心理承受能力是地狱级的考验。统计学的置信度在小样本的个人投资生涯中往往显得极其脆弱；回顾过去25年，该策略绝大部分的超额Alpha，实际上仅仅来源于成功躲过了三次巨大的深渊（2000年、2008年、2022年）7。而在这些史诗级灾难之外的漫长岁月中，投资者必须忍受因系统滞后、被来回扫损而导致的阶段性跑输大盘，尤其是在类似2020年那种V型反转中，眼睁睁看着自己在底部割肉而在高位重新接盘18。

即使用了最柔和的DCA底仓过渡机制，缓冲型TQQQ/QQQ策略在历史上的最大回撤依然介于55%到65%之间7。眼看着自己账户中数百万美元的账面财富灰飞烟灭60%，却还要如机器般严格等待一根毫无感情的技术均线发出交叉信号才采取行动，这种反人性的行为要求极其罕见的心理韧性。这恰恰解释了为什么在现实中，绝大多数散户投资者总是在策略黎明前最黑暗的时刻，因为心理崩溃而彻底放弃了系统7。

## **2024至2026年最新前瞻性实盘数据追踪**

由于学术回测数据往往充斥着幸存者偏差（Survivorship Bias）与参数过度拟合的嫌疑7，现代量化分析越来越注重对策略进行实时、带有真实资金的“前瞻性测试”（Forward-testing）。

根据Gehrman等记录的具有机构严谨度的最新实盘跟踪数据（更新至2025年9月/2026年），我们可以清晰地观察到这些理论机制在当代实际金融环境中的运作状态46。该实盘测试于2024年3月启动，采用每组10,000美元的真实资金，平行比对了2倍杠杆SSO的200日均线轮动策略、TQQQ的9%特定增长目标策略（9Sig）、传统的HFEA组合，以及作为控制组的纯粹买入并持有标普500指数基金（FXAIX）。

* 在最新的报告节点，作为底层驱动引擎的标普500指数报收于6,460点，极其稳健地运行在其200日简单移动平均线（5,959点）之上。因此，200日轮动组合处于100%满仓SSO的无畏冲锋状态，完美捕获了牛市扩张期的超额红利46。  
* 相比之下，HFEA配置由于长期美国国债在当前复杂利率环境下的持续低迷，发生严重的仓位漂移，其权重畸变至59% UPRO与41% TMF，再次暴露了静态持有债券作为杠杆股票对冲物在当前宏观下的不可靠性，系统正等待季度末的强制再平衡46。  
* 专门针对TQQQ的高波动策略在这个扩张期同样表现卓著，TQQQ的价格飙升至89.36美元，不仅顺利达成了预设的增长目标，还产生了数十美元的超额资产盈余。这充分证明了当宏观经济晴雨表（标普500）坚挺在长周期均线上方时，纳斯达克100的3倍杠杆能爆发出何等惊人的向上势能46。

这些使用真金白银的最新实盘追踪无可辩驳地证实：尽管当前由于高利率的回归，杠杆ETF的每日借贷成本和结构机制发生了一定程度的微调，但200日移动平均线作为一个判断宏观流动性与风险偏好状态的二元化“节流阀”，在控制杠杆风险方面依然保持着坚如磐石的结构性稳健46。

## **结论与战略展望**

杠杆交易所交易基金与系统性宏观趋势跟踪的结合，为现代金融市场呈现了一个兼具爆发力与极高驾驭难度的财富创造框架。杠杆ETF底层的“方差消耗”数学诅咒，决定了对于任何三倍杠杆资产的静态“买入并持有”策略，大概率都会在下一个无情的长期熊市中以毁灭性的资本破产而告终。

在此背景下，200日简单移动平均线（200 SMA）并不承担预测未来的占卜功能，而是充当了一个冷酷无情的纪律执行官和经验主义的状态过滤器。通过在宏观经济收缩和流动性枯竭的初期强行切断杠杆多头敞口，该策略在数学层面极其有效地砍掉了收益率分布曲线中最致命的左尾风险。

基于对横跨近一个世纪的数据回测以及当代实盘操作的严苛量化分析，成功执行这一体系的关键在于必须无条件遵循以下几项核心参数优化：

1. **交叉资产信号源（Index Substitution）：** 无论最终交易的标的是不是TQQQ这样高波动的纳斯达克衍生品，判断市场大环境的定海神针必须且只能是更具广度与深度的标普500指数（SPY）的200 SMA，以此过滤掉单一板块的噪音。  
2. **非对称缓冲带（Asymmetric Buffer Zones）：** 严格植入+4%确认突破买入与-3%确认跌破卖出的过滤带。牺牲局部的抄底逃顶精度，换取交易频率的断崖式下降，从根本上解决滑点消耗、税务重击以及频繁交易导致的精神内耗。  
3. **克制的杠杆（Risk-On Selection）：** 尽管TQQQ/UPRO在表格上能提供理论极值，但在真实世界中，两倍杠杆的SSO/QLD由于其更宽容的容错率，往往能为长期投资者提供远为优越的Calmar和Sortino比率，是风险调整后的最优解。  
4. **进击的避险底仓（Risk-Off Allocation）：** 大量回测颠覆了传统认知，在触发卖出信号的“避险期”，将资金轮动至无杠杆的底层指数（如QQQ）并辅以长达半年的定投计划，能够在承担可控跌幅的前提下，完美捕捉空头市场中极其暴力的绝望反弹，其数十年周期的复利表现全面碾压了退守现金的保守策略。

归根结底，200日均线杠杆轮动策略的生命力，并非源于某一行神秘的代码，而是取决于执行者犹如机械般冰冷的纪律。它要求投资者全盘接受在V型反转中的落后，忍受常人难以企及的高达50%的账面浮亏，并极度依赖税收庇护账户的制度套利。只有在这些极其苛刻的防护措施加持下，杠杆趋势跟踪才能褪去其高风险赌博的底色，蜕变为一套在数学规律上具有高度确定性的长期超额Alpha获取系统。

#### **Works cited**

1. SSO Offers Lower Risk Than TQQQ for Leveraged ETF Traders | The Motley Fool, accessed March 16, 2026, [https://www.fool.com/coverage/etfs/2026/03/13/sso-offers-lower-risk-than-tqqq-for-leveraged-etf-traders/](https://www.fool.com/coverage/etfs/2026/03/13/sso-offers-lower-risk-than-tqqq-for-leveraged-etf-traders/)  
2. The 200 Moving Average Strategy Explained \- GraniteShares, accessed March 16, 2026, [https://graniteshares.com/institutional/us/en-us/research/the-200-moving-average-strategy-explained/](https://graniteshares.com/institutional/us/en-us/research/the-200-moving-average-strategy-explained/)  
3. Leveraged ETFs: The Hidden Costs of Volatility Drag \- Aptus Capital ..., accessed March 16, 2026, [https://aptuscapitaladvisors.com/leveraged-etfs-the-hidden-costs-of-volatility-drag/](https://aptuscapitaladvisors.com/leveraged-etfs-the-hidden-costs-of-volatility-drag/)  
4. TQQQ with 10k before dot com bubble.. without DCA, with 100/month and with 7000/year.. yeah ima go all in and wait 20 : r/LETFs \- Reddit, accessed March 16, 2026, [https://www.reddit.com/r/LETFs/comments/1g9zwdz/tqqq\_with\_10k\_before\_dot\_com\_bubble\_without\_dca/](https://www.reddit.com/r/LETFs/comments/1g9zwdz/tqqq_with_10k_before_dot_com_bubble_without_dca/)  
5. $10k of TQQQ bought at the top in 2000 would be worth \~$1k today : r/LETFs \- Reddit, accessed March 16, 2026, [https://www.reddit.com/r/LETFs/comments/1ca9taj/10k\_of\_tqqq\_bought\_at\_the\_top\_in\_2000\_would\_be/](https://www.reddit.com/r/LETFs/comments/1ca9taj/10k_of_tqqq_bought_at_the_top_in_2000_would_be/)  
6. How to 3x the S\&P CAGR with less risk | Leverage for the Long Run : r/investing \- Reddit, accessed March 16, 2026, [https://www.reddit.com/r/investing/comments/qz07zp/how\_to\_3x\_the\_sp\_cagr\_with\_less\_risk\_leverage\_for/](https://www.reddit.com/r/investing/comments/qz07zp/how_to_3x_the_sp_cagr_with_less_risk_leverage_for/)  
7. SPY 200SMA (+4%/-3%) TQQQ/QQQ Long Term Investment Strategy \- Reddit, accessed March 16, 2026, [https://www.reddit.com/r/LETFs/comments/1nhye66/spy\_200sma\_43\_tqqqqqq\_long\_term\_investment/](https://www.reddit.com/r/LETFs/comments/1nhye66/spy_200sma_43_tqqqqqq_long_term_investment/)  
8. Leverage For The Long Run \- SSRN-id2741701 | PDF | Capital Asset Pricing Model \- Scribd, accessed March 16, 2026, [https://www.scribd.com/document/546206349/Leverage-for-the-Long-Run-SSRN-id2741701](https://www.scribd.com/document/546206349/Leverage-for-the-Long-Run-SSRN-id2741701)  
9. Share your strategy that beats this buffered 200 SMA strategy (\~29 ..., accessed March 16, 2026, [https://www.reddit.com/r/TQQQ/comments/1os9545/share\_your\_strategy\_that\_beats\_this\_buffered\_200/](https://www.reddit.com/r/TQQQ/comments/1os9545/share_your_strategy_that_beats_this_buffered_200/)  
10. Case Study: Timing the 2008 Bear Market Using the 200 Daily or 40 Week Moving Average : r/stocks \- Reddit, accessed March 16, 2026, [https://www.reddit.com/r/stocks/comments/xzt3jd/case\_study\_timing\_the\_2008\_bear\_market\_using\_the/](https://www.reddit.com/r/stocks/comments/xzt3jd/case_study_timing_the_2008_bear_market_using_the/)  
11. Compounding Effects in Leveraged ETFs: Beyond the Volatility Drag ParadigmThis manuscript is a preprint and is currently under review for publication. \- arXiv, accessed March 16, 2026, [https://arxiv.org/html/2504.20116v1](https://arxiv.org/html/2504.20116v1)  
12. Investing in 3x Daily Leveraged Nasdaq 100 ETFs (TQQQ or QQQ3) using QQQ weekly MACD signals | Lambros Petrou, accessed March 16, 2026, [https://www.lambrospetrou.com/articles/investing-leveraged-qqq-macd/](https://www.lambrospetrou.com/articles/investing-leveraged-qqq-macd/)  
13. TQQQ/UPRO Rotation Strategy? : r/LETFs \- Reddit, accessed March 16, 2026, [https://www.reddit.com/r/LETFs/comments/1iw4z58/tqqqupro\_rotation\_strategy/](https://www.reddit.com/r/LETFs/comments/1iw4z58/tqqqupro_rotation_strategy/)  
14. "Stocks on the Move" Momentum Strategy \[by CabedoVestment\] \- QuantConnect.com, accessed March 16, 2026, [https://www.quantconnect.com/forum/discussion/16578/quot-stocks-on-the-move-quot-momentum-strategy-by-cabedovestment/](https://www.quantconnect.com/forum/discussion/16578/quot-stocks-on-the-move-quot-momentum-strategy-by-cabedovestment/)  
15. Why the 200 moving average strategy works and why it might stop working : r/LETFs \- Reddit, accessed March 16, 2026, [https://www.reddit.com/r/LETFs/comments/1ir9eis/why\_the\_200\_moving\_average\_strategy\_works\_and\_why/](https://www.reddit.com/r/LETFs/comments/1ir9eis/why_the_200_moving_average_strategy_works_and_why/)  
16. Are SSO and QLD good choices for long-term holding? : r/LETFs \- Reddit, accessed March 16, 2026, [https://www.reddit.com/r/LETFs/comments/1e8j9in/are\_sso\_and\_qld\_good\_choices\_for\_longterm\_holding/](https://www.reddit.com/r/LETFs/comments/1e8j9in/are_sso_and_qld_good_choices_for_longterm_holding/)  
17. Michael Gayed to host AMA on r/LETFs \- author of the 200-day MA ..., accessed March 16, 2026, [https://www.reddit.com/r/LETFs/comments/1j2ozr9/michael\_gayed\_to\_host\_ama\_on\_rletfs\_author\_of\_the/](https://www.reddit.com/r/LETFs/comments/1j2ozr9/michael_gayed_to_host_ama_on_rletfs_author_of_the/)  
18. Simple easy TQQQ strategy using the 200 SMA from QQQ with a few modifications \- Reddit, accessed March 16, 2026, [https://www.reddit.com/r/LETFs/comments/1lmuybz/simple\_easy\_tqqq\_strategy\_using\_the\_200\_sma\_from/](https://www.reddit.com/r/LETFs/comments/1lmuybz/simple_easy_tqqq_strategy_using_the_200_sma_from/)  
19. "This paper has been going around investing subreddits and it is complete BS \- here's why" (not OC), accessed March 16, 2026, [https://www.reddit.com/r/investing/comments/r0e4ie/this\_paper\_has\_been\_going\_around\_investing/](https://www.reddit.com/r/investing/comments/r0e4ie/this_paper_has_been_going_around_investing/)  
20. Don't switch to cash under the 200D SMA; Instead, switch to the unleveraged version of your underlying. Here's why : r/LETFs \- Reddit, accessed March 16, 2026, [https://www.reddit.com/r/LETFs/comments/1l69iji/dont\_switch\_to\_cash\_under\_the\_200d\_sma\_instead/](https://www.reddit.com/r/LETFs/comments/1l69iji/dont_switch_to_cash_under_the_200d_sma_instead/)  
21. For 200D MA users, what is your allocation when your indicator is under its SMA? (Risk off) Do you switch to cash? Bonds? 1X of the underlying, like VOO or QQQ? : r/LETFs \- Reddit, accessed March 16, 2026, [https://www.reddit.com/r/LETFs/comments/1qyify6/for\_200d\_ma\_users\_what\_is\_your\_allocation\_when/](https://www.reddit.com/r/LETFs/comments/1qyify6/for_200d_ma_users_what_is_your_allocation_when/)  
22. 200 Day Moving Average Trading Strategy – (With Backtest) \- QuantifiedStrategies.com, accessed March 16, 2026, [https://www.quantifiedstrategies.com/200-day-moving-average/](https://www.quantifiedstrategies.com/200-day-moving-average/)  
23. 200 Day Moving Average Strategy. Why it is so good for LETFs. \- Reddit, accessed March 16, 2026, [https://www.reddit.com/r/LETFs/comments/phw8nv/200\_day\_moving\_average\_strategy\_why\_it\_is\_so\_good/](https://www.reddit.com/r/LETFs/comments/phw8nv/200_day_moving_average_strategy_why_it_is_so_good/)  
24. QQQ is still up about 12% from 2021 high but TQQQ is way underwater : r/LETFs \- Reddit, accessed March 16, 2026, [https://www.reddit.com/r/LETFs/comments/1jr1zom/qqq\_is\_still\_up\_about\_12\_from\_2021\_high\_but\_tqqq/](https://www.reddit.com/r/LETFs/comments/1jr1zom/qqq_is_still_up_about_12_from_2021_high_but_tqqq/)  
25. My Final Target Date Strategy (S\&P 500 with leverage, decreasing risk throughout the investment lifetime) : r/LETFs \- Reddit, accessed March 16, 2026, [https://www.reddit.com/r/LETFs/comments/1mf0ilu/my\_final\_target\_date\_strategy\_sp\_500\_with/](https://www.reddit.com/r/LETFs/comments/1mf0ilu/my_final_target_date_strategy_sp_500_with/)  
26. Why are people still using HFEA when there are better alternatives? : r/LETFs \- Reddit, accessed March 16, 2026, [https://www.reddit.com/r/LETFs/comments/1683e57/why\_are\_people\_still\_using\_hfea\_when\_there\_are/](https://www.reddit.com/r/LETFs/comments/1683e57/why_are_people_still_using_hfea_when_there_are/)  
27. Update on yesterday's RPEA post, "A Leveraged, All-Weather-type portfolio with significantly reduced volatility and increased returns" : r/LETFs \- Reddit, accessed March 16, 2026, [https://www.reddit.com/r/LETFs/comments/ruvpps/update\_on\_yesterdays\_rpea\_post\_a\_leveraged/](https://www.reddit.com/r/LETFs/comments/ruvpps/update_on_yesterdays_rpea_post_a_leveraged/)  
28. Do you guys realize how fucking crazy this is? Dollar cost averaging AND moving average rotation for UPRO : r/LETFs \- Reddit, accessed March 16, 2026, [https://www.reddit.com/r/LETFs/comments/1ej2g56/do\_you\_guys\_realize\_how\_fucking\_crazy\_this\_is/](https://www.reddit.com/r/LETFs/comments/1ej2g56/do_you_guys_realize_how_fucking_crazy_this_is/)  
29. SPY and QQQ Recapture their 200-day SMAs \- Tips for Reducing Whipsaws and Improving Performance \- StockCharts, accessed March 16, 2026, [https://articles.stockcharts.com/article/articles-arthurhill-2025-05-spy-and-qqq-recapture-their-20-82/](https://articles.stockcharts.com/article/articles-arthurhill-2025-05-spy-and-qqq-recapture-their-20-82/)  
30. (PDF) Market Timing Using Exchange Traded Funds \- ResearchGate, accessed March 16, 2026, [https://www.researchgate.net/publication/228258979\_Market\_Timing\_Using\_Exchange\_Traded\_Funds](https://www.researchgate.net/publication/228258979_Market_Timing_Using_Exchange_Traded_Funds)  
31. Backtesting 25 years of leveraged ETFs with Moving Averages : r/LETFs \- Reddit, accessed March 16, 2026, [https://www.reddit.com/r/LETFs/comments/1b0r3ke/backtesting\_25\_years\_of\_leveraged\_etfs\_with/](https://www.reddit.com/r/LETFs/comments/1b0r3ke/backtesting_25_years_of_leveraged_etfs_with/)  
32. The best optimization for Leveraged Rotation Strategy : r/LETFs \- Reddit, accessed March 16, 2026, [https://www.reddit.com/r/LETFs/comments/1p4t114/the\_best\_optimization\_for\_leveraged\_rotation/](https://www.reddit.com/r/LETFs/comments/1p4t114/the_best_optimization_for_leveraged_rotation/)  
33. Interesting Backtest Results : r/LETFs \- Reddit, accessed March 16, 2026, [https://www.reddit.com/r/LETFs/comments/1i62i52/interesting\_backtest\_results/](https://www.reddit.com/r/LETFs/comments/1i62i52/interesting_backtest_results/)  
34. I created a detailed spreadsheet on a modified 200DMA Strategy, adjustable with risk levels and over 300 accessible charts. : r/LETFs \- Reddit, accessed March 16, 2026, [https://www.reddit.com/r/LETFs/comments/1n2lnh6/i\_created\_a\_detailed\_spreadsheet\_on\_a\_modified/](https://www.reddit.com/r/LETFs/comments/1n2lnh6/i_created_a_detailed_spreadsheet_on_a_modified/)  
35. Trend Following Strategy: Trading Strategies and Systems (Backtest Results) \- QuantifiedStrategies.com, accessed March 16, 2026, [https://www.quantifiedstrategies.com/trend-following-trading-strategy/](https://www.quantifiedstrategies.com/trend-following-trading-strategy/)  
36. Trend-following — Indikator dan Strategi \- TradingView, accessed March 16, 2026, [https://id.tradingview.com/scripts/trend-following/](https://id.tradingview.com/scripts/trend-following/)  
37. Daily Grind Double Popped \- Composer.trade, accessed March 16, 2026, [https://www.composer.trade/trading-strategies/daily-grind-double-popped--jnHCp3YEWwGNXCWTpd3z?q=macro+trend+filter](https://www.composer.trade/trading-strategies/daily-grind-double-popped--jnHCp3YEWwGNXCWTpd3z?q=macro+trend+filter)  
38. HEFA 8% Risk on Risk off 5/100 SPY \#1 \- Composer.trade, accessed March 16, 2026, [https://www.composer.trade/trading-strategies/hefa-8-risk-on-risk-off-5100-spy-1-HNVnFrRtfKZEQ68FsupT?q=bond%2Fstock+regime+filter](https://www.composer.trade/trading-strategies/hefa-8-risk-on-risk-off-5100-spy-1-HNVnFrRtfKZEQ68FsupT?q=bond/stock+regime+filter)  
39. A Trend Following Strategy for Stocks (Rules, Performance) \- QuantifiedStrategies.com, accessed March 16, 2026, [https://www.quantifiedstrategies.com/trend-following-strategy-for-stocks/](https://www.quantifiedstrategies.com/trend-following-strategy-for-stocks/)  
40. Effects of Liquidity on TE and Performance of Japanese ETFs \- MDPI, accessed March 16, 2026, [https://www.mdpi.com/2227-7072/13/3/168](https://www.mdpi.com/2227-7072/13/3/168)  
41. Understanding the Risk of Leveraged ETFs | Request PDF \- ResearchGate, accessed March 16, 2026, [https://www.researchgate.net/publication/227359417\_Understanding\_the\_Risk\_of\_Leveraged\_ETFs](https://www.researchgate.net/publication/227359417_Understanding_the_Risk_of_Leveraged_ETFs)  
42. Risk and reward of fractionally leveraged ETFs in a stock/bond portfolio \- Open Journals at the University of Georgia Libraries, accessed March 16, 2026, [https://openjournals.libs.uga.edu/fsr/article/download/3407/3032/9721](https://openjournals.libs.uga.edu/fsr/article/download/3407/3032/9721)  
43. Buy TQQQ \--\> Sell at QQQ 200 SMA \= 8,770% gains? : r/LETFs \- Reddit, accessed March 16, 2026, [https://www.reddit.com/r/LETFs/comments/sdx8sm/buy\_tqqq\_sell\_at\_qqq\_200\_sma\_8770\_gains/](https://www.reddit.com/r/LETFs/comments/sdx8sm/buy_tqqq_sell_at_qqq_200_sma_8770_gains/)  
44. Leveraged ETFs, if traded the right way, can produce crazy levels of alpha : r/LETFs \- Reddit, accessed March 16, 2026, [https://www.reddit.com/r/LETFs/comments/1f5xsos/leveraged\_etfs\_if\_traded\_the\_right\_way\_can/](https://www.reddit.com/r/LETFs/comments/1f5xsos/leveraged_etfs_if_traded_the_right_way_can/)  
45. So this subreddit is the holy grail of investing, ...right? : r/LETFs, accessed March 16, 2026, [https://www.reddit.com/r/LETFs/comments/1i2ka2o/so\_this\_subreddit\_is\_the\_holy\_grail\_of\_investing/](https://www.reddit.com/r/LETFs/comments/1i2ka2o/so_this_subreddit_is_the_holy_grail_of_investing/)  
46. Update Sep 2025: Gehrman's long-term test of 3 leveraged ETF ..., accessed March 16, 2026, [https://www.reddit.com/r/LETFs/comments/1n58hqi/update\_sep\_2025\_gehrmans\_longterm\_test\_of\_3/](https://www.reddit.com/r/LETFs/comments/1n58hqi/update_sep_2025_gehrmans_longterm_test_of_3/)  
47. Update Feb 2026: Gehrman's long-term test of 3 leveraged ETF strategies (HFEA, 9Sig, "Leverage for the Long Run") : r/LETFs \- Reddit, accessed March 16, 2026, [https://www.reddit.com/r/LETFs/comments/1qrm631/update\_feb\_2026\_gehrmans\_longterm\_test\_of\_3/](https://www.reddit.com/r/LETFs/comments/1qrm631/update_feb_2026_gehrmans_longterm_test_of_3/)