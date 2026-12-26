# CubeSandbox 100 并发创建测试的证据与复算

2026-12-21 · [返回报告](REPORT.md) · 本目录包含原始字段的脱敏摘录和派生统计，不需要连接测试机。

## 1. 从测试记录到图表

| 文件 | 内容与用途 |
|---|---|
| [data/rounds.csv](data/rounds.csv) | 每行对应一次原生 cube-bench 调用。含 30 个正式批次、6 个独立预热批次，按 UTC+8 启动时间排序 |
| [data/requests.csv](data/requests.csv) | 每次调用保留原始 seq 和 create_ms。共 3,600 行，其中正式请求 3,000 行，独立预热请求 600 行。每次调用的 3 次内置预热不在请求表内 |
| [data/evidence.json](data/evidence.json) | 模板与画像元数据、运行进程和组件文件摘要、各组边界回读、TAP 清理计数、计时外定向刷新和定时器跟踪摘录 |
| [data/summary.csv](data/summary.csv) | 从两份 CSV 复算的六组结果，保留未舍入数值 |
| [plot.py](plot.py) | 检查轮次、成功数、开关、预热、清理及 p99，重建汇总表和两张 PNG。只在本目录读写，不运行远端命令 |
| [batch.png](batch.png) · [latency.png](latency.png) | 整批创建耗时与单请求累计延迟分布 |
| [SHA256SUMS](SHA256SUMS) | 本目录所列证据及文档的 SHA256，不包含清单自身 |

以 `run_id` 连接两张输入表。标识由对照类型、TAP 数和定时器开关及轮次组成。例如 `profile-500-Y2` 是预缺页开启、500 TAP、定时器优化开启的第 2 个正式批次。N 表示关闭，Y 表示开启，末尾的 warm 表示整批预热。请求序号只在所属批次内使用，不等同于沙箱 ID。

| series | 时间（UTC+8） | 对照范围 |
|---|---|---|
| tap | 17:08–17:18 | 预缺页开，定时器优化关。先测 1,000 TAP，重启相关服务并缩至 500 后复测 |
| profile | 17:22–17:28 | 500 TAP，预缺页开，交替测定时器优化开关 |
| demand | 19:03–19:09 | 500 TAP，预缺页关，交替测定时器优化开关 |

时间范围包含整批预热和结束验收。每次调用的配置、成功数、原始请求数、模板、Shim 摘要、开关前后值和 TAP 数均已对照归档核验。两个定时器对照按组内序号配对，实际顺序可按 `start_utc8` 查阅。时间先后和配对关系不表示两轮共享同一组沙箱。

## 2. 字段与计时

- `wall_ms` 取原生 JSON 的 `summary.total_time_s` 乘以 1,000。保留 `summary.throughput_qps` 和 `create.p99` 到 `qps` 和 `p99_ms`。单请求耗时来自 `raw[].create_ms`。
- `ready_before`、`ready_after` 是已核验的就绪 TAP 数。每轮成功创建 100 个计时实例，含内置预热共 103 个。按模板及实例集合核对库存，再按创建归属删除。`delete_204` 是删除返回 HTTP 204 的次数。`ids_sha256` 是对应有序实例 ID 文件的原始摘要。
- `replayed` 和 `verified_disabled` 包含内置预热。前者要求每实例一次完整回放、无跳过、无错误。后者要求 VMM 恢复时画像、采集、整段预取均关闭，并且没有回放及回放失败记录。留存画像文件本身不代表启用回放。
- `load1` 是批次开始时的一分钟负载值。`series_exit` 是该次测量脚本的退出码。每次原生执行均通过退出码为 0 的检查，单独的进程退出码文件未随包提供。
- 汇总排除 `round=warm`，按 series、taps、prefault、timer 分组。样本标准差分母为 4。合并分位数从原始请求按最近秩取值，逐轮 p99 中位数单列。相对变化为（目标值 ÷ 基线值 − 1）× 100%。以 1,000 TAP 或定时器关闭为同一对照内的基线。

## 3. 历史命令和离线复算

测试使用腾讯 CubeSandbox 项目的原生 Go 工具 `examples/cube-bench`，历史二进制 SHA256 为 `ae2f32cc4ca0e542543ce0200d26521416ca6a23c3377c63cd7ea5e9fbbfb511`，未嵌入可核实的源码提交。以下为脱敏后的单次测量命令，仅用于说明口径。环境变量由测试环境提供，API 指向本机回环，实际模板 ID 见 evidence.json。命令会创建实例，原执行流程另行清理。

```sh
CUBE_API_URL="$LOCAL_API" E2B_API_URL="$LOCAL_API" CUBE_TEMPLATE_ID="$TEMPLATE_ID" \
  cube-bench -c 100 -n 100 -w 3 -m create-only -no-tui -o "$RESULT_JSON"
```

复核本目录时先校验文件，再按需重新绘图。脚本使用 Python 3、Matplotlib 和 NumPy。中文字体可用苹方、思源黑体或微软雅黑。字体、平台和绘图库版本可能改变 PNG 字节。若要保留原始校验结果，请在副本中重绘。

```sh
shasum -a 256 -c SHA256SUMS
uv run --no-project --with matplotlib python plot.py
```

## 4. 可核验范围

数据来自同日三个测量归档中的原生报告、逐实例回放检查、清理记录、运行版本回读和单独跟踪。两张 CSV 保留重算性能指标所需的逐轮和逐请求字段。源报告和逐实例核验文件的原件摘要分别为 `source_json_sha256`、`source_replay_sha256`。环境记录的原件摘要见 evidence.json 的 environment。原件摘要用于与原归档对照，不能用它校验脱敏后的 CSV。

已去除具体网络地址、主机名、内部目录、原始实例 ID、认证信息及无关日志，保留同一实验内的模板和运行标识。未附原始 VMM 日志、逐实例清单、完整跟踪、内核包或镜像。读者可独立复算延迟、吞吐、方向和配对关系，无法仅凭本包重新执行逐实例归属审核、确认全部内核命中、还原主机或判定慢请求的根因。文件校验仅证明副本一致性。
