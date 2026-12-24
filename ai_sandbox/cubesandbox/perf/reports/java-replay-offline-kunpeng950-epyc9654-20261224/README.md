# Java 离线回放：鲲鹏 950 与 EPYC 9654 耗时对比

日期：2026-12-24（北京时间）<br>
类型与状态：实测报告，终稿。40 次正式回放已完成等价校验<br>
适用读者：性能工程与沙箱平台工程师

## 结论与适用范围

测试回放两条编码任务轨迹：SQL Server JDBC 驱动（简称 JDBC）和数据清洗工具 OpenRefine。每条轨迹依次检索源码、修改、用 Maven 编译并生成补丁。分别在裸机和 CubeSandbox 单沙箱中执行，依赖预置，外网关闭。

- **两台整机相比**，EPYC 9654 的命令总耗时中位数比鲲鹏 950 低 3.39% 至 14.10%。单沙箱下两机差距缩小：JDBC 从 1.26 秒缩至 0.38 秒，OpenRefine 从 3.49 秒缩至 2.61 秒。
- **同一台机器上相比**，单沙箱的 Maven 步骤多用 0.27 至 2.00 秒，其余命令少用 1.23 至 1.51 秒。总耗时有增有减，变化在 −9.96% 至 +3.47% 之间。
- **不能外推**：结果只适用于这两台测试机和两项任务。整机差异不能归因于处理器架构，裸机与沙箱之差也不等于虚拟化开销。单沙箱 JDBC 在两台机器上的耗时范围有重叠。

命令总耗时如下，数值为 5 次正式回放的中位数，单位为秒，越低越好。百分比按未舍入的数值计算。

| 任务 | 环境 | 鲲鹏 950 | EPYC 9654 | EPYC 9654 相对鲲鹏 950 |
| --- | --- | ---: | ---: | ---: |
| JDBC | 裸机 | 12.32 | 11.06 | −10.25% |
| JDBC | 单沙箱 | 11.09 | 10.72 | −3.39% |
| OpenRefine | 裸机 | 24.76 | 21.27 | −14.10% |
| OpenRefine | 单沙箱 | 24.61 | 22.00 | −10.59% |

![两台机器的命令总耗时与 Maven 步骤耗时，EPYC 9654 的中位数均较低](report/figures/hosts.png)

## 材料入口

| 材料 | 内容 |
| --- | --- |
| 报告：[Markdown](report/java-performance-brief.md) · [PDF](report/java-performance-brief.pdf) | 共 4 页：两机对比、同机裸机与单沙箱对比，以及两个历史附录 |
| 演示文稿：[PPTX](slides/Java离线回放_裸机与单沙箱_20261224.pptx) · [PDF](slides/Java离线回放_裸机与单沙箱_20261224.pdf) | 共 7 页，图表可编辑，含讲者备注，末两页为历史附录 |
| 历史附录：[12 月 23 日混合压测](report/java-performance-brief.md#附录-1历史压测中6-倍超分时两项任务的长尾最突出) · [11 月依赖预置验证](report/java-performance-brief.md#附录-211-月依赖预置验证的-maven-耗时与离线配置量级接近) | 只供查阅，不参与上面的结论，也不能与离线配置作等价对照 |
| 复现指南：[Markdown](guide/Java回放复现指南.md) · [PDF](guide/Java回放复现指南.pdf) | 主机检查、裸机与单沙箱操作、验收和排错 |
| [依赖清单](DEPENDENCIES.md) | 运行器版本、JDK、Maven、镜像摘要、校验值及获取状态 |
| [离线回放数据](data/offline/) · [12 月 23 日压测数据](data/historical/) · [11 至 12 月历史数据](data/earlier/) | 汇总、逐次和逐步 CSV |
| [java-replay-bench](https://github.com/North-C/java-replay-bench) | 裸机与单沙箱回放脚本，独立仓库 |

## 方法与环境

每组预热 1 次、正式执行 5 次，2 台机器 × 2 项任务 × 2 种环境，共 40 次正式回放。命令总耗时为各步执行时间之和，不含模拟等待、环境准备和沙箱创建、销毁。裸机从启动 Shell 开始计时，沙箱从发出命令请求开始计时。

| 条件 | 鲲鹏 950 7592C | AMD EPYC 9654 |
| --- | --- | --- |
| 处理器 | 2 路，每路 96 核，每核 2 线程 | 同左 |
| 宿主系统 | openEuler 24.03 LTS SP3 | 同左 |
| 宿主内核 | 6.6.0-tlbi-direct-pvspin | 6.6.0-132.0.0.111.oe2403sp3.x86_64 |
| 沙箱内核 | 6.6.0-cube.bm.guest.003 | 6.6.1199-0009-03_2.0.1 |
| NUMA 节点数 | 4 | 8 |
| 透明大页 / 测试目录文件系统 | always / XFS | never / ext4 |
| 单实例资源 | 2 个逻辑 CPU 或虚拟 CPU，内存上限 4 GiB | 同左 |

其余主机条件见[复现指南第 1 节](guide/Java回放复现指南.md#1-先对齐主机再准备输入)。沙箱通过 CubeSandbox Python SDK 0.7.3 调用。平台各组件的版本和构建标识未记录。

全部正式回放的逐步退出码和最终补丁都与参考结果一致，60 个 Maven 管道的退出状态均为成功。

## 数据说明与复算

`data/offline/` 只含 `settings.xml` 启用离线模式的回放。时间单位均为秒。

| 文件 | 内容 |
| --- | --- |
| `offline/machines.csv` | 两机中位数、差值和百分比 |
| `offline/summary.csv` | 各组中位数、样本标准差和范围。`total` 为总耗时，`maven` 为 Maven 步骤，`other` 为其余命令 |
| `offline/runs.csv` | 48 次回放，序号 0 为预热，1 至 5 为正式执行 |
| `offline/steps.csv` | 2,520 条命令。`kp` 为鲲鹏 950，`ep` 为 EPYC 9654，`native` 为裸机，`mssql` 为 JDBC，`refine` 为 OpenRefine |
| `historical/*.csv` | 2026-12-23 鲲鹏 950 混合压测中的 360 条轨迹、18,816 条命令和 6 条汇总 |
| `earlier/*.csv` | 2026-11-06 至 12-15 鲲鹏 950 历史记录，1,225 条逐条记录和 28 条汇总 |

`data/earlier/` 与 `data/historical/` 是不同日期的测试，不要合并统计。`earlier` 的 `source` 列区分批次：

| `source` | 内容 |
| --- | --- |
| `20261106-preload` | 11 月 6 日下午，依赖预置后的单沙箱 Maven 验证，每项任务 1 次。允许联网，未强制离线，只有 Maven 耗时 |
| `20261106-213327` | 11 月 6 日晚的混合压测，1 至 6 倍超分各 1 次。1 倍缺逐步记录 |
| `20261107-173408` | 11 月 7 日用预置依赖模板重测，收录 1 倍和 2 倍 |
| `20261214-jdk-ab-bisheng`、`20261214-jdk-ab-temurin` | 12 月 14 日单沙箱回放，分别使用毕昇 JDK 和 Temurin JDK，每项任务 1 至 2 次 |
| `20261214-125526`、`20261215-154534`、`20261215-204317` | 12 月 14 日和 15 日使用毕昇 JDK 的 6 倍混合压测 |

`exit127_steps` 列出返回 127（命令未找到）的步骤，`last_exit` 为最后一步的退出码，`unknown` 或空值表示没有记录。混合压测只收录所有轨迹都执行完毕的倍率。

在本目录运行以下命令，可由逐次数据复算总耗时中位数和标准差：

```bash
python3 - <<'PY'
import csv
from collections import defaultdict
from statistics import median, stdev
groups = defaultdict(list)
with open("data/offline/runs.csv", encoding="utf-8-sig") as f:
    for r in csv.DictReader(f):
        if r["运行序号_0为预热"] != "0":
            groups[r["机型"], r["任务"], r["环境"]].append(float(r["总耗时_秒"]))
for key, values in groups.items():
    print(*key, len(values), f"{median(values):.2f} ± {stdev(values):.2f}")
PY
```

`data/collect.py` 记录了由原始记录生成数表的过程，它的输入目录未公开。`report/render.py` 由数表生成报告和图，依赖 macOS 字体、ReportLab 和 Poppler。用 `sha256sum -c SHA256SUMS` 可核对本目录文件的完整性，校验值只对应发布副本。

## 限制与未公开内容

- 每组只有 5 次正式样本。鲲鹏 950 的 OpenRefine 单沙箱波动较大，范围为 24.40 至 26.81 秒。
- 历史压测按 1、5、6 倍超分各测 1 次，并发、分片数和任务总量一起变化。168 条 JDBC 轨迹均有源码修改异常，192 条 OpenRefine 只核对了逐步退出码。历史数据只描述压测内部的分布，不能与离线回放直接比较。
- 11 月至 12 月 15 日的历史记录都没有补丁摘要，有逐步记录的 JDBC 混合压测和单沙箱回放均有 3 步返回 127，因此不能证明回放等价。11 月 7 日 1 倍的 JDBC 耗时中位数为 17.11 秒，前一晚为 12.06 秒，原因未确认。
- 未公开原始终端日志、平台日志、控制面隔离采样和历史分片。读者可以复算统计值，不能仅凭本目录重做日志审计。
- 两个回放镜像已在 Docker Hub 公开，匿名回读的清单摘要与实测镜像一致，但尚未从公网完整重拉并回放，验证范围见[依赖清单](DEPENDENCIES.md)。

## 修订记录

- 2026-12-24：报告和演示文稿各增加一页历史附录，补充 `data/earlier/`。原有结论和数据不变。
- 2026-12-24：回放镜像已公开，更新依赖清单和复现指南中的获取状态。

[返回性能分析索引](../../README.md)
