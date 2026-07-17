from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"
MODELS_CONFIG = CONFIG_DIR / "models.json"
DATA_DIR = ROOT / "data"
RECORDINGS_DIR = DATA_DIR / "recordings"
EXPORTS_DIR = DATA_DIR / "exports"
LIBRARY_FILE = DATA_DIR / "library.json"
MODELS_DIR = ROOT / "models"
ENVS_DIR = ROOT / "envs"
LOGS_DIR = ROOT / "logs"
STATE_FILE = DATA_DIR / "app_state.json"


def ensure_dirs() -> None:
    for path in (
        CONFIG_DIR,
        DATA_DIR,
        RECORDINGS_DIR,
        EXPORTS_DIR,
        MODELS_DIR,
        ENVS_DIR,
        LOGS_DIR,
    ):
        path.mkdir(parents=True, exist_ok=True)


def model_dir(model_id: str) -> Path:
    return MODELS_DIR / model_id


def env_dir(template_id: str) -> Path:
    return ENVS_DIR / template_id
