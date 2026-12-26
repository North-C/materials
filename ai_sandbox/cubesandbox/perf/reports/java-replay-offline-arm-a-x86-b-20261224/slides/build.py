"""由 data/ 下的 CSV 重写演示文稿的全部文字、表格、图表和备注，再导出放映 PDF。

用法（在 brief 目录）：uv run --no-project --with python-pptx python slides/build.py [--no-pdf]
版式和配色沿用现有 PPTX，内容以本脚本为准，不要手工改 PPTX。导出 PDF 需要 soffice 和 macOS 的黑体字体。
"""
import csv
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from pptx import Presentation
from pptx.chart.data import CategoryChartData

ROOT = Path(__file__).resolve().parents[1]
DECK = ROOT / "slides/Java离线回放_裸机与单沙箱_20261224.pptx"
CASES = ("JDBC", "OpenRefine")


def table(name, *keys):
    with (ROOT / "data" / name).open(encoding="utf-8-sig") as f:
        return {tuple(r[k].split(" #")[0] for k in keys): r for r in csv.DictReader(f)}


SAME = table("aligned/same_setting.csv", "case", "component")
HOSTS = table("aligned/single.csv", "case", "component")
LOAD = table("workload/summary.csv", "case", "phase")
with (ROOT / "data/workload/steps.csv").open(encoding="utf-8-sig") as f:
    STEPS = list(csv.DictReader(f))


def num(row, key, spec=".2f"):
    return format(float(row[key]), spec).replace("-", "−")


def s(case, part, key, spec=".2f"):
    return num(SAME[case, part], key, spec)


def h(case, part, key, spec=".2f"):
    return num(HOSTS[case, part], key, spec)


def pct(case, part="command_total"):
    return s(case, part, "sandbox_vs_native_pct")


def host_pct(case, part="total"):
    return h(case, part, "x86_b_vs_arm_a_pct").lstrip("−")


def span(case, side):
    return f"{s(case, 'command_total', side + '_min_s')} 至 {s(case, 'command_total', side + '_max_s')} 秒"


def paired(case):
    return f"{s(case, 'command_total', 'paired_delta_min_s')} 至 {s(case, 'command_total', 'paired_delta_max_s')} 秒"


def count(case, *phases):
    return sum(int(LOAD[case, p]["commands"]) for p in phases)


def spent(case, phase):
    return num(LOAD[case, phase], "arm_a_native_median_s")


def maven(case):
    part, whole = (float(LOAD[case, p]["arm_a_native_median_s"]) for p in ("Maven 编译", "合计"))
    return f"{count(case, 'Maven 编译')} 条，{part:.2f} 秒，占总耗时 {part / whole * 100:.0f}%"


def wait(case):
    return f"{sum(float(r['preset_wait_s']) for r in STEPS if r['case'].startswith(case)):.2f} 秒"


def failed(case):
    return sum(r["exit_code"] != "0" for r in STEPS if r["case"].startswith(case))


J, O = CASES
OTHER = ("清理旧构建产物", "运行自查脚本", "查看差异与导出补丁")
TOTAL = {c: count(c, "合计") for c in CASES}
FORMAL = int(SAME[J, "command_total"]["runs"])
HOST_N = int(HOSTS[J, "total"]["n"])
REPLAYS = 2 * 2 * (FORMAL + 1)
REPLAYED = 2 * (FORMAL + 1) * sum(TOTAL.values())

SLIDES = [
    {
        "Audience": "平台性能技术评审",
        "Title": ["Java 离线回放", "ARM 机型 A 裸机与单沙箱的耗时"],
        "Subtitle": "回放 JDBC 和 OpenRefine 编码任务，附 x86 机型 B 的裸机对照",
        "Date": "2026 年 12 月 26 日更新",
        "notes": """依赖已经就绪、外网关闭时，单沙箱回放相同任务比裸机慢多少？先介绍负载，再看 ARM 机型 A 上裸机与单沙箱的同一设置对照，最后看两台机器的裸机对照。

Sources
data/aligned/same_setting.csv 和 data/aligned/single.csv，测量于 2026 年 12 月 24、25 日。""",
    },
    {
        "Title": f"两条编码任务共 {sum(TOTAL.values())} 条命令，耗时集中在 Maven",
        "Subtitle": "每条轨迹是编码智能体完成一次代码修改的命令记录。回放时不调用模型，按原顺序逐条执行",
        "Source": f"耗时为 ARM 机型 A 裸机单实例（镜像 Bash）{HOST_N} 次正式回放的中位数，不含模拟等待。占比为该中位数与命令总耗时中位数之比。",
        "table": [
            ["表 1　负载", "JDBC #1838", "OpenRefine #6161"],
            ["项目", "微软 SQL Server 的 JDBC 驱动", "数据清洗工具 OpenRefine"],
            ["代码修改", "更正拼错的方法名，保留旧方法", "删除工程时同步减少标签计数"],
            ["命令总数", *(f"{TOTAL[c]} 条" for c in CASES)],
            ["检索与阅读", *(f"{count(c, '检索与阅读源码')} 条" for c in CASES)],
            ["改写文件", *(f"{count(c, '修改源码与写临时文件')} 条" for c in CASES)],
            ["Maven 编译", *(maven(c) for c in CASES)],
            ["直接调用 Java", *(f"{count(c, '直接调用 Java')} 条，{spent(c, '直接调用 Java')} 秒" for c in CASES)],
            ["其他", *(f"{count(c, *OTHER)} 条，含清理、自查和导出补丁" for c in CASES)],
        ],
        "模拟等待定义": "模拟等待：每条命令执行前，按 token 数估算的时长暂停，模拟大模型生成下一条命令的时间。不是实测推理延迟。",
        "历史 JDBC": "两条轨迹都执行 Maven 编译并跳过测试，不连接数据库。耗时主要反映编译速度，不代表 Java 服务的性能。",
        "历史 OpenRefine": f"JDBC 有 {failed(J)} 条、OpenRefine 有 {failed(O)} 条命令按参考结果就返回非零，例如搜索没有匹配项，不代表回放失败。",
        "notes": f"""先说明负载，再看耗时。
JDBC 轨迹依次检索源码，找到把 JAAS 误写成 JASS 的两个方法，新增拼写正确的方法，把旧方法标为弃用并转调新方法。随后在第 34 步执行 mvn clean compile -DskipTests，再用 javac 单独编译改动的两个文件，运行自查脚本并导出补丁。
OpenRefine 轨迹补上标签计数的增减方法，删除工程时同步减少计数，把标签表改为只读返回，并新增一个测试辅助方法。第 41、42 步分别在根目录和 main 模块执行 mvn compile -DskipTests -q。第 43 步因文件名与类名不一致编译失败，第 44 步改正后运行通过，这是轨迹原有的过程。
模拟等待是回放程序在执行每条命令前的暂停，时长预设在轨迹中，按输入 token 数除以 3000 加输出 token 数除以 30 得到，单位为秒，是假设速率下的估算值，不是模型的真实推理耗时。保留等待时照此暂停，关闭等待时跳过，两种设置都实际执行命令。
命令耗时始终不含等待，所以“保留等待”和“命令耗时不含等待”可以同时成立。整轮耗时包含实际发生的等待。各槽位并行，等待时间相互重叠，不能相加。
每条轨迹的预设等待合计为 JDBC {wait(J)}、OpenRefine {wait(O)}。本页和第 4 页的裸机保留等待，第 3 页的裸机和单沙箱都跳过等待。

Sources
data/workload/steps.csv 与 summary.csv。完整命令见 java-replay-bench 仓库的 traces 目录。""",
    },
    {
        "Title": f"ARM 机型 A 不绑核：单沙箱慢 {pct(J)}% 和 {pct(O)}%",
        "Subtitle": "命令总耗时中位数：" + "，".join(
            f"{c} 裸机 {s(c, 'command_total', 'native_median_s')} 秒、单沙箱 {s(c, 'command_total', 'sandbox_median_s')} 秒" for c in CASES),
        "Source": f"2026 年 12 月 25 日测量，每组预热 1 次、正式 {FORMAL} 次。百分比为单沙箱相对裸机，按未舍入的数值计算。睿频开关、预取器和 RCU 没有记录，见第 5 页。",
        "Panel heading": "图 1　ARM 机型 A 上单条轨迹的耗时中位数（秒）",
        "误差线": "不绑核，每实例限 2 CPU、4 GiB。镜像、用户和计时方式一致，都写内存、跳过模拟等待。误差线为 1 个样本标准差。",
        "样本范围": f"{FORMAL} 轮都是单沙箱较慢，JDBC 每轮多 {paired(J)}，OpenRefine 多 {paired(O)}。差值不等于虚拟化开销。",
        "chart": [(c, part) for c in CASES for part in ("command_total", "maven")],
        "notes": f"""这页是 ARM 机型 A 上 JDBC #1838 和 OpenRefine #6161 的同一设置对照。
两组都不绑定 CPU 或内存节点，用 cgroup 限定每 100 毫秒最多使用 200 毫秒 CPU 时间，即 2 CPU，内存上限 4 GiB。镜像、登录 Bash、JDK、离线依赖和普通用户相同，项目、临时目录和 Maven 仓库都写入 tmpfs，跳过模拟等待。每次只运行一个实例，每轮轮换各环境的先后顺序。
命令总耗时由同一计时器在各自环境内测得，从创建 Bash 子进程计到其退出，再累加全部命令。外部端到端从宿主机发出首条命令计到收完末条输出，JDBC 高 {pct(J, 'end_to_end')}%，OpenRefine 高 {pct(O, 'end_to_end')}%。
命令总耗时的范围，JDBC 裸机为 {span(J, 'native')}，单沙箱为 {span(J, 'sandbox')}。OpenRefine 裸机为 {span(O, 'native')}，单沙箱为 {span(O, 'sandbox')}。
两项任务、两种环境共 {REPLAYS} 次回放、{REPLAYED:,} 步，退出码、管道状态和补丁都与参考一致，没有剔除样本。
配额相同，但单沙箱只有 2 个虚拟 CPU，裸机可把配额分给更多线程同时使用。两组的内核和命令下发路径也不同，差值不能全部归因于虚拟化。
测试当时只记录了 CPU 调速策略、频率采样和内核版本，没有记录睿频开关、硬件预取器和 RCU 的设置，无法核对这几项在测试期间是否一致。
第 2、4 页的 ARM 机型 A 裸机为 {h(J, 'total', 'arm_a_median_s')} 秒和 {h(O, 'total', 'arm_a_median_s')} 秒，绑核并保留等待，不能与本页混合计算。

Sources
data/aligned/same_setting.csv。百分比为单沙箱中位数除以裸机中位数，减 1 后转为百分数。""",
    },
    {
        "Title": f"裸机单实例：x86 机型 B 耗时低 {host_pct(J)}% 和 {host_pct(O)}%",
        "Subtitle": "两台机器都在裸机上回放，" + "，".join(
            f"{c} 差 {h(c, 'total', 'delta_s').lstrip('−')} 秒" for c in CASES) + "，主要差在 Maven 编译",
        "Source": f"ARM 机型 A 测于 12 月 24 日，x86 机型 B 测于 12 月 25 日。Maven 3.9.16，每组预热 1 次、正式 {HOST_N} 次。裸机绑核、保留模拟等待。",
        "Panel heading": "表 2　两台机器的裸机耗时中位数与差值（秒）",
        "table": [["任务", "指标", "ARM 机型 A", "x86 机型 B", "差值", "相对变化"]] + [
            [c, label, h(c, part, "arm_a_median_s"), h(c, part, "x86_b_median_s"),
             h(c, part, "delta_s", "+.2f"), h(c, part, "x86_b_vs_arm_a_pct", "+.2f") + "%"]
            for c in CASES for part, label in (("total", "命令总耗时"), ("maven", "其中的 Maven"))],
        "差值基准": "差值为 x86 机型 B 减 ARM 机型 A，相对变化以 ARM 机型 A 为基准。负值表示 x86 机型 B 用时更短。",
        "适用范围": "差值按未舍入的中位数计算。结果只适用于这两台测试机和两项任务，差异不能单独归因于处理器架构。",
        "notes": """这页只比较两台机器的裸机，两边都使用镜像内的 Bash，绑定 2 个逻辑 CPU，写入 tmpfs，保留模拟等待。
两项任务的命令总耗时范围都不重叠。两机的内存拓扑、宿主内核与系统基础负载也不同，不能据此给处理器架构排名。
第 3 页的对照不绑核、跳过等待，计时方式也不同，不能与本页混合计算。
此前版本中单沙箱的两机对比，以及 x86 机型 B 单沙箱与裸机的对比已撤下，所用单沙箱数据只适用于同机的配置比较。384 槽混合回放的对比和两个历史附录因缺少工作量一致证据已作废，也已撤下。

Sources
data/aligned/single.csv。相对变化为 x86 机型 B 的中位数除以 ARM 机型 A 的中位数，减 1 后转为百分数。""",
    },
    {
        "Title": "测试条件：两项对照的正式回放均通过校验",
        "Subtitle": "ARM 机型 A 与 x86 机型 B 均采用双路配置，每路 96 核，每核 2 线程",
        "Source": "宿主系统为 openEuler 24.03 LTS SP3，使用毕昇 JDK 和 Maven 3.9.16，单沙箱由 CubeSandbox 运行。两项对照的设置不同，不能混合计算。",
        "共用配置": "所有回放都使用镜像内的 Bash 和预置依赖，断开外网，通过 settings.xml 启用 Maven 离线模式，写入 tmpfs。",
        "table": [
            ["表 3　测试条件", "ARM 机型 A 裸机与单沙箱（第 3 页）", "两台机器的裸机（第 4 页）"],
            ["CPU 与内存", "不绑核，cgroup 限 2 CPU、4 GiB", "绑定不同物理核上的 2 个逻辑 CPU，4 GiB"],
            ["模拟等待", "跳过", "保留，不计入命令耗时"],
            ["正式样本", *(f"每组 {n} 次，共 {4 * n} 次" for n in (FORMAL, HOST_N))],
            ["测试日期", "12 月 25 日", "机型 A 为 12 月 24 日，机型 B 为 25 日"],
        ],
        "计时边界": "命令总耗时为各步执行时间之和，不含模拟等待、环境准备、沙箱创建与销毁。",
        "验收": "两条轨迹的逐步退出码和最终补丁均与参考结果一致。",
        "适用范围": "测试当时只记录了 CPU 调速策略、频率采样和内核，没有记录睿频开关、预取器和 RCU，无法核对这几项是否一致。",
        "notes": f"""SQL Server JDBC 驱动的回放共 {TOTAL[J]} 步，数据清洗工具 OpenRefine 共 {TOTAL[O]} 步。
两台机器均为双路，每路 96 核，每核 2 线程。第 4 页的裸机绑定的逻辑 CPU 分属两个物理核，未独占物理核。
Maven 运行于毕昇 JDK 21。JDBC 的默认 Java 为 JDK 17，OpenRefine 全程使用 JDK 21。
睿频开关、硬件预取器和 RCU（Linux 内核的一种同步机制）在测试当时没有记录，因此无法排除它们对耗时的影响。

Sources
data/aligned/same_setting.csv 和 data/aligned/single.csv。""",
    },
]


def write(frame, text):
    lines = [text] if isinstance(text, str) else text
    if len(frame.paragraphs) != len(lines):
        raise ValueError(f"段落数不符：{frame.text!r}")
    for paragraph, line in zip(frame.paragraphs, lines):
        first, *rest = paragraph.runs
        first.text = line
        for run in rest:
            run._r.getparent().remove(run._r)


def fill_chart(chart, keys):
    names = {"command_total": " 命令总耗时", "maven": " 的 Maven 构建"}
    data = CategoryChartData(number_format="0.00")
    data.categories = [f"{c}{names[p]}\n{s(c, p, 'sandbox_vs_native_pct', '+.2f')}%" for c, p in keys]
    sides = (("裸机（秒）", "native"), ("单沙箱（秒）", "sandbox"))
    for label, side in sides:
        data.add_series(label, [float(SAME[k][side + "_median_s"]) for k in keys])
    chart.replace_data(data)
    for series, (_, side) in zip(chart.plots[0].series, sides):
        for end in ("plus", "minus"):
            points = series._element.findall(f".//{{*}}errBars/{{*}}{end}//{{*}}pt/{{*}}v")
            if len(points) != len(keys):
                raise ValueError("误差线数量不符")
            for point, key in zip(points, keys):
                point.text = SAME[key][side + "_sample_sd_s"]


def build():
    deck = Presentation(DECK)
    if len(deck.slides) != len(SLIDES):
        raise ValueError("页数不符")
    for slide, content in zip(deck.slides, SLIDES):
        todo = dict(content)
        slide.notes_slide.notes_text_frame.text = todo.pop("notes")
        for shape in slide.shapes:
            if shape.has_table:
                rows = todo.pop("table")
                if [len(r.cells) for r in shape.table.rows] != [len(r) for r in rows]:
                    raise ValueError("表格大小不符")
                for row, values in zip(shape.table.rows, rows):
                    for cell, value in zip(row.cells, values):
                        write(cell.text_frame, value)
            elif shape.has_chart:
                fill_chart(shape.chart, todo.pop("chart"))
            elif shape.has_text_frame:
                write(shape.text_frame, todo.pop(shape.name))
        if todo:
            raise ValueError(f"PPTX 中缺少：{list(todo)}")
    deck.core_properties.title = "Java 离线回放：ARM 机型 A 裸机与单沙箱的耗时"
    deck.save(DECK)


def export_pdf():
    """PPT 用微软雅黑，macOS 没有该字体，导出时换成黑体。"""
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        (tmp / "fonts").mkdir()
        (tmp / "fonts/STHeiti Medium.ttc").symlink_to("/System/Library/Fonts/STHeiti Medium.ttc")
        (tmp / "fonts/STHeiti Light.ttc").symlink_to("/System/Library/Fonts/STHeiti Light.ttc")
        (tmp / "fonts.conf").write_text(f"""<?xml version="1.0"?><!DOCTYPE fontconfig SYSTEM "fonts.dtd"><fontconfig>
<dir>{tmp}/fonts</dir><cachedir>{tmp}/cache</cachedir>
<match target="pattern"><test name="family"><string>Microsoft YaHei</string></test><edit name="family" mode="assign" binding="strong"><string>Heiti SC</string></edit></match>
<match target="pattern"><edit name="family" mode="append" binding="strong"><string>Heiti SC</string></edit></match></fontconfig>""")
        subprocess.run(["soffice", f"-env:UserInstallation=file://{tmp}/profile", "--headless", "--convert-to", "pdf",
                        "--outdir", DECK.parent, DECK], check=True, timeout=120, stdout=subprocess.DEVNULL,
                       env={**os.environ, "FONTCONFIG_FILE": str(tmp / "fonts.conf")})


if __name__ == "__main__":
    build()
    if "--no-pdf" not in sys.argv:
        export_pdf()
    print(DECK.name, "已更新")
