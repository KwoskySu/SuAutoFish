import { useCallback, useEffect, useMemo, useState, type CSSProperties } from 'react';
import { useShallow } from 'zustand/react/shallow';
import { Activity, ArrowRight, ArrowUpRight, ChartNoAxesCombined, Check, ChevronDown, CirclePause, Clock3, Crosshair, Fish, Gauge, ListMusic, Maximize2, Minimize2, Play, RotateCcw, Settings2, Sparkles, Target, Moon, Sun, Zap } from 'lucide-react';
import { useAppStore } from '@/stores/appStore';
import type { LogEntry } from '@/stores/types';
import { useShell } from '../shell/ShellContext';
import { MobileNavTrigger } from '../shell/MobileNavTrigger';
import { Fan } from './Fan';
import { StrategyPicker } from './StrategyPicker';
import { activeVariantId, strategyVersion, versionFromBuild, strategyProduct, strategyKey, versionVariants, versions, choose, opt, enhancedGpu, isPond } from './flow';
import { Catches, Reader, Sheet } from './Reader';
import { Settings } from './Settings';
import { activeStart, fallbackCards, journal, recap, runNumbers, type Entry } from './journal';
import { clockText, flowHint, on, onlyPond, pondTask, PRESET, PRODUCT, qualityNames, selected, targetFlow } from './flow';
import { useClock, usePond, usePreference } from './usePond';
import portrait from './elsasani.png';
import medal from './elsasani-medal.png';
import { Tide } from './Tide';
import { ProjectLink, SourceLink, SourceNote } from './SourceNote';
import { ShieldCheck } from 'lucide-react';
import { useStopKey } from './stopKey';
import './suaf.css';
import './website.css';

const EMPTY:LogEntry[]=[];
type Panel='journal'|'settings'|'report'|'source'|null;
const dots=Array.from({length:24},(_,i)=>({
  left:(3+(i*61%95))+'%',top:(5+(i*47%88))+'%',animationDelay:-i*.76+'s',animationDuration:6+(i%6)+'s',
  width:(2+i%3)+'px',height:(2+i%3)+'px',
}));

function RecordDisc({amount,casts,active,hasRun,show}:{amount:number;casts:number;active:boolean;hasRun:boolean;show:()=>void}) {
  const rate=casts?Math.min(1,amount/casts):0;
  return <div className="sf-art">
    <div className="sf-disc-wrap">
      <div className="sf-satellite" aria-hidden="true"><div/><i/><b/></div>
      <svg className="sf-gauge" viewBox="0 0 320 320" aria-hidden="true">
        <defs><linearGradient id="sf-meter" x1="0%" y1="100%" x2="100%" y2="0%"><stop stopColor="#64ebda"/><stop offset=".53" stopColor="#fff3b5"/><stop offset="1" stopColor="#ffbc58"/></linearGradient></defs>
        <circle cx="160" cy="160" r="142" fill="none" stroke="rgba(196,234,254,.22)" strokeWidth="3"/>
        <circle className="sf-progress-arc" cx="160" cy="160" r="142" pathLength={100} strokeDasharray={rate*100+' 100'} transform="rotate(-90 160 160)" fill="none" stroke="url(#sf-meter)" strokeLinecap="round" strokeWidth="3.2"/>
        {Array.from({length:72},(_,i)=><path key={i} d={i%6===0?'M160 4v8':'M160 6v3'} transform={'rotate('+i*5+' 160 160)'} stroke={i%6===0?'#ffe0a8':'#d2f8ff'} strokeWidth={i%6===0?1.7:1.1} opacity={i%6===0?.95:.44} strokeLinecap="round"/>)}
      </svg>
      <button className="sf-disc" onClick={show} aria-label="查看渔获分布" title="查看渔获分布">
        <img src={medal} alt="艾莎莎尼" draggable={false}/>
        <span className="sf-disc-shine"/>
        <span className="sf-art-link"><ChartNoAxesCombined size={20}/>渔获明细</span>
      </button>
      <button className="sf-disc-tag" onClick={show} title="查看渔获分布">
        <Target size={15}/>{casts?'成功率 '+(rate*100).toFixed(1)+'%':active?'等待首竿':hasRun?'暂无收获':'准备就绪'}
      </button>
    </div>
  </div>;
}

export default function SuAutoFishPage(){
  const {navigateRootPage,setToolbarSlotEl}=useShell();
  const {instances,activeId,hasPreset,chooseFlow,create,applyPreset}=useAppStore(useShallow(s=>({
    instances:s.instances, activeId:s.activeInstanceId,
    hasPreset:!!s.projectInterface?.preset?.some(p=>p.name===PRESET),
    chooseFlow:s.setActiveInstance,create:s.createInstance,applyPreset:s.applyPreset,
  })));
  const flow=targetFlow(instances,activeId);
  const task=pondTask(flow);
  const id=flow?.id??'';
  const live=!!flow?.isRunning && onlyPond(flow);
  const active=activeId===id;
  const {lines,connection,taskId}=useAppStore(useShallow(s=>({
    lines:s.instanceLogs[id]??EMPTY,
    connection:s.instanceConnectionStatus[id],
    taskId:task?s.findMaaTaskIdBySelectedTaskId(id,task.id):null,
  })));
  const options=task?.optionValues??{};

  const since=useMemo(()=>live?activeStart(lines):null,[live,lines]);
  const {data,error,pending,refresh}=usePond(id,live,live?taskId:null,since);
  const now=useClock(live);
  const [quiet,toggleQuiet]=usePreference('still');
  const [day,toggleDay]=usePreference('day');
  const stopCombo=useStopKey();
  const keyIssue=useAppStore(s=>s.globalHotkeyError?.combo===stopCombo);
  const [immersive,setImmersive]=useState(false);
  const [panel,setPanel]=useState<Panel>(null);
  const [pinned,setPinned]=useState<Entry>();
  const [selectedEvent,setEvent]=useState<string|null>(null);
  const [logView,setLogView]=useState(false);
  const [playing,setPlaying]=useState(false);
  const [toast,setToast]=useState('');
  const closePanel=useCallback(()=>{setPanel(null);setPinned(undefined);},[]);
  const showDetails=(e?:Entry)=>{setPinned(e);setPanel('journal');};
  useEffect(()=>{
    setEvent(null);setLogView(false);setPlaying(false);closePanel();
  },[id,live,closePanel]);
  useEffect(()=>{
    if(!toast)return;
    const timer=setTimeout(()=>setToast(''),2300);
    return ()=>clearTimeout(timer);
  },[toast]);
  useEffect(()=>{
    const esc=(e:KeyboardEvent)=>{if(!panel&&e.key==='Escape')setImmersive(false);};
    document.addEventListener('keydown',esc);
    return ()=>document.removeEventListener('keydown',esc);
  },[panel]);
  const entries=useMemo(()=>journal(lines,data,live,since),[lines,data,live,since]);
  const actions=useMemo(()=>entries.filter(x=>!x.detail),[entries]);
  const totals=useMemo(()=>runNumbers(entries,data),[entries,data]);
  const caught=live?totals.catches:data?.catches??totals.catches;
  const casts=live?Math.max(caught,totals.casts):data?.casts??totals.casts;
  const start=data?Date.parse(data.started_at):totals.start;
  const elapsed=live?(data?Math.max(0,data.duration_secs)+Math.max(0,(now-Date.parse(data.updated_at??data.started_at))/1000)
                         :start?Math.max(0,(now-start)/1000):0):data?.duration_secs??0;
  const speed=elapsed>0&&caught>0?(3600*caught/elapsed).toFixed(1):'—';
  const quality=qualityNames[selected(options,'TargetQuality','all')]??'全部鱼影';
  const loop=selected(options,'RouteEndMode','turnaround')==='turnaround';
  const enhanced=enhancedGpu(options);
  const gpu=enhanced||on(options,'PondPlusGpu',true);
  const versionKey=strategyVersion(options);
  const version=versions[versionKey];
  const variantKey=activeVariantId(options);
  const activeVar=versionVariants(versionKey).find(v=>v.id===variantKey);
  const product=strategyProduct(strategyKey(options));
  const suffix=activeVar ? ((versionKey==='v015'&&activeVar.id==='aphrodite') || (!activeVar.optionKey && versionKey!=='v017') ? ' '+activeVar.label : activeVar.label) : '';
  const selectorLocked=!task||!!flow?.isRunning||!!panel;
  const highSpeed=versionKey==='v017'||versionKey==='v016'||(versionKey==='v015'&&variantKey==='demeter');
  const activeDevice=live&&data?.status==='running'?data.pond_device:undefined;
  const nativeLabel=highSpeed
    ? (activeDevice==='cpu' ? 'CPU' : activeDevice==='mixed' ? '混合推理'
      : (activeDevice==='directml' || gpu) ? (enhanced?'DirectML 优化':'DirectML') : 'CPU')
    : (enhanced?'GPU 优化':'GPU');
  const selectVersion=(next:string)=>{
    const store=useAppStore.getState();
    const current=store.instances.find(i=>i.id===id);
    const target=current?.selectedTasks.find(t=>t.id===task?.id&&isPond(t));
    if(!current||current.isRunning||!target||panel)return;
    if(!Object.prototype.hasOwnProperty.call(versions,next))return;
    if(selected(target.optionValues,'PondVersion')!==next){
      store.setTaskOptionValue(id,target.id,opt('PondVersion'),choose(next));
    }
    const updated={...target.optionValues,[opt('PondVersion')]:choose(next)};
    if(versionVariants(next).length>1){
      setToast('');
      return;
    }
    setToast(strategyProduct(strategyKey(updated))+' · 下次启动生效');
  };
  const selectEdition=(ver:string,next:string)=>{
    const store=useAppStore.getState();
    const current=store.instances.find(i=>i.id===id);
    const target=current?.selectedTasks.find(t=>t.id===task?.id&&isPond(t));
    if(!current||current.isRunning||!target||panel)return;
    const meta=versionVariants(ver).find(v=>v.id===next);
    if(!meta)return;
    if(selected(target.optionValues,'PondVersion')!==ver){
      store.setTaskOptionValue(id,target.id,opt('PondVersion'),choose(ver));
    }
    if(meta.optionKey&&selected(target.optionValues,meta.optionKey)!==next){
      store.setTaskOptionValue(id,target.id,opt(meta.optionKey),choose(next));
    }
    const updated=meta.optionKey
      ? {...target.optionValues,[opt('PondVersion')]:choose(ver),[opt(meta.optionKey)]:choose(next)}
      : {...target.optionValues,[opt('PondVersion')]:choose(ver)};
    setToast(strategyProduct(strategyKey(updated))+' · 下次启动生效');
  };
  const guard=flowHint(flow);
  const elsewhere=instances.some(i=>i.isRunning && i.id!==id);
  const status=live?'巡塘中':elsewhere?'其他任务运行中':guard?'待配置':'就绪';
  const liveLog=live||logView||(!data&&actions.length>0);
  const ready=useMemo(()=>fallbackCards(guard||(live?'正在准备抛竿':pending?'正在读取记录':'等待开始钓鱼'),quality,loop,gpu),[guard,live,pending,quality,loop,gpu]);
  const story=useMemo(()=>data?recap(data):ready,[data,ready]);
  const canShow=liveLog&&actions.length>0;
  // The last two leaves give context below the newest event. They are
  // explicitly labeled metrics and never mixed into the source log.
  const fan=useMemo(()=>{
    if(!canShow)return story;
    const facts:Entry[]=[
      {id:'fact-qty',at:0,title:caught+' 条渔获 · '+casts+' 次抛竿',kind:'stats',raw:'渔获统计',caption:live?'本局数据':'上局数据'},
      {id:'fact-aim',at:0,title:quality,kind:'scan',raw:'策略设置',caption:'当前目标'},
    ];
    return [...(actions.length<3?ready.slice(0,3-actions.length):[]),...actions,...facts];
  },[canShow,story,ready,actions,caught,casts,live,quality]);
  const shown=useMemo(()=>fan.map(entry=>{
    if(entry.caption!==PRODUCT||entry.id.startsWith('recap-'))return entry;
    const previous=!live&&data?.pond_build&&!entry.id.startsWith('guide-');
    return {...entry,caption:previous?versionFromBuild(data?.pond_build):product};
  }),[fan,live,data?.pond_build,product]);
  const focusIndex=canShow?fan.length-3:2;
  const chosen=selectedEvent==null?-1:fan.findIndex(e=>e.id===selectedEvent);
  const index=chosen>=0?chosen:focusIndex;
  const select=(n:number)=>{setPlaying(false);setEvent(n===focusIndex?null:fan[n]?.id??null);};
  // Playback moves through existing entries only. It never talks to the
  // automation service or invents timestamps, and stops on manual navigation.
  const playEnd=canShow?focusIndex:fan.length-1;
  const togglePlay=()=>{
    if(playing){setPlaying(false);return;}
    if(chosen<0||index>=playEnd)setEvent(fan[Math.max(0,playEnd-20)].id);
    setPlaying(true);
  };
  useEffect(()=>{
    if(!playing||live||panel)return;
    const id=window.setTimeout(()=>{
      if(index>=playEnd){setPlaying(false);setEvent(null);}
      else setEvent(fan[index+1].id);
    },2350);
    return ()=>clearTimeout(id);
  },[playing,index,playEnd,fan,live,panel]);
  const toFlow=()=>{if(flow&&!elsewhere)chooseFlow(id);navigateRootPage('main');};
  const setup=()=>{
    if(!flow && hasPreset){
      const fresh=create('SuAutoFish',true,{blank:true});
      applyPreset(fresh,PRESET);chooseFlow(fresh);
    }else toFlow();
  };
  const openSettings=()=>task?setPanel('settings'):setup();
  const inspect=(e:Entry)=>{
    setPlaying(false);
    if(e.id.startsWith('guide-')||e.id==='fact-aim')openSettings();
    else if(e.id.startsWith('recap-')||e.id==='fact-qty')setPanel('report');
    else showDetails(e);
  };
  const title=canShow?live?'实时日志':'上局日志':data?'上局回顾':live?'实时日志':'出发准备';
  const itemStatus=live?'本局':data?'上局':'本局';
  const current=fan[index];
  const ratioCasts=live?(data?.casts??0):casts;
  const ratioCaught=live?(data?.catches??0):caught;
  const showControl=(active&&!!flow&&!!task&&(!guard||live));
  return <section aria-label={PRODUCT} data-testid="su-auto-fish" data-sky={day?'day':'night'} className={'sf-root'+(quiet?' sf-still':'')+(immersive?' sf-full':'')+(live?' sf-live':'')}>
    <div className="sf-sky" aria-hidden="true"/>
    <div className="sf-sparks" aria-hidden="true">{dots.map((style,i)=><i key={i} style={style as CSSProperties}/>)}</div>
    <header className="sf-head">
      <MobileNavTrigger className="sf-mobile-nav"/>
      <img className="sf-avatar" src={portrait} alt="艾莎莎尼" draggable={false}/>
      <div className="sf-brand"><h1 aria-label={product}>SuAutoFish <span>{version}{suffix}</span></h1>
        <div className="sf-source-line">
          <span>MaaPetit 鱼塘钓鱼二次修改版</span>
          <ProjectLink/>
        </div>
      </div>
      <button className="sf-disclosure" title="独立透明置顶窗 · 鼠标点击穿透" aria-label="遮罩与来源说明" onClick={()=>setPanel('source')}>
        <ShieldCheck size={16}/><span>透明置顶窗 · 点击穿透</span>
      </button>
      <div className="sf-navigation">
        <button className="sf-stat-link" onClick={()=>navigateRootPage('statistics')} aria-label="Maa 统计" title="Maa 统计">
          <ChartNoAxesCombined size={16}/><span>Maa 统计</span>
        </button>
        <button className="sf-round sf-day" onClick={toggleDay} title={day?'切换到星夜':'切换到晴昼'} aria-label="切换明暗主题" aria-pressed={day}>
          {day?<Moon/>:<Sun/>}
        </button>
        <button className={'sf-round sf-motion'+(quiet?'':' chosen')} onClick={toggleQuiet} aria-pressed={!quiet} aria-label="扇面动效" title={quiet?'开启动效':'减弱动效'}><Sparkles/></button>
        <button className="sf-round sf-expand" aria-pressed={immersive} title={immersive?'退出沉浸模式':'沉浸模式'} aria-label="沉浸模式" onClick={()=>setImmersive(!immersive)}>{immersive?<Minimize2/>:<Maximize2/>}</button>
        <button className="sf-config" onClick={openSettings} title="策略设置" aria-label="策略设置"><Settings2 size={17}/><span>策略设置</span></button>
        <div className="sf-strategy-selectors" onPointerDownCapture={()=>setToast('')} onKeyDownCapture={()=>setToast('')}>
          <StrategyPicker
            versionKey={versionKey}
            editionKey={variantKey}
            disabled={selectorLocked}
            onSelectVersion={selectVersion}
            onSelectEdition={selectEdition}
          />
        </div>
      </div>
    </header>
    <div className="sf-layout">
      <div className="sf-illustration" aria-hidden="true"/>
      <Tide light={day} still={quiet}/>
      <div className="sf-deck">
        <RecordDisc amount={ratioCaught} casts={ratioCasts} active={live} hasRun={!!data} show={()=>setPanel('report')}/>
        <div className="sf-track">
          <div className="sf-mark" title={connection==='Connected'?'设备已连接':connection==='Connecting'?'连接中':'启动时自动连接'}><span aria-hidden="true">✦</span> 星布谷地 MAA <i/> <b>{status}</b></div>
          <button className="sf-track-name" onClick={openSettings} title="调整钓鱼策略"><strong>SuAutoFish {version}{suffix&&<span className="sf-edition">{suffix}</span>}</strong><ChevronDown size={16}/></button>
          <span className="sf-track-meta">{quality}<i/> {loop?'终点折返':'终点停止'}{(gpu||highSpeed)&&<><i/><Zap size={13}/>{nativeLabel}</>}</span>
          <SourceLink/>
        </div>
      </div>
      <div className="sf-stage">
        <div className="sf-log-head">
          <h2><Activity size={18}/>{title}</h2>
          <div className="sf-log-tools">
            {!live&&(!!data||canShow)&&<button className="sf-text-btn sf-replay" aria-label={playing?'暂停回放':'播放回顾'} title={playing?'暂停回放':'自动回放当前记录'} aria-pressed={playing} onClick={togglePlay}>{playing?<CirclePause size={15}/>:<Play size={13}/>}<span>{playing?'暂停回放':'回放'}</span></button>}
            {data&&!live&&actions.length>0&&<button className="sf-text-btn" onClick={()=>{setPlaying(false);setLogView(!logView);setEvent(null);}}>{logView&&<RotateCcw size={14}/>}{logView?'返回回顾':'浏览日志'}</button>}
            {live&&canShow&&<button className="sf-text-btn" onClick={()=>setEvent(selectedEvent?null:current.id)}>{selectedEvent?<Play size={13}/>:<CirclePause size={14}/>}{selectedEvent?'跟随最新':'暂停跟随'}</button>}
            <button className="sf-text-btn" onClick={()=>showDetails()} aria-label="日志明细" title="日志明细"><ListMusic size={16}/><span>明细</span></button>
          </div>
        </div>
        <Fan key={String(liveLog)+String(canShow)+String(!!data)} items={shown} index={index} select={select} inspect={inspect} active={playing||(live&&chosen<0)} motion={index} still={quiet}/>
        <div aria-live="polite" className="sf-sr">{live?current.title:''}</div>
        {error&&<button onClick={refresh} className="sf-alert">未读到场次，点此重试</button>}
        {!error&&guard&&<button onClick={setup} className="sf-alert">{guard} <ArrowRight size={13}/></button>}
        {!error&&!guard&&data?.fallback&&<button onClick={()=>setPanel('report')} className="sf-alert">该局来自默认账本，未绑定账号</button>}
      </div>
    </div>
    <footer className="sf-bottom">
      <div className="sf-metrics">
        <button type="button" className="sf-metric" onClick={()=>setPanel('report')} title="渔获明细"><span><Fish/>{itemStatus}钓获 <ArrowUpRight size={11}/></span><b key={caught}>{caught}<small>条</small></b></button>
        <div className="sf-metric"><span><Crosshair/>抛竿</span><b>{casts}<small>次</small></b></div>
        <div className="sf-metric"><span><Gauge/>折合时速</span><b>{speed}<small>条/时</small></b></div>
        <div className="sf-metric"><span><Clock3/>{itemStatus}用时</span><b>{clockText(elapsed)}</b></div>
      </div>
      <div className="sf-command">
        {showControl?<><div className="sf-run" ref={setToolbarSlotEl}/>
          <button className={'sf-stop-key'+(keyIssue?' sf-warn':'')} onClick={openSettings} title="修改停止快捷键">{keyIssue?'按键占用':'停止键'} <kbd>{stopCombo}</kbd></button></>:!flow?
          <button className="sf-gold" onClick={setup}>{hasPreset?'新建鱼塘配置':'打开自动流'} <ArrowRight size={16}/></button>:
          !active&&!elsewhere?<button className="sf-gold" onClick={()=>chooseFlow(id)}>切换到{flow.name}</button>:
          <button className="sf-gold" onClick={toFlow}>查看自动流 <ArrowRight size={16}/></button>}
      </div>
    </footer>
    {toast&&<div className="sf-notice" role="status"><Check size={17}/>{toast}</div>}
    {panel&&<Sheet name={panel==='source'?'来源与遮罩说明':panel==='journal'?(!entries.length&&data?'上局记录':'日志明细'):panel==='settings'?'策略设置':itemStatus+'渔获'} close={closePanel}>
      {panel==='source'?<SourceNote/>:panel==='journal'?<Reader entries={entries.length?entries:data?story:entries} summary={!entries.length && !!data} focus={pinned}/>:panel==='settings'&&task&&flow?
        <Settings flow={flow} task={task} toFlow={toFlow} close={closePanel} saved={()=>{closePanel();setToast('已保存到'+flow.name);}}/>
        :<Catches data={data} rate={speed} catches={ratioCaught} casts={ratioCasts}/>}
    </Sheet>}
  </section>;
}
