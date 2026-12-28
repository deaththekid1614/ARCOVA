
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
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
from app.services.asset_storage import AssetStorageError, get_asset_storage
from app.services.audio_qa import AudioQaItem, run_audio_qa_for_scenes
from app.services.document_extraction import (
    ExtractedDocument,
    extract_document_from_storage,
)
from app.services.lesson_planning import PlanWarning
from app.services.lesson_planning_orchestrator import plan_video_generation
from app.services.lesson_planning_payload import (
    LessonPlanningPayload,
    build_lesson_planning_payload,
)
from app.services.media import get_media_root, upload_media_asset
from app.services.visual_engine import (
    VisualEngineError,
    fallback_visual_spec,
    render_scene_visual,
)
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
    voice_qa_issues: list[str] = field(default_factory=list)
    assembly_by_lesson: dict[str, dict[str, Any]] = field(default_factory=dict)
    assembly_all_passed: bool = True
    assembly_warnings: list[str] = field(default_factory=list)
    telemetry: dict[str, Any] = field(default_factory=dict)

    # Stage 5B metadata, stored separately from the legacy lesson plan.
    lesson_director_metadata: dict[str, Any] = field(default_factory=dict)


def _persist_generated_media_to_object_storage(
    db: Session,
    *,
    course: Course,
    assembly_by_lesson: dict[str, dict[str, Any]],
) -> int:
    """Upload QA-passed draft assets when durable S3 storage is enabled."""
    storage = get_asset_storage()
    if storage is None:
        return 0

    assets: set[str] = set()
    lessons = list(
        db.scalars(select(Lesson).where(Lesson.course_id == course.id)).all()
    )
    for lesson in lessons:
        for key in (
            lesson.audio_asset_key,
            lesson.video_asset_key,
            lesson.subtitle_asset_key,
        ):
            if key:
                assets.add(key)
        scenes = list(
            db.scalars(
                select(LessonScene).where(LessonScene.lesson_id == lesson.id)
            ).all()
        )
        for scene in scenes:
            for key in (
                scene.voice_asset_key,
                scene.visual_asset_key,
                scene.subtitle_asset_key,
                scene.word_timings_key,
            ):
                if key:
                    assets.add(key)
            if scene.voice_asset_key and scene.voice_asset_key.lower().endswith(".wav"):
                assets.add(scene.voice_asset_key[:-4] + ".mp3")

    for assembly in assembly_by_lesson.values():
        for key in (
            assembly.get("assembled_audio_key"),
            assembly.get("assembled_video_key"),
            assembly.get("assembled_subtitle_key"),
            assembly.get("assembled_srt_key"),
        ):
            if key:
                assets.add(str(key))
        for scene_result in assembly.get("scenes", []):
            key = scene_result.get("assembled_video_key")
            if key:
                assets.add(str(key))

    uploaded = 0
    for key in sorted(assets):
        if upload_media_asset(key):
            uploaded += 1
    return uploaded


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


def _get_visual_storyboard(
    metadata: dict[str, Any],
    *,
    lesson_index: int,
    sequence_index: int,
) -> tuple[str | None, dict[str, str] | None, list[dict[str, Any]]]:
    director = metadata.get("visual_director", {})
    lessons = director.get("lessons", []) if isinstance(director, dict) else []
    if not isinstance(lessons, list):
        return None, None, []
    for lesson in lessons:
        if not isinstance(lesson, dict) or lesson.get("lesson_index") != lesson_index:
            continue
        style = lesson.get("style_id")
        style_id = style if isinstance(style, str) else None
        scenes = lesson.get("scenes", [])
        if not isinstance(scenes, list):
            return style_id, None, []
        for scene in scenes:
            if isinstance(scene, dict) and scene.get("sequence_index") == sequence_index:
                beats = scene.get("beats", [])
                scene_style = scene.get("style_id")
                palette = scene.get("palette")
                return (
                    scene_style if isinstance(scene_style, str) else style_id,
                    palette if isinstance(palette, dict) else None,
                    beats if isinstance(beats, list) else [],
                )
        return style_id, None, []
    return None, None, []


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
    missing_visuals: list[str] = []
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

            if scene.visual_asset_key:
                visual_path = media_root / scene.visual_asset_key
                if not visual_path.is_file() or visual_path.stat().st_size <= 0:
                    missing_visuals.append(scene.visual_asset_key)
            else:
                missing_visuals.append(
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
            code="scene_visual_assets",
            passed=len(missing_visuals) == 0,
            message=(
                "All scene visual assets exist."
                if not missing_visuals
                else f"Missing scene visuals: {missing_visuals[:3]}"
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
    pipeline_started = time.perf_counter()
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

    planning_started = time.perf_counter()
    planning_outcome = plan_video_generation(
        extraction,
        context={
            "course_title": course.title,
            "module_title": source.module_title,
            "subject": source.subject,
            "language": source.language,
            "target_student_level": source.target_student_level,
        },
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
    planning_seconds = time.perf_counter() - planning_started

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
    voice_qa_issues: list[str] = []
    visual_cache_hits = 0
    visual_cache_misses = 0
    voice_seconds = 0.0
    visual_seconds = 0.0
    assembly_seconds = 0.0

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
            voice_started = time.perf_counter()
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
            voice_seconds += time.perf_counter() - voice_started

            if voice_res.cached:
                cache_hits += 1
            else:
                cache_misses += 1

            estimated_cost_total += float(
                voice_res.estimated_cost_usd or 0.0
            )

            if voice_res.provider == "local_synth":
                voice_qa_issues.append(
                    f"{lesson_key}/{planned_scene.scene_id}: tone-only local_synth is not lesson narration"
                )
            if voice_res.qa_flags:
                voice_qa_issues.extend(
                    f"{lesson_key}/{planned_scene.scene_id}: {flag}"
                    for flag in voice_res.qa_flags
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

            visual_spec = (
                scene_director_metadata.get("visual_spec")
                if isinstance(scene_director_metadata, dict)
                else None
            )
            if not isinstance(visual_spec, dict):
                visual_spec = fallback_visual_spec(
                    planned_scene.narration_text
                )

            storyboard_style, scene_palette, visual_beats = _get_visual_storyboard(
                lesson_director_metadata,
                lesson_index=l_idx,
                sequence_index=s_idx,
            )

            visual_key = (
                f"video/{lesson_key}/{planned_scene.scene_id}.mp4"
            )
            visual_started = time.perf_counter()
            try:
                visual_result = render_scene_visual(
                    lesson_key=lesson_key,
                    scene_id=planned_scene.scene_id,
                    visual_spec=visual_spec,
                    visual_timeline=visual_beats,
                    style_id=storyboard_style,
                    palette=scene_palette,
                    duration_ms=voice_res.duration_ms,
                    asset_key=visual_key,
                    narration_text=planned_scene.narration_text,
                )
            except VisualEngineError as exc:
                raise GenerationPipelineError(
                    f"Visual rendering failed for "
                    f"{lesson_key}/{planned_scene.scene_id}: {exc}"
                ) from exc
            visual_seconds += time.perf_counter() - visual_started

            if visual_result.cached:
                visual_cache_hits += 1
            else:
                visual_cache_misses += 1

            persisted_scene_metadata = (
                dict(scene_director_metadata)
                if isinstance(scene_director_metadata, dict)
                else {}
            )
            persisted_scene_metadata["visual_spec"] = visual_spec
            persisted_scene_metadata["visual_timeline"] = visual_beats
            persisted_scene_metadata["visual_style_id"] = storyboard_style
            persisted_scene_metadata["visual_palette"] = scene_palette
            persisted_scene_metadata["visual_render"] = {
                "renderer": visual_result.renderer,
                "checksum_sha256": visual_result.checksum_sha256,
                "cached": visual_result.cached,
                "origin": (
                    "lesson_director"
                    if isinstance(
                        scene_director_metadata.get("visual_spec")
                        if isinstance(scene_director_metadata, dict)
                        else None,
                        dict,
                    )
                    else "narration_fallback"
                ),
            }

            scene_row = LessonScene(
                lesson_id=lesson.id,
                scene_id=planned_scene.scene_id,
                sequence_index=s_idx,
                narration_text=planned_scene.narration_text,
                target_duration_ms=voice_res.duration_ms,
                duration_ms=voice_res.duration_ms,
                voice_asset_key=voice_res.voice_asset_key,
                visual_asset_key=visual_result.asset_key,
                subtitle_asset_key=voice_res.subtitle_asset_key,
                word_timings_key=voice_res.word_timings_key,
                source_refs_json=planned_scene.source_refs,
                director_metadata_json=persisted_scene_metadata,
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
                    "visual_asset_key": visual_result.asset_key,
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
                lesson.video_asset_key = visual_result.asset_key

        lesson.target_duration_ms = lesson_total_ms
        db.flush()

        qa_report = run_audio_qa_for_scenes(
            lesson_key=lesson_key,
            scenes=qa_scene_dicts,
            normalize=True,
            refresh_playback=True,
        )

        all_audio_qa.extend(qa_report.items)

        assembly_started = time.perf_counter()
        try:
            assembly_result: AssemblyResult = assemble_lesson_media(
                lesson_key=lesson_key,
                scenes=assembly_scene_dicts,
            )

            if assembly_result.assembled_video_key:
                lesson.video_asset_key = (
                    assembly_result.assembled_video_key
                )
            if assembly_result.assembled_audio_key:
                lesson.audio_asset_key = (
                    assembly_result.assembled_audio_key
                )
            if assembly_result.assembled_subtitle_key:
                lesson.subtitle_asset_key = (
                    assembly_result.assembled_subtitle_key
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
        finally:
            assembly_seconds += time.perf_counter() - assembly_started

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
    if voice_qa_issues:
        assembly_all_passed = False

    telemetry = {
        "provider": settings.AI_VOICE_PROVIDER,
        "lesson_count": len(plan.lessons),
        "scene_count": scene_count,
        "total_audio_ms": total_audio_ms,
        "cache_hits": cache_hits,
        "cache_misses": cache_misses,
        "visual_cache_hits": visual_cache_hits,
        "visual_cache_misses": visual_cache_misses,
        "estimated_cost_usd": round(
            estimated_cost_total,
            6,
        ),
        "plan_warning_count": len(plan.warnings),
        "audio_qa_passed": audio_qa_all_passed,
        "assembly_passed": assembly_all_passed,
        "voice_qa_issue_count": len(voice_qa_issues),
        "stage_seconds": {
            "planning": round(planning_seconds, 3),
            "voice": round(voice_seconds, 3),
            "visual": round(visual_seconds, 3),
            "assembly": round(assembly_seconds, 3),
            "pipeline_build": round(time.perf_counter() - pipeline_started, 3),
        },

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
        "visual_director_used_ai": planning_payload.visual_director_used_ai,
        "visual_director_used_fallback": planning_payload.visual_director_used_fallback,
        "visual_director_warning_count": sum(
            1 for warning in planning_payload.warnings
            if "Visual Director" in warning
        ),
    }

    return BuildDraftResult(
        course=course,
        plan_warnings=plan.warnings,
        audio_qa_items=all_audio_qa,
        voice_qa_issues=voice_qa_issues,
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
    generation_started = time.perf_counter()

    # A job can be reached from the upload request, the manual "process
    # stuck" action, Celery, or startup recovery. Claim it in PostgreSQL so
    # only one caller can synthesize the same scenes at a time. skip_locked
    # makes duplicate callers return immediately instead of waiting while
    # each one consumes CPU generating the same lesson.
    claimed_job = db.scalar(
        select(GenerationJob)
        .where(GenerationJob.id == job.id)
        .with_for_update(skip_locked=True)
    )
    if claimed_job is None:
        return job
    job = claimed_job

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
        if job.created_at and job.started_at:
            build_result.telemetry["queue_wait_seconds"] = max(
                0.0,
                round((job.started_at - job.created_at).total_seconds(), 3),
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
                code="real_speech_and_aligned_subtitles",
                passed=len(build_result.voice_qa_issues) == 0,
                message=(
                    "Real narration and non-estimated word timing are present."
                    if not build_result.voice_qa_issues
                    else "Voice/subtitle readiness issues: "
                    + "; ".join(build_result.voice_qa_issues[:3])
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

        object_storage_uploads = 0
        if not failed_checks:
            try:
                object_storage_uploads = _persist_generated_media_to_object_storage(
                    db,
                    course=course,
                    assembly_by_lesson=build_result.assembly_by_lesson,
                )
            except AssetStorageError as exc:
                storage_check = QualityCheckResult(
                    code="durable_media_storage",
                    passed=False,
                    message="Generated media could not be stored durably.",
                )
                checks.append(storage_check)
                failed_checks.append(storage_check)
                build_result.telemetry["object_storage_error"] = str(exc)
        build_result.telemetry["object_storage_uploads"] = object_storage_uploads
        build_result.telemetry["generation_total_seconds"] = round(
            time.perf_counter() - generation_started,
            3,
        )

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

        meta["voice_qa_issues"] = list(
            build_result.voice_qa_issues
        )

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
        visual_director = build_result.lesson_director_metadata.get(
            "visual_director", {}
        )
        if isinstance(visual_director, dict):
            meta["visual_director"] = {
                "used_ai": bool(visual_director.get("used_ai")),
                "used_fallback": bool(visual_director.get("used_fallback")),
                "lessons": visual_director.get("lessons", []),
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

    visual_key = scene.visual_asset_key
    if not visual_key:
        visual_key = f"video/{lesson_key}/{scene.scene_id}.mp4"
        try:
            visual_result = render_scene_visual(
                lesson_key=lesson_key,
                scene_id=scene.scene_id,
                visual_spec=fallback_visual_spec(scene.narration_text),
                duration_ms=voice_res.duration_ms,
                asset_key=visual_key,
                narration_text=scene.narration_text,
            )
        except VisualEngineError as exc:
            raise GenerationPipelineError(
                f"Visual rendering failed for "
                f"{lesson_key}/{scene.scene_id}: {exc}"
            ) from exc
        visual_key = visual_result.asset_key

    scene.duration_ms = voice_res.duration_ms
    scene.target_duration_ms = voice_res.duration_ms
    scene.voice_asset_key = voice_res.voice_asset_key
    scene.subtitle_asset_key = voice_res.subtitle_asset_key
    scene.word_timings_key = voice_res.word_timings_key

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
