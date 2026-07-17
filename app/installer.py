from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
import threading
import venv
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import requests

from app.catalog import Catalog, ModelSpec
from app.paths import LOGS_DIR, ROOT, ensure_dirs, env_dir, model_dir

ProgressCb = Callable[[str, float], None]
LogCb = Callable[[str], None]


@dataclass
class InstallResult:
    ok: bool
    message: str


class InstallCancelled(Exception):
    pass


class ModelInstaller:
    def __init__(self, catalog: Catalog) -> None:
        ensure_dirs()
        self.catalog = catalog
        self._cancel = threading.Event()
        self._lock = threading.Lock()
        self._busy = False

    @property
    def busy(self) -> bool:
        return self._busy

    def cancel(self) -> None:
        self._cancel.set()

    def _check_cancel(self) -> None:
        if self._cancel.is_set():
            raise InstallCancelled("用户取消")

    def disk_free_gb(self, path: Path) -> float:
        return shutil.disk_usage(path).free / (1024**3)

    def install(
        self,
        model_id: str,
        on_progress: ProgressCb | None = None,
        on_log: LogCb | None = None,
        min_free_gb: float = 2.0,
    ) -> InstallResult:
        with self._lock:
            if self._busy:
                return InstallResult(False, "已有安装任务进行中")
            self._busy = True
            self._cancel.clear()

        log = on_log or (lambda _m: None)
        progress = on_progress or (lambda _m, _p: None)

        try:
            model = self.catalog.get(model_id)
            if model is None:
                return InstallResult(False, f"未知模型：{model_id}")
            if not model.enabled:
                return InstallResult(False, model.disabled_reason or "该模型不可用")

            target = model_dir(model.id)
            target.mkdir(parents=True, exist_ok=True)

            free = self.disk_free_gb(target)
            if free < min_free_gb:
                return InstallResult(False, f"磁盘空间不足：剩余 {free:.1f}GB，至少需要 {min_free_gb}GB")

            tmpl = self.catalog.env_templates.get(model.env_template)
            if tmpl is None:
                return InstallResult(False, f"缺少环境模板：{model.env_template}")

            progress("准备环境", 0.05)
            log(f"开始安装：{model.name}")

            if not tmpl.builtin:
                self._ensure_venv(tmpl.id, tmpl.packages, progress, log)
            else:
                log("内置环境，跳过 venv 创建")
                progress("内置环境", 0.35)

            self._download_files(model, target, progress, log)

            marker = target / model.ready_marker
            if not marker.exists():
                marker.write_text("ready\n", encoding="utf-8")

            # Optional DirectML probe
            if any(d.filename.endswith(".onnx") for d in model.download):
                self._probe_onnx(target, log)

            progress("完成", 1.0)
            log(f"安装完成：{model.name}")
            return InstallResult(True, "已就绪")
        except InstallCancelled as e:
            log(str(e))
            return InstallResult(False, str(e))
        except Exception as e:
            log(f"安装失败：{e}")
            self._append_log(model_id, f"ERROR: {e}")
            return InstallResult(False, f"安装失败：{e}")
        finally:
            self._busy = False

    def repair(self, model_id: str, on_progress: ProgressCb | None = None, on_log: LogCb | None = None) -> InstallResult:
        model = self.catalog.get(model_id)
        if model is None:
            return InstallResult(False, "未知模型")
        root = model_dir(model.id)
        if root.exists():
            shutil.rmtree(root, ignore_errors=True)
        return self.install(model_id, on_progress=on_progress, on_log=on_log)

    def import_local_onnx(self, model_id: str, src: Path) -> InstallResult:
        model = self.catalog.get(model_id)
        if model is None:
            return InstallResult(False, "未知模型")
        if not model.supports_local_import:
            return InstallResult(False, "该模型不支持本地导入")
        if not src.exists() or src.suffix.lower() != ".onnx":
            return InstallResult(False, "请选择有效的 .onnx 文件")
        dest_dir = model_dir(model.id)
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / src.name
        shutil.copy2(src, dest)
        marker = dest_dir / model.ready_marker
        if not marker.exists():
            marker.write_text("ready\n", encoding="utf-8")
        return InstallResult(True, f"已导入：{dest.name}")

    def _ensure_venv(self, template_id: str, packages: list[str], progress: ProgressCb, log: LogCb) -> None:
        venv_path = env_dir(template_id)
        py = venv_path / "Scripts" / "python.exe"
        if not py.exists():
            log(f"创建虚拟环境：{venv_path}")
            progress("创建虚拟环境", 0.1)
            self._check_cancel()
            builder = venv.EnvBuilder(with_pip=True, clear=False)
            builder.create(venv_path)
        else:
            log(f"复用虚拟环境：{venv_path}")

        progress("安装依赖", 0.2)
        if packages:
            cmd = [str(py), "-m", "pip", "install", "--upgrade", "pip"]
            self._run(cmd, log)
            self._check_cancel()
            cmd = [str(py), "-m", "pip", "install", *packages]
            self._run(cmd, log)
        progress("环境就绪", 0.4)

    def _download_files(self, model: ModelSpec, target: Path, progress: ProgressCb, log: LogCb) -> None:
        items = model.download
        if not items:
            log("无远程文件，仅标记环境就绪")
            progress("写入就绪标记", 0.9)
            return

        for i, item in enumerate(items):
            self._check_cancel()
            dest = target / item.filename
            if dest.exists() and dest.stat().st_size > 0:
                log(f"已存在，跳过：{item.filename}")
            else:
                self._fetch_item(item.url, dest, log)
                if item.sha256:
                    digest = hashlib.sha256(dest.read_bytes()).hexdigest()
                    if digest.lower() != item.sha256.lower():
                        dest.unlink(missing_ok=True)
                        raise RuntimeError(f"校验失败：{item.filename}")
            ratio = 0.4 + 0.5 * ((i + 1) / max(len(items), 1))
            progress(f"下载 {item.filename}", ratio)

    def _fetch_item(self, url: str, dest: Path, log: LogCb) -> None:
        """支持 local:相对路径 与 http(s) 下载。"""
        dest.parent.mkdir(parents=True, exist_ok=True)
        if url.startswith("local:"):
            rel = url[len("local:") :].lstrip("/\\")
            src = ROOT / rel
            if not src.exists():
                raise RuntimeError(f"本地资源不存在：{src}")
            log(f"复制本地资源：{src}")
            shutil.copy2(src, dest)
            return
        self._download(url, dest, log)

    def _download(self, url: str, dest: Path, log: LogCb) -> None:
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(dest.suffix + ".part")
        # 国内网络对 GitHub 不稳定：拉长超时，失败给出可读错误
        with requests.get(url, stream=True, timeout=(15, 120)) as r:
            r.raise_for_status()
            total = int(r.headers.get("content-length") or 0)
            done = 0
            with tmp.open("wb") as f:
                for chunk in r.iter_content(chunk_size=1024 * 256):
                    self._check_cancel()
                    if not chunk:
                        continue
                    f.write(chunk)
                    done += len(chunk)
                    if total:
                        log(f"下载中 {done / total * 100:.1f}%")
        tmp.replace(dest)

    def _probe_onnx(self, target: Path, log: LogCb) -> None:
        onnx_files = list(target.glob("*.onnx"))
        if not onnx_files:
            return
        try:
            import onnxruntime as ort

            providers = []
            available = ort.get_available_providers()
            if "DmlExecutionProvider" in available:
                providers.append("DmlExecutionProvider")
            providers.append("CPUExecutionProvider")
            sess = ort.InferenceSession(str(onnx_files[0]), providers=providers)
            used = sess.get_providers()
            log(f"ONNX 自检通过，providers={used}")
        except Exception as e:
            log(f"ONNX 自检警告：{e}（仍标记已下载，推理时将尝试降级）")

    def _run(self, cmd: list[str], log: LogCb) -> None:
        log("$ " + " ".join(cmd))
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        assert proc.stdout is not None
        for line in proc.stdout:
            self._check_cancel()
            log(line.rstrip())
        code = proc.wait()
        if code != 0:
            raise RuntimeError(f"命令失败（{code}）：{' '.join(cmd)}")

    def _append_log(self, model_id: str, message: str) -> None:
        LOGS_DIR.mkdir(parents=True, exist_ok=True)
        path = LOGS_DIR / f"install_{model_id}.log"
        with path.open("a", encoding="utf-8") as f:
            f.write(message + "\n")
