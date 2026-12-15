import { describe, expect, it } from 'vitest';
import { fields, choose, toggle, opt, pondTask, targetFlow, onlyPond, validate, clockText, STRATEGY } from '@/components/suautofish/flow';
import { describe as detail, recap, journal, runNumbers, type Snapshot } from '@/components/suautofish/journal';
import type { Instance, SelectedTask } from '@/types/interface';
import type { LogEntry } from '@/stores/types';

const task=(strategy:string,enabled=true):SelectedTask=>({id:'pond',taskName:'fishing_inland_lake',enabled,expanded:true,optionValues:{[opt('CastStrategy')]:choose(strategy)}});
const flow=(name:string, selectedTasks:SelectedTask[],isRunning=false):Instance=>({id:name,name,selectedTasks,isRunning});
const plus=flow('配置 2',[task(STRATEGY)]);
const other=flow('其他配置',[task('flick_cast')]);
const t=Date.parse('2026-12-15T12:00:00+08:00');
const data:Snapshot={started_at:new Date(t-120000).toISOString(),updated_at:new Date(t).toISOString(),status:'running',
  catches:26,casts:32,duration_secs:120,fallback:false,pond_diag_steps:6,fish:[['鲤鱼',8]]};
function line(text:string,shift=0):LogEntry {
  return {id:String(shift),timestamp:new Date(t+shift),type:'focus',message:text};
}
describe('SuAutoFish · flow selection',()=>{
  it('matches the strategy rather than a similarly named flow',()=>{
    expect(targetFlow([other,plus],other.id)).toBe(plus);
    expect(pondTask(other)).toBeUndefined();
    expect(onlyPond(plus)).toBe(true);
    expect(targetFlow([other],null)).toBeUndefined();
  });
  it('also honors a renamed active or running optimized profile',()=>{
    const named=flow('鱼塘',[task(STRATEGY)]);
    expect(targetFlow([plus,named],named.id)).toBe(named);
    expect(targetFlow([plus,{...named,isRunning:true}],plus.id)?.id).toBe(named.id);
  });
  it('never dispatches disabled, unrelated or mixed flows from this page',()=>{
    expect(onlyPond(flow('mixed',[task(STRATEGY),task('flick_cast')]))).toBe(false);
    expect(onlyPond(flow('once',[task(STRATEGY),{...task('other',false),runOnce:true}]))).toBe(false);
    expect(onlyPond(flow('off',[task(STRATEGY,false)]))).toBe(false);
    expect(onlyPond(flow('one',[task(STRATEGY),task('other',false)]))).toBe(true);
  });
  it('validates time, stop and sunrise limits before touching the store',()=>{
    expect(validate({})).toBe('');
    const custom={[opt('CustomStop')]:toggle(true)};
    expect(validate(custom)).toBeTruthy();
    expect(validate({...custom,[opt('CustomStopLimits')]:fields({target_catches:'',max_duration_minutes:'60'})})).toBe('');
    expect(validate({[opt('NoCatchStop')]:fields({minutes:'-3'})})).toBeTruthy();
    expect(validate({[opt('SunHours')]:fields({sunrise:'24:00',sunset:'15:00'})})).toBeTruthy();
    expect(clockText(10658)).toBe('02:57:38');
  });
});
describe('SuAutoFish · live journal',()=>{
  it('does not expose credentials, private window diagnostics or cooking',()=>{
    for(const message of ['后台 HWND=0xff 鱼塘记录','鱼塘 token=secret','已完成第 15 轮烹饪。'])expect(detail({timestamp:t,message})).toBeNull();
    expect(detail({message:'鱼塘账本 UID:123456789',timestamp:t})?.raw).not.toContain('123456789');
  });
  it('names the fish, rod and verified bite latency',()=>{
    const e=detail({message:'第 32 竿成功收竿（马口鱼）（红线控线 0 次），3.6 秒检测到咬钩。',timestamp:t});
    expect(e?.kind).toBe('catch');
    expect(e?.title).toContain('马口鱼');
    expect(e?.caption).toBe('第 32 竿 · 3.6 秒咬钩');
  });
  it('keeps the two channels from double-counting a catch',()=>{
    const text='第 33 竿成功收竿（鲤鱼），2.0 秒检测到咬钩。';
    const a=journal([line(text,400)],{...data,logs:[{timestamp:t+200,message:text}]},true,t-30000);
    expect(a).toHaveLength(1);
    expect(runNumbers(a,data)).toMatchObject({casts:33,catches:27});
  });
  it('rejects an old high rod number while preserving consecutive new casts',()=>{
    const a=journal([line('第 660 竿已抛出，等待咬钩。',100),line('第 33 竿已抛出，等待咬钩。',200),
      line('第 33 竿成功收竿（马口鱼）。',400),line('第 34 竿已抛出，等待咬钩。',600)],data,true,t-40000);
    expect(a).toHaveLength(3);
    expect(runNumbers(a,data)).toMatchObject({casts:34,catches:27});
  });
  it('prioritizes a real reversal, miss or diagonal over aim noise',()=>{
    expect(detail({timestamp:t,message:'塘线斜走：向左前方，路径角度 23°，侧移 38 毫秒。'})?.title).toBe('向左前方斜走');
    expect(detail({timestamp:t,message:'第 16 竿连续 4 帧目标偏离，复核咬钩。'})?.kind).toBe('alert');
    expect(detail({timestamp:t,message:'瞄准[微调] 落点 miss'})?.detail).toBeTruthy();
  });
  it('uses real fields for the recap and marks default books',()=>{
    const a=recap({...data,fallback:true});
    expect(a).toHaveLength(5);expect(a[1].title).toContain('6');
    expect(a[2].title).toContain('26');expect(a[3].title).toContain('鲤鱼');
    expect(a[4].title).toContain('默认账本');
  });
  it('does not borrow history when run identity is still pending',()=>{
    expect(journal([line('第 100 竿已抛出，等待咬钩。')],null,true,null)).toHaveLength(0);
  });
});

