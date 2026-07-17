from __future__ import annotations

import platform
import shutil
from dataclasses import dataclass, asdict
from pathlib import Path


@dataclass
class HardwareInfo:
    os_name: str
    cpu: str
    gpu: str
    disk_free_gb: float
    backend: str
    notes: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def _read_cpu_name() -> str:
    try:
        import subprocess

        out = subprocess.check_output(
            ["wmic", "cpu", "get", "Name"],
            text=True,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(__import__("subprocess"), "CREATE_NO_WINDOW", 0),
        )
        lines = [x.strip() for x in out.splitlines() if x.strip() and x.strip().lower() != "name"]
        if lines:
            return lines[0]
    except Exception:
        pass
    return platform.processor() or "未知 CPU"


def _is_virtual_gpu(name: str) -> bool:
    n = name.lower()
    keywords = (
        "oray",
        "virtual",
        "idd",
        "basic render",
        "remote",
        "parsec",
        "gameviewer",
        "microsoft remote",
        "vnc",
    )
    return any(k in n for k in keywords)


def _read_gpu_name() -> str:
    try:
        import subprocess

        out = subprocess.check_output(
            ["wmic", "path", "win32_VideoController", "get", "Name"],
            text=True,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(__import__("subprocess"), "CREATE_NO_WINDOW", 0),
        )
        lines = [x.strip() for x in out.splitlines() if x.strip() and x.strip().lower() != "name"]
        real = [x for x in lines if not _is_virtual_gpu(x)]
        pool = real or lines
        if pool:
            for line in pool:
                low = line.lower()
                if "radeon" in low or "amd" in low:
                    return line
            for line in pool:
                low = line.lower()
                if "nvidia" in low or "geforce" in low or "rtx" in low or "gtx" in low:
                    return line
            return pool[0]
    except Exception:
        pass
    return "未知 GPU"


def detect_onnx_backend() -> str:
    try:
        import onnxruntime as ort

        providers = ort.get_available_providers()
        if "DmlExecutionProvider" in providers:
            return "DirectML"
        if "CUDAExecutionProvider" in providers:
            return "CUDA"
        return "CPU"
    except Exception:
        return "未知（未安装 onnxruntime）"


def detect_hardware(root: Path | None = None) -> HardwareInfo:
    target = root or Path(".")
    usage = shutil.disk_usage(target)
    free_gb = usage.free / (1024**3)
    gpu = _read_gpu_name()
    backend = detect_onnx_backend()
    notes = []
    if "amd" in gpu.lower() or "radeon" in gpu.lower():
        notes.append("检测到 AMD GPU，优先 DirectML / CPU，不使用 CUDA 训练套件")
    if free_gb < 20:
        notes.append(f"磁盘剩余约 {free_gb:.1f}GB，建议预留 ≥ 20GB")
    return HardwareInfo(
        os_name=f"{platform.system()} {platform.release()}",
        cpu=_read_cpu_name(),
        gpu=gpu,
        disk_free_gb=round(free_gb, 2),
        backend=backend,
        notes="；".join(notes),
    )
