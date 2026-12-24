"""python3 collect.py PATH_TO_MEASUREMENTS. Output paths are relative to this script."""
import csv,sys,shutil
from collections import Counter
from pathlib import Path
from statistics import stdev,median
root=Path(sys.argv[1])
out=Path(__file__).resolve().parent
def read(f):
    with f.open(encoding='utf-8-sig') as fp:return list(csv.DictReader(fp))
def save(f,rows):
    f.parent.mkdir(parents=True,exist_ok=True)
    with f.open('w',encoding='utf-8-sig',newline='') as fp:
        w=csv.DictWriter(fp,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
runs=[];steps=[];signatures={};stats=[]
for host,model in [('kp','鲲鹏 950'),('ep','EPYC 9654')]:
    for env,name in [('native','裸机'),('sandbox','单沙箱')]:
        d=root/host/env
        rows=read(d/'runs.csv')
        detail=read(d/'steps.csv')
        assert len(rows)==12 and len(detail)==630
        for task,label,count in [('mssql','JDBC #1838',56),('refine','OpenRefine #6161',49)]:
            vals=[]
            for i in range(6):
                def match(x):return x['case']==task and int(x['run'])==i
                r,=filter(match,rows)
                rr=list(filter(match,detail))
                assert [int(s['step']) for s in rr]==list(range(1,count+1))
                assert r.get('other_before','0')==r.get('other_after','0')=='0'
                assert all(s['pipeline_codes']=='0 0' for s in rr if s['kind']=='Maven')
                sig=(r['trace_sha256'],r['patch_sha256'],[(s['exit_code'],s['pipeline_codes']) for s in rr])
                assert sig==signatures.setdefault(task,sig)
                total=float(r['command_s'])
                assert abs(total-sum(float(s['seconds']) for s in rr))<1e-5
                mvn=sum(float(s['seconds']) for s in rr if s['kind']=='Maven')
                if i: vals.append([total,mvn,total-mvn])
                runs.append({'机型':model,'任务':label,'环境':name,'运行序号_0为预热':i,'总耗时_秒':total,'Maven_秒':round(mvn,6),'其余命令_秒':round(total-mvn,6),'补丁_SHA256':r['patch_sha256']})
                steps.extend(dict(machine=host,environment=env,**s) for s in rr)
            for metric,col in zip(['total','maven','other'],zip(*vals)):
                stats.append({'机型':model,'任务':label,'环境':name,'指标':metric,'正式次数':len(col),'中位数_秒':round(median(col),6),'样本标准差_秒':round(stdev(col),6),'最小值_秒':min(col),'最大值_秒':max(col)})
save(out/'offline'/'summary.csv',stats)
save(out/'offline'/'runs.csv',runs)
save(out/'offline'/'steps.csv',steps)
hist=root/'density'
records=read(hist/'runs.csv')
assert len(records)==360 and len(read(hist/'steps.csv'))==18816
assert Counter(r['different_steps'] for r in records)==Counter({'25|28|31|54':168,'':192})
for f in ['runs.csv','steps.csv','summary.csv']:
    shutil.copyfile(hist/f,out/'historical'/f)
print('Verified:',len(runs),'runs incl. warm-ups,',len(steps),'steps;',len(records),'historical trajectories')
# Hold project and execution environment fixed across machines.
lookup={(r['机型'],r['任务'],r['环境'],r['指标']):r for r in stats}
pairs=[]
for metric,desc in [('total','整条轨迹'),('maven','Maven 命令'),('other','其余命令')]:
    for env in ['裸机','单沙箱']:
        for task in ['JDBC #1838','OpenRefine #6161']:
            a,b=[lookup[machine,task,env,metric] for machine in ('鲲鹏 950','EPYC 9654')]
            x,y=a['中位数_秒'],b['中位数_秒']
            pairs.append({'指标':desc,'环境':env,'任务':task,'鲲鹏中位数_秒':x,'EPYC中位数_秒':y,
                'EPYC减鲲鹏_秒':round(y-x,6),'EPYC相对鲲鹏耗时变化_百分比':round((y/x-1)*100,3),
                '鲲鹏样本标准差_秒':a['样本标准差_秒'],'EPYC样本标准差_秒':b['样本标准差_秒']})
save(out/'offline'/'machines.csv',pairs)
