from __future__ import annotations

import io
import time

import docx
import pyotp
import pytest
from fastapi.testclient import TestClient

from app.main import app
from scripts.seed_stage3 import (
    OPERATOR_EMAIL,
    OPERATOR_PASSWORD,
    OPERATOR_TOTP_SECRET,
    run_seed_stage3,
)

client = TestClient(app)

STUDENT1 = {"email": "student1@arcova.edu", "password": "ArcovaPass123!"}
TEACHER1 = {"email": "teacher1@arcova.edu", "password": "ArcovaPass123!"}


@pytest.fixture(scope="module", autouse=True)
def _seed_stage3_clean_state():
    run_seed_stage3()


def _otp() -> str:
    return pyotp.TOTP(OPERATOR_TOTP_SECRET).now()


def login(creds: dict) -> str:
    r = client.post("/auth/login", json=creds)
    assert r.status_code == 200, f"Login failed for {creds['email']}: {r.text}"
    return r.json()["access_token"]


def operator_login() -> str:
    r = client.post(
        "/auth/login",
        json={
            "email": OPERATOR_EMAIL,
            "password": OPERATOR_PASSWORD,
            "otp_code": _otp(),
        },
    )
    assert r.status_code == 200, f"Operator login failed: {r.text}"
    data = r.json()
    assert "developer_operator" in data["user"]["roles"]
    assert data["user"]["mfa_enabled"] is True
    return data["access_token"]


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def make_sample_docx() -> bytes:
    doc = docx.Document()
    doc.add_heading("Python Basics", level=1)
    doc.add_paragraph(
        "Python is a readable programming language. Variables store values and can be reassigned."
    )
    doc.add_paragraph(
        "Functions group reusable logic. Loops repeat work until a condition changes."
    )
    doc.add_heading("Data Types", level=2)
    doc.add_paragraph(
        "Integers represent whole numbers. Strings represent text. Lists hold ordered items."
    )
    doc.add_paragraph(
        "Dictionaries map keys to values. Tuples are immutable sequences."
    )
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _wait_for_job(headers: dict[str, str], job_id: str, timeout_sec: float = 30.0) -> dict:
    deadline = time.time() + timeout_sec
    last = None
    while time.time() < deadline:
        r = client.get(f"/developer/jobs/{job_id}", headers=headers)
        assert r.status_code == 200, r.text
        last = r.json()
        st = last["job"]["status"]
        if st in {"awaiting_review", "failed", "approved", "rejected", "needs_regeneration"}:
            return last
        time.sleep(0.2)
    raise AssertionError(f"Job did not reach review/failed state in time; last={last}")


def test_stage3_content_ops_end_to_end():
    # 1. Operator login requires valid TOTP
    missing_otp = client.post(
        "/auth/login",
        json={"email": OPERATOR_EMAIL, "password": OPERATOR_PASSWORD},
    )
    assert missing_otp.status_code == 401

    wrong_otp = client.post(
        "/auth/login",
        json={
            "email": OPERATOR_EMAIL,
            "password": OPERATOR_PASSWORD,
            "otp_code": "000000",
        },
    )
    assert wrong_otp.status_code == 401

    op_token = operator_login()
    op_headers = auth_headers(op_token)

    # 2. Role boundary: student/teacher cannot access developer endpoints
    student_token = login(STUDENT1)
    teacher_token = login(TEACHER1)
    assert client.get("/developer/sources", headers=auth_headers(student_token)).status_code == 403
    assert client.get("/developer/sources", headers=auth_headers(teacher_token)).status_code == 403
    assert client.get("/developer/sources").status_code == 401

    # 3. Upload real DOCX with metadata -> pipeline runs -> awaiting_review
    docx_bytes = make_sample_docx()
    upload_resp = client.post(
        "/developer/sources/upload",
        headers=op_headers,
        files={
            "file": (
                "python_basics.docx",
                docx_bytes,
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
        data={
            "module_title": "Python Basics Module",
            "subject": "Python",
            "language": "en",
            "target_student_level": "beginner",
            "teacher_contact_email": "teacher1@arcova.edu",
            "copyright_confirmed": "true",
            "start_job": "true",
        },
    )
    assert upload_resp.status_code == 201, upload_resp.text
    upload_data = upload_resp.json()
    source_id = upload_data["source_document"]["id"]
    job_id = upload_data["job_id"]
    assert source_id and job_id

    job_detail = _wait_for_job(op_headers, job_id)
    assert job_detail["job"]["status"] == "awaiting_review", job_detail
    assert len(job_detail["events"]) >= 4
    assert len(job_detail["attempts"]) >= 1
    assert any(a["status"] == "completed" for a in job_detail["attempts"])
    assert len(job_detail["quality_checks"]) >= 5
    assert all(c["passed"] for c in job_detail["quality_checks"]), job_detail["quality_checks"]

    course_id = job_detail["job"]["course_id"]
    assert course_id is not None

    # 4. Source detail has extraction + references
    src_detail = client.get(f"/developer/sources/{source_id}", headers=op_headers)
    assert src_detail.status_code == 200
    src_data = src_detail.json()
    assert src_data["extraction"] is not None
    assert src_data["extraction"]["raw_text"]
    assert len(src_data["extraction"]["references"]) >= 2

    # 5. Preview generated course
    preview_resp = client.get(
        f"/developer/courses/{course_id}/preview", headers=op_headers
    )
    assert preview_resp.status_code == 200, preview_resp.text
    preview = preview_resp.json()
    assert preview["title"] == "Python Basics Module"
    assert preview["status"] == "draft"
    assert len(preview["modules"]) >= 1
    mod = preview["modules"][0]
    assert len(mod["lessons"]) >= 1
    lesson = mod["lessons"][0]
    assert len(lesson["scenes"]) >= 1
    assert len(lesson["assessments"]) >= 1
    assessment = lesson["assessments"][0]
    assert len(assessment["questions"]) >= 2

    # 6. Edit lesson, scene, question as operator
    lesson_patch = client.patch(
        f"/developer/lessons/{lesson['id']}",
        headers=op_headers,
        json={"title": "Python Basics (Reviewed)", "xp_reward": 15},
    )
    assert lesson_patch.status_code == 200, lesson_patch.text
    assert lesson_patch.json()["title"] == "Python Basics (Reviewed)"
    assert lesson_patch.json()["xp_reward"] == 15

    scene_row_id = lesson["scenes"][0]["id"]
    scene_patch = client.patch(
        f"/developer/scenes/{scene_row_id}",
        headers=op_headers,
        json={"narration_text": "Reviewed narration: Python is a readable programming language."},
    )
    assert scene_patch.status_code == 200, scene_patch.text
    assert "Reviewed narration" in scene_patch.json()["narration_text"]

    question_row_id = assessment["questions"][0]["id"]
    q_patch = client.patch(
        f"/developer/questions/{question_row_id}",
        headers=op_headers,
        json={"hint": "Reviewed hint", "explanation": "Reviewed explanation"},
    )
    assert q_patch.status_code == 200, q_patch.text
    assert q_patch.json()["hint"] == "Reviewed hint"

    # 7. Review approve -> publish
    review_resp = client.post(
        f"/developer/courses/{course_id}/review",
        headers=op_headers,
        json={"decision": "approved", "notes": "Content checked and approved."},
    )
    assert review_resp.status_code == 200, review_resp.text
    assert review_resp.json()["decision"] == "approved"

    publish_resp = client.post(
        f"/developer/courses/{course_id}/publish", headers=op_headers
    )
    assert publish_resp.status_code == 200, publish_resp.text
    assert publish_resp.json()["status"] == "published"

    # 8. Assign teacher & enroll student
    assign_resp = client.post(
        f"/developer/courses/{course_id}/assign-teacher",
        headers=op_headers,
        json={"teacher_email": TEACHER1["email"]},
    )
    assert assign_resp.status_code == 200, assign_resp.text
    assert assign_resp.json()["teacher_id"]

    enroll_resp = client.post(
        f"/developer/courses/{course_id}/enroll-student",
        headers=op_headers,
        json={"student_email": STUDENT1["email"]},
    )
    assert enroll_resp.status_code == 200, enroll_resp.text
    assert enroll_resp.json()["student_id"]

    # 9. Intended student sees the published generated course and can consume it
    student_headers = auth_headers(student_token)
    student_courses = client.get("/student/courses", headers=student_headers)
    assert student_courses.status_code == 200
    titles = [c["title"] for c in student_courses.json()]
    assert "Python Basics Module" in titles

    generated_course_summary = next(
        c for c in student_courses.json() if c["title"] == "Python Basics Module"
    )
    assert generated_course_summary["status"] == "published"

    gen_course_detail = client.get(
        f"/student/courses/{generated_course_summary['id']}", headers=student_headers
    )
    assert gen_course_detail.status_code == 200
    gen_mod = gen_course_detail.json()["modules"][0]
    gen_lesson_summary = gen_mod["lessons"][0]

    gen_lesson_detail = client.get(
        f"/student/lessons/{gen_lesson_summary['id']}", headers=student_headers
    )
    assert gen_lesson_detail.status_code == 200
    gen_lesson = gen_lesson_detail.json()
    assert gen_lesson["title"] == "Python Basics (Reviewed)"
    assert gen_lesson["xp_reward"] == 15
    assert len(gen_lesson["scenes"]) >= 1
    scene0 = gen_lesson["scenes"][0]
    assert scene0["audio_url"] and "token=" in scene0["audio_url"]
    assert scene0["subtitle_url"] and "token=" in scene0["subtitle_url"]

    audio_rel = scene0["audio_url"].replace("http://127.0.0.1:8000", "")
    media_resp = client.get(audio_rel)
    assert media_resp.status_code == 200
    assert len(media_resp.content) > 100

    complete_resp = client.post(
        f"/student/lessons/{gen_lesson_summary['id']}/complete",
        headers=student_headers,
    )
    assert complete_resp.status_code == 200, complete_resp.text
    assert complete_resp.json()["status"] == "completed"
    assert complete_resp.json()["xp_awarded"] == 15

    gen_assessment_id = gen_lesson["assessments"][0]
    student_assessment = client.get(
        f"/student/assessments/{gen_assessment_id}", headers=student_headers
    )
    assert student_assessment.status_code == 200
    student_qs = student_assessment.json()["questions"]
    assert len(student_qs) >= 2

    refreshed_preview = client.get(
        f"/developer/courses/{course_id}/preview", headers=op_headers
    ).json()
    q_by_id: dict[str, str] = {}
    for m in refreshed_preview["modules"]:
        for l in m["lessons"]:
            for a in l["assessments"]:
                for q in a["questions"]:
                    q_by_id[q["id"]] = q["correct_answer"]

    submit_payload = {
        "answers": [
            {"question_id": q["id"], "response_text": q_by_id[q["id"]]}
            for q in student_qs
        ]
    }
    submit_resp = client.post(
        f"/student/assessments/{gen_assessment_id}/submit",
        headers=student_headers,
        json=submit_payload,
    )
    assert submit_resp.status_code == 200, submit_resp.text
    submit_data = submit_resp.json()
    assert submit_data["score"] == submit_data["max_score"]
    assert submit_data["xp_awarded"] > 0

    # 10. Teacher sees assigned generated course
    teacher_headers = auth_headers(teacher_token)
    teacher_courses = client.get("/teacher/courses", headers=teacher_headers)
    assert teacher_courses.status_code == 200
    assert any(c["title"] == "Python Basics Module" for c in teacher_courses.json())

    # 11. Audit logs recorded sensitive actions
    audit_resp = client.get("/developer/audit-logs?limit=200", headers=op_headers)
    assert audit_resp.status_code == 200
    actions = {row["action"] for row in audit_resp.json()}
    assert "internal_login" in actions
    assert "source_uploaded" in actions
    assert "lesson_edited" in actions
    assert "scene_edited" in actions
    assert "question_edited" in actions
    assert "course_review_approved" in actions
    assert "course_published" in actions
    assert "teacher_assigned" in actions
    assert "student_enrolled" in actions


def test_stage3_review_reject_and_access_controls():
    op_headers = auth_headers(operator_login())
    student_headers = auth_headers(login(STUDENT1))
    teacher_headers = auth_headers(login(TEACHER1))

    courses_resp = client.get("/developer/courses", headers=op_headers)
    assert courses_resp.status_code == 200
    courses = courses_resp.json()

    gen_course = next(c for c in courses if c["title"] == "Python Basics Module")
    course_id = gen_course["id"]
    assert gen_course["status"] == "published"
    assert gen_course["lesson_count"] >= 1
    assert gen_course["assigned_teachers_count"] >= 1
    assert gen_course["enrolled_students_count"] >= 1
    assert gen_course["latest_review_decision"] == "approved"

    # Access endpoint lists teacher and student
    access_resp = client.get(f"/developer/courses/{course_id}/access", headers=op_headers)
    assert access_resp.status_code == 200
    access_data = access_resp.json()
    assert any(t["email"] == TEACHER1["email"] for t in access_data["teachers"])
    assert any(s["email"] == STUDENT1["email"] for s in access_data["students"])

    # Currently visible to both portals
    assert "Python Basics Module" in [
        c["title"] for c in client.get("/student/courses", headers=student_headers).json()
    ]
    assert "Python Basics Module" in [
        c["title"] for c in client.get("/teacher/courses", headers=teacher_headers).json()
    ]

    # Unenroll student -> disappears from student portal
    enrollment_id = next(
        s["enrollment_id"] for s in access_data["students"] if s["email"] == STUDENT1["email"]
    )
    unenroll_resp = client.delete(
        f"/developer/courses/{course_id}/enroll-student/{enrollment_id}",
        headers=op_headers,
    )
    assert unenroll_resp.status_code == 200
    assert unenroll_resp.json()["removed"] is True
    assert "Python Basics Module" not in [
        c["title"] for c in client.get("/student/courses", headers=student_headers).json()
    ]

    # Unassign teacher -> disappears from teacher portal
    assignment_id = next(
        t["assignment_id"] for t in access_data["teachers"] if t["email"] == TEACHER1["email"]
    )
    unassign_resp = client.delete(
        f"/developer/courses/{course_id}/assign-teacher/{assignment_id}",
        headers=op_headers,
    )
    assert unassign_resp.status_code == 200
    assert unassign_resp.json()["removed"] is True
    assert "Python Basics Module" not in [
        c["title"] for c in client.get("/teacher/courses", headers=teacher_headers).json()
    ]

    # Re-enroll + re-assign -> visible again
    assert (
        client.post(
            f"/developer/courses/{course_id}/enroll-student",
            headers=op_headers,
            json={"student_email": STUDENT1["email"]},
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/developer/courses/{course_id}/assign-teacher",
            headers=op_headers,
            json={"teacher_email": TEACHER1["email"]},
        ).status_code
        == 200
    )
    assert "Python Basics Module" in [
        c["title"] for c in client.get("/student/courses", headers=student_headers).json()
    ]
    assert "Python Basics Module" in [
        c["title"] for c in client.get("/teacher/courses", headers=teacher_headers).json()
    ]

    # Reject -> immediately unpublishes and hides from both portals
    reject_resp = client.post(
        f"/developer/courses/{course_id}/review",
        headers=op_headers,
        json={"decision": "rejected", "notes": "Needs rework"},
    )
    assert reject_resp.status_code == 200
    reject_data = reject_resp.json()
    assert reject_data["decision"] == "rejected"
    assert reject_data["course_status"] == "draft"

    assert "Python Basics Module" not in [
        c["title"] for c in client.get("/student/courses", headers=student_headers).json()
    ]
    assert "Python Basics Module" not in [
        c["title"] for c in client.get("/teacher/courses", headers=teacher_headers).json()
    ]

    preview = client.get(f"/developer/courses/{course_id}/preview", headers=op_headers).json()
    assert preview["status"] == "draft"
    assert preview["published_at"] is None
    assert preview["latest_review_decision"] == "rejected"

    # Empty draft course (0 lessons) cannot be published
    draft_course = next(c for c in courses if c["title"] == "Unpublished Draft Course")
    pub_empty = client.post(
        f"/developer/courses/{draft_course['id']}/publish", headers=op_headers
    )
    assert pub_empty.status_code == 400