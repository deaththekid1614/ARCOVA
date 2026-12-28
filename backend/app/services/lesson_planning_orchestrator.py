
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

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
from app.services.visual_director import create_visual_storyboards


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
    visual_storyboards: list[dict[str, Any]] = field(default_factory=list)
    visual_director_used_ai: bool = False
    visual_director_used_fallback: bool = False


class _VideoPlanningState(TypedDict, total=False):
    extraction: Any
    context: Any
    provider: TextProvider | None
    lesson_provider: TextProvider | None
    visual_provider: TextProvider | None
    max_lessons: int
    voice_profile: str
    xp_reward: int
    outcome: LessonPlanningOutcome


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


def plan_video_generation(
    extraction: Any,
    *,
    context: LessonDirectorContext | dict[str, Any] | None = None,
    provider: TextProvider | None = None,
    lesson_provider: TextProvider | None = None,
    visual_provider: TextProvider | None = None,
    max_lessons: int = 6,
    voice_profile: str = "alby_default",
    xp_reward: int = 10,
) -> LessonPlanningOutcome:
    """Run the lesson and visual director roles through a small LangGraph.

    The existing generation pipeline remains the owner of media rendering,
    database writes, job status, and retries. This graph coordinates only the
    two planning roles and has no persistent checkpointer.
    """

    def lesson_director_node(state: _VideoPlanningState) -> dict[str, Any]:
        outcome = plan_lessons(
            state["extraction"],
            context=state.get("context"),
            provider=state.get("lesson_provider") or state.get("provider"),
            max_lessons=state.get("max_lessons", 6),
            voice_profile=state.get("voice_profile", "alby_default"),
            xp_reward=state.get("xp_reward", 10),
        )
        return {"outcome": outcome}

    def visual_director_node(state: _VideoPlanningState) -> dict[str, Any]:
        outcome = state["outcome"]
        normalized_context = state.get("context") or {}
        if isinstance(normalized_context, LessonDirectorContext):
            subject = normalized_context.subject
        elif isinstance(normalized_context, dict):
            subject = normalized_context.get("subject")
        else:
            subject = None
        visual_result = create_visual_storyboards(
            outcome.legacy_plan,
            provider=state.get("visual_provider") or state.get("provider"),
            subject=subject,
        )
        outcome.visual_storyboards = visual_result.storyboards
        outcome.visual_director_used_ai = visual_result.used_ai
        outcome.visual_director_used_fallback = visual_result.used_fallback
        outcome.warnings.extend(visual_result.warnings)
        return {"outcome": outcome}

    graph_builder = StateGraph(_VideoPlanningState)
    graph_builder.add_node("lesson_director", lesson_director_node)
    graph_builder.add_node("visual_director", visual_director_node)
    graph_builder.add_edge(START, "lesson_director")
    graph_builder.add_edge("lesson_director", "visual_director")
    graph_builder.add_edge("visual_director", END)
    graph = graph_builder.compile()
    result = graph.invoke({
        "extraction": extraction,
        "context": context,
        "provider": provider,
        "lesson_provider": lesson_provider,
        "visual_provider": visual_provider,
        "max_lessons": max_lessons,
        "voice_profile": voice_profile,
        "xp_reward": xp_reward,
    })
    return result["outcome"]
