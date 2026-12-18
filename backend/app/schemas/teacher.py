from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, EmailStr, Field


class TeacherOverviewResponse(BaseModel):
    total_assigned_students: int = 0
    active_students: int = 0
    assigned_courses: int = 0
    average_course_completion_percent: float = 0.0
    average_assessment_score_percent: float = 0.0
    students_needing_attention: int = 0
    last_updated: datetime


class TeacherCourseSummary(BaseModel):
    id: uuid.UUID
    institution_id: uuid.UUID
    title: str
    description: str | None = None
    status: str
    published_at: datetime | None = None
    assigned_students: int = 0
    total_lessons: int = 0
    average_completion_percent: float = 0.0
    average_score_percent: float | None = None


class LessonPerformanceItem(BaseModel):
    lesson_id: uuid.UUID
    title: str
    sequence_index: int
    completed_students: int = 0
    completion_percent: float = 0.0
    average_assessment_score_percent: float | None = None


class TeacherCoursePerformanceResponse(BaseModel):
    course_id: uuid.UUID
    course_title: str
    assigned_students: int = 0
    average_completion_percent: float = 0.0
    average_score_percent: float | None = None
    lessons: list[LessonPerformanceItem] = Field(default_factory=list)
    last_updated: datetime


class TeacherStudentSummary(BaseModel):
    student_id: uuid.UUID
    full_name: str
    email: EmailStr
    institution_identifier: str | None = None
    courses_assigned: int = 0
    completed_lessons: int = 0
    average_completion_percent: float = 0.0
    average_assessment_score_percent: float | None = None
    last_activity_at: datetime | None = None
    status: str = "not_started"


class StudentCourseProgressItem(BaseModel):
    course_id: uuid.UUID
    course_title: str
    completed_lessons: int = 0
    total_lessons: int = 0
    progress_percent: float = 0.0


class StudentAssessmentAttemptItem(BaseModel):
    attempt_id: uuid.UUID
    assessment_id: uuid.UUID
    assessment_title: str
    lesson_id: uuid.UUID | None = None
    score: float
    max_score: float
    score_percent: float
    submitted_at: datetime


class TeacherStudentPerformanceResponse(BaseModel):
    student_id: uuid.UUID
    full_name: str
    email: EmailStr
    institution_identifier: str | None = None
    courses: list[StudentCourseProgressItem] = Field(default_factory=list)
    assessment_attempts: list[StudentAssessmentAttemptItem] = Field(default_factory=list)
    last_activity_at: datetime | None = None
    last_updated: datetime


class TeacherAssessmentResultItem(BaseModel):
    attempt_id: uuid.UUID
    student_id: uuid.UUID
    student_name: str
    course_id: uuid.UUID
    assessment_id: uuid.UUID
    assessment_title: str
    score: float
    max_score: float
    score_percent: float
    submitted_at: datetime