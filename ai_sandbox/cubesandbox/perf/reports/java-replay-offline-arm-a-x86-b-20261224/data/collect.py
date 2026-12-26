"""python3 collect.py PATH_TO_MEASUREMENTS. Output paths are relative to this script."""
import csv,sys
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
for host,model in [('kp','ARM 机型 A'),('ep','x86 机型 B')]:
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
print('Verified:',len(runs),'runs incl. warm-ups,',len(steps),'steps')
