import {useEffect,useState} from 'react';
import {Keyboard,RotateCcw} from 'lucide-react';
import { useAppStore } from '@/stores/appStore';
import { changeKey,conflict,DEFAULT_STOP,fromKey,useStopKey } from './stopKey';

export function Hotkey(){
  const key=useStopKey();
  const [recording,record]=useState(false);
  const [note,setNote]=useState('');
  const keys=useAppStore(s=>s.hotkeys);
  const map=useAppStore(s=>s.minimapSettings.editHotkey);
  const globalError=useAppStore(s=>s.globalHotkeyError);
  const warning=conflict(key,keys,map)||(globalError?.combo===key?'此按键被占用，窗口外不可用，请换一个组合。':'');
  useEffect(()=>{
    if(!recording)return;
    const root=document.documentElement;
    root.dataset.maapetitKeyCapture='active';
    const end=()=>record(false);
    const capture=(e:KeyboardEvent)=>{
      e.preventDefault();e.stopImmediatePropagation();
      if(e.repeat)return;
      if(e.key==='Escape'){setNote('');end();return;}
      const combo=fromKey(e);
      if(combo===null)return;
      const bad=conflict(combo,keys,map);
      if(bad){setNote(bad);return;}
      setNote(changeKey(combo)?'已保存 '+combo+'，仅在 SuAutoFish 运行时全局生效。':'仅本次打开有效。');
      end();
    };
    window.addEventListener('keydown',capture,true);
    window.addEventListener('blur',end);
    return ()=>{
      root.dataset.maapetitKeyCapture=String(Date.now()+350);
      window.removeEventListener('keydown',capture,true);
      window.removeEventListener('blur',end);
    };
  },[recording,keys,map]);
  return <div className="sf-hotkey">
    <div className="sf-setting">
      <span><Keyboard/>停止快捷键</span>
      <div className="sf-keyset">
        <button type="button" className="sf-key" aria-label="修改停止快捷键" aria-pressed={recording}
          onClick={()=>{setNote('');record(!recording);}}>{recording?'请按新组合…':key}</button>
        <button type="button" className="sf-text-icon" aria-label="恢复 F11" title="恢复 F11" disabled={key===DEFAULT_STOP&&!recording}
          onClick={()=>{record(false);const err=conflict(DEFAULT_STOP,keys,map); if(!err)changeKey(DEFAULT_STOP);setNote(err||'已恢复 F11');}}><RotateCcw size={15}/></button>
      </div>
    </div>
    <p role="status" className={'sf-hint'+(warning?' sf-warn':'')}>{note||warning||(recording?'按功能键或组合键，Esc 取消。':'点击按键即可修改，自动保存。仅在本策略运行时全局生效。')}</p>
  </div>;
}

