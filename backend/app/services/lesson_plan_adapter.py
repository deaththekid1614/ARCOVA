
from __future__ import annotations

from app.services.lesson_plan_schema import (
    LessonDirectorRequest,
    LessonPlanOutput,
)
from app.services.lesson_planning import (
    LessonPlanResult,
    PlannedAssessment,
    PlannedLesson,
    PlannedQuestion,
    PlannedScene,
)


def convert_ai_plan_to_legacy(
    plan: LessonPlanOutput,
    request: LessonDirectorRequest,
) -> LessonPlanResult:
    """
    Convert the validated Stage 5B AI plan into ARCOVA's existing
    lesson-planning dataclasses.

    This preserves compatibility with the existing generation pipeline.
    AI-only metadata such as visual specifications and key terms remains
    available in the original LessonPlanOutput, not in legacy dataclasses.
    """

    lessons: list[PlannedLesson] = []

    for lesson_output in plan.lessons:
        scenes: list[PlannedScene] = []

        for scene_output in lesson_output.scenes:
            scenes.append(
                PlannedScene(
                    scene_id=f"scene_{scene_output.sequence_index}",
                    sequence_index=scene_output.sequence_index,
                    narration_text=scene_output.narration_text,
                    voice_profile=request.voice_profile,
                    source_refs=list(scene_output.source_refs),
                )
            )

        assessment = None

        if lesson_output.assessment is not None:
            questions = [
                PlannedQuestion(
                    sequence_index=question.sequence_index,
                    prompt=question.prompt,
                    correct_answer=question.correct_answer,
                    points=question.points,
                    hint=question.hint,
                    explanation=question.explanation,
                    source_ref=question.source_ref,
                )
                for question in lesson_output.assessment.questions
            ]

            assessment = PlannedAssessment(
                title=lesson_output.assessment.title,
                max_score=lesson_output.assessment.max_score,
                questions=questions,
            )

        lessons.append(
            PlannedLesson(
                title=lesson_output.title,
                summary=lesson_output.summary,
                learning_objective=lesson_output.learning_objective,
                worked_example=lesson_output.worked_example,
                recap_text=lesson_output.recap_text,
                xp_reward=request.xp_reward,
                source_refs=list(lesson_output.source_refs),
                scenes=scenes,
                assessment=assessment,
            )
        )

    return LessonPlanResult(
        contract_version="1.0",
        lessons=lessons,
        warnings=[],
    )
