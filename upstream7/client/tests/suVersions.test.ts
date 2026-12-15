import {describe,expect,it} from 'vitest';
import {changeGpu,choose,enhancedGpu,on,opt,strategyVersion,toggle,versions} from '@/components/suautofish/flow';

describe('SuAutoFish version binding and GPU preference',()=>{
  it('offers the three installed actions, not arbitrary user code',()=>{
    expect(Object.values(versions)).toEqual(['0.1.4','0.1.3','0.1.2']);
    expect(strategyVersion({})).toBe('v014');
    expect(strategyVersion({[opt('PondVersion')]:choose('other')})).toBe('v014');
  });
  it('defaults an existing task to unchanged acceleration',()=>{
    expect(enhancedGpu({})).toBe(false);
    expect(enhancedGpu({[opt('PondPlusGpu')]:toggle(true)})).toBe(false);
  });
  it('enables DirectML when the optimized option is selected',()=>{
    const o=changeGpu('PondPlusGpuOptimized',true);
    expect(on(o,'PondPlusGpu')).toBe(true);
    expect(enhancedGpu(o)).toBe(true);
    expect(enhancedGpu({...o,[opt('PondVersion')]:choose('v013')})).toBe(true);
    expect(enhancedGpu({...o,[opt('PondVersion')]:choose('v012')})).toBe(false);
  });
  it('switching off the GPU clears the nested preference',()=>{
    const o={...changeGpu('PondPlusGpuOptimized',true),...changeGpu('PondPlusGpu',false)};
    expect(on(o,'PondPlusGpu')).toBe(false);
    expect(enhancedGpu(o)).toBe(false);
  });
  it('turning enhanced mode off preserves ordinary DirectML',()=>{
    const o={...changeGpu('PondPlusGpuOptimized',true),...changeGpu('PondPlusGpuOptimized',false)};
    expect(on(o,'PondPlusGpu')).toBe(true);
    expect(enhancedGpu(o)).toBe(false);
  });
});
