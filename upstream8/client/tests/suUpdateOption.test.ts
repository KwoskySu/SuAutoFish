import {afterEach,describe,expect,it,vi} from 'vitest';
import {allowUpdateAction,autoUpdatesPaused} from '@/services/suAutoUpdate';
afterEach(()=>vi.unstubAllGlobals());
describe('optional installer preference',()=>{
  it('leaves ordinary updates enabled by default',()=>{
    vi.stubGlobal('window',{});
    expect(autoUpdatesPaused()).toBe(false);
    expect(allowUpdateAction(false)).toBe(true);
  });
  it('gates background work only, including pending automatic installs',()=>{
    vi.stubGlobal('window',{__SUAF_PAUSE_UPDATES__:true});
    expect(autoUpdatesPaused()).toBe(true);
    expect(allowUpdateAction(false)).toBe(false);
    expect(allowUpdateAction(true)).toBe(true);
  });
  it('rejects arbitrary string values and allows resume',()=>{
    vi.stubGlobal('window',{__SUAF_PAUSE_UPDATES__:'true'});
    expect(autoUpdatesPaused()).toBe(false);
    vi.stubGlobal('window',{__SUAF_PAUSE_UPDATES__:false});
    expect(allowUpdateAction(false)).toBe(true);
  });
});
