"""Startup configuration read from real environment variables (no .env file is read) and validated up front."""

import ipaddress
import os
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from queue_analytics.vision.decode import VideoLimits

_DEV_ORIGINS = ("http://127.0.0.1:5174", "http://localhost:5174")


class SettingsError(ValueError):
    """A configuration value is missing, malformed or unsafe."""


class _Reader:
    """Typed, range-checked access to environment values; any bad value stops startup with its name."""

    def __init__(self, env: Mapping[str, str]) -> None:
        self._env = env

    def text(self, name: str, default: str) -> str:
        return self._env.get(name, default)

    def integer(self, name: str, default: int, low: int, high: int) -> int:
        raw = self._env.get(name)
        try:
            value = default if raw is None else int(raw)
        except ValueError as error:
            raise SettingsError(f"{name} must be an integer") from error
        if not low <= value <= high:
            raise SettingsError(f"{name} must be between {low} and {high}")
        return value

    def number(self, name: str, default: float, low: float, high: float) -> float:
        raw = self._env.get(name)
        try:
            value = default if raw is None else float(raw)
        except ValueError as error:
            raise SettingsError(f"{name} must be a number") from error
        if not low <= value <= high:
            raise SettingsError(f"{name} must be between {low} and {high}")
        return value


def _loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _resolve_optional(raw: str, base: Path) -> Path | None:
    if not raw:
        return None
    path = Path(raw)
    return path if path.is_absolute() else base / path


@dataclass(frozen=True, slots=True)
class Settings:
    host: str
    port: int
    data_dir: Path
    samples_dir: Path
    static_dir: Path | None
    results_path: Path
    failures_dir: Path
    model_path: Path
    max_concurrent_sessions: int
    max_sessions: int
    max_events_per_session: int
    max_sources: int
    stale_after_seconds: float
    track_id_ttl_hours: float
    retention_days: int
    allowed_origins: tuple[str, ...]
    video_limits: VideoLimits
    mode: str = "local"
    allowed_hosts: tuple[str, ...] = ()
    demo_ttl_seconds: int = 1800
    demo_max_clip_seconds: int = 120
    demo_max_cpu_seconds: float = 60.0
    demo_rate_limit_requests: int = 12
    demo_rate_limit_window_seconds: float = 60.0
    demo_max_concurrent_uploads: int = 2
    demo_uploads: bool = False
    demo_max_visitors: int = 200
    demo_new_visitors_per_window: int = 30
    demo_clips_dir: Path | None = None
    real_truth_path: Path | None = None

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None, *, root: Path | None = None) -> "Settings":
        read = _Reader(os.environ if env is None else env)
        base = root or Path.cwd()
        mode = read.text("QUEUE_ANALYTICS_MODE", "local")
        if mode not in {"local", "demo"}:
            raise SettingsError("QUEUE_ANALYTICS_MODE must be local or demo")
        host = read.text("QUEUE_ANALYTICS_HOST", "127.0.0.1")
        if mode != "demo" and not _loopback(host):
            raise SettingsError("QUEUE_ANALYTICS_HOST must be a loopback address: this app has no login")
        port = read.integer("QUEUE_ANALYTICS_PORT", 8020, 1024, 65535)
        demo_clip_s = read.integer("QUEUE_ANALYTICS_DEMO_MAX_CLIP_SECONDS", 120, 1, 1800)
        default_data = Path(tempfile.gettempdir()) / "queue-analytics-demo" if mode == "demo" else base / "data"
        default_demo_clips = base / "data" / "real_clips" if mode == "demo" else None
        demo_clips_dir = _resolve_optional(read.text("QUEUE_ANALYTICS_DEMO_CLIPS_DIR", ""), base) or default_demo_clips
        return cls(
            host=host,
            port=port,
            data_dir=Path(read.text("QUEUE_ANALYTICS_DATA_DIR", str(default_data))),
            samples_dir=Path(read.text("QUEUE_ANALYTICS_SAMPLES_DIR", str(base / "samples"))),
            static_dir=_resolve_optional(read.text("QUEUE_ANALYTICS_STATIC_DIR", ""), base),
            results_path=Path(
                read.text("QUEUE_ANALYTICS_RESULTS_PATH", str(base / "evaluation" / "results" / "results.json"))
            ),
            failures_dir=Path(
                read.text("QUEUE_ANALYTICS_FAILURES_DIR", str(base / "docs" / "screenshots" / "failures"))
            ),
            model_path=Path(
                read.text("QUEUE_ANALYTICS_MODEL_PATH", str(base / "models" / "object_detection_yolox_2022nov.onnx"))
            ),
            real_truth_path=Path(
                read.text("QUEUE_ANALYTICS_REAL_TRUTH_PATH", str(base / "evaluation" / "real_truth.json"))
            ),
            max_concurrent_sessions=read.integer("QUEUE_ANALYTICS_MAX_CONCURRENT_SESSIONS", 2, 1, 8),
            max_sessions=read.integer("QUEUE_ANALYTICS_MAX_SESSIONS", 1000, 1, 100_000),
            max_events_per_session=read.integer("QUEUE_ANALYTICS_MAX_EVENTS_PER_SESSION", 100_000, 1, 1_000_000),
            max_sources=read.integer("QUEUE_ANALYTICS_MAX_SOURCES", 100, 1, 10_000),
            stale_after_seconds=read.number("QUEUE_ANALYTICS_STALE_AFTER_SECONDS", 5.0, 0.5, 3600.0),
            track_id_ttl_hours=read.number("QUEUE_ANALYTICS_TRACK_ID_TTL_HOURS", 24.0, 0.1, 24 * 365.0),
            retention_days=read.integer("QUEUE_ANALYTICS_RETENTION_DAYS", 30, 1, 3650),
            allowed_origins=(
                f"http://127.0.0.1:{port}",
                f"http://localhost:{port}",
                *_DEV_ORIGINS,
                *(o for o in read.text("QUEUE_ANALYTICS_ALLOWED_ORIGINS", "").split(",") if o),
            ),
            video_limits=VideoLimits(
                max_bytes=read.integer("QUEUE_ANALYTICS_MAX_VIDEO_BYTES", 200_000_000, 1, 2_000_000_000),
                max_width=1920,
                max_height=1080,
                max_frames=read.integer("QUEUE_ANALYTICS_MAX_VIDEO_FRAMES", 20_000, 1, 200_000),
                max_duration_s=demo_clip_s if mode == "demo" else 1800,
            ),
            mode=mode,
            allowed_hosts=tuple(
                h.strip().lower() for h in read.text("QUEUE_ANALYTICS_ALLOWED_HOSTS", "").split(",") if h.strip()
            ),
            demo_ttl_seconds=read.integer("QUEUE_ANALYTICS_DEMO_TTL_SECONDS", 1800, 1, 1800),
            demo_max_clip_seconds=demo_clip_s,
            demo_max_cpu_seconds=read.number("QUEUE_ANALYTICS_DEMO_MAX_CPU_SECONDS", 60.0, 0.2, 600.0),
            demo_rate_limit_requests=read.integer("QUEUE_ANALYTICS_DEMO_RATE_LIMIT_REQUESTS", 12, 1, 1000),
            demo_rate_limit_window_seconds=read.number(
                "QUEUE_ANALYTICS_DEMO_RATE_LIMIT_WINDOW_SECONDS", 60.0, 1.0, 3600.0
            ),
            demo_max_concurrent_uploads=read.integer("QUEUE_ANALYTICS_DEMO_MAX_CONCURRENT_UPLOADS", 2, 1, 16),
            demo_uploads=read.integer("QUEUE_ANALYTICS_DEMO_UPLOADS", 0, 0, 1) == 1,
            demo_max_visitors=read.integer("QUEUE_ANALYTICS_DEMO_MAX_VISITORS", 200, 1, 10_000),
            demo_new_visitors_per_window=read.integer("QUEUE_ANALYTICS_DEMO_NEW_VISITORS_PER_WINDOW", 30, 1, 1000),
            demo_clips_dir=demo_clips_dir,
        )
