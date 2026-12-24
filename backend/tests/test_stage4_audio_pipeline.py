from __future__ import annotations

import io
import shutil
import time

import docx
import pyotp
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services.assembly import assemble_lesson_media
from app.services.audio_qa import run_audio_qa_for_scenes
from app.services.media import get_media_root
from app.services.scene_contract import (
    load_scene_contract_file,
    scene_cache_key,
    validate_scene_contract_dict,
)
from app.services.voice_engine import synthesize_scene_voice
from scripts.seed_stage3 import (
    OPERATOR_EMAIL,
    OPERATOR_PASSWORD,
    OPERATOR_TOTP_SECRET,
    run_seed_stage3,
)

client = TestClient(app)


@pytest.fixture(scope="module", autouse=True)
def _seed_stage3_clean_state():
    run_seed_stage3()


def _otp() -> str:
    return pyotp.TOTP(OPERATOR_TOTP_SECRET).now()


def operator_login() -> str:
    r = client.post(
        "/auth/login",
        json={
            "email": OPERATOR_EMAIL,
            "password": OPERATOR_PASSWORD,
            "otp_code": _otp(),
        },
    )
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def make_sample_docx() -> bytes:
    doc = docx.Document()
    doc.add_heading("Data Science Foundations", level=1)
    doc.add_paragraph(
        "Data science combines questions, data and code. It helps teams make decisions from evidence."
    )
    doc.add_paragraph(
        "Every project starts by framing a clear problem statement before collecting any data."
    )
    doc.add_heading("Lifecycle", level=2)
    doc.add_paragraph(
        "Collect data, clean it, explore patterns, then evaluate models and communicate findings."
    )
    doc.add_paragraph(
        "Python and SQL are common tools for data handling and analysis."
    )
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _wait_for_job(headers: dict[str, str], job_id: str, timeout_sec: float = 45.0) -> dict:
    deadline = time.time() + timeout_sec
    last = None
    while time.time() < deadline:
        r = client.get(f"/developer/jobs/{job_id}", headers=headers)
        assert r.status_code == 200, r.text
        last = r.json()
        st = last["job"]["status"]
        if st in {"awaiting_review", "failed", "approved", "rejected", "needs_regeneration"}:
            return last
        time.sleep(0.25)
    raise AssertionError(f"Job did not reach review/failed state in time; last={last}")


def _clean_media_for_lesson(lesson_key: str) -> None:
    media_root = get_media_root()
    for rel in (
        f"audio/{lesson_key}",
        f"subtitles/{lesson_key}",
        f"video/{lesson_key}",
        f"audio/assembled/{lesson_key}",
        f"subtitles/assembled/{lesson_key}",
        f"video/assembled/{lesson_key}",
    ):
        shutil.rmtree(media_root / rel, ignore_errors=True)


def test_stage4_contract_fixture_and_cache_key():
    contract = load_scene_contract_file("tests/fixtures/stage4_scene_contract.json")
    assert contract.contract_version == "1.0"
    assert contract.lesson_id == "fixture_lesson_001"
    assert len(contract.scenes) == 3
    ordered = [s.scene_id for s in contract.sorted_scenes()]
    assert ordered == ["scene_001", "scene_002", "scene_003"]

    k1 = scene_cache_key(
        lesson_id="fixture_lesson_001",
        scene_id="scene_001",
        narration_text="Welcome to data science. Data science combines questions, data, and code.",
        voice_profile="alby_default",
        provider="local_synth",
        model="local-synth-v1",
    )
    k2 = scene_cache_key(
        lesson_id="fixture_lesson_001",
        scene_id="scene_001",
        narration_text="Welcome  to data science.   Data science combines questions, data, and code.",
        voice_profile="alby_default",
        provider="local_synth",
        model="local-synth-v1",
    )
    assert k1 == k2

    with pytest.raises(ValueError):
        validate_scene_contract_dict(
            {
                "contract_version": "1.0",
                "lesson_id": "bad",
                "scenes": [
                    {"scene_id": "scene_001", "sequence_index": 1, "narration_text": "ok"},
                    {"scene_id": "scene_001", "sequence_index": 2, "narration_text": "dup"},
                ],
            }
        )


def test_stage4_voice_engine_idempotent_qa_and_assembly_policy():
    _clean_media_for_lesson("stage4test_001")

    text = "Audio authority means narration must never be silently truncated during assembly."
    r1 = synthesize_scene_voice(
        lesson_key="stage4test_001",
        scene_id="scene_001",
        sequence_index=1,
        narration_text=text,
    )
    assert r1.cached is False
    assert r1.duration_ms > 500
    assert r1.words_count >= 8
    assert r1.voice_asset_key.endswith(".wav")
    assert r1.subtitle_asset_key.endswith(".vtt")
    assert r1.word_timings_key.endswith(".json")

    # Second call with same text must hit cache and not duplicate
    r2 = synthesize_scene_voice(
        lesson_key="stage4test_001",
        scene_id="scene_001",
        sequence_index=1,
        narration_text=text,
    )
    assert r2.cached is True
    assert r2.duration_ms == r1.duration_ms
    assert r2.cache_key == r1.cache_key

    # QA + normalization
    qa = run_audio_qa_for_scenes(
        lesson_key="stage4test_001",
        scenes=[
            {
                "scene_id": "scene_001",
                "voice_asset_key": r1.voice_asset_key,
                "subtitle_asset_key": r1.subtitle_asset_key,
                "word_timings_key": r1.word_timings_key,
                "playback_asset_key": r1.playback_asset_key,
                "duration_ms": r1.duration_ms,
            }
        ],
        normalize=True,
        refresh_playback=True,
    )
    assert qa.passed is True, [i.to_dict() for i in qa.failed_items]
    assert len(qa.items) >= 8
    assert qa.normalized_scenes == ["scene_001"] or "scene_001" in qa.normalized_scenes

    media_root = get_media_root()
    original_backup = media_root / r1.voice_asset_key
    orig_wav_backup = original_backup.with_suffix(".orig.wav")
    assert orig_wav_backup.is_file()

    # Assembly with no visual -> placeholder generated sized to audio, never truncated
    asm = assemble_lesson_media(
        lesson_key="stage4test_001",
        scenes=[
            {
                "scene_id": "scene_001",
                "sequence_index": 1,
                "voice_asset_key": r1.voice_asset_key,
                "subtitle_asset_key": r1.subtitle_asset_key,
                "duration_ms": r1.duration_ms,
            }
        ],
    )
    assert asm.total_duration_ms == r1.duration_ms
    assert len(asm.scenes) == 1
    assert asm.scenes[0].sync_action in {
        "generated_placeholder_visual",
        "loop_visual_to_audio",
        "matched_duration",
    }
    assert asm.assembled_subtitle_key.endswith("lesson.vtt")
    assert (media_root / asm.assembled_subtitle_key).is_file()


def test_stage4_pipeline_end_to_end_and_regenerate_scene_audio():
    op_headers = auth_headers(operator_login())

    upload_resp = client.post(
        "/developer/sources/upload",
        headers=op_headers,
        files={
            "file": (
                "stage4_data_science.docx",
                make_sample_docx(),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
        data={
            "module_title": "Stage 4 Audio Pipeline Module",
            "subject": "Data Science",
            "language": "en",
            "target_student_level": "beginner",
            "teacher_contact_email": "teacher1@arcova.edu",
            "copyright_confirmed": "true",
            "start_job": "true",
        },
    )
    assert upload_resp.status_code == 201, upload_resp.text
    job_id = upload_resp.json()["job_id"]
    assert job_id

    job_detail = _wait_for_job(op_headers, job_id)
    assert job_detail["job"]["status"] == "awaiting_review", job_detail["job"]
    assert len(job_detail["audio_qa"]) >= 5
    assert all(item["passed"] for item in job_detail["audio_qa"]), job_detail["audio_qa"]
    assert job_detail["assembly"] is not None
    assert job_detail["assembly"]["all_passed"] is True
    assert job_detail["telemetry"] is not None
    assert job_detail["telemetry"]["scene_count"] >= 1
    assert job_detail["telemetry"]["audio_qa_passed"] is True
    assert job_detail["telemetry"]["assembly_passed"] is True
    assert job_detail["telemetry"]["stage_seconds"]["planning"] >= 0
    assert job_detail["telemetry"]["stage_seconds"]["voice"] >= 0
    assert job_detail["telemetry"]["stage_seconds"]["visual"] >= 0
    assert job_detail["telemetry"]["stage_seconds"]["assembly"] >= 0
    assert job_detail["telemetry"]["generation_total_seconds"] > 0
    assert job_detail["telemetry"]["object_storage_uploads"] == 0

    course_id = job_detail["job"]["course_id"]
    assert course_id

    preview = client.get(
        f"/developer/courses/{course_id}/preview", headers=op_headers
    ).json()
    lesson = preview["modules"][0]["lessons"][0]
    scene = lesson["scenes"][0]
    assert lesson["video_asset_key"].endswith("/lesson.mp4")
    assert lesson["video_url"] and "token=" in lesson["video_url"]
    assert lesson["subtitle_url"] and "token=" in lesson["subtitle_url"]
    assert scene["video_url"] and "token=" in scene["video_url"]
    assert scene["subtitle_url"] and "token=" in scene["subtitle_url"]
    assert job_detail["assembly"]["lessons"]
    lesson_assembly = next(iter(job_detail["assembly"]["lessons"].values()))
    assert lesson_assembly["assembled_video_key"].endswith("/lesson.mp4")
    assert lesson_assembly["video_qa"]["passed"] is True
    assert scene["audio_provider"] in {"kokoro", "local_synth"}
    assert scene["audio_cache_key"]
    assert len(scene["audio_qa"]) >= 1
    assert all(item["passed"] for item in scene["audio_qa"])

    visual_resp = client.post(
        f"/developer/scenes/{scene['id']}/regenerate-visual",
        headers=op_headers,
    )
    assert visual_resp.status_code == 200, visual_resp.text
    visual_data = visual_resp.json()
    assert visual_data["scene_id"] == scene["scene_id"]
    assert visual_data["video_url"] and "token=" in visual_data["video_url"]
    assert visual_data["checksum_sha256"]

    # If real TTS (kokoro) is active, verify Whisper alignment produced real timings
    if scene["audio_provider"] == "kokoro":
        import json
        media_root = get_media_root()
        timings_path = media_root / scene["word_timings_key"]
        assert timings_path.is_file(), "Kokoro scene must have timings JSON"
        tdata = json.loads(timings_path.read_text(encoding="utf-8"))
        assert tdata.get("provider") == "kokoro"
        assert len(tdata.get("words") or []) > 0
        flags = tdata.get("qa_flags") or []
        assert "word_timings_fallback_proportional" not in flags

    # Regenerate scene audio explicitly (forces new synthesis, keeps deterministic keys)
    regen_resp = client.post(
        f"/developer/scenes/{scene['id']}/regenerate-audio",
        headers=op_headers,
    )
    assert regen_resp.status_code == 200, regen_resp.text
    regen_data = regen_resp.json()
    assert regen_data["scene_id"] == scene["scene_id"]
    assert regen_data["duration_ms"] > 0
    assert regen_data["voice_asset_key"].endswith(".wav")
    assert len(regen_data["audio_qa"]) >= 1
    assert all(item["passed"] for item in regen_data["audio_qa"])

    # Editing narration updates timings/subtitles/audio deterministically
    patch_resp = client.patch(
        f"/developer/scenes/{scene['id']}",
        headers=op_headers,
        json={"narration_text": "Updated Stage 4 narration text for the first scene."},
    )
    assert patch_resp.status_code == 200, patch_resp.text
    patched = patch_resp.json()
    assert "Updated Stage 4 narration" in patched["narration_text"]
    assert patched["duration_ms"] > 0
    assert all(item["passed"] for item in patched["audio_qa"])

    course_id = job_detail["job"]["course_id"]
    approval = client.post(
        f"/developer/courses/{course_id}/review",
        headers=op_headers,
        json={"decision": "approved", "notes": "Stage 5 end-to-end verification."},
    )
    assert approval.status_code == 200, approval.text
    publish = client.post(
        f"/developer/courses/{course_id}/publish",
        headers=op_headers,
    )
    assert publish.status_code == 200, publish.text

    student_login = client.post(
        "/auth/login",
        json={"email": "student1@arcova.edu", "password": "ArcovaPass123!"},
    )
    assert student_login.status_code == 200, student_login.text
    student_headers = auth_headers(student_login.json()["access_token"])
    enroll = client.post(
        f"/developer/courses/{course_id}/enroll-student",
        headers=op_headers,
        json={"student_email": "student1@arcova.edu"},
    )
    assert enroll.status_code == 200, enroll.text
    student_courses = client.get("/student/courses", headers=student_headers)
    assert student_courses.status_code == 200, student_courses.text
    published_course = next(
        course for course in student_courses.json() if course["id"] == course_id
    )
    student_detail = client.get(
        f"/student/courses/{published_course['id']}",
        headers=student_headers,
    )
    assert student_detail.status_code == 200, student_detail.text
    student_lesson_summary = student_detail.json()["modules"][0]["lessons"][0]
    student_lesson_response = client.get(
        f"/student/lessons/{student_lesson_summary['id']}",
        headers=student_headers,
    )
    assert student_lesson_response.status_code == 200, student_lesson_response.text
    student_lesson = student_lesson_response.json()
    assert student_lesson["video_url"] and "token=" in student_lesson["video_url"]
    assert student_lesson["subtitle_url"] and "token=" in student_lesson["subtitle_url"]
