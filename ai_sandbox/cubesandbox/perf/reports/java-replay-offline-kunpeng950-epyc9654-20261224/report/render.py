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
    md.extend([['# ','---\n\n## ','---\n\n## 附录　'][page-1]+title,
        tag+'　|　2026 年 12 月 24 日　|　终稿　|　面向性能工程与平台开发团队',''.join(summary)])
    rule(36,792,560,792)
    label(36,811,'Java 命令回放     /     '+('镜像级离线配置' if page<=2 else '历史混合负载'),9,muted)
    label(560,811,f'0{page}    /    03',10,teal,True,'right')
def section(y,title,lines):
    label(36,y,title,13,ink,True)
    for i,t in enumerate(lines):label(36,y+21+i*16,t,10.2)
    md.extend(['### '+title,''.join(lines)])
def chart(y,title,sub,name):
    label(36,y,title,13,ink,True)
    label(36,y+19,sub,9.5,muted)
    md.extend(['!['+title+'。'+sub+'](figures/'+name+'.png)'])
def table(headers,rows):
    def row(a):return '| '+' | '.join(a)+' |'
    data='\n'.join([row(headers),row(['---','---']+['---:']*(len(headers)-2)), *map(row,rows)])
    md.append('<details>\n<summary>展开查看数值表</summary>\n\n'+data+'\n\n</details>' if len(rows)==8 else data)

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

head(1,'EPYC 9654 耗时较短，单沙箱下两机差距缩小','Java 离线回放     /     两台整机对比',[
    '同一任务、同一运行环境下，EPYC 9654 的命令总耗时中位数均低于鲲鹏 950。',
    'JDBC 在裸机上的差距为 1.26 秒，单沙箱下缩至 0.38 秒。OpenRefine 的差距从 3.49 秒缩至 ',
    '2.61 秒。两台机器在单沙箱下的 Maven 构建耗时差距也更小。'])
chart(181,'图 1    相比鲲鹏 950，EPYC 9654 的命令总耗时中位数低 3.39% 至 14.10%',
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
head(2,'单沙箱的 Maven 步骤更慢，总耗时有增有减','Java 离线回放     /     同机裸机与单沙箱对比',[
    '与同机裸机相比，单沙箱执行 Maven 构建命令多用 0.27 至 2.00 秒，其余命令少用 1.23 至 1.51 秒。',
    '鲲鹏 950 上，JDBC 总耗时中位数从 12.32 秒降至 11.09 秒。EPYC 9654 上，OpenRefine ',
    '从 21.27 秒升至 22.00 秒。评估回放速度时，应同时看总耗时和构建耗时。'])
chart(181,'图 2    四组 Maven 耗时均增加，只有 EPYC 9654 的 OpenRefine 总耗时增加',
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
head(3,'历史压测中，6 倍超分时两项任务的长尾最突出','附录     /     鲲鹏 950 历史混合负载',[
    'OpenRefine 的命令耗时第 99 百分位（P99）从 1 倍的 40.05 秒升至 6 倍的 153.50 秒。',
    'JDBC 在三个倍率下都出现执行异常。每个倍率只压测 1 次，两项任务均未核对最终补丁。',
    '这些记录仅描述历史压测内的耗时分布，不能与正文的单沙箱离线回放直接比较。'])
chart(181,'图 3    6 倍超分时，OpenRefine 的 P99 达到中位数的 2.85 倍',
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

title='表 1    单次压测内的轨迹数与耗时分位数（秒）'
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
pdf.save()
BASE.with_suffix('.md').write_text('\n\n'.join(md)+'\n',encoding='utf-8')
for i,stem,end in [(1,'hosts',540),(2,'offline',540),(3,'historical',441)]:
    subprocess.run(['pdftoppm','-f',str(i),'-l',str(i),'-singlefile','-png','-r','216',
                    '-x','72','-y','480','-W','1644','-H',str((end-160)*3),
                    str(BASE.with_suffix('.pdf')),str(FIG/stem)],check=True)
