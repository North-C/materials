"""Rebuild the brief with Python 3, ReportLab, Poppler and macOS STHeiti fonts."""
import csv
import re
import subprocess
from pathlib import Path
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
same = load('aligned/single.csv')
same_setting = load('aligned/same_setting.csv')
work = {(r['case'],r['phase']):(int(r['commands']),float(r['kunpeng950_native_median_s'])) for r in load('workload/summary.csv')}

ink, text, muted, gray, light = '#102D42','#233F52','#445F72','#C9D8E1','#EEF4F7'
blue, teal, red, violet = '#006BA8','#006D63','#B04311','#634596'
pdf = canvas.Canvas(str(BASE.with_suffix('.pdf')), pagesize=(596,842))
pdf.setTitle('Java 离线回放 | 鲲鹏 950 裸机与单沙箱实测，附 EPYC 9654 裸机对照')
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
    label(560,35,'2026 年 12 月 26 日更新   /   终稿   /   性能工程与平台开发团队',9,muted,False,'right')
    rule(36,46,560,46,teal,1.2)
    label(36,83,title,21,ink,True)
    for i,t in enumerate(summary):label(36,111+i*18,t,11,text)
    md.extend([['# Java 离线回放：鲲鹏 950 裸机与单沙箱耗时\n\n## 负载介绍　','---\n\n## ','---\n\n## '][page-1]+title,
        tag+'　|　2026 年 12 月 26 日更新　|　终稿　|　面向性能工程与平台开发团队',''.join(summary)])
    rule(36,792,560,792)
    label(36,811,'Java 命令回放     /     '+['负载介绍','同机裸机与单沙箱','两机裸机'][page-1],9,muted)
    label(560,811,f'{page:02d}    /    03',10,teal,True,'right')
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
def axis(x,y,w,maxval,h=124):
    for v in range(0,maxval+1,maxval//4):
        xx=x+w*v/maxval
        rule(xx,y,xx,y+h)
        label(xx,y-5,str(v),8.3,muted,False,'center')
def fmt(v,sd):return f'{v:.2f} ± {sd:.2f}' if sd>=.005 else f'{v:.3f} ± {sd:.3f}'
def bars(rows_in,names,keys,pct):
    axis(169,230,168,28,172)
    for col,x in enumerate([350,430]):
        key(x,218,col)
        label(x+14,225,names[col],9.5,ink,True)
    label(560,225,'变化',9.5,ink,True,'right')
    rows=[]
    for i,(r,t) in enumerate(rows_in):
        z=245+20*i+(5 if i>3 else 0)
        task=r['case'].split()[0]
        label(36,z+3,task+' '+t if i%4==0 else '    '+t,9.6,ink,i%4==0)
        vals=[(float(r[k+'_median_s']),float(r[k+'_sample_sd_s'])) for k in keys]
        for k,(v,sd) in enumerate(vals):
            y=z-3.5+7*k
            box(169,y-3,6*v,6,['#94BBD3',teal][k])
            rule(169+6*(v-sd),y,169+6*(v+sd),y,ink,.85)
            for q in (v-sd,v+sd):rule(169+6*q,y-2.5,169+6*q,y+2.5,ink,.85)
            label(417+80*k,z+3,fmt(v,sd),9.9,text,False,'right')
        change=float(r[pct])
        label(560,z+3,f'{change:+.2f}%',10,red if change>0 else teal,True,'right')
        if i%4==3:rule(36,z+12,560,z+12,gray,.45)
        rows.append([task,t,*[fmt(v,sd) for v,sd in vals],f'{change:+.2f}%'])
    table(['任务','指标',names[0]+'（秒）',names[1]+'（秒）','相对变化'],rows)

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
head(2,'鲲鹏 950 不绑核：单沙箱慢 15.84% 和 10.58%','Java 离线回放     /     同机裸机与单沙箱对比',[
    '12 月 25 日在鲲鹏 950 上按同一设置测量，不绑核，每实例限 2 CPU、4 GiB，各预热 1 次、正式 6 次。',
    'JDBC 的命令总耗时中位数为裸机 9.35 秒、单沙箱 10.83 秒，单沙箱慢 15.84%。',
    'OpenRefine 为裸机 21.11 秒、单沙箱 23.34 秒，单沙箱慢 10.58%。差值不等于虚拟化开销。'])
chart(181,'图 2    同一设置下，两项任务的单沙箱都较慢，差距主要在 Maven',
      '鲲鹏 950  ·  不绑核，2 CPU / 4 GiB  ·  每组 6 次  ·  中位数 ± 样本标准差（秒）  ·  变化相对裸机  ·  不含模拟等待','offline')
bars(zip(same_setting,[t for n in (55,47) for t in ('命令总耗时','其中的 Maven 步骤',f'其余 {n} 条命令','外部端到端耗时')]),['裸机','单沙箱'],['native','sandbox'],'sandbox_vs_native_pct')
label(36,418,'每项任务的前三行由同一计时器在各自环境内测得。外部端到端从宿主机发出首条命令计到收完末条输出。各项分别取中位数。',9,muted)
section(442,'两组统一了 CPU 配额、内存、写入位置、等待、用户和计时方式',[
    '两组都不绑定 CPU 或内存节点，每 100 毫秒最多使用 200 毫秒 CPU 时间，即 2 CPU。内存上限均为 4 GiB。',
    '镜像、登录 Bash、JDK、离线依赖和普通用户相同，跳过模拟等待，项目和产物写入 tmpfs。',
    '两项任务、两种环境共 28 次回放、1,470 步，退出码、管道状态和补丁全部与参考一致。'])
section(520,'6 轮都是单沙箱较慢，但不能直接视为虚拟化开销',[
    '每轮相差，JDBC 为 1.08 至 1.66 秒，OpenRefine 为 1.38 至 2.78 秒。结果只适用于这台机器和这两项任务。',
    '配额相同，但单沙箱只有 2 个虚拟 CPU，裸机可把配额分给更多线程同时使用。两组的内核和命令下发路径也不同。'])
section(583,'睿频开关、预取器和 RCU 状态没有记录',[
    '测试当时只记录了 CPU 调速策略、频率采样和内核版本，没有记录睿频开关、硬件预取器和 RCU 的设置。',
    'RCU 是 Linux 内核的一种同步机制。这几项在测试期间是否一致无法核对，也无法排除它们对耗时的影响。'])
section(646,'本页数据不与第 1、3 页混合计算',[
    '第 1、3 页的鲲鹏 950 裸机为 10.20 秒和 22.11 秒，绑核并保留等待。两批的 CPU 放置、等待和计时方式不同，',
    '耗时之差不能归因于其中一项。更早的 12.32 秒和“单沙箱低 9.96%”使用宿主机 Bash，登录脚本拖慢了每条命令，',
    '空命令需 34.26 毫秒，镜像 Bash 只需 2.14 毫秒，因此不再使用。'])
label(36,781,'数据索引    data/aligned/same_setting.csv。变化率以未舍入的中位数计算。',8.6,muted)
md.append('数据索引见[同一设置对照](../data/aligned/same_setting.csv)。变化率以未舍入的中位数计算。')
pdf.showPage()
head(3,'裸机单实例：EPYC 9654 耗时低 8.43% 和 10.30%','Java 离线回放     /     两台整机的裸机对照',[
    '两台机器都在裸机上回放。JDBC 的命令总耗时中位数，鲲鹏 950 为 10.20 秒，EPYC 9654 为 9.34 秒。',
    'OpenRefine 分别为 22.11 秒和 19.83 秒。差距主要在 Maven 编译。',
    '结果只适用于这两台测试机和两项任务，不能归因于处理器架构。'])
chart(181,'图 3    裸机单实例中，EPYC 9654 的两项任务耗时较短',
      '绑定 2 个逻辑 CPU，4 GiB  ·  每组 5 次  ·  中位数 ± 样本标准差（秒）  ·  变化以鲲鹏 950 为基准  ·  不含模拟等待','hosts')
bars(zip(same,[t for n in (50,45) for t in ('命令总耗时','其中的 Maven 步骤','直接调用 Java',f'其余 {n} 条短命令')]),['鲲鹏 950','EPYC 9654'],['kunpeng950','epyc9654'],'epyc_vs_kunpeng_pct')
label(36,418,'短命令指 Maven 和直接调用 Java 以外的命令，如检索、查看和编辑。各项分别取中位数。',9,muted)
section(442,'测试环境与计时范围',[
    '鲲鹏 950 7592C 和 AMD EPYC 9654 均为双路，每路 96 核，启用同步多线程，系统为 openEuler 24.03 SP3。',
    '绑定分属两个物理核的 2 个逻辑 CPU，内存上限 4 GiB，使用镜像内的 Bash，写入 tmpfs，保留模拟等待。',
    '镜像预置依赖，在 settings.xml 中启用离线模式，用毕昇 JDK 21 构建，均禁外网。',
    '每组预热 1 次、正式 5 次，串行回放并累加各步执行时间，不含模拟等待。退出码和补丁均与参考一致。',
    '鲲鹏 950 测于 12 月 24 日，EPYC 9654 测于 12 月 25 日。'])
section(558,'两台整机的实测差异不能单独归因于处理器架构',[
    '两机的内存拓扑、宿主内核与系统基础负载也不同，无法据此给处理器架构排名。命令总耗时范围不重叠。',
    '测试当时同样没有记录睿频开关、硬件预取器和 RCU 的设置。'])
section(621,'已撤下的对比',[
    '单沙箱的两机对比，以及 EPYC 9654 单沙箱与裸机的对比已撤下，所用单沙箱数据只适用于同机的配置比较。',
    '384 槽混合回放的两组对比，以及 12 月 23 日混合压测和 11 月依赖预置验证两个附录也已撤下，',
    '原因是缺少工作量一致证据，已作废。'])
label(36,781,'数据索引    data/aligned/single.csv。变化率以未舍入的中位数计算。',8.6,muted)
md.append('数据索引见[两机裸机对照](../data/aligned/single.csv)。变化率以未舍入的中位数计算。')
pdf.showPage()
pdf.save()
BASE.with_suffix('.md').write_text('\n\n'.join(md)+'\n',encoding='utf-8')
for i,stem,end in [(1,'workload',404),(2,'offline',425),(3,'hosts',425)]:
    top=212 if i==1 else 160
    subprocess.run(['pdftoppm','-f',str(i),'-l',str(i),'-singlefile','-png','-r','216',
                    '-x','72','-y',str(top*3),'-W','1644','-H',str((end-top)*3),
                    str(BASE.with_suffix('.pdf')),str(FIG/stem)],check=True)
