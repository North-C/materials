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


def inventory(rows, ref):
    """Report aggregate counts only. Never export a list of excluded paths."""
    stats, seen = Counter(), set()
    # When both copies exist, the approved one is the canonical source.
    entries = git("ls-tree", "-rz", "--end-of-options", ref).split("\0")[:-1]
    entries.sort(key=lambda line: line.split("\t", 1)[1] not in rows)
    for line in entries:
        meta, path = line.split("\t", 1)
        blob = meta.split()[-1]
        suffix = Path(path).suffix.lower()
        if path in rows:
            category = rows[path]["route"].split("/")[0]
        elif path.endswith(".md") and blob in seen:
            category = "相同正文或空白副本"
        elif path.startswith("site/") or path.endswith("AGENTS.md"):
            category = "站点与规范"
        elif path.startswith(("Ops_records/", "machine-configs/")) or "/" not in path:
            category = "根目录资料、环境与工作记录"
        elif suffix == ".md":
            if "/samples/" in path:
                category = "样本目录与取证模板"
            elif re.search(r"/(round-\d+|runs|results)/", path):
                category = "逐轮记录"
            elif path.endswith("README.md"):
                category = "未收录的目录说明"
            else:
                category = "其余待审正文"
        elif suffix in ".sh .py .mjs .bt .go .c .patch .diff .pyc".split() or "Dockerfile" in path:
            category = "脚本、补丁与构建文件"
        elif suffix in ".png .svg .drawio .pdf .pptx .excalidraw .mmd .xlsx .html".split():
            category = "未经收录的图稿与导出件"
        elif suffix in ".log .gz .stderr .stdout .prom .tar".split():
            category = "日志与压缩包"
        else:
            category = "数据、校验及其他配套文件"
        stats[category] += 1
        seen.add(blob)
    for name, count in stats.most_common():
        print(name, count)
    print("总计", sum(stats.values()))


def read_sources(rows):
    tracked = set(git("ls-files", "-z").split("\0"))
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
        # Only the ARM reading map has a matching local chapter index.
        name = Path(name).name if path.startswith("virtualization/") else "/"
    target = os.path.normpath(os.path.join(os.path.dirname(path), name))
    if target in rows:
        route = rows[target]["route"]
        url = "/" + route + ("" if route.startswith("files/") else "/")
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


def build(rows):
    read_sources(rows)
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
        body = re.sub(r"\A# [^\n]+\n", "", row["bytes"].decode(), count=1)
        # The source report uses spaces inside this fragment, which breaks Goldmark links.
        body = body.replace("#同一设置对照 ARM 机型 A-不绑核", "#同一设置对照arm-机型-a-不绑核")
        body = re.sub(r"(?:tpl|sb|sandbox|template)-[a-f0-9]{6,}", "〔标识已省略〕", body)
        body = re.sub(r"\b[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}\b", "〔标识已省略〕", body)
        gaps = Counter()
        body = re.sub(r"(!?)\[([^\]\n]*)\]\(([^()\n]+)\)",
                      lambda m: link(m, path, rows, gaps), body)
        counts.update(gaps)
        if re.search(r"/(?:home|root|Users|private|mnt)/|<(?:iframe|script|img)\b|\{\{[<%]", body, re.I):
            raise ValueError(f"原文需进一步检查 {route}")
        meta = dict(title=row["title"], topic=row["topic"], state=row["status"],
                    weight=weight, gaps=dict(gaps), lastmod=dates.get(path),
                    source=path, search_keywords=[row["topic"], row["status"]])
        page(route, meta, body)
    print("引用提示", dict(counts), flush=True)
    subprocess.run([LOCAL / "hugo", "--cacheDir", LOCAL / "cache", "-d", LOCAL / "public"],
                   cwd=SITE, check=True)


if __name__ == "__main__":
    if sys.argv[1:2] == ["inventory"]:
        inventory(catalog(), sys.argv[2] if len(sys.argv) > 2 else "HEAD")
    elif len(sys.argv) == 1:
        build(catalog())
    else:
        sys.exit("python3 site/build.py [inventory [ref]]")
