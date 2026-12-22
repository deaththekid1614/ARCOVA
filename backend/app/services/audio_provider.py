from __future__ import annotations

import math
import re
import struct
import sys
import wave
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path

from app.config import settings

# Ensure project root is importable so ai_pipeline.* works
_PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))


class AudioProviderError(RuntimeError):
    pass


@dataclass
class WordTiming:
    word: str
    start_ms: int
    end_ms: int


@dataclass
class VoiceSynthesisResult:
    provider: str
    model: str
    duration_ms: int
    sample_rate: int
    channels: int
    word_timings: list[WordTiming] = field(default_factory=list)
    estimated_cost_usd: float | None = None
    raw_metadata: dict | None = None


class AudioProvider(ABC):
    name: str = "base"
    model: str = "base-model"

    @abstractmethod
    def synthesize_scene(
        self,
        *,
        narration_text: str,
        voice_profile: str,
        target_duration_ms: int | None = None,
        speed: float = 1.0,
        master_wav_path: Path | None = None,
    ) -> VoiceSynthesisResult:
        raise NotImplementedError


def _split_words(text: str) -> list[str]:
    words = re.findall(r"\S+", (text or "").strip())
    return words or ["..."]


def _estimate_local_duration_ms(text: str, speed: float) -> int:
    words = len(_split_words(text))
    base_ms = int((words / 2.6) * 1000)
    adjusted = int(base_ms / max(0.5, min(2.0, speed)))
    return max(1200, min(180000, adjusted))


def _proportional_word_timings(words: list[str], duration_ms: int) -> list[WordTiming]:
    if not words or duration_ms <= 0:
        return []
    weights = [max(1, len(w)) for w in words]
    total_weight = sum(weights)
    timings: list[WordTiming] = []
    prev_end = 0
    cum_weight = 0
    n = len(words)
    for idx, (word, weight) in enumerate(zip(words, weights)):
        cum_weight += weight
        if idx == n - 1:
            end = duration_ms
        else:
            raw_end = int(round(duration_ms * cum_weight / total_weight))
            end = max(prev_end + 10, min(duration_ms - 10, raw_end))
        start = prev_end
        if end <= start:
            end = min(duration_ms, start + 10)
        timings.append(WordTiming(word=word, start_ms=start, end_ms=end))
        prev_end = end
    return timings


def _write_sine_wav(path: Path, duration_sec: float, sample_rate: int, channels: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    n_samples = max(1, int(sample_rate * max(0.2, duration_sec)))
    amplitude = 5200
    freq = 330.0
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        for i in range(n_samples):
            val = amplitude * math.sin(2 * math.pi * freq * i / sample_rate)
            val += int(amplitude * 0.35 * math.sin(2 * math.pi * (freq * 1.5) * i / sample_rate))
            clamped = max(-32767, min(32767, int(val)))
            packed = struct.pack("<h", clamped)
            for _ in range(channels):
                frames.extend(packed)
        wf.writeframes(bytes(frames))


class LocalSynthAudioProvider(AudioProvider):
    """Deterministic sine-tone placeholder. Used by tests and as offline fallback."""

    name = "local_synth"
    model = "local-synth-v1"

    def synthesize_scene(
        self,
        *,
        narration_text: str,
        voice_profile: str,
        target_duration_ms: int | None = None,
        speed: float = 1.0,
        master_wav_path: Path | None = None,
    ) -> VoiceSynthesisResult:
        text = (narration_text or "").strip()
        if not text:
            raise AudioProviderError("Narration text cannot be empty.")

        duration_ms = (
            int(target_duration_ms)
            if target_duration_ms and target_duration_ms > 0
            else _estimate_local_duration_ms(text, speed)
        )
        sample_rate = settings.AUDIO_SAMPLE_RATE
        channels = settings.AUDIO_CHANNELS

        if master_wav_path is not None:
            _write_sine_wav(
                master_wav_path,
                duration_sec=duration_ms / 1000.0,
                sample_rate=sample_rate,
                channels=channels,
            )

        words = _split_words(text)
        timings = _proportional_word_timings(words, duration_ms)

        return VoiceSynthesisResult(
            provider=self.name,
            model=self.model,
            duration_ms=duration_ms,
            sample_rate=sample_rate,
            channels=channels,
            word_timings=timings,
            estimated_cost_usd=0.0,
            raw_metadata={"voice_profile": voice_profile, "speed": speed},
        )


class KokoroAudioProvider(AudioProvider):
    """Real speech using Kokoro-82M (Apache 2.0). Word timings are filled by Whisper later."""

    name = "kokoro"
    model = "kokoro-82M"

    def __init__(self) -> None:
        self._engine = None

    def _get_engine(self):
        if self._engine is None:
            try:
                from ai_pipeline.voice_engine.kokoro_provider import KokoroTTS
            except ImportError as exc:
                raise AudioProviderError(
                    "Kokoro provider unavailable. Install deps and remove broken spacy-transformer packages."
                ) from exc
            self._engine = KokoroTTS(
                lang_code=settings.KOKORO_LANG_CODE,
                voice=settings.KOKORO_VOICE,
                speed=settings.KOKORO_SPEED,
                device=settings.KOKORO_DEVICE,
                sample_rate=settings.AUDIO_SAMPLE_RATE,
            )
        return self._engine

    def synthesize_scene(
        self,
        *,
        narration_text: str,
        voice_profile: str,
        target_duration_ms: int | None = None,
        speed: float = 1.0,
        master_wav_path: Path | None = None,
    ) -> VoiceSynthesisResult:
        text = (narration_text or "").strip()
        if not text:
            raise AudioProviderError("Narration text cannot be empty.")
        if master_wav_path is None:
            raise AudioProviderError("KokoroAudioProvider requires master_wav_path.")

        engine = self._get_engine()
        try:
            meta = engine.synthesize(text, master_wav_path, speed=speed)
        except Exception as exc:
            raise AudioProviderError(f"Kokoro synthesis failed: {exc}") from exc

        # Word timings intentionally empty — File 8 voice_engine fills via Whisper.
        return VoiceSynthesisResult(
            provider=self.name,
            model=self.model,
            duration_ms=int(meta.get("duration_ms") or 0),
            sample_rate=int(meta.get("sample_rate") or settings.AUDIO_SAMPLE_RATE),
            channels=int(meta.get("channels") or 1),
            word_timings=[],
            estimated_cost_usd=0.0,
            raw_metadata={
                "voice_profile": voice_profile,
                "voice": meta.get("voice"),
                "lang_code": meta.get("lang_code"),
                "speed": speed,
                "byte_size": meta.get("byte_size"),
            },
        )


class HostedTtsAudioProvider(AudioProvider):
    """Adapter slot for hosted TTS providers (selected via AI_VOICE_PROVIDER + AI_VOICE_API_KEY)."""

    name = "hosted_tts"
    model = "hosted-tts-configurable"

    def synthesize_scene(
        self,
        *,
        narration_text: str,
        voice_profile: str,
        target_duration_ms: int | None = None,
        speed: float = 1.0,
        master_wav_path: Path | None = None,
    ) -> VoiceSynthesisResult:
        provider_id = (settings.AI_VOICE_PROVIDER or "").strip()
        if not settings.AI_VOICE_API_KEY:
            raise AudioProviderError(
                f"AI_VOICE_PROVIDER='{provider_id}' requires AI_VOICE_API_KEY, but none is configured."
            )
        raise AudioProviderError(
            "Hosted TTS adapter is configured but not implemented yet. "
            "Keep AI_VOICE_PROVIDER=kokoro or local_synth for Stage 5A."
        )


def get_audio_provider(provider_name: str | None = None) -> AudioProvider:
    chosen = (provider_name or settings.AI_VOICE_PROVIDER or "local_synth").strip().lower()
    if chosen in {"local_synth", "local", "synth"}:
        return LocalSynthAudioProvider()
    if chosen in {"kokoro", "kokoro_tts"}:
        return KokoroAudioProvider()
    if chosen in {"hosted_tts", "hosted", "tts"}:
        return HostedTtsAudioProvider()
    raise AudioProviderError(f"Unknown AI_VOICE_PROVIDER '{chosen}'.")