from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.auth.security import require_roles
from app.db.session import get_db
from app.models import (
    Answer,
    Assessment,
    AssessmentAttempt,
    Course,
    Enrollment,
    LearningEvent,
    Lesson,
    LessonProgress,
    Module,
    Question,
    User,
    utcnow,
)
from app.schemas.student import (
    AnswerResult,
    AssessmentDetail,
    AssessmentSubmitRequest,
    AssessmentSubmitResponse,
    CourseDetail,
    CourseSummary,
    LessonCompleteResponse,
    LessonDetail,
    LessonSummary,
    ModuleWithLessons,
    QuestionPublic,
    StudentResultItem,
)

router = APIRouter(prefix="/student", tags=["student"])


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
    progress = round((completed_lessons / total_lessons) * 100.0, 2) if total_lessons > 0 else 0.0
    return completed_lessons, total_lessons, progress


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
    progress = round((completed_count / total_lessons) * 100.0, 2) if total_lessons > 0 else 0.0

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
    lesson = db.get(Lesson, lesson_id)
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

    db.commit()
    db.refresh(progress)

    return LessonCompleteResponse(
        lesson_id=lesson.id,
        course_id=lesson.course_id,
        status=progress.status,
        progress_percent=progress.progress_percent,
        completed_at=progress.completed_at,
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

    db.commit()
    db.refresh(attempt)

    return AssessmentSubmitResponse(
        attempt_id=attempt.id,
        assessment_id=assessment.id,
        score=attempt.score,
        max_score=attempt.max_score,
        submitted_at=attempt.submitted_at,
        results=answer_results,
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