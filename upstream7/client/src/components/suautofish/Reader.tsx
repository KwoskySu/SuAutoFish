import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { Check, Clipboard, Fish, ListFilter, Search, X } from 'lucide-react';
import { useModalFocusTrap } from '@/components/ui/Modal';
import { displayTime } from './flow';
import { glyph } from './Fan';
import { labels, type Entry, type Snapshot } from './journal';

export function Sheet({name,close,children}:{name:string;close:()=>void;children:ReactNode}) {
  const ref=useRef<HTMLElement>(null);
  useModalFocusTrap({active:true,containerRef:ref,onEscape:close});
  return <div className="sf-scrim" onPointerDown={e=>{if(e.currentTarget===e.target)close();}}>
    <aside ref={ref} tabIndex={-1} className="sf-sheet" role="dialog" aria-modal="true" aria-label={name}>
      <div className="sf-sheet-head"><h2>{name}</h2><button className="sf-round" onClick={close} title="关闭" aria-label="关闭"><X/></button></div>
      {children}
    </aside>
  </div>;
}
const groups = [['all','全部'],['catch','收获'],['cast','抛竿'],['move','寻路'],['alert','复核']] as const;
export function Reader({entries,focus,summary}:{entries:Entry[];focus?:Entry;summary:boolean}) {
  const [query,setQuery]=useState('');
  const [tab,setTab]=useState('all');
  const [copied,setCopied]=useState('');
  const [pin,setPin]=useState(focus);
  const rows=useMemo(()=>entries.slice().reverse().filter(e=>(tab==='all'||tab===e.kind||
    (tab==='cast' && (e.kind==='aim'||e.kind==='hook'))) && (e.title+' '+e.raw+' '+displayTime(e.at)).toLowerCase().includes(query.trim().toLowerCase())),[tab,query,entries]);
  async function copy(text:string,id:string) {
    try {await navigator.clipboard.writeText(text);setCopied(id);}
    catch {setCopied('unavailable');}
  }
  useEffect(()=>{if(!copied)return;const t=setTimeout(()=>setCopied(''),2100);return ()=>clearTimeout(t);},[copied]);
  const body=(e:Entry)=>{
    const Icon=glyph[e.kind];
    return <div className={'sf-record sf-'+e.kind} key={e.id}>
      <span className="sf-record-kind"><Icon size={15}/>{labels[e.kind]}{e.detail?' · 详细':''}
        <time>{displayTime(e.at)}</time>
        <button type="button" title="复制原文" aria-label="复制原文" className="sf-text-icon" onClick={()=>void copy(e.raw,e.id)}>
          {copied===e.id?<Check size={15}/>:<Clipboard size={15}/>}
        </button>
      </span>
      <p>{e.raw}</p>
    </div>;
  };
  return <>
    {summary&&<p className="sf-source-note">逐条日志已不在本机，以下为渔获账本中的场次摘要。</p>}
    {pin&&<div className="sf-pinned"><button className="sf-dismiss-pin" onClick={()=>setPin(undefined)}>取消定位</button>{body(pin)}</div>}
    <div className="sf-search"><Search size={17}/><input placeholder="搜索鱼名、竿次或消息" value={query} aria-label="搜索日志" onChange={e=>{setQuery(e.target.value);setPin(undefined);}}/>{query&&<button onClick={()=>setQuery('')} aria-label="清除搜索"><X size={15}/></button>}</div>
    <div className="sf-segment sf-filters" aria-label="日志分类">{groups.map(([id,text])=>
      <button key={id} type="button" aria-pressed={id===tab} onClick={()=>{setPin(undefined);setTab(id);}}>{text}</button>)}</div>
    <div className="sf-scroll sf-entries">
      {rows.length?rows.map(body):<div className="sf-empty"><ListFilter/>{entries.length?'没有匹配的日志':'首次运行后显示钓鱼日志'}</div>}
    </div>
    <div className="sf-actions"><span>{summary?'摘要':'最近'} {rows.length} 条</span>
      <button className="sf-soft" disabled={!rows.length} onClick={()=>void copy(rows.map(e=>(e.at?'['+displayTime(e.at)+'] ':'')+e.raw).join('\n'),'batch')}>
        <Clipboard size={14}/>{copied==='batch'?'已复制':copied==='unavailable'?'可选中文字复制':'复制筛选结果'}
      </button>
    </div>
  </>;
}

export function Catches({data,rate,catches,casts}:{data:Snapshot|null; rate:string;catches:number;casts:number}) {
  const fish=data?.fish??[];
  const num=(v:number|undefined)=>v==null?'—':String(v);
  return <div className="sf-scroll sf-catches">
    <div className="sf-recap-totals">
      <span>钓获<strong>{catches}</strong></span><span>抛竿<strong>{casts}</strong></span><span>成功率<strong>{casts?(100*catches/casts).toFixed(1)+'%':'—'}</strong></span>
    </div>
    <div className="sf-recap-rows">
      <div><span>折合时速</span><b>{rate==='—'?rate:rate+' 条 / 小时'}</b></div>
      <div><span>金边 · 焕彩</span><b>{num(data?.gold_catches)} · {num(data?.radiant_catches)}</b></div>
      <div><span>斜走 · 掉头</span><b>{num(data?.pond_diag_steps)} · {num(data?.pond_turns)}</b></div>
      <div><span>取消瞄准 · 找回鱼影</span><b>{num(data?.pond_cancels)} · {num(data?.pond_restored)}</b></div>
      <div><span>游离 · 空竿</span><b>{num(data?.escaped)} · {num(data?.timeouts)}</b></div>
      <div><span>每条平均用时</span><b>{data?.catches?(data.duration_secs/data.catches).toFixed(2)+' 秒':'—'}</b></div>
      <div><span>渔获账本</span><b>{data?data.fallback?'默认账本':'已识别账号':'等待首竿写入'}</b></div>
    </div>
    <h3><Fish size={17}/> 渔获分布 <small>{fish.length} 种</small></h3>
    {fish.length===0&&<p className="sf-note">开启渔获统计后，已识别的鱼种会显示在这里。</p>}
    {fish.map(([name,n])=><div className="sf-species" key={name}><span>{name}</span><div><i style={{width:(100*n/Math.max(1,fish[0][1]))+'%'}}/></div><b>{n}</b></div>)}
  </div>;
}

