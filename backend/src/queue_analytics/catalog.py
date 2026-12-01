"""The licensed/synthetic sample catalog. Only clips listed in samples/manifest.json can be used as sources."""

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, ConfigDict, ValidationError

_ID = re.compile(r"^[a-z0-9_]{1,40}$")
_FILE = re.compile(r"^[A-Za-z0-9_.-]{1,80}$")
_MAX_MANIFEST_BYTES = 1_000_000


class CatalogError(ValueError):
    """The requested sample is unknown or fails verification."""


class _Entry(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)

    id: str
    title: str
    file: str
    truth: str
    sha256: str
    width: int
    height: int
    fps: float
    frames: int
    conditions: list[str]
    split: str
    license: str
    annotation: str
    subjects: str
    expectedIn: int
    expectedOut: int


@dataclass(frozen=True, slots=True)
class ClipEntry:
    sample_id: str
    title: str
    video_path: Path
    truth_path: Path
    sha256: str
    width: int
    height: int
    fps: float
    frames: int
    conditions: tuple[str, ...]
    split: str
    license: str
    annotation: str
    subjects: str
    expected_in: int
    expected_out: int

    @property
    def available(self) -> bool:
        return self.video_path.is_file()

    @property
    def duration_seconds(self) -> float:
        return self.frames / self.fps


def _inside(directory: Path, name: str) -> Path | None:
    if not _FILE.match(name) or name.startswith("."):
        return None
    candidate = (directory / name).resolve()
    return candidate if candidate.parent == directory.resolve() else None


class Catalog:
    def __init__(self, clips: list[ClipEntry], problem: str | None = None) -> None:
        self.clips = clips
        self.problem = problem
        self._by_id = {c.sample_id: c for c in clips}

    @classmethod
    def _load_dir(cls, directory: Path) -> tuple[list[ClipEntry], str | None]:
        manifest = directory / "manifest.json"
        if not manifest.is_file():
            return [], "samples manifest not found: run the sample generator"
        if manifest.stat().st_size > _MAX_MANIFEST_BYTES:
            return [], "samples manifest is too large"
        try:
            raw = json.loads(manifest.read_text(encoding="utf-8"))
            entries = [_Entry.model_validate(item) for item in raw["clips"]]
        except (ValueError, KeyError, TypeError, ValidationError):
            return [], "samples manifest is malformed"
        clips: list[ClipEntry] = []
        for entry in entries:
            video, truth = _inside(directory, entry.file), _inside(directory, entry.truth)
            if video is None or truth is None or not _ID.match(entry.id):
                continue  # an entry that points outside the samples folder is ignored, never followed
            clips.append(
                ClipEntry(entry.id, entry.title, video, truth, entry.sha256, entry.width, entry.height, entry.fps,
                          entry.frames, tuple(entry.conditions), entry.split, entry.license, entry.annotation,
                          entry.subjects, entry.expectedIn, entry.expectedOut)
            )  # fmt: skip
        return clips, None

    @classmethod
    def load(cls, directory: Path, *, extra_dir: Path | None = None) -> "Catalog":
        clips, problem = cls._load_dir(directory)
        if problem is not None:
            return cls([], problem)
        if extra_dir is not None and (extra_dir / "manifest.json").is_file():
            extra_clips, _ = cls._load_dir(extra_dir)
            seen = {c.sample_id for c in clips}
            clips.extend(c for c in extra_clips if c.sample_id not in seen)
        return cls(clips)

    def get(self, sample_id: str) -> ClipEntry:
        try:
            return self._by_id[sample_id]
        except KeyError:
            raise CatalogError("unknown sample") from None

    @staticmethod
    def verify(clip: ClipEntry, *, max_bytes: int = 200_000_000) -> None:
        """Compare the clip's bytes with the manifest hash before it is used on each open."""
        stat = clip.video_path.stat()
        if not 0 < stat.st_size <= max_bytes:
            raise CatalogError("sample outside byte limit")
        remaining = max_bytes
        digest = hashlib.sha256()
        with clip.video_path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1 << 20), b""):
                remaining -= len(chunk)
                if remaining < 0:
                    raise CatalogError("sample exceeds the byte limit")
                digest.update(chunk)
        if digest.hexdigest() != clip.sha256:
            raise CatalogError("sample bytes do not match the manifest hash")
