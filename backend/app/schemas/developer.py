
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, EmailStr, Field


class SourceDocumentSummary(BaseModel):
    id: uuid.UUID
    institution_id: uuid.UUID | None = None
    uploaded_by_id: uuid.UUID | None = None
    course_id: uuid.UUID | None = None
    original_filename: str
    file_type: str
    file_size_bytes: int
    checksum_sha256: str
    storage_key: str
    module_title: str
    subject: str | None = None
    language: str
    target_student_level: str | None = None
    teacher_contact_email: str | None = None
    copyright_confirmed: bool
    status: str
    created_at: datetime
    updated_at: datetime


class UploadModuleResponse(BaseModel):
    source_document: SourceDocumentSummary
    job_id: uuid.UUID | None = None
    message: str


class SourceReferenceItem(BaseModel):
    id: uuid.UUID
    ref_type: str
    ref_label: str
    excerpt: str | None = None
    sequence_index: int


class DocumentExtractionResponse(BaseModel):
    id: uuid.UUID
    source_document_id: uuid.UUID
    status: str
    raw_text: str | None = None
    structure_json: dict[str, Any] | None = None
    page_count: int | None = None
    slide_count: int | None = None
    created_at: datetime
    references: list[SourceReferenceItem] = Field(default_factory=list)


class GenerationAttemptItem(BaseModel):
    id: uuid.UUID
    attempt_number: int
    stage: str
    status: str
    error_message: str | None = None
    started_at: datetime
    finished_at: datetime | None = None


class GenerationJobEventItem(BaseModel):
    id: uuid.UUID
    from_status: str | None = None
    to_status: str
    stage: str | None = None
    actor_id: uuid.UUID | None = None
    message: str | None = None
    payload_json: dict[str, Any] | None = None
    created_at: datetime


class GenerationJobSummary(BaseModel):
    id: uuid.UUID
    source_document_id: uuid.UUID
    institution_id: uuid.UUID | None = None
    created_by_id: uuid.UUID | None = None
    course_id: uuid.UUID | None = None
    status: str
    current_stage: str | None = None
    error_message: str | None = None
    attempt_count: int
    created_at: datetime
    updated_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None


class AudioQaItem(BaseModel):
    code: str
    passed: bool
    message: str
    scene_id: str | None = None


class GenerationJobDetail(BaseModel):
    job: GenerationJobSummary
    events: list[GenerationJobEventItem] = Field(default_factory=list)
    attempts: list[GenerationAttemptItem] = Field(default_factory=list)
    quality_checks: list[dict[str, Any]] = Field(default_factory=list)
    audio_qa: list[AudioQaItem] = Field(default_factory=list)
    assembly: dict[str, Any] | None = None
    telemetry: dict[str, Any] | None = None


class StartJobResponse(BaseModel):
    job: GenerationJobSummary
    message: str


class ProcessStuckResponse(BaseModel):
    processed: int
    job_ids: list[uuid.UUID] = Field(default_factory=list)
    message: str


class DeveloperSceneItem(BaseModel):
    id: uuid.UUID
    scene_id: str
    sequence_index: int
    narration_text: str
    target_duration_ms: int | None = None
    duration_ms: int | None = None
    voice_asset_key: str | None = None
    visual_asset_key: str | None = None
    subtitle_asset_key: str | None = None
    word_timings_key: str | None = None
    source_refs: list[Any] | None = None
    audio_provider: str | None = None
    audio_model: str | None = None
    audio_cache_key: str | None = None
    audio_url: str | None = None
    video_url: str | None = None
    subtitle_url: str | None = None
    audio_qa: list[AudioQaItem] = Field(default_factory=list)
    director_metadata: dict[str, Any] | None = None


class DeveloperQuestionItem(BaseModel):
    id: uuid.UUID
    sequence_index: int
    prompt: str
    question_type: str
    correct_answer: str
    points: float
    hint: str | None = None
    explanation: str | None = None


class DeveloperAssessmentItem(BaseModel):
    id: uuid.UUID
    title: str
    max_score: float
    questions: list[DeveloperQuestionItem] = Field(default_factory=list)


class DeveloperLessonItem(BaseModel):
    id: uuid.UUID
    module_id: uuid.UUID
    title: str
    summary: str | None = None
    sequence_index: int
    learning_objective: str | None = None
    worked_example: str | None = None
    recap_text: str | None = None
    xp_reward: int
    audio_asset_key: str | None = None
    video_asset_key: str | None = None
    subtitle_asset_key: str | None = None
    video_url: str | None = None
    subtitle_url: str | None = None
    scenes: list[DeveloperSceneItem] = Field(default_factory=list)
    assessments: list[DeveloperAssessmentItem] = Field(default_factory=list)


class DeveloperModuleItem(BaseModel):
    id: uuid.UUID
    title: str
    sequence_index: int
    lessons: list[DeveloperLessonItem] = Field(default_factory=list)


class DeveloperCoursePreviewResponse(BaseModel):
    id: uuid.UUID
    institution_id: uuid.UUID
    title: str
    description: str | None = None
    status: str
    published_at: datetime | None = None
    modules: list[DeveloperModuleItem] = Field(default_factory=list)
    latest_review_decision: str | None = None
    latest_review_notes: str | None = None
    latest_review_at: datetime | None = None
    latest_job_status: str | None = None


class DeveloperCourseListItem(BaseModel):
    id: uuid.UUID
    institution_id: uuid.UUID
    title: str
    description: str | None = None
    status: str
    published_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    module_count: int = 0
    lesson_count: int = 0
    assigned_teachers_count: int = 0
    enrolled_students_count: int = 0
    latest_review_decision: str | None = None
    latest_review_notes: str | None = None
    latest_review_at: datetime | None = None
    latest_job_status: str | None = None


class AssignedTeacherItem(BaseModel):
    assignment_id: uuid.UUID
    teacher_id: uuid.UUID
    email: EmailStr
    full_name: str
    institution_id: uuid.UUID
    class_id: uuid.UUID | None = None
    created_at: datetime


class EnrolledStudentItem(BaseModel):
    enrollment_id: uuid.UUID
    student_id: uuid.UUID
    email: EmailStr
    full_name: str
    institution_identifier: str | None = None
    institution_id: uuid.UUID
    class_id: uuid.UUID | None = None
    status: str
    enrolled_at: datetime


class DeveloperCourseAccessResponse(BaseModel):
    course_id: uuid.UUID
    course_title: str
    course_status: str
    teachers: list[AssignedTeacherItem] = Field(default_factory=list)
    students: list[EnrolledStudentItem] = Field(default_factory=list)


class AccessRemovalResponse(BaseModel):
    removed: bool
    message: str


class DeveloperLessonUpdateRequest(BaseModel):
    title: str | None = None
    summary: str | None = None
    learning_objective: str | None = None
    worked_example: str | None = None
    recap_text: str | None = None
    xp_reward: int | None = Field(default=None, ge=0, le=1000)


class DeveloperSceneUpdateRequest(BaseModel):
    narration_text: str | None = None


class RegenerateSceneAudioResponse(BaseModel):
    scene_row_id: uuid.UUID
    scene_id: str
    duration_ms: int | None = None
    voice_asset_key: str | None = None
    subtitle_asset_key: str | None = None
    word_timings_key: str | None = None
    visual_asset_key: str | None = None
    audio_cache_key: str | None = None
    audio_qa: list[AudioQaItem] = Field(default_factory=list)
    message: str


class RegenerateSceneVisualResponse(BaseModel):
    scene_row_id: uuid.UUID
    scene_id: str
    visual_asset_key: str
    video_url: str | None = None
    duration_ms: int
    checksum_sha256: str
    cached: bool
    message: str


class DeveloperQuestionUpdateRequest(BaseModel):
    prompt: str | None = None
    correct_answer: str | None = None
    hint: str | None = None
    explanation: str | None = None
    points: float | None = Field(default=None, ge=0.5, le=1000)


class ReviewDecisionRequest(BaseModel):
    decision: str = Field(description="approved | rejected | needs_regeneration")
    notes: str | None = None


class ReviewDecisionResponse(BaseModel):
    review_id: uuid.UUID
    course_id: uuid.UUID
    job_id: uuid.UUID | None = None
    decision: str
    course_status: str
    message: str


class PublishActionResponse(BaseModel):
    course_id: uuid.UUID
    status: str
    message: str


class AssignTeacherRequest(BaseModel):
    teacher_email: EmailStr
    institution_id: uuid.UUID | None = None
    class_id: uuid.UUID | None = None


class AssignTeacherResponse(BaseModel):
    assignment_id: uuid.UUID
    teacher_id: uuid.UUID
    course_id: uuid.UUID
    message: str


class EnrollStudentRequest(BaseModel):
    student_email: EmailStr
    institution_id: uuid.UUID | None = None
    class_id: uuid.UUID | None = None


class EnrollStudentResponse(BaseModel):
    enrollment_id: uuid.UUID
    student_id: uuid.UUID
    course_id: uuid.UUID
    message: str


class AuditLogItem(BaseModel):
    id: uuid.UUID
    actor_id: uuid.UUID | None = None
    action: str
    entity_type: str
    entity_id: str | None = None
    metadata_json: dict[str, Any] | None = None
    created_at: datetime
