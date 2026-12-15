import type { Instance, OptionValue, SelectedTask } from '@/types/interface';
import { isTaskSelectedForRun } from '@/utils/taskRunFilter';

export const PRODUCT = 'SuAutoFish 0.1.4';
export const STRATEGY = 'pond_flick_plus';
export const PRESET = 'PondFlickPlus';
export const opt = (key: string) => 'InlandLakeFishing_' + key;
export type Values = Record<string, OptionValue>;
export const choose = (caseName: string): OptionValue => ({ type: 'select', caseName });
export const toggle = (value: boolean): OptionValue => ({ type: 'switch', value });
export const fields = (values: Record<string, string>): OptionValue => ({ type: 'input', values });

export function selected(options: Values, key: string, fallback='') {
  const v=options[opt(key)];
  return v?.type==='select' ? v.caseName : fallback;
}
export function on(options: Values, key: string, fallback=false) {
  const v=options[opt(key)];
  return v?.type==='switch' ? v.value : fallback;
}
export function input(options: Values, key: string, name: string, fallback='') {
  const v=options[opt(key)];
  return v?.type==='input' ? (v.values[name] ?? fallback) : fallback;
}
export function isPond(task: SelectedTask) {
  return task.taskName==='fishing_inland_lake' && selected(task.optionValues,'CastStrategy')===STRATEGY;
}
export function pondTask(i?: Instance | null) {
  return i?.selectedTasks.find(t=>isPond(t) && isTaskSelectedForRun(t)) ?? i?.selectedTasks.find(isPond);
}
export function onlyPond(i?: Instance | null) {
  const enabled=i?.selectedTasks.filter(isTaskSelectedForRun) ?? [];
  return enabled.length===1 && isPond(enabled[0]);
}
export function targetFlow(instances: Instance[], active: string|null) {
  const pond=instances.filter(i=>pondTask(i));
  return pond.find(i=>i.isRunning) ??
    pond.find(i=>i.id===active && onlyPond(i)) ??
    pond.find(i=>i.name.replace(/\s/g,'')==='配置2' && onlyPond(i)) ??
    pond.find(onlyPond) ?? pond.find(i=>i.id===active) ?? pond[0];
}
export function flowHint(i?: Instance | null) {
  const task=pondTask(i);
  if (!task) return '未找到甩狙·塘线加速';
  if (!isTaskSelectedForRun(task)) return '此配置的鱼塘任务已关闭';
  if (!onlyPond(i)) return '该配置还勾选了其他任务，请在自动流中运行';
  return '';
}
export function validate(o: Values) {
  const n=input(o,'NoCatchStop','minutes','5');
  if(!/^(?:0|[1-9][0-9]{0,2})$/.test(n)) return '无鱼停止时间请填 0 至 999 分钟，0 表示不限制。';
  if(on(o,'CustomStop')) {
    const limits=['target_catches','max_duration_minutes'].map(k=>input(o,'CustomStopLimits',k).trim());
    if(!limits.some(Boolean) || limits.some(l=>l!=='' && !/^[1-9][0-9]*$/.test(l))) return '至少设置一个停止条件，条数和分钟数需为正整数。';
  }
  if(on(o,'AutoClaimFootprints') && selected(o,'AutoClaimFootprintsMode')==='scheduled' &&
    !/^(?:[01]?\d|2[0-3]):[0-5]\d$/.test(input(o,'AutoClaimFootprintsTime','time','05:50').trim())) return '请填写有效的领足迹时间。';
  const hours=['sunrise','sunset'].map((k,j)=>input(o,'SunHours',k,j?'16:00':'07:00').trim());
  if(hours.some(v=>!/^([01]?\d|2[0-3])(:[0-5]\d)?$/.test(v))) return '请检查日出和日落时间。';
  if(hours[0]===hours[1]) return '日出和日落时间不能相同。';
  if(on(o,'IntervalNotify') && !/^[1-9][0-9]{0,3}$/.test(input(o,'IntervalMinutes','minutes','30'))) return '通知间隔请填 1 至 9999 分钟。';
  return '';
}
export const qualityNames: Record<string,string> = {all:'全部鱼影',gold_priority:'金边优先',gold_only:'只钓金边'};
export const clockText=(seconds:number)=>{
  const s=Math.max(0,Math.floor(seconds));
  return [s/3600,(s/60)%60,s%60].map(x=>String(Math.floor(x)).padStart(2,'0')).join(':');
};
export function displayTime(stamp: number) {
  if(!stamp || !Number.isFinite(stamp))return '';
  return new Date(stamp).toLocaleTimeString('zh-CN',{hour12:false,hour:'2-digit',minute:'2-digit',second:'2-digit'});
}


export const versions:Record<string,string>={v014:'0.1.4',v013:'0.1.3',v012:'0.1.2'};
export function strategyVersion(options:Values) {
  const value=selected(options,'PondVersion','v014');
  return value==='v013'||value==='v012'?value:'v014';
}
export const enhancedGpu=(options:Values)=>strategyVersion(options)!=='v012'&&on(options,'PondPlusGpuOptimized');
export function changeGpu(key:string,value:boolean):Values {
  const next:Values={[opt(key)]:toggle(value)};
  if(key==='PondPlusGpuOptimized' && value) next[opt('PondPlusGpu')]=toggle(true);
  if(key==='PondPlusGpu' && !value) next[opt('PondPlusGpuOptimized')]=toggle(false);
  return next;
}

export const versionFromBuild=(build?:string) =>
  build==='塘线 1.2.2'?'SuAutoFish 0.1.2':build==='塘线 1.2.3'?'SuAutoFish 0.1.3':PRODUCT;
