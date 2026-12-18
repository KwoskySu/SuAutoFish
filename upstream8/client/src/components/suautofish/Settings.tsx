import { Choice } from './Choice';
import { useState, type ReactNode } from 'react';
import { MeterSettings } from './MeterSettings';
import { Hotkey } from './Hotkey';
import { pondTask, strategyProduct, strategyKey, strategyVersion, changeGpu, enhancedGpu } from './flow';
import { ArrowUpRight, Check, Cpu, Fish, Footprints, Gauge, RotateCcw, Sunrise, Timer, Utensils, Zap } from 'lucide-react';
import { useAppStore } from '@/stores/appStore';
import type { Instance, OptionValue, SelectedTask } from '@/types/interface';
import { choose, fields, input, isPond, on, opt, qualityNames, selected, validate, type Values } from './flow';

type Props={flow:Instance;task:SelectedTask; close:()=>void; toFlow:()=>void; saved:()=>void};
export function Settings({flow,task,close,toFlow,saved}:Props) {
  const [change,setChange]=useState<Values>({});
  const [meter,setMeter]=useState(false);
  const instances=useAppStore(s=>s.instances);
  const ponds=instances.filter(i=>pondTask(i));
  const [issue,setIssue]=useState('');
  const o={...task.optionValues,...change};
  const locked=flow.isRunning;
  const set=(key:string,v:OptionValue)=>setChange(old=>({...old,[opt(key)]:v}));
  const form=(key:string,field:string,v:string)=>{
    const was=o[opt(key)];
    const fallback:Record<string,string>=key==='CustomStopLimits'?{target_catches:'',max_duration_minutes:''}:
       key==='SunHours'?{sunrise:'07:00',sunset:'16:00'}:{};
    set(key,fields({...fallback,...(was?.type==='input'?was.values:{}),[field]:v}));
  };
  const apply=()=>{
    const st=useAppStore.getState();
    const current=st.instances.find(f=>f.id===flow.id);
    const pond=current?.selectedTasks.find(t=>t.id===task.id && isPond(t));
    if(!current||current.isRunning||!pond){setIssue('任务状态已改变，请重新打开设置。');return;}
    const error=validate({...pond.optionValues,...change});
    if(error){setIssue(error);return;}
    for (const [key,value] of Object.entries(change).sort(([,a],[,b])=>Number(a.type==='input')-Number(b.type==='input'))) {
      st.setTaskOptionValue(flow.id,task.id,key,value);
    }
    saved();
  };
  const switcher=(name:string,label:string,fallback=true,icon?:ReactNode)=>{
    const checked=on(o,name,fallback)||(name==='PondPlusGpu'&&enhancedGpu(o));
    return <button type="button" role="switch" aria-label={label} aria-checked={checked} className="sf-setting" disabled={locked} onClick={()=>setChange(old=>({...old,...changeGpu(name,!checked)}))}>
      <span>{icon}{label}</span><span className="sf-switch"><i/></span>
    </button>;
  };
  const text=(key:string,sub:string,label:string,unit:string,placeholder:string,defaultVal='',kind='number')=>
    <label className="sf-setting"><span>{label}</span><span className="sf-input-box">
      <input aria-label={label} type="text" inputMode={kind==='number'?'numeric':'text'} placeholder={placeholder} disabled={locked} maxLength={8}
        value={input(o,key,sub,defaultVal)} onChange={e=>form(key,sub,e.target.value)}/>{unit}
    </span></label>;
  const select=(key:string,label:string,fallback:string,opts:Record<string,string>)=>
    <Choice label={label} choices={opts} disabled={locked} value={selected(o,key,fallback)} commit={v=>set(key,choose(v))}/>
  const custom=on(o,'CustomStop');
  return <>
    <div className="sf-segment sf-settings-tabs">
      <button type="button" aria-pressed={!meter} onClick={()=>setMeter(false)}>钓鱼参数</button>
      <button type="button" aria-pressed={meter} onClick={()=>setMeter(true)}>游戏遮罩</button>
    </div>
    {meter?<MeterSettings strategy={strategyKey(o)}/>:<>
    <div className="sf-scroll sf-settings">
      <Hotkey/>
      {ponds.length>1&&<Choice label="绑定的自动流" choices={Object.fromEntries(ponds.map(f=>[f.id,f.name]))} disabled={instances.some(i=>i.isRunning)||!!Object.keys(change).length} value={flow.id} commit={v=>useAppStore.getState().setActiveInstance(v)}/>}
      <div className="sf-note">{locked?'本局正在运行，结束后可修改设置。':'保存后同步至 '+flow.name+' 的 '+strategyProduct(strategyKey(o))+'。'}</div>
      <h3><Fish/>钓鱼策略</h3>
      <div className="sf-segment" role="group" aria-label="鱼影目标">
        {Object.entries(qualityNames).map(([k,v])=><button type="button" key={k} disabled={locked}
          aria-pressed={selected(o,'TargetQuality','all')===k} onClick={()=>set('TargetQuality',choose(k))}>{v}</button>)}
      </div>
      {switcher('PondPlusGpu','显卡加速',true,<Cpu/>)}
      {strategyVersion(o)!=='v012'&&<>
        {switcher('PondPlusGpuOptimized','优化显卡加速',false,<Zap/>)}
        <p className="sf-hint sf-gpu-help">同时识别同一帧的水面和鱼影。开启时会一并打开显卡加速，设备不支持时自动回退。</p>
      </>}
      {switcher('EnableSprint','巡逻自动疾跑',true,<Gauge/>)}
      {switcher('AutoEat','自动吃食物',true,<Utensils/>)}
      {switcher('RecordHarvest','记录渔获',true,<Fish/>)}
      {select('RouteEndMode','白线终点','turnaround',{turnaround:'自动折返',stop:'停止任务'})}
      <h3><Timer/>停止条件</h3>
      {text('NoCatchStop','minutes','无鱼自动停止','分钟','5','5')}
      <div className="sf-hint">填 0 可关闭无鱼保护。</div>
      {switcher('CustomStop','自定义停止条件',false)}
      {custom?<>
        {text('CustomStopLimits','target_catches','目标钓获','条','不限')}
        {text('CustomStopLimits','max_duration_minutes','最长时长','分钟','不限')}
        <div className="sf-hint">至少设置一项，先达到的条件生效。</div>
      </>:select('MaxCatches','钓获上限','unlimited',{unlimited:'不限','20':'20 条','50':'50 条','100':'100 条'})}
      <h3><Sunrise/>日照和足迹</h3>
      {text('SunHours','sunrise','游戏日出','','05:00','07:00','text')}
      {text('SunHours','sunset','游戏日落','','23:00','16:00','text')}
      {switcher('AutoClaimFootprints','自动领足迹',false,<Footprints/>)}
      {on(o,'AutoClaimFootprints')&&<>
        {select('AutoClaimFootprintsMode','领取方式','realtime',{scheduled:'每日定时',realtime:'实时领取'})}
        {selected(o,'AutoClaimFootprintsMode')==='scheduled'&&text('AutoClaimFootprintsTime','time','领取时间','','05:50','05:50','text')}
      </>}
      <button type="button" className="sf-more-settings" onClick={toFlow}>在自动流查看全部选项 <ArrowUpRight size={16}/></button>
    </div>
    {issue&&<div role="alert" className="sf-error">{issue}</div>}
    <div className="sf-actions">
      <button className="sf-soft" onClick={close}><RotateCcw size={15}/>{locked?'关闭':'取消'}</button>
      {!locked&&<button className="sf-gold" disabled={!Object.keys(change).length} onClick={apply}><Check size={16}/>保存到{flow.name}</button>}
    </div>
    </>}
  </>;
}
