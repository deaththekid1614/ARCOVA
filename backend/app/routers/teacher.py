from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth.security import require_roles
from app.db.session import get_db
from app.models import (
    Assessment,
    AssessmentAttempt,
    Course,
    Enrollment,
    LearningEvent,
    Lesson,
    LessonProgress,
    TeacherAssignment,
    User,
    utcnow,
)
from app.schemas.teacher import (
    LessonPerformanceItem,
    StudentAssessmentAttemptItem,
    StudentCourseProgressItem,
    TeacherAssessmentResultItem,
    TeacherCoursePerformanceResponse,
    TeacherCourseSummary,
    TeacherOverviewResponse,
    TeacherStudentPerformanceResponse,
    TeacherStudentSummary,
)

router = APIRouter(prefix="/teacher", tags=["teacher"])


def _as_aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _score_percent(score: float, max_score: float) -> float:
    if max_score <= 0:
        return 0.0
    return round((score / max_score) * 100.0, 2)


def _get_teacher_assignments(
    db: Session,
    teacher_id: uuid.UUID,
) -> list[TeacherAssignment]:
    stmt = select(TeacherAssignment).where(TeacherAssignment.teacher_id == teacher_id)
    return list(db.scalars(stmt).all())


def _get_assigned_course_ids(
    db: Session,
    teacher_id: uuid.UUID,
) -> set[uuid.UUID]:
    stmt = select(TeacherAssignment.course_id).where(
        TeacherAssignment.teacher_id == teacher_id
    )
    return set(db.scalars(stmt).all())


def _get_assigned_students_for_teacher(
    db: Session,
    teacher_id: uuid.UUID,
) -> list[tuple[Enrollment, User, Course]]:
    stmt = (
        select(Enrollment, User, Course)
        .join(TeacherAssignment, TeacherAssignment.course_id == Enrollment.course_id)
        .join(User, User.id == Enrollment.student_id)
        .join(Course, Course.id == Enrollment.course_id)
        .where(
            TeacherAssignment.teacher_id == teacher_id,
            Enrollment.status == "active",
            User.is_active.is_(True),
        )
    )
    return list(db.execute(stmt).all())


def _filter_events_query(
    stmt: Any,
    date_from: datetime | None,
    date_to: datetime | None,
) -> Any:
    if date_from is not None:
        stmt = stmt.where(LearningEvent.created_at >= date_from)
    if date_to is not None:
        stmt = stmt.where(LearningEvent.created_at <= date_to)
    return stmt


def _filter_attempts_query(
    stmt: Any,
    date_from: datetime | None,
    date_to: datetime | None,
) -> Any:
    if date_from is not None:
        stmt = stmt.where(AssessmentAttempt.submitted_at >= date_from)
    if date_to is not None:
        stmt = stmt.where(AssessmentAttempt.submitted_at <= date_to)
    return stmt


@router.get("/dashboard/overview", response_model=TeacherOverviewResponse)
def teacher_dashboard_overview(
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    current_user: User = Depends(require_roles("teacher")),
    db: Session = Depends(get_db),
) -> TeacherOverviewResponse:
    now = utcnow()
    effective_from = date_from or (now - timedelta(days=30))

    pairs = _get_assigned_students_for_teacher(db, current_user.id)
    assigned_course_ids = {course.id for _, _, course in pairs}

    student_ids = {student.id for _, student, _ in pairs}
    total_assigned_students = len(student_ids)
    assigned_courses = len(assigned_course_ids)

    if not pairs:
        return TeacherOverviewResponse(
            total_assigned_students=0,
            active_students=0,
            assigned_courses=0,
            average_course_completion_percent=0.0,
            average_assessment_score_percent=0.0,
            students_needing_attention=0,
            last_updated=now,
        )

    # Active students: distinct students with a qualifying learning event in period
    active_stmt = select(func.count(func.distinct(LearningEvent.student_id))).where(
        LearningEvent.student_id.in_(student_ids),
        LearningEvent.course_id.in_(assigned_course_ids),
    )
    active_stmt = _filter_events_query(active_stmt, effective_from, date_to)
    active_students = db.scalar(active_stmt) or 0

    # Total lessons per assigned course
    lessons_stmt = select(Lesson.course_id, func.count(Lesson.id)).where(
        Lesson.course_id.in_(assigned_course_ids)
    ).group_by(Lesson.course_id)
    total_lessons_by_course: dict[uuid.UUID, int] = dict(db.execute(lessons_stmt).all())

    # Completed lessons per (student, course)
    completed_stmt = (
        select(
            LessonProgress.student_id,
            LessonProgress.course_id,
            func.count(LessonProgress.id),
        )
        .where(
            LessonProgress.student_id.in_(student_ids),
            LessonProgress.course_id.in_(assigned_course_ids),
            LessonProgress.status == "completed",
        )
        .group_by(LessonProgress.student_id, LessonProgress.course_id)
    )
    completed_by_pair: dict[tuple[uuid.UUID, uuid.UUID], int] = {
        (row[0], row[1]): row[2] for row in db.execute(completed_stmt).all()
    }

    # Course completion percentages per student-course pair
    completion_percentages: list[float] = []
    seen_pairs: set[tuple[uuid.UUID, uuid.UUID]] = set()
    for enrollment, student, course in pairs:
        key = (student.id, course.id)
        if key in seen_pairs:
            continue
        seen_pairs.add(key)
        total_lessons = total_lessons_by_course.get(course.id, 0)
        completed = completed_by_pair.get(key, 0)
        pct = round((completed / total_lessons) * 100.0, 2) if total_lessons > 0 else 0.0
        completion_percentages.append(pct)

    avg_completion = (
        round(sum(completion_percentages) / len(completion_percentages), 2)
        if completion_percentages
        else 0.0
    )

    # Average assessment score percentage across all attempts in assigned courses
    attempts_stmt = (
        select(AssessmentAttempt.score, AssessmentAttempt.max_score)
        .join(Assessment, Assessment.id == AssessmentAttempt.assessment_id)
        .where(
            AssessmentAttempt.student_id.in_(student_ids),
            Assessment.course_id.in_(assigned_course_ids),
        )
    )
    attempts_stmt = _filter_attempts_query(attempts_stmt, date_from, date_to)
    attempt_rows = db.execute(attempts_stmt).all()

    attempt_percentages = [
        _score_percent(score, max_score) for score, max_score in attempt_rows if max_score > 0
    ]
    avg_assessment_score = (
        round(sum(attempt_percentages) / len(attempt_percentages), 2)
        if attempt_percentages
        else 0.0
    )

    # Students needing attention: transparent rules
    # Rule: repeated difficulty (avg score < 50%) OR (not completed all lessons and inactive > 14 days)
    attention_count = 0
    attempts_by_student: dict[uuid.UUID, list[float]] = defaultdict(list)
    for student_id, score, max_score in db.execute(
        select(
            AssessmentAttempt.student_id,
            AssessmentAttempt.score,
            AssessmentAttempt.max_score,
        )
        .join(Assessment, Assessment.id == AssessmentAttempt.assessment_id)
        .where(
            AssessmentAttempt.student_id.in_(student_ids),
            Assessment.course_id.in_(assigned_course_ids),
        )
    ).all():
        if max_score > 0:
            attempts_by_student[student_id].append(_score_percent(score, max_score))

    last_activity_stmt = (
        select(LearningEvent.student_id, func.max(LearningEvent.created_at))
        .where(
            LearningEvent.student_id.in_(student_ids),
            LearningEvent.course_id.in_(assigned_course_ids),
        )
        .group_by(LearningEvent.student_id)
    )
    last_activity_by_student: dict[uuid.UUID, datetime] = {
        row[0]: _as_aware(row[1]) for row in db.execute(last_activity_stmt).all()
    }

    for student_id in student_ids:
        student_attempts = attempts_by_student.get(student_id, [])
        avg_score = (
            sum(student_attempts) / len(student_attempts) if student_attempts else None
        )
        student_completion_pcts = [
            round(
                (completed_by_pair.get((student_id, cid), 0)
                 / total_lessons_by_course.get(cid, 1)) * 100.0,
                2,
            )
            for cid in assigned_course_ids
            if total_lessons_by_course.get(cid, 0) > 0
        ]
        fully_completed = all(p >= 100.0 for p in student_completion_pcts) and bool(
            student_completion_pcts
        )

        last_act = last_activity_by_student.get(student_id)
        inactive_too_long = (
            not fully_completed
            and (
                last_act is None
                or (now - last_act) > timedelta(days=14)
            )
        )
        low_score = avg_score is not None and avg_score < 50.0
        if low_score or inactive_too_long:
            attention_count += 1

    return TeacherOverviewResponse(
        total_assigned_students=total_assigned_students,
        active_students=active_students,
        assigned_courses=assigned_courses,
        average_course_completion_percent=avg_completion,
        average_assessment_score_percent=avg_assessment_score,
        students_needing_attention=attention_count,
        last_updated=now,
    )


@router.get("/courses", response_model=list[TeacherCourseSummary])
def list_teacher_courses(
    current_user: User = Depends(require_roles("teacher")),
    db: Session = Depends(get_db),
) -> list[TeacherCourseSummary]:
    course_ids = _get_assigned_course_ids(db, current_user.id)
    if not course_ids:
        return []

    courses = list(
        db.scalars(
            select(Course).where(Course.id.in_(course_ids)).order_by(Course.title.asc())
        ).all()
    )

    pairs = _get_assigned_students_for_teacher(db, current_user.id)
    students_by_course: dict[uuid.UUID, set[uuid.UUID]] = defaultdict(set)
    for _, student, course in pairs:
        students_by_course[course.id].add(student.id)

    total_lessons_stmt = (
        select(Lesson.course_id, func.count(Lesson.id))
        .where(Lesson.course_id.in_(course_ids))
        .group_by(Lesson.course_id)
    )
    total_lessons_by_course = dict(db.execute(total_lessons_stmt).all())

    completed_stmt = (
        select(
            LessonProgress.course_id,
            func.count(LessonProgress.id),
        )
        .where(
            LessonProgress.course_id.in_(course_ids),
            LessonProgress.status == "completed",
        )
        .group_by(LessonProgress.course_id)
    )
    completed_by_course = dict(db.execute(completed_stmt).all())

    attempts_stmt = (
        select(Assessment.course_id, AssessmentAttempt.score, AssessmentAttempt.max_score)
        .join(AssessmentAttempt, AssessmentAttempt.assessment_id == Assessment.id)
        .where(Assessment.course_id.in_(course_ids))
    )
    scores_by_course: dict[uuid.UUID, list[float]] = defaultdict(list)
    for course_id, score, max_score in db.execute(attempts_stmt).all():
        if max_score > 0:
            scores_by_course[course_id].append(_score_percent(score, max_score))

    summaries: list[TeacherCourseSummary] = []
    for course in courses:
        assigned_count = len(students_by_course.get(course.id, set()))
        total_lessons = total_lessons_by_course.get(course.id, 0)
        completed_count = completed_by_course.get(course.id, 0)
        possible_completions = assigned_count * total_lessons
        avg_completion = (
            round((completed_count / possible_completions) * 100.0, 2)
            if possible_completions > 0
            else 0.0
        )
        course_scores = scores_by_course.get(course.id, [])
        avg_score = (
            round(sum(course_scores) / len(course_scores), 2)
            if course_scores
            else None
        )

        summaries.append(
            TeacherCourseSummary(
                id=course.id,
                institution_id=course.institution_id,
                title=course.title,
                description=course.description,
                status=course.status,
                published_at=course.published_at,
                assigned_students=assigned_count,
                total_lessons=total_lessons,
                average_completion_percent=avg_completion,
                average_score_percent=avg_score,
            )
        )
    return summaries


@router.get(
    "/courses/{course_id}/performance",
    response_model=TeacherCoursePerformanceResponse,
)
def teacher_course_performance(
    course_id: uuid.UUID,
    current_user: User = Depends(require_roles("teacher")),
    db: Session = Depends(get_db),
) -> TeacherCoursePerformanceResponse:
    assigned_ids = _get_assigned_course_ids(db, current_user.id)
    if course_id not in assigned_ids:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Course not found or not assigned to you",
        )

    course = db.get(Course, course_id)
    if course is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Course not found")

    now = utcnow()

    student_ids = set(
        db.scalars(
            select(Enrollment.student_id).where(
                Enrollment.course_id == course_id,
                Enrollment.status == "active",
            )
        ).all()
    )
    assigned_students = len(student_ids)

    lessons = list(
        db.scalars(
            select(Lesson)
            .where(Lesson.course_id == course_id)
            .order_by(Lesson.sequence_index.asc())
        ).all()
    )

    completed_by_lesson_stmt = (
        select(LessonProgress.lesson_id, func.count(LessonProgress.id))
        .where(
            LessonProgress.course_id == course_id,
            LessonProgress.status == "completed",
            LessonProgress.student_id.in_(student_ids) if student_ids else False,
        )
        .group_by(LessonProgress.lesson_id)
    )
    completed_by_lesson: dict[uuid.UUID, int] = (
        dict(db.execute(completed_by_lesson_stmt).all()) if student_ids else {}
    )

    assessment_ids = list(
        db.scalars(select(Assessment.id).where(Assessment.course_id == course_id)).all()
    )
    scores_by_lesson: dict[uuid.UUID, list[float]] = defaultdict(list)
    all_course_scores: list[float] = []

    if assessment_ids:
        attempts_stmt = (
            select(Assessment.lesson_id, AssessmentAttempt.score, AssessmentAttempt.max_score)
            .join(AssessmentAttempt, AssessmentAttempt.assessment_id == Assessment.id)
            .where(
                Assessment.id.in_(assessment_ids),
                AssessmentAttempt.student_id.in_(student_ids) if student_ids else False,
            )
        )
        for lesson_id, score, max_score in db.execute(attempts_stmt).all():
            if max_score > 0:
                pct = _score_percent(score, max_score)
                all_course_scores.append(pct)
                if lesson_id is not None:
                    scores_by_lesson[lesson_id].append(pct)

    lesson_items: list[LessonPerformanceItem] = []
    total_completed_sum = 0
    for lesson in lessons:
        comp_count = completed_by_lesson.get(lesson.id, 0)
        total_completed_sum += comp_count
        comp_pct = (
            round((comp_count / assigned_students) * 100.0, 2)
            if assigned_students > 0
            else 0.0
        )
        lesson_scores = scores_by_lesson.get(lesson.id, [])
        lesson_avg_score = (
            round(sum(lesson_scores) / len(lesson_scores), 2)
            if lesson_scores
            else None
        )
        lesson_items.append(
            LessonPerformanceItem(
                lesson_id=lesson.id,
                title=lesson.title,
                sequence_index=lesson.sequence_index,
                completed_students=comp_count,
                completion_percent=comp_pct,
                average_assessment_score_percent=lesson_avg_score,
            )
        )

    possible_completions = assigned_students * len(lessons)
    avg_completion = (
        round((total_completed_sum / possible_completions) * 100.0, 2)
        if possible_completions > 0
        else 0.0
    )
    avg_score = (
        round(sum(all_course_scores) / len(all_course_scores), 2)
        if all_course_scores
        else None
    )

    return TeacherCoursePerformanceResponse(
        course_id=course.id,
        course_title=course.title,
        assigned_students=assigned_students,
        average_completion_percent=avg_completion,
        average_score_percent=avg_score,
        lessons=lesson_items,
        last_updated=now,
    )


@router.get("/students", response_model=list[TeacherStudentSummary])
def list_teacher_students(
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    current_user: User = Depends(require_roles("teacher")),
    db: Session = Depends(get_db),
) -> list[TeacherStudentSummary]:
    pairs = _get_assigned_students_for_teacher(db, current_user.id)
    if not pairs:
        return []

    courses_by_student: dict[uuid.UUID, set[uuid.UUID]] = defaultdict(set)
    student_map: dict[uuid.UUID, User] = {}
    for _, student, course in pairs:
        courses_by_student[student.id].add(course.id)
        student_map[student.id] = student

    student_ids = set(student_map.keys())
    course_ids = {course.id for _, _, course in pairs}

    total_lessons_stmt = (
        select(Lesson.course_id, func.count(Lesson.id))
        .where(Lesson.course_id.in_(course_ids))
        .group_by(Lesson.course_id)
    )
    total_lessons_by_course = dict(db.execute(total_lessons_stmt).all())

    completed_stmt = (
        select(LessonProgress.student_id, LessonProgress.course_id, func.count(LessonProgress.id))
        .where(
            LessonProgress.student_id.in_(student_ids),
            LessonProgress.course_id.in_(course_ids),
            LessonProgress.status == "completed",
        )
        .group_by(LessonProgress.student_id, LessonProgress.course_id)
    )
    completed_by_pair: dict[tuple[uuid.UUID, uuid.UUID], int] = {
        (row[0], row[1]): row[2] for row in db.execute(completed_stmt).all()
    }

    attempts_stmt = (
        select(
            AssessmentAttempt.student_id,
            AssessmentAttempt.score,
            AssessmentAttempt.max_score,
        )
        .join(Assessment, Assessment.id == AssessmentAttempt.assessment_id)
        .where(
            AssessmentAttempt.student_id.in_(student_ids),
            Assessment.course_id.in_(course_ids),
        )
    )
    attempts_stmt = _filter_attempts_query(attempts_stmt, date_from, date_to)
    scores_by_student: dict[uuid.UUID, list[float]] = defaultdict(list)
    for sid, score, max_score in db.execute(attempts_stmt).all():
        if max_score > 0:
            scores_by_student[sid].append(_score_percent(score, max_score))

    last_event_stmt = (
        select(LearningEvent.student_id, func.max(LearningEvent.created_at))
        .where(
            LearningEvent.student_id.in_(student_ids),
            LearningEvent.course_id.in_(course_ids),
        )
        .group_by(LearningEvent.student_id)
    )
    last_activity: dict[uuid.UUID, datetime] = {
        row[0]: _as_aware(row[1]) for row in db.execute(last_event_stmt).all()
    }

    summaries: list[TeacherStudentSummary] = []
    for sid, student in student_map.items():
        assigned_course_ids = courses_by_student[sid]
        courses_assigned = len(assigned_course_ids)

        completed_lessons = 0
        total_lessons_possible = 0
        all_completed = True
        for cid in assigned_course_ids:
            c_total = total_lessons_by_course.get(cid, 0)
            c_done = completed_by_pair.get((sid, cid), 0)
            total_lessons_possible += c_total
            completed_lessons += c_done
            if c_done < c_total:
                all_completed = False

        avg_completion = (
            round((completed_lessons / total_lessons_possible) * 100.0, 2)
            if total_lessons_possible > 0
            else 0.0
        )

        student_scores = scores_by_student.get(sid, [])
        avg_score = (
            round(sum(student_scores) / len(student_scores), 2)
            if student_scores
            else None
        )

        if completed_lessons == 0 and not student_scores:
            student_status = "not_started"
        elif total_lessons_possible > 0 and all_completed:
            student_status = "completed"
        else:
            student_status = "in_progress"

        summaries.append(
            TeacherStudentSummary(
                student_id=student.id,
                full_name=student.full_name,
                email=student.email,
                institution_identifier=student.institution_identifier,
                courses_assigned=courses_assigned,
                completed_lessons=completed_lessons,
                average_completion_percent=avg_completion,
                average_assessment_score_percent=avg_score,
                last_activity_at=last_activity.get(sid),
                status=student_status,
            )
        )

    summaries.sort(key=lambda item: item.full_name.casefold())
    return summaries


@router.get(
    "/students/{student_id}/performance",
    response_model=TeacherStudentPerformanceResponse,
)
def teacher_student_performance(
    student_id: uuid.UUID,
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    current_user: User = Depends(require_roles("teacher")),
    db: Session = Depends(get_db),
) -> TeacherStudentPerformanceResponse:
    pairs = _get_assigned_students_for_teacher(db, current_user.id)
    student_pairs = [(e, u, c) for e, u, c in pairs if u.id == student_id]
    if not student_pairs:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Student not found or not assigned to you",
        )

    student = student_pairs[0][1]
    assigned_courses = {c.id: c for _, _, c in student_pairs}
    course_ids = set(assigned_courses.keys())
    now = utcnow()

    total_lessons_stmt = (
        select(Lesson.course_id, func.count(Lesson.id))
        .where(Lesson.course_id.in_(course_ids))
        .group_by(Lesson.course_id)
    )
    total_lessons_by_course = dict(db.execute(total_lessons_stmt).all())

    completed_stmt = (
        select(LessonProgress.course_id, func.count(LessonProgress.id))
        .where(
            LessonProgress.student_id == student_id,
            LessonProgress.course_id.in_(course_ids),
            LessonProgress.status == "completed",
        )
        .group_by(LessonProgress.course_id)
    )
    completed_by_course = dict(db.execute(completed_stmt).all())

    course_progress: list[StudentCourseProgressItem] = []
    for cid, course in assigned_courses.items():
        c_total = total_lessons_by_course.get(cid, 0)
        c_done = completed_by_course.get(cid, 0)
        pct = round((c_done / c_total) * 100.0, 2) if c_total > 0 else 0.0
        course_progress.append(
            StudentCourseProgressItem(
                course_id=cid,
                course_title=course.title,
                completed_lessons=c_done,
                total_lessons=c_total,
                progress_percent=pct,
            )
        )

    attempts_stmt = (
        select(AssessmentAttempt, Assessment)
        .join(Assessment, Assessment.id == AssessmentAttempt.assessment_id)
        .where(
            AssessmentAttempt.student_id == student_id,
            Assessment.course_id.in_(course_ids),
        )
        .order_by(AssessmentAttempt.submitted_at.desc())
    )
    attempts_stmt = _filter_attempts_query(attempts_stmt, date_from, date_to)
    attempt_rows = db.execute(attempts_stmt).all()

    attempt_items: list[StudentAssessmentAttemptItem] = []
    for attempt, assessment in attempt_rows:
        attempt_items.append(
            StudentAssessmentAttemptItem(
                attempt_id=attempt.id,
                assessment_id=assessment.id,
                assessment_title=assessment.title,
                lesson_id=assessment.lesson_id,
                score=attempt.score,
                max_score=attempt.max_score,
                score_percent=_score_percent(attempt.score, attempt.max_score),
                submitted_at=attempt.submitted_at,
            )
        )

    last_event_stmt = (
        select(func.max(LearningEvent.created_at)).where(
            LearningEvent.student_id == student_id,
            LearningEvent.course_id.in_(course_ids),
        )
    )
    last_event_dt = _as_aware(db.scalar(last_event_stmt))
    last_attempt_dt = _as_aware(attempt_rows[0][0].submitted_at) if attempt_rows else None
    if last_event_dt and last_attempt_dt:
        last_activity = max(last_event_dt, last_attempt_dt)
    else:
        last_activity = last_event_dt or last_attempt_dt

    return TeacherStudentPerformanceResponse(
        student_id=student.id,
        full_name=student.full_name,
        email=student.email,
        institution_identifier=student.institution_identifier,
        courses=course_progress,
        assessment_attempts=attempt_items,
        last_activity_at=last_activity,
        last_updated=now,
    )


@router.get(
    "/reports/assessment-results",
    response_model=list[TeacherAssessmentResultItem],
)
def teacher_assessment_results(
    course_id: uuid.UUID | None = Query(default=None),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    current_user: User = Depends(require_roles("teacher")),
    db: Session = Depends(get_db),
) -> list[TeacherAssessmentResultItem]:
    assigned_ids = _get_assigned_course_ids(db, current_user.id)
    if not assigned_ids:
        return []

    if course_id is not None:
        if course_id not in assigned_ids:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Course not found or not assigned to you",
            )
        target_course_ids = {course_id}
    else:
        target_course_ids = assigned_ids

    stmt = (
        select(AssessmentAttempt, Assessment, User)
        .join(Assessment, Assessment.id == AssessmentAttempt.assessment_id)
        .join(User, User.id == AssessmentAttempt.student_id)
        .where(Assessment.course_id.in_(target_course_ids))
        .order_by(AssessmentAttempt.submitted_at.desc())
    )
    stmt = _filter_attempts_query(stmt, date_from, date_to)
    rows = db.execute(stmt).all()

    items: list[TeacherAssessmentResultItem] = []
    for attempt, assessment, student in rows:
        items.append(
            TeacherAssessmentResultItem(
                attempt_id=attempt.id,
                student_id=student.id,
                student_name=student.full_name,
                course_id=assessment.course_id,
                assessment_id=assessment.id,
                assessment_title=assessment.title,
                score=attempt.score,
                max_score=attempt.max_score,
                score_percent=_score_percent(attempt.score, attempt.max_score),
                submitted_at=attempt.submitted_at,
            )
        )
    return items