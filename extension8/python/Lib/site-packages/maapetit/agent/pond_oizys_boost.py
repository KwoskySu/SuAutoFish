# Local MaaPetit 0.2.6-beta.8 add-on, 2026-12-17. Modified for SuAutoFish 0.1.7Oizys, AGPL-3.0-only.
"""Fish-pond flick mode only. No input hooks, background jobs or changes to the global profile."""
from __future__ import annotations

import math
from functools import lru_cache
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, wait as wait_for_futures
import time as _perf
from dataclasses import dataclass, field
from collections import deque
from contextvars import copy_context

import cv2
import numpy as np

from maapetit.agent import ort_ctypes as ort
from maapetit.agent.coastal_ai import FishDetectorAI
from maapetit.agent.coastal_vision import CoastalAdaptiveTracker, PLAYER_SCREEN_CENTER
from maapetit.agent.inland_ai import InlandSegmenterAI
from maapetit.agent.pond_oizys_vision import (
    detect_inland_fish_shadows, INLAND_AI_CONF_FISH, INLAND_AI_ESCAPE_CONF_FISH,
    INLAND_AI_CONF_GOLD, INLAND_WATER_MAX_DIST_PX,
)
from maapetit.agent.task_control import task_time

BUILD = "塘线 1.4.0"

def center_toast_cue(frame) -> bool:
    """Fast (~0.12 ms) OpenCV pixel pre-gate for center toast banners inside CENTER_TOAST_ROI=(260,110,760,250).

    Fail-safe: returns True for non-standard/synthetic frames so unit tests and unexpected
    resolutions always run the native OCR check. On 1280x720 captures, requires BOTH coherent
    multi-row bright text strokes AND the dark translucent toast strip backdrop so sunlit
    and moonlit ripples stay gated out.
    """
    if frame is None or getattr(frame, "ndim", 0) != 3 or frame.shape[:2] != (720, 1280) or frame.dtype != np.uint8:
        return True
    mid = frame[110:360:4, 350:930:2]
    gray = cv2.cvtColor(mid, cv2.COLOR_BGR2GRAY)
    if int(gray.max()) < 205:
        return False
    dx = cv2.absdiff(gray[:, 1:], gray[:, :-1])
    stroke = (gray[:, 1:] >= 205) & (dx >= 55)
    row_hits = stroke.sum(axis=1)
    if int(row_hits.max()) < 4:
        return False
    cs = np.cumsum(np.concatenate(([0], row_hits)))
    band = cs[7:] - cs[:-7]
    best_i = int(np.argmax(band))
    if int(band[best_i]) < 16:
        return False
    if int((row_hits[best_i:best_i + 7] >= 3).sum()) < 3:
        return False
    patch = gray[best_i:best_i + 7]
    return (
        float(np.percentile(patch, 25)) <= 82.0
        and float((patch <= 88).mean()) >= 0.45
    )

# No component may retain a frame or a detection across captures. Some devices recycle the frame buffer.
@lru_cache(maxsize=1)
def _tables():
    v = np.arange(256, dtype=np.float32)
    b, g = v[:, None], v[None, :]
    def u8(x):
        return np.clip(x, 0.0, 255.0).astype(np.uint8)
    return (
        u8(v * 1.42 + 14.0),
        u8(g * 1.45 + b * 0.25),
        u8(g * 1.25 + b * 0.15),
        u8(g * 0.72 + b * 0.15),
    )

@lru_cache(maxsize=1)
def _warm_palette():
    _,blue,green,_=_tables()
    return cv2.merge((blue,green,np.zeros_like(blue)))

def normalized_image(img, *, is_warm_sunset):
    dark, blue, green, red = _tables()
    if not is_warm_sunset:
        return cv2.LUT(img, dark)
    # Pack exact integer coordinates for the original 256x256 float32 tables.
    # B is the high axis for both lookups. No pixel interpolation or stale frames.
    if (np.little_endian and img.dtype==np.uint8 and img.ndim==3 and img.shape[2]==3
            and 0<min(img.shape[:2]) and max(img.shape[:2])<32767):
        coords=np.empty((*img.shape[:2],2),np.int16)
        xy=coords.view(np.uint8).reshape(*img.shape[:2],4)
        cv2.mixChannels([img],[xy],[1,0,-1,1,0,2,-1,3])
        dst=cv2.remap(_warm_palette(),coords,None,cv2.INTER_NEAREST)
        cv2.mixChannels([img],[xy],[2,0])
        cv2.insertChannel(cv2.remap(red,coords,None,cv2.INTER_NEAREST),dst,2)
        return dst
    # Construct 16-bit (B,G) and (B,R) offsets. The table reproduces the original
    # float32 multiply/clip/truncate including rounding at exact integer boundaries.
    b, g, r = cv2.split(img)
    hi = b.astype(np.uint16) << 8
    bg = hi | g
    return cv2.merge((blue.ravel()[bg], green.ravel()[bg], red.ravel()[hi | r]))

def _inside(img, hit):
    return (min(img.shape[0]-1,max(0,int(round(hit.cy)))),
            min(img.shape[1]-1,max(0,int(round(hit.cx)))))

def near_water(hits, water, limit):
    """The native NMS is unchanged. Only test shoreline distance at surviving centers."""
    if water is None or limit is None or not hits:
        return hits
    if not np.any(water):
        return []
    out = []
    # DIST_L2 / mask 3 steps cost >= .95. Include an extra border and never
    # infer distance by rounding the returned chamfer transform to integers.
    radius = math.ceil(limit / .90) + 2
    for point in hits:
        y,x = _inside(water,point)
        if water[y,x]:
            out.append(point)
            continue
        y0=max(0,y-radius)
        x0=max(0,x-radius)
        roi=water[y0:y+radius+1,x0:x+radius+1]
        if not np.any(roi):
            continue
        dist=cv2.distanceTransform((roi==0).astype(np.uint8)*255,cv2.DIST_L2,3)
        if float(dist[y-y0,x-x0])<=float(limit):
            out.append(point)
    return out

def _backend(m):
    net = getattr(m, "_net", None)
    return getattr(net, "backend_device", getattr(m,"backend","unavailable"))

@dataclass(frozen=True)
class WaterObservation:
    """Only for callers that consume the water channel. Never used by steering."""
    water_mask: np.ndarray
    water_px: int

def _water_forward(model,frame):
    """Same native weights, crop, softmax and 0.50 threshold. Omit soil and line postprocessing."""
    if type(model) is not InlandSegmenterAI or getattr(model,"_net",None) is None or frame.size==0:
        return model.segment(frame,refine_white_line_cv=False)
    from maapetit.agent.inland_ai import _infer_net
    dims=(model.input_w,model.input_h)
    small=cv2.resize(frame,dims,interpolation=cv2.INTER_AREA)
    blob=cv2.dnn.blobFromImage(small,1./255.,dims,swapRB=True,crop=False)
    with model._lock:
        if model._net is None:
            return None
        output=_infer_net(model._net,blob)
    logits=output[0] if output.ndim==4 else output
    if logits.ndim!=3 or logits.shape[0] not in (3,4):
        return model.segment(frame,refine_white_line_cv=False)
    # Subtract into independent storage. The ONNX result may belong to the runtime.
    ex=logits-np.max(logits,axis=0,keepdims=True)
    np.exp(ex,out=ex)
    water=((ex[2]/np.sum(ex,axis=0))>=.50).astype(np.uint8)*255
    water=cv2.morphologyEx(water,cv2.MORPH_OPEN,cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(3,3)))
    water=cv2.resize(water,(frame.shape[1],frame.shape[0]),interpolation=cv2.INTER_NEAREST)
    return WaterObservation(water,int(cv2.countNonZero(water)))

class PondModels:
    """Own only the two models used here. Do not change an agent-wide singleton or the user's GPU setting."""
    def __init__(self, log, *, optimized_gpu=False, line_model="v7"):
        self._log=log
        self.seg=None
        self.fish=None
        self.retries=0
        self._pool=None
        self.line_model=line_model
        self.pair_count=0
        self.water_only_count=0
        self.pair_seconds=0.
        self._backend_meta=None
        self._build()
        if optimized_gpu:
            devices=[_backend(m) for m in (self.seg,self.fish)]
            if all(d.startswith("dml:") for d in devices):
                try:
                    self._pool=ThreadPoolExecutor(max_workers=1,thread_name_prefix="PondFish")
                    self._log("优化显卡加速已启用 · 同一画面并行识别水面和鱼影。",detail=False)
                except (RuntimeError, OSError, MemoryError):
                    self._disable_pair()
                    self._log("优化显卡加速准备失败，沿用常规识别。",detail=False)
            else:
                self._log("优化显卡加速未启用 · 当前模型未同时使用 DirectML，沿用常规识别。",detail=False)

    def _build(self):
        # The native per-task DirectML option selects ORT's device. A broken
        # GPU execution can be retried once via the app's CPU OpenCV backend.
        use_ort = self.retries == 0
        try:
            from maapetit.agent import inland_ai as _inland
            specs = getattr(_inland, "_INLAND_LINE_MODEL_SPECS", {})
            default_lm = getattr(_inland, "DEFAULT_INLAND_LINE_MODEL", "v6")
            if self.line_model not in specs:
                self.line_model = default_lm
            spec = specs.get(self.line_model)
            if spec is not None:
                self.seg = InlandSegmenterAI(spec[0], input_w=spec[1], input_h=spec[2], prefer_ort=use_ort)
                if not self.seg.ready:
                    self.seg.close()
                    fallback_lm = default_lm if self.line_model != default_lm else "v6"
                    self._log(f"白线 {self.line_model} 模型不可用，改用默认 {fallback_lm}。", detail=False)
                    self.line_model = fallback_lm
                    self.seg = InlandSegmenterAI(prefer_ort=use_ort)
            else:
                self.line_model = default_lm
                self.seg = InlandSegmenterAI(prefer_ort=use_ort)
            self.fish = FishDetectorAI(prefer_ort=use_ort)
            if not self.fish.ready or not self.seg.ready:
                raise RuntimeError("pond detector unavailable")
        except Exception:
            self.close()
            raise
        self.backend = f"分割 {_backend(self.seg)} / 鱼影 {_backend(self.fish)}"
        if self._backend_meta is not None:self._backend_meta["pond_backend"]=self.backend

    def bind_backend(self,meta):
        if isinstance(meta,dict):
            self._backend_meta=meta
            meta["pond_backend"]=self.backend

    @property
    def parallel(self):
        return self._pool is not None

    def _disable_pair(self):
        pool,self._pool=self._pool,None
        if pool is not None:
            pool.shutdown(wait=True,cancel_futures=True)

    def close(self):
        self._disable_pair()
        for model in (self.seg,self.fish):
            if model is not None:
                model.close()
        self.seg=self.fish=None

    def _fallback(self, err):
        if self.retries or not any(_backend(m).startswith('dml') for m in (self.seg,self.fish)):
            raise err
        self.retries+=1
        self.close()
        self._build()
        self._log(f"{BUILD} 显卡推理异常，已切回 CPU。",detail=True)

    def segment(self,img, *,refine_white_line_cv=True):
        try:
            return self.seg.segment(img,refine_white_line_cv=refine_white_line_cv)
        except (ort.OrtCtypesError,RuntimeError,OSError,cv2.error) as e:
            self._fallback(e)
            return self.seg.segment(img,refine_white_line_cv=refine_white_line_cv)

    def detect(self,img,**kw):
        # FishDetectorAI does not consult the water mask until after class/box NMS.
        wm=kw.pop('water_mask',None)
        limit=kw.pop('max_water_dist_px',None)
        try:
            hits=self.fish.detect(img,**kw)
        except (ort.OrtCtypesError,RuntimeError,OSError,cv2.error) as e:
            self._fallback(e)
            hits=self.fish.detect(img,**kw)
        return near_water(hits,wm,limit)

    def rescue_shadow(self,img,wm):
        # Recheck only while a confirmed cast is active. These hits can extend
        # a wait but cannot initiate a cast, alter quality or count a catch.
        return detect_inland_fish_shadows(
            img,water_mask=wm,use_inland_seg=False,pond_model=self,
            conf_fish=.16,conf_gold=.26,mask_route_line=False,
        )

    @staticmethod
    def filter_first_pass(raw,hud,water):
        hits=[hit for hit in raw if not hud[_inside(hud,hit)]]
        return near_water(hits,water,INLAND_WATER_MAX_DIST_PX if water is not None else None)

    def water(self,img):
        try:
            result=_water_forward(self.seg,img)
        except (AttributeError,ImportError,ValueError,TypeError):
            return self.segment(img,refine_white_line_cv=False)
        except (ort.OrtCtypesError,RuntimeError,OSError,cv2.error) as err:
            self._fallback(err)
            return self.segment(img,refine_white_line_cv=False)
        self.water_only_count+=1
        return result

    def scan(self,img,*,refine=True,scout=False,for_escape=False,min_water=2000,water_only=False):
        """Own two different DML sessions. Finish both before touching any input, capture or fallback.
        Only the original BGR pass can overlap the segmentation. Lighting normalization,
        HUD, route, water, rarity and target selection always use this frame's actual results.
        """
        if water_only and refine:
            raise ValueError("water-only results are not suitable for route planning")
        raw=None
        if self.parallel:
            started=_perf.perf_counter()
            threshold=INLAND_AI_ESCAPE_CONF_FISH if for_escape else (.235 if scout else INLAND_AI_CONF_FISH)
            try:
                future=self._pool.submit(copy_context().run,self.fish.detect,img,conf_fish=threshold,
                    conf_gold=INLAND_AI_CONF_GOLD,min_y=65,max_y=int(img.shape[0]),
                    player_xy=PLAYER_SCREEN_CENTER)
                try:
                    # Do not call water() here: its CPU fallback may close a busy model.
                    if water_only:
                        seg=_water_forward(self.seg,img)
                        self.water_only_count+=1
                    else:
                        seg=self.seg.segment(img,refine_white_line_cv=refine)
                finally:
                    # No capture or model teardown may race a previous frame's GPU work.
                    wait_for_futures((future,))
                raw=future.result()
            except (ort.OrtCtypesError, RuntimeError, OSError, ValueError, MemoryError, cv2.error) as err:
                self._disable_pair()
                self._log(f"优化显卡加速已回退（{type(err).__name__}），本帧重新串行识别。",detail=False)
                # Existing per-model DML -> CPU fallback remains in effect on a second failure.
                return self.scan(img,refine=refine,scout=scout,for_escape=for_escape,min_water=min_water,water_only=water_only)
        else:
            seg=self.water(img) if water_only else self.segment(img,refine_white_line_cv=refine)
        water=seg.water_mask if seg is not None and seg.water_px>=min_water else None
        if scout and water is None:
            raw=None  # ordinary detector threshold and NMS when there is no trustworthy water
        hits=self.shadows(img,water,for_escape=for_escape,mask_supplied=True,scout=scout,first_pass=raw)
        if self.parallel:
            self.pair_count+=1
            self.pair_seconds+=_perf.perf_counter()-started
        return seg,hits

    def shadows(self,img,wm=None,*,for_escape=False,mask_supplied=False,scout=False,first_pass=None):
        if wm is None and not mask_supplied:
            if self.parallel:
                return self.scan(img,refine=False,water_only=True,scout=scout,for_escape=for_escape,min_water=2500)[1]
            seg=self.water(img)
            wm=seg.water_mask if seg is not None and seg.water_px>=2500 else None
        return detect_inland_fish_shadows(
            img, water_mask=wm, use_inland_seg=False, pond_model=self,
            conf_fish=INLAND_AI_ESCAPE_CONF_FISH if for_escape else (.235 if scout and wm is not None else INLAND_AI_CONF_FISH),
            mask_route_line=not for_escape,first_pass=first_pass,
        )

    @staticmethod
    def normalize(img,*,is_warm_sunset):
        return normalized_image(img,is_warm_sunset=is_warm_sunset)

# Demeter constraints apply only to the normal pond action. Every rejection
# acts on a candidate for a later cast, never on a fish already on the line.
def _upper_center(fish):
    return (not fish.is_gold and abs(fish.cx-640.)<=125. and fish.cy<=310.
            and 110.<=fish.dist_to_player<=220.)


def _risk_cost(fish):
    if not _upper_center(fish):
        return 0.
    # Taper at the boundary. An isolated target is still castable.
    return 55.+min(55.,(310.-fish.cy)*1.7)+min(25.,125.-abs(fish.cx-640.))


def return_pulse(plan, approach, base):
    """Proportional single-pulse return for unambiguous bank offsets. Always remeasure after release."""
    if (not plan.found or plan.at_dead_end or not approach.keys or not approach.moved_pulses
            or not 55.<plan.dist_to_line_px<=138.0
            or getattr(plan,'reach_px',0)<165.
            or max(abs(plan.bearing_deg),abs(getattr(plan,'preview_bearing_deg',90.)))>16.):
        return base
    if len(approach.keys)==1 and (abs(approach.cum_dx)>165. or abs(approach.cum_dy)>48.):
        return base
    return min(base,max(0.175,.105+(plan.dist_to_line_px-38.)/275.))


class RecastEvidence:
    """Track only fresh, late shadow positions. A real timeout and confirmed idle rod are also required."""
    def __init__(self):
        self.clear()

    def clear(self):
        self.first=self.last=self.point=None
        self.count=0

    def observe(self, age, position):
        if not math.isfinite(age) or age<7.5 or position is None:
            self.clear()
            return
        if self.last is not None and (age<=self.last or age-self.last>.95 or math.dist(self.point,position)>46.):
            self.clear()
        if self.first is None:
            if age>9.35:return
            self.first=age
            self.point=position
        self.last=age
        self.count+=1

    def settled(self, age):
        return (self.count>=6 and self.first is not None and self.last>=13.1 and
                self.last-self.first>=4.0 and age>=14.3 and 0.<=age-self.last<=1.15)


class BiteCadence:
    """Account for the observer's compute cost in the native 60 ms polling delay.
    No timers in the reel, confirmation, network, popup or stop handlers are changed.
    """
    def __init__(self, runtime, watch):
        self.runtime=runtime
        self.watch=watch
        self.checked_at=None

    def __getattr__(self, key):
        return getattr(self.runtime,key)

    def check(self,frame,now,start):
        self.checked_at=None
        answer=self.watch(frame,now,start)
        if not answer and not self.watch.protect_rare and frame is not None:
            self.checked_at=now
        return answer

    def sleep(self,delay,*args,**kwargs):
        checked,self.checked_at=self.checked_at,None
        if checked is not None and delay==.06 and not args and not kwargs:
            cost=task_time.monotonic()-checked
            if 0.<=cost<=.16:
                target=0.024
                delay=max(0.013,target-cost)
                self.watch.counts["poll_ms"]+=round((.06-delay)*1000)
        return self.runtime.sleep(delay,*args,**kwargs)



def _cast_band(fish):
    # Broad bands. No screen coordinates, images, identity or model data persist.
    if fish.cy >= 550.:return "lower"
    if fish.dist_to_player >= 440.:return "outer"
    if fish.dist_to_player < 150.:return "close"
    return "middle"


@dataclass
class RecoveryProbe:
    """Only inspect a different, reachable fish during an existing cooldown."""
    origin: tuple[float,float]
    walked: float
    began: float
    until: float
    probes: int=0
    previous: float=-1e6
    signature: int|None=None

    def due(self,now,walk,frame):
        if (self.probes>=2 or now<self.began+.32 or now>=self.until-.26
                or walk-self.walked<.16 or now-self.previous<.32):
            return False
        signature=_fingerprint(frame)
        if signature is None or signature==self.signature:return False
        self.signature=signature
        self.previous=now
        self.probes+=1
        return True

    def candidates(self,fishes,water,zones,now,quality,ready,*,confirm=False):
        if (not fishes or not self.began<=now<self.until+(.35 if confirm else 0.) or water is None
                or water.shape!=(720,1280) or cv2.countNonZero(water)<10000):
            return []
        live=[(x,y) for x,y,end in zones if end>now]
        if not live:return []
        # Retain both the original and the translated exclusion, including
        # other recent failures. No screen evidence survives a turn.
        live.append(self.origin)
        rare=quality=='gold_only' or (quality=='gold_priority' and any(f.is_gold for f in fishes))
        choices=[]
        for f in fishes:
            if (rare and not f.is_gold) or f.dist_to_player>350 or f.peak_contrast<44:
                continue
            if not 275<=f.cy<=538 or not ready(f,water_mask=water):continue
            if any(math.hypot(f.cx-x,f.cy-y)<185 for x,y in live):continue
            x,y=round(f.cx),round(f.cy)
            if not 8<=x<1272 or cv2.countNonZero(water[y-7:y+8,x-7:x+8])<210:continue
            choices.append(f)
        return choices

    def same_target(self,first,second,frame):
        signature=_fingerprint(frame)
        return (signature is not None and signature!=self.signature and first.is_gold==second.is_gold
                and math.hypot(first.cx-second.cx,first.cy-second.cy)<=68.)


class ProbeReview:
    """One observation before the fourth sweep. No controls or memory across casts."""
    def __init__(self):
        self.samples=deque(maxlen=3)
        self.pending=None
        self.used=False

    def reset(self):
        self.samples.clear()
        self.pending=None

    def observe(self,step,ret,target,now,signature):
        if (signature is None or ret.state!='miss' or target.is_gold
                or not 1<=step<=4 or target.first_live_snap):
            self.reset()
            return 'continue'
        pos=(ret.cx,ret.cy)
        goal=(target.x,target.y)
        gap=math.dist(pos,goal)
        if self.pending is not None:
            at,last,anchor,key=self.pending
            self.reset()
            still=(step==4 and .035<=now-at<=.40 and signature!=key
                   and math.dist(pos,last)<=6 and math.dist(goal,anchor)<=12
                   and now-target.last_seen_at>=.32)
            return 'verify' if still else 'continue'
        if self.used:return 'continue'
        if step==1:self.samples.clear()
        if len(self.samples)!=step-1 or any(s[4]==signature for s in self.samples):
            self.reset()
            return 'continue'
        if step<4:
            self.samples.append((now,pos,goal,gap,signature))
            return 'continue'
        first=self.samples[0]
        visible_target=now-target.last_seen_at<.32
        if (visible_target or not .24<=now-first[0]<=1.2
                or any(math.dist(p[2],goal)>15 for p in self.samples)
                or max(math.dist(p[1],pos) for p in self.samples)<20
                or min(p[3] for p in self.samples)>30
                or gap<min(p[3] for p in self.samples)+8):
            return 'continue'
        self.pending=(now,pos,goal,signature)
        self.used=True
        return 'observe'

    @staticmethod
    def lost_target(frame,target,seg,rescue):
        if seg is None or seg.water_px<10000 or rescue is None:return False
        anchor=(target.x,target.y)
        if not CastWatch._open_water(seg.water_mask,anchor):return False
        return not any(math.dist((f.cx,f.cy),anchor)<=92 for f in rescue(frame,seg.water_mask))



class CastHistory:
    """Soft ranking only. A reachable solitary fish always remains available."""
    def __init__(self):
        self.results=deque(maxlen=24)

    def record(self,fish,outcome,now):
        if fish.is_gold:return
        if outcome.status=="cancelled":
            if outcome.cancel_reason not in {"out_of_range","red_stall","no_reticle","on_target_miss","timeout"}:
                return
        elif outcome.status!="hit_cast":
            return
        self.results.append((now,_cast_band(fish),outcome.status=="cancelled"))

    def weights(self,now):
        # Refresh on demand. Two discoveries by themselves never blacklist a band.
        while self.results and (now-self.results[0][0]>300 or now<self.results[0][0]):
            self.results.popleft()
        risk={}
        for _,key,failed in self.results:
            risk[key]=risk.get(key,0)+(2 if failed else -1)
        return {k:min(110.,15.*v) for k,v in risk.items() if v>=4}


def _cast_cost(f,previous_x=None):
    dist=float(f.dist_to_player)
    # The bottom and outer bands often need a full cancel pull. Prefer a
    # comparable central shadow while retaining reachable isolated targets.
    side=(previous_x is not None and (previous_x-640.)*(f.cx-640.)<0
          and min(abs(previous_x-640.),abs(f.cx-640.))>105.)
    penalty=max(0.,dist-365.)*1.35+max(0.,dist-450.)*2.5
    penalty+=max(0.,f.cy-535.)*1.95+max(0.,f.cy-605.)*1.3
    penalty+=max(0.,160.-dist)*2.25
    if f.cy<345 and dist>255:
        penalty+=min(68.,(345.-f.cy)*1.15)
    if side:penalty+=135.
    return dist-.85*float(f.cy)+penalty+_risk_cost(f)


def ready_rank(fishes, policy, *,previous_x=None,history=None,timings=None):
    """Keep every eligible fish. Prefer clear, in-reach fish and avoid unnecessary bank switches."""
    choices=list(fishes)
    if len(choices)<2:return choices
    weights=history.weights(task_time.monotonic()) if history is not None else {}
    def base(f):
        tier=0 if policy=="gold_priority" and f.is_gold else 1
        return tier,_cast_cost(f,previous_x),float(f.dist_to_player)
    def key(f):
        tier,cost,dist=base(f)
        return tier,cost+(0. if f.is_gold else weights.get(_cast_band(f),0.)),dist
    ranked=sorted(choices,key=key)
    if len(choices)>1 and timings is not None:
        original=min(choices,key=lambda f:(base(f)[0],base(f)[1]-_risk_cost(f),base(f)[2]))
        if _upper_center(original) and not _upper_center(ranked[0]):
            timings.n["upper_pick"]+=1
    if weights and timings is not None and ranked[0] is not min(choices,key=base):
        timings.n["history_pick"]+=1
    return ranked


def bank_choice(target,matched,fishes,policy,water,ready,*,timings=None):
    """Rerank a high-risk match only against fresh, reachable same-bank alternatives."""
    if matched is not None and (matched.is_gold or (_cast_band(matched)=="middle" and not _upper_center(matched))):
        return matched
    if target.is_gold or policy=="gold_only" or water is None or water.shape!=(720,1280):
        return matched
    if matched is None:return None
    alternatives=[]
    for fish in fishes:
        if fish is matched or _cast_band(fish)!="middle" or _upper_center(fish) or not 265<=fish.cy<=540:
            continue
        if (fish.cx-640.)*(target.cx-640.)<=0 or fish.peak_contrast<40:
            continue
        if not ready(fish,water_mask=water):continue
        x,y=int(round(fish.cx)),int(round(fish.cy))
        if not 7<=x<1273 or cv2.countNonZero(water[y-6:y+7,x-6:x+7])<152:continue
        if _cast_cost(fish, target.cx)+52<_cast_cost(matched,target.cx) or (policy=="gold_priority" and fish.is_gold):
            alternatives.append(fish)
    if not alternatives:return matched
    if timings is not None:
        timings.n["bank_pick"]+=1
        if _upper_center(matched):timings.n["upper_bank"]+=1
    return ready_rank(alternatives,policy,previous_x=target.cx)[0]


def slow_for_shadows(fishes,water,plan):
    """Keep braking for reachable fish. Ignore only unreachable trailing shadows on a clear straight."""
    if not fishes:return False
    if (water is None or water.shape!=(720,1280) or not plan.found or plan.at_dead_end
            or plan.reach_px<310 or plan.dist_to_line_px>42
            or max(abs(plan.bearing_deg),abs(plan.preview_bearing_deg))>8):
        return True
    return any(f.is_gold or f.cy<486 or f.dist_to_player<=520 or abs(f.cx-640.)<370 for f in fishes)


def edge_threshold(fish):
    # Higher, lateral fish need more room to clear a recessed bank.
    if abs(fish.cx-640.)>=125 and fish.cy<=355 and fish.dist_to_player>=180:
        return 45.0
    if fish.dist_to_player>=270 and fish.cy<410:
        return 58.0
    if fish.dist_to_player>=435:
        return 66.0
    return 90.0

def aim_budget(fish):
    if fish.is_gold:
        return 4.5
    if fish.cy>=430:
        # The lower far band needs the original long camera-slew allowance.
        return 4.0 if fish.dist_to_player>=400 else 2.75
    if fish.cy<=290:
        return 2.85
    return 2.45 if fish.dist_to_player>=260 else 2.55

def step_delay(plan, has_fish):
    if not plan.found or plan.at_dead_end:
        return .105
    if not has_fish and max(abs(plan.bearing_deg),abs(plan.preview_bearing_deg))>16 and plan.reach_px>=145:
        return 0.052
    if has_fish or abs(plan.preview_bearing_deg)>16 or plan.reach_px<215:
        return 0.058
    return 0.074

def straight_early(plan,streak,has_fish):
    return (streak>=1 and plan.found and not plan.at_dead_end and not has_fish
            and plan.reach_px>=220 and plan.dist_to_line_px<=68
            and abs(plan.bearing_deg)<=13 and abs(plan.preview_bearing_deg)<=18)

def cancel_delay(reason,base,streak):
    # Never drop the spatial skip zone. A second consecutive failure restores full cooldown.
    if streak>=2:
        return base
    if reason in ("out_of_range","on_target_miss"):return min(base,0.5)
    if reason in ("red_stall","no_reticle","timeout","target_lost"):return min(base,0.36)
    return min(base,.68)

@dataclass
class PondRecast:
    """One target, no inputs. Stop tracking after 1.6 s of forward travel or 4 s total."""
    target: object
    start_walk: float
    started_at: float
    def __post_init__(self):
        self.start_distance=self.target.dist_to_player
    def expired(self,walk,now):
        return walk-self.start_walk>=1.6 or now-self.started_at>=4.
    def observe(self,fishes,walk):
        from maapetit.agent.coastal_vision import match_fish_shadow
        candidate=match_fish_shadow(fishes,(self.target.cx,self.target.cy),max_distance=145.,is_gold=self.target.is_gold)
        if candidate is None:
            return None
        self.target=candidate
        return candidate if walk-self.start_walk>=.10 and self.start_distance-candidate.dist_to_player>=15. else None

def start_range_retry(target,walk,now):
    from maapetit.agent import coastal_vision
    return getattr(coastal_vision,"RouteRecast",PondRecast)(target,walk,now)

def rejoin_candidates(retry,visible,walk,now,water,quality,ready_fn):
    """Follow beta.7's recast window. Prefer a near, open target over waiting on a lost one.
    Returned candidates still need a new stopped-frame check and a fresh release check.
    """
    if retry.expired(walk,now):
        return [],"expired"
    closer=retry.observe(visible,walk)
    if closer is not None:
        return [closer],"original"
    if (now-retry.started_at<.5 or walk-retry.start_walk<.16 or water is None
            or retry.target.is_gold or quality=="gold_only"):
        return [],"tracking"
    alternatives=[]
    for fish in visible:
        if (fish.dist_to_player>285 or math.hypot(fish.cx-retry.target.cx,fish.cy-retry.target.cy)<=145.
                or not ready_fn(fish,water_mask=water)):
            continue
        y,x=_inside(water,fish)
        if y<7 or x<7 or y+7>=water.shape[0] or x+7>=water.shape[1]:
            continue
        if np.count_nonzero(water[y-6:y+7,x-6:x+7])>=152:
            alternatives.append(fish)
    if alternatives:
        return ready_rank(alternatives,quality),"switch"
    return [],"tracking"

class PondTracker(CoastalAdaptiveTracker):
    """A blocked target may clip both axes. Never carry that calibration into the next school."""
    def __init__(self):
        super().__init__()
        self.failures=0
        self._before=None
        self.history=CastHistory()
        self.usage=Counter()
        self._cal_status="adaptive"

    def reload_calibration(self, runtime=None, *, status: str | None = None):
        reset_fn = getattr(self, "reset_reticle_gain", None)
        if callable(reset_fn):
            reset_fn()
        if status:
            self._cal_status = status
        return self.calibration_summary(runtime, status=self._cal_status)

    def calibration_summary(self, runtime=None, *, status: str = "") -> dict:
        if status:
            self._cal_status = status
        resolved_status = self._cal_status or "adaptive"
        content_size = getattr(getattr(runtime, "frame_viewport", None), "content_size", None)
        local_points = 0
        ready = False
        gx = gy = None
        g = getattr(self, "reticle_gain", None)
        if isinstance(g, tuple) and len(g) >= 2:
            gx, gy = g[0], g[1]
        if (
            _HAS_CAST_AIM_V2
            and _CastAimGainStore is not None
            and _CastAimLocalGainTable is not None
            and isinstance(content_size, tuple)
            and len(content_size) == 2
            and content_size[0] > 0
            and content_size[1] > 0
        ):
            try:
                store = _CastAimGainStore("pond", content_size)
                state = store.load_state()
                if state is not None and state.complete:
                    ready = True
                    if gx is None or gy is None:
                        gx, gy = state.x, state.y
                    if resolved_status == "adaptive":
                        resolved_status = "cached"
                    if state.needs_local:
                        lt = _CastAimLocalGainTable(
                            "pond",
                            store.content_size,
                            path=store.path.with_name(f"local-{store.path.name}"),
                        )
                        if lt.load():
                            local_points = len(lt.points)
            except Exception:
                pass
        return {
            "status": resolved_status,
            "ready": ready,
            "global_gain_x": gx,
            "global_gain_y": gy,
            "local_points": local_points,
            "local_hits": int(self.usage.get("local_gain_hit", 0)),
        }

    def begin_cast(self):
        self._before=(self._reticle_gain,self._reticle_samples)

    def finish_cast(self,outcome,target=None):
        if target is not None:self.history.record(target,outcome,task_time.monotonic())
        if outcome.status=='cancelled':
            self.failures+=1
            if self._before is not None and self._before[0] is not None and outcome.cancel_reason in (
                'out_of_range','timeout','on_target_miss','no_reticle','red_stall'
            ):
                self._reticle_gain,self._reticle_samples=self._before
                self._correction_gain.clear()
        elif outcome.status=='hit_cast':
            self.usage["dem_hit"]+=1
            self.failures=0
        self._before=None

@dataclass
class Measures:
    seconds: Counter=field(default_factory=Counter)
    n: Counter=field(default_factory=Counter)
    def add(self,key,start):
        self.seconds[key]+=max(0.0,task_time.monotonic()-start)
        self.n[key]+=1
    window_at: float | None = None
    previous: tuple=(0,0,0,0,0)

    def report_window(self,runtime,counters,now):
        if self.window_at is None or now<self.window_at:
            self.window_at=now
            self.previous=(counters.casts,counters.catches,counters.aim_cancels,counters.escaped,counters.misses)
            return
        elapsed=now-self.window_at
        if elapsed<1800 or runtime.stopped:return
        totals=(counters.casts,counters.catches,counters.aim_cancels,counters.escaped,counters.misses)
        casts,caught,cancels,away,misses=(max(0,x-y) for x,y in zip(totals,self.previous))
        self.previous=totals
        self.window_at=now
        rate=f"{caught*100/casts:.1f}%" if casts else "—"
        runtime.log(f"巡塘分段 · 近 {elapsed/60:.1f} 分钟钓获 {caught}/{casts} 条，"
                    f"折合 {caught*3600/elapsed:.1f} 条/小时，成功率 {rate}，"
                    f"取消 {cancels} 次，游离 {away} 次，空竿 {misses} 次。",detail=False)

    def summary(self):
        labels={'turn':'掉头','bank':'靠岸','back':'回线','aim':'命中瞄准','cancel':'取消瞄准','landing':'等咬钩及收线','miss':'空竿及游离'}
        return '，'.join(f"{txt} {self.n[k]} 次/{self.seconds[k]:.1f}s" for k,txt in labels.items() if self.n[k])

def grass_ribbon(img, wm):
    """Last resort for a white stripe laid directly on grass near the pond.

    Require a narrow continuous stripe, grass on *both* sides, a nearby pond on one side and
    a trajectory intersecting the feet. Do not extrapolate paint past an unseen endpoint.
    Only normalized 720p pond captures are eligible.
    """
    if img.shape!=(720,1280,3) or wm is None or wm.shape!=(720,1280):
        return None
    if cv2.countNonZero(wm)<12000:
        return None
    small=cv2.resize(img,(640,360),interpolation=cv2.INTER_AREA)
    water=wm[::2,::2]>0
    hsv=cv2.cvtColor(small,cv2.COLOR_BGR2HSV)
    grass=cv2.inRange(hsv,(25,96,36),(86,255,255))>0
    bright=cv2.inRange(hsv,(0,0,105),(179,72,255))
    bright[:44]=0
    bright[331:]=0
    bright[:,:133]=0
    bright[:,507:]=0
    bright[142:231,298:346]=0
    bright[water]=0
    clean=cv2.morphologyEx(bright,cv2.MORPH_OPEN,np.ones((3,3),np.uint8))
    n,labels,stats,_=cv2.connectedComponentsWithStats(clean,connectivity=8)
    best=None
    for k in range(1,n):
        x,y,w,h,area=stats[k]
        if h<66 or y+h<128 or y>118 or area<3*h or area>12*h:
            continue
        ys,xs=np.nonzero(labels==k)
        b,a=np.polyfit(ys,xs,1)
        if abs(b)>1.10 or abs(a+225*b-320)>43:
            continue
        err=xs-(a+b*ys)
        if np.percentile(np.abs(err),94)>6.0 or np.std(err)>3.8:
            continue
        rows=np.arange(y,min(226,y+h),2)
        xc=np.rint(a+b*rows).astype(int)
        if len(rows)<33 or np.any((xc<100)|(xc>=540)):
            continue
        both=grass[rows,xc-13]&grass[rows,xc+13]
        if np.mean(both)<.62:
            continue
        banks=max(np.mean(np.any(water[rows[:,None],xc[:,None]+s*np.arange(20,101,5)],axis=1)) for s in (-1,1))
        if banks<.28:
            continue
        score=abs(a+225*b-320)+abs(b)*30
        if best is None or score<best[0]:
            best=(score,k,b,a)
    if best is None:
        return None
    _,k,b,a=best
    route=labels==k
    # A rear fragment can corroborate the forward stripe, never create one by itself.
    for j in range(1,n):
        if j==k or stats[j,1]<224 or stats[j,3]<32:
            continue
        yy,xx=np.nonzero(labels==j)
        if np.mean(np.abs(xx-(a+b*yy))<8)>.85:
            route|=labels==j
    return cv2.resize(route.astype(np.uint8)*255,(1280,720),interpolation=cv2.INTER_NEAREST)

# Additional route checks for occluded white-line corners. No controller access here.
from dataclasses import replace as _replace
from maapetit.agent.tree_chopping_vision import build_player_sprite_mask
from maapetit.agent.tree_chopping_line import detect_route_line

def stripe_mask(img, segment):
    """Confirm white paint between matching banks of soil or grass; keep both axes.
    Returns observed pixels only. Do not draw hypothetical lines across a pond.
    """
    if img.shape != (720, 1280, 3) or segment is None or segment.water_px < 8000:
        return None
    wm = segment.water_mask
    if wm is None or wm.shape != img.shape[:2]:
        return None
    small = cv2.resize(img, (640, 360), interpolation=cv2.INTER_AREA)
    water = cv2.resize(wm, (640, 360), interpolation=cv2.INTER_NEAREST)
    wet = cv2.dilate(water, np.ones((5, 5), np.uint8)) > 0
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    value = hsv[:, :, 2]
    soil = cv2.inRange(hsv, (3, 65, 42), (28, 245, 248)) > 0
    grass = cv2.inRange(hsv, (24, 92, 38), (87, 255, 255)) > 0
    road = getattr(segment, "soil_mask", None)
    if road is not None and road.shape == wm.shape:
        soil |= cv2.resize(road, (640, 360), interpolation=cv2.INTER_NEAREST) > 0
    grass &= ~wet
    soil &= ~wet
    light = (hsv[:,:,1] <= 78) & (value >= 96) & ~wet
    light[:55] = False
    light[328:] = False
    light[:120,:158] = False
    light[:,:58] = False
    light[:,581:] = False
    light[253:,535:] = False
    light[282:,:139] = False
    light[135:151,273:366] = False
    light[build_player_sprite_mask(360, 640)>0] = False
    if np.count_nonzero(light) < 100:
        return None
    both = np.zeros_like(light)
    for axis in (0,1):
        for radius in (9,14):
            a = np.roll(soil, radius, axis)
            b = np.roll(soil,-radius, axis)
            g = np.roll(grass,radius,axis) & np.roll(grass,-radius,axis)
            side = np.maximum(np.roll(value, radius, axis), np.roll(value,-radius,axis))
            # A white bank reflection cannot be credited as road: both sides must be land.
            both |= ((a & b) | g) & (cv2.subtract(value,side)>=16)
    painted = ((light & both).astype(np.uint8)*255)
    painted = cv2.morphologyEx(painted,cv2.MORPH_OPEN,np.ones((2,2),np.uint8))
    painted = cv2.morphologyEx(painted,cv2.MORPH_CLOSE,np.ones((5,5),np.uint8))
    painted[wet]=0
    n,labels,stats,_=cv2.connectedComponentsWithStats(painted)
    valid=np.zeros_like(painted)
    for i in range(1,n):
        x,y,w,h,area=map(int,stats[i])
        span=max(w,h)
        if span<29 or area < max(90,span*1.8) or area>22*(w+h):
            continue
        if x>393 or x+w<247 or y>284 or y+h<90:
            continue
        ys,xs=np.nonzero(labels==i)
        if np.min((xs-320)**2+(ys-225)**2)>130**2:
            continue
        if np.mean(wet[ys,xs])>.03:
            continue
        valid[labels==i]=255
    if not np.any(valid):
        return None
    return cv2.resize(valid,(1280,720), interpolation=cv2.INTER_NEAREST)

# A lateral key is used only for the verified, dry part of a move. In particular
# no key other than forward is allowed to survive a new capture or an OCR call.
@dataclass(frozen=True)
class DiagonalStride:
    side: int
    share: float
    yaw_dx: int
    angle: float


def diagonal_stride(plan, segment, last_side=0, *, tick_s=.078, overhead_s=.045, counts=None):
    """Join short staircase legs by a dry chord in the top-down 1280x720 view."""
    if (segment is None or not plan.found or plan.at_dead_end or plan.reach_px < 150
            or plan.dist_to_line_px > 105 or segment.water_px < 8000 or segment.white_line_px < 600):
        return None
    near = float(plan.bearing_deg)
    far = float(plan.preview_bearing_deg)
    side = 1 if near > 0 else -1
    continuing = side == last_side
    if not ((12 if continuing else 15) <= abs(near) <= 55 and 12 <= abs(far) <= 58
            and near * far > 0 and abs(near-far) <= 17):
        return None
    angle = .56*abs(near) + .44*abs(far)
    if not (14 if continuing else 16) <= angle <= 54:
        return None
    white, water = segment.white_line_mask, segment.water_mask
    if white is None or water is None or white.shape != (720,1280) or water.shape != (720,1280):
        return None
    # Look for both the leading and trailing part of the diagonal. A single
    # horizontal bar, a distant strip across the pond or a fork cannot vote.
    ys,xs = np.nonzero(white[240:458:3,388:893:3])
    dx = (3.*xs - 252.) * side
    dy = (210. - 3.*ys) / .75
    theta = math.radians(angle)
    sn,cs = math.sin(theta),math.cos(theta)
    along = dx*sn + dy*cs
    cross = dx*cs - dy*sn
    good = (dy>12) & (np.abs(cross)<53.)
    close = good & (along>=61.) & (along<144.)
    ahead = good & (along>=144.) & (along<=245.)
    if np.count_nonzero(close)<8 or np.count_nonzero(ahead)<10:
        return None
    if np.count_nonzero((dy>36) & (dy<192) & (dx < -70) & (dx > -195)) > 38:
        return None
    # A true isolated right angle stays a camera turn. A staircase has useful
    # forward displacement over the chord even where a short leg runs sideways.
    if np.median(dy[ahead]) - np.median(dy[close]) < 21.:
        return None
    # Check the swept width of both the actual 45-degree key direction and
    # the intended chord, well past the distance covered by a single pulse.
    offsets = np.arange(-15.,16.,3.)[None,:]
    for ux,uy,limit in ((.70710678,.70710678,76.),(sn,cs,120.)):
        d = np.arange(9.,limit,3.)[:,None]
        xx = np.rint(640 + side*(d*ux+offsets*uy)).astype(np.intp)
        yy = np.rint(450 - .75*(d*uy-offsets*ux)).astype(np.intp)
        if np.any(water[yy,xx]):
            if counts is not None:
                counts['diagonal_water'] += 1
            return None
    # Estimate a normalized vector for simultaneous forward/lateral input.
    # W remains held during frame processing. Compensate with a small residual
    # camera correction rather than applying both full steering commands.
    tick = max(.03,min(.12,tick_s))
    total = tick + max(.0,min(.085,overhead_s))
    target = math.tan(min(theta*.68,math.pi/4))
    share = max(.42,min(1.,target * total / ((.70710678+.29289322*target)*tick)))
    if tick*(1.-share)<.014:
        share = 1.
    actual = math.degrees(math.atan2(tick*share*.70710678,total-tick*share*.29289322))
    residual = angle - actual
    # Keep turning gently towards the next stretch. Limit diagonal bursts so
    # a long, straight continuation can promptly re-enable forward sprint.
    yaw = int(round(min(92.,max(angle*1.70,residual*3.0))))
    return DiagonalStride(side,share,side*yaw,angle)


def bank_yaw(plan, segment, yaw_dx, counts):
    """Delay an inside cut if the next leg sits beyond water but forward is dry."""
    if (segment is None or segment.water_px<8000 or segment.white_line_px<600
            or segment.water_mask is None or segment.water_mask.shape!=(720,1280)
            or abs(yaw_dx)<30 or plan.bearing_deg*plan.preview_bearing_deg<=0
            or not 10.<=abs(plan.bearing_deg)<=57. or plan.dist_to_line_px>110.):
        return yaw_dx
    # The near target can be on the next bank of a tight elbow. Only ease
    # off the current yaw when forward travel is demonstrably still on land.
    wet=segment.water_mask
    side=1 if yaw_dx>0 else -1
    angle=math.radians(min(58.,max(16.,abs(plan.bearing_deg))))
    d=np.arange(15.,106.,5.)
    def water_at(theta,shift):
        ux,uy=math.sin(theta),math.cos(theta)
        xs=np.rint(640+side*(d*ux+shift*uy)).astype(np.intp)
        ys=np.rint(450-.75*(d*uy-shift*ux)).astype(np.intp)
        return wet[ys,xs]>0
    inside=water_at(angle,11.)
    if np.count_nonzero(inside)<2:
        return yaw_dx
    if np.any(water_at(0.,0.)[:11]) or np.any(water_at(0.,-10.)[:11]):
        return yaw_dx
    counts['bank_hold']+=1
    return 0 if np.count_nonzero(inside[:10])>=2 else int(round(.28*yaw_dx))


def dry_heading_check(plan, segment):
    """Is holding forward through the next capture unsafe even before the turn?"""
    turn=plan.bearing_deg
    if (not 13.<=abs(turn)<=50. or segment is None or segment.water_px<8000
            or segment.white_line_px<600 or plan.reach_px<135. or plan.dist_to_line_px>110.):
        return 0
    wet=segment.water_mask
    line=segment.white_line_mask
    if wet is None or line is None or wet.shape!=(720,1280) or line.shape!=wet.shape:
        return 0
    # Check the next ~45 ground pixels in front. Never try to infer the
    # correct turn from water alone. Require a painted, reachable direction.
    if np.count_nonzero(wet[416:441,639:642])<8 or wet[450,640]:
        return 0
    a=math.radians(turn)
    fx,fy=math.sin(a),math.cos(a)
    d=np.arange(6.,133.,2.)
    x=np.rint(640.+fx*d).astype(np.intp)
    y=np.rint(450.-.75*fy*d).astype(np.intp)
    if np.any(wet[y[:34],x[:34]]) or np.count_nonzero(line[y[24:],x[24:]])<3:
        return 0
    return int(round(max(-205.,min(205.,10.5*turn))))


def dry_exit(plan, segment, streak):
    """Allow an earlier restart of an already used sprint only on visible straight land."""
    if (streak<2 or not plan.found or plan.at_dead_end or plan.dist_to_line_px>60.
            or plan.reach_px<305. or abs(plan.bearing_deg)>8. or abs(plan.preview_bearing_deg)>11.
            or segment is None or segment.water_px<8000 or segment.white_line_px<600):
        return False
    wet,line=segment.water_mask,segment.white_line_mask
    if wet is None or line is None or wet.shape!=(720,1280) or line.shape!=(720,1280):
        return False
    return (not np.any(wet[300:443:2,619:662:2])
            and np.count_nonzero(line[210:309:2,580:701:2])>=36)


def align_on_exit(plan, segment, yaw_dx, counts):
    """Center the camera sooner when two observed points agree on a dry, long continuation."""
    near,far=plan.bearing_deg,plan.preview_bearing_deg
    if (segment is None or segment.water_px<8000 or segment.white_line_px<600
            or plan.reach_px<285. or plan.dist_to_line_px>90. or near*far<=0
            or abs(near-far)>10. or not 8.<=abs(near)<=45. or not 7.<=abs(far)<=46.
            or yaw_dx*near<=0 or (abs(near)<=10. and abs(far)<=16.)):
        return yaw_dx
    wet,line=segment.water_mask,segment.white_line_mask
    if wet is None or line is None or wet.shape!=(720,1280) or line.shape!=wet.shape:
        return yaw_dx
    heading=.35*near+.65*far
    angle=math.radians(heading)
    ux,uy=math.sin(angle),math.cos(angle)
    d=np.arange(10.,221.,4.)[:,None]
    side=np.arange(-16.,17.,4.)[None,:]
    x=np.rint(640.+d*ux+side*uy).astype(np.intp)
    y=np.rint(450.-.75*(d*uy-side*ux)).astype(np.intp)
    if np.any(wet[y,x]):
        return yaw_dx
    support=np.any(line[y[20:],x[20:]]>0,axis=1)
    if np.count_nonzero(support)<14 or np.count_nonzero(support[-12:])<5:
        return yaw_dx
    counts["align_exit"]+=1
    return int(round(max(-188.,min(188.,heading*5.7))))


def _arm_evidence(mask, sign):
    """Require a contiguous lateral leg touching the area beside the player, not isolated dots."""
    if mask is None or mask.shape!=(720,1280):
        return None
    side = mask[196:555,640:992] if sign>0 else mask[196:555,289:641][:,::-1]
    small = cv2.resize(side,(176,180),interpolation=cv2.INTER_AREA)
    small = cv2.morphologyEx(small,cv2.MORPH_CLOSE,np.ones((3,9),np.uint8))
    lines = cv2.HoughLinesP(small,1,np.pi/180,threshold=26,minLineLength=43,maxLineGap=10)
    if lines is None:
        return None
    best=None
    for x0,y0,x1,y1 in lines[:,0,:].astype(int):
        if x1<x0:
            x0,x1,y0,y1=x1,x0,y1,y0
        n=x1-x0
        if n<43 or x0>57 or x1<72 or abs(y1-y0)>n*.80:
            continue
        y_at_feet=196+2*(y0-(y1-y0)*x0/n)
        if not 198<=y_at_feet<=526:
            continue
        if y_at_feet<283 and x1<89:
            continue
        score=n-.55*x0-.18*abs(426-y_at_feet)
        if best is None or score>best[0]:
            best=(float(score),float(y_at_feet),int(n)*2)
    return best

def turn_choice(mask, pref=0):
    a=_arm_evidence(mask,-1)
    b=_arm_evidence(mask,1)
    if a and b:
        # Do not guess at a symmetrical T or crossing.
        if not pref and abs(a[0]-b[0]) < 32:
            return None
        sign=pref if pref else (1 if b[0]>a[0] else -1)
    elif a or b:
        sign=-1 if a else 1
    else:
        return None
    arm=a if sign<0 else b
    return sign,arm[1],arm[2]

def _arm_plan(normal, cue):
    sign,y,length=cue
    # Slow steering when still approaching a visible corner, then pivot at the elbow.
    fwd=max(0.,450.-y)
    magnitude=82. if fwd<=82 else 61. if fwd<120 else 28. if fwd<165 else 15.
    return _replace(normal,found=True,at_dead_end=False,bearing_deg=sign*magnitude,
        preview_bearing_deg=sign*max(46.,magnitude),seed_xy=(640.,y),
        target_xy=(640.+sign*min(length,155.),y),preview_xy=(640.+sign*min(length,240.),y),
        dist_to_line_px=min(normal.dist_to_line_px,95.),reach_px=max(140.,min(210.,float(length))))

def _forward_arc(mask, water, *, max_radius=305, hidden_elbow=False):
    """Second opinion when the tracked arm touches the heels instead of the forward road.

    Score observed ribbon fragments in two forward distance bands. A nearer fragment under
    the feet often belongs to the previous leg during a turn. It must not decide the
    direction if a longer and straighter continuation is visible in front of the avatar.
    """
    if mask is None or mask.shape!=(720,1280):
        return None
    roi=mask[194:478,320:960].copy()
    roi[112:267,284:362]=0
    # Reduce the cost of connected components and close only narrow print seams.
    small=cv2.resize(roi,(160,71),interpolation=cv2.INTER_AREA)
    small=cv2.morphologyEx((small>=40).astype(np.uint8),cv2.MORPH_CLOSE,np.ones((3,3),np.uint8))
    n,labels,stats,_=cv2.connectedComponentsWithStats(small)
    best=None
    for k in range(1,n):
        x,y,w,h,area=stats[k]
        if area<22 or max(w,h)<11 or area>18*(w+h):
            continue
        ys,xs=np.nonzero(labels==k)
        dx=(xs-80)*4.+2.
        dy=(64-ys)*4./.75-2.
        r=np.hypot(dx,dy)
        front=dy>=8.
        gap = float(r.min())
        # A player-sized occlusion can hide the start of the returning ribbon.
        # Require a long, centered strip of visible road and a fully dry chord.
        extended = (hidden_elbow and water is not None and 213. < gap <= 248.
                    and r.max()-gap >= 110. and np.min(np.abs(dx)) <= 102.
                    and dy.max() >= 265. and area >= 68)
        if not front.any() or (gap>213. and not extended):
            continue
        if r.min()>162. and np.min(np.abs(dx))>102.:
            continue
        if r.max()<174. or r.max()-r.min()<48.:
            continue
        band=(r>=156.)&(r<=max_radius)&front
        if np.count_nonzero(band)<15:
            continue
        angles=np.degrees(np.arctan2(dx,dy))
        # Select the advancing part of a curved centerline, not a tangential return strip.
        n1=band&(r<=226.)
        n2=band&(r>=225.)
        if np.count_nonzero(n1)<5:
            n1=band
        if np.count_nonzero(n2)<5:
            n2=band
        near=float(np.median(angles[n1]));far=float(np.median(angles[n2]))
        if abs(near)>84. or abs(near-far)>63.:
            continue
        j=np.argmin(np.abs(angles-near)+np.abs(r-198.)*.16+np.where(band,0,2000))
        jj=np.argmin(np.abs(angles-far)+np.abs(r-272.)*.16+np.where(band,0,2000))
        x1,y1=640+dx[j],450-dy[j]*.75
        x2,y2=640+dx[jj],450-dy[jj]*.75
        if water is not None:
            # A parallel line on another bank must not win a turn.
            ii=np.linspace(0.05,.98,25)
            crossed=water[np.rint(450+(y1-450)*ii).astype(int),np.rint(640+(x1-640)*ii).astype(int)]>0
            if extended:
                if (abs(near) > 40. or abs(far-near) > 16. or np.any(crossed)
                        or water[int(y1),int(x1)] or water[int(y2),int(x2)]):
                    continue
                yy = np.rint(450+(y1-450)*ii).astype(int)
                xx = np.rint(640+(x1-640)*ii).astype(int)
                if np.any(water[yy,xx-12]) or np.any(water[yy,xx+12]):
                    continue
            if crossed.sum()>8 or (water[int(y1),int(x1)] and water[int(y2),int(x2)]):
                continue
        score=abs(near)*.64+abs(far)*.36-.09*min(160.,float(r.max()-r.min()))-.04*min(310.,float(r.max()))
        if best is None or score<best[0]:
            best=score,near,far,(float(x1),float(y1)),(float(x2),float(y2)),float(r.max())
    return best

def forward_plan(img,segment,normal,wl,painted):
    if segment is None or segment.water_px<8000 or img.shape!=(720,1280,3):
        return None
    water=segment.water_mask
    candidates=[]
    for source in [wl,painted]:
        arc=_forward_arc(source,water,hidden_elbow=(source is painted and (normal.at_dead_end
                                                or (abs(normal.bearing_deg)>=80. and normal.target_xy[1]>=450.))
                                                and normal.rear_px>=900 and wl is not None))
        if arc is None:
            continue
        score,near,far,p,q,reach=arc
        if normal.at_dead_end and reach<230. and abs(near)<15. and abs(far)<18.:
            continue
        if normal.found and not normal.at_dead_end and abs(normal.bearing_deg)<12 and normal.reach_px>185 and abs(near)>52:
            continue
        candidates.append(arc)
    if not candidates:
        return None
    score,near,far,p,q,reach=min(candidates,key=lambda x:x[0])
    return _replace(normal,found=True,at_dead_end=False,bearing_deg=near,
        preview_bearing_deg=far, target_xy=p,preview_xy=q,reach_px=min(219.,reach),dist_to_line_px=min(90.,normal.dist_to_line_px))


def _short_forward_leg(plan, segment):
    """A brief elbow under the heel must not overrule a clearly visible route ahead."""
    if (segment is None or segment.white_line_px<600 or segment.water_px<8000
            or not plan.found or plan.at_dead_end or abs(plan.bearing_deg)<75.
            or plan.target_xy[1]<445. or plan.reach_px>225.):
        return None
    line,water=segment.white_line_mask,segment.water_mask
    if line is None or water is None or line.shape!=(720,1280) or water.shape!=line.shape:
        return None
    # Inspect the original forward mask, before removing the entire player box.
    # No extrapolation from the rear, no new line generated from the terrain.
    yy,xx=np.nonzero(line[276:416:2,500:781:2])
    dx,dy=2.*xx-140.,(174.-2.*yy)/.75
    r=np.hypot(dx,dy)
    ahead=(r>=65.) & (r<=203.) & (np.abs(dx)<dy*.85)
    if np.count_nonzero(ahead)<68:
        return None
    close=ahead & (r>=85.) & (r<142.)
    far=ahead & (r>=142.)
    if np.count_nonzero(close)<24 or np.count_nonzero(far)<18:
        return None
    if np.ptp(dy[ahead])<48. or np.ptp(np.percentile(dx[close],[5.,95.]))>150.:
        return None
    def pick(band,distance):
        indices=np.flatnonzero(band)
        score=np.abs(dx[indices])*.55+np.abs(r[indices]-distance)
        j=indices[np.argmin(score)]
        local=band & (np.abs(dy-dy[j])<8.) & (np.abs(dx-dx[j])<22.)
        return float(np.median(dx[local])),float(np.median(dy[local]))
    x,y=pick(close,117.)
    u,v=pick(far,166.)
    if abs(x-u)>74. or v-y<4.:
        return None
    near=math.degrees(math.atan2(x,y))
    preview=math.degrees(math.atan2(u,v))
    if abs(near)>36. or abs(preview-near)>29.:
        return None
    # Require real nearby paint and a dry path both to and beyond the target.
    for x0,y0,a,b in ((0.,0.,x,y),(x,y,u,v)):
        xs=np.rint(np.linspace(640.+x0,640.+a,32)).astype(np.intp)
        ys=np.rint(np.linspace(450.-.75*y0,450.-.75*b,32)).astype(np.intp)
        width=np.minimum(7,np.rint(.18*(450.-ys))).astype(np.intp)
        if np.any(water[ys,xs]) or np.any(water[ys,xs-width]) or np.any(water[ys,xs+width]):
            return None
    return _replace(plan,bearing_deg=near,preview_bearing_deg=preview,
                    target_xy=(640.+x,450.-.75*y),preview_xy=(640.+u,450.-.75*v),
                    reach_px=min(201.,max(145.,v)),dist_to_line_px=abs(x))


def plan_or_recover(plan_fn,img,segment,pref=0):
    plan=_plan_from_masks(plan_fn,img,segment,pref)
    if not pref and img.shape==(720,1280,3):
        return _short_forward_leg(plan,segment) or plan
    return plan


def _plan_from_masks(plan_fn,img,segment,pref=0):
    """Compare line evidence at junctions before committing to a turnaround."""
    wl=segment.white_line_mask if segment is not None and segment.white_line_px>=600 else None
    normal=plan_fn(img,seg_white_line_mask=wl,preferred_side_sign=pref)
    if segment is None or img.shape!=(720,1280,3):
        return normal
    if (normal.found and not normal.at_dead_end and normal.reach_px>=220.
            and abs(normal.bearing_deg)<48. and abs(normal.preview_bearing_deg)<42.):
        return normal
    painted=stripe_mask(img,segment)
    forward=forward_plan(img,segment,normal,wl,painted)
    if forward is not None:
        return forward
    if normal.found and not normal.at_dead_end and (normal.reach_px>=220. or abs(normal.bearing_deg)>42.):
        return normal
    weak=normal.at_dead_end or not normal.found or normal.reach_px<125.
    if painted is not None:
        pi=plan_fn(img,line_mask=painted,preferred_side_sign=pref)
        if pi.found and not pi.at_dead_end and pi.dist_to_line_px<=115 and pi.reach_px>=145.:
            if (abs(pi.bearing_deg)>=72. and pi.target_xy[1]>=445. and normal.found
                    and not normal.at_dead_end and normal.reach_px>=135. and normal.dist_to_line_px<=105.
                    and abs(normal.bearing_deg)<=46. and 0.<normal.target_xy[1]<=390.
                    and 0.<normal.target_xy[0]<1280. and segment.water_mask is not None
                    and segment.water_mask.shape==(720,1280)):
                # A short rear fragment in the paint mask must not overwrite
                # a forward model track when its whole approach is on land.
                tx,ty=normal.target_xy
                xx=np.rint(np.linspace(640.,tx,32)).astype(np.intp)
                yy=np.rint(np.linspace(450.,ty,32)).astype(np.intp)
                if not np.any(segment.water_mask[yy,xx]):
                    return normal
            if abs(pi.bearing_deg)>34 or abs(pi.preview_bearing_deg)>32:
                return pi
            if weak and pi.reach_px>normal.reach_px+55:
                return pi
    if weak:
        if wl is not None:
            cue=turn_choice(wl,pref)
            if cue:
                return _arm_plan(normal,cue)
        if painted is not None:
            cue=turn_choice(painted,pref)
            if cue:
                return _arm_plan(normal,cue)
        if (normal.at_dead_end or wl is not None) and segment.water_px>=8000:
            cv_mask=detect_route_line(img)
            if cv_mask is not None:
                cv_mask=cv_mask.copy()
                cv_mask[segment.water_mask>0]=0
                cue=turn_choice(cv_mask,pref)
                if cue:
                    return _arm_plan(normal,cue)
        if segment.water_px>=12000:
            alt=grass_ribbon(img,segment.water_mask)
            if alt is not None:
                plan=plan_fn(img,line_mask=alt,preferred_side_sign=pref)
                if (plan.found and not plan.at_dead_end and plan.reach_px>=110 and
                        abs(plan.bearing_deg)<=48 and plan.dist_to_line_px<=150):
                    return plan
    return normal

def probe_corner(runtime,adapter,plan_fn,move_fn,sign):
    """One small, stopped view check. Restore heading if there is no forward leg."""
    from maapetit.agent.navigation.models import NavigationError
    delta=210*sign
    if runtime.stopped:
        return False
    adapter.check()
    if move_fn(runtime.controller,delta,0) is False:
        raise NavigationError("检查转角时镜头移动失败")
    runtime.sleep(.105)
    for _ in range(2):
        if runtime.stopped:
            return False
        frame=runtime.capture()
        if frame is None:
            break
        plan=plan_fn(frame)
        if not (plan.found and not plan.at_dead_end and plan.reach_px>=120.
                and plan.dist_to_line_px<145 and -14.<=plan.bearing_deg*sign<=97.
                and (plan.bearing_deg*sign>=20. or plan.preview_bearing_deg*sign>=18.)):
            break
        runtime.sleep(.045)
    else:
        return True
    if not runtime.stopped:
        adapter.check()
        if move_fn(runtime.controller,-delta,0) is False:
            raise NavigationError("检查转角后未能恢复镜头")
        runtime.sleep(.095)
    return False

def turn_at_end(runtime,adapter,*,plan_fn,camera_move_fn):
    """Use native step lengths and require a second stable sighting before resuming walk."""
    from maapetit.agent.navigation.line_route import pitch_to_top_down
    from maapetit.agent.navigation.models import NavigationError
    def good(plan):
        return (plan.found and not plan.at_dead_end and plan.reach_px>=135.
                and abs(plan.bearing_deg)<=24. and plan.dist_to_line_px<=128.)
    for step in range(22):
        if runtime.stopped:
            return False
        adapter.check()
        if camera_move_fn(runtime.controller,180,0) is False:
            raise NavigationError("掉头时镜头移动失败")
        runtime.sleep(.055)
        if step<8 or runtime.stopped:
            continue
        frame=runtime.capture()
        if frame is None or not good(plan_fn(frame)):
            continue
        runtime.sleep(.070)
        if runtime.stopped:
            return False
        second=runtime.capture()
        if second is not None and good(plan_fn(second)):
            pitch_to_top_down(runtime,adapter,steps=2,dy_step=160,camera_move_fn=camera_move_fn)
            return True
    if not runtime.stopped:
        pitch_to_top_down(runtime,adapter,steps=2,dy_step=160,camera_move_fn=camera_move_fn)
    return False



# Per-cast state for the existing opt-in pond task. Never sends input.
from collections import Counter as _Counter
import zlib as _zlib
from maapetit.agent import fishing_vision as _fishing
from maapetit.agent.pond_demeter_vision import detect_inland_bobber, detect_inland_bobber_ripple


def _fingerprint(frame):
    """Exclude most of the static HUD. Count motion evidence only on changed frames."""
    if frame is None or frame.ndim != 3 or frame.size == 0:
        return None
    return _zlib.crc32(frame[75:640:12,70:1195:12].tobytes())


def _dim_hook(vision, frame):
    """Use the normal full template bank on small, plausible *dim* gold clusters only."""
    if (frame is None or frame.ndim != 3 or frame.shape[2] != 3
            or not getattr(vision, '_bite_templates', None)):
        return None
    x, y, width, height = _fishing.BITE_SEARCH_ROI
    patch = frame[y:y+height, x:x+width]
    h, w = patch.shape[:2]
    if h < 40 or w < 40:
        return None
    half = cv2.resize(patch, (w//2, h//2), interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(half, cv2.COLOR_BGR2HSV)
    # Limit to compact gold areas that fall below the native bright pixel threshold.
    sample = cv2.inRange(hsv, (11, 77, 119), (33, 245, 213))
    if cv2.countNonZero(sample) < 10:
        return None
    small = cv2.morphologyEx(sample, cv2.MORPH_CLOSE, np.ones((3,3),np.uint8))
    n,labels,stats,_ = cv2.connectedComponentsWithStats(small)
    candidates = []
    for i in range(1,n):
        px,py,pw,ph,area = map(int,stats[i])
        if not (4<=pw<=22 and 4<=ph<=22 and 12<=area<=235 and .4<=pw/ph<=2.3):
            continue
        candidates.append((abs(pw-10)+abs(ph-11),px,py,pw,ph,i))
    best = None
    for _,px,py,pw,ph,i in sorted(candidates)[:5]:
        light=hsv[py:py+ph,px:px+pw,2][labels[py:py+ph,px:px+pw]==i]
        if light.size<10:
            continue
        level=float(np.percentile(light,80))
        if not 123<=level<=205:
            continue
        x0,y0=max(0,2*px-18),max(0,2*py-18)
        crop=patch[y0:2*(py+ph)+18,x0:2*(px+pw)+18]
        lit=cv2.convertScaleAbs(crop,alpha=min(1.84,243./level))
        candidate=vision._match_bite_in_crop(lit,x+x0,y+y0,None)
        if candidate is None or candidate.cc_score<.88 or candidate.sq_score<.84:
            continue
        if best is None or candidate.cc_score>best.cc_score:
            best=candidate
    return best


class BiteView:
    """Delegates everything except the fallback for otherwise missed bite icons."""
    def __init__(self, vision, watch):
        self.vision=vision
        self.watch=watch
        self.last_probe=-1e6
        self.previous=None

    def __getattr__(self,name):
        return getattr(self.vision,name)

    def detect_bite(self, frame):
        if frame is None:
            return None
        hit=self.vision.detect_bite(frame)
        if hit is not None:
            return hit
        now=task_time.monotonic()
        if now-self.watch.released<.85 or now-self.last_probe<.135:
            return None
        self.last_probe=now
        if (not getattr(self.vision,'rod_action_ready',False)
                or _fishing.is_idle_hud(self.vision,frame)
                or not self.vision.is_fishing_rod_active(frame)):
            self.previous=None
            return None
        extra=_dim_hook(self.vision,frame)
        if extra is None:
            self.previous=None
            return None
        # Never use just the hue. Medium-confidence matches require temporal agreement.
        pos=extra.box[:2]
        prior=self.previous
        self.previous=(pos,now)
        if ((extra.cc_score>=.954 and extra.sq_score>=.92)
                or (prior and now-prior[1]<=.42 and math.dist(prior[0],pos)<=36)):
            self.watch.dim=True
            return extra
        return None


class PondAimGuard:
    """Cancel a stationary invalid red circle, only after several updated frames.
    Normal hits, brief red crossings, stamina OCR and the native stop policy keep priority.
    """
    def __init__(self, stop_ctrl, started, *, is_gold=False, target=None):
        self.control=stop_ctrl
        self.started=started
        self.gold=is_gold
        self.upper=target is not None and not is_gold and _upper_center(target)
        self.anchor=None
        self.red_since=0.
        self.count=0
        self.last_signature=None

    def __call__(self,frame,ret):
        reason=self.control.timed_stop()
        if reason:
            return reason
        if self.gold or ret is None or ret.state!='red':
            self.anchor=None
            self.count=0
            return None
        now=task_time.monotonic()
        key=_fingerprint(frame)
        pos=(ret.cx,ret.cy)
        if self.anchor is None or math.dist(self.anchor,pos)>13.:
            self.anchor=pos
            self.red_since=now
            self.count=1
        elif key is not None and key!=self.last_signature:
            self.count+=1
        self.last_signature=key
        if self.upper and self.count>=4 and now-self.red_since>=.40 and now-self.started>=1.16:
            return 'red_stall'
        if self.count>=4 and now-self.red_since>=.46 and now-self.started>=1.35:
            return 'red_stall'
        return None


class CastWatch:
    """One reference frame per cast. Do not infer escape from a single blank detection."""
    def __init__(self, detect, drop, *, segment_frame=None, detect_fish_with_water=None,
                 runtime=None, vision=None, cast_idx=0, metrics=None, rescue=None):
        self.detect=detect
        self.drop=drop
        self.segment=segment_frame
        self.with_water=detect_fish_with_water
        self.rescue=rescue
        self.runtime=runtime
        self.vision=vision
        self.cast_idx=cast_idx
        self.released=task_time.monotonic()
        self.counts=metrics.n if metrics is not None else _Counter()
        self.dim=False
        self.warned=set()
        self.reason=''
        self.bite_at=None
        self.protect_rare=False
        self.ripple_seen=False
        self.opening_xy=None
        self.opening_ring=False
        self.clear_ring_at=None
        self.next_ripple_at=1.0
        self.anchor_at=None
        self.last_probe=None
        self.frames=0
        self.reset()

    def reset(self):
        self.prev_dist=None
        self.anchor=None
        self.anchor_at=None
        self.pending=None
        self.pending_count=0
        self.far_count=0
        self.away_since=None
        self.last_near=None
        self.blank_count=0
        self.empty_since=None
        self.idle_count=0
        self.last_idle_check=-1e6
        self.last_probe=None
        self.last_sig=None
        self.frozen_since=None
        self.recast_evidence=RecastEvidence()
        self.avoid_repeat=False
        self.fresh_after=task_time.monotonic()+.65
        self.last_rescue=-1e6
        self.clear_ring_at=None
        self.near_streak=0
        self.check_change_at=None
        self.far_gate=None
        self.reason=''

    def note(self, key, msg, *, detail=True):
        if key in self.warned:
            return
        self.warned.add(key)
        self.counts[key]+=1
        if self.runtime is not None and not self.runtime.stopped:
            self.runtime.log(f"第 {self.cast_idx} 竿{msg}",detail=detail)

    def _clear_away(self):
        self.away_since=None
        self.far_count=0
        self.prev_dist=None
        self.check_change_at=None
        self.far_gate=None

    def _bobber(self, frame, water):
        # Large camera jumps or another rod must not overwrite the local anchor on two frames.
        candidate=detect_inland_bobber(frame,water,expected_xy=self.drop)
        if candidate is None:
            self.pending=None
            self.pending_count=0
            return
        offset=math.dist(candidate,self.drop) if self.drop is not None else 0.
        if self.drop is not None and offset>175.:
            self.note('remote_float',f"浮标候选偏离落点 {offset:.0f}px，保留原落点复核。")
            self.pending=None
            self.pending_count=0
            return
        if self.pending is not None and math.dist(candidate,self.pending)<=23.:
            self.pending_count+=1
        else:
            self.pending_count=1
        self.pending=candidate
        needed=2 if self.drop is None or offset<=90 else 3
        if self.pending_count>=needed:
            self.anchor=candidate
            self.anchor_at=task_time.monotonic()
            self._clear_away()
            self.blank_count=0
            if offset>90:
                self.note('float_shift',f"浮标连续确认，已按实际位置校正 {offset:.0f}px。")

    @staticmethod
    def _open_water(water,point):
        if water is None or point is None:
            return False
        x,y=map(int,point)
        h,w=water.shape[:2]
        if not (34<=x<w-34 and 34<=y<h-34):
            return False
        return cv2.countNonZero(water[y-34:y+35,x-34:x+35])>=3650

    def _ripple(self,frame,water,elapsed,*,early=False):
        # A landing splash or steady glare often fills the annulus from the very
        # first sample. A new ring after clear water is independent evidence.
        pos=self.anchor
        if pos is None:
            sample=detect_inland_bobber(frame,water,expected_xy=self.drop) if early else self.pending
            if sample is not None and self.drop is not None and math.dist(sample,self.drop)<=90.:
                pos=sample
        if pos is None:
            return False
        if not detect_inland_bobber_ripple(frame,water,pos):
            if self.opening_ring and self.anchor is not None and not early:
                self.clear_ring_at=elapsed
            return False
        if not self.protect_rare:
            if early or (elapsed<1.60 and self.clear_ring_at is None):
                if not self.opening_ring:
                    self.opening_xy=pos
                    self.counts["splash"]+=1
                    self.opening_ring=True
                return False
            if self.opening_ring and self.clear_ring_at is None:
                # One persistent ring is still the same observation, regardless
                # of the number of different frames in the vicinity.
                return False
        self.ripple_seen=True
        self._clear_away()
        self.blank_count=0
        if self.opening_ring:self.counts["second_ring"]+=1
        self.note("ripple",f"浮漂周围出现水纹（{elapsed:.1f} 秒），保留本竿，继续等咬钩。")
        return True

    def _clear_departure(self,frame,water,ref,near,now,elapsed,extra):
        """An opening ring needs sustained *positive* departure evidence to retract.
        No time-only decision, no single blank, stale frame or uncertain float.
        """
        if not self.opening_ring or self.protect_rare:
            return True
        if (elapsed<4.65 or not self._open_water(water,ref) or near<138.
                or self.far_count<4 or self.away_since is None or now-self.away_since<1.):
            self.far_gate=None
            return False
        if self.last_near is not None and now-self.last_near<2.0:
            self.check_change_at=self.last_near+2.
            self.far_gate=None
            return False
        if self.far_gate is None:
            self.far_gate=now
            return False
        if now-self.far_gate<.19:return False
        # The camera can pan after a cast. Require a current bobber near our
        # anchor or a previously measured drop, never a far-away candidate.
        actual=detect_inland_bobber(frame,water,expected_xy=ref)
        if (actual is None or math.dist(actual,ref)>35. or self.opening_xy is None
                or math.dist(actual,self.opening_xy)>42.):
            self.far_gate=None
            return False
        if self.rescue is not None:
            weak=self.rescue(frame,water) if extra is None else extra
            self.last_rescue=now
            if any(math.hypot(f.cx-actual[0],f.cy-actual[1])<=112. for f in weak):
                self._clear_away()
                self.last_near=now
                self.note('restored_shadow','收竿前在浮漂附近找回鱼影，继续等咬钩。')
                return False
        self.counts['splash_away']+=1
        return True

    def __call__(self, frame, now, start):
        if frame is None or (self.runtime is not None and self.runtime.stopped):
            return False
        elapsed=now-start
        if now<self.fresh_after or elapsed<1.0:
            return False
        # Keep the immediate splash out of the observation window, as in beta.7.
        if elapsed<1.30:
            if not self.ripple_seen and self.segment is not None and elapsed>=self.next_ripple_at:
                self.next_ripple_at=elapsed+.25
                early=self.segment(frame)
                if early is not None and early.water_px>=2000:
                    self._ripple(frame,early.water_mask,elapsed,early=True)
            return False
        if self.vision is not None and now-self.last_idle_check>=.105:
            self.last_idle_check=now
            idle=_fishing.is_idle_hud(self.vision,frame)
            self.idle_count=self.idle_count+1 if idle else 0
            if idle:
                self.near_streak=0
                self._clear_away()
                if (self.idle_count>=3 and elapsed>=1.75 and self.vision.rod_action_ready
                    and self.vision.is_fishing_rod_equipped(frame)
                    and not self.vision.is_fishing_rod_active(frame)):
                    self.reason='idle'
                    return True
                return False
        if self.idle_count or self.ripple_seen:
            return False
        # Fresh samples, with shorter spacing when the target is moving away.
        # Quiet, locked casts only need periodic fish tracking. The native bite
        # icon detector still checks every frame, with priority over recovery.
        # Bite and popup checks run before this observer on every captured frame.
        # Throttle only the heavier fish/shore pass on a confirmed stable target.
        steady=(self.near_streak>=3 and not self.protect_rare and self.anchor is not None
                and self.last_near is not None and now-self.last_near<.65 and elapsed<7.0)
        spacing=.22 if self.far_count else (.29 if self.blank_count else (.46 if steady else .36))
        if self.check_change_at is not None and self.last_probe is not None:
            spacing=max(.09,min(.22,self.check_change_at-self.last_probe))
        if self.far_gate is not None:spacing=.19
        if self.last_probe is not None and now-self.last_probe<spacing:
            return False
        self.last_probe=now
        self.check_change_at=None
        prior_near=self.near_streak
        self.near_streak=0
        signature=_fingerprint(frame)
        if signature is None or signature==self.last_sig:
            self.recast_evidence.clear()
            if self.frozen_since is None:self.frozen_since=now
            self._clear_away()
            self.blank_count=0
            if now-self.frozen_since>=1.3:
                self.note('stale_frame','画面暂未更新，重新读取咬钩和浮标状态。',detail=False)
            return False
        self.last_sig=signature
        self.frozen_since=None
        self.frames+=1
        self.counts['watch_samples']+=1
        if steady:self.counts['steady_samples']+=1
        water=None
        pair_owner=getattr(self.detect,"__self__",None)
        paired_hits=None
        if (isinstance(pair_owner,PondModels) and pair_owner.parallel and self.segment is not None
                and self.with_water is not None and (self.anchor is not None or self.drop is not None)):
            sg,paired_hits=pair_owner.scan(frame,refine=False,for_escape=True,water_only=True)
            if sg is None or sg.water_px<2000:
                paired_hits=None
        else:
            sg=self.segment(frame) if self.segment is not None else None
        if sg is not None and sg.water_px>=2000:
            water=sg.water_mask
            if self.anchor is None:
                self._bobber(frame, water)
            if self._ripple(frame,water,elapsed):
                return False
        ref=self.anchor if self.anchor is not None else self.drop
        if ref is None:
            self._clear_away()
            if elapsed>=3.2:
                self.note("no_float","未定位到浮标，继续复核咬钩图标。",detail=False)
            return False
        hits=(paired_hits if paired_hits is not None else
              self.with_water(frame,water) if self.with_water is not None and water is not None
              else self.detect(frame))
        if self.runtime is not None and self.runtime.stopped:
            return False
        # After the float has been confirmed, do not keep an unrelated shadow
        # near the *old* crosshair alive forever. Allow a short hand-over window.
        age=now-self.released
        transition=(self.anchor is not None and self.anchor_at is not None and now-self.anchor_at<.85)
        def distance(h):
            p=(h.cx,h.cy)
            value=math.dist(p,ref)
            return min(value,math.dist(p,self.drop)) if transition and self.drop is not None else value
        near=min((distance(h) for h in hits),default=math.inf)
        if not self.protect_rare and age>=7.5:
            radius=75. if self.anchor is not None else 82.
        else:
            radius=105.
        # Only strong evidence renews the full grace period. Uncertain hits
        # should not indefinitely reset the same stalled cast.
        extra=None
        if (near>radius and water is not None and self.rescue is not None and age>=2.05 and now-self.last_rescue>=.75):
            self.last_rescue=now
            extra=list(self.rescue(frame,water))
            nearer=min((distance(h) for h in extra),default=math.inf)
            weak_limit=88. if age<7.5 else 60.
            if nearer<=weak_limit:
                self.note('restored_shadow','常规识别暂失，二次复核在浮标附近找回鱼影。')
                near=nearer
        if age>=7.5 and not self.protect_rare:
            center=None
            if (not transition and extra is None and near<=radius and not self.ripple_seen
                    and self._open_water(water,ref) and 'remote_float' not in self.warned
                    and 'restored_shadow' not in self.warned):
                candidate=min(hits,key=distance,default=None)
                if candidate is not None and not getattr(candidate,"is_gold",False):
                    center=(candidate.cx,candidate.cy)
            self.recast_evidence.observe(age,center)
        if near<=radius:
            if (self.anchor is not None and not transition and extra is None and
                    self._open_water(water,self.anchor) and near<=60. and not self.protect_rare):
                self.near_streak=min(4,prior_near+1)
            self._clear_away()
            self.last_near=now
            self.blank_count=0
            self.empty_since=None
            if age>=7.5:
                self.note('patient',f'已经等待 {age:.1f} 秒，鱼影仍在落点附近，继续等咬钩。',detail=False)
            return False
        if self.segment is not None and (sg is None or sg.water_px<10000):
            self._clear_away()
            self.blank_count=0
            self.empty_since=None
            if elapsed>=3.5:
                self.note('water_missing','水面暂时未识别，重新核对鱼竿和浮标。',detail=False)
            return False
        # Enough water on the screen is not evidence that the drop itself
        # is visible. A shore mask or obstruction cannot prove departure.
        if water is not None:
            x,y=(int(round(n)) for n in ref)
            h,w=water.shape[:2]
            if (x<10 or y<10 or x>=w-10 or y>=h-10 or
                    cv2.countNonZero(water[y-10:y+11,x-10:x+11])<110):
                self._clear_away()
                self.blank_count=0
                self.empty_since=None
                if "local_water_lost" not in self.warned:
                    self.counts["local_water_lost"]+=1
                    self.warned.add("local_water_lost")
                return False
        if not math.isfinite(near):
            self._clear_away()
            self.blank_count+=1
            if self.empty_since is None:self.empty_since=now
            if elapsed>=3.25 and self.blank_count>=3:
                self.note('blank','浮标附近未识别到鱼影，正在复查，暂不收竿。',detail=False)
            # An empty pond is weaker evidence than a tracked target moving away.
            # Protect late bites, including the observed 13.88-second success.
            known_float=self.anchor is not None
            drop_clear=(age>=12.8 and 'remote_float' not in self.warned
                        and self._open_water(water,self.drop))
            if (age>=12.75 and self.blank_count>=5 and now-self.empty_since>=1.4
                    and (known_float or drop_clear) and water is not None
                    and (self.last_near is None or now-self.last_near>=2.)):
                self.reason='empty'
                return True
            return False
        self.blank_count=0
        self.empty_since=None
        approaching=self.prev_dist is not None and near<=185. and self.prev_dist-near>=7.
        self.prev_dist=near
        grace=.75 if self.protect_rare else (.43 if age>=7.5 else .60)
        if approaching or (self.last_near is not None and now-self.last_near<grace):
            # If a previously close fish leaves abruptly, check again at
            # the end of its grace period, not another full quiet interval.
            if (not approaching and self.anchor is not None and near>=165.
                    and self.last_near is not None and not self.protect_rare):
                self.check_change_at=self.last_near+grace
            self.far_gate=None
            self.away_since=None
            self.far_count=0
            return False
        if self.away_since is None:self.away_since=now
        self.far_count+=1
        remote='remote_float' in self.warned and self.anchor is None
        strong_away=(self.anchor is not None and near>=165.)
        # Do not interrupt a long bite just because its animation has not started.
        # Early release requires fresh, distant, non-approaching detections.
        if self.protect_rare or remote:
            limit=5.5 if remote else (4.45 if self.anchor is None else 3.65)
            count,spread=4,.88
        elif strong_away:
            limit,count,spread=2.55,3,.52
        elif age>=7.5 and near<=105.:
            limit,count,spread=7.5,4,.72
        else:
            limit=3.05 if self.anchor is not None else 3.45
            count,spread=3,.45
        if age>=limit and self.far_count>=count and now-self.away_since>=spread:
            if not self._clear_departure(frame,water,ref,near,now,elapsed,extra):
                return False
            if self.runtime is not None and self.runtime.stopped:return False
            self.reason='away'
            self.note('away_evidence',f'连续 {self.far_count} 帧目标偏离，'
                      f'最近 {near:.0f}px，判定半径 {radius:.0f}px，'
                      f'浮标{"已确认" if self.anchor is not None else "按落点估计"}，复核咬钩。')
            return True
        return False


# Fast pond cancellation only. No changes to the shipped coastal module.
from maapetit.agent import coastal_vision as _coast
from maapetit.agent.img_types import Frame
from maapetit.agent.protocols import RuntimeProtocol, ForegroundInputProtocol, CoastalVisionProtocol, FishingVisionProtocol
from collections.abc import Callable
from dataclasses import replace


def _dry_point(water, ret, side):
    """Rank dry landing pads by proximity and clearance, away from the avatar and toolbar."""
    if water is None or water.shape!=(720,1280) or cv2.countNonZero(water)<10000:
        return None
    if cv2.countNonZero(water[140:620,210:1070])<7000:
        return None
    # A mask guides movement only. Only a detected red landing ring proves invalid terrain.
    best=None
    for y in (546,584,615,504,464,412,355):
        for x in (640,585,695,538,742,492,788,440,840):
            if y<520 and abs(x-640)<96:
                continue
            stripe=water[y-36:y+37,x-36:x+37]
            if cv2.countNonZero(stripe)>stripe.size*.035 or cv2.countNonZero(water[y-16:y+17,x-16:x+17]):
                continue
            if math.hypot(x-ret.cx,y-ret.cy)<58.:
                continue
            # Avoid overshooting into the opposite pond when the dry path is narrow.
            cost=math.hypot(x-ret.cx,y-ret.cy)+.56*math.hypot(x-640,y-533)
            if side=='left' and x<580 or side=='right' and x>700:
                cost+=124.
            if y<430:cost+=80.
            if best is None or cost<best[0]:
                best=(cost,x,y)
    if best is not None:
        return best[1:]
    # Some continuous banks are too narrow for the 73 px grid, or sit
    # between two sample columns. Only a completely dry 53x53 core close
    # to the player may guide a pull. An actual red reticle is still required.
    # Stay below the avatar and outside the bottom toolbar.
    for y in (548,576,600,530):
        dry=np.max(water[y-26:y+27,390:890],axis=0)==0
        edges=np.flatnonzero(np.diff(np.pad(dry.astype(np.int8),1)))
        for left,right in edges.reshape(-1,2):
            if right-left<53:continue
            x=390+int(left+right-1)//2
            if abs(x-640)>118 or math.hypot(x-ret.cx,y-ret.cy)<58:continue
            if cv2.countNonZero(water[y-26:y+27,x-26:x+27]):continue
            cost=math.hypot(x-ret.cx,y-ret.cy)+.60*math.hypot(x-640,y-548)
            if best is None or cost<best[0]:
                best=cost,x,y
    return best[1:] if best else None


def _cancel_pond_cast(exit_state, *, pond_segment=None, **kw):
    runtime=kw['runtime']
    evidence=kw['evidence']
    ret=evidence.last_ret
    servo=kw['servo']
    detect=kw['detect_reticle']
    move=kw['move_fn']
    def stopped():
        return _coast._ReleaseStopped(frame=evidence.last_frame)
    def cancelled(red):
        return _coast._ReleaseCancelled(reason=exit_state.reason,on_red=red,target=exit_state.target)
    if runtime.stopped:return stopped()
    if (pond_segment is None or ret is None or not kw['verify_fish_before_release']
            or exit_state.abort_triggered or exit_state.reason not in ('out_of_range','timeout','on_target_miss')):
        return _coast._execute_cancel_pull(exit_state,**kw)
    if ret.state=='red':
        # Never move a stable invalid point back onto water just to cancel.
        runtime.sleep(.035)
        if runtime.stopped:return stopped()
        fr=runtime.capture()
        if fr is None or runtime.stopped:return stopped()
        ret=detect(fr,(ret.cx,ret.cy))
        evidence.last_frame=fr
        evidence.last_ret=ret
        if ret is not None and ret.state=='red':
            evidence.record_red(fr,ret)
            runtime.log("已确认落点在岸上，直接取消本次瞄准。",detail=True)
            return cancelled(True)
        if ret is None:return _coast._execute_cancel_pull(exit_state,**kw)
    if ret.state!='miss' or evidence.last_frame is None:
        return _coast._execute_cancel_pull(exit_state,**kw)
    seg=pond_segment(evidence.last_frame)
    if runtime.stopped:return stopped()
    pt=_dry_point(seg.water_mask,ret,kw['ocean_side']) if seg is not None and seg.water_px>=10000 else None
    if pt is None:
        return _coast._execute_cancel_pull(exit_state,**kw)
    tx,ty=pt
    runtime.log(f"取消瞄准：复核到岸面 ({tx},{ty})，回拉时逐帧确认红圈。",detail=True)
    # Each burst is below the native per-chunk limit. Total input is bounded
    # by the standard seven-step pull. Don't stack new deltas on unobserved motion.
    budget=7
    corrected=False
    stalled=0
    for cycle in range(5):
        if runtime.stopped:return stopped()
        if not budget or ret is None:break
        old=(ret.cx,ret.cy)
        dx=(tx-ret.cx)*servo.gain_x
        dy=(ty-ret.cy)*servo.gain_y
        if math.hypot(tx-ret.cx,ty-ret.cy)<28:
            # The mask did not predict a red ring. Re-evaluate once using the live image.
            next_seg=pond_segment(evidence.last_frame)
            pt=_dry_point(next_seg.water_mask,ret,kw['ocean_side']) if next_seg is not None else None
            if pt is None:
                # The old grid excludes points <58 px away. A real move may
                # have stopped just short of a narrow bank. Use at most one
                # correction inside the original 7-chunk budget, after verifying
                # both ends of the movement on this frame.
                wm=next_seg.water_mask if next_seg is not None and next_seg.water_px>=10000 else None
                x,y=int(ret.cx),int(ret.cy)
                if (not cycle or corrected or stalled or ret.state!='miss' or wm is None
                        or wm.shape!=(720,1280) or not (0<=x<1280 and 0<=y<720)
                        or not wm[y,x] or not 12<=math.hypot(tx-x,ty-y)<28
                        or cv2.countNonZero(wm[ty-26:ty+27,tx-26:tx+27])):
                    break
                corrected=True
            else:
                tx,ty=pt
            dx=(tx-ret.cx)*servo.gain_x
            dy=(ty-ret.cy)*servo.gain_y
        cap=min(3,budget)
        # Do not let a heavily foreshortened vertical axis slow horizontal
        # travel into the middle of a narrow bank.
        mx=max(-cap*460,min(cap*460,round(dx*.98)))
        my=max(-cap*260,min(cap*260,round(dy*.98)))
        chunks=_coast._split_reticle_move(mx,my,max_dx_chunk=460,max_dy_chunk=260)
        if not chunks or len(chunks)>budget:break
        for j,(cx,cy) in enumerate(chunks):
            if j:runtime.sleep(.010)
            if runtime.stopped:return stopped()
            if move(runtime.controller,cx,cy,humanize=False) is False:
                return cancelled(False)
            budget-=1
        for sample in range(2):
            runtime.sleep(0.044 if sample==0 else 0.028)
            if runtime.stopped:return stopped()
            fr=runtime.capture()
            if fr is None or runtime.stopped:return stopped()
            ret=detect(fr,None)
            evidence.last_frame=fr
            evidence.last_ret=ret
            if ret is not None and ret.state=='red':
                evidence.record_red(fr,ret)
                runtime.log(f"已回拉到岸面红圈（{7-budget} 步），取消本次瞄准。",detail=True)
                return cancelled(True)
            if ret is not None and math.hypot(ret.cx-old[0],ret.cy-old[1])>=6:
                break
        if ret is None:
            # Wait for a fresh frame without stacking movements. An unseen
            # point is not evidence of a safe cancellation.
            if not budget:break
            runtime.sleep(.05)
            if runtime.stopped:return stopped()
            fr=runtime.capture()
            if fr is None or runtime.stopped:return stopped()
            ret=detect(fr,None)
            evidence.last_frame=fr
            evidence.last_ret=ret
            if ret is not None and ret.state=='red':
                evidence.record_red(fr,ret)
                return cancelled(True)
            if ret is None:break
        stalled=stalled+1 if math.hypot(ret.cx-old[0],ret.cy-old[1])<6 else 0
        if stalled>=2:break
    runtime.log("未确认岸面红圈，检查鱼线是否确实入水。",detail=True)
    return cancelled(False)


# Based on the shipped 0.2.6-beta.6 verified aim loop with only local pond hooks.
from maapetit.agent.coastal_vision import (
    AimResult,
    COASTAL_FISH_MAX_Y,
    CastReticle,
    CoastalAdaptiveTracker,
    FishShadow,
    _AimEvidence,
    _AimPhase,
    _ApproachTarget,
    _AwaitingTarget,
    _CAST_AIM_STEP_SETTLE_S,
    _CAST_CHUNK_GAP_S,
    _CAST_DIRECT_DRIFT_PX,
    _CAST_DIRECT_MAX_SAMPLES,
    _CAST_DIRECT_MIN_DISTANCE,
    _CAST_DIRECT_NEAR_PX,
    _CAST_DIRECT_SAMPLE_GAP_S,
    _CAST_DIRECT_SETTLE_S,
    _CAST_RESPONSE_TIMEOUT_S,
    _CAST_TARGET_HIT_RADIUS,
    _CAST_TARGET_SNAP_RADIUS,
    _CastResponse,
    _DirectHitConfirmed,
    _ExitHitLocked,
    _ExitNeedCancelPull,
    _ExitStaminaExhausted,
    _ExitUserStopped,
    _LoopExit,
    _MicroProbing,
    _RecheckContinue,
    _ReleaseCancelled,
    _ReleaseCastNow,
    _ReleasePlan,
    _ReleaseStamina,
    _ReleaseStopped,
    _ReticleServo,
    _SteeringMove,
    _TrackedFish,
    _compute_steering_step,
    _confirm_direct_hit,
    _confirm_verified_hit,
    _phase_first_live_snap,
    _phase_target,
    _refresh_phase_from_scan,
    _settle_cancelled_release,
    _update_clamp_state,
    debug_hud,
    detect_fish_shadows,
    detect_runtime_reticle,
    normalize_fish_target_quality,
    segment_open_ocean,
)


try:
    from maapetit.agent.cast_aim_calibration import (
        CAST_AIM_GAIN_MAX as _OIZYS_GAIN_MAX,
        CAST_AIM_GAIN_MIN as _OIZYS_GAIN_MIN,
        CastAimGainStore as _CastAimGainStore,
    )
    from maapetit.agent.cast_aim_local_gain import CastAimLocalGainTable as _CastAimLocalGainTable
    _HAS_CAST_AIM_V2 = True
except ImportError:
    _OIZYS_GAIN_MAX = 40.0
    _OIZYS_GAIN_MIN = 0.5
    _CastAimGainStore = None
    _CastAimLocalGainTable = None
    _HAS_CAST_AIM_V2 = False

_OIZYS_CENTER_MIN_OFFSET = 44.0
_OIZYS_DIRECT_SETTLE_S = 0.054
_OIZYS_DIRECT_SETTLE_UNCAL_S = 0.064
_OIZYS_STEP_SETTLE_S = 0.034
_OIZYS_CHUNK_GAP_S = 0.004
_OIZYS_INSTANT_HIT_DIST = 48.0
_OIZYS_INSTANT_HIT_COV = 0.54
_OIZYS_INSTANT_DIRECT = True
_OIZYS_CANCEL_SETTLE_POLL_S = 0.034
_OIZYS_LOCAL_GAIN_MAX_DIST = 240.0


class _OizysCalibratedGainAdapter:
    """Persist validated Oizys global gains only into config/cast_aim_v2 (never legacy flick cache)."""

    def __init__(self, store) -> None:
        self.store = store
        self.key = (store.mode, *store.content_size)

    def save(self, gain: tuple[float, float], observed: tuple[bool, bool]) -> bool:
        return self.store.save(gain, observed=observed)


def _record_gain_safe(
    tracker: CoastalAdaptiveTracker,
    gx: float,
    gy: float,
    *,
    observed: tuple[bool, bool],
    max_gain: float = _OIZYS_GAIN_MAX,
) -> None:
    try:
        tracker.record_reticle_gain(gx, gy, observed=observed, max_gain=max_gain)
    except TypeError:
        tracker.record_reticle_gain(gx, gy, observed=observed)


def load_oizys_calibration(
    runtime: RuntimeProtocol,
    active_tracker: CoastalAdaptiveTracker,
    *,
    log_once_state: dict | None = None,
):
    """Load beta.8 `抛竿标定（鱼塘）` global + local gain caches with safe fallback on beta.6/beta.7."""
    state_bag = log_once_state if log_once_state is not None else {}
    viewport = getattr(runtime, "frame_viewport", None)
    content_size = getattr(viewport, "content_size", None)
    if (
        not _HAS_CAST_AIM_V2
        or _CastAimGainStore is None
        or _CastAimLocalGainTable is None
        or not isinstance(content_size, tuple)
        or len(content_size) != 2
        or content_size[0] <= 0
        or content_size[1] <= 0
    ):
        if not state_bag.get("logged_cal"):
            state_bag["logged_cal"] = True
            runtime.log("0.1.7Oizys：未检测到独立抛竿标定环境，启用自适应倍率寻鱼。", detail=True)
        return (None, None, False, False)

    store = _CastAimGainStore("pond", content_size)
    cache_adapter = _OizysCalibratedGainAdapter(store)
    state = store.load_state()
    if state is None or not state.complete:
        if active_tracker.reticle_gain is None:
            legacy_seed = store.load_legacy_seed()
            if legacy_seed is not None:
                _record_gain_safe(
                    active_tracker,
                    legacy_seed.x,
                    legacy_seed.y,
                    observed=(legacy_seed.observed_x, legacy_seed.observed_y),
                    max_gain=_OIZYS_GAIN_MAX,
                )
        if not state_bag.get("logged_cal"):
            state_bag["logged_cal"] = True
            runtime.log(
                "未检测到当前分辨率的「抛竿标定（鱼塘）」缓存，0.1.7Oizys 已回退至自学习倍率；"
                "建议先在实验性任务运行一次「抛竿标定（鱼塘）」以启用局部增益表。",
            )
        return (None, None, False, False)

    if getattr(active_tracker, "aim_cache_key", None) != cache_adapter.key:
        reset_fn = getattr(active_tracker, "reset_reticle_gain", None)
        if callable(reset_fn):
            reset_fn()
    if active_tracker.reticle_gain is None:
        seed = store.load_seed()
        if seed is not None:
            _record_gain_safe(
                active_tracker,
                seed.x,
                seed.y,
                observed=(seed.observed_x, seed.observed_y),
                max_gain=_OIZYS_GAIN_MAX,
            )

    local_query = None
    local_count = 0
    if state.needs_local:
        local_table = _CastAimLocalGainTable(
            "pond",
            store.content_size,
            path=store.path.with_name(f"local-{store.path.name}"),
        )
        if local_table.load():
            local_query = local_table.query
            local_count = len(local_table.points)

    if not state_bag.get("logged_cal"):
        state_bag["logged_cal"] = True
        g = active_tracker.reticle_gain or (state.x, state.y)
        local_note = f" + 局部增益表 ({local_count}点)" if local_query is not None else ""
        runtime.log(
            f"0.1.7Oizys 已加载「抛竿标定（鱼塘）」全局倍率 ({g[0]:.2f},{g[1]:.2f}){local_note}。",
            detail=False,
        )
    return (local_query, cache_adapter, True, local_query is not None)


@dataclass
class _OizysReticleHistory:
    prev_ret: CastReticle | None = None
    prev_move: tuple[int, int] | None = None

    def predict_hint(self, gain_x: float, gain_y: float) -> tuple[int, int] | None:
        ret = self.prev_ret
        if ret is None or ret.state not in ("hit", "miss"):
            return None
        move = self.prev_move
        if move is not None:
            return (
                int(round(ret.cx + move[0] / max(gain_x, 1.0))),
                int(round(ret.cy + move[1] / max(gain_y, 1.0))),
            )
        return (ret.cx, ret.cy)

    def motion_sample(self, curr_ret: CastReticle) -> tuple[int, int, int, int] | None:
        if self.prev_ret is None or self.prev_move is None:
            return None
        return (
            self.prev_move[0],
            self.prev_move[1],
            curr_ret.cx - self.prev_ret.cx,
            curr_ret.cy - self.prev_ret.cy,
        )

    def record(self, ret: CastReticle, move: tuple[int, int]) -> None:
        self.prev_ret = ret
        self.prev_move = move

    def clear(self) -> None:
        self.prev_ret = None
        self.prev_move = None


class _OizysReticleServo:
    """Calibrated dual-layer pond servo combining beta.8 `cast_aim_v2` global+local gains with Oizys speed."""

    def __init__(
        self,
        tracker: CoastalAdaptiveTracker,
        vertical_scale: float,
        *,
        flick: bool = False,
        local_gain=None,
        direct_fraction_cap: float = 0.82,
        max_gain: float = _OIZYS_GAIN_MAX,
        usage: Counter | None = None,
    ) -> None:
        self.flick = flick
        self._local_gain = local_gain
        self._used_local = False
        self._direct_fraction_cap = direct_fraction_cap
        self._max_gain = float(max_gain)
        self._usage = usage
        self._gain_candidate: dict[int, tuple[int, float]] = {}
        self._sample_consumed = False
        self._tracker = tracker
        self._vertical_scale = float(vertical_scale)
        self._history = _OizysReticleHistory()
        saved_gain = tracker.reticle_gain
        if saved_gain is not None:
            self.gain_x = float(saved_gain[0])
            self.gain_y = float(saved_gain[1]) / self._vertical_scale
            self.calibrated = True
        else:
            self.gain_x = 3.2
            self.gain_y = 3.2 / self._vertical_scale
            self.calibrated = False

    def predict_hint(self) -> tuple[int, int] | None:
        return self._history.predict_hint(self.gain_x, self.gain_y)

    def clear_history(self) -> None:
        self._history.clear()
        self._gain_candidate.clear()

    def calibrate(self, ret: CastReticle, *, direct: bool = False) -> None:
        if self._used_local:
            self._sample_consumed = True
            return
        motion_sample = self._history.motion_sample(ret)
        if motion_sample is None or self._sample_consumed:
            return
        self._sample_consumed = True
        sent_dx, sent_dy, drx, dry = motion_sample

        def learn(axis: int, sent: int, delta: int, gain: float) -> float | None:
            if abs(sent) < 40 or (self.flick and (abs(sent) < 60 or ret.state == "red")):
                return None
            if abs(delta) < (12 if self.flick else 6):
                self._gain_candidate.pop(axis, None)
                return None
            candidate = self._gain_candidate.pop(axis, None)
            observed = sent / delta
            if not _OIZYS_GAIN_MIN <= observed <= self._max_gain:
                return None
            expected = sent / gain
            tolerance = max(8.0, abs(expected) * _coast._CAST_DIRECT_MAX_TRAVEL_ERROR)
            if (direct or self.flick) and abs(delta - expected) > tolerance:
                if not self.flick or abs(delta) < 20:
                    return None
                if direct:
                    if 0.5 * gain <= observed <= 2.0 * gain:
                        self._gain_candidate[axis] = (sent, observed)
                    return None
                if candidate is not None:
                    first_sent, first_gain = candidate
                    same_direction = first_sent * sent > 0
                    if same_direction == (first_gain > gain) and abs(first_gain - observed) <= first_gain * 0.10:
                        self._tracker.clear_correction_gain(axis)
                        weight = 0.8 if first_gain > gain else 0.95
                        return gain + weight * (min(first_gain, observed) - gain)
                scale = self._vertical_scale if axis else 1.0
                normalized = observed * scale
                if abs(sent) >= 120 and _OIZYS_GAIN_MIN <= normalized <= self._max_gain:
                    confirmed = self._tracker.confirm_correction_gain(axis, normalized)
                    if confirmed is not None:
                        weight = 0.25 if self._tracker.axis_calibrated(axis) else 0.8
                        return gain + weight * (confirmed / scale - gain)
                return None
            if self.flick and direct and abs(sent) < 120:
                return None
            if not direct:
                self._tracker.clear_correction_gain(axis)
            weight = 0.20 if self.flick and direct else 0.45
            return (1.0 - weight) * gain + weight * observed

        gx = learn(0, sent_dx, drx, self.gain_x)
        gy = learn(1, sent_dy, dry, self.gain_y)
        if gx is not None or gy is not None:
            self.gain_x = gx if gx is not None else self.gain_x
            self.gain_y = gy if gy is not None else self.gain_y
            self.calibrated = True
            _record_gain_safe(
                self._tracker,
                self.gain_x,
                self.gain_y * self._vertical_scale,
                observed=(gx is not None, gy is not None),
                max_gain=self._max_gain,
            )

    def response(self, ret: CastReticle) -> tuple[float, float, float] | None:
        sample = self._history.motion_sample(ret)
        if sample is None or self._sample_consumed:
            return None
        dx, dy, rx, ry = sample
        ex, ey = dx / self.gain_x, dy / self.gain_y
        travel = math.hypot(ex, ey)
        if travel < 10.0:
            return None
        progress = (rx * ex + ry * ey) / travel
        return travel, math.hypot(rx, ry), progress

    def awaiting_response(self, ret: CastReticle, *, near: bool = False) -> bool:
        sample = self.response(ret)
        if sample is None:
            return False
        travel, _, progress = sample
        threshold = min(4.0, travel * 0.25) if near else min(8.0, travel * 0.35)
        return progress < threshold

    def response_detail(self, ret: CastReticle, count: int) -> str:
        sample = self.response(ret)
        prev = self._history.prev_ret
        if sample is None or prev is None:
            return ""
        travel, actual, progress = sample
        return (
            f"落点 ({prev.cx},{prev.cy}) → ({ret.cx},{ret.cy})，预计 {travel:.1f}px，"
            f"实际 {actual:.1f}px，沿输入方向 {progress:.1f}px，采样 {count} 次，"
            f"疑似移动受限={'是' if self.is_clamped(ret) else '否'}"
        )

    def crossed_target(self, ret: CastReticle, target: _TrackedFish) -> bool:
        prev = self._history.prev_ret
        if prev is None:
            return False
        return any(
            (before - aim) * (after - aim) < 0 and abs(after - aim) > _CAST_DIRECT_DRIFT_PX
            for before, after, aim in ((prev.cx, ret.cx, target.x), (prev.cy, ret.cy, target.y))
        )

    def is_clamped(self, ret: CastReticle) -> bool:
        motion_sample = self._history.motion_sample(ret)
        if motion_sample is None:
            return False
        sent_dx, sent_dy, drx, dry = motion_sample
        expected = math.hypot(sent_dx / max(self.gain_x, 0.1), sent_dy / max(self.gain_y, 0.1))
        actual = math.hypot(drx, dry)
        return expected >= 6.0 and actual < expected * 0.5

    def has_motion_sample(self, ret: CastReticle) -> bool:
        return self._history.motion_sample(ret) is not None

    def send_single(
        self,
        controller: object,
        ret: CastReticle,
        dx: int,
        dy: int,
        *,
        move_fn: Callable[..., object],
    ) -> None:
        self._sample_consumed = False
        self._history.record(ret, (dx, dy))
        move_fn(controller, dx, dy, humanize=False)

    def send_split(
        self,
        controller: object,
        ret: CastReticle,
        dx: int,
        dy: int,
        *,
        move_fn: Callable[..., object],
        between_chunks: Callable[[], None] | None = None,
    ) -> None:
        self._history.clear()
        self._sample_consumed = False
        chunks = _coast._split_reticle_move(dx, dy, max_dx_chunk=460 if between_chunks else None)
        for index, (step_dx, step_dy) in enumerate(chunks):
            if index and between_chunks is not None:
                between_chunks()
            if move_fn(controller, step_dx, step_dy, humanize=False) is False:
                self._gain_candidate.clear()
                return
        self._history.record(ret, (dx, dy))

    def approach_move(
        self,
        ret: CastReticle,
        aim_x: float,
        aim_y: float,
        dist: float,
        *,
        direct: bool = False,
        center: bool = False,
    ) -> tuple[int, int]:
        ex = aim_x - ret.cx
        ey = aim_y - ret.cy
        if direct and dist > _CAST_DIRECT_MIN_DISTANCE:
            self._used_local = False
            dx, dy = ex * self.gain_x, ey * self.gain_y
            fraction = self._tracker.direct_fraction(ex, ey)
            fraction = min(fraction, self._direct_fraction_cap)
            if getattr(self._tracker, "flick_overran", False):
                fraction = min(fraction, 0.85)
            budget = (4, 7, 10)[self._tracker.direct_confidence(ex, ey)]
            limit = max(abs(dx) / (budget * 460), abs(dy) / (budget * 260))
            if limit > 1.0:
                fraction = min(fraction, 1.0 / limit)
            return round(dx * fraction), round(dy * fraction)

        local = (
            self._local_gain(ret.cx, ret.cy)
            if self._local_gain is not None and dist <= _OIZYS_LOCAL_GAIN_MAX_DIST
            else None
        )
        self._used_local = local is not None
        if local is not None and self._usage is not None:
            self._usage["local_gain_hit"] += 1
        gain_x = local[0] if local is not None else self.gain_x
        gain_y = (local[1] / self._vertical_scale) if local is not None else self.gain_y

        if dist > 150.0:
            scale_boost = 0.92 if ret.state == "red" else 0.88
            max_dx = 460 if ret.state == "red" else 360
            max_dy = 250 if ret.state == "red" else 220
        elif dist > 75.0:
            scale_boost = 0.80 if local is not None else 0.74
            max_dx = 270
            max_dy = 190
        else:
            scale_boost = 0.88 if center else (0.68 if local is not None else 0.60)
            max_dx = 165
            max_dy = 130
        if not self.calibrated and local is None:
            scale_boost = min(scale_boost, 0.78)
            max_dx = min(max_dx, 360)
        dx = int(max(-max_dx, min(max_dx, round(ex * gain_x * scale_boost))))
        dy = int(max(-max_dy, min(max_dy, round(ey * gain_y * scale_boost))))
        if dx == 0 and abs(ex) >= 4.5:
            dx = 22 if ex > 0 else -22
        if dy == 0 and abs(ey) >= 4.5:
            dy = 22 if ey > 0 else -22
        return (dx, dy)

    def probe_move(self, ret: CastReticle, phase: _MicroProbing) -> tuple[int, int]:
        self._used_local = False
        off_x, off_y = _coast._MICRO_SWEEP_OFFSETS[phase.step - 1]
        probe_x = phase.anchor[0] + off_x * phase.scale
        probe_y = phase.anchor[1] + off_y * phase.scale
        dx = int(max(-320, min(320, round((probe_x - ret.cx) * self.gain_x))))
        dy = int(max(-220, min(220, round((probe_y - ret.cy) * self.gain_y))))
        return (dx, dy)

    def try_nudge_with_rollback(
        self,
        runtime: RuntimeProtocol,
        ret: CastReticle,
        dx: int,
        dy: int,
        *,
        detect_reticle: Callable[[Frame, tuple[int, int] | None], CastReticle | None],
        move_fn: Callable[..., object],
        accept_post: Callable[[CastReticle], bool] = _coast._accept_any_reticle,
        accept_back: Callable[[CastReticle], bool] = _coast._accept_any_reticle,
    ):
        self._used_local = False
        self.send_single(runtime.controller, ret, dx, dy, move_fn=move_fn)
        runtime.sleep(0.058)
        post = runtime.capture()
        post_hint = (
            int(round(ret.cx + dx / max(self.gain_x, 1.0))),
            int(round(ret.cy + dy / max(self.gain_y, 1.0))),
        )
        post_ret = detect_reticle(post, post_hint)
        if post_ret is not None and post_ret.state == "hit" and accept_post(post_ret):
            return _coast._NudgeHit(ret=post_ret, frame=post, rolled_back=False)

        move_fn(runtime.controller, -dx, -dy, humanize=False)
        runtime.sleep(0.058)
        back = runtime.capture()
        back_ret = detect_reticle(back, (ret.cx, ret.cy))
        if back_ret is not None and back_ret.state == "hit" and accept_back(back_ret):
            return _coast._NudgeHit(ret=back_ret, frame=back, rolled_back=True)
        self.clear_history()
        return _coast._NudgeSlipped(last_frame=back)


def _pond_confirm_verified_hit(
    *,
    frame: Frame,
    ret: CastReticle,
    phase: _AimPhase,
    now_t: float,
    aim_deadline: float,
    center_nudges_done: int,
    quality_policy: str,
    runtime: RuntimeProtocol,
    servo: _OizysReticleServo,
    evidence: _AimEvidence,
    detect_reticle: Callable[[Frame, tuple[int, int] | None], CastReticle | None],
    scan_fish: Callable[[Frame, tuple[float, float] | None, bool], list[FishShadow]],
    abort_check: Callable[[Frame, CastReticle | None], str | None] | None,
    move_fn: Callable[..., object],
    monotonic_fn: Callable[[], float],
    active_tracker: CoastalAdaptiveTracker | None = None,
    was_settling: bool = False,
):
    """High-throughput pond hit verification with calibrated local-gain center nudge."""
    cur_target = _phase_target(phase)
    require_gold = (cur_target is not None and cur_target.is_gold) or quality_policy == "gold_only"
    if require_gold:
        return _confirm_verified_hit(
            ret=ret, phase=phase, now_t=now_t, aim_deadline=aim_deadline,
            center_nudges_done=center_nudges_done, quality_policy=quality_policy,
            runtime=runtime, servo=servo, evidence=evidence, detect_reticle=detect_reticle,
            scan_fish=scan_fish, abort_check=abort_check, move_fn=move_fn, monotonic_fn=monotonic_fn,
        )
    if abort_check is not None:
        abort_reason = abort_check(frame, ret)
        if abort_reason:
            return _ExitNeedCancelPull(reason=str(abort_reason), abort_triggered=True, target=cur_target)
    if runtime.stopped:
        return _ExitUserStopped(frame=frame)

    if (
        _OIZYS_INSTANT_DIRECT
        and not was_settling
        and cur_target is not None
        and (now_t - cur_target.last_seen_at) <= 0.35
        and math.hypot(ret.cx - cur_target.x, ret.cy - cur_target.y) <= _OIZYS_INSTANT_HIT_DIST
        and float(getattr(ret, "coverage", 0.0) or 0.0) >= _OIZYS_INSTANT_HIT_COV
    ):
        if isinstance(active_tracker, PondTracker):
            active_tracker.usage["fast_lock"] += 1
        evidence.record_hit(frame, ret)
        runtime.log("Oizys 极速锁定：实线居中命中目标鱼影，立即松手抛竿。", detail=True)
        return _ExitHitLocked(ret=ret, aim_frame=frame, target=cur_target)

    recheck_fish = scan_fish(frame, None, _phase_first_live_snap(phase))
    if runtime.stopped:
        return _ExitUserStopped(frame=frame)
    anchor = (ret.cx, ret.cy)
    nearby = _coast.match_fish_shadow(recheck_fish, anchor, max_distance=_coast._COASTAL_CAST_VERIFY_RADIUS)
    if nearby is not None:
        edge_x, edge_y = nearby.cx - ret.cx, nearby.cy - ret.cy
        edge_dist = math.hypot(edge_x, edge_y)
        if (
            center_nudges_done == 0
            and edge_dist >= _OIZYS_CENTER_MIN_OFFSET
            and monotonic_fn() + _coast._COASTAL_CAST_CENTER_RECHECK_HEADROOM_S < aim_deadline
        ):
            step = min(_coast._COASTAL_CAST_CENTER_STEP_FRACTION, _coast._COASTAL_CAST_CENTER_MAX_STEP / edge_dist)
            local = servo._local_gain(ret.cx, ret.cy) if servo._local_gain is not None else None
            gx = local[0] if local is not None else servo.gain_x
            gy = (local[1] / servo._vertical_scale) if local is not None else servo.gain_y
            servo._used_local = local is not None
            dx = round(edge_x * step * gx)
            dy = round(edge_y * step * gy)
            next_phase = _ApproachTarget(target=_TrackedFish.from_live(nearby, monotonic_fn()))
            servo.send_single(runtime.controller, ret, dx, dy, move_fn=move_fn)
            runtime.log(f"抛竿前收心：鱼影偏离落点中心 {edge_dist:.0f}px，微调一次后重新确认。", detail=True)
            return _RecheckContinue(
                phase=next_phase, ret=ret, now_t=now_t, sleep_s=_OIZYS_STEP_SETTLE_S, center_nudge_used=True,
            )
        if isinstance(active_tracker, PondTracker):
            active_tracker.usage["fast_lock"] += 1
        evidence.record_hit(frame, ret)
        runtime.log("抛竿前复核：实线附近仍有目标鱼影，松手抛竿。", detail=True)
        return _ExitHitLocked(ret=ret, aim_frame=frame, target=_TrackedFish.from_live(nearby, now_t))

    return _confirm_verified_hit(
        ret=ret, phase=phase, now_t=now_t, aim_deadline=aim_deadline,
        center_nudges_done=center_nudges_done, quality_policy=quality_policy,
        runtime=runtime, servo=servo, evidence=evidence, detect_reticle=detect_reticle,
        scan_fish=scan_fish, abort_check=abort_check, move_fn=move_fn, monotonic_fn=monotonic_fn,
    )


def _pond_settle_cancelled_release(
    plan: _ReleaseCancelled,
    *,
    runtime: RuntimeProtocol,
    adapter: ForegroundInputProtocol,
    fishing_vision: FishingVisionProtocol,
    evidence: _AimEvidence,
    monotonic_fn: Callable[[], float],
) -> AimResult:
    from maapetit.agent.fishing_vision import (
        is_idle_hud,
        retract_cast_and_wait,
        retract_if_line_still_active,
    )
    settle_wait = 0.48 if plan.on_red else 0.96
    settle_deadline = monotonic_fn() + settle_wait
    chk = evidence.last_frame
    while monotonic_fn() < settle_deadline and not runtime.stopped:
        runtime.sleep(_OIZYS_CANCEL_SETTLE_POLL_S)
        chk = runtime.capture()
        if is_idle_hud(fishing_vision, chk):
            break
    if runtime.stopped:
        return AimResult("stopped", chk, evidence.drop_xy)
    if not plan.on_red:
        if fishing_vision.rod_action_ready:
            chk = retract_if_line_still_active(runtime, adapter, fishing_vision, chk)
        elif (
            evidence.last_ret is not None
            and evidence.last_ret.state in ("hit", "miss")
            and fishing_vision.tool_tab_ready
            and not is_idle_hud(fishing_vision, chk)
        ):
            retract_cast_and_wait(runtime, adapter, fishing_vision, timeout_s=2.6, retries=2)
            chk = runtime.capture()
    return evidence.build_result("cancelled", chk, cancel_reason=plan.reason, target=plan.target)


def pond_aim_and_cast_reticle(
    runtime: RuntimeProtocol,
    adapter: ForegroundInputProtocol,
    coastal: CoastalVisionProtocol,
    fishing_vision: FishingVisionProtocol,
    *,
    mode: str = "strict",
    initial_target: FishShadow | None = None,
    ocean_side: str | None = None,
    fallback_hold_s: float = 0.35,
    timeout_s: float = 4.5,
    target_quality: str = "all",
    fish_detector: Callable[[Frame], list[FishShadow]] | None = None,
    cancel_direction: str | None = None,
    tracker: CoastalAdaptiveTracker | None = None,
    abort_check: Callable[[Frame, CastReticle | None], str | None] | None = None,
    verify_fish_before_release: bool = False,
    predictive_lead: bool = True,
    direct_first_move: bool = False,
    unhide_upward_on_miss: bool = False,
    pond_segment=None,
    local_gain=None,
    calibrated_v2: bool = False,
    has_local_table: bool = False,
) -> AimResult:
    """Oizys calibrated closed-loop cast aim combining `抛竿标定（鱼塘）` with Hypnos fast-lock."""
    from maapetit.agent.fishing_vision import CENTER_TOAST_ROI, NO_STAMINA_KEYWORDS, set_left_hold
    from maapetit.agent.navigation.controller import relative_camera
    from maapetit.agent.task_control import task_time

    if mode != "strict":
        raise ValueError(f"Unsupported fishing aim mode: {mode}")
    track_coastal_target = initial_target is not None and (
        ocean_side in ("left", "right") or direct_first_move
    )
    trace_approach = direct_first_move and track_coastal_target
    direct_pending = trace_approach
    settling = False
    response = _CastResponse(deadline=0.0, near=False)
    retry_used = False
    retrying = False
    retry_pixels: Frame | None = None
    settle_count = 0
    previous_sample: CastReticle | None = None
    previous_pixels: Frame | None = None
    quality_policy = normalize_fish_target_quality(target_quality)
    adapter.release()
    adapter.check()

    init_now = task_time.monotonic()
    active_tracker = tracker if tracker is not None else CoastalAdaptiveTracker()
    trial_active = trace_approach and bool(getattr(active_tracker, "has_active_trial", False))
    evidence = _AimEvidence(last_frame=runtime.capture())
    direct_cap = 0.84 if has_local_table else (0.82 if calibrated_v2 else 0.80)
    servo = _OizysReticleServo(
        active_tracker,
        runtime.capture_vertical_scale,
        flick=trace_approach,
        local_gain=local_gain,
        direct_fraction_cap=direct_cap,
        max_gain=_OIZYS_GAIN_MAX,
        usage=getattr(active_tracker, "usage", None),
    )
    if trace_approach and not active_tracker.allow_flick():
        direct_pending = False
        runtime.log("连续两次首段过冲，本次改用分段瞄准。", detail=True)
    phase: _AimPhase = (
        _ApproachTarget(target=_TrackedFish.from_initial(initial_target, init_now))
        if initial_target is not None
        else _AwaitingTarget()
    )
    cached_ocean: Frame | None = None
    missing_ret_streak = 0
    center_nudges_done = 0
    review = ProbeReview() if (trace_approach and pond_segment is not None and
        quality_policy != "gold_only" and isinstance(active_tracker, PondTracker)) else None
    review_fish = getattr(getattr(fish_detector, "__self__", None), "rescue_shadow", None)

    def _detect_reticle(img: Frame, hint: tuple[int, int] | None = None) -> CastReticle | None:
        return detect_runtime_reticle(coastal, runtime, img, hint_xy=hint)

    def _scan_fish(
        img: Frame,
        exclude_xy: tuple[float, float] | None,
        first_live_snap: bool,
    ) -> list[FishShadow]:
        nonlocal cached_ocean
        if fish_detector is not None:
            fishes = fish_detector(img)
            if exclude_xy is not None and not first_live_snap:
                return [f for f in fishes if abs(f.cx - exclude_xy[0]) > 72.0 or abs(f.cy - exclude_xy[1]) > 50.0]
            return fishes
        if cached_ocean is None:
            cached_ocean = segment_open_ocean(img, tracker=active_tracker)
        return detect_fish_shadows(
            img,
            ocean_mask=cached_ocean,
            tracker=active_tracker,
            max_y=COASTAL_FISH_MAX_Y if track_coastal_target or verify_fish_before_release else 575,
            exclude_xy=None if track_coastal_target and first_live_snap else exclude_xy,
        )

    def _trial_motion(*, direct: bool, probing: bool, retry: bool) -> None:
        if trial_active and callable(getattr(active_tracker, "aim_trial_motion", None)):
            active_tracker.aim_trial_motion(direct=direct, probing=probing, retry=retry)

    def _trial_reject(reason: str) -> None:
        if trial_active and callable(getattr(active_tracker, "aim_trial_reject", None)):
            active_tracker.aim_trial_reject(reason)

    plan: _ReleasePlan
    set_left_hold(adapter, True, allow_background=False)
    try:
        hold = max(0.18, min(0.25, fallback_hold_s))
        usage = getattr(active_tracker, "usage", {})
        ready_for_early = calibrated_v2 or usage.get("dem_hit", 0) >= 1 or servo.calibrated
        fast_open = (
            review is not None
            and verify_fish_before_release
            and initial_target is not None
            and not initial_target.is_gold
            and getattr(active_tracker, "failures", 0) == 0
            and ready_for_early
            and not _upper_center(initial_target)
            and 130.0 <= initial_target.dist_to_player <= 485.0
            and 265 <= initial_target.cy <= 565
        )
        if fast_open and isinstance(usage, Counter) and usage["early_deferred"] >= 10 and usage["early_deferred"] > usage["early_ready"] * 3:
            fast_open = (usage["dem_hit"] % 3 == 0)
        early = max(0.0, hold - (0.165 if calibrated_v2 else 0.172)) if fast_open else 0.0
        runtime.sleep(hold - early)
        aim_started_at = task_time.monotonic()
        aim_deadline = aim_started_at + timeout_s
        loop_exit: _LoopExit | None = None

        while task_time.monotonic() < aim_deadline and not runtime.stopped:
            adapter.check()
            frame = runtime.capture()
            now_t = task_time.monotonic()
            evidence.last_frame = frame
            evidence.last_aim_frame = frame

            hint = None if missing_ret_streak > 0 or retry_pixels is not None else servo.predict_hint()
            if pond_segment is not None and retry_pixels is None and missing_ret_streak in (1, 3, 5):
                hint = evidence.drop_xy or servo.predict_hint()
                if hint is None:
                    checkpoint = _phase_target(phase)
                    if checkpoint is not None:
                        hint = (round(checkpoint.x), round(checkpoint.y))
            ret = _detect_reticle(frame, hint)
            if early:
                saved, early = early, 0.0
                if ret is None or ret.state == "red":
                    if isinstance(usage, Counter):
                        usage["early_deferred"] += 1
                    rem = max(0.016, saved - max(0.0, task_time.monotonic() - now_t))
                    runtime.sleep(min(rem, 0.042 if saved > 0.05 else rem))
                    aim_deadline += saved
                    continue
                if isinstance(usage, Counter):
                    usage["early_ready"] += 1
            evidence.last_ret = ret
            if review is not None and (ret is None or ret.state != "miss"):
                review.reset()
            if abort_check is not None:
                abort_reason = abort_check(frame, ret)
                if abort_reason:
                    loop_exit = _ExitNeedCancelPull(
                        reason=str(abort_reason),
                        abort_triggered=True,
                        target=_phase_target(phase),
                    )
                    break
            if ret is None:
                missing_ret_streak += 1
                max_missing = 7 if unhide_upward_on_miss else 6
                if debug_hud.is_active():
                    debug_hud.update_fishing(
                        phase="aiming",
                        phase_label="闭环瞄准中",
                        detail=f"未识别到抛竿指示器 ({missing_ret_streak}/{max_missing})",
                        timer_label="瞄准超时",
                        elapsed_s=max(0.0, now_t - aim_started_at),
                        timeout_s=timeout_s,
                        fish_shadow={"state": "aiming", "reticle_state": "missing"},
                    )
                if missing_ret_streak == 2:
                    if runtime.find_text(NO_STAMINA_KEYWORDS, roi=CENTER_TOAST_ROI, frame=frame, ignore_case=True) is not None:
                        loop_exit = _ExitStaminaExhausted(frame=frame)
                        break
                if (pond_segment is not None and unhide_upward_on_miss and settling
                    and missing_ret_streak == 4 and task_time.monotonic() >= response.deadline
                    and not runtime.stopped):
                    runtime.log("首段抛竿落点暂失，清除旧位移，重新定位鱼影。", detail=True)
                    servo.clear_history()
                    trace_approach = direct_first_move and track_coastal_target
                    settling = False
                    previous_pixels = previous_sample = None
                    response = _CastResponse(deadline=0.0, near=False)
                if unhide_upward_on_miss and not settling and missing_ret_streak in (2, 3, 4):
                    if missing_ret_streak == 2:
                        runtime.log("未识别到抛竿落点，尝试朝池塘水域方向微推落点显露。", detail=True)
                    dx_unhide = -220 if ocean_side == "left" else 220 if ocean_side == "right" else 0
                    dy_unhide = -160 if dx_unhide else -210
                    if dx_unhide == 0:
                        if missing_ret_streak == 3:
                            dx_unhide = -140
                        elif missing_ret_streak == 4:
                            dx_unhide = 140
                    relative_camera(runtime.controller, dx_unhide, dy_unhide, humanize=False)
                    runtime.sleep(0.075)
                    continue
                if missing_ret_streak >= max_missing:
                    runtime.log("按住抛竿后未识别到抛竿落点指示器，取消本次瞄准。", detail=True)
                    loop_exit = _ExitNeedCancelPull(
                        reason="no_reticle",
                        abort_triggered=False,
                        target=_phase_target(phase),
                    )
                    break
                runtime.sleep(0.068)
                continue

            missing_ret_streak = 0
            cur_target = _phase_target(phase)
            if debug_hud.is_active():
                debug_hud.update_fishing(
                    phase="aiming",
                    phase_label="闭环瞄准中",
                    detail=f"落点 {ret.state} ({ret.cx},{ret.cy}) cov={getattr(ret, 'coverage', 0.0):.2f} tr={getattr(ret, 'transitions', 0)}",
                    timer_label="瞄准超时",
                    elapsed_s=max(0.0, now_t - aim_started_at),
                    timeout_s=timeout_s,
                    fish_shadow={
                        "state": "locked" if ret.state == "hit" else "aiming",
                        "x": int(round(cur_target.x)) if cur_target is not None else None,
                        "y": int(round(cur_target.y)) if cur_target is not None else None,
                        "reticle_state": str(ret.state),
                        "reticle_xy": [int(ret.cx), int(ret.cy)],
                    },
                    force=ret.state == "hit",
                )

            evidence.observe_reticle(frame, ret)

            retry_now = False
            if trace_approach and ret.state != "hit" and servo.awaiting_response(ret, near=response.near):
                response.observe(frame)
                stalled = (pond_segment is not None and not settling and response.frame_updated
                           and response.samples >= 4 and servo.is_clamped(ret)
                           and not (cur_target is not None and cur_target.is_gold))
                if now_t < response.deadline - (0.105 if stalled else 0.0):
                    delay = _CAST_DIRECT_SAMPLE_GAP_S
                    if pond_segment is not None and response.frame_updated:
                        delay = max(0.016, delay - max(0.0, task_time.monotonic() - now_t))
                    runtime.sleep(delay)
                    continue
                detail = servo.response_detail(ret, response.samples)
                if settling or retry_used or ret.state != "miss":
                    reason = "out_of_range" if response.frame_updated and servo.is_clamped(ret) else "timeout"
                    runtime.log(f"落点未响应移动，取消本次瞄准（{reason}）：{detail}。", detail=True)
                    loop_exit = _ExitNeedCancelPull(reason=reason, abort_triggered=False, target=cur_target)
                    break
                if retry_pixels is None:
                    runtime.log(f"纠偏响应不足，复测落点：{detail}。", detail=True)
                    retry_pixels = frame[::16, ::16].copy()
                    runtime.sleep(_CAST_AIM_STEP_SETTLE_S)
                    continue
                if np.array_equal(retry_pixels, frame[::16, ::16]):
                    runtime.log(f"纠偏复测画面未更新，取消本次瞄准：{detail}。", detail=True)
                    loop_exit = _ExitNeedCancelPull(reason="timeout", abort_triggered=False, target=cur_target)
                    break
                retry_used = retry_now = True
                servo.clear_history()
                if isinstance(phase, _MicroProbing):
                    phase = _ApproachTarget(target=phase.target)
                runtime.log(f"纠偏复测仍未响应，重新定位后限幅重试：{detail}。", detail=True)
            retry_pixels = None

            if settling and cur_target is not None:
                gap = math.hypot(ret.cx - cur_target.x, ret.cy - cur_target.y)
                settle_count += 1
                previous = previous_sample
                drift = math.hypot(ret.cx - previous.cx, ret.cy - previous.cy) if previous else 0.0
                pixels = frame[::16, ::16]
                duplicate = previous_pixels is not None and drift == 0 and np.array_equal(previous_pixels, pixels)
                if ret.state == "hit" and previous is not None and drift > 14.0 and settle_count < _CAST_DIRECT_MAX_SAMPLES:
                    previous_sample = ret
                    runtime.sleep(0.030)
                    continue
                moving = drift > _CAST_DIRECT_DRIFT_PX
                if trial_active and previous is not None:
                    prior_gap = math.hypot(previous.cx - cur_target.x, previous.cy - cur_target.y)
                    if gap - prior_gap >= 24.0:
                        _trial_reject("首段明显回弹")
                observe = ret.state != "hit" and (previous is None or moving or duplicate)
                status = "重复画面" if duplicate else "继续观察" if observe else "结束观察"
                runtime.log(
                    f"首段复测：落点 {ret.state} ({ret.cx},{ret.cy})，距目标 {gap:.0f}px，"
                    f"帧间位移 {drift:.0f}px，{status}。", detail=True,
                )
                if observe:
                    if settle_count >= _CAST_DIRECT_MAX_SAMPLES:
                        runtime.log("首段落点持续移动或画面未更新，取消本次抛竿。", detail=True)
                        loop_exit = _ExitNeedCancelPull(reason="timeout", abort_triggered=False, target=cur_target)
                        break
                    previous_sample = ret
                    previous_pixels = pixels.copy()
                    near_or_moving = gap <= _CAST_DIRECT_NEAR_PX or moving
                    dwell = _CAST_AIM_STEP_SETTLE_S if near_or_moving else _CAST_DIRECT_SAMPLE_GAP_S
                    if pond_segment is not None and not duplicate and not cur_target.is_gold:
                        dwell = max(0.016, dwell - max(0.0, task_time.monotonic() - now_t))
                    runtime.sleep(dwell)
                    continue
                if moving or duplicate:
                    servo.clear_history()
                active_tracker.record_flick_result(
                    overshot=ret.state != "hit" and servo.crossed_target(ret, cur_target),
                )

            before_gain = (servo.gain_x, servo.gain_y)
            if retrying:
                runtime.log(f"纠偏重试收到反馈：{servo.response_detail(ret, response.samples + 1)}。", detail=True)
                servo.clear_history()
                retrying = False
            else:
                servo.calibrate(ret, direct=settling)
            if trace_approach and not settling and before_gain != (servo.gain_x, servo.gain_y):
                runtime.log(
                    f"纠偏校准：倍率 ({before_gain[0]:.2f},{before_gain[1]:.2f}) → "
                    f"({servo.gain_x:.2f},{servo.gain_y:.2f})。", detail=True,
                )
            if settling:
                runtime.log(
                    f"首段校准：落点 ({ret.cx},{ret.cy})，更新后倍率 ({servo.gain_x:.2f},{servo.gain_y:.2f})。",
                    detail=True,
                )
            was_settling = settling
            settling = False

            hit_allowed = True
            if (
                cur_target is not None
                and (quality_policy == "gold_only" or cur_target.is_gold)
                and math.hypot(ret.cx - cur_target.x, ret.cy - cur_target.y)
                > (_CAST_TARGET_SNAP_RADIUS if cur_target.first_live_snap else _CAST_TARGET_HIT_RADIUS)
            ):
                hit_allowed = False

            if ret.state == "hit":
                direct_pending = False
            rechecked = False
            if ret.state == "hit" and hit_allowed and verify_fish_before_release:
                rechecked = True
                recheck_res = _pond_confirm_verified_hit(
                    frame=frame,
                    ret=ret,
                    phase=phase,
                    now_t=now_t,
                    aim_deadline=aim_deadline,
                    center_nudges_done=center_nudges_done,
                    quality_policy=quality_policy,
                    runtime=runtime,
                    servo=servo,
                    evidence=evidence,
                    detect_reticle=_detect_reticle,
                    scan_fish=_scan_fish,
                    abort_check=abort_check,
                    move_fn=relative_camera,
                    monotonic_fn=task_time.monotonic,
                    active_tracker=active_tracker,
                    was_settling=was_settling,
                )
                if not isinstance(recheck_res, _RecheckContinue):
                    loop_exit = recheck_res
                    break
                phase = recheck_res.phase
                now_t = recheck_res.now_t
                if recheck_res.center_nudge_used:
                    center_nudges_done += 1
                    _trial_motion(direct=False, probing=False, retry=False)
                    if trace_approach:
                        response = _CastResponse(task_time.monotonic() + _CAST_RESPONSE_TIMEOUT_S, near=True)
                if recheck_res.sleep_s is not None:
                    runtime.sleep(recheck_res.sleep_s)
                    continue
                if recheck_res.ret is None:
                    continue
                ret = recheck_res.ret

            elif ret.state == "hit" and hit_allowed:
                direct_res = _confirm_direct_hit(
                    frame=frame,
                    ret=ret,
                    cur_target=cur_target,
                    now_t=now_t,
                    track_coastal_target=track_coastal_target,
                    center_nudges_done=center_nudges_done,
                    runtime=runtime,
                    servo=servo,
                    evidence=evidence,
                    detect_reticle=_detect_reticle,
                    move_fn=relative_camera,
                )
                if direct_res.center_nudge_used:
                    center_nudges_done += 1
                if isinstance(direct_res, _DirectHitConfirmed):
                    loop_exit = direct_res.exit_state
                    break
                continue

            if not rechecked:
                ret_exclude = (float(ret.cx), float(ret.cy)) if ret.state in ("hit", "miss") else None
                all_fishes = _scan_fish(frame, ret_exclude, _phase_first_live_snap(phase))
                phase = _refresh_phase_from_scan(
                    phase,
                    ret,
                    all_fishes,
                    now_t,
                    track_coastal_target=track_coastal_target,
                    quality_policy=quality_policy,
                    runtime=runtime,
                )

            clamp_outcome = _update_clamp_state(phase, ret, servo, runtime=runtime)
            if isinstance(clamp_outcome, _ExitNeedCancelPull):
                loop_exit = clamp_outcome
                break
            phase = clamp_outcome

            step_outcome = _compute_steering_step(
                phase,
                ret,
                servo,
                predictive_lead=predictive_lead,
                evidence=evidence,
                runtime=runtime,
                direct_first_move=direct_pending,
            )
            direct_pending = False
            if not isinstance(step_outcome, _SteeringMove):
                loop_exit = step_outcome
                break
            phase = step_outcome.phase
            move_delta = step_outcome.move
            if move_delta is None:
                continue

            near_correction = False
            if trace_approach and isinstance(phase, (_ApproachTarget, _MicroProbing)):
                target = phase.target
                near_correction = not step_outcome.direct and math.hypot(
                    target.x - ret.cx, target.y - ret.cy,
                ) <= _CAST_DIRECT_MIN_DISTANCE
                if retry_now:
                    if isinstance(phase, _MicroProbing):
                        move_delta = servo.approach_move(
                            ret, target.x, target.y, math.hypot(target.x - ret.cx, target.y - ret.cy), center=True,
                        )
                        phase = replace(phase, step=0)
                    move_delta = (round(move_delta[0] * 0.5), round(move_delta[1] * 0.5))
                    if move_delta == (0, 0):
                        loop_exit = _ExitNeedCancelPull(reason="timeout", abort_triggered=False, target=target)
                        break
                    retrying = True
                if review is not None:
                    if (isinstance(phase, _MicroProbing) and 1 <= phase.step <= 4
                            and not retry_now and not rechecked and review_fish is not None
                            and aim_deadline - task_time.monotonic() > 0.22):
                        decision = review.observe(phase.step, ret, target, now_t, _fingerprint(frame))
                        if decision == "observe":
                            phase = replace(phase, step=phase.step - 1)
                            active_tracker.usage["probe_review"] += 1
                            runtime.sleep(0.048)
                            continue
                        if decision == "verify":
                            proof = pond_segment(frame)
                            if runtime.stopped:
                                loop_exit = _ExitUserStopped(frame=frame)
                                break
                            lost = review.lost_target(frame, target, proof, review_fish)
                            if runtime.stopped:
                                loop_exit = _ExitUserStopped(frame=frame)
                                break
                            if lost:
                                active_tracker.usage["probe_end"] += 1
                                runtime.log("微扫复核：落点仍为虚线，原位置未检出鱼影，结束本次试探。", detail=True)
                                loop_exit = _ExitNeedCancelPull(reason="on_target_miss", abort_triggered=False, target=target)
                                break
                    else:
                        review.reset()
                if step_outcome.direct:
                    reason = "标定直达" if calibrated_v2 else "首段直达"
                elif isinstance(phase, _MicroProbing):
                    reason = "微扫" if phase.step else "收心纠偏"
                elif servo._used_local:
                    reason = "局部增益"
                else:
                    reason = "闭环纠偏"
                runtime.log(
                    f"瞄准[{reason}] 落点 {ret.state} ({ret.cx},{ret.cy})，鱼影 ({target.x:.0f},{target.y:.0f})，"
                    f"距离 {math.hypot(target.x - ret.cx, target.y - ret.cy):.0f}px，"
                    f"输入 {move_delta}，倍率 ({servo.gain_x:.2f},{servo.gain_y:.2f})。", detail=True,
                )
            _trial_motion(
                direct=step_outcome.direct,
                retry=retry_now,
                probing=isinstance(phase, _MicroProbing) and phase.step > 0,
            )
            servo.send_split(
                runtime.controller, ret, move_delta[0], move_delta[1], move_fn=relative_camera,
                between_chunks=(lambda: runtime.sleep(_OIZYS_CHUNK_GAP_S)) if step_outcome.direct else None,
            )
            if trace_approach:
                response = _CastResponse(task_time.monotonic() + _CAST_RESPONSE_TIMEOUT_S, near=near_correction)
            settling = step_outcome.direct
            direct_sleep = _OIZYS_DIRECT_SETTLE_S if calibrated_v2 else _OIZYS_DIRECT_SETTLE_UNCAL_S
            runtime.sleep(direct_sleep if settling else _OIZYS_STEP_SETTLE_S)

        if loop_exit is None:
            if runtime.stopped:
                loop_exit = _ExitUserStopped(frame=evidence.last_frame)
            else:
                best = evidence.best_ring_diag
                runtime.log(
                    f"闭环瞄准超时未触发实线命中（最佳 cov={best[0]:.2f}, tr={best[1]}, ib={best[2]}），取消本次抛竿。",
                    detail=True,
                )
                loop_exit = _ExitNeedCancelPull(
                    reason="timeout",
                    abort_triggered=False,
                    target=_phase_target(phase),
                )

        if isinstance(loop_exit, _ExitStaminaExhausted):
            plan = _ReleaseStamina(frame=loop_exit.frame)
        elif isinstance(loop_exit, _ExitUserStopped):
            plan = _ReleaseStopped(frame=loop_exit.frame)
        elif runtime.stopped:
            plan = _ReleaseStopped(frame=evidence.last_frame)
        elif isinstance(loop_exit, _ExitHitLocked):
            plan = _ReleaseCastNow(kind="hit_cast", frame=loop_exit.aim_frame, target=loop_exit.target)
        else:
            _trial_reject("取消抛竿")
            plan = _cancel_pond_cast(
                loop_exit, pond_segment=pond_segment,
                runtime=runtime,
                servo=servo,
                evidence=evidence,
                detect_reticle=_detect_reticle,
                move_fn=relative_camera,
                ocean_side=ocean_side,
                cancel_direction=cancel_direction,
                verify_fish_before_release=verify_fish_before_release,
                quality_policy=quality_policy,
                track_coastal_target=track_coastal_target,
            )
    finally:
        set_left_hold(adapter, False, allow_background=False)

    if isinstance(plan, _ReleaseStamina):
        return AimResult("stamina", plan.frame, None)
    if isinstance(plan, _ReleaseStopped) or runtime.stopped:
        return AimResult("stopped", evidence.last_frame, evidence.drop_xy)
    if isinstance(plan, _ReleaseCancelled):
        return _pond_settle_cancelled_release(
            plan,
            runtime=runtime,
            adapter=adapter,
            fishing_vision=fishing_vision,
            evidence=evidence,
            monotonic_fn=task_time.monotonic,
        )

    return evidence.build_result(
        plan.kind,
        plan.frame,
        cancel_reason=None,
        target=plan.target,
        clear_target_source=plan.clear_target_source,
    )
