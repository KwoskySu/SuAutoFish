import {readFileSync,writeFileSync} from 'node:fs';
import {describe,expect,it} from 'vitest';
import {initializeAllOptionValues} from '@/stores/helpers';
import {generateTaskPipelineOverride} from '@/utils/pipelineOverride';
import type {ProjectInterface,SelectedTask} from '@/types/interface';
import {opt,choose,toggle} from '@/components/suautofish/flow';

const pkg=JSON.parse(readFileSync(new URL('../package.json',import.meta.url),'utf8'));
const ext=pkg.version.endsWith('.29')?'extension7':'extension';
const defs=JSON.parse(readFileSync(new URL('../../../'+ext+'/tasks/Fishing.json',import.meta.url),'utf8'));
const project:ProjectInterface={interface_version:2,name:'MaaPetit',controller:[{name:'petit_windows',type:'Win32'}],
  resource:[{name:'default',path:['./resource']}],task:defs.task,option:defs.option};
const pond=defs.task.find((t:{name:string})=>t.name==='fishing_inland_lake');
const lake='MaaPetit_InlandLakeFishing';
const acc='MaaPetit_DirectMLAcceleration';
const selections:unknown[]=[];
function generate(ver:string,gpu:boolean,enhanced:boolean,strategy='pond_flick_plus'){
  const optionValues=initializeAllOptionValues(pond.option,defs.option,{
    [opt('CastStrategy')]:choose(strategy),[opt('PondPlusGpu')]:toggle(gpu),
    [opt('PondVersion')]:choose(ver),[opt('PondPlusGpuOptimized')]:toggle(enhanced),
    [opt('TargetQuality')]:choose('gold_priority'),[opt('EnableSprint')]:toggle(true),
    [opt('RecordHarvest')]:toggle(true),[opt('RouteEndMode')]:choose('turnaround')});
  const task:SelectedTask={id:'pond',taskName:pond.name,enabled:true,expanded:false,optionValues};
  return JSON.parse(generateTaskPipelineOverride(task,project,'petit_windows','default'));
}
describe('SuAutoFish actual task pipeline',()=>{
  it('preserves nested strategy, GPU and base fishing fields together',()=>{
    for (const v of ['v012','v013','v014'])for(const gpu of [true,false])for(const extra of [true,false]){
      const layers=generate(v,gpu,extra);
      const config=Object.assign({},...layers.map((o:Record<string,object>)=>o[lake]));
      const direct=Object.assign({},...layers.map((o:Record<string,object>)=>o[acc]));
      expect(config.custom_action).toBe(v==='v014'?'maapetit.pond_flick_plus':'maapetit.pond_flick_'+v);
      expect(config.custom_action_param).toMatchObject({cast_strategy:'flick_cast',pond_boost:true,
        pond_gpu_optimized:v!=='v012'&&extra,target_quality:'gold_priority',enable_sprint:true,record_harvest:true});
      expect(direct.custom_action_param.enabled).toBe(gpu||(v!=='v012'&&extra));
      selections.push({ver:v,gpu,extra,layers});
    }
    if(process.env.SUAF_TEST_PIPELINE)writeFileSync(process.env.SUAF_TEST_PIPELINE,JSON.stringify(selections));
  });
  it('does not change the two original routes',()=>{
    for(const strategy of ['center_recheck','flick_cast']){
      const layers=generate('v014',true,true,strategy);
      const param=Object.assign({},...layers.map((o:Record<string,object>)=>o[lake])).custom_action_param;
      expect(param.cast_strategy).toBe(strategy);
      expect(param.pond_boost).toBeUndefined();
      expect(param.pond_gpu_optimized).toBeUndefined();
    }
  });
});
