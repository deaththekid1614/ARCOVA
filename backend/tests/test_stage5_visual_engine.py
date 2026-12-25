from __future__ import annotations

import shutil

import pytest

from app.config import settings
from app.services.assembly import assemble_lesson_media
from app.services.audio_provider import LocalSynthAudioProvider
from app.services.visual_engine import (
    VisualEngineError,
    fallback_visual_spec,
    render_scene_visual,
)
from app.services.voice_engine import synthesize_scene_voice


@pytest.fixture
def isolated_media(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "MEDIA_DIR", str(tmp_path / "media"))
    monkeypatch.setattr(settings, "VISUAL_RENDER_WIDTH", 960)
    monkeypatch.setattr(settings, "VISUAL_RENDER_HEIGHT", 540)
    return tmp_path / "media"


def test_scene_visual_renders_video_and_reuses_content_cache(isolated_media):
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("FFmpeg and ffprobe are required for this renderer check.")

    spec = {
        "visual_type": "flowchart",
        "title": "A simple data workflow",
        "description": "A clear sequence for turning source data into a useful result.",
        "elements": [
            {"element_type": "text", "content": "Collect data", "position": "left"},
            {"element_type": "text", "content": "Find patterns", "position": "center"},
            {"element_type": "text", "content": "Explain results", "position": "right"},
        ],
        "layout": "left_to_right",
    }

    first = render_scene_visual(
        lesson_key="test_lesson",
        scene_id="scene_001",
        visual_spec=spec,
        duration_ms=1200,
    )
    second = render_scene_visual(
        lesson_key="test_lesson",
        scene_id="scene_001",
        visual_spec=spec,
        duration_ms=1200,
    )

    assert first.asset_key == "video/test_lesson/scene_001.mp4"
    assert first.width == 960
    assert first.height == 540
    assert abs(first.duration_ms - 1200) <= 250
    assert len(first.checksum_sha256) == 64
    assert not first.cached
    assert second.cached
    assert second.checksum_sha256 == first.checksum_sha256
    assert (isolated_media / first.asset_key).is_file()


def test_scene_visual_rejects_unvalidated_or_unsafe_spec(isolated_media):
    with pytest.raises(VisualEngineError, match="schema validation"):
        render_scene_visual(
            lesson_key="test_lesson",
            scene_id="scene_001",
            visual_spec={
                "visual_type": "<script>",
                "description": "unsafe",
                "unexpected_renderer_code": "run this",
            },
            duration_ms=1000,
        )

    with pytest.raises(VisualEngineError, match="safe media path"):
        render_scene_visual(
            lesson_key="test_lesson",
            scene_id="scene_001",
            visual_spec=fallback_visual_spec("A source-grounded idea."),
            duration_ms=1000,
            asset_key="video/../escape.mp4",
        )


def test_fallback_visual_uses_scene_narration():
    spec = fallback_visual_spec("Indexes help a database find records faster.")
    assert spec["visual_type"] == "callout"
    assert spec["elements"][0]["content"] == (
        "Indexes help a database find records faster."
    )


def test_scene_visual_preserves_long_storyboard_duration(isolated_media):
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("FFmpeg and ffprobe are required for this renderer check.")

    visual = render_scene_visual(
        lesson_key="test_lesson",
        scene_id="long_storyboard",
        visual_spec=fallback_visual_spec(
            "Need for big data technologies, traditional database limitations, "
            "limited scalability performance bottlenecks, high infrastructure "
            "costs, and difficulty handling growing data."
        ),
        duration_ms=10_575,
    )

    assert abs(visual.duration_ms - 10_575) <= 100


def test_multiscene_assembly_produces_mp4_and_cumulative_srt(isolated_media):
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("FFmpeg and ffprobe are required for assembly checks.")

    lesson_key = "stage5_vertical_slice"
    scene_data = []
    for index, narration in enumerate(
        [
            "Data is collected to answer a clear question.",
            "Patterns in the data help explain the result.",
        ],
        start=1,
    ):
        scene_id = f"scene_{index:03d}"
        voice = synthesize_scene_voice(
            lesson_key=lesson_key,
            scene_id=scene_id,
            sequence_index=index,
            narration_text=narration,
            provider=LocalSynthAudioProvider(),
        )
        visual = render_scene_visual(
            lesson_key=lesson_key,
            scene_id=scene_id,
            visual_spec=fallback_visual_spec(narration),
            duration_ms=voice.duration_ms,
        )
        scene_data.append(
            {
                "scene_id": scene_id,
                "sequence_index": index,
                "voice_asset_key": voice.voice_asset_key,
                "visual_asset_key": visual.asset_key,
                "subtitle_asset_key": voice.subtitle_asset_key,
                "duration_ms": voice.duration_ms,
            }
        )

    assembled = assemble_lesson_media(
        lesson_key=lesson_key,
        scenes=list(reversed(scene_data)),
    )

    assert assembled.assembled_video_key == (
        f"video/assembled/{lesson_key}/lesson.mp4"
    )
    assert assembled.assembled_srt_key == (
        f"subtitles/assembled/{lesson_key}/lesson.srt"
    )
    final_video = isolated_media / assembled.assembled_video_key
    final_srt = isolated_media / assembled.assembled_srt_key
    assert final_video.is_file() and final_video.stat().st_size > 0
    assert final_srt.is_file()
    subtitle_text = final_srt.read_text(encoding="utf-8")
    assert "Data is collected" in subtitle_text
    assert "Patterns in the data" in subtitle_text
    assert "00:00:0" in subtitle_text
