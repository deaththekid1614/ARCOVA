from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import (
    Assessment,
    AssessmentAttempt,
    Badge,
    LessonProgress,
    Streak,
    StudentBadge,
    User,
    XpLedger,
)

# Rank thresholds (total XP) — transparent and easy to tune later.
RANKS: list[tuple[int, str, int, str]] = [
    # (min_total_xp, rank_title, rank_level, alby_stage)
    (0, "Novice Explorer", 1, "ALBY Awakening"),
    (100, "Curious Learner", 2, "ALBY Curious"),
    (250, "Data Apprentice", 3, "ALBY Guiding"),
    (500, "Problem Solver", 4, "ALBY Wise"),
    (1000, "Data Scientist", 5, "ALBY Master"),
]

DEFAULT_BADGES: list[dict[str, str | None]] = [
    {
        "code": "first_lesson",
        "title": "First Steps",
        "description": "Completed your first lesson.",
        "icon": "🌱",
    },
    {
        "code": "first_assessment",
        "title": "Quiz Starter",
        "description": "Submitted your first assessment.",
        "icon": "📝",
    },
    {
        "code": "assessment_ace",
        "title": "Assessment Ace",
        "description": "Scored 100% on an assessment.",
        "icon": "🎯",
    },
    {
        "code": "xp_100",
        "title": "Century Scholar",
        "description": "Earned 100 total XP.",
        "icon": "⭐",
    },
    {
        "code": "streak_3",
        "title": "Consistent Learner",
        "description": "Learned for 3 days in a row.",
        "icon": "🔥",
    },
]


def utc_today() -> date:
    return datetime.now(timezone.utc).date()


def get_rank_info(total_xp: int) -> dict[str, Any]:
    current_idx = 0
    for idx, (min_xp, _title, _level, _stage) in enumerate(RANKS):
        if total_xp >= min_xp:
            current_idx = idx
        else:
            break

    min_xp, title, level, alby_stage = RANKS[current_idx]
    next_title: str | None = None
    next_xp: int | None = None
    xp_to_next: int | None = None
    if current_idx + 1 < len(RANKS):
        next_title = RANKS[current_idx + 1][1]
        next_xp = RANKS[current_idx + 1][0]
        xp_to_next = max(0, next_xp - total_xp)

    return {
        "rank_title": title,
        "rank_level": level,
        "next_rank_title": next_title,
        "next_rank_xp": next_xp,
        "xp_to_next_rank": xp_to_next,
        "alby_stage": alby_stage,
    }


def get_total_xp(db: Session, student_id: uuid.UUID) -> int:
    total = db.scalar(
        select(func.coalesce(func.sum(XpLedger.points), 0)).where(
            XpLedger.student_id == student_id
        )
    )
    return int(total or 0)


def get_xp_earned_today(db: Session, student_id: uuid.UUID) -> int:
    today = utc_today()
    start = datetime(today.year, today.month, today.day, tzinfo=timezone.utc)
    end = start + timedelta(days=1)
    total = db.scalar(
        select(func.coalesce(func.sum(XpLedger.points), 0)).where(
            XpLedger.student_id == student_id,
            XpLedger.created_at >= start,
            XpLedger.created_at < end,
        )
    )
    return int(total or 0)


def award_xp(
    db: Session,
    *,
    student_id: uuid.UUID,
    institution_id: uuid.UUID,
    course_id: uuid.UUID | None = None,
    lesson_id: uuid.UUID | None = None,
    assessment_id: uuid.UUID | None = None,
    rule_code: str,
    points: int,
    idempotency_key: str,
    payload: dict[str, Any] | None = None,
) -> tuple[int, bool]:
    """Award XP once per idempotency_key. Returns (points_awarded, newly_awarded)."""
    if points <= 0:
        return 0, False

    existing = db.scalars(
        select(XpLedger).where(XpLedger.idempotency_key == idempotency_key)
    ).first()
    if existing is not None:
        return 0, False

    db.add(
        XpLedger(
            student_id=student_id,
            institution_id=institution_id,
            course_id=course_id,
            lesson_id=lesson_id,
            assessment_id=assessment_id,
            rule_code=rule_code,
            points=points,
            idempotency_key=idempotency_key,
            payload_json=payload,
        )
    )
    db.flush()
    return points, True


def get_or_create_streak(db: Session, student_id: uuid.UUID) -> Streak:
    streak = db.scalars(select(Streak).where(Streak.student_id == student_id)).first()
    if streak is None:
        streak = Streak(
            student_id=student_id,
            current_streak=0,
            longest_streak=0,
            last_activity_date=None,
        )
        db.add(streak)
        db.flush()
    return streak


def record_learning_activity_for_streak(db: Session, student_id: uuid.UUID) -> Streak:
    """Call on meaningful learning actions (lesson complete / assessment submit), not app open."""
    streak = get_or_create_streak(db, student_id)
    today = utc_today()
    last = streak.last_activity_date

    if last == today:
        return streak

    if last is not None and (today - last).days == 1:
        streak.current_streak += 1
    else:
        # Recovery-friendly: missed days don't keep a punitive zero, starting again counts.
        streak.current_streak = 1

    streak.last_activity_date = today
    if streak.current_streak > streak.longest_streak:
        streak.longest_streak = streak.current_streak
    streak.updated_at = datetime.now(timezone.utc)
    db.flush()
    return streak


def get_streak_info(db: Session, student_id: uuid.UUID) -> dict[str, int]:
    streak = db.scalars(select(Streak).where(Streak.student_id == student_id)).first()
    if streak is None:
        return {"current_streak": 0, "longest_streak": 0}
    return {
        "current_streak": streak.current_streak,
        "longest_streak": streak.longest_streak,
    }


def ensure_default_badges(db: Session) -> dict[str, Badge]:
    existing = {b.code: b for b in db.scalars(select(Badge)).all()}
    for item in DEFAULT_BADGES:
        code = item["code"]
        if code and code not in existing:
            badge = Badge(
                code=code,
                title=item["title"] or code,
                description=item["description"],
                icon=item["icon"],
            )
            db.add(badge)
            db.flush()
            existing[code] = badge
    return existing


def _award_badge_once(db: Session, student_id: uuid.UUID, badge: Badge) -> bool:
    exists = db.scalars(
        select(StudentBadge).where(
            StudentBadge.student_id == student_id,
            StudentBadge.badge_id == badge.id,
        )
    ).first()
    if exists is not None:
        return False
    db.add(StudentBadge(student_id=student_id, badge_id=badge.id))
    db.flush()
    return True


def evaluate_and_award_badges(
    db: Session,
    *,
    student_id: uuid.UUID,
) -> list[str]:
    """Award any newly-earned badges and return their codes."""
    badges = ensure_default_badges(db)
    newly_awarded: list[str] = []

    lessons_completed = int(
        db.scalar(
            select(func.count(LessonProgress.id)).where(
                LessonProgress.student_id == student_id,
                LessonProgress.status == "completed",
            )
        )
        or 0
    )
    assessments_taken = int(
        db.scalar(
            select(func.count(AssessmentAttempt.id)).where(
                AssessmentAttempt.student_id == student_id
            )
        )
        or 0
    )

    best_score_percent = 0.0
    attempt_rows = db.execute(
        select(AssessmentAttempt.score, AssessmentAttempt.max_score).where(
            AssessmentAttempt.student_id == student_id
        )
    ).all()
    for score, max_score in attempt_rows:
        if max_score and max_score > 0:
            pct = (score / max_score) * 100.0
            if pct > best_score_percent:
                best_score_percent = pct

    total_xp = get_total_xp(db, student_id)
    streak_info = get_streak_info(db, student_id)

    checks: list[tuple[str, bool]] = [
        ("first_lesson", lessons_completed >= 1),
        ("first_assessment", assessments_taken >= 1),
        ("assessment_ace", best_score_percent >= 99.99),
        ("xp_100", total_xp >= 100),
        ("streak_3", streak_info["current_streak"] >= 3),
    ]

    for code, eligible in checks:
        if not eligible:
            continue
        badge = badges.get(code)
        if badge is None:
            continue
        if _award_badge_once(db, student_id, badge):
            newly_awarded.append(code)

    return newly_awarded


def award_lesson_completion_xp(
    db: Session,
    *,
    student: User,
    institution_id: uuid.UUID,
    course_id: uuid.UUID,
    lesson_id: uuid.UUID,
    lesson_xp_reward: int | None,
) -> tuple[int, int]:
    points = lesson_xp_reward if lesson_xp_reward and lesson_xp_reward > 0 else settings.XP_LESSON_COMPLETE
    idempotency_key = f"lesson_complete:{student.id}:{lesson_id}"
    awarded, _newly = award_xp(
        db,
        student_id=student.id,
        institution_id=institution_id,
        course_id=course_id,
        lesson_id=lesson_id,
        rule_code="lesson_completed",
        points=points,
        idempotency_key=idempotency_key,
        payload={"lesson_id": str(lesson_id)},
    )
    record_learning_activity_for_streak(db, student.id)
    if awarded > 0:
        evaluate_and_award_badges(db, student_id=student.id)
    return awarded, get_total_xp(db, student.id)


def award_assessment_submit_xp(
    db: Session,
    *,
    student: User,
    institution_id: uuid.UUID,
    course_id: uuid.UUID,
    lesson_id: uuid.UUID | None,
    assessment_id: uuid.UUID,
    attempt_id: uuid.UUID,
    score_percent: float,
) -> tuple[int, int]:
    base = settings.XP_ASSESSMENT_BASE
    bonus = 10 if score_percent >= 80.0 else 0
    points = base + bonus
    idempotency_key = f"assessment_submit:{student.id}:{assessment_id}"
    awarded, _newly = award_xp(
        db,
        student_id=student.id,
        institution_id=institution_id,
        course_id=course_id,
        lesson_id=lesson_id,
        assessment_id=assessment_id,
        rule_code="assessment_submitted",
        points=points,
        idempotency_key=idempotency_key,
        payload={
            "attempt_id": str(attempt_id),
            "score_percent": round(score_percent, 2),
        },
    )
    record_learning_activity_for_streak(db, student.id)
    if awarded > 0:
        evaluate_and_award_badges(db, student_id=student.id)
    return awarded, get_total_xp(db, student.id)