from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import numpy as np
import soundfile as sf

from app.catalog import Catalog, ModelSpec
from app.denoise import denoise_audio
from app.paths import EXPORTS_DIR, ensure_dirs, model_dir


@dataclass
class InferenceResult:
    ok: bool
    message: str
    output_path: str | None = None
    backend: str = ""


class LocalInference:
    def __init__(self, catalog: Catalog) -> None:
        ensure_dirs()
        self.catalog = catalog

    def run(
        self,
        model_id: str,
        audio: np.ndarray,
        sample_rate: int,
        text: str,
        denoise: bool = True,
        denoise_strength: str = "中",
    ) -> InferenceResult:
        model = self.catalog.get(model_id)
        if model is None:
            return InferenceResult(False, "未选择有效模型")
        if self.catalog.status_of(model) != "已就绪":
            return InferenceResult(False, "模型未就绪，请先在「模型与环境」页安装")

        processed = audio
        if denoise and model.type != "DENOISE":
            processed = denoise_audio(audio, sample_rate, denoise_strength)
        if model.type == "DENOISE":
            processed = denoise_audio(audio, sample_rate, denoise_strength)

        EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        out = EXPORTS_DIR / f"out_{model.id}_{stamp}.wav"

        if model.type == "TTS":
            # 占位：将输入麦声音保存，并写入文字 sidecar，后续可替换为真实 TTS
            sf.write(str(out), processed, sample_rate)
            sidecar = out.with_suffix(".txt")
            sidecar.write_text(text or "(空文字)", encoding="utf-8")
            return InferenceResult(True, "TTS 占位完成：已导出音频与文字旁路文件", str(out), "CPU")

        if model.type == "ASR":
            backend = self._probe_backend(model)
            # 首版：尚无完整 Whisper ONNX 解码，输出音频并给出提示文本占位
            sf.write(str(out), processed, sample_rate)
            guess = text.strip() or "（ASR 占位）未接入完整 Whisper 解码；音频已保存，可后续替换真实识别。"
            note = out.with_suffix(".asr.txt")
            note.write_text(guess, encoding="utf-8")
            return InferenceResult(True, f"ASR 占位完成（后端 {backend}）：{guess}", str(out), backend)

        if model.type == "VC":
            backend = self._probe_backend(model)
            # 首版 VC：做轻度处理占位（增益归一 + 可选降噪），真正 RVC 权重可本地导入后扩展
            y = processed.astype(np.float32)
            if y.ndim > 1:
                y = y[:, 0]
            peak = float(np.max(np.abs(y))) if y.size else 0.0
            if peak > 1e-6:
                y = y / peak * 0.9
            # 简单音色着色占位：轻微高通感（差分）混合，便于听出「处理过」
            if y.size > 1:
                colored = y.copy()
                colored[1:] = 0.85 * y[1:] + 0.15 * (y[1:] - y[:-1])
                y = np.clip(colored, -1.0, 1.0)
            sf.write(str(out), y, sample_rate)
            meta = out.with_suffix(".meta.txt")
            meta.write_text(
                f"model={model.id}\ntext={text}\nbackend={backend}\nnote=VC placeholder pipeline\n",
                encoding="utf-8",
            )
            return InferenceResult(
                True,
                f"VC 本地处理完成（{backend}）。若已导入真实 RVC ONNX，后续版本将替换此占位算法。",
                str(out),
                backend,
            )

        if model.type == "DENOISE":
            sf.write(str(out), processed, sample_rate)
            return InferenceResult(True, "降噪完成", str(out), "CPU")

        sf.write(str(out), processed, sample_rate)
        return InferenceResult(True, "已导出处理结果", str(out), "CPU")

    def _probe_backend(self, model: ModelSpec) -> str:
        root = model_dir(model.id)
        onnx_files = list(root.glob("*.onnx"))
        if not onnx_files:
            return "CPU"
        try:
            import onnxruntime as ort

            available = ort.get_available_providers()
            providers = []
            if "DmlExecutionProvider" in available and "DirectML" in model.backend:
                providers.append("DmlExecutionProvider")
            providers.append("CPUExecutionProvider")
            sess = ort.InferenceSession(str(onnx_files[0]), providers=providers)
            used = sess.get_providers()[0]
            if "Dml" in used:
                return "DirectML"
            return "CPU"
        except Exception:
            return "CPU"
