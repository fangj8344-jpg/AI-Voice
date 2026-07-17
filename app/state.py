from __future__ import annotations

import json
from dataclasses import dataclass, asdict
from pathlib import Path

from app.paths import STATE_FILE, ensure_dirs


@dataclass
class AppState:
    topmost: bool = False
    selected_model_id: str = ""
    denoise_enabled: bool = True
    denoise_strength: str = "中"
    last_input_device: str | None = None

    @classmethod
    def load(cls, path: Path | None = None) -> "AppState":
        ensure_dirs()
        p = path or STATE_FILE
        if not p.exists():
            return cls()
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            return cls(
                topmost=bool(data.get("topmost", False)),
                selected_model_id=str(data.get("selected_model_id", "")),
                denoise_enabled=bool(data.get("denoise_enabled", True)),
                denoise_strength=str(data.get("denoise_strength", "中")),
                last_input_device=data.get("last_input_device"),
            )
        except Exception:
            return cls()

    def save(self, path: Path | None = None) -> None:
        ensure_dirs()
        p = path or STATE_FILE
        p.write_text(json.dumps(asdict(self), ensure_ascii=False, indent=2), encoding="utf-8")
