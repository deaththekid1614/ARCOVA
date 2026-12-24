
from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.services.lesson_plan_schema import (
    LessonPlanOutput,
    PlannedLessonOutput,
    PlannedSceneOutput,
    validate_plan_source_refs,
)


@dataclass
class SceneValidationIssue:
    code: str
    message: str
    lesson_sequence_index: int | None = None
    scene_sequence_index: int | None = None


@dataclass
class SceneValidationResult:
    is_valid: bool
    issues: list[SceneValidationIssue] = field(default_factory=list)
    warnings: list[SceneValidationIssue] = field(default_factory=list)


# These checks are deliberately conservative. They identify structural
# problems without attempting to rewrite or reinterpret educational content.

_EXECUTABLE_MARKERS = (
    "<script",
    "</script",
    "javascript:",
    "data:text/html",
    "<iframe",
    "<object",
    "<embed",
    "onerror=",
    "onload=",
)

_HTML_TAG_PATTERN = re.compile(
    r"<\s*/?\s*[a-zA-Z][^>]*>",
    flags=re.IGNORECASE,
)


def _check_text(
    value: str,
    *,
    field_name: str,
    lesson_index: int,
    scene_index: int | None,
    issues: list[SceneValidationIssue],
) -> None:
    normalized = value.lower()

    for marker in _EXECUTABLE_MARKERS:
        if marker in normalized:
            issues.append(
                SceneValidationIssue(
                    code="unsafe_executable_content",
                    message=(
                        f"{field_name} contains a prohibited executable "
                        "or embedded-content marker."
                    ),
                    lesson_sequence_index=lesson_index,
                    scene_sequence_index=scene_index,
                )
            )
            return

    if _HTML_TAG_PATTERN.search(value):
        issues.append(
            SceneValidationIssue(
                code="html_markup_not_allowed",
                message=(
                    f"{field_name} contains HTML markup. "
                    "Visual instructions must remain declarative."
                ),
                lesson_sequence_index=lesson_index,
                scene_sequence_index=scene_index,
            )
        )


def _validate_scene(
    scene: PlannedSceneOutput,
    lesson_index: int,
    issues: list[SceneValidationIssue],
    warnings: list[SceneValidationIssue],
) -> None:
    scene_index = scene.sequence_index

    _check_text(
        scene.narration_text,
        field_name="Narration",
        lesson_index=lesson_index,
        scene_index=scene_index,
        issues=issues,
    )

    visual = scene.visual_spec

    _check_text(
        visual.description,
        field_name="Visual description",
        lesson_index=lesson_index,
        scene_index=scene_index,
        issues=issues,
    )

    if visual.title:
        _check_text(
            visual.title,
            field_name="Visual title",
            lesson_index=lesson_index,
            scene_index=scene_index,
            issues=issues,
        )

    if not visual.elements:
        warnings.append(
            SceneValidationIssue(
                code="visual_elements_missing",
                message=(
                    "The scene has a visual description but no structured "
                    "visual elements."
                ),
                lesson_sequence_index=lesson_index,
                scene_sequence_index=scene_index,
            )
        )

    for element_index, element in enumerate(visual.elements, start=1):
        _check_text(
            element.content,
            field_name=f"Visual element {element_index}",
            lesson_index=lesson_index,
            scene_index=scene_index,
            issues=issues,
        )

    for term_index, term in enumerate(scene.key_terms, start=1):
        _check_text(
            term.term,
            field_name=f"Key term {term_index}",
            lesson_index=lesson_index,
            scene_index=scene_index,
            issues=issues,
        )

        _check_text(
            term.definition,
            field_name=f"Key term definition {term_index}",
            lesson_index=lesson_index,
            scene_index=scene_index,
            issues=issues,
        )

    for hint_index, hint in enumerate(
        scene.pronunciation_guidance,
        start=1,
    ):
        _check_text(
            hint,
            field_name=f"Pronunciation guidance {hint_index}",
            lesson_index=lesson_index,
            scene_index=scene_index,
            issues=issues,
        )

    if len(scene.narration_text.split()) < 5:
        warnings.append(
            SceneValidationIssue(
                code="short_narration",
                message="Scene narration contains fewer than five words.",
                lesson_sequence_index=lesson_index,
                scene_sequence_index=scene_index,
            )
        )


def _validate_lesson(
    lesson: PlannedLessonOutput,
    issues: list[SceneValidationIssue],
    warnings: list[SceneValidationIssue],
) -> None:
    lesson_index = lesson.sequence_index

    for scene in lesson.scenes:
        _validate_scene(
            scene,
            lesson_index,
            issues,
            warnings,
        )

    for question in (
        lesson.assessment.questions if lesson.assessment else []
    ):
        _check_text(
            question.prompt,
            field_name="Assessment question",
            lesson_index=lesson_index,
            scene_index=None,
            issues=issues,
        )

        _check_text(
            question.correct_answer,
            field_name="Assessment answer",
            lesson_index=lesson_index,
            scene_index=None,
            issues=issues,
        )

        _check_text(
            question.explanation,
            field_name="Assessment explanation",
            lesson_index=lesson_index,
            scene_index=None,
            issues=issues,
        )


def validate_lesson_plan(
    plan: LessonPlanOutput,
    allowed_source_refs: set[str],
) -> SceneValidationResult:
    """
    Validate educational scene content and source-reference grounding.

    This function does not execute model-generated content, modify scenes,
    or guarantee semantic factual accuracy.
    """

    issues: list[SceneValidationIssue] = []
    warnings: list[SceneValidationIssue] = []

    try:
        validate_plan_source_refs(
            plan,
            allowed_source_refs,
        )
    except ValueError as exc:
        issues.append(
            SceneValidationIssue(
                code="invalid_source_reference",
                message=str(exc),
            )
        )

    covered_source_refs = {
        ref
        for lesson in plan.lessons
        for ref in lesson.source_refs
    }
    covered_source_refs.update(
        ref
        for lesson in plan.lessons
        for scene in lesson.scenes
        for ref in scene.source_refs
    )
    missing_source_refs = allowed_source_refs - covered_source_refs
    if missing_source_refs:
        issues.append(
            SceneValidationIssue(
                code="incomplete_source_coverage",
                message=(
                    f"The lesson plan omits {len(missing_source_refs)} "
                    "extractable source section(s)."
                ),
            )
        )

    for lesson in plan.lessons:
        _validate_lesson(
            lesson,
            issues,
            warnings,
        )

    return SceneValidationResult(
        is_valid=not issues,
        issues=issues,
        warnings=warnings,
    )
