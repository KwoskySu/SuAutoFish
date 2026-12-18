import type { Instance, OptionValue, SelectedTask } from '@/types/interface';
import { isTaskSelectedForRun } from '@/utils/taskRunFilter';

export const PRODUCT = 'SuAutoFish 0.1.7Praxidike';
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


export const versions:Record<string,string>={v017:'0.1.7',v016:'0.1.6',v015:'0.1.5',v014:'0.1.4',v013:'0.1.3',v012:'0.1.2'};
export function strategyVersion(options:Values) {
  const value=selected(options,'PondVersion','v015');
  return Object.prototype.hasOwnProperty.call(versions,value) ? value : 'v015';
}
export const enhancedGpu=(options:Values)=>strategyVersion(options)!=='v012'&&on(options,'PondPlusGpuOptimized');
export function changeGpu(key:string,value:boolean):Values {
  const next:Values={[opt(key)]:toggle(value)};
  if(key==='PondPlusGpuOptimized' && value) next[opt('PondPlusGpu')]=toggle(true);
  if(key==='PondPlusGpu' && !value) next[opt('PondPlusGpuOptimized')]=toggle(false);
  return next;
}

export interface VariantMeta {
  id: string;
  letter: string;
  label: string;
  optionKey?: 'PondEdition017' | 'PondEdition016' | 'PondEdition';
}
export const editions017:Record<string,string>={praxidike:'Praxidike',oizys:'Oizys'};
export const editions016:Record<string,string>={erebos:'Erebos',hypnos:'Hypnos',morpheus:'Morpheus'};
export const editions:Record<string,string>={aphrodite:'Aphrodite',cronus:'Cronus',demeter:'Demeter'};
export const VARIANTS_BY_VERSION:Record<string,readonly VariantMeta[]>={
  v017:[
    {id:'praxidike',letter:'P',label:'Praxidike',optionKey:'PondEdition017'},
    {id:'oizys',letter:'O',label:'Oizys',optionKey:'PondEdition017'},
  ],
  v016:[
    {id:'erebos',letter:'E',label:'Erebos',optionKey:'PondEdition016'},
    {id:'hypnos',letter:'H',label:'Hypnos',optionKey:'PondEdition016'},
    {id:'morpheus',letter:'M',label:'Morpheus',optionKey:'PondEdition016'},
  ],
  v015:[
    {id:'aphrodite',letter:'A',label:'Aphrodite',optionKey:'PondEdition'},
    {id:'cronus',letter:'C',label:'Cronus',optionKey:'PondEdition'},
    {id:'demeter',letter:'D',label:'Demeter',optionKey:'PondEdition'},
  ],
  v014:[{id:'olympian',letter:'O',label:'Olympian'}],
  v013:[{id:'titan',letter:'T',label:'Titan'}],
  v012:[{id:'primordial',letter:'P',label:'Primordial'}],
};
export function versionVariants(versionKey:string):readonly VariantMeta[] {
  return Object.prototype.hasOwnProperty.call(VARIANTS_BY_VERSION,versionKey) ? VARIANTS_BY_VERSION[versionKey] : [];
}
export function strategyEdition017(o:Values) {
  const chosen=selected(o,'PondEdition017','praxidike');
  return chosen==='oizys' ? 'oizys' : 'praxidike';
}
export function strategyEdition016(o:Values) {
  const chosen=selected(o,'PondEdition016','erebos');
  return chosen==='hypnos'||chosen==='morpheus' ? chosen : 'erebos';
}
export function strategyEdition(o:Values) {
  const chosen=selected(o,'PondEdition','aphrodite');
  return chosen==='demeter'||chosen==='cronus' ? chosen : 'aphrodite';
}
export function activeVariantId(o:Values) {
  const version=strategyVersion(o);
  if(version==='v017')return strategyEdition017(o);
  if(version==='v016')return strategyEdition016(o);
  if(version==='v015')return strategyEdition(o);
  if(version==='v014')return 'olympian';
  if(version==='v013')return 'titan';
  if(version==='v012')return 'primordial';
  return '';
}
// Use an explicit edition ID. Versions with lettered variants share a major number,
// so the number alone cannot identify the running code or a historical session.
export function strategyKey(o:Values) {
  const version=strategyVersion(o);
  if(version==='v017')return 'v017_'+strategyEdition017(o);
  if(version==='v016')return 'v016_'+strategyEdition016(o);
  if(version!=='v015')return version;
  const edition=strategyEdition(o);
  return edition==='aphrodite' ? version : 'v015_'+edition;
}
export function strategyProduct(key?:string) {
  if(key==='v017_praxidike'||key==='v017')return 'SuAutoFish 0.1.7Praxidike';
  if(key==='v017_oizys')return 'SuAutoFish 0.1.7Oizys';
  if(key==='v016_morpheus')return 'SuAutoFish 0.1.6Morpheus';
  if(key==='v016_hypnos')return 'SuAutoFish 0.1.6Hypnos';
  if(key==='v016_erebos')return 'SuAutoFish 0.1.6Erebos';
  if(key==='v015_demeter')return 'SuAutoFish 0.1.5Demeter';
  if(key==='v015_cronus')return 'SuAutoFish 0.1.5Cronus';
  if(key==='v015')return 'SuAutoFish 0.1.5 Aphrodite';
  return key && Object.prototype.hasOwnProperty.call(versions,key) ? 'SuAutoFish '+versions[key] : '';
}
export function versionFromBuild(build?:string) {
  switch(build) {
    case '塘线 1.4.1': return strategyProduct('v017_praxidike');
    case '塘线 1.4.0': return strategyProduct('v017_oizys');
    case '塘线 1.3.2': return strategyProduct('v016_morpheus');
    case '塘线 1.3.1': return strategyProduct('v016_hypnos');
    case '塘线 1.3.0': return strategyProduct('v016_erebos');
    case '塘线 1.2.8':
    case '塘线 1.2.7': return strategyProduct('v015_demeter');
    case '塘线 1.2.6': return strategyProduct('v015_cronus');
    case '塘线 1.2.5': return strategyProduct('v015');
    case '塘线 1.2.4': return strategyProduct('v014');
    case '塘线 1.2.3': return strategyProduct('v013');
    case '塘线 1.2.2': return strategyProduct('v012');
    default: return '';
  }
}
