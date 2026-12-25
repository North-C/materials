"""Rebuild the brief with Python 3, ReportLab, Poppler and macOS STHeiti fonts."""
import csv
import re
import subprocess
from pathlib import Path
from statistics import quantiles
from reportlab.lib.colors import HexColor
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

OUT = Path(__file__).resolve().parent
DATA = OUT.parent / 'data'
BASE = OUT / 'java-performance-brief'
FIG = OUT / 'figures'
FIG.mkdir(exist_ok=True)
for key, weight, suffix in [('R', 'Light', ''), ('B', 'Medium', ' Bold')]:
    pdfmetrics.registerFont(TTFont(key, f'/System/Library/Fonts/STHeiti {weight}.ttc', subfontIndex=1))
    pdfmetrics.registerFont(TTFont(key+'a', f'/System/Library/Fonts/Supplemental/Arial{suffix}.ttf'))
def load(file):
    with (DATA / file).open(encoding='utf-8-sig') as fp:
        return list(csv.DictReader(fp))
offline = {(r['机型'],r['任务'].split()[0],r['指标'],r['环境']):
           (float(r['中位数_秒']),float(r['样本标准差_秒'])) for r in load('offline/summary.csv')}
# Bare-metal figures use the image-Bash retest; offline/summary.csv keeps the earlier host-Bash runs.
for r in load('aligned/single_vs_sandbox.csv'):
    key=(r['machine'],r['case'].split()[0],r['component'])
    assert abs(offline[(*key,'单沙箱')][0]-float(r['sandbox_median_s']))<1e-5
    offline[(*key,'裸机')]=(float(r['native_image_bash_median_s']),float(r['native_image_bash_sample_sd_s']))
hist, raw = load('historical/summary.csv'), load('historical/runs.csv')
earlier = {(r['source'],r['case'],r['ratio']):r for r in load('earlier/summary.csv')}
rounds = {r['source']:r for r in load('density384/rounds.csv')}
dist = {(r['selection'],r['metric']):r for r in load('density384/trajectory_vs_nov06.csv')}
cdf = load('density384/trajectory_quantiles.csv')
java = load('density384/java_vs_nov06.csv')
parts = load('density384/java_breakdown.csv')
same = load('aligned/single.csv')
j384 = {(r['mode'],r['case'],r['component']):r for r in load('aligned/java_384.csv')}
mix = {(r['mode'],r['selection'],r['metric']):r for r in load('aligned/mixed_summary.csv')}
mixcdf = load('aligned/mixed_quantiles.csv')
mixround = {(r['mode'],r['machine']):r for r in load('aligned/mixed_rounds.csv')}
pairtest = load('aligned/jdbc_paired.csv')
reference = [r for r in load('aligned/single_vs_sandbox.csv') if (r['machine'],r['case'])!=('鲲鹏 950','JDBC #1838')]
classes = load('aligned/pair_classes.csv')
work = {(r['case'],r['phase']):(int(r['commands']),float(r['kunpeng950_native_median_s'])) for r in load('workload/summary.csv')}

ink, text, muted, gray, light = '#102D42','#233F52','#445F72','#C9D8E1','#EEF4F7'
blue, teal, red, violet = '#006BA8','#006D63','#B04311','#634596'
pdf = canvas.Canvas(str(BASE.with_suffix('.pdf')), pagesize=(596,842))
pdf.setTitle('Java 离线回放 | EPYC 9654 与鲲鹏 950 的裸机及单沙箱实测')
pdf.setAuthor('Java 回放测试')
md = []
def label(x,y,s,size=10,c=text,b=False,align='left'):
    parts=[(('B' if b else 'R')+('a' if t.isascii() else ''),t)
           for t in re.findall(r'[\x00-\x7F]+|[^\x00-\x7F]+',str(s))]
    widths=[pdfmetrics.stringWidth(t,f,size) for f,t in parts]
    x-=sum(widths)*{'left':0,'center':.5,'right':1}[align]
    assert x>=30 and x+sum(widths)<=566, (s,x,x+sum(widths))
    pdf.setFillColor(HexColor(c))
    for (font,t),w in zip(parts,widths):
        pdf.setFont(font,size)
        pdf.drawString(x,842-y,t)
        x+=w
def rule(x,y,u,v,c=gray,w=.6):
    pdf.setLineWidth(w)
    pdf.setStrokeColor(HexColor(c))
    pdf.line(x,842-y,u,842-v)
def box(x,y,w,h,c):
    pdf.setFillColor(HexColor(c))
    pdf.rect(x,842-y-h,w,h,fill=1,stroke=0)
def head(page,title,tag,summary):
    label(36,35,tag,10,teal,True)
    label(560,35,'2026 年 12 月 25 日更新   /   终稿   /   性能工程与平台开发团队',9,muted,False,'right')
    rule(36,46,560,46,teal,1.2)
    label(36,83,title,21,ink,True)
    for i,t in enumerate(summary):label(36,111+i*18,t,11,text)
    md.extend([['# Java 离线回放：负载、鲲鹏 950 与 EPYC 9654 耗时\n\n## 负载介绍　','---\n\n## ','---\n\n## ','---\n\n## 补充观察　','---\n\n## 补充观察　','---\n\n## 同环境两机对比　','---\n\n## 同环境两机对比　','---\n\n## 同环境两机对比　','---\n\n## 附录 1　','---\n\n## 附录 2　'][page-1]+title,
        tag+'　|　2026 年 12 月 25 日更新　|　终稿　|　面向性能工程与平台开发团队',''.join(summary)])
    rule(36,792,560,792)
    label(36,811,'Java 命令回放     /     '+('负载介绍' if page==1 else '镜像级离线配置' if page<=3 else '384 槽混合回放' if page==4 else 'Java 任务三组对照' if page==5 else '同环境单实例与 384 槽' if page==6 else '同环境 384 槽混合回放' if page==7 else '两机 384 槽的样本取舍' if page==8 else '历史混合负载' if page==9 else '历史依赖预置验证'),9,muted)
    label(560,811,f'{page:02d}    /    10',10,teal,True,'right')
def section(y,title,lines):
    label(36,y,title,13,ink,True)
    for i,t in enumerate(lines):label(36,y+21+i*16,t,10.2)
    md.extend(['### '+title,''.join(lines)])
def chart(y,title,sub,name):
    label(36,y,title,13,ink,True)
    label(36,y+19,sub,9.5,muted)
    md.extend(['!['+title+'。'+sub+'](figures/'+name+'.png)'])
def table(headers,rows,fold=True):
    def row(a):return '| '+' | '.join(a)+' |'
    data='\n'.join([row(headers),row(['---','---']+['---:']*(len(headers)-2)), *map(row,rows)])
    md.append('<details>\n<summary>展开查看数值表</summary>\n\n'+data+'\n\n</details>' if fold and len(rows)>=8 else data)

def key(x,y,kind):
    if kind==0:box(x,y,10,6,'#94BBD3')
    else:box(x,y,10,6,teal)
def axis(x,y,w,maxval):
    for v in range(0,maxval+1,maxval//4):
        xx=x+w*v/maxval
        rule(xx,y,xx,y+124)
        label(xx,y-5,str(v),8.3,muted,False,'center')
def comparison(compare_hosts):
    hosts,envs=['鲲鹏 950','EPYC 9654'],['裸机','单沙箱']
    groups,conditions=(hosts,envs) if compare_hosts else (envs,hosts)
    rows=[]
    for j,(metric,display) in enumerate([('total','命令总耗时'),('maven','其中的 Maven 步骤')]):
        y=225+156*j
        label(36,y,display,10.2,ink,True)
        axis(169,y+5,168,28)
        for col,x in enumerate([350,430]):
            key(x,y-7,col)
            label(x+14,y,groups[col],9.5,ink,True)
        label(560,y,'变化',9.5,ink,True,'right')
        for i,(task,other) in enumerate((t,h) for t in ['JDBC','OpenRefine'] for h in conditions):
            z=y+21+i*31
            if not i%2:label(36,z+3,task,9.5,ink,True)
            label(103,z+3,other,9.6)
            results=[offline[g,task,metric,other] if compare_hosts else offline[other,task,metric,g] for g in groups]
            change=(results[1][0]/results[0][0]-1)*100
            strings=[f'{v:.2f} ± {sd:.2f}' for v,sd in results]
            rows.append([display,task,other,*strings,f'{change:+.2f}%'])
            for k,(value,sd) in enumerate(results):
                a=z-5+10*k
                box(169,a-3,6*value,6,['#94BBD3',teal][k])
                lo,hi=169+6*(value-sd),169+6*(value+sd)
                rule(lo,a,hi,a,ink,.85)
                for p in (lo,hi):rule(p,a-3,p,a+3,ink,.85)
                label(417+80*k,z+3,strings[k],9.9,text,False,'right')
            label(560,z+3,f'{change:+.2f}%',10,red if change>0 else teal,True,'right')
            rule(36,z+15,560,z+15,gray,.45)
    table(['指标','任务','环境' if compare_hosts else '机型',groups[0]+'（秒）',groups[1]+'（秒）','相对变化'],rows)
    note=f'上条代表{groups[0]}，下条代表{groups[1]}。误差线表示样本标准差。变化率以未舍入的中位数计算。'
    label(36,528,note.replace('代表EPYC','代表 EPYC'),9.2,muted)

head(1,'两条编码任务共 105 条命令，耗时集中在 Maven','Java 离线回放     /     负载介绍',[
    '每条轨迹记录了编码智能体完成一次代码修改时执行的全部命令，从检索源码、修改文件到编译和导出补丁。',
    'JDBC 有 56 条命令，OpenRefine 有 49 条。其中 Maven 只有 1 条和 2 条，却占裸机耗时的 72% 和 95%。',
    '回放时不调用模型，只按原顺序逐条执行命令。耗时对比的结论从第 2 页开始。'])
wait=[
    '执行每条命令前，回放程序按轨迹预设的时长暂停，模拟大模型生成下一条命令的时间。时长按',
    '输入每秒 3,000 个、输出每秒 30 个 token 的假设速率估算，不是实测推理延迟。保留等待时照此暂停，关闭等待时',
    '跳过，两种设置都实际执行命令。命令耗时始终不含这段暂停，整轮耗时包含实际发生的等待。']
box(36,157,524,51,light)
label(43,171,'模拟等待',9.6,ink,True)
for i,t in enumerate(wait):label(43 if i else 90,171+i*15,t,9.6)
md.append('> **模拟等待**：'+''.join(wait))
chart(229,'图 1    命令以检索和阅读源码为主，时间主要花在 Maven 编译',
      '耗时取鲲鹏 950 裸机单实例（镜像 Bash）5 次正式回放的中位数  ·  不含模拟等待  ·  各部分分别取中位数','workload')
JOBS=['JDBC #1838','OpenRefine #6161']
MV,JV='Maven 编译','直接调用 Java'
PH=['清理旧构建产物','检索与阅读源码','修改源码与写临时文件',MV,JV,'运行自查脚本','查看差异与导出补丁']
for x,c,t in [(300,teal,'Maven'),(365,'#D08A2E','直接调用 Java'),(465,'#94BBD3','其余命令')]:
    box(x,263,10,6,c)
    label(x+14,270,t,9.5,ink,True)
label(36,270,'各类命令的占比',10.2,ink,True)
for i,(c,k,name) in enumerate((c,k,name) for c in JOBS for k,name in ((0,'命令数'),(1,'耗时'))):
    z=291+24*i+(6 if i>1 else 0)
    if k==0:label(36,z+3,c.split()[0],9.5,ink,True)
    label(103,z+3,name,9.6)
    vals=[work[c,MV][k],work[c,JV][k],sum(work[c,p][k] for p in PH if p not in (MV,JV))]
    if k:vals[2]=next(float(r['kunpeng950_median_s']) for r in same if (r['case'],r['component'])==(c,'other'))
    x=143
    for v,col in zip(vals,[teal,'#D08A2E','#94BBD3']):
        w=417*v/sum(vals)
        box(x,z-8,w,16,col)
        t=f'{v} 条' if k==0 else f'{v:.2f} 秒'
        if w>38:label(x+w/2,z+3,t,9.3,'#FFFFFF' if col==teal else ink,True,'center')
        x+=w
    if i==1:rule(36,z+15,560,z+15,gray,.45)
label(36,398,'耗时较短或条数较少的部分未标数值，见表 1。',9.2,muted)
title='表 1    两条轨迹的命令构成'
label(36,421,title,12,ink,True)
md.append('**'+title+'**')
tools=['rm、find','find、grep、sed、cat','cat、cp、python3','mvn compile','javac、java','bash','git diff、diff、cat']
rows=[[p,t,*[v for c in JOBS for v in (str(work[c,p][0]),f'{work[c,p][1]:.2f}')]] for p,t in zip([*PH,'合计'],[*tools,'—'])]
cols=['内容','主要工具','JDBC 命令数','耗时（秒）','OpenRefine 命令数','耗时（秒）']
table(cols,rows,fold=False)
box(36,429,524,18,light)
for i,row in enumerate([cols]+rows):
    for j,(x,t) in enumerate(zip([43,165,335,398,494,553],row)):
        label(x,441.5+15.5*i,t,9.4,ink if i in (0,8) else text,i in (0,8),'left' if j<2 else 'right')
rule(36,554.5,560,554.5,gray,.45)
rule(36,570.5,560,570.5)
section(591,'JDBC #1838：更正拼错的方法名，保留旧方法',[
    '微软的 SQL Server JDBC 驱动把两个登录配置方法名中的 JAAS 误写成 JASS。轨迹新增拼写正确的方法，',
    '旧方法标为弃用并转调新方法，共改 2 个文件。随后执行 mvn clean compile，并用 javac 单独编译这两个文件。'])
section(650,'OpenRefine #6161：删除工程时同步减少标签计数',[
    '数据清洗工具 OpenRefine 统计每个标签被多少个工程使用。轨迹补上增减计数的方法，把标签表改为只读返回，',
    '并新增 1 个测试辅助方法，共改 2 个文件。随后在根目录和 main 模块各执行一次 mvn compile，',
    '再编译运行一个独立小程序，检查计数逻辑。'])
section(726,'负载只覆盖编译，不运行项目自带的测试',[
    'Maven 命令都带 -DskipTests，也不连接数据库。参考结果中，JDBC 有 7 条、OpenRefine 有 2 条命令返回非零，',
    '例如搜索没有匹配项。这是轨迹原有的行为，不代表回放失败。'])
label(36,781,'数据索引    data/workload/steps.csv 逐条列出 105 条命令的类别、内容、退出码和耗时。',8.6,muted)
md.append('数据索引见[逐条命令](../data/workload/steps.csv)和[分类汇总](../data/workload/summary.csv)。完整命令见 [java-replay-bench 的轨迹文件](https://github.com/North-C/java-replay-bench/tree/main/traces)。')
pdf.showPage()
head(2,'EPYC 9654 耗时较短，低 3.39% 至 10.59%','Java 离线回放     /     两台整机对比',[
    '同一任务、同一运行环境下，EPYC 9654 的命令总耗时中位数均低于鲲鹏 950。',
    'JDBC 在裸机上的差距为 0.86 秒，单沙箱下缩至 0.38 秒。OpenRefine 的差距从 2.28 秒增至 2.61 秒，',
    '按百分比计算则接近，裸机低 10.30%，单沙箱低 10.59%。'])
chart(181,'图 2    相比鲲鹏 950，EPYC 9654 的命令总耗时中位数低 3.39% 至 10.59%',
      '镜像离线配置  ·  Maven 3.9.16  ·  每组 5 次  ·  中位数 ± 样本标准差（秒）  ·  变化以鲲鹏 950 为基准','hosts')
comparison(True)
section(559,'测试环境与计时范围',[
    '鲲鹏 950 7592C 和 AMD EPYC 9654 均为双路，每路 96 核，启用同步多线程，系统为 openEuler 24.03 SP3。',
    '裸机绑定分属两个物理核的 2 个逻辑 CPU，使用镜像内的 Bash 和工具，写入 tmpfs，保留模拟等待。',
    '单沙箱由平台 CubeSandbox 调度 2 个虚拟 CPU，写入沙箱磁盘，跳过模拟等待。内存上限均为 4 GiB。',
    '镜像预置依赖，在 settings.xml 中启用离线模式，用毕昇 JDK 21 构建，均禁外网。两项任务为 56 步和 49 步。',
    '每组预热 1 次、正式 5 次，串行回放并累加各步执行时间，排除模拟等待、环境准备和沙箱创建、销毁。',
    '单沙箱测于 12 月 24 日。裸机为重测数据，鲲鹏 950 测于 12 月 24 日，EPYC 9654 测于 12 月 25 日。'])
section(698,'两台整机的实测差异不能单独归因于处理器架构',[
    '两机的内存拓扑、宿主内核与文件系统也不同。本结果仅适用于两台测试机和这两项任务，',
    '无法据此给处理器架构排名。单沙箱下，JDBC 在鲲鹏 950 上的总耗时为 10.89 至 11.26 秒，',
    '在 EPYC 9654 上为 10.52 至 11.17 秒。两组样本范围重叠，不能断言每次回放都有同样的差距。',
    '裸机与单沙箱的设置不同，本页只比较两台机器。同机裸机与单沙箱的同设置补测见第 3 页。'])
pdf.showPage()
head(3,'同设置补测：鲲鹏 950 的 JDBC 单沙箱慢 7.98%','Java 离线回放     /     同机裸机与单沙箱对比',[
    '12 月 25 日在鲲鹏 950 上补测 JDBC，裸机与单沙箱交替运行，统一了写入位置、等待和 CPU 等设置。',
    '命令总耗时中位数为裸机 9.70 秒、单沙箱 10.48 秒，单沙箱多 0.77 秒，其中 Maven 多 0.65 秒。',
    '其余三组没有补测，两种环境的设置不同，只作参考。'])
chart(181,'图 3    同设置下，单沙箱的 Maven 构建和其余命令都较慢',
      '鲲鹏 950  ·  JDBC #1838  ·  每组 5 次  ·  中位数 ± 样本标准差（秒）  ·  变化相对裸机  ·  不含模拟等待','offline')
axis(169,230,168,12)
for col,x in enumerate([350,430]):
    key(x,218,col)
    label(x+14,225,['裸机','单沙箱'][col],9.5,ink,True)
label(560,225,'变化',9.5,ink,True,'right')
rows=[]
for i,(r,t) in enumerate(zip(pairtest,['命令总耗时','其中的 Maven 步骤','其余 55 条命令','外部端到端耗时'])):
    z=246+31*i
    label(36,z+3,t,9.6,ink,not i)
    vals=[(float(r[k+'_median_s']),float(r[k+'_sample_sd_s'])) for k in ('native','sandbox')]
    for k,(v,sd) in enumerate(vals):
        y=z-5+10*k
        box(169,y-3,14*v,6,['#94BBD3',teal][k])
        rule(169+14*(v-sd),y,169+14*(v+sd),y,ink,.85)
        for q in (v-sd,v+sd):rule(169+14*q,y-3,169+14*q,y+3,ink,.85)
        label(417+80*k,z+3,f'{v:.2f} ± {sd:.2f}',9.9,text,False,'right')
    change=f"{float(r['sandbox_vs_native_pct']):+.2f}%"
    label(560,z+3,change,10,red,True,'right')
    rule(36,z+15,560,z+15,gray,.45)
    rows.append([t,'鲲鹏 950',*[f'{v:.2f} ± {sd:.2f}' for v,sd in vals],change])
table(['指标','机型','裸机（秒）','单沙箱（秒）','相对变化'],rows)
label(36,373,'前三项由同一计时器在各自环境内测得。外部端到端从宿主机发出第 1 条命令计到收完第 56 条的输出。各项分别取中位数。',9,muted)
section(403,'两组统一了写入位置、等待、用户、CPU 和计时方式',[
    '使用相同的镜像、登录 Bash、JDK 和离线依赖，都用同一普通用户，跳过模拟等待，项目和产物写入 tmpfs。',
    '内存上限均为 4 GiB。沙箱的 2 个虚拟 CPU 线程与裸机绑定到同一对物理核。各预热 1 次、正式 5 次，',
    '12 次回放共 672 步，退出码、管道状态和补丁全部与参考一致。'])
section(482,'5 对都是单沙箱较慢，但不能直接视为虚拟化开销',[
    '每对的差值在 0.04 至 1.01 秒之间。第 4 对最小，因为那次裸机的 Maven 波动到 7.70 秒，该样本未剔除。',
    '两组的内核、虚拟 CPU 调度和只读镜像路径仍不同。结果只适用于这台机器上的这一项任务。'])
section(545,'其余三组：裸机写内存、保留等待，单沙箱写沙箱磁盘、跳过等待',[
    '单沙箱的命令总耗时高 10.95% 至 14.71%，差距同样主要在 Maven。设置统一后的幅度需要补测才能确定。'])
cols=['任务','机型','裸机（秒）','单沙箱（秒）','变化','Maven 差值','其余命令差值']
rows=[]
for c,h in dict.fromkeys((r['case'],r['machine']) for r in reference):
    q={r['component']:r for r in reference if (r['case'],r['machine'])==(c,h)}
    rows.append([c.split()[0],h,*[f"{float(q['total'][k+'_median_s']):.2f} ± {float(q['total'][k+'_sample_sd_s']):.2f}" for k in ('native_image_bash','sandbox')],f"{float(q['total']['sandbox_vs_native_pct']):+.2f}%",*[f"{float(q[k]['delta_s']):+.2f}" for k in ('maven','other')]])
table(cols,rows)
box(36,577,524,18,light)
for i,row in enumerate([cols]+rows):
    for j,(x,t) in enumerate(zip([43,115,270,350,415,483,553],row)):
        label(x,589+16*i,t,9.4,ink if not i else text,not i,'left' if j<2 else 'right')
rule(36,643,560,643)
section(666,'此前的 −9.96% 来自宿主机 Bash，已不再使用',[
    '最初的 JDBC 裸机为 12.32 秒，主要因为宿主机登录脚本拖慢了每条命令。空命令需 34.26 毫秒，镜像 Bash 只需',
    '2.14 毫秒。改用镜像 Bash 后裸机为 10.20 秒，与当时的单沙箱 11.09 秒相差 8.73%，但两者设置不同。',
    '补测的 9.70 秒和 10.48 秒同时改变了计时和多项设置，不能与这些旧数据混合计算，也不能用来比较两台机器。'])
label(36,781,'数据索引    data/aligned 中的 jdbc_paired 为同设置补测，single_vs_sandbox 为其余三组和第 2 页的数据。',8.6,muted)
md.append('数据索引见[同设置补测](../data/aligned/jdbc_paired.csv)和[其余三组](../data/aligned/single_vs_sandbox.csv)。')
pdf.showPage()
head(4,'每条轨迹的平均命令耗时接近，中位数裸机较高','补充观察     /     鲲鹏 950 的 384 槽混合回放',[
    '55 个项目混合回放。每条轨迹的命令耗时之和，沙箱平均 48.61 秒，裸机平均 48.05 秒，低 1.14%。',
    '中位数方向相反，沙箱为 35.13 秒，裸机为 39.91 秒，高 13.63%。去掉两个项目后，裸机转为较低。',
    '沙箱测于 11 月 6 日，裸机测于 12 月 24 日，各跑 1 次，裸机整轮未通过校验。结果只作观察。'])
chart(181,'图 4    两组的耗时分布大体重合，中位附近裸机偏右',
      '鲲鹏 950  ·  384 槽 × 2 条  ·  每组 768 条轨迹  ·  各 1 次  ·  不含模拟等待','density384')
SB,NB=('sandbox_20261106_s','#D08A2E'),('native_20261224_s',teal)
label(36,225,'不超过该耗时的轨迹占比（%）',10.2,ink,True)
for x,(_,c),t in [(330,SB,'11 月 6 日沙箱'),(450,NB,'12 月 24 日裸机')]:
    pdf.setDash([4,2] if c!=teal else [])
    rule(x,222,x+18,222,c,1.6)
    pdf.setDash([])
    label(x+23,225,t,9.5,ink,True)
def cx(v):return 62+v*488/280
def cy(p):return 366-p*1.28
for p in (0,25,50,75,100):
    rule(62,cy(p),550,cy(p),gray,.45)
    label(56,cy(p)+3,str(p),8.3,muted,False,'right')
for v in range(0,281,40):
    rule(cx(v),cy(100),cx(v),cy(0),gray,.45)
    label(cx(v),378,str(v),8.3,muted,False,'center')
for k,c in (SB,NB):
    pdf.setLineWidth(1.5)
    pdf.setStrokeColor(HexColor(c))
    pdf.setDash([4,2] if c!=teal else [])
    path=pdf.beginPath()
    for i,r in enumerate(cdf):
        (path.lineTo if i else path.moveTo)(cx(float(r[k])),842-cy(float(r['percentile'])))
    pdf.drawPath(path)
    pdf.setDash([])
for (k,c),dx,dy,al in ((SB,-7,-5,'right'),(NB,7,11,'left')):
    v=float(dist['all','p50'][k])
    pdf.setFillColor(HexColor(c))
    pdf.circle(cx(v),842-cy(50),3,stroke=0,fill=1)
    label(cx(v)+dx,cy(50)+dy,f'P50 {v:.2f}',9.3,ink,True,al)
label(311,391,'单条轨迹全部命令的耗时之和（秒）',9.2,muted,False,'center')
title='表 2    384 槽混合回放与 11 月 6 日沙箱对照（秒，变化以沙箱为基准）'
label(36,415,title,12,ink,True)
md.append('**'+title+'**')
def cells(name,n,a,b,d=2):return [name,n,f'{a:,.{d}f}',f'{b:,.{d}f}',f'{b-a:+,.{d}f}',f'{(b/a-1)*100:+.2f}%']
def drow(sel,metric,name,n,d=2):return cells(name,n,*[float(dist[sel,metric][k]) for k in (SB[0],NB[0])],d)
OLD,NEW='sandbox-20261106','native-20261224'
def rrow(name,n,k):return cells(name,n,*[float(rounds[s][k]) for s in (OLD,NEW)])
more=[*[drow('all',k,'每条轨迹命令耗时之和，'+t,'768 条') for k,t in (('mean','均值'),('p50','P50（中位数）'),('p90','P90'),('p99','P99'))],
      *[drow('paired',k,'剔除异常后，'+t,'745 对') for k,t in (('mean','均值'),('p50','P50（中位数）'),('p90','P90'),('p99','P99'))],
      drow('all','mean_per_command','每条命令平均耗时','63,540 条',3),
      rrow('整轮耗时，含等待与调度','1 轮','wall_s'),
      rrow('最长槽位回放时间，去掉 2 个含超时的槽位','1 轮','longest_slot_replay_excl_2_timeout_slots_s')]
cols=['指标','样本','11 月沙箱','12 月裸机','差值','变化']
table(cols,more,fold=False)
box(36,423,524,18,light)
for i,row in enumerate([cols]+more):
    for j,(x,t) in enumerate(zip([43,300,372,442,499,553],row)):
        label(x,435+16*i,t,9.4,ink if i in (0,1) else text,i in (0,1),'left' if not j else 'right')
    if i in (4,8,9):rule(36,440+16*i,560,440+16*i,gray,.45)
rule(36,617,560,617)
section(636,'中位数较高，与两个项目的轨迹跨过中位附近有关',[
    'NATS #5783 从约 34 秒增至约 135 秒，Svelte #302 从约 35 秒增至约 48 秒，各 14 条。两组都去掉这两个项目后，',
    '中位数变为沙箱 41.74 秒、裸机 38.74 秒。745 对正常轨迹中，有 628 对裸机较短。'])
section(698,'剔除异常后均值低 5.40%，仍不能视为沙箱开销',[
    '裸机 747 条与参考一致，11 条 NATS 触发原命令的 60 秒限时，10 条有其他差异。沙箱有 2 条 Sucrase 超时。',
    '两组都去掉含超时的 2 个槽位后，裸机的最长槽位反而多用 98.07 秒。两组日期不同，部分项目的执行工作量',
    '也不同。沙箱没有逐步记录和补丁，无法逐步核对。'])
label(36,767,'模拟等待是按 token 数估算的暂停，见第 1 页。命令耗时不含等待，整轮耗时包含。各槽位并行，等待时间相互重叠。',8.6,muted)
md.append('模拟等待是按 token 数估算的暂停，见第 1 页。命令耗时不含等待，整轮耗时包含。各槽位并行，等待时间相互重叠。')
label(36,781,'数据索引    data/density384 中的 trajectory_vs_nov06、trajectory_quantiles 和 rounds。',8.6,muted)
md.append('数据索引见[分布对照](../data/density384/trajectory_vs_nov06.csv)、[百分位数](../data/density384/trajectory_quantiles.csv)和[整轮耗时](../data/density384/rounds.csv)。')
pdf.showPage()
head(5,'统一环境后，384 槽 JDBC 持平，OpenRefine 略高','补充观察     /     鲲鹏 950 的 Java 任务三组对照',[
    '裸机单实例改用与 384 槽相同的执行环境重测：镜像内的 Bash、独立的 tmpfs 写入层，并保留模拟等待。',
    '384 槽相对重测的单实例，JDBC 高 0.43%，OpenRefine 高 5.97%。与 11 月 6 日沙箱同为 384 槽相比，',
    '裸机分别低 15.05% 和 5.42%。384 槽数据来自单次试跑，结果只作观察。'])
chart(181,'图 5    裸机 384 槽与同环境单实例接近，均低于 11 月 6 日的 384 槽沙箱',
      '鲲鹏 950  ·  单条轨迹的命令总耗时中位数 ± 样本标准差（秒）  ·  裸机均用镜像 Bash  ·  不含模拟等待','scale384')
G=[('sandbox384_20261106','11 月 6 日沙箱，384 槽','#D08A2E'),('native_single_image_bash','12 月 24 日裸机，单实例','#94BBD3'),('native384','12 月 24 日裸机，384 槽',teal)]
for v in range(0,29,7):
    x=250+10*v
    rule(x,212,x,336,gray,.45)
    label(x,348,str(v),8.3,muted,False,'center')
for i,r in enumerate(java):
    for k,(g,name,c) in enumerate(G):
        z=222+20*k+63*i
        if not k:label(36,z+3,r['case'].split()[0],9.8,ink,True)
        label(113,z+3,name,9.6)
        v,sd=float(r[g+'_median_s']),float(r[g+'_sd_s'])
        box(250,z-6,10*v,12,c)
        rule(250+10*(v-sd),z,250+10*(v+sd),z,ink,.85)
        for q in (v-sd,v+sd):rule(250+10*q,z-3,250+10*q,z+3,ink,.85)
        label(250+10*(v+sd)+6,z+3,f'{v:.2f}',9.6,ink,True)
    if not i:rule(36,275,560,275,gray,.45)
title='表 3    Java 任务与 11 月 6 日沙箱对照（中位数 ± 样本标准差，秒，裸机均用镜像 Bash）'
label(36,374,title,12,ink,True)
md.append('**'+title+'**')
cols=[('任务',''),('11 月 6 日沙箱','384 槽，14 条'),('12 月 24 日裸机','单实例，5 次'),('12 月 24 日裸机','384 槽，14 条'),('裸机 384 槽','相对裸机单实例'),('裸机 384 槽','相对沙箱 384 槽')]
rows=[[r['case'],*[f"{float(r[g+'_median_s']):.2f} ± {float(r[g+'_sd_s']):.2f}" for g,_,_ in G],*[f"{float(r[k]):+.2f}%" for k in ('native384_vs_native_single_pct','native384_vs_sandbox384_pct')]] for r in java]
table([a+(' ' if b and not a.endswith('槽') else '')+b for a,b in cols],rows)
box(36,383,524,31,light)
X=[43,205,295,385,472,553]
for j,(x,pair) in enumerate(zip(X,cols)):
    for i,t in enumerate(pair):
        if t:label(x,395+13*i,t,9.2,ink,True,'left' if not j else 'right')
for i,row in enumerate(rows):
    for j,(x,t) in enumerate(zip(X,row)):label(x,429+18*i,t,9.6,text,False,'left' if not j else 'right')
rule(36,454,560,454)
title='表 4    裸机命令耗时的组成，各部分分别取中位数（秒）'
label(36,478,title,12,ink,True)
md.append('**'+title+'**')
names={'total':'命令总耗时','Maven':'Maven 步骤','Java':'直接调用 Java','other':'其余短命令'}
H=['single_host_bash','single_image_bash','native384']
rows=[[r['case'].split()[0]+' '+names[r['component']],r['step_count'],*[f"{float(r[h+'_median_s']):.2f}" for h in H],f"{float(r['native384_vs_single_image_bash_pct']):+.2f}%"] for r in parts]
cols=[('组成',''),('步数',''),('历史口径','宿主机 Bash 单实例'),('镜像 Bash','单实例'),('镜像 Bash','384 槽'),('384 槽相对','镜像 Bash 单实例')]
table(['组成','步数','历史口径：宿主机 Bash 单实例','镜像 Bash 单实例','镜像 Bash 384 槽','384 槽相对镜像 Bash 单实例'],rows,fold=False)
box(36,487,524,31,light)
X=[43,205,318,390,462,553]
for j,(x,pair) in enumerate(zip(X,cols)):
    for i,t in enumerate(pair):
        if t:label(x,499+13*i,t,9.2,ink,True,'left' if not j else 'right')
for i,row in enumerate(rows):
    for j,(x,t) in enumerate(zip(X,row)):label(x,531+15.5*i,t,9.4,muted if j==2 else ink if not i%4 else text,not i%4 and j!=2,'left' if not j else 'right')
    if i==3:rule(36,582,560,582,gray,.45)
rule(36,646,560,646)
section(664,'宿主机 Bash 单实例是历史口径，不再用作 384 槽的基线',[
    '历史口径的裸机单实例使用宿主机 Bash，跳过等待，写入 XFS。384 槽比它低 16.83% 和 5.36%，其中混入了',
    '执行环境的差别，不能解释为增加并发使任务变快。环境统一后，单实例的短命令降至 0.32 秒和 0.26 秒。'])
section(724,'384 槽的样本不独立，差异不能推算为并发损耗',[
    '每项占 7 个槽位，各回放 2 条，来自同一轮。单实例固定用该任务首个槽位的 CPU，384 槽还用到其他 CPU。',
    '裸机两组都与参考一致。沙箱缺逐步记录和补丁，日期也不同，不宜与裸机单实例直接相比。'])
label(36,781,'数据索引    data/density384 中的 java_vs_nov06 为三组对照，java_breakdown 为裸机命令的组成。',8.6,muted)
md.append('数据索引见[三组对照](../data/density384/java_vs_nov06.csv)和[裸机命令组成](../data/density384/java_breakdown.csv)。')
pdf.showPage()
head(6,'同一镜像环境下，EPYC 9654 单实例耗时较短','同环境两机对比     /     Java 单实例与 384 槽',[
    '两台机器的裸机都改用镜像内的 Bash 和独立的 tmpfs 写入层重测。单实例的命令总耗时中位数，EPYC 9654',
    '比鲲鹏 950 低 8.43%（JDBC）和 10.30%（OpenRefine），差距主要在 Maven 编译。384 槽保留等待时',
    '分别低 6.14% 和 9.65%，关闭等待时只低约 2%，小于样本波动。384 槽只试跑 1 次，仅作观察。'])
chart(181,'图 6    单实例和保留等待的 384 槽中，EPYC 9654 的两项耗时较短',
      '裸机镜像 Bash  ·  命令总耗时中位数 ± 样本标准差（秒）  ·  不含模拟等待  ·  变化以鲲鹏 950 为基准','same_single')
KE=('kunpeng950','epyc9654')
def f2(r,suffix='median_s'):return [float(r[k+'_'+suffix]) for k in KE]
SG={(r['case'],r['component']):r for r in same}
sx=lambda v:190+148*v/80
for v in (0,20,40,60,80):
    rule(sx(v),230,sx(v),417,gray,.6)
    label(sx(v),225,str(v),8.3,muted,False,'center')
label(36,225,'命令总耗时',10.2,ink,True)
for col,(x,t) in enumerate(zip([350,430],['鲲鹏 950','EPYC 9654'])):
    key(x,218,col)
    label(x+14,225,t,9.5,ink,True)
label(560,225,'变化',9.5,ink,True,'right')
i=0
for c in JOBS:
    for name,r in (('单实例，5 次',SG[c,'total']),('384 槽保留等待',j384['keep_wait',c,'total']),('384 槽关闭等待',j384['no_wait',c,'total'])):
        z=246+31*i
        if not i%3:label(36,z+3,c.split()[0],9.5,ink,True)
        label(103,z+3,name,9.3)
        vals,sds=f2(r),f2(r,'sample_sd_s')
        for k,(v,sd) in enumerate(zip(vals,sds)):
            a=z-5+10*k
            box(190,a-3,sx(v)-190,6,['#94BBD3',teal][k])
            rule(sx(v-sd),a,sx(v+sd),a,ink,.85)
            for q in (v-sd,v+sd):rule(sx(q),a-3,sx(q),a+3,ink,.85)
            label(417+80*k,z+3,f'{v:.2f} ± {sd:.2f}',9.9,text,False,'right')
        change=(vals[1]/vals[0]-1)*100
        label(560,z+3,f'{change:+.2f}%',10,red if change>0 else teal,True,'right')
        rule(36,z+15,560,z+15,gray,.45 if i!=2 else 1)
        i+=1
md.append('**384 槽中两项 Java 任务的命令总耗时，中位数 ± 样本标准差（秒）**')
table(['场景','任务','每台样本','鲲鹏 950','EPYC 9654','变化'],[[n,c,j384[m,c,'total']['n']+' 条',*[f'{v:.2f} ± {d:.2f}' for v,d in zip(f2(j384[m,c,'total']),f2(j384[m,c,'total'],'sample_sd_s'))],f"{float(j384[m,c,'total']['epyc_vs_kunpeng_pct']):+.2f}%"] for m,n in (('keep_wait','保留等待'),('no_wait','关闭等待')) for c in JOBS])
title='表 5    镜像 Bash 裸机单实例的命令耗时，各部分分别取中位数（秒）'
label(36,447,title,12,ink,True)
md.append('**'+title+'**')
names={'total':'命令总耗时','maven':'Maven 步骤','java':'直接调用 Java','other':'其余短命令'}
rows=[[r['case'].split()[0]+' '+names[r['component']],r['step_count'],*[f'{v:.2f}' for v in f2(r)],f"{float(r['delta_s']):+.2f}",f"{float(r['epyc_vs_kunpeng_pct']):+.2f}%"] for r in same]
cols=['组成','步数','鲲鹏 950','EPYC 9654','差值','变化']
table(cols,rows,fold=False)
box(36,456,524,19,light)
for i,row in enumerate([cols]+rows):
    for j,(x,t) in enumerate(zip([43,268,352,430,493,553],row)):
        label(x,469+17*i,t,9.4,ink if i in (0,1,5) else text,i in (0,1,5),'left' if not j else 'right')
    if i==4:rule(36,474+17*i,560,474+17*i,gray,.45)
rule(36,612,560,612)
section(634,'两台机器的任务与工具一致，硬件和内核不同',[
    '两端使用相同的轨迹、JDK 版本、离线依赖和槽位表，每个实例 2 个逻辑 CPU、4 GiB 内存。单实例保留等待，',
    '各预热 1 次、正式 5 次，均与参考一致。处理器、内核版本和系统基础负载不同，差异不能只归因于架构。'])
section(700,'384 槽的样本来自单次试跑，不能当作正式性能结论',[
    '保留等待时每项 14 对，来自 7 个槽位各 2 条。关闭等待时每项 7 对。这些样本都与参考一致，但两台机器的',
    '整轮都未通过校验。关闭等待时全部槽位连续执行命令，两项耗时升至单实例的 3 至 5 倍，波动也更大。'])
label(36,767,'保留等待即按估算时长暂停，关闭等待即跳过，见第 1 页。命令耗时都不含等待，整轮耗时包含。各槽位并行，等待时间相互重叠。',8.6,muted)
md.append('保留等待即按估算时长暂停，关闭等待即跳过，见第 1 页。命令耗时都不含等待，整轮耗时包含。各槽位并行，等待时间相互重叠。')
label(36,781,'数据索引    data/aligned 中的 single 为单实例，java_384 为 384 槽。鲲鹏 950 测于 12 月 24 日，EPYC 9654 测于 12 月 25 日。',8.6,muted)
md.append('数据索引见[单实例](../data/aligned/single.csv)和[384 槽 Java 任务](../data/aligned/java_384.csv)。鲲鹏 950 测于 12 月 24 日，EPYC 9654 测于 12 月 25 日。')
pdf.showPage()
head(7,'保留等待时 EPYC 9654 均值较低，中位数接近','同环境两机对比     /     55 个项目的 384 槽混合回放',[
    '保留等待时，690 对可比轨迹的命令耗时，鲲鹏 950 平均 47.14 秒，EPYC 9654 平均 43.94 秒，低 6.78%，',
    '中位数则高 0.85%。关闭等待时，343 对的均值高 1.95%，整轮却早 45.10 秒结束。每条轨迹的耗时与整轮',
    '用时回答不同的问题。两种设置各跑 1 次，两台机器的整轮都未通过校验，结果只作观察。'])
chart(181,'图 7    两台机器的耗时分布接近，保留等待时长任务在 EPYC 9654 上较短',
      '384 槽  ·  裸机镜像 Bash  ·  横轴为单条轨迹的命令耗时之和（秒）  ·  纵轴为不超过该耗时的轨迹占比（%）','same_mixed')
for x,c,t in [(400,'#5E97BA','鲲鹏 950'),(482,teal,'EPYC 9654')]:
    pdf.setDash([4,2] if c!=teal else [])
    rule(x,222,x+18,222,c,1.6)
    pdf.setDash([])
    label(x+23,225,t,9.5,ink,True)
for x0,m,name,top,step in ((62,'keep_wait','保留等待，690 对',300,100),(332,'no_wait','关闭等待，343 对',400,100)):
    label(x0-26,225,name,10.2,ink,True)
    wx=lambda v:x0+v*222/top
    wy=lambda p:338-p*1.02
    for p in (0,50,100):
        rule(x0,wy(p),x0+222,wy(p),gray,.45)
        label(x0-6,wy(p)+3,str(p),8.3,muted,False,'right')
    for v in range(0,top+1,step):
        rule(wx(v),wy(100),wx(v),wy(0),gray,.45)
        label(wx(v),350,str(v),8.3,muted,False,'center')
    for k,c in zip(KE,('#5E97BA',teal)):
        pdf.setLineWidth(1.5)
        pdf.setStrokeColor(HexColor(c))
        pdf.setDash([4,2] if c!=teal else [])
        path=pdf.beginPath()
        for n,r in enumerate(r for r in mixcdf if r['mode']==m):
            (path.lineTo if n else path.moveTo)(wx(float(r[k+'_s'])),842-wy(float(r['percentile'])))
        pdf.drawPath(path)
        pdf.setDash([])
title='表 6    384 槽混合回放的两机对照（秒，变化以鲲鹏 950 为基准）'
label(36,384,title,12,ink,True)
md.append('**'+title+'**')
more=[]
for m,n in (('keep_wait','保留等待'),('no_wait','关闭等待')):
    for sel,k,t in (('paired','mean','每条轨迹均值'),('paired','p50','每条轨迹 P50（中位数）'),('paired','p90','每条轨迹 P90'),('paired','p99','每条轨迹 P99'),('paired_without_hipparchus','mean','每条轨迹均值，去掉 Hipparchus')):
        r=mix[m,sel,k]
        more.append(cells(n+'，'+t,r['pairs']+' 对',*[float(r[x+'_s']) for x in KE]))
    more.append(cells(n+'，整轮用时',mixround[m,KE[0]]['trajectories']+' 条',*[float(mixround[m,x]['wall_s']) for x in KE]))
cols=['指标','样本','鲲鹏 950','EPYC 9654','差值','变化']
table(cols,more,fold=False)
box(36,392,524,18,light)
for i,row in enumerate([cols]+more):
    b=i in (0,1,6,7,12)
    for j,(x,t) in enumerate(zip([43,300,372,442,499,553],row)):
        label(x,404+15.3*i,t,9.4,ink if b else text,b,'left' if not j else 'right')
    if i==6:rule(36,409+15.3*i,560,409+15.3*i,gray,.8)
rule(36,594,560,594)
section(614,'整轮用时由最慢的槽位决定，不代表整体快慢',[
    '保留等待时，两机最后结束的都是同一个 Sucrase 槽位，仅模拟等待就占 3,822.64 秒。关闭等待时都是同一个',
    'Hipparchus 槽位，其中一步 Maven 测试分别用时 247.44 秒和 186.80 秒。该步在两机上都返回 1，',
    '比较的是同一次失败尝试的用时。'])
section(694,'EPYC 9654 有 1 条轨迹超时，原因未确认',[
    '保留等待时，一条 Robot 轨迹的第 46 步超过 300 秒，未执行最后 2 步，全场执行 63,538 条命令。单独复核时',
    '该步用时 18.74 秒，未复现超时。原始异常保留，未用复核结果替换。主对照只用可比的轨迹对，已去掉执行异常',
    '和不可比样本，分类与条数见第 8 页。'])
label(36,767,'保留等待即按估算时长暂停，每槽 2 条轨迹。关闭即跳过，每槽 1 条。两档整轮用时不能相减。命令耗时都不含等待，见第 1 页。',8.6,muted)
md.append('保留等待即按估算时长暂停，每槽 2 条轨迹。关闭即跳过，每槽 1 条。两档整轮用时不能相减。命令耗时都不含等待，见第 1 页。')
label(36,781,'数据索引    data/aligned 中的 mixed_summary、mixed_quantiles、mixed_rounds 和 pair_classes。',8.6,muted)
md.append('数据索引见[分布对照](../data/aligned/mixed_summary.csv)、[百分位数](../data/aligned/mixed_quantiles.csv)、[整轮状态](../data/aligned/mixed_rounds.csv)和[样本取舍](../data/aligned/pair_classes.csv)。')
pdf.showPage()
head(8,'去掉的轨迹对中，执行异常与不可比各约一半','同环境两机对比     /     384 槽混合回放的样本取舍',[
    '两台机器上项目、槽位和轮次都相同的两条轨迹配成一对，每对只归入下面三类中的一类。',
    '保留等待时去掉 78 对，执行异常和不可比各 39 对。关闭等待时去掉 41 对，分别为 19 对和 22 对。',
    '去掉的比例约为 10% 和 11%，不是测试失败率。整轮用时仍包含全部记录，也包括这些异常。'])
CL=('execution_anomaly','not_comparable','comparable')
def npairs(m,k,project=None):return sum(int(r['pairs']) for r in classes if (r['mode'],r['class'])==(m,k) and project in (None,r['project']))
def grid(y,title,cols,rows,xs,left,step,bold=(),lines=()):
    label(36,y,title,12,ink,True)
    md.append('**'+title+'**')
    table(cols,rows,fold=False)
    box(36,y+9,524,18,light)
    for i,row in enumerate([cols]+rows):
        for j,(x,t) in enumerate(zip(xs,row)):
            label(x,y+21+step*i,t,9.4,ink if i==0 or i in bold else text,i==0 or i in bold,'left' if j<left else 'right')
        if i in lines:rule(36,y+26+step*i,560,y+26+step*i,gray,.8)
    rule(36,y+27+step*len(rows),560,y+27+step*len(rows))
rows=[]
for m,n in (('keep_wait','保留等待'),('no_wait','关闭等待')):
    a,b,c=(npairs(m,k) for k in CL)
    assert a+b+c==int(mixround[m,KE[0]]['trajectories']) and c==int(mix[m,'paired','mean']['pairs'])
    rows.append([n,f'{a+b+c} 对',str(a),str(b),str(c),f'{a+b}/{a+b+c}（{(a+b)/(a+b+c)*100:.2f}%）'])
grid(181,'表 7    两机 384 槽混合回放的轨迹对构成（对）',['设置','配对总数','执行异常','不可比样本','可比','去掉的对数与占比'],rows,[43,185,255,335,405,553],1,16)
section(263,'先看执行是否异常，再看两机是否可比',[
    '执行异常：任一台机器的结果与它自己的校准参考不一致，或触发已知的限时、断管。两台都异常也只记一对。',
    '不可比样本：两台机器都符合各自的参考，但依赖锁文件不同、Go 版本低于项目声明，或某步的管道状态跨机不同',
    '且不在事先核实的允许范围内。校准参考是混合回放前在该机器上单独回放每个项目得到的结果。',
    '命令返回非零或执行较慢，本身都不会被去掉。例如 Hipparchus 有一步 Maven 测试，两台机器都返回 1，用时',
    '相差约 61 秒，仍计入可比。执行异常也不等于项目测试失败，例如 Zerolog 是只读查询的管道状态与参考不同。'])
WHY=[('NATS #5783','至少一台触发原命令自带的 60 秒限时'),('Zerolog #663','EPYC 9654 只读查询的管道状态与参考不同'),('Svelte #302','至少一台的结果与参考不同'),('Lingui #807','其中一台的结果与参考不同'),('goFeed #259','至少一台触发已知断管'),('Robot #1225','EPYC 9654 有一步超过 300 秒，原因未确认'),('Happy DOM #824','EPYC 9654 的结果与参考不同')]
WHY2=[('Sucrase #800','原生包架构不同，依赖锁文件不一致'),('goFeed #259','Go 1.19.13 低于项目声明的 1.21'),('Happy DOM #824','管道状态跨机不同'),('ClickHouse SQL Parser #128','管道状态跨机不同'),('JHipster #9405','管道状态跨机不同'),('Zerolog #663','管道状态跨机不同'),('PrimeFaces #8980','管道状态跨机不同'),('tslint-to-eslint-config #712','管道状态跨机不同')]
rows=[]
for k,n,W in ((CL[0],'执行异常',WHY),(CL[1],'不可比样本',WHY2)):
    v=[[n,q,t,*[str(npairs(m,k,q)) for m in ('keep_wait','no_wait')]] for q,t in W]
    rows+=v+[[n,'小计','',*[str(npairs(m,k)) for m in ('keep_wait','no_wait')]]]
    for j in (3,4):assert sum(int(r[j]) for r in v)==int(rows[-1][j])
grid(383,'表 8    去掉的轨迹对，按项目列出（对）',['分类','项目','判定依据','保留等待','关闭等待'],rows,[43,110,262,500,553],3,14.3,(8,17),(8,))
section(674,'与原分类文件的对应关系',[
    'pair_selection 按原因计数，先看依赖和工具链，再看执行状态。保留等待：已知限时 14 与未匹配参考 25 合为执行',
    '异常，依赖 14、工具链 14 与其他跨机差异 11 合为不可比。关闭等待：工具链的 7 对 goFeed 中，有 4 对同时触发',
    '已知断管，优先归入执行异常，所以执行异常为 7 + 8 + 4 = 19 对，不可比为 7 + 3 + 12 = 22 对。'])
label(36,753,'本页分类只适用于两台机器的 384 槽对照，不适用于第 4 页与 11 月 6 日沙箱的对照。保留等待和关闭等待的含义见第 1 页。',8.6,muted)
md.append('本页分类只适用于两台机器的 384 槽对照，不适用于第 4 页与 11 月 6 日沙箱的对照。保留等待和关闭等待的含义见第 1 页。')
label(36,781,'数据索引    data/aligned 中的 pair_classes 为本页分类，pair_selection 为按原因计数的原分类。',8.6,muted)
md.append('数据索引见[本页分类](../data/aligned/pair_classes.csv)和[按原因计数的原分类](../data/aligned/pair_selection.csv)。')
pdf.showPage()
head(9,'历史压测中，6 倍超分时两项任务的长尾最突出','附录 1     /     鲲鹏 950 历史混合负载',[
    'OpenRefine 的命令耗时第 99 百分位（P99）从 1 倍的 40.05 秒升至 6 倍的 153.50 秒。',
    'JDBC 在三个倍率下都出现执行异常。每个倍率只压测 1 次，两项任务均未核对最终补丁。',
    '这些记录仅描述历史压测内的耗时分布，不能与正文的单沙箱离线回放直接比较。'])
chart(181,'图 8    6 倍超分时，OpenRefine 的 P99 达到中位数的 2.85 倍',
      '2026 年 12 月 23 日  ·  鲲鹏 950  ·  每沙箱 2 个虚拟 CPU、4 GiB  ·  各倍率 1 次  ·  JDBC 执行异常','historical')
def mark(x,y,kind):
    if kind==0:rule(x,y-6,x,y+6,blue,1.9)
    elif kind==1:
        pdf.setFillColor(HexColor(red))
        pdf.circle(x,842-y,2.7,stroke=0,fill=1)
    else:
        pdf.saveState()
        pdf.translate(x,842-y)
        pdf.rotate(45)
        pdf.setFillColor(HexColor(violet))
        pdf.rect(-2.4,-2.4,4.8,4.8,stroke=0,fill=1)
        pdf.restoreState()
label(36,225,'累计命令耗时（秒）',10,ink,True)
for i,(x,name) in enumerate([(291,'P50（中位数）'),(402,'P90'),(484,'P99')]):
    mark(x,222,i)
    label(x+10,225,name,9.5,ink,True)
for i in range(9):
    x=153+49*i
    label(x,248,str(i*20),9,muted,False,'center')
    rule(x,255,x,413)
hist_rows=[]
for i,r in enumerate(hist):
    task='JDBC' if r['case']=='mssql' else 'OpenRefine'
    ratio=r['ratio']+' 倍'
    vals=[float(s['command_s']) for s in raw if (s['case'],s['ratio'])==(r['case'],r['ratio'])]
    assert len(vals)==int(r['runs'])
    p=[float(r['command_s_'+k]) for k in ['median','p90','p99']]
    hist_rows.append([task,ratio,r['runs'],*[f'{v:.2f}' for v in p],f"{float(r['maven_s_median']):.2f}"])
    y=268+i*26+(3 if i>=3 else 0)
    if i%3==0:label(36,y+3,task,9.8,ink,True)
    label(113,y+3,ratio,9.6)
    a,_,b=quantiles(vals,n=4,method='inclusive')
    def pos(v):return 153+v*49/20
    rule(pos(min(vals)),y,pos(max(vals)),y,muted,.9)
    for bound in (min(vals),max(vals)):
        rule(pos(bound),y-3,pos(bound),y+3,muted,.8)
    box(pos(a),y-5,pos(b)-pos(a),10,'#A8CDE3')
    for j,v in enumerate(p):
        mark(pos(v),y+[0,-3,3][j],j)
    if i==2:rule(36,y+14,560,y+14)
note='耗时排除模拟等待。箱体为第 25 至 75 百分位，须线为最小值至最大值。小样本的 P99 接近最大值。'
label(36,431,note,9.2,muted)

title='表 9    单次压测内的轨迹数与耗时分位数（秒）'
label(36,459,title,12,ink,True)
cols=['任务','超分倍率','轨迹数','总耗时 P50','总耗时 P90','总耗时 P99','Maven 中位数']
md.append('**'+title+'**')
table(cols,hist_rows)
box(36,470,524,21,light)
for i,row in enumerate([cols]+hist_rows):
    for j,(x,t) in enumerate(zip([43,165,223,298,380,461,553],row)):
        label(x,484+20*i,t,9.6 if not i else 10,ink if not i or j==5 else text,
              not i or j==5,'left' if not j else 'right')
    if i in (3,6):rule(36,491+i*20,560,491+i*20)
section(642,'1 倍对应 384 个目标槽位，轨迹数是一次压测内的累计样本',[
    '每个槽位同时容纳 1 个沙箱。1、5、6 倍分别对应全部项目合计 384、1,920、2,304 个目标槽位。',
    '分片数和任务总量也随倍率增加，无法单独判断并发对耗时的影响。'])
section(710,'JDBC 的 168 条轨迹均异常，OpenRefine 的 192 条轨迹逐步退出码一致',[
    'JDBC 第 25、28、31 步返回 127，第 54 步验证失败，根因未确认。OpenRefine 各步退出码与',
    '单实例参考结果相同。两项任务都缺少管道中 Maven 进程的退出码及补丁摘要，无法确认结果等价。'])
source='数据索引    data/offline 与 data/historical 分别保存离线和历史记录。summary、runs、steps 对应汇总、逐次和逐步数据。'
label(36,781,source,8.6,muted)
md.append('数据索引见[离线回放](../data/offline/summary.csv)和[历史压测](../data/historical/summary.csv)。两个目录的 `summary.csv`、`runs.csv` 和 `steps.csv` 分别保存汇总、逐次和逐步数据。')
pdf.showPage()
head(10,'11 月依赖预置验证的 Maven 耗时，与离线配置量级接近','附录 2     /     鲲鹏 950 历史依赖预置验证',[
    '11 月 6 日预置依赖后，单沙箱的 Maven 命令合计耗时为 JDBC 7.86 秒、OpenRefine 22.70 秒，',
    '各测 1 次。12 月 24 日离线配置的 5 次中位数为 8.06 秒和 23.26 秒。两次测试的联网条件和',
    '样本数不同，只能比较量级，不能当作配置优化前后的对照。'])
chart(181,'图 9    预置依赖后的 Maven 耗时量级接近，混合压测耗时随超分倍率上升',
      '鲲鹏 950  ·  单位为秒  ·  上图为单沙箱，下图为 11 月 6 日混合压测，每档 1 次  ·  不含模拟等待','earlier')
label(36,225,'单沙箱 Maven 命令合计',10.2,ink,True)
for v in range(0,29,7):
    rule(169+6*v,230,169+6*v,292)
    label(169+6*v,225,str(v),8.3,muted,False,'center')
for x,c,t in [(350,'#94BBD3','11 月 6 日'),(455,teal,'12 月 24 日离线')]:
    box(x,218,10,6,c)
    label(x+14,225,t,9.5,ink,True)
compare_rows=[]
for i,task in enumerate(['JDBC','OpenRefine']):
    z=246+31*i
    first=float(earlier['20261106-preload',task,'']['maven_s_median'])
    value,sd=offline['鲲鹏 950',task,'maven','单沙箱']
    label(36,z+3,task,9.5,ink,True)
    box(169,z-8,6*first,6,'#94BBD3')
    box(169,z+2,6*value,6,teal)
    rule(169+6*(value-sd),z+5,169+6*(value+sd),z+5,ink,.85)
    for q in (value-sd,value+sd):rule(169+6*q,z+2,169+6*q,z+8,ink,.85)
    texts=[f'{first:.2f}（1 次）',f'{value:.2f} ± {sd:.2f}（5 次）']
    label(425,z+3,texts[0],9.9,text,False,'right')
    label(560,z+3,texts[1],9.9,text,False,'right')
    rule(36,z+15,560,z+15,gray,.45)
    compare_rows.append([task,'单沙箱',*texts])
table(['任务','环境','11 月 6 日预置依赖，允许联网（秒）','12 月 24 日离线配置（秒）'],compare_rows)
label(36,322,'混合压测命令总耗时中位数',10.2,ink,True)
def line_mark(x,y,task):
    c=blue if task=='JDBC' else red
    pdf.setFillColor(HexColor(c))
    if task=='JDBC':pdf.circle(x,842-y,3,stroke=0,fill=1)
    else:pdf.rect(x-2.8,842-y-2.8,5.6,5.6,stroke=0,fill=1)
for x,task in [(350,'JDBC'),(455,'OpenRefine')]:
    line_mark(x+5,319,task)
    label(x+14,322,task,9.5,ink,True)
for v in range(0,71,10):
    rule(70,482-2*v,560,482-2*v,gray,.45)
    if not v%20:label(62,485-2*v,str(v),8.3,muted,False,'right')
ratio_rows=[]
for task in ['OpenRefine','JDBC']:
    rs=[earlier['20261106-213327',task,str(k)] for k in range(1,7)]
    pts=[(105+82*i,482-2*float(r['command_s_median'])) for i,r in enumerate(rs)]
    pdf.setLineWidth(1.5)
    pdf.setStrokeColor(HexColor(blue if task=='JDBC' else red))
    pdf.setDash([5,3] if task=='JDBC' else [])
    for (a,b),(c,d) in zip(pts,pts[1:]):pdf.line(a,842-b,c,842-d)
    pdf.setDash([])
    for (x,y),r in zip(pts,rs):
        line_mark(x,y,task)
        label(x-5 if task=='OpenRefine' else x,y+15 if task=='JDBC' else y-8,f"{float(r['command_s_median']):.2f}",9.3,blue if task=='JDBC' else red,True,'center')
        ratio_rows.append([task,r['ratio']+' 倍',r['n'],*[f"{float(r['command_s_'+k]):.2f}" for k in ['median','p90','p99']]])
for i in range(6):
    label(105+82*i,498,f'{i+1} 倍',9.3,ink,True,'center')
    label(105+82*i,511,'各 '+earlier['20261106-213327','JDBC',str(i+1)]['n']+' 条',8.6,muted,False,'center')
md.append('**表 10    11 月 6 日混合压测的命令总耗时分位数（秒）**')
table(['任务','超分倍率','轨迹数','P50','P90','P99'],ratio_rows)
label(36,531,'误差线表示样本标准差。“各 n 条”为每项任务的轨迹数，并发和任务总量随倍率一起增加。',9.2,muted)
section(559,'两次 Maven 验证的条件不同，只能看量级',[
    '11 月 6 日下午的验证预置了依赖，但允许联网，也没有强制 Maven 离线。OpenRefine 的两条',
    '命令分别用时 18.70 秒和 4.00 秒。12 月 24 日的单沙箱断开外网，并启用 Maven 离线模式。'])
section(627,'混合压测缺少等价证据，不能与正文结果直接比较',[
    '11 月 6 日晚使用同一批模板压测。1 倍只有累计耗时，没有逐步记录。2 至 6 倍中，两项任务',
    '各 280 条轨迹在最后读取补丁时全部失败，JDBC 第 25、28、31 步还返回 127（命令未找到）。'])
section(695,'后续记录的耗时更高，原因未确认',[
    '11 月 7 日用预置依赖的模板重测 1 倍，中位数为 JDBC 17.11 秒、OpenRefine 26.99 秒，高于前一晚',
    '的 12.06 秒和 24.77 秒。12 月 14 日使用毕昇 JDK 的单沙箱回放，JDBC 两次为 16.63 秒和 18.52 秒，',
    'OpenRefine 一次为 26.14 秒。这两批记录同样未能读取补丁。'])
label(36,781,'数据索引    data/earlier 保存 11 月 6 日至 12 月 15 日的历史汇总与逐条记录，含未画入图中的批次。',8.6,muted)
md.append('数据索引见[历史汇总](../data/earlier/summary.csv)和[逐条记录](../data/earlier/runs.csv)，其中包含未画入图中的批次。')
pdf.showPage()
pdf.save()
BASE.with_suffix('.md').write_text('\n\n'.join(md)+'\n',encoding='utf-8')
for i,stem,end in [(1,'workload',404),(2,'hosts',540),(3,'offline',380),(4,'density384',396),(5,'scale384',354),(6,'same_single',422),(7,'same_mixed',362),(9,'historical',441),(10,'earlier',540)]:
    top=212 if i==1 else 160
    subprocess.run(['pdftoppm','-f',str(i),'-l',str(i),'-singlefile','-png','-r','216',
                    '-x','72','-y',str(top*3),'-W','1644','-H',str((end-top)*3),
                    str(BASE.with_suffix('.pdf')),str(FIG/stem)],check=True)
