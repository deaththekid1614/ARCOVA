from __future__ import annotations

import json
import math
import shutil
import struct
import subprocess
import wave
from dataclasses import dataclass
from pathlib import Path

from app.services.media import get_media_root


@dataclass
class SynthSceneMedia:
    scene_id: str
    duration_ms: int
    voice_asset_key: str
    subtitle_asset_key: str
    word_timings_key: str
    visual_asset_key: str | None


def _write_wav(path: Path, duration_sec: float, freq_hz: float = 440.0) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    sample_rate = 22050
    n_samples = max(1, int(sample_rate * duration_sec))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        for i in range(n_samples):
            val = int(6000 * math.sin(2 * math.pi * freq_hz * i / sample_rate))
            frames.extend(struct.pack("<h", val))
        wf.writeframes(bytes(frames))


def _fmt_vtt_ts(ms: int) -> str:
    h = ms // 3600000
    m = (ms % 3600000) // 60000
    s = (ms % 60000) // 1000
    r = ms % 1000
    return f"{h:02d}:{m:02d}:{s:02d}.{r:03d}"


def _write_vtt(path: Path, text: str, duration_ms: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    clean = " ".join((text or "").split()) or "Narration"
    content = f"WEBVTT\n\n1\n{_fmt_vtt_ts(0)} --> {_fmt_vtt_ts(duration_ms)}\n{clean}\n"
    path.write_text(content, encoding="utf-8")


def _write_word_timings(path: Path, text: str, duration_ms: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    words = (text or "").split() or ["..."]
    step = max(1, duration_ms // len(words))
    timings = [
        {
            "word": word,
            "start_ms": idx * step,
            "end_ms": min(duration_ms, (idx + 1) * step),
        }
        for idx, word in enumerate(words)
    ]
    path.write_text(
        json.dumps({"duration_ms": duration_ms, "words": timings}, indent=2),
        encoding="utf-8",
    )


def _write_placeholder_mp4(path: Path, duration_sec: float) -> bool:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg,
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"color=c=0x141927:s=640x360:d={max(1.0, duration_sec):.2f}:r=24",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        str(path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    return proc.returncode == 0 and path.is_file() and path.stat().st_size > 0


def estimate_duration_ms(narration_text: str) -> int:
    words = len((narration_text or "").split())
    ms = int((words / 2.6) * 1000)
    return max(2000, min(12000, ms))


def synthesize_lesson_scene_media(
    *,
    lesson_key: str,
    scenes: list[dict[str, str]],
    generate_video: bool = True,
) -> list[SynthSceneMedia]:
    media_root = get_media_root()
    media_root.mkdir(parents=True, exist_ok=True)

    results: list[SynthSceneMedia] = []
    for idx, item in enumerate(scenes, start=1):
        scene_id = item.get("scene_id") or f"scene_{idx:03d}"
        narration = (item.get("narration_text") or "").strip() or f"Lesson scene {idx}."
        duration_ms = estimate_duration_ms(narration)

        voice_key = f"audio/{lesson_key}/{scene_id}.wav"
        subtitle_key = f"subtitles/{lesson_key}/{scene_id}.vtt"
        timings_key = f"audio/{lesson_key}/{scene_id}.timings.json"
        visual_key = f"video/{lesson_key}/{scene_id}.mp4"

        _write_wav(media_root / voice_key, duration_sec=duration_ms / 1000.0)
        _write_vtt(media_root / subtitle_key, narration, duration_ms)
        _write_word_timings(media_root / timings_key, narration, duration_ms)

        video_ok = False
        if generate_video:
            video_ok = _write_placeholder_mp4(
                media_root / visual_key, duration_sec=duration_ms / 1000.0
            )

        results.append(
            SynthSceneMedia(
                scene_id=scene_id,
                duration_ms=duration_ms,
                voice_asset_key=voice_key,
                subtitle_asset_key=subtitle_key,
                word_timings_key=timings_key,
                visual_asset_key=visual_key if video_ok else None,
            )
        )

    return results