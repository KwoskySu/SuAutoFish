# Local MaaPetit 0.2.6-beta.8 add-on, 2026-12-17. Modified for SuAutoFish 0.1.7Oizys, AGPL-3.0-only.
"""White-line 2D Pure Pursuit inland-lake auto-fishing state machine for 《星布谷地》(Petit Planet).

Combines two high-cohesion subsystems without requiring inland water segmentation:
1. `plan_white_line_contour_2d` (`maapetit.agent.navigation.line_contour`): continuous
   Pure Pursuit along a 耕种土路 + 绿茵场 white line in top-down view — holds `W`
   continuously, smoothly glides diagonally across shoreline staircases and bends,
   automatically engages `Shift` sprint on verified straight stretches (braking ahead
   of corners, fish sightings, and dead ends), and performs a smooth closed-loop 180°
   turnaround at open route ends.
2. `detect_inland_fish_shadows` + `aim_and_cast_reticle(mode="strict")` + `finish_cast_and_reel`:
   continuously scans the top-down frame for fish shadows / gold-rimmed fish while
   patrolling, slows from sprint to walk when approaching distant fish, stops cleanly
   when a fish enters comfortable cast reach, chains nearby school catches before
   resuming patrol, and enforces a mandatory forward cooldown after cancelled aims.
"""
from __future__ import annotations

# Inserted only into the add-on's fishing action. The shared resolver stays unchanged.
import json as _ledger_json
import re as _uid_re
import weakref as _uid_ref
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
import math
from pathlib import Path
from typing import Any, Literal, assert_never
import time as wall_time

import cv2
import numpy as np
import numpy.typing as npt
from maa.custom_action import CustomAction

from maapetit.agent import debug_hud, pond_oizys_boost as _boost
from maapetit.agent.claim_assist import (
    CollectionAssistVision,
    HudFootprintsClaimState,
    is_scheduled_footprints_claim_due,
    maybe_claim_hud_footprints,
    warn_if_invalid_scheduled_footprints_time,
)
from maapetit.agent.client_config import parse_custom_param
from maapetit.agent.coastal_ai import get_fish_detector
from maapetit.agent.coastal_samples import CoastalSampleCollector, submit_aim_samples
from maapetit.agent.coastal_vision import (
    COAST_RED_LINE_ROI,
    AimResult,
    CoastalAdaptiveTracker,
    CoastalVision,
    FishShadow,
    detect_runtime_reticle,
    match_fish_shadow,
    normalize_fish_target_quality,
    reacquire_nearby_fish,
    resolve_coastal_cast_strategy,
)
from maapetit.agent.pond_oizys_boost import pond_aim_and_cast_reticle as aim_and_cast_reticle
from maapetit.agent.daily.exploration import DialogueDetector
from maapetit.agent.daily.runtime import Runtime as _PondNativeRuntime
from maapetit.agent.message_log import write_message as _pond_write_message
from maapetit.agent import fishing_shared as _shared
from maapetit.agent.fishing_shared import (
    CastCaught,
    CastDurationReached,
    CastEscaped,
    CastMiss,
    CastNetworkFailed,
    CastNetworkRecovered,
    CastReelOutcome,
    CastReelPolicy,
    CastStamina,
    CastStopped,
    FallbackEatBlocked,
    FallbackEatStopped,
    FallbackEatUnconfirmed,
    FishingModeConfig,
    StaminaExhausted,
    check_network_guard,
    ensure_stamina,
    try_fallback_eat,
)
from maapetit.agent import fishing_stats as _pond_stats
from maapetit.agent.fishing_stats import FishingSessionTracker
from maapetit.agent.pond_plugin_stats import PluginStatsRecorder
from maapetit.agent.fishing_stop import (
    FishingStopController,
    format_stop_reason_tag,
    parse_fishing_stop_policy,
)
from maapetit.agent.fishing_vision import (
    CENTER_TOAST_ROI,
    MULTIPLAYER_VITALITY_EXHAUSTED_KEYWORDS,
    FishingVision,
    detect_incoming_call_popup,
    dismiss_fishing_blocking_popup,
    ensure_fishing_rod_equipped,
    finish_catch_dialogue,
    format_harvest_summary,
    has_fishing_blocking_popup_cue,
    inspect_catch_toast_rarity,
    is_cast_line_active,
    is_idle_hud,
    is_map_overlay_frame,
    make_idle_hud_ready_fn,
    make_pre_eat_ready_fn,
    radiant_screenshot_dir,
    recognize_catch_info,
    recover_unknown_fishing_overlay,
    retract_cast_and_wait,
    retract_if_line_still_active,
    run_reel_loop,
)
from maapetit.agent.food_vision import FoodVision, dismiss_overeat_confirm, perform_safe_eat
from maapetit.agent.game_keys import Binding
from maapetit.agent.game_view import DisplayProfile
from maapetit.agent.img_types import Frame
from maapetit.agent.inland_ai import InlandSegmenterAI, InlandSegResult, get_inland_segmenter
from maapetit.agent.pond_oizys_vision import (
    INLAND_AI_CONF_FISH,
    INLAND_AI_ESCAPE_CONF_FISH,
    SKIP_ZONE_OUT_OF_RANGE_TTL_S,
    SKIP_ZONE_TTL_S,
    SkipZone,
    detect_inland_bobber,
    detect_inland_fish_shadows,
    filter_castable_inland_fishes,
    infer_cancel_hint,
    inland_cancel_cooldown_s,
    is_fish_separated_by_land_barrier,
    is_ready_to_cast_inland,
    shift_skip_zones,
)
from maapetit.agent.navigation.beacon_nav import SPRINT_GLOW_ROI, VK_LSHIFT, _is_sprinting
from maapetit.agent.navigation.controller import ForegroundInput, relative_camera
from maapetit.agent.navigation.line_contour import (
    LineContour2DPlan,
    plan_white_line_contour_2d,
    should_white_line_sprint,
    smooth_white_line_turnaround,
    white_line_steer_step,
)
from maapetit.agent.navigation.line_route import (
    ensure_walk_mode,
    light_zh,
    pitch_to_top_down,
    release_binding,
)
from maapetit.agent.navigation.models import NavigationError
from maapetit.agent.network_recovery import (
    NetworkFatal,
    NetworkOk,
    NetworkReconnectGuard,
    NetworkRecovered,
    NetworkStopped,
)
from maapetit.agent.registration import agent_action
from maapetit.agent.task_control import active_clock, task_time
from maapetit.agent.tree_chopping_line import (
    GAME_DEFAULT_SUNRISE_H,
    GAME_DEFAULT_SUNSET_H,
    LineLight,
    LineRouteView,
    game_hour_now,
    line_light,
    observe_line_route,
    parse_sun_hours,
    set_line_light,
)

class Runtime(_PondNativeRuntime):
    """Keep the standard panel and JSONL channels; this display-only node must not throttle fishing."""

    def log(self, text: str, *, detail: bool = False, after_stop: bool = False) -> None:
        stopped = self.stopped
        display = None if detail or (stopped and not after_stop) else text
        saved = _pond_write_message(text, display)
        if stopped:
            if display:
                print(display, flush=True)
            return
        if not display and saved:
            return
        start = wall_time.perf_counter()
        node = "MaaPetit_Daily_Message"
        # This is a per-invocation override on a DirectHit log action. All gameplay
        # nodes, including input, screen checks and release verification, are unchanged.
        self.context.run_task(node, {node: {
            "pre_delay": 0,
            "post_delay": 0,
            "focus": {"Node.Action.Starting": display if saved else text},
        }})
        self.panel_calls = getattr(self, "panel_calls", 0) + 1
        self.panel_seconds = getattr(self, "panel_seconds", 0.0) + wall_time.perf_counter() - start


def _pond_digits(hits, roi):
    """Only a complete, isolated 9-digit number at the watermark's actual position."""
    left, top, rw, rh = roi
    candidate = None
    for hit in hits:
        score = float(hit.score)
        raw = hit.text.strip()
        if not math.isfinite(score):
            return None
        if score < _pond_stats.UID_OCR_MIN_SCORE or not _uid_re.search(r"[0-9]{3}", raw):
            continue
        match = _uid_re.fullmatch(r"(?:(?:[IiLl1]?[Dd])\s*[:：]\s*)?([0-9]{9})", raw)
        if not match or candidate or not .97 <= score <= 1.:
            return None
        x, y, w, h = map(float, hit.box)
        # Coordinates relative to Maa's own aspect-scaled lower-right 240 x 40 ROI.
        if not (.23*rw <= w <= .52*rw and .16*rh <= h <= .67*rh
                and left+.29*rw <= x and left+.74*rw <= x+w <= left+rw
                and top <= y and y+h <= top+rh+1 and y+.5*h >= top+.51*rh):
            return None
        candidate = "CN:" + match.group(1)
    return candidate


def _pond_established_book(root, key):
    """Read only an exact, populated fishing book. Never infer identity by recency."""
    try:
        path = _pond_stats.stats_path(root, key)
        if path.is_symlink() or not path.is_file():
            return False
        doc = _ledger_json.loads(path.read_text(encoding="utf-8-sig"))
        if not (doc.get("schema_version") == _pond_stats.SCHEMA_VERSION
                and doc.get("scope") == "fishing_stats" and doc.get("account_key") == key
                and doc.get("totals", {}).get("total_catches", 0) > 0):
            return False
        # A lone, previously misread OCR value is insufficient proof of identity.
        sessions = (s for d in doc["days"].values() for s in d.get("sessions", [])
                    if isinstance(s, dict) and s.get("session_id"))
        return next(sessions, None) is not None and next(sessions, None) is not None
    except (OSError, UnicodeError, ValueError, AttributeError, KeyError, TypeError):
        return False


class _PondUidProbe:
    """Observe the exact native OCR call, without a second inference or a saved frame."""
    def __init__(self, runtime):
        self.runtime = runtime
        self.candidate = self.frame_ref = None

    def capture(self):
        return self.runtime.capture()

    def ocr(self, *, roi, frame):
        hits = tuple(self.runtime.ocr(roi=roi, frame=frame))
        try:
            self.frame_ref = _uid_ref.ref(frame)
            self.candidate = _pond_digits(hits, roi)
        except (TypeError, ValueError, AttributeError, OverflowError):
            self.candidate = None
        # beta.7 can bind a bare number to any known file on one read. Preserve the
        # stricter pond rule: let the native resolver see labelled text only.
        # The already captured, independently scored candidate is checked twice below.
        if hasattr(_pond_stats, "list_known_account_uids"):
            try:
                accepted=sorted((hit for hit in hits if math.isfinite(float(hit.score))
                                 and float(hit.score)>=_pond_stats.UID_OCR_MIN_SCORE),
                                key=lambda hit:hit.box[0])
                if not _uid_re.search(r"(?<![A-Za-z])[UuJjVv][IiLl1][Dd][:：;.\-]?[0-9]{6,15}", "".join("".join(hit.text.split()) for hit in accepted)):
                    return ()
                return tuple(accepted)
            except (TypeError, ValueError, AttributeError, OverflowError, IndexError):
                return ()
        return hits


class _PondSessionTracker(FishingSessionTracker):
    """Limited repair for missing UID labels before the first write in this task."""
    _pending_uid = None
    _warned_book = False
    _plugin_stats = None
    _plugin_snapshot_fn = None

    def _sync_plugin_stats(self, *, force: bool = False, status: str = "running", stop_reason: str = "") -> None:
        recorder = getattr(self, "_plugin_stats", None)
        if recorder is None:
            return
        extra = self._plugin_snapshot_fn() if callable(self._plugin_snapshot_fn) else {}
        try:
            recorder.update(
                status=status,
                duration_secs=self._elapsed_secs(),
                casts=self.casts,
                catches=self.catches,
                gold_catches=self.gold_catches,
                aim_cancels=extra.get("aim_cancels", 0),
                escaped=extra.get("escaped", self.escaped),
                misses=extra.get("misses", self.timeouts),
                backend=extra.get("backend"),
                calibration=extra.get("calibration"),
                timings=extra.get("timings"),
                stop_reason=stop_reason,
                force=force,
            )
        except Exception:
            pass

    def begin_patrol(self, runtime):
        """A real, successfully initialized patrol gets one native session before cast 1."""
        self._sync_plugin_stats(force=True, status="running")
        if (self._finished or self._flushed_once or runtime.stopped or self.account_key == "default"
                or self.casts or self.catches or self.meta.get("cast_strategy") != "pond_flick_plus"):
            return False
        # This is a genuine zero-cast state. Keep native flush protection for
        # failed startups, unidentified users and every other MaaPetit mode.
        start = _pond_stats.try_upsert_fishing_session(
            session_id=self.session_id, mode=self.mode, started_at=self.started_at,
            day_key=self.day_key, status="running", duration_secs=self._elapsed_secs(),
            record_harvest=self.record_harvest, meta=self.meta,
            root=self.root, account_key=self.account_key,
        )
        if start:
            self._flushed_once = True
            self._last_flush_mono = wall_time.monotonic()
            runtime.log("SuAutoFish 0.1.7Oizys · 鱼塘巡逻已写入 Maa 统计。", detail=True)
        else:
            runtime.log("鱼塘场次暂未写入统计，首次结算时会重试。", detail=True)
        return start

    def sync(self, **kwargs):
        super().sync(**kwargs)
        # The native file format retains at most 24 metadata pairs. Use
        # a zero-only detail first, otherwise omit the redundant bite split.
        if len(self.meta)>24 and self.meta.get("su_auto_fish"):
            for key in ("pond_dim_hooks","pond_remote_float","pond_idle","pond_late_hook",
                        "pond_restored","pond_entry_miss"):
                if self.meta.get(key) == 0:
                    self.meta.pop(key)
                    break
            if len(self.meta)>24:
                self.meta.pop("pond_until_bite_s",None)
        self._sync_plugin_stats(force=False, status="running")

    def record_catch(self, *args, **kwargs):
        super().record_catch(*args, **kwargs)
        self._sync_plugin_stats(force=True, status="running")

    def bind_account_key(self, account_key):
        # Binding itself must never initiate a legacy migration, even before a cast.
        key = _pond_stats.normalize_account_key(account_key)
        if self._flushed_once or self.account_key != "default" or key == "default":
            return False
        self.account_key = key
        return True

    def try_detect_account(self, runtime, frame=None):
        if self.account_key != "default" or self._flushed_once or runtime.stopped:
            return self.account_key
        earlier, self._pending_uid = self._pending_uid, None
        probe = _PondUidProbe(runtime)
        now = task_time.monotonic()
        super().try_detect_account(probe, frame=frame)
        if self.account_key != "default":
            runtime.log("鱼塘账本：已通过 UID 标识确认当前账号。", detail=True)
        elif not runtime.stopped and probe.candidate and probe.frame_ref:
            key = probe.candidate
            if (earlier and earlier[0] == key and .06 <= now-earlier[1] <= 5.
                    and (earlier[2]() is None or earlier[2]() is not probe.frame_ref())
                    and _pond_established_book(self.root, key)):
                if self.bind_account_key(key):
                    runtime.log("鱼塘账本：两帧号码一致，已匹配现有账号。")
            else:
                self._pending_uid = (key, now, probe.frame_ref)
        return self.account_key


def _pond_confirm_account(tracker, runtime, frame=None, *, before_write=False):
    tracker.try_detect_account(runtime, frame=frame)
    if not isinstance(tracker, _PondSessionTracker) or tracker._flushed_once:
        return
    if tracker._pending_uid and not runtime.stopped:
        # Usually the two startup captures already agree. At most one extra
        # independent sample per decision if only one good read was available.
        runtime.sleep(.08)
        if not runtime.stopped:
            tracker.try_detect_account(runtime)
    if (before_write and tracker.account_key == "default" and not tracker._warned_book
            and not runtime.stopped):
        tracker._warned_book = True
        runtime.log("鱼塘账本：未能确认账号，本局写入默认账本，主账本无法同步本局实时日志。")


PATROL_TICK_S: float = 0.12
STEP_UNIT_S: float = 0.24
FISH_CONFIRM_SETTLE_S: float = 0.12
FISH_CONFIRM_MATCH_PX: float = 95.0
ESCAPE_CHECK_AFTER_S: float = 2.6
ESCAPE_EMPTY_CHECK_AFTER_S: float = 11.5
ESCAPE_STALE_CHECK_AFTER_S: float = 7.5
ESCAPE_CHECK_INTERVAL_S: float = 0.35
ESCAPE_CHECK_RADIUS_PX: float = 105.0
ESCAPE_STALE_RADIUS_PX: float = 75.0
ESCAPE_APPROACHING_MAX_RADIUS_PX: float = 165.0
ESCAPE_APPROACHING_MIN_STEP_PX: float = 12.0
ESCAPE_MISS_STREAK: int = 3
ESCAPE_EMPTY_MISS_STREAK: int = 5
ESCAPE_MIN_WATER_PX_FOR_EMPTY: int = 10000
RECAST_SEARCH_RADIUS_PX: float = 300.0
MAX_CHAINED_SCHOOL_CATCHES: int = 16
MAX_MISSING_LINE_TICKS: int = 12
MAX_TURNAROUND_STREAK: int = 2
DEAD_END_CONFIRM_TICKS: int = 3
SHORE_APPROACH_MAX_PULSES: int = 6
SHORE_APPROACH_FIRST_PULSE_S: float = 0.36
SHORE_APPROACH_PULSE_S: float = 0.24
SHORE_APPROACH_SETTLE_S: float = 0.030
SHORE_AIRWALL_STALL_PX: float = 9.0
SHORE_AIRWALL_CONFIRM_STREAK: int = 2
SHORE_ALREADY_AT_EDGE_PX: float = 90.0
SHORE_APPROACH_MAX_DISPLACEMENT_PX: float = 220.0
SHORE_APPROACH_MAX_LINE_DIST_PX: float = 290.0
SHORE_APPROACH_CLOSE_FISH_PX: float = 155.0
SHORE_RETURN_FIRST_PULSE_S: float = 0.34
SHORE_RETURN_PULSE_S: float = 0.22
SHORE_RETURN_DONE_LINE_DIST_PX: float = 55.0
_OPPOSITE_MOVE_KEY: dict[str, str] = {
    "left": "right",
    "right": "left",
    "forward": "backward",
    "backward": "forward",
}
_LSHIFT_BINDING = Binding("key", VK_LSHIFT)

_INLAND_MODE_CONFIG = FishingModeConfig(
    mode_label="鱼塘自动钓鱼",
    pitch_steps=7,
    pitch_dy=200,
    pitch_settle_s=0.10,
)

_INLAND_CAST_REEL_POLICY = CastReelPolicy(
    unconfirmed_cast_log_fmt="第 {cast_idx} 次抛竿未确认入水，继续沿白线巡逻。",
    escaped_retract_log_fmt="第 {cast_idx} 竿落点附近鱼影已游走，提前收竿重寻。",
    incomplete_reel_log_fmt="第 {cast_idx} 竿收线未完成（{reel_outcome}），继续沿白线巡逻。",
    red_line_bounds=COAST_RED_LINE_ROI,
)


def _safe_is_sprinting(frame: Frame) -> bool:
    if frame.ndim != 3 or frame.size == 0:
        return False
    rx, ry, rw, rh = SPRINT_GLOW_ROI
    if frame.shape[0] < ry + rh or frame.shape[1] < rx + rw:
        return False
    return bool(_is_sprinting(frame))


@dataclass(frozen=True)
class InlandLakeFishingResult:
    succeeded: bool
    catches: int
    casts: int
    eats: int
    grid_steps: int
    stop_reason: str


@dataclass
class _SessionCounters:
    casts: int = 0
    catches: int = 0
    eats: int = 0
    gold_catches: int = 0
    new_catches: int = 0
    aim_cancels: int = 0
    cancel_reasons: Counter[str] = field(default_factory=Counter)
    range_retry: Any | None = None
    recovery: _boost.RecoveryProbe | None = None
    # Session-only geometric evidence. Never retain a frame or projected fish position.
    bank_memory: dict[tuple[str,...],tuple[float,float,int]] = field(default_factory=dict)
    hud_recheck_false_stops: int = 0
    escaped: int = 0
    misses: int = 0
    stop_reason: str = ""
    telemetry_stop_reason: str = ""
    post_eat_grace_until: float = 0.0
    timings: _boost.Measures | None = None


@dataclass
class _PatrolPopupState:
    """Per-session popup and HUD-occlusion guard state aligned with coastal patrol."""

    consecutive_skip_ticks: int = 0
    dialogue_recovery_failures: int = 0
    last_incoming_call_check_at: float = -999.0
    next_social_popup_check_at: float = -999.0
    last_vitality_check_at: float = -999.0
    blurred_rod_occluded_streak: int = 0
    next_blurred_recovery_at: float = -999.0
    hidden_hud_miss_streak: int = 0
    hidden_hud_diag_logged: bool = False
    retract_attempts: int = 0


@dataclass(frozen=True)
class _FishAttemptOutcome:
    status: Literal["caught", "cancelled", "retry_route", "miss", "unsettled", "stop", "stopped", "network_recovered", "network_failed"]
    cancel_reason: str | None = None


@dataclass(frozen=True)
class _ShoreApproachResult:
    target: FishShadow | None
    frame: Frame
    keys: tuple[str, ...]
    moved_pulses: int
    cum_dx: float
    cum_dy: float
    hit_airwall: bool
    settled_seg: InlandSegResult | None = None
    verified_wall: bool = False
    quick_wall: bool = False


def _observe_ground_shift(prev_frame: Frame, cur_frame: Frame) -> tuple[float, float, float]:
    """Measure signed world shift `(dx, dy)` in 1280×720 px via phase correlation (excluding HUD & player)."""
    if prev_frame.ndim < 2 or cur_frame.ndim < 2 or prev_frame.shape[:2] != cur_frame.shape[:2]:
        return (0.0, 0.0, 0.0)
    h, w = prev_frame.shape[:2]
    y0, y1 = int(round(h * 120.0 / 720.0)), int(round(h * 600.0 / 720.0))
    x0, x1 = int(round(w * 200.0 / 1280.0)), int(round(w * 1080.0 / 1280.0))
    if y1 <= y0 + 20 or x1 <= x0 + 20:
        return (0.0, 0.0, 0.0)

    def _prep(img: Frame) -> npt.NDArray[np.float32]:
        crop = img[y0:y1, x0:x1]
        gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY) if crop.ndim == 3 else crop
        small = cv2.resize(gray, (440, 240), interpolation=cv2.INTER_AREA).astype(np.float32)
        # Mask out the center player body so running-in-place leg/hair animation doesn't read as motion.
        med = float(np.median(small))
        small[92:182, 182:258] = med
        return small

    p1 = _prep(prev_frame)
    p2 = _prep(cur_frame)
    win = cv2.createHanningWindow((440, 240), cv2.CV_32F)
    (sx, sy), response = cv2.phaseCorrelate(p1, p2, window=win)
    if not (math.isfinite(sx) and math.isfinite(sy)) or response < 0.05:
        return (0.0, 0.0, 0.0)
    scale_x = float(x1 - x0) / 440.0 * (1280.0 / max(1, w))
    scale_y = float(y1 - y0) / 240.0 * (720.0 / max(1, h))
    return (float(sx) * scale_x, float(sy) * scale_y, float(response))


def _measure_ground_shift_px(prev_frame: Frame, cur_frame: Frame) -> tuple[float,float]:
    return _observe_ground_shift(prev_frame,cur_frame)[:2]


def _stationary_pair(before,after):
    """A frozen image or an unreliable phase match never proves contact with a bank."""
    if after is None or before.shape!=after.shape or before.ndim!=3:
        return None
    dx,dy,confidence=_observe_ground_shift(before,after)
    if not math.isfinite(confidence) or confidence<.21 or math.hypot(dx,dy)>5.5:
        return None
    # Check the moving scene outside the static bars. A recycled capture is undecidable.
    if _boost._fingerprint(before)==_boost._fingerprint(after):
        return None
    return dx,dy


def _eligible_wall(fish,water,shore,keys):
    if (fish.is_gold or keys not in (("left",),("right",)) or shore is None
            or not 42.<=shore<=178. or abs(fish.cx-640.)<123.
            or not 256.<=fish.cy<=664. or fish.dist_to_player>480.
            or water is None or water.shape!=(720,1280)
            or is_fish_separated_by_land_barrier(fish,water)):
        return False
    x,y=int(round(fish.cx)),int(round(fish.cy))
    return 7<=x<1273 and bool(water[y,x]) and cv2.countNonZero(water[y-6:y+7,x-6:x+7])>=150


def _recent_wall(memory,keys,shore,now):
    previous=memory.get(keys)
    if previous is None:return 0
    at,old,streak=previous
    if not 0<=now-at<=58 or abs(shore-old)>21.:
        return 0
    return streak


def _fresh_delay(budget,started,minimum):
    """An inference done after capture is part of the wait for the next frame."""
    return max(minimum,budget-min(budget,max(0.,task_time.monotonic()-started)))


def _hold_keys_pulse(adapter: ForegroundInput, keys: tuple[str, ...], duration_s: float) -> None:
    """Simultaneously hold 1–2 logical movement bindings for `duration_s`, always releasing cleanly."""
    if not keys or duration_s <= 0.0:
        return
    adapter.check()
    bindings = [adapter.bindings.get(k) for k in keys]
    held: list[Binding] = []
    try:
        for b in bindings:
            adapter._down(b)
            held.append(b)
        adapter.wait(duration_s, restore=False)
    finally:
        for b in reversed(held):
            release_binding(adapter, b)


def _choose_shore_approach_keys(
    target: FishShadow,
    water_mask: Frame | None = None,
) -> tuple[str, ...]:
    """Choose logical W/A/S/D key(s) pointing from player `(640, 450)` toward the nearest water edge of `target`."""
    aim_x, aim_y = float(target.cx), float(target.cy)
    if water_mask is not None and water_mask.ndim >= 2 and water_mask.size > 0:
        h, w = water_mask.shape[:2]
        for i in range(1, 25):
            t = i / 25.0
            rx = 640.0 + (aim_x - 640.0) * t
            ry = 450.0 + (aim_y - 450.0) * t
            ix = max(0, min(w - 1, int(round(rx * w / 1280.0))))
            iy = max(0, min(h - 1, int(round(ry * h / 720.0))))
            if water_mask[iy, ix] > 0:
                aim_x, aim_y = rx, ry
                break

    dx = aim_x - 640.0
    dy = aim_y - 450.0
    keys: list[str] = []
    if dx < -65.0:
        keys.append("left")
    elif dx > 65.0:
        keys.append("right")
    if dy < -125.0:
        # When stepping sideways already reaches the adjacent bank, avoid stepping forward
        # prematurely so lower/beside fish do not scroll off the bottom of the frame.
        if (not keys) or (dy < -165.0 and abs(dy) > abs(dx) * 0.75):
            keys.append("forward")
    elif dy > 105.0:
        keys.append("backward")
    if not keys:
        if abs(dx) >= abs(dy):
            keys.append("left" if dx < 0.0 else "right")
        else:
            keys.append("forward" if dy <= 0.0 else "backward")
    return tuple(keys)


def _measure_shore_distance_px(
    target_xy: tuple[float, float],
    water_mask: Frame | None,
    *,
    player_xy: tuple[float, float] = (640.0, 450.0),
) -> float | None:
    """Measure 1280×720 pixel distance from `player_xy` to the first water pixel along the ray to `target_xy`."""
    if water_mask is None or water_mask.ndim < 2 or water_mask.size == 0:
        return None
    h, w = water_mask.shape[:2]
    px, py = float(player_xy[0]), float(player_xy[1])
    tx, ty = float(target_xy[0]), float(target_xy[1])
    total = math.hypot(tx - px, ty - py)
    if total < 1.0:
        return 0.0
    for i in range(1, 33):
        t = i / 32.0
        rx = px + (tx - px) * t
        ry = py + (ty - py) * t
        ix = max(0, min(w - 1, int(round(rx * w / 1280.0))))
        iy = max(0, min(h - 1, int(round(ry * h / 720.0))))
        if water_mask[iy, ix] > 0:
            return total * t
    return None


def _approach_shore_airwall(
    runtime: Runtime,
    adapter: ForegroundInput,
    target: FishShadow,
    frame: Frame,
    *,
    detect_fish: FishDetectorFn,
    plan_line_fn: PlanLineFn,
    target_quality: str,
    skip_zones: list[SkipZone],
    water_mask: Frame | None = None,
    segment_frame: Callable[[Frame], InlandSegResult | None] | None = None,
    fast: bool = False,
    bank_memory: dict | None = None,
    timings=None, bank_plan=None,
) -> _ShoreApproachResult:
    """Walk toward the fish/water until bumped against the shoreline air-wall, then reacquire the fish."""
    init_shore_dist = _measure_shore_distance_px((target.cx, target.cy), water_mask)
    if init_shore_dist is not None:
        if init_shore_dist <= (_boost.edge_threshold(target) if fast else SHORE_ALREADY_AT_EDGE_PX):
            return _ShoreApproachResult(target, frame, (), 0, 0.0, 0.0, True)
    elif target.dist_to_player <= SHORE_APPROACH_CLOSE_FISH_PX:
        return _ShoreApproachResult(target, frame, (), 0, 0.0, 0.0, False)

    keys = _choose_shore_approach_keys(target, water_mask=water_mask)
    learn=bool(fast and bank_memory is not None and segment_frame is not None
               and _eligible_wall(target,water_mask,init_shore_dist,keys))
    streak=_recent_wall(bank_memory,keys,init_shore_dist,task_time.monotonic()) if learn else 0
    quick=bool(learn and streak>=2)
    stable_pairs=0
    settled_fast=False
    prev_frame = frame
    exp_x, exp_y = float(target.cx), float(target.cy)
    cum_dx = 0.0
    cum_dy = 0.0
    moved_pulses = 0
    stall_streak = 0
    hit_airwall = False

    for pulse_idx in range(SHORE_APPROACH_MAX_PULSES):
        if runtime.stopped:
            return _ShoreApproachResult(None, prev_frame, keys, moved_pulses, cum_dx, cum_dy, hit_airwall)
        dur = SHORE_APPROACH_FIRST_PULSE_S if pulse_idx == 0 else SHORE_APPROACH_PULSE_S
        if fast and pulse_idx==0 and init_shore_dist is not None and 45.<init_shore_dist<=85.:
            dur=.19 if init_shore_dist<=65. else .255
        if quick and pulse_idx==0:
            dur=min(dur,.20)
        # Camera backends may write the next capture into the previous buffer.
        prior=prev_frame.copy() if fast else prev_frame
        _hold_keys_pulse(adapter, keys, dur)
        runtime.sleep(SHORE_APPROACH_SETTLE_S)
        if runtime.stopped:
            return _ShoreApproachResult(None,prev_frame,keys,moved_pulses,cum_dx,cum_dy,hit_airwall)
        cur_frame = runtime.capture()
        if cur_frame is None:
            break
        captured_at=task_time.monotonic()
        stationary=_stationary_pair(prior,cur_frame) if learn else None
        if stationary is not None:
            stable_pairs+=1
            sdx,sdy=stationary
        else:
            stable_pairs=0
            sdx,sdy=_measure_ground_shift_px(prior,cur_frame)
        step_dist = math.hypot(sdx, sdy)
        prev_frame = cur_frame
        cum_dx += sdx
        cum_dy += sdy
        exp_x += sdx
        exp_y += sdy
        if step_dist < SHORE_AIRWALL_STALL_PX:
            stall_streak += 1
            if quick and pulse_idx==0 and stationary is not None:
                # Two preceding contacts *plus* two fresh observations now. Never
                # shorten a moving or unconfirmed approach, and never reuse a release.
                saved=cur_frame.copy()
                runtime.sleep(.056)
                if runtime.stopped:
                    return _ShoreApproachResult(None,cur_frame,keys,moved_pulses,cum_dx,cum_dy,False)
                check=runtime.capture()
                delta=_stationary_pair(saved,check)
                if delta is not None:
                    current_seg=segment_frame(check)
                    mask=current_seg.water_mask if current_seg is not None and current_seg.water_px>=10000 else None
                    edge=_measure_shore_distance_px((exp_x+delta[0],exp_y+delta[1]),mask)
                    same=(edge is not None and abs(edge-init_shore_dist)<=12.
                          and _eligible_wall(target,mask,edge,keys))
                    if same and not runtime.stopped:
                        cum_dx+=delta[0];cum_dy+=delta[1]
                        exp_x+=delta[0];exp_y+=delta[1]
                        prev_frame=check
                        stable_pairs+=1
                        hit_airwall=settled_fast=True
                        if timings is not None:timings.n['quick_wall']+=1
                        runtime.log("靠岸快判：两帧确认仍在岸边，省去第二次试探。",detail=True)
                        break
                # Restore an independent reference before proceeding normally.
                prev_frame=saved
                quick=False
                stable_pairs=0
                if timings is not None:timings.n['wall_fallback']+=1
            at_water_edge = False
            if moved_pulses >= 1 and segment_frame is not None:
                seg_now = segment_frame(cur_frame)
                wm_now = seg_now.water_mask if (seg_now is not None and seg_now.water_px >= 2000) else None
                cur_shore_dist = _measure_shore_distance_px((exp_x, exp_y), wm_now)
                at_water_edge = cur_shore_dist is not None and cur_shore_dist <= SHORE_ALREADY_AT_EDGE_PX
            # Pulse 0 often spends most of its duration turning the character 90° from the white-line
            # heading toward the pond; require a confirming stall (or confirmed water-edge contact after
            # already stepping) so we don't falsely abort while still standing on the white line.
            if stall_streak >= SHORE_AIRWALL_CONFIRM_STREAK or at_water_edge:
                hit_airwall = True
                break
            continue
        stall_streak = 0
        moved_pulses += 1
        if fast and bank_plan is not None:
            plan,step_seg=bank_plan(cur_frame)
        else:
            plan,step_seg=plan_line_fn(cur_frame),None
        # Stop once a real step and a fresh segment both place us near water.
        # Otherwise keep the original two-observation stall test.
        if fast and segment_frame is not None and plan.found and step_dist >= 15.0:
            if step_seg is not None:
                bank_seg=step_seg
                if timings is not None:timings.n["step_reuse"]+=1
            else:
                bank_seg=segment_frame(cur_frame)
            if bank_seg is not None and bank_seg.water_px >= 10000:
                edge = _measure_shore_distance_px((exp_x, exp_y), bank_seg.water_mask)
                if edge is not None and edge <= 82.0:
                    break
        if not plan.found or plan.dist_to_line_px > SHORE_APPROACH_MAX_LINE_DIST_PX:
            break
        if math.hypot(cum_dx, cum_dy) >= SHORE_APPROACH_MAX_DISPLACEMENT_PX:
            break
        if water_mask is None and math.hypot(exp_x - 640.0, exp_y - 450.0) <= SHORE_APPROACH_CLOSE_FISH_PX:
            break

    if moved_pulses > 0 or hit_airwall:
        if not settled_fast:
            if fast and moved_pulses and step_dist>=15. and not target.is_gold:
                delay=_fresh_delay(.040,captured_at,.015)
                if timings is not None:timings.n['bank_wait_ms']+=round(1000*(.055-delay))
                runtime.sleep(delay)
            else:
                runtime.sleep(.040 if fast and moved_pulses and step_dist>=15. else .058)
            if runtime.stopped:
                return _ShoreApproachResult(None,prev_frame,keys,moved_pulses,cum_dx,cum_dy,hit_airwall)
            settled = runtime.capture()
            if settled is not None:
                prev_frame = settled
        if cum_dx != 0.0 or cum_dy != 0.0:
            skip_zones[:] = shift_skip_zones(
                skip_zones, shift_dx=cum_dx, shift_dy=cum_dy, now=task_time.monotonic()
            )
        wall_note = "已贴近水边空气墙" if hit_airwall else f"已向水边靠拢 {moved_pulses} 步"
        runtime.log(f"{wall_note}（累计位移 {int(round(math.hypot(cum_dx, cum_dy)))}px），准备瞄准抛竿。", detail=True)

    settled_seg=None
    pair_owner=getattr(detect_fish,"__self__",None)
    if fast and isinstance(pair_owner,_boost.PondModels):
        # A fresh, settled capture already supplies the water mask for this exact frame.
        settled_seg,observations=pair_owner.scan(prev_frame,refine=False,water_only=True,min_water=2500)
    else:
        observations=detect_fish(prev_frame)
    fishes = filter_castable_inland_fishes(
        observations,
        target_quality=target_quality,
        skip_zones=skip_zones,
        now=task_time.monotonic(),
    )
    matched = match_fish_shadow(fishes, (exp_x, exp_y), max_distance=185.0, is_gold=target.is_gold)
    # Re-check the range after the stop. The old 560 px search range was
    # not a casting radius. If movement made the target unreachable, prefer
    # another reachable fish that is already visible at this bank.
    if fast and matched is not None and not matched.is_gold and matched.dist_to_player>520:
        matched=None
        fishes=[f for f in fishes if f.is_gold or f.dist_to_player<=520]
    if matched is None and fishes:
        ready = [f for f in fishes if is_ready_to_cast_inland(f)]
        if fast:
            ready = _boost.ready_rank(ready, target_quality, previous_x=target.cx)
        matched = ready[0] if ready else fishes[0]
    if fast and settled_seg is not None and settled_seg.water_px>=10000:
        matched=_boost.bank_choice(target,matched,fishes,target_quality,settled_seg.water_mask,
                                   is_ready_to_cast_inland,timings=timings)
    verified=bool(learn and stable_pairs>=2 and hit_airwall and not moved_pulses
                  and math.hypot(cum_dx,cum_dy)<=7. and not runtime.stopped)
    if bank_memory is not None:
        if verified and matched is not None:
            bank_memory[keys]=(task_time.monotonic(),init_shore_dist,min(3,streak+1))
        else:
            bank_memory.pop(keys,None)
    return _ShoreApproachResult(matched,prev_frame,keys,moved_pulses,cum_dx,cum_dy,
                                hit_airwall,settled_seg,verified,settled_fast)


def _return_to_white_line(
    runtime: Runtime,
    adapter: ForegroundInput,
    approach: _ShoreApproachResult,
    *,
    plan_line_fn: PlanLineFn,
    skip_zones: list[SkipZone],
    timings=None,
) -> bool:
    """Step cleanly back toward the white line after leaving it to fish from the shoreline air-wall."""
    if (
        runtime.stopped
        or not approach.keys
        or (approach.moved_pulses <= 0 and math.hypot(approach.cum_dx, approach.cum_dy) < 15.0)
    ):
        return False
    frame = runtime.capture()
    if frame is None:
        return False
    plan = plan_line_fn(frame)
    if plan.found and plan.dist_to_line_px <= SHORE_RETURN_DONE_LINE_DIST_PX:
        return not plan.at_dead_end and abs(plan.bearing_deg)<30.

    back_keys = tuple(_OPPOSITE_MOVE_KEY[k] for k in approach.keys if k in _OPPOSITE_MOVE_KEY)
    if not back_keys:
        return False
    max_pulses = min(SHORE_APPROACH_MAX_PULSES + 1, max(2, approach.moved_pulses + 2))
    prev_frame = frame
    cum_dx = 0.0
    cum_dy = 0.0
    stall_streak = 0
    reacquired=False
    for pulse_idx in range(max_pulses):
        if runtime.stopped:
            break
        dur = SHORE_RETURN_FIRST_PULSE_S if pulse_idx == 0 else SHORE_RETURN_PULSE_S
        if timings is not None and pulse_idx==0 and approach.target is not None and not approach.target.is_gold:
            dur=_boost.return_pulse(plan,approach,dur)
            if dur<SHORE_RETURN_FIRST_PULSE_S:
                timings.n['short_back']+=1
                timings.n['back_ms']+=round(1000*(SHORE_RETURN_FIRST_PULSE_S-dur))
        # Capture providers can overwrite their last array in place.
        reference=prev_frame.copy()
        _hold_keys_pulse(adapter, back_keys, dur)
        runtime.sleep(SHORE_APPROACH_SETTLE_S)
        nxt = runtime.capture()
        if nxt is None:
            break
        sdx, sdy = _measure_ground_shift_px(reference, nxt)
        prev_frame = nxt
        cum_dx += sdx
        cum_dy += sdy
        nxt_plan = plan_line_fn(nxt)
        if nxt_plan.found and nxt_plan.dist_to_line_px <= SHORE_RETURN_DONE_LINE_DIST_PX:
            reacquired=not nxt_plan.at_dead_end and abs(nxt_plan.bearing_deg)<30.
            break
        if math.hypot(sdx, sdy) < SHORE_AIRWALL_STALL_PX:
            stall_streak += 1
            if stall_streak >= SHORE_AIRWALL_CONFIRM_STREAK:
                break
        else:
            stall_streak = 0
    if cum_dx != 0.0 or cum_dy != 0.0:
        skip_zones[:] = shift_skip_zones(
            skip_zones, shift_dx=cum_dx, shift_dy=cum_dy, now=task_time.monotonic()
        )
    return reacquired


FishDetectorFn = Callable[[Frame], list[FishShadow]]
PlanLineFn = Callable[[Frame], LineContour2DPlan]
RouteEndMode = Literal["turnaround", "stop"]


def _normalize_route_end_mode(raw: object) -> RouteEndMode:
    val = str(raw or "turnaround").strip().lower()
    return "stop" if val == "stop" else "turnaround"


def _timed_stop_label(stop_ctrl: FishingStopController) -> str:
    if stop_ctrl.timed_stop() == "no_catch_reached":
        return stop_ctrl.no_catch_reason_label()
    return stop_ctrl.duration_reason_label()


class _ContinuousLinePatrol:
    """Continuous `W` + Pure Pursuit + smart `Shift` sprint controller for white-line routes."""

    def __init__(
        self,
        *,
        plan_fn: PlanLineFn = plan_white_line_contour_2d,
        camera_move_fn: Callable[..., object] | None = None,
        timings: _boost.Measures | None = None,
        sunrise_h: float = GAME_DEFAULT_SUNRISE_H,
        sunset_h: float = GAME_DEFAULT_SUNSET_H,
    ) -> None:
        self._plan_fn = plan_fn
        self.timings = timings
        self._cam = (lambda *a, **kw: relative_camera(*a, **kw)) if camera_move_fn is None else camera_move_fn
        self._sunrise_h: float = float(sunrise_h)
        self._sunset_h: float = float(sunset_h)
        self.walking: bool = False
        self.walk_seconds: float = 0.0
        self.last_bearing_deg: float = 0.0
        self.straight_ticks: int = 0
        self.missing_ticks: int = 0
        self.dead_end_ticks: int = 0
        self.turnaround_streak: int = 0
        self.last_turn_at = -999.
        self.last_turn_walk = -999.
        self._last_stride_log = -999.
        self._last_logged_side = 0
        self._last_edge_check = -999.
        self._frame_overhead = .045
        self._clear_stride()
        self.last_curve_at = -999.
        self.last_curve_sign = 0
        self.last_probe_at = -999.
        self.slow_until = 0.
        self.next_pond_diag = 0.
        self.last_sprint_toggle_at: float = -999.0
        self.last_sprint_stop_at: float = -999.0
        self.last_sprint_frame: Frame | None = None
        self.currently_sprinting: bool = False
        self.pivot_lock_sign: int = 0
        self._pivot_lock_ticks: int = 0
        self._pivot_cum_dx: int = 0

    @property
    def grid_steps(self) -> int:
        return int(round(self.walk_seconds / STEP_UNIT_S))

    def refresh_lighting(self) -> LineLight:
        light = line_light(game_hour_now(), self._sunrise_h, self._sunset_h)
        set_line_light(light)
        return light

    def _clear_stride(self):
        self._stride_side = 0
        self._bursts = 0
        self._until_forward = -999.
        self._last_drive_at = -999.
        self._last_drive_angle = 0.
        self._last_step_finish = None
        self.last_side_px = 0.

    def _check_reversal(self, plan, now):
        # The camera can alternate between the rear arm at the heels and a
        # forward leg on the other side. Brake for one new image, never commit
        # to a blind opposite pivot. A real new corner wins on the next frame.
        current = plan.bearing_deg
        prior = self._last_drive_angle
        return (0. <= now-self._last_drive_at <= .36 and prior*current < 0.
                and abs(prior) >= 15. and abs(current) >= 21. and abs(prior-current) >= 51.
                and current*plan.preview_bearing_deg > 0 and abs(plan.preview_bearing_deg)>=14.)

    def _take_stride(self, runtime, adapter, stride, binding, now, tick_s):
        # Forward is owned by start_walk/stop_walk. The lateral key is local
        # to this wait and is released even on cancellation or a failed down.
        if stride.yaw_dx:
            self._cam(runtime.controller, stride.yaw_dx, 0)
        held_s = tick_s*stride.share
        adapter.check()
        try:
            adapter._down(binding)
            adapter.wait(held_s, restore=False)
        finally:
            release_binding(adapter, binding)
        if tick_s-held_s > .001 and not runtime.stopped:
            adapter.wait(tick_s-held_s, restore=False)
        self.walk_seconds += tick_s
        self._stride_side = stride.side
        self._bursts += 1
        if self._bursts >= 2:
            self._until_forward = now+.72
            self._bursts = 0
        k = "diagonal_right" if stride.side > 0 else "diagonal_left"
        self.timings.n[k] += 1
        if now-self._last_stride_log > 1.25 or stride.side != self._last_logged_side:
            self._last_stride_log = now
            self._last_logged_side = stride.side
            runtime.log(f"塘线斜走：向{'右' if stride.side > 0 else '左'}前方，"
                        f"路径角度 {stride.angle:.0f}°，侧移 {held_s*1000:.0f} 毫秒。", detail=True)
        # Screen-space displacement of excluded fishing spots is opposite to
        # travel. Convert between the ground plane and the compressed Y axis.
        pixels = 30. * tick_s / PATROL_TICK_S
        self.last_side_px = -stride.side*pixels*.70710678*stride.share/.75
        return ("moved", pixels*(1.-.29289322*stride.share))


    def start_walk(self, adapter: ForegroundInput) -> None:
        if self.walking:
            return
        adapter.check()
        adapter._down(adapter.bindings.get("forward"))
        self.walking = True

    def stop_walk(self, adapter: ForegroundInput) -> None:
        self._clear_stride()
        if not self.walking:
            return
        release_binding(adapter, adapter.bindings.get("forward"))
        self.walking = False

    def sync_sprint(
        self,
        runtime: Runtime,
        adapter: ForegroundInput,
        frame: Frame,
        now: float,
        *,
        want: bool,
        dry_exit: bool = False,
    ) -> bool:
        if runtime.stopped or frame is self.last_sprint_frame:
            return False
        sprinting_now = _safe_is_sprinting(frame)
        self.currently_sprinting = sprinting_now
        if sprinting_now == want:
            return False
        resume = dry_exit and self.last_sprint_stop_at == self.last_sprint_toggle_at
        if want and (now - self.last_sprint_toggle_at) < (0.35 if resume else 0.45):
            return False
        if (not want) and (now - self.last_sprint_stop_at) < 0.24:
            return False
        if not adapter.foreground():
            return False

        sprint_b = adapter.bindings.get("sprint")
        bind = sprint_b if sprint_b.kind == "key" else _LSHIFT_BINDING
        adapter._down(bind)
        try:
            wall_time.sleep(0.030)
        finally:
            release_binding(adapter, bind)
        self.last_sprint_frame = frame
        self.last_sprint_toggle_at = now
        if not want:
            self.last_sprint_stop_at = now
        self.currently_sprinting = want
        runtime.log(f"鱼塘沿线巡逻自动{'开启' if want else '退出'}奔跑。", detail=True)
        return True

    def restore_pitch_quick(self, runtime: Runtime, adapter: ForegroundInput, *, chain: bool = False) -> None:
        adapter.check()
        steps = 1 if chain else 2
        dy = 220 if chain else 270
        for i in range(steps):
            if runtime.stopped:
                return
            try:
                self._cam(runtime.controller, 0, dy, humanize=False)
            except TypeError:
                self._cam(runtime.controller, 0, dy)
            if i + 1 < steps:
                runtime.sleep(0.014)
        runtime.sleep(0.018 if chain else 0.028)

    def startup(
        self,
        runtime: Runtime,
        adapter: ForegroundInput,
        *,
        align_camera: bool,
    ) -> tuple[bool, str, Frame | None, LineLight]:
        light = self.refresh_lighting()
        pitch_to_top_down(runtime, adapter, camera_move_fn=self._cam)
        if runtime.stopped:
            return (False, "stopped", None, light)
        frame = runtime.capture()
        if frame is None:
            return (False, "empty_frame", None, light)
        ensure_walk_mode(runtime, adapter, frame)

        plan = self._plan_fn(frame)
        # If starting sideways or at a dead end, smoothly rotate up to 360° to lock onto a forward ribbon.
        if (not plan.found or plan.at_dead_end or abs(plan.bearing_deg) > 40.0) and align_camera:
            scanned = 0
            self.pivot_lock_sign = (
                (1 if plan.bearing_deg >= 0.0 else -1)
                if (plan.found and not plan.at_dead_end and abs(plan.bearing_deg) > 40.0)
                else 1
            )
            self._pivot_lock_ticks = 0
            while scanned < 24 and not runtime.stopped:
                if plan.found and not plan.at_dead_end and abs(plan.bearing_deg) <= 22.0 and plan.reach_px >= 90.0:
                    break
                if plan.found and not plan.at_dead_end:
                    dx = int(max(-240, min(240, round(plan.bearing_deg * 8.5))))
                    if self.pivot_lock_sign != 0 and abs(plan.bearing_deg) > 40.0 and dx * self.pivot_lock_sign < 0:
                        dx = self.pivot_lock_sign * max(160, abs(dx))
                    if abs(dx) < 30:
                        dx = 30 if plan.bearing_deg >= 0.0 else -30
                else:
                    dx = 210 * (self.pivot_lock_sign if self.pivot_lock_sign != 0 else 1)
                self._cam(runtime.controller, dx, 0)
                runtime.sleep(0.07)
                scanned += 1
                nxt = runtime.capture()
                if nxt is None:
                    return (False, "empty_frame", None, light)
                frame = nxt
                plan = self._plan_fn(frame)
            self.pivot_lock_sign = 0
            self._pivot_lock_ticks = 0
            pitch_to_top_down(runtime, adapter, steps=2, dy_step=160, camera_move_fn=self._cam)

        if not plan.found or plan.at_dead_end:
            runtime.log(
                "未在角色脚下找到白线。鱼塘自动钓鱼需要在鱼塘岸边铺设「耕种土路」并在路中间印上"
                "「印花 → 绿茵场」白线（可铺成环湖闭环，也可沿湖岸铺成往返折返线）；"
                "请站在白线上并确认前方一段不被树冠挡住后重试。"
            )
            return (False, "no_start_line", frame, light)
        if not align_camera and abs(plan.bearing_deg) > 45.0:
            runtime.log("白线没有朝屏幕上方延伸，且未开启自动转镜头：请把镜头转到白线朝前的方向再启动。")
            return (False, "no_camera", frame, light)

        self.last_bearing_deg = plan.bearing_deg
        return (True, "", frame, light)

    def step(
        self,
        runtime: Runtime,
        adapter: ForegroundInput,
        frame: Frame,
        plan: LineContour2DPlan,
        *,
        now: float,
        align_camera: bool,
        loop_at_end: bool,
        has_fish_candidate: bool,
        enable_sprint: bool,
        tick_s: float = PATROL_TICK_S,
        segment: InlandSegResult | None = None,
    ) -> tuple[Literal["moved", "pivoted", "turned_around", "route_end", "corner_needs_camera", "line_lost"], float]:
        """Advance one step. last_side_px is always reset before replanning."""
        self.last_side_px = 0.
        if self._last_step_finish is not None:
            gap = now-self._last_step_finish
            if 0. < gap < .19:
                self._frame_overhead = .7*self._frame_overhead + .3*gap
            if gap > .25:
                self._clear_stride()
        if runtime.stopped:
            self.stop_walk(adapter)
            return ("pivoted", 0.)
        if not plan.found or plan.at_dead_end:
            self._clear_stride()
        if plan.at_dead_end:
            self.pivot_lock_sign = 0
            self._pivot_lock_ticks = 0
            self._pivot_cum_dx = 0
            self.dead_end_ticks += 1
            self.straight_ticks = 0
            self.sync_sprint(runtime, adapter, frame, now, want=False)
            if self.dead_end_ticks < getattr(self,"dead_end_confirm_ticks",DEAD_END_CONFIRM_TICKS):
                self.stop_walk(adapter)
                runtime.sleep(0.06)
                return ("pivoted", 0.0)
            self.stop_walk(adapter)
            if loop_at_end:
                if not align_camera:
                    return ("corner_needs_camera", 0.0)
                if self.timings is not None:
                    rapid = now-self.last_turn_at < 2.6 and self.walk_seconds-self.last_turn_walk < .85
                    recent_curve = self.last_curve_sign and now-self.last_curve_at < 1.3
                    if (rapid or recent_curve) and now-self.last_probe_at > 1.6:
                        self.last_probe_at = now
                        self.slow_until = max(self.slow_until,now+6.)
                        self.timings.n["slow"]+=1
                        side = self.last_curve_sign if recent_curve else 1
                        for sign in ((side,-side) if rapid else (side,)):
                            if _boost.probe_corner(runtime,adapter,self._plan_fn,self._cam,sign):
                                self.dead_end_ticks=0
                                self.pivot_lock_sign=sign
                                self.timings.n["corners"]+=1
                                runtime.log(f"塘线复核：{'右' if sign>0 else '左'}侧仍有白线，沿弯道继续。",detail=True)
                                return ("pivoted",0.)
                            if runtime.stopped:
                                return ("pivoted",0.)
                    if self.walk_seconds-self.last_turn_walk > .90:
                        self.turnaround_streak = 0
                if self.turnaround_streak >= MAX_TURNAROUND_STREAK:
                    return ("route_end", 0.0)
                self.turnaround_streak += 1
                self.dead_end_ticks = 0
                self.missing_ticks = 0
                self.last_bearing_deg = 0.0
                runtime.log("已到达白线终点，平滑旋转 180° 掉头沿白线往返巡逻。", detail=True)
                turn_start = task_time.monotonic()
                turn = _boost.turn_at_end if self.timings is not None else smooth_white_line_turnaround
                locked = turn(
                    runtime,
                    adapter,
                    plan_fn=self._plan_fn,
                    camera_move_fn=self._cam,
                )
                if self.timings is not None:
                    self.timings.add("turn",turn_start)
                    self.last_turn_at=task_time.monotonic()
                    self.last_turn_walk=self.walk_seconds
                    self.last_curve_sign=0
                    self.slow_until=max(self.slow_until,self.last_turn_at+1.20)
                    if not locked and not runtime.stopped:
                        # Never hold forward from a blind turnaround. Let the normal
                        # stationary line checks reacquire before moving.
                        self.missing_ticks=6
                        self.slow_until=max(self.slow_until,self.last_turn_at+4.)
                        runtime.log("掉头后没有连续锁定前方白线，停步复查。",detail=True)
                return ("turned_around", 0.0)
            return ("route_end", 0.0)

        self.dead_end_ticks = 0
        if not plan.found:
            self.pivot_lock_sign = 0
            self._pivot_lock_ticks = 0
            self._pivot_cum_dx = 0
            self.missing_ticks += 1
            self.straight_ticks = 0
            self.sync_sprint(runtime, adapter, frame, now, want=False)
            # Without a ribbon a full six forward waits can carry us off the bank
            # onto a bridge. Coast briefly on a known straight, then stop to look.
            blind_limit = 6
            if self.timings is not None:
                blind_limit = 3 if (self.walking and abs(self.last_bearing_deg)<=12 and plan.mask_px>=120) else 2
            if self.missing_ticks <= blind_limit:
                self.start_walk(adapter)
                adapter.wait(tick_s, restore=False)
                self.walk_seconds += tick_s
                return ("moved", 26.0)
            self.stop_walk(adapter)
            if self.timings is not None and self.missing_ticks <= 6:
                runtime.sleep(.045)
                return ("pivoted",0.0)
            if align_camera and self.missing_ticks <= 10:
                peek_dx = 110 if (self.missing_ticks % 2 == 1) else -140
                self._cam(runtime.controller, peek_dx, 0)
                runtime.sleep(0.07)
                return ("pivoted", 0.0)
            if self.missing_ticks > MAX_MISSING_LINE_TICKS:
                return ("line_lost", 0.0)
            runtime.sleep(0.06)
            return ("pivoted", 0.0)

        self.missing_ticks = 0
        if (self.timings is not None and segment is not None and align_camera
                and self._check_reversal(plan,now)):
            self.stop_walk(adapter)
            self.straight_ticks = 0
            self.sync_sprint(runtime,adapter,frame,now,want=False)
            self.timings.n["reverse_check"] += 1
            runtime.sleep(.042)
            return ("pivoted",0.)
        if plan.reach_px >= 120.0 and (self.timings is None or self.walk_seconds-self.last_turn_walk>=.90):
            self.turnaround_streak = 0
        if self.timings is not None:
            preview=plan.preview_bearing_deg if abs(plan.preview_bearing_deg)>abs(plan.bearing_deg) else plan.bearing_deg
            if abs(preview)>=22:
                sign=1 if preview>0 else -1
                if sign!=self.last_curve_sign or now-self.last_curve_at>1.3:
                    self.timings.n["corners"]+=1
                    runtime.log(f"塘线弯道：{'右' if sign>0 else '左'}转，近端 {plan.bearing_deg:+.0f}°，前瞻 {plan.preview_bearing_deg:+.0f}°。",detail=True)
                self.last_curve_sign=sign
                self.last_curve_at=now
                # Let well-observed exits return to a straight walk sooner.
                # Blind recovery, post-catch and no-fish cooldowns retain priority.
                hold = (0.14 if segment is not None and plan.reach_px>=165 and
                        plan.dist_to_line_px<85. and abs(preview)<50. else 0.38)
                self.slow_until=max(self.slow_until,now+hold)
            if now<self.slow_until:
                enable_sprint=False

        steering=plan.bearing_deg
        if self.timings is not None and 10.<=abs(steering)<50. and steering*plan.preview_bearing_deg>0 and abs(plan.preview_bearing_deg)>=35.:
            # React before the player's body hides a corner. Never combine
            # opposing directions on a Z-bend and never pivot from preview alone.
            steering+=max(-12.,min(12.,(plan.preview_bearing_deg-steering)*.36))
            steering=max(-54.,min(54.,steering))
        need_pivot, yaw_dx = white_line_steer_step(steering, self.last_bearing_deg)
        self.last_bearing_deg = plan.bearing_deg
        if need_pivot:
            if not align_camera:
                self.pivot_lock_sign = 0
                self._pivot_lock_ticks = 0
                self._pivot_cum_dx = 0
                self.stop_walk(adapter)
                return ("corner_needs_camera", 0.0)
            if self.pivot_lock_sign == 0:
                self.pivot_lock_sign = 1 if plan.bearing_deg >= 0.0 else -1
                self._pivot_lock_ticks = 0
                self._pivot_cum_dx = 0
            self._pivot_lock_ticks += 1
            if yaw_dx * self.pivot_lock_sign < 0:
                # Only hold monotonic direction during genuine ~80-90° symmetric horizontal-line
                # flip-flops within a single corner budget (~700 dx / <= 5 ticks). Beyond that,
                # unlock immediately so Z-bends (L->R) or slight 90° overshoots NEVER spin 180°!
                if abs(plan.bearing_deg) >= 75.0 and self._pivot_cum_dx < 700 and self._pivot_lock_ticks <= 5:
                    yaw_dx = self.pivot_lock_sign * max(160, abs(yaw_dx))
                else:
                    self.pivot_lock_sign = 1 if plan.bearing_deg >= 0.0 else -1
                    self._pivot_lock_ticks = 1
                    self._pivot_cum_dx = 0
            self._pivot_cum_dx += abs(yaw_dx)
            if self._pivot_lock_ticks >= 6 or self._pivot_cum_dx >= 900:
                self.pivot_lock_sign = 0
                self._pivot_lock_ticks = 0
                self._pivot_cum_dx = 0
            self.stop_walk(adapter)
            self.straight_ticks = 0
            self.sync_sprint(runtime, adapter, frame, now, want=False)
            self._cam(runtime.controller, yaw_dx, 0)
            runtime.sleep(0.055)
            return ("pivoted", 0.0)

        if abs(plan.bearing_deg) <= 38.0:
            self.pivot_lock_sign = 0
            self._pivot_lock_ticks = 0
            self._pivot_cum_dx = 0

        if (self.timings is not None and segment is not None and align_camera
                and not has_fish_candidate and now-self._last_edge_check>=.55):
            edge_dx = _boost.dry_heading_check(plan,segment)
            if edge_dx:
                self.stop_walk(adapter)
                self.straight_ticks = 0
                self.sync_sprint(runtime,adapter,frame,now,want=False)
                self._last_edge_check = now
                self.timings.n["edge_face"] += 1
                if not runtime.stopped:
                    self._cam(runtime.controller,edge_dx,0)
                    runtime.sleep(.052)
                return ("pivoted",0.)
        self.start_walk(adapter)
        if (
            abs(plan.bearing_deg) <= 10.0
            and abs(plan.preview_bearing_deg) <= 16.0
            and plan.dist_to_line_px <= 75.0
            and plan.reach_px >= 235.0
        ):
            self.straight_ticks += 1
        else:
            self.straight_ticks = 0

        exit_ok = (self.timings is not None and enable_sprint and not has_fish_candidate
                   and align_camera and not self.currently_sprinting
                   and _boost.dry_exit(plan,segment,self.straight_ticks))
        want_sprint = enable_sprint and should_white_line_sprint(
            walking=self.walking,
            plan=plan,
            has_fish_candidate=has_fish_candidate,
            turn_in_place=False,
            stall_ticks=0,
            currently_sprinting=self.currently_sprinting,
            straight_ticks=3 if exit_ok or (self.timings is not None and
                _boost.straight_early(plan,self.straight_ticks,has_fish_candidate)) else self.straight_ticks,
        )
        self.sync_sprint(runtime, adapter, frame, now, want=want_sprint, dry_exit=exit_ok)
        prior_side = self._stride_side
        self._stride_side = 0
        if self.timings is not None and segment is not None and align_camera:
            self._last_drive_at, self._last_drive_angle = now,plan.bearing_deg
            if not prior_side:
                self._bursts = 0
            if (not has_fish_candidate and not self.currently_sprinting and not runtime.stopped and .05 <= tick_s <= .12
                    and now >= self._until_forward):
                stride = _boost.diagonal_stride(plan,segment,prior_side,tick_s=tick_s,
                    overhead_s=self._frame_overhead,counts=self.timings.n)
                if stride is not None:
                    try:
                        binding = adapter.bindings.get("right" if stride.side > 0 else "left")
                    except (ValueError, KeyError):
                        binding = None
                    if (binding is not None and binding.kind == "key" and binding.code > 0
                            and binding != adapter.bindings.get("forward") and adapter.foreground()):
                        result = self._take_stride(runtime,adapter,stride,binding,now,tick_s)
                        self._last_step_finish = task_time.monotonic()
                        return result
            if not has_fish_candidate:
                yaw_dx = _boost.align_on_exit(plan,segment,yaw_dx,self.timings.n)
                yaw_dx = _boost.bank_yaw(plan,segment,yaw_dx,self.timings.n)
        else:
            self._clear_stride()
        if yaw_dx != 0 and align_camera:
            self._cam(runtime.controller, yaw_dx, 0)
        adapter.wait(tick_s, restore=False)
        if self.timings is not None and segment is not None:
            self._last_step_finish = task_time.monotonic()
        self.walk_seconds += tick_s
        approx_px = 52.0 if self.currently_sprinting else 30.0
        if self.timings is not None:
            approx_px *= tick_s / PATROL_TICK_S
        return ("moved", approx_px)

    def close(self, adapter: ForegroundInput) -> None:
        self.stop_walk(adapter)
        set_line_light(LineLight())


def _reconfirm_after_brake(
    runtime, candidate, detect_fish, *, before, target_quality, skip_zones,
    timings, sprinting=False, fresh_required=False,
):
    """Use the fish captured after braking. Never lead from stale pre-stop pixels."""
    if runtime.stopped:
        return None
    # The previous frame is used for motion only. The capture backend may recycle its buffer.
    frozen=before.copy()
    quick=(not candidate.is_gold and target_quality!="gold_only"
           and 160.<=candidate.dist_to_player<=365. and 300.<=candidate.cy<=525.
           and candidate.peak_contrast>=42.)
    runtime.sleep((0.068 if sprinting else 0.044) if quick else (0.09 if sprinting else 0.068))
    if runtime.stopped:
        return None
    current=runtime.capture()
    if current is None:
        return None
    if fresh_required:
        # Some controllers reuse their frame buffer and some repeat the frame
        # once after braking. A wider sighting must never confirm against itself.
        previous=_boost._fingerprint(frozen)
        if previous is None:return None
        if _boost._fingerprint(current)==previous:
            runtime.sleep(.045)
            if runtime.stopped:return None
            current=runtime.capture()
            if current is None or _boost._fingerprint(current)==previous or runtime.stopped:return None
        if runtime.stopped:return None
    def clean(im):
        return filter_castable_inland_fishes(
            detect_fish(im), target_quality=target_quality, skip_zones=skip_zones,
            now=task_time.monotonic(),
        )
    first_scan=task_time.monotonic()
    seen=clean(current)
    if runtime.stopped:
        return None
    # Ground motion and motion of the character are opposite in the image.
    dx,dy=_measure_ground_shift_px(frozen,current)
    reliable=(abs(dx)<=100. and -38.<=dy<=235. and 10.<=math.hypot(dx,dy)<=238.)
    point=(candidate.cx+dx,candidate.cy+dy) if reliable else (candidate.cx,candidate.cy)
    found=match_fish_shadow(seen,point,max_distance=84. if reliable else 95.,is_gold=candidate.is_gold)
    if found is not None:
        if reliable and math.hypot(candidate.cx-found.cx,candidate.cy-found.cy)>95:
            timings.n["motion_match"]+=1
        return (found,current)
    if reliable:
        found=match_fish_shadow(seen,(candidate.cx,candidate.cy),max_distance=75.,is_gold=candidate.is_gold)
        if found is not None:
            return (found,current)
    # Blur, occlusion by trails and detector dropouts are common during braking.
    # Allow a *single* extra frame. A new fish needs to be visible in both stationary frames.
    runtime.sleep(_fresh_delay(.095,first_scan,.046))
    if runtime.stopped:
        return None
    last=runtime.capture()
    if last is None:
        return None
    later=clean(last)
    if runtime.stopped:
        return None
    found=match_fish_shadow(later,point,max_distance=92.,is_gold=candidate.is_gold)
    if found is None and reliable:
        found=match_fish_shadow(later,(candidate.cx,candidate.cy),max_distance=80.,is_gold=candidate.is_gold)
    if found is None:
        paired=[f for f in later if is_ready_to_cast_inland(f)
                and match_fish_shadow(seen,(f.cx,f.cy),max_distance=65.,is_gold=f.is_gold) is not None]
        if paired:
            found=_boost.ready_rank(paired,target_quality)[0]
    if found is not None:
        timings.n["recheck"]+=1
        return (found,last)
    timings.n["confirm_miss"]+=1
    return None

def _reachable_beside_bank(fish, water):
    """Permit a lateral approach across an extra verge only on a continuous bank.
    Never accept a water/land/water crossing or a speculative long step.
    """
    if water is None or water.shape!=(720,1280) or not 280<=fish.cy<=590:
        return False
    if fish.dist_to_player>460 or abs(fish.cx-640)<185 or fish.peak_contrast<42:
        return False
    x,y=int(round(fish.cx)),int(round(fish.cy))
    if not (6<=x<1274 and 6<=y<714) or not water[y,x]:
        return False
    if np.count_nonzero(water[y-5:y+6,x-5:x+6])<90:
        return False
    dx=fish.cx-640.;dy=fish.cy-450.
    if abs(dy)>abs(dx)*.66:
        return False
    count=65
    xs=np.rint(np.linspace(640,fish.cx,count)).astype(int)
    ys=np.rint(np.linspace(450,fish.cy,count)).astype(int)
    samples=water[ys,xs]>0
    first=int(np.argmax(samples))
    if not np.all(samples[first:]) or first>count-6:
        return False
    land=math.hypot(dx,dy)*first/(count-1)
    return 165.<=land<=214.

def _clear_lane(fish, water, *, max_land=135., contrast=42.):
    """A visible, unbroken path from the near bank to a well-supported fish."""
    if (water is None or water.shape!=(720,1280) or fish.peak_contrast<contrast
            or not 130.<=fish.dist_to_player<=455. or _boost._upper_center(fish)):
        return False
    fx,fy=float(fish.cx),float(fish.cy)
    if not (10.<=fx<1270. and 226.<=fy<=567.):
        return False
    x,y=round(fx),round(fy)
    if not water[y,x] or cv2.countNonZero(water[y-7:y+8,x-7:x+8])<194:
        return False
    if is_fish_separated_by_land_barrier(fish,water):
        return False
    # The normal land-barrier filter allows narrow notches. Be stricter
    # for an extra cast: reject even a brief stretch of dry ground.
    dx,dy=fx-640.,fy-450.
    if abs(dx)<105.:return False
    start=None
    for n in range(1,41):
        if water[round(450.+dy*n/40.),round(640.+dx*n/40.)]:
            if start is None:start=n
        elif start is not None:
            return False
    return start is not None and start<=34 and math.hypot(dx,dy)*start/40.<=max_land


def _extra_window(fish, water):
    """Add a narrow forward and lateral band, gated on actual shoreline geometry."""
    if fish.is_gold:return False
    x,y,d=abs(fish.cx-640.),fish.cy,fish.dist_to_player
    if not ((226.<=y<275. and x>=145. and d<=355.) or
            (265.<=y<440. and x>=220. and d<=455.0 and abs(y-450.)<=x*.66)):
        return False
    return _clear_lane(fish,water,max_land=138.0,contrast=43.)


def _ready_for_school(fish,water,*,widen=True):
    return is_ready_to_cast_inland(fish,water_mask=water) or (widen and _extra_window(fish,water))


def _direct_bank_cast(fish,water,edge):
    # Avoid an extra approach and return for a nearby clear-lane target on our bank.
    # If direct-bank misses range, fallback approaches shore; character also turns toward pond first.
    return (not fish.is_gold and edge is not None and 45.<edge<=142.0
            and 140.0<=fish.dist_to_player<=375.0
            and 285.0<=fish.cy<=542.0
            and abs(fish.cx-640.)>=112.0
            and _clear_lane(fish,water,max_land=142.0,contrast=42.0))


def _free_to_cast(vision,im):
    return (im is not None and is_idle_hud(vision,im) and not is_cast_line_active(vision,im)
            and not is_map_overlay_frame(im) and not has_fishing_blocking_popup_cue(im))


def _second_choice(candidates,seen,water,*,policy,previous_x,history,timings,widen=True):
    """Rerank up to four independently confirmed fish from the same two frames."""
    if water is None or not seen or not candidates:return None
    confirmed=[]
    for f in seen:
        if policy=="gold_only" and not f.is_gold:continue
        if not _ready_for_school(f,water,widen=widen):continue
        prior=[(math.hypot(f.cx-prev.cx,f.cy-prev.cy),idx)
               for idx,prev in enumerate(candidates[:4]) if prev.is_gold==f.is_gold]
        if not prior:continue
        distance,index=min(prior)
        extra=not is_ready_to_cast_inland(f,water_mask=water)
        if distance>(61. if extra else FISH_CONFIRM_MATCH_PX):continue
        confirmed.append((f,index,extra))
    if not confirmed:return None
    best=_boost.ready_rank([f for f,_,_ in confirmed],policy,previous_x=previous_x,history=history)[0]
    _,index,extra=next(item for item in confirmed if item[0] is best)
    if timings is not None:
        if index:timings.n["second_pick"]+=1
        if extra:timings.n["wide_pick"]+=1
    return best


def _school_followup(runtime,vision,models,previous,policy,zones,control,counters,history,
                     *,switch=False,widen=True):
    """Two observations total, even with multiple candidates. No aim or movement here."""
    timings=counters.timings
    def blocked():
        return (runtime.stopped or control.timed_stop() is not None or control.check(counters.catches) is not None)
    if blocked():return None
    first=runtime.capture()
    if blocked() or not _free_to_cast(vision,first):return None
    began=task_time.monotonic()
    original=_boost._fingerprint(first)
    prior_seg,hits=models.scan(first,refine=False,for_escape=True,water_only=True)
    if blocked() or prior_seg is None or prior_seg.water_px<2500:return None
    timings.n["alt_parallel" if switch else "chain_parallel"]+=int(models.parallel)
    def available(values):
        pool=filter_castable_inland_fishes(values,target_quality=policy,skip_zones=zones,now=task_time.monotonic())
        if switch:
            pool=[f for f in pool if math.hypot(previous.cx-f.cx,previous.cy-f.cy)>125.]
        return pool
    pool=[f for f in available(hits) if _ready_for_school(f,prior_seg.water_mask,widen=widen)]
    if not pool:return None
    choices=_boost.ready_rank(pool,policy,previous_x=previous.cx,history=history,timings=timings)
    timings.n["multi_seen"]+=int(len(choices)>1)
    top=choices[0]
    if (True and not switch and not top.is_gold and policy!="gold_only"
            and top.peak_contrast>=47. and 150.<=top.dist_to_player<=385. and 285.<=top.cy<=535.
            and not _boost._upper_center(top) and is_ready_to_cast_inland(top,water_mask=prior_seg.water_mask)):
        tx,ty=int(round(top.cx)),int(round(top.cy))
        if (8<=tx<1272 and 8<=ty<712 and prior_seg.water_mask is not None
                and cv2.countNonZero(prior_seg.water_mask[ty-7:ty+8,tx-7:tx+8])>=200):
            timings.n["fast_chain"]+=1
            timings.n["chain_ready"]+=1
            timings.n["chain_ready_ms"]+=round(1000*(task_time.monotonic()-began))
            runtime.log("极速连钓 · 岸边高置信鱼影已确认，直接接下一竿。",detail=True)
            return top,first
    hold=0.062 if switch else 0.034
    if choices[0].is_gold:hold=.105 if switch else .065
    runtime.sleep(_fresh_delay(hold,began,0.03 if switch else 0.017))
    if blocked():return None
    second=runtime.capture()
    if blocked() or not _free_to_cast(vision,second):return None
    if original is None or original==_boost._fingerprint(second):
        # A repeated capture is not a second sighting. Permit a single new sample.
        runtime.sleep(.047)
        if blocked():return None
        second=runtime.capture()
        if (blocked() or not _free_to_cast(vision,second) or original is None
                or original==_boost._fingerprint(second)):
            return None
    seg,hits=models.scan(second,refine=False,water_only=True,scout=True,min_water=2500)
    if blocked() or seg is None or seg.water_px<2500:return None
    match=_second_choice(choices,available(hits),seg.water_mask,policy=policy,previous_x=previous.cx,
                        history=history,timings=timings,widen=widen)
    if match is None or blocked():return None
    if switch:
        timings.n["fast_switch"]+=1
        runtime.log("快速换鱼 · 当前鱼竿已空闲，改投另一条已复核的鱼影。",detail=True)
    else:
        timings.n["chain_ready"]+=1
        timings.n["chain_ready_ms"]+=round(1000*(task_time.monotonic()-began))
        runtime.log("进取连钓 · 岸边有可钓鱼影，直接接下一竿。",detail=True)
    return match,second




def _pond_ready(fish, water, *, widen=True):
    return _ready_for_school(fish,water,widen=widen) or _reachable_beside_bank(fish,water)

def _pond_diagnostics(runtime,timings,patrol,*,force=False):
    now=task_time.monotonic()
    if not force and now<getattr(patrol,'next_pond_diag',0.):
        return
    patrol.next_pond_diag=now+10.
    n=timings.n
    runtime.log(
        f"塘线诊断 · 巡查 {n['scans']} 帧，检出鱼影 {n['shadows']}，范围内 {n['in_range']}，"
        f"可靠岸 {n['eligible']}，停车确认 {n['confirmed']}，滑移补偿 {n['motion_match']}，"
        f"补帧 {n['recheck']}，复核丢失 {n['confirm_miss']}，陆桥拦截 {n['barrier']}，"
        f"靠岸后丢失 {n['bank_miss']}，弯道转向 {n['corners']}，掉头 {n['turn']}，"
        f"斜走左/右 {n['diagonal_left']}/{n['diagonal_right']}，临水避让 {n['diagonal_water']}，延后切弯 {n['bank_hold']}，临水回正 {n['edge_face']}，反向复核 {n['reverse_check']}，"
        f"空跑降速 {n['slow']}，水面 {n['water_px']}px，白线 {n['line_px']}px。",
        detail=True,after_stop=force,
    )


def _confirm_inland_fish(
    runtime: Runtime,
    candidate: FishShadow,
    detect_fish: FishDetectorFn,
    *,
    target_quality: str,
    skip_zones: list[SkipZone],
    stationary: bool = False,
    observed_at: float | None = None,
    after_cancel: bool = False,
) -> tuple[FishShadow, Frame] | None:
    """Confirm a candidate fish shadow on a second settled frame without turning the camera."""
    delay=.056 if stationary else .095
    if stationary and observed_at is not None:
        delay=_fresh_delay(delay,observed_at,.028)
    elif after_cancel and observed_at is not None and not candidate.is_gold:
        delay=_fresh_delay(delay,observed_at,.046)
    runtime.sleep(delay)
    if runtime.stopped:
        return None
    frame2 = runtime.capture()
    if frame2 is None:
        return None
    # The candidate may have moved behind a bank or outside the cast band.
    # Get the fresh mask from the same scan that supplies its second sighting.
    owner=getattr(detect_fish,"__self__",None)
    verify_range=(stationary or after_cancel) and isinstance(owner,_boost.PondModels)
    second_water=None
    if verify_range:
        observed,hits=owner.scan(frame2,refine=False,water_only=True,min_water=2500)
        if runtime.stopped:return None
        if observed is not None and observed.water_px>=2500:
            second_water=observed.water_mask
    else:
        hits=detect_fish(frame2)
    fishes2 = filter_castable_inland_fishes(
        hits,
        target_quality=target_quality,
        skip_zones=skip_zones,
        now=task_time.monotonic(),
    )
    matched = match_fish_shadow(
        fishes2,
        (candidate.cx, candidate.cy),
        max_distance=FISH_CONFIRM_MATCH_PX,
        is_gold=candidate.is_gold,
    )
    if matched is None:
        return None
    if verify_range and not is_ready_to_cast_inland(matched,water_mask=second_water):
        return None
    if after_cancel and verify_range and second_water is None:
        return None
    return (matched, frame2)


def _make_inland_escape_checker(
    detect_fish: FishDetectorFn, drop_xy, *, segment_frame=None,
    detect_fish_with_water=None, runtime=None, vision=None, cast_idx=0,
    metrics=None, rescue=None,
):
    watcher = _boost.CastWatch(
        detect_fish,drop_xy,segment_frame=segment_frame,detect_fish_with_water=detect_fish_with_water,
        runtime=runtime,vision=vision,cast_idx=cast_idx,metrics=metrics,rescue=rescue,
    )
    return watcher,watcher.reset


def _entry_after_release(runtime,vision,watch,food_vision=None):
    """Fast cast-entry confirmation with visual/hunger pre-gate on center stamina toast OCR."""
    if not vision.tool_tab_ready:
        return _shared.confirm_cast_entered(runtime,vision)
    start=task_time.monotonic()
    dwell=0
    frame=None
    while not runtime.stopped and task_time.monotonic()-start < 2.2:
        runtime.sleep(0.032)
        if runtime.stopped:
            return _shared.CastConfirmStopped()
        frame=runtime.capture()
        if frame is None:
            continue
        if not vision.is_tool_visible(frame):
            need_ocr = (
                (food_vision is not None and _shared.is_zero_hunger(food_vision, frame))
                or _boost.center_toast_cue(frame)
            )
            if need_ocr:
                if runtime.find_text(_shared.NO_STAMINA_KEYWORDS,roi=CENTER_TOAST_ROI,frame=frame,ignore_case=True) is not None:
                    return _shared.CastConfirmStamina(frame=frame)
            elif hasattr(watch, "counts"):
                watch.counts["ocr_skipped"] += 1
            return _shared.CastConfirmed(frame=frame)
        if (vision.rod_action_ready and vision.is_fishing_rod_equipped(frame)
            and not vision.is_fishing_rod_active(frame)):
            dwell+=1
        else:
            dwell=0
        if dwell>=6 and task_time.monotonic()-start>=0.8:
            break
    if runtime.stopped:
        return _shared.CastConfirmStopped()
    # Re-check a fresh capture. A delayed game transition can complete at the deadline.
    frame=runtime.capture()
    if runtime.stopped:
        return _shared.CastConfirmStopped()
    if frame is not None:
        if runtime.find_text(_shared.NO_STAMINA_KEYWORDS,roi=CENTER_TOAST_ROI,frame=frame,ignore_case=True) is not None:
            return _shared.CastConfirmStamina(frame=frame)
        if not vision.is_tool_visible(frame):
            return _shared.CastConfirmed(frame=frame)
    return _shared.CastUnconfirmed(frame=frame)


def _recheck_before_retract(runtime,adapter,vision,bite_view,detector,food_vision,network_guard,
                            decision,watch,duration_expired_fn):
    """Disambiguate a new bite, idle rod and a live cast before any retraction."""
    idx=watch.cast_idx
    escaped=isinstance(decision,_shared.BiteEscaped)
    frame=None
    stable_active=0
    idle_streak=0
    for check in range(3):
        if runtime.stopped:
            return CastStopped()
        if check:runtime.sleep(.075)
        if runtime.stopped:
            return CastStopped()
        frame=runtime.capture()
        if frame is None:
            stable_active=idle_streak=0
            continue
        if network_guard is not None:
            net=check_network_guard(network_guard,runtime,frame,vision,adapter,
                                    dismiss_overlay_fn=_shared.make_overlay_dismisser(runtime))
            if isinstance(net,NetworkRecovered):return CastNetworkRecovered(frame=net.frame)
            if isinstance(net,NetworkFatal):return CastNetworkFailed(message=net.message,frame=frame)
            if isinstance(net,NetworkStopped) or runtime.stopped:return CastStopped()
        if runtime.stopped:return CastStopped()
        if not duration_expired_fn():
            hit=bite_view.detect_bite(frame)
            if hit is not None:
                watch.note("late_hook","准备收竿前复核到咬钩，转入收线。")
                return _shared.BiteDetected(hit=hit,frame=frame)
            if detector.detect(frame) is not None:
                return _shared.BiteEarlyDialogue(frame=frame)
        if is_map_overlay_frame(frame) or has_fishing_blocking_popup_cue(frame):
            watch.note('overlay_wait','当前有界面遮挡，停止补抛，交给弹窗恢复。',detail=False)
            return CastMiss(cause='overlay_after_cast')
        idle=is_idle_hud(vision,frame)
        idle_streak=idle_streak+1 if idle else 0
        frozen=(watch.frozen_since is not None and task_time.monotonic()-watch.frozen_since>=1.2
                and _boost._fingerprint(frame)==watch.last_sig)
        active=(not frozen and not idle and vision.rod_action_ready and vision.is_fishing_rod_active(frame))
        stable_active=stable_active+1 if active else 0
        if idle_streak>=2:
            if duration_expired_fn():return CastDurationReached()
            if (_shared.is_zero_hunger(food_vision,frame)
                    or runtime.find_text(_shared.NO_STAMINA_KEYWORDS,roi=CENTER_TOAST_ROI,frame=frame,ignore_case=True) is not None):
                return CastStamina(frame=frame)
            watch.note('idle_rod',f"鱼竿已空闲（{task_time.monotonic()-watch.released:.1f} 秒），不再点按，重新找鱼。",detail=False)
            return CastMiss(frame=frame,cause="idle_after_cast")
        if stable_active>=2:
            break
    if runtime.stopped:return CastStopped()
    if stable_active<2:
        watch.note('uncertain_rod','未确认鱼线仍在水中，暂停补抛并重新检查工具栏。',detail=False)
        return CastDurationReached() if duration_expired_fn() else CastMiss(cause="rod_unconfirmed")
    if duration_expired_fn():
        retract_cast_and_wait(runtime,adapter,vision,retries=1)
        return CastDurationReached()
    # No synchronous panel operation between the last visual check and the click.
    ok=retract_cast_and_wait(runtime,adapter,vision,retries=1)
    if runtime.stopped:return CastStopped()
    idle_frame=None
    if ok:
        captured=runtime.capture()
        if captured is not None and is_idle_hud(vision,captured):
            idle_frame=captured
    elapsed=task_time.monotonic()-watch.released
    if idle_frame is None:
        watch.note('uncertain_rod',f"收竿后尚未确认空闲（{elapsed:.1f} 秒），暂不补抛。",detail=False)
        return CastMiss(cause="retract_unconfirmed")
    if escaped:
        if watch.reason=='empty':
            watch.note('empty_retract',f"持续未检出目标（{elapsed:.1f} 秒），已收竿重寻。",detail=False)
        else:
            watch.note('away_retract',f"落点附近鱼影已游走，提前收竿重寻（用时 {elapsed:.1f} 秒）。",detail=False)
        return CastEscaped(frame=idle_frame)
    watch.note('bite_expired',f"等待咬钩超时，已确认收竿，重新找鱼（{elapsed:.1f} 秒）。",detail=False)
    return CastMiss(frame=idle_frame,cause="bite_timeout")


class _SettlementLog:
    """Relay native result once to both destinations, after the reel button has been released."""
    def __init__(self, runtime, idx, elapsed, dim):
        self._runtime=runtime
        self._idx=idx
        self._elapsed=elapsed
        self._dim=dim

    def __getattr__(self, key):
        return getattr(self._runtime,key)

    def log(self, text, *, detail=False, after_stop=False):
        prefix=f"第 {self._idx} 竿"
        if text.startswith(prefix):
            if "成功收竿" in text or "新图鉴" in text:
                tag='暗图复核咬钩' if self._dim else ('图鉴提示' if '新图鉴' in text else '检测到咬钩')
                text=f"{text.rstrip('。')}，{self._elapsed:.1f} 秒{tag}。"
                detail=False
            elif '收线未完成' in text:
                detail=False
        self._runtime.log(text,detail=detail,after_stop=after_stop)


def finish_cast_and_reel(
    runtime,adapter,vision,detector,food_vision,*,policy,bite_timeout,reel_timeout,record_harvest,
    cast_idx,screenshot_dir=None,mask_screenshot_uid=True,detect_reticle=None,
    duration_expired_fn,network_guard,check_escape,reset_escape,
):
    """Pond-only transition handling; use stock overlay, networking, reel, OCR and stop safeguards."""
    watch=check_escape
    with _shared.timed("cast"):
        confirm=_entry_after_release(runtime,vision,watch,food_vision=food_vision)
    if isinstance(confirm,_shared.CastConfirmStopped) or runtime.stopped:return CastStopped()
    if isinstance(confirm,_shared.CastConfirmStamina):return CastStamina(frame=confirm.frame)
    if isinstance(confirm,_shared.CastUnconfirmed):
        watch.note('entry_miss',f"抛竿后 {task_time.monotonic()-watch.released:.1f} 秒未确认入水，重新确认鱼影。",detail=False)
        # A UI update can take time. Re-read the HUD rather than reusing the
        # frame that predates the notice if a recast is being considered.
        if runtime.stopped:return CastStopped()
        frame=runtime.capture()
        if (frame is not None and is_idle_hud(vision,frame)
            and not is_map_overlay_frame(frame) and not has_fishing_blocking_popup_cue(frame)
            and not vision.is_fishing_rod_active(frame)):
            return CastMiss(frame=frame,cause='cast_unconfirmed')
        return CastMiss(cause='rod_unconfirmed')
    if duration_expired_fn():
        _recheck_before_retract(runtime,adapter,vision,vision,detector,food_vision,network_guard,None,watch,lambda:True)
        return CastStopped() if runtime.stopped else CastDurationReached()
    runtime.log(f"第 {cast_idx} 竿已抛出，等待咬钩。")
    view=_boost.BiteView(vision,watch)
    # Preserve the original budget for gold-rim targets. For standard casts
    # retain headroom above the longest measured successful bite (13.88 s).
    if not watch.protect_rare:
        bite_timeout=min(bite_timeout,13.0)
    with _shared.timed('bite_wait'):
        cadence=_boost.BiteCadence(runtime,watch)
        bite=_shared.wait_for_bite(
            cadence,adapter,view,detector,food_vision, initial_frame=confirm.frame,
            bite_timeout=bite_timeout,duration_expired_fn=duration_expired_fn,
            network_guard=network_guard,check_escape=cadence.check,reset_escape=reset_escape)
    if runtime.stopped or isinstance(bite,_shared.BiteStopped):return CastStopped()
    if isinstance(bite,_shared.BiteNetworkFailed):return CastNetworkFailed(message=bite.message,frame=bite.frame)
    if isinstance(bite,_shared.BiteNetworkRecovered):return CastNetworkRecovered(frame=bite.frame)
    if isinstance(bite,_shared.BiteStamina):return CastStamina(frame=bite.frame)
    if isinstance(bite,_shared.BiteCancelled):
        watch.note('cancelled_idle',f"工具栏已恢复，未检测到咬钩（{task_time.monotonic()-watch.released:.1f} 秒），回到寻鱼。",detail=False)
        return CastMiss(frame=bite.frame if is_idle_hud(vision,bite.frame) else None,cause="bite_cancelled")
    if isinstance(bite,_shared.BiteDurationReached):
        if not bite.cast_cancelled:
            _recheck_before_retract(runtime,adapter,vision,view,detector,food_vision,network_guard,
                                    bite,watch,lambda:True)
        return CastStopped() if runtime.stopped else CastDurationReached()
    if isinstance(bite,(_shared.BiteEscaped,_shared.BiteTimeout)):
        # Only consider a skip once the native wait has fully elapsed. A late
        # hook at recheck always wins. The skip is never used on a live rod.
        if (isinstance(bite,_shared.BiteTimeout) and isinstance(watch,_boost.CastWatch)
                and not watch.protect_rare and not watch.ripple_seen and watch.frozen_since is None):
            watch.avoid_repeat=watch.recast_evidence.settled(task_time.monotonic()-watch.released)
        bite=_recheck_before_retract(runtime,adapter,vision,view,detector,food_vision,network_guard,
                                     bite,watch,duration_expired_fn)
        if not isinstance(bite,(_shared.BiteDetected,_shared.BiteEarlyDialogue)):return bite
    if runtime.stopped:return CastStopped()
    watch.bite_at=task_time.monotonic()
    elapsed=watch.bite_at-watch.released
    pauses=0
    dialog=None
    toasts=()
    if isinstance(bite,_shared.BiteEarlyDialogue):
        outcome='new_catch'
        dialog=bite.frame
    else:
        assert isinstance(bite,_shared.BiteDetected)
        source="，暗图复核" if watch.dim else ""
        if watch.dim:watch.counts['dim_hook']+=1
        runtime.log(f"第 {cast_idx} 竿检测到咬钩图标（scale={bite.hit.scale:.2f}{source}），自动收线。", detail=True)
        faults=[]
        dismiss=_shared.make_overlay_dismisser(runtime)
        with _shared.timed("reel"):
            result=run_reel_loop(adapter,vision,capture_frame=runtime.capture,sleep_fn=runtime.sleep,
                is_stopped=lambda:runtime.stopped,now_fn=task_time.monotonic,detect_dialogue=detector.detect,
                detect_reticle=detect_reticle,reel_timeout=reel_timeout,allow_background=False,
                red_line_bounds=policy.red_line_bounds,dismiss_blocking_popup=dismiss,
                check_network_disconnect=_shared.make_reel_network_checker(runtime,adapter,vision,network_guard,
                    on_fatal=faults.append,dismiss_overlay_fn=dismiss))
        if runtime.stopped or result.outcome=='stopped':return CastStopped()
        if result.outcome=='network_failed':return CastNetworkFailed(message=faults[-1] if faults else "连接中断")
        if result.outcome=='network_recovered':return CastNetworkRecovered()
        outcome,pauses=result.outcome,result.red_events
        dialog,toasts=result.dialogue_frame,result.catch_toast_frames
    with _shared.timed("settle"):
        settled=_shared.settle_catch_outcome(
            _SettlementLog(runtime,cast_idx,elapsed,watch.dim),vision,detector,reel_outcome=outcome,cast_idx=cast_idx,red_pauses=pauses,
            record_harvest=record_harvest,dialogue_frame=dialog,toast_frames=toasts,
            screenshot_dir=screenshot_dir,mask_screenshot_uid=mask_screenshot_uid,
            incomplete_reel_log_fmt=policy.incomplete_reel_log_fmt)
    return settled


def _fish_confirmed_target(
    runtime: Runtime,
    adapter: ForegroundInput,
    coastal_vision: CoastalVision,
    fishing_vision: FishingVision,
    detector: DialogueDetector,
    food_vision: FoodVision,
    adaptive_tracker: CoastalAdaptiveTracker,
    stop_ctrl: FishingStopController,
    network_guard: NetworkReconnectGuard,
    stats_tracker: FishingSessionTracker,
    harvest_counts: Counter[str],
    counters: _SessionCounters,
    skip_zones: list[SkipZone],
    *,
    target: FishShadow,
    target_frame: Frame,
    detect_fish: FishDetectorFn,
    segment_frame: Callable[[Frame], InlandSegResult | None] | None = None,
    detect_fish_with_water: Callable[[Frame, Frame | None], list[FishShadow]] | None = None,
    target_quality: str,
    verify_fish_before_release: bool,
    predictive_lead: bool,
    direct_first_move: bool = False,
    bite_timeout: float,
    reel_timeout: float,
    auto_eat: bool,
    record_harvest: bool,
    screenshot_dir: Path | None = None,
    mask_screenshot_uid: bool = True,
    footprints_vision: CollectionAssistVision | None,
    footprints_state: HudFootprintsClaimState,
    sampler: CoastalSampleCollector | None = None,
    cast_strategy_key: str = "",
    recast_used: bool = False,
    allow_route_retry: bool = False,
    cal_log_state: dict | None = None,
) -> _FishAttemptOutcome:
    """Run strict reticle aim -> cast -> bite wait -> reel -> settle for one confirmed inland fish."""
    exhausted_recoveries = 0
    cur_target = target
    cur_frame = target_frame

    def _timed_stop_pending() -> bool:
        return stop_ctrl.timed_stop() is not None

    def _retry_candidates(img: Frame) -> list[FishShadow]:
        return filter_castable_inland_fishes(
            detect_fish(img),
            target_quality=target_quality,
            skip_zones=skip_zones,
            now=task_time.monotonic(),
        )

    gold_tag = "金边高品质" if cur_target.is_gold else ""
    runtime.log(
        f"沿线发现并确认{gold_tag}鱼影（位置 {int(cur_target.cx)},{int(cur_target.cy)}，距 {int(cur_target.dist_to_player)}px），开始闭环瞄准抛竿。",
        detail=True,
    )

    while True:
        if _timed_stop_pending():
            counters.stop_reason = _timed_stop_label(stop_ctrl)
            return _FishAttemptOutcome("stop")

        ocean_side, cancel_dir = infer_cancel_hint(cur_target)
        optimized = isinstance(adaptive_tracker, _boost.PondTracker) and direct_first_move
        aim_start = task_time.monotonic()
        use_cached_gain = (optimized and callable(getattr(type(adaptive_tracker), "begin_flick", None))
                           and callable(getattr(type(adaptive_tracker), "finish_flick", None))
                           and isinstance(getattr(getattr(runtime, "frame_viewport", None), "content_size", None), tuple))
        local_query = cal_adapter = None
        has_v2_global = has_local_table = False
        if optimized:
            local_query, cal_adapter, has_v2_global, has_local_table = _boost.load_oizys_calibration(
                runtime, adaptive_tracker, log_once_state=cal_log_state,
            )
            if cal_adapter is not None and callable(getattr(adaptive_tracker, "start_aim_session", None)):
                adaptive_tracker.start_aim_session(cal_adapter)
            elif use_cached_gain:
                adaptive_tracker.begin_flick(runtime, "pond")
            adaptive_tracker.begin_cast()
        aim_res: AimResult | None = None
        try:
            aim_res = aim_and_cast_reticle(
                runtime,
                adapter,
                coastal_vision,
                fishing_vision,
                mode="strict",
                initial_target=cur_target,
                pond_segment=segment_frame if optimized else None,
                timeout_s=_boost.aim_budget(cur_target) if optimized else 4.5,
                ocean_side=ocean_side,
                cancel_direction=cancel_dir,
                target_quality=target_quality,
                fish_detector=detect_fish,
                tracker=adaptive_tracker,
                abort_check=(_boost.PondAimGuard(stop_ctrl, aim_start, is_gold=cur_target.is_gold, target=cur_target)
                             if optimized else lambda _frame, _ret: stop_ctrl.timed_stop()),
                verify_fish_before_release=verify_fish_before_release,
                predictive_lead=predictive_lead,
                direct_first_move=direct_first_move,
                unhide_upward_on_miss=True,
                local_gain=local_query,
                calibrated_v2=has_v2_global,
                has_local_table=has_local_table,
            )
        finally:
            if optimized:
                if cal_adapter is not None and getattr(adaptive_tracker, "has_active_trial", False):
                    if aim_res is None:
                        abort_fn = getattr(adaptive_tracker, "abort_aim_session", None)
                        if callable(abort_fn):
                            abort_fn()
                    else:
                        try:
                            adaptive_tracker.finish_flick(runtime, aim_res, max_gain=_boost._OIZYS_GAIN_MAX)
                        except TypeError:
                            adaptive_tracker.finish_flick(runtime, aim_res)
                elif use_cached_gain and aim_res is not None:
                    adaptive_tracker.finish_flick(runtime, aim_res)
                if aim_res is not None:
                    adaptive_tracker.finish_cast(aim_res, cur_target)
                    if counters.timings is not None and aim_res.status in ("cancelled", "hit_cast"):
                        counters.timings.add("aim" if aim_res.status == "hit_cast" else "cancel", aim_start)
        if aim_res.status == "stopped" or runtime.stopped:
            counters.stop_reason = "手动停止"
            return _FishAttemptOutcome("stopped")
        if aim_res.status == "cancelled" and aim_res.cancel_reason in ("duration_reached", "no_catch_reached"):
            counters.stop_reason = _timed_stop_label(stop_ctrl)
            return _FishAttemptOutcome("stop")
        if aim_res.status == "cancelled":
            counters.aim_cancels += 1
            reason = aim_res.cancel_reason or "timeout"
            counters.cancel_reasons[reason] += 1
            if sampler is not None:
                submit_aim_samples(
                    sampler,
                    aim_res,
                    pre_aim_frame=cur_frame,
                    target=cur_target,
                    extra_meta={"cast_strategy": cast_strategy_key or None},
                    miss_event="inland_reticle_miss",
                )
            if optimized and allow_route_retry and not recast_used and reason=="out_of_range":
                return _FishAttemptOutcome("retry_route",cancel_reason=reason)
            runtime.log(
                f"鱼塘鱼影瞄准未锁定实线（{reason}），已跳过该位置并继续沿白线巡逻。",
                detail=True,
            )
            if optimized:
                explanation={
                    'no_reticle':'未识别到抛竿落点',
                    'out_of_range':'目标超出可抛范围',
                    'red_stall':'红色落点连续无进展',
                    'timeout':'瞄准未能稳定锁定',
                    'on_target_miss':'落点保持虚线',
                    'target_lost':'鱼影已移出视野',
                }.get(reason,'未锁定鱼影')
                runtime.log(f"瞄准取消：{explanation}，用时 {task_time.monotonic()-aim_start:.1f} 秒，重新找鱼。")
            skip_ttl = SKIP_ZONE_OUT_OF_RANGE_TTL_S if reason == "out_of_range" else SKIP_ZONE_TTL_S
            skip_zones.append((cur_target.cx, cur_target.cy, task_time.monotonic() + skip_ttl))
            return _FishAttemptOutcome("cancelled", cancel_reason=reason)

        loop_outcome: CastReelOutcome
        if aim_res.status == "stamina":
            loop_outcome = CastStamina(frame=aim_res.frame)
        else:
            check_escape, reset_escape = _make_inland_escape_checker(
                detect_fish,
                aim_res.drop_xy,
                segment_frame=segment_frame,
                detect_fish_with_water=detect_fish_with_water,
                runtime=runtime,
                vision=fishing_vision,cast_idx=counters.casts+1,metrics=counters.timings,
                rescue=getattr(getattr(detect_fish,"__self__",None),"rescue_shadow",None),
            )
            check_escape.protect_rare = (not optimized or cur_target.is_gold or target_quality=="gold_only")
            landing_start = task_time.monotonic()
            finish_line = finish_cast_and_reel if optimized else _shared.finish_cast_and_reel
            loop_outcome = finish_line(
                runtime,
                adapter,
                fishing_vision,
                detector,
                food_vision,
                policy=_INLAND_CAST_REEL_POLICY,
                bite_timeout=bite_timeout,
                reel_timeout=reel_timeout,
                record_harvest=record_harvest,
                cast_idx=counters.casts + 1,
                screenshot_dir=screenshot_dir,
                mask_screenshot_uid=mask_screenshot_uid,
                detect_reticle=(
                    (lambda img: detect_runtime_reticle(coastal_vision, runtime, img))
                    if coastal_vision.reticle_ready
                    else None
                ),
                duration_expired_fn=_timed_stop_pending,
                network_guard=network_guard,
                check_escape=check_escape,
                reset_escape=reset_escape,
            )
            if counters.timings is not None:
                if check_escape.bite_at is not None:
                    counters.timings.seconds["until_bite"]+=max(0.,check_escape.bite_at-landing_start)
                    counters.timings.n["until_bite"]+=1
                if isinstance(loop_outcome, CastCaught):
                    counters.timings.add("landing",landing_start)
                elif isinstance(loop_outcome,(CastMiss,CastEscaped)):
                    counters.timings.add("miss",landing_start)

        if isinstance(loop_outcome, CastStopped) or (runtime.stopped and not isinstance(loop_outcome, CastCaught)):
            counters.stop_reason = "手动停止"
            return _FishAttemptOutcome("stopped")
        if isinstance(loop_outcome, CastNetworkFailed):
            counters.stop_reason = loop_outcome.message
            return _FishAttemptOutcome("network_failed")
        if isinstance(loop_outcome, CastNetworkRecovered):
            return _FishAttemptOutcome("network_recovered")
        if isinstance(loop_outcome, CastDurationReached):
            counters.stop_reason = _timed_stop_label(stop_ctrl)
            return _FishAttemptOutcome("stop")

        if isinstance(loop_outcome, CastStamina):
            eat_res = try_fallback_eat(
                runtime,
                food_vision,
                loop_outcome.frame if loop_outcome.frame is not None else cur_frame,
                auto_eat=auto_eat,
                exhausted_recoveries=exhausted_recoveries,
                reason="抛竿时检测到角色没有力气",
                mode=_INLAND_MODE_CONFIG,
                fishing_vision=fishing_vision,
                adapter=adapter,
                dialogue_detector=detector,
            )
            exhausted_recoveries = eat_res.next_recoveries
            if isinstance(eat_res, FallbackEatStopped) or runtime.stopped:
                counters.stop_reason = "手动停止"
                return _FishAttemptOutcome("stopped")
            if isinstance(eat_res, (FallbackEatBlocked, FallbackEatUnconfirmed)):
                if isinstance(eat_res, FallbackEatUnconfirmed):
                    runtime.log(f"进食后未能确认体力恢复，{_INLAND_MODE_CONFIG.mode_label}安全停止。")
                counters.stop_reason = "体力耗尽"
                return _FishAttemptOutcome("stop")
            counters.eats += eat_res.eaten
            counters.post_eat_grace_until = task_time.monotonic() + 5.0
            runtime.log("体力已恢复，原地重新确认刚才的鱼影。", detail=True)
            refreshed = reacquire_nearby_fish(runtime, cur_target, _retry_candidates)
            if refreshed is None:
                return _FishAttemptOutcome("miss")
            cur_target, cur_frame = refreshed
            continue

        counters.casts += 1
        if isinstance(loop_outcome, CastCaught):
            counters.catches += 1
            stop_ctrl.note_catch()
            if sampler is not None:
                submit_aim_samples(
                    sampler,
                    aim_res,
                    pre_aim_frame=cur_frame,
                    target=cur_target,
                    bite_outcome="new_catch" if loop_outcome.is_new else "caught",
                    catch_name=loop_outcome.name,
                    catch_rarity=loop_outcome.rarity,
                    catch_badge_bgr=loop_outcome.badge_bgr,
                    extra_meta={"cast_strategy": cast_strategy_key or None},
                    miss_event="inland_reticle_miss",
                )
            if record_harvest and loop_outcome.name:
                harvest_counts[loop_outcome.name] += 1
            if cur_target.is_gold:
                counters.gold_catches += 1
            if loop_outcome.is_new:
                counters.new_catches += 1
            _pond_confirm_account(stats_tracker, runtime, before_write=True)
            stats_tracker.record_catch(
                loop_outcome.name,
                is_gold=cur_target.is_gold,
                rarity=loop_outcome.rarity,
                is_radiant=loop_outcome.is_radiant,
                is_new=loop_outcome.is_new,
                casts=counters.casts,
                eats=counters.eats,
                timeouts=counters.misses,
            )
            if optimized and counters.catches%20==0 and not runtime.stopped:
                active=stop_ctrl.elapsed_seconds()
                if active>0.:
                    runtime.log(f"鱼塘钓鱼进度：已钓获 {counters.catches} 条，抛竿 {counters.casts} 次，"
                                f"有效巡逻 {active/60:.1f} 分钟，折合 {3600*counters.catches/active:.1f} 条/小时。")
            if loop_outcome.stopped or runtime.stopped:
                counters.stop_reason = "手动停止"
                return _FishAttemptOutcome("stopped")
            if (footprints_vision is not None and not runtime.stopped and not
                    (optimized and footprints_state.is_scheduled_mode)):
                # Scheduled claims are checked in the outer loop. Do not capture a
                # full frame for a clock-only check after every catch.
                cap = runtime.capture()
                if cap is not None:
                    acct: object = getattr(stats_tracker, "account_key", None)
                    fp_account = acct if (isinstance(acct, str) and acct and acct != "default") else None
                    maybe_claim_hud_footprints(
                        runtime,
                        cap,
                        footprints_vision,
                        footprints_state,
                        adapter=adapter,
                        now_fn=task_time.monotonic,
                        account_key=fp_account,
                    )
            return _FishAttemptOutcome("caught")

        if isinstance(loop_outcome, CastEscaped):
            counters.escaped += 1
            bite_out_tag = "escaped"
        else:
            counters.misses += 1
            bite_out_tag = "miss"
        # 补抛可能紧接着开始，先保存本竿结果，避免等到下一次钓获才更新。
        _pond_confirm_account(stats_tracker, runtime, frame=cur_frame, before_write=True)
        stats_tracker.sync(
            casts=counters.casts, eats=counters.eats,
            escaped=counters.escaped, timeouts=counters.misses,
        )
        stats_tracker.flush(force=True)
        if sampler is not None:
            submit_aim_samples(
                sampler,
                aim_res,
                pre_aim_frame=cur_frame,
                target=cur_target,
                bite_outcome=bite_out_tag,
                extra_meta={"cast_strategy": cast_strategy_key or None},
                miss_event="inland_reticle_miss",
            )
        if optimized and isinstance(loop_outcome,CastMiss) and (
            loop_outcome.cause in {"overlay_after_cast","retract_unconfirmed","rod_unconfirmed"}
            or loop_outcome.after_bite
        ):
            return _FishAttemptOutcome("unsettled")
        if (
            not recast_used
            and not _timed_stop_pending()
            and loop_outcome.frame is not None
            and not getattr(loop_outcome,"after_bite",False)
            and not runtime.stopped
        ):
            refreshed = reacquire_nearby_fish(
                runtime,
                cur_target,
                _retry_candidates,
                first_frame=None if optimized else loop_outcome.frame,
                search_radius_px=RECAST_SEARCH_RADIUS_PX,
            )
            if refreshed is not None and optimized:
                retry_fish,retry_frame=refreshed
                retry_seg=segment_frame(retry_frame) if segment_frame is not None else None
                retry_wm=retry_seg.water_mask if retry_seg is not None and retry_seg.water_px>=2000 else None
                if (not is_idle_hud(fishing_vision,retry_frame) or is_cast_line_active(fishing_vision,retry_frame)
                    or is_map_overlay_frame(retry_frame) or has_fishing_blocking_popup_cue(retry_frame)):
                    runtime.log("补抛前复核：鱼竿或界面尚未恢复空闲，暂不补抛。")
                    return _FishAttemptOutcome("unsettled")
                if (is_fish_separated_by_land_barrier(retry_fish,retry_wm)
                    or not is_ready_to_cast_inland(retry_fish,water_mask=retry_wm)):
                    refreshed=None
            if (refreshed is not None and optimized and isinstance(loop_outcome,CastMiss)
                    and loop_outcome.cause=="bite_timeout" and not cur_target.is_gold
                    and target_quality!="gold_only" and not refreshed[0].is_gold
                    and getattr(check_escape,"avoid_repeat",False) is True
                    and math.hypot(refreshed[0].cx-cur_target.cx,refreshed[0].cy-cur_target.cy)<=95.):
                if counters.timings is not None:counters.timings.n["same_timeout"]+=1
                runtime.log("同一落点超时，长时间无新水纹且鱼影停留原位，沿线换点。",detail=False)
                refreshed=None
            if refreshed is not None and not runtime.stopped and not _timed_stop_pending():
                recast_used = True
                runtime.log("鱼影游离落点，收竿后原地快速补抛一次。" if isinstance(loop_outcome,CastEscaped)
                            else "已确认鱼竿空闲和附近鱼影，原地补抛一次。",detail=not optimized)
                cur_target, cur_frame = refreshed
                continue
        skip_zones.append((cur_target.cx, cur_target.cy, task_time.monotonic() + SKIP_ZONE_TTL_S))
        return _FishAttemptOutcome("miss")


def _dismiss_stuck_map_overlay(runtime: Runtime, frame: Frame) -> bool:
    """Close an accidentally lingering `M` world map safely: press `M` first, click close only if OCR re-confirms."""
    if not is_map_overlay_frame(frame):
        return False
    from maapetit.agent.navigation.beacon_nav import MAP_CLOSE_PT, VK_M, _is_map_open

    if not _is_map_open(runtime, frame):
        return False
    runtime.log("检测到 M 地图意外滞留（OCR 二次确认），优先按 M 键关闭恢复巡逻。", detail=True)
    runtime.press_key(VK_M, post_delay=0.38)
    if not runtime.stopped:
        after_m = runtime.capture()
        if after_m is not None and _is_map_open(runtime, after_m):
            runtime.click(MAP_CLOSE_PT[0], MAP_CLOSE_PT[1], post_delay=0.32)
    return True


def _is_blurred_rod_occluded(f_vision: FishingVision, frame: Frame) -> bool:
    """Detect translucent/blurred modals (e.g. monthly/season card) where Tab stays visible while the rod icon disappears."""
    return (
        bool(getattr(f_vision, "tool_tab_ready", False))
        and bool(getattr(f_vision, "rod_action_ready", False))
        and f_vision.is_tool_visible(frame)
        and not f_vision.is_fishing_rod_equipped(frame)
    )


def _reset_patrol_after_overlay(
    patrol: _ContinuousLinePatrol,
    popup_state: _PatrolPopupState,
) -> None:
    patrol.missing_ticks = 0
    patrol.dead_end_ticks = 0
    popup_state.consecutive_skip_ticks = 0
    popup_state.dialogue_recovery_failures = 0
    popup_state.blurred_rod_occluded_streak = 0
    popup_state.hidden_hud_miss_streak = 0
    popup_state.hidden_hud_diag_logged = False
    popup_state.retract_attempts = 0


def _recover_stuck_hidden_hud(
    runtime: Runtime,
    adapter: ForegroundInput,
    patrol: _ContinuousLinePatrol,
    frame: Frame,
    *,
    f_vision: FishingVision,
    net_guard: NetworkReconnectGuard,
    counters: _SessionCounters,
    skip_zones: list[SkipZone],
    state: _PatrolPopupState,
    include_blurred_occlusion: bool = False,
) -> tuple[
    Literal["continue", "stopped", "rod_equip_failed", "network_disconnected", "overlay_blocked"],
    Frame,
]:
    """Run force-OCR network check + full-screen unknown-overlay recovery, converging to `overlay_blocked` on failure."""
    state.hidden_hud_diag_logged = True
    fallback_net = net_guard.check_and_recover(
        runtime,
        frame,
        fishing_vision=f_vision,
        adapter=adapter,
        force_ocr=True,
        dismiss_overlay_fn=lambda img: bool(
            dismiss_fishing_blocking_popup(
                runtime, img, defer_monthly_card_with_skip=True
            )[0]
        ),
    )
    match fallback_net:
        case NetworkFatal(message=msg):
            counters.stop_reason = msg
            counters.telemetry_stop_reason = "network_disconnected"
            return ("network_disconnected", frame)
        case NetworkStopped():
            counters.stop_reason = "手动停止"
            return ("stopped", frame)
        case NetworkRecovered() | NetworkOk() if runtime.stopped:
            counters.stop_reason = "手动停止"
            return ("stopped", frame)
        case NetworkRecovered():
            if not ensure_fishing_rod_equipped(runtime, adapter, f_vision):
                return ("rod_equip_failed", frame)
            patrol.restore_pitch_quick(runtime, adapter)
            _reset_patrol_after_overlay(patrol, state)
            skip_zones.clear()
            return ("continue", frame)
        case NetworkOk():
            pass
        case _ as unreachable:
            assert_never(unreachable)
    if callable(getattr(runtime, "diagnostic", None)):
        runtime.diagnostic("inland_hidden_hud_stuck", "主界面工具栏持续被未知界面遮挡")
    recovered = recover_unknown_fishing_overlay(
        runtime,
        frame,
        is_blocked=lambda img: (
            not is_cast_line_active(f_vision, img)
            and (
                not is_idle_hud(f_vision, img)
                or (include_blurred_occlusion and _is_blurred_rod_occluded(f_vision, img))
            )
        ),
    )
    if runtime.stopped:
        counters.stop_reason = "手动停止"
        return ("stopped", frame)
    if not recovered:
        counters.stop_reason = "页面被阻挡,无法继续运行"
        counters.telemetry_stop_reason = "overlay_blocked"
        runtime.log(counters.stop_reason)
        return ("overlay_blocked", frame)
    patrol.restore_pitch_quick(runtime, adapter)
    _reset_patrol_after_overlay(patrol, state)
    runtime.log("界面已恢复，继续鱼塘巡逻。", detail=True)
    after_rec = runtime.capture()
    return ("continue", after_rec if after_rec is not None else frame)


def _clear_startup_blocking_popup(
    runtime: Runtime,
    f_vision: FishingVision,
    *,
    allow_blurred_rod_hint: bool = False,
) -> bool:
    """Clear incoming calls, stuck map, or daily card/guide popups before startup scan or rod-equip retry."""
    if runtime.stopped or not callable(getattr(runtime, "capture", None)):
        return False
    init_frame = runtime.capture()
    if init_frame is None:
        return False
    cleared_any = False

    call_xy = detect_incoming_call_popup(init_frame)
    if call_xy is not None and not runtime.stopped:
        runtime.log("寻线前检测到友邻来电，挂断后重新获取游戏画面。")
        runtime.click(call_xy[0], call_xy[1], post_delay=0.45, hold_alt=True)
        if runtime.stopped:
            return True
        cleared_any = True
        nxt = runtime.capture()
        if nxt is not None:
            init_frame = nxt

    if _dismiss_stuck_map_overlay(runtime, init_frame):
        if runtime.stopped:
            return True
        cleared_any = True
        nxt = runtime.capture()
        if nxt is not None:
            init_frame = nxt

    hud_checkable = bool(getattr(f_vision, "tool_tab_ready", False)) or bool(
        getattr(f_vision, "rod_action_ready", False)
    )
    blurred_hint = allow_blurred_rod_hint and _is_blurred_rod_occluded(f_vision, init_frame)
    if (
        has_fishing_blocking_popup_cue(init_frame)
        or (hud_checkable and not is_idle_hud(f_vision, init_frame))
        or blurred_hint
    ):
        cleared, refreshed = dismiss_fishing_blocking_popup(
            runtime, init_frame, defer_monthly_card_with_skip=True
        )
        latest = refreshed if refreshed is not None else init_frame
        if runtime.stopped:
            return True
        if cleared:
            return True
        still_blocked = hud_checkable and (
            not is_idle_hud(f_vision, latest)
            or (allow_blurred_rod_hint and _is_blurred_rod_occluded(f_vision, latest))
        )
        if still_blocked and not is_cast_line_active(f_vision, latest):
            recovered = recover_unknown_fishing_overlay(
                runtime,
                latest,
                is_blocked=lambda img: (
                    not is_cast_line_active(f_vision, img)
                    and (
                        not is_idle_hud(f_vision, img)
                        or (allow_blurred_rod_hint and _is_blurred_rod_occluded(f_vision, img))
                    )
                ),
            )
            if recovered:
                return True
    return cleared_any


def _guard_patrol_frame(
    runtime: Runtime,
    adapter: ForegroundInput,
    patrol: _ContinuousLinePatrol,
    frame: Frame,
    *,
    f_vision: FishingVision,
    fd_vision: FoodVision,
    detector: DialogueDetector,
    net_guard: NetworkReconnectGuard,
    counters: _SessionCounters,
    skip_zones: list[SkipZone],
    auto_eat: bool,
    popup_state: _PatrolPopupState | None = None,
) -> tuple[
    Literal["ok", "continue", "stop", "stopped", "rod_equip_failed", "network_disconnected", "overlay_blocked"],
    Frame,
]:
    """Handle network reconnect, dialogue/popups, vitality limit, and stamina checks on one patrol frame."""
    state = popup_state if popup_state is not None else _PatrolPopupState()

    net_res = check_network_guard(net_guard, runtime, frame, f_vision, adapter)
    match net_res:
        case NetworkOk():
            pass
        case NetworkRecovered():
            patrol.stop_walk(adapter)
            if not ensure_fishing_rod_equipped(runtime, adapter, f_vision):
                return ("rod_equip_failed", frame)
            patrol.restore_pitch_quick(runtime, adapter)
            _reset_patrol_after_overlay(patrol, state)
            skip_zones.clear()
            return ("continue", frame)
        case NetworkFatal(message=msg):
            counters.stop_reason = msg
            counters.telemetry_stop_reason = "network_disconnected"
            return ("network_disconnected", frame)
        case NetworkStopped():
            counters.stop_reason = "手动停止"
            return ("stopped", frame)
        case _ as unreachable:
            assert_never(unreachable)

    now = task_time.monotonic()
    hud_checkable = f_vision.tool_tab_ready or f_vision.rod_action_ready
    d_hit = detector.detect(frame)
    if d_hit is not None:
        patrol.stop_walk(adapter)
        patrol.sync_sprint(runtime, adapter, frame, now, want=False)
        if d_hit.kind == "choice" and dismiss_overeat_confirm(runtime, frame):
            _reset_patrol_after_overlay(patrol, state)
            refreshed = runtime.capture()
            return ("continue", refreshed if refreshed is not None else frame)
        state.consecutive_skip_ticks += 1
        if state.consecutive_skip_ticks >= 3 and state.consecutive_skip_ticks % 3 == 0:
            # Throttled every 3rd skip tick: if repeated skip keys didn't clear the overlay
            # (e.g. warm-colored monthly/season card modal falsely matching DialogueDetector),
            # attempt full blocking-popup dismissal instead of looping the skip key forever.
            cleared_d, after_d = dismiss_fishing_blocking_popup(
                runtime, frame, defer_monthly_card_with_skip=True
            )
            after_frame = after_d if after_d is not None else frame
            if runtime.stopped:
                counters.stop_reason = "手动停止"
                return ("stopped", after_frame)
            if cleared_d:
                _reset_patrol_after_overlay(patrol, state)
                patrol.restore_pitch_quick(runtime, adapter)
                return ("continue", after_frame)
            if (
                state.consecutive_skip_ticks >= 6
                and state.consecutive_skip_ticks % 6 == 0
                and hud_checkable
                and (
                    not is_idle_hud(f_vision, after_frame)
                    or _is_blurred_rod_occluded(f_vision, after_frame)
                )
                and not is_cast_line_active(f_vision, after_frame)
            ):
                if state.dialogue_recovery_failures >= 1:
                    # 2nd consecutive full-screen recovery failure (12 skip ticks with HUD still
                    # blocked): run force-OCR network check + final recovery and converge to
                    # `overlay_blocked` so unrecoverable risky modals never loop `skip` forever.
                    return _recover_stuck_hidden_hud(
                        runtime,
                        adapter,
                        patrol,
                        after_frame,
                        f_vision=f_vision,
                        net_guard=net_guard,
                        counters=counters,
                        skip_zones=skip_zones,
                        state=state,
                        include_blurred_occlusion=True,
                    )
                recovered_d = recover_unknown_fishing_overlay(
                    runtime,
                    after_frame,
                    is_blocked=lambda img: (
                        not is_cast_line_active(f_vision, img)
                        and (
                            not is_idle_hud(f_vision, img)
                            or _is_blurred_rod_occluded(f_vision, img)
                        )
                    ),
                )
                if runtime.stopped:
                    counters.stop_reason = "手动停止"
                    return ("stopped", after_frame)
                if recovered_d:
                    _reset_patrol_after_overlay(patrol, state)
                    patrol.restore_pitch_quick(runtime, adapter)
                    runtime.log("界面已恢复，继续鱼塘巡逻。", detail=True)
                    refreshed = runtime.capture()
                    return ("continue", refreshed if refreshed is not None else after_frame)
                state.dialogue_recovery_failures += 1
        runtime.press_key("skip", post_delay=0.45)
        refreshed = runtime.capture()
        return ("continue", refreshed if refreshed is not None else frame)
    state.consecutive_skip_ticks = 0
    state.dialogue_recovery_failures = 0

    # Auto-dismiss top-right incoming friend-call capsule (1.5s throttled, <0.1ms OpenCV).
    if (now - state.last_incoming_call_check_at) >= 1.5:
        state.last_incoming_call_check_at = now
        call_xy = detect_incoming_call_popup(frame)
        if call_xy is not None:
            patrol.stop_walk(adapter)
            patrol.sync_sprint(runtime, adapter, frame, now, want=False)
            runtime.log("检测到右上角「友邻来电」弹窗，自动按住 Alt 点击挂断恢复巡逻。")
            runtime.click(call_xy[0], call_xy[1], post_delay=0.45, hold_alt=True)
            if runtime.stopped:
                counters.stop_reason = "手动停止"
                return ("stopped", frame)
            patrol.restore_pitch_quick(runtime, adapter)
            _reset_patrol_after_overlay(patrol, state)
            refreshed = runtime.capture()
            return ("continue", refreshed if refreshed is not None else frame)

    # Guard against blocking popups (06:00 monthly/season card, stacked guide, reward, friend
    # summary, overeat confirm) or lingering cast line BEFORE checking hunger HUD / white line.
    popup_hint = now >= state.next_social_popup_check_at and has_fishing_blocking_popup_cue(frame)
    if _is_blurred_rod_occluded(f_vision, frame):
        state.blurred_rod_occluded_streak += 1
    else:
        state.blurred_rod_occluded_streak = 0
    blurred_modal_hint = state.blurred_rod_occluded_streak >= 4

    if (hud_checkable and not is_idle_hud(f_vision, frame)) or popup_hint or blurred_modal_hint:
        patrol.sync_sprint(runtime, adapter, frame, now, want=False)
        patrol.stop_walk(adapter)
        runtime.sleep(0.22)
        if runtime.stopped:
            counters.stop_reason = "手动停止"
            return ("stopped", frame)
        rechk = runtime.capture()
        if rechk is None:
            return ("continue", frame)
        if _dismiss_stuck_map_overlay(runtime, rechk):
            _reset_patrol_after_overlay(patrol, state)
            return ("continue", rechk)
        if detector.detect(rechk) is not None:
            return ("continue", rechk)
        rechk_popup = now >= state.next_social_popup_check_at and has_fishing_blocking_popup_cue(rechk)
        if (hud_checkable and not is_idle_hud(f_vision, rechk)) or rechk_popup or blurred_modal_hint:
            cleared, refreshed = dismiss_fishing_blocking_popup(
                runtime, rechk, defer_monthly_card_with_skip=True
            )
            if refreshed is not None:
                rechk = refreshed
            if runtime.stopped:
                counters.stop_reason = "手动停止"
                return ("stopped", rechk)
            if cleared:
                patrol.restore_pitch_quick(runtime, adapter)
                _reset_patrol_after_overlay(patrol, state)
                return ("continue", rechk)
            if popup_hint or rechk_popup:
                state.next_social_popup_check_at = task_time.monotonic() + 5.0

            if not hud_checkable or is_idle_hud(f_vision, rechk):
                # Translucent/blurred modal (e.g. stacked Skip guide over monthly/season card)
                # where Tab stays visible while the rod icon disappears: try bounded full-screen
                # recovery without false-aborting if the player simply unequipped the rod.
                if (
                    hud_checkable
                    and blurred_modal_hint
                    and _is_blurred_rod_occluded(f_vision, rechk)
                    and now >= state.next_blurred_recovery_at
                ):
                    recovered_blur = recover_unknown_fishing_overlay(
                        runtime,
                        rechk,
                        is_blocked=lambda img: (
                            not is_cast_line_active(f_vision, img)
                            and (
                                not is_idle_hud(f_vision, img)
                                or _is_blurred_rod_occluded(f_vision, img)
                            )
                        ),
                    )
                    if runtime.stopped:
                        counters.stop_reason = "手动停止"
                        return ("stopped", rechk)
                    if recovered_blur:
                        patrol.restore_pitch_quick(runtime, adapter)
                        _reset_patrol_after_overlay(patrol, state)
                        runtime.log("界面已恢复，继续鱼塘巡逻。", detail=True)
                        after_rec = runtime.capture()
                        return ("continue", after_rec if after_rec is not None else rechk)
                    state.next_blurred_recovery_at = task_time.monotonic() + 8.0
                state.hidden_hud_miss_streak = 0
                state.hidden_hud_diag_logged = False
                state.blurred_rod_occluded_streak = 0
                counters.hud_recheck_false_stops+=1
                frame = rechk
            elif not is_cast_line_active(f_vision, rechk):
                state.hidden_hud_miss_streak += 1
                if state.hidden_hud_miss_streak == 12 and not state.hidden_hud_diag_logged:
                    return _recover_stuck_hidden_hud(
                        runtime,
                        adapter,
                        patrol,
                        rechk,
                        f_vision=f_vision,
                        net_guard=net_guard,
                        counters=counters,
                        skip_zones=skip_zones,
                        state=state,
                    )
                runtime.sleep(0.25)
                return ("continue", rechk)
            else:
                state.hidden_hud_miss_streak = 0
                state.retract_attempts += 1
                runtime.log("复核到鱼线仍在水中，先收竿再继续巡逻。", detail=True)
                retracted = retract_cast_and_wait(
                    runtime, adapter, f_vision, timeout_s=2.6, retries=1
                )
                if retracted:
                    state.retract_attempts = 0
                elif state.retract_attempts >= 2:
                    runtime.sleep(.28)
                    if runtime.stopped:
                        return ("stopped",rechk)
                    final_hud=runtime.capture()
                    if final_hud is None or not is_idle_hud(f_vision,final_hud):
                        counters.stop_reason="连续收竿后未恢复空闲，已停止重复点按"
                        runtime.log(f"鱼塘自动钓鱼：{counters.stop_reason}。")
                        return ("stop",rechk)
                    state.retract_attempts=0
                return ("continue", rechk)
        else:
            state.retract_attempts = 0
            state.hidden_hud_miss_streak = 0
            state.hidden_hud_diag_logged = False
            state.blurred_rod_occluded_streak = 0
            counters.hud_recheck_false_stops+=1
            frame = rechk
    else:
        state.retract_attempts = 0
        state.hidden_hud_miss_streak = 0
        state.hidden_hud_diag_logged = False

    # Visual pre-gate + periodic safety heartbeat for center vitality toast OCR.
    now_check=task_time.monotonic()
    since_vitality=now_check-state.last_vitality_check_at
    if state.last_vitality_check_at < 0.0 or counters.timings is None:
        read_vitality=True
    elif since_vitality >= 30.0:
        read_vitality=True
    elif since_vitality >= 0.45 and _boost.center_toast_cue(frame):
        read_vitality=True
    else:
        read_vitality=False
        counters.timings.n["ocr_skipped"]+=1
    if read_vitality:
        state.last_vitality_check_at=now_check
    if read_vitality and (
        runtime.find_text(
            MULTIPLAYER_VITALITY_EXHAUSTED_KEYWORDS,
            roi=CENTER_TOAST_ROI,
            frame=frame,
            ignore_case=True,
        )
        is not None
    ):
        counters.stop_reason = "联机生机值已耗尽"
        runtime.log("检测到「联机生机值已耗尽」提示，鱼塘自动钓鱼安全停止。")
        return ("stop", frame)

    # 与海岸巡逻一致，忽略进食动画尾部短暂重现的 0；抛竿时的体力不足提示仍正常处理。
    if task_time.monotonic() < counters.post_eat_grace_until:
        return ("ok", frame)
    stam = ensure_stamina(
        runtime,
        adapter,
        fd_vision,
        frame,
        auto_eat=auto_eat,
        mode=_INLAND_MODE_CONFIG,
        fishing_vision=f_vision,
        dialogue_detector=detector,
    )
    if isinstance(stam, StaminaExhausted):
        patrol.stop_walk(adapter)
        if runtime.stopped:
            counters.stop_reason = "手动停止"
            return ("stopped", stam.frame)
        counters.stop_reason = "体力耗尽"
        return ("stop", frame)
    # 即使未消耗食物（例如取消过饱确认），ensure_stamina 也已释放前进键。
    if stam.released:
        patrol.walking = False
        patrol._clear_stride()
        counters.post_eat_grace_until = task_time.monotonic() + 5.0
    counters.eats += stam.eats_added
    return ("ok", stam.frame)



def _face_pond_tap(
    runtime: Runtime,
    adapter: ForegroundInput,
    target: FishShadow,
    water_mask: Frame | None,
    *,
    detect_fish: FishDetectorFn,
    target_quality: str,
    skip_zones: list[SkipZone],
    cur_frame: Frame,
    timings=None,
) -> tuple[FishShadow, Frame]:
    """Turn character briefly toward the pond water before casting when shore approach was skipped."""
    keys = _choose_shore_approach_keys(target, water_mask=water_mask)
    if not keys:
        return target, cur_frame
    _hold_keys_pulse(adapter, keys, 0.085)
    runtime.sleep(0.028)
    if runtime.stopped:
        return target, cur_frame
    cap = runtime.capture()
    if cap is None:
        return target, cur_frame
    if timings is not None:
        timings.n["face_tap"] += 1
    cands = filter_castable_inland_fishes(
        detect_fish(cap),
        target_quality=target_quality,
        skip_zones=skip_zones,
        now=task_time.monotonic(),
    )
    best = None
    best_d = 145.0
    for c in cands:
        if target_quality == "gold_only" and not c.is_gold:
            continue
        d = math.hypot(c.cx - target.cx, c.cy - target.cy)
        if d < best_d:
            best_d = d
            best = c
    return (best if best is not None else target), cap

def _run_confirmed_school_session(
    runtime: Runtime,
    adapter: ForegroundInput,
    patrol: _ContinuousLinePatrol,
    *,
    initial_target: FishShadow,
    initial_frame: Frame,
    water_mask: Frame | None,
    approach_shore: bool,
    segment_frame: Callable[[Frame], InlandSegResult | None],
    plan_frame: Callable[[Frame], LineContour2DPlan],
    detect_fish: FishDetectorFn,
    detect_fish_with_water: Callable[[Frame, Frame | None], list[FishShadow]],
    c_vision: CoastalVision,
    f_vision: FishingVision,
    detector: DialogueDetector,
    fd_vision: FoodVision,
    adaptive_tracker: CoastalAdaptiveTracker,
    stop_ctrl: FishingStopController,
    net_guard: NetworkReconnectGuard,
    tracker: FishingSessionTracker,
    harvest_counts: Counter[str],
    counters: _SessionCounters,
    skip_zones: list[SkipZone],
    target_quality: str,
    verify_fish_before_release: bool,
    predictive_lead: bool,
    direct_first_move: bool = False,
    bite_timeout: float,
    reel_timeout: float,
    auto_eat: bool,
    record_harvest: bool,
    screenshot_dir: Path | None = None,
    mask_screenshot_uid: bool = True,
    footprints_vision: CollectionAssistVision | None,
    footprints_state: HudFootprintsClaimState,
    sampler: CoastalSampleCollector | None = None,
    cast_strategy_key: str = "",
    bank_plan=None,
    cal_log_state: dict | None = None,
) -> tuple[Literal["continue", "stop", "stopped", "network_disconnected", "rod_equip_failed"], float]:
    """Approach shoreline air-wall, chain catches in the same pond, then step back onto the white line."""
    cur_target, cur_frame = initial_target, initial_frame
    approach_res: _ShoreApproachResult | None = None
    next_skip_until = 0.0

    fast = counters.timings is not None
    history=getattr(adaptive_tracker,"history",None) if fast else None
    counters.recovery=None
    retrying_range = counters.range_retry is not None
    counters.range_retry = None
    def return_to_route(approach):
        start = task_time.monotonic()
        aligned=_return_to_white_line(runtime, adapter, approach, plan_line_fn=plan_frame, skip_zones=skip_zones, timings=counters.timings)
        if fast and approach.moved_pulses:
            counters.timings.add("back", start)
        return aligned

    direct_bank_skipped_approach = False
    if (fast and approach_shore and not retrying_range and target_quality!="gold_only"
            and isinstance(adaptive_tracker,_boost.PondTracker) and not adaptive_tracker.failures
            and _direct_bank_cast(cur_target,water_mask,
                _measure_shore_distance_px((cur_target.cx,cur_target.cy),water_mask))):
        counters.timings.n["direct_bank"]+=1
        approach_shore=False
        direct_bank_skipped_approach = True
    if approach_shore:
        started_bank = task_time.monotonic()
        approach_res = _approach_shore_airwall(
            runtime,
            adapter,
            cur_target,
            cur_frame,
            detect_fish=detect_fish,
            plan_line_fn=plan_frame,
            target_quality=target_quality,
            skip_zones=skip_zones,
            water_mask=water_mask,
            segment_frame=segment_frame,
            fast=fast,
            bank_memory=counters.bank_memory if fast and not retrying_range else None,
            bank_plan=bank_plan,
            timings=counters.timings,
        )
        if fast and approach_res.keys:
            counters.timings.add("bank", started_bank)
        if runtime.stopped:
            counters.stop_reason = "手动停止"
            return ("stopped", next_skip_until)
        if fast and not approach_res.keys:
            post_water = water_mask
        else:
            post_seg = getattr(approach_res,"settled_seg",None)
            if post_seg is None:
                post_seg = segment_frame(approach_res.frame)
            elif fast:
                counters.timings.n["bank_seg_saved"]+=1
            post_water = post_seg.water_mask if (post_seg is not None and post_seg.water_px >= 2000) else None
        if (approach_res.target is None
                or (fast and not approach_res.target.is_gold and approach_res.target.dist_to_player>520)
                or is_fish_separated_by_land_barrier(approach_res.target, post_water)):
            if fast:
                counters.timings.n["bank_miss"]+=1
            # A reliable ground offset lets us skip just the failed spot. With no
            # geometric evidence keep the original full cooldown, including all turns.
            localized=(fast and approach_res.target is None and approach_res.moved_pulses>0
                and post_water is not None and np.count_nonzero(post_water)>=10000
                and math.hypot(approach_res.cum_dx,approach_res.cum_dy)>=15.)
            if localized:
                px=initial_target.cx+approach_res.cum_dx
                py=initial_target.cy+approach_res.cum_dy
                localized=0<=px<post_water.shape[1] and 0<=py<post_water.shape[0] and bool(post_water[int(py),int(px)])
                if localized:
                    skip_zones.append((px,py,task_time.monotonic()+2.0))
            if fast and approach_res.keys:
                counters.bank_memory.pop(approach_res.keys,None)
            stationary_loss=bool(fast and approach_res.target is None and getattr(approach_res,"verified_wall",False)
                and not initial_target.is_gold and post_water is not None and np.count_nonzero(post_water)>=10000)
            if stationary_loss:
                x=int(initial_target.cx+approach_res.cum_dx);y=int(initial_target.cy+approach_res.cum_dy)
                stationary_loss=bool(0<=x<post_water.shape[1] and 0<=y<post_water.shape[0] and post_water[y,x])
                if stationary_loss:
                    skip_zones.append((float(x),float(y),task_time.monotonic()+1.35))
            returned=return_to_route(approach_res)
            quick=((localized and returned) or stationary_loss) and not runtime.stopped
            if quick:
                counters.timings.n['localized_skip']+=1
            return ("continue", task_time.monotonic() + (.32 if quick else 1.2))
        cur_target, cur_frame = approach_res.target, approach_res.frame
    if fast and (direct_bank_skipped_approach or (approach_res is not None and approach_res.moved_pulses == 0)) and not cur_target.is_gold:
        cur_target, cur_frame = _face_pond_tap(
            runtime, adapter, cur_target, water_mask,
            detect_fish=detect_fish, target_quality=target_quality,
            skip_zones=skip_zones, cur_frame=cur_frame, timings=counters.timings,
        )

    chained = 0
    cancel_switches = 0
    school_owner=getattr(detect_fish,"__self__",None)
    live_models=fast and isinstance(school_owner,_boost.PondModels)
    while chained < (MAX_CHAINED_SCHOOL_CATCHES if fast else 5):
        outcome = _fish_confirmed_target(
            runtime,
            adapter,
            c_vision,
            f_vision,
            detector,
            fd_vision,
            adaptive_tracker,
            stop_ctrl,
            net_guard,
            tracker,
            harvest_counts,
            counters,
            skip_zones,
            target=cur_target,
            target_frame=cur_frame,
            detect_fish=detect_fish,
            segment_frame=segment_frame,
            detect_fish_with_water=detect_fish_with_water,
            target_quality=target_quality,
            verify_fish_before_release=verify_fish_before_release,
            predictive_lead=predictive_lead,
            direct_first_move=direct_first_move,
            bite_timeout=bite_timeout,
            reel_timeout=reel_timeout,
            auto_eat=auto_eat,
            record_harvest=record_harvest,
            screenshot_dir=screenshot_dir,
            mask_screenshot_uid=mask_screenshot_uid,
            footprints_vision=footprints_vision,
            footprints_state=footprints_state,
            sampler=sampler,
            cast_strategy_key=cast_strategy_key,
            recast_used=retrying_range,
            allow_route_retry=fast and not chained and not cancel_switches and not retrying_range,
            cal_log_state=cal_log_state,
        )
        retrying_range=False
        if outcome.status!="caught" and approach_res is not None:
            counters.bank_memory.pop(approach_res.keys,None)
        if outcome.status=="retry_route":
            if runtime.stopped:
                return ("stopped",next_skip_until)
            if direct_bank_skipped_approach and approach_res is None:
                direct_bank_skipped_approach = False
                patrol.restore_pitch_quick(runtime, adapter, chain=True)
                started_fb = task_time.monotonic()
                _fb_cap = runtime.capture()
                fb_frame = _fb_cap if _fb_cap is not None else cur_frame
                fb_seg = segment_frame(fb_frame)
                fb_wm = fb_seg.water_mask if (fb_seg is not None and fb_seg.water_px >= 2000) else water_mask
                approach_res = _approach_shore_airwall(
                    runtime, adapter, cur_target, fb_frame,
                    detect_fish=detect_fish, plan_line_fn=plan_frame,
                    target_quality=target_quality, skip_zones=skip_zones,
                    water_mask=fb_wm, segment_frame=segment_frame,
                    fast=fast, bank_memory=None, bank_plan=bank_plan, timings=counters.timings,
                )
                if fast and approach_res.keys:
                    counters.timings.add("bank", started_fb)
                if runtime.stopped:
                    counters.stop_reason = "手动停止"
                    return ("stopped", next_skip_until)
                if approach_res.target is not None:
                    counters.timings.n["direct_fallback"] += 1
                    cur_target, cur_frame = approach_res.target, approach_res.frame
                    continue
            patrol.restore_pitch_quick(runtime,adapter)
            if approach_res is not None:
                return_to_route(approach_res)
            if not runtime.stopped and stop_ctrl.timed_stop() is None and stop_ctrl.check(counters.catches) is None:
                counters.range_retry=_boost.start_range_retry(initial_target,patrol.walk_seconds,task_time.monotonic())
                counters.timings.n["range_track"]+=1
                runtime.log("鱼塘抛竿越界，沿白线靠近原鱼影后复核，不原地反复瞄准。",detail=True)
            return ("continue",next_skip_until)
        if outcome.status == "stopped":
            return ("stopped", next_skip_until)
        if outcome.status == "network_failed":
            return ("network_disconnected", next_skip_until)
        if outcome.status == "stop":
            return ("stop", next_skip_until)
        if outcome.status == "network_recovered":
            counters.bank_memory.clear()
            if history is not None:history.results.clear()
            if not ensure_fishing_rod_equipped(runtime, adapter, f_vision):
                return ("rod_equip_failed", next_skip_until)
            skip_zones.clear()
            patrol.restore_pitch_quick(runtime, adapter)
            break
        if outcome.status == "cancelled":
            patrol.restore_pitch_quick(runtime, adapter)
            if live_models and cancel_switches<2:
                alt=_school_followup(runtime,f_vision,school_owner,cur_target,target_quality,skip_zones,
                    stop_ctrl,counters,history,switch=True,widen=not cancel_switches)
                if alt is not None:
                    cancel_switches+=1
                    cur_target,cur_frame=alt
                    continue
            if not live_models and cancel_switches < 1 and stop_ctrl.check(counters.catches) is None and stop_ctrl.timed_stop() is None:
                alt_cap = runtime.capture()
                if alt_cap is not None:
                    alt_sample_at=task_time.monotonic()
                    alt_owner=getattr(detect_fish,"__self__",None)
                    alt_hits=None
                    if fast and isinstance(alt_owner,_boost.PondModels) and alt_owner.parallel:
                        alt_seg,alt_hits=alt_owner.scan(alt_cap,refine=False,for_escape=True,water_only=True)
                        counters.timings.n["alt_parallel"]+=1
                    else:
                        alt_seg=segment_frame(alt_cap)
                    alt_water = (
                        alt_seg.water_mask
                        if (alt_seg is not None and alt_seg.water_px >= 2000)
                        else None
                    )
                    alt_ready = [
                        f
                        for f in filter_castable_inland_fishes(
                            alt_hits if alt_hits is not None else detect_fish_with_water(alt_cap, alt_water),
                            target_quality=target_quality,
                            skip_zones=skip_zones,
                            now=task_time.monotonic(),
                        )
                        if is_ready_to_cast_inland(f, water_mask=alt_water)
                    ]
                    if fast:
                        alt_ready = _boost.ready_rank(alt_ready,target_quality,previous_x=cur_target.cx,
                                                      history=history,timings=counters.timings)
                    if alt_ready:
                        alt_confirmed = _confirm_inland_fish(
                            runtime,
                            alt_ready[0],
                            detect_fish,
                            target_quality=target_quality,
                            skip_zones=skip_zones,
                            after_cancel=fast,
                            observed_at=alt_sample_at if fast else None,
                        )
                        if alt_confirmed is not None:
                            cancel_switches += 1
                            cur_target, cur_frame = alt_confirmed
                            continue
            cooldown = inland_cancel_cooldown_s(outcome.cancel_reason)
            if fast and isinstance(adaptive_tracker, _boost.PondTracker):
                cooldown = _boost.cancel_delay(outcome.cancel_reason, cooldown, adaptive_tracker.failures)
            cancelled_at=task_time.monotonic()
            next_skip_until = cancelled_at + cooldown
            if (fast and not cur_target.is_gold and target_quality!="gold_only" and skip_zones
                    and outcome.cancel_reason in ("red_stall","timeout","out_of_range","on_target_miss")
                    and not runtime.stopped):
                counters.recovery=_boost.RecoveryProbe(
                    (cur_target.cx,cur_target.cy),patrol.walk_seconds,cancelled_at,next_skip_until)
            break
        if outcome.status == "unsettled":
            # The patrol guard must see an idle rod before moving or recasting.
            # No pitch reset, return pulse or chained cast on this path.
            patrol.stop_walk(adapter)
            return ("continue",task_time.monotonic()+.36)
        if outcome.status == "miss":
            patrol.restore_pitch_quick(runtime, adapter)
            if live_models and not cancel_switches and skip_zones:
                # Only switch to a different confirmed target. An uncertain cast
                # returned "unsettled" above and can never reach this path.
                alt=_school_followup(runtime,f_vision,school_owner,cur_target,target_quality,skip_zones,
                    stop_ctrl,counters,history,switch=True,widen=False)
                if alt is not None:
                    cancel_switches+=1
                    counters.timings.n["miss_switch"]+=1
                    cur_target,cur_frame=alt
                    continue
            next_skip_until = task_time.monotonic() + (.46 if live_models and skip_zones and not cancel_switches else 1.)
            break

        chained += 1
        direct_bank_skipped_approach = False
        if fast:counters.timings.n["longest_chain"]=max(counters.timings.n["longest_chain"],chained)
        patrol.restore_pitch_quick(runtime, adapter, chain=True)
        if stop_ctrl.check(counters.catches) is not None or stop_ctrl.timed_stop() is not None:
            break
        if fast and chained >= MAX_CHAINED_SCHOOL_CATCHES:
            break
        if live_models:
            follow=_school_followup(runtime,f_vision,school_owner,cur_target,target_quality,skip_zones,
                                    stop_ctrl,counters,history,widen=True)
            if follow is None:break
            counters.timings.n["longest_chain"]=max(counters.timings.n["longest_chain"],chained)
            cur_target,cur_frame=follow
            continue
        after_cap = runtime.capture()
        if after_cap is None:
            break
        decision_start=task_time.monotonic()
        owner=getattr(detect_fish,"__self__",None)
        after_fishes=None
        if fast and isinstance(owner,_boost.PondModels) and owner.parallel:
            after_seg,after_fishes=owner.scan(after_cap,refine=False,for_escape=True,water_only=True)
            counters.timings.n["chain_parallel"]+=1
        else:
            after_seg = segment_frame(after_cap)
        after_water = after_seg.water_mask if (after_seg is not None and after_seg.water_px >= 2000) else None
        nearby_ready = [
            f
            for f in filter_castable_inland_fishes(
                after_fishes if after_fishes is not None else detect_fish_with_water(after_cap, after_water),
                target_quality=target_quality,
                skip_zones=skip_zones,
                now=task_time.monotonic(),
            )
            if is_ready_to_cast_inland(f, water_mask=after_water)
        ]
        if fast:
            nearby_ready = _boost.ready_rank(nearby_ready,target_quality,previous_x=cur_target.cx,
                                                history=history,timings=counters.timings)
        if not nearby_ready:
            break
        next_confirmed = _confirm_inland_fish(
            runtime,
            nearby_ready[0],
            detect_fish,
            target_quality=target_quality,
            skip_zones=skip_zones,
            stationary=fast,
            observed_at=decision_start if fast else None,
        )
        if next_confirmed is None:
            break
        if fast:
            counters.timings.n["chain_ready"]+=1
            counters.timings.n["chain_ready_ms"]+=int(1000*(task_time.monotonic()-decision_start))
        cur_target, cur_frame = next_confirmed

    if approach_res is not None:
        return_to_route(approach_res)
    return ("continue", next_skip_until)


def run_inland_lake_fishing(
    runtime: Runtime,
    adapter: ForegroundInput,
    params: dict[str, Any],
    *,
    context: Any = None,
    fishing_vision: FishingVision | None = None,
    coastal_vision: CoastalVision | None = None,
    food_vision: FoodVision | None = None,
    dialogue_detector: DialogueDetector | None = None,
    network_guard: NetworkReconnectGuard | None = None,
    observe_route: Callable[[Frame], LineRouteView] = observe_line_route,
    plan_line_fn: PlanLineFn = plan_white_line_contour_2d,
    fish_detector_fn: FishDetectorFn | None = None,
    inland_segmenter: InlandSegmenterAI | None = None,
    stats_tracker: FishingSessionTracker | None = None,
    maa_task_id: int | None = None,
) -> InlandLakeFishingResult:
    """Execute smooth 2D Pure Pursuit white-line inland-lake auto-fishing loop."""
    del observe_route  # retained in signature for backwards compatibility
    f_vision = (
        FishingVision(
            fullscreen=runtime.display_profile == DisplayProfile.FULLSCREEN,
            horizontal_scale_fn=lambda: runtime.capture_horizontal_scale,
        )
        if fishing_vision is None
        else fishing_vision
    )
    c_vision = CoastalVision() if coastal_vision is None else coastal_vision
    fd_vision = (
        FoodVision(horizontal_scale_fn=lambda: runtime.capture_horizontal_scale)
        if food_vision is None else food_vision
    )
    detector = (
        DialogueDetector(
            vertical_scale_fn=lambda: runtime.capture_vertical_scale,
            horizontal_scale_fn=lambda: runtime.capture_horizontal_scale,
        )
        if dialogue_detector is None
        else dialogue_detector
    )
    net_guard = (
        NetworkReconnectGuard.from_context(context, params=params)
        if network_guard is None and context is not None
        else (NetworkReconnectGuard() if network_guard is None else network_guard)
    )
    cast_strategy = resolve_coastal_cast_strategy(params.get("cast_strategy"))
    fast = (params.get("pond_boost", True) is not False
            and fish_detector_fn is None and inland_segmenter is None and plan_line_fn is plan_white_line_contour_2d)
    models = None

    stop_policy = parse_fishing_stop_policy(params, mode="inland_lake")
    if stop_policy.is_invalid_custom:
        runtime.log("已启用自定义停止条件，但未设置有效的钓获条数或最长执行时长，鱼塘自动钓鱼安全停止。")
        return InlandLakeFishingResult(False, 0, 0, 0, 0, "invalid_custom_stop")
    if not f_vision.bite_ready:
        runtime.log("缺少咬钩图标模板 resource/image/fishing/bite_icon.png，无法启动鱼塘自动钓鱼。")
        return InlandLakeFishingResult(False, 0, 0, 0, 0, "missing_bite_template")
    if not c_vision.reticle_ready:
        runtime.log("缺少抛竿落点指示器模板，无法启动鱼塘自动钓鱼。")
        return InlandLakeFishingResult(False, 0, 0, 0, 0, "missing_reticle_template")

    if fast:
        try:
            model_options = {}
            if params.get("pond_gpu_optimized") is True:
                model_options["optimized_gpu"] = True
            if params.get("line_model") in ("v7", "v6", "v4"):
                model_options["line_model"] = params.get("line_model")
            models = _boost.PondModels(runtime.log, **model_options)
        except (RuntimeError, OSError, cv2.error, AttributeError, ValueError) as exc:
            runtime.log(f"鱼塘加速初始化失败（{type(exc).__name__}），使用原版策略。", detail=True)
            fast = False
    adaptive_tracker = _boost.PondTracker() if fast else CoastalAdaptiveTracker()
    timings = _boost.Measures() if fast else None
    if fast:adaptive_tracker.usage=timings.n
    inland_seg = models if fast else (
        inland_segmenter
        if inland_segmenter is not None
        else (get_inland_segmenter() if fish_detector_fn is None else None)
    )
    use_default_plan = plan_line_fn is plan_white_line_contour_2d

    def _segment_frame(img: Frame) -> InlandSegResult | None:
        return inland_seg.segment(img) if inland_seg is not None else None

    def _segment_water_only(img: Frame) -> InlandSegResult | None:
        if fast and isinstance(inland_seg,_boost.PondModels):
            return inland_seg.water(img)
        return inland_seg.segment(img, refine_white_line_cv=False) if inland_seg is not None else None

    patrol_ref: list[_ContinuousLinePatrol] = []
    use_v4=fast and getattr(models,"line_model","v6")=="v4"
    def _v4_plan(img,**kw):
        return plan_white_line_contour_2d(img,fuse_cv_white_line=True,**kw)

    def _plan_frame(img: Frame, seg_res: InlandSegResult | None = None) -> LineContour2DPlan:
        if not use_default_plan:
            return plan_line_fn(img)
        sr = _segment_frame(img) if seg_res is None else seg_res
        wl_m = sr.white_line_mask if (sr is not None and sr.white_line_px >= 600) else None
        pref = patrol_ref[0].pivot_lock_sign if patrol_ref else 0
        if fast:
            return _boost.plan_or_recover(_v4_plan if use_v4 else plan_white_line_contour_2d, img, sr, pref)
        return plan_white_line_contour_2d(img, seg_white_line_mask=wl_m, preferred_side_sign=pref)

    def _bank_plan(img):
        segmentation=_segment_frame(img)
        return _plan_frame(img,segmentation),segmentation

    detect_fish: FishDetectorFn
    if fast:
        detect_fish = models.shadows
    elif fish_detector_fn is not None:
        detect_fish = fish_detector_fn
    else:
        if get_fish_detector() is None:
            runtime.log("缺少鱼影识别 ONNX 模型 resource/model/fish/fish_det.onnx，无法启动鱼塘自动钓鱼。")
            return InlandLakeFishingResult(False, 0, 0, 0, 0, "missing_fish_model")
        detect_fish = detect_inland_fish_shadows

    def _detect_fish_with_water(
        img: Frame,
        water_mask: Frame | None = None,
        *,
        for_escape: bool = False,
    ) -> list[FishShadow]:
        if fast:
            return models.shadows(img, water_mask, for_escape=for_escape, mask_supplied=True)
        if fish_detector_fn is not None:
            return detect_fish(img)
        return detect_inland_fish_shadows(
            img,
            conf_fish=INLAND_AI_ESCAPE_CONF_FISH if for_escape else INLAND_AI_CONF_FISH,
            mask_route_line=not for_escape,
            water_mask=water_mask,
            use_inland_seg=(water_mask is None),
        )

    bite_timeout = max(8.0, min(40.0, float(params.get("bite_timeout", 20.0))))
    reel_timeout = max(15.0, min(60.0, float(params.get("reel_timeout", 45.0))))
    auto_eat = bool(params.get("auto_eat", True))
    record_harvest = bool(params.get("record_harvest", True))
    screenshot_dir: Path | None = None
    mask_screenshot_uid = params.get("radiant_screenshot_mask_uid") is not False
    if params.get("auto_radiant_screenshot") is True:
        try:
            screenshot_dir = radiant_screenshot_dir(params.get("radiant_screenshot_dir"))
        except (ValueError, RuntimeError) as exc:
            runtime.log(f"焕彩截图目录无效，本次不保存截图：{exc}")
    align_camera = bool(params.get("align_camera", True))
    enable_sprint = bool(params.get("enable_sprint", True))
    approach_shore = bool(params.get("approach_shore", True))
    target_quality = normalize_fish_target_quality(params.get("target_quality", "all"))
    route_end_mode = _normalize_route_end_mode(params.get("route_end_mode", "turnaround"))
    max_grid_steps = max(0, int(params.get("max_grid_steps", 0)))
    footprints_vision = CollectionAssistVision() if bool(params.get("auto_claim_footprints", False)) else None
    footprints_state = HudFootprintsClaimState.from_params(params)
    if footprints_vision is not None:
        warn_if_invalid_scheduled_footprints_time(runtime, footprints_state)
    sunrise_h, sunset_h, sun_ok = parse_sun_hours(params.get("sunrise"), params.get("sunset"))
    if not sun_ok:
        runtime.log(
            f"游戏日照设置无效（日出 {params.get('sunrise')!s}，日落 {params.get('sunset')!s}），"
            "按游戏默认日出 07:00、日落 16:00 识别。"
        )

    patrol = _ContinuousLinePatrol(
        plan_fn=_plan_frame,
        timings=timings,
        camera_move_fn=lambda *a, **kw: relative_camera(*a, **kw),
        sunrise_h=sunrise_h,
        sunset_h=sunset_h,
    )
    patrol.dead_end_confirm_ticks=2 if use_v4 else DEAD_END_CONFIRM_TICKS
    patrol_ref.append(patrol)
    counters = _SessionCounters(timings=timings)
    harvest_counts: Counter[str] = Counter()
    skip_zones: list[SkipZone] = []
    skip_fish_until: float = 0.0
    tracker = (
        _PondSessionTracker(
            "inland_lake",
            record_harvest=record_harvest,
            meta={
                "target_quality": target_quality,
                "cast_strategy": "pond_flick_plus" if fast else cast_strategy.key,
                "route_end_mode": route_end_mode,
                "patrol_profile": "line_contour_2d",
                **({"pond_build": _boost.BUILD, "su_auto_fish": "SuAutoFish 0.1.7Oizys"} if fast else {}),
                "maa_task_id": maa_task_id,
            },
            clock=active_clock(),
        )
        if stats_tracker is None
        else stats_tracker
    )
    if fast and isinstance(models,_boost.PondModels):
        models.bind_backend(getattr(tracker, "meta", None))
    if fast:
        tracker._plugin_stats = PluginStatsRecorder(
            session_id=getattr(tracker, "session_id", "oizys"),
            strategy_label="SuAutoFish 0.1.7Oizys",
            pond_build=_boost.BUILD,
            cast_strategy="pond_flick_plus",
            backend=getattr(models, "backend", ""),
            started_at=getattr(tracker, "started_at", None),
            root=getattr(tracker, "root", None),
        )
        tracker._plugin_snapshot_fn = lambda: {
            "aim_cancels": counters.aim_cancels,
            "escaped": counters.escaped,
            "misses": counters.misses,
            "backend": getattr(models, "backend", ""),
            "calibration": adaptive_tracker.calibration_summary(runtime) if isinstance(adaptive_tracker, _boost.PondTracker) else {"status": "adaptive"},
            "timings": timings,
        }
    stop_ctrl = FishingStopController(stop_policy)
    sampler = CoastalSampleCollector(mode="inland_lake", controller=runtime.controller)
    seg_backend = ("onnxruntime" if fast else str(inland_seg.backend) if inland_seg is not None else "cv")
    if fast:
        runtime.log(f"{_boost.BUILD} 已启用（{models.backend}），Oizys 标定直达 + 局部增益与极速白线巡逻已开启。")

    def _summary(ending: str) -> str:
        reason_tag = "" if ending == "已停止" else format_stop_reason_tag(counters.stop_reason)
        eat_note = f"，自动进食 {counters.eats} 次" if counters.eats > 0 else ""
        fp_note = f"，顺手领足迹 {footprints_state.total_claimed} 项" if footprints_state.total_claimed > 0 else ""
        harvest_summary = format_harvest_summary(
            harvest_counts, counters.catches, fish_rarity=tracker.fish_rarity
        )
        harvest_note = f"；渔获统计：{harvest_summary}" if harvest_summary else ""
        return (
            f"鱼塘自动钓鱼{ending}{reason_tag}：沿白线走 {patrol.grid_steps} 步，"
            f"共抛竿 {counters.casts} 次，完成收竿 {counters.catches} 条{eat_note}{fp_note}{harvest_note}。"
        )

    def _footprints_account_key() -> str | None:
        acct: object = getattr(tracker, "account_key", None)
        if isinstance(acct, str) and acct and acct != "default":
            return acct
        return None

    popup_state = _PatrolPopupState()
    cal_log_state: dict = {}

    try:
        if not ensure_fishing_rod_equipped(runtime, adapter, f_vision):
            if not runtime.stopped and _clear_startup_blocking_popup(
                runtime, f_vision, allow_blurred_rod_hint=False
            ):
                if runtime.stopped:
                    counters.stop_reason = "手动停止"
                    counters.telemetry_stop_reason = "stopped"
                    return InlandLakeFishingResult(False, 0, 0, 0, 0, "stopped")
                if not ensure_fishing_rod_equipped(runtime, adapter, f_vision):
                    counters.telemetry_stop_reason = "rod_equip_failed"
                    return InlandLakeFishingResult(False, 0, 0, 0, 0, "rod_equip_failed")
            else:
                counters.telemetry_stop_reason = "rod_equip_failed"
                return InlandLakeFishingResult(False, 0, 0, 0, 0, "rod_equip_failed")

        if footprints_vision is not None and not runtime.stopped:
            init_cap = runtime.capture()
            if init_cap is not None:
                tracker.try_detect_account(runtime, frame=init_cap)
                maybe_claim_hud_footprints(
                    runtime,
                    init_cap,
                    footprints_vision,
                    footprints_state,
                    adapter=adapter,
                    now_fn=task_time.monotonic,
                    account_key=_footprints_account_key(),
                )

        if not runtime.stopped:
            _clear_startup_blocking_popup(runtime, f_vision, allow_blurred_rod_hint=True)
        if runtime.stopped:
            counters.stop_reason = "手动停止"
            counters.telemetry_stop_reason = "stopped"
            return InlandLakeFishingResult(False, 0, 0, 0, 0, "stopped")

        ok, start_reason, start_frame, light = patrol.startup(
            runtime, adapter, align_camera=align_camera
        )
        if not ok:
            if start_reason == "empty_frame":
                runtime.log("未获取到游戏画面，鱼塘自动钓鱼停止。")
            counters.telemetry_stop_reason = start_reason or "no_start_line"
            return InlandLakeFishingResult(False, 0, 0, 0, 0, counters.telemetry_stop_reason)

        if fast and params.get("skip_auto_calibration") is not True:
            try:
                from maapetit.agent.action.cast_aim_mapping import run_cast_aim_calibration as _run_cal
            except ImportError:
                _run_cal = None
                if isinstance(adaptive_tracker, _boost.PondTracker):
                    adaptive_tracker._cal_status = "unsupported"
                runtime.log("Oizys 前置标定：当前 MaaPetit 版本不含独立标定模块，使用自适应倍率。", detail=True)
            if _run_cal is not None:
                if isinstance(adaptive_tracker, _boost.PondTracker):
                    adaptive_tracker._cal_status = "calibrating"
                tracker._sync_plugin_stats(force=True, status="running")
                try:
                    cal_run = _run_cal(
                        runtime,
                        adapter,
                        f_vision,
                        c_vision,
                        mode="pond",
                        force=False,
                        tracker=adaptive_tracker,
                    )
                except Exception as exc:
                    if runtime.stopped:
                        counters.stop_reason = "手动停止"
                        counters.telemetry_stop_reason = "stopped"
                        return InlandLakeFishingResult(False, 0, 0, 0, 0, "stopped")
                    if isinstance(adaptive_tracker, _boost.PondTracker):
                        adaptive_tracker._cal_status = "fallback"
                    runtime.log(f"Oizys 前置标定跳过（{type(exc).__name__}），回退自适应倍率继续执行 0.1.7 策略。")
                else:
                    if runtime.stopped:
                        counters.stop_reason = "手动停止"
                        counters.telemetry_stop_reason = "stopped"
                        return InlandLakeFishingResult(False, 0, 0, 0, 0, "stopped")
                    if cal_run.skipped:
                        if isinstance(adaptive_tracker, _boost.PondTracker):
                            adaptive_tracker.reload_calibration(runtime, status="cached")
                        runtime.log("Oizys 内置前置：已命中当前分辨率「抛竿标定（鱼塘）」缓存，直接执行 0.1.7 策略。")
                    else:
                        patrol.restore_pitch_quick(runtime, adapter)
                        if cal_run.succeeded:
                            if isinstance(adaptive_tracker, _boost.PondTracker):
                                adaptive_tracker.reload_calibration(runtime, status="calibrated")
                            runtime.log("Oizys 内置前置：「抛竿标定（鱼塘）」已完成并保存局部增益表，开始执行 0.1.7 策略。")
                        else:
                            if isinstance(adaptive_tracker, _boost.PondTracker):
                                adaptive_tracker.reload_calibration(runtime, status="fallback")
                            runtime.log("Oizys 内置前置：「抛竿标定（鱼塘）」未生成完整缓存，回退自适应倍率继续执行 0.1.7 策略。")

        sampler.submit(
            start_frame,
            "inland_startup",
            meta={"frame_kind": "startup", "seg_backend": seg_backend, "route_end_mode": route_end_mode},
        )

        stop_ctrl.start()
        search_since=task_time.monotonic()
        if fast:
            timings.window_at=search_since
            patrol.next_pond_diag=search_since+6.
            patrol.slow_until=search_since+1.2
        _pond_confirm_account(tracker, runtime, frame=start_frame)
        if fast and isinstance(tracker, _PondSessionTracker):
            tracker.begin_patrol(runtime)
        end_mode_zh = "终点自动掉头往返" if route_end_mode == "turnaround" else "到达白线终点停止"
        quality_zh = {
            "all": "全部鱼影",
            "gold_priority": "优先金边",
            "gold_only": "仅钓金边",
        }.get(target_quality, target_quality)
        sprint_zh = "直道自动奔跑" if enable_sprint else "全程步行"
        seg_zh = "AI 语义分割与鱼影识别" if fast else (f"AI 语义分割({inland_seg.backend})" if inland_seg is not None else "纯白线视觉")
        if footprints_vision is not None and footprints_vision.ready:
            fp_zh = (
                f"，每日 {footprints_state.normalized_scheduled_time} 定时领足迹"
                if footprints_state.is_scheduled_mode
                else "，自动领足迹"
            )
        else:
            fp_zh = ""
        runtime.log(
            f"鱼塘自动钓鱼已启动（{stop_policy.startup_target_note()}，抛竿策略：{'甩狙·塘线极速' if fast else cast_strategy.label_zh}，"
            f"{quality_zh}，{end_mode_zh}，{sprint_zh}{fp_zh}；"
            f"2D 连续沿线追踪 + {seg_zh}，{light_zh(light, sunrise_h, sunset_h)}）。"
        )

        while not runtime.stopped:
            if max_grid_steps > 0 and patrol.grid_steps >= max_grid_steps:
                counters.stop_reason = "达到最大步数上限"
                runtime.log(f"已达到最大步数保护上限（{max_grid_steps} 步），鱼塘自动钓鱼完成。")
                return InlandLakeFishingResult(
                    True, counters.catches, counters.casts, counters.eats, patrol.grid_steps, "max_steps_reached"
                )

            reached_reason = stop_ctrl.check(counters.catches)
            if reached_reason is None and stop_ctrl.timed_stop() is not None:
                reached_reason = _timed_stop_label(stop_ctrl)
            if reached_reason is not None:
                counters.stop_reason = reached_reason
                runtime.log(f"已满足停止条件（{reached_reason}），鱼塘自动钓鱼安全收尾。")
                break

            patrol.refresh_lighting()
            frame = runtime.capture()
            if frame is None:
                return InlandLakeFishingResult(
                    False, counters.catches, counters.casts, counters.eats, patrol.grid_steps, "empty_frame"
                )

            guard_status, frame = _guard_patrol_frame(
                runtime,
                adapter,
                patrol,
                frame,
                f_vision=f_vision,
                fd_vision=fd_vision,
                detector=detector,
                net_guard=net_guard,
                counters=counters,
                skip_zones=skip_zones,
                auto_eat=auto_eat,
                popup_state=popup_state,
            )
            if guard_status == "continue":
                continue
            if guard_status == "stop":
                break
            if guard_status in ("stopped", "rod_equip_failed", "network_disconnected", "overlay_blocked"):
                return InlandLakeFishingResult(
                    False, counters.catches, counters.casts, counters.eats, patrol.grid_steps, guard_status
                )

            now_t = task_time.monotonic()
            if (
                footprints_vision is not None
                and footprints_vision.ready
                and is_scheduled_footprints_claim_due(
                    footprints_state,
                    now_fn=lambda: now_t,
                    account_key=_footprints_account_key(),
                )
            ):
                patrol.stop_walk(adapter)
                patrol.sync_sprint(runtime, adapter, frame, now_t, want=False)
                fp_res = maybe_claim_hud_footprints(
                    runtime,
                    frame,
                    footprints_vision,
                    footprints_state,
                    adapter=adapter,
                    now_fn=task_time.monotonic,
                    account_key=_footprints_account_key(),
                )
                if runtime.stopped:
                    counters.stop_reason = "手动停止"
                    return InlandLakeFishingResult(
                        False, counters.catches, counters.casts, counters.eats, patrol.grid_steps, "stopped"
                    )
                if fp_res.triggered:
                    patrol.restore_pitch_quick(runtime, adapter)
                    continue

            can_scan_fish = now_t >= skip_fish_until
            if can_scan_fish or not skip_zones or counters.range_retry is not None:
                counters.recovery=None
            early=counters.recovery
            opportunity=bool(fast and early is not None and not can_scan_fish and
                             early.due(now_t,patrol.walk_seconds,frame))
            can_scan_fish=can_scan_fish or opportunity
            expand=fast and adaptive_tracker.failures<2 and not opportunity and counters.range_retry is None
            scout=fast and not opportunity and now_t-search_since >= (.68 if expand else 4.)
            if scout and now_t-search_since<4.:timings.n["early_scout"]+=1
            paired = fast and can_scan_fish and getattr(models,"parallel",False) is True
            if paired:
                seg_res, paired_shadows = models.scan(frame,scout=scout)
            else:
                seg_res = _segment_frame(frame)
            water_mask = seg_res.water_mask if (seg_res is not None and seg_res.water_px >= 2000) else None
            if paired:
                shadows = paired_shadows
            elif can_scan_fish:
                shadows = (models.shadows(frame,water_mask,mask_supplied=True,scout=True)
                           if scout else _detect_fish_with_water(frame,water_mask=water_mask))
            else:
                shadows = []
            castable=filter_castable_inland_fishes(shadows,target_quality=target_quality,skip_zones=skip_zones,now=now_t)
            plan_probe=None
            if opportunity:
                timings.n["cooldown_scans"]+=1
                castable=early.candidates(castable,water_mask,skip_zones,now_t,target_quality,is_ready_to_cast_inland)
                if castable:
                    plan_probe=_plan_frame(frame,seg_res=seg_res)
                    if (not plan_probe.found or plan_probe.at_dead_end or plan_probe.dist_to_line_px>55
                            or max(abs(plan_probe.bearing_deg),abs(plan_probe.preview_bearing_deg))>13
                            or not is_idle_hud(f_vision,frame) or is_cast_line_active(f_vision,frame)):
                        castable=[]
            if fast:
                timings.n['scans']+=int(can_scan_fish)
                timings.n['shadows']+=len(shadows)
                timings.n['in_range']+=len(castable)
                timings.n['water_px']=seg_res.water_px if seg_res is not None else 0
                timings.n['line_px']=seg_res.white_line_px if seg_res is not None else 0
                _pond_diagnostics(runtime,timings,patrol)
                timings.report_window(runtime,counters,now_t)
                # A quiet interval should not become a high-speed lap through
                # the same under-observed bends. Walk and continue scanning.
                if now_t-search_since>20.0 and now_t>=patrol.slow_until:
                    patrol.slow_until=now_t+0.9
                    timings.n['slow']+=1
            retry=counters.range_retry
            if retry is not None:
                castable,decision=_boost.rejoin_candidates(retry,castable,patrol.walk_seconds,now_t,
                    water_mask,target_quality,is_ready_to_cast_inland)
                if decision in ("expired","switch"):
                    skip_zones.append((retry.target.cx,retry.target.cy,now_t+SKIP_ZONE_OUT_OF_RANGE_TTL_S))
                    counters.range_retry=None
                    if decision=="switch":
                        timings.n["range_switch"]+=1
                        runtime.log("越界目标尚未靠近，优先停车复核近处鱼影。",detail=True)
                    else:
                        timings.n["range_expire"]+=1
                        runtime.log("未能靠近原鱼影，结束本次越界追踪。",detail=True)
            approaching_fish = counters.range_retry is not None
            if castable:
                ready_fishes=[f for f in castable if (_pond_ready(f,water_mask,widen=expand) if fast and approach_shore
                               else is_ready_to_cast_inland(f,water_mask=water_mask))]
                if fast:
                    timings.n['eligible']+=len(ready_fishes)
                if ready_fishes:
                    if fast:
                        ready_fishes=_boost.ready_rank(ready_fishes,target_quality,
                                                     history=adaptive_tracker.history,timings=timings)
                    best_fish=ready_fishes[0]
                    widened=bool(expand and approach_shore and not is_ready_to_cast_inland(best_fish,water_mask=water_mask)
                                 and _extra_window(best_fish,water_mask))
                    was_sprinting=patrol.currently_sprinting
                    patrol.stop_walk(adapter)
                    patrol.sync_sprint(runtime,adapter,frame,now_t,want=False)
                    settled_water=None
                    def _detect_stopped(img):
                        nonlocal settled_water
                        if getattr(models,"parallel",False) is True:
                            fresh,hits=models.scan(img,refine=False,scout=True,min_water=2500,water_only=True)
                            settled_water=fresh.water_mask if fresh is not None and fresh.water_px>=2500 else None
                            return hits
                        fresh=_segment_water_only(img)
                        settled_water=fresh.water_mask if fresh is not None and fresh.water_px>=2500 else None
                        return models.shadows(img,settled_water,mask_supplied=True,scout=True)
                    if fast:
                        confirmed=_reconfirm_after_brake(
                            runtime,best_fish,_detect_stopped,before=frame,target_quality=target_quality,
                            skip_zones=skip_zones,timings=timings,sprinting=was_sprinting,fresh_required=widened)
                    else:
                        confirmed=_confirm_inland_fish(runtime,best_fish,detect_fish,
                            target_quality=target_quality,skip_zones=skip_zones)
                    if runtime.stopped:
                        counters.stop_reason="手动停止"
                        counters.telemetry_stop_reason="stopped"
                        return InlandLakeFishingResult(False,counters.catches,counters.casts,counters.eats,patrol.grid_steps,"stopped")
                    if widened and confirmed is not None:
                        # No extended cast survives stale pixels or a lost lane after braking.
                        checked,checked_frame=confirmed
                        if (settled_water is None or not _ready_for_school(checked,settled_water)
                                or not _free_to_cast(f_vision,checked_frame)):
                            timings.n["wide_veto"]+=1
                            skip_zones.append((best_fish.cx,best_fish.cy,task_time.monotonic()+.32))
                            continue
                        timings.n["wide_brake"]+=1
                    if opportunity and confirmed is not None:
                        checked,checked_frame=confirmed
                        # Stop the shortcut on uncertainty without adding a skip
                        # zone for an unconfirmed candidate. The original timer remains.
                        if (not early.same_target(best_fish,checked,checked_frame)
                                or not early.candidates([checked],settled_water,skip_zones,task_time.monotonic(),
                                                        target_quality,is_ready_to_cast_inland,confirm=True)
                                or not is_idle_hud(f_vision,checked_frame)
                                or is_cast_line_active(f_vision,checked_frame)
                                or is_map_overlay_frame(checked_frame) or has_fishing_blocking_popup_cue(checked_frame)):
                            timings.n["cooldown_veto"]+=1
                            counters.recovery=None
                            continue
                        timings.n["cooldown_pick"]+=1
                        timings.seconds["cooldown_headroom"]+=max(0.,skip_fish_until-task_time.monotonic())
                        runtime.log("巡塘复核：已离开原失败点，停车确认另一条可达鱼影。",detail=True)
                    if fast and confirmed is None:
                        patrol.slow_until=max(patrol.slow_until,task_time.monotonic()+1.6)
                        # Do not move on the stale frame that preceded braking.
                        # Back off the failed spot briefly and plan from a new view.
                        skip_zones.append((best_fish.cx,best_fish.cy,task_time.monotonic()+.42))
                        continue
                    if confirmed is not None:
                        if counters.range_retry is not None:
                            matched=match_fish_shadow([confirmed[0]],(best_fish.cx,best_fish.cy),
                                                      max_distance=105.,is_gold=best_fish.is_gold)
                            if matched is None or counters.range_retry.expired(patrol.walk_seconds,task_time.monotonic()):
                                skip_zones.append((best_fish.cx,best_fish.cy,task_time.monotonic()+SKIP_ZONE_OUT_OF_RANGE_TTL_S))
                                counters.range_retry=None
                                continue
                            timings.n["range_retry"]+=1
                            runtime.log("已靠近原鱼影并复核，沿线补抛一次。",detail=True)
                        if fast:
                            water_mask=settled_water
                            timings.n["confirmed"]+=1
                            if is_fish_separated_by_land_barrier(confirmed[0],water_mask) and not (
                                approach_shore and _reachable_beside_bank(confirmed[0],water_mask)
                            ):
                                timings.n["barrier"]+=1
                                skip_zones.append((confirmed[0].cx,confirmed[0].cy,task_time.monotonic()+.65))
                                continue
                            previous_casts=counters.casts
                            previous_catches=counters.catches
                        school_status, new_skip_until = _run_confirmed_school_session(
                            runtime,
                            adapter,
                            patrol,
                            initial_target=confirmed[0],
                            initial_frame=confirmed[1],
                            water_mask=water_mask,
                            approach_shore=approach_shore,
                            segment_frame=_segment_water_only,
                            plan_frame=_plan_frame,
                            bank_plan=_bank_plan if fast and use_default_plan else None,
                            detect_fish=detect_fish,
                            detect_fish_with_water=lambda img, wm: _detect_fish_with_water(
                                img, water_mask=wm, for_escape=True
                            ),
                            c_vision=c_vision,
                            f_vision=f_vision,
                            detector=detector,
                            fd_vision=fd_vision,
                            adaptive_tracker=adaptive_tracker,
                            stop_ctrl=stop_ctrl,
                            net_guard=net_guard,
                            tracker=tracker,
                            harvest_counts=harvest_counts,
                            counters=counters,
                            skip_zones=skip_zones,
                            target_quality=target_quality,
                            verify_fish_before_release=cast_strategy.verify_fish_before_release,
                            predictive_lead=cast_strategy.predictive_lead,
                            direct_first_move=True if fast else cast_strategy.direct_first_move,
                            bite_timeout=bite_timeout,
                            reel_timeout=reel_timeout,
                            auto_eat=auto_eat,
                            record_harvest=record_harvest,
                            screenshot_dir=screenshot_dir,
                            mask_screenshot_uid=mask_screenshot_uid,
                            footprints_vision=footprints_vision,
                            footprints_state=footprints_state,
                            sampler=sampler,
                            cast_strategy_key=cast_strategy.key,
                            cal_log_state=cal_log_state,
                        )
                        if fast and counters.casts>previous_casts:
                            search_since=task_time.monotonic()
                            # After a completed catch, enable the usual two-frame
                            # straight-path gate promptly, never on a turn or retry.
                            patrol.slow_until=search_since+(0.0 if counters.catches>previous_catches else 0.18)
                        if new_skip_until > skip_fish_until:
                            skip_fish_until = new_skip_until
                        if school_status == "stop":
                            break
                        if school_status in ("stopped", "network_disconnected", "rod_equip_failed"):
                            counters.telemetry_stop_reason = school_status
                            return InlandLakeFishingResult(
                                False,
                                counters.catches,
                                counters.casts,
                                counters.eats,
                                patrol.grid_steps,
                                school_status,
                            )
                        continue
                else:
                    approaching_fish = True

            plan = plan_probe if plan_probe is not None else _plan_frame(frame, seg_res=seg_res)
            if debug_hud.is_active():
                debug_hud.update_fishing(
                    mode="inland_lake",
                    phase="patrolling",
                    phase_label="鱼塘 2D 沿线巡逻",
                    detail=(
                        f"bearing={plan.bearing_deg:+.1f}° preview={plan.preview_bearing_deg:+.1f}° "
                        f"reach={int(plan.reach_px)}px {'RUN' if patrol.currently_sprinting else 'WALK'}"
                    ),
                    cast_no=counters.casts,
                    catches=counters.catches,
                )

            # Keep the original fast sampling tick. A trailing, out-of-range
            # shadow alone need not cancel a safe sprint on a clear straight.
            brake_for_fish=approaching_fish or bool(castable)
            if fast and brake_for_fish and not approaching_fish and not _boost.slow_for_shadows(castable,water_mask,plan):
                brake_for_fish=False
                timings.n["trailing"]+=1
            step_status, fwd_px = patrol.step(
                runtime,
                adapter,
                frame,
                plan,
                now=now_t,
                align_camera=align_camera,
                loop_at_end=(route_end_mode == "turnaround"),
                has_fish_candidate=brake_for_fish,
                enable_sprint=enable_sprint and counters.range_retry is None,
                tick_s=_boost.step_delay(plan, approaching_fish or bool(castable)) if fast else PATROL_TICK_S,
                segment=seg_res if fast else None,
            )
            if step_status == "moved":
                skip_zones = shift_skip_zones(skip_zones, shift_dx=patrol.last_side_px,
                                              shift_dy=fwd_px, now=task_time.monotonic())
            elif step_status == "turned_around":
                counters.bank_memory.clear()
                counters.recovery=None
                if fast:adaptive_tracker.history.results.clear()
                counters.range_retry=None
                skip_zones.clear()
                skip_fish_until = 0.0
            elif step_status == "corner_needs_camera":
                counters.stop_reason = "需要自动转镜头"
                counters.telemetry_stop_reason = "corner_needs_camera"
                runtime.log("白线在此转弯或到达终点，但未开启自动转镜头，鱼塘自动钓鱼停止。")
                return InlandLakeFishingResult(
                    False, counters.catches, counters.casts, counters.eats, patrol.grid_steps, "corner_needs_camera"
                )
            elif step_status == "line_lost":
                counters.stop_reason = "丢失白线"
                counters.telemetry_stop_reason = "line_lost"
                sampler.submit(
                    frame,
                    "inland_line_lost",
                    meta={"frame_kind": "patrol", "grid_steps": patrol.grid_steps, "seg_backend": seg_backend},
                    priority=True,
                )
                runtime.log(
                    f"看不到脚下的白线，鱼塘自动钓鱼停止（共钓获 {counters.catches} 条）。"
                    "请检查白线是否连续、有没有被物件挡住。"
                )
                return InlandLakeFishingResult(
                    False, counters.catches, counters.casts, counters.eats, patrol.grid_steps, "line_lost"
                )
            elif step_status == "route_end":
                counters.stop_reason = "到达路线终点"
                counters.telemetry_stop_reason = "route_end"
                break

        if runtime.stopped:
            counters.stop_reason = "手动停止"
            counters.telemetry_stop_reason = "stopped"
            return InlandLakeFishingResult(
                False, counters.catches, counters.casts, counters.eats, patrol.grid_steps, "stopped"
            )
        if not counters.telemetry_stop_reason:
            counters.telemetry_stop_reason = "user_goal" if counters.stop_reason else "completed"
        return InlandLakeFishingResult(
            True,
            counters.catches,
            counters.casts,
            counters.eats,
            patrol.grid_steps,
            counters.stop_reason or "completed",
        )
    except NavigationError as exc:
        if runtime.stopped:
            counters.stop_reason = "手动停止"
            counters.telemetry_stop_reason = "stopped"
            return InlandLakeFishingResult(
                False, counters.catches, counters.casts, counters.eats, patrol.grid_steps, "stopped"
            )
        counters.telemetry_stop_reason = "navigation_error"
        runtime.log(f"鱼塘自动钓鱼因操作异常安全停止：{exc}")
        return InlandLakeFishingResult(
            False, counters.catches, counters.casts, counters.eats, patrol.grid_steps, "navigation_error"
        )
    finally:
        patrol.close(adapter)
        adapter.release()
        if models is not None:
            models.close()
            if isinstance(getattr(models,"pair_count",None),int) and models.pair_count:
                runtime.log(f"优化显卡加速统计 · 同帧识别 {models.pair_count} 次，平均 {models.pair_seconds*1000/models.pair_count:.1f} 毫秒。",
                            detail=True,after_stop=True)
        finish_status = (
            "stopped"
            if runtime.stopped or counters.stop_reason in ("手动停止", "丢失白线")
            else (
                "interrupted"
                if counters.telemetry_stop_reason in ("overlay_blocked", "network_disconnected")
                else "completed"
            )
        )
        tracker.finish(
            status=finish_status,
            stop_reason=counters.stop_reason,
            casts=counters.casts,
            catches=counters.catches,
            gold_catches=counters.gold_catches,
            eats=counters.eats,
            escaped=counters.escaped,
            timeouts=counters.misses,
            fish=harvest_counts,
            **({"meta": {
                "pond_build": _boost.BUILD, "pond_cancels": counters.aim_cancels,
                "pond_turns": timings.n["turn"], "pond_backend": models.backend,
                "pond_diag_steps": timings.n["diagonal_left"]+timings.n["diagonal_right"],
                "pond_dim_hooks":timings.n["dim_hook"],"pond_remote_float":timings.n["remote_float"],
                "pond_late_hook":timings.n["late_hook"],"pond_restored":timings.n["restored_shadow"],
                "pond_entry_miss":timings.n["entry_miss"],"pond_idle":timings.n["idle_rod"],
                **{f"pond_{key}_s": round(seconds, 2) for key, seconds in timings.seconds.items()},
            }} if fast else {}),
        )
        if hasattr(tracker, "_sync_plugin_stats"):
            tracker._sync_plugin_stats(force=True, status=finish_status, stop_reason=counters.stop_reason)
        from maapetit.agent.telemetry import record_task_metrics

        t_stop_reason = counters.telemetry_stop_reason or (
            "stopped" if runtime.stopped else ("user_goal" if counters.stop_reason else "completed")
        )
        record_task_metrics(
            mode="inland_lake",
            casts=counters.casts,
            catches=counters.catches,
            gold_catches=counters.gold_catches,
            eats=counters.eats,
            grid_steps=patrol.grid_steps,
            aim_cancels=counters.aim_cancels,
            cancel_reasons=dict(counters.cancel_reasons),
            escaped=counters.escaped,
            misses=counters.misses,
            timeouts=counters.misses,
            target_quality=target_quality,
            cast_strategy=cast_strategy.key,
            route_end_mode=route_end_mode,
            enable_sprint=enable_sprint,
            seg_backend=seg_backend,
            stop_reason=t_stop_reason,
        )
        if timings is not None:
            _pond_diagnostics(runtime,timings,patrol,force=True)
            runtime.log(f"塘线消息耗时：{getattr(runtime,'panel_calls',0)} 次，"
                        f"累计 {getattr(runtime,'panel_seconds',0.):.3f} 秒。", detail=True, after_stop=True)
            n=timings.n
            runtime.log(f"进取连钓 · 最长连续 {n['longest_chain']} 条，近岸直抛 {n['direct_bank']} 次，"
                        f"快速换鱼 {n['fast_switch']} 次，备选接续 {n['second_pick']} 次。",after_stop=True)
            runtime.log(f"塘线接续 · 提前搜索 {n['early_scout']} 帧，提前停车 {n['wide_brake']} 次，"
                        f"扩展复核未过 {n['wide_veto']} 次，多目标复核 {n['multi_seen']} 次，"
                        f"延伸接续 {n['wide_pick']} 次，空竿换鱼 {n['miss_switch']} 次。",detail=True,after_stop=True)
            runtime.log(f"塘线复盘 · Oizys · 局部增益命中 {n['local_gain_hit']} 次 · {models.backend}，跳过空OCR {n['ocr_skipped']} 次，"
                        f"极速锁定 {n['fast_lock']} 次，极速连钓 {n['fast_chain']} 次，"
                        f"直抛补靠岸 {n['direct_fallback']} 次，提前识别落点 {n['early_ready']} 次，"
                        f"短回线 {n['short_back']} 次。",after_stop=True)
            runtime.log(f"塘线等待 · 靠岸计入计算耗时 {n['bank_wait_ms']}ms，"
                        f"回线首步缩短 {n['back_ms']}ms，咬钩轮询计入检测耗时 {n['poll_ms']}ms。"
                        "以上为调度差值，实际效率以本局时速为准。",detail=True,after_stop=True)
            runtime.log(f"鱼塘本局复盘：取消瞄准 {counters.aim_cancels} 次，鱼影游离 {counters.escaped} 次，"
                        f"空竿 {counters.misses} 次，暗图咬钩 {n['dim_hook']} 次，"
                        f"鱼影找回 {n['restored_shadow']} 次，收竿前补检咬钩 {n['late_hook']} 次。",after_stop=True)
            runtime.log(f"{_boost.BUILD} 分段耗时 · {timings.summary()}", detail=True, after_stop=True)
            runtime.log(f"塘线复核 · 水纹保护 {n['ripple']} 次，越界跟踪 {n['range_track']} 次，"
                        f"沿线补抛 {n['range_retry']} 次，就近改选 {n['range_switch']} 次，"
                        f"局部避让 {n['localized_skip']} 次，靠岸复用同帧分割 {n['bank_seg_saved']} 次，"
                        f"界面复核恢复 {counters.hud_recheck_false_stops} 次。",detail=True,after_stop=True)
            runtime.log(f"塘线快判 · 靠岸快判 {n['quick_wall']} 次，恢复常规试探 {n['wall_fallback']} 次，"
                        f"连钓确认 {n['chain_ready']} 次，平均 {n['chain_ready_ms']/max(1,n['chain_ready']):.0f} 毫秒，"
                        f"水面单独计算 {getattr(models,'water_only_count',0)} 次。",detail=True,after_stop=True)
            runtime.log(f"长时巡塘 · 落水首圈 {n['splash']} 次，独立新水纹 {n['second_ring']} 次，"
                        f"首圈后复核游离 {n['splash_away']} 次，靠岸同帧复用 {n['step_reuse']} 次，"
                        f"近期失败改选 {n['history_pick']} 次，岸边就近改选 {n['bank_pick']} 次，"
                        f"直道后方远鱼 {n['trailing']} 帧。",detail=True,after_stop=True)
            runtime.log(f"塘线计时 · 微扫复核 {n['probe_review']} 次，结束无效微扫 {n['probe_end']} 次，"
                        f"避让期扫描 {n['cooldown_scans']} 次，确认新鱼 {n['cooldown_pick']} 次，"
                        f"复核未通过 {n['cooldown_veto']} 次，并行改选 {n['alt_parallel']} 次，"
                        f"浮漂巡检 {n['watch_samples']} 次，稳定跟踪 {n['steady_samples']} 次。",detail=True,after_stop=True)
            if counters.cancel_reasons:
                reasons="，".join(f"{key} {count} 次" for key,count in counters.cancel_reasons.most_common())
                runtime.log("取消瞄准原因 · "+reasons,detail=True,after_stop=True)
        if runtime.stopped:
            runtime.log(_summary("已停止"), after_stop=True)
        else:
            runtime.log(_summary("已完成"))


@agent_action("maapetit.pond_flick_oizys")
class PondFlickPlusAction(CustomAction):
    """CustomAction entry for white-line inland-lake patrol auto-fishing."""

    def run(self, context, argv) -> bool:
        runtime = Runtime(context)
        adapter = runtime._foreground_input()
        params = dict(parse_custom_param(argv.custom_action_param))
        # The named action always takes the verified flick path. All unrelated
        # user choices (quality, session goals, food, time, recording) persist.
        params["cast_strategy"] = "flick_cast"
        params["pond_boost"] = True
        result = run_inland_lake_fishing(
            runtime, adapter, params, context=context,
            maa_task_id=getattr(getattr(argv, "task_detail", None), "task_id", None),
        )
        return bool(result.succeeded)
