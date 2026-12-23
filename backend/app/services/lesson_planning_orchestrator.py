
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.services.lesson_director import (
    AILessonDirector,
    LessonDirectorResult,
    _build_source_sections,
)
from app.services.lesson_plan_adapter import convert_ai_plan_to_legacy
from app.services.lesson_plan_schema import (
    LessonDirectorContext,
    LessonDirectorRequest,
    LessonPlanOutput,
)
from app.services.lesson_planning import (
    LessonPlanResult,
    plan_lessons_from_extraction,
)
from app.services.scene_validation import (
    SceneValidationResult,
    validate_lesson_plan,
)
from app.services.text_provider import TextProvider


@dataclass
class LessonPlanningOutcome:
    """Combined output for ARCOVA's existing pipeline and Stage 5B."""

    legacy_plan: LessonPlanResult
    ai_plan: LessonPlanOutput | None = None
    director_result: LessonDirectorResult | None = None
    validation_result: SceneValidationResult | None = None
    used_ai: bool = False
    used_fallback: bool = False
    warnings: list[str] = field(default_factory=list)


def plan_lessons(
    extraction: Any,
    *,
    context: LessonDirectorContext | dict[str, Any] | None = None,
    provider: TextProvider | None = None,
    max_lessons: int = 6,
    voice_profile: str = "alby_default",
    xp_reward: int = 10,
) -> LessonPlanningOutcome:
    """Generate, validate and adapt a lesson plan for ARCOVA."""

    director = AILessonDirector(provider=provider)

    director_result = director.create_lesson_plan(
        extraction,
        context=context,
        max_lessons=max_lessons,
        voice_profile=voice_profile,
        xp_reward=xp_reward,
    )

    warnings = list(director_result.warnings)

    if director_result.used_fallback:
        if director_result.fallback_plan is None:
            raise RuntimeError(
                "Both AI generation and deterministic fallback failed."
            )

        return LessonPlanningOutcome(
            legacy_plan=director_result.fallback_plan,
            director_result=director_result,
            used_ai=False,
            used_fallback=True,
            warnings=warnings,
        )

    ai_plan = director_result.plan

    if ai_plan is None:
        raise RuntimeError(
            "The Lesson Director returned neither an AI plan nor a fallback."
        )

    normalized_context = (
        context
        if isinstance(context, LessonDirectorContext)
        else LessonDirectorContext.model_validate(context or {})
    )

    request = LessonDirectorRequest(
        context=normalized_context,
        max_lessons=max_lessons,
        voice_profile=voice_profile,
        xp_reward=xp_reward,
        source_sections=_build_source_sections(extraction),
    )

    allowed_source_refs = {
        section.ref_label for section in request.source_sections
    }

    validation_result = validate_lesson_plan(
        ai_plan,
        allowed_source_refs,
    )

    if not validation_result.is_valid:
        warnings.extend(
            f"Scene validation: {issue.code}: {issue.message}"
            for issue in validation_result.issues
        )

        fallback_plan = plan_lessons_from_extraction(
            extraction,
            max_lessons=max_lessons,
            voice_profile=voice_profile,
            xp_reward=xp_reward,
        )

        return LessonPlanningOutcome(
            legacy_plan=fallback_plan,
            ai_plan=ai_plan,
            director_result=director_result,
            validation_result=validation_result,
            used_ai=False,
            used_fallback=True,
            warnings=warnings,
        )

    warnings.extend(
        f"Scene validation warning: {warning.code}: {warning.message}"
        for warning in validation_result.warnings
    )

    legacy_plan = convert_ai_plan_to_legacy(
        ai_plan,
        request,
    )

    return LessonPlanningOutcome(
        legacy_plan=legacy_plan,
        ai_plan=ai_plan,
        director_result=director_result,
        validation_result=validation_result,
        used_ai=True,
        used_fallback=False,
        warnings=warnings,
    )
