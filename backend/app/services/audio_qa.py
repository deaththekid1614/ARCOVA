from __future__ import annotations

import json
import math
import re
import shutil
import struct
import subprocess
import wave
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.config import settings
from app.services.media import get_media_root

_VTT_TIME_RE = re.compile(r"(\d{2}):(\d{2}):(\d{2})\.(\d{3})")


@dataclass
class AudioQaItem:
    code: str
    passed: bool
    message: str
    scene_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "passed": self.passed,
            "message": self.message,
            "scene_id": self.scene_id,
        }


@dataclass
class AudioQaReport:
    passed: bool
    items: list[AudioQaItem] = field(default_factory=list)
    normalized_scenes: list[str] = field(default_factory=list)
    scene_durations: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "items": [i.to_dict() for i in self.items],
            "normalized_scenes": list(self.normalized_scenes),
            "scene_durations": dict(self.scene_durations),
        }

    @property
    def failed_items(self) -> list[AudioQaItem]:
        return [i for i in self.items if not i.passed]


def _read_wav_stats(path: Path) -> dict[str, Any]:
    with wave.open(str(path), "rb") as wf:
        channels = wf.getnchannels()
        sample_width = wf.getsampwidth()
        sample_rate = wf.getframerate()
        n_frames = wf.getnframes()
        frames = wf.readframes(n_frames)

    duration_ms = int(round((n_frames / sample_rate) * 1000)) if sample_rate else 0
    peak = 0
    clipped = 0
    sum_sq = 0.0
    count = 0

    if sample_width == 2 and frames:
        for (sample,) in struct.iter_unpack("<h", frames):
            a = abs(sample)
            if a > peak:
                peak = a
            if a >= 32700:
                clipped += 1
            sum_sq += float(sample * sample)
            count += 1
    else:
        count = max(1, len(frames))
        peak = max(frames) if frames else 0
        sum_sq = float(peak * peak)

    rms = math.sqrt(sum_sq / count) if count else 0.0
    return {
        "channels": channels,
        "sample_width": sample_width,
        "sample_rate": sample_rate,
        "n_frames": n_frames,
        "duration_ms": duration_ms,
        "peak": peak,
        "rms": rms,
        "clipped_ratio": (clipped / count) if count else 0.0,
    }


def _parse_vtt_cues(vtt_text: str) -> list[tuple[int, int]]:
    cues: list[tuple[int, int]] = []
    for line in vtt_text.splitlines():
        if "-->" not in line:
            continue
        left, right = line.split("-->", 1)
        m_start = _VTT_TIME_RE.search(left)
        m_end = _VTT_TIME_RE.search(right)
        if not m_start or not m_end:
            continue
        start = (
            int(m_start.group(1)) * 3600000
            + int(m_start.group(2)) * 60000
            + int(m_start.group(3)) * 1000
            + int(m_start.group(4))
        )
        end = (
            int(m_end.group(1)) * 3600000
            + int(m_end.group(2)) * 60000
            + int(m_end.group(3)) * 1000
            + int(m_end.group(4))
        )
        cues.append((start, end))
    return cues


def _normalize_wav_loudnorm(
    wav_path: Path,
    *,
    target_lufs: float,
    true_peak: float,
    sample_rate: int,
    channels: int,
) -> tuple[bool, str]:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return False, "ffmpeg not available for loudness normalization"

    orig_path = wav_path.with_suffix(".orig.wav")
    if orig_path.is_file() and orig_path.stat().st_size > 44:
        return True, "already normalized"

    tmp_out = wav_path.with_name(wav_path.stem + ".norm.wav")
    cmd = [
        ffmpeg,
        "-y",
        "-i",
        str(wav_path),
        "-af",
        f"loudnorm=I={target_lufs}:TP={true_peak}:LRA=11",
        "-ar",
        str(sample_rate),
        "-ac",
        str(channels),
        str(tmp_out),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0 or not tmp_out.is_file() or tmp_out.stat().st_size <= 44:
        try:
            tmp_out.unlink(missing_ok=True)
        except Exception:
            pass
        err = (proc.stderr or "").strip().splitlines()
        return False, f"loudnorm failed: {err[-1] if err else 'unknown error'}"

    try:
        if not orig_path.exists():
            shutil.copy2(wav_path, orig_path)
        tmp_out.replace(wav_path)
    except Exception as exc:
        try:
            tmp_out.unlink(missing_ok=True)
        except Exception:
            pass
        return False, f"failed to replace normalized wav: {exc}"

    return True, "normalized"


def ensure_playback_mp3(master_wav: Path, mp3_path: Path, bitrate: str | None = None) -> bool:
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
        bitrate or settings.AUDIO_PLAYBACK_BITRATE,
        str(mp3_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    return proc.returncode == 0 and mp3_path.is_file() and mp3_path.stat().st_size > 0


def run_audio_qa_for_scenes(
    *,
    lesson_key: str,
    scenes: list[dict[str, Any]],
    normalize: bool = True,
    refresh_playback: bool = True,
) -> AudioQaReport:
    """Validate audio/timings/subtitles for all scenes of a lesson.

    Each scene dict should contain:
      - scene_id (required)
      - voice_asset_key, subtitle_asset_key, word_timings_key
      - playback_asset_key (optional)
      - expected_duration_ms / duration_ms (optional)
    """
    items: list[AudioQaItem] = []
    normalized_scenes: list[str] = []
    scene_durations: dict[str, int] = {}

    if not scenes:
        items.append(
            AudioQaItem(
                code="scenes_present",
                passed=False,
                message="No scenes supplied for audio QA.",
            )
        )
        return AudioQaReport(passed=False, items=items)

    media_root = get_media_root()

    for scene in scenes:
        scene_id = str(scene.get("scene_id") or "unknown_scene")
        voice_key = scene.get("voice_asset_key")
        subtitle_key = scene.get("subtitle_asset_key")
        timings_key = scene.get("word_timings_key")
        playback_key = scene.get("playback_asset_key")
        expected_ms_raw = scene.get("expected_duration_ms") or scene.get("duration_ms")
        expected_ms = int(expected_ms_raw) if isinstance(expected_ms_raw, (int, float)) and expected_ms_raw else None

        if not voice_key:
            items.append(
                AudioQaItem(
                    code="audio_asset_exists",
                    passed=False,
                    message="Scene has no voice_asset_key.",
                    scene_id=scene_id,
                )
            )
            continue

        wav_path = media_root / str(voice_key)
        if not wav_path.is_file() or wav_path.stat().st_size <= 44:
            items.append(
                AudioQaItem(
                    code="audio_asset_exists",
                    passed=False,
                    message=f"Master WAV missing or empty: {voice_key}",
                    scene_id=scene_id,
                )
            )
            continue

        # Optional loudness normalization (before measuring final stats)
        if normalize:
            ok_norm, msg_norm = _normalize_wav_loudnorm(
                wav_path,
                target_lufs=settings.AUDIO_LOUDNESS_LUFS,
                true_peak=settings.AUDIO_TRUE_PEAK_DB,
                sample_rate=settings.AUDIO_SAMPLE_RATE,
                channels=settings.AUDIO_CHANNELS,
            )
            items.append(
                AudioQaItem(
                    code="loudness_normalized",
                    passed=ok_norm,
                    message=f"{scene_id}: {msg_norm}",
                    scene_id=scene_id,
                )
            )
            if ok_norm:
                normalized_scenes.append(scene_id)

        try:
            stats = _read_wav_stats(wav_path)
        except Exception as exc:
            items.append(
                AudioQaItem(
                    code="audio_readable",
                    passed=False,
                    message=f"{scene_id}: cannot read WAV: {exc}",
                    scene_id=scene_id,
                )
            )
            continue

        actual_ms = int(stats["duration_ms"])
        scene_durations[scene_id] = actual_ms

        items.append(
            AudioQaItem(
                code="audio_readable",
                passed=actual_ms > 0,
                message=f"{scene_id}: {actual_ms} ms @ {stats['sample_rate']}Hz, {stats['channels']}ch",
                scene_id=scene_id,
            )
        )

        sample_rate_ok = int(stats["sample_rate"]) >= 8000
        channels_ok = int(stats["channels"]) in (1, 2)
        items.append(
            AudioQaItem(
                code="audio_format",
                passed=bool(sample_rate_ok and channels_ok),
                message=(
                    f"{scene_id}: {stats['sample_rate']}Hz {stats['channels']}ch"
                    if sample_rate_ok and channels_ok
                    else f"{scene_id}: invalid sample rate/channels"
                ),
                scene_id=scene_id,
            )
        )

        clipped_ratio = float(stats["clipped_ratio"])
        items.append(
            AudioQaItem(
                code="audio_not_clipping",
                passed=clipped_ratio <= 0.01,
                message=f"{scene_id}: clipped {clipped_ratio * 100:.2f}% (peak {stats['peak']})",
                scene_id=scene_id,
            )
        )

        rms = float(stats["rms"])
        peak = float(stats["peak"])
        not_silent = rms >= 20.0 and peak >= 50.0
        items.append(
            AudioQaItem(
                code="audio_not_silent",
                passed=not_silent,
                message=f"{scene_id}: rms {rms:.1f}, peak {peak:.0f}",
                scene_id=scene_id,
            )
        )

        if expected_ms is not None and expected_ms > 0:
            tolerance = max(250, int(expected_ms * 0.10))
            diff = abs(actual_ms - expected_ms)
            items.append(
                AudioQaItem(
                    code="audio_duration_match",
                    passed=diff <= tolerance,
                    message=f"{scene_id}: actual {actual_ms}ms vs expected {expected_ms}ms (diff {diff}ms)",
                    scene_id=scene_id,
                )
            )

        # Word timings validation
        if not timings_key:
            items.append(
                AudioQaItem(
                    code="word_timings_valid",
                    passed=False,
                    message=f"{scene_id}: missing word_timings_key.",
                    scene_id=scene_id,
                )
            )
        else:
            timings_path = media_root / str(timings_key)
            if not timings_path.is_file():
                items.append(
                    AudioQaItem(
                        code="word_timings_valid",
                        passed=False,
                        message=f"{scene_id}: timings file missing: {timings_key}",
                        scene_id=scene_id,
                    )
                )
            else:
                try:
                    tdata = json.loads(timings_path.read_text(encoding="utf-8"))
                    words = tdata.get("words") or []
                    monotonic = True
                    last_end = 0
                    for w in words:
                        s = int(w.get("start_ms", 0))
                        e = int(w.get("end_ms", 0))
                        if s < 0 or e <= s or s < last_end:
                            monotonic = False
                            break
                        last_end = e
                    json_duration = int(tdata.get("duration_ms") or 0)
                    dur_ok = json_duration > 0 and abs(json_duration - actual_ms) <= max(300, int(actual_ms * 0.15))
                    words_ok = len(words) > 0 and monotonic and last_end <= actual_ms + 400
                    items.append(
                        AudioQaItem(
                            code="word_timings_valid",
                            passed=bool(words_ok and dur_ok),
                            message=(
                                f"{scene_id}: {len(words)} words, last_end={last_end}ms, json_duration={json_duration}ms"
                            ),
                            scene_id=scene_id,
                        )
                    )
                except Exception as exc:
                    items.append(
                        AudioQaItem(
                            code="word_timings_valid",
                            passed=False,
                            message=f"{scene_id}: invalid timings JSON: {exc}",
                            scene_id=scene_id,
                        )
                    )

        # Subtitle validation
        if not subtitle_key:
            items.append(
                AudioQaItem(
                    code="subtitle_valid",
                    passed=False,
                    message=f"{scene_id}: missing subtitle_asset_key.",
                    scene_id=scene_id,
                )
            )
        else:
            vtt_path = media_root / str(subtitle_key)
            if not vtt_path.is_file() or vtt_path.stat().st_size == 0:
                items.append(
                    AudioQaItem(
                        code="subtitle_valid",
                        passed=False,
                        message=f"{scene_id}: VTT missing: {subtitle_key}",
                        scene_id=scene_id,
                    )
                )
            else:
                try:
                    vtt_text = vtt_path.read_text(encoding="utf-8")
                    has_header = vtt_text.lstrip().startswith("WEBVTT")
                    cues = _parse_vtt_cues(vtt_text)
                    cues_ok = len(cues) > 0 and all(
                        (e > s and e <= actual_ms + 500) for s, e in cues
                    )
                    items.append(
                        AudioQaItem(
                            code="subtitle_valid",
                            passed=bool(has_header and cues_ok),
                            message=f"{scene_id}: WEBVTT={has_header}, cues={len(cues)}",
                            scene_id=scene_id,
                        )
                    )
                except Exception as exc:
                    items.append(
                        AudioQaItem(
                            code="subtitle_valid",
                            passed=False,
                            message=f"{scene_id}: invalid VTT: {exc}",
                            scene_id=scene_id,
                        )
                    )

        # Playback MP3 variant
        if refresh_playback:
            mp3_key = playback_key or str(voice_key).replace(".wav", ".mp3")
            mp3_path = media_root / mp3_key
            mp3_ok = ensure_playback_mp3(
                wav_path, mp3_path, settings.AUDIO_PLAYBACK_BITRATE
            )
            items.append(
                AudioQaItem(
                    code="playback_asset_ready",
                    passed=mp3_ok,
                    message=f"{scene_id}: playback {mp3_key} {'OK' if mp3_ok else 'failed'}",
                    scene_id=scene_id,
                )
            )

    passed = all(i.passed for i in items)
    return AudioQaReport(
        passed=passed,
        items=items,
        normalized_scenes=normalized_scenes,
        scene_durations=scene_durations,
    )