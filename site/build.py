"""Build a local OINK reading copy from reviewed Git sources only."""
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from collections import Counter
from urllib.parse import quote, unquote

SITE = Path(__file__).resolve().parent
ROOT = SITE.parent
LOCAL = SITE / ".local"
SECTIONS = dict(knowledge="技术知识", research="专题研究", experiments="性能实验",
                practice="实践手册", archive="历史归档")


def git(*args):
    return subprocess.check_output(["git", "-c", "core.quotepath=false", *args],
                                   cwd=ROOT).decode()


def catalog():
    with (SITE / "catalog.tsv").open(encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream, delimiter="\t"))
    for key in ("source", "route"):
        if len({row[key] for row in rows}) != len(rows):
            raise ValueError(f"清单重复字段 {key}")
    return {row["source"]: row for row in rows}


def classify(path, blob, rows, seen, reviewed):
    """Return a decision, never a private source name or a matching line."""
    suffix = Path(path).suffix.lower()
    name = Path(path).name
    if path in rows:
        row = rows[path]
        url = "/" + row["route"]
        if url.startswith("/files/"):
            return "附件", url + " · 已核对的配套文件"
        return url.split("/")[1], f"{url}/ · {row['topic']} · {row['status']}"
    if path.startswith("site/") or name == "AGENTS.md":
        return "站点与规范", "作者维护或构建用途，不另作文章"
    if path.startswith(("Ops_records/", "machine-configs/")):
        return "环境与工作记录", "含机器快照或运维现场记录，不提供下载"
    if suffix == ".md":
        text = git("cat-file", "blob", blob)
        if len(text.strip("# \t\r\n")) <= 2:
            return "空白与占位", "空文件或仅有两字标记，无可阅读正文"
        if blob in seen:
            return "同文副本", "与已收录的 Git 对象一致，参见 " + seen[blob]
        if blob not in reviewed:
            return "需人工判定", "基线复核后新增或变更的正文，尚未确认内容与展示范围"
        if "## 整轮耗时" in text and "## 单次启动时延" in text:
            return "逐轮证据", "单轮采集器输出，保留在对应实验包内，不单列结论"
        if "/samples/" in path:
            purpose = {"classification.md": "场景分类字段", "fill-guide.md": "样本回填步骤",
                       "checklist.md": "采集核对项", "SUMMARY.md": "预设场景，缺少实测样本"}
            if name in purpose:
                return "样本配套", purpose[name] + "，参见 /practice/sample-index/"
        if "机器配置快照" in text[:100] or "## 硬件配置" in text:
            return "环境与工作记录", "机器与部署配置快照，缺少可分离的实验结论"
        if name == "README.md":
            return "导航", "原目录索引、图例或阅读顺序，站内按专题组织"
        if "## 7. 交接时远端状态" in text:
            return "环境与工作记录", "含交接时的现场状态与操作门禁，故障结论见 /practice/vgic-fix/"
        if "## 基础服务检查" in text or "## 当前保留状态" in text or "关键时序（UTC）" in text:
            return "环境与工作记录", "单机预检、部署留存或进程观察，绑定现场状态"
        if "## 原工作区证据登记" in text or "## 随包内容" in text:
            return "证据说明", "来源登记或发布说明，含仓库外原件标识，不作独立结论"
        if "## 报告与数据" in text:
            return "导航", "实验包说明，正文见 /archive/warmup/"
        if "/reference/" in path and "pause/resume" in text:
            return "存档副本", "包内冻结的测试步骤，通用方法见 /practice/tuning-test/"
        if text.lstrip().startswith("|") or "整组 benchmark" in text:
            return "派生表", "无独立方法及解释的结果表，保留在原实验上下文"
        if "numa-aware" in text and text.strip().endswith("解决方案："):
            return "片段", "有故障猜想，方案留空且缺少复现条件"
        if "## 4. 实现模型" in text or "api-server 创建请求" in text or "如何与多Agent" in text:
            return "空白与占位", "仅有框架、引子或未写完的请求流程"
        if len(text) < 300 and ("http" in text or "virtio_net" in text):
            return "片段", "书签或截断的图文片段，没有独立说明"
        if "/" not in path:
            if len(text.splitlines()) == 1:
                return "环境与工作记录", "单行访问或工具备忘，不作为技术正文"
            if "dryRun" in text:
                return "环境与工作记录", "针对原节点的执行待办，缺少独立验收结果"
            return "环境与工作记录", "讨论笔记，依赖具体参与方和原始业务背景"
        return "需人工判定", "新增或变更的正文，尚未登记阅读范围和证据边界"
    if suffix in ".sh .py .mjs .bt .go .c .patch .diff .pyc".split() or "Dockerfile" in path:
        return "脚本与构建材料", "运行、复现或构建文件，不作为网页资源"
    if suffix in {".png", ".pdf"}:
        prefix = subprocess.check_output(["git", "cat-file", "blob", blob], cwd=ROOT)[:64].lstrip()
        if prefix.startswith(b"version https://git-lfs"):
            return "缺失附件", "Git 中仅有 LFS 指针，当前检出没有 PDF 字节"
        if prefix.startswith(b"<html"):
            return "缺失附件", "扩展名为 PNG，内容实际为 HTML"
    if suffix in ".png .svg .drawio .pdf .pptx .excalidraw .mmd .xlsx .html".split():
        return "未收录图稿与导出件", "图源、导出件或未逐件批准的附件"
    if suffix in ".log .gz .stderr .stdout .prom .tar".split():
        return "日志与压缩包", "含未审原始输出或打包内容"
    if "/" not in path and not suffix:
        return "环境与工作记录", "未整理的工作记录"
    return "数据与配套文件", "原始数据、配置、校验或运行元数据，遵循原实验包契约"


def inventory(rows, ref, lookup):
    entries = git("ls-tree", "-rz", "--end-of-options", ref).split("\0")[:-1]
    blobs = {}
    for line in entries:
        meta, path = line.split("\t", 1)
        blobs[path] = meta.split()[-1]
    rows = resolve(rows, blobs)
    # Do not apply the baseline decisions to new material just because its
    # file name or directory matches one of the reviewed groups.
    baseline = "f60b5360c3137f9817ba6f3f937b6e3cd0672509"
    tree = subprocess.run(["git", "ls-tree", "-rz", baseline], cwd=ROOT,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    reviewed = {entry.split(b"\t", 1)[0].split()[-1].decode()
                for entry in tree.stdout.split(b"\0") if entry.endswith(b".md")}
    seen = {blobs[p]: "/" + r["route"] + "/" for p, r in rows.items() if p in blobs and p.endswith(".md")}
    if lookup:
        # Avoid putting private paths in shell history, output or a sidecar file.
        if sys.stdin.isatty():
            from getpass import getpass
            paths = [getpass("输入仓库相对路径（不回显） ")]
        else:
            paths = sys.stdin
        for raw in paths:
            path = raw.rstrip("\r\n").removeprefix("./")
            if path in blobs:
                print(*classify(path, blobs[path], rows, seen, reviewed))
            else:
                print("此版本未跟踪该路径")
        return
    stats = Counter(classify(p, b, rows, seen, reviewed)[0] for p, b in blobs.items())
    for name, count in stats.most_common():
        print(name, count)
    print("总计", sum(stats.values()))


def resolve(rows, blobs):
    # Resolve reviewed names that must stay out of the catalog and the site.
    anonymous = {}
    for path, oid in blobs.items():
        key = "git:" + oid
        if key in rows:
            if key in anonymous:
                raise ValueError("匿名来源对应多份文件，请复核清单")
            anonymous[key] = path
    return {anonymous.get(k, k): row for k, row in rows.items()}


def read_sources(rows):
    tracked = {}
    for line in git("ls-files", "-sz").split("\0")[:-1]:
        meta, name = line.split("\t", 1)
        tracked[name] = meta.split()[1]
    rows = resolve(rows, tracked)
    for path, row in rows.items():
        f = ROOT / path
        route = row["route"]
        if not path or path not in tracked or f.resolve() != f or ".." in f.parts:
            raise ValueError(f"来源未跟踪或路径异常 {route}")
        data = f.read_bytes()
        if not data.strip() or hashlib.sha256(data).hexdigest() != row["sha256"]:
            raise ValueError(f"请复核内容并更新摘要 {route}")
        if route.startswith("files/"):
            if not re.fullmatch(r"files/[\w.-]+\.(png|svg|pdf|csv)", route) or f.suffix != Path(route).suffix:
                raise ValueError(route)
        elif not (f.suffix == ".md" and re.fullmatch("[a-z]+/[a-z0-9-]+", route)
                  and route.split("/")[0] in SECTIONS and row["title"] and row["topic"]
                  and row["status"] in {"草稿", "待核", "已验证", "被替代", "归档"}):
            raise ValueError(route)
        row["bytes"] = data
    return rows


def link(match, path, rows, counts):
    image, label, dest = match.groups()
    if dest.startswith(("https://", "http://")):
        if not image:
            return match[0]
        counts["外部图片未加载"] += 1
        return "〔外部插图〕"
    name, _, anchor = unquote(dest).partition("#")
    if not name:
        return match[0]
    if os.path.isabs(name):
        # Only these guides have reviewed replacements for local file links.
        if path.startswith(("virtualization/", "kata-startup-")):
            name = Path(name).name
            if str(Path(path).with_name(name)) not in rows:
                name = "/" if path.startswith("kata-") else name
        else:
            name = "/"
    target = os.path.normpath(os.path.join(os.path.dirname(path), name))
    if target not in rows and target + "/README.md" in rows:
        target += "/README.md"
    if target in rows:
        route = rows[target]["route"]
        url = "/" + route + ("" if route.startswith("files/") else "/")
        if re.fullmatch(r"L\d+(?:-L?\d+)?", anchor):
            # Line references belong to the source. Hugo has heading anchors only.
            return f"[{label}]({url})（原文 {anchor}）"
        if anchor:
            url += "#" + anchor
        return f"{image}[{label}]({url})"
    if "/java-replay-offline-" in path:
        if name.startswith("slides/"):
            return f"[{label} · GitHub](https://github.com/North-C/materials/blob/f60b5360c3137f9817ba6f3f937b6e3cd0672509/{quote(target)})"
        if name in {"data/aligned/", "data/workload/"}:
            return f"[{label}](/experiments/java/#tables)"
        if name == "../../README.md":
            return "[返回性能实验](/experiments/)"
    if name == "/":
        reason = "原文仅有本机引用"
    elif name.endswith(".pdf") and path.startswith("virtualization/"):
        reason = "手册未随站点提供"
    elif target.startswith("..") or ("/micro-vm-analysis/" in path and name.startswith("../")):
        reason = "外部源码或分析未收录"
    elif (ROOT / target).exists():
        reason = "附件未收录" if image or not target.endswith(".md") else "原文未收录"
    else:
        reason = "原路径缺件"
    counts[reason] += 1
    return f"{label}〔{reason}〕"


def page(dest, meta, body):
    f = LOCAL / "content" / (dest + ".md")
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(meta, ensure_ascii=False) + "\n\n" + body, encoding="utf-8")


def reading_copy(row):
    """Apply the line selections only after read_sources checks the complete input."""
    lines = row["bytes"].decode().splitlines()
    original = "\n".join(lines)
    for span in (row.get("omit") or "").split(","):
        if not span:
            continue
        start, _, end = span.partition("-")
        first, last = int(start), int(end or start)
        if not 1 <= first <= last <= len(lines):
            raise ValueError(f"省略区间超出原文 {row['route']}")
        lines[first - 1:last] = [None] * (last - first + 1)
    body = "\n".join(line for line in lines if line is not None)
    # Rewrite only the reading copy. The stored checksum describes the source.
    body = re.sub(r"(?:tpl|sb|sandbox|template)-[a-f0-9]{4,}(?![a-z0-9])", "〔标识已省略〕", body)
    body = re.sub(r"\b[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}\b", "〔标识已省略〕", body)
    if row["route"] == "archive/storage":
        # The first conclusion names the two in-use disks in this order.
        labels = dict.fromkeys(re.findall(r"(?<!\d)\.\d{2,3}(?!\d)", lines[10]))
        if len(labels) != 2:
            raise ValueError("请复核在用数据盘的对应关系")
        for alias, disk in zip(labels, ("960 GB 数据盘主机", "3.2 TB 数据盘主机")):
            body = re.sub(r"(?<!\d)" + re.escape(alias) + r"(?!\d)", disk, body)
    return body, body != original


def mask_locations(body):
    body = re.sub(r"(?i)(\b(?:main)?pid[\x60:= ]+)\d{4,}(?: -> \d{4,})?", r"\1〔进程号省略〕", body)
    body = re.sub(r"(/proc/)\d{4,}/", r"\1〔进程号省略〕/", body)
    # The earlier reports interleave local command output and technical explanations.
    body = re.sub(r"(?<![\d.])(?<!6\.6\.0-)(?:\d{1,3}\.){3}\d{1,3}(?![\d.])", "〔地址或版本段省略〕", body)
    body = body.replace("root@〔地址或版本段省略〕", "〔现场地址省略〕")
    body = re.sub(r"(?<![a-zA-Z0-9_.])\.\d{2,3}(?![\d.])", "〔机器代称省略〕", body)
    body = re.sub(r"(?<![a-zA-Z_\d])\d{2,3}(?=\s*(?:机器|号机))", "〔机器代称省略〕", body)
    body = re.sub(r"(?<![.a-zA-Z0-9])/(?:home|root|Users|private|mnt|workspace|Volumes|data\d*|srv|scratch)/[A-Za-z0-9_./@+~%-]*", "〔本机路径省略〕", body)
    body = re.sub(r"(?<![\w.])/var/tmp/[A-Za-z0-9_./@+~%-]*\d{6,}[A-Za-z0-9_./@+~%-]*", "〔临时路径省略〕", body)
    return body


def build(rows):
    rows = read_sources(rows)
    dates = {}
    # A shallow boundary can make untouched documents look newly updated.
    shallow = ROOT / git("rev-parse", "--git-path", "shallow").strip()
    boundaries = set(shallow.read_text().splitlines()) if shallow.exists() else set()
    for line in git("log", "--format=:%H:%cs", "--name-only").splitlines():
        if line.startswith(":"):
            commit, date = line[1:].split(":")
        elif line in rows and commit not in boundaries:
            dates.setdefault(line, date)
    for name in ("content", "static", "public"):
        folder = LOCAL / name
        if folder.exists():
            shutil.rmtree(folder)
        folder.mkdir(parents=True)
    page("_index", {"title": "Materials"}, "")
    icons = dict(knowledge="book", research="microscope", experiments="chart-column",
                 practice="screwdriver-wrench", archive="box-archive")
    for n, (key, title) in enumerate(SECTIONS.items(), 1):
        page(key + "/_index", dict(title=title, weight=n, type="docs", menus="main",
                                    sidebar_root_for="self", icon="fa-solid fa-" + icons[key],
                                    cascade={"type": "docs"}), "")
    counts = Counter()
    for weight, (path, row) in enumerate(rows.items(), 1):
        route = row["route"]
        if route.startswith("files/"):
            data = row["bytes"]
            if route.endswith(".svg"):
                data = re.sub(rb"@import url\([^)]*\);", b"", data)
            dest = LOCAL / "static" / route
            dest.parent.mkdir(exist_ok=True)
            dest.write_bytes(data)
            continue
        body, edited = reading_copy(row)
        body = re.sub(r"\A\s*# [^\n]+\n", "", body, count=1)
        # Some guides put the date before their title.
        body = body.replace("\n# " + row["title"] + "\n", "\n", 1)
        # The source report uses spaces inside this fragment, which breaks Goldmark links.
        body = body.replace("#同一设置对照 ARM 机型 A-不绑核", "#同一设置对照arm-机型-a-不绑核")
        gaps = Counter()
        body = re.sub(r"(!?)\[([^\]\n]*)\]\(([^()\n]+)\)",
                      lambda m: link(m, path, rows, gaps), body)
        counts.update(gaps)
        public = mask_locations(body)
        edited = edited or public != body
        body = public
        if re.search(r"/(?:home|root|Users|private|mnt)/|<(?:iframe|script|img)\b|\{\{[<%]", body, re.I):
            raise ValueError(f"原文需进一步检查 {route}")
        meta = dict(title=row["title"], topic=row["topic"], state=row["status"],
                    weight=weight, gaps=dict(gaps), lastmod=dates.get(path),
                    source=path if row["source"] == path else "", edited=edited,
                    search_keywords=[row["topic"], row["status"]])
        page(route, meta, body)
    print("引用提示", dict(counts), flush=True)
    subprocess.run([LOCAL / "hugo", "--cacheDir", LOCAL / "cache", "-d", LOCAL / "public"],
                   cwd=SITE, check=True)


if __name__ == "__main__":
    if sys.argv[1:2] == ["inventory"]:
        import argparse
        parser = argparse.ArgumentParser(description="核对版本内的资料去向，默认只显示汇总")
        parser.add_argument("ref", nargs="?", default="HEAD")
        parser.add_argument("--lookup", action="store_true", help="从终端或标准输入读取仓库相对路径")
        args = parser.parse_args(sys.argv[2:])
        inventory(catalog(), args.ref, args.lookup)
    elif len(sys.argv) == 1:
        build(catalog())
    else:
        sys.exit("python3 site/build.py [inventory [ref] [--lookup]]")
