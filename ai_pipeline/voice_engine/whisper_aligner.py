"""Word-level timing alignment via faster-whisper (free, local).

Stateless engine: given a WAV file, returns word start/end times in ms.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any


class WhisperAligner:
    """Uses faster-whisper to get accurate word timings from a WAV file."""

    def __init__(
        self,
        model_size: str = "base",
        device: str = "cpu",
        compute_type: str = "int8",
    ) -> None:
        self.model_size = model_size
        self.device = device
        self.compute_type = compute_type
        self._model: Any = None

    def _ensure_model(self) -> Any:
        if self._model is None:
            try:
                from faster_whisper import WhisperModel
            except ImportError as exc:
                raise RuntimeError(
                    "faster-whisper package not installed. Run: pip install faster-whisper"
                ) from exc
            self._model = WhisperModel(
                self.model_size,
                device=self.device,
                compute_type=self.compute_type,
            )
        return self._model

    def align(
        self,
        audio_path: Path,
        language: str = "en",
    ) -> dict[str, Any]:
        if not audio_path.is_file():
            raise FileNotFoundError(f"Audio file not found: {audio_path}")
        model = self._ensure_model()

        segments, info = model.transcribe(
            str(audio_path),
            language=language,
            word_timestamps=True,
            vad_filter=False,
            beam_size=1,
        )

        words: list[dict[str, Any]] = []
        for segment in segments:
            seg_words = getattr(segment, "words", None) or []
            for w in seg_words:
                text = (getattr(w, "word", "") or "").strip()
                if not text:
                    continue
                words.append(
                    {
                        "word": text,
                        "start_ms": int(round(w.start * 1000)),
                        "end_ms": int(round(w.end * 1000)),
                    }
                )

        words.sort(key=lambda w: w["start_ms"])

        return {
            "duration_ms": int(round(info.duration * 1000)),
            "language": info.language,
            "word_count": len(words),
            "words": words,
        }