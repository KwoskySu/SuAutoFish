import { useEffect, useRef, useState, type CSSProperties } from 'react';
import { Anchor, CheckCheck, ChevronDown, ChevronUp, Crosshair, Fish, FishSymbol, Footprints, Navigation,
  Radar, Shell, TriangleAlert, Utensils, Waves, type LucideIcon } from 'lucide-react';
import { labels, type Entry, type Kind } from './journal';

const actions:Record<string,string>={
  'recap-start':'巡逻','recap-move':'斜走','recap-end':'钓获','recap-best':'鱼种','recap-summary':'账本',
  'fact-aim':'目标','fact-qty':'统计','guide-0':'巡逻','guide-1':'目标','guide-2':'抛竿','guide-3':'寻路','guide-4':'瞄准',
};
import { displayTime } from './flow';

export const glyph: Record<Kind, LucideIcon>={
  start:Navigation,scan:Radar,cast:Anchor,hook:Waves,catch:Fish,move:Footprints,alert:TriangleAlert,
  stats:FishSymbol,end:CheckCheck,aim:Crosshair,food:Utensils,
};
type Props = {
  items: Entry[]; index: number; select: (i:number)=>void; inspect: (entry:Entry)=>void;
  still:boolean; active:boolean; motion:number;
};

function Wordlight({text,still}: {text:string;still:boolean}){
  const units=Array.from(text);
  if(still || units.length>28)return <span>{text}</span>;
  return <span className="sf-wordlight" aria-label={text}>{units.map((char,i)=>
    <span key={i} aria-hidden="true" style={{'--i':i,'--slope':(i-units.length/2)*.7+'deg'} as CSSProperties}>{char===' '?'\u00a0':char}</span>)}</span>;
}

export function Fan({items,index,select,inspect,still,active,motion}:Props){
  const ref=useRef<HTMLDivElement>(null);
  const press=useRef<{x:number;y:number}|null>(null);
  const lastScroll=useRef(-1000);
  const [details,setDetails]=useState(false);
  const touchMoved=useRef(false);
  const move=(delta:number)=>select(Math.max(0,Math.min(items.length-1,index+delta)));
  useEffect(()=>{
    const node=ref.current;
    if(!node)return;
    const turn=(evt:WheelEvent)=>{
      if(evt.ctrlKey || Math.abs(evt.deltaY)<2)return;
      evt.preventDefault();
      const now=performance.now();
      if(now-lastScroll.current<170)return;
      lastScroll.current=now;
      move(evt.deltaY>0?1:-1);
    };
    node.addEventListener('wheel',turn,{passive:false});
    return ()=>node.removeEventListener('wheel',turn);
  });
  const current=items[index];
  return <div className="sf-fan-wrap">
    <div ref={ref} className="sf-fan" role="region" aria-label="扇形钓鱼日志" tabIndex={0}
      onKeyDown={e=>{
        if(e.key==='ArrowUp'||e.key==='ArrowLeft'){e.preventDefault();move(-1);}
        if(e.key==='ArrowDown'||e.key==='ArrowRight'){e.preventDefault();move(1);}
        if(e.key==='Home'){e.preventDefault();select(0);}
        if(e.key==='End'){e.preventDefault();select(items.length-1);}
        if(e.key==='Enter' && e.target===e.currentTarget && current)inspect(current);
      }}
      onPointerDown={ev=>{press.current={x:ev.clientX,y:ev.clientY};touchMoved.current=false;}}
      onPointerCancel={()=>{press.current=null;}}
      onPointerUp={ev=>{
        if(!press.current)return;
        const dy=ev.clientY-press.current.y;
        press.current=null;
        if(Math.abs(dy)>32){touchMoved.current=true;move(dy>0?-1:1);}
      }}>
      <div className="sf-fan-lines" aria-hidden="true"/>
      {items.slice(Math.max(0,index-3),index+4).map((e,i)=>{
        const n=Math.max(0,index-3)+i;
        const d=n-index;
        const center=d===0;
        const Icon=glyph[e.kind]??Shell;
        const caption=actions[e.id]??(e.title==='开启鱼塘巡逻'?'巡逻':labels[e.kind]);
        const style={'--d':d,'--abs':Math.abs(d),
          '--dist':Math.abs(d)===3?0:Math.abs(d)===2?.66:Math.abs(d)===1?.85:1} as CSSProperties;
        return <button key={e.id} type="button" style={style}
            className={'sf-blade sf-'+e.kind+(center?' sf-current':'')}
            aria-current={center?'step':undefined} aria-hidden={Math.abs(d)>2} tabIndex={center?0:-1}
            aria-label={(center?'查看原文，':'定位到，')+e.title+' '+e.caption} title={e.raw}
            onPointerEnter={()=>center&&setDetails(true)} onPointerLeave={()=>setDetails(false)}
            onClick={ev=>{if(touchMoved.current && ev.detail>0){touchMoved.current=false;return;} if(center)inspect(e);else select(n);}}>
          <span className="sf-blade-face"/>
          <span className="sf-function"><span className="sf-glyph"><Icon strokeWidth={1.9}/></span><span>{caption}</span></span>
          <span className="sf-line">
            <span className="sf-line-title" key={center?'current'+motion:'rest'}>
              {center?<Wordlight text={e.title} still={still}/>:e.title}
            </span>
            {e.caption && <span className={'sf-caption'+(e.caption.startsWith('SuAutoFish ')?' sf-version':'')}>{e.caption.startsWith('SuAutoFish ')?<strong>{e.caption}</strong>:e.caption}</span>}
          </span>
          <span className="sf-line-time">
            {e.at>0 && <time>{displayTime(e.at)}</time>}
            {center && <span key={e.id} className={'sf-eq'+(!active?' sf-eq-idle':'')} aria-hidden="true">{[0,1,2,3,4,5,6].map(i=><i key={i}/>)}</span>}
          </span>
          {center && details && <span className="sf-ellipsis" aria-hidden="true">···</span>}
        </button>;
      })}
    </div>
    <div className="sf-fan-stepper">
      <button type="button" className="sf-round" title="上一条" aria-label="上一条" disabled={index<=0} onClick={()=>move(-1)}><ChevronUp /></button>
      <span>{index+1}<i>/</i>{items.length}</span>
      <button type="button" className="sf-round" title="下一条" aria-label="下一条" disabled={index>=items.length-1} onClick={()=>move(1)}><ChevronDown/></button>
    </div>
  </div>;
}

