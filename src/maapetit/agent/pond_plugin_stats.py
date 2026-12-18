# Local MaaPetit add-on telemetry ledger for SuAutoFish. AGPL-3.0-only.
"""Dedicated privacy-clean plugin statistics file (`config/suautofish_stats.json`)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import time
from typing import Any

from maapetit.agent import fishing_stats as _fishing_stats

SCHEMA_VERSION = 1
SCOPE = "suautofish_stats"
MAX_RECENT_SESSIONS = 50
_CHINA_TZ = timezone(timedelta(hours=8))

_LABEL_TO_STRATEGY_ID = {
    "SuAutoFish 0.1.7Praxidike": "v017_praxidike",
    "SuAutoFish 0.1.7Oizys": "v017_oizys",
    "SuAutoFish 0.1.6Morpheus": "v016_morpheus",
    "SuAutoFish 0.1.6Hypnos": "v016_hypnos",
    "SuAutoFish 0.1.6Erebos": "v016_erebos",
    "SuAutoFish 0.1.5Demeter": "v015_demeter",
    "SuAutoFish 0.1.5Cronus": "v015_cronus",
    "SuAutoFish 0.1.5 Aphrodite": "v015",
    "SuAutoFish 0.1.4": "v014",
    "SuAutoFish 0.1.3": "v013",
    "SuAutoFish 0.1.2": "v012",
}

_BUILD_TO_STRATEGY_ID = {
    "塘线 1.4.1": "v017_praxidike",
    "塘线 1.4.0": "v017_oizys",
    "塘线 1.3.2": "v016_morpheus",
    "塘线 1.3.1": "v016_hypnos",
    "塘线 1.3.0": "v016_erebos",
    "塘线 1.2.8": "v015_demeter",
    "塘线 1.2.6": "v015_cronus",
    "塘线 1.2.5": "v015",
    "塘线 1.2.4": "v014",
    "塘线 1.2.3": "v013",
    "塘线 1.2.2": "v012",
}

_SAFE_REASONS = (
    "手动停止",
    "切换账号",
    "背包已满",
    "食物耗尽",
    "失焦",
    "超时",
    "断线",
    "达到目标",
    "达到步数",
    "丢失白线",
    "到达终点",
)


def resolve_strategy_id(strategy_label: str = "", pond_build: str = "") -> str:
    label = str(strategy_label or "").strip()
    build = str(pond_build or "").strip()
    if label in _LABEL_TO_STRATEGY_ID:
        return _LABEL_TO_STRATEGY_ID[label]
    if build in _BUILD_TO_STRATEGY_ID:
        return _BUILD_TO_STRATEGY_ID[build]
    low = label.lower()
    for key in _LABEL_TO_STRATEGY_ID.values():
        if key in low or key.replace("_", "") in low.replace("_", ""):
            return key
    return "suautofish"


def plugin_stats_path(root: Path | None = None) -> Path:
    base = _fishing_stats.stats_dir(root).parent
    return base / "suautofish_stats.json"


def _now_iso() -> str:
    return datetime.now(_CHINA_TZ).isoformat(timespec="seconds")


def _safe_backend(raw: object) -> str:
    text = str(raw or "").lower()
    if "dml" in text or "directml" in text:
        return "mixed" if "cpu" in text else "DirectML"
    if "cpu" in text:
        return "CPU"
    return ""


def _safe_stop_reason(raw: object) -> str:
    text = str(raw or "").strip()
    if not text:
        return ""
    if re.fullmatch(r"连续\s*\d+\s*分钟未有鱼获", text):
        return text
    for item in _SAFE_REASONS:
        if item in text:
            return item
    return "任务结束"


def _safe_calibration(cal: object, *, local_hits: int = 0) -> dict[str, Any]:
    src = cal if isinstance(cal, dict) else {}
    status = str(src.get("status") or "").strip()[:24]
    if status not in ("calibrated", "cached", "calibrating", "fallback", "unsupported", "adaptive", "skipped"):
        status = "adaptive"
    gx = src.get("global_gain_x")
    gy = src.get("global_gain_y")
    return {
        "status": status,
        "ready": bool(src.get("ready")),
        "global_gain_x": round(float(gx), 3) if isinstance(gx, (int, float)) and gx > 0 else None,
        "global_gain_y": round(float(gy), 3) if isinstance(gy, (int, float)) and gy > 0 else None,
        "local_points": max(0, int(src.get("local_points") or 0)),
        "local_hits": max(0, int(local_hits or src.get("local_hits") or 0)),
    }


def _blank_doc() -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "scope": SCOPE,
        "updated_at": _now_iso(),
        "active": None,
        "by_strategy": {},
        "recent_sessions": [],
    }


def _load_doc(path: Path) -> dict[str, Any]:
    try:
        if path.is_symlink() or not path.is_file():
            return _blank_doc()
        doc = json.loads(path.read_text(encoding="utf-8-sig"))
        if (
            not isinstance(doc, dict)
            or doc.get("schema_version") != SCHEMA_VERSION
            or doc.get("scope") != SCOPE
        ):
            return _blank_doc()
        if not isinstance(doc.get("by_strategy"), dict):
            doc["by_strategy"] = {}
        if not isinstance(doc.get("recent_sessions"), list):
            doc["recent_sessions"] = []
        return doc
    except (OSError, UnicodeError, ValueError, TypeError):
        return _blank_doc()


def _write_doc(path: Path, doc: dict[str, Any]) -> bool:
    try:
        if path.is_symlink():
            return False
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".json.tmp")
        payload = json.dumps(doc, ensure_ascii=False, indent=2) + "\n"
        tmp.write_text(payload, encoding="utf-8")
        os.replace(tmp, path)
        return True
    except (OSError, ValueError, TypeError):
        return False


class PluginStatsRecorder:
    """Thread/process-safe single-run recorder into `config/suautofish_stats.json`."""

    _DELTA_KEYS = (
        "catches",
        "casts",
        "duration_secs",
        "gold_catches",
        "aim_cancels",
        "escaped",
        "misses",
        "local_gain_hits",
        "fast_lock",
        "fast_chain",
    )

    def __init__(
        self,
        *,
        session_id: str,
        strategy_label: str,
        pond_build: str,
        cast_strategy: str = "pond_flick_plus",
        backend: str = "",
        started_at: str | None = None,
        root: Path | None = None,
    ) -> None:
        raw_id = str(session_id or _now_iso()).encode("utf-8", errors="ignore")
        self.session_id = "p-" + hashlib.sha256(raw_id).hexdigest()[:16]
        self.strategy_label = str(strategy_label or "SuAutoFish").strip()[:40]
        self.pond_build = str(pond_build or "").strip()[:24]
        self.strategy_id = resolve_strategy_id(self.strategy_label, self.pond_build)
        self.cast_strategy = str(cast_strategy or "pond_flick_plus").strip()[:32]
        self.backend = _safe_backend(backend)
        self.started_at = str(started_at or _now_iso())
        self.path = plugin_stats_path(root)
        self._last_flush = 0.0
        self._counted_session = False
        self._applied: dict[str, int] = dict.fromkeys(self._DELTA_KEYS, 0)

    def update(
        self,
        *,
        status: str = "running",
        duration_secs: int = 0,
        casts: int = 0,
        catches: int = 0,
        gold_catches: int = 0,
        aim_cancels: int = 0,
        escaped: int = 0,
        misses: int = 0,
        backend: str | None = None,
        calibration: dict[str, Any] | None = None,
        timings: Any = None,
        stop_reason: str = "",
        force: bool = False,
    ) -> bool:
        now_m = time.monotonic()
        if not force and status == "running" and (now_m - self._last_flush) < 2.0:
            return False

        if backend:
            parsed = _safe_backend(backend)
            if parsed:
                self.backend = parsed

        dur = max(0, int(duration_secs))
        cast_n = max(0, int(casts))
        catch_n = max(0, int(catches))
        cph = round(catch_n * 3600.0 / dur, 1) if dur > 0 and catch_n >= 0 else None
        succ = round(catch_n * 100.0 / cast_n, 1) if cast_n > 0 else None

        n_map = getattr(timings, "n", None)
        s_map = getattr(timings, "seconds", None)
        local_hits = int(n_map.get("local_gain_hit", 0)) if isinstance(n_map, dict) else 0
        fast_lock = int(n_map.get("fast_lock", 0)) if isinstance(n_map, dict) else 0
        fast_chain = int(n_map.get("fast_chain", 0)) if isinstance(n_map, dict) else 0
        longest_chain = int(n_map.get("longest_chain", 0)) if isinstance(n_map, dict) else 0
        aim_n = int(n_map.get("aim", 0)) if isinstance(n_map, dict) else 0
        land_n = int(n_map.get("landing", 0)) if isinstance(n_map, dict) else 0
        avg_aim = (
            round(float(s_map.get("aim", 0.0)) / aim_n, 2)
            if isinstance(s_map, dict) and aim_n > 0
            else None
        )
        avg_land = (
            round(float(s_map.get("landing", 0.0)) / land_n, 2)
            if isinstance(s_map, dict) and land_n > 0
            else None
        )

        now_str = _now_iso()
        entry: dict[str, Any] = {
            "session_id": self.session_id,
            "strategy_id": self.strategy_id,
            "strategy_label": self.strategy_label,
            "pond_build": self.pond_build,
            "cast_strategy": self.cast_strategy,
            "status": str(status or "running")[:24],
            "started_at": self.started_at,
            "updated_at": now_str,
            "duration_secs": dur,
            "casts": cast_n,
            "catches": catch_n,
            "catches_per_hour": cph,
            "success_rate": succ,
            "gold_catches": max(0, int(gold_catches)),
            "aim_cancels": max(0, int(aim_cancels)),
            "escaped": max(0, int(escaped)),
            "misses": max(0, int(misses)),
            "backend": self.backend,
            "calibration": _safe_calibration(calibration, local_hits=local_hits),
            "fast_lock": fast_lock,
            "fast_chain": fast_chain,
            "longest_chain": longest_chain,
            "avg_aim_s": avg_aim,
            "avg_landing_s": avg_land,
            "stop_reason": _safe_stop_reason(stop_reason),
        }

        doc = _load_doc(self.path)
        doc["updated_at"] = now_str
        doc["active"] = entry

        by_strat = doc["by_strategy"]
        agg = by_strat.get(self.strategy_id)
        if not isinstance(agg, dict):
            agg = {
                "strategy_id": self.strategy_id,
                "label": self.strategy_label,
                "build": self.pond_build,
                "sessions": 0,
                **dict.fromkeys(self._DELTA_KEYS, 0),
                "last_used_at": now_str,
            }
            by_strat[self.strategy_id] = agg
        agg["label"] = self.strategy_label
        if self.pond_build:
            agg["build"] = self.pond_build
        agg["last_used_at"] = now_str
        if not self._counted_session:
            agg["sessions"] = max(0, int(agg.get("sessions", 0))) + 1
            self._counted_session = True

        current_vals = {
            "catches": catch_n,
            "casts": cast_n,
            "duration_secs": dur,
            "gold_catches": max(0, int(gold_catches)),
            "aim_cancels": max(0, int(aim_cancels)),
            "escaped": max(0, int(escaped)),
            "misses": max(0, int(misses)),
            "local_gain_hits": local_hits,
            "fast_lock": fast_lock,
            "fast_chain": fast_chain,
        }
        for key, new_val in current_vals.items():
            delta = new_val - self._applied[key]
            if delta != 0:
                agg[key] = max(0, int(agg.get(key, 0)) + delta)
                self._applied[key] = new_val

        recent = [
            s
            for s in doc["recent_sessions"]
            if isinstance(s, dict) and s.get("session_id") != self.session_id
        ]
        recent.insert(0, entry)
        doc["recent_sessions"] = recent[:MAX_RECENT_SESSIONS]

        wrote = _write_doc(self.path, doc)
        if wrote:
            self._last_flush = now_m
        return wrote
