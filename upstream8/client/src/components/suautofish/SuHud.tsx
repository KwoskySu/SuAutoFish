import { useEffect, useMemo, useState, type CSSProperties } from 'react';
import { Fish, Gauge, Radio, Target } from 'lucide-react';
import { invoke } from '@tauri-apps/api/core';
import type { Snapshot } from './journal';
import {meterValues, type MeterConfig, type MeterPrefs} from './meter';
import badge from './elsasani.png';
import './meter.css';

export function MeterBody({settings,values,opacity}:{settings:MeterConfig|MeterPrefs;values:ReturnType<typeof meterValues>;opacity:number}){
  const n=Number(settings.caught)+Number(settings.speed)+Number(settings.rate);
  return <div className="suf-meter" style={{'--suf-a':opacity} as CSSProperties} data-fields={n}>
    <img alt="" src={badge} draggable={false}/>
    <div className="suf-meter-copy">
      {settings.version!==false&&<div className="suf-meter-version" aria-label="当前策略">
        <i aria-hidden="true"/><span>{values.product}</span>
      </div>}
      {n>0&&<div className="suf-meter-values">
        {settings.caught&&<div><Fish/><span>钓获</span><b key={values.catches}>{values.catches}</b>条</div>}
        {settings.speed&&<div><Gauge/><span>效率</span><b>{values.speed}</b>条/时</div>}
        {settings.rate&&<div><Target/><span>成功率</span><b>{values.rate}</b></div>}
      </div>}
      {settings.brief&&<div className="suf-meter-brief"><Radio/><span key={values.brief}>{values.brief}</span></div>}
    </div>
  </div>;
}

export function LiveMeter({config,visible,opacity}:{config:MeterConfig;visible:boolean;opacity:number}){
  const {taskId,since}=config;
  const [snapshot,set]=useState<Snapshot|null>(null);
  const [now,tick]=useState(Date.now);
  useEffect(()=>{
    if(!visible)return;
    let stopped=false, pending=false;
    const update=async()=>{
      tick(Date.now());
      if(pending)return;
      pending=true;
      try{
        const result=await invoke<Snapshot|null>('su_auto_fish_snapshot',{running:true,taskId,since});
        if(!stopped)set(result);
      }catch{ /* A transient file lock must not clear the last valid frame. */ }
      finally{pending=false;}
    };
    void update();
    const timer=setInterval(update,1600);
    return ()=>{stopped=true;clearInterval(timer);};
  },[taskId,since,visible]);
  const values=useMemo(()=>meterValues(snapshot,now,config.line,config.lineAt,config.strategy),[snapshot,now,config.line,config.lineAt,config.strategy]);
  return <MeterBody settings={config} values={values} opacity={opacity}/>;
}

