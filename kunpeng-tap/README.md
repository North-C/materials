# Kunpeng TAP 专题资料

本目录收录 Kunpeng TAP（Kunpeng Topology-Affinity Plugin，节点级拓扑感知容器资源分配组件）相关的测试指南、部署说明与验收材料。

## 文档索引

| 文档 | 日期 / 版本 | 类型 | 验证状态 | 说明 |
| --- | --- | --- | --- | --- |
| [双版本手工命令行测试指南](kunpeng-tap-v02-v03-test-guide-20261217.md) | 2026-12-17 / `release-0.2`、`release-0.3`（NRI） | 指南 | 已完成 `bash -n` 语法校验、脱敏自查与两轮冷读评审；测试方法与示例输出对照鲲鹏 920（`Kubernetes v1.28.7` + `containerd v1.7.11`）实机验证记录整理 | 覆盖源码获取、编译、镜像准备、部署接入、退出与 Job `Completed` 保留期释放、插件重启及单节点 100/96 Pod 高密度恢复全流程 |

## 相关历史资料

- 架构草图：[TAP plugin 图稿](../tap-plugin.excalidraw)
