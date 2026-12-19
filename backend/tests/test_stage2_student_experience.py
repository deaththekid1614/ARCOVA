from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import app
from scripts.seed_stage2 import run_seed_stage2

client = TestClient(app)

STUDENT1 = {"email": "student1@arcova.edu", "password": "ArcovaPass123!"}
TEACHER1 = {"email": "teacher1@arcova.edu", "password": "ArcovaPass123!"}


@pytest.fixture(scope="module", autouse=True)
def _seed_stage2_clean_state():
    run_seed_stage2()


def login(creds: dict) -> str:
    r = client.post("/auth/login", json=creds)
    assert r.status_code == 200, f"Login failed for {creds['email']}: {r.text}"
    return r.json()["access_token"]


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _relative_media_path(full_url: str) -> str:
    base = "http://127.0.0.1:8000"
    assert full_url.startswith(base), f"Unexpected media URL base: {full_url}"
    return full_url[len(base):]


def test_stage2_student_experience_end_to_end():
    student_token = login(STUDENT1)
    headers = auth_headers(student_token)

    # 1. Home before any activity
    home_resp = client.get("/student/home", headers=headers)
    assert home_resp.status_code == 200
    home = home_resp.json()
    assert home["student_name"]
    assert home["daily_xp_goal"] == 50
    assert home["total_xp"] == 0
    assert home["xp_earned_today"] == 0
    assert len(home["courses"]) >= 1
    first_course = home["courses"][0]
    assert first_course["course_title"] == "Intro to Data Science"
    assert first_course["next_lesson_id"] is not None
    assert home["continue_lesson_id"] == first_course["next_lesson_id"]

    course_id = first_course["course_id"]
    lesson1_id = first_course["next_lesson_id"]

    # 2. Enriched lesson detail: scenes, objectives, signed media URLs
    lesson_resp = client.get(f"/student/lessons/{lesson1_id}", headers=headers)
    assert lesson_resp.status_code == 200
    lesson = lesson_resp.json()

    assert lesson["learning_objective"]
    assert lesson["worked_example"]
    assert lesson["recap_text"]
    assert lesson["xp_reward"] == 10
    assert lesson["is_completed"] is False
    assert len(lesson["scenes"]) == 2

    scene0 = lesson["scenes"][0]
    assert scene0["scene_id"] == "scene_001"
    assert scene0["sequence_index"] == 1
    assert scene0["narration_text"]
    assert scene0["audio_url"] and "token=" in scene0["audio_url"]
    assert scene0["subtitle_url"] and "token=" in scene0["subtitle_url"]
    assert scene0["word_timings_url"] and "token=" in scene0["word_timings_url"]

    # 3. Signed media access works; missing/bad/mismatched token rejected
    audio_rel = _relative_media_path(scene0["audio_url"])
    audio_resp = client.get(audio_rel)
    assert audio_resp.status_code == 200
    assert len(audio_resp.content) > 100

    subtitle_rel = _relative_media_path(scene0["subtitle_url"])
    subtitle_resp = client.get(subtitle_rel)
    assert subtitle_resp.status_code == 200
    assert b"WEBVTT" in subtitle_resp.content

    bare_audio_path = audio_rel.split("?")[0]
    assert client.get(bare_audio_path).status_code == 401
    assert client.get(f"{bare_audio_path}?token=bad.token").status_code == 401

    scene1 = lesson["scenes"][1]
    scene1_audio_rel = _relative_media_path(scene1["audio_url"])
    scene1_token = scene1_audio_rel.split("token=")[1]
    # Token issued for scene_002 used against scene_001 path -> 403
    assert (
        client.get(f"{bare_audio_path}?token={scene1_token}").status_code == 403
    )

    # 4. Practice before attempts
    practice_resp = client.get("/student/practice", headers=headers)
    assert practice_resp.status_code == 200
    practice = practice_resp.json()
    assert len(practice["items"]) >= 1
    practice_item = practice["items"][0]
    assert practice_item["assessment_title"] == "Foundations Check"
    assert practice_item["question_count"] == 2
    assert practice_item["attempts_count"] == 0
    assert practice_item["best_score"] is None
    assert practice_item["latest_score"] is None
    assessment_id = practice_item["assessment_id"]

    # 5. Complete lesson -> XP awarded once, idempotent on repeat
    complete_resp = client.post(f"/student/lessons/{lesson1_id}/complete", headers=headers)
    assert complete_resp.status_code == 200
    complete_data = complete_resp.json()
    assert complete_data["status"] == "completed"
    assert complete_data["xp_awarded"] == 10
    assert complete_data["total_xp"] == 10

    repeat_complete = client.post(
        f"/student/lessons/{lesson1_id}/complete", headers=headers
    )
    assert repeat_complete.status_code == 200
    repeat_data = repeat_complete.json()
    assert repeat_data["xp_awarded"] == 0
    assert repeat_data["total_xp"] == 10

    # 6. Assessment question hints visible; answer key still hidden
    assess_resp = client.get(f"/student/assessments/{assessment_id}", headers=headers)
    assert assess_resp.status_code == 200
    assess_data = assess_resp.json()
    assert len(assess_data["questions"]) == 2
    assert all("correct_answer" not in q for q in assess_data["questions"])
    assert any(q.get("hint") for q in assess_data["questions"])

    q_ids = [q["id"] for q in assess_data["questions"]]

    # 7. Submit assessment -> score + XP once (15 base + 10 bonus = 25)
    payload = {
        "answers": [
            {"question_id": q_ids[0], "response_text": "problem"},
            {"question_id": q_ids[1], "response_text": "python"},
        ]
    }
    submit_resp = client.post(
        f"/student/assessments/{assessment_id}/submit",
        headers=headers,
        json=payload,
    )
    assert submit_resp.status_code == 200
    submit_data = submit_resp.json()
    assert submit_data["score"] == submit_data["max_score"]
    assert submit_data["xp_awarded"] == 25
    assert submit_data["total_xp"] == 35
    assert any(r.get("explanation") for r in submit_data["results"])

    # Repeat submit: score still computed, XP not duplicated
    repeat_submit = client.post(
        f"/student/assessments/{assessment_id}/submit",
        headers=headers,
        json=payload,
    )
    assert repeat_submit.status_code == 200
    repeat_submit_data = repeat_submit.json()
    assert repeat_submit_data["xp_awarded"] == 0
    assert repeat_submit_data["total_xp"] == 35

    # 8. Practice reflects attempts
    practice_after = client.get("/student/practice", headers=headers).json()
    item_after = next(
        i for i in practice_after["items"] if i["assessment_id"] == assessment_id
    )
    assert item_after["attempts_count"] == 2
    assert item_after["best_score"] == 100.0
    assert item_after["latest_score"] == 100.0

    # 9. Rewards: XP, rank, ALBY stage, badges, streak, recent ledger
    rewards_resp = client.get("/student/rewards", headers=headers)
    assert rewards_resp.status_code == 200
    rewards = rewards_resp.json()
    assert rewards["total_xp"] == 35
    assert rewards["xp_earned_today"] == 35
    assert rewards["rank_title"] == "Novice Explorer"
    assert rewards["rank_level"] == 1
    assert rewards["alby_stage"] == "ALBY Awakening"
    assert rewards["next_rank_title"] == "Curious Learner"
    assert rewards["xp_to_next_rank"] == 65
    assert rewards["current_streak"] >= 1
    badge_codes = {b["code"] for b in rewards["badges"]}
    assert {"first_lesson", "first_assessment", "assessment_ace"}.issubset(badge_codes)
    assert len(rewards["recent_xp"]) >= 2
    assert {e["rule_code"] for e in rewards["recent_xp"]} >= {
        "lesson_completed",
        "assessment_submitted",
    }

    # 10. Profile
    profile_resp = client.get("/student/profile", headers=headers)
    assert profile_resp.status_code == 200
    profile = profile_resp.json()
    assert profile["email"] == STUDENT1["email"]
    assert profile["total_xp"] == 35
    assert profile["lessons_completed"] >= 1
    assert profile["assessments_taken"] >= 1
    assert len(profile["recent_results"]) >= 1
    assert len(profile["institutions"]) >= 1
    assert "student" in profile["roles"]

    # 11. Home reflects progress + XP now
    home_after = client.get("/student/home", headers=headers).json()
    assert home_after["total_xp"] == 35
    assert home_after["xp_earned_today"] == 35
    assert home_after["current_streak"] >= 1
    course_after = next(
        c for c in home_after["courses"] if c["course_id"] == course_id
    )
    assert course_after["completed_lessons"] == 1
    assert course_after["next_lesson_id"] is not None  # lesson 2 remains
    assert course_after["next_lesson_id"] != lesson1_id

    # 12. Boundaries: teacher cannot hit student endpoints; unauth rejected
    teacher_token = login(TEACHER1)
    assert (
        client.get("/student/home", headers=auth_headers(teacher_token)).status_code
        == 403
    )
    assert client.get("/student/home").status_code == 401
    assert client.get("/student/rewards").status_code == 401