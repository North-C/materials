# 镜像 ext4 入共享卷、冷数据经灵衢互取：CubeSandbox 跨节点存储优化构想（待验证）

- 日期：2026-12-16
- 类型与状态：方案设计，草稿；尚未做 PoC，文中收益均未测量
- 对象与来源：CubeSandbox v0.9.0（`2e20c5e3`）与主干 `800f9d12`；外部链接访问日期 2026-12-16
- 目标读者：了解虚拟机和容器，但不熟悉 CubeSandbox、JuiceFS、跨节点快照和灵衢超节点的工程师

## 摘要

- **现状的问题**：CubeSandbox 的 JuiceFS 存储后端（`backend=jfs`，v0.8.0 引入，v0.9.0 仍是预览版）已经让沙箱可写层和内存快照在全集群只存一份，但沙箱的镜像内容（ext4 文件）仍由控制面预先推送到每个计算节点，N 个节点存 N 份。各节点的 JuiceFS 缓存互不共享，沙箱换到另一个节点启动时，缺的数据只能从对象存储 MinIO 拉取。官方测试中，跨节点首次从快照启动耗时 766.8 ms，同一节点缓存预热后为 199.5 ms；跨节点恢复暂停的沙箱耗时 1044.4 ms，本节点恢复为 390.6 ms（3 台 AMD EPYC 9754 云服务器，单并发）。
- **方案分两步**：第一步把镜像 ext4 也放进 JuiceFS 共享卷，节点直接映射使用，不再逐节点推送；这一步不依赖灵衢。第二步在每个计算节点的 JuiceFS 客户端和 MinIO 之间加一层"超节点适配层"（本地 S3 代理）：本节点缓存未命中时，先经灵衢（UB）总线向同一超节点内的其他节点取数据块，取不到再回源 MinIO；写入同步透传到 MinIO，成功后再异步推送给超节点内负责该数据块的节点。
- **上游已有相近实现**：2026-12-15 合入 CubeSandbox 主干、尚未发布的 [PR #2688](https://github.com/TencentCloud/CubeSandbox/pull/2688)，已经为另一个共享存储后端 Cubestor 实现了"ext4 作为集群共享只读卷"，思路与第一步相同；JuiceFS 后端还没有对应实现。v0.9.0 起一键部署默认启用 Cubestor，而 Cubestor 的共享层同样建在 JuiceFS + MinIO 之上，因此第二步可能也适用于 Cubestor，但两者读写方式不同，需要单独验证。对 Cubestor 来说，只有第二步是新增工作。
- **未确定的部分**：收益多大取决于 ext4 的大小、节点数，以及回源 MinIO 在跨节点耗时中的占比，这三项都没有测量；灵衢互取比普通以太网互取快多少也没有数据。第一步还有一个代价：ext4 从"提前下载好"变成"启动时按需读取"，冷读会落到沙箱启动路径上。第二步缺一个关键设计：适配层自身故障时如何回退。硬件上，UBSocket 只支持鲲鹏 920/950（aarch64），CubeSandbox 在 aarch64 上的支持情况也需确认。下一步需要项目负责人先决定目标后端（JuiceFS 还是 Cubestor），再按第 5 节的指标和建议目标做 PoC。

## 1. 背景

### 1.1 CubeSandbox、模板和快照

[CubeSandbox](https://github.com/TencentCloud/CubeSandbox) 是腾讯云开源的 AI Agent 沙箱服务，每个沙箱是一台轻量虚拟机（MicroVM），接口兼容 E2B。它的控制面组件 CubeMaster 负责调度和模板管理，每个计算节点上的 Cubelet 负责创建、暂停、恢复沙箱，VMM（基于 Cloud Hypervisor 的虚拟机监控程序）负责运行虚拟机。

官方测试中，在同一节点从模板启动一个沙箱约 160 ms（单并发），靠的是模板和快照。模板由一个容器镜像构建：系统先冷启动一台临时虚拟机，等应用就绪后把整台虚拟机的状态保存下来，包括内存和磁盘。之后创建沙箱时不再冷启动，而是从这份状态恢复。沙箱运行中也可以做快照，或者暂停后再恢复，保存的内容与模板相同。

一份模板或快照由四类数据组成：

| 数据 | 内容 | 在虚拟机里的角色 |
|---|---|---|
| 镜像 ext4 | 容器镜像各层合并后的文件，打包成 ext4 文件系统镜像 | 以 virtio-pmem 设备只读挂载，是 overlay 文件系统的下层。挂载时启用 DAX（直接访问）：虚拟机读文件时直接访问宿主映射过来的内存页，不经过虚拟机自己的页缓存 |
| 可写层盘 | 创建时是一个空的 ext4 文件，之后记录沙箱对文件系统的全部改动 | 以 virtio-blk 磁盘读写挂载，是 overlay 的上层 |
| 内存快照 | 就绪时刻的完整虚拟机内存 | 恢复时由 VMM 以写时复制方式映射 |
| 包元数据 | 目录信息、虚拟机配置、设备状态等小文件 | 恢复时读取 |

需要特别说明的是，CubeSandbox 文档和代码里把可写层盘叫作 "rootfs"，但它不含镜像内容。镜像内容只在 ext4 里。模板构建过程中 ext4 始终只读，应用启动时产生的改动全部写进可写层盘（证据见附录 B）。

### 1.2 为什么引入 JuiceFS

CubeSandbox 默认的 `xfs` 后端把上述数据存在节点本地的 XFS 磁盘上，用 XFS 的 reflink（只复制引用、不复制数据）在常数时间内克隆出新沙箱。代价是数据只在本节点可见：节点故障、维护或资源紧张时，沙箱无法换到别的节点恢复，只能重建。

v0.8.0 引入了 JuiceFS 后端（[PR #2085](https://github.com/TencentCloud/CubeSandbox/pull/2085)），目标是保留原有的文件操作方式，把本地文件系统换成全集群共享的文件系统。[JuiceFS](https://juicefs.com/docs/zh/community/introduction/) 是开源的 POSIX 兼容分布式文件系统：文件的元数据（目录树、文件由哪些数据块组成）存在 Redis 等元数据引擎里，文件数据切成数据块存进 MinIO、S3 等对象存储。因为元数据和数据分开，JuiceFS 上的 `copy_file_range` 只复制数据块引用，效果和 XFS 的 reflink 相同，CubeSandbox 的克隆逻辑几乎不用改。详细设计见 CubeSandbox 文档 [Cube + JuiceFS 跨机存储架构](https://github.com/TencentCloud/CubeSandbox/blob/master/docs/zh/architecture/juicefs-storage.md)。

v0.9.0（2026-12-11 发布）后，跨节点共享存储有两个后端可选：JuiceFS 和新增的 Cubestor，两者都是预览版。旧的 `s3` 后端（CubeS3lvol）在 v0.9.0 标记废弃，并在主干上移除（[PR #2745](https://github.com/TencentCloud/CubeSandbox/pull/2745)）。Cubestor 让沙箱运行时的读写留在本地磁盘，只把模板和快照发布后的完整数据放到共享层，而它的共享层默认也是一个 JuiceFS 卷（以 `--writeback=false` 挂载）。v0.9.0 的一键部署默认启用 Cubestor、不启用 JuiceFS 后端；模板默认仍使用 `xfs`，要跨节点使用需要创建时指定 `--backend jfs` 或 `--backend cubestor`。

### 1.3 JuiceFS 后端下各类数据的位置

下表列出 JuiceFS 后端（v0.9.0）中各类数据的存放位置和分发方式。

| 数据 | 存放位置 | 份数与分发方式 |
|---|---|---|
| 镜像 ext4 | 每个计算节点的本地 pmem 目录 | 每节点一份。TemplateCenter（控制面中负责构建镜像的组件）构建后作为一个完整对象上传到制品桶（默认在 MinIO 中，与 JuiceFS 使用的桶无关）；CubeMaster 再让每个节点全量下载并校验 sha256 |
| 可写层盘 | JuiceFS 共享卷 | 模板一份；每个沙箱用 `copy_file_range` 克隆一份，只复制引用。它是稀疏文件，只有写过的数据块占用空间 |
| 内存快照 | JuiceFS 共享卷 | 模板一份，全量导出，大小约等于沙箱内存规格 |
| 包元数据 | JuiceFS 共享卷 | 模板一份 |
| JuiceFS 本地缓存 | 每个节点本地磁盘，`raw/` 存读缓存（按最近最少使用淘汰，CubeSandbox 默认上限 100 GiB），`rawstaging/` 存尚未上传的写入数据 | 每节点独立，节点之间不共享 |

图 1 是 CubeSandbox JuiceFS 性能测试使用的 3 节点部署，也是本方案讨论的起点。图中没有画出镜像 ext4，因为它不经过 JuiceFS。

![图 1：JuiceFS 后端现状。两个计算节点把同一个 JuiceFS 卷挂载到同一路径，各自维护本地读缓存和写暂存；元数据存在控制节点的 Redis，数据块存在控制节点的 MinIO](fig-current-jfs.png)

*图 1：JuiceFS 后端现状（不含镜像 ext4 的分发路径）。数据块大小 1 MiB、lz4 压缩，是 CubeSandbox 一键部署格式化 JuiceFS 卷时的默认值。图中 shim 指 CubeShim，是 Cubelet 与 VMM 之间负责管理单个沙箱的进程；replica 指模板在各节点的副本记录。*

模板只在一个节点上构建：CubeMaster 按 CPU 特征和宿主内核版本把节点分组，每组挑一个节点构建，产物写进共享卷，同组其他节点直接使用（[PR #2215](https://github.com/TencentCloud/CubeSandbox/pull/2215)）。JuiceFS 默认以 `--writeback` 挂载，写入先落本地 `rawstaging/` 再异步上传。因此 Cubelet 要等本节点的待上传数据清空，才把模板或暂停包标记为可跨节点使用。

## 2. 问题

### 2.1 镜像 ext4 仍要逐节点全量复制

JuiceFS 后端让模板只构建一次，但镜像 ext4 仍要复制到每个节点。CubeMaster 代码注释写明 ext4 会预先缓存到模板分发范围内的每一个节点，JuiceFS 后端也不例外。新加入或恢复的节点还会由后台任务补推。如果某个节点没有提前拿到 ext4，它创建第一个沙箱时要在请求中同步下载完整文件。

这样做有两个原因。其一，VMM 需要以只读方式映射一个本地文件作为 ext4 设备。其二，恢复内存快照时，Cubelet 按本节点的配置重新组装设备列表，要求本节点有一份与构建时逐字节相同的 ext4。

代价随节点数 N 线性增长：每个模板占用 N 份 ext4 磁盘空间，从制品桶下载 N 次。本文没有测量 ext4 的大小和下发耗时，它们取决于镜像本身。

### 2.2 跨节点冷启动只能回源 MinIO

下文的"冷数据"指本节点缓存里还没有、必须从远端读取的数据块。同一份模板或快照虽然全集群可见，但每个节点的 JuiceFS 读缓存是独立的。沙箱第一次在某个节点恢复时，内存快照和可写层的数据块都要从 MinIO 拉取。这些数据块恰好可能已经在其他节点的缓存里，例如源节点刚写过。表 1 是官方性能测试中跨节点和本节点的对比。

*表 1：JuiceFS 后端跨节点与本节点耗时（单并发，各项为 10 个有效样本的平均值）*

| 场景 | 跨节点 | 对照 | 对照条件 |
|---|---|---|---|
| 从快照启动 | 766.8 ms（目标节点首次启动） | 199.5 ms | 同一目标节点缓存预热后 |
| 恢复暂停的沙箱 | 1044.4 ms | 390.6 ms | 在源节点恢复 |

数据来源：[CubeSandbox JuiceFS 多节点性能基准测试报告](https://cubesandbox.com/zh/blog/posts/2026-11-04-cubesandbox-juicefs-perf-benchmark)（2026-11-04）。测试环境为 3 台 AMD EPYC 9754、16 vCPU、32 GiB 的云服务器，CubeSandbox v0.8.0；Redis 和 MinIO 运行在控制节点上；JuiceFS 客户端 ce-v1.4.1，缓存上限 100 GiB；正式采样前先运行 3 批预热。报告说明，整套测试开始前清理过 JuiceFS 和系统页缓存，但样本之间没有再清理，因此"首次启动"不等于每个样本都在完全冷的缓存下测得。

跨节点多出的时间里，回源 MinIO 很可能占主要部分，CubeSandbox 架构文档也把它归因于目标节点缓存是冷的。但差值中还包括恢复后唤醒虚拟机的健康检查等步骤，报告没有拆分各部分的占比。

### 2.3 同一数据块被多个节点分别回源

由于缓存不共享，同一个数据块被 K 个节点读取时，MinIO 要分别提供 K 次。这一点由缓存结构直接决定，不需要测量。但 MinIO 出口带宽在多大规模下会成为瓶颈，本文没有数据。

## 3. 灵衢超节点是什么

灵衢（UnifiedBus，简称 UB）是华为提出的互联协议。按《基于灵衢的超节点参考架构白皮书》的定义，灵衢是"一种面向超节点的互联协议，将 I/O、内存访问和各类处理单元间的通信统一在同一互联技术体系"。超节点（SuperPoD）则是基于灵衢的计算系统架构：把 CPU、NPU、内存、存储等资源通过灵衢连接起来，池化后协同工作，"构建逻辑上的一台计算机"。

与以太网上的 TCP 相比，灵衢在超节点内提供全局统一的地址空间，支持两种访问方式：CPU 可以用普通的 load/store 指令同步访问其他节点的内存，也可以通过 URMA（UB Remote Memory Access）接口异步读写。公开资料只给出"微秒级响应、TB 级带宽"这类设计目标，没有给出实测延迟。

本方案用到的是 openEuler 操作系统项目开源的通信库 [ubs-comm](https://gitcode.com/openeuler/ubs-comm) 中的 UBSocket。它提供兼容 socket 的接口，让基于 TCP 的程序改走灵衢传输。按项目 README，UBSocket 依赖灵衢的 URMA 运行时，只能在鲲鹏 920/950（aarch64）上运行。方案第二步依赖这一点：节点之间互取数据块用的是普通 socket 通信，可以经 UBSocket 走灵衢。

公开资料：[灵衢官网](https://www.unifiedbus.com/zh)、[超节点参考架构白皮书](https://www.unifiedbus.com/api-server/web/v1/white-paper/zh/file/UB-SuperPoD-Architecture-White-Paper-zh.pdf/6.0.0)、[UB 内存池化与访问机制解读](https://www.unifiedbus.com/zh/news/large-scale-ai-cluster-memory-access-mechanism-technology)、[操作系统灵衢组件](https://www.unifiedbus.com/zh/software/ub-os-component)、[灵衢系统高阶服务软件架构参考设计](https://www.openeuler.org/projects/ub-service-core/white-paper/UB-Service-Core-SW-Arch-RD-2.0-zh.pdf)。

## 4. 方案

### 4.1 总览

方案分两步，第二步依赖灵衢硬件，第一步不依赖。图 2 用蓝色标出两步新增或改变的部分。

![图 2：方案示意。每个超节点计算节点新增两部分：① 共享卷内的单份镜像 ext4；② 超节点适配层（本地 S3 代理），两个节点的适配层之间经灵衢 UBSocket 互取数据块；元数据仍直连 Redis，只有读未命中的数据块才回源 MinIO，写入同步透传](fig-proposed-ub-adapter.png)

*图 2：方案示意（蓝色为新增或改变的部分）。计算节点按方案的目标硬件标为鲲鹏 920/950。cube-jfs 是 JuiceFS 卷在 MinIO 中使用的桶名；GC 指清理不再使用的 ext4。*

### 4.2 第一步：镜像 ext4 放进共享卷

TemplateCenter 构建出 ext4 后，把它写进 JuiceFS 共享卷，而不是只上传到制品桶。Cubelet 创建或恢复沙箱时，把共享卷里的 ext4 路径交给 VMM 映射，不再下载到本地。CubeMaster 去掉逐节点推送、后台补推和按节点清理。

这一步可行的依据是：VMM 以只读、写时复制的方式映射 ext4（`PROT_READ` + `MAP_PRIVATE`），虚拟机内以只读方式挂载；恢复时只要求 ext4 内容与构建时一致，不要求文件位于某个本地路径。内存快照已经是从 JuiceFS 上以同样方式映射的，但 ext4 是否也能稳定工作还需要验证（见第 5 节）。

这一步有明确的代价。现状下 ext4 在沙箱创建之前就已经下载到本地；改成从共享卷映射后，沙箱读到 ext4 的哪部分，就要在那时从 JuiceFS 读取，第一次读取可能要回源 MinIO。由于 DAX 不经过虚拟机页缓存，这部分延迟会直接计入沙箱启动和应用读文件的时间。换来的是磁盘空间和下载流量与节点数脱钩、新节点不必等待下载。两者孰轻孰重，取决于 ext4 的大小和沙箱实际读取的比例，需要 PoC 测量。

表 2 列出第一步需要改动和保持不变的部分。

*表 2：第一步的改动范围*

| 组件 | 改动 | 不变 |
|---|---|---|
| TemplateCenter | ext4 写入共享卷；调整"上报后删除本地副本"和"制品是否存在"的判断 | ext4 的构建方式和内容 |
| CubeMaster | 去掉 JuiceFS 模板的逐节点推送、后台补推、按节点清理和对应的放置记录 | 模板按 CPU 和内核分组构建 |
| Cubelet | 创建和恢复沙箱时引用共享卷中的 ext4，不再下载；ext4 所在的本地目录里还放着沙箱使用的内核文件（`<制品 ID>.vm`），需要给它另找位置 | 可写层盘、内存快照的存放与克隆 |
| VMM 与虚拟机 | 不改 | pmem 只读映射和 overlay 挂载方式 |

上游主干已经为 Cubestor 后端做了同样的事（[PR #2688](https://github.com/TencentCloud/CubeSandbox/pull/2688)，2026-12-15 合入，未发布）。在 Cubestor 下，ext4 以 `img-<制品 ID>` 为名导入 Cubestor 的共享层，由第一个构建节点导入，其他节点按需读取；CubeMaster 跳过逐节点推送，清理时分两轮执行。JuiceFS 后端的第一步应优先参考这个实现，而不是另起一套。如果最终目标后端是 Cubestor，第一步已经由上游完成，本方案只剩第二步。

### 4.3 第二步：超节点适配层

JuiceFS 访问对象存储的地址由格式化时的 `--bucket` 参数决定，它是一个 URL，例如 `http://<MinIO 地址>:9000/<桶名>`（见 [JuiceFS 对象存储配置 · MinIO](https://juicefs.com/docs/zh/community/reference/how_to_set_up_object_storage/#minio)）。第二步在每个计算节点上运行一个本地 S3 代理，并把 bucket 指向这个本机地址，不需要修改 JuiceFS 客户端。一个 CubeSandbox 集群可能包含多个超节点，也可能有不在超节点里的节点；适配层只在同一超节点的节点之间互取数据。

- **读**：JuiceFS 本地缓存未命中时，向代理请求数据块。代理按数据块对象名做一致性哈希，确定这个块归哪个节点负责，经 UBSocket 向该节点请求；该节点也没有时，由它回源 MinIO 并缓存。在负责节点的缓存未被淘汰、超节点成员不变、灵衢正常的情况下，一个数据块在超节点内只需从 MinIO 拉取一次。
- **写**：代理把写请求同步转发给 MinIO，MinIO 成功后才返回。CubeSandbox 判断数据可跨节点使用的依据是本节点待上传数据已清空，同步转发能保证这个判断仍然成立。上传成功后，代理再异步把这个数据块推送给负责它的节点缓存（写时预热）。没有这一步，负责节点通常不是写入的源节点，表 1 中"源节点暂停、换节点恢复"的第一次读取仍要回源 MinIO。
- **不变**：元数据请求仍直连 Redis；JuiceFS 客户端、挂载参数、CubeSandbox 的就绪判断都不变。跨超节点或灵衢异常时，代理直接访问 MinIO。

适配层缓存放在哪里有两种选择，尚未决定。一是适配层自建一块本地磁盘缓存，与 JuiceFS 的 `raw/` 读缓存会有重复占用。二是直接读取 JuiceFS 已有的 `raw/` 目录对外提供数据块：JuiceFS 在缓存目录里按对象名存放数据块，CubeSandbox 判断上传是否完成时就是按对象名查找 `rawstaging/`；这样源节点刚写过的块无需预热就能被其他节点读到，但适配层会依赖 JuiceFS 缓存目录的内部布局。写时预热的代价是每个新写入的数据块在超节点内多传一次。

节点之间互取数据块本身不依赖灵衢，用普通以太网也能做到。灵衢的作用是让互取的延迟和带宽好于访问 MinIO；公开资料没有给出实测延迟，PoC 需要加一组"以太网互取"的对照，才能分清收益来自共享缓存还是来自灵衢。

这一步加速的是所有经 JuiceFS 读取的冷数据，包括内存快照、可写层盘，以及第一步之后的 ext4。因为 Cubestor 的共享层也是 JuiceFS + MinIO，同一个代理可能也能用于 Cubestor；但 Cubestor 关闭了 `--writeback`，并显式同步数据，读写模式不同，需要单独验证。

### 4.4 数据路径前后对比

图 3 对比镜像 ext4 的分发路径。

```mermaid
flowchart LR
  subgraph 现状
    TC1[TemplateCenter 构建 ext4] --> B1[(制品桶 · MinIO)]
    B1 -->|全量下载| N1[节点 1 本地 ext4]
    B1 -->|全量下载| N2[节点 2 本地 ext4]
    B1 -->|全量下载| N3[节点 N 本地 ext4]
  end
  subgraph 第一步之后
    TC2[TemplateCenter 构建 ext4] --> V2[(JuiceFS 共享卷 · 单份)]
    V2 -->|按需读取数据块| M1[节点 1 VMM 映射]
    V2 -->|按需读取数据块| M2[节点 2 VMM 映射]
  end
```

*图 3：镜像 ext4 的分发路径。现状下每个节点各存一份完整文件；第一步之后只有一份，节点只读取用到的数据块。*

图 4 对比跨节点冷启动时一个数据块的读取路径。

```mermaid
flowchart LR
  subgraph 现状
    A1[目标节点 JuiceFS 客户端] -->|本地缓存未命中| S1[(MinIO)]
  end
  subgraph 第二步之后
    A2[目标节点 JuiceFS 客户端] -->|本地缓存未命中| P2[本机适配层]
    P2 -->|灵衢 UBSocket| O2[负责该块的节点]
    O2 -->|该节点也未命中| S2[(MinIO)]
    P2 -.->|跨超节点或灵衢异常| S2
  end
```

*图 4：跨节点冷启动时数据块的读取路径。第二步之后，超节点内已有的数据块经灵衢获取，只有超节点内都没有的块才访问 MinIO。*

### 4.5 与早期"超节点内多副本 + UB 按需加载"思路的关系

方案最初的设想是只解决 ext4 分发：在超节点内选 k 个节点（k ≥ 2）各存一份 ext4，其他节点运行一个 FUSE 服务，把 ext4 呈现为本地只读文件，缺页时经 UBSocket 按 1 MiB 块从这些节点拉取并缓存；更远的设想是用灵衢的内存借用（OBMM）直接映射对端内存。

最终方案保留了"按需读取、超节点内互取、异常时回退"这几点，改动在两处。第一，持久副本交给 JuiceFS 和 MinIO，不再自建 k 副本存储，所以不必处理副本节点故障时沙箱读不到 ext4 的问题。第二，加速点从 ext4 专用的 FUSE 服务移到 JuiceFS 与 MinIO 之间，同一套机制也能加速内存快照和可写层的冷读。基于内存借用的直接映射没有纳入本方案。

## 5. 待确认和风险

下表按"是否影响方案能否成立"排序。确定程度分四级：已证实（有代码或文档直接说明）、很可能（多项证据一致但未直接观测）、推测、未确认。

| 事项 | 说明 | 确定程度 | 如何确认 |
|---|---|---|---|
| ext4 放在 JuiceFS 上的缺页延迟 | 虚拟机以 DAX（直接访问）方式挂载 ext4：读文件时直接访问宿主映射过来的内存页，不再经过虚拟机自己的页缓存。因此 ext4 的每次冷读都会变成一次 JuiceFS 读取，延迟直接暴露给应用 | 未确认 | PoC 测虚拟机内随机读延迟和启动耗时 |
| 硬件与目标后端 | UBSocket 只支持鲲鹏 920/950；CubeSandbox 在 aarch64 上的支持情况、目标后端是 JuiceFS 还是 Cubestor 尚未确定 | 未确认 | 与项目负责人确认 |
| 适配层故障时的回退 | JuiceFS 只配置一个 bucket 地址，适配层因此成为每个节点数据路径上的单点：代理进程异常时 JuiceFS 无法访问对象存储。正文"灵衢异常时直接访问 MinIO"不覆盖代理自身崩溃的情况 | 已证实（风险存在），回退方案缺失 | 先设计进程守护、健康检查和切回直连 MinIO 的方式，再验证 |
| 写时预热的效果 | 第二步依赖写时预热，才能让"源节点暂停、换节点恢复"的首次读取不回源 MinIO；预热是异步的，恢复发生得太早时可能还没完成 | 推测 | PoC 测暂停后立即跨节点恢复的耗时 |
| 数据块写入后不再修改 | 适配层按对象名缓存、不做失效，前提是同名对象内容不会变。JuiceFS 文档说明重写会产生新的数据片段（slice）、碎片合并会生成新数据，但没有明确写"对象不可变" | 很可能 | 查阅 JuiceFS 源码中对象命名与删除逻辑 |
| 写入同步透传的代价 | 每次上传多一跳本机转发，可能拉长暂停后等待上传完成的时间 | 未确认 | PoC 对比上传耗时 |
| 控制面改造量 | 第一步涉及 TemplateCenter、CubeMaster、Cubelet 多处，还要兼容不使用 JuiceFS 的节点 | 已证实（范围），工作量未评估 | 参考 PR #2688 评估 |
| 访问 MinIO 的凭据 | JuiceFS 对请求签名，代理转发时是否需要重新签名、凭据放在哪里 | 未确认 | 原型实现时确定 |
| 节点增减时的数据块归属迁移 | 一致性哈希的成员变化会让部分块的负责节点改变，短时间内回源增加 | 推测 | 设计成员管理 |
| 已删除数据块的回收 | JuiceFS 删除或合并数据后，旧块在各节点适配层中的缓存需要按空间淘汰，不影响正确性 | 推测 | 设计适配层的淘汰策略 |

PoC 建议测量以下指标，每项在相同硬件和负载下对比改动前后，重复至少 5 次取中位数。第一项决定第二步是否值得做，应最先测。"建议目标"是本文提出的通过标准，依据是方案要让跨节点冷启动接近本节点热缓存水平，需要项目负责人确认。

| 指标 | 现有基线 | 建议目标（待确认） | 对应步骤 |
|---|---|---|---|
| 跨节点首次启动耗时中，回源 MinIO 所占的时间 | 未拆分 | 只测量，用于判断第二步的收益上限 | 第二步前 |
| 跨节点首次从快照启动耗时 | 766.8 ms（表 1，AMD EPYC 9754，需在鲲鹏上重测） | 不超过同一节点预热后耗时的 1.5 倍 | 第二步 |
| 跨节点恢复暂停沙箱耗时 | 1044.4 ms（表 1，同上） | 不超过本节点恢复耗时的 1.5 倍 | 第二步 |
| 灵衢互取与以太网互取的单块读取延迟（p50、p99） | 无 | 灵衢明显低于以太网，否则第二步不必依赖灵衢 | 第二步 |
| 新节点加入后创建第一个沙箱的耗时 | 无 | 不高于现状中 ext4 已下载好时的耗时 | 第一步 |
| 虚拟机内读取镜像文件的延迟（p50、p99） | 无 | 与 ext4 放在本地时相比，p99 增幅可接受（数值待定） | 第一步 |
| 模板从提交到就绪的耗时 | 无 | 不高于现状 | 第一步 |
| MinIO 出口流量（按模板数和节点数） | 无 | 只测量 | 第一步、第二步 |
| 暂停后等待上传完成的耗时 | 无 | 不高于现状 | 第二步 |

## 6. 链接

CubeSandbox（公开仓库 [TencentCloud/CubeSandbox](https://github.com/TencentCloud/CubeSandbox)）：

- [Cube + JuiceFS 跨机存储架构](https://github.com/TencentCloud/CubeSandbox/blob/master/docs/zh/architecture/juicefs-storage.md)（[文档站版本](https://cubesandbox.com/zh/architecture/juicefs-storage)）
- [JuiceFS 服务配置](https://github.com/TencentCloud/CubeSandbox/blob/master/docs/zh/guide/cross-node-snapshot/juicefs.md)（[文档站版本](https://cubesandbox.com/zh/guide/cross-node-snapshot/juicefs)）
- [跨机迁移说明](https://github.com/TencentCloud/CubeSandbox/blob/master/docs/zh/guide/cross-node-snapshot/requirements.md)
- [CubeSandbox JuiceFS 多节点性能基准测试报告](https://cubesandbox.com/zh/blog/posts/2026-11-04-cubesandbox-juicefs-perf-benchmark)（[仓库源文件](https://github.com/TencentCloud/CubeSandbox/blob/master/docs/zh/blog/posts/2026-11-04-cubesandbox-juicefs-perf-benchmark.md)）
- [Cubestor 存储架构](https://github.com/TencentCloud/CubeSandbox/blob/master/docs/zh/architecture/cubestor-storage.md)、[Cubestor 服务配置](https://github.com/TencentCloud/CubeSandbox/blob/master/docs/zh/guide/cross-node-snapshot/cubestor.md)
- 版本说明：[v0.8.0](https://github.com/TencentCloud/CubeSandbox/blob/master/docs/zh/changelog/v0.8.0.md)、[v0.9.0](https://github.com/TencentCloud/CubeSandbox/blob/master/docs/zh/changelog/v0.9.0.md)
- 相关 PR：[#2085 JuiceFS 后端](https://github.com/TencentCloud/CubeSandbox/pull/2085)、[#2169 ext4 预推到各节点](https://github.com/TencentCloud/CubeSandbox/pull/2169)、[#2199 全集群共享命名空间](https://github.com/TencentCloud/CubeSandbox/pull/2199)、[#2215 按 CPU 和内核分组构建](https://github.com/TencentCloud/CubeSandbox/pull/2215)、[#2688 Cubestor 共享只读 ext4](https://github.com/TencentCloud/CubeSandbox/pull/2688)、[#2745 移除 s3 后端](https://github.com/TencentCloud/CubeSandbox/pull/2745)

JuiceFS 与 MinIO：

- [JuiceFS 简介](https://juicefs.com/docs/zh/community/introduction/)
- [JuiceFS 技术架构 · JuiceFS 如何存储文件](https://juicefs.com/docs/zh/community/architecture/)
- [JuiceFS 缓存 · 客户端写缓存](https://juicefs.com/docs/zh/community/guide/cache/#client-write-cache)、[缓存位置](https://juicefs.com/docs/zh/community/guide/cache/#cache-dir)
- [JuiceFS 对象存储配置 · MinIO](https://juicefs.com/docs/zh/community/reference/how_to_set_up_object_storage/#minio)
- [MinIO 开源仓库](https://github.com/minio/minio)（MinIO 官方文档站 [docs.min.io](https://docs.min.io/) 目前只收录商业版 AIStor 的文档）

灵衢与 UBSocket：见第 3 节末尾，另有 [ubs-comm 的 GitHub 镜像](https://github.com/openeuler-mirror/ubs-comm)。

## 附录 A：方案演进过程中的 PPT

以下文件由作者保存，未公开发布，需要时向作者索取。均为单页 PPT，按时间排列（2026-12-08）：

| 文件名 | 内容 |
|---|---|
| CubeSandbox-UB-ext4制品共享方案.pptx | 早期思路评估：超节点内 k 副本 + UB 按需加载，只针对 ext4 |
| CubeSandbox-JuiceFS-超节点适配层方案.pptx | 初版：现状架构图与加入超节点适配层后的对比 |
| CubeSandbox-JuiceFS-超节点适配层方案-v3.pptx | 细化版：按组件列出改动，按数据类型列出收益和 PoC 指标 |
| CubeSandbox-JuiceFS-超节点适配层方案-v4.pptx | 最终版：每部分精简为两三句话，图与本文图 1、图 2 相同 |

## 附录 B：代码依据

本文对代码行为的描述来自 CubeSandbox [v0.9.0](https://github.com/TencentCloud/CubeSandbox/tree/v0.9.0) 标签（`2e20c5e3`），Cubestor 共享 ext4 部分来自主干提交 `800f9d12`（2026-12-16）。

| 描述 | 代码位置 |
|---|---|
| ext4 预先缓存到每个范围内节点，JuiceFS 后端也不例外 | [distribution.go#L243](https://github.com/TencentCloud/CubeSandbox/blob/v0.9.0/CubeMaster/pkg/templatecenter/distribution.go#L243) |
| 模板创建步骤：先下发 ext4，再构建模板 | [remote_build_resume.go#L429](https://github.com/TencentCloud/CubeSandbox/blob/v0.9.0/CubeMaster/pkg/templatecenter/remote_build_resume.go#L429) |
| 节点下载 ext4：先用对象存储预签名地址，失败再回退到 CubeMaster，校验 sha256 | [ext4image/utils.go#L151](https://github.com/TencentCloud/CubeSandbox/blob/v0.9.0/Cubelet/internal/cube/server/images/ext4image/utils.go#L151) |
| s3 制品存储模式下，TemplateCenter 上报后删除本地 ext4 | [build.go#L463](https://github.com/TencentCloud/CubeSandbox/blob/v0.9.0/CubeTemplateCenter/pkg/build/build.go#L463) |
| VMM 以只读、写时复制方式映射 pmem 文件 | [device_manager.rs#L2825](https://github.com/TencentCloud/CubeSandbox/blob/v0.9.0/hypervisor/vmm/src/device_manager.rs#L2825) |
| 恢复时按本节点配置重新组装 pmem 设备 | [sb.rs#L1213](https://github.com/TencentCloud/CubeSandbox/blob/v0.9.0/CubeShim/shim/src/sandbox/sb.rs#L1213) |
| 可写层盘：空文件格式化为 ext4，只建空目录 | [shell.go#L68](https://github.com/TencentCloud/CubeSandbox/blob/v0.9.0/Cubelet/storage/shell.go#L68) |
| 虚拟机内用可写层盘的 `upper`、`work` 目录作为 overlay 上层 | [rpc.rs#L2454](https://github.com/TencentCloud/CubeSandbox/blob/v0.9.0/agent/src/rpc.rs#L2454) |
| 跨节点就绪判断：等待本节点待上传数据清空 | [jfs_remote.go#L27](https://github.com/TencentCloud/CubeSandbox/blob/v0.9.0/Cubelet/storage/jfs_remote.go#L27)、[appsnapshot.go#L640](https://github.com/TencentCloud/CubeSandbox/blob/v0.9.0/Cubelet/services/cubebox/appsnapshot.go#L640) |
| JuiceFS 卷格式化参数：数据块 1 MiB、lz4 | [cube-jfs/init.sh#L96](https://github.com/TencentCloud/CubeSandbox/blob/v0.9.0/deploy/one-click/scripts/cube-jfs/init.sh#L96) |
| JuiceFS 默认挂载参数 | [cube-jfs-mount.sh#L65](https://github.com/TencentCloud/CubeSandbox/blob/v0.9.0/deploy/one-click/scripts/systemd/cube-jfs-mount.sh#L65) |
| 一键部署默认启用 Cubestor、不启用 JuiceFS 后端，Cubestor 以 `--writeback=false` 挂载 | [env.example#L274](https://github.com/TencentCloud/CubeSandbox/blob/v0.9.0/deploy/one-click/env.example#L274)、[#L307](https://github.com/TencentCloud/CubeSandbox/blob/v0.9.0/deploy/one-click/env.example#L307)、[#L345](https://github.com/TencentCloud/CubeSandbox/blob/v0.9.0/deploy/one-click/env.example#L345) |
| Cubestor 跳过逐节点推送，ext4 作为共享只读卷导入 | [distribution.go#L281](https://github.com/TencentCloud/CubeSandbox/blob/800f9d1231c9eaa62b8ce1e8a634e7740c820599/CubeMaster/pkg/templatecenter/distribution.go#L281)、[hybrid_image.go#L28](https://github.com/TencentCloud/CubeSandbox/blob/800f9d1231c9eaa62b8ce1e8a634e7740c820599/Cubelet/storage/hybrid_image.go#L28) |

图 1、图 2 由 PPT 生成脚本中的同一份图形数据渲染，节点名称改为机型。图 1 中 MinIO 的说明由 PPT 中的"数据块对象 ≤ 4 MiB"更正为"1 MiB · lz4"，与 CubeSandbox 一键部署的格式化参数一致。
