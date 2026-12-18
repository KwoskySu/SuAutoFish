import type { Instance } from '@/types/interface';
import type { LogEntry, TaskRunStatus } from '@/stores/types';
import { isTaskSelectedForRun } from '@/utils/taskRunFilter';
import { isPond, strategyKey, strategyProduct, versionFromBuild } from './flow';
import { describe, opened, type Snapshot } from './journal';

export const meterItems = [
  ['caught','钓获数量'], ['speed','每小时效率'], ['rate','成功率'], ['brief','简要日志'], ['version','策略版本'],
] as const;
export type MeterItem = typeof meterItems[number][0];
export const positions = { 'top-left':'左上方','top-center':'正上方','top-right':'右上方' } as const;
export type MeterPrefs = Record<MeterItem, boolean> & {
  enabled:boolean; remoteVisible:boolean; position:keyof typeof positions; opacity:number;
};
export const DEFAULT_METER:MeterPrefs = {
  enabled:true,remoteVisible:true,caught:true,speed:true,rate:true,brief:true,version:true,position:'top-center',opacity:92,
};
export const meterStoreKey='suaf-meter-v1';
export const changedEvent='suaf-meter-changed';
export function normalizeMeter(input:unknown):MeterPrefs {
  const out={...DEFAULT_METER};
  if(!input || typeof input!=='object')return out;
  const raw=input as Partial<MeterPrefs>;
  for(const key of ['enabled','remoteVisible','caught','speed','rate','brief','version'] as const){
    if(typeof raw[key]==='boolean')out[key]=raw[key];
  }
  if(raw.position && Object.hasOwnProperty.call(positions,raw.position))out.position=raw.position;
  if(typeof raw.opacity==='number' && Number.isFinite(raw.opacity))out.opacity=Math.max(50,Math.min(100,Math.round(raw.opacity)));
  if(!meterItems.some(([k])=>out[k]))out.caught=true;
  return out;
}
export function loadMeter(){
  try{return normalizeMeter(JSON.parse(localStorage.getItem(meterStoreKey)??'null'));}
  catch{return {...DEFAULT_METER};}
}
export function persistMeter(pref:MeterPrefs){
  const safe=normalizeMeter(pref);
  let saved=true;
  try{localStorage.setItem(meterStoreKey,JSON.stringify(safe));}catch{saved=false;}
  window.dispatchEvent(new CustomEvent(changedEvent,{detail:safe}));
  return saved;
}

export type MeterConfig=Pick<MeterPrefs,MeterItem>&{taskId:number|null;since:number;line:string;lineAt:number;strategy?:string};
export function activePond(instances:Instance[],states:Record<string,Record<string,TaskRunStatus>>) {
  for(const inst of instances){
    if(!inst.isRunning)continue;
    const state=states[inst.id]??{};
    const running=inst.selectedTasks.filter(t=>state[t.id]==='running');
    const next=running.length===1?running[0]:running.length>1?undefined:
      (Object.keys(state).length?inst.selectedTasks.find(t=>state[t.id]==='pending'):inst.selectedTasks.find(isTaskSelectedForRun));
    if(next&&isPond(next))return {flow:inst.id,task:next.id};
  }
  return null;
}
// A task selection supplies the startup label only. Prefer the running agent's verified build.
export function pondVersion(instances:Instance[],pond:{flow:string;task:string}) {
  const task=instances.find(i=>i.id===pond.flow)?.selectedTasks.find(t=>t.id===pond.task);
  return task && isPond(task) ? strategyKey(task.optionValues) : undefined;
}
export function meterProduct(build?:string,selected?:string) {
  return (build ? versionFromBuild(build) : strategyProduct(selected)) || 'SuAutoFish · 确认策略中';
}
// Never send raw session data or diagnostic details to the transparent window.
export function shortLine(timestamp:number,message:string) {
  if(/账号|UID|账户|账号|路径|密码|http|token|cookie|hwnd|[0-9]{7,}|[:：]\\|\\\\/i.test(message))return null;
  const entry=describe({timestamp,message});
  if(!entry || entry.detail)return null;
  const rod=entry.caption.match(/第 \d+ 竿/)?.[0];
  return {at:timestamp,text:Array.from((rod?rod+' · ':'')+entry.title).slice(0,29).join('')};
}
export function newestMessage(lines:LogEntry[],since:number){
  for(let i=lines.length-1;i>=Math.max(0,lines.length-64);--i){
    const at=+new Date(lines[i].timestamp);
    if(!Number.isFinite(at)||at<since-1200)continue;
    const out=shortLine(at,lines[i].message);
    if(out)return out;
  }
  return null;
}
export function findStart(lines:LogEntry[]) {
  for(let i=lines.length-1;i>=0;i--){
    if(opened(lines[i].message))return +new Date(lines[i].timestamp);
  }
  return null;
}
export function meterValues(s:Snapshot|null,now:number,line='',at=0,selected?:string){
  const catches=Math.max(0,s?.catches??0),settled=Math.max(0,s?.casts??0);
  const updated=Date.parse(s?.updated_at??s?.started_at??'');
  const delta=Number.isFinite(updated)&&s?.status==='running'?Math.max(0,(now-updated)/1000):0;
  const seconds=(s?.duration_secs??0)+delta;
  const speed=seconds>=1?(3600*catches/seconds).toFixed(1):'0.0';
  const rate=settled?Math.min(100,100*catches/settled).toFixed(1)+'%':'—';
  let brief=line;
  const logs=s?.logs??[];
  for(let i=logs.length-1;i>=0;i--){
    const row=logs[i];
    if(row.timestamp<=at)break;
    const e=shortLine(row.timestamp,row.message);
    if(e){brief=e.text;break;}
  }
  return {catches,settled,speed,rate,product:meterProduct(s?.pond_build,selected),brief:brief || (s?'正在沿线巡塘':'正在准备巡塘')};
}

