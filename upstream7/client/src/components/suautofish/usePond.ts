import {useEffect,useState} from 'react';
import {invoke} from '@tauri-apps/api/core';
import {isTauri} from '@/utils/paths';
import type {Snapshot} from './journal';

// Only refresh while the page is visible, never overlap requests. A new run
// must never inherit the previous run's totals, even during the first cast.
export function usePond(flowId:string, running:boolean,taskId:number|null,since:number|null) {
  const key=flowId+'-'+String(running)+'-'+String(taskId);
  const [state,setState]=useState<{key:string;data:Snapshot|null;error:boolean}>({key:'',data:null,error:false});
  const [refreshToken,refresh]=useState(0);
  useEffect(()=>{
    if(!flowId||!isTauri())return;
    let closed=false,busy=false;
    const read=async()=>{
      if(closed||busy||document.hidden)return;
      busy=true;
      try {
        const data=await invoke<Snapshot|null>('su_auto_fish_snapshot',{taskId:running?taskId:null,running,since:running?since:null});
        if(!closed)setState({key,data,error:false});
      } catch {
        if(!closed)setState(old=>({key,data:old.key===key?old.data:null,error:true}));
      } finally {busy=false;}
    };
    void read();
    const tid=running?window.setInterval(read,2750):window.setTimeout(read,1550);
    document.addEventListener('visibilitychange',read);
    return ()=>{closed=true;window.clearTimeout(tid);document.removeEventListener('visibilitychange',read);};
  },[key,flowId,running,taskId,since,refreshToken]);
  return {data:state.key===key?state.data:null,error:state.key===key&&state.error,
    pending:!!flowId && isTauri() && state.key!==key,refresh:()=>refresh(v=>v+1)};
}

export function useClock(running:boolean) {
  const [now,tick]=useState(Date.now);
  useEffect(()=>{
    if(!running)return;
    const update=()=>{if(!document.hidden)tick(Date.now());};
    update();
    const id=window.setInterval(update,1000);
    return ()=>clearInterval(id);
  },[running]);
  return now;
}
export function usePreference(name:string) {
  const [flag,set]=useState(()=>{try{return localStorage.getItem('suaf-'+name)==='1';}catch{return false;}});
  return [flag,()=>{try{localStorage.setItem('suaf-'+name,flag?'0':'1');}catch{/* optional */}set(!flag);}] as const;
}

