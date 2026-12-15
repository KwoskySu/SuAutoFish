import {useEffect,useState} from 'react';
import {changedEvent,loadMeter,normalizeMeter,meterStoreKey,persistMeter,type MeterPrefs} from './meter';

export function useMeter() {
  const [prefs,setPrefs]=useState(loadMeter);
  useEffect(()=>{
    const changed=(event:Event)=>setPrefs(normalizeMeter((event as CustomEvent<MeterPrefs>).detail));
    const storage=(event:StorageEvent)=>{if(event.key===meterStoreKey)setPrefs(loadMeter());};
    window.addEventListener(changedEvent,changed);
    window.addEventListener('storage',storage);
    return ()=>{
      window.removeEventListener(changedEvent,changed);
      window.removeEventListener('storage',storage);
    };
  },[]);
  return [prefs,persistMeter] as const;
}

