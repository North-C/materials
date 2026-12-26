"""Rebuild the two figures and summary.csv from local, redacted measurements."""
import csv
from pathlib import Path
from statistics import median, stdev
from math import ceil, isclose

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager

root = Path(__file__).resolve().parent
def read_csv(filename):
    with (root / "data" / filename).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))

runs = read_csv("rounds.csv")
samples = {row["run_id"]: {} for row in runs}
for row in read_csv("requests.csv"):
    bucket = samples[row["run_id"]]
    assert row["seq"] not in bucket
    bucket[row["seq"]] = float(row["create_ms"])

def quantile(values, pct):
    return sorted(values)[ceil(len(values) * pct / 100) - 1]

for row in runs:
    x = samples[row["run_id"]]
    assert len(x) == int(row["success"]) == 100 and int(row["errors"]) == 0
    assert isclose(float(row["qps"]), 100000 / float(row["wall_ms"]), rel_tol=1e-7)
    assert isclose(quantile(x.values(), 99), float(row["p99_ms"]), abs_tol=0.001)
    assert row["timer_before"] == row["timer_after"] == ("Y" if row["timer"] == "on" else "N")
    assert row["ready_before"] == row["ready_after"] == row["taps"]
    assert row["series_exit"] == "0" and row["inventory_matches"] == "True"
    assert int(row["delete_204"]) == 103 == int(row["replayed" if row["prefault"] == "on" else "verified_disabled"])

# Every comparison owns its controls, even if two labels match across sessions.
panels = [
    ("tap", "缩减 TAP 池", "预缺页开 · 定时器优化关", ["1,000 TAP", "500 TAP"]),
    ("profile", "切换定时器优化", "500 TAP · 预缺页开", ["关闭", "开启"]),
    ("demand", "切换定时器优化", "500 TAP · 预缺页关", ["关闭", "开启"]),
]
stats, batches, requests = {}, {}, {}
for series, _, _, labels in panels:
    for j in range(2):
        subset = [r for r in runs if r["series"] == series and
                  (r["taps"] == ["1000","500"][j] if series=="tap" else r["timer"] == ["off","on"][j])]
        formal = [r for r in subset if r["round"] != "warm"]
        assert len(subset) == 6 and [int(r["round"]) for r in formal] == [1,2,3,4,5]
        wall = batches[series,j] = [float(r["wall_ms"]) for r in formal]
        lat = requests[series,j] = sorted(v for r in formal for v in samples[r["run_id"]].values())
        stats[series,j] = dict(series=series, taps=formal[0]["taps"], prefault=formal[0]["prefault"],
            timer=formal[0]["timer"], batches=len(wall), successful=len(lat), wall_median_ms=median(wall),
            wall_min_ms=min(wall), wall_max_ms=max(wall), wall_sd_ms=stdev(wall),
            median_qps=median(float(r["qps"]) for r in formal),
            median_of_batch_p99_ms=median(float(r["p99_ms"]) for r in formal),
            pooled_p50_ms=quantile(lat,50), pooled_p90_ms=quantile(lat,90), pooled_p99_ms=quantile(lat,99))
assert len(runs)==36 and sum(v["successful"] for v in stats.values())==3000
with (root/"data/summary.csv").open("w",encoding="utf-8",newline="") as f:
    out = csv.DictWriter(f,fieldnames=next(iter(stats.values())),lineterminator="\n")
    out.writeheader()
    out.writerows(stats.values())

fonts = {f.name for f in font_manager.fontManager.ttflist}
font = next((f for f in ["PingFang SC","Noto Sans CJK SC","Microsoft YaHei","Heiti SC"] if f in fonts), "sans-serif")
ink, muted = "#142F44", "#466075"
colors = ["#0072B2", "#C44A00"]
plt.rcParams.update({"font.family":[font,"DejaVu Sans"], "font.size":11, "text.color":ink,
    "axes.labelcolor":ink,"xtick.color":muted,"ytick.color":muted,"axes.unicode_minus":False})
def canvas(title):
    fig, axes = plt.subplots(1,3,figsize=(14,6.0), sharey=True)
    fig.subplots_adjust(left=.071,right=.98,bottom=.22,top=.69,wspace=.14)
    fig.text(.04,.91,title,fontsize=20,weight="bold")
    fig.text(.04,.84,"ARM 机型 A   /   BoostKit CubeSandbox v0.7.1 + PR 49   /   内核 94628d07   /   100 并发创建 100 个沙箱，每组 5 轮",color=muted,fontsize=12)
    for ax,(_,label,cond,_) in zip(axes,panels):
        ax.text(.5,1.135,label,ha="center",transform=ax.transAxes,fontsize=14,weight="bold")
        ax.text(.5,1.035,cond,ha="center",transform=ax.transAxes,color=muted)
        ax.spines[:].set_visible(False)
        ax.tick_params(length=0,pad=7)
        ax.set_axisbelow(True)
        ax.grid(axis="y",color="#DFE7ED",lw=.8)
        ax.axhline(0,color=muted)
    return fig,axes

fig,axes=canvas("开启定时器优化后，预缺页开启时整批耗时中位数下降，关闭时上升")
axes[0].set_ylabel("整批创建耗时（ms）")
for ax,(series,_,_,labels) in zip(axes,panels):
    for j in range(2):
        a=stats[series,j]
        m,sd=a["wall_median_ms"],a["wall_sd_ms"]
        ax.bar(j,m,width=.57,color=colors[j],alpha=.86,yerr=sd,capsize=6,ecolor=ink)
        ax.scatter([j+(idx-2)*.098 for idx in range(5)], batches[series,j],
                   marker=["o","D"][j],facecolor="white",edgecolor=ink,s=32,zorder=4)
        ax.text(j,max(m+sd,a["wall_max_ms"])+5,f"{m:.2f}",ha="center",weight="bold",fontsize=12)
    pct=(stats[series,1]["wall_median_ms"]/stats[series,0]["wall_median_ms"]-1)*100
    ax.set(xticks=[0,1],xticklabels=labels,ylim=(0,200),yticks=range(0,201,50),xlim=(-.55,1.55))
    ax.text(.5,-.217,f"中位数变化  {pct:+.2f}%",ha="center",transform=ax.transAxes,fontsize=13,weight="bold")
fig.text(.04,.042,"柱为中位数，误差线为样本标准差，白点为各轮实测值。每栏独立比较，负值表示耗时缩短。缩池期间重启了相关服务。",color=muted)
fig.savefig(root/"batch.png",dpi=150)
plt.close(fig)

fig,axes=canvas("两次开关对照中，定时器优化开启组的合并 p99 都更高")
axes[0].set_ylabel("已完成请求占比（%）")
for ax,(series,_,_,labels) in zip(axes,panels):
    ax.set(xlim=(30,180),ylim=(0,105),xticks=[40,80,120,160],yticks=[0,25,50,75,90,99])
    for j in range(2):
        lat=requests[series,j]
        ax.step(lat,[(k+1)*100/len(lat) for k in range(len(lat))],where="post",
                color=colors[j],ls=["-","--"][j],lw=2,label=labels[j])
        qs=[quantile(lat,p) for p in (50,90,99)]
        ax.scatter(qs,[50,90,99],marker=["o","D"][j],s=29,c=colors[j],zorder=3)
        ax.text(.5,-.20-j*.095,labels[j]+"    "+"   /   ".join(f"{q:.2f}" for q in qs),
                color=colors[j],ha="center",transform=ax.transAxes,fontsize=10.4)
    ax.legend(frameon=False,loc="upper left",fontsize=10)
fig.text(.04,.04,"横轴为单次创建耗时（ms）。各栏下方依次为 p50、p90、p99（ms），从每组 500 次正式请求合并计算。曲线越靠左，达到同一完成比例所需时间越短。",color=muted)
fig.savefig(root/"latency.png",dpi=150)
