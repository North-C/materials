2026-12-17（UTC+8） · 终稿 · 目标读者：Kunpeng TAP 测试与验收工程师

# Kunpeng TAP 双版本手工命令行测试指南

## 摘要

- 本指南完全不依赖任何自动化测试套件，将 `release-0.2`（CRI 代理模式）的 11 个用例（`R2-01`～`R2-11`）与 `release-0.3`（NRI 模式）的 6 个用例（`R3-01`～`R3-06`）全部拆解为原生 `kubectl`、`crictl`、`ctr`、`curl` 与 `systemctl` 命令行步骤，覆盖容器自行退出与 `Job` 保留 `Completed` 状态时的资源释放，以及插件正常重启和强杀重启后的状态恢复（含单节点高密度压测）。
- 双节点按版本严格隔离执行：在**工作节点**执行 `release-0.2`（CRI 代理模式，高密度 100 Pod），在**控制面节点**通过 `nodeName` 与控制面污点容忍执行 `release-0.3`（NRI 模式，高密度 96 Pod）。两节点不要并发重启控制面 `containerd`。
- 核对指标时须注意四项版本口径与已知缺陷：① `allocated_millicores` 在 `release-0.2` 按 CPU 上限（limit）统计，在 `release-0.3` 按 CPU 请求（request）统计；② `release-0.3` 不导出 `tap_container_cache_total` 与 Socket/Root 容器数，需结合 `Completed rebuilding allocations from cache` 日志核对；③ `release-0.3` 须配置 `KillSignal=SIGINT` 触发优雅退出；④ 两版本当前均存在空 NUMA 池直接容器数滞留为 `1` 的已知缺陷，验收时须与核心结论分开记录。
- 操作红线：执行前必须备份原始二进制与 `containerd` 配置；所有基于 `nginx:latest` 的测试容器均须覆写 `command`；强杀服务统一使用 `systemctl kill --signal=SIGKILL`；全部测试结束后按第 3.4 节与第 4.4 节彻底清理命名空间并恢复环境。

## 1. 测试环境准备（节点、代码仓库、编译、镜像与部署）

Kunpeng TAP（Kunpeng Topology-Affinity Plugin）是在节点侧为容器分配拓扑 CPU 资源池、并在内存中维护各层级资源占用账本的组件。当前测试集群由两台硬件同构的鲲鹏 920 节点组成，均运行 `Kubernetes v1.28.7` 与 `containerd v1.7.11`。

### 1.1 节点分工与两版本核心差异

表 1　当前测试集群节点分工与基础配置

| 项目 | 工作节点（测 `release-0.2` CRI 代理模式） | 控制面节点（测 `release-0.3` NRI 模式） |
|---|---|---|
| 处理器与拓扑 | 鲲鹏 920-4826，96 核，2 个 Socket，4 个 NUMA 节点（`0-23`、`24-47`、`48-71`、`72-95`） | 与工作节点同构（96 核，2 个 Socket，4 个 NUMA 节点） |
| 内存与系统 | 约 502 GiB，BigCloud Enterprise Linux 21.10U4 LTS，Linux 5.10 ARM64，cgroup v1 | 与工作节点同构 |
| 集群组件 | `Kubernetes v1.28.7`，`containerd v1.7.11`，单节点最大 Pod 数 110 | 同左，承载控制面静态 Pod 并带 `control-plane:NoSchedule` 污点 |
| 典型系统容器数（`$N_SYS`） | 典型 4 个（CoreDNS × 2、kube-flannel、kube-proxy）；以启动前实测为准 | 典型 6 个（控制面与基础网络组件）；以启动前实测为准 |
| 无测试负载时的账本基线 | 非零（包含已纳管系统容器的请求与内存） | 全零（系统容器未设明确 CPU 绑核时会被同步跳过） |
| 推荐高密度规模 | 100 个测试 Pod（`$N_SYS + 100 ≤ 110`，典型 104/110） | 96 个测试 Pod（`$N_SYS + 96 ≤ 110`，典型 102/110） |

表 2　`release-0.2`（CRI 代理模式）与 `release-0.3`（NRI 模式）关键差异

| 对比维度 | `release-0.2`（CRI 代理模式） | `release-0.3`（NRI 模式） |
|---|---|---|
| 代码 Git 仓库 | `https://gitee.com/kunpeng_compute/topo-affinity-plugin.git` | `https://gitcode.com/boostkit/cloud-native.git` |
| 分支与构建入口 | `release-0.2` 分支（及待测 PR），入口 `./cmd/proxy`，要求 Go 1.25.0+ | `master` 分支，入口 `./cmd/kunpeng-tap/proxy`，要求 Go 1.25.0+ |
| 接入链路 | 拦截 kubelet 与 containerd 间的 CRI，监听 `/var/run/kunpeng/tap-runtime-proxy.sock` | 作为 containerd 插件连接 `/var/run/nri/nri.sock`，不改 kubelet 参数 |
| 服务与优雅退出信号 | `kunpeng-tap.service`，默认 `SIGTERM` | 临时 `kunpeng-tap-nri.service`，必须设 `KillSignal=SIGINT` |
| `allocated_millicores` 口径 | 设了 CPU 上限时按 **limit** 统计，未设上限时按 request | 按 CPU **request** 统计 |
| `allocated_kb` 口径 | 按容器内存 **limit** 统计（字节除以 1024，等价于 `KiB`） | 同左，按容器内存 **limit** 统计 |
| 缓存与父节点计数指标 | 导出 `tap_container_cache_total` 及 NUMA/Socket/Root 直接计数 | 不导出 `tap_container_cache_total` 和 Socket/Root 计数，结合 `Synchronize` 日志核对 |
| 调度隔离 | `nodeName: $WORKER_NODE` | `nodeName: $CONTROL_NODE` + 控制面 `NoSchedule` 污点容忍 |

### 1.2 代码 Git 仓库获取

两个版本的源码位于不同托管仓库，按需拉取对应分支：

1. **获取 `release-0.2`（CRI 代理模式）源码**：
   - 官方仓库：`https://gitee.com/kunpeng_compute/topo-affinity-plugin.git`
   - 说明：`release-0.2` 分支已包含退出释放修复（PR !171）；若要同时验收重启恢复改动（PR !172：`https://gitee.com/kunpeng_compute/topo-affinity-plugin/pulls/172`），拉取后合并该 PR 再编译。

```sh
# 克隆 release-0.2 主分支
git clone -b release-0.2 https://gitee.com/kunpeng_compute/topo-affinity-plugin.git
cd topo-affinity-plugin

# 如需同时验收尚未合入的重启恢复 PR !172，拉取并合并到本地临时分支
git checkout -b verify-pr172
git fetch origin pull/172/head:pr-172
git merge --no-edit pr-172
git rev-parse --short HEAD
```

2. **获取 `release-0.3`（NRI 模式）源码**：
   - 官方仓库：`https://gitcode.com/boostkit/cloud-native.git`

```sh
git clone -b master https://gitcode.com/boostkit/cloud-native.git
cd cloud-native
git rev-parse --short HEAD
```

### 1.3 插件编译与原生自检

两个版本均要求 **Go 1.25.0 及以上**（`go version` 核对）。若测试节点处于离线环境且已具备本地 Go 模块缓存，编译前设置 `export GOPROXY=off`；联网环境可按需配置模块代理。

1. **编译 `release-0.2`（推荐在 ARM64 工作节点原生编译，先跑单测与竞态检测）**：

```sh
cd topo-affinity-plugin
go version

# 静态检查、全量单测与竞态检测（须在 Linux ARM64 节点原生运行）
go vet ./...
go test -v -count=1 ./pkg/cache/... ./pkg/policy/... ./test/topology_aware/...
go test -race -count=1 ./pkg/cache/... ./pkg/policy/... ./pkg/server/dispatcher/... ./test/topology_aware/...

# 编译 Linux ARM64 静态二进制（注入版本与 Commit 元数据）
BUILD_TIME=$(date -u '+%Y-%m-%dT%H:%M:%SZ')
GIT_COMMIT=$(git rev-parse --short HEAD)
GOOS=linux GOARCH=arm64 CGO_ENABLED=0 go build \
  -ldflags "-X kunpeng.huawei.com/tap/pkg/version.Version=0.2.0 -X kunpeng.huawei.com/tap/pkg/version.Built=${BUILD_TIME} -X kunpeng.huawei.com/tap/pkg/version.GitCommit=${GIT_COMMIT}" \
  -o /tmp/kunpeng-tap-candidate ./cmd/proxy
sha256sum /tmp/kunpeng-tap-candidate
```

2. **编译 `release-0.3`（NRI 模式，支持 ARM64 原生编译或开发机交叉编译）**：

```sh
cd cloud-native
go version

# 若在 ARM64 Linux 节点原生构建，建议先跑核心包静态检查与竞态单测
go vet ./cmd/kunpeng-tap/... ./pkg/kunpeng-tap/...
go test -race -count=1 ./pkg/kunpeng-tap/cache/... ./pkg/kunpeng-tap/policy/... ./pkg/kunpeng-tap/server/nri/...

# 编译 Linux ARM64 静态二进制
GOOS=linux GOARCH=arm64 CGO_ENABLED=0 go build -mod=readonly \
  -o /tmp/kunpeng-tap-nri ./cmd/kunpeng-tap/proxy
sha256sum /tmp/kunpeng-tap-nri
```

> 若在开发机（如 x86_64 Linux 或 macOS）完成交叉编译，用 `scp /tmp/kunpeng-tap-nri <控制面目标>:/tmp/kunpeng-tap-nri`（或 `kunpeng-tap-candidate` 传至工作节点）上传，并在目标节点再次执行 `sha256sum` 确认与编译端逐字一致。

### 1.4 测试镜像准备

全部测试 Pod 均使用 ARM64 架构的 `docker.m.daocloud.io/library/nginx:latest` 镜像（内置 `/bin/sh`、`sleep`、`touch`，所有清单均设 `imagePullPolicy: IfNotPresent` 且显式覆写 `command`）。测试前须在**工作节点与控制面节点**均完成本地预缓存，避免拉镜像耗时干扰测试：

1. **在线拉取（推荐，直连底层 containerd 写入 `k8s.io` 命名空间）**：

```sh
crictl --runtime-endpoint unix:///run/containerd/containerd.sock \
  pull docker.m.daocloud.io/library/nginx:latest
```

2. **离线导入（无外网环境时）**：先在可联网的 ARM64 机器拉取并导出 tar 包（如 `ctr -n k8s.io images export nginx-arm64.tar docker.m.daocloud.io/library/nginx:latest`），拷贝至目标节点后导入：

```sh
ctr -n k8s.io images import nginx-arm64.tar
```

3. **确认镜像已就绪且架构为 ARM64**：

```sh
crictl --runtime-endpoint unix:///run/containerd/containerd.sock images | grep nginx
ctr -n k8s.io images ls | grep nginx
```

### 1.5 双版本插件部署与接入配置

#### 1.5.1 `release-0.2`（CRI 代理模式，部署于工作节点）

**场景 A：首次在工作节点部署 `kunpeng-tap` 并接入 kubelet**

```sh
# 1. 安装二进制（并保存一份基线备份）
install -m 755 /tmp/kunpeng-tap-candidate /usr/local/bin/kunpeng-tap
cp -p /usr/local/bin/kunpeng-tap /usr/local/bin/kunpeng-tap.bak-baseline

# 2. 创建 systemd 服务单元（开启 localhost:9091 指标端点，配置异常自动拉起）
cat <<'EOF' > /etc/systemd/system/kunpeng-tap.service
[Unit]
Description=Kunpeng Topology-Affinity Plugin Service
After=network.target containerd.service

[Service]
ExecStart=/usr/local/bin/kunpeng-tap \
  --runtime-proxy-endpoint=/var/run/kunpeng/tap-runtime-proxy.sock \
  --container-runtime-service-endpoint=/var/run/containerd/containerd.sock \
  --container-runtime-mode=Containerd \
  --resource-policy=topology-aware \
  --metrics-bind-address=localhost:9091
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable --now kunpeng-tap
ss -xl | grep tap-runtime-proxy
```

接着配置工作节点的 `kubelet` 将 CRI 请求指向 TAP 代理套接字（以 `kubeadm` 集群为例，在 kubelet 启动参数文件 `/var/lib/kubelet/kubeadm-flags.env` 或 systemd drop-in 中把 `--container-runtime-endpoint` 修改为 `unix:///var/run/kunpeng/tap-runtime-proxy.sock`，保持 `containerd` 自身配置不变），然后重启 kubelet：

```sh
systemctl daemon-reload
systemctl restart kubelet
systemctl is-active kubelet
```

**场景 B：工作节点已部署 `kunpeng-tap`，替换为本次待测候选二进制**

```sh
# 留存当前受控基线备份，再通过临时文件原子替换并重启
test -e /usr/local/bin/kunpeng-tap.bak-baseline || cp -p /usr/local/bin/kunpeng-tap /usr/local/bin/kunpeng-tap.bak-baseline
sha256sum /usr/local/bin/kunpeng-tap.bak-baseline

install -m 755 /tmp/kunpeng-tap-candidate /usr/local/bin/.kunpeng-tap.new
mv -f /usr/local/bin/.kunpeng-tap.new /usr/local/bin/kunpeng-tap
systemctl restart kunpeng-tap
```

#### 1.5.2 `release-0.3`（NRI 模式，部署于控制面节点）

NRI 模式直接作为 containerd 插件接入 `/var/run/nri/nri.sock`，**无需修改 kubelet 启动参数**。为便于在本测试环境中精准控制 `SIGINT`/`SIGKILL` 重启计时并在测完后零残留回滚，采用宿主机临时 systemd 服务部署（生产集群也可按仓库设计文档以 DaemonSet 形态部署）：

```sh
# 1. 备份 /etc/containerd/config.toml 并仅将 NRI 插件的 disable 改为 false（保持默认 5s 注册 / 2s 请求超时）
mkdir -p /var/tmp/nri-test-backup
cp -a /etc/containerd/config.toml /var/tmp/nri-test-backup/config.toml.bak
sha256sum /var/tmp/nri-test-backup/config.toml.bak

python3 - <<'PY'
from pathlib import Path
import re
p = Path('/etc/containerd/config.toml')
s = p.read_text()
new_s, n = re.subn(r'(\[plugins\."io\.containerd\.nri\.v1\.nri"\]\s*\n\s*disable\s*=\s*)true', r'\1false', s, count=1)
assert n == 1, '未匹配到唯一 NRI disable = true，请人工编辑 /etc/containerd/config.toml'
p.write_text(new_s)
PY

diff -u /var/tmp/nri-test-backup/config.toml.bak /etc/containerd/config.toml || true
containerd config dump >/dev/null
systemctl restart containerd
ls -la /var/run/nri/nri.sock
ss -xl | grep nri.sock
kubectl get pods -n kube-system --field-selector spec.nodeName="$CONTROL_NODE"

# 2. 确认 9091 端口空闲并启动临时 NRI 服务
# 说明：--runtime-proxy-endpoint 必须传入独立临时路径防误删默认套接字；
#       KillSignal=SIGINT 使 systemctl restart 触发优雅退出；启动后会创建 /topology_cache 缓存目录。
ss -ltn | grep -q ':9091 ' && echo "ERROR: 9091 端口已被占用，请更换端口后继续" >&2
install -m 755 /tmp/kunpeng-tap-nri /usr/local/bin/kunpeng-tap-nri

cat <<'EOF' > /etc/systemd/system/kunpeng-tap-nri.service
[Unit]
Description=Temporary Kunpeng TAP NRI evaluation
After=containerd.service

[Service]
Type=simple
RuntimeDirectory=kunpeng-tap-nri
ExecStart=/usr/local/bin/kunpeng-tap-nri \
  --container-runtime-mode=NRI \
  --nri-socket-path=/var/run/nri/nri.sock \
  --runtime-proxy-endpoint=/run/kunpeng-tap-nri/unused.sock \
  --metrics-bind-address=localhost:9091 \
  --resource-policy=topology-aware
KillSignal=SIGINT
Restart=on-failure
RestartSec=1s
TimeoutStopSec=20s
EOF

systemctl daemon-reload
systemctl start kunpeng-tap-nri
sleep 2
```

### 1.6 前置检查、环境变量与通用核对函数

在**目标节点**（工作节点或控制面节点）的 Bash 会话中先执行以下命令。注意：`kubeadm` 部署的工作节点默认可能没有配置 `KUBECONFIG`，执行前先确认工作节点上 `kubectl get nodes` 可以正常访问集群（如尚未配置，请先按集群运维规范配置 `KUBECONFIG`）。

```sh
# 1. 确认 kubectl 可用并查询节点名
kubectl get nodes -o wide

export WORKER_NODE="<工作节点名>"
export CONTROL_NODE="<控制面节点名>"
export TEST_IMAGE="docker.m.daocloud.io/library/nginx:latest"
export CRI_SOCK="unix:///run/containerd/containerd.sock"
export TAP_PROXY_SOCK="unix:///var/run/kunpeng/tap-runtime-proxy.sock"
```

逐项确认以下前置条件：

1. 双节点均为 `Ready`，所有 `kube-system` 系统 Pod 为 `Running` 且无近期异常重启。
2. 目标节点本地已有第 1.4 节准备好的缓存镜像：`crictl --runtime-endpoint "$CRI_SOCK" images | grep nginx` 有输出。后续所有 Pod 均须设 `imagePullPolicy: IfNotPresent` 且**显式覆写 `command`**（避开 `nginx:latest` 默认入口脚本）。
3. 集群中无历史遗留测试命名空间：`kubectl get ns -o name | grep -E '^namespace/(tap-v02-|tap-nri-)'` 无输出。
4. 记录当前系统运行容器基线数：`export N_SYS=$(crictl --runtime-endpoint "$CRI_SOCK" ps --state running -q | wc -l)`。

每项测试都须交叉核对**内核/运行时实态**、**Prometheus 资源账本**和**服务日志**三层证据。把以下两个辅助函数粘贴进目标节点的 Bash 会话中即可全程复用（`snap_metrics` 开启子 Shell `pipefail` 避免 `curl` 失败返回 0；`snap_pods` 显式直连底层 `$CRI_SOCK` 保证证据独立于 TAP 代理）：

```sh
# 函数 1：抓取并排序当前 TAP 的核心拓扑账本指标（curl 失败或无匹配指标时返回非零）
snap_metrics() {
  ( set -o pipefail
    curl -fsS "$1" \
      | grep -E '^tap_(proxy_up|container_cache_total|topology_node_(usage|container_count))' \
      | sort )
}

# 函数 2：输出指定命名空间内全部运行中容器的 Pod/容器名/容器ID/PID/内核CPU集合/cgroup cpuset.cpus
snap_pods() {
  python3 - "$1" <<'PY'
import json, os, subprocess, sys
from pathlib import Path

ns = sys.argv[1]
cri_sock = os.environ.get("CRI_SOCK", "unix:///run/containerd/containerd.sock")
ps = json.loads(subprocess.check_output([
    "crictl", "--runtime-endpoint", cri_sock,
    "ps", "--state", "running", "-o", "json",
]))
tasks = {}
for line in subprocess.check_output(["ctr", "-n", "k8s.io", "tasks", "ls"], text=True).splitlines()[1:]:
    parts = line.split()
    if len(parts) >= 2:
        tasks[parts[0]] = parts[1]

rows = []
for c in ps.get("containers", []):
    labels = c.get("labels", {})
    if labels.get("io.kubernetes.pod.namespace") != ns:
        continue
    cid = c["id"]
    pod = labels.get("io.kubernetes.pod.name", "")
    cname = labels.get("io.kubernetes.container.name", "")
    pid = tasks.get(cid, "")
    cpus, cg_cpus = "", ""
    if pid:
        try:
            for ln in Path(f"/proc/{pid}/status").read_text().splitlines():
                if ln.startswith("Cpus_allowed_list:"):
                    cpus = ln.split(":", 1)[1].strip()
                    break
            for ln in Path(f"/proc/{pid}/cgroup").read_text().splitlines():
                parts = ln.split(":", 2)
                if len(parts) == 3 and "cpuset" in parts[1].split(","):
                    p = Path("/sys/fs/cgroup/cpuset" + parts[2] + "/cpuset.cpus")
                    if p.is_file():
                        cg_cpus = p.read_text().strip()
                    break
        except FileNotFoundError:
            continue
    rows.append(f"{pod}\t{cname}\t{cid}\t{pid}\t{cpus}\t{cg_cpus}")

for r in sorted(rows):
    print(r)
PY
}
```

> **原理速查（单容器纯手工抽查）**：`snap_pods` 依次通过 `crictl ps` 取容器 ID、`ctr -n k8s.io tasks ls` 取宿主机 PID、读 `/proc/<PID>/status` 的 `Cpus_allowed_list`（内核生效值）与 `/sys/fs/cgroup/cpuset<路径>/cpuset.cpus`（cgroup 配置值）。如需不借助 Python 手工抽查单个容器，执行：
> ```sh
> PID=$(ctr -n k8s.io tasks ls | awk -v id="<CONTAINER_ID>" '$1==id{print $2}')
> grep '^Cpus_allowed_list:' /proc/"$PID"/status
> CG_PATH=$(awk -F: '$2 ~ /(^|,)cpuset(,|$)/ {print $3}' /proc/"$PID"/cgroup)
> cat "/sys/fs/cgroup/cpuset${CG_PATH}/cpuset.cpus"
> ```

## 2. 通用指标解读与验收判定标准

核对 `snap_metrics` 输出时，遵守以下三条规则：

1. **按 `node_name` 匹配拓扑节点**：`node_id` 是 TAP 内部树索引，不一定等于硬件 NUMA 编号；比对时一律看 `node_name`（如 `NUMA node #0`、`socket #36`、`root`）与 `hierarchy_level`。
2. **区分“未导出序列”与“实测为 0”**：某节点无某条指标记录时记为“缺失”，不等同于 `0`。`tap_topology_node_container_count` 只统计直接分配到该节点的容器数（不累加子节点）。
3. **有效 NUMA 绑核判定**：`snap_pods` 输出的 `Cpus_allowed_list` 与 `cpuset.cpus` 必须一致，且精确等于当前节点四个 NUMA 之一（`0-23`、`24-47`、`48-71` 或 `72-95`）。

表 3　两类测试的统一通过标准与已知缺陷边界

| 测试类别 | 核心通过标准 | 当前已知缺陷（须单独记录，不与核心结论混淆） |
|---|---|---|
| 第一类：退出与保留释放 | ① 裸 `Never` Pod、多容器退出容器、Init 容器退出后均释放对应配额；② 真实 `batch/v1 Job` 的 4 个 `Completed` Pod 在**保留不删期间**，全部 7 个拓扑节点 CPU 与内存回到基线，新探针可立即复用刚释放的 NUMA 池；③ 同池删 1 留 1 精准扣减，存活容器 ID/PID/核绑定无损；④ 内存记账沿 NUMA → Socket → Root 逐层传播并归零；⑤ 只读 CRI 透传零副作用 | 两版本均存在空池直接容器数滞留为 `1`（最后一份分配释放后，空 NUMA 池的 `tap_topology_node_container_count` 未写回 `0`） |
| 第二类：重启与高密度恢复 | ① 正常重启与 `SIGKILL` 强杀后，服务自动恢复 `active`、套接字可连且指标 HTTP 200；② 重启前后全部运行中测试容器的 ID、PID、`Cpus_allowed_list`、`cpuset.cpus` 零变化；③ 缓存总数（`release-0.2`）等于底层活跃容器数（不含已退出历史容器），全部已导出拓扑指标与重启前零漂移；④ 断档期新建 Pod 能正常拉起并入账；⑤ 重启后全量删除测试 Pod，CPU/内存与缓存精确回归基线 | ① 空池计数滞留为 `1` 会在删除纯测试 NUMA 池后触发计数非零，属已知缺陷；② `release-0.2` 未合入去全局锁改动前，同时删除 100 个 Pod 期间 kubelet 可能出现部分停止超时日志，但最终应全部回收无残留 |

## 3. `release-0.2`（CRI 代理模式）手工测试步骤（工作节点）

本节所有命令均在**工作节点**执行。

### 3.1 部署后基线核对与测试命名空间初始化

按第 1.2～1.6 节完成 `release-0.2` 编译、镜像预拉取、工作节点部署及环境变量/核对函数加载后，执行以下命令核查进程哈希与监听状态，并采集无测试负载基线：

```sh
# 1. 核查服务状态、指标端口与自动拉起策略
systemctl cat kunpeng-tap | grep -E 'ExecStart|metrics-bind-address|Restart='
export TAP_METRICS_URL="http://localhost:9091/metrics" # 如服务使用其他端口请替换为实际端口
MAIN_PID=$(systemctl show kunpeng-tap -p MainPID --value)
sha256sum /proc/"$MAIN_PID"/exe /usr/local/bin/kunpeng-tap
ss -xl | grep tap-runtime-proxy

# 2. 保存无测试负载基线（确认 HTTP 200 且 tap_container_cache_total == $N_SYS）
export N_SYS=$(crictl --runtime-endpoint "$CRI_SOCK" ps --state running -q | wc -l)
echo "N_SYS=$N_SYS"
curl -fsSw 'HTTP %{http_code}\n' -o /dev/null "$TAP_METRICS_URL"
snap_metrics "$TAP_METRICS_URL" | tee /tmp/v02-base.metrics
```

后续用例统一使用独立命名空间 `tap-v02-test`，开始前先创建：

```sh
export NS="tap-v02-test"
kubectl create namespace "$NS"
```

### 3.2 第一类测试：容器退出、保留与生命周期释放（8 个用例）

> **辅助提示**：每次对比指标前后，用 `diff -u /tmp/v02-base.metrics <(snap_metrics "$TAP_METRICS_URL")` 即可一眼确认全部 7 个拓扑节点的 CPU、内存和缓存是否精确回归基线（注意排除已知的空 NUMA 池 `container_count` 从缺失/0 变为 1 的差异）。

#### 用例 R2-01：Guaranteed / Burstable 跨 4 NUMA 正常绑核

- **测试目的**：验证 Guaranteed 与 Burstable 两种 QoS 容器均被正确分类，且分散绑定到不同 NUMA 节点。
- **执行命令**：

```sh
for i in 0 1 2 3; do
  if [ $((i % 2)) -eq 0 ]; then
    CPU_LIM="100m"; MEM_LIM="64Mi"
  else
    CPU_LIM="200m"; MEM_LIM="128Mi"
  fi
  kubectl apply -n "$NS" -f - <<EOF
apiVersion: v1
kind: Pod
metadata:
  name: r2-01-p${i}
spec:
  nodeName: ${WORKER_NODE}
  restartPolicy: Never
  containers:
    - name: app
      image: ${TEST_IMAGE}
      imagePullPolicy: IfNotPresent
      command: ["/bin/sh", "-c", "exec sleep 3600"]
      resources:
        requests: { cpu: "100m", memory: "64Mi" }
        limits:   { cpu: "${CPU_LIM}", memory: "${MEM_LIM}" }
EOF
done

kubectl wait pod/r2-01-p0 pod/r2-01-p1 pod/r2-01-p2 pod/r2-01-p3 -n "$NS" --for=condition=Ready --timeout=60s

# 检查 QoS 分类与内核/cgroup 绑核
kubectl get pods -n "$NS" -o custom-columns=NAME:.metadata.name,QOS:.status.qosClass,PHASE:.status.phase
snap_pods "$NS"

# 清理并确认归回基线
kubectl delete pod r2-01-p0 r2-01-p1 r2-01-p2 r2-01-p3 -n "$NS" --wait=true
sleep 3
diff -u /tmp/v02-base.metrics <(snap_metrics "$TAP_METRICS_URL") || true
```

- **通过标准**：`p0/p2` 为 `Guaranteed`、`p1/p3` 为 `Burstable`；4 个容器的 `Cpus_allowed_list` 与 `cpuset.cpus` 均精确对应完整单 NUMA 集合且覆盖多个 NUMA 池；删除后 CPU/内存/缓存归回基线。
- **通过输出示例**：

```text
# 1. kubectl get pods 输出
NAME       QOS          PHASE
r2-01-p0   Guaranteed   Running
r2-01-p1   Burstable    Running
r2-01-p2   Guaranteed   Running
r2-01-p3   Burstable    Running

# 2. snap_pods "$NS" 输出（第 5 列内核核集合 == 第 6 列 cgroup 核集合，且覆盖 4 个单 NUMA）
r2-01-p0	app	<cid-p0>	182341	0-23	0-23
r2-01-p1	app	<cid-p1>	182405	24-47	24-47
r2-01-p2	app	<cid-p2>	182489	48-71	48-71
r2-01-p3	app	<cid-p3>	182532	72-95	72-95

# 3. 清理后 diff 输出：无任何 CPU/内存/缓存差异行（仅允许出现已知空 NUMA 池 container_count 为 1 的行）
```

#### 用例 R2-02：裸 `Never` Pod 自行退出（跳过 `StopContainer`）释放与保留期 NUMA 复用

- **测试目的**：复现并验收核心原问题——容器自行以 0 退出时 kubelet 不调用 `StopContainer`，验证 TAP 通过 `StopPodSandbox` 释放配额，且在保留 `Succeeded` Pod 期间即可允许新探针复用该 NUMA 池。
- **执行命令**：

```sh
# 1. 先创建 4 个锚点 Pod 占满 4 个 NUMA，制造复用压力
for i in 0 1 2 3; do
  kubectl apply -n "$NS" -f - <<EOF
apiVersion: v1
kind: Pod
metadata:
  name: r2-02-anchor-${i}
spec:
  nodeName: ${WORKER_NODE}
  restartPolicy: Never
  containers:
    - name: app
      image: ${TEST_IMAGE}
      imagePullPolicy: IfNotPresent
      command: ["/bin/sh", "-c", "exec sleep 3600"]
      resources:
        requests: { cpu: "100m", memory: "64Mi" }
        limits:   { cpu: "100m", memory: "64Mi" }
EOF
done
kubectl wait pod/r2-02-anchor-0 pod/r2-02-anchor-1 pod/r2-02-anchor-2 pod/r2-02-anchor-3 -n "$NS" --for=condition=Ready --timeout=60s
snap_metrics "$TAP_METRICS_URL" > /tmp/r2-02-anchor.metrics

# 2. 创建等待标记文件后自行退出的 Pod，记录其落点 NUMA（记为 NUMA_X）与 UID
kubectl apply -n "$NS" -f - <<EOF
apiVersion: v1
kind: Pod
metadata:
  name: r2-02-selfexit
spec:
  nodeName: ${WORKER_NODE}
  restartPolicy: Never
  containers:
    - name: app
      image: ${TEST_IMAGE}
      imagePullPolicy: IfNotPresent
      command: ["/bin/sh", "-c", "while [ ! -e /tmp/tap-exit ]; do sleep 1; done; exit 0"]
      resources:
        requests: { cpu: "100m", memory: "64Mi" }
        limits:   { cpu: "100m", memory: "64Mi" }
EOF
kubectl wait pod/r2-02-selfexit -n "$NS" --for=condition=Ready --timeout=60s
EXIT_UID=$(kubectl get pod r2-02-selfexit -n "$NS" -o jsonpath='{.metadata.uid}')
echo "=== 自退出 Pod 运行中落点（记为 NUMA_X）==="
snap_pods "$NS" | grep r2-02-selfexit

# 3. 触发容器内部自行正常退出（不走 kubectl delete）
SINCE=$(date '+%Y-%m-%d %H:%M:%S')
kubectl exec -n "$NS" r2-02-selfexit -- touch /tmp/tap-exit
for _ in $(seq 1 30); do
  [ "$(kubectl get pod r2-02-selfexit -n "$NS" -o jsonpath='{.status.phase}')" = "Succeeded" ] && break
  sleep 1
done
sleep 3

# 4. 关键断言：保持 r2-02-selfexit 不删，核对账本已回到锚点基线，且日志有释放记录
diff -u /tmp/r2-02-anchor.metrics <(snap_metrics "$TAP_METRICS_URL") || true
journalctl -u kunpeng-tap --since "$SINCE" --no-pager | grep "$EXIT_UID" | grep -i release

# 5. 仍保持 r2-02-selfexit 不删，创建同规格探针验证可直接复用刚释放的 NUMA_X
kubectl apply -n "$NS" -f - <<EOF
apiVersion: v1
kind: Pod
metadata:
  name: r2-02-probe
spec:
  nodeName: ${WORKER_NODE}
  restartPolicy: Never
  containers:
    - name: app
      image: ${TEST_IMAGE}
      imagePullPolicy: IfNotPresent
      command: ["/bin/sh", "-c", "exec sleep 3600"]
      resources:
        requests: { cpu: "100m", memory: "64Mi" }
        limits:   { cpu: "100m", memory: "64Mi" }
EOF
kubectl wait pod/r2-02-probe -n "$NS" --for=condition=Ready --timeout=60s
echo "=== 保留期复用探针落点（应与上方 NUMA_X 一致）==="
snap_pods "$NS" | grep r2-02-probe

# 6. 一并清理本用例全部 Pod 并核对回归基线
kubectl delete pod r2-02-selfexit r2-02-probe r2-02-anchor-0 r2-02-anchor-1 r2-02-anchor-2 r2-02-anchor-3 -n "$NS" --wait=true
sleep 3
diff -u /tmp/v02-base.metrics <(snap_metrics "$TAP_METRICS_URL") || true
```

- **通过标准**：`r2-02-selfexit` 进入 `Succeeded` 且**尚未删除**时，全部拓扑节点 CPU/内存与缓存即回到 `/tmp/r2-02-anchor.metrics`，日志出现针对 `$EXIT_UID` 的释放事件，`r2-02-probe` 在保留期内复用相同的 `NUMA_X`；全删后回归基线。
- **通过输出示例**：

```text
=== 自退出 Pod 运行中落点（记为 NUMA_X）===
r2-02-selfexit	app	<cid-exit>	183102	24-47	24-47

# 保留期 diff（r2-02-selfexit 为 Succeeded 且未删）：无任何输出（与锚点基线完全一致）

# journalctl 释放日志示例：
I1216 13:12:41.512031 28412 topology_aware.go:798] "Released resources for container" podUID="<EXIT_UID>" containerName="app" node="NUMA node #1"

=== 保留期复用探针落点（应与上方 NUMA_X 一致）===
r2-02-probe	app	<cid-probe>	183415	24-47	24-47
```

#### 用例 R2-03：真实 `batch/v1 Job` 保留 4 个 `Completed` Pod 期间配额释放

- **测试目的**：验证生产常见批处理场景——`Job` 完成后默认保留所有 `Completed` 历史 Pod 对象（不删除），此时配额必须已经完全释放并可被新 Pod 复用。
- **执行命令**：

```sh
# 1. 提交 completions=4、parallelism=2 的 Job
kubectl apply -n "$NS" -f - <<EOF
apiVersion: batch/v1
kind: Job
metadata:
  name: r2-03-done
spec:
  completions: 4
  parallelism: 2
  backoffLimit: 0
  template:
    spec:
      nodeName: ${WORKER_NODE}
      restartPolicy: Never
      terminationGracePeriodSeconds: 2
      containers:
        - name: app
          image: ${TEST_IMAGE}
          imagePullPolicy: IfNotPresent
          command: ["/bin/sh", "-c", "sleep 3; exit 0"]
          resources:
            requests: { cpu: "100m", memory: "64Mi" }
            limits:   { cpu: "100m", memory: "64Mi" }
EOF

kubectl wait job/r2-03-done --for=condition=complete -n "$NS" --timeout=90s
kubectl get pods -n "$NS" -l job-name=r2-03-done -o wide
sleep 3

# 2. 关键断言：4 个 Completed Pod 保持不删期间，核对账本与缓存已完全回到基线
diff -u /tmp/v02-base.metrics <(snap_metrics "$TAP_METRICS_URL") || true

# 3. 保持 4 个 Completed Pod 不删，创建 1 个探针 Pod 验证可正常复用已释放的 NUMA 池
kubectl apply -n "$NS" -f - <<EOF
apiVersion: v1
kind: Pod
metadata:
  name: r2-03-probe
spec:
  nodeName: ${WORKER_NODE}
  restartPolicy: Never
  containers:
    - name: app
      image: ${TEST_IMAGE}
      imagePullPolicy: IfNotPresent
      command: ["/bin/sh", "-c", "exec sleep 3600"]
      resources:
        requests: { cpu: "100m", memory: "64Mi" }
        limits:   { cpu: "100m", memory: "64Mi" }
EOF
kubectl wait pod/r2-03-probe -n "$NS" --for=condition=Ready --timeout=60s
snap_pods "$NS" | grep r2-03-probe
curl -fsS "$TAP_METRICS_URL" | grep '^tap_container_cache_total'

# 4. 先删探针确认 4 个 Completed Pod 仍存在且账本回到基线，再前台级联删除 Job
kubectl delete pod r2-03-probe -n "$NS" --wait=true
sleep 3
diff -u /tmp/v02-base.metrics <(snap_metrics "$TAP_METRICS_URL") || true
kubectl delete job r2-03-done -n "$NS" --cascade=foreground --wait=true
sleep 3
diff -u /tmp/v02-base.metrics <(snap_metrics "$TAP_METRICS_URL") || true
```

- **通过标准**：4 个 Pod 处于 `Completed` 且未删除时，7 个拓扑节点 CPU/内存精确等于 `/tmp/v02-base.metrics`，`tap_container_cache_total` 等于 `$N_SYS`；探针运行期间缓存仅增 `1`（`$N_SYS + 1`）并成功绑核；删除探针与 Job 后保持基线。
- **通过输出示例**：

```text
# 1. Job 完成后 4 个 Pod 均保留为 Completed
NAME               READY   STATUS      RESTARTS   AGE
r2-03-done-sqh7w   0/1     Completed   0          11s
r2-03-done-vvgpr   0/1     Completed   0          11s
r2-03-done-rvhpl   0/1     Completed   0          6s
r2-03-done-5gwx9   0/1     Completed   0          6s

# 2. 保留期 diff：7 个拓扑节点 CPU/内存与 tap_container_cache_total 4 无任何变化
# （若 NUMA 1/2 原先未导出计数，diff 仅出现以下已知空池滞留行，不含任何 usage 或 cache 变化）
+tap_topology_node_container_count{container_state="running",hierarchy_level="numa",node_id="1",node_name="NUMA node #1",node_type="numa node"} 1
+tap_topology_node_container_count{container_state="running",hierarchy_level="numa",node_id="3",node_name="NUMA node #2",node_type="numa node"} 1

# 3. 保留期起探针输出（以 N_SYS=4 为例）
r2-03-probe	app	<cid-probe>	184012	24-47	24-47
tap_container_cache_total 5
```

#### 用例 R2-04：双 Init 容器顺序退出后释放

- **测试目的**：验证 Init 容器退出后其分配记录不会在 Pod 销毁后永久滞留。
- **执行命令**：

```sh
kubectl apply -n "$NS" -f - <<EOF
apiVersion: v1
kind: Pod
metadata:
  name: r2-04-init
spec:
  nodeName: ${WORKER_NODE}
  restartPolicy: Never
  initContainers:
    - name: init-one
      image: ${TEST_IMAGE}
      imagePullPolicy: IfNotPresent
      command: ["/bin/sh", "-c", "exit 0"]
      resources:
        requests: { cpu: "100m", memory: "64Mi" }
        limits:   { cpu: "100m", memory: "64Mi" }
    - name: init-two
      image: ${TEST_IMAGE}
      imagePullPolicy: IfNotPresent
      command: ["/bin/sh", "-c", "exit 0"]
      resources:
        requests: { cpu: "100m", memory: "64Mi" }
        limits:   { cpu: "100m", memory: "64Mi" }
  containers:
    - name: app
      image: ${TEST_IMAGE}
      imagePullPolicy: IfNotPresent
      command: ["/bin/sh", "-c", "exec sleep 3600"]
      resources:
        requests: { cpu: "100m", memory: "64Mi" }
        limits:   { cpu: "100m", memory: "64Mi" }
EOF

kubectl wait pod/r2-04-init -n "$NS" --for=condition=Ready --timeout=60s
kubectl get pod r2-04-init -n "$NS" -o jsonpath='{range .status.initContainerStatuses[*]}{.name}:exit={.state.terminated.exitCode} {end}{"\n"}'
snap_pods "$NS" | grep r2-04-init

kubectl delete pod r2-04-init -n "$NS" --wait=true
sleep 3
diff -u /tmp/v02-base.metrics <(snap_metrics "$TAP_METRICS_URL") || true
```

- **通过标准**：`init-one`、`init-two` 退出码均为 `0`，`app` 精确绑核；删除 Pod 后 7 个拓扑节点 CPU、内存与缓存全部回到基线（无 2 个 Init 容器配额残留）。
- **通过输出示例**：

```text
init-one:exit=0 init-two:exit=0
r2-04-init	app	<cid-app>	184520	48-71	48-71

# 删除后 diff：7 个拓扑节点 CPU/内存及 tap_container_cache_total 均无差异行
```

#### 用例 R2-05：多容器 Pod 部分退出（worker 自退 + sidecar 保持运行）

- **测试目的**：验证同 Pod 内一个容器自行退出时，不能影响同 Pod 存活的 sidecar 容器，且最终销毁 Pod 时两份配额均完整释放。
- **执行命令**：

```sh
kubectl apply -n "$NS" -f - <<EOF
apiVersion: v1
kind: Pod
metadata:
  name: r2-05-partial
spec:
  nodeName: ${WORKER_NODE}
  restartPolicy: Never
  containers:
    - name: sidecar
      image: ${TEST_IMAGE}
      imagePullPolicy: IfNotPresent
      command: ["/bin/sh", "-c", "exec sleep 3600"]
      resources:
        requests: { cpu: "100m", memory: "64Mi" }
        limits:   { cpu: "100m", memory: "64Mi" }
    - name: worker
      image: ${TEST_IMAGE}
      imagePullPolicy: IfNotPresent
      command: ["/bin/sh", "-c", "while [ ! -e /tmp/tap-exit ]; do sleep 1; done; exit 0"]
      resources:
        requests: { cpu: "100m", memory: "64Mi" }
        limits:   { cpu: "100m", memory: "64Mi" }
EOF

kubectl wait pod/r2-05-partial -n "$NS" --for=condition=Ready --timeout=60s
echo "=== 退出前（sidecar 与 worker 均运行）==="
snap_pods "$NS" | grep r2-05-partial | tee /tmp/r2-05-before.txt

# 触发 worker 自行退出
kubectl exec -n "$NS" r2-05-partial -c worker -- touch /tmp/tap-exit
for _ in $(seq 1 30); do
  CODE=$(kubectl get pod r2-05-partial -n "$NS" -o jsonpath='{.status.containerStatuses[?(@.name=="worker")].state.terminated.exitCode}')
  [ "$CODE" = "0" ] && break
  sleep 1
done

echo "=== worker 退出后（核对 sidecar 的 ID、PID、CPU 集合未变）==="
snap_pods "$NS" | grep r2-05-partial

# 删除 Pod 并核对两份配额均归回基线
kubectl delete pod r2-05-partial -n "$NS" --wait=true
sleep 3
diff -u /tmp/v02-base.metrics <(snap_metrics "$TAP_METRICS_URL") || true
```

- **通过标准**：`worker` 退出后 `sidecar` 的容器 ID、PID 与 CPU 集合与 `/tmp/r2-05-before.txt` 完全一致；删除 Pod 后 7 个拓扑节点 CPU、内存与缓存精确归回基线。
- **通过输出示例**：

```text
=== 退出前（sidecar 与 worker 均运行）===
r2-05-partial	sidecar	<cid-sidecar>	185102	0-23	0-23
r2-05-partial	worker	<cid-worker>	185148	24-47	24-47

=== worker 退出后（核对 sidecar 的 ID、PID、CPU 集合未变）===
r2-05-partial	sidecar	<cid-sidecar>	185102	0-23	0-23

# 删除 Pod 后 diff：7 个拓扑节点 CPU/内存及 tap_container_cache_total 均无差异行
```

#### 用例 R2-06：同 NUMA 池多 Pod 优雅删除与防重复释放

- **测试目的**：验证同一 NUMA 池内有多个 Pod 时，删除其中一个仅扣减一份配额，不会发生重复释放（双扣），也不会干扰同池存活 Pod。
- **第一步（部署 5 个 Pod 并定位同池一对）**：

```sh
for i in 0 1 2 3 4; do
  kubectl apply -n "$NS" -f - <<EOF
apiVersion: v1
kind: Pod
metadata:
  name: r2-06-p${i}
spec:
  nodeName: ${WORKER_NODE}
  restartPolicy: Never
  containers:
    - name: app
      image: ${TEST_IMAGE}
      imagePullPolicy: IfNotPresent
      command: ["/bin/sh", "-c", "exec sleep 3600"]
      resources:
        requests: { cpu: "100m", memory: "64Mi" }
        limits:   { cpu: "100m", memory: "64Mi" }
EOF
done
kubectl wait pod/r2-06-p0 pod/r2-06-p1 pod/r2-06-p2 pod/r2-06-p3 pod/r2-06-p4 -n "$NS" --for=condition=Ready --timeout=60s

# 查看 5 个 Pod 落点，找出共享同一 CPU 集合（第 5 列相同）的两个 Pod 名
snap_pods "$NS" | grep r2-06- | tee /tmp/r2-06-before.txt
snap_metrics "$TAP_METRICS_URL" > /tmp/r2-06-before.metrics
```

- **第二步（根据上方输出填入真实的同池 Pod 名后再执行）**：

```sh
export VICTIM="<填入同池第一个 Pod 名，如 r2-06-p0>"
export SURVIVOR="<填入同池第二个 Pod 名，如 r2-06-p4>"

VICTIM_UID=$(kubectl get pod "$VICTIM" -n "$NS" -o jsonpath='{.metadata.uid}')
test -n "$VICTIM_UID" || echo "ERROR: 未查到 $VICTIM 的 UID，请检查 Pod 名"
SINCE=$(date '+%Y-%m-%d %H:%M:%S')

kubectl delete pod "$VICTIM" -n "$NS" --wait=true
sleep 3

echo "=== 存活 Pod 核对（ID/PID/CPU 集合须与 /tmp/r2-06-before.txt 一致）==="
snap_pods "$NS" | grep "$SURVIVOR"
echo "=== 删除 Pod 的释放日志条数（预期为 1）==="
journalctl -u kunpeng-tap --since "$SINCE" --no-pager | grep "$VICTIM_UID" | grep -c 'Released resources for container'
echo "=== 指标变化（对应 NUMA 应精确减少 100m / 65536 KiB，且 container_count >= 1）==="
diff -u /tmp/r2-06-before.metrics <(snap_metrics "$TAP_METRICS_URL") || true

# 清理剩余 4 个 Pod 并确认全部归回基线
kubectl delete pod -n "$NS" --all --wait=true
sleep 3
diff -u /tmp/v02-base.metrics <(snap_metrics "$TAP_METRICS_URL") || true
```

- **通过标准**：`SURVIVOR` 的容器 ID、PID 与 CPU 集合零变化；该 NUMA 池 CPU 精确减少 `100 m`、内存减少 `65,536 KiB`、`container_count ≥ 1`；TAP 日志对 `$VICTIM_UID` 仅释放 1 次；全删后 CPU/内存/缓存归回基线。
- **通过输出示例**：

```text
# 删除前 5 个 Pod 中，p0 与 p4 落在同一 NUMA 1（24-47）
r2-06-p0	app	<cid-p0>	186011	24-47	24-47
r2-06-p4	app	<cid-p4>	186290	24-47	24-47

=== 存活 Pod 核对（ID/PID/CPU 集合与删除前完全一致）===
r2-06-p4	app	<cid-p4>	186290	24-47	24-47

=== 删除 Pod 的释放日志条数（预期为 1）===
1

=== 指标变化（NUMA node #1 精确扣减 1 份，count 由 2 降为 1，无双扣）===
-tap_container_cache_total 9
+tap_container_cache_total 8
-tap_topology_node_container_count{...,node_name="NUMA node #1",...} 2
+tap_topology_node_container_count{...,node_name="NUMA node #1",...} 1
-tap_topology_node_usage{...,node_name="NUMA node #1",...,resource_type="cpu",usage_type="allocated_millicores"} 200
+tap_topology_node_usage{...,node_name="NUMA node #1",...,resource_type="cpu",usage_type="allocated_millicores"} 100
-tap_topology_node_usage{...,node_name="NUMA node #1",...,resource_type="cpu",usage_type="limit_millicores"} 200
+tap_topology_node_usage{...,node_name="NUMA node #1",...,resource_type="cpu",usage_type="limit_millicores"} 100
-tap_topology_node_usage{...,node_name="NUMA node #1",...,resource_type="cpu",usage_type="request_millicores"} 200
+tap_topology_node_usage{...,node_name="NUMA node #1",...,resource_type="cpu",usage_type="request_millicores"} 100
-tap_topology_node_usage{...,node_name="NUMA node #1",...,resource_type="memory",usage_type="allocated_kb"} 131072
+tap_topology_node_usage{...,node_name="NUMA node #1",...,resource_type="memory",usage_type="allocated_kb"} 65536
```

#### 用例 R2-07：128 MiB 内存记账与父节点传播归零

- **测试目的**：验证容器内存上限不仅记入落点 NUMA 节点，还逐层累加到父 Socket 与 `root` 节点，并在删除后逐层归零。
- **执行命令**：

```sh
kubectl apply -n "$NS" -f - <<EOF
apiVersion: v1
kind: Pod
metadata:
  name: r2-07-mem
spec:
  nodeName: ${WORKER_NODE}
  restartPolicy: Never
  containers:
    - name: app
      image: ${TEST_IMAGE}
      imagePullPolicy: IfNotPresent
      command: ["/bin/sh", "-c", "exec sleep 3600"]
      resources:
        requests: { cpu: "100m", memory: "16Mi" }
        limits:   { cpu: "100m", memory: "128Mi" }
EOF

kubectl wait pod/r2-07-mem -n "$NS" --for=condition=Ready --timeout=60s
snap_pods "$NS" | grep r2-07-mem
echo "=== 内存指标增量（对应 NUMA、父 Socket、root 均须增加 131072 KiB）==="
diff -u <(grep 'allocated_kb' /tmp/v02-base.metrics) <(snap_metrics "$TAP_METRICS_URL" | grep 'allocated_kb') || true

kubectl delete pod r2-07-mem -n "$NS" --wait=true
sleep 3
diff -u /tmp/v02-base.metrics <(snap_metrics "$TAP_METRICS_URL") || true
```

- **通过标准**：运行期间，落点 NUMA、对应父 Socket 与 `root` 节点的 `allocated_kb` 均精准增加 `131072`（`128 × 1024 KiB`）；删除后全部层级精确归回基线。
- **通过输出示例**：

```text
r2-07-mem	app	<cid-mem>	187104	24-47	24-47

=== 内存指标增量（NUMA node #1、父 socket #36、root 同步增加 131072 KiB）===
-tap_topology_node_usage{hierarchy_level="numa",...,node_name="NUMA node #1",...,usage_type="allocated_kb"} 0
+tap_topology_node_usage{hierarchy_level="numa",...,node_name="NUMA node #1",...,usage_type="allocated_kb"} 131072
-tap_topology_node_usage{hierarchy_level="socket",...,node_name="socket #36",...,usage_type="allocated_kb"} 0
+tap_topology_node_usage{hierarchy_level="socket",...,node_name="socket #36",...,usage_type="allocated_kb"} 131072
-tap_topology_node_usage{hierarchy_level="virtual",...,node_name="root",...,usage_type="allocated_kb"} 348160
+tap_topology_node_usage{hierarchy_level="virtual",...,node_name="root",...,usage_type="allocated_kb"} 479232

# 删除后 diff：上述三层 allocated_kb 全部回退到基线（0 / 0 / 348160）
```

#### 用例 R2-08：只读 CRI 透传可用性与零副作用

- **测试目的**：验证 TAP 代理对不拦截的只读与诊断类 CRI 调用（版本、状态、列表、详情、Exec、Stats、Logs）完全透传且一致，且不会篡改资源账本或缓存。
- **执行命令**：

```sh
kubectl apply -n "$NS" -f - <<EOF
apiVersion: v1
kind: Pod
metadata:
  name: r2-08-pass
spec:
  nodeName: ${WORKER_NODE}
  restartPolicy: Never
  containers:
    - name: app
      image: ${TEST_IMAGE}
      imagePullPolicy: IfNotPresent
      command: ["/bin/sh", "-c", "echo tap-log-marker; exec sleep 3600"]
      resources:
        requests: { cpu: "100m", memory: "64Mi" }
        limits:   { cpu: "100m", memory: "64Mi" }
EOF

kubectl wait pod/r2-08-pass -n "$NS" --for=condition=Ready --timeout=60s
sleep 3
snap_metrics "$TAP_METRICS_URL" > /tmp/r2-08-before.metrics

# 1. 验证 kubectl exec 继承容器绑核，kubectl logs 可读
CTR_CPUS=$(snap_pods "$NS" | awk '$1=="r2-08-pass"{print $5}')
EXEC_CPUS=$(kubectl exec -n "$NS" r2-08-pass -- awk '/^Cpus_allowed_list:/{print $2}' /proc/self/status)
echo "容器核=$CTR_CPUS  exec进程核=$EXEC_CPUS"
kubectl logs -n "$NS" r2-08-pass | grep -q 'tap-log-marker' && echo "logs OK"

# 2. 获取活跃容器 ID 与 Ready 沙箱 ID 并校验非空
CID=$(snap_pods "$NS" | awk '$1=="r2-08-pass"{print $3}')
SID=$(crictl --runtime-endpoint "$CRI_SOCK" pods -q --state Ready --namespace "^${NS}$" --name "^r2-08-pass$")
echo "CID=$CID  SID=$SID"
[ -n "$CID" ] && [ -n "$SID" ] || echo "ERROR: 未获取到有效 CID 或 SID"

# 3. 对比底层 containerd 与 TAP 代理的只读 CRI 调用
diff -u <(crictl --runtime-endpoint "$CRI_SOCK" version) <(crictl --runtime-endpoint "$TAP_PROXY_SOCK" version) && echo "Version 一致"
crictl --runtime-endpoint "$TAP_PROXY_SOCK" info | grep -E 'RuntimeReady|NetworkReady'
diff -u <(crictl --runtime-endpoint "$CRI_SOCK" pods -q --namespace "^${NS}$" | sort) \
        <(crictl --runtime-endpoint "$TAP_PROXY_SOCK" pods -q --namespace "^${NS}$" | sort) && echo "ListPodSandbox 一致"
diff -u <(crictl --runtime-endpoint "$CRI_SOCK" ps -a -q --label "io.kubernetes.pod.namespace=${NS}" | sort) \
        <(crictl --runtime-endpoint "$TAP_PROXY_SOCK" ps -a -q --label "io.kubernetes.pod.namespace=${NS}" | sort) && echo "ListContainers 一致"
crictl --runtime-endpoint "$TAP_PROXY_SOCK" inspect "$CID" | grep -E '"state":|"pid":' | head -n 4
crictl --runtime-endpoint "$TAP_PROXY_SOCK" inspectp "$SID" | grep '"state":' | head -n 2
crictl --runtime-endpoint "$TAP_PROXY_SOCK" exec -s "$CID" echo tap-exec-ok
crictl --runtime-endpoint "$TAP_PROXY_SOCK" exec "$CID" echo tap-stream-ok
crictl --runtime-endpoint "$TAP_PROXY_SOCK" stats -o json --id "$CID" | grep -q "$CID" && echo "ContainerStats OK"
crictl --runtime-endpoint "$TAP_PROXY_SOCK" statsp -o json --id "$SID" | grep -q "$SID" && echo "PodSandboxStats OK"

# 4. 核对全部只读调用后账本与缓存零变化
diff -u /tmp/r2-08-before.metrics <(snap_metrics "$TAP_METRICS_URL") && echo "只读调用零副作用 PASS"

kubectl delete pod r2-08-pass -n "$NS" --wait=true
sleep 3
```

- **通过标准**：`exec` 核集合等于容器核集合，`logs` 包含标记，全部 CRI 透传接口返回正确且与直连 containerd 一致，全部只读调用前后指标与缓存完全相等（`diff` 无输出）。
- **通过输出示例**：

```text
容器核=24-47  exec进程核=24-47
logs OK
Version 一致
      "type": "RuntimeReady", "status": true
      "type": "NetworkReady", "status": true
ListPodSandbox 一致
ListContainers 一致
    "state": "CONTAINER_RUNNING",
    "pid": 187612,
    "state": "SANDBOX_READY",
tap-exec-ok
tap-stream-ok
ContainerStats OK
PodSandboxStats OK
只读调用零副作用 PASS
```

### 3.3 第二类测试：插件重启、强杀恢复与单节点 100 Pod 压测（3 个用例）

#### 用例 R2-09：活跃容器 + 历史已退出容器并存时正常重启 TAP 恢复

- **测试目的**：验证 TAP 正常重启时只恢复底层真实运行中的容器缓存与资源账本，不会把历史已退出的容器重新算入缓存或账本。
- **执行命令**：

```sh
# 1. 创建 4 个常驻 Guaranteed Pod + 1 个立即退出的历史 Pod（保持 Succeeded 不删）
for i in 0 1 2 3; do
  kubectl apply -n "$NS" -f - <<EOF
apiVersion: v1
kind: Pod
metadata:
  name: r2-09-live-${i}
spec:
  nodeName: ${WORKER_NODE}
  restartPolicy: Never
  containers:
    - name: app
      image: ${TEST_IMAGE}
      imagePullPolicy: IfNotPresent
      command: ["/bin/sh", "-c", "exec sleep 3600"]
      resources:
        requests: { cpu: "100m", memory: "64Mi" }
        limits:   { cpu: "100m", memory: "64Mi" }
EOF
done
kubectl apply -n "$NS" -f - <<EOF
apiVersion: v1
kind: Pod
metadata:
  name: r2-09-hist
spec:
  nodeName: ${WORKER_NODE}
  restartPolicy: Never
  containers:
    - name: app
      image: ${TEST_IMAGE}
      imagePullPolicy: IfNotPresent
      command: ["/bin/sh", "-c", "exit 0"]
      resources:
        requests: { cpu: "100m", memory: "64Mi" }
        limits:   { cpu: "100m", memory: "64Mi" }
EOF

kubectl wait pod/r2-09-live-0 pod/r2-09-live-1 pod/r2-09-live-2 pod/r2-09-live-3 -n "$NS" --for=condition=Ready --timeout=60s
for _ in $(seq 1 30); do
  [ "$(kubectl get pod r2-09-hist -n "$NS" -o jsonpath='{.status.phase}')" = "Succeeded" ] && break
  sleep 1
done
sleep 3

# 2. 保存重启前快照与 PID
snap_pods "$NS" > /tmp/r2-09-pre.pods
snap_metrics "$TAP_METRICS_URL" > /tmp/r2-09-pre.metrics
OLD_PID=$(systemctl show kunpeng-tap -p MainPID --value)

# 3. 执行正常重启并等待恢复
systemctl restart kunpeng-tap
sleep 3
NEW_PID=$(systemctl show kunpeng-tap -p MainPID --value)
echo "PID: $OLD_PID -> $NEW_PID, State: $(systemctl is-active kunpeng-tap)"

# 4. 核对 4 个活跃容器未变、缓存等于 N_SYS+4（不含历史退出 Pod）、各 NUMA 账本零漂移
diff -u /tmp/r2-09-pre.pods <(snap_pods "$NS") && echo "活跃容器 ID/PID/核绑定零变化"
echo "底层运行容器数: $(crictl --runtime-endpoint "$CRI_SOCK" ps --state running -q | wc -l)"
curl -fsS "$TAP_METRICS_URL" | grep '^tap_container_cache_total'
diff -u /tmp/r2-09-pre.metrics <(snap_metrics "$TAP_METRICS_URL") && echo "重启前后指标零漂移"

# 5. 删除全部测试 Pod，核对 CPU/内存/缓存归回基线（记录空 NUMA 池计数是否滞留为 1）
kubectl delete pod -n "$NS" --all --wait=true
sleep 3
diff -u /tmp/v02-base.metrics <(snap_metrics "$TAP_METRICS_URL") || true
```

- **通过标准**：服务重启成功且 `NEW_PID != OLD_PID`；4 个活跃容器 ID/PID/核绑定零变化；`tap_container_cache_total` 精确等于 `$N_SYS + 4`（不把 `r2-09-hist` 算进去）；7 个拓扑节点 CPU/内存与重启前零漂移；全删后 CPU/内存与缓存归回基线（空池计数若滞留为 `1` 按表 3 单独记录）。
- **通过输出示例**（以 `$N_SYS=4` 为例）：

```text
PID: 10421 -> 28904, State: active
活跃容器 ID/PID/核绑定零变化
底层运行容器数: 8
tap_container_cache_total 8
重启前后指标零漂移
```

#### 用例 R2-10：`SIGKILL` 强杀 TAP + 断档期新建 Pod 自动拉起与恢复

- **测试目的**：模拟 TAP 进程异常崩溃，且在代理套接字断档期间恰有新 Pod 提交，验证 systemd 自动拉起、旧套接字不阻塞启动、在跑容器零中断、断档期 Pod 恢复就绪且账本精确包含新旧 5 个 Pod。
- **执行命令**：

```sh
# 1. 先重启一次 TAP 清空上一用例可能遗留的空池计数，确认干净基线
systemctl restart kunpeng-tap && sleep 2
snap_metrics "$TAP_METRICS_URL" > /tmp/r2-10-base.metrics

# 2. 创建 4 个常驻 Pod（每 NUMA 1 个）
for i in 0 1 2 3; do
  kubectl apply -n "$NS" -f - <<EOF
apiVersion: v1
kind: Pod
metadata:
  name: r2-10-live-${i}
spec:
  nodeName: ${WORKER_NODE}
  restartPolicy: Never
  containers:
    - name: app
      image: ${TEST_IMAGE}
      imagePullPolicy: IfNotPresent
      command: ["/bin/sh", "-c", "exec sleep 3600"]
      resources:
        requests: { cpu: "100m", memory: "64Mi" }
        limits:   { cpu: "100m", memory: "64Mi" }
EOF
done
kubectl wait pod/r2-10-live-0 pod/r2-10-live-1 pod/r2-10-live-2 pod/r2-10-live-3 -n "$NS" --for=condition=Ready --timeout=60s
sleep 3
snap_pods "$NS" > /tmp/r2-10-pre.pods

BEFORE_PID=$(systemctl show kunpeng-tap -p MainPID --value)
BEFORE_NR=$(systemctl show kunpeng-tap -p NRestarts --value)

# 3. SIGKILL 强杀 TAP，并立即在断档期提交第 5 个 Pod
systemctl kill --signal=SIGKILL -- kunpeng-tap
kubectl apply -n "$NS" -f - <<EOF
apiVersion: v1
kind: Pod
metadata:
  name: r2-10-outage
spec:
  nodeName: ${WORKER_NODE}
  restartPolicy: Never
  containers:
    - name: app
      image: ${TEST_IMAGE}
      imagePullPolicy: IfNotPresent
      command: ["/bin/sh", "-c", "exec sleep 3600"]
      resources:
        requests: { cpu: "100m", memory: "64Mi" }
        limits:   { cpu: "100m", memory: "64Mi" }
EOF

# 4. 等待 systemd 自动拉起 TAP（含 RestartSec 等待，通常 6~8 秒）
for _ in $(seq 1 60); do
  NOW_PID=$(systemctl show kunpeng-tap -p MainPID --value)
  NOW_STATE=$(systemctl show kunpeng-tap -p ActiveState --value)
  if [ "$NOW_STATE" = "active" ] && [ "$NOW_PID" != "$BEFORE_PID" ] && [ "$NOW_PID" != "0" ]; then
    break
  fi
  sleep 1
done
AFTER_NR=$(systemctl show kunpeng-tap -p NRestarts --value)
echo "TAP 自动拉起: PID $BEFORE_PID -> $NOW_PID, NRestarts $BEFORE_NR -> $AFTER_NR"

# 5. 等待断档期 Pod 就绪，核对原 4 个容器零变化 + 新第 5 个绑核 + 与基线比对增量（含全部 5 个 Pod）
kubectl wait pod/r2-10-outage -n "$NS" --for=condition=Ready --timeout=90s
sleep 3
diff -u /tmp/r2-10-pre.pods <(snap_pods "$NS" | grep r2-10-live-) && echo "原有 4 容器零变化"
snap_pods "$NS" | grep r2-10-outage
echo "底层运行容器数: $(crictl --runtime-endpoint "$CRI_SOCK" ps --state running -q | wc -l)"
diff -u /tmp/r2-10-base.metrics <(snap_metrics "$TAP_METRICS_URL") || true

# 6. 清理并核对回归基线
kubectl delete pod -n "$NS" --all --wait=true
sleep 3
diff -u /tmp/r2-10-base.metrics <(snap_metrics "$TAP_METRICS_URL") || true
```

- **通过标准**：`NRestarts` 递增 1；`r2-10-outage` 成功进入 `Running` 且精确绑核；原有 4 个容器 ID/PID/CPU 集合零变化；与 `/tmp/r2-10-base.metrics` 对比：`tap_container_cache_total` 增加 `5`（等于 `$N_SYS + 5`），4 个 NUMA 节点的 CPU 请求合计增加 `500 m`、内存增加 `327,680 KiB`（每 NUMA 1 个 + 其中 1 个 NUMA 2 个）；全删后 CPU/内存/缓存归回基线。
- **通过输出示例**（以 `$N_SYS=4`、断档期 Pod 落入 NUMA 1 为例）：

```text
TAP 自动拉起: PID 28904 -> 31205, NRestarts 0 -> 1
原有 4 容器零变化
r2-10-outage	app	<cid-outage>	188940	24-47	24-47
底层运行容器数: 9

# 与 /tmp/r2-10-base.metrics 对比关键增量：
-tap_container_cache_total 4
+tap_container_cache_total 9
# NUMA 0：request 100 -> 200 (+100), memory 0 -> 65536 (+65536), count 1 -> 2
# NUMA 1：request   0 -> 200 (+200), memory 0 -> 131072 (+131072), count 0 -> 2
# NUMA 2：request   0 -> 100 (+100), memory 0 -> 65536 (+65536), count 0 -> 1
# NUMA 3：request   0 -> 100 (+100), memory 0 -> 65536 (+65536), count 0 -> 1
```

#### 用例 R2-11：单节点 100 Pod 高密度混合负载优雅重启与 `SIGKILL` 恢复

- **测试目的**：验证节点接近 110 Pod 槽位上限（`$N_SYS + 100`）时，正常重启与 `SIGKILL` 强杀重启均能在可控时间内完整重建全部 100 个测试容器缓存与 7 层拓扑账本，且重启后可全量释放归零。
- **执行命令**：

```sh
# 1. 分 5 批（每批 20 个）创建 60 个 Guaranteed (100m/32Mi) + 40 个 Burstable (req 100m/32Mi, lim 200m/64Mi)
kubectl get ns tap-v02-100pods >/dev/null 2>&1 || kubectl create namespace tap-v02-100pods
NS=tap-v02-100pods COUNT=100 GUAR_COUNT=60 MEM_REQ=32Mi BURST_MEM_LIMIT=64Mi BATCH_SIZE=20 NODE="$WORKER_NODE" \
python3 - <<'PY'
import json, os, subprocess, time
ns, total, guar = os.environ["NS"], int(os.environ["COUNT"]), int(os.environ["GUAR_COUNT"])
mem_req, burst_mem_lim = os.environ["MEM_REQ"], os.environ["BURST_MEM_LIMIT"]
batch, node = int(os.environ["BATCH_SIZE"]), os.environ["NODE"]
image = os.environ.get("TEST_IMAGE", "docker.m.daocloud.io/library/nginx:latest")
for start in range(0, total, batch):
    end = min(start + batch, total)
    items = []
    for i in range(start, end):
        b = i >= guar
        items.append({
            "apiVersion": "v1", "kind": "Pod", "metadata": {"name": f"test-{i:03d}", "namespace": ns},
            "spec": {
                "nodeName": node, "restartPolicy": "Never", "terminationGracePeriodSeconds": 2,
                "automountServiceAccountToken": False,
                "containers": [{
                    "name": "app", "image": image, "imagePullPolicy": "IfNotPresent",
                    "command": ["/bin/sh", "-c", "exec sleep 3600"],
                    "resources": {
                        "requests": {"cpu": "100m", "memory": mem_req},
                        "limits": {"cpu": "200m" if b else "100m", "memory": burst_mem_lim if b else mem_req},
                    },
                }],
            },
        })
    subprocess.run(["kubectl", "create", "-f", "-"], input=json.dumps({"apiVersion": "v1", "kind": "List", "items": items}), text=True, check=True)
    for _ in range(180):
        out = json.loads(subprocess.check_output(["kubectl", "get", "pods", "-n", ns, "-o", "json"]))
        ready = 0
        for p in out["items"]:
            cs = p.get("status", {}).get("containerStatuses", [])
            if p["metadata"]["name"].startswith("test-") and p.get("status", {}).get("phase") == "Running" and cs and all(c.get("ready") for c in cs):
                ready += 1
        if ready >= end:
            print(f"Batch ready: {ready}/{total}")
            break
        time.sleep(1)
    else:
        raise RuntimeError(f"Timeout waiting for {end} Pods")
PY

# 2. 保存重启前快照（应为 100 行，Root 相对基线增加 req 10000m / lim 14000m / alloc 14000m / mem 4587520 KiB）
snap_pods tap-v02-100pods > /tmp/r2-11-pre.pods
wc -l /tmp/r2-11-pre.pods
snap_metrics "$TAP_METRICS_URL" > /tmp/r2-11-pre.metrics

# 3. 优雅重启并计时核对（先确认 Starting containerd server 就绪日志，再抓取指标消除竞态，超时上限 30 秒）
OLD_PID=$(systemctl show kunpeng-tap -p MainPID --value)
SINCE=$(date '+%Y-%m-%d %H:%M:%S')
CURSOR=$(journalctl -u kunpeng-tap -n 1 --show-cursor --no-pager | awk '/-- cursor:/{print $NF}')
T0=$(date +%s%3N)
systemctl restart kunpeng-tap

READY=0
for _ in $(seq 1 600); do
  NEW_PID=$(systemctl show kunpeng-tap -p MainPID --value)
  STATE=$(systemctl show kunpeng-tap -p ActiveState --value)
  if [ "$STATE" = "active" ] && [ "$NEW_PID" != "$OLD_PID" ] && [ "$NEW_PID" != "0" ]; then
    if [ -n "$CURSOR" ]; then
      LOGS=$(journalctl -u kunpeng-tap _PID="$NEW_PID" --after-cursor="$CURSOR" --no-pager -o cat)
    else
      LOGS=$(journalctl -u kunpeng-tap _PID="$NEW_PID" --since="$SINCE" --no-pager -o cat)
    fi
    if printf '%s\n' "$LOGS" | grep -q 'Starting containerd server' \
       && snap_metrics "$TAP_METRICS_URL" >/tmp/r2-11-graceful.metrics 2>/dev/null; then
      T1=$(date +%s%3N)
      READY=1
      echo "优雅重启恢复耗时: $((T1 - T0)) ms, 插入容器条数: $(printf '%s\n' "$LOGS" | grep -c 'Inserting container')"
      printf '%s\n' "$LOGS" | grep -E '(^E[0-9]{4}|panic:)' || echo "无异常错误日志"
      break
    fi
  fi
  sleep 0.05
done
[ "$READY" -eq 1 ] || echo "ERROR: 优雅重启 30 秒内未就绪，请检查 journalctl -u kunpeng-tap"
diff -u /tmp/r2-11-pre.pods <(snap_pods tap-v02-100pods) && echo "优雅重启 100 容器零变化"
diff -u /tmp/r2-11-pre.metrics /tmp/r2-11-graceful.metrics && echo "优雅重启全指标零漂移"

# 4. SIGKILL 强杀自动拉起并计时核对（安全强杀，超时上限 60 秒）
BEFORE_NR=$(systemctl show kunpeng-tap -p NRestarts --value)
KILL_PID=$(systemctl show kunpeng-tap -p MainPID --value)
SINCE=$(date '+%Y-%m-%d %H:%M:%S')
CURSOR=$(journalctl -u kunpeng-tap -n 1 --show-cursor --no-pager | awk '/-- cursor:/{print $NF}')
T0=$(date +%s%3N)
systemctl kill --signal=SIGKILL -- kunpeng-tap

READY=0
for _ in $(seq 1 600); do
  NEW_PID=$(systemctl show kunpeng-tap -p MainPID --value)
  STATE=$(systemctl show kunpeng-tap -p ActiveState --value)
  if [ "$STATE" = "active" ] && [ "$NEW_PID" != "$KILL_PID" ] && [ "$NEW_PID" != "0" ]; then
    if [ -n "$CURSOR" ]; then
      LOGS=$(journalctl -u kunpeng-tap _PID="$NEW_PID" --after-cursor="$CURSOR" --no-pager -o cat)
    else
      LOGS=$(journalctl -u kunpeng-tap _PID="$NEW_PID" --since="$SINCE" --no-pager -o cat)
    fi
    if printf '%s\n' "$LOGS" | grep -q 'Starting containerd server' \
       && snap_metrics "$TAP_METRICS_URL" >/tmp/r2-11-sigkill.metrics 2>/dev/null; then
      T1=$(date +%s%3N)
      READY=1
      echo "SIGKILL 恢复耗时: $((T1 - T0)) ms, NRestarts: $BEFORE_NR -> $(systemctl show kunpeng-tap -p NRestarts --value)"
      break
    fi
  fi
  sleep 0.1
done
[ "$READY" -eq 1 ] || echo "ERROR: SIGKILL 后 60 秒内未恢复，请检查 journalctl -u kunpeng-tap"
diff -u /tmp/r2-11-pre.pods <(snap_pods tap-v02-100pods) && echo "SIGKILL 100 容器零变化"
diff -u /tmp/r2-11-pre.metrics /tmp/r2-11-sigkill.metrics && echo "SIGKILL 全指标零漂移"

# 5. 正常全量删除并核对回归基线（切勿 --force，期间勿重启 TAP）
DEL_SINCE=$(date '+%Y-%m-%d %H:%M:%S')
kubectl delete namespace tap-v02-100pods --wait=true --timeout=300s
sleep 5
echo "底层运行容器数: $(crictl --runtime-endpoint "$CRI_SOCK" ps --state running -q | wc -l)"
diff -u /tmp/v02-base.metrics <(snap_metrics "$TAP_METRICS_URL") || true
echo "删除期间 kubelet 超时条数: $(journalctl -u kubelet --since "$DEL_SINCE" --no-pager | grep -c 'context deadline exceeded' || true)"
```

- **通过标准**：优雅重启参考耗时 1～2 秒内（同机实测约 0.37 秒）、`SIGKILL` 参考耗时 6～8 秒内（含 `RestartSec=5s`）；两次重启后 `diff` 均为零差异，缓存保持 `$N_SYS + 100`，日志无 `E` 级别错误或 panic；删除命名空间后运行容器数与缓存回到 `$N_SYS`，7 个拓扑节点 CPU 与内存回归 `/tmp/v02-base.metrics`。
- **通过输出示例**（以 `$N_SYS=4` 为例）：

```text
Batch ready: 20/100
Batch ready: 40/100
Batch ready: 60/100
Batch ready: 80/100
Batch ready: 100/100
100 /tmp/r2-11-pre.pods

优雅重启恢复耗时: 368 ms, 插入容器条数: 104
无异常错误日志
优雅重启 100 容器零变化
优雅重启全指标零漂移

SIGKILL 恢复耗时: 5453 ms, NRestarts: 0 -> 1
SIGKILL 100 容器零变化
SIGKILL 全指标零漂移

# 删除命名空间后：
底层运行容器数: 4
# diff 中 tap_container_cache_total 回到 4，7 个拓扑节点 CPU/内存全回基线
```

### 3.4 工作节点现场恢复

```sh
kubectl delete namespace tap-v02-test tap-v02-100pods --wait=true --timeout=120s --ignore-not-found

cp -p /usr/local/bin/kunpeng-tap /usr/local/bin/kunpeng-tap.bak-tested
cp -p /usr/local/bin/kunpeng-tap.bak-baseline /usr/local/bin/.kunpeng-tap.restore
mv -f /usr/local/bin/.kunpeng-tap.restore /usr/local/bin/kunpeng-tap
systemctl restart kunpeng-tap
sleep 2

MAIN_PID=$(systemctl show kunpeng-tap -p MainPID --value)
cmp /proc/"$MAIN_PID"/exe /usr/local/bin/kunpeng-tap.bak-baseline && echo "工作节点二进制已还原"
curl -fsS "$TAP_METRICS_URL" | grep '^tap_container_cache_total'
rm -f /tmp/kunpeng-tap-candidate /tmp/v02-base.metrics /tmp/r2-*
```

## 4. `release-0.3`（NRI 模式）手工测试步骤（控制面节点）

本节所有命令均在**控制面节点**执行，**切勿触碰工作节点的任何服务或配置**。请先按第 1.2～1.6 节完成 `release-0.3` 编译、镜像预拉取、NRI 开启与临时服务启动，并在控制面节点 Bash 中加载环境变量及 `snap_metrics`、`snap_pods` 函数。

### 4.1 部署后基线核对与测试命名空间初始化

```sh
export NRI_METRICS_URL="http://localhost:9091/metrics"
export N_SYS=$(crictl --runtime-endpoint "$CRI_SOCK" ps --state running -q | wc -l)
export NRI_NS="tap-nri-test"
kubectl create namespace "$NRI_NS"

systemctl is-active kunpeng-tap-nri
journalctl -u containerd --since "2 minutes ago" --no-pager | grep -i nri
journalctl -u kunpeng-tap-nri --since "2 minutes ago" --no-pager \
  | grep -E '(Synchronizing NRI plugin|Completed rebuilding allocations from cache|^E[0-9]{4}|panic:)'
curl -fsSw 'HTTP %{http_code}\n' -o /dev/null "$NRI_METRICS_URL"
snap_metrics "$NRI_METRICS_URL" | tee /tmp/nri-base.metrics
```

预期 containerd 日志记录 NRI 插件已连接，TAP 日志输出 `Completed rebuilding allocations from cache`（`totalContainers=$N_SYS`），`tap_proxy_up 1`，7 个拓扑节点用量均为 `0`。

### 4.2 第一类测试：自退出、Job `Completed` 保留与多容器释放（4 个用例）

#### 用例 R3-01：4 个 Guaranteed Pod 跨 NUMA 绑核与归零

- **测试目的**：验证 NRI 模式下容器均分 4 个 NUMA 池并精确绑核，删除后 7 个拓扑节点 CPU 与内存归零。
- **执行命令**：

```sh
for i in 0 1 2 3; do
  kubectl apply -n "$NRI_NS" -f - <<EOF
apiVersion: v1
kind: Pod
metadata:
  name: r3-01-p${i}
spec:
  nodeName: ${CONTROL_NODE}
  restartPolicy: Never
  tolerations: [{ key: node-role.kubernetes.io/control-plane, operator: Exists, effect: NoSchedule }]
  containers:
    - name: app
      image: ${TEST_IMAGE}
      imagePullPolicy: IfNotPresent
      command: ["/bin/sh", "-c", "exec sleep 3600"]
      resources:
        requests: { cpu: "100m", memory: "64Mi" }
        limits:   { cpu: "100m", memory: "64Mi" }
EOF
done
kubectl wait pod/r3-01-p0 pod/r3-01-p1 pod/r3-01-p2 pod/r3-01-p3 -n "$NRI_NS" --for=condition=Ready --timeout=60s
snap_pods "$NRI_NS"
snap_metrics "$NRI_METRICS_URL" | grep 'hierarchy_level="numa"'

kubectl delete pod r3-01-p0 r3-01-p1 r3-01-p2 r3-01-p3 -n "$NRI_NS" --wait=true
sleep 3
snap_metrics "$NRI_METRICS_URL"
```

- **通过标准**：4 个 Pod 分别落入 `0-23`、`24-47`、`48-71`、`72-95`，每 NUMA 为 `100 m / 65536 KiB`；全删后全部 28 条 CPU/内存用量归零（记录 4 个空 NUMA 池 `container_count` 是否滞留为 `1`）。
- **通过输出示例**：

```text
# 1. 运行期 snap_pods "$NRI_NS"
r3-01-p0	app	<cid-p0>	241102	0-23	0-23
r3-01-p1	app	<cid-p1>	241188	24-47	24-47
r3-01-p2	app	<cid-p2>	241245	48-71	48-71
r3-01-p3	app	<cid-p3>	241309	72-95	72-95

# 2. 运行期每 NUMA 用量（4 个 NUMA 各为 100m / 65536 KiB / count 1）
tap_topology_node_container_count{...,node_name="NUMA node #0"} 1
tap_topology_node_usage{...,node_name="NUMA node #0",resource_type="cpu",usage_type="allocated_millicores"} 100
tap_topology_node_usage{...,node_name="NUMA node #0",resource_type="cpu",usage_type="limit_millicores"} 100
tap_topology_node_usage{...,node_name="NUMA node #0",resource_type="cpu",usage_type="request_millicores"} 100
tap_topology_node_usage{...,node_name="NUMA node #0",resource_type="memory",usage_type="allocated_kb"} 65536

# 3. 全删后：全部 28 条 tap_topology_node_usage 结尾数值均为 0
# （已知缺陷：4 个空 NUMA 池的 tap_topology_node_container_count 仍显示 1）
```

#### 用例 R3-02：裸 `Never` Pod 自行退出保留与探针复用

- **测试目的**：验证裸 Pod 自行正常退出后，保持对象不删期间配额已立即释放，新探针可正常均分 4 个 NUMA 池。
- **执行命令**：

```sh
kubectl apply -n "$NRI_NS" -f - <<EOF
apiVersion: v1
kind: Pod
metadata:
  name: r3-02-bare
spec:
  nodeName: ${CONTROL_NODE}
  restartPolicy: Never
  tolerations: [{ key: node-role.kubernetes.io/control-plane, operator: Exists, effect: NoSchedule }]
  containers:
    - name: app
      image: ${TEST_IMAGE}
      imagePullPolicy: IfNotPresent
      command: ["/bin/sh", "-c", "sleep 6; exit 0"]
      resources:
        requests: { cpu: "100m", memory: "64Mi" }
        limits:   { cpu: "100m", memory: "64Mi" }
EOF
for _ in $(seq 1 30); do
  [ "$(kubectl get pod r3-02-bare -n "$NRI_NS" -o jsonpath='{.status.phase}')" = "Succeeded" ] && break
  sleep 1
done
sleep 2

# 保持 r3-02-bare 不删，核对用量全零，并起 4 个探针均分 4 个 NUMA
snap_metrics "$NRI_METRICS_URL" | grep 'tap_topology_node_usage'
for i in 0 1 2 3; do
  kubectl apply -n "$NRI_NS" -f - <<EOF
apiVersion: v1
kind: Pod
metadata:
  name: r3-02-probe-${i}
spec:
  nodeName: ${CONTROL_NODE}
  restartPolicy: Never
  tolerations: [{ key: node-role.kubernetes.io/control-plane, operator: Exists, effect: NoSchedule }]
  containers:
    - name: app
      image: ${TEST_IMAGE}
      imagePullPolicy: IfNotPresent
      command: ["/bin/sh", "-c", "exec sleep 3600"]
      resources:
        requests: { cpu: "100m", memory: "64Mi" }
        limits:   { cpu: "100m", memory: "64Mi" }
EOF
done
kubectl wait pod/r3-02-probe-0 pod/r3-02-probe-1 pod/r3-02-probe-2 pod/r3-02-probe-3 -n "$NRI_NS" --for=condition=Ready --timeout=60s
snap_pods "$NRI_NS"
snap_metrics "$NRI_METRICS_URL" | grep 'hierarchy_level="numa"'

# 删除全部 Pod 并核对 7 节点用量归零
kubectl delete pod -n "$NRI_NS" --all --wait=true
sleep 3
snap_metrics "$NRI_METRICS_URL" | grep 'tap_topology_node_usage'
```

- **通过标准**：`r3-02-bare` 保留期间 7 节点用量全 `0`；4 个探针均分 4 个 NUMA（每池 `100 m / 65536 KiB`）；删除后全部 28 条用量归零。
- **通过输出示例**：

```text
# 1. r3-02-bare 保持 Succeeded 不删期间：全部 28 条 tap_topology_node_usage 均为 0
tap_topology_node_usage{hierarchy_level="virtual",...,node_name="root",...,usage_type="request_millicores"} 0
tap_topology_node_usage{hierarchy_level="virtual",...,node_name="root",...,usage_type="allocated_kb"} 0

# 2. 保留期 4 个探针均匀落入 4 个 NUMA
r3-02-probe-0	app	<cid-pr0>	242011	0-23	0-23
r3-02-probe-1	app	<cid-pr1>	242074	24-47	24-47
r3-02-probe-2	app	<cid-pr2>	242138	48-71	48-71
r3-02-probe-3	app	<cid-pr3>	242195	72-95	72-95

# 3. 删除全部 Pod 后：全部 28 条 tap_topology_node_usage 归 0
```

#### 用例 R3-03：真实 `batch/v1 Job` 保留 4 个 `Completed` Pod 期间释放

- **测试目的**：验证 NRI 模式下 `Job` 完成后保留 4 个 `Completed` Pod 对象时，配额均已提前释放且可复用。
- **执行命令**：

```sh
kubectl apply -n "$NRI_NS" -f - <<EOF
apiVersion: batch/v1
kind: Job
metadata:
  name: r3-03-done
spec:
  completions: 4
  parallelism: 2
  backoffLimit: 0
  template:
    spec:
      nodeName: ${CONTROL_NODE}
      restartPolicy: Never
      terminationGracePeriodSeconds: 1
      tolerations: [{ key: node-role.kubernetes.io/control-plane, operator: Exists, effect: NoSchedule }]
      containers:
        - name: app
          image: ${TEST_IMAGE}
          imagePullPolicy: IfNotPresent
          command: ["/bin/sh", "-c", "sleep 3; exit 0"]
          resources:
            requests: { cpu: "100m", memory: "64Mi" }
            limits:   { cpu: "100m", memory: "64Mi" }
EOF

kubectl wait job/r3-03-done --for=condition=complete -n "$NRI_NS" --timeout=90s
kubectl get pods -n "$NRI_NS" -l job-name=r3-03-done -o wide
sleep 2

# 保持 4 个 Completed Pod 不删，核对 7 节点用量全零
snap_metrics "$NRI_METRICS_URL" | grep 'tap_topology_node_usage'

# 保持 4 个 Completed Pod 不删，起 4 个探针核对每 NUMA 各占 100m / 65536 KiB
for i in 0 1 2 3; do
  kubectl apply -n "$NRI_NS" -f - <<EOF
apiVersion: v1
kind: Pod
metadata:
  name: r3-03-probe-${i}
spec:
  nodeName: ${CONTROL_NODE}
  restartPolicy: Never
  tolerations: [{ key: node-role.kubernetes.io/control-plane, operator: Exists, effect: NoSchedule }]
  containers:
    - name: app
      image: ${TEST_IMAGE}
      imagePullPolicy: IfNotPresent
      command: ["/bin/sh", "-c", "exec sleep 3600"]
      resources:
        requests: { cpu: "100m", memory: "64Mi" }
        limits:   { cpu: "100m", memory: "64Mi" }
EOF
done
kubectl wait pod/r3-03-probe-0 pod/r3-03-probe-1 pod/r3-03-probe-2 pod/r3-03-probe-3 -n "$NRI_NS" --for=condition=Ready --timeout=60s
snap_pods "$NRI_NS" | grep r3-03-probe
snap_metrics "$NRI_METRICS_URL" | grep 'hierarchy_level="numa"'

# 先删探针确认用量归零，再前台级联删 Job 并复核归零
kubectl delete pod r3-03-probe-0 r3-03-probe-1 r3-03-probe-2 r3-03-probe-3 -n "$NRI_NS" --wait=true
sleep 2
snap_metrics "$NRI_METRICS_URL" | grep 'tap_topology_node_usage'
kubectl delete job r3-03-done -n "$NRI_NS" --cascade=foreground --wait=true
sleep 2
snap_metrics "$NRI_METRICS_URL" | grep 'tap_topology_node_usage'
```

- **通过标准**：4 个 `Completed` Pod 保留期间 7 节点用量全为 `0`；4 个探针均匀落入 4 个 NUMA 池；先删探针即归零，删 Job 后保持全为 `0`。
- **通过输出示例**：

```text
# 1. Job 完成后 4 个 Pod 保留为 Completed
NAME               READY   STATUS      RESTARTS   AGE
r3-03-done-2xk7n   0/1     Completed   0          10s
r3-03-done-8lm4q   0/1     Completed   0          10s
r3-03-done-9vf2p   0/1     Completed   0          5s
r3-03-done-c4j8w   0/1     Completed   0          5s

# 2. 保留期指标：全部 28 条 tap_topology_node_usage 数值均为 0
# 3. 保留期 4 个探针输出：分别绑定 0-23、24-47、48-71、72-95，每 NUMA 100m / 65536 KiB
# 4. 删探针及删 Job 后：全部 28 条 tap_topology_node_usage 保持为 0
```

#### 用例 R3-04：多容器按容器释放与同池删除防重复释放

- **测试目的**：验证 Init 容器与多容器中的 worker 退出即按容器粒度释放（存活容器不受影响），以及同池删 1 留 1 精准扣减。
- **第一步（多容器 + Init+App 按容器释放验证）**：

```sh
kubectl apply -n "$NRI_NS" -f - <<EOF
apiVersion: v1
kind: Pod
metadata:
  name: r3-04-multi
spec:
  nodeName: ${CONTROL_NODE}
  restartPolicy: Never
  tolerations: [{ key: node-role.kubernetes.io/control-plane, operator: Exists, effect: NoSchedule }]
  containers:
    - name: worker
      image: ${TEST_IMAGE}
      imagePullPolicy: IfNotPresent
      command: ["/bin/sh", "-c", "sleep 8; exit 0"]
      resources:
        requests: { cpu: "100m", memory: "64Mi" }
        limits:   { cpu: "100m", memory: "64Mi" }
    - name: sidecar
      image: ${TEST_IMAGE}
      imagePullPolicy: IfNotPresent
      command: ["/bin/sh", "-c", "exec sleep 3600"]
      resources:
        requests: { cpu: "100m", memory: "64Mi" }
        limits:   { cpu: "100m", memory: "64Mi" }
---
apiVersion: v1
kind: Pod
metadata:
  name: r3-04-init
spec:
  nodeName: ${CONTROL_NODE}
  restartPolicy: Never
  tolerations: [{ key: node-role.kubernetes.io/control-plane, operator: Exists, effect: NoSchedule }]
  initContainers:
    - name: init
      image: ${TEST_IMAGE}
      imagePullPolicy: IfNotPresent
      command: ["/bin/sh", "-c", "sleep 2; exit 0"]
      resources:
        requests: { cpu: "100m", memory: "64Mi" }
        limits:   { cpu: "100m", memory: "64Mi" }
  containers:
    - name: app
      image: ${TEST_IMAGE}
      imagePullPolicy: IfNotPresent
      command: ["/bin/sh", "-c", "exec sleep 3600"]
      resources:
        requests: { cpu: "100m", memory: "64Mi" }
        limits:   { cpu: "100m", memory: "64Mi" }
EOF

# 轮询等待 r3-04-init 就绪且 r3-04-multi 的 worker 以 0 退出（避免硬编码 sleep 误判）
kubectl wait pod/r3-04-init -n "$NRI_NS" --for=condition=Ready --timeout=60s
for _ in $(seq 1 40); do
  WCODE=$(kubectl get pod r3-04-multi -n "$NRI_NS" -o jsonpath='{.status.containerStatuses[?(@.name=="worker")].state.terminated.exitCode}')
  [ "$WCODE" = "0" ] && break
  sleep 1
done
sleep 2

# 核对仅剩 sidecar 与 app 运行，root 用量精准为 200m / 131072 KiB
snap_pods "$NRI_NS"
snap_metrics "$NRI_METRICS_URL" | grep 'node_name="root"'

# 删除两 Pod 并核对归零
kubectl delete pod r3-04-multi r3-04-init -n "$NRI_NS" --wait=true
sleep 2
snap_metrics "$NRI_METRICS_URL" | grep 'tap_topology_node_usage'
```

- **第二步（部署 5 个常驻 Pod 定位同池一对）**：

```sh
for i in 0 1 2 3 4; do
  kubectl apply -n "$NRI_NS" -f - <<EOF
apiVersion: v1
kind: Pod
metadata:
  name: r3-04-coloc-${i}
spec:
  nodeName: ${CONTROL_NODE}
  restartPolicy: Never
  tolerations: [{ key: node-role.kubernetes.io/control-plane, operator: Exists, effect: NoSchedule }]
  containers:
    - name: app
      image: ${TEST_IMAGE}
      imagePullPolicy: IfNotPresent
      command: ["/bin/sh", "-c", "exec sleep 3600"]
      resources:
        requests: { cpu: "100m", memory: "64Mi" }
        limits:   { cpu: "100m", memory: "64Mi" }
EOF
done
kubectl wait pod/r3-04-coloc-0 pod/r3-04-coloc-1 pod/r3-04-coloc-2 pod/r3-04-coloc-3 pod/r3-04-coloc-4 -n "$NRI_NS" --for=condition=Ready --timeout=60s

# 查看 5 个 Pod 落点，找出共享同一 CPU 集合（第 5 列相同）的两个 Pod 名
snap_pods "$NRI_NS" | tee /tmp/r3-04-before.pods
snap_metrics "$NRI_METRICS_URL" | grep 'hierarchy_level="numa"' > /tmp/r3-04-before.metrics
```

- **第三步（填入上方查出的同池 Pod 名后再执行）**：

```sh
export VICTIM="<填入同池两个 Pod 中的第一个，如 r3-04-coloc-0>"

kubectl delete pod "$VICTIM" -n "$NRI_NS" --wait=true
sleep 2
echo "=== 删除后同池核对（该 NUMA 应由 200m/131072/2 降为 100m/65536/1，其余 4 容器零变化）==="
diff -u /tmp/r3-04-before.pods <(snap_pods "$NRI_NS") || true
diff -u /tmp/r3-04-before.metrics <(snap_metrics "$NRI_METRICS_URL" | grep 'hierarchy_level="numa"') || true

kubectl delete pod -n "$NRI_NS" --all --wait=true
sleep 2
snap_metrics "$NRI_METRICS_URL" | grep 'tap_topology_node_usage'
```

- **通过标准**：`init` 与 `worker` 退出后 `root` 用量精准为 `200 m / 131072 KiB`、删除后全归零；同池删 1 留 1 时目标池精准减半、其余 4 个容器 ID/PID/核绑定无变化，全删后全归零。
- **通过输出示例**：

```text
# 1. init 与 worker 退出后（仅剩 app 与 sidecar 存活）
r3-04-init	app	<cid-app>	243105	0-23	0-23
r3-04-multi	sidecar	<cid-sidecar>	243160	24-47	24-47
tap_topology_node_usage{...,node_name="root",resource_type="cpu",usage_type="allocated_millicores"} 200
tap_topology_node_usage{...,node_name="root",resource_type="cpu",usage_type="limit_millicores"} 200
tap_topology_node_usage{...,node_name="root",resource_type="cpu",usage_type="request_millicores"} 200
tap_topology_node_usage{...,node_name="root",resource_type="memory",usage_type="allocated_kb"} 131072

# 2. 同池删 1 留 1 后的 diff（仅减少被删 Pod 1 行，且同池 NUMA 精准减半）
-r3-04-coloc-0	app	<cid-c0>	243501	0-23	0-23
-tap_topology_node_container_count{...,node_name="NUMA node #0"} 2
+tap_topology_node_container_count{...,node_name="NUMA node #0"} 1
-tap_topology_node_usage{...,node_name="NUMA node #0",...,usage_type="request_millicores"} 200
+tap_topology_node_usage{...,node_name="NUMA node #0",...,usage_type="request_millicores"} 100
-tap_topology_node_usage{...,node_name="NUMA node #0",...,usage_type="allocated_kb"} 131072
+tap_topology_node_usage{...,node_name="NUMA node #0",...,usage_type="allocated_kb"} 65536
```

### 4.3 第二类测试：NRI 插件重启恢复与 96 Pod 高密度压测（2 个用例）

#### 用例 R3-05：小规模 8 Pod 正常重启（`SIGINT`）与 `SIGKILL` 恢复

- **测试目的**：验证 NRI 插件在优雅重启和进程强杀两种场景下，均能通过 `Synchronize` 回调无损重建全部在跑容器的 32 条拓扑账本序列。
- **执行命令**：

```sh
# 1. 创建 8 个睡眠 Pod（4 Guaranteed 100m/64Mi + 4 Burstable req 100m/64Mi lim 200m/64Mi）
NS="$NRI_NS" COUNT=8 GUAR_COUNT=4 MEM_REQ=64Mi BURST_MEM_LIMIT=64Mi NODE="$CONTROL_NODE" \
python3 - <<'PY'
import json, os, subprocess, time
ns, total, guar = os.environ["NS"], int(os.environ["COUNT"]), int(os.environ["GUAR_COUNT"])
mem_req, burst_mem_lim, node = os.environ["MEM_REQ"], os.environ["BURST_MEM_LIMIT"], os.environ["NODE"]
image = os.environ.get("TEST_IMAGE", "docker.m.daocloud.io/library/nginx:latest")
items = []
for i in range(total):
    b = i >= guar
    items.append({
        "apiVersion": "v1", "kind": "Pod", "metadata": {"name": f"r3-05-{i:02d}", "namespace": ns},
        "spec": {
            "nodeName": node, "restartPolicy": "Never", "terminationGracePeriodSeconds": 1,
            "tolerations": [{"key": "node-role.kubernetes.io/control-plane", "operator": "Exists", "effect": "NoSchedule"}],
            "containers": [{
                "name": "app", "image": image, "imagePullPolicy": "IfNotPresent",
                "command": ["/bin/sh", "-c", "exec sleep 3600"],
                "resources": {
                    "requests": {"cpu": "100m", "memory": mem_req},
                    "limits": {"cpu": "200m" if b else "100m", "memory": burst_mem_lim if b else mem_req},
                },
            }],
        },
    })
subprocess.run(["kubectl", "create", "-f", "-"], input=json.dumps({"apiVersion": "v1", "kind": "List", "items": items}), text=True, check=True)
for _ in range(120):
    out = json.loads(subprocess.check_output(["kubectl", "get", "pods", "-n", ns, "-o", "json"]))
    ready = 0
    for p in out["items"]:
        cs = p.get("status", {}).get("containerStatuses", [])
        if p["metadata"]["name"].startswith("r3-05-") and p.get("status", {}).get("phase") == "Running" and cs and all(c.get("ready") for c in cs):
            ready += 1
    if ready >= total:
        print(f"8 Pods ready: {ready}/{total}")
        break
    time.sleep(1)
else:
    raise RuntimeError(f"Timeout waiting for {total} Pods")
PY

snap_pods "$NRI_NS" > /tmp/r3-05-pre.pods
snap_metrics "$NRI_METRICS_URL" > /tmp/r3-05-pre.metrics

# 2. 正常重启（触发 KillSignal=SIGINT）并核对日志与指标
SINCE=$(date '+%Y-%m-%d %H:%M:%S')
systemctl restart kunpeng-tap-nri
sleep 2
journalctl -u kunpeng-tap-nri --since "$SINCE" --no-pager \
  | grep -E '(Synchronizing NRI plugin|Completed rebuilding allocations from cache|^E[0-9]{4}|panic:)'
diff -u /tmp/r3-05-pre.pods <(snap_pods "$NRI_NS") && echo "正常重启 8 容器零变化"
diff -u /tmp/r3-05-pre.metrics <(snap_metrics "$NRI_METRICS_URL") && echo "正常重启 32 序列零漂移"

# 3. 安全 SIGKILL 强杀并等待 RestartSec=1s 自动拉起后核对
SINCE=$(date '+%Y-%m-%d %H:%M:%S')
systemctl kill --signal=SIGKILL -- kunpeng-tap-nri
sleep 3
systemctl is-active kunpeng-tap-nri
journalctl -u kunpeng-tap-nri --since "$SINCE" --no-pager \
  | grep -E '(Synchronizing NRI plugin|Completed rebuilding allocations from cache|^E[0-9]{4}|panic:)'
diff -u /tmp/r3-05-pre.pods <(snap_pods "$NRI_NS") && echo "SIGKILL 8 容器零变化"
diff -u /tmp/r3-05-pre.metrics <(snap_metrics "$NRI_METRICS_URL") && echo "SIGKILL 32 序列零漂移"

# 4. 清理 8 个 Pod
kubectl delete pod -n "$NRI_NS" --all --wait=true
sleep 2
```

- **通过标准**：两次重启后 `diff` 均为零差异，8/8 容器 ID、PID、核绑定不变，32 条已导出序列零漂移，日志 `Completed rebuilding allocations from cache` 中 `totalContainers` 等于 `$N_SYS + 8`、`rebuiltAllocations=8`。
- **通过输出示例**（以 `$N_SYS=6` 为例）：

```text
8 Pods ready: 8/8

# 正常重启（SIGINT）后：
"Synchronizing NRI plugin" pods=14 containers=14
"Completed rebuilding allocations from cache" totalContainers=14 rebuiltAllocations=8 skippedNoCpuset=1 skippedNotRunning=0 skippedNoAffinity=0 skippedSystem=5
正常重启 8 容器零变化
正常重启 32 序列零漂移

# SIGKILL 强杀自动拉起后：
active
"Synchronizing NRI plugin" pods=14 containers=14
"Completed rebuilding allocations from cache" totalContainers=14 rebuiltAllocations=8 skippedNoCpuset=1 skippedNotRunning=0 skippedNoAffinity=0 skippedSystem=5
SIGKILL 8 容器零变化
SIGKILL 32 序列零漂移
```

#### 用例 R3-06：高密度 96 Pod 多次正常重启恢复与耗时统计

- **测试目的**：验证控制面单节点接近 110 Pod 槽位上限（`$N_SYS + 96`）时，连续多次正常重启均能零超时、零漂移完成全量状态重建。
- **执行命令**：

```sh
# 1. 按 20/20/20/20/16 分 5 批创建 48 Guaranteed (100m/32Mi) + 48 Burstable (req 100m/32Mi, lim 200m/32Mi)
# 预期 Root：request 9600m / limit 14400m / allocated 9600m / memory 3145728 KiB
NS="$NRI_NS" COUNT=96 GUAR_COUNT=48 MEM_REQ=32Mi BURST_MEM_LIMIT=32Mi BATCH_SIZE=20 NODE="$CONTROL_NODE" \
python3 - <<'PY'
import json, os, subprocess, time
ns, total, guar = os.environ["NS"], int(os.environ["COUNT"]), int(os.environ["GUAR_COUNT"])
mem_req, burst_mem_lim = os.environ["MEM_REQ"], os.environ["BURST_MEM_LIMIT"]
batch, node = int(os.environ["BATCH_SIZE"]), os.environ["NODE"]
image = os.environ.get("TEST_IMAGE", "docker.m.daocloud.io/library/nginx:latest")
for start in range(0, total, batch):
    end = min(start + batch, total)
    items = []
    for i in range(start, end):
        b = i >= guar
        items.append({
            "apiVersion": "v1", "kind": "Pod", "metadata": {"name": f"dense-{i:03d}", "namespace": ns},
            "spec": {
                "nodeName": node, "restartPolicy": "Never", "terminationGracePeriodSeconds": 1,
                "automountServiceAccountToken": False, "enableServiceLinks": False,
                "tolerations": [{"key": "node-role.kubernetes.io/control-plane", "operator": "Exists", "effect": "NoSchedule"}],
                "containers": [{
                    "name": "app", "image": image, "imagePullPolicy": "IfNotPresent",
                    "command": ["/bin/sh", "-c", "exec sleep 3600"],
                    "resources": {
                        "requests": {"cpu": "100m", "memory": mem_req},
                        "limits": {"cpu": "200m" if b else "100m", "memory": burst_mem_lim if b else mem_req},
                    },
                }],
            },
        })
    subprocess.run(["kubectl", "create", "-f", "-"], input=json.dumps({"apiVersion": "v1", "kind": "List", "items": items}), text=True, check=True)
    for _ in range(180):
        out = json.loads(subprocess.check_output(["kubectl", "get", "pods", "-n", ns, "-o", "json"]))
        ready = 0
        for p in out["items"]:
            cs = p.get("status", {}).get("containerStatuses", [])
            if p["metadata"]["name"].startswith("dense-") and p.get("status", {}).get("phase") == "Running" and cs and all(c.get("ready") for c in cs):
                ready += 1
        if ready >= end:
            print(f"Batch ready: {ready}/{total}")
            break
        time.sleep(1)
    else:
        raise RuntimeError(f"Timeout waiting for {end} Pods")
PY

snap_pods "$NRI_NS" > /tmp/r3-06-pre.pods
wc -l /tmp/r3-06-pre.pods
snap_metrics "$NRI_METRICS_URL" > /tmp/r3-06-pre.metrics

# 2. 执行 1 次预热重启 + 5 次正式正常重启（先等 Completed rebuilding allocations from cache 再抓指标，超时 30 秒）
for round in warmup 1 2 3 4 5; do
  SINCE=$(date '+%Y-%m-%d %H:%M:%S')
  CURSOR_C=$(journalctl -u containerd -n 1 --show-cursor --no-pager | awk '/-- cursor:/{print $NF}')
  CURSOR_T=$(journalctl -u kunpeng-tap-nri -n 1 --show-cursor --no-pager | awk '/-- cursor:/{print $NF}')
  T0=$(python3 -c 'import time; print(time.monotonic_ns())')

  systemctl restart kunpeng-tap-nri

  READY=0
  for _ in $(seq 1 3000); do
    if [ -n "$CURSOR_T" ]; then
      TLOG=$(journalctl -u kunpeng-tap-nri --after-cursor="$CURSOR_T" -o short-iso-precise --no-pager)
    else
      TLOG=$(journalctl -u kunpeng-tap-nri --since="$SINCE" -o short-iso-precise --no-pager)
    fi
    if [ -n "$CURSOR_C" ]; then
      CLOG=$(journalctl -u containerd --after-cursor="$CURSOR_C" --no-pager)
    else
      CLOG=$(journalctl -u containerd --since="$SINCE" --no-pager)
    fi
    if printf '%s\n' "$TLOG" | grep -q 'Completed rebuilding allocations from cache' \
       && printf '%s\n' "$CLOG" | grep -qi 'nri.*connected' \
       && snap_metrics "$NRI_METRICS_URL" >/tmp/r3-06-"$round".metrics 2>/dev/null; then
      T1=$(python3 -c 'import time; print(time.monotonic_ns())')
      TOTAL_MS=$(python3 -c "print(round(($T1 - $T0) / 1e6, 3))")
      READY=1
      echo "round=$round total_ms=$TOTAL_MS"
      break
    fi
    sleep 0.01
  done
  [ "$READY" -eq 1 ] || { echo "ERROR: round=$round 30 秒内未完成重建"; break; }

  diff -u /tmp/r3-06-pre.pods <(snap_pods "$NRI_NS") && echo "  round=$round 96 容器零变化"
  diff -u /tmp/r3-06-pre.metrics /tmp/r3-06-"$round".metrics && echo "  round=$round 32 序列零漂移"
  printf '%s\n' "$TLOG" | grep -E '(Synchronizing NRI plugin|Completed rebuilding allocations from cache|timeout|panic:|^E[0-9]{4})'
done

# 3. 正常全量删除并核对运行容器为 0、28 条 CPU/内存用量归零
kubectl delete namespace "$NRI_NS" --wait=true --timeout=300s
sleep 5
python3 - <<'PY'
import json, os, subprocess
ns = os.environ["NRI_NS"]
cri = os.environ.get("CRI_SOCK", "unix:///run/containerd/containerd.sock")
for label, extra in [("运行中测试容器数", ["--state", "running"]), ("全部(含待GC已退出)测试容器数", ["-a"])]:
    cs = json.loads(subprocess.check_output(["crictl", "--runtime-endpoint", cri, "ps", *extra, "-o", "json"]))["containers"]
    hit = [c for c in cs if c.get("labels", {}).get("io.kubernetes.pod.namespace") == ns]
    print(f"{label}: {len(hit)}")
PY
snap_metrics "$NRI_METRICS_URL"
```

- **通过标准**：每次重启不触发 containerd 默认 5 秒注册超时或 2 秒请求超时（同机实测总恢复中位数约 206 ms、`Synchronize` 回调约 11 ms）；6 次重启全部零差异、`Completed rebuilding allocations from cache` 中 `totalContainers` 等于 `$N_SYS + 96`、`rebuiltAllocations=96`；删除命名空间后全部 28 条 CPU/内存用量归零，运行中测试容器为 `0`（若需额外验证高密度崩溃，可在第 2 步后追加一次 `systemctl kill --signal=SIGKILL -- kunpeng-tap-nri` 按同等零漂移标准核对）。
- **通过输出示例**（以 `$N_SYS=6` 为例）：

```text
Batch ready: 20/96
Batch ready: 40/96
Batch ready: 60/96
Batch ready: 80/96
Batch ready: 96/96
96 /tmp/r3-06-pre.pods

round=warmup total_ms=202.726
  round=warmup 96 容器零变化
  round=warmup 32 序列零漂移
"Synchronizing NRI plugin" pods=102 containers=102
"Completed rebuilding allocations from cache" totalContainers=102 rebuiltAllocations=96 skippedNoCpuset=1 skippedNotRunning=0 skippedNoAffinity=0 skippedSystem=5
...
round=5 total_ms=205.795
  round=5 96 容器零变化
  round=5 32 序列零漂移
"Synchronizing NRI plugin" pods=102 containers=102
"Completed rebuilding allocations from cache" totalContainers=102 rebuiltAllocations=96 skippedNoCpuset=1 skippedNotRunning=0 skippedNoAffinity=0 skippedSystem=5

# 删除命名空间后：
运行中测试容器数: 0
全部(含待GC已退出)测试容器数: 0
# snap_metrics "$NRI_METRICS_URL" 中全部 28 条 tap_topology_node_usage 数值均为 0
```

### 4.4 控制面节点现场恢复与回滚检查

```sh
kubectl delete namespace tap-nri-test --wait=true --timeout=120s --ignore-not-found

systemctl stop kunpeng-tap-nri
systemctl disable kunpeng-tap-nri 2>/dev/null || true
rm -f /etc/systemd/system/kunpeng-tap-nri.service /usr/local/bin/kunpeng-tap-nri /tmp/kunpeng-tap-nri /tmp/nri-base.metrics /tmp/r3-*
systemctl daemon-reload

cp -a /var/tmp/nri-test-backup/config.toml.bak /etc/containerd/config.toml
cmp /var/tmp/nri-test-backup/config.toml.bak /etc/containerd/config.toml && echo "config.toml 已逐字节还原"
systemctl restart containerd

ss -xl | grep -q nri.sock && echo "ERROR: NRI 监听未关闭，请排查 /etc/containerd/config.toml" >&2 || echo "NRI 监听已关闭"
grep -A 4 'io.containerd.nri.v1.nri' /etc/containerd/config.toml
rm -f /var/run/nri/nri.sock
rmdir /var/run/nri 2>/dev/null || true
rm -rf /topology_cache /var/tmp/nri-test-backup

kubectl get nodes
kubectl get pods -A --field-selector spec.nodeName="$CONTROL_NODE"
```

最后到**工作节点**只读确认 `kunpeng-tap` 进程 PID 未变化、HTTP 200 且 `tap_container_cache_total` 仍为基线值。

## 5. 常见问题排查与注意事项

- **不要把 `node_id` 当成硬件 NUMA 编号**：不同版本拓扑树构建顺序不同，`node_id` 可能变化；核对指标时一律看 `node_name`（如 `NUMA node #0`）。
- **所有 `nginx` 测试容器必须覆写 `command`**：漏写或只写 `args` 会拉起默认入口脚本，导致睡眠 Pod 启动 nginx 服务而无法按预期退出或常驻。
- **`release-0.3` 必须传独立 `--runtime-proxy-endpoint`**：程序启动前会删除该参数指向的路径，省略会误删默认 CRI 代理套接字路径。
- **在存在泄漏的未修复版本上勿连续重跑**：每轮未释放的账本会在内存中累加导致后续调度偏移；测完未修复版本后应记录报告并重启 TAP 清场。
- **Prometheus 指标格式参考**（`release-0.3` 不输出首行 `tap_container_cache_total`）：

```text
tap_container_cache_total 5
tap_topology_node_container_count{container_state="running",hierarchy_level="numa",node_id="0",node_name="NUMA node #0",node_type="numa node"} 1
tap_topology_node_usage{hierarchy_level="numa",node_id="0",node_name="NUMA node #0",node_type="numa node",resource_type="cpu",usage_type="allocated_millicores"} 100
tap_topology_node_usage{hierarchy_level="numa",node_id="0",node_name="NUMA node #0",node_type="numa node",resource_type="cpu",usage_type="limit_millicores"} 100
tap_topology_node_usage{hierarchy_level="numa",node_id="0",node_name="NUMA node #0",node_type="numa node",resource_type="cpu",usage_type="request_millicores"} 100
tap_topology_node_usage{hierarchy_level="numa",node_id="0",node_name="NUMA node #0",node_type="numa node",resource_type="memory",usage_type="allocated_kb"} 65536
```
