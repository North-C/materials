# 离线复现 Java 轨迹，先核对补丁再比较耗时

2026 年 12 月 24 日 · 复现操作指南 · 面向 Linux 性能测试与沙箱平台工程师

本指南复现两条编码任务，从检索源码、修改代码、编译和验证到导出补丁。SQL Server JDBC #1838 有 56 个可执行步骤，OpenRefine #6161 有 49 个。回放期间没有常驻 Java 服务，也没有模型推理。

- **只测裸机**，按第 1 至 3 节准备和运行，再按第 5 节验收。两个架构分别使用原生运行时。
- **比较单沙箱**，先在同一台机器取得合格的裸机基线，再按第 4 节逐个创建沙箱。每种环境都应有 12 条轨迹记录、630 条命令记录，包含预热。
- **核查历史密度结果**，可直接转到第 6 节。该操作只读旧数据。历史 JDBC 的 168 条轨迹均有源码修改异常，不能作为离线单实例的等价样本。

## 1. 先对齐主机，再准备输入

### 1.1 记录实际环境

在两台 Linux 测试机上分别执行。提前准备专用工作区，例如管理员分配的 `/opt/java-replay-bench`。路径只用英文字母、数字、斜杠、点、短横线和下划线。运行器拒绝包含 `/tmp` 或 `/testbed` 的绝对路径。回放会把工作路径写入命令，路径含空格、引号或 Shell 元字符可能导致误操作。只运行经过审阅的脚本和两条已核验的轨迹。

```bash
uname -m
uname -r
head -n 3 /etc/os-release
bash --version | head -n 1
git --version
python3 --version
ldd --version | head -n 1
LC_ALL=C lscpu | grep -E 'Model name|Socket|Core|Thread|NUMA|boost|MHz'
lscpu -e=CPU,CORE,SOCKET,NODE,ONLINE | awk 'NR==1 || $1==32 || $1==34'
grep -E 'Cpus_allowed_list|Mems_allowed_list' /proc/self/status
grep -E '^MemTotal|^MemAvailable|^SwapTotal|^SwapFree|^HugePages_Total' /proc/meminfo
cat /sys/kernel/mm/transparent_hugepage/enabled
findmnt -T . -o FSTYPE,OPTIONS
findmnt -t cgroup,cgroup2
df -h . /tmp
df -i .
uptime
```

| 核对项 | 鲲鹏 950 7592C | AMD EPYC 9654 |
|---|---|---|
| 平台 | Linux ARM64（aarch64） | Linux AMD64（x86_64） |
| 拓扑 | 2 路，每路 96 核，每核 2 线程 | 2 路，每路 96 核，每核 2 线程 |
| NUMA 节点数 | 4 | 8 |
| 逻辑 CPU 32、34 | 插槽 0，物理核 16、17，NUMA 节点 0 | 插槽 0，物理核 32、34，NUMA 节点 1 |
| 同核线程，避免并发负载 | 33、35 | 224、226 |
| 与 CPU 32、34 共用三级缓存的 CPU | 32–47 | 32–39 和 224–231 |
| 系统可见内存 | 约 1,505 GiB | 约 1,511 GiB |
| 交换空间 / 预留大页数 | 0 / 0 | 约 4 GiB / 98,304 |
| 透明大页 / 测试目录文件系统 | always / XFS | never / ext4 |
| 宿主系统 | openEuler 24.03 LTS SP3 | openEuler 24.03 LTS SP3 |
| 宿主内核 | 6.6.0-tlbi-direct-pvspin | 6.6.0-132.0.0.111.oe2403sp3.x86_64 |
| 沙箱内核 | 6.6.0-cube.bm.guest.003 | 6.6.1199-0009-03_2.0.1 |
| 频率驱动 / 调速策略 / 睿频 | cppc_cpufreq / performance / 关闭 | acpi-cpufreq / performance / 开启 |
| Docker 服务端 | 27.5.1 | 25.0.3 |
| 单实例资源 | 裸机 2 个逻辑 CPU 或沙箱 2 vCPU，内存上限 4 GiB | 同左 |

主机配置在实验完成后复核，工具版本为 Bash 5.2.15、Git 2.43.0、Python 3.11.6 和 glibc 2.38。表中内存来自系统可见容量，单个任务仍按 4 GiB 限额运行。交换空间容量不能证明测试期间发生了换页。复测应同时保存运行期间的记录。

NUMA 指处理器访问不同内存节点时延可能不同。确认两个 CPU 在线、均在当前允许列表内、位于同一插槽和同一 NUMA 节点，物理核编号不同，且共享三级缓存。检查它们的同核线程，避免两条超线程共用一个物理核。原实验未独占物理核，也未另行锁定内存节点。沙箱由平台调度，不能据此推断其使用了裸机绑定的两个核。

```bash
for n in 32 34; do
  cpu=/sys/devices/system/cpu/cpu$n
  cat "$cpu/topology/thread_siblings_list"
  cat "$cpu/cache/index3/shared_cpu_list"
  for f in scaling_driver scaling_governor scaling_cur_freq scaling_min_freq scaling_max_freq; do
    if test -r "$cpu/cpufreq/$f"; then printf '%s ' "$f"; cat "$cpu/cpufreq/$f"; fi
  done
done
if test -r /sys/devices/system/cpu/cpufreq/boost; then
  cat /sys/devices/system/cpu/cpufreq/boost
fi
```

`boost` 的 0 表示关闭、1 表示开启。频率读数单位为 kHz。一次采样不能代表整次测试。归档中，镜像配置组裸机每次正式回放结束时，CPU 32 的读数在鲲鹏上为 2.30 GHz，在 EPYC 上约为 3.69 至 3.73 GHz。事后查看的空闲频率不能替代测量值。沙箱采集的 CPU 32 属于宿主机，不能作为沙箱虚拟核的实际频率。缺失配置项时先核对处理器驱动和脚本读取的路径，记录无法取得的读数。不要为对齐历史值在共享节点上全局更改调频、交换分区或文件页缓存。

### 1.2 预留测试窗口

在每台机器上串行运行裸机和沙箱。测试前检查其他压测、构建、备份和沙箱进程，留意磁盘和内存压力。将以下命令的输出保存在实验记录中。发现其他任务占用同一组 CPU 或发生换页时，换用空闲窗口后重做整组。切勿清理无关实例。

```bash
vmstat 1 5
ps -eo pid,psr,pcpu,pmem,comm --sort=-pcpu | head -n 16
for f in cpu memory io; do
  if test -r "/proc/pressure/$f"; then cat "/proc/pressure/$f"; fi
done
```

重点看 `vmstat` 从第二次采样开始的 `si` 和 `so`，连续非零表示有换页流量。高 CPU 占用时检查 `psr` 列，确认占用者是否在目标核或其同核线程上。若内存或 I/O 压力持续升高，先排查后台作业和剩余空间。

记录测试起止时间和时区、CPU 亲和性、频率、系统负载、存储介质与可用空间。预置 Maven 仓库，每次恢复项目源码和依赖副本，保留操作系统文件页缓存。预热和正式运行采用相同入口。不要把镜像下载、解包和环境安装时间算入回放。

## 2. 使用预置依赖和镜像级离线配置

### 2.1 获取运行器，选择一种输入方式

[GitHub 源码仓库](https://github.com/North-C/java-replay-bench) 提供脚本、轨迹和依赖配置。应用源码、JDK 和 Maven 缓存从指定镜像取得。完整的本地离线包另行保留，GitHub Release 不提供这些大文件。

使用普通用户在每台 Linux 测试机建立独立副本。以下示例使用 Bash，在空目录安装。该路径已存在时应另选目录。准备阶段需要 Git、GNU tar、sha256sum 和 Python 3。正式回放还需 GNU coreutils、procps、util-linux 中的 taskset、setpriv、unshare 和可用的 cgroup v1 memory 控制器。cgroup 是 Linux 给一组进程设置资源上限的机制。

```bash
set -euo pipefail
work=/opt/java-replay-bench
test ! -e "$work"
test ! -L "$work"
sudo install -d -m 755 -o "$(id -u)" -g "$(id -g)" "$work"
git clone https://github.com/North-C/java-replay-bench.git "$work"
cd "$work"
git rev-parse HEAD
sha256sum -c workload.sha256
```

**方式一 · 通过镜像准备输入。** 要求能访问 Docker Hub，已安装 Docker 且当前账号能使用本机 Docker 服务。先核对 `images.lock` 中所选架构对应的发布摘要。以下命令按锁定版本获取镜像，使用 `docker create` 创建未启动的容器，复制源码、JDK、Maven 和本地仓库后移除该临时容器。裸机回放实际在宿主机执行。

```bash
docker version
docker info --format '{{.Architecture}}'
cat images.lock
bash prepare.sh
```

仓库清单中的 `mssql` 对应 `docker.io/xdlyqdocker/java-replay-jdbc`，`refine` 对应 `docker.io/xdlyqdocker/java-replay-openrefine`。只有对应架构的两个镜像均能按摘要拉取时才能使用这条路径。2026 年 12 月 24 日 11:54（北京时间）匿名回读标签清单和各架构清单，摘要均与 `images.lock` 一致。当时未从公网重新拉取全部镜像层，使用时请以 `docker pull` 的实际结果为准。验证范围见[依赖清单](../DEPENDENCIES.md)。不要把上游原始源镜像、另一架构的镜像或相同标签下的其他版本直接代入。

**方式二 · 使用已取得的本地离线包。** 无法联网时，在目标机放置同版仓库和三个经校验的输入文件。将文件原样放入仓库根目录的 `downloads/`，再执行离线准备。该路径还需要 zstd。公共数据包来自随实验保留的离线文件，目前未公开，JDK 使用[华为官方毕昇 JDK](https://repo.huaweicloud.com/kunpeng/archive/compiler/bisheng_jdk/) 原包。

| 目标机 `uname -m` | 公共数据包 | 同时需要的两个 JDK 原包 |
|---|---|---|
| aarch64 | `inputs-common.tar.zst` | `bisheng-jdk-17.0.19-b13-linux-aarch64.tar.gz`、`bisheng-jdk-21.0.11-b13-linux-aarch64.tar.gz` |
| x86_64 | `inputs-common.tar.zst` | `bisheng-jdk-17.0.19-b13-linux-x64.tar.gz`、`bisheng-jdk-21.0.11-b13-linux-x64.tar.gz` |

```bash
bash prepare.sh --offline
```

准备前 `inputs/` 必须不存在。脚本根据 `trees.sha256` 分别校验两个项目的源码、Maven 本地仓库及工具文件，成功时输出 `Prepared inputs/`。源码目录摘要排除 Git 内部文件。下载、校验或解包失败时暂不启动测量，先核对架构、容器仓库权限、文件长度与校验值。不要在计时期间补件。

### 2.2 核对配置和依赖

Maven 是构建工具。联网准备阶段把依赖、插件、父项目描述及必要的本地构建产物放入 Maven 本地仓库。正式测量阶段让 Maven 只使用本地仓库，同时禁用测试任务的外网访问。宿主机的沙箱控制接口仍须可达。

| 模式 | 轨迹及配置 | 可验证的差异 |
|---|---|---|
| 默认配置 | 原始轨迹，预置依赖，无强制离线 | 即便依赖齐全，仍可能请求远程元数据 |
| 命令行离线 | 仅在轨迹副本的 JDBC 第 34 步及 OpenRefine 第 41、42 步给 Maven 加 `-o` | 用于检查离线开关的影响，轨迹文件摘要会变化 |
| **镜像级离线** | 原始轨迹，测试用户的 `.m2/settings.xml` 启用离线 | 推荐复现方式。两侧使用同一份轨迹，保留原命令 |

```xml
<settings xmlns="http://maven.apache.org/SETTINGS/1.2.0">
  <offline>true</offline>
</settings>
```

直接复用随输入提供的文件，避免改动空白字符导致校验值变化。沙箱命令以 root 运行，配置在镜像内该用户的 `~/.m2/settings.xml`。裸机把同一份配置复制到每次运行的独立用户目录。确认 JVM 的 `user.home` 与测试用户目录一致，不要覆盖日常开发用户的 Maven 配置。

`-o` 和上述设置都不会预下载依赖。若需要重建缓存，在独立、允许联网的准备环境中，可先执行 `mvn dependency:go-offline`，再执行对应项目的实际构建目标。OpenRefine 还需要项目自身构建的 `main-3.8-SNAPSHOT-tests.jar` 等产物。还原干净源码后，用空闲测试机断网回放验证。逐文件摘要与原缓存不同的输入应作为另一套环境记录。

| 用例 | 源码提交前缀 | 默认毕昇 JDK | Maven 使用的毕昇 JDK | 本地仓库中 JAR 文件数 |
|---|---|---|---|---:|
| JDBC | `7ffc2f0` | 17.0.19+13 | 21.0.11+13 | 215 |
| OpenRefine | `307d8bf` | 21.0.11+13 | 21.0.11+13 | 433 |

两端均用 Maven 3.9.16。JDBC 的命令行 Java 与 Maven 使用不同 JDK。执行下列检查时使用解包后的工具，避免误读系统默认 Java。两条轨迹都从仓库副本运行，`git rev-parse` 应返回上表所示提交前缀。

```bash
set -euo pipefail
sha256sum -c workload.sha256
git -C inputs/mssql/mssql-jdbc rev-parse HEAD
git -C inputs/refine/OpenRefine rev-parse HEAD
for k in mssql refine; do
  cmp settings.xml "inputs/$k/seed-m2/settings.xml"
  find "inputs/$k/seed-m2/repository" -type f -name '*.jar' | wc -l
  "inputs/$k/opt/java/openjdk/bin/java" -version
  JAVA_HOME="$PWD/inputs/refine/opt/java/openjdk" MAVEN_SKIP_RC=true \
    "inputs/$k/usr/share/maven/bin/mvn" -version
done
```

检查仓库文件数只能发现明显缺失，还需按清单校验内容。JDBC 修改源码需要 Python 3，镜像还要能在登录 Shell 内找到 `python3`。

## 3. 裸机回放

在完成输入准备后，运行器直接调用宿主机 Bash、Git、Python 3 和所选架构的 JDK、Maven。Docker 仅用于镜像准备或文件导出。禁止直接把原始轨迹逐条交给宿主机的 root Shell，第一步含有针对测试目录和临时目录的清理操作。

### 3.1 核对权限与隔离条件

```bash
set -euo pipefail
pwd
namei -l "$PWD"
for cmd in bash git python3 sha256sum taskset setpriv unshare pgrep find grep sed; do
  command -v "$cmd" || exit 1
done
if getent passwd 50762 || pgrep -u 50762; then
  echo 'UID 50762 已占用，停止测试'
  exit 1
fi
test -r /sys/fs/cgroup/memory/memory.limit_in_bytes
test -r /sys/devices/system/cpu/cpu32/cpufreq/scaling_cur_freq
```

工作目录所在分区需允许执行程序，不能挂载为 `noexec`。运行器以非特权数字用户执行命令，需要能够穿过每一级父目录并读取源码、JDK、Maven 与缓存。仓库、脚本、轨迹文件及其父目录不能由不相关用户写入。若权限不满足，选择专用工作目录，不要给个人主目录或无关数据放开权限。若 CPU 不可用、UID 冲突、系统仅提供 cgroup v2 或网络命名空间创建失败，停止本组，换用满足条件的节点。不要静默取消限制。

### 3.2 先冒烟，再正式测量

由普通用户审阅并准备文件，仅用管理员权限启动隔离器。确认 `run.sh` 会切换到 UID 50762，绑定 CPU 32、34，并把内存上限设为 4 GiB。独立网络命名空间通过 `unshare --net` 禁用外网。裸机阶段不应存在沙箱或其他同类测量任务。

公开轨迹仅保留执行命令和原有等待配置。不要把归档版 JSON 的字节摘要直接用于公开轨迹验收，见附录。

```bash
set -euo pipefail
test ! -e results
sudo bash run.sh --smoke
```

冒烟成功时输出 `PASS`，两个项目各执行一次，含表头共 3 行轨迹和 106 行步骤。先按仓库中的 `expected.json` 核对步骤、构建退出码和补丁。保留冒烟结果，正式测量使用新的输出目录，冒烟数据不计入正式样本。

```bash
set -euo pipefail
saved=$(mktemp -d ./smoke.XXXXXXXX)
mv results "$saved/"
sudo bash run.sh
wc -l results/runs.csv results/steps.csv
```

入口要求 `results/` 事先不存在。正式运行结束应看到 13 行和 631 行，均含表头。保留 `results/`，同机的单沙箱步骤会从中读取参考结果。成功完成后，启动脚本将结果目录及文件交还给调用 sudo 的用户。若输出目录因中断保留了受限权限，请由管理员核实归属后再处理，避免开放完整日志。

只测裸机时直接进入第 5 节。

## 4. 单沙箱回放

先取得同机同模式的裸机 CSV。使用单节点 CubeSandbox 环境，检查模板和实例服务可用。以下可选步骤使用实验的 `sandbox.py`，该脚本要求 CubeAPI 和单节点查询服务均可用，数据代理可访问。默认连接本机 3000 端口，`CUBE_API_URL` 可覆盖该地址。运行器仍通过本机 3010 端口查询唯一节点，自动选择数据代理。两个服务必须指向同一套平台。平台需要认证时按平台要求安全配置访问，切勿关闭认证或将凭据放入仓库。

### 4.1 检查模板

选择与平台相同架构、包含命令执行服务 envd 的离线镜像。下例从锁定清单读出两个镜像引用，检查本机已拉取的镜像架构和摘要。

```bash
set -euo pipefail
arch=$(uname -m)
jdbc_ref=$(awk -v a="$arch" '$1==a && $2=="mssql" {print $3}' images.lock)
refine_ref=$(awk -v a="$arch" '$1==a && $2=="refine" {print $3}' images.lock)
for ref in "${jdbc_ref:?}" "${refine_ref:?}"; do
  docker image inspect "$ref" --format '{{.Os}}/{{.Architecture}} {{json .RepoDigests}}'
done
```

上述检查适用于已按镜像完成在线准备的宿主机。若用本地归档准备裸机，仍需向沙箱平台单独提供两份完整镜像。若平台无法直接访问 Docker Hub，先按组织批准的流程把相同镜像导入本地镜像仓库，记录目标摘要和架构。裸机输入包不含完整沙箱根文件系统。

为 JDBC 和 OpenRefine 分别创建独立模板。已存在相同镜像摘要、规格且状态为 `READY` 的模板可以复用。原始源镜像不包含完整的离线环境。镜像引用、平台模板 ID 和运行中的沙箱 ID 各有用途，模板 ID 要以当前集群的实际返回值为准。

在安装了 `cubemastercli` 的管理机上，把 `CUBE_MASTER` 设为平台管理服务地址，`IMAGE_REF` 设为节点可拉取的完整镜像引用，`TEMPLATE_ALIAS` 设为本次新别名。分别运行两次，等待分发和健康检查通过。不要复用已有别名覆盖其他模板。

```bash
cubemastercli -a "${CUBE_MASTER:?}" tpl create-from-image \
  --image "${IMAGE_REF:?}" --alias "${TEMPLATE_ALIAS:?}" \
  --cpu 2000 --memory 4096 --writable-layer-size 10Gi \
  --expose-port 49999 --expose-port 49983 --probe 49983 --interval 2s
```

检查输出中目标节点全部就绪，并记录两个用例各自的模板 ID。沙箱工作目录为 `/testbed`，应分别指向 `/mssql-jdbc` 和 `/OpenRefine`。两套模板都需能执行原始轨迹，读取离线配置，并在容器内使用仓库的匹配依赖。

### 4.2 执行与核对

从与裸机相同的仓库根目录启动。先在可联网的准备阶段创建专用 Python 环境并安装 SDK。离线安装可以用同一操作系统、Python 版本和架构提前准备的 wheel 目录。命令中的 `JDBC_TEMPLATE` 和 `REFINE_TEMPLATE` 分别为上一步取得的模板 ID。

```bash
python3 -m venv .venv
.venv/bin/python -m pip install cubesandbox==0.7.3 httpx==0.28.1 requests==2.34.2
```

若选择离线安装，把上一条安装命令换成以下命令，提前将所有传递依赖放入 `WHEEL_DIR`。

```bash
.venv/bin/python -m pip install --no-index --find-links "${WHEEL_DIR:?}" \
  cubesandbox==0.7.3 httpx==0.28.1 requests==2.34.2
```

正式回放前核对平台空闲状态，确认 SDK 与平台查询不会经外部代理转发。执行账号须能读取裸机输出并在仓库下创建 `sandbox-results/`，该目录事先不能存在。不要启用 Python 的 `-O` 优化选项，避免跳过脚本中的断言。

```bash
set -euo pipefail
test -r results/runs.csv
test -r results/steps.csv
test ! -e sandbox-results
.venv/bin/python -uB sandbox.py "${JDBC_TEMPLATE:?}" "${REFINE_TEMPLATE:?}"
wc -l sandbox-results/runs.csv sandbox-results/steps.csv
```

输出 `DONE` 表示完成两条轨迹的全部回放。脚本会在每次创建前检查其他实例，有其他沙箱时中止。它会为每次回放单独创建实例，设置禁外网、900 秒存活时间和 300 秒单命令超时。计时前校验配置摘要并检查 Python，命令执行后验证补丁。运行器记录每次创建前与销毁后的其他实例数。完整的隔离审查还应保存控制面实例清单和实例创建日志，在整个测量窗口约每秒记录一次活跃沙箱数和微虚机数。下例供实验同款的单节点、仅本地可读接口使用。运行裸机或沙箱之前，在独立终端启动采样，保持到全部实例释放，按 Ctrl+C 结束。需要认证的集群应改用管理员提供的等价监控。

```bash
python3 -u - <<'PY'
import json, os, time, urllib.request
client = urllib.request.build_opener(urllib.request.ProxyHandler({}))
api = os.environ.get("CUBE_API_URL", "http://localhost:3000").rstrip("/")
def get(url):
    with client.open(url, timeout=3) as f:
        return json.load(f)
print("epoch,live,mvm")
while True:
    sandboxes = get(api + "/sandboxes")
    node, = get("http://localhost:3010/internal/v1/nodes")
    print(time.time(), len(sandboxes), node.get("mvm_num", 0), sep=",")
    time.sleep(1)
PY
```

可将输出重定向到独立 CSV，检查时间戳是否连续，控制面异常时应先复核异常时段。

- 裸机窗口内，两种计数应为 0。
- 单沙箱窗口内，峰值应为 1。两个项目合计创建 12 个实例，包括两次预热。逐一核对创建记录中的实例 ID，并确认全部释放。接口采样可能因创建或释放中的短暂差异而错位。
- 若出现额外实例，废弃受影响的测试组，待恢复空闲后重跑。异常中断时先核对作业日志中的实例 ID，按平台流程仅清理自己的残留实例。

## 5. 验收与统计

### 5.1 先核验，再汇总

每种环境各有 12 条 `runs.csv` 数据和 630 条 `steps.csv` 数据，不含表头。每个项目预热 1 次，随后交替正式执行 5 次。保留每次输出、异常和摘要。正式统计只取 `run=1…5`。每步从 1 编号，轨迹末尾的 `submit` 不执行。

| 核对项 | JDBC | OpenRefine |
|---|---|---|
| 每条轨迹的命令数 | 56 | 49 |
| Maven 步骤 | 34 | 41、42 |
| 已知 Shell 非零退出 | 第 8 步为 2，第 9、33、44、45、52、53 步为 1 | 第 11、43 步为 1 |
| 关键核验 | 第 25、28、31 步应成功修改源码，第 54 步验证通过 | 第 43 步示例编译失败，第 44 步修正后通过 |

检查每个 Maven 步骤的 `pipeline_codes` 都为 `0 0`。第一个数字是 Maven 状态，第二个是 `head` 或 `tail` 的状态。仅看管道最后的退出码可能漏掉编译错误。JDBC 应出现 `BUILD SUCCESS`。OpenRefine 使用静默参数 `-q`，无输出不足以证明没有请求过仓库。

核对同一版本的输入摘要与补丁摘要，确认每次每步与同机基线一致。公开轨迹与存档轨迹的文件摘要差异见附录。若补丁为空、出现新非零步骤、管道缺少首段状态或计时中途超时，应先查明原因。不得仅删除较慢的样本再发布结果。

### 5.2 统一计时口径

`command_s` 是整条轨迹的命令秒数之和。筛选 `steps.csv` 中 `kind=Maven` 的记录，按项目和执行编号先对 `seconds` 求和，再计算 5 次的中位数与样本标准差。各分项中位数相加可能与总耗时中位数不同。

裸机计时包含启动登录 Shell、命令执行和输出接收。沙箱计时包含 SDK 请求、命令执行和返回输出。两端都排除模拟推理等待、环境恢复、实例创建销毁和结果核对。创建与销毁可另看 `create_s` 和 `kill_s`。沙箱相对裸机的变化率等于两者中位数之差除以裸机中位数，再乘 100%。正值表示沙箱耗时更多。

性能验收先确认工作量和隔离条件匹配。主机系统库、Shell、用户身份、网络行为、CPU 调度及外部负载都会改变结果。耗时无需逐次相同，不能用整条轨迹差值直接推算虚拟化本身的开销。

### 5.3 复核 CSV 与实验参照值

在可读结果的仓库根目录运行。下面的命令只读 CSV，分别输出各用例正式 5 次的中位数和样本标准差，单位为秒。仅有裸机结果时跳过沙箱。运行前同时核对附录的校验值。

```bash
python3 - <<'PY'
import csv
from pathlib import Path
from statistics import median, stdev

for folder in (Path("results"), Path("sandbox-results")):
    if folder.name == "sandbox-results" and not folder.exists():
        continue
    with (folder / "runs.csv").open() as f:
        runs = list(csv.DictReader(f))
    with (folder / "steps.csv").open() as f:
        steps = list(csv.DictReader(f))
    assert len(runs) == 12 and len(steps) == 630
    for case, n in (("mssql", 56), ("refine", 49)):
        total, build = [], []
        for i in range(6):
            def match(row):
                return row["case"] == case and int(row["run"]) == i
            run, = filter(match, runs)
            seq = list(filter(match, steps))
            assert [int(r["step"]) for r in seq] == list(range(1, n + 1))
            mvn = [r for r in seq if r["kind"] == "Maven"]
            assert len(mvn) == (1 if case == "mssql" else 2)
            assert all(r["pipeline_codes"] == "0 0" for r in mvn)
            sec = sum(float(r["seconds"]) for r in seq)
            assert abs(sec - float(run["command_s"])) < 0.00001
            if i:
                total.append(sec)
                build.append(sum(float(r["seconds"]) for r in mvn))
        for metric, values in (("all", total), ("Maven", build)):
            print(folder, case, metric, round(median(values), 3), round(stdev(values), 3))
PY
```

镜像级离线组的原实验参照如下，均为正式 5 次的整条轨迹耗时。括号内为样本标准差，单位为秒。该表用于检查数量级和波动，不设固定的秒数通过线。

| 机器 | 用例 | 裸机中位数（标准差） | 单沙箱中位数（标准差） |
|---|---|---:|---:|
| 鲲鹏 950 | JDBC | 12.32（0.03） | 11.09（0.16） |
| 鲲鹏 950 | OpenRefine | 24.76（0.16） | 24.61（1.09） |
| EPYC 9654 | JDBC | 11.06（0.15） | 10.72（0.25） |
| EPYC 9654 | OpenRefine | 21.27（0.14） | 22.00（0.16） |

### 5.4 遇到异常时先定位步骤

| 现象 | 检查和处理 |
|---|---|
| 提示权限不足或无法进入工作目录 | 用 `namei -l` 检查 UID 的目录遍历权，确认挂载点允许执行。使用单独的可执行工作区。 |
| JDBC 第 25、28、31 步返回 127，或最后补丁为空 | 检查镜像内的 `python3`、执行路径和原始轨迹。确认修复后从干净模板重新开始。 |
| Maven 提示离线状态下无法解析依赖 | 检查调用用户、仓库位置和缺失构件。单独补齐依赖并重做校验，保持测量时禁外网。 |
| 出现元数据下载提示或域名解析失败 | 检查测试用户实际加载的 `settings.xml`、Maven 启动参数及本地仓库。即使构建通过，该次也不能按镜像离线组接收。 |
| 退出码一致但耗时偏高 | 分开看 Maven 与其余步骤，检查负载、CPU 亲和性、频率和换页。保留异常记录，记录原因后增加独立测量。 |

## 6. 读取历史混合压测的单项数据

此节只读已发布的数表，无需重新启动高并发负载。[历史数据目录](../data/historical/)保存了从鲲鹏 950 混合压测中提取的两项 Java 任务。原始分片日志未公开，因此读者可以复算汇总值，不能重新执行提取。

在本材料目录（`guide/` 的上一级）运行以下命令，核对记录数并复算命令耗时中位数。

```bash
python3 - <<'PY'
import csv
from statistics import median
def read(name):
    with open(f"data/historical/{name}.csv", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))
runs, steps, summary = read("runs"), read("steps"), read("summary")
assert (len(runs), len(steps), len(summary)) == (360, 18816, 6)
for row in summary:
    values = [float(r["command_s"]) for r in runs
              if (r["case"], r["ratio"]) == (row["case"], row["ratio"])]
    assert len(values) == int(row["runs"])
    assert abs(median(values) - float(row["command_s_median"])) < 1e-5
    print(row["case"], row["ratio"], len(values), round(median(values), 2))
PY
```

`wall_s` 包含模拟等待，查看执行耗时应使用 `command_s`。三个超分倍率各只有一次独立测试，总并发、分片数和任务总量同时变化。

| 历史超分配置 | 总目标槽位 | JDBC 记录数 | OpenRefine 记录数 |
|---|---:|---:|---:|
| 1 倍 | 384 | 14 | 16 |
| 5 倍 | 1,920 | 70 | 80 |
| 6 倍 | 2,304 | 84 | 96 |

历史 JDBC 的 168 条轨迹在第 25、28、31 步均返回 127，第 54 步也失败。此类样本只用于描述历史组内分布。OpenRefine 的 192 条轨迹退出码与单沙箱一致。历史记录缺少 Maven 管道首段状态和最终补丁摘要，无法判定这些构建完全等价。高并发数据的百分位数反映同一次测试内部的分布，小样本 P99 对最大值很敏感。

## 附录 · 归档实验的内容校验值

原实验的输入 JSON 保留了更多字段。公开复现仓库仅保留 `action` 和 `delay_time`，因此公开轨迹的文件 SHA-256 与原实验不同。仓库中 `expected.json` 的 `actions_sha256` 对应公开轨迹，`source_trace_sha256` 对应原始输入。两份文件中的全部 107 个动作与延迟值已按顺序核对，其中包含两条不执行的末尾标记。核对当前轨迹时使用所属版本的校验值，并确认裸机和单沙箱使用相同原文件。跨版本核对时逐步比对两个保留字段和执行顺序，再比较最终补丁。

`prepare.sh` 设置两个工程各自的 Git 对象缩写位数，JDBC 为 8，OpenRefine 为 9。它对应 `git diff` 输出的缩写长度，可避免浅克隆改变补丁字节。若代码改动看似一致但补丁摘要不同，先核对项目提交、Git 配置、换行及是否使用了与实验相同的文件副本。

| 文件 | SHA-256 |
|---|---|
| 公开 JDBC 轨迹 | `231fa19b8c91a361aa294e33f410884a2814addb5c529f635c007318707e566a` |
| 公开 OpenRefine 轨迹 | `71a9483dd1195b94487e71e6bcc78469cca78a7634db903042020995c60e59d8` |
| 原始 `microsoft__mssql-jdbc-1838.replay.json` | `c20f88cb04b48a874df7cfa7679ebf8e8dfa28319d1810bcf4978dfd03df8760` |
| 原始 `openrefine__openrefine-6161.replay.json` | `d50171cd796f61f310cb776d6ae9f7c0b7abbc007238a5d6f9d1d15f0d61e93b` |
| `settings.xml` | `c4c36f672b6580a8b49795c3e08a586b470f8869da629b741d98ebf997d0f2df` |
| JDBC 最终补丁 | `df24bf7cf96057f23199039d15a291ef417372bef83e74ba0c8d9e2fb7552c0e` |
| OpenRefine 最终补丁 | `8189e99cba717c1f62f84da49186214a518e2a8c730ebffb2a10009b7fcf010e` |
