from __future__ import annotations

import hashlib
import itertools
import json
import math
import re
import shutil
import subprocess
import textwrap
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont
from pydantic import ValidationError

from app.config import settings
from app.services.lesson_plan_schema import VisualSpecification
from app.services.lesson_planning import clean_section_content
from app.services.media import safe_media_path


class VisualEngineError(RuntimeError):
    """Raised when a scene visual cannot be safely rendered."""


@dataclass(frozen=True)
class VisualRenderResult:
    scene_id: str
    asset_key: str
    width: int
    height: int
    duration_ms: int
    renderer: str
    checksum_sha256: str
    cached: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "scene_id": self.scene_id,
            "asset_key": self.asset_key,
            "width": self.width,
            "height": self.height,
            "duration_ms": self.duration_ms,
            "renderer": self.renderer,
            "checksum_sha256": self.checksum_sha256,
            "cached": self.cached,
        }


def _font(size: int, *, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        ["C:/Windows/Fonts/arialbd.ttf", "arialbd.ttf"]
        if bold
        else ["C:/Windows/Fonts/arial.ttf", "arial.ttf"]
    )
    for candidate in candidates:
        try:
            return ImageFont.truetype(candidate, size=size)
        except OSError:
            continue
    return ImageFont.load_default()


def _wrapped_lines(text: str, width: int, font: ImageFont.ImageFont) -> list[str]:
    words = (text or "").split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if current and font.getlength(candidate) > width:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines or [""]


def _draw_text_block(
    draw: ImageDraw.ImageDraw,
    text: str,
    box: tuple[int, int, int, int],
    *,
    font: ImageFont.ImageFont,
    fill: str,
    line_gap: int = 8,
    max_lines: int = 5,
) -> int:
    left, top, right, bottom = box
    lines = _wrapped_lines(text, right - left, font)[:max_lines]
    y = top
    line_height = max(1, font.getbbox("Ag")[3] - font.getbbox("Ag")[1])
    for line in lines:
        if y + line_height > bottom:
            break
        draw.text((left, y), line, font=font, fill=fill)
        y += line_height + line_gap
    return y


def _render_frame(
    spec: VisualSpecification,
    output: Path,
    width: int,
    height: int,
    *,
    visible_element_count: int | None = None,
    step_index: int = 0,
    step_count: int = 1,
) -> None:
    image = Image.new("RGB", (width, height), "#f4f7fb")
    draw = ImageDraw.Draw(image)
    title_font = _font(max(28, width // 31), bold=True)
    body_font = _font(max(19, width // 54))
    small_font = _font(max(15, width // 72))
    margin = max(42, width // 18)

    draw.rounded_rectangle(
        (margin, 30, width - margin, height - 30),
        radius=24,
        fill="#ffffff",
        outline="#dce5f0",
        width=2,
    )
    draw.rounded_rectangle(
        (margin, 30, width - margin, 44),
        radius=7,
        fill="#536dfe",
    )

    title = (spec.title or "Lesson concept").strip()
    y = _draw_text_block(
        draw,
        title,
        (margin + 38, 76, width - margin - 38, 142),
        font=title_font,
        fill="#17243a",
        max_lines=2,
    )
    y = _draw_text_block(
        draw,
        spec.description,
        (margin + 40, max(150, y + 4), width - margin - 40, 260),
        font=small_font,
        fill="#536176",
        max_lines=3,
    )

    elements = spec.elements[:8]
    if not elements:
        elements = []
    elif visible_element_count is not None:
        elements = elements[: max(0, min(len(elements), visible_element_count))]

    # The timeline marker makes the reveal progression visible even when a
    # scene has just one visual idea. It is a visual cue, not model supplied
    # geometry or executable content.
    progress_left = margin + 40
    progress_right = width - margin - 40
    progress_y = height - 96
    draw.rounded_rectangle(
        (progress_left, progress_y, progress_right, progress_y + 5),
        radius=3,
        fill="#e4eaf2",
    )
    progress_end = progress_left + round(
        (progress_right - progress_left) * (step_index + 1) / max(1, step_count)
    )
    draw.rounded_rectangle(
        (progress_left, progress_y, progress_end, progress_y + 5),
        radius=3,
        fill="#536dfe",
    )

    top = max(280, y + 22)
    bottom = height - 95
    gap = 20
    columns = 2 if len(elements) > 3 else 1
    rows = max(1, (len(elements) + columns - 1) // columns)
    card_width = (width - 2 * (margin + 40) - gap * (columns - 1)) // columns
    card_height = min(112, max(72, (bottom - top - gap * (rows - 1)) // rows))
    boxes: list[tuple[int, int, int, int]] = []
    for idx, _element in enumerate(elements):
        row, col = divmod(idx, columns)
        left = margin + 40 + col * (card_width + gap)
        card_top = top + row * (card_height + gap)
        boxes.append((left, card_top, left + card_width, card_top + card_height))

    if spec.visual_type.value in {"diagram", "flowchart"} and len(boxes) > 1:
        for first, second in itertools.pairwise(boxes):
            x1, y1 = (first[0] + first[2]) / 2, (first[1] + first[3]) / 2
            x2, y2 = (second[0] + second[2]) / 2, (second[1] + second[3]) / 2
            dx, dy = x2 - x1, y2 - y1
            if dx == 0 and dy == 0:
                continue
            scale1 = min(
                (first[2] - first[0]) / 2 / abs(dx) if dx else float("inf"),
                (first[3] - first[1]) / 2 / abs(dy) if dy else float("inf"),
            )
            scale2 = min(
                (second[2] - second[0]) / 2 / abs(dx) if dx else float("inf"),
                (second[3] - second[1]) / 2 / abs(dy) if dy else float("inf"),
            )
            start = (x1 + dx * scale1, y1 + dy * scale1)
            end = (x2 - dx * scale2, y2 - dy * scale2)
            draw.line((*start, *end), fill="#8795ab", width=4)
            angle = math.atan2(end[1] - start[1], end[0] - start[0])
            wing = 8
            back_x = end[0] - 15 * math.cos(angle)
            back_y = end[1] - 15 * math.sin(angle)
            draw.polygon(
                [
                    end,
                    (back_x + wing * math.sin(angle), back_y - wing * math.cos(angle)),
                    (back_x - wing * math.sin(angle), back_y + wing * math.cos(angle)),
                ],
                fill="#8795ab",
            )

    for idx, element in enumerate(elements):
        box = boxes[idx]
        left, card_top = box[0], box[1]
        accent = "#536dfe" if idx % 2 == 0 else "#16a085"
        draw.rounded_rectangle(box, radius=16, fill="#f8faff", outline="#dce5f0", width=2)
        draw.rounded_rectangle((left, card_top, left + 9, card_top + card_height), radius=4, fill=accent)
        content = element.content.strip()
        _draw_text_block(
            draw,
            content,
            (left + 26, card_top + 19, box[2] - 20, box[3] - 13),
            font=body_font if element.emphasis else small_font,
            fill="#17243a" if element.emphasis else "#34445b",
            max_lines=3,
        )

    draw.text(
        (margin + 38, height - 72),
        "ARCOVA  •  LEARN THE IDEA",
        font=small_font,
        fill="#7b8798",
    )
    image.save(output, format="PNG", optimize=True)


def _probe_video(path: Path, timeout_seconds: int) -> dict[str, Any]:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        raise VisualEngineError("ffprobe is required to validate rendered visuals.")
    try:
        result = subprocess.run(
            [
                ffprobe,
                "-v",
                "error",
                "-show_entries",
                "format=duration:stream=codec_type,width,height,codec_name",
                "-of",
                "json",
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise VisualEngineError("Could not inspect the rendered visual video.") from exc
    if result.returncode != 0:
        raise VisualEngineError("ffprobe rejected the rendered visual video.")
    try:
        data = json.loads(result.stdout)
    except ValueError as exc:
        raise VisualEngineError("ffprobe returned invalid visual metadata.") from exc
    streams = data.get("streams") or []
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    if not video or int(video.get("width") or 0) <= 0 or int(video.get("height") or 0) <= 0:
        raise VisualEngineError("Rendered asset has no valid video stream.")
    duration = float((data.get("format") or {}).get("duration") or 0)
    if duration <= 0 or path.stat().st_size <= 0:
        raise VisualEngineError("Rendered visual is empty or has no duration.")
    return {"width": int(video["width"]), "height": int(video["height"]), "duration_ms": round(duration * 1000)}


def render_scene_visual(
    *,
    lesson_key: str,
    scene_id: str,
    visual_spec: VisualSpecification | dict[str, Any],
    duration_ms: int,
    asset_key: str | None = None,
) -> VisualRenderResult:
    """Render a validated visual specification using a trusted Pillow/FFmpeg renderer."""
    if not lesson_key or not scene_id or any(part in {".", ".."} for part in (lesson_key, scene_id)):
        raise VisualEngineError("Lesson and scene identifiers are invalid.")
    if duration_ms < 100 or duration_ms > 600_000:
        raise VisualEngineError("Visual duration must be between 100 ms and 10 minutes.")
    try:
        spec = (
            visual_spec
            if isinstance(visual_spec, VisualSpecification)
            else VisualSpecification.model_validate(visual_spec)
        )
    except (ValidationError, TypeError) as exc:
        raise VisualEngineError("Visual specification failed schema validation.") from exc

    width = int(getattr(settings, "VISUAL_RENDER_WIDTH", 1280))
    height = int(getattr(settings, "VISUAL_RENDER_HEIGHT", 720))
    fps = int(settings.ASSEMBLY_VIDEO_FPS)
    timeout = int(getattr(settings, "VISUAL_RENDER_TIMEOUT_SECONDS", 120))
    engine = str(getattr(settings, "VISUAL_ENGINE", "pillow_ffmpeg")).strip().lower()
    if engine not in {"pillow_ffmpeg", "pillow-ffmpeg"}:
        raise VisualEngineError(
            f"VISUAL_ENGINE '{engine}' is unavailable; configure pillow_ffmpeg."
        )
    output_key = asset_key or f"video/{lesson_key}/{scene_id}.mp4"
    output_path = safe_media_path(output_key)
    if output_path is None:
        raise VisualEngineError("Visual asset key is not a safe media path.")

    spec_data = spec.model_dump(mode="json")
    fingerprint = hashlib.sha256(
        json.dumps(
            {
                "spec": spec_data,
                "duration_ms": duration_ms,
                "width": width,
                "height": height,
                "fps": fps,
                "renderer": engine,
                "renderer_version": "progressive-2d-v2",
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    sidecar = output_path.with_suffix(".visual.json")
    if output_path.is_file() and sidecar.is_file():
        try:
            metadata = json.loads(sidecar.read_text(encoding="utf-8"))
            if metadata.get("fingerprint") == fingerprint:
                probe = _probe_video(output_path, timeout)
                return VisualRenderResult(
                    scene_id=scene_id,
                    asset_key=output_key,
                    width=probe["width"],
                    height=probe["height"],
                    duration_ms=probe["duration_ms"],
                    renderer="pillow-ffmpeg-progressive-v2",
                    checksum_sha256=hashlib.sha256(output_path.read_bytes()).hexdigest(),
                    cached=True,
                )
        except (OSError, ValueError, VisualEngineError):
            pass

    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise VisualEngineError("ffmpeg is required to render scene visuals.")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    frame_count = min(6, max(3, len(spec.elements)))
    frame_paths = [
        output_path.with_name(f".{scene_id}.frame_{index:02d}.png")
        for index in range(frame_count)
    ]
    concat_path = output_path.with_name(f".{scene_id}.frames.ffconcat")
    temp_path = output_path.with_name(f".{scene_id}.render.tmp.mp4")
    try:
        concat_lines = ["ffconcat version 1.0"]
        frame_duration = max(0.1, duration_ms / 1000 / frame_count)
        for index, frame_path in enumerate(frame_paths):
            visible = (
                len(spec.elements)
                if index == frame_count - 1
                else (
                    max(1, (index + 1) * len(spec.elements) // frame_count)
                    if spec.elements
                    else 0
                )
            )
            _render_frame(
                spec,
                frame_path,
                width,
                height,
                visible_element_count=visible,
                step_index=index,
                step_count=frame_count,
            )
            concat_lines.extend(
                [
                    f"file '{frame_path.resolve().as_posix()}'",
                    f"duration {frame_duration:.4f}",
                ]
            )
        # concat demuxer requires a final repeated file to honor its duration.
        concat_lines.append(f"file '{frame_paths[-1].resolve().as_posix()}'")
        concat_path.write_text("\n".join(concat_lines) + "\n", encoding="utf-8")
        result = subprocess.run(
            [
                ffmpeg,
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(concat_path),
                "-t",
                f"{duration_ms / 1000:.3f}",
                "-r",
                str(fps),
                "-fps_mode",
                "cfr",
                "-an",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "23",
                "-pix_fmt",
                "yuv420p",
                "-movflags",
                "+faststart",
                str(temp_path),
            ],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        if result.returncode != 0 or not temp_path.is_file():
            details = (result.stderr or result.stdout or "").strip().splitlines()
            reason = details[-1][:240] if details else "unknown FFmpeg error"
            raise VisualEngineError(
                f"FFmpeg failed to encode the scene visual: {reason}"
            )
        probe = _probe_video(temp_path, timeout)
        if abs(probe["duration_ms"] - duration_ms) > max(250, round(1000 / fps) * 2):
            raise VisualEngineError("Rendered visual duration differs from its target.")
        temp_path.replace(output_path)
        checksum = hashlib.sha256(output_path.read_bytes()).hexdigest()
        sidecar.write_text(
            json.dumps({"fingerprint": fingerprint, "checksum_sha256": checksum}, separators=(",", ":")),
            encoding="utf-8",
        )
        return VisualRenderResult(
            scene_id=scene_id,
            asset_key=output_key,
            width=probe["width"],
            height=probe["height"],
            duration_ms=probe["duration_ms"],
            renderer="pillow-ffmpeg-progressive-v2",
            checksum_sha256=checksum,
            cached=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise VisualEngineError("Scene visual rendering timed out.") from exc
    finally:
        for frame_path in frame_paths:
            frame_path.unlink(missing_ok=True)
        concat_path.unlink(missing_ok=True)
        temp_path.unlink(missing_ok=True)


def fallback_visual_spec(narration_text: str) -> dict[str, Any]:
    """Build a safe readable visual when deterministic planning has no visual metadata."""
    cleaned = " ".join((narration_text or "").split())
    if not cleaned:
        raise VisualEngineError("Cannot create a fallback visual without narration.")
    cleaned = " ".join(clean_section_content(cleaned).split())
    title = textwrap.shorten(cleaned, width=90, placeholder="…")
    sentences = split_visual_beats(cleaned)
    if len(sentences) < 2:
        words = cleaned.split()
        if len(words) > 12:
            midpoint = len(words) // 2
            sentences = [" ".join(words[:midpoint]), " ".join(words[midpoint:])]
    beats = sentences[:4] or [cleaned]
    return {
        "visual_type": "callout",
        "title": title,
        "description": "Follow the idea step by step.",
        "elements": [
            {
                "element_type": "text",
                "content": beat[:700],
                "position": "center" if index == 0 else "bottom",
                "emphasis": index == 0,
            }
            for index, beat in enumerate(beats)
        ],
        "layout": "centered",
    }


def split_visual_beats(text: str) -> list[str]:
    """Split narration into short, source-faithful beats for fallback visuals."""
    parts = [
        " ".join(part.split())
        for part in re.split(r"(?<=[.!?])\s+|\s*[;:]\s*", text)
        if part.strip()
    ]
    if len(parts) > 1:
        return parts
    words = text.split()
    return [" ".join(words[index:index + 12]) for index in range(0, len(words), 12)]
