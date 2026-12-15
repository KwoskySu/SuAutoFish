"""Offline contract tests for both supported portable releases. No controller is constructed."""
from pathlib import Path
import sys,os,json,math,tempfile,threading,inspect
from types import SimpleNamespace as Obj
from unittest.mock import Mock,patch
def read(p): return json.loads(p.read_text('utf-8-sig'))
def check(root,addon,tmp):
    os.environ['MAAFW_BINARY_PATH']=str(root/'maafw')
    os.environ['MAAPETIT_ROOT']=str(root)
    os.environ['MAAPETIT_DATA_DIR']=str(tmp)
    os.environ.pop('MAAPETIT_ORT_DML',None)
    host=read(root/'interface.json')['version']
    assert host in ('0.2.6-beta.6','0.2.6-beta.7')
    from maa.resource import Resource
    from maa.tasker import Tasker
    Tasker.set_log_dir(str(tmp))
    if len(sys.argv)==5:
        lake='MaaPetit_InlandLakeFishing'
        acc='MaaPetit_DirectMLAcceleration'
        static={lake:read(root/'resource/pipeline/common.json')[lake],acc:read(root/'resource/pipeline/runtime_options.json')[acc]}
        states=[]
        # Maa replaces custom_action_param as a whole. Use the exact layers generated
        # by the host frontend instead of sending raw unmerged option fragments.
        actual=read(Path(__file__).with_name('real-pipeline'+host[-1]+'.json'))
        assert len(actual)==12
        for combination in actual:
            ver=combination['ver']
            gpu=combination['gpu']
            extra=combination['extra']
            r=Resource()
            assert r.override_pipeline(static)
            for step in combination['layers']:
                filtered={k:v for k,v in step.items() if k in static}
                if filtered:assert r.override_pipeline(filtered)
            data=r.get_node_data(lake)['action']['param']
            args=data['custom_action_param']
            direct=r.get_node_data(acc)['action']['param']['custom_action_param']['enabled']
            assert args['cast_strategy']=='flick_cast' and args['pond_boost']
            assert args['pond_gpu_optimized']==(ver in ('v013','v014') and extra)
            assert direct==(gpu or (ver in ('v013','v014') and extra))
            assert args['record_harvest'] and args['target_quality']=='gold_priority'
            states.append((ver,data))
        (tmp/'states.json').write_text(json.dumps(states),'utf8')
        return
    import maapetit.agent as agent,maapetit.agent.action as action
    d=addon/'python/Lib/site-packages/maapetit/agent'
    agent.__path__.insert(0,str(d));action.__path__.insert(0,str(d/'action'))
    import maapetit.agent.registration as reg
    token=reg._LOCAL_REGISTRATION.set(True)
    try:
        import maapetit.agent.suaf_launch as main
        from maapetit.agent.action import pond_flick_plus as a,pond_flick_v012 as old,pond_flick_v013 as middle
        from maapetit.agent import pond_plus_boost as pb,pond_plus_vision as pv
        from maapetit.agent import pond_v012_boost as prev
    finally:reg._LOCAL_REGISTRATION.reset(token)
    assert all(Path(m.__file__).is_relative_to(d) for m in (a,old,pb,pv,prev,main))
    assert pb.BUILD=='塘线 1.2.4' and middle._boost.BUILD=='塘线 1.2.3' and prev.BUILD=='塘线 1.2.2'
    assert 'maapetit.inland_lake_fishing' in reg._ACTION_TYPES
    for ver,data in read(tmp/'states.json'):
            m={'v012':old,'v013':middle,'v014':a}[ver]
            args=data['custom_action_param']
            handler=reg._ACTION_TYPES[data['custom_action']]
            assert handler.__module__==m.__name__
            rt=Mock()
            with patch.object(m,'Runtime',return_value=rt),patch.object(m,'run_inland_lake_fishing',return_value=Obj(succeeded=True)) as f:
                assert inspect.unwrap(handler.run)(handler(),object(),Obj(custom_action_param=json.dumps(args)))
                assert f.call_args.args[2]==args
    print('PASS',host, '12 native option combinations and three real registrations')
    import numpy as np,cv2
    from maapetit.agent.coastal_vision import FishShadow
    def fish(x,y,dist,gold=False):
        return FishShadow(cx=x,cy=y,area_px=900,peak_contrast=80,box=(x-6,y-6,12,12),dist_to_player=dist,is_gold=gold,source='ai_fish')
    # Check every intensity pair and include reversed / non-contiguous input.
    from maapetit.agent import pond_v013_vision as prior_vision
    rng=np.random.default_rng(20261216)
    grid=np.zeros((256,256,3),dtype=np.uint8)
    grid[:,:,0]=np.arange(256,dtype=np.uint8)[:,None]
    grid[:,:,1]=np.arange(256,dtype=np.uint8)[None,:]
    grid[:,:,2]=255-grid[:,:,1]
    for sample in [grid,grid[::-1,::-1],rng.integers(0,256,(154,242,3),dtype=np.uint8)[::2,1::2]]:
        for warm in [False,True]:
            reference=prior_vision._normalize_water_for_fish_det(sample,is_warm_sunset=warm)
            assert np.array_equal(pb.normalized_image(sample,is_warm_sunset=warm),reference)
    for height,width in [(9,12),(59,119),(720,1280)]:
        roads=(rng.random((height,width))<.0005).astype(np.uint8)*255
        wet=(rng.random((height,width))<.18).astype(np.uint8)*255
        roads[0,0]=roads[-1,-1]=255
        expanded=cv2.dilate(np.where(wet,0,roads).astype(np.uint8),cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(49,49)))
        for x,y in [(0,0),(width-1,height-1),(0,height-1),(width-1,0)]+list(zip(rng.integers(0,width,400),rng.integers(0,height,400))):
            assert pv._road_at(x,y,roads,wet)==bool(expanded[y,x] and not wet[y,x])
    print('PASS exact color transforms and 1212 localized road tests including edges')
    bank=np.zeros((720,1280),np.uint8)
    bank[:,:518]=255
    lake=Obj(water_px=cv2.countNonZero(bank),water_mask=bank)
    target=fish(355,370,296)
    view=rng.integers(0,256,(720,1280,3),dtype=np.uint8)
    edge=a._measure_shore_distance_px((target.cx,target.cy),bank)
    keys=a._choose_shore_approach_keys(target,bank)
    assert keys==('left',) and a._eligible_wall(target,bank,edge,keys),(keys,edge)
    assert not a._eligible_wall(fish(355,370,296,True),bank,edge,keys)
    assert not a._eligible_wall(target,bank,edge,('left','up'))
    assert not a._eligible_wall(target,bank,edge,None)
    assert not a._eligible_wall(target,None,edge,keys)
    assert not a._eligible_wall(target,bank*0,edge,keys)
    assert a._stationary_pair(view,view.copy()) is None
    assert a._stationary_pair(view,np.roll(view,18,1)) is None
    assert a._stationary_pair(view,None) is None
    assert a._stationary_pair(np.zeros_like(view),np.full_like(view,23)) is None
    assert a._recent_wall({keys:(100,edge,3)},keys,edge,159)==0
    assert a._recent_wall({keys:(100,edge,3)},keys,edge+22,103)==0
    assert a._recent_wall({keys:(100,edge,3)},('right',),edge,103)==0
    assert a._recent_wall({keys:(100,edge,3)},keys,edge,104)==3
    with patch.object(a.task_time,'monotonic',return_value=10.5):
        assert abs(a._fresh_delay(.1,10.475,.015)-.075)<1.e-6
        assert abs(a._fresh_delay(.1,10.,.015)-.015)<1.e-6
        assert abs(a._fresh_delay(.1,11.,.015)-.1)<1.e-6
    def contact(memory,case='stable'):
        buffer=view.copy()
        held=set()
        keys_down=[];wait=[];logs=[]
        def down(key):
            assert key not in held
            held.add(key)
        def move(seconds,restore):
            assert held==set(keys) and not restore
            keys_down.append(seconds)
        def capture():
            assert not held
            if case!='recycled':
                # Same physical array as the first frame. Only the scene outside
                # the motion estimate moves for two successive observations.
                buffer[75:87,70:82]^=255
                if case=='motion':
                    buffer[:]=np.roll(buffer,24,axis=1)
            return buffer
        adapter=Obj(check=lambda:None,bindings={k:k for k in keys},_down=down,wait=move)
        rt=Obj(stopped=False,capture=capture,log=lambda message,**kw:logs.append(message))
        def pause(seconds):
            assert not held
            wait.append(seconds)
            if case=='stop' and seconds==.056:rt.stopped=True
        rt.sleep=pause
        def detect(frame):
            assert frame is not None and not held
            return [] if case=='lost' else [target]
        with patch.object(a,'release_binding',lambda ad,key:held.remove(key)):
            result=a._approach_shore_airwall(rt,adapter,target,buffer,
                detect_fish=detect,plan_line_fn=lambda _:Obj(found=False),
                target_quality='all',skip_zones=[],water_mask=bank,
                segment_frame=lambda _:None if case=='dry' else lake,
                fast=True,bank_memory=memory)
        assert not held
        return result,keys_down,sum(keys_down)+sum(wait)
    memory={}
    first,step,ordinary=contact(memory)
    assert first.verified_wall and not first.quick_wall and len(step)==2,(first.verified_wall,step,memory)
    second,step,_=contact(memory)
    assert second.verified_wall and not second.quick_wall and len(step)==2
    last,step,accelerated=contact(memory)
    assert last.verified_wall and last.quick_wall and last.target==target and len(step)==1 and accelerated<ordinary
    for mode in ['recycled','dry','motion']:
        result,step,_=contact(memory.copy(),mode)
        assert not result.quick_wall,mode
        if mode!='motion':assert len(step)==2
    stopped,step,_=contact(memory.copy(),'stop')
    assert stopped.target is None and not stopped.quick_wall and len(step)==1
    lost,step,_=contact(memory,'lost')
    assert lost.target is None and keys not in memory
    print('PASS same-bank verification, reused buffers, stale input, movement, water loss, stop and re-acquisition. Simulated waits %.3fs -> %.3fs.'%(ordinary,accelerated))


    for scale in [1,2]:
        center=(160*scale,180*scale);im=np.zeros((720*scale,320*scale,3),np.uint8);water=np.full((720,320),255,np.uint8)
        cv2.circle(im,center,12*scale,(255,255,255),-1)
        assert not pv.detect_inland_bobber_ripple(im,water,center)
        cv2.circle(im,center,30*scale,(210,220,225),5*scale)
        assert pv.detect_inland_bobber_ripple(im,water,center)
        assert not pv.detect_inland_bobber_ripple(im,water*0,center)
        assert not pv.detect_inland_bobber_ripple(im,None,center)
        im.fill(220);assert not pv.detect_inland_bobber_ripple(im,water,center)
    center=(850,350);im=np.zeros((720,1280,3),np.uint8);water=np.full(im.shape[:2],255,np.uint8)
    cv2.circle(im,center,10,(225,225,225),2);cv2.circle(im,center,7,(50,75,195),-1)
    ring=im.copy();cv2.circle(ring,center,30,(220,220,220),5)
    seg=Obj(water_px=water.size,water_mask=water)
    def fresh():return pb.CastWatch(lambda _: [fish(1060,350,420)],center,segment_frame=lambda _:seg)
    z=fresh();start=z.released
    assert not z(ring,start+.25,start) and not z.ripple_seen
    assert not z(ring,start+1.08,start) and z.ripple_seen
    z.reset()
    for delay in (2.5,4.,7.,9.,12.,15.): assert not z(im,start+delay,start)
    z=fresh();assert not z.ripple_seen
    z(im,z.released+1.52,z.released)
    z(ring,z.released+2.1,z.released)
    assert z.ripple_seen
    print('PASS water-ring, empty water, glare, opening splash, popup reset, fresh cast')
    retry=pb.start_range_retry(fish(960,340,390),1.,9.)
    assert not retry.observe([fish(900,340,351)],1.01)
    assert not retry.observe([fish(888,330,345,True)],1.2)
    assert not retry.observe([fish(300,350,310)],1.21)
    assert not retry.observe([fish(880,350,380)],1.25)
    assert retry.observe([fish(878,350,368)],1.3)
    assert retry.expired(1.31,13.01) and retry.expired(2.62,9.2)
    print('PASS bounded recast using both clocks, minimum gain and same rarity')
    near=fish(590,430,56)
    ready=lambda f,water_mask:True
    for gold,quality,duration,wm,kind in [
        (False,'all',.3,water,'tracking'),(False,'all',.65,water,'switch'),
        (False,'all',.65,water*0,'tracking'),(False,'all',.65,None,'tracking'),
        (True,'gold_priority',.65,water,'tracking'),(True,'gold_only',.65,water,'tracking'),
        (False,'all',4.1,water,'expired')]:
        pending=pb.start_range_retry(fish(955,355,399,gold),.2,50.)
        choices,decision=pb.rejoin_candidates(pending,[near],.6,50+duration,wm,quality,ready)
        assert kind==decision and bool(choices)==(kind=='switch')
    print('PASS opportunity switch, rare protection and stale target handling')
    # Only two separate sessions can execute concurrently. Force an error in one
    # and verify that the other completes before fallback and reuse of the frame.
    import time
    class Net:
        ready=True
        def __init__(self):self._net=Obj(backend_device='dml:0')
        def close(self):pass
    entered=threading.Event();seen=threading.Event()
    class Seg(Net):
        def segment(self,img,**kw):
            assert entered.wait(2);seen.set();return seg
    class Fish(Net):
        first=True
        def detect(self,img,**kw):
            entered.set()
            if self.first:
                self.first=False
                assert seen.wait(2)
                raise RuntimeError('simulated concurrency error')
            return []
    logs=[]
    with patch.object(pb,'InlandSegmenterAI',return_value=Seg()),patch.object(pb,'FishDetectorAI',return_value=Fish()):
        z=pb.PondModels(lambda s,**k:logs.append(s),optimized_gpu=True)
        assert z.parallel
        assert z.scan(im)[1]==[] and not z.parallel and z.retries==0
        assert any('回退' in s for s in logs)
        z.close()
    assert not any(t.name.startswith('PondFish') for t in threading.enumerate())
    print('PASS clean fallback and worker shutdown')
if __name__=='__main__':
    # The native logger keeps an open handle until the host process exits.
    import subprocess
    if len(sys.argv)>=4:
        check(Path(sys.argv[1]).resolve(),Path(sys.argv[2]).resolve(),Path(sys.argv[3]))
    else:
        with tempfile.TemporaryDirectory() as temp:
            subprocess.check_call([sys.executable,"-X","utf8","-B","-u",str(__file__),*sys.argv[1:],temp,"--native"])
            sys.exit(subprocess.call([sys.executable,'-X','utf8','-B','-u',str(__file__),*sys.argv[1:],temp]))

