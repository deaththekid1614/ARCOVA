
from __future__ import annotations

from enum import StrEnum
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


# ---------------------------------------------------------------------------
# Base configuration
# ---------------------------------------------------------------------------

class StrictSchema(BaseModel):
    """Base class for all Stage 5B structured data."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        validate_assignment=True,
    )


# ---------------------------------------------------------------------------
# Source material supplied to the AI Lesson Director
# ---------------------------------------------------------------------------

class SourceSection(StrictSchema):
    """One extracted section from a source document."""

    ref_type: str = Field(min_length=1, max_length=20)
    ref_label: str = Field(min_length=1, max_length=120)
    sequence_index: int = Field(ge=1)
    text: str = Field(min_length=1, max_length=30000)


class LessonDirectorContext(StrictSchema):
    """Course and learner context used to plan a lesson."""

    course_title: str | None = Field(default=None, max_length=200)
    module_title: str | None = Field(default=None, max_length=200)
    subject: str | None = Field(default=None, max_length=200)
    language: str = Field(default="en", min_length=2, max_length=20)
    target_student_level: str | None = Field(default=None, max_length=100)
    target_lesson_duration_minutes: int | None = Field(
        default=None,
        ge=1,
        le=180,
    )


class LessonDirectorRequest(StrictSchema):
    """Complete normalized input for Stage 5B lesson planning."""

    source_document_id: str | None = Field(default=None, max_length=100)
    extraction_id: str | None = Field(default=None, max_length=100)

    context: LessonDirectorContext

    max_lessons: int = Field(default=6, ge=1, le=20)
    voice_profile: str = Field(default="alby_default", min_length=1, max_length=100)
    xp_reward: int = Field(default=10, ge=0, le=10000)

    source_sections: list[SourceSection] = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def validate_source_sections(self) -> Self:
        labels = [section.ref_label for section in self.source_sections]

        if len(labels) != len(set(labels)):
            raise ValueError("Source section reference labels must be unique.")

        sequence_indices = [
            section.sequence_index for section in self.source_sections
        ]

        if len(sequence_indices) != len(set(sequence_indices)):
            raise ValueError("Source section sequence indices must be unique.")

        return self


# ---------------------------------------------------------------------------
# Structured visual specifications
# ---------------------------------------------------------------------------

class VisualType(StrEnum):
    TEXT = "text"
    HEADING = "heading"
    BULLET_LIST = "bullet_list"
    DIAGRAM = "diagram"
    FLOWCHART = "flowchart"
    TABLE = "table"
    CODE_EXAMPLE = "code_example"
    FORMULA = "formula"
    COMPARISON = "comparison"
    CALLOUT = "callout"
    IMAGE_DESCRIPTION = "image_description"


class VisualPosition(StrEnum):
    TOP = "top"
    CENTER = "center"
    BOTTOM = "bottom"
    LEFT = "left"
    RIGHT = "right"
    FULL_WIDTH = "full_width"


class VisualElement(StrictSchema):
    """A declarative visual element, not executable renderer instructions."""

    element_type: VisualType
    content: str = Field(min_length=1, max_length=3000)
    position: VisualPosition = VisualPosition.CENTER
    emphasis: bool = False


class VisualSpecification(StrictSchema):
    """Structured description of what a scene should visually communicate."""

    visual_type: VisualType
    title: str | None = Field(default=None, max_length=200)
    description: str = Field(min_length=1, max_length=2000)
    elements: list[VisualElement] = Field(default_factory=list, max_length=20)
    layout: str = Field(default="centered", min_length=1, max_length=50)


# ---------------------------------------------------------------------------
# Educational terminology and pronunciation guidance
# ---------------------------------------------------------------------------

class KeyTerm(StrictSchema):
    term: str = Field(min_length=1, max_length=120)
    definition: str = Field(min_length=1, max_length=600)
    pronunciation_hint: str | None = Field(default=None, max_length=200)


# ---------------------------------------------------------------------------
# Scene and assessment output
# ---------------------------------------------------------------------------

class PlannedSceneOutput(StrictSchema):
    """AI-generated educational content for one ordered scene."""

    sequence_index: int = Field(ge=1)
    narration_text: str = Field(min_length=1, max_length=12000)

    source_refs: list[str] = Field(min_length=1, max_length=30)

    visual_spec: VisualSpecification

    key_terms: list[KeyTerm] = Field(default_factory=list, max_length=20)

    pronunciation_guidance: list[str] = Field(
        default_factory=list,
        max_length=20,
    )

    @field_validator("source_refs")
    @classmethod
    def validate_source_refs(cls, refs: list[str]) -> list[str]:
        cleaned = [ref.strip() for ref in refs]

        if any(not ref for ref in cleaned):
            raise ValueError("Scene source references cannot be empty.")

        if len(cleaned) != len(set(cleaned)):
            raise ValueError("Scene source references must be unique.")

        return cleaned


class PlannedQuestionOutput(StrictSchema):
    sequence_index: int = Field(ge=1)
    prompt: str = Field(min_length=1, max_length=1000)
    correct_answer: str = Field(min_length=1, max_length=1000)
    points: float = Field(gt=0, le=1000)
    hint: str = Field(min_length=1, max_length=500)
    explanation: str = Field(min_length=1, max_length=1500)
    source_ref: str = Field(min_length=1, max_length=120)


class PlannedAssessmentOutput(StrictSchema):
    title: str = Field(min_length=1, max_length=200)
    max_score: float = Field(gt=0, le=10000)
    questions: list[PlannedQuestionOutput] = Field(
        min_length=1,
        max_length=50,
    )

    @model_validator(mode="after")
    def validate_question_sequences(self) -> Self:
        indices = [question.sequence_index for question in self.questions]

        if len(indices) != len(set(indices)):
            raise ValueError("Assessment question sequence indices must be unique.")

        if sum(question.points for question in self.questions) > self.max_score:
            raise ValueError("Question points cannot exceed the assessment max score.")

        return self


# ---------------------------------------------------------------------------
# Lesson and complete plan output
# ---------------------------------------------------------------------------

class PlannedLessonOutput(StrictSchema):
    sequence_index: int = Field(ge=1)

    title: str = Field(min_length=1, max_length=200)
    summary: str = Field(min_length=1, max_length=1500)
    learning_objective: str = Field(min_length=1, max_length=1000)
    worked_example: str = Field(min_length=1, max_length=3000)
    recap_text: str = Field(min_length=1, max_length=1500)

    source_refs: list[str] = Field(min_length=1, max_length=100)

    scenes: list[PlannedSceneOutput] = Field(min_length=1, max_length=100)

    assessment: PlannedAssessmentOutput | None = None

    @model_validator(mode="after")
    def validate_lesson_structure(self) -> Self:
        scene_indices = [scene.sequence_index for scene in self.scenes]

        if len(scene_indices) != len(set(scene_indices)):
            raise ValueError("Lesson scene sequence indices must be unique.")

        if scene_indices != list(range(1, len(scene_indices) + 1)):
            raise ValueError(
                "Lesson scenes must be ordered consecutively from sequence index 1."
            )

        if not set(self.source_refs).issuperset(
            ref
            for scene in self.scenes
            for ref in scene.source_refs
        ):
            raise ValueError(
                "Every scene source reference must also appear in lesson source_refs."
            )

        if self.assessment:
            allowed_refs = set(self.source_refs)

            for question in self.assessment.questions:
                if question.source_ref not in allowed_refs:
                    raise ValueError(
                        "Assessment question references must belong to the lesson."
                    )

        return self


class LessonPlanOutput(StrictSchema):
    """Top-level structured response expected from the AI provider."""

    lessons: list[PlannedLessonOutput] = Field(min_length=1, max_length=20)

    @model_validator(mode="after")
    def validate_lesson_sequences(self) -> Self:
        indices = [lesson.sequence_index for lesson in self.lessons]

        if len(indices) != len(set(indices)):
            raise ValueError("Lesson sequence indices must be unique.")

        if indices != list(range(1, len(indices) + 1)):
            raise ValueError(
                "Lessons must be ordered consecutively from sequence index 1."
            )

        return self


# ---------------------------------------------------------------------------
# Source-reference grounding
# ---------------------------------------------------------------------------

def validate_plan_source_refs(
    plan: LessonPlanOutput,
    allowed_source_refs: set[str],
) -> None:
    """
    Reject any AI-generated source reference that was not supplied
    in the original document extraction.

    This verifies reference membership, not semantic factual accuracy.
    """

    if not allowed_source_refs:
        raise ValueError("The source reference allowlist cannot be empty.")

    for lesson in plan.lessons:
        for ref in lesson.source_refs:
            if ref not in allowed_source_refs:
                raise ValueError(
                    f"Lesson '{lesson.title}' contains an unknown source reference: "
                    f"{ref!r}"
                )

        for scene in lesson.scenes:
            for ref in scene.source_refs:
                if ref not in allowed_source_refs:
                    raise ValueError(
                        f"Scene {scene.sequence_index} in lesson '{lesson.title}' "
                        f"contains an unknown source reference: {ref!r}"
                    )

        if lesson.assessment:
            for question in lesson.assessment.questions:
                if question.source_ref not in allowed_source_refs:
                    raise ValueError(
                        f"Assessment question {question.sequence_index} in lesson "
                        f"'{lesson.title}' contains an unknown source reference: "
                        f"{question.source_ref!r}"
                    )
