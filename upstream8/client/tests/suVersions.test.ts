import {describe,expect,it} from 'vitest';
import {activeVariantId,changeGpu,choose,enhancedGpu,on,opt,strategyEdition,strategyEdition016,strategyEdition017,strategyKey,strategyProduct,strategyVersion,toggle,versionFromBuild,versionVariants,versions} from '@/components/suautofish/flow';

describe('SuAutoFish version binding and GPU preference',()=>{
  it('offers the five installed version lines, not arbitrary user code',()=>{
    expect(Object.values(versions)).toEqual(['0.1.7','0.1.6','0.1.5','0.1.4','0.1.3','0.1.2']);
    expect(strategyVersion({})).toBe('v015');
    expect(strategyVersion({[opt('PondVersion')]:choose('other')})).toBe('v015');
    expect(strategyVersion({[opt('PondVersion')]:choose('v017')})).toBe('v017');
    expect(strategyVersion({[opt('PondVersion')]:choose('v016')})).toBe('v016');
  });
  it('maps 0.1.6 modes (Erebos/Hypnos/Morpheus), 0.1.5 (A/C/D), and 0.1.2-0.1.4 (Primordial/Titan/Olympian)',()=>{
    expect(versionVariants('v017').map(v=>v.letter+':'+v.label)).toEqual(['P:Praxidike','O:Oizys']);
    expect(versionVariants('v016').map(v=>v.letter+':'+v.label)).toEqual(['E:Erebos','H:Hypnos','M:Morpheus']);
    expect(versionVariants('v015').map(v=>v.letter+':'+v.label)).toEqual(['A:Aphrodite','C:Cronus','D:Demeter']);
    expect(versionVariants('v014').map(v=>v.letter+':'+v.label)).toEqual(['O:Olympian']);
    expect(versionVariants('v013').map(v=>v.letter+':'+v.label)).toEqual(['T:Titan']);
    expect(versionVariants('v012').map(v=>v.letter+':'+v.label)).toEqual(['P:Primordial']);
    const e={[opt('PondVersion')]:choose('v016')};
    const h={...e,[opt('PondEdition016')]:choose('hypnos')};
    const m={...e,[opt('PondEdition016')]:choose('morpheus')};
    expect(strategyEdition016(e)).toBe('erebos');
    expect(activeVariantId(e)).toBe('erebos');
    expect(activeVariantId(h)).toBe('hypnos');
    expect(activeVariantId(m)).toBe('morpheus');
    const p017={[opt('PondVersion')]:choose('v017')};
    const o017={...p017,[opt('PondEdition017')]:choose('oizys')};
    expect(strategyEdition017(p017)).toBe('praxidike');
    expect(activeVariantId(p017)).toBe('praxidike');
    expect(activeVariantId(o017)).toBe('oizys');
    expect(strategyProduct(strategyKey(p017))).toBe('SuAutoFish 0.1.7Praxidike');
    expect(strategyProduct(strategyKey(o017))).toBe('SuAutoFish 0.1.7Oizys');
    expect(versionFromBuild('塘线 1.4.1')).toBe('SuAutoFish 0.1.7Praxidike');
    expect(versionFromBuild('塘线 1.4.0')).toBe('SuAutoFish 0.1.7Oizys');
    expect(activeVariantId({[opt('PondVersion')]:choose('v014')})).toBe('olympian');
    expect(activeVariantId({[opt('PondVersion')]:choose('v013')})).toBe('titan');
    expect(activeVariantId({[opt('PondVersion')]:choose('v012')})).toBe('primordial');
    expect(strategyProduct(strategyKey(e))).toBe('SuAutoFish 0.1.6Erebos');
    expect(strategyProduct(strategyKey(h))).toBe('SuAutoFish 0.1.6Hypnos');
    expect(strategyProduct(strategyKey(m))).toBe('SuAutoFish 0.1.6Morpheus');
    expect(versionFromBuild('塘线 1.3.0')).toBe('SuAutoFish 0.1.6Erebos');
    expect(versionFromBuild('塘线 1.3.1')).toBe('SuAutoFish 0.1.6Hypnos');
    expect(versionFromBuild('塘线 1.3.2')).toBe('SuAutoFish 0.1.6Morpheus');
  });
  it('limits 0.1.5 editions to 0.1.5 and preserves existing tasks with no edition',()=>{
    const a={[opt('PondVersion')]:choose('v015')};
    const b={...a,[opt('PondEdition')]:choose('cronus')};
    expect(strategyEdition(a)).toBe('aphrodite');
    expect(strategyProduct(strategyKey(a))).toBe('SuAutoFish 0.1.5 Aphrodite');
    expect(strategyProduct(strategyKey(b))).toBe('SuAutoFish 0.1.5Cronus');
    expect(strategyKey({...b,[opt('PondVersion')]:choose('v014')})).toBe('v014');
    expect(strategyKey({...b,[opt('PondEdition')]:choose('unknown')})).toBe('v015');
  });
  it('defaults an existing task to unchanged acceleration',()=>{
    expect(enhancedGpu({})).toBe(false);
    expect(enhancedGpu({[opt('PondPlusGpu')]:toggle(true)})).toBe(false);
  });
  it('enables DirectML when the optimized option is selected',()=>{
    const o=changeGpu('PondPlusGpuOptimized',true);
    expect(on(o,'PondPlusGpu')).toBe(true);
    expect(enhancedGpu(o)).toBe(true);
    expect(enhancedGpu({...o,[opt('PondVersion')]:choose('v017')})).toBe(true);
    expect(enhancedGpu({...o,[opt('PondVersion')]:choose('v014')})).toBe(true);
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

describe('0.1.6 Erebos/Hypnos/Morpheus and 0.1.5 Demeter/Cronus',()=>{
  it('separates all strategies and respects the existing DirectML setting',()=>{
    for(const choice of ['erebos','hypnos','morpheus']){
      const opts={[opt('PondVersion')]:choose('v016'),[opt('PondEdition016')]:choose(choice),...changeGpu('PondPlusGpuOptimized',true)};
      expect(strategyKey(opts)).toBe('v016_'+choice);
      expect(enhancedGpu(opts)).toBe(true);
      expect(enhancedGpu({...opts,...changeGpu('PondPlusGpu',false)})).toBe(false);
    }
    for(const choice of ['cronus','demeter']){
      const opts={[opt('PondVersion')]:choose('v015'),[opt('PondEdition')]:choose(choice),...changeGpu('PondPlusGpuOptimized',true)};
      expect(strategyKey(opts)).toBe('v015_'+choice);
      expect(enhancedGpu(opts)).toBe(true);
      expect(enhancedGpu({...opts,...changeGpu('PondPlusGpu',false)})).toBe(false);
    }
  });
});
