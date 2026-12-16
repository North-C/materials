# CubeSandbox 方案设计

[返回 CubeSandbox](../README.md)

本目录收录尚未实现、或尚未验证的 CubeSandbox 改进方案：写明背景、要解决的问题、设计思路，以及待确认的事项和风险。方案中的收益在做 PoC 之前都只是预期，不是测试结果；做过 PoC 后，测试报告放到 [benchmark](../benchmark/README.md) 或 [perf](../perf/README.md)，并从对应方案链接过去。

| 方案 | 日期 | 状态 | 内容 |
| --- | --- | --- | --- |
| [镜像 ext4 入共享卷、冷数据经灵衢互取](juicefs-ub-adapter-20261216/README.md) | 2026-12-16 | 草稿，未做 PoC | 针对 JuiceFS 后端（v0.9.0）：把镜像 ext4 放进共享卷，免去逐节点下发；在 JuiceFS 与 MinIO 之间加超节点适配层，未命中的数据块经灵衢 UBSocket 在超节点内互取。附风险清单和 PoC 指标 |
