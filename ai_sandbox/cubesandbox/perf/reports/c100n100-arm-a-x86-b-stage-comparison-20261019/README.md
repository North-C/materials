# ARM 机型 A 与 x86 机型 B 启动阶段分级对比

整理日期：2026-10-19。类型：已有数据的分级展示与对比；数值匹配和缺失值已离线核验，没有新增压测。

**[打开分级对比 CSV](stage-latencies-arm-a-vs-x86-b-review.csv)**

## 表格布局

保留已审阅模板的九级阶段列，按启动调用顺序展开父子包含关系。五项耗时指标均以毫秒为单位，每项按 `arm_a_*`、`x86_b_*` 相邻排列：avg、min、p50、p95、max。共54行、19列。阶段名称保留并行、累计、传播与残差标记；派生和参考窗口单独分区，不作为新的顺序步骤或互斥耗时相加。空白表示未提供/未观测，显式0保持0。

CSV与会话中交付的审阅文件字节一致，文件名中的 review 保留用于追溯已确认版本。它没有Excel样式、冻结列或合并单元格。

## 数据来源与比较边界

- **ARM 机型 A**：用户确认即 `.90` 的2026-10-19独立PR4/warn抓取。直接引用已有 [stage-latency.csv](../v071-c100n100-pr4-agentwarn-unbound-20261019/analysis/stage-latency.csv)，详细配置见 [原报告](../v071-c100n100-pr4-agentwarn-unbound-20261019/REPORT.md)。API为正式100请求；主要组件统计母体为103个，含3次预热，归属为unknown_phase。
- **x86 机型 B**：用户在会话中粘贴的formal阶段汇总，29行，其中23行有耗时，6行Master trace为空。归档 [所用字段摘录](x86-b-user-data.json)，只保存component、stage、count和五项耗时，以及共同的phase/owned信息；它不是完整原表或逐请求原始数据。未收到原始日志、runner/二进制身份、模板、CPU/NUMA、内核、缓存准备、运行日期和清理证据，未独立核验这些条件。
- x86 机型 B 表明正式100个实例；部分阈值日志只覆盖子样本。例如network为 x86 机型 B 1 个、ARM 机型 A 23 个，cgroup为 x86 机型 B 3 个、ARM 机型 A 38 个，metadata为 x86 机型 B 2 个、ARM 机型 A 54 个，storage为 x86 机型 B 77 个、ARM 机型 A 66 个。CSV对应阶段已标出样本数，不应把这些条件均值当作全部实例均值。
- 此表展示观测值差异，**不是同条件硬件性能结论**。父子阶段、累计窗口和传播副本不能相加；不同样本群体的均值/分位数不能相减来补造阶段。沿用 ARM 机型 A 源码核验过的流程树来对齐同名指标，不代表已核验 x86 机型 B 部署源码完全相同。
- API avg是单请求均值，不是整轮墙钟。x86 机型 B 未提供整轮wall-clock，不能将其112.38444 ms与 ARM 机型 A 抓取轮198.05185 ms直接对比；此表对齐的是两侧API单请求均值。

## 转换与验证

[DERIVATION.json](DERIVATION.json)记录输入路径、ARM 机型 A 来源commit/hash、逐行映射、phase和count。以component/stage为键，选择 ARM 机型 A 的formal API与unknown_phase组件，以及 x86 机型 B 的formal行；每个指标依次写入 ARM 机型 A 和 x86 机型 B。共保留45条 ARM 机型 A 来源指标和29条 x86 机型 B 输入记录；概念流程节点不生成耗时，x86 机型 B 未提供的细分不通过同名/近似指标代填。没有重算统计量或四舍五入。

导出使用会话中的Spreadsheet artifact工具，离线逐格校验540个数值/空值位置。发布副本校验见 [SHA256SUMS](SHA256SUMS)：

```sh
shasum -a 256 -c SHA256SUMS
```

只新增本对比包和perf索引；ARM 机型 A 原始报告、数据包及其校验清单保持不变。本次字段只有阶段标识与数值，不含请求凭据。
