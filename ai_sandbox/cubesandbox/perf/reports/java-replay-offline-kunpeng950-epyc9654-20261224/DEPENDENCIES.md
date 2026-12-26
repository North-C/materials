# Java 离线回放的依赖清单

日期：2026-12-24。本页列出[两机耗时对比](README.md)所用的软件版本、内容校验值和获取方式。本目录和运行器仓库都不托管 JDK、依赖包、应用源码包或镜像。

## 获取状态

| 依赖 | 用途 | 状态 |
| --- | --- | --- |
| [java-replay-bench](https://github.com/North-C/java-replay-bench/tree/96b5129607a1e6fefe879cbeb16207f74c61e2a2) | 回放脚本、精简轨迹、校验清单 | 已公开，提交 `96b5129` |
| 毕昇 JDK 原包 | 编译与运行 | 可从[华为官方目录](https://repo.huaweicloud.com/kunpeng/archive/compiler/bisheng_jdk/)下载 |
| 两个双架构回放镜像 | 提供源码、Maven、本地依赖仓库和沙箱环境 | 已在 Docker Hub 公开。2026-12-24 11:54（北京时间）匿名回读清单通过 |
| `inputs-common.tar.zst` | 无法使用镜像时的离线输入 | 未公开，仅保留校验值 |

镜像的验证分为两部分：

- **公网清单**：不登录账号，读取两个标签的索引和 4 个平台清单，摘要全部与 `images.lock` 及实测镜像一致。每个标签都包含 linux/arm64 和 linux/amd64。
- **镜像内容**：在两种架构的测试机上，从本地镜像仓库按相同摘要完整提取输入，两项任务的裸机冒烟回放均通过。

尚未从公网完整重拉镜像层并回放。请按摘要拉取，不要用同名标签的其他版本代替。

## 软件版本

| 组件 | 版本 |
| --- | --- |
| Maven | 3.9.16 |
| JDBC 任务的默认 JDK | 毕昇 JDK 17.0.19+13 |
| 两项任务运行 Maven 的 JDK | 毕昇 JDK 21.0.11+13 |
| 宿主工具 | Python 3.11.6、Bash 5.2.15、Git 2.43.0、glibc 2.38 |
| 沙箱调用端 | cubesandbox 0.7.3、httpx 0.28.1、requests 2.34.2 |

| 任务 | 上游源码提交 | 轨迹步数 | 本地仓库 JAR 数 |
| --- | --- | ---: | ---: |
| JDBC #1838 | [microsoft/mssql-jdbc `7ffc2f0`](https://github.com/microsoft/mssql-jdbc/tree/7ffc2f0b5c7b88269c7603f5e3faeb1470fd44ea) | 56 | 215 |
| OpenRefine #6161 | [OpenRefine/OpenRefine `307d8bf`](https://github.com/OpenRefine/OpenRefine/tree/307d8bf9147c1fb41b8013efb5fe14d9cb490277) | 49 | 433 |

Maven 离线模式由测试用户的 `~/.m2/settings.xml` 启用，轨迹中的命令保持不变。该设置不会下载缺失的依赖，依赖必须事先放入本地仓库。

```xml
<settings xmlns="http://maven.apache.org/SETTINGS/1.2.0">
  <offline>true</offline>
</settings>
```

## 镜像引用

标签为 `xdlyqdocker/java-replay-jdbc:offline-v1` 和 `xdlyqdocker/java-replay-openrefine:offline-v1`。实测使用下列平台镜像，与运行器仓库的 `images.lock` 一致。

| 标签 | 多架构索引摘要 |
| --- | --- |
| `java-replay-jdbc:offline-v1` | `sha256:54eb1ee5c543aedc84e08004b5dce20342371bb6d8e4f3e93d490e2a836841f4` |
| `java-replay-openrefine:offline-v1` | `sha256:e45140ea099d016eec34430888810c536b17d1ceafe0bed0b12a919e8fd4d573` |

| 任务 | 架构 | 平台镜像摘要 |
| --- | --- | --- |
| JDBC | linux/arm64 | `sha256:b7c62d743e977bfc42f53e79e0a9f818a9b60d9465bbce1a38733b18510fa99c` |
| JDBC | linux/amd64 | `sha256:afa742a428ede8836e57916bede17eff536d462ed0a963ad0797fec54aa32020` |
| OpenRefine | linux/arm64 | `sha256:7c8ca59e1e7bddfdf687f6291731ba7a6fbb7cf76721010f4b0f88b8dd1ecd0e` |
| OpenRefine | linux/amd64 | `sha256:e0180de93d1820efa7266cd3a22d54b6c46b676d30219d915145543582f5c201` |

## 文件校验值

下表为 SHA-256。JDK 文件名可直接拼接到上述华为官方目录之后。

| 文件 | SHA-256 |
| --- | --- |
| `bisheng-jdk-17.0.19-b13-linux-aarch64.tar.gz` | `fdf93e97f5ae5d22adb4d1ebee5a2abf86f15de52e4a12d5c0da4efc16ba314d` |
| `bisheng-jdk-17.0.19-b13-linux-x64.tar.gz` | `f719291a42f944d2b32bbfde91e1db977b5d757a027a91e77f52a85608d21bd2` |
| `bisheng-jdk-21.0.11-b13-linux-aarch64.tar.gz` | `dfecb6b8708987905151dd4d5b3e24dc9ebee6a4f0b0664fcd73bf4eaef42441` |
| `bisheng-jdk-21.0.11-b13-linux-x64.tar.gz` | `6b56c3695fa840f91cbf82499b655be6e15dfd40802d849ac9963bd86cc84f78` |
| `inputs-common.tar.zst` | `8ae4f5457625d15c51e70880c327828b52f70109060cf685514ac8b9fa664495` |

轨迹、参考补丁和源码目录的校验值见[复现指南附录](https://github.com/North-C/java-replay-bench/blob/main/docs/reproduction-guide.zh-CN.md#附录--归档实验的内容校验值)，以及运行器仓库的 `workload.sha256`、`expected.json` 和 `trees.sha256`。各上游软件适用各自的许可。
