from __future__ import annotations

import io
import math
import re
import struct
import sys
import wave
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path

import httpx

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


def get_groq_api_settings() -> tuple[str, str]:
    """Return Groq API settings without requiring a second key for the same account."""
    key = (settings.AI_VOICE_API_KEY or "").strip()
    base_url = (settings.AI_VOICE_API_BASE_URL or "").strip()
    text_base_url = (settings.AI_TEXT_API_BASE_URL or "").strip()
    if not key and "api.groq.com" in text_base_url.lower():
        key = (settings.AI_TEXT_API_KEY or "").strip()
        base_url = base_url or text_base_url
    if not base_url:
        base_url = "https://api.groq.com/openai/v1"
    if not key:
        raise AudioProviderError("Groq speech requires a configured Groq API key.")
    if "api.groq.com" not in base_url.lower():
        raise AudioProviderError("Groq speech must use the Groq OpenAI-compatible API base URL.")
    return key, base_url.rstrip("/")


def _split_orpheus_input(text: str, max_chars: int = 180) -> list[str]:
    """Split narration at word boundaries under Groq Orpheus's 200-character cap."""
    chunks: list[str] = []
    current = ""
    for word in re.findall(r"\S+", text):
        if len(word) > max_chars:
            raise AudioProviderError("A single narration token exceeds the speech provider limit.")
        candidate = f"{current} {word}".strip()
        if current and len(candidate) > max_chars:
            chunks.append(current)
            current = word
        else:
            current = candidate
        if re.search(r"[.!?;:]$", current) and len(current) >= max_chars // 2:
            chunks.append(current)
            current = ""
    if current:
        chunks.append(current)
    return chunks


class GroqOrpheusAudioProvider(AudioProvider):
    """Low-latency hosted English TTS using Groq's Orpheus speech endpoint."""

    name = "groq_orpheus"

    def __init__(self) -> None:
        self.model = settings.GROQ_TTS_MODEL

    def synthesize_scene(
        self,
        *,
        narration_text: str,
        voice_profile: str,
        target_duration_ms: int | None = None,
        speed: float = 1.0,
        master_wav_path: Path | None = None,
    ) -> VoiceSynthesisResult:
        text = " ".join((narration_text or "").split())
        if not text:
            raise AudioProviderError("Narration text cannot be empty.")
        if master_wav_path is None:
            raise AudioProviderError("GroqOrpheusAudioProvider requires master_wav_path.")

        api_key, base_url = get_groq_api_settings()
        voice = (
            voice_profile.strip().lower()
            if voice_profile.strip().lower() in {"autumn", "diana", "hannah", "austin", "daniel", "troy"}
            else settings.GROQ_TTS_VOICE
        )
        chunks = _split_orpheus_input(text)
        wave_frames: list[bytes] = []
        wave_params: tuple[int, int, int, str, str] | None = None
        total_frames = 0
        byte_size = 0
        try:
            with httpx.Client(timeout=settings.AI_VOICE_TIMEOUT_SECONDS) as client:
                for chunk in chunks:
                    response = client.post(
                        f"{base_url}/audio/speech",
                        headers={"Authorization": f"Bearer {api_key}"},
                        json={
                            "model": self.model,
                            "input": chunk,
                            "voice": voice,
                            "response_format": "wav",
                        },
                    )
                    response.raise_for_status()
                    byte_size += len(response.content)
                    with wave.open(io.BytesIO(response.content), "rb") as wav:
                        params = wav.getparams()
                        current_params = (
                            params.nchannels,
                            params.sampwidth,
                            params.framerate,
                            params.comptype,
                            params.compname,
                        )
                        if wave_params is None:
                            wave_params = current_params
                        elif current_params[:5] != wave_params[:5]:
                            raise AudioProviderError("Groq returned inconsistent WAV formats between speech chunks.")
                        frames = wav.readframes(params.nframes)
                        wave_frames.append(frames)
                        total_frames += params.nframes
        except (httpx.HTTPError, OSError, wave.Error) as exc:
            raise AudioProviderError("Groq Orpheus speech request failed.") from exc

        if wave_params is None or not wave_frames:
            raise AudioProviderError("Groq Orpheus returned no audio chunks.")
        channels, sample_width, sample_rate, compression, compression_name = wave_params
        if compression != "NONE":
            raise AudioProviderError("Groq Orpheus returned a compressed WAV format that is not supported.")

        master_wav_path.parent.mkdir(parents=True, exist_ok=True)
        silence = b"\x00" * (int(sample_rate * 0.06) * channels * sample_width)
        with wave.open(str(master_wav_path), "wb") as output:
            output.setnchannels(channels)
            output.setsampwidth(sample_width)
            output.setframerate(sample_rate)
            output.setcomptype(compression, compression_name)
            output.writeframes(silence.join(wave_frames))

        duration_ms = int(round(total_frames * 1000 / sample_rate)) + max(0, len(wave_frames) - 1) * 60
        return VoiceSynthesisResult(
            provider=self.name,
            model=self.model,
            duration_ms=duration_ms,
            sample_rate=sample_rate,
            channels=channels,
            word_timings=[],
            estimated_cost_usd=None,
            raw_metadata={"voice": voice, "chunks": len(chunks), "byte_size": byte_size},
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
    if chosen in {"groq_orpheus", "orpheus", "groq_tts"}:
        return GroqOrpheusAudioProvider()
    if chosen in {"hosted_tts", "hosted", "tts"}:
        return HostedTtsAudioProvider()
    raise AudioProviderError(f"Unknown AI_VOICE_PROVIDER '{chosen}'.")
