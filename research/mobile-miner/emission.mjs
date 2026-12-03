// Exact integer port of maxsave/annual_emission.py, research only.
export const CAP=99000000n*100000000n, YEAR=31556952n, HORIZON=99n*YEAR;
const names=["Empty","Dust","Small","Large","Unique Nugget"], probs=[5n,46n,30n,16n,3n], tiers=[0n,1n,2n,3n,6n];
const boundaries=Array.from({length:100},(_,i)=>BigInt(i)*3652425n*86400n/600000n);
const rates=Array.from({length:99},(_,i)=>49n**BigInt(i)*50n**BigInt(98-i));
const weights=rates.map((r,i)=>(boundaries[i+1]-boundaries[i])*r);
const sum=a=>a.reduce((x,y)=>x+y,0n), total=sum(weights), mean=sum(probs.map((p,i)=>p*tiers[i]));
const min=(...v)=>v.reduce((a,b)=>a<b?a:b),max=(...v)=>v.reduce((a,b)=>a>b?a:b);
function uint(n){if(typeof n!=="bigint"||n<0n)throw Error("invalid integer");}
function state(remaining,issued,bucket){uint(remaining);uint(issued);if(remaining>CAP||issued>remaining||!Number.isInteger(bucket)||bucket<0||bucket>99)throw Error("invalid emission state");}
const cache=new Map();
export function schedule(remaining){
 state(remaining,0n,0);
 if(cache.has(remaining))return cache.get(remaining);
 let cumulative=0n,prior=0n;
 const rows=Object.freeze(rates.map((rate,i)=>{
  cumulative+=weights[i];const allocated=remaining*cumulative/total;
  const row=Object.freeze({start:boundaries[i],end:boundaries[i+1],budget:allocated-prior,before:prior,tiers:Object.freeze(tiers.map(t=>remaining*100n*rate*t/(total*mean)))});
  prior=allocated;return row;
 }));
 if(cache.size>=16)cache.delete(cache.keys().next().value);
 cache.set(remaining,rows);return rows;
}
const index=b=>[4,50,80,96,99].findIndex(x=>b<=x);
export function reward(remaining,offset,bucket,issued){
 state(remaining,issued,bucket);uint(offset);
 if(offset<1n||offset>boundaries[99])return ["Empty",0n,0n];
 const era=schedule(remaining).find(r=>offset<=r.end),i=index(bucket),nominal=era.tiers[i];
 const unlocked=era.before+(offset-era.start)*era.budget/(era.end-era.start);
 return [names[i],nominal,min(nominal,max(0n,unlocked-issued),remaining-issued)];
}
export function calendarBudget(remaining,elapsed){
 uint(elapsed);const rows=schedule(remaining);
 if(elapsed>=HORIZON)return remaining;
 const era=rows[Number(elapsed/YEAR)];return era.before+era.budget*(elapsed%YEAR)/YEAR;
}
export function calendarReward(remaining,elapsed,bucket,issued,height=null){
 state(remaining,issued,bucket);uint(elapsed);if(height!==null)uint(height);
 if(elapsed>=HORIZON)return ["Empty",0n,0n];
 const era=schedule(remaining)[Number(elapsed/YEAR)],i=index(bucket),nominal=era.tiers[i],unlocked=calendarBudget(remaining,elapsed);
 let adjusted=nominal;
 if(height!==null){
  const end=(elapsed/YEAR+1n)*YEAR,slots=max(1n,end/60n-height,(end-elapsed+59n)/60n),budget=max(0n,era.before+era.budget-issued);
  const m=sum(probs.map((p,j)=>p*era.tiers[j]));
  if(m)adjusted=min(nominal,nominal*budget*100n/(slots*m));
 }
 return [names[i],nominal,min(adjusted,max(0n,unlocked-issued),remaining-issued)];
}
