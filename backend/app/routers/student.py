from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.auth.security import get_user_role_names, require_roles
from app.config import settings
from app.db.session import get_db
from app.models import (
    Answer,
    Assessment,
    AssessmentAttempt,
    Badge,
    Course,
    Enrollment,
    LearningEvent,
    Lesson,
    LessonProgress,
    LessonScene,
    Module,
    Question,
    StudentBadge,
    User,
    XpLedger,
    utcnow,
)
from app.routers.media import build_signed_media_url
from app.schemas.student import (
    AnswerResult,
    AssessmentDetail,
    AssessmentSubmitRequest,
    AssessmentSubmitResponse,
    CourseDetail,
    CourseSummary,
    HomeCourseProgressItem,
    LessonCompleteResponse,
    LessonDetail,
    LessonSummary,
    ModuleWithLessons,
    PracticeItem,
    PracticeResponse,
    ProfileInstitutionItem,
    QuestionPublic,
    RewardsResponse,
    ScenePublic,
    StudentBadgeItem,
    StudentHomeResponse,
    StudentProfileResponse,
    StudentResultItem,
    XpLedgerItem,
)
from app.services.gamification import (
    award_assessment_submit_xp,
    award_lesson_completion_xp,
    ensure_default_badges,
    get_rank_info,
    get_streak_info,
    get_total_xp,
    get_xp_earned_today,
)

router = APIRouter(prefix="/student", tags=["student"])


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _get_active_enrollment(
    db: Session,
    student_id: uuid.UUID,
    course_id: uuid.UUID,
) -> tuple[Enrollment, Course]:
    stmt = (
        select(Enrollment, Course)
        .join(Course, Enrollment.course_id == Course.id)
        .where(
            Enrollment.student_id == student_id,
            Enrollment.course_id == course_id,
            Enrollment.status == "active",
            Course.status == "published",
        )
    )
    row = db.execute(stmt).first()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Course not found or not accessible",
        )
    return row[0], row[1]


def _get_completed_lesson_ids(
    db: Session,
    student_id: uuid.UUID,
    lesson_ids: list[uuid.UUID],
) -> set[uuid.UUID]:
    if not lesson_ids:
        return set()
    stmt = select(LessonProgress.lesson_id).where(
        LessonProgress.student_id == student_id,
        LessonProgress.lesson_id.in_(lesson_ids),
        LessonProgress.status == "completed",
    )
    return set(db.scalars(stmt).all())


def _compute_course_progress(
    db: Session,
    student_id: uuid.UUID,
    course_id: uuid.UUID,
) -> tuple[int, int, float]:
    total_lessons = db.scalar(
        select(func.count(Lesson.id)).where(Lesson.course_id == course_id)
    ) or 0
    completed_lessons = db.scalar(
        select(func.count(LessonProgress.id))
        .join(Lesson, LessonProgress.lesson_id == Lesson.id)
        .where(
            LessonProgress.student_id == student_id,
            LessonProgress.course_id == course_id,
            LessonProgress.status == "completed",
            Lesson.course_id == course_id,
        )
    ) or 0
    progress = (
        round((completed_lessons / total_lessons) * 100.0, 2)
        if total_lessons > 0
        else 0.0
    )
    return completed_lessons, total_lessons, progress


def _next_lesson_for_course(
    db: Session,
    student_id: uuid.UUID,
    course_id: uuid.UUID,
) -> tuple[uuid.UUID | None, str | None]:
    lessons = list(
        db.scalars(
            select(Lesson)
            .join(Module, Lesson.module_id == Module.id)
            .where(Lesson.course_id == course_id)
            .order_by(Module.sequence_index.asc(), Lesson.sequence_index.asc())
        ).all()
    )
    if not lessons:
        return None, None
    completed_ids = _get_completed_lesson_ids(
        db, student_id, [lesson.id for lesson in lessons]
    )
    for lesson in lessons:
        if lesson.id not in completed_ids:
            return lesson.id, lesson.title
    return None, None


def _build_scene_public(scene: LessonScene) -> ScenePublic:
    return ScenePublic(
        id=scene.id,
        scene_id=scene.scene_id,
        sequence_index=scene.sequence_index,
        narration_text=scene.narration_text,
        target_duration_ms=scene.target_duration_ms,
        duration_ms=scene.duration_ms,
        audio_url=build_signed_media_url(scene.voice_asset_key),
        video_url=build_signed_media_url(scene.visual_asset_key),
        subtitle_url=build_signed_media_url(scene.subtitle_asset_key),
        word_timings_url=build_signed_media_url(scene.word_timings_key),
        source_refs=scene.source_refs_json,
        director_metadata=scene.director_metadata_json,
    )


# ---------------------------------------------------------------------------
# Stage 1 endpoints (kept compatible)
# ---------------------------------------------------------------------------


@router.get("/courses", response_model=list[CourseSummary])
def list_student_courses(
    current_user: User = Depends(require_roles("student")),
    db: Session = Depends(get_db),
) -> list[CourseSummary]:
    stmt = (
        select(Course)
        .join(Enrollment, Enrollment.course_id == Course.id)
        .where(
            Enrollment.student_id == current_user.id,
            Enrollment.status == "active",
            Course.status == "published",
        )
        .order_by(Course.title.asc())
    )
    courses = list(db.scalars(stmt).all())

    result: list[CourseSummary] = []
    for course in courses:
        completed_lessons, total_lessons, progress = _compute_course_progress(
            db, current_user.id, course.id
        )
        result.append(
            CourseSummary(
                id=course.id,
                institution_id=course.institution_id,
                title=course.title,
                description=course.description,
                status=course.status,
                published_at=course.published_at,
                total_lessons=total_lessons,
                completed_lessons=completed_lessons,
                progress_percent=progress,
            )
        )
    return result


@router.get("/courses/{course_id}", response_model=CourseDetail)
def get_student_course(
    course_id: uuid.UUID,
    current_user: User = Depends(require_roles("student")),
    db: Session = Depends(get_db),
) -> CourseDetail:
    _, course = _get_active_enrollment(db, current_user.id, course_id)

    modules_stmt = (
        select(Module)
        .options(selectinload(Module.lessons))
        .where(Module.course_id == course.id)
        .order_by(Module.sequence_index.asc())
    )
    modules = list(db.scalars(modules_stmt).all())
    all_lesson_ids = [lesson.id for m in modules for lesson in m.lessons]
    completed_ids = _get_completed_lesson_ids(db, current_user.id, all_lesson_ids)

    total_lessons = len(all_lesson_ids)
    completed_count = len(completed_ids & set(all_lesson_ids))
    progress = (
        round((completed_count / total_lessons) * 100.0, 2)
        if total_lessons > 0
        else 0.0
    )

    module_payloads: list[ModuleWithLessons] = []
    for mod in modules:
        lessons_payload = [
            LessonSummary(
                id=lesson.id,
                course_id=lesson.course_id,
                module_id=lesson.module_id,
                title=lesson.title,
                summary=lesson.summary,
                sequence_index=lesson.sequence_index,
                target_duration_ms=lesson.target_duration_ms,
                audio_asset_key=lesson.audio_asset_key,
                video_asset_key=lesson.video_asset_key,
                subtitle_asset_key=lesson.subtitle_asset_key,
                is_completed=lesson.id in completed_ids,
            )
            for lesson in mod.lessons
        ]
        module_payloads.append(
            ModuleWithLessons(
                id=mod.id,
                course_id=mod.course_id,
                title=mod.title,
                sequence_index=mod.sequence_index,
                lessons=lessons_payload,
            )
        )

    return CourseDetail(
        id=course.id,
        institution_id=course.institution_id,
        title=course.title,
        description=course.description,
        status=course.status,
        published_at=course.published_at,
        modules=module_payloads,
        progress_percent=progress,
    )


@router.get("/lessons/{lesson_id}", response_model=LessonDetail)
def get_student_lesson(
    lesson_id: uuid.UUID,
    current_user: User = Depends(require_roles("student")),
    db: Session = Depends(get_db),
) -> LessonDetail:
    stmt = (
        select(Lesson)
        .options(selectinload(Lesson.scenes))
        .where(Lesson.id == lesson_id)
    )
    lesson = db.scalars(stmt).first()
    if lesson is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lesson not found")

    _get_active_enrollment(db, current_user.id, lesson.course_id)

    progress = db.scalars(
        select(LessonProgress).where(
            LessonProgress.student_id == current_user.id,
            LessonProgress.lesson_id == lesson.id,
        )
    ).first()

    assessment_ids = list(
        db.scalars(select(Assessment.id).where(Assessment.lesson_id == lesson.id)).all()
    )

    scenes_payload = [_build_scene_public(s) for s in lesson.scenes]

    return LessonDetail(
        id=lesson.id,
        course_id=lesson.course_id,
        module_id=lesson.module_id,
        title=lesson.title,
        summary=lesson.summary,
        sequence_index=lesson.sequence_index,
        target_duration_ms=lesson.target_duration_ms,
        audio_asset_key=lesson.audio_asset_key,
        video_asset_key=lesson.video_asset_key,
        subtitle_asset_key=lesson.subtitle_asset_key,
        learning_objective=lesson.learning_objective,
        worked_example=lesson.worked_example,
        recap_text=lesson.recap_text,
        xp_reward=lesson.xp_reward,
        audio_url=build_signed_media_url(lesson.audio_asset_key),
        video_url=build_signed_media_url(lesson.video_asset_key),
        subtitle_url=build_signed_media_url(lesson.subtitle_asset_key),
        scenes=scenes_payload,
        is_completed=bool(progress and progress.status == "completed"),
        progress_percent=progress.progress_percent if progress else 0.0,
        completed_at=progress.completed_at if progress else None,
        assessments=assessment_ids,
    )


@router.post("/lessons/{lesson_id}/complete", response_model=LessonCompleteResponse)
def complete_student_lesson(
    lesson_id: uuid.UUID,
    current_user: User = Depends(require_roles("student")),
    db: Session = Depends(get_db),
) -> LessonCompleteResponse:
    lesson = db.get(Lesson, lesson_id)
    if lesson is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lesson not found")

    enrollment, course = _get_active_enrollment(db, current_user.id, lesson.course_id)

    progress = db.scalars(
        select(LessonProgress).where(
            LessonProgress.student_id == current_user.id,
            LessonProgress.lesson_id == lesson.id,
        )
    ).first()

    now = utcnow()
    newly_completed = False

    if progress is None:
        progress = LessonProgress(
            student_id=current_user.id,
            course_id=lesson.course_id,
            lesson_id=lesson.id,
            status="completed",
            progress_percent=100.0,
            completed_at=now,
            updated_at=now,
        )
        db.add(progress)
        newly_completed = True
    elif progress.status != "completed":
        progress.status = "completed"
        progress.progress_percent = 100.0
        progress.completed_at = now
        progress.updated_at = now
        newly_completed = True

    xp_awarded = 0
    if newly_completed:
        db.add(
            LearningEvent(
                student_id=current_user.id,
                institution_id=enrollment.institution_id,
                course_id=course.id,
                lesson_id=lesson.id,
                event_type="lesson_completed",
                payload_json={"lesson_id": str(lesson.id), "course_id": str(course.id)},
            )
        )
        xp_awarded, total_xp = award_lesson_completion_xp(
            db,
            student=current_user,
            institution_id=enrollment.institution_id,
            course_id=course.id,
            lesson_id=lesson.id,
            lesson_xp_reward=lesson.xp_reward,
        )
    else:
        total_xp = get_total_xp(db, current_user.id)

    db.commit()
    db.refresh(progress)

    return LessonCompleteResponse(
        lesson_id=lesson.id,
        course_id=lesson.course_id,
        status=progress.status,
        progress_percent=progress.progress_percent,
        completed_at=progress.completed_at,
        xp_awarded=xp_awarded,
        total_xp=total_xp,
    )


@router.get("/assessments/{assessment_id}", response_model=AssessmentDetail)
def get_student_assessment(
    assessment_id: uuid.UUID,
    current_user: User = Depends(require_roles("student")),
    db: Session = Depends(get_db),
) -> AssessmentDetail:
    stmt = (
        select(Assessment)
        .options(selectinload(Assessment.questions))
        .where(Assessment.id == assessment_id)
    )
    assessment = db.scalars(stmt).first()
    if assessment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assessment not found")

    _get_active_enrollment(db, current_user.id, assessment.course_id)

    public_questions = [
        QuestionPublic(
            id=q.id,
            sequence_index=q.sequence_index,
            prompt=q.prompt,
            question_type=q.question_type,
            options_json=q.options_json,
            points=q.points,
            hint=q.hint,
        )
        for q in assessment.questions
    ]

    return AssessmentDetail(
        id=assessment.id,
        course_id=assessment.course_id,
        lesson_id=assessment.lesson_id,
        title=assessment.title,
        max_score=assessment.max_score,
        questions=public_questions,
    )


@router.post("/assessments/{assessment_id}/submit", response_model=AssessmentSubmitResponse)
def submit_student_assessment(
    assessment_id: uuid.UUID,
    payload: AssessmentSubmitRequest,
    current_user: User = Depends(require_roles("student")),
    db: Session = Depends(get_db),
) -> AssessmentSubmitResponse:
    stmt = (
        select(Assessment)
        .options(selectinload(Assessment.questions))
        .where(Assessment.id == assessment_id)
    )
    assessment = db.scalars(stmt).first()
    if assessment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assessment not found")

    enrollment, course = _get_active_enrollment(db, current_user.id, assessment.course_id)

    questions_by_id: dict[uuid.UUID, Question] = {q.id: q for q in assessment.questions}
    submitted_map: dict[uuid.UUID, str] = {}
    for ans in payload.answers:
        if ans.question_id not in questions_by_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Question {ans.question_id} does not belong to this assessment",
            )
        submitted_map[ans.question_id] = ans.response_text

    total_possible_points = sum(q.points for q in assessment.questions)
    earned_points = 0.0
    answer_results: list[AnswerResult] = []
    answer_models: list[Answer] = []

    now = utcnow()

    for q_id, response_text in submitted_map.items():
        q = questions_by_id[q_id]
        is_correct = response_text.strip().casefold() == q.correct_answer.strip().casefold()
        points_earned = q.points if is_correct else 0.0
        earned_points += points_earned

        answer_results.append(
            AnswerResult(
                question_id=q.id,
                response_text=response_text,
                is_correct=is_correct,
                points_earned=points_earned,
                correct_answer=q.correct_answer,
                explanation=q.explanation,
            )
        )
        answer_models.append(
            Answer(
                question_id=q.id,
                student_id=current_user.id,
                response_text=response_text,
                is_correct=is_correct,
                points_earned=points_earned,
                created_at=now,
            )
        )

    if total_possible_points > 0:
        final_score = round((earned_points / total_possible_points) * assessment.max_score, 2)
    else:
        final_score = 0.0

    attempt = AssessmentAttempt(
        assessment_id=assessment.id,
        student_id=current_user.id,
        score=final_score,
        max_score=assessment.max_score,
        status="submitted",
        submitted_at=now,
        created_at=now,
    )
    db.add(attempt)
    db.flush()

    for ans_model in answer_models:
        ans_model.attempt_id = attempt.id
        db.add(ans_model)

    db.add(
        LearningEvent(
            student_id=current_user.id,
            institution_id=enrollment.institution_id,
            course_id=course.id,
            lesson_id=assessment.lesson_id,
            assessment_id=assessment.id,
            event_type="assessment_submitted",
            payload_json={
                "attempt_id": str(attempt.id),
                "score": final_score,
                "max_score": assessment.max_score,
            },
        )
    )

    score_percent = (
        (final_score / assessment.max_score) * 100.0
        if assessment.max_score and assessment.max_score > 0
        else 0.0
    )
    xp_awarded, total_xp = award_assessment_submit_xp(
        db,
        student=current_user,
        institution_id=enrollment.institution_id,
        course_id=course.id,
        lesson_id=assessment.lesson_id,
        assessment_id=assessment.id,
        attempt_id=attempt.id,
        score_percent=score_percent,
    )

    db.commit()
    db.refresh(attempt)

    return AssessmentSubmitResponse(
        attempt_id=attempt.id,
        assessment_id=assessment.id,
        score=attempt.score,
        max_score=attempt.max_score,
        submitted_at=attempt.submitted_at,
        results=answer_results,
        xp_awarded=xp_awarded,
        total_xp=total_xp,
    )


@router.get("/results", response_model=list[StudentResultItem])
def get_student_results(
    current_user: User = Depends(require_roles("student")),
    db: Session = Depends(get_db),
) -> list[StudentResultItem]:
    stmt = (
        select(AssessmentAttempt, Assessment)
        .join(Assessment, AssessmentAttempt.assessment_id == Assessment.id)
        .where(AssessmentAttempt.student_id == current_user.id)
        .order_by(AssessmentAttempt.submitted_at.desc())
    )
    rows = db.execute(stmt).all()

    items: list[StudentResultItem] = []
    for attempt, assessment in rows:
        items.append(
            StudentResultItem(
                attempt_id=attempt.id,
                assessment_id=assessment.id,
                assessment_title=assessment.title,
                course_id=assessment.course_id,
                lesson_id=assessment.lesson_id,
                score=attempt.score,
                max_score=attempt.max_score,
                submitted_at=attempt.submitted_at,
            )
        )
    return items


# ---------------------------------------------------------------------------
# Stage 2 endpoints: Home / Practice / Rewards / Profile
# ---------------------------------------------------------------------------


@router.get("/home", response_model=StudentHomeResponse)
def get_student_home(
    current_user: User = Depends(require_roles("student")),
    db: Session = Depends(get_db),
) -> StudentHomeResponse:
    courses = list(
        db.scalars(
            select(Course)
            .join(Enrollment, Enrollment.course_id == Course.id)
            .where(
                Enrollment.student_id == current_user.id,
                Enrollment.status == "active",
                Course.status == "published",
            )
            .order_by(Course.title.asc())
        ).all()
    )

    items: list[HomeCourseProgressItem] = []
    continue_course_id: uuid.UUID | None = None
    continue_course_title: str | None = None
    continue_lesson_id: uuid.UUID | None = None
    continue_lesson_title: str | None = None

    for course in courses:
        completed_lessons, total_lessons, progress = _compute_course_progress(
            db, current_user.id, course.id
        )
        next_lesson_id, next_lesson_title = _next_lesson_for_course(
            db, current_user.id, course.id
        )
        items.append(
            HomeCourseProgressItem(
                course_id=course.id,
                course_title=course.title,
                total_lessons=total_lessons,
                completed_lessons=completed_lessons,
                progress_percent=progress,
                next_lesson_id=next_lesson_id,
                next_lesson_title=next_lesson_title,
            )
        )
        if continue_lesson_id is None and next_lesson_id is not None:
            continue_course_id = course.id
            continue_course_title = course.title
            continue_lesson_id = next_lesson_id
            continue_lesson_title = next_lesson_title

    if continue_lesson_id is None and courses:
        first_course = courses[0]
        continue_course_id = first_course.id
        continue_course_title = first_course.title

    total_xp = get_total_xp(db, current_user.id)
    xp_today = get_xp_earned_today(db, current_user.id)
    streak_info = get_streak_info(db, current_user.id)

    return StudentHomeResponse(
        student_name=current_user.full_name,
        daily_xp_goal=settings.DAILY_XP_GOAL,
        xp_earned_today=xp_today,
        total_xp=total_xp,
        current_streak=streak_info["current_streak"],
        continue_course_id=continue_course_id,
        continue_course_title=continue_course_title,
        continue_lesson_id=continue_lesson_id,
        continue_lesson_title=continue_lesson_title,
        courses=items,
    )


@router.get("/practice", response_model=PracticeResponse)
def get_student_practice(
    current_user: User = Depends(require_roles("student")),
    db: Session = Depends(get_db),
) -> PracticeResponse:
    stmt = (
        select(Assessment, Course, Lesson)
        .join(Course, Assessment.course_id == Course.id)
        .join(Enrollment, Enrollment.course_id == Course.id)
        .outerjoin(Lesson, Assessment.lesson_id == Lesson.id)
        .where(
            Enrollment.student_id == current_user.id,
            Enrollment.status == "active",
            Course.status == "published",
        )
        .order_by(Course.title.asc(), Assessment.title.asc())
    )
    rows = db.execute(stmt).all()
    if not rows:
        return PracticeResponse(items=[])

    assessment_ids = [row[0].id for row in rows]
    question_counts_raw = db.execute(
        select(Question.assessment_id, func.count(Question.id))
        .where(Question.assessment_id.in_(assessment_ids))
        .group_by(Question.assessment_id)
    ).all()
    question_counts = {row[0]: int(row[1]) for row in question_counts_raw}

    attempt_rows = db.execute(
        select(
            AssessmentAttempt.assessment_id,
            AssessmentAttempt.score,
            AssessmentAttempt.max_score,
            AssessmentAttempt.submitted_at,
        )
        .where(
            AssessmentAttempt.student_id == current_user.id,
            AssessmentAttempt.assessment_id.in_(assessment_ids),
        )
        .order_by(AssessmentAttempt.submitted_at.asc())
    ).all()

    attempts_by_assessment: dict[uuid.UUID, list[tuple[float, float, datetime]]] = defaultdict(list)
    for aid, score, max_score, submitted_at in attempt_rows:
        attempts_by_assessment[aid].append((score, max_score, submitted_at))

    items: list[PracticeItem] = []
    for assessment, course, lesson in rows:
        attempts = attempts_by_assessment.get(assessment.id, [])
        best_score: float | None = None
        latest_score: float | None = None
        for score, max_score, _submitted in attempts:
            if max_score and max_score > 0:
                pct = round((score / max_score) * 100.0, 2)
                if best_score is None or pct > best_score:
                    best_score = pct
                latest_score = pct
        items.append(
            PracticeItem(
                assessment_id=assessment.id,
                assessment_title=assessment.title,
                course_id=course.id,
                course_title=course.title,
                lesson_id=lesson.id if lesson is not None else assessment.lesson_id,
                lesson_title=lesson.title if lesson is not None else None,
                question_count=question_counts.get(assessment.id, 0),
                max_score=assessment.max_score,
                attempts_count=len(attempts),
                best_score=best_score,
                latest_score=latest_score,
            )
        )
    return PracticeResponse(items=items)


@router.get("/rewards", response_model=RewardsResponse)
def get_student_rewards(
    current_user: User = Depends(require_roles("student")),
    db: Session = Depends(get_db),
) -> RewardsResponse:
    ensure_default_badges(db)
    db.commit()

    total_xp = get_total_xp(db, current_user.id)
    xp_today = get_xp_earned_today(db, current_user.id)
    rank_info = get_rank_info(total_xp)
    streak_info = get_streak_info(db, current_user.id)

    badge_rows = db.execute(
        select(StudentBadge, Badge)
        .join(Badge, StudentBadge.badge_id == Badge.id)
        .where(StudentBadge.student_id == current_user.id)
        .order_by(StudentBadge.awarded_at.desc())
    ).all()
    badges_payload = [
        StudentBadgeItem(
            badge_id=badge.id,
            code=badge.code,
            title=badge.title,
            description=badge.description,
            icon=badge.icon,
            awarded_at=student_badge.awarded_at,
        )
        for student_badge, badge in badge_rows
    ]

    ledger_rows = list(
        db.scalars(
            select(XpLedger)
            .where(XpLedger.student_id == current_user.id)
            .order_by(XpLedger.created_at.desc())
            .limit(20)
        ).all()
    )
    recent_xp = [
        XpLedgerItem(
            id=entry.id,
            rule_code=entry.rule_code,
            points=entry.points,
            course_id=entry.course_id,
            lesson_id=entry.lesson_id,
            assessment_id=entry.assessment_id,
            payload_json=entry.payload_json,
            created_at=entry.created_at,
        )
        for entry in ledger_rows
    ]

    return RewardsResponse(
        total_xp=total_xp,
        daily_xp_goal=settings.DAILY_XP_GOAL,
        xp_earned_today=xp_today,
        rank_title=rank_info["rank_title"],
        rank_level=rank_info["rank_level"],
        next_rank_title=rank_info["next_rank_title"],
        next_rank_xp=rank_info["next_rank_xp"],
        xp_to_next_rank=rank_info["xp_to_next_rank"],
        current_streak=streak_info["current_streak"],
        longest_streak=streak_info["longest_streak"],
        alby_stage=rank_info["alby_stage"],
        badges=badges_payload,
        recent_xp=recent_xp,
    )


@router.get("/profile", response_model=StudentProfileResponse)
def get_student_profile(
    current_user: User = Depends(require_roles("student")),
    db: Session = Depends(get_db),
) -> StudentProfileResponse:
    institutions_payload: list[ProfileInstitutionItem] = []
    for membership in current_user.memberships:
        inst = membership.institution
        if inst is None:
            continue
        institutions_payload.append(
            ProfileInstitutionItem(
                institution_id=inst.id,
                institution_name=inst.name,
                institution_code=inst.code,
                role_label=membership.role_label,
            )
        )

    total_xp = get_total_xp(db, current_user.id)
    lessons_completed = int(
        db.scalar(
            select(func.count(LessonProgress.id)).where(
                LessonProgress.student_id == current_user.id,
                LessonProgress.status == "completed",
            )
        )
        or 0
    )
    assessments_taken = int(
        db.scalar(
            select(func.count(AssessmentAttempt.id)).where(
                AssessmentAttempt.student_id == current_user.id
            )
        )
        or 0
    )

    recent_stmt = (
        select(AssessmentAttempt, Assessment)
        .join(Assessment, AssessmentAttempt.assessment_id == Assessment.id)
        .where(AssessmentAttempt.student_id == current_user.id)
        .order_by(AssessmentAttempt.submitted_at.desc())
        .limit(10)
    )
    recent_rows = db.execute(recent_stmt).all()
    recent_results = [
        StudentResultItem(
            attempt_id=attempt.id,
            assessment_id=assessment.id,
            assessment_title=assessment.title,
            course_id=assessment.course_id,
            lesson_id=assessment.lesson_id,
            score=attempt.score,
            max_score=attempt.max_score,
            submitted_at=attempt.submitted_at,
        )
        for attempt, assessment in recent_rows
    ]

    return StudentProfileResponse(
        id=current_user.id,
        email=current_user.email,
        full_name=current_user.full_name,
        institution_identifier=current_user.institution_identifier,
        member_since=current_user.created_at,
        roles=get_user_role_names(current_user),
        institutions=institutions_payload,
        total_xp=total_xp,
        lessons_completed=lessons_completed,
        assessments_taken=assessments_taken,
        recent_results=recent_results,
    )
