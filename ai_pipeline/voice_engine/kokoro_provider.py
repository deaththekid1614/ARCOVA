"""Kokoro-82M TTS provider — real speech, free, Apache 2.0.

Stateless engine: takes text + output path, writes a WAV, returns metadata.
Orchestration and DB state live in backend/app/services/voice_engine.py.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf

DEFAULT_SAMPLE_RATE = 24000


class KokoroTTS:
    """Wraps the `kokoro` Python package for real speech synthesis."""

    def __init__(
        self,
        lang_code: str = "a",
        voice: str = "af_heart",
        speed: float = 1.0,
        device: str = "cpu",
        sample_rate: int = DEFAULT_SAMPLE_RATE,
    ) -> None:
        self.lang_code = lang_code
        self.voice = voice
        self.speed = speed
        self.device = device
        self.sample_rate = sample_rate
        self._pipeline: Any = None

    def _ensure_pipeline(self) -> Any:
        if self._pipeline is None:
            try:
                from kokoro import KPipeline
            except ImportError as exc:
                raise RuntimeError(
                    "kokoro package not installed. Run: pip install kokoro>=0.9.4"
                ) from exc
            # Kokoro 0.9.x supports device= ; fall back gracefully if signature differs
            try:
                self._pipeline = KPipeline(lang_code=self.lang_code, device=self.device)
            except TypeError:
                self._pipeline = KPipeline(lang_code=self.lang_code)
        return self._pipeline

    def synthesize(
        self,
        text: str,
        output_path: Path,
        *,
        voice: str | None = None,
        speed: float | None = None,
    ) -> dict[str, Any]:
        cleaned = (text or "").strip()
        if not cleaned:
            raise ValueError("Text cannot be empty.")

        use_voice = voice or self.voice
        use_speed = float(speed) if speed is not None else float(self.speed)
        pipeline = self._ensure_pipeline()

        chunks: list[np.ndarray] = []
        for _gs, _ps, audio in pipeline(cleaned, voice=use_voice, speed=use_speed):
            if audio is None:
                continue
            arr = np.asarray(audio, dtype=np.float32)
            if arr.size > 0:
                chunks.append(arr)

        if not chunks:
            raise RuntimeError("Kokoro produced no audio for the given text.")

        full_audio = np.concatenate(chunks)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        sf.write(str(output_path), full_audio, self.sample_rate)

        duration_ms = int(round((len(full_audio) / self.sample_rate) * 1000))
        return {
            "duration_ms": duration_ms,
            "sample_rate": self.sample_rate,
            "channels": 1,
            "voice": use_voice,
            "lang_code": self.lang_code,
            "byte_size": output_path.stat().st_size,
        }