import type { FishingDayDoc, FishingSessionEntry } from '../FishingReportPanel';
import { PRODUCT, STRATEGY } from './flow';

const storedProduct = (s:FishingSessionEntry)=>{
  const tag=s.meta?.su_auto_fish;
  return (tag===PRODUCT||tag==='SuAutoFish 0.1.7Oizys'||tag==='SuAutoFish 0.1.6Morpheus'||tag==='SuAutoFish 0.1.6Hypnos'||tag==='SuAutoFish 0.1.6Erebos'||tag==='SuAutoFish 0.1.5Demeter'||tag==='SuAutoFish 0.1.5Cronus'||tag==='SuAutoFish 0.1.5 Aphrodite'||tag==='SuAutoFish 0.1.4'||tag==='SuAutoFish 0.1.3'||tag==='SuAutoFish 0.1.2') ? tag:'';
};
export function isSuSession(s:FishingSessionEntry) {
  return s.mode==='inland_lake' && (s.meta?.cast_strategy===STRATEGY || !!storedProduct(s));
}
export function sessionLabel(s:FishingSessionEntry) {
  return isSuSession(s) ? storedProduct(s)||'SuAutoFish · 塘线历史':'';
}
const count=(value?:number)=>Number.isFinite(value)?Math.max(0,value??0):0;

// A subset of the actual native lake sessions, never an additional game mode.
// Aggregate via the underlying sums so a short run cannot skew the hourly rate.
export function suSessions(sessions:readonly FishingSessionEntry[]) {
  let catches=0,casts=0,seconds=0,diagonals=0,active=0;
  const found=new Map<string,FishingSessionEntry>();
  for(const entry of sessions)if(isSuSession(entry)){
    const id=entry.session_id||entry.id||entry.started_at;
    const old=found.get(id);
    if(!old||(entry.updated_at??entry.started_at)>=(old.updated_at??old.started_at))found.set(id,entry);
  }
  for(const s of found.values()){
    catches+=count(s.catches);casts+=count(s.casts);seconds+=count(s.duration_secs);
    if(s.status==='running')active++;
    if(typeof s.meta?.pond_diag_steps==='number')diagonals+=count(s.meta.pond_diag_steps);
  }
  return {sessions:[...found.values()],catches,casts,seconds,diagonals,active,
    rate:casts?Math.min(100,catches*100/casts).toFixed(1)+'%':'—',
    cph:seconds?(catches*3600/seconds).toFixed(1):'—'};
}
export function suDay(day?:FishingDayDoc):FishingDayDoc|undefined {
  if(!day)return undefined;
  const a=suSessions(day.sessions??[]);
  const fish:Record<string,number>=Object.create(null);
  const radiant_fish:Record<string,number>=Object.create(null);
  let radiant=0,unknown=0;
  for(const entry of a.sessions){
    for(const [k,v] of Object.entries(entry.fish??{}))fish[k]=(fish[k]??0)+count(v);
    for(const [k,v] of Object.entries(entry.radiant_fish??{}))radiant_fish[k]=(radiant_fish[k]??0)+count(v);
    radiant+=count(entry.radiant_catches);unknown+=count(entry.unidentified_catches);
  }
  return {fish,radiant_fish,fish_rarity:day.fish_rarity,sessions:a.sessions,summary:{
    catches:a.catches,casts:a.casts,sessions:a.sessions.length,duration_secs:a.seconds,
    radiant_catches:radiant,unidentified_catches:unknown,
  }};
}

