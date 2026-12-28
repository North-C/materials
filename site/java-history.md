# Java 离线回放的旧基线为何被替代

## 哪些数字不能再用

2026 年 12 月 26 日的[修订记录](../ai_sandbox/cubesandbox/perf/reports/java-replay-offline-arm-a-x86-b-20261224/README.md#修订记录)替代了绑核的 JDBC 单沙箱对照。宿主机 Bash 的登录脚本也会增加每条命令的耗时，该批裸机数据退出基线。需要同一设置的结果时，请用[不绑核、采用镜像 Bash 的单实例对照](../ai_sandbox/cubesandbox/perf/reports/java-replay-offline-arm-a-x86-b-20261224/README.md#同一设置对照arm-机型-a-不绑核)。

[已撤下的对比](../ai_sandbox/cubesandbox/perf/reports/java-replay-offline-arm-a-x86-b-20261224/README.md#已撤下的对比)包括两机单沙箱、x86 单沙箱与裸机、384 槽混合回放以及两个历史附录。前两项超出了采样可比范围，其余缺少工作量一致的证据。本站不将这些历史值列为有效结果。

## 还能核对什么

同机记录见 [density-bench 数据集](https://github.com/North-C/density-bench/tree/main/datasets/arm-a-java-quota-20261225)。两机裸机对照只提供[汇总表](../ai_sandbox/cubesandbox/perf/reports/java-replay-offline-arm-a-x86-b-20261224/data/aligned/single.csv)。复现步骤仅在 [java-replay-bench 指南](https://github.com/North-C/java-replay-bench/blob/main/docs/reproduction-guide.zh-CN.md) 维护。
