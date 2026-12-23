from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, EmailStr, Field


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


class ScenePublic(BaseModel):
    id: uuid.UUID
    scene_id: str
    sequence_index: int
    narration_text: str
    target_duration_ms: int | None = None
    duration_ms: int | None = None
    audio_url: str | None = None
    video_url: str | None = None
    subtitle_url: str | None = None
    word_timings_url: str | None = None
    source_refs: list[Any] | None = None
    director_metadata: dict[str, Any] | None = None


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

    # Stage 2 learning experience fields
    learning_objective: str | None = None
    worked_example: str | None = None
    recap_text: str | None = None
    xp_reward: int = 0
    audio_url: str | None = None
    video_url: str | None = None
    subtitle_url: str | None = None
    scenes: list[ScenePublic] = Field(default_factory=list)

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
    xp_awarded: int = 0
    total_xp: int = 0


class QuestionPublic(BaseModel):
    id: uuid.UUID
    sequence_index: int
    prompt: str
    question_type: str
    options_json: list[Any] | None = None
    points: float
    hint: str | None = None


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
    explanation: str | None = None


class AssessmentSubmitResponse(BaseModel):
    attempt_id: uuid.UUID
    assessment_id: uuid.UUID
    score: float
    max_score: float
    submitted_at: datetime
    results: list[AnswerResult] = Field(default_factory=list)
    xp_awarded: int = 0
    total_xp: int = 0


class StudentResultItem(BaseModel):
    attempt_id: uuid.UUID
    assessment_id: uuid.UUID
    assessment_title: str
    course_id: uuid.UUID
    lesson_id: uuid.UUID | None = None
    score: float
    max_score: float
    submitted_at: datetime


# ---------------------------------------------------------------------------
# Stage 2: Home / Practice / Rewards / Profile
# ---------------------------------------------------------------------------


class HomeCourseProgressItem(BaseModel):
    course_id: uuid.UUID
    course_title: str
    total_lessons: int = 0
    completed_lessons: int = 0
    progress_percent: float = 0.0
    next_lesson_id: uuid.UUID | None = None
    next_lesson_title: str | None = None


class StudentHomeResponse(BaseModel):
    student_name: str
    daily_xp_goal: int = 50
    xp_earned_today: int = 0
    total_xp: int = 0
    current_streak: int = 0
    continue_course_id: uuid.UUID | None = None
    continue_course_title: str | None = None
    continue_lesson_id: uuid.UUID | None = None
    continue_lesson_title: str | None = None
    courses: list[HomeCourseProgressItem] = Field(default_factory=list)


class PracticeItem(BaseModel):
    assessment_id: uuid.UUID
    assessment_title: str
    course_id: uuid.UUID
    course_title: str
    lesson_id: uuid.UUID | None = None
    lesson_title: str | None = None
    question_count: int = 0
    max_score: float = 100.0
    attempts_count: int = 0
    best_score: float | None = None
    latest_score: float | None = None


class PracticeResponse(BaseModel):
    items: list[PracticeItem] = Field(default_factory=list)


class XpLedgerItem(BaseModel):
    id: uuid.UUID
    rule_code: str
    points: int
    course_id: uuid.UUID | None = None
    lesson_id: uuid.UUID | None = None
    assessment_id: uuid.UUID | None = None
    payload_json: dict[str, Any] | None = None
    created_at: datetime


class StudentBadgeItem(BaseModel):
    badge_id: uuid.UUID
    code: str
    title: str
    description: str | None = None
    icon: str | None = None
    awarded_at: datetime


class RewardsResponse(BaseModel):
    total_xp: int = 0
    daily_xp_goal: int = 50
    xp_earned_today: int = 0
    rank_title: str = "Novice Explorer"
    rank_level: int = 1
    next_rank_title: str | None = None
    next_rank_xp: int | None = None
    xp_to_next_rank: int | None = None
    current_streak: int = 0
    longest_streak: int = 0
    alby_stage: str = "ALBY Awakening"
    badges: list[StudentBadgeItem] = Field(default_factory=list)
    recent_xp: list[XpLedgerItem] = Field(default_factory=list)


class ProfileInstitutionItem(BaseModel):
    institution_id: uuid.UUID
    institution_name: str
    institution_code: str
    role_label: str | None = None


class StudentProfileResponse(BaseModel):
    id: uuid.UUID
    email: EmailStr
    full_name: str
    institution_identifier: str | None = None
    member_since: datetime
    roles: list[str] = Field(default_factory=list)
    institutions: list[ProfileInstitutionItem] = Field(default_factory=list)
    total_xp: int = 0
    lessons_completed: int = 0
    assessments_taken: int = 0
    recent_results: list[StudentResultItem] = Field(default_factory=list)
