import type { LogEntry } from '@/stores/types';
import { clockText, displayTime, PRODUCT, versionFromBuild } from './flow';

export type Row = {timestamp: number; message: string; type?: LogEntry['type']};
export interface Snapshot {
  started_at:string; updated_at?:string; ended_at?:string; status:string; fallback:boolean;
  duration_secs:number; catches:number; casts:number; gold_catches?:number; purple_catches?:number;
  radiant_catches?:number; eats?:number; escaped?:number; timeouts?:number; last_fish?:string;
  pond_build?:string; pond_device?:'directml'|'cpu'|'mixed'; pond_diag_steps?:number; pond_cancels?:number; pond_restored?:number;
  pond_aim_s?:number; pond_landing_s?:number; pond_turns?:number;
  fish?:Array<[string,number]>; logs?:Row[];
}
export type Kind = 'start'|'scan'|'cast'|'hook'|'catch'|'move'|'alert'|'stats'|'end'|'aim'|'food';
export interface Entry {
  id:string; at:number; title:string; caption:string; raw:string; kind:Kind; detail?:boolean;
}
export const labels:Record<Kind,string>={
  start:'准备',scan:'巡塘',cast:'抛竿',hook:'咬钩',catch:'收获',move:'寻路',alert:'复核',stats:'统计',end:'结束',aim:'瞄准',food:'补给',
};
const HIDE=/[\\]|https?:|密码|凭据|cookie|令牌|token|用户名|hwnd|pid=|脚本目录|截图目录|OpenID|授权码/i;
const clean=(s:string)=>s.trim().replace(/\b(?:CN|UID)[:：\s]*\d+/ig,'已隐藏').replace(/[0-9]{7,}/g,'***');
const pondMessage=/极速连钓|极速锁定|进取连钓|快速换鱼|鱼塘|塘线|巡塘分段|长时巡塘|钓鱼|钓获|咬钩|收竿|抛竿|第\s*\d+\s*竿|浮标|鱼影|瞄准|等咬|落点|白线|靠岸|游离|补抛|体力|收线|水边|鱼竿|断开连接|失去焦点|前台|任务失败/;
const firstHit=(m:string,r:RegExp)=>m.match(r)?.[1]??'';
export const opened=(m:string)=>/塘线\s*[\d.]+\s*已启用|鱼塘自动钓鱼已启动/.test(m);
export function activeStart(lines:LogEntry[]) {
  for(let i=lines.length-1;i>=0;i--){
    if(opened(lines[i].message))return +new Date(lines[i].timestamp);
    if(/鱼塘自动钓鱼(已停止|完成|结束)|钓鱼任务已(结束|停止)/.test(lines[i].message))break;
  }
  return null;
}
export function describe(row: Row):Entry | null {
  const m=clean(row.message);
  if(!m || HIDE.test(m) || (!pondMessage.test(m) && row.type!=='error'))return null;
  const rod=firstHit(m,/第\s*(\d+)\s*竿/);
  const n=rod?'第 '+rod+' 竿':'';
  const issue=row.type==='error' || row.type==='warning';
  const bite=firstHit(m,/([\d.]+)\s*秒检测到咬钩/);
  const make=(kind:Kind,title:string,caption='',detail=false):Entry=>({
    id:String(row.timestamp)+'_'+m,at:row.timestamp,kind,title,caption,raw:m,detail,
  });
  if(m.startsWith('塘线复盘')){
    const name=firstHit(m,/塘线复盘\s*·\s*([A-Za-z]+)/)||'策略';
    return make('stats',name+' 运行统计',m.replace(/^塘线复盘[ ·]*/,''));
  }
  if(m.includes('同一落点超时'))return make('move','跳过重复补抛','继续沿岸找鱼');
  if(m.startsWith('极速连钓'))return make('scan','极速连钓',m.replace(/^极速连钓[ ·]*/,''));
  if(m.startsWith('进取连钓'))return make('scan','进取连钓',m.replace(/^进取连钓[ ·]*/,''));
  if(m.startsWith('快速换鱼'))return make('move','快速换鱼',m.replace(/^快速换鱼[ ·]*/,''));
  if(m.startsWith('巡塘分段')) {
    const period=firstHit(m,/近 ([\d.]+) 分钟/);
    const speed=firstHit(m,/折合 ([\d.]+) 条\/小时/);
    const count=firstHit(m,/钓获 (\d+\/\d+)/);
    const rate=firstHit(m,/成功率 ([\d.]+%)/);
    if(speed&&count&&period)return make('stats',period+' 分钟 · '+speed+' 条/时','钓获 '+count+(rate?' · '+rate:''));
  }
  if(m.startsWith('长时巡塘'))return make('stats','长时巡塘复盘',m.split('·').slice(1).join('·').trim(),true);
  if(m.startsWith('塘线计时'))return make('stats','等待与识别耗时',m.split('·').slice(1).join('·').trim(),true);
  if(m.includes('成功收竿')) {
    const fish=firstHit(m,/成功收竿[（(]([^）)]+)[）)]/);
    return make('catch',fish?'钓获 '+fish:'成功收竿',[n,bite && (bite+' 秒咬钩')].filter(Boolean).join(' · '));
  }
  if(/已抛出|已抛竿|抛竿成功/.test(m))return make('cast','已抛竿，等待咬钩',n);
  if(/检测到咬钩|咬钩图标.+自动收线/.test(m))return make('hook','鱼儿咬钩，开始收线',n);
  if(/鱼塘自动钓鱼(已停止|完成|结束)|钓鱼任务已(结束|停止)/.test(m))return make('end','本次巡塘已结束',firstHit(m,/(共抛竿[^。]+)/));
  if(/鱼塘账本/.test(m))return make(/默认账本/.test(m)?'alert':'start',m.includes('默认账本')?'当前使用默认账本':'已确认本局账号','渔获记录');
  if(m.startsWith('塘线快判'))return make('stats','靠岸与复核耗时',m.split('·').slice(1).join('·').trim(),true);
  if(m.startsWith('靠岸快判'))return make('scan','岸边位置已确认','直接复核目标',true);
  if(m.startsWith('塘线复核 ·'))return make('stats','本局目标复核',m.split('·').slice(1).join('·').trim(),true);
  if(m.startsWith('塘线诊断')) {
    const a=firstHit(m,/巡查\s*(\d+)/), b=firstHit(m,/检出鱼影\s*(\d+)/);
    return make('stats','巡塘识别数据',a+' 帧 · '+b+' 次鱼影检出',true);
  }
  if(m.startsWith('优化显卡加速'))return make(m.includes('回退')||m.includes('未启用')?'move':'start',m.split(/[（ ·]/)[0],m.split('·').slice(1).join('·').trim()||m);
  if(opened(m))return make('start',m.startsWith('塘线')?'塘线加速已就绪':'开启鱼塘巡逻',PRODUCT);
  if(m.includes('塘线斜走'))return make('move',m.includes('向右')?'向右前方斜走':'向左前方斜走',firstHit(m,/路径角度\s*([^。]+)/));
  if(/塘线弯道|反向复核|塘线复核/.test(m))return make('move',m.includes('右')?'沿白线向右转':m.includes('左')?'沿白线向左转':'沿线转向复核',firstHit(m,/(近端[^。]+)/));
  if(/鱼塘沿线巡逻自动/.test(m))return make('move',m.includes('开启')?'直道加速':'减速巡塘','沿白线巡逻',true);
  if(/沿线发现并确认|检测到鱼影|发现.*鱼影/.test(m))return make('scan','锁定鱼影，准备瞄准',firstHit(m,/距\s*([\d.]+\s*px)/));
  if(/已向水边靠拢|靠近水边/.test(m))return make('move','贴岸就位',firstHit(m,/(累计位移\s*[\d.]+px)/));
  if(/进食|恢复体力|食物不足/.test(m))return make('food',m.split(/[，。]/)[0]);
  if(m.startsWith('瞄准['))return make('aim','调整抛竿落点',firstHit(m,/瞄准\[([^\]]+)/),true);
  if(/抛竿前复核/.test(m))return make('aim','正在复核落点',n,true);
  if(/等待.*继续等咬钩/.test(m))return make('cast','鱼影仍在，继续等候',n);
  if(/偏离|逃离|脱钩|超时|丢失|未确认|失败|未识别|跑鱼|取消瞄准|补抛|游离|中断|前台|断开/.test(m)||issue){
    const text=/偏离/.test(m)?'鱼影偏离，重新确认':/补抛/.test(m)?'复核后准备补抛':/脱钩|逃离|跑鱼/.test(m)?'鱼儿逃离，重新寻鱼':
      m.replace(/^第\s*\d+\s*竿/,'').split(/[，。；]/)[0];
    return make('alert',text||'请检查本局状态',n);
  }
  if(/鱼塘钓鱼进度/.test(m))return make('stats','巡塘进度更新',firstHit(m,/(已钓获.+?)，/));
  return make('scan',m.split(/[，。；]/)[0]||'鱼塘巡逻',n,true);
}

export function journal(lines: LogEntry[], snap:Snapshot|null, running:boolean, liveFrom:number|null) {
  const start=running?liveFrom??(snap?Date.parse(snap.started_at):0):(snap?Date.parse(snap.started_at):0);
  const end=!running && snap ? Date.parse(snap.ended_at??snap.updated_at??'') : 0;
  const src:Row[]=[...(snap?.logs??[])];
  for(const l of lines.slice(-450)){
    const t=+new Date(l.timestamp);
    if(!Number.isFinite(t) || start && t<start-3000 || end && t>end+4500) continue;
    if(running && !start && !snap)continue;
    src.push({timestamp:t,message:l.message,type:l.type});
  }
  src.sort((a,b)=>a.timestamp-b.timestamp);
  const recent=new Map<string,number>();
  const entries:Entry[]=[];
  for(const item of src){
    const e=describe(item);
    if(!e || e.at-(recent.get(e.raw)??-Infinity)<1100)continue;
    recent.set(e.raw,e.at);
    entries.push(e);
  }
  // A task may be restored before the first round of its ledger is available.
  // Hide old high-number events from the last run on the same automation tab.
  if(running && snap){
    let high=snap.casts;
    return entries.filter(e=>{
      const n=Number(firstHit(e.raw,/第\s*(\d+)\s*竿/));
      if(n>high+1)return false;
      if(n===high+1 && ['cast','hook','catch'].includes(e.kind))high=n;
      return true;
    }).slice(-320);
  }
  return entries.slice(-320);
}

export function recap(s:Snapshot):Entry[] {
  const start=Date.parse(s.started_at),end=Date.parse(s.ended_at??s.updated_at??'');
  const cards:Entry[]=[];
  function row(id:string,kind:Kind,title:string,caption:string,at=0) {
    cards.push({id:'recap-'+id,at,title,caption,kind,raw:[title,caption].filter(Boolean).join(' · ')});
  }
  row('start','start','开启鱼塘巡逻',versionFromBuild(s.pond_build)||"SuAutoFish",start);
  row('move','move',s.pond_diag_steps!=null?'沿线斜走 '+s.pond_diag_steps+' 次':'沿白线巡塘','用时 '+clockText(s.duration_secs));
  row('end','catch','钓获 '+s.catches+' 条鱼',s.casts+' 次抛竿'+(s.last_fish?' · 最后一条 '+s.last_fish:''),end);
  const best=s.fish?.[0];
  row('best','stats',best?'最多钓获 '+best[0]:'本局渔获统计',best?best[1]+' 条 · 共 '+s.fish?.length+' 个品种':s.catches+' 条');
  row('summary','end',s.fallback?'已存入默认账本':'本局记录已保存',displayTime(start)+' – '+displayTime(end));
  return cards;
}
export function fallbackCards(header:string,quality:string,turnaround:boolean,gpu:boolean):Entry[] {
  return ([
    ['start','开启鱼塘巡逻',PRODUCT],
    ['scan',quality,'识别目标'],
    ['cast',header,PRODUCT],
    ['move',turnaround?'终点自动折返':'终点停止','白线巡塘'],
    ['aim','近岸鱼影复核',gpu?'GPU 加速 · 自动瞄准与补抛':'CPU 识别 · 自动瞄准与补抛'],
  ] as [Kind,string,string][]).map(([kind,title,caption],i)=>({kind,title,caption,raw:title+' · '+caption,at:0,id:'guide-'+i}));
}
export function runNumbers(entries:Entry[],s:Snapshot|null) {
  let casts=s?.casts??0, caught=0, after=0, start=0;
  const updated=s?.updated_at?Date.parse(s.updated_at):0;
  const counted=new Set<number>();
  for(const e of entries) {
    if(!start && opened(e.raw))start=e.at;
    const n=Number(firstHit(e.raw,/第\s*(\d+)\s*竿/));
    // Allow the next cast to lead an atomic ledger write. Never let a
    // delayed line from a previous task replace an established counter.
    if(s && n && (e.at < updated-1000 || n>casts+1))continue;
    if(['cast','hook','catch'].includes(e.kind) && n>casts)casts=n;
    if(e.kind==='catch'){
      if(n && counted.has(n))continue;
      if(n)counted.add(n);
      caught++;
      if(s && e.at>updated && n>s.casts)after++;
    }
  }
  return {casts, catches:s?s.catches+after:caught, start};
}
