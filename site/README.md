# Materials 中文本地站

2026-12-28 · 维护指南与收录说明 · 已核对本地构建、中文搜索和阅读路径

站点从原目录读取 349 篇 Markdown 和 40 个配套文件，加上[旧基线更正说明](java-history.md)，可搜索 350 篇文章。其中 151 篇按审阅结果省略了环境信息、标识或操作片段。原报告、脚本和校验清单都留在原位。站点副本用于查阅，核对字节和复算时请使用原目录。

## 启动与重建

在仓库根目录执行。首次在 macOS 上需要 Git、Python 3.10 或更高版本、系统自带的下载和解包工具及 GitHub 访问。运行 [setup.sh](setup.sh) 下载并校验 [Hugo 0.173.2](https://github.com/gohugoio/hugo/releases/tag/v0.173.2) 和 [OINK 1.9.2](https://github.com/pgsty/oink/tree/b2a387111d2bf8b5f3a4d42c37cad6adf827d335)（2026-12-28 核对），只解包到站点目录。依赖就绪后可以离线构建。

```sh
sh site/setup.sh
python3 site/build.py
python3 site/preview.py 18327
```

打开 [本机预览](http://127.0.0.1:18327/)。用 Ctrl+C 停止该进程。预览运行时只需另开终端执行第二条命令并刷新页面。[预览服务](preview.py)仅在本机提供生成目录，浏览器每次请求都会先核对缓存。若此前打开的标签页仍显示平铺列表，可直接打开[技术知识分组页](http://127.0.0.1:18327/knowledge/?view=topics)。端口已占用时请另选空闲端口，同时调整 [hugo.yaml](hugo.yaml) 的 baseURL。

## 从问题进入

| 问题 | 阅读顺序和证据边界 |
| --- | --- |
| 哪个 Java 结果仍可引用？ | [主报告](../ai_sandbox/cubesandbox/perf/reports/java-replay-offline-arm-a-x86-b-20261224/README.md) → [简报](../ai_sandbox/cubesandbox/perf/reports/java-replay-offline-arm-a-x86-b-20261224/report/java-performance-brief.md) → [依赖](../ai_sandbox/cubesandbox/perf/reports/java-replay-offline-arm-a-x86-b-20261224/DEPENDENCIES.md)。同机对照可看 [density-bench 逐次记录](https://github.com/North-C/density-bench/blob/f5f02530c8712a6e29edc193df169dc4ffac7f9a/datasets/arm-a-java-quota-20261225/runs.csv)。跨机裸机对照只有汇总。12 月 24 日的指南参考值使用另一批条件，只能核对耗时数量级。操作步骤仅在 [java-replay-bench](https://github.com/North-C/java-replay-bench/blob/main/docs/reproduction-guide.zh-CN.md) 维护。 |
| 哪些机制需要先学？ | [ARM64 阅读地图](../virtualization/arm64_KVM学习阅读地图.md) → [KVM/QEMU](../kvm/) → [virtio 规范](../virtualization/virtio/virtualization_virtio规范阅读笔记.md)。手册和外站插图不在本地站内。 |
| 平台的快照语义是否相同？ | [全景](../ai_sandbox/micro-vm-analysis/vm-design-landscape-overview.md) → [运行时快照](../ai_sandbox/cubesandbox/snapshot-runtime-deep-dive.md) → [平台对照](../ai_sandbox/micro-vm-analysis/snapshot-restore-cross-project.md)。兄弟项目的源码没有随仓库提供。 |
| 如何选择启动计时方法？ | [Kata 基础流程](../kata-startup-latency-lite/README.md)、[直接 CRI](../kata-startup-latency-direct-lite/README.md)、[直接 CRI 加 Nydus](../kata-startup-latency-direct-nydus-lite/README.md) 的路径不同，分别统计。 |
| Kunpeng TAP 两版本怎么验收？ | [构建指南](../ai_sandbox/kata-containers/kunpeng-tap-pcore-biding-binary-and-image-build-guide.md) → [双版本手工测试](../kunpeng-tap/kunpeng-tap-v02-v03-test-guide-20261217.md)。release-0.2 的 CRI 代理与 release-0.3 的 NRI 分开核对，指南未在建站时执行。 |
| 哪些特性已经进入具体版本？ | [CubeSandbox 版本演进](../ai_sandbox/cubesandbox/version-evolution/cubesandbox-v0.5.1-to-v0.7.1-evolution.zh-CN.md) → [跨项目观测与故障诊断](../ai_sandbox/micro-vm-analysis/observability-diagnostics-cross-project.md)。[JuiceFS 适配方案](../ai_sandbox/cubesandbox/design-proposals/juicefs-ub-adapter-20261216/README.md)仍是草稿，未测量预期收益。 |
| 恢复故障应该看哪份结论？ | [后续修正](../ai_sandbox/cubesandbox/bug-fixes/CUBESANDBOX_ARM64_VGIC_AP1R_NMI_ACTIVE_ROOTCAUSE_AND_FIX_20260731.md) → [析因实验](../ai_sandbox/cubesandbox/bug-fixes/analysis/arm64-vgic-ap1r-nmi-active-20260731/EXPERIMENT_DESIGN_AND_ANALYSIS_CHAIN.md) → [多规格验证](../ai_sandbox/cubesandbox/debug/arm64-vgic-ap1r-nmi-active-20260806/REPORT.zh-CN.md)。历史归档保留早期解释。 |

2026-12-28 按上述数据集的 `runs.csv` 筛选 `policy=quota`、`phase=measure`、`valid=True`，只保留 native 和 sandbox。按任务和环境各取 6 次 `command_s` 的中位数。用单沙箱除以裸机再减 1，得到 JDBC 15.84%、OpenRefine 10.58%，与[同机汇总](../ai_sandbox/cubesandbox/perf/reports/java-replay-offline-arm-a-x86-b-20261224/data/aligned/same_setting.csv)一致。另核对了主报告的 19 项校验、汇报图表和[复现指南](https://github.com/North-C/java-replay-bench/blob/5c7c0e28ba8ff1a08340cb134f18be72ffc76ff1/docs/reproduction-guide.zh-CN.md)入口。未重跑实验、核验未公开的跨机样本或逐项审计图表外的历史结论。

## 收录与排除

基线为 [North-C/materials 的 f60b536](https://github.com/North-C/materials/tree/f60b5360c3137f9817ba6f3f937b6e3cd0672509)。下面的统计使用这次复核后的[收录清单](catalog.tsv)和[判定方法](build.py)，按基线原件计数。后增的更正说明和站点自身文件不计入基线。

### 在本机查询原路径

从仓库根目录运行第一条命令查看汇总。第二条命令会在终端等待输入一条仓库相对路径，输入时不回显。结果是站内地址、专题与状态，或原件留在仓库的具体理由。没有地址的记录不会被当成网页。省略版本时查看当前提交。

~~~sh
python3 site/build.py inventory f60b536
python3 site/build.py inventory f60b536 --lookup
~~~

例如输入 `kunpeng-tap/kunpeng-tap-v02-v03-test-guide-20261217.md`，可查到 [双版本指南](http://127.0.0.1:18327/practice/kunpeng-tap/)。批量核对时可用标准输入逐行传递路径，结果按输入顺序返回。不要将原路径、排除清单或查询记录导入公开索引。查询依据当前维护的清单，版本参数限定要对账的 Git 树。对未登记正文，基线复核后新增或改写的内容会单列“需人工判定”。如果本机缺少基线 Git 对象，排除原因不能完整还原，未确认项也保留在该组。

### 487 份 Markdown 的去向

| 复核前分组 | 份数 | 新增收录 | 处理依据 |
| --- | ---: | ---: | --- |
| 已收录 | 143 | 0 | 原入口保留，补充关联阅读。 |
| 待审正文 | 196 | 173 | 新增 12 篇知识、40 篇研究、16 篇实验、51 篇实践、54 篇历史。其余 23 份含逐轮输出 7、现场材料 5、派生表 3、占位 3、来源说明 2、导航 1、冻结副本 1、片段 1。 |
| 目录说明 | 26 | 12 | 将有实质内容的设计、方法、结果或证据说明独立收录。13 份只作导航，1 份随环境快照留存。 |
| 逐轮记录 | 30 | 2 | SWE 两份分别说明整批结果与取证方法。其余 28 份与上面的 7 份均为采集器单轮输出。 |
| 样本目录 | 68 | 16 | 保留基线、失败案例、诊断清单和采集方法。其余 52 份为分类字段、填表说明和未采集的模板。 |
| 根目录及运维、机器记录 | 15 | 3 | 保留工程实践与资源隔离材料。部署现场、工作备忘、书签和残篇保留原件。 |
| 同对象副本 | 7 | 0 | 6 份没有可读正文，1 份 Kata 架构与已收录原文相同。E2B 两版内容不同，均在专题研究中，平台目录版多第 4.4 节。 |
| 仓库规范 | 2 | 0 | 供作者维护使用。 |

合计新增 206 篇，基线共收录 349 篇。另有 138 份未入站，其中样本配套 52、逐轮证据 35、导航 15、占位 12、环境与工作记录 11、片段 4、派生表 3、规范 2、来源说明 2、相同正文 1、冻结副本 1。当前基线没有去向未定的条目。“待核”只说明内容还没有独立验证，与能否展示分开判断。

### 4,301 个跟踪文件的合计

| 基线去向 | 份数 | 边界 |
| --- | ---: | --- |
| 站内正文 | 349 | 技术知识 53、专题研究 92、性能实验 33、实践手册 99、历史归档 72。 |
| 站内附件 | 40 | 17 个 CSV、13 个 PNG、9 个 SVG、1 个 PDF。Java 演示文稿指向固定版本的 Materials。JuiceFS 现状图含部署路径，站内只展示提案图。 |
| 原仓留存的 Markdown | 138 | 用上述查询命令核对每项原因。 |
| 日志与压缩包 | 1,156 | 未展示原始输出。 |
| 脚本与构建材料 | 199 | 运行器、补丁与构建文件保留在原目录。 |
| 其他图稿与导出件 | 276 | 图源或未经逐件核准的附件。 |
| 缺失附件 | 26 | 6 个 PDF 只有 Git LFS 指针，20 个 PNG 实为 HTML。 |
| 其他环境与工作记录 | 3 | 机器记录、运维附件和未整理笔记。 |
| 数据和配套文件 | 2,114 | 包括运行元数据、退出码、校验清单与未审表格。 |
| **合计** | **4,301** | **389 个原件提供阅读副本，3,912 个只留在原仓。** |

原库按 Markdown 行内相对引用核对，81 篇有 1,139 处不能直接对应跟踪树中的目标。包括跨项目兄弟路径 685 处、远端结果目录 269 处、证据目录 22 处、其余 163 处。排除了 URL、本机绝对路径、页内锚点、围栏代码及一处非路径表达式。这些是复核线索，不能当成站内断链数。站内仅将核实过的目标做成链接，其余以文字说明缺口。

## 增删改文章

1. 在所属专题维护唯一的原文及其 README。按仓库规范确认适用范围、来源、修订关系和可公开内容。新增文件先用 `git add -- <文件>` 单独纳入跟踪，只有加入清单才会展示。
2. 审阅正文、代码、链接、图片和附件元数据。排除私密笔记、凭据、内部地址、机器标识及未检查的证据。使用 `shasum -a 256 <文件>` 获取摘要。清单以制表符分隔，依次为稳定路由、专题、状态、短标题、仓库相对路径、摘要。路由以 `knowledge/`、`research/`、`experiments/`、`practice/` 或 `archive/` 开头，后接小写英文、数字和连字符。附件用 `files/文件名`，专题、状态、标题留空，逐件登记。可选的第七列 `omit` 使用从 1 开始的原文行号，例如 `12,21-25`。仅用于去掉不能随阅读副本展示的整行。修改正文后先重审行号，再更新摘要。文件名本身有机器标识时，来源用 `git:` 加暂存对象的完整 ID，站内不显示原路径。
3. 设计未落地用“草稿”，未独立核对用“待核”。“已验证”必须说明核对对象、条件和证据。“被替代”链接更正及有效依据，“归档”保留旧条件。同专题自动互链。需要补充范围或跨专题指引时维护[阅读说明](data/reading.yaml)。最近更新按可见的 Git 提交日期排列，浅克隆边界或未提交文件没有可靠日期时显示待核。
4. 修改原文后需复核并更新摘要。撤下时删除清单行，检查首页和阅读说明中的专门入口。重建后确认正文、栏目、相关条目、搜索、图片和下载均符合预期。提交只选原文、索引与必要配置。

构建脚本把审核通过的正文和附件写入临时目录，为无前置信息的原文补充站点标题、状态和链接，按清单省略指定行，遮盖地址、模板与进程标识，移除 SVG 的远程字体引用。Hugo 和 OINK 从该目录生成网页和两份搜索索引。单独挂载整个资料目录会同时带入未审的相邻文件，也无法解决现有本机引用。未生成订阅、原文导出或站点地图。摘要锁定审阅过的字节，不能代替人工检查。

## 复查生成物

```sh
python3 site/themes/oink/bin/check-output-security.py --public site/.local/public --base-url http://127.0.0.1:18327/
```

2026-12-28 验收覆盖 356 个 HTML 页面、两份搜索索引和 40 个资料附件。全文索引含 350 篇文章，标题索引另含 5 个栏目。按 4,301 条原路径逐项查询，核对站内去向和排除原因。桌面及 390 像素窄屏实走新增路径、版本锚点、提案图与搜索结果，并核对 Java 指南提示。外部链接未全部联网复核。本站仅供本机预览。
