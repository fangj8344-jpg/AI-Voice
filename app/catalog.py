from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.paths import MODELS_CONFIG, ensure_dirs, model_dir


@dataclass
class DownloadItem:
    url: str
    filename: str
    sha256: str | None = None
    note: str | None = None


@dataclass
class ModelSpec:
    id: str
    name: str
    type: str
    size_hint: str
    vram_hint: str
    backend: list[str]
    recommend: str
    env_template: str
    description: str
    download: list[DownloadItem] = field(default_factory=list)
    ready_marker: str = "READY"
    supports_local_import: bool = False
    enabled: bool = True
    disabled_reason: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ModelSpec":
        downloads = [DownloadItem(**d) for d in data.get("download", [])]
        return cls(
            id=data["id"],
            name=data["name"],
            type=data["type"],
            size_hint=data.get("size_hint", ""),
            vram_hint=data.get("vram_hint", ""),
            backend=list(data.get("backend", [])),
            recommend=data.get("recommend", "可尝试"),
            env_template=data.get("env_template", ""),
            description=data.get("description", ""),
            download=downloads,
            ready_marker=data.get("ready_marker", "READY"),
            supports_local_import=bool(data.get("supports_local_import", False)),
            enabled=bool(data.get("enabled", True)),
            disabled_reason=data.get("disabled_reason", ""),
        )


@dataclass
class EnvTemplate:
    id: str
    display_name: str
    packages: list[str]
    builtin: bool = False


class Catalog:
    def __init__(self, config_path: Path | None = None) -> None:
        ensure_dirs()
        self.config_path = config_path or MODELS_CONFIG
        self.env_templates: dict[str, EnvTemplate] = {}
        self.models: list[ModelSpec] = []
        self.reload()

    def reload(self) -> None:
        with self.config_path.open("r", encoding="utf-8") as f:
            raw = json.load(f)
        self.env_templates = {}
        for tid, meta in raw.get("env_templates", {}).items():
            self.env_templates[tid] = EnvTemplate(
                id=tid,
                display_name=meta.get("display_name", tid),
                packages=list(meta.get("packages", [])),
                builtin=bool(meta.get("builtin", False)),
            )
        self.models = [ModelSpec.from_dict(m) for m in raw.get("models", [])]

    def get(self, model_id: str) -> ModelSpec | None:
        for m in self.models:
            if m.id == model_id:
                return m
        return None

    def status_of(self, model: ModelSpec) -> str:
        if not model.enabled:
            return "不可用"
        root = model_dir(model.id)
        marker = root / model.ready_marker
        if marker.exists():
            return "已就绪"
        # Also treat any imported .onnx as ready for import-capable models
        if model.supports_local_import and root.exists():
            if any(root.glob("*.onnx")):
                return "已就绪"
        if root.exists() and any(root.iterdir()):
            return "未完成"
        return "未安装"
