from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

import httpx

from app.config import settings
from app.services.audio_provider import (
    AudioProvider,
    AudioProviderError,
    VoiceSynthesisResult,
    get_audio_provider,
    get_groq_api_settings,
)
from app.services.media import get_media_root
from app.services.scene_contract import CONTRACT_VERSION, scene_cache_key

# Ensure project root is importable so ai_pipeline.* works
_PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))


class VoiceEngineError(RuntimeError):
    pass


@dataclass
class VoiceSceneResult:
    scene_id: str
    sequence_index: int
    lesson_key: str
    provider: str
    model: str
    cache_key: str
    cached: bool
    duration_ms: int
    voice_asset_key: str
    playback_asset_key: str | None
    subtitle_asset_key: str
    word_timings_key: str
    words_count: int
    estimated_cost_usd: float | None = None
    qa_flags: list[str] = field(default_factory=list)


def _fmt_vtt_ts(ms: int) -> str:
    if ms < 0:
        ms = 0
    h = ms // 3600000
    m = (ms % 3600000) // 60000
    s = (ms % 60000) // 1000
    r = ms % 1000
    return f"{h:02d}:{m:02d}:{s:02d}.{r:03d}"


def _build_vtt_from_word_timings(
    word_timings: list[dict],
    duration_ms: int,
    max_words_per_cue: int = 8,
) -> str:
    cues: list[str] = []
    if not word_timings:
        cues.append(
            f"1\n{_fmt_vtt_ts(0)} --> {_fmt_vtt_ts(max(500, duration_ms))}\n(scene narration)\n"
        )
        return "WEBVTT\n\n" + "\n".join(cues)

    idx = 1
    chunk: list[dict] = []
    for wt in word_timings:
        chunk.append(wt)
        if len(chunk) >= max_words_per_cue:
            start = int(chunk[0].get("start_ms", 0))
            end = int(chunk[-1].get("end_ms", start + 300))
            end = min(duration_ms, max(end, start + 50))
            text = " ".join(
                str(w.get("word", "")).strip()
                for w in chunk
                if str(w.get("word", "")).strip()
            )
            if text:
                cues.append(
                    f"{idx}\n{_fmt_vtt_ts(start)} --> {_fmt_vtt_ts(end)}\n{text}\n"
                )
                idx += 1
            chunk = []

    if chunk:
        start = int(chunk[0].get("start_ms", 0))
        end = int(chunk[-1].get("end_ms", duration_ms))
        end = min(duration_ms, max(end, start + 50))
        text = " ".join(
            str(w.get("word", "")).strip()
            for w in chunk
            if str(w.get("word", "")).strip()
        )
        if text:
            cues.append(
                f"{idx}\n{_fmt_vtt_ts(start)} --> {_fmt_vtt_ts(end)}\n{text}\n"
            )

    return "WEBVTT\n\n" + "\n".join(cues)


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def _transcode_to_playback_mp3(master_wav: Path, mp3_path: Path, bitrate: str) -> bool:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return False
    mp3_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg,
        "-y",
        "-i",
        str(master_wav),
        "-codec:a",
        "libmp3lame",
        "-b:a",
        bitrate,
        str(mp3_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    return (
        proc.returncode == 0
        and mp3_path.is_file()
        and mp3_path.stat().st_size > 0
    )


def _read_json(path: Path) -> dict | None:
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _proportional_timings_from_text(text: str, duration_ms: int) -> list[dict]:
    words = re.findall(r"\S+", (text or "").strip())
    if not words or duration_ms <= 0:
        return []
    weights = [max(1, len(w)) for w in words]
    total = sum(weights)
    out: list[dict] = []
    prev_end = 0
    cum = 0
    for idx, (w, wt) in enumerate(zip(words, weights)):
        cum += wt
        if idx == len(words) - 1:
            end = duration_ms
        else:
            raw_end = int(round(duration_ms * cum / total))
            end = max(prev_end + 10, min(duration_ms - 10, raw_end))
        start = prev_end
        if end <= start:
            end = min(duration_ms, start + 10)
        out.append({"word": w, "start_ms": start, "end_ms": end})
        prev_end = end
    return out


def _normalize_word_timings(
    words_payload: list[dict],
    duration_ms: int,
) -> list[dict]:
    """Guarantee monotonic word timings that fit strictly inside [0, duration_ms]."""
    if not words_payload or duration_ms <= 0:
        return []

    max_end = max(int(w.get("end_ms", 0)) for w in words_payload)
    scale = 1.0
    if max_end > duration_ms and max_end > 0:
        scale = duration_ms / max_end

    normalized: list[dict] = []
    prev_end = 0
    n = len(words_payload)

    for idx, w in enumerate(words_payload):
        raw_start = int(w.get("start_ms", 0))
        raw_end = int(w.get("end_ms", raw_start + 40))
        start = int(round(raw_start * scale)) if scale != 1.0 else raw_start
        end = int(round(raw_end * scale)) if scale != 1.0 else raw_end

        start = max(prev_end, min(duration_ms - 1, start))
        if idx == n - 1:
            end = duration_ms
        else:
            end = max(start + 10, min(duration_ms, end))
        if end <= start:
            end = min(duration_ms, start + 10)

        normalized.append(
            {
                "word": str(w.get("word", "")),
                "start_ms": start,
                "end_ms": end,
            }
        )
        prev_end = end

    return normalized


def _whisper_align_words(
    wav_path: Path,
    *,
    language: str,
) -> list[dict]:
    """Run faster-whisper on generated audio and return [{word, start_ms, end_ms}]."""
    alignment_provider = str(
        settings.AI_VOICE_ALIGNMENT_PROVIDER or "auto"
    ).strip().lower()
    text_base = str(settings.AI_TEXT_API_BASE_URL or "").lower()
    groq_key_available = bool(
        (settings.AI_VOICE_API_KEY or "").strip()
        or (
            (settings.AI_TEXT_API_KEY or "").strip()
            and "api.groq.com" in text_base
        )
    )
    groq_tts_selected = str(settings.AI_VOICE_PROVIDER).strip().lower() in {
        "groq_orpheus",
        "orpheus",
        "groq_tts",
    }
    use_groq_alignment = (
        groq_tts_selected
        or alignment_provider in {"groq", "groq_whisper"}
        or (alignment_provider == "auto" and groq_key_available)
    )

    if use_groq_alignment:
        aligned: list[dict] = []
        try:
            api_key, base_url = get_groq_api_settings()
            with wav_path.open("rb") as audio_file:
                response = httpx.post(
                    f"{base_url}/audio/transcriptions",
                    headers={"Authorization": f"Bearer {api_key}"},
                    data={
                        "model": settings.GROQ_STT_MODEL,
                        "language": language or "en",
                        "response_format": "verbose_json",
                        "timestamp_granularities[]": "word",
                        "temperature": "0",
                    },
                    files={"file": (wav_path.name, audio_file, "audio/wav")},
                    timeout=settings.AI_VOICE_TIMEOUT_SECONDS,
                )
            response.raise_for_status()
            payload = response.json()
        except (AudioProviderError, httpx.HTTPError, OSError, ValueError) as exc:
            if alignment_provider != "auto" or groq_tts_selected:
                raise VoiceEngineError("Groq word alignment failed.") from exc
        else:
            words = payload.get("words") or []
            for word in words:
                text = str(word.get("word", "")).strip()
                if not text:
                    continue
                aligned.append(
                    {
                        "word": text,
                        "start_ms": int(round(float(word.get("start", 0)) * 1000)),
                        "end_ms": int(round(float(word.get("end", 0)) * 1000)),
                    }
                )
            if aligned:
                return aligned
            if alignment_provider != "auto":
                raise VoiceEngineError(
                    "Groq word alignment returned no words."
                )

    try:
        from ai_pipeline.voice_engine.whisper_aligner import WhisperAligner
    except Exception as exc:
        raise VoiceEngineError(f"Whisper aligner unavailable: {exc}") from exc

    aligner = WhisperAligner(
        model_size=settings.WHISPER_MODEL_SIZE,
        device=settings.WHISPER_DEVICE,
        compute_type=settings.WHISPER_COMPUTE_TYPE,
    )
    result = aligner.align(wav_path, language=language or "en")
    words = result.get("words") or []
    cleaned: list[dict] = []
    for w in words:
        text = str(w.get("word", "")).strip()
        if not text:
            continue
        cleaned.append(
            {
                "word": text,
                "start_ms": int(w.get("start_ms", 0)),
                "end_ms": int(w.get("end_ms", 0)),
            }
        )
    return cleaned


def synthesize_scene_voice(
    *,
    lesson_key: str,
    scene_id: str,
    sequence_index: int,
    narration_text: str,
    voice_profile: str | None = None,
    target_duration_ms: int | None = None,
    speed: float = 1.0,
    language: str = "en",
    contract_version: str = CONTRACT_VERSION,
    provider: AudioProvider | None = None,
    force_regenerate: bool = False,
) -> VoiceSceneResult:
    text = (narration_text or "").strip()
    if not text:
        raise VoiceEngineError("Scene narration_text cannot be empty.")
    if not lesson_key.strip():
        raise VoiceEngineError("lesson_key is required for voice synthesis.")
    if not scene_id.strip():
        raise VoiceEngineError("scene_id is required for voice synthesis.")

    chosen_provider = provider or get_audio_provider()
    profile = (
        (voice_profile or settings.VOICE_DEFAULT_PROFILE).strip()
        or settings.VOICE_DEFAULT_PROFILE
    )

    cache_key = scene_cache_key(
        contract_version=contract_version,
        lesson_id=lesson_key,
        scene_id=scene_id,
        narration_text=text,
        voice_profile=profile,
        speed=speed,
        provider=chosen_provider.name,
        model=chosen_provider.model,
        output_format="wav",
    )

    media_root = get_media_root()
    media_root.mkdir(parents=True, exist_ok=True)

    voice_key = f"audio/{lesson_key}/{scene_id}.wav"
    playback_key = f"audio/{lesson_key}/{scene_id}.mp3"
    timings_key = f"audio/{lesson_key}/{scene_id}.timings.json"
    subtitle_key = f"subtitles/{lesson_key}/{scene_id}.vtt"

    wav_path = media_root / voice_key
    mp3_path = media_root / playback_key
    timings_path = media_root / timings_key
    vtt_path = media_root / subtitle_key

    if settings.AUDIO_CACHE_ENABLED and not force_regenerate:
        existing_meta = _read_json(timings_path)
        if (
            existing_meta
            and existing_meta.get("cache_key") == cache_key
            and wav_path.is_file()
            and wav_path.stat().st_size > 0
            and vtt_path.is_file()
            and vtt_path.stat().st_size > 0
        ):
            word_timings = existing_meta.get("words") or []
            duration_ms = int(existing_meta.get("duration_ms") or 0)
            if duration_ms > 0 and word_timings:
                max_end = max(int(w.get("end_ms", 0)) for w in word_timings)
                if max_end <= duration_ms:
                    playback_exists = (
                        mp3_path.is_file() and mp3_path.stat().st_size > 0
                    )
                    if not playback_exists:
                        _transcode_to_playback_mp3(
                            wav_path, mp3_path, settings.AUDIO_PLAYBACK_BITRATE
                        )
                        playback_exists = (
                            mp3_path.is_file() and mp3_path.stat().st_size > 0
                        )
                    return VoiceSceneResult(
                        scene_id=scene_id,
                        sequence_index=sequence_index,
                        lesson_key=lesson_key,
                        provider=str(
                            existing_meta.get("provider") or chosen_provider.name
                        ),
                        model=str(
                            existing_meta.get("model") or chosen_provider.model
                        ),
                        cache_key=cache_key,
                        cached=True,
                        duration_ms=duration_ms,
                        voice_asset_key=voice_key,
                        playback_asset_key=playback_key if playback_exists else None,
                        subtitle_asset_key=subtitle_key,
                        word_timings_key=timings_key,
                        words_count=len(word_timings),
                        estimated_cost_usd=existing_meta.get("estimated_cost_usd"),
                        qa_flags=list(existing_meta.get("qa_flags") or []),
                    )

    wav_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        synth: VoiceSynthesisResult = chosen_provider.synthesize_scene(
            narration_text=text,
            voice_profile=profile,
            target_duration_ms=target_duration_ms,
            speed=speed,
            master_wav_path=wav_path,
        )
    except AudioProviderError as exc:
        raise VoiceEngineError(str(exc)) from exc
    except Exception as exc:
        raise VoiceEngineError(f"Voice synthesis failed: {exc}") from exc

    if not wav_path.is_file() or wav_path.stat().st_size == 0:
        raise VoiceEngineError("Audio provider did not produce a master WAV file.")

    duration_ms = max(200, int(synth.duration_ms))
    qa_flags: list[str] = []

    # Word timings: prefer provider timings; else run Whisper; else proportional fallback.
    words_payload: list[dict] = [
        {
            "word": wt.word,
            "start_ms": int(wt.start_ms),
            "end_ms": int(wt.end_ms),
        }
        for wt in synth.word_timings
    ]

    if not words_payload:
        try:
            whispered = _whisper_align_words(wav_path, language=language)
            if whispered:
                words_payload = whispered
            else:
                qa_flags.append("whisper_returned_no_words")
        except Exception:
            qa_flags.append("whisper_alignment_failed")

    if not words_payload:
        words_payload = _proportional_timings_from_text(text, duration_ms)
        qa_flags.append("word_timings_fallback_proportional")

    normalized_words = _normalize_word_timings(words_payload, duration_ms)

    timings_data = {
        "scene_id": scene_id,
        "sequence_index": sequence_index,
        "lesson_key": lesson_key,
        "language": language,
        "voice_profile": profile,
        "provider": synth.provider,
        "model": synth.model,
        "cache_key": cache_key,
        "duration_ms": duration_ms,
        "sample_rate": synth.sample_rate,
        "channels": synth.channels,
        "estimated_cost_usd": synth.estimated_cost_usd,
        "qa_flags": qa_flags,
        "words": normalized_words,
    }
    _write_json(timings_path, timings_data)

    vtt_content = _build_vtt_from_word_timings(normalized_words, duration_ms)
    vtt_path.parent.mkdir(parents=True, exist_ok=True)
    vtt_path.write_text(vtt_content, encoding="utf-8")

    playback_ok = _transcode_to_playback_mp3(
        wav_path, mp3_path, settings.AUDIO_PLAYBACK_BITRATE
    )

    return VoiceSceneResult(
        scene_id=scene_id,
        sequence_index=sequence_index,
        lesson_key=lesson_key,
        provider=synth.provider,
        model=synth.model,
        cache_key=cache_key,
        cached=False,
        duration_ms=duration_ms,
        voice_asset_key=voice_key,
        playback_asset_key=playback_key if playback_ok else None,
        subtitle_asset_key=subtitle_key,
        word_timings_key=timings_key,
        words_count=len(normalized_words),
        estimated_cost_usd=synth.estimated_cost_usd,
        qa_flags=qa_flags,
    )


def synthesize_lesson_voice_scenes(
    *,
    lesson_key: str,
    scenes: list[dict],
    language: str = "en",
    contract_version: str = CONTRACT_VERSION,
    provider: AudioProvider | None = None,
    force_regenerate: bool = False,
) -> list[VoiceSceneResult]:
    if not scenes:
        raise VoiceEngineError("At least one scene is required for voice synthesis.")
    chosen = provider or get_audio_provider()
    results: list[VoiceSceneResult] = []
    for idx, scene in enumerate(scenes, start=1):
        scene_id = str(scene.get("scene_id") or f"scene_{idx:03d}")
        sequence_index = int(scene.get("sequence_index") or idx)
        narration = str(scene.get("narration_text") or "").strip()
        voice_profile = scene.get("voice_profile")
        target_duration_ms = scene.get("target_duration_ms")
        results.append(
            synthesize_scene_voice(
                lesson_key=lesson_key,
                scene_id=scene_id,
                sequence_index=sequence_index,
                narration_text=narration,
                voice_profile=voice_profile,
                target_duration_ms=target_duration_ms,
                language=language,
                contract_version=contract_version,
                provider=chosen,
                force_regenerate=force_regenerate,
            )
        )
    results.sort(key=lambda r: (r.sequence_index, r.scene_id))
    return results
