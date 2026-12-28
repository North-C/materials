# Materials 中文本地站

2026-12-28 · 维护指南与收录说明 · 已核对本地构建、中文搜索和阅读路径

站点从原目录读取 143 篇 Markdown 和 28 个配套文件，加上[旧基线更正说明](java-history.md)，可搜索 144 篇文章。原报告、脚本和校验清单都留在原位。站点副本用于查阅，核对字节和复算时请使用原目录。

## 启动与重建

在仓库根目录执行。首次在 macOS 上需要 Git、Python 3.10 或更高版本、系统自带的下载和解包工具及 GitHub 访问。运行 [setup.sh](setup.sh) 下载并校验 [Hugo 0.173.2](https://github.com/gohugoio/hugo/releases/tag/v0.173.2) 和 [OINK 1.9.2](https://github.com/pgsty/oink/tree/b2a387111d2bf8b5f3a4d42c37cad6adf827d335)（2026-12-28 核对），只解包到站点目录。依赖就绪后可以离线构建。

```sh
sh site/setup.sh
python3 site/build.py
python3 -m http.server 18327 --bind 127.0.0.1 --directory site/.local/public
```

打开 [本机预览](http://127.0.0.1:18327/)。用 Ctrl+C 停止该进程。预览运行时只需另开终端执行第二条命令并刷新页面。端口已占用时请另选空闲端口，同时调整 [hugo.yaml](hugo.yaml) 的 baseURL，保留回环绑定。只提供生成目录，切勿在仓库根目录直接启动文件服务。

## 从问题进入

| 问题 | 阅读顺序和证据边界 |
| --- | --- |
| 哪个 Java 结果仍可引用？ | [主报告](../ai_sandbox/cubesandbox/perf/reports/java-replay-offline-arm-a-x86-b-20261224/README.md) → [简报](../ai_sandbox/cubesandbox/perf/reports/java-replay-offline-arm-a-x86-b-20261224/report/java-performance-brief.md) → [依赖](../ai_sandbox/cubesandbox/perf/reports/java-replay-offline-arm-a-x86-b-20261224/DEPENDENCIES.md)。同机对照可看 [density-bench 逐次记录](https://github.com/North-C/density-bench/blob/f5f02530c8712a6e29edc193df169dc4ffac7f9a/datasets/arm-a-java-quota-20261225/runs.csv)。跨机裸机对照只有汇总。复现方法仅在 [java-replay-bench](https://github.com/North-C/java-replay-bench/blob/main/docs/reproduction-guide.zh-CN.md) 维护。 |
| 哪些机制需要先学？ | [ARM64 阅读地图](../virtualization/arm64_KVM学习阅读地图.md) → [KVM/QEMU](../kvm/) → [virtio 规范](../virtualization/virtio/virtualization_virtio规范阅读笔记.md)。手册和外站插图不在本地站内。 |
| 平台的快照语义是否相同？ | [全景](../ai_sandbox/micro-vm-analysis/vm-design-landscape-overview.md) → [运行时快照](../ai_sandbox/cubesandbox/snapshot-runtime-deep-dive.md) → [平台对照](../ai_sandbox/micro-vm-analysis/snapshot-restore-cross-project.md)。兄弟项目的源码没有随仓库提供。 |
| 如何选择启动计时方法？ | [Kata 基础流程](../kata-startup-latency-lite/README.md)、[直接 CRI](../kata-startup-latency-direct-lite/README.md)、[直接 CRI 加 Nydus](../kata-startup-latency-direct-nydus-lite/README.md) 的路径不同，分别统计。 |

2026-12-28 按上述数据集的 `runs.csv` 筛选 `policy=quota`、`phase=measure`、`valid=True`，只保留 native 和 sandbox。按任务和环境各取 6 次 `command_s` 的中位数。用单沙箱除以裸机再减 1，得到 JDBC 15.84%、OpenRefine 10.58%，与[同机汇总](../ai_sandbox/cubesandbox/perf/reports/java-replay-offline-arm-a-x86-b-20261224/data/aligned/same_setting.csv)一致。另核对了主报告的 19 项校验、汇报图表和[复现指南](https://github.com/North-C/java-replay-bench/blob/5c7c0e28ba8ff1a08340cb134f18be72ffc76ff1/docs/reproduction-guide.zh-CN.md)入口。未重跑实验、核验未公开的跨机样本或逐项审计图表外的历史结论。

## 收录与排除

基线为 [North-C/materials 的 f60b536](https://github.com/North-C/materials/tree/f60b5360c3137f9817ba6f3f937b6e3cd0672509)。用 `python3 site/build.py inventory f60b536` 复核以下合计，省略版本查看当前提交。分类由[路径清单](catalog.tsv)和[判定顺序](build.py)共同定义，优先使用已选原文。命令只打印数量，避免导出私密路径。

| 原路径判定顺序 | 基线数量 | 去向与理由 |
| --- | ---: | --- |
| 清单所列正文 | 143 | 知识 40 篇讲机制，研究 48 篇比较实现或讨论方案，实验 14 篇含汇报和数表说明，实践 23 篇讲操作或排查，历史 18 篇保留旧条件。汇报跟随实验。 |
| 清单所列附件 | 28 | 12 个 CSV、9 个 PNG、6 个 SVG、1 个 PDF。Java 演示文稿链接到已核实的 Materials 版本。 |
| 同一 Git 对象的额外 Markdown 副本 | 7 | 空白或相同内容。Kata 架构正文只收平台目录一份。Nydus 的两篇同题材料分别讲驱动和完整流程。E2B 同题异文另行待审。 |
| 仓库规则 | 2 | 供作者维护时使用。 |
| 其余根目录、运维与机器配置 | 20 | 包含工作记录、环境信息、草稿及图源，整组留在原目录。 |
| 余下 Markdown | 320 | 取证样本和模板 68、逐轮记录 30、目录说明 26、其余待审 196。含本机引用、特定版本的记录和未确认材料。待审不代表内容错误或一定敏感。 |
| 余下脚本与构建材料 | 199 | 包含补丁与缓存，不随阅读站分发。 |
| 其余图稿与导出件 | 307 | 未逐件批准。6 个 PDF 是 Git LFS 指针，20 个 PNG 扩展名文件实际以 HTML 开头。 |
| 日志与压缩包 | 1,156 | 保留原始证据，不进入站点。 |
| 数据、校验与其他配套文件 | 2,119 | 包括运行元数据、退出码及未审表格，原校验关系不变。 |
| **合计** | **4,301** | **基线含 487 个 Markdown，收录 171 个文件，排除 4,130 个。** |

原库按 Markdown 行内相对引用核对，81 篇有 1,139 处不能直接对应跟踪树中的目标。包括跨项目兄弟路径 685 处、远端结果目录 269 处、证据目录 22 处、其余 163 处。排除了 URL、本机绝对路径、页内锚点、围栏代码及一处非路径表达式。这些是复核线索，不能当成站内断链数。站内仅将核实过的目标做成链接，其余以文字说明缺口。

## 增删改文章

1. 在所属专题维护唯一的原文及其 README。按仓库规范确认适用范围、来源、修订关系和可公开内容。新增文件先用 `git add -- <文件>` 单独纳入跟踪，只有加入清单才会展示。
2. 审阅正文、代码、链接、图片和附件元数据。排除私密笔记、凭据、内部地址、机器标识及未检查的证据。使用 `shasum -a 256 <文件>` 获取摘要。清单以制表符分隔，依次为稳定路由、专题、状态、短标题、仓库相对路径、摘要。路由以 `knowledge/`、`research/`、`experiments/`、`practice/` 或 `archive/` 开头，后接小写英文、数字和连字符。附件用 `files/文件名`，专题、状态、标题留空，逐件登记。
3. 设计未落地用“草稿”，未独立核对用“待核”。“已验证”必须说明核对对象、条件和证据。“被替代”链接更正及有效依据，“归档”保留旧条件。同专题自动互链。需要补充范围或跨专题指引时维护[阅读说明](data/reading.yaml)。最近更新按可见的 Git 提交日期排列，浅克隆边界或未提交文件没有可靠日期时显示待核。
4. 修改原文后需复核并更新摘要。撤下时删除清单行，检查首页和阅读说明中的专门入口。重建后确认正文、栏目、相关条目、搜索、图片和下载均符合预期。提交只选原文、索引与必要配置。

构建脚本把审核通过的正文和附件写入临时目录，为无前置信息的原文补充站点标题、状态和链接，省略模板标识，移除 SVG 的远程字体引用。Hugo 和 OINK 从该目录生成网页和两份搜索索引。单独挂载整个资料目录会同时带入未审的相邻文件，也无法解决现有本机引用。未生成订阅、原文导出或站点地图。摘要锁定审阅过的字节，不能代替人工检查。

## 复查生成物

```sh
python3 site/themes/oink/bin/check-output-security.py --public site/.local/public --base-url http://127.0.0.1:18327/
```

首次验收检查了 150 个 HTML 页面、两个搜索索引、28 个资料附件及主题静态资源。内容索引为 144 篇，标题索引另含 5 个栏目。已在桌面和 390 像素宽的浏览器验证阅读路径及宽表滚动，另用临时文档核对增改删。原文外链未全部联网验证。静态站不提供访问控制，仅供本机预览。
