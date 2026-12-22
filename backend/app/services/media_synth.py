from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from app.services.audio_qa import run_audio_qa_for_scenes
from app.services.media import get_media_root
from app.services.scene_contract import make_scene_id
from app.services.voice_engine import synthesize_scene_voice


@dataclass
class SynthSceneMedia:
    scene_id: str
    duration_ms: int
    voice_asset_key: str
    subtitle_asset_key: str
    word_timings_key: str
    visual_asset_key: str | None


def estimate_duration_ms(narration_text: str) -> int:
    words = len((narration_text or "").split())
    ms = int((words / 2.6) * 1000)
    return max(2000, min(15000, ms))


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
        f"color=c=0x141927:s=640x360:d={max(0.5, duration_sec):.2f}:r=24",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        str(path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    return proc.returncode == 0 and path.is_file() and path.stat().st_size > 0


def synthesize_lesson_scene_media(
    *,
    lesson_key: str,
    scenes: list[dict[str, str]],
    generate_video: bool = True,
) -> list[SynthSceneMedia]:
    """Backward-compatible Stage 3 helper delegating to Stage 4 voice_engine + audio QA."""
    if not scenes:
        return []

    media_root = get_media_root()
    media_root.mkdir(parents=True, exist_ok=True)

    results: list[SynthSceneMedia] = []
    qa_scenes: list[dict] = []

    for idx, item in enumerate(scenes, start=1):
        scene_id = str(item.get("scene_id") or make_scene_id(idx))
        narration = (item.get("narration_text") or "").strip() or f"Lesson scene {idx}."
        voice_profile = str(item.get("voice_profile") or "alby_default")
        target_duration_ms = item.get("target_duration_ms")
        if isinstance(target_duration_ms, str) and target_duration_ms.isdigit():
            target_duration_ms = int(target_duration_ms)

        voice_res = synthesize_scene_voice(
            lesson_key=lesson_key,
            scene_id=scene_id,
            sequence_index=idx,
            narration_text=narration,
            voice_profile=voice_profile,
            target_duration_ms=target_duration_ms,
        )

        visual_key: str | None = None
        if generate_video:
            candidate_key = f"video/{lesson_key}/{scene_id}.mp4"
            candidate_path = media_root / candidate_key
            if not candidate_path.is_file() or candidate_path.stat().st_size == 0:
                ok = _write_placeholder_mp4(
                    candidate_path, duration_sec=voice_res.duration_ms / 1000.0
                )
                if ok:
                    visual_key = candidate_key
            else:
                visual_key = candidate_key

        results.append(
            SynthSceneMedia(
                scene_id=scene_id,
                duration_ms=voice_res.duration_ms,
                voice_asset_key=voice_res.voice_asset_key,
                subtitle_asset_key=voice_res.subtitle_asset_key,
                word_timings_key=voice_res.word_timings_key,
                visual_asset_key=visual_key,
            )
        )

        qa_scenes.append(
            {
                "scene_id": scene_id,
                "voice_asset_key": voice_res.voice_asset_key,
                "subtitle_asset_key": voice_res.subtitle_asset_key,
                "word_timings_key": voice_res.word_timings_key,
                "playback_asset_key": voice_res.playback_asset_key,
                "duration_ms": voice_res.duration_ms,
            }
        )

    # Normalize loudness + ensure playback mp3 + validate timings/subtitles
    if qa_scenes:
        run_audio_qa_for_scenes(
            lesson_key=lesson_key,
            scenes=qa_scenes,
            normalize=True,
            refresh_playback=True,
        )

    results.sort(key=lambda s: s.scene_id)
    return results