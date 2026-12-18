from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)

STUDENT1 = {"email": "student1@arcova.edu", "password": "ArcovaPass123!"}
TEACHER1 = {"email": "teacher1@arcova.edu", "password": "ArcovaPass123!"}
TEACHER2 = {"email": "teacher2@arcova.edu", "password": "ArcovaPass123!"}


def login(creds: dict) -> str:
    r = client.post("/auth/login", json=creds)
    assert r.status_code == 200, f"Login failed for {creds['email']}: {r.text}"
    data = r.json()
    assert data["token_type"] == "bearer"
    assert data["access_token"]
    return data["access_token"]


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_vertical_slice_end_to_end():
    # 1. Student login & /auth/me
    student_token = login(STUDENT1)
    me = client.get("/auth/me", headers=auth_headers(student_token))
    assert me.status_code == 200
    me_data = me.json()
    assert "student" in me_data["roles"]

    # 2. Student sees only published enrolled courses (draft hidden)
    courses_resp = client.get("/student/courses", headers=auth_headers(student_token))
    assert courses_resp.status_code == 200
    courses = courses_resp.json()
    titles = [c["title"] for c in courses]
    assert "Intro to Data Science" in titles
    assert "Unpublished Draft Course" not in titles

    course_id = courses[0]["id"]

    # 3. Student course detail
    detail_resp = client.get(
        f"/student/courses/{course_id}", headers=auth_headers(student_token)
    )
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert len(detail["modules"]) >= 1
    lessons = detail["modules"][0]["lessons"]
    assert len(lessons) >= 2
    lesson_id = lessons[0]["id"]

    # 4. Student lesson detail & completion
    lesson_resp = client.get(
        f"/student/lessons/{lesson_id}", headers=auth_headers(student_token)
    )
    assert lesson_resp.status_code == 200
    lesson_data = lesson_resp.json()
    assert lesson_data["is_completed"] is False
    assessment_id = lesson_data["assessments"][0]

    complete_resp = client.post(
        f"/student/lessons/{lesson_id}/complete",
        headers=auth_headers(student_token),
    )
    assert complete_resp.status_code == 200
    assert complete_resp.json()["status"] == "completed"
    assert complete_resp.json()["progress_percent"] == 100.0

    # 5. Assessment public question view must not leak correct answers
    assess_resp = client.get(
        f"/student/assessments/{assessment_id}", headers=auth_headers(student_token)
    )
    assert assess_resp.status_code == 200
    assess_data = assess_resp.json()
    assert len(assess_data["questions"]) >= 2
    for q in assess_data["questions"]:
        assert "correct_answer" not in q

    q_ids = [q["id"] for q in assess_data["questions"]]

    # 6. Submit assessment with correct answers
    submit_payload = {
        "answers": [
            {"question_id": q_ids[0], "response_text": "problem"},
            {"question_id": q_ids[1], "response_text": "python"},
        ]
    }
    submit_resp = client.post(
        f"/student/assessments/{assessment_id}/submit",
        headers=auth_headers(student_token),
        json=submit_payload,
    )
    assert submit_resp.status_code == 200
    submit_data = submit_resp.json()
    assert submit_data["score"] == submit_data["max_score"]
    assert all(ans["is_correct"] for ans in submit_data["results"])

    # 7. Student results history
    results_resp = client.get("/student/results", headers=auth_headers(student_token))
    assert results_resp.status_code == 200
    results = results_resp.json()
    assert len(results) >= 1
    assert results[0]["assessment_id"] == assessment_id

    # 8. Assigned teacher sees updated progress & score
    teacher1_token = login(TEACHER1)

    overview_resp = client.get(
        "/teacher/dashboard/overview", headers=auth_headers(teacher1_token)
    )
    assert overview_resp.status_code == 200
    overview = overview_resp.json()
    assert overview["total_assigned_students"] == 2
    assert overview["assigned_courses"] == 1
    assert overview["active_students"] >= 1
    assert overview["average_assessment_score_percent"] == 100.0

    students_resp = client.get(
        "/teacher/students", headers=auth_headers(teacher1_token)
    )
    assert students_resp.status_code == 200
    students = students_resp.json()
    student1_row = next(s for s in students if s["email"] == STUDENT1["email"])
    assert student1_row["completed_lessons"] == 1
    assert student1_row["average_assessment_score_percent"] == 100.0
    assert student1_row["status"] == "in_progress"

    student1_id = student1_row["student_id"]
    perf_resp = client.get(
        f"/teacher/students/{student1_id}/performance",
        headers=auth_headers(teacher1_token),
    )
    assert perf_resp.status_code == 200
    perf = perf_resp.json()
    assert len(perf["assessment_attempts"]) >= 1
    assert perf["assessment_attempts"][0]["score_percent"] == 100.0

    course_perf_resp = client.get(
        f"/teacher/courses/{course_id}/performance",
        headers=auth_headers(teacher1_token),
    )
    assert course_perf_resp.status_code == 200
    cperf = course_perf_resp.json()
    assert cperf["assigned_students"] == 2
    assert cperf["average_score_percent"] == 100.0

    reports_resp = client.get(
        "/teacher/reports/assessment-results", headers=auth_headers(teacher1_token)
    )
    assert reports_resp.status_code == 200
    assert len(reports_resp.json()) >= 1

    # 9. Unrelated teacher boundary checks (teacher2 has no assigned courses/students)
    teacher2_token = login(TEACHER2)

    t2_overview = client.get(
        "/teacher/dashboard/overview", headers=auth_headers(teacher2_token)
    )
    assert t2_overview.status_code == 200
    assert t2_overview.json()["total_assigned_students"] == 0

    t2_course_perf = client.get(
        f"/teacher/courses/{course_id}/performance",
        headers=auth_headers(teacher2_token),
    )
    assert t2_course_perf.status_code == 404

    t2_student_perf = client.get(
        f"/teacher/students/{student1_id}/performance",
        headers=auth_headers(teacher2_token),
    )
    assert t2_student_perf.status_code == 404

    # 10. Role boundary: student cannot access teacher endpoints
    student_to_teacher = client.get(
        "/teacher/dashboard/overview", headers=auth_headers(student_token)
    )
    assert student_to_teacher.status_code == 403

    # 11. Unauthenticated request rejected
    unauth = client.get("/teacher/dashboard/overview")
    assert unauth.status_code == 401