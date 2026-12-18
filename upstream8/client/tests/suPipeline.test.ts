import {readFileSync,writeFileSync} from 'node:fs';
import {describe,expect,it} from 'vitest';
import {initializeAllOptionValues} from '@/stores/helpers';
import {generateTaskPipelineOverride} from '@/utils/pipelineOverride';
import type {ProjectInterface,SelectedTask} from '@/types/interface';
import {opt,choose,toggle} from '@/components/suautofish/flow';

const pkg=JSON.parse(readFileSync(new URL('../package.json',import.meta.url),'utf8'));
const ext=pkg.version.endsWith('.30')?'extension8':pkg.version.endsWith('.29')?'extension7':'extension';
const defs=JSON.parse(readFileSync(new URL('../../../'+ext+'/tasks/Fishing.json',import.meta.url),'utf8'));
const project:ProjectInterface={interface_version:2,name:'MaaPetit',controller:[{name:'petit_windows',type:'Win32'}],
  resource:[{name:'default',path:['./resource']}],task:defs.task,option:defs.option};
const pond=defs.task.find((t:{name:string})=>t.name==='fishing_inland_lake');
const lake='MaaPetit_InlandLakeFishing';
const acc='MaaPetit_DirectMLAcceleration';
const selections:unknown[]=[];
function generate(ver:string,gpu:boolean,enhanced:boolean,strategy='pond_flick_plus',stale=false){
  const is017=ver.startsWith('v017_');
  const is016=ver.startsWith('v016_');
  const is015=ver.startsWith('v015_');
  const optionValues=initializeAllOptionValues(pond.option,defs.option,{
    [opt('CastStrategy')]:choose(strategy),[opt('PondPlusGpu')]:toggle(gpu),[opt('PondWebGpu')]:toggle(stale),
    [opt('PondDemeterWebGpu')]:toggle(stale),
    [opt('PondVersion')]:choose(is017?'v017':is016?'v016':is015?'v015':ver),
    ...(is017?{[opt('PondEdition017')]:choose(ver.slice(5))}:{}),
    ...(is016?{[opt('PondEdition016')]:choose(ver.slice(5))}:{}),
    ...(is015?{[opt('PondEdition')]:choose(ver.slice(5))}:{}),[opt('PondPlusGpuOptimized')]:toggle(enhanced),
    [opt('TargetQuality')]:choose('gold_priority'),[opt('EnableSprint')]:toggle(true),
    [opt('RecordHarvest')]:toggle(true),[opt('RouteEndMode')]:choose('turnaround')});
  const task:SelectedTask={id:'pond',taskName:pond.name,enabled:true,expanded:false,optionValues};
  return JSON.parse(generateTaskPipelineOverride(task,project,'petit_windows','default'));
}
describe('SuAutoFish actual task pipeline',()=>{
  it('preserves nested strategy, GPU and base fishing fields together',()=>{
    for (const v of ['v012','v013','v014','v015','v015_cronus','v015_demeter','v016_erebos','v016_hypnos','v016_morpheus','v017_oizys','v017_praxidike'])for(const gpu of [true,false])for(const extra of [true,false])for(const stale of [true,false]){
      const layers=generate(v,gpu,extra,'pond_flick_plus',stale);
      const config=Object.assign({},...layers.map((o:Record<string,object>)=>o[lake]));
      const direct=Object.assign({},...layers.map((o:Record<string,object>)=>o[acc]));
      const expectedAction=v==='v017_praxidike'?'maapetit.pond_flick_praxidike':v==='v017_oizys'?'maapetit.pond_flick_oizys':v==='v016_morpheus'?'maapetit.pond_flick_morpheus':v==='v016_hypnos'?'maapetit.pond_flick_hypnos':v==='v016_erebos'?'maapetit.pond_flick_erebos':v==='v015_demeter'?'maapetit.pond_flick_demeter':v==='v015_cronus'?'maapetit.pond_flick_plus':'maapetit.pond_flick_'+v;
      const expectedCast=(v==='v017_praxidike'||v==='v017_oizys')?'independent_reticle':v==='v016_morpheus'?'center_recheck':'flick_cast';
      expect(config.custom_action).toBe(expectedAction);
      expect(config.custom_action_param).toMatchObject({cast_strategy:expectedCast,pond_boost:true,
        pond_gpu_optimized:v!=='v012'&&extra,target_quality:'gold_priority',enable_sprint:true,record_harvest:true});
      expect(direct.custom_action_param.enabled).toBe(gpu||(v!=='v012'&&extra));
      expect(config.custom_action_param.pond_webgpu).toBeUndefined();
      expect(JSON.stringify(layers).toLowerCase()).not.toContain('webgpu');
      selections.push({ver:v,gpu,extra,stale,layers});
    }
    if(process.env.SUAF_TEST_PIPELINE)writeFileSync(process.env.SUAF_TEST_PIPELINE,JSON.stringify(selections));
  });
  it('exposes 0.1.7 variants under 0.1.7, 0.1.6 variants under 0.1.6 and 0.1.5 editions under 0.1.5',()=>{
    const ed017=opt('PondEdition017'), ed016=opt('PondEdition016'), edition=opt('PondEdition'), version=defs.option[opt('PondVersion')];
    expect(version.cases.map((c:{label:string})=>c.label)).toEqual(['0.1.7','0.1.6','0.1.5','0.1.4','0.1.3','0.1.2']);
    expect(version.cases[0].option).toContain(ed017);
    expect(version.cases[1].option).toContain(ed016);
    expect(version.cases[2].option).toContain(edition);
    expect(defs.option[ed017].default_case).toBe('praxidike');
    expect(defs.option[ed017].cases.map((c:{label:string})=>c.label)).toEqual(['Praxidike','Oizys']);
    expect(defs.option[ed016].default_case).toBe('erebos');
    expect(defs.option[ed016].cases.map((c:{label:string})=>c.label)).toEqual(['Erebos','Hypnos','Morpheus']);
    expect(defs.option[edition].default_case).toBe('aphrodite');
    expect(defs.option[edition].cases.map((c:{label:string})=>c.label)).toEqual(['Aphrodite','Cronus','Demeter']);
  });
  it('does not offer retired switches or reactivate stale persisted values',()=>{
    expect(JSON.stringify(defs).toLowerCase()).not.toContain('webgpu');
    for(const v of ['v017_praxidike','v017_oizys','v016_erebos','v016_hypnos','v016_morpheus','v015_cronus','v015_demeter']){
      expect(generate(v,true,true,'pond_flick_plus',true)).toEqual(generate(v,true,true,'pond_flick_plus',false));
    }
  });
  it('does not change the two original routes',()=>{
    for(const strategy of ['center_recheck','flick_cast']){
      const layers=generate('v015_cronus',true,true,strategy,true);
      const param=Object.assign({},...layers.map((o:Record<string,object>)=>o[lake])).custom_action_param;
      expect(param.cast_strategy).toBe(strategy);
      expect(param.pond_boost).toBeUndefined();
      expect(param.pond_gpu_optimized).toBeUndefined();
      expect(param.pond_webgpu).toBeUndefined();
    }
  });
});
