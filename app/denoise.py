from __future__ import annotations

import numpy as np


STRENGTH_MAP = {
    "低": 0.35,
    "中": 0.65,
    "高": 0.9,
}


def denoise_audio(
    audio: np.ndarray,
    sample_rate: int,
    strength: str = "中",
) -> np.ndarray:
    """使用 noisereduce 做本地降噪；失败时返回原音频。"""
    try:
        import noisereduce as nr
    except Exception:
        return audio

    prop = STRENGTH_MAP.get(strength, 0.65)
    mono = audio
    if audio.ndim > 1:
        mono = audio[:, 0]

    reduced = nr.reduce_noise(
        y=mono.astype(np.float32),
        sr=sample_rate,
        prop_decrease=prop,
        stationary=True,
    )
    if audio.ndim > 1:
        out = audio.copy()
        out[:, 0] = reduced[: out.shape[0]]
        return out
    return reduced.astype(np.float32)
