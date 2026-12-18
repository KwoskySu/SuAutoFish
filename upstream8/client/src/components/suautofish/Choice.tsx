import {useEffect, useId, useRef, useState} from 'react';
import {Check,ChevronDown} from 'lucide-react';

type Props={label:string;value:string;choices:Record<string,string>;disabled:boolean;compact?:boolean;openRequest?:number;commit:(v:string)=>void};
// A real in-page listbox instead of the Windows system popup, so its surface,
// focus ring, keyboard handling and clipping all follow the active web theme.
export function Choice({label,value,choices,disabled,commit,compact,openRequest=0}:Props){
  const opts=Object.entries(choices);
  const key=useId();
  const start=Math.max(0,opts.findIndex(([k])=>k===value));
  const [open,expand]=useState(false);
  const [active,focus]=useState(start);
  const [above,flip]=useState(false);
  const holder=useRef<HTMLDivElement>(null);
  const trigger=useRef<HTMLButtonElement>(null);
  const popup=useRef<HTMLDivElement>(null);
  const show=()=>{
    const btn=trigger.current;
    const r=btn?.getBoundingClientRect();
    const viewport=btn?.closest('.sf-scroll')?.getBoundingClientRect();
    flip(!!r && !!viewport && viewport.bottom-r.bottom<Math.min(210,opts.length*37+17) &&
      r.top-viewport.top>viewport.bottom-r.bottom);
    focus(start);expand(true);
  };
  const alreadyOpened=useRef(0);
  useEffect(()=>{
    if(!openRequest||disabled||alreadyOpened.current===openRequest)return;
    alreadyOpened.current=openRequest;
    trigger.current?.focus({preventScroll:true});
    show();
  },[openRequest,disabled]);
  const pick=(i:number)=>{
    if(disabled || !opts[i])return;
    commit(opts[i][0]);expand(false);trigger.current?.focus({preventScroll:true});
  };
  useEffect(()=>{
    if(!open)return;
    const outer=(e:PointerEvent)=>{if(!holder.current?.contains(e.target as Node))expand(false);};
    const escape=(e:KeyboardEvent)=>{if(e.key==='Escape'){
      e.preventDefault();e.stopImmediatePropagation();expand(false);trigger.current?.focus({preventScroll:true});
    }};
    document.addEventListener('pointerdown',outer,true);
    window.addEventListener('keydown',escape,true);
    return ()=>{document.removeEventListener('pointerdown',outer,true);window.removeEventListener('keydown',escape,true);};
  },[open]);
  useEffect(()=>{if(disabled)expand(false);},[disabled]);
  useEffect(()=>{
    if(!open||!popup.current)return;
    const list=popup.current;
    const row=list.children[active] as HTMLElement;
    if(!row)return;
    if(row.offsetTop<list.scrollTop)list.scrollTop=row.offsetTop;
    if(row.offsetTop+row.offsetHeight>list.scrollTop+list.clientHeight)list.scrollTop=row.offsetTop+row.offsetHeight-list.clientHeight;
  },[active,open]);
  return <div className={compact?'sf-version-menu':'sf-setting'} title={compact?(disabled?'任务结束后可切换版本':'切换策略版本'):undefined}>{!compact&&<span>{label}</span>}
    <div className="sf-chooser" ref={holder} onBlur={e=>{if(!e.currentTarget.contains(e.relatedTarget as Node))expand(false);}}>
      <button type="button" role="combobox" disabled={disabled} aria-label={label} aria-expanded={open} aria-controls={open?key:undefined}
        aria-activedescendant={open?key+'-'+active:undefined} aria-haspopup="listbox" ref={trigger}
        onClick={()=>open?expand(false):show()} onKeyDown={e=>{
          if(e.key==='Tab'){expand(false);return;}
          if(!['ArrowUp','ArrowDown','Home','End','Enter',' '].includes(e.key))return;
          e.preventDefault();e.stopPropagation();
          if(!open){show();return;}
          if(e.key==='Enter'||e.key===' ')pick(active);
          else if(e.key==='Home')focus(0);
          else if(e.key==='End')focus(opts.length-1);
          else focus(i=>(i+(e.key==='ArrowDown'?1:-1)+opts.length)%opts.length);
        }}><span>{choices[value]??value}</span><ChevronDown size={14}/></button>
      {open&&<div id={key} ref={popup} role="listbox" aria-label={label} className={'sf-pop'+(above?' sf-up':'')}>
        {opts.map(([v,l],i)=><div role="option" key={v} id={key+'-'+i} aria-selected={v===value} className={i===active?'sf-marked':''}
          onPointerMove={()=>focus(i)} onMouseDown={e=>e.preventDefault()} onClick={()=>pick(i)}>
          <span>{l}</span>{v===value&&<Check size={14}/>}</div>)}
      </div>}
    </div>
  </div>;
}

