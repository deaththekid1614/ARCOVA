
from __future__ import annotations

import json
import shutil
import subprocess
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import (
    Assessment,
    Course,
    DocumentExtraction,
    GenerationAttempt,
    GenerationJob,
    GenerationJobEvent,
    Institution,
    Lesson,
    LessonScene,
    Module,
    Question,
    SourceDocument,
    SourceReference,
    utcnow,
)
from app.services.assembly import AssemblyError, AssemblyResult, assemble_lesson_media
from app.services.audio_qa import AudioQaItem, run_audio_qa_for_scenes
from app.services.document_extraction import (
    DocumentExtractionError,
    ExtractedDocument,
    extract_document_from_storage,
)
from app.services.lesson_planning import PlanWarning
from app.services.lesson_planning_orchestrator import plan_lessons
from app.services.lesson_planning_payload import (
    LessonPlanningPayload,
    build_lesson_planning_payload,
)
from app.services.media import get_media_root
from app.services.source_storage import SourceStorageError
from app.services.voice_engine import (
    VoiceEngineError,
    synthesize_scene_voice,
)


ACTIVE_JOB_STATUSES = {
    "received",
    "uploaded",
    "validating",
    "extracting",
    "planning",
    "awaiting_generation",
    "generating_voice_and_visuals",
    "assembling",
    "quality_check",
}

TERMINAL_STATUSES = {"published", "archived", "cancelled"}
REVIEW_READY_STATUSES = {
    "awaiting_review",
    "approved",
    "rejected",
    "needs_regeneration",
}


class GenerationPipelineError(RuntimeError):
    pass


@dataclass
class QualityCheckResult:
    code: str
    passed: bool
    message: str


@dataclass
class BuildDraftResult:
    course: Course
    plan_warnings: list[PlanWarning] = field(default_factory=list)
    audio_qa_items: list[AudioQaItem] = field(default_factory=list)
    assembly_by_lesson: dict[str, dict[str, Any]] = field(default_factory=dict)
    assembly_all_passed: bool = True
    assembly_warnings: list[str] = field(default_factory=list)
    telemetry: dict[str, Any] = field(default_factory=dict)

    # Stage 5B metadata, stored separately from the legacy lesson plan.
    lesson_director_metadata: dict[str, Any] = field(default_factory=dict)


def _get_scene_director_metadata(
    lesson_director_metadata: dict[str, Any],
    *,
    lesson_index: int,
    scene_id: str,
    sequence_index: int,
) -> dict[str, Any] | None:
    """Find the additional Lesson Director metadata for one planned scene.

    The metadata serializer preserves the original lesson index and records
    each scene using scene_id, sequence_index and metadata. Lessons without
    additional scene metadata are intentionally omitted from its output.
    """

    metadata_lessons = lesson_director_metadata.get("lessons", [])

    if not isinstance(metadata_lessons, list):
        return None

    for metadata_lesson in metadata_lessons:
        if not isinstance(metadata_lesson, dict):
            continue

        if metadata_lesson.get("lesson_index") != lesson_index:
            continue

        metadata_scenes = metadata_lesson.get("scenes", [])

        if not isinstance(metadata_scenes, list):
            return None

        for metadata_scene in metadata_scenes:
            if not isinstance(metadata_scene, dict):
                continue

            if (
                metadata_scene.get("scene_id") != scene_id
                or metadata_scene.get("sequence_index") != sequence_index
            ):
                continue

            scene_metadata = metadata_scene.get("metadata")

            if isinstance(scene_metadata, dict) and scene_metadata:
                return scene_metadata

            return None

        return None

    return None


def ensure_main_institution(db: Session) -> Institution:
    inst = db.scalars(
        select(Institution).where(
            Institution.code == settings.MAIN_INSTITUTION_CODE
        )
    ).first()

    if inst is None:
        inst = Institution(
            name=settings.MAIN_INSTITUTION_NAME,
            code=settings.MAIN_INSTITUTION_CODE,
        )
        db.add(inst)
        db.flush()

    return inst


def transition_job_status(
    db: Session,
    job: GenerationJob,
    to_status: str,
    *,
    stage: str | None = None,
    actor_id: uuid.UUID | None = None,
    message: str | None = None,
    payload: dict[str, Any] | None = None,
) -> GenerationJobEvent:
    from_status = job.status
    now = utcnow()

    job.status = to_status

    if stage is not None:
        job.current_stage = stage

    job.updated_at = now

    if to_status == "published":
        job.completed_at = now

    if to_status == "failed" and message:
        job.error_message = message

    event = GenerationJobEvent(
        job_id=job.id,
        from_status=from_status,
        to_status=to_status,
        stage=stage or job.current_stage,
        actor_id=actor_id,
        message=message,
        payload_json=payload,
        created_at=now,
    )

    db.add(event)
    db.flush()

    return event


def create_generation_job(
    db: Session,
    *,
    source_document: SourceDocument,
    actor_id: uuid.UUID | None = None,
) -> GenerationJob:
    job = GenerationJob(
        source_document_id=source_document.id,
        institution_id=source_document.institution_id,
        created_by_id=actor_id or source_document.uploaded_by_id,
        status="received",
        current_stage="received",
        attempt_count=0,
        metadata_json={},
        created_at=utcnow(),
        updated_at=utcnow(),
    )

    db.add(job)
    db.flush()

    transition_job_status(
        db,
        job,
        "uploaded",
        stage="uploaded",
        actor_id=actor_id,
        message="Source module uploaded and job queued.",
    )

    return job


def _write_placeholder_mp4(path: Path, duration_sec: float) -> bool:
    ffmpeg = shutil.which("ffmpeg")

    if not ffmpeg:
        return False

    path.parent.mkdir(parents=True, exist_ok=True)

    if path.is_file() and path.stat().st_size > 0:
        return True

    cmd = [
        ffmpeg,
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"color=c=0x141927:s=640x360:d={max(0.5, duration_sec):.2f}:r=24",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        str(path),
    ]

    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
    )

    return (
        proc.returncode == 0
        and path.is_file()
        and path.stat().st_size > 0
    )


def run_quality_checks(
    db: Session,
    *,
    job: GenerationJob,
    course: Course,
) -> list[QualityCheckResult]:
    checks: list[QualityCheckResult] = []
    media_root = get_media_root()

    source = db.get(SourceDocument, job.source_document_id)

    checks.append(
        QualityCheckResult(
            code="source_present",
            passed=source is not None,
            message=(
                "Source document record exists."
                if source
                else "Source document missing."
            ),
        )
    )

    refs_count = (
        len(
            list(
                db.scalars(
                    select(SourceReference.id).where(
                        SourceReference.source_document_id
                        == job.source_document_id
                    )
                ).all()
            )
        )
        if source
        else 0
    )

    checks.append(
        QualityCheckResult(
            code="source_references",
            passed=refs_count > 0,
            message=f"{refs_count} source reference(s) recorded.",
        )
    )

    lessons = list(
        db.scalars(
            select(Lesson)
            .where(Lesson.course_id == course.id)
            .order_by(Lesson.sequence_index.asc())
        ).all()
    )

    checks.append(
        QualityCheckResult(
            code="lessons_present",
            passed=len(lessons) > 0,
            message=f"{len(lessons)} lesson(s) generated.",
        )
    )

    missing_audio: list[str] = []
    missing_subtitles: list[str] = []
    missing_timings: list[str] = []
    missing_narration: list[str] = []
    total_duration_ms = 0

    for lesson in lessons:
        scenes = list(
            db.scalars(
                select(LessonScene)
                .where(LessonScene.lesson_id == lesson.id)
                .order_by(LessonScene.sequence_index.asc())
            ).all()
        )

        if not scenes:
            missing_narration.append(f"{lesson.title}: no scenes")
            continue

        for scene in scenes:
            if not (scene.narration_text or "").strip():
                missing_narration.append(
                    f"{lesson.title}/{scene.scene_id}"
                )

            if scene.voice_asset_key:
                if not (media_root / scene.voice_asset_key).is_file():
                    missing_audio.append(scene.voice_asset_key)
            else:
                missing_audio.append(
                    f"{lesson.title}/{scene.scene_id}:missing_key"
                )

            if scene.subtitle_asset_key:
                if not (
                    media_root / scene.subtitle_asset_key
                ).is_file():
                    missing_subtitles.append(
                        scene.subtitle_asset_key
                    )
            else:
                missing_subtitles.append(
                    f"{lesson.title}/{scene.scene_id}:missing_key"
                )

            if scene.word_timings_key:
                if not (
                    media_root / scene.word_timings_key
                ).is_file():
                    missing_timings.append(scene.word_timings_key)
            else:
                missing_timings.append(
                    f"{lesson.title}/{scene.scene_id}:missing_key"
                )

            total_duration_ms += int(
                scene.duration_ms or scene.target_duration_ms or 0
            )

    checks.append(
        QualityCheckResult(
            code="scene_narration",
            passed=len(missing_narration) == 0,
            message=(
                "All scenes have narration."
                if not missing_narration
                else f"Missing narration: {missing_narration[:3]}"
            ),
        )
    )

    checks.append(
        QualityCheckResult(
            code="audio_assets",
            passed=len(missing_audio) == 0,
            message=(
                "All audio assets exist."
                if not missing_audio
                else f"Missing audio: {missing_audio[:3]}"
            ),
        )
    )

    checks.append(
        QualityCheckResult(
            code="subtitle_assets",
            passed=len(missing_subtitles) == 0,
            message=(
                "All subtitle assets exist."
                if not missing_subtitles
                else f"Missing subtitles: {missing_subtitles[:3]}"
            ),
        )
    )

    checks.append(
        QualityCheckResult(
            code="word_timings_assets",
            passed=len(missing_timings) == 0,
            message=(
                "All word timing files exist."
                if not missing_timings
                else f"Missing timings: {missing_timings[:3]}"
            ),
        )
    )

    checks.append(
        QualityCheckResult(
            code="duration_positive",
            passed=total_duration_ms > 0,
            message=f"Total lesson duration {total_duration_ms} ms.",
        )
    )

    assessment_issues: list[str] = []

    for lesson in lessons:
        assessments = list(
            db.scalars(
                select(Assessment).where(
                    Assessment.lesson_id == lesson.id
                )
            ).all()
        )

        if not assessments:
            assessment_issues.append(
                f"{lesson.title}: no assessment"
            )
            continue

        for assessment in assessments:
            questions = list(
                db.scalars(
                    select(Question).where(
                        Question.assessment_id == assessment.id
                    )
                ).all()
            )

            if not questions:
                assessment_issues.append(
                    f"{assessment.title}: no questions"
                )

            for question in questions:
                if (
                    not (question.prompt or "").strip()
                    or not (question.correct_answer or "").strip()
                ):
                    assessment_issues.append(
                        f"{assessment.title}: invalid question"
                    )

    checks.append(
        QualityCheckResult(
            code="assessments_valid",
            passed=len(assessment_issues) == 0,
            message=(
                "All lessons have valid assessments."
                if not assessment_issues
                else f"Assessment issues: {assessment_issues[:3]}"
            ),
        )
    )

    return checks


def _clear_draft_course(db: Session, course: Course) -> None:
    assessments = list(
        db.scalars(
            select(Assessment).where(
                Assessment.course_id == course.id
            )
        ).all()
    )

    for assessment in assessments:
        db.delete(assessment)

    db.flush()

    lessons = list(
        db.scalars(
            select(Lesson).where(
                Lesson.course_id == course.id
            )
        ).all()
    )

    for lesson in lessons:
        scenes = list(
            db.scalars(
                select(LessonScene).where(
                    LessonScene.lesson_id == lesson.id
                )
            ).all()
        )

        for scene in scenes:
            db.delete(scene)

        db.flush()
        db.delete(lesson)

    db.flush()

    modules = list(
        db.scalars(
            select(Module).where(
                Module.course_id == course.id
            )
        ).all()
    )

    for module in modules:
        db.delete(module)

    db.flush()


def _resolve_institution(
    db: Session,
    source: SourceDocument,
) -> Institution:
    if source.institution_id:
        inst = db.get(
            Institution,
            source.institution_id,
        )

        if inst is not None:
            return inst

    inst = ensure_main_institution(db)
    source.institution_id = inst.id

    return inst


def _build_draft_course(
    db: Session,
    *,
    job: GenerationJob,
    source: SourceDocument,
    extraction: DocumentExtraction,
) -> BuildDraftResult:
    institution = _resolve_institution(db, source)

    course: Course | None = (
        db.get(Course, job.course_id)
        if job.course_id
        else None
    )

    if course is not None and course.status == "published":
        raise GenerationPipelineError(
            "Cannot regenerate a published course."
        )

    if course is None:
        course = Course(
            institution_id=institution.id,
            title=source.module_title,
            description=(
                f"Generated from source document "
                f"'{source.original_filename}'."
            ),
            status="draft",
            created_at=utcnow(),
            updated_at=utcnow(),
        )

        db.add(course)
        db.flush()

        job.course_id = course.id
        source.course_id = course.id

    else:
        _clear_draft_course(db, course)

        course.title = source.module_title
        course.description = (
            f"Regenerated from source document "
            f"'{source.original_filename}'."
        )
        course.institution_id = institution.id
        course.updated_at = utcnow()

    # ---------------------------------------------------------
    # STAGE 5B: AI LESSON PLANNING
    # ---------------------------------------------------------

    planning_outcome = plan_lessons(
        extraction,
        max_lessons=6,
        voice_profile="alby_default",
        xp_reward=10,
    )

    planning_payload: LessonPlanningPayload = (
        build_lesson_planning_payload(planning_outcome)
    )

    # Keep the legacy plan interface for all existing pipeline stages.
    plan = planning_payload.legacy_plan

    # Preserve the additional AI metadata separately.
    lesson_director_metadata = (
        planning_payload.metadata_as_dict()
    )

    # ---------------------------------------------------------
    # EXISTING COURSE GENERATION
    # ---------------------------------------------------------

    module = Module(
        course_id=course.id,
        title=source.subject or "Generated Module",
        sequence_index=1,
    )

    db.add(module)
    db.flush()

    media_root = get_media_root()
    media_root.mkdir(
        parents=True,
        exist_ok=True,
    )

    all_audio_qa: list[AudioQaItem] = []
    assembly_by_lesson: dict[str, dict[str, Any]] = {}
    assembly_warnings: list[str] = []
    assembly_all_passed = True

    cache_hits = 0
    cache_misses = 0
    total_audio_ms = 0
    scene_count = 0
    estimated_cost_total = 0.0

    for l_idx, planned in enumerate(
        plan.lessons,
        start=1,
    ):
        lesson_key = (
            f"gen_{course.id.hex[:8]}_{l_idx:02d}"
        )

        lesson = Lesson(
            course_id=course.id,
            module_id=module.id,
            title=planned.title,
            summary=planned.summary,
            sequence_index=l_idx,
            target_duration_ms=0,
            learning_objective=planned.learning_objective,
            worked_example=planned.worked_example,
            recap_text=planned.recap_text,
            xp_reward=planned.xp_reward,
            created_at=utcnow(),
        )

        db.add(lesson)
        db.flush()

        lesson_total_ms = 0
        qa_scene_dicts: list[dict[str, Any]] = []
        assembly_scene_dicts: list[dict[str, Any]] = []

        for s_idx, planned_scene in enumerate(
            planned.scenes,
            start=1,
        ):
            try:
                voice_res = synthesize_scene_voice(
                    lesson_key=lesson_key,
                    scene_id=planned_scene.scene_id,
                    sequence_index=s_idx,
                    narration_text=planned_scene.narration_text,
                    voice_profile=planned_scene.voice_profile,
                    language=source.language or "en",
                )

            except VoiceEngineError as exc:
                raise GenerationPipelineError(
                    f"Voice synthesis failed for "
                    f"{lesson_key}/{planned_scene.scene_id}: {exc}"
                ) from exc

            if voice_res.cached:
                cache_hits += 1
            else:
                cache_misses += 1

            estimated_cost_total += float(
                voice_res.estimated_cost_usd or 0.0
            )

            visual_key = (
                f"video/{lesson_key}/{planned_scene.scene_id}.mp4"
            )

            visual_ok = _write_placeholder_mp4(
                media_root / visual_key,
                duration_sec=voice_res.duration_ms / 1000.0,
            )

            # Stage 5B: match metadata to the original planned lesson
            # and scene before persisting the LessonScene database row.
            scene_director_metadata = (
                _get_scene_director_metadata(
                    lesson_director_metadata,
                    lesson_index=l_idx,
                    scene_id=planned_scene.scene_id,
                    sequence_index=s_idx,
                )
            )

            scene_row = LessonScene(
                lesson_id=lesson.id,
                scene_id=planned_scene.scene_id,
                sequence_index=s_idx,
                narration_text=planned_scene.narration_text,
                target_duration_ms=voice_res.duration_ms,
                duration_ms=voice_res.duration_ms,
                voice_asset_key=voice_res.voice_asset_key,
                visual_asset_key=(
                    visual_key if visual_ok else None
                ),
                subtitle_asset_key=voice_res.subtitle_asset_key,
                word_timings_key=voice_res.word_timings_key,
                source_refs_json=planned_scene.source_refs,
                director_metadata_json=scene_director_metadata,
            )

            db.add(scene_row)

            lesson_total_ms += voice_res.duration_ms
            total_audio_ms += voice_res.duration_ms
            scene_count += 1

            qa_scene_dicts.append(
                {
                    "scene_id": planned_scene.scene_id,
                    "voice_asset_key": voice_res.voice_asset_key,
                    "subtitle_asset_key": voice_res.subtitle_asset_key,
                    "word_timings_key": voice_res.word_timings_key,
                    "playback_asset_key": voice_res.playback_asset_key,
                    "duration_ms": voice_res.duration_ms,
                }
            )

            assembly_scene_dicts.append(
                {
                    "scene_id": planned_scene.scene_id,
                    "sequence_index": s_idx,
                    "voice_asset_key": voice_res.voice_asset_key,
                    "visual_asset_key": (
                        visual_key if visual_ok else None
                    ),
                    "subtitle_asset_key": voice_res.subtitle_asset_key,
                    "duration_ms": voice_res.duration_ms,
                }
            )

            if s_idx == 1:
                lesson.audio_asset_key = (
                    voice_res.voice_asset_key
                )
                lesson.subtitle_asset_key = (
                    voice_res.subtitle_asset_key
                )
                lesson.video_asset_key = (
                    visual_key if visual_ok else None
                )

        lesson.target_duration_ms = lesson_total_ms
        db.flush()

        qa_report = run_audio_qa_for_scenes(
            lesson_key=lesson_key,
            scenes=qa_scene_dicts,
            normalize=True,
            refresh_playback=True,
        )

        all_audio_qa.extend(qa_report.items)

        try:
            assembly_result: AssemblyResult = assemble_lesson_media(
                lesson_key=lesson_key,
                scenes=assembly_scene_dicts,
            )

            assembly_by_lesson[lesson_key] = (
                assembly_result.to_dict()
            )

            for warning in assembly_result.warnings:
                assembly_warnings.append(
                    f"{lesson_key}: {warning}"
                )

        except AssemblyError as exc:
            assembly_all_passed = False

            assembly_by_lesson[lesson_key] = {
                "error": str(exc),
                "policy": "failed",
            }

            assembly_warnings.append(
                f"{lesson_key}: {exc}"
            )

        if planned.assessment is not None:
            assessment = Assessment(
                course_id=course.id,
                lesson_id=lesson.id,
                title=planned.assessment.title,
                max_score=planned.assessment.max_score,
            )

            db.add(assessment)
            db.flush()

            for question in planned.assessment.questions:
                db.add(
                    Question(
                        assessment_id=assessment.id,
                        sequence_index=question.sequence_index,
                        prompt=question.prompt,
                        question_type="short_answer",
                        correct_answer=question.correct_answer,
                        points=question.points,
                        hint=question.hint,
                        explanation=question.explanation,
                    )
                )

    db.flush()

    audio_qa_all_passed = all(
        item.passed for item in all_audio_qa
    )

    if not audio_qa_all_passed:
        assembly_all_passed = False

    telemetry = {
        "provider": settings.AI_VOICE_PROVIDER,
        "lesson_count": len(plan.lessons),
        "scene_count": scene_count,
        "total_audio_ms": total_audio_ms,
        "cache_hits": cache_hits,
        "cache_misses": cache_misses,
        "estimated_cost_usd": round(
            estimated_cost_total,
            6,
        ),
        "plan_warning_count": len(plan.warnings),
        "audio_qa_passed": audio_qa_all_passed,
        "assembly_passed": assembly_all_passed,

        # Stage 5B planning diagnostics.
        "lesson_director_used_ai": planning_payload.used_ai,
        "lesson_director_used_fallback": (
            planning_payload.used_fallback
        ),
        "lesson_director_metadata_available": bool(
            lesson_director_metadata.get("lessons")
        ),
        "lesson_director_warning_count": len(
            planning_payload.warnings
        ),
    }

    return BuildDraftResult(
        course=course,
        plan_warnings=plan.warnings,
        audio_qa_items=all_audio_qa,
        assembly_by_lesson=assembly_by_lesson,
        assembly_all_passed=assembly_all_passed,
        assembly_warnings=assembly_warnings,
        telemetry=telemetry,
        lesson_director_metadata=lesson_director_metadata,
    )


def run_generation_job_in_session(
    db: Session,
    job: GenerationJob,
    *,
    actor_id: uuid.UUID | None = None,
) -> GenerationJob:
    if job.status in TERMINAL_STATUSES:
        raise GenerationPipelineError(
            f"Job is already terminal: {job.status}"
        )

    if job.status == "awaiting_review" and job.course_id:
        return job

    source = db.get(
        SourceDocument,
        job.source_document_id,
    )

    if source is None:
        transition_job_status(
            db,
            job,
            "failed",
            stage="failed",
            actor_id=actor_id,
            message="Source document not found.",
        )

        db.commit()
        return job

    job.attempt_count = (job.attempt_count or 0) + 1
    job.started_at = utcnow()
    job.error_message = None

    attempt = GenerationAttempt(
        job_id=job.id,
        attempt_number=job.attempt_count,
        stage="pipeline",
        status="running",
        started_at=utcnow(),
    )

    db.add(attempt)
    db.flush()

    try:
        transition_job_status(
            db,
            job,
            "validating",
            stage="validating",
            actor_id=actor_id,
            message="Validating source document.",
        )

        if not source.storage_key:
            raise GenerationPipelineError(
                "Source document has no storage key."
            )

        transition_job_status(
            db,
            job,
            "extracting",
            stage="extracting",
            actor_id=actor_id,
            message="Extracting text and structure.",
        )

        extraction = db.scalars(
            select(DocumentExtraction)
            .where(
                DocumentExtraction.source_document_id == source.id
            )
            .order_by(
                DocumentExtraction.created_at.desc()
            )
        ).first()

        if extraction is None or not extraction.structure_json:
            extracted: ExtractedDocument = (
                extract_document_from_storage(
                    source.file_type,
                    source.storage_key,
                )
            )

            extraction = DocumentExtraction(
                source_document_id=source.id,
                status="completed",
                raw_text=extracted.raw_text,
                structure_json=extracted.structure_json,
                page_count=extracted.page_count,
                slide_count=extracted.slide_count,
            )

            db.add(extraction)
            db.flush()

            existing_refs = set(
                db.scalars(
                    select(SourceReference.ref_label).where(
                        SourceReference.source_document_id
                        == source.id
                    )
                ).all()
            )

            for ref in extracted.references:
                if ref.ref_label in existing_refs:
                    continue

                db.add(
                    SourceReference(
                        source_document_id=source.id,
                        extraction_id=extraction.id,
                        ref_type=ref.ref_type,
                        ref_label=ref.ref_label,
                        excerpt=ref.excerpt,
                        sequence_index=ref.sequence_index,
                    )
                )

            db.flush()

        source.status = "extracted"
        db.flush()

        transition_job_status(
            db,
            job,
            "planning",
            stage="planning",
            actor_id=actor_id,
            message=(
                "Planning grounded modules, lessons and scenes."
            ),
        )

        transition_job_status(
            db,
            job,
            "awaiting_generation",
            stage="awaiting_generation",
            actor_id=actor_id,
            message="Synthesizing scenes and draft course.",
        )

        transition_job_status(
            db,
            job,
            "generating_voice_and_visuals",
            stage="generating_voice_and_visuals",
            actor_id=actor_id,
            message=(
                "Synthesizing voice audio, timings, "
                "subtitles and visuals."
            ),
        )

        transition_job_status(
            db,
            job,
            "assembling",
            stage="assembling",
            actor_id=actor_id,
            message=(
                "Assembling lesson media with audio authority."
            ),
        )

        build_result = _build_draft_course(
            db,
            job=job,
            source=source,
            extraction=extraction,
        )

        course = build_result.course

        transition_job_status(
            db,
            job,
            "quality_check",
            stage="quality_check",
            actor_id=actor_id,
            message=(
                "Running automated quality and audio checks."
            ),
        )

        checks = run_quality_checks(
            db,
            job=job,
            course=course,
        )

        checks.append(
            QualityCheckResult(
                code="audio_qa_passed",
                passed=all(
                    item.passed
                    for item in build_result.audio_qa_items
                ),
                message=(
                    f"Audio QA items: "
                    f"{len(build_result.audio_qa_items)}, failed: "
                    f"{sum(1 for item in build_result.audio_qa_items if not item.passed)}"
                ),
            )
        )

        checks.append(
            QualityCheckResult(
                code="assembly_passed",
                passed=build_result.assembly_all_passed,
                message=(
                    "All lessons assembled."
                    if build_result.assembly_all_passed
                    else (
                        f"Assembly warnings: "
                        f"{build_result.assembly_warnings[:2]}"
                    )
                ),
            )
        )

        failed_checks = [
            check for check in checks
            if not check.passed
        ]

        meta = dict(job.metadata_json or {})

        meta["quality_checks"] = [
            {
                "code": check.code,
                "passed": check.passed,
                "message": check.message,
            }
            for check in checks
        ]

        meta["audio_qa"] = [
            item.to_dict()
            for item in build_result.audio_qa_items
        ]

        meta["assembly"] = {
            "policy": settings.ASSEMBLY_SYNC_POLICY,
            "all_passed": build_result.assembly_all_passed,
            "lessons": build_result.assembly_by_lesson,
            "warnings": build_result.assembly_warnings,
        }

        meta["telemetry"] = build_result.telemetry

        meta["plan_warnings"] = [
            warning.to_dict()
            for warning in build_result.plan_warnings
        ]

        # -----------------------------------------------------
        # STAGE 5B: PERSIST AI LESSON DIRECTOR METADATA
        # -----------------------------------------------------

        meta["lesson_director"] = {
            "metadata_version": (
                build_result.lesson_director_metadata.get(
                    "metadata_version",
                    "1.0",
                )
            ),
            "contract_version": (
                build_result.lesson_director_metadata.get(
                    "contract_version"
                )
            ),
            "lessons": (
                build_result.lesson_director_metadata.get(
                    "lessons",
                    [],
                )
            ),
            "used_ai": build_result.telemetry.get(
                "lesson_director_used_ai",
                False,
            ),
            "used_fallback": build_result.telemetry.get(
                "lesson_director_used_fallback",
                False,
            ),
        }

        job.metadata_json = meta
        db.flush()

        if failed_checks:
            reasons = "; ".join(
                f"{check.code}: {check.message}"
                for check in failed_checks
            )

            attempt.status = "failed"
            attempt.error_message = reasons
            attempt.finished_at = utcnow()

            transition_job_status(
                db,
                job,
                "failed",
                stage="quality_check",
                actor_id=actor_id,
                message=f"Quality checks failed: {reasons}",
                payload={
                    "failed_checks": [
                        check.code
                        for check in failed_checks
                    ]
                },
            )

            db.commit()
            db.refresh(job)

            return job

        attempt.status = "completed"
        attempt.finished_at = utcnow()

        transition_job_status(
            db,
            job,
            "awaiting_review",
            stage="awaiting_review",
            actor_id=actor_id,
            message=(
                "Generation complete; ready for human review."
            ),
            payload={
                "course_id": str(course.id),
                "lesson_count": build_result.telemetry.get(
                    "lesson_count",
                    0,
                ),
                "scene_count": build_result.telemetry.get(
                    "scene_count",
                    0,
                ),
            },
        )

        source.status = "processed"

        db.commit()
        db.refresh(job)

        return job

    except Exception as exc:
        attempt.status = "failed"
        attempt.error_message = str(exc)
        attempt.finished_at = utcnow()

        transition_job_status(
            db,
            job,
            "failed",
            stage="failed",
            actor_id=actor_id,
            message=f"Pipeline failed: {exc}",
        )

        db.commit()
        db.refresh(job)

        return job


def run_generation_job(
    job_id: uuid.UUID,
    actor_id: uuid.UUID | None = None,
) -> None:
    from app.db.session import SessionLocal

    db = SessionLocal()

    try:
        job = db.get(
            GenerationJob,
            job_id,
        )

        if job is None:
            return

        run_generation_job_in_session(
            db,
            job,
            actor_id=actor_id,
        )

    finally:
        db.close()


def resume_stuck_jobs() -> int:
    from app.db.session import SessionLocal

    db = SessionLocal()
    count = 0

    try:
        stuck = list(
            db.scalars(
                select(GenerationJob)
                .where(
                    GenerationJob.status.in_(
                        list(ACTIVE_JOB_STATUSES)
                    )
                )
                .order_by(
                    GenerationJob.created_at.asc()
                )
            ).all()
        )

        for job in stuck:
            try:
                run_generation_job_in_session(
                    db,
                    job,
                    actor_id=job.created_by_id,
                )
                count += 1

            except Exception:
                continue

        return count

    finally:
        db.close()


def retry_generation_job(
    db: Session,
    job: GenerationJob,
    *,
    actor_id: uuid.UUID | None = None,
) -> GenerationJob:
    if job.status not in {
        "failed",
        "needs_regeneration",
        "rejected",
    }:
        raise GenerationPipelineError(
            f"Job cannot be retried from status '{job.status}'."
        )

    job.error_message = None

    transition_job_status(
        db,
        job,
        "received",
        stage="retry_requested",
        actor_id=actor_id,
        message="Retry requested.",
    )

    db.commit()

    return job


def regenerate_scene_audio_in_session(
    db: Session,
    scene_row_id: uuid.UUID,
    *,
    narration_text: str | None = None,
) -> tuple[LessonScene, list[AudioQaItem]]:
    scene = db.get(
        LessonScene,
        scene_row_id,
    )

    if scene is None:
        raise GenerationPipelineError(
            "Lesson scene not found"
        )

    if narration_text is not None:
        cleaned = narration_text.strip()

        if not cleaned:
            raise GenerationPipelineError(
                "narration_text cannot be empty"
            )

        scene.narration_text = cleaned

    lesson = db.get(
        Lesson,
        scene.lesson_id,
    )

    if lesson is None:
        raise GenerationPipelineError(
            "Parent lesson not found"
        )

    lesson_key = None

    if scene.voice_asset_key and "/" in scene.voice_asset_key:
        parts = scene.voice_asset_key.split("/")

        if len(parts) >= 2:
            lesson_key = parts[1]

    if not lesson_key:
        lesson_key = f"lesson_{lesson.id.hex[:8]}"

    voice_res = synthesize_scene_voice(
        lesson_key=lesson_key,
        scene_id=scene.scene_id,
        sequence_index=scene.sequence_index,
        narration_text=scene.narration_text,
        force_regenerate=True,
    )

    media_root = get_media_root()

    visual_key = (
        scene.visual_asset_key
        or f"video/{lesson_key}/{scene.scene_id}.mp4"
    )

    visual_ok = _write_placeholder_mp4(
        media_root / visual_key,
        duration_sec=voice_res.duration_ms / 1000.0,
    )

    scene.duration_ms = voice_res.duration_ms
    scene.target_duration_ms = voice_res.duration_ms
    scene.voice_asset_key = voice_res.voice_asset_key
    scene.subtitle_asset_key = voice_res.subtitle_asset_key
    scene.word_timings_key = voice_res.word_timings_key

    if visual_ok:
        scene.visual_asset_key = visual_key

    all_scenes = list(
        db.scalars(
            select(LessonScene).where(
                LessonScene.lesson_id == lesson.id
            )
        ).all()
    )

    total_ms = sum(
        int(
            item.duration_ms
            or item.target_duration_ms
            or 0
        )
        for item in all_scenes
    )

    lesson.target_duration_ms = total_ms

    if scene.sequence_index == 1 or not lesson.audio_asset_key:
        lesson.audio_asset_key = scene.voice_asset_key
        lesson.subtitle_asset_key = scene.subtitle_asset_key
        lesson.video_asset_key = scene.visual_asset_key

    qa_report = run_audio_qa_for_scenes(
        lesson_key=lesson_key,
        scenes=[
            {
                "scene_id": scene.scene_id,
                "voice_asset_key": scene.voice_asset_key,
                "subtitle_asset_key": scene.subtitle_asset_key,
                "word_timings_key": scene.word_timings_key,
                "playback_asset_key": voice_res.playback_asset_key,
                "duration_ms": scene.duration_ms,
            }
        ],
        normalize=True,
        refresh_playback=True,
    )

    db.flush()

    return scene, qa_report.items
