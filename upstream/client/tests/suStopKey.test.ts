import {describe,expect,it,vi} from 'vitest';
import {bindGlobalHotkeys,isGlobalHotkeyActive} from '@/services/globalHotkeys';

const native=vi.hoisted(()=>({register:vi.fn().mockResolvedValue(undefined),unregister:vi.fn().mockResolvedValue(undefined)}));
vi.mock('@tauri-apps/plugin-global-shortcut',()=>native);
vi.mock('@tauri-apps/api/core',()=>({invoke:vi.fn()}));
vi.mock('@tauri-apps/api/event',()=>({listen:vi.fn()}));
vi.mock('@/utils/logger',()=>({loggers:{app:{info:vi.fn(),error:vi.fn()}}}));
describe('SuAutoFish dedicated global stop shortcut',()=>{
  it('registers only the active shortcut and ignores release and stale callbacks',async()=>{
    const trigger=vi.fn(), report=vi.fn();
    const cancel=bindGlobalHotkeys({pondStop:'Ctrl+Shift+K'},trigger,report);
    await vi.waitFor(()=>expect(isGlobalHotkeyActive('Ctrl+Shift+K')).toBe(true));
    expect(native.register.mock.calls[0][0]).toBe('CommandOrControl+Shift+K');
    const notify=native.register.mock.calls[0][1];
    notify({state:'Released'});expect(trigger).not.toHaveBeenCalled();
    notify({state:'Pressed'});expect(trigger).toHaveBeenCalledOnce();
    expect(trigger).toHaveBeenCalledWith('pondStop');
    cancel();notify({state:'Pressed'});
    expect(trigger).toHaveBeenCalledOnce();
    await vi.waitFor(()=>expect(native.unregister).toHaveBeenCalledWith('CommandOrControl+Shift+K'));
    expect(isGlobalHotkeyActive('Ctrl+Shift+K')).toBe(false);
  });
  it('shares the existing F11 registration instead of registering twice',async()=>{
    native.register.mockClear();native.unregister.mockClear();
    const trigger=vi.fn(),report=vi.fn();
    const cancel=bindGlobalHotkeys({start:'F10',stop:'F11',pondStop:'F11'},trigger,report);
    await vi.waitFor(()=>expect(report).toHaveBeenCalledWith(null));
    expect(native.register.mock.calls.map(([key])=>key)).toEqual(['F10','F11']);
    native.register.mock.calls[1][1]({state:'Pressed'});
    expect(trigger).toHaveBeenCalledOnce();expect(trigger).toHaveBeenCalledWith('stop');
    cancel();
    await vi.waitFor(()=>expect(native.unregister).toHaveBeenCalledWith('F11'));
  });
  it('reports an occupied key and leaves local fallback available',async()=>{
    const trigger=vi.fn(),report=vi.fn();
    native.register.mockRejectedValueOnce(new Error('already registered'));
    const cancel=bindGlobalHotkeys({pondStop:'F7'},trigger,report);
    await vi.waitFor(()=>expect(report).toHaveBeenCalledWith(expect.objectContaining({combo:'F7',conflict:true})));
    expect(isGlobalHotkeyActive('F7')).toBe(false);expect(trigger).not.toHaveBeenCalled();
    cancel();
  });
});

