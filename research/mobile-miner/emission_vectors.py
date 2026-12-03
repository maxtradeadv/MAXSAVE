"""Compare both issuance regimes against the desktop at every annual boundary."""
import json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from maxsave.annual_emission import CAP, YEAR_SECONDS, HORIZON_SECONDS, BOUNDARIES, schedule, reward, calendar_reward, calendar_budget
rows=[]
def record(kind,args,result):
    rows.append([kind,[str(a) if type(a) is int else a for a in args], [str(x) if type(x) is int else x for x in result]])
for remaining in (0,123456789,CAP):
    for i,era in enumerate(schedule(remaining)):
        for offset in (max(0,era.start-1),era.start,era.start+1,era.end):
            for bucket in (0,4,5,50,51,80,81,96,97,99):
                for issued in (0,era.before,remaining):
                    record("legacy",(remaining,offset,bucket,issued),reward(remaining,offset,bucket,issued))
        for elapsed in (max(0,i*YEAR_SECONDS-1),i*YEAR_SECONDS,i*YEAR_SECONDS+1,(i+1)*YEAR_SECONDS-1):
            unlocked=calendar_budget(remaining,elapsed)
            record("budget",(remaining,elapsed),(unlocked,))
            for bucket in (0,4,5,50,51,80,81,96,97,99):
                for issued in (0,unlocked,remaining):
                    for height in (None,elapsed//60,max(0,elapsed//60+1000)):
                        record("calendar",(remaining,elapsed,bucket,issued,height),calendar_reward(remaining,elapsed,bucket,issued,height=height))
    for elapsed in (HORIZON_SECONDS,HORIZON_SECONDS+1):
        record("calendar",(remaining,elapsed,99,0,0),calendar_reward(remaining,elapsed,99,0,height=0))
        record("budget",(remaining,elapsed),(calendar_budget(remaining,elapsed),))
    record("legacy",(remaining,BOUNDARIES[-1]+1,99,0),reward(remaining,BOUNDARIES[-1]+1,99,0))
print(json.dumps(rows,separators=(",",":")))
