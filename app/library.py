from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, asdict
from datetime import datetime
from pathlib import Path

from app.paths import LIBRARY_FILE, RECORDINGS_DIR, ensure_dirs


@dataclass
class Clip:
    id: str
    path: str
    created_at: str
    duration_sec: float
    note: str
    denoised: bool
    device_name: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Clip":
        return cls(
            id=data["id"],
            path=data["path"],
            created_at=data.get("created_at", ""),
            duration_sec=float(data.get("duration_sec", 0)),
            note=data.get("note", ""),
            denoised=bool(data.get("denoised", False)),
            device_name=data.get("device_name", ""),
        )


class Library:
    def __init__(self, path: Path | None = None) -> None:
        ensure_dirs()
        self.path = path or LIBRARY_FILE
        self.clips: list[Clip] = []
        self.load()

    def load(self) -> None:
        if not self.path.exists():
            self.clips = []
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            self.clips = [Clip.from_dict(x) for x in raw.get("clips", [])]
        except Exception:
            self.clips = []

    def save(self) -> None:
        ensure_dirs()
        payload = {"clips": [c.to_dict() for c in self.clips]}
        self.path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def add(
        self,
        file_path: Path,
        duration_sec: float,
        note: str,
        denoised: bool,
        device_name: str = "",
    ) -> Clip:
        clip = Clip(
            id=uuid.uuid4().hex[:12],
            path=str(file_path.resolve()),
            created_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            duration_sec=round(duration_sec, 2),
            note=note.strip(),
            denoised=denoised,
            device_name=device_name,
        )
        self.clips.insert(0, clip)
        self.save()
        return clip

    def update_note(self, clip_id: str, note: str) -> bool:
        for c in self.clips:
            if c.id == clip_id:
                c.note = note.strip()
                self.save()
                return True
        return False

    def delete(self, clip_id: str, remove_file: bool = True) -> bool:
        for i, c in enumerate(self.clips):
            if c.id == clip_id:
                if remove_file:
                    p = Path(c.path)
                    if p.exists():
                        p.unlink(missing_ok=True)
                self.clips.pop(i)
                self.save()
                return True
        return False

    def get(self, clip_id: str) -> Clip | None:
        for c in self.clips:
            if c.id == clip_id:
                return c
        return None

    def search(self, keyword: str) -> list[Clip]:
        kw = keyword.strip().lower()
        if not kw:
            return list(self.clips)
        return [c for c in self.clips if kw in c.note.lower() or kw in c.created_at.lower()]

    @staticmethod
    def new_recording_path(suffix: str = ".wav") -> Path:
        RECORDINGS_DIR.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        return RECORDINGS_DIR / f"rec_{stamp}{suffix}"
