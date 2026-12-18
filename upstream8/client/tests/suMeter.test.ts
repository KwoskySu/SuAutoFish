import {describe,expect,it} from 'vitest';
import {normalizeMeter,meterValues,activePond,shortLine,DEFAULT_METER} from '@/components/suautofish/meter';
import {conflict,fromKey,validKey} from '@/components/suautofish/stopKey';
import {recap,type Snapshot} from '@/components/suautofish/journal';
import {isSuSession,sessionLabel,suSessions,suDay} from '@/components/suautofish/stats';
import type {FishingSessionEntry} from '@/components/FishingReportPanel';
import type {Instance,SelectedTask} from '@/types/interface';
const stamp=Date.parse('2026-12-15T15:12:30+08:00');
const ts=new Date(stamp).toISOString();
const task=(name:string):SelectedTask=>({id:name,taskName:'fishing_inland_lake',enabled:true,expanded:false,
  optionValues:{InlandLakeFishing_CastStrategy:{type:'select',caseName:name}}});
const flow:Instance={id:'a',name:'配置 2',selectedTasks:[task('pond_flick_plus')],isRunning:true};
const session:Snapshot={status:'running',started_at:ts,updated_at:ts,casts:10,catches:8,duration_secs:120,fallback:false};
const native=(id:string,casts:number,catches:number,duration_secs:number,tagged=true):FishingSessionEntry=>({
  id,session_id:id,started_at:ts,mode:'inland_lake',status:'completed',casts,catches,duration_secs,gold_catches:0,
  new_catches:0,unidentified_catches:0,eats:0,escaped:0,timeouts:0,red_pauses:0,record_harvest:true,
  fish:{'鲤鱼':catches},meta:{cast_strategy:'pond_flick_plus',pond_build:'塘线 1.2.2',...(tagged?{su_auto_fish:'SuAutoFish 0.1.2'}:{})},
});
describe('SuAutoFish live meter',()=>{
  it('starts empty and never treats the first line in the water as a failure',()=>{
    expect(meterValues(null,stamp)).toMatchObject({catches:0,rate:'—',speed:'0.0'});
    expect(meterValues({...session,casts:0,catches:0},stamp)).toMatchObject({rate:'—'});
    expect(meterValues(session,stamp,'第 11 竿 · 已抛竿，等待咬钩',stamp)).toMatchObject({catches:8,settled:10,speed:'240.0',rate:'80.0%'});
  });
  it('uses the running build over the selection and accepts only known labels',()=>{
    expect(normalizeMeter({brief:false}).version).toBe(true);
    expect(meterValues(null,stamp,'',0,'v017_praxidike').product).toBe('SuAutoFish 0.1.7Praxidike');
    expect(meterValues({...session,pond_build:'塘线 1.4.1'},stamp,'',0,'v015_cronus').product).toBe('SuAutoFish 0.1.7Praxidike');
    expect(recap({...session,pond_build:'塘线 1.4.1'})[0].caption).toBe('SuAutoFish 0.1.7Praxidike');
    expect(meterValues(null,stamp,'',0,'v017_oizys').product).toBe('SuAutoFish 0.1.7Oizys');
    expect(meterValues({...session,pond_build:'塘线 1.4.0'},stamp,'',0,'v015_cronus').product).toBe('SuAutoFish 0.1.7Oizys');
    expect(recap({...session,pond_build:'塘线 1.4.0'})[0].caption).toBe('SuAutoFish 0.1.7Oizys');
    expect(meterValues(null,stamp,'',0,'v016_erebos').product).toBe('SuAutoFish 0.1.6Erebos');
    expect(meterValues(null,stamp,'',0,'v016_hypnos').product).toBe('SuAutoFish 0.1.6Hypnos');
    expect(meterValues(null,stamp,'',0,'v016_morpheus').product).toBe('SuAutoFish 0.1.6Morpheus');
    expect(meterValues({...session,pond_build:'塘线 1.3.0'},stamp,'',0,'v015_cronus').product).toBe('SuAutoFish 0.1.6Erebos');
    expect(meterValues({...session,pond_build:'塘线 1.3.1'},stamp,'',0,'v015_cronus').product).toBe('SuAutoFish 0.1.6Hypnos');
    expect(meterValues({...session,pond_build:'塘线 1.3.2'},stamp,'',0,'v015_cronus').product).toBe('SuAutoFish 0.1.6Morpheus');
    expect(recap({...session,pond_build:'塘线 1.3.0'})[0].caption).toBe('SuAutoFish 0.1.6Erebos');
    expect(recap({...session,pond_build:'塘线 1.3.1'})[0].caption).toBe('SuAutoFish 0.1.6Hypnos');
    expect(recap({...session,pond_build:'塘线 1.3.2'})[0].caption).toBe('SuAutoFish 0.1.6Morpheus');
    expect(meterValues(null,stamp,'',0,'v015').product).toBe('SuAutoFish 0.1.5 Aphrodite');
    expect(meterValues(null,stamp,'',0,'v015_demeter').product).toBe('SuAutoFish 0.1.5Demeter');
    expect(meterValues({...session,pond_build:'塘线 1.2.7'},stamp,'',0,'v015_cronus').product).toBe('SuAutoFish 0.1.5Demeter');
    expect(meterValues({...session,pond_build:'塘线 1.2.8'},stamp,'',0,'v015_cronus').product).toBe('SuAutoFish 0.1.5Demeter');
    expect(recap({...session,pond_build:'塘线 1.2.7'})[0].caption).toBe('SuAutoFish 0.1.5Demeter');
    expect(recap({...session,pond_build:'塘线 1.2.8'})[0].caption).toBe('SuAutoFish 0.1.5Demeter');
    expect(meterValues(null,stamp,'',0,'v015_cronus').product).toBe('SuAutoFish 0.1.5Cronus');
    expect(meterValues({...session,pond_build:'塘线 1.2.6'},stamp,'',0,'v015').product).toBe('SuAutoFish 0.1.5Cronus');
    expect(meterValues({...session,pond_build:'塘线 1.2.5'},stamp,'',0,'v015_cronus').product).toBe('SuAutoFish 0.1.5 Aphrodite');
    for(const v of [2,3,4,5]){
      const expected='SuAutoFish 0.1.'+v+(v===5?' Aphrodite':'');
      expect(meterValues({...session,pond_build:'塘线 1.2.'+v},stamp,'',0,'v013').product).toBe(expected);
    }
    expect(meterValues({...session,pond_build:'塘线 UID:12345678'},stamp).product).not.toContain('UID');
    expect(meterValues(null,stamp,'',0,'__proto__').product).toContain('确认策略');
  });
  it('shows a short window rate without publishing the detailed log',()=>{
    expect(shortLine(stamp,'巡塘分段 · 近 30.0 分钟钓获 100/105 条，折合 200.0 条/小时，成功率 95.2%，取消 2 次。')?.text).toBe('30.0 分钟 · 200.0 条/时');
    expect(shortLine(stamp,'塘线计时 · 耗时 100 毫秒')).toBeNull();
  });
  it('interpolates running time only for a live session',()=>{
    expect(meterValues(session,stamp+24000).speed).toBe('200.0');
    expect(meterValues({...session,status:'stopped'},stamp+24000).speed).toBe('240.0');
  });
  it('uses the latest meaningful line, no private text or aim flood',()=>{
    const logs=[{timestamp:stamp,message:'第 10 竿成功收竿（鲤鱼）。'},{timestamp:stamp+100,message:'瞄准[微调] 落点 miss'}];
    expect(meterValues({...session,logs},stamp+200).brief).toBe('第 10 竿 · 钓获 鲤鱼');
    expect(meterValues({...session,logs},stamp+200,'开始收线',stamp+200).brief).toBe('开始收线');
    for(const bad of ['鱼塘 UID:12345678','已完成第 12 轮烹饪','鱼塘账号 123','鱼塘 token','钓鱼 hwnd=888','鱼塘路径 C:/files'])expect(shortLine(stamp,bad)).toBeNull();
  });
  it('accepts every nonempty field combination and never enables a blank window',()=>{
    for(let n=1;n<32;n++){
      const fields={caught:!!(n&1),speed:!!(n&2),rate:!!(n&4),brief:!!(n&8),version:!!(n&16)};
      expect(normalizeMeter(fields)).toMatchObject(fields);
    }
    expect(normalizeMeter({caught:false,speed:false,rate:false,brief:false,version:false}).caught).toBe(true);
    expect(normalizeMeter({enabled:false,position:'bottom-left',opacity:20})).toMatchObject({enabled:false,position:'top-center',opacity:50});
    expect(DEFAULT_METER.remoteVisible).toBe(true);
    expect(normalizeMeter({}).remoteVisible).toBe(true);
    expect(normalizeMeter({remoteVisible:false}).remoteVisible).toBe(false);
    expect(normalizeMeter(null)).toEqual(DEFAULT_METER);
  });
  it('selects the currently running pond, not assist or other queued jobs',()=>{
    expect(activePond([flow],{})).toEqual({flow:'a',task:'pond_flick_plus'});
    expect(activePond([{...flow,isRunning:false}],{})).toBeNull();
    const mixed={...flow,selectedTasks:[task('flick_cast'),...flow.selectedTasks]};
    expect(activePond([mixed],{})).toBeNull();
    expect(activePond([mixed],{a:{flick_cast:'running',pond_flick_plus:'pending'}})).toBeNull();
    expect(activePond([mixed],{a:{flick_cast:'succeeded',pond_flick_plus:'running'}})).toMatchObject({flow:'a'});
    expect(activePond([flow],{a:{pond_flick_plus:'succeeded'}})).toBeNull();
  });
});
describe('SuAutoFish stop registration',()=>{
  const keys={startTasks:'F10',stopTasks:'F11',toggleDialogue:'F9'};
  it('rejects collisions and reserves typing/navigation for the game',()=>{
    for(const v of ['F10','F9','Alt+M','Alt+F4','Space','Shift','Escape','W'])expect(conflict(v,keys,'Alt+M')).toBeTruthy();
    for(const v of ['F8','F11','Ctrl+Shift+K','Alt+7'])expect(conflict(v,keys,'Alt+M')).toBe('');
    expect(validKey('Ctrl+Ctrl+F8')).toBe(false);
  });
  it('normalizes modifier order and physical keys',()=>{
    expect(fromKey({key:'k',code:'KeyK',ctrlKey:true,altKey:false,shiftKey:true,metaKey:false})).toBe('Ctrl+Shift+K');
    expect(fromKey({key:'Shift',code:'ShiftLeft',ctrlKey:false,altKey:false,shiftKey:true,metaKey:false})).toBeNull();
  });
});
describe('Maa statistics integration',()=>{
  it('uses the product for the first caption even on an old algorithm run',()=>{
    expect(recap({...session,pond_build:'塘线 1.2.2'})[0].caption).toBe('SuAutoFish 0.1.2');
  });
  it('is a subset of inland_lake; ordinary pond and sea remain separate',()=>{
    const a=native('a',1,1,40),b=native('b',2,0,20,false);
    const c={...a,id:'c',session_id:'c',meta:{cast_strategy:'flick_cast'}};
    const d={...b,id:'d',session_id:'d',mode:'coastal'};
    expect(sessionLabel(a)).toBe('SuAutoFish 0.1.2');
    expect(sessionLabel({...a,meta:{...a.meta,su_auto_fish:'SuAutoFish 0.1.7Praxidike'}})).toBe('SuAutoFish 0.1.7Praxidike');
    expect(sessionLabel({...a,meta:{...a.meta,su_auto_fish:'SuAutoFish 0.1.7Oizys'}})).toBe('SuAutoFish 0.1.7Oizys');
    expect(sessionLabel({...a,meta:{...a.meta,su_auto_fish:'SuAutoFish 0.1.6Erebos'}})).toBe('SuAutoFish 0.1.6Erebos');
    expect(sessionLabel({...a,meta:{...a.meta,su_auto_fish:'SuAutoFish 0.1.6Hypnos'}})).toBe('SuAutoFish 0.1.6Hypnos');
    expect(sessionLabel({...a,meta:{...a.meta,su_auto_fish:'SuAutoFish 0.1.6Morpheus'}})).toBe('SuAutoFish 0.1.6Morpheus');
    expect(sessionLabel({...a,meta:{...a.meta,su_auto_fish:'SuAutoFish 0.1.5Cronus'}})).toBe('SuAutoFish 0.1.5Cronus');
    expect(sessionLabel({...a,meta:{...a.meta,su_auto_fish:'SuAutoFish 0.1.5Demeter'}})).toBe('SuAutoFish 0.1.5Demeter');
    expect(recap({...session,pond_build:'塘线 1.2.6'})[0].caption).toBe('SuAutoFish 0.1.5Cronus');
    expect(sessionLabel({...a,meta:{...a.meta,su_auto_fish:'SuAutoFish 0.1.5 Aphrodite'}})).toBe('SuAutoFish 0.1.5 Aphrodite');
    expect(recap({...session,pond_build:'塘线 1.2.5'})[0].caption).toBe('SuAutoFish 0.1.5 Aphrodite');
    expect(sessionLabel({...a,meta:{...a.meta,su_auto_fish:'SuAutoFish 0.1.4'}})).toBe('SuAutoFish 0.1.4');
    expect(recap({...session,pond_build:'塘线 1.2.4'})[0].caption).toBe('SuAutoFish 0.1.4');
    expect(sessionLabel({...a,meta:{...a.meta,su_auto_fish:'SuAutoFish 0.1.3'}})).toBe('SuAutoFish 0.1.3');
    expect(recap({...session,pond_build:'塘线 1.2.3'})[0].caption).toBe('SuAutoFish 0.1.3');
    expect(sessionLabel(b)).toContain('塘线历史');
    expect(isSuSession(c)).toBe(false);expect(isSuSession(d)).toBe(false);
    expect(suSessions([a,b,c,d])).toMatchObject({catches:1,casts:3,seconds:60,cph:'60.0',rate:'33.3%'});
  });
  it('counts a session only once even with a zero-cast initial frame',()=>{
    const old=native('id',0,0,1),last=native('id',30,25,450);
    expect(suSessions([old,last])).toMatchObject({casts:30,catches:25,cph:'200.0',rate:'83.3%'});
    expect(suSessions([old]).rate).toBe('—');
    expect(suDay({sessions:[old,last]})?.summary).toMatchObject({sessions:1,catches:25});
  });
});

