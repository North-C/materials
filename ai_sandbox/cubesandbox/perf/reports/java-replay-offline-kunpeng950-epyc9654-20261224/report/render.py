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
hist, raw = load('historical/summary.csv'), load('historical/runs.csv')
earlier = {(r['source'],r['case'],r['ratio']):r for r in load('earlier/summary.csv')}
mixed = {(r['case'],r['source'],r['metric']):r for r in load('density384/summary.csv')}
rounds = {r['source']:r for r in load('density384/rounds.csv')}
paired = load('density384/paired_commands.csv')[0]
scale = {(r['case'],r['environment'],r['metric']):r for r in load('density384/single_vs_384.csv')}
breakdown = load('density384/native_breakdown.csv')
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
    label(560,35,'2026 年 12 月 24 日   /   终稿   /   性能工程与平台开发团队',9,muted,False,'right')
    rule(36,46,560,46,teal,1.2)
    label(36,83,title,21,ink,True)
    for i,t in enumerate(summary):label(36,111+i*18,t,11,text)
    md.extend([['# Java 离线回放：负载、鲲鹏 950 与 EPYC 9654 耗时\n\n## 负载介绍　','---\n\n## ','---\n\n## ','---\n\n## 补充观察　','---\n\n## 补充观察　','---\n\n## 附录 1　','---\n\n## 附录 2　'][page-1]+title,
        tag+'　|　2026 年 12 月 24 日　|　终稿　|　面向性能工程与平台开发团队',''.join(summary)])
    rule(36,792,560,792)
    label(36,811,'Java 命令回放     /     '+('负载介绍' if page==1 else '镜像级离线配置' if page<=3 else '384 槽单次试跑' if page==4 else '单实例与 384 槽对照' if page==5 else '历史混合负载' if page==6 else '历史依赖预置验证'),9,muted)
    label(560,811,f'0{page}    /    07',10,teal,True,'right')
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
    'JDBC 有 56 条命令，OpenRefine 有 49 条。其中 Maven 只有 1 条和 2 条，却占裸机耗时的 63% 和 89%。',
    '回放时不调用模型，只按原顺序逐条执行命令。耗时对比的结论从第 2 页开始。'])
chart(181,'图 1    命令以检索和阅读源码为主，时间主要花在 Maven 编译',
      '耗时取鲲鹏 950 裸机单实例 5 次正式回放的中位数  ·  不含模拟等待  ·  各部分分别取中位数','workload')
JOBS=['JDBC #1838','OpenRefine #6161']
MV,JV='Maven 编译','直接调用 Java'
PH=['清理旧构建产物','检索与阅读源码','修改源码与写临时文件',MV,JV,'运行自查脚本','查看差异与导出补丁']
for x,c,t in [(300,teal,'Maven'),(365,'#D08A2E','直接调用 Java'),(465,'#94BBD3','其余命令')]:
    box(x,218,10,6,c)
    label(x+14,225,t,9.5,ink,True)
label(36,225,'各类命令的占比',10.2,ink,True)
for i,(c,k,name) in enumerate((c,k,name) for c in JOBS for k,name in ((0,'命令数'),(1,'耗时'))):
    z=246+26*i+(6 if i>1 else 0)
    if k==0:label(36,z+3,c.split()[0],9.5,ink,True)
    label(103,z+3,name,9.6)
    vals=[work[c,MV][k],work[c,JV][k],sum(work[c,p][k] for p in PH if p not in (MV,JV))]
    if k:vals[2]=next(float(r['single_sum_median_s']) for r in breakdown if (r['case'],r['component'])==(c,'other'))
    x=143
    for v,col in zip(vals,[teal,'#D08A2E','#94BBD3']):
        w=417*v/sum(vals)
        box(x,z-8,w,16,col)
        t=f'{v} 条' if k==0 else f'{v:.2f} 秒'
        if w>38:label(x+w/2,z+3,t,9.3,'#FFFFFF' if col==teal else ink,True,'center')
        x+=w
    if i==1:rule(36,z+16,560,z+16,gray,.45)
label(36,360,'耗时较短或条数较少的部分未标数值，见表 1。',9.2,muted)
title='表 1    两条轨迹的命令构成'
label(36,386,title,12,ink,True)
md.append('**'+title+'**')
tools=['rm、find','find、grep、sed、cat','cat、cp、python3','mvn compile','javac、java','bash','git diff、diff、cat']
rows=[[p,t,*[v for c in JOBS for v in (str(work[c,p][0]),f'{work[c,p][1]:.2f}')]] for p,t in zip([*PH,'合计'],[*tools,'—'])]
cols=['内容','主要工具','JDBC 命令数','耗时（秒）','OpenRefine 命令数','耗时（秒）']
table(cols,rows,fold=False)
box(36,395,524,19,light)
for i,row in enumerate([cols]+rows):
    for j,(x,t) in enumerate(zip([43,165,335,398,494,553],row)):
        label(x,408+17.5*i,t,9.4,ink if i in (0,8) else text,i in (0,8),'left' if j<2 else 'right')
rule(36,536,560,536,gray,.45)
rule(36,554,560,554)
section(577,'JDBC #1838：更正拼错的方法名，保留旧方法',[
    '微软的 SQL Server JDBC 驱动把两个登录配置方法名中的 JAAS 误写成 JASS。轨迹新增拼写正确的方法，',
    '旧方法标为弃用并转调新方法，共改 2 个文件。随后执行 mvn clean compile，并用 javac 单独编译这两个文件。'])
section(638,'OpenRefine #6161：删除工程时同步减少标签计数',[
    '数据清洗工具 OpenRefine 统计每个标签被多少个工程使用。轨迹补上增减计数的方法，把标签表改为只读返回，',
    '并新增 1 个测试辅助方法，共改 2 个文件。随后在根目录和 main 模块各执行一次 mvn compile，',
    '再编译运行一个独立小程序，检查计数逻辑。'])
section(715,'负载只覆盖编译，不运行项目自带的测试',[
    'Maven 命令都带 -DskipTests，也不连接数据库。参考结果中，JDBC 有 7 条、OpenRefine 有 2 条命令返回非零，',
    '例如搜索没有匹配项。这是轨迹原有的行为，不代表回放失败。'])
label(36,781,'数据索引    data/workload/steps.csv 逐条列出 105 条命令的类别、内容、退出码和耗时。',8.6,muted)
md.append('数据索引见[逐条命令](../data/workload/steps.csv)和[分类汇总](../data/workload/summary.csv)。完整命令见 [java-replay-bench 的轨迹文件](https://github.com/North-C/java-replay-bench/tree/main/traces)。')
pdf.showPage()
head(2,'EPYC 9654 耗时较短，单沙箱下两机差距缩小','Java 离线回放     /     两台整机对比',[
    '同一任务、同一运行环境下，EPYC 9654 的命令总耗时中位数均低于鲲鹏 950。',
    'JDBC 在裸机上的差距为 1.26 秒，单沙箱下缩至 0.38 秒。OpenRefine 的差距从 3.49 秒缩至 ',
    '2.61 秒。两台机器在单沙箱下的 Maven 构建耗时差距也更小。'])
chart(181,'图 2    相比鲲鹏 950，EPYC 9654 的命令总耗时中位数低 3.39% 至 14.10%',
      '镜像离线配置  ·  Maven 3.9.16  ·  每组 5 次  ·  中位数 ± 样本标准差（秒）  ·  变化以鲲鹏 950 为基准','hosts')
comparison(True)
section(559,'测试环境与计时范围',[
    '鲲鹏 950 7592C 和 AMD EPYC 9654 均为双路，每路 96 核，启用同步多线程。',
    '宿主系统为 openEuler 24.03 LTS SP3。裸机绑定逻辑 CPU 32 和 34。单沙箱由平台 CubeSandbox ',
    '调度 2 个虚拟 CPU。两端内存上限均为 4 GiB，用毕昇 JDK 21 构建。',
    '镜像预置依赖，在 settings.xml 中启用离线模式。裸机读取同一配置。两端均禁外网，保留宿主页缓存。',
    'SQL Server JDBC 驱动任务有 56 步，数据清洗工具 OpenRefine 任务有 49 步。每组预热 1 次。',
    '按原命令串行回放，累加各步执行时间。总耗时排除模拟等待、环境准备和沙箱创建、销毁。'])
section(698,'两台整机的实测差异不能单独归因于处理器架构',[
    '两机的内存拓扑、宿主内核与文件系统也不同。本结果仅适用于两台测试机和这两项任务，',
    '无法据此给处理器架构排名。单沙箱下，JDBC 在鲲鹏 950 上的总耗时为 10.89 至 11.26 秒，',
    '在 EPYC 9654 上为 10.52 至 11.17 秒。两组样本范围重叠，不能断言每次回放都有同样的差距。'])
pdf.showPage()
head(3,'单沙箱的 Maven 步骤更慢，总耗时有增有减','Java 离线回放     /     同机裸机与单沙箱对比',[
    '与同机裸机相比，单沙箱执行 Maven 构建命令多用 0.27 至 2.00 秒，其余命令少用 1.23 至 1.51 秒。',
    '鲲鹏 950 上，JDBC 总耗时中位数从 12.32 秒降至 11.09 秒。EPYC 9654 上，OpenRefine ',
    '从 21.27 秒升至 22.00 秒。评估回放速度时，应同时看总耗时和构建耗时。'])
chart(181,'图 3    四组 Maven 耗时均增加，只有 EPYC 9654 的 OpenRefine 总耗时增加',
      '镜像离线配置  ·  Maven 3.9.16  ·  每组 5 次  ·  中位数 ± 样本标准差（秒）  ·  变化相对同机裸机','offline')
comparison(False)
section(559,'其余命令的耗时缩短，抵消了部分构建时间差',[
    '以 EPYC 9654 上的 OpenRefine 为例，单沙箱的 Maven 命令从 18.64 秒增至 20.64 秒，',
    '其余命令从 2.63 秒降至 1.40 秒，整条任务的耗时只增加 0.74 秒。分项分别取中位数，',
    '相加可能与总耗时的中位数不同。'])
section(643,'40 次正式回放均通过等价校验',[
    '两台机器各测两项任务，每项任务在裸机和单沙箱中分别测 5 次。所有回放的逐步退出码和最终',
    '补丁摘要均匹配各自的参考结果。单独检查管道中的 Maven 进程，60 次执行全部成功。'])
section(711,'同机耗时差不能直接视为虚拟化开销',[
    '两端的用户、文件系统和调度方式不同。裸机从启动 Shell 开始计时，沙箱从发出命令请求开始计时。',
    '鲲鹏 950 的 OpenRefine 单沙箱耗时为 24.40 至 26.81 秒，与裸机的 24.50 至 24.91 秒重叠。',
    '仅凭中位数低 0.59%，无法认定单沙箱更快。'])
pdf.showPage()
head(4,'384 槽单次试跑中，两项任务的裸机耗时较短','补充观察     /     鲲鹏 950 混合回放',[
    '55 个项目的轨迹混合回放。JDBC 的命令总耗时中位数，沙箱为 12.06 秒，裸机为 10.25 秒。',
    'OpenRefine 分别为 24.77 秒和 23.43 秒。沙箱整轮多用 227.95 秒，最慢的两个槽位各有 1 条超时。',
    '两组相隔 48 天，各跑 1 次，裸机整轮也未通过校验。结果只作观察，不能证明裸机稳定更快。'])
chart(181,'图 4    两项任务的裸机命令耗时较短，整轮差距受沙箱超时影响',
      '鲲鹏 950  ·  384 槽 × 2 条  ·  保留模拟等待  ·  各 1 次  ·  单位为秒  ·  变化以沙箱为基准','density384')
OLD,NEW='sandbox-20261106','native-20261224'
def pair_rows(y,title,maximum,rows,legend=('11 月沙箱','12 月裸机')):
    label(36,y,title,10.2,ink,True)
    for v in range(0,maximum+1,maximum//4):
        x=169+168*v/maximum
        rule(x,y+5,x,y+7+31*len(rows))
        label(x,y,str(v),8.3,muted,False,'center')
    for col,(x,t) in enumerate(zip([350,430],legend)):
        key(x,y-7,col)
        label(x+14,y,t,9.5,ink,True)
    label(560,y,'变化',9.5,ink,True,'right')
    for i,(name,sub,vals,sds) in enumerate(rows):
        z=y+21+31*i
        label(36,z+(3 if not sub else -2),name,9.5,ink,True)
        if sub:label(36,z+10,sub,8.6,muted)
        for k,v in enumerate(vals):
            a=z-5+10*k
            box(169,a-3,168*v/maximum,6,['#94BBD3',teal][k])
            if sds:
                lo,hi=[169+168*(v+q*sds[k])/maximum for q in (-1,1)]
                rule(lo,a,hi,a,ink,.85)
                for p in (lo,hi):rule(p,a-3,p,a+3,ink,.85)
            label(417+80*k,z+3,f'{v:.2f} ± {sds[k]:.2f}' if sds else f'{v:,.2f}',9.9,text,False,'right')
        change=(vals[1]/vals[0]-1)*100
        label(560,z+3,f'{change:+.2f}%',10,red if change>0 else teal,True,'right')
        rule(36,z+15,560,z+15,gray,.45)
def pick(case,metric,field='median_s'):return [float(mixed[case,s,metric][field]) for s in (OLD,NEW)]
JD,OR,OR2='JDBC #1838','OpenRefine #6161','OpenRefine #7176'
pair_rows(225,'命令总耗时中位数',28,[(c.split()[0],'',pick(c,'command_s'),pick(c,'command_s','sample_sd_s')) for c in (JD,OR)])
pair_rows(311,'整轮与最长槽位',4800,[
    ('整轮耗时','含等待与调度',[float(rounds[s]['wall_s']) for s in (OLD,NEW)],None),
    ('最长槽位回放时间','去掉 2 个含超时的槽位',[float(rounds[s]['longest_slot_replay_excl_2_timeout_slots_s']) for s in (OLD,NEW)],None)])
label(36,392,'上图不含模拟等待，每项 14 条，误差线表示样本标准差。去掉的槽位编号在两组中相同。',9.2,muted)
title='表 2    384 槽回放的其余指标（秒）'
label(36,420,title,12,ink,True)
md.append('**'+title+'**')
def cells(name,n,a,b):return [name,n,f'{a:,.2f}',f'{b:,.2f}',f'{b-a:+,.2f}',f'{(b/a-1)*100:+.2f}%']
more=[cells('JDBC 回放时间中位数，含等待','14 对',*pick(JD,'replay_s')),
      cells('OpenRefine 回放时间中位数，含等待','14 对',*pick(OR,'replay_s')),
      *[[c.split()[0]+' Maven 步骤中位数','14 条','无逐步记录',f"{float(mixed[c,NEW,'maven_s']['median_s']):.2f}",'—','—'] for c in (JD,OR)],
      cells('OpenRefine #7176 命令总耗时中位数','14 对',*pick(OR2,'command_s')),
      cells('全部项目命令累计，剔除异常',paired['pairs']+' 对',float(paired['sandbox_command_s']),float(paired['native_command_s']))]
cols=['指标','样本','11 月沙箱','12 月裸机','差值','变化']
table(cols,more)
box(36,429,524,19,light)
for i,row in enumerate([cols]+more):
    for j,(x,t) in enumerate(zip([43,268,352,430,493,553],row)):
        label(x,442+18*i,t,9.4,ink if not i else text,not i,'left' if not j else 'right')
rule(36,556,560,556)
section(580,'两组的槽位与轨迹对应一致，运行条件不同',[
    '每个槽位依次回放 2 条轨迹，每组共 768 条、63,540 步。裸机每槽使用 2 个逻辑 CPU 和 4 GiB 内存，',
    '写入内存文件系统 tmpfs。正文的单实例裸机写入 XFS，运行方式也不同，对照见下一页。',
    'OpenRefine #7176 是另一项 33 步任务，不含 Maven，不并入正文使用的 #6161。'])
section(656,'裸机有 21 条轨迹未通过校验，沙箱有 2 条超时',[
    '裸机的 JDBC 和 OpenRefine 轨迹均与参考一致。NATS 有 11 条触发原命令自带的 60 秒限时，另有 10 条',
    '与参考不同（Lingui 4 条，NATS 与 Svelte 各 3 条）。沙箱的 2 条超时均来自 Sucrase。'])
section(716,'整轮差额不能视为沙箱开销',[
    '整轮耗时取决于最慢的槽位。两组都去掉含超时的 2 个槽位后，裸机的最长槽位反而多用 98.07 秒。',
    '裸机最慢的槽位回放 Sucrase，它在两组中的执行工作量不同。沙箱没有逐步记录，无法核对退出码和补丁。'])
label(36,781,'数据索引    data/density384 保存两组的分组统计、整轮耗时和剔除异常后的命令累计。',8.6,muted)
md.append('数据索引见[分组统计](../data/density384/summary.csv)、[整轮耗时](../data/density384/rounds.csv)和[命令累计](../data/density384/paired_commands.csv)。')
pdf.showPage()
head(5,'裸机 384 槽的两项命令耗时低于单实例','补充观察     /     鲲鹏 950 单实例与 384 槽对照',[
    '裸机从单实例到 384 槽，JDBC 的命令总耗时中位数从 12.32 秒降至 10.25 秒，OpenRefine 从 24.76 秒',
    '降至 23.43 秒，减少的时间主要在短命令。两组的 shell、写入层和等待方式不同，不能说明增加并发会加快',
    'Java 任务。沙箱的 384 槽数据来自 11 月 6 日，JDBC 高 8.74%，OpenRefine 高 0.66%，只作背景。'])
chart(181,'图 5    384 槽相对单实例，裸机两项任务耗时较短，沙箱 JDBC 较长',
      '鲲鹏 950  ·  不含模拟等待  ·  中位数 ± 样本标准差（秒）  ·  变化以同一环境的单实例为基准','scale384')
def scale_rows(env):
    out=[]
    for c in (JD,OR):
        r=scale[c,env,'command_s']
        out.append((c.split()[0],'',[float(r[k+'_median_s']) for k in ('single','mixed')],[float(r[k+'_sd_s']) for k in ('single','mixed')]))
    return out
pair_rows(225,'裸机，均为 12 月 24 日',28,scale_rows('native'),('单实例','384 槽'))
pair_rows(311,'沙箱，跨日期',28,scale_rows('sandbox'),('单实例','384 槽'))
label(36,392,'单实例每项 5 次正式测量。384 槽每项 14 条，来自一次混合回放。沙箱单实例为 12 月 24 日，384 槽为 11 月 6 日。',9.2,muted)
title='表 3    裸机命令耗时的组成，各部分分别取中位数（秒）'
label(36,420,title,12,ink,True)
md.append('**'+title+'**')
names={'Maven':'Maven 步骤','Java':'直接调用 Java','other':'其余短命令'}
rows=[]
for r in breakdown:
    a,b=float(r['single_sum_median_s']),float(r['mixed_sum_median_s'])
    rows.append([r['case'].split()[0]+' '+names[r['component']],r['step_count'],f'{a:.2f}',f'{b:.2f}',f'{b-a:+.2f}',f'{(b/a-1)*100:+.2f}%'])
cols=['组成','步数','单实例','384 槽','差值','变化']
table(cols,rows)
box(36,429,524,19,light)
for i,row in enumerate([cols]+rows):
    for j,(x,t) in enumerate(zip([43,268,352,430,493,553],row)):
        label(x,442+18*i,t,9.4,ink if not i else text,not i,'left' if not j else 'right')
    if i in (3,6):rule(36,448+18*i,560,448+18*i)
section(580,'裸机减少的时间主要在短命令，Maven 变化较小',[
    '其余短命令包括检索、查看和编辑。每步耗时的中位数，JDBC 从 35.1 毫秒降至 6.4 毫秒，OpenRefine 从',
    '34.5 毫秒降至 5.5 毫秒。这可能与 shell 启动方式和写入层有关，未单独验证。'])
section(642,'两组裸机的执行方式不同，不能据此推断并发的作用',[
    '单实例跳过模拟等待，使用宿主机 shell 和复制的工作目录。384 槽保留等待，使用镜像内的工具和独立的',
    'tmpfs 写入层，与其他项目混合运行。每项任务只占 7 个槽位，整轮只跑 1 次，且未通过校验。'])
section(704,'裸机两组的回放结果一致，沙箱无法同样核对',[
    '裸机两组使用相同的源轨迹，逐步退出码和提交补丁摘要一致。11 月 6 日沙箱没有逐步记录和补丁摘要，',
    '日期与配置也不同，差异不能归因于并发。'])
label(36,781,'数据索引    data/density384 中的 single_vs_384 为单实例对照，native_breakdown 为裸机命令的组成。',8.6,muted)
md.append('数据索引见[单实例对照](../data/density384/single_vs_384.csv)和[裸机命令组成](../data/density384/native_breakdown.csv)。')
pdf.showPage()
head(6,'历史压测中，6 倍超分时两项任务的长尾最突出','附录 1     /     鲲鹏 950 历史混合负载',[
    'OpenRefine 的命令耗时第 99 百分位（P99）从 1 倍的 40.05 秒升至 6 倍的 153.50 秒。',
    'JDBC 在三个倍率下都出现执行异常。每个倍率只压测 1 次，两项任务均未核对最终补丁。',
    '这些记录仅描述历史压测内的耗时分布，不能与正文的单沙箱离线回放直接比较。'])
chart(181,'图 6    6 倍超分时，OpenRefine 的 P99 达到中位数的 2.85 倍',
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

title='表 4    单次压测内的轨迹数与耗时分位数（秒）'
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
head(7,'11 月依赖预置验证的 Maven 耗时，与离线配置量级接近','附录 2     /     鲲鹏 950 历史依赖预置验证',[
    '11 月 6 日预置依赖后，单沙箱的 Maven 命令合计耗时为 JDBC 7.86 秒、OpenRefine 22.70 秒，',
    '各测 1 次。12 月 24 日离线配置的 5 次中位数为 8.06 秒和 23.26 秒。两次测试的联网条件和',
    '样本数不同，只能比较量级，不能当作配置优化前后的对照。'])
chart(181,'图 7    预置依赖后的 Maven 耗时量级接近，混合压测耗时随超分倍率上升',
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
md.append('**表 5    11 月 6 日混合压测的命令总耗时分位数（秒）**')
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
for i,stem,end in [(1,'workload',366),(2,'hosts',540),(3,'offline',540),(4,'density384',398),(5,'scale384',398),(6,'historical',441),(7,'earlier',540)]:
    subprocess.run(['pdftoppm','-f',str(i),'-l',str(i),'-singlefile','-png','-r','216',
                    '-x','72','-y','480','-W','1644','-H',str((end-160)*3),
                    str(BASE.with_suffix('.pdf')),str(FIG/stem)],check=True)
