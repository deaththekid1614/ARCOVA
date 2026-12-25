from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class VideoQaError(RuntimeError):
    """Raised when lesson video output is unreadable or incomplete."""


@dataclass(frozen=True)
class VideoQaResult:
    passed: bool
    checks: tuple[dict[str, Any], ...]
    duration_ms: int | None
    width: int | None
    height: int | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "checks": list(self.checks),
            "duration_ms": self.duration_ms,
            "width": self.width,
            "height": self.height,
        }


_TIME_RE = re.compile(r"^(\d{2}):(\d{2}):(\d{2})[.,](\d{3})$")


def _time_ms(value: str) -> int | None:
    match = _TIME_RE.match(value.strip())
    if not match:
        return None
    hours, minutes, seconds, millis = map(int, match.groups())
    return hours * 3_600_000 + minutes * 60_000 + seconds * 1000 + millis


def _subtitle_check(path: Path, duration_ms: int) -> tuple[bool, str]:
    if not path.is_file() or path.stat().st_size == 0:
        return False, "Subtitle file is missing or empty."
    text = path.read_text(encoding="utf-8-sig")
    if path.suffix.lower() == ".vtt" and not text.lstrip().startswith("WEBVTT"):
        return False, "WebVTT header is missing."
    cues = 0
    for line in text.splitlines():
        if "-->" not in line:
            continue
        start_raw, end_raw = [part.strip().split(" ", 1)[0] for part in line.split("-->", 1)]
        start = _time_ms(start_raw)
        end = _time_ms(end_raw)
        if start is None or end is None or end <= start:
            return False, "Subtitle contains invalid cue timestamps."
        if end > duration_ms + 250:
            return False, "Subtitle cue extends past the lesson video."
        cues += 1
    if cues == 0:
        return False, "Subtitle file contains no timed cues."
    return True, f"{cues} subtitle cue(s) fit the lesson duration."


def run_video_qa(
    *,
    video_path: Path,
    subtitle_path: Path,
    expected_duration_ms: int,
    timeout_seconds: int = 30,
) -> VideoQaResult:
    """Check final streams, dimensions, duration and cumulative subtitles."""
    checks: list[dict[str, Any]] = []

    def add(code: str, passed: bool, message: str) -> None:
        checks.append({"code": code, "passed": passed, "message": message})

    file_ok = video_path.is_file() and video_path.stat().st_size > 0
    add("video_file", file_ok, "Video file exists and is non-empty." if file_ok else "Video file is missing or empty.")
    if not file_ok:
        return VideoQaResult(False, tuple(checks), None, None, None)

    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        add("video_probe", False, "ffprobe is unavailable.")
        return VideoQaResult(False, tuple(checks), None, None, None)
    try:
        proc = subprocess.run(
            [
                ffprobe,
                "-v",
                "error",
                "-show_entries",
                "format=duration:stream=codec_type,width,height,codec_name,duration",
                "-of",
                "json",
                str(video_path),
            ],
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
        if proc.returncode != 0:
            raise VideoQaError("ffprobe could not read the lesson video.")
        metadata = json.loads(proc.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired, VideoQaError) as exc:
        add("video_probe", False, str(exc))
        return VideoQaResult(False, tuple(checks), None, None, None)

    streams = metadata.get("streams") or []
    video_stream = next((stream for stream in streams if stream.get("codec_type") == "video"), None)
    audio_stream = next((stream for stream in streams if stream.get("codec_type") == "audio"), None)
    width = int(video_stream.get("width") or 0) if video_stream else 0
    height = int(video_stream.get("height") or 0) if video_stream else 0
    duration_ms = round(float((metadata.get("format") or {}).get("duration") or 0) * 1000)
    add("video_stream", bool(video_stream and width > 0 and height > 0), "Valid video stream found." if video_stream and width > 0 and height > 0 else "Video stream or dimensions are invalid.")
    add("audio_stream", audio_stream is not None, "Narration audio stream found." if audio_stream else "Narration audio stream is missing.")
    # Audio-led assemblies should finish within a small codec/frame tolerance;
    # a percentage allowance can hide several seconds of subtitle drift.
    tolerance = 250
    duration_ok = duration_ms > 0 and abs(duration_ms - expected_duration_ms) <= tolerance
    add("video_duration", duration_ok, f"Output duration {duration_ms} ms; expected {expected_duration_ms} ms (tolerance {tolerance} ms).")

    def stream_duration_ms(stream: dict[str, Any] | None) -> int | None:
        try:
            return round(float(stream.get("duration")) * 1000) if stream else None
        except (TypeError, ValueError):
            return None

    video_ms = stream_duration_ms(video_stream)
    audio_ms = stream_duration_ms(audio_stream)
    streams_synced = (
        video_ms is not None
        and audio_ms is not None
        and abs(video_ms - expected_duration_ms) <= tolerance
        and abs(audio_ms - expected_duration_ms) <= tolerance
        and abs(video_ms - audio_ms) <= tolerance
    )
    add(
        "stream_duration_sync",
        streams_synced,
        f"Video stream {video_ms} ms; audio stream {audio_ms} ms; expected {expected_duration_ms} ms (tolerance {tolerance} ms)."
        if streams_synced
        else f"Video stream {video_ms} ms and audio stream {audio_ms} ms must both match {expected_duration_ms} ms within {tolerance} ms.",
    )

    subtitle_ok, subtitle_message = _subtitle_check(subtitle_path, duration_ms)
    add("subtitle_track", subtitle_ok, subtitle_message)
    return VideoQaResult(
        passed=all(item["passed"] for item in checks),
        checks=tuple(checks),
        duration_ms=duration_ms,
        width=width or None,
        height=height or None,
    )
