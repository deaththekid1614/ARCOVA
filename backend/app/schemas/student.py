from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class LessonSummary(BaseModel):
    id: uuid.UUID
    course_id: uuid.UUID
    module_id: uuid.UUID
    title: str
    summary: str | None = None
    sequence_index: int
    target_duration_ms: int | None = None
    audio_asset_key: str | None = None
    video_asset_key: str | None = None
    subtitle_asset_key: str | None = None
    is_completed: bool = False


class ModuleWithLessons(BaseModel):
    id: uuid.UUID
    course_id: uuid.UUID
    title: str
    sequence_index: int
    lessons: list[LessonSummary] = Field(default_factory=list)


class CourseSummary(BaseModel):
    id: uuid.UUID
    institution_id: uuid.UUID
    title: str
    description: str | None = None
    status: str
    published_at: datetime | None = None
    total_lessons: int = 0
    completed_lessons: int = 0
    progress_percent: float = 0.0


class CourseDetail(BaseModel):
    id: uuid.UUID
    institution_id: uuid.UUID
    title: str
    description: str | None = None
    status: str
    published_at: datetime | None = None
    modules: list[ModuleWithLessons] = Field(default_factory=list)
    progress_percent: float = 0.0


class LessonDetail(BaseModel):
    id: uuid.UUID
    course_id: uuid.UUID
    module_id: uuid.UUID
    title: str
    summary: str | None = None
    sequence_index: int
    target_duration_ms: int | None = None
    audio_asset_key: str | None = None
    video_asset_key: str | None = None
    subtitle_asset_key: str | None = None
    is_completed: bool = False
    progress_percent: float = 0.0
    completed_at: datetime | None = None
    assessments: list[uuid.UUID] = Field(default_factory=list)


class LessonCompleteResponse(BaseModel):
    lesson_id: uuid.UUID
    course_id: uuid.UUID
    status: str
    progress_percent: float
    completed_at: datetime | None = None


class QuestionPublic(BaseModel):
    id: uuid.UUID
    sequence_index: int
    prompt: str
    question_type: str
    options_json: list[Any] | None = None
    points: float


class AssessmentDetail(BaseModel):
    id: uuid.UUID
    course_id: uuid.UUID
    lesson_id: uuid.UUID | None = None
    title: str
    max_score: float
    questions: list[QuestionPublic] = Field(default_factory=list)


class AnswerSubmission(BaseModel):
    question_id: uuid.UUID
    response_text: str = Field(min_length=1)


class AssessmentSubmitRequest(BaseModel):
    answers: list[AnswerSubmission] = Field(min_length=1)


class AnswerResult(BaseModel):
    question_id: uuid.UUID
    response_text: str
    is_correct: bool
    points_earned: float
    correct_answer: str


class AssessmentSubmitResponse(BaseModel):
    attempt_id: uuid.UUID
    assessment_id: uuid.UUID
    score: float
    max_score: float
    submitted_at: datetime
    results: list[AnswerResult] = Field(default_factory=list)


class StudentResultItem(BaseModel):
    attempt_id: uuid.UUID
    assessment_id: uuid.UUID
    assessment_title: str
    course_id: uuid.UUID
    lesson_id: uuid.UUID | None = None
    score: float
    max_score: float
    submitted_at: datetime