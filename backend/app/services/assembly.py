from __future__ import annotations

import json
import re
import shutil
import subprocess
import wave
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.config import settings
from app.services.media import get_media_root
from app.services.video_qa import run_video_qa

_VTT_TIME_RE = re.compile(r"(\d{2}):(\d{2}):(\d{2})\.(\d{3})")


class AssemblyError(RuntimeError):
    pass


@dataclass
class AssembledSceneResult:
    scene_id: str
    sequence_index: int
    audio_duration_ms: int
    visual_duration_ms: int | None
    assembled_video_key: str | None
    sync_action: str
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "scene_id": self.scene_id,
            "sequence_index": self.sequence_index,
            "audio_duration_ms": self.audio_duration_ms,
            "visual_duration_ms": self.visual_duration_ms,
            "assembled_video_key": self.assembled_video_key,
            "sync_action": self.sync_action,
            "warnings": list(self.warnings),
        }


@dataclass
class AssemblyResult:
    lesson_key: str
    policy: str
    total_duration_ms: int
    assembled_audio_key: str | None
    assembled_subtitle_key: str
    assembled_video_key: str | None = None
    assembled_srt_key: str | None = None
    video_qa: dict[str, Any] = field(default_factory=dict)
    scenes: list[AssembledSceneResult] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "lesson_key": self.lesson_key,
            "policy": self.policy,
            "total_duration_ms": self.total_duration_ms,
            "assembled_audio_key": self.assembled_audio_key,
            "assembled_subtitle_key": self.assembled_subtitle_key,
            "assembled_video_key": self.assembled_video_key,
            "assembled_srt_key": self.assembled_srt_key,
            "video_qa": self.video_qa,
            "scenes": [s.to_dict() for s in self.scenes],
            "warnings": list(self.warnings),
        }


def _ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if not exe:
        raise AssemblyError("ffmpeg is not available on PATH.")
    return exe


def _ffprobe() -> str | None:
    return shutil.which("ffprobe")


def _wav_duration_ms(path: Path) -> int:
    with wave.open(str(path), "rb") as wf:
        frames = wf.getnframes()
        rate = wf.getframerate()
        if rate <= 0:
            return 0
        return int(round((frames / rate) * 1000))


def _probe_duration_ms(path: Path) -> int | None:
    ffprobe = _ffprobe()
    if not ffprobe or not path.is_file():
        return None
    cmd = [
        ffprobe,
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        return None
    try:
        return int(round(float(proc.stdout.strip()) * 1000))
    except Exception:
        return None


def _media_duration_ms(key: str | None) -> int | None:
    if not key:
        return None
    path = get_media_root() / key
    if not path.is_file():
        return None
    if path.suffix.lower() == ".wav":
        try:
            return _wav_duration_ms(path)
        except Exception:
            return _probe_duration_ms(path)
    return _probe_duration_ms(path)


def _run(cmd: list[str], what: str) -> None:
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        tail = (proc.stderr or "").strip().splitlines()[-3:]
        raise AssemblyError(f"FFmpeg failed during {what}: {' | '.join(tail) or 'unknown error'}")


def _assemble_single_scene(
    *,
    audio_path: Path,
    audio_duration_ms: int,
    visual_path: Path | None,
    visual_duration_ms: int | None,
    out_path: Path,
    fps: int,
) -> tuple[str, list[str]]:
    ffmpeg = _ffmpeg()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    warnings: list[str] = []
    audio_sec = max(0.2, audio_duration_ms / 1000.0)

    if visual_path is not None and visual_path.is_file():
        v_dur = visual_duration_ms if visual_duration_ms is not None else _probe_duration_ms(visual_path)
        if v_dur is not None and v_dur + 50 < audio_duration_ms:
            # Visual shorter than narration -> loop/freeze visual to audio length
            cmd = [
                ffmpeg,
                "-y",
                "-stream_loop",
                "-1",
                "-i",
                str(visual_path),
                "-i",
                str(audio_path),
                "-map",
                "0:v:0",
                "-map",
                "1:a:0",
                "-t",
                f"{audio_sec:.3f}",
                "-r",
                str(fps),
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-shortest",
                str(out_path),
            ]
            _run(cmd, "scene visual loop/extend")
            return "loop_visual_to_audio", warnings

        if v_dur is not None and v_dur > audio_duration_ms + 50:
            # Visual longer than narration -> trim only in assembled output (original kept)
            warnings.append(
                f"visual was longer ({v_dur}ms) than narration ({audio_duration_ms}ms); trimmed assembled output to narration length"
            )
            cmd = [
                ffmpeg,
                "-y",
                "-i",
                str(visual_path),
                "-i",
                str(audio_path),
                "-map",
                "0:v:0",
                "-map",
                "1:a:0",
                "-t",
                f"{audio_sec:.3f}",
                "-r",
                str(fps),
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                str(out_path),
            ]
            _run(cmd, "scene visual trim")
            return "trim_visual_to_audio", warnings

        cmd = [
            ffmpeg,
            "-y",
            "-i",
            str(visual_path),
            "-i",
            str(audio_path),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-t",
            f"{audio_sec:.3f}",
            "-r",
            str(fps),
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(out_path),
        ]
        _run(cmd, "scene mux")
        return "matched_duration", warnings

    # No visual asset available -> generate placeholder color visual sized to audio
    warnings.append("no visual asset present; generated placeholder color visual")
    cmd = [
        ffmpeg,
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"color=c=0x141927:s=640x360:r={fps}:d={audio_sec:.3f}",
        "-i",
        str(audio_path),
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
        "-t",
        f"{audio_sec:.3f}",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-shortest",
        str(out_path),
    ]
    _run(cmd, "scene placeholder visual + audio")
    return "generated_placeholder_visual", warnings


def _parse_vtt_cues(vtt_text: str) -> list[tuple[int, int, str]]:
    cues: list[tuple[int, int, str]] = []
    blocks = re.split(r"\n\s*\n", vtt_text.replace("\r\n", "\n"))
    for block in blocks:
        lines = [ln for ln in block.split("\n") if ln.strip()]
        if not lines:
            continue
        timing_idx = None
        for i, ln in enumerate(lines):
            if "-->" in ln:
                timing_idx = i
                break
        if timing_idx is None:
            continue
        timing_line = lines[timing_idx]
        left, right = timing_line.split("-->", 1)
        m1 = _VTT_TIME_RE.search(left)
        m2 = _VTT_TIME_RE.search(right)
        if not m1 or not m2:
            continue
        start = (
            int(m1.group(1)) * 3600000
            + int(m1.group(2)) * 60000
            + int(m1.group(3)) * 1000
            + int(m1.group(4))
        )
        end = (
            int(m2.group(1)) * 3600000
            + int(m2.group(2)) * 60000
            + int(m2.group(3)) * 1000
            + int(m2.group(4))
        )
        text_lines = lines[timing_idx + 1 :]
        text = " ".join(t.strip() for t in text_lines if t.strip())
        cues.append((start, end, text))
    return cues


def _fmt_vtt(ms: int) -> str:
    if ms < 0:
        ms = 0
    h = ms // 3600000
    m = (ms % 3600000) // 60000
    s = (ms % 60000) // 1000
    r = ms % 1000
    return f"{h:02d}:{m:02d}:{s:02d}.{r:03d}"


def _build_combined_vtt(
    *,
    scenes_sorted: list[dict[str, Any]],
    durations: dict[str, int],
) -> str:
    media_root = get_media_root()
    offset_ms = 0
    cue_lines: list[str] = []
    cue_index = 1

    for scene in scenes_sorted:
        scene_id = str(scene.get("scene_id"))
        subtitle_key = scene.get("subtitle_asset_key")
        if subtitle_key:
            path = media_root / str(subtitle_key)
            if path.is_file():
                try:
                    text = path.read_text(encoding="utf-8")
                    for start, end, cue_text in _parse_vtt_cues(text):
                        shifted_start = offset_ms + start
                        shifted_end = offset_ms + end
                        if shifted_end <= shifted_start:
                            shifted_end = shifted_start + 200
                        if cue_text.strip():
                            cue_lines.append(
                                f"{cue_index}\n{_fmt_vtt(shifted_start)} --> {_fmt_vtt(shifted_end)}\n{cue_text.strip()}\n"
                            )
                            cue_index += 1
                except Exception:
                    pass
        offset_ms += max(0, durations.get(scene_id, int(scene.get("duration_ms") or 0)))

    return "WEBVTT\n\n" + "\n".join(cue_lines)


def _vtt_to_srt(vtt_text: str) -> str:
    output: list[str] = []
    cue_index = 0
    for start_ms, end_ms, cue_text in _parse_vtt_cues(vtt_text):
        if not cue_text.strip():
            continue
        cue_index += 1
        output.extend(
            [
                str(cue_index),
                f"{_fmt_vtt(start_ms).replace('.', ',')} --> {_fmt_vtt(end_ms).replace('.', ',')}",
                cue_text.strip(),
                "",
            ]
        )
    return "\n".join(output)


def _combine_audio_mp3(
    *,
    audio_paths: list[Path],
    out_path: Path,
) -> bool:
    if not audio_paths:
        return False
    ffmpeg = _ffmpeg()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    list_file = out_path.with_suffix(".concat.txt")
    lines = [f"file '{p.as_posix()}'" for p in audio_paths]
    list_file.write_text("\n".join(lines), encoding="utf-8")
    cmd = [
        ffmpeg,
        "-y",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(list_file),
        "-c:a",
        "libmp3lame",
        "-b:a",
        settings.AUDIO_PLAYBACK_BITRATE,
        str(out_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    try:
        list_file.unlink(missing_ok=True)
    except Exception:
        pass
    return proc.returncode == 0 and out_path.is_file() and out_path.stat().st_size > 0


def assemble_lesson_media(
    *,
    lesson_key: str,
    scenes: list[dict[str, Any]],
) -> AssemblyResult:
    if not lesson_key.strip():
        raise AssemblyError("lesson_key is required for assembly.")
    if not scenes:
        raise AssemblyError("At least one scene is required for assembly.")
    video_engine = str(settings.VIDEO_ENGINE).strip().lower()
    if video_engine not in {"ffmpeg", "ffmpeg_h264"}:
        raise AssemblyError(
            f"VIDEO_ENGINE '{video_engine}' is unavailable; configure ffmpeg."
        )

    sorted_scenes = sorted(
        scenes,
        key=lambda s: (int(s.get("sequence_index") or 0), str(s.get("scene_id") or "")),
    )

    media_root = get_media_root()
    media_root.mkdir(parents=True, exist_ok=True)
    fps = settings.ASSEMBLY_VIDEO_FPS

    scene_results: list[AssembledSceneResult] = []
    global_warnings: list[str] = []
    durations: dict[str, int] = {}
    audio_paths_for_concat: list[Path] = []

    for idx, scene in enumerate(sorted_scenes, start=1):
        scene_id = str(scene.get("scene_id") or f"scene_{idx:03d}")
        seq = int(scene.get("sequence_index") or idx)
        voice_key = scene.get("voice_asset_key")
        visual_key = scene.get("visual_asset_key")
        expected_ms = scene.get("duration_ms")

        if not voice_key:
            raise AssemblyError(f"Scene '{scene_id}' missing voice_asset_key.")

        audio_path = media_root / str(voice_key)
        if not audio_path.is_file() or audio_path.stat().st_size <= 44:
            raise AssemblyError(f"Scene '{scene_id}' audio asset missing: {voice_key}")

        audio_ms = _media_duration_ms(str(voice_key)) or int(expected_ms or 0)
        if audio_ms <= 0:
            raise AssemblyError(f"Scene '{scene_id}' has invalid audio duration.")

        durations[scene_id] = audio_ms
        audio_paths_for_concat.append(audio_path)

        visual_path = media_root / str(visual_key) if visual_key else None
        visual_ms = _media_duration_ms(str(visual_key)) if visual_key else None

        assembled_key = f"video/assembled/{lesson_key}/{scene_id}.mp4"
        assembled_path = media_root / assembled_key

        sync_action, warns = _assemble_single_scene(
            audio_path=audio_path,
            audio_duration_ms=audio_ms,
            visual_path=visual_path if visual_path and visual_path.is_file() else None,
            visual_duration_ms=visual_ms,
            out_path=assembled_path,
            fps=fps,
        )

        if not assembled_path.is_file() or assembled_path.stat().st_size == 0:
            raise AssemblyError(f"Assembled output missing for scene '{scene_id}'.")

        assembled_ms = _probe_duration_ms(assembled_path)
        if assembled_ms is None:
            warns.append("ffprobe unavailable; assembled duration not verified")
        elif assembled_ms + 250 < audio_ms:
            raise AssemblyError(
                f"Assembled scene '{scene_id}' shorter than narration ({assembled_ms}ms vs {audio_ms}ms)."
            )

        scene_results.append(
            AssembledSceneResult(
                scene_id=scene_id,
                sequence_index=seq,
                audio_duration_ms=audio_ms,
                visual_duration_ms=visual_ms,
                assembled_video_key=assembled_key,
                sync_action=sync_action,
                warnings=warns,
            )
        )

    total_duration_ms = sum(durations.values())

    # Combined lesson audio (mp3) from master WAVs
    combined_audio_key = f"audio/assembled/{lesson_key}/lesson.mp3"
    combined_audio_path = media_root / combined_audio_key
    combined_audio_ok = _combine_audio_mp3(
        audio_paths=audio_paths_for_concat,
        out_path=combined_audio_path,
    )
    if not combined_audio_ok:
        global_warnings.append("combined lesson audio mp3 could not be produced; per-scene audio remains available")

    # Combined cumulative VTT
    combined_vtt_key = f"subtitles/assembled/{lesson_key}/lesson.vtt"
    combined_vtt_path = media_root / combined_vtt_key
    combined_vtt_path.parent.mkdir(parents=True, exist_ok=True)
    combined_vtt_text = _build_combined_vtt(
        scenes_sorted=sorted_scenes,
        durations=durations,
    )
    combined_vtt_path.write_text(combined_vtt_text, encoding="utf-8")

    combined_srt_key = f"subtitles/assembled/{lesson_key}/lesson.srt"
    combined_srt_path = media_root / combined_srt_key
    combined_srt_path.write_text(
        _vtt_to_srt(combined_vtt_text),
        encoding="utf-8",
    )

    final_video_key = f"video/assembled/{lesson_key}/lesson.mp4"
    final_video_path = media_root / final_video_key
    final_video_path.parent.mkdir(parents=True, exist_ok=True)
    if combined_audio_ok and combined_audio_path.is_file():
        filters = [
            f"[{index}:v]settb=AVTB,setpts=PTS-STARTPTS,fps={fps},"
            f"format=yuv420p[scene{index}]"
            for index, result in enumerate(scene_results)
        ]
        audio_input_index = len(scene_results)
        if len(scene_results) == 1:
            filters.append("[scene0]null[outv]")
        else:
            # Crossfade scene visuals while keeping the narration stream
            # continuous. Pad only the final visual so overlaps do not shorten
            # the assembled lesson or move captions out of sync.
            transition_seconds = 0.38
            last_index = len(scene_results) - 1
            total_padding = transition_seconds * last_index
            filters.append(
                f"[scene{last_index}]tpad=stop_mode=clone:"
                f"stop_duration={total_padding:.3f}[scene{last_index}pad]"
            )
            previous = "scene0"
            elapsed_seconds = durations[scene_results[0].scene_id] / 1000
            for index in range(1, len(scene_results)):
                source = f"scene{index}pad" if index == last_index else f"scene{index}"
                output = f"scene_xfade{index}"
                offset_seconds = max(0.0, elapsed_seconds - transition_seconds)
                filters.append(
                    f"[{previous}][{source}]xfade=transition=fade:"
                    f"duration={transition_seconds:.3f}:offset={offset_seconds:.6f}[{output}]"
                )
                previous = output
                elapsed_seconds += durations[scene_results[index].scene_id] / 1000 - transition_seconds
            filters.append(
                f"[{previous}]trim=duration={total_duration_ms / 1000:.3f},"
                "setpts=PTS-STARTPTS[outv]"
            )
        filter_graph = ";".join(filters)
        command = [
            _ffmpeg(), "-hide_banner", "-loglevel", "error", "-y",
            *[part for result in scene_results for part in ("-i", str(media_root / result.assembled_video_key))],
            "-i", str(combined_audio_path),
            "-filter_complex", filter_graph,
            "-map", "[outv]",
            "-map", f"{audio_input_index}:a:0",
            "-t", f"{total_duration_ms / 1000:.3f}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k",
            "-movflags", "+faststart", str(final_video_path),
        ]
        _run(command, "continuous lesson video assembly")
    else:
        concat_list = final_video_path.with_suffix(".concat.txt")
        concat_list.write_text(
            "\n".join(
                f"file '{(media_root / result.assembled_video_key).as_posix()}'"
                for result in scene_results
                if result.assembled_video_key
            ),
            encoding="utf-8",
        )
        try:
            _run(
                [
                    _ffmpeg(), "-hide_banner", "-loglevel", "error", "-y",
                    "-f", "concat", "-safe", "0", "-i", str(concat_list),
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k",
                    "-movflags", "+faststart", str(final_video_path),
                ],
                "final lesson video concatenation",
            )
        finally:
            concat_list.unlink(missing_ok=True)

    video_qa = run_video_qa(
        video_path=final_video_path,
        subtitle_path=combined_vtt_path,
        expected_duration_ms=total_duration_ms,
    )
    if not video_qa.passed:
        failed = [item["message"] for item in video_qa.checks if not item["passed"]]
        raise AssemblyError(
            "Final lesson video QA failed: " + "; ".join(failed)
        )

    for sr in scene_results:
        global_warnings.extend(f"{sr.scene_id}: {w}" for w in sr.warnings)

    return AssemblyResult(
        lesson_key=lesson_key,
        policy=settings.ASSEMBLY_SYNC_POLICY,
        total_duration_ms=total_duration_ms,
        assembled_audio_key=combined_audio_key if combined_audio_ok else None,
        assembled_subtitle_key=combined_vtt_key,
        assembled_video_key=final_video_key,
        assembled_srt_key=combined_srt_key,
        video_qa=video_qa.to_dict(),
        scenes=scene_results,
        warnings=global_warnings,
    )
