from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Assessment,
    AuditLog,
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
from app.services.document_extraction import (
    DocumentExtractionError,
    ExtractedDocument,
    extract_document_from_storage,
)
from app.services.media import get_media_root
from app.services.media_synth import synthesize_lesson_scene_media
from app.services.source_storage import SourceStorageError
from app.services.audit import record_audit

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
REVIEW_READY_STATUSES = {"awaiting_review", "approved", "rejected", "needs_regeneration"}


class GenerationPipelineError(RuntimeError):
    pass


@dataclass
class PlannedScene:
    scene_id: str
    sequence_index: int
    narration_text: str
    source_refs: list[str]


@dataclass
class PlannedQuestion:
    sequence_index: int
    prompt: str
    correct_answer: str
    points: float
    hint: str
    explanation: str


@dataclass
class PlannedAssessment:
    title: str
    max_score: float
    questions: list[PlannedQuestion]


@dataclass
class PlannedLesson:
    title: str
    summary: str
    learning_objective: str
    worked_example: str
    recap_text: str
    xp_reward: int
    scenes: list[PlannedScene]
    assessment: PlannedAssessment


@dataclass
class QualityCheckResult:
    code: str
    passed: bool
    message: str


# ---------------------------------------------------------------------------
# State machine helpers
# ---------------------------------------------------------------------------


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


# ---------------------------------------------------------------------------
# Planning helpers
# ---------------------------------------------------------------------------


def _extract_keywords(text: str) -> list[str]:
    tokens = re.findall(r"[A-Za-z][A-Za-z0-9_-]{2,}", text or "")
    stop = {
        "the", "and", "for", "with", "that", "this", "from", "into", "your",
        "about", "have", "will", "what", "when", "where", "which", "their",
        "used", "using", "can", "are", "was", "were", "not", "you", "our",
        "lesson", "module", "page", "slide", "section",
    }
    seen: set[str] = set()
    out: list[str] = []
    for t in tokens:
        low = t.lower()
        if low in stop or low in seen:
            continue
        seen.add(low)
        out.append(low)
        if len(out) >= 8:
            break
    return out


def _split_into_sentences(text: str) -> list[str]:
    cleaned = " ".join((text or "").split())
    if not cleaned:
        return []
    parts = re.split(r"(?<=[.!?])\s+", cleaned)
    return [p.strip() for p in parts if p.strip()]


def _sections_from_extraction(extraction: DocumentExtraction) -> list[dict[str, Any]]:
    structure = extraction.structure_json or {}
    sections = structure.get("sections")
    if isinstance(sections, list) and sections:
        return [s for s in sections if isinstance(s, dict)]
    # fallback: split raw_text into chunks
    raw = (extraction.raw_text or "").strip()
    if not raw:
        return []
    chunks = [c.strip() for c in raw.split("\n\n") if c.strip()]
    return [
        {
            "ref_type": "page",
            "ref_label": f"page:{i}",
            "sequence_index": i,
            "text": c,
        }
        for i, c in enumerate(chunks, start=1)
    ]


def _title_from_section(section: dict[str, Any], index: int) -> str:
    title = (section.get("title") or "").strip()
    if title:
        return title[:120]
    text = (section.get("text") or "").strip()
    first_line = text.split("\n")[0].strip() if text else ""
    if first_line:
        return first_line[:90]
    return f"Lesson {index}"


def _build_scenes_for_section(section: dict[str, Any]) -> list[PlannedScene]:
    label = str(section.get("ref_label") or "page:1")
    text = " ".join((section.get("text") or "").split())
    sentences = _split_into_sentences(text)
    if not sentences:
        sentences = [text or "Overview of this section."]

    # Split sentences into up to 2 scenes if there is enough text
    if len(sentences) >= 4:
        mid = len(sentences) // 2
        chunks = [" ".join(sentences[:mid]), " ".join(sentences[mid:])]
    elif len(sentences) >= 2:
        chunks = [sentences[0], " ".join(sentences[1:])]
    else:
        chunks = [sentences[0], f"Recap: {sentences[0]}"]

    scenes: list[PlannedScene] = []
    for seq, narration in enumerate(chunks, start=1):
        scenes.append(
            PlannedScene(
                scene_id=f"scene_{seq:03d}",
                sequence_index=seq,
                narration_text=narration[:1200],
                source_refs=[label],
            )
        )
    return scenes


def plan_lessons_from_extraction(extraction: DocumentExtraction) -> list[PlannedLesson]:
    sections = _sections_from_extraction(extraction)
    if not sections:
        raise GenerationPipelineError("No extractable sections available for planning.")

    planned: list[PlannedLesson] = []
    for idx, section in enumerate(sections[:6], start=1):
        title = _title_from_section(section, idx)
        section_text = " ".join((section.get("text") or "").split())
        label = str(section.get("ref_label") or f"page:{idx}")
        scenes = _build_scenes_for_section(section)
        keywords = _extract_keywords(f"{title} {section_text}")

        key_term_1 = keywords[0] if len(keywords) >= 1 else "concept"
        key_term_2 = keywords[1] if len(keywords) >= 2 else key_term_1

        assessment = PlannedAssessment(
            title=f"{title} Check",
            max_score=100.0,
            questions=[
                PlannedQuestion(
                    sequence_index=1,
                    prompt=f"Which key term is introduced in '{title}'?",
                    correct_answer=key_term_1,
                    points=50.0,
                    hint=f"Look back at {label}.",
                    explanation=f"The source section {label} introduces '{key_term_1}'.",
                ),
                PlannedQuestion(
                    sequence_index=2,
                    prompt=f"Name another key term from '{title}'.",
                    correct_answer=key_term_2,
                    points=50.0,
                    hint="Check the main sentence of the section.",
                    explanation=f"'{key_term_2}' is highlighted in {label}.",
                ),
            ],
        )

        planned.append(
            PlannedLesson(
                title=title,
                summary=section_text[:280] if section_text else f"Lesson generated from {label}.",
                learning_objective=f"Understand {title.lower()} from source {label}.",
                worked_example=f"Source ({label}): {scenes[0].narration_text}",
                recap_text=scenes[-1].narration_text[:280],
                xp_reward=10,
                scenes=scenes,
                assessment=assessment,
            )
        )

    if not planned:
        raise GenerationPipelineError("Lesson planning produced zero lessons.")
    return planned


# ---------------------------------------------------------------------------
# Quality checks
# ---------------------------------------------------------------------------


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
            message="Source document record exists." if source else "Source document missing.",
        )
    )

    refs_count = (
        len(
            list(
                db.scalars(
                    select(SourceReference.id).where(
                        SourceReference.source_document_id == job.source_document_id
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
                missing_narration.append(f"{lesson.title}/{scene.scene_id}")
            if scene.voice_asset_key:
                if not (media_root / scene.voice_asset_key).is_file():
                    missing_audio.append(scene.voice_asset_key)
            else:
                missing_audio.append(f"{lesson.title}/{scene.scene_id}:missing_key")
            if scene.subtitle_asset_key:
                if not (media_root / scene.subtitle_asset_key).is_file():
                    missing_subtitles.append(scene.subtitle_asset_key)
            else:
                missing_subtitles.append(f"{lesson.title}/{scene.scene_id}:missing_key")
            total_duration_ms += int(scene.duration_ms or scene.target_duration_ms or 0)

    checks.append(
        QualityCheckResult(
            code="scene_narration",
            passed=len(missing_narration) == 0,
            message="All scenes have narration." if not missing_narration else f"Missing narration: {missing_narration[:3]}",
        )
    )
    checks.append(
        QualityCheckResult(
            code="audio_assets",
            passed=len(missing_audio) == 0,
            message="All audio assets exist." if not missing_audio else f"Missing audio: {missing_audio[:3]}",
        )
    )
    checks.append(
        QualityCheckResult(
            code="subtitle_assets",
            passed=len(missing_subtitles) == 0,
            message="All subtitle assets exist." if not missing_subtitles else f"Missing subtitles: {missing_subtitles[:3]}",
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
                select(Assessment).where(Assessment.lesson_id == lesson.id)
            ).all()
        )
        if not assessments:
            assessment_issues.append(f"{lesson.title}: no assessment")
            continue
        for a in assessments:
            qs = list(db.scalars(select(Question).where(Question.assessment_id == a.id)).all())
            if not qs:
                assessment_issues.append(f"{a.title}: no questions")
            for q in qs:
                if not (q.prompt or "").strip() or not (q.correct_answer or "").strip():
                    assessment_issues.append(f"{a.title}: invalid question")

    checks.append(
        QualityCheckResult(
            code="assessments_valid",
            passed=len(assessment_issues) == 0,
            message="All lessons have valid assessments." if not assessment_issues else f"Assessment issues: {assessment_issues[:3]}",
        )
    )
    return checks


# ---------------------------------------------------------------------------
# Draft course generation
# ---------------------------------------------------------------------------


def _clear_draft_course(db: Session, course: Course) -> None:
    assessments = list(db.scalars(select(Assessment).where(Assessment.course_id == course.id)).all())
    for a in assessments:
        db.delete(a)
    db.flush()

    lessons = list(db.scalars(select(Lesson).where(Lesson.course_id == course.id)).all())
    for lesson in lessons:
        scenes = list(db.scalars(select(LessonScene).where(LessonScene.lesson_id == lesson.id)).all())
        for s in scenes:
            db.delete(s)
        db.flush()
        db.delete(lesson)
    db.flush()

    modules = list(db.scalars(select(Module).where(Module.course_id == course.id)).all())
    for m in modules:
        db.delete(m)
    db.flush()


def _resolve_institution(db: Session, source: SourceDocument) -> Institution:
    if source.institution_id:
        inst = db.get(Institution, source.institution_id)
        if inst:
            return inst
    inst = db.scalars(select(Institution).order_by(Institution.created_at.asc())).first()
    if inst is None:
        raise GenerationPipelineError("No institution exists to attach generated course.")
    source.institution_id = inst.id
    return inst


def _build_draft_course(
    db: Session,
    *,
    job: GenerationJob,
    source: SourceDocument,
    planned_lessons: list[PlannedLesson],
) -> Course:
    institution = _resolve_institution(db, source)

    course: Course | None = db.get(Course, job.course_id) if job.course_id else None
    if course is not None and course.status == "published":
        raise GenerationPipelineError("Cannot regenerate a published course.")

    if course is None:
        course = Course(
            institution_id=institution.id,
            title=source.module_title,
            description=f"Generated from source document '{source.original_filename}'.",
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
        course.description = f"Regenerated from source document '{source.original_filename}'."
        course.updated_at = utcnow()

    module = Module(
        course_id=course.id,
        title=source.subject or "Generated Module",
        sequence_index=1,
    )
    db.add(module)
    db.flush()

    for l_idx, planned in enumerate(planned_lessons, start=1):
        lesson = Lesson(
            course_id=course.id,
            module_id=module.id,
            title=planned.title,
            summary=planned.summary,
            sequence_index=l_idx,
            target_duration_ms=sum(
                2000 for _ in planned.scenes
            ),
            learning_objective=planned.learning_objective,
            worked_example=planned.worked_example,
            recap_text=planned.recap_text,
            xp_reward=planned.xp_reward,
            created_at=utcnow(),
        )
        db.add(lesson)
        db.flush()

        lesson_key = f"gen_{lesson.id.hex[:10]}"
        scene_payload = [
            {
                "scene_id": s.scene_id,
                "narration_text": s.narration_text,
            }
            for s in planned.scenes
        ]
        synth_results = synthesize_lesson_scene_media(
            lesson_key=lesson_key,
            scenes=scene_payload,
            generate_video=True,
        )

        total_ms = 0
        for s_idx, (planned_scene, synth) in enumerate(
            zip(planned.scenes, synth_results), start=1
        ):
            total_ms += synth.duration_ms
            db.add(
                LessonScene(
                    lesson_id=lesson.id,
                    scene_id=planned_scene.scene_id,
                    sequence_index=s_idx,
                    narration_text=planned_scene.narration_text,
                    target_duration_ms=synth.duration_ms,
                    duration_ms=synth.duration_ms,
                    voice_asset_key=synth.voice_asset_key,
                    visual_asset_key=synth.visual_asset_key,
                    subtitle_asset_key=synth.subtitle_asset_key,
                    word_timings_key=synth.word_timings_key,
                    source_refs_json=planned_scene.source_refs,
                )
            )
            if s_idx == 1:
                lesson.audio_asset_key = synth.voice_asset_key
                lesson.subtitle_asset_key = synth.subtitle_asset_key
                lesson.video_asset_key = synth.visual_asset_key

        lesson.target_duration_ms = total_ms

        assessment = Assessment(
            course_id=course.id,
            lesson_id=lesson.id,
            title=planned.assessment.title,
            max_score=planned.assessment.max_score,
        )
        db.add(assessment)
        db.flush()

        for q in planned.assessment.questions:
            db.add(
                Question(
                    assessment_id=assessment.id,
                    sequence_index=q.sequence_index,
                    prompt=q.prompt,
                    question_type="short_answer",
                    correct_answer=q.correct_answer,
                    points=q.points,
                    hint=q.hint,
                    explanation=q.explanation,
                )
            )
    db.flush()
    return course


# ---------------------------------------------------------------------------
# Main pipeline execution
# ---------------------------------------------------------------------------


def run_generation_job_in_session(
    db: Session,
    job: GenerationJob,
    *,
    actor_id: uuid.UUID | None = None,
) -> GenerationJob:
    if job.status in TERMINAL_STATUSES:
        raise GenerationPipelineError(f"Job is already terminal: {job.status}")
    if job.status == "awaiting_review" and job.course_id:
        return job

    source = db.get(SourceDocument, job.source_document_id)
    if source is None:
        transition_job_status(db, job, "failed", stage="failed", actor_id=actor_id, message="Source document not found.")
        db.commit()
        return job

    job.attempt_count = (job.attempt_count or 0) + 1
    job.started_at = utcnow()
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
        transition_job_status(db, job, "validating", stage="validating", actor_id=actor_id, message="Validating source document.")
        if not source.storage_key:
            raise GenerationPipelineError("Source document has no storage key.")

        transition_job_status(db, job, "extracting", stage="extracting", actor_id=actor_id, message="Extracting text and structure.")
        extraction = db.scalars(
            select(DocumentExtraction)
            .where(DocumentExtraction.source_document_id == source.id)
            .order_by(DocumentExtraction.created_at.desc())
        ).first()

        if extraction is None or not extraction.structure_json:
            extracted: ExtractedDocument = extract_document_from_storage(
                source.file_type, source.storage_key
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
                        SourceReference.source_document_id == source.id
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

        transition_job_status(db, job, "planning", stage="planning", actor_id=actor_id, message="Planning modules, lessons and assessments.")
        planned_lessons = plan_lessons_from_extraction(extraction)

        transition_job_status(db, job, "awaiting_generation", stage="awaiting_generation", actor_id=actor_id, message="Generating draft course structure.")
        course = _build_draft_course(db, job=job, source=source, planned_lessons=planned_lessons)

        transition_job_status(db, job, "generating_voice_and_visuals", stage="generating_voice_and_visuals", actor_id=actor_id, message="Placeholder voice/visual media synthesized.")
        transition_job_status(db, job, "assembling", stage="assembling", actor_id=actor_id, message="Assembling lesson assets and scene contract.")
        transition_job_status(db, job, "quality_check", stage="quality_check", actor_id=actor_id, message="Running automated quality checks.")

        checks = run_quality_checks(db, job=job, course=course)
        failed_checks = [c for c in checks if not c.passed]
        meta = dict(job.metadata_json or {})
        meta["quality_checks"] = [
            {"code": c.code, "passed": c.passed, "message": c.message} for c in checks
        ]
        job.metadata_json = meta
        db.flush()

        if failed_checks:
            reasons = "; ".join(f"{c.code}: {c.message}" for c in failed_checks)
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
                payload={"failed_checks": [c.code for c in failed_checks]},
            )
            db.commit()
            return job

        attempt.status = "completed"
        attempt.finished_at = utcnow()
        transition_job_status(
            db,
            job,
            "awaiting_review",
            stage="awaiting_review",
            actor_id=actor_id,
            message="Generation complete; ready for human review.",
            payload={"course_id": str(course.id), "lesson_count": len(planned_lessons)},
        )
        source.status = "processed"
        db.commit()
        db.refresh(job)
        return job

    except (GenerationPipelineError, DocumentExtractionError, SourceStorageError, Exception) as exc:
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


def run_generation_job(job_id: uuid.UUID, actor_id: uuid.UUID | None = None) -> None:
    """Background-task entrypoint: opens a fresh DB session and runs the job."""
    from app.db.session import SessionLocal

    db = SessionLocal()
    try:
        job = db.get(GenerationJob, job_id)
        if job is None:
            return
        run_generation_job_in_session(db, job, actor_id=actor_id)
    finally:
        db.close()


def retry_generation_job(
    db: Session,
    job: GenerationJob,
    *,
    actor_id: uuid.UUID | None = None,
) -> GenerationJob:
    if job.status not in {"failed", "needs_regeneration", "rejected"}:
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
    record_audit(
        db,
        action="generation_job_retry",
        entity_type="generation_job",
        entity_id=job.id,
        actor_id=actor_id,
        metadata={"attempt_count": job.attempt_count},
    )
    db.commit()
    return job