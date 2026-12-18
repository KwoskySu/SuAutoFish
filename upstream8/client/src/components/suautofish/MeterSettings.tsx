import { useState } from 'react';
import { Cast, Check, Eye, Monitor, AlignHorizontalSpaceAround } from 'lucide-react';
import {meterItems, positions, type MeterPrefs} from './meter';
import {useMeter} from './useMeter';
import {strategyProduct} from './flow';
import {MeterBody} from './SuHud';

export function MeterSettings({strategy}:{strategy:string}){
  const [p,save]=useMeter();
  const [note,setNote]=useState('');
  const change=(patch:Partial<MeterPrefs>)=>{
    const next={...p,...patch};
    if(!meterItems.some(([key])=>next[key])){
      setNote('至少保留一项，或直接关闭游戏遮罩。');
      return;
    }
    setNote(save(next)?'':'设置仅在本次打开期间有效。');
  };
  return <div className="sf-scroll sf-meter-settings">
    <button type="button" className="sf-setting" role="switch" aria-label="显示游戏遮罩" aria-checked={p.enabled} onClick={()=>change({enabled:!p.enabled})}>
      <span><Monitor/>显示游戏遮罩</span>
      <span className="sf-switch"><i/></span>
    </button>
    <p className="sf-hint">仅在塘线加速运行时显示，结束后自动隐藏。鼠标点击会穿透遮罩。</p>
    <button type="button" className="sf-setting" role="switch" aria-label="远程软件可见" aria-checked={p.remoteVisible} onClick={()=>change({remoteVisible:!p.remoteVisible})}>
      <span><Cast/>远程软件可见</span>
      <span className="sf-switch"><i/></span>
    </button>
    <p className="sf-hint">默认开启，允许 ToDesk、向日葵、Parsec 等远程桌面显示悬浮窗；如遇桌面截图干扰识别可关闭。</p>
    <div className="sf-hud-demo" aria-label="遮罩示例">
      <div className="sf-demo-caption">效果预览 · 示例数据</div>
      {p.enabled?<MeterBody settings={p} values={{product:strategyProduct(strategy),catches:32,settled:34,speed:'205.7',rate:'94.1%',brief:'第 34 竿 · 钓获 马口鱼'}} opacity={p.opacity/100}/>:<span className="sf-hud-off">已关闭游戏遮罩</span>}
    </div>
    <h3><Eye/>显示内容</h3>
    <div className="sf-choices">
      {meterItems.map(([key,label])=>
        <button key={key} type="button" role="checkbox" aria-label={label} aria-checked={p[key]} onClick={()=>change({[key]:!p[key]})}>
          <span>{p[key]&&<Check size={13} strokeWidth={3}/>}</span>{label}
        </button>
      )}
    </div>
    <p className="sf-hint">成功率 = 成功收竿 ÷ 已结算竿次。首竿结算前显示「—」。</p>
    <h3><AlignHorizontalSpaceAround/>游戏窗口位置</h3>
    <div className="sf-segment">{(Object.keys(positions) as (keyof typeof positions)[]).map(pos=>
      <button type="button" key={pos} aria-pressed={p.position===pos} onClick={()=>change({position:pos})}>{positions[pos]}</button>)}
    </div>
    <label className="sf-opacity">
      <span>背景不透明度</span><input type="range" min="50" max="100" value={p.opacity} aria-label="背景不透明度" onChange={e=>change({opacity:Number(e.target.value)})}/><b>{p.opacity}%</b>
    </label>
    <p className={note?'sf-error':'sf-note'} role="status">{note||'遮罩设置即时保存，运行中也能修改。'}</p>
  </div>;
}


