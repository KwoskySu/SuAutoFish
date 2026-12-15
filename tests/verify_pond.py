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
        assert len(actual)==8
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
            assert args['pond_gpu_optimized']==(ver=='v013' and extra)
            assert direct==(gpu or (ver=='v013' and extra))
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
        import maapetit.agent.main as main
        from maapetit.agent.action import pond_flick_plus as a,pond_flick_v012 as old
        from maapetit.agent import pond_plus_boost as pb,pond_plus_vision as pv
        from maapetit.agent import pond_v012_boost as prev
    finally:reg._LOCAL_REGISTRATION.reset(token)
    assert all(Path(m.__file__).is_relative_to(d) for m in (a,old,pb,pv,prev,main))
    assert pb.BUILD=='塘线 1.2.3' and prev.BUILD=='塘线 1.2.2'
    assert 'maapetit.inland_lake_fishing' in reg._ACTION_TYPES
    for ver,data in read(tmp/'states.json'):
            m=old if ver=='v012' else a
            args=data['custom_action_param']
            handler=reg._ACTION_TYPES[data['custom_action']]
            assert handler.__module__==m.__name__
            rt=Mock()
            with patch.object(m,'Runtime',return_value=rt),patch.object(m,'run_inland_lake_fishing',return_value=Obj(succeeded=True)) as f:
                assert inspect.unwrap(handler.run)(handler(),object(),Obj(custom_action_param=json.dumps(args)))
                assert f.call_args.args[2]==args
    print('PASS',host, '8 native option combinations and both real registrations')
    import numpy as np,cv2
    from maapetit.agent.coastal_vision import FishShadow
    def fish(x,y,dist,gold=False):
        return FishShadow(cx=x,cy=y,area_px=900,peak_contrast=80,box=(x-6,y-6,12,12),dist_to_player=dist,is_gold=gold,source='ai_fish')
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

