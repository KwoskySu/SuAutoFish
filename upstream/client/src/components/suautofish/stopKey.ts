import {useSyncExternalStore} from 'react';
import type { HotkeySettings } from '@/types/config';
export const DEFAULT_STOP='F11';
const pref='suaf-stop-key-v1';
const change='suaf-stop-changed';
let fallback:string|undefined;

const format=/^(?:Ctrl\+)?(?:Alt\+)?(?:Shift\+)?(?:F(?:[1-9]|1[0-9]|2[0-4])|[A-Z0-9])$/;
export function validKey(v:string) {
  return format.test(v) && (v.includes('+')||v.startsWith('F')&&v.length>1) && v!=='Alt+F4';
}
export function conflict(key:string,keys:HotkeySettings,mapKey?:string) {
  if(!validKey(key))return '请选择功能键或带修饰键的字母、数字组合。';
  const match=(v:string)=>v.trim().toLowerCase()===key.toLowerCase();
  if(match(keys.startTasks||'F10'))return '这个组合是 Maa 的开始键，请换一个。';
  if(match(keys.toggleDialogue||'F9'))return '与常驻辅助热键冲突，请换一个。';
  if(mapKey && match(mapKey))return '与小地图编辑热键冲突，请换一个。';
  return '';
}

export function fromKey(e:Pick<KeyboardEvent,'key'|'code'|'ctrlKey'|'altKey'|'shiftKey'|'metaKey'>){
  if(['Control','Alt','Shift','Meta'].includes(e.key))return null;
  if(e.metaKey)return '';
  const primary=/^Key[A-Z]$/.test(e.code)?e.code.slice(3):
    /^Digit[0-9]$/.test(e.code)?e.code.slice(5):e.key.toUpperCase();
  return [e.ctrlKey&&'Ctrl',e.altKey&&'Alt',e.shiftKey&&'Shift',primary].filter(Boolean).join('+');
}

export function stopKey(){
  if(fallback)return fallback;
  try{const key=localStorage.getItem(pref);return key && validKey(key)?key:DEFAULT_STOP;}
  catch{return DEFAULT_STOP;}
}
export function changeKey(value:string) {
  if(!validKey(value))return false;
  let saved=false;
  try{localStorage.setItem(pref,value);fallback=undefined;saved=true;}
  catch{fallback=value;}
  window.dispatchEvent(new Event(change));
  return saved;
}
function subscribe(callback:()=>void){
  window.addEventListener(change,callback);
  window.addEventListener('storage',callback);
  return ()=>{window.removeEventListener(change,callback);window.removeEventListener('storage',callback);};
}
export function useStopKey(){
  return useSyncExternalStore(subscribe,stopKey,()=>DEFAULT_STOP);
}

