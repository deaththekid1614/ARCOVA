
from __future__ import annotations

import json
import uuid
from typing import Any

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
    status,
)
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.auth.security import require_roles
from app.config import settings
from app.db.session import get_db
from app.models import (
    Assessment,
    Course,
    DocumentExtraction,
    Enrollment,
    GenerationAttempt,
    GenerationJob,
    GenerationJobEvent,
    Institution,
    Lesson,
    LessonScene,
    Module,
    PublicationReview,
    Question,
    Role,
    SourceDocument,
    SourceReference,
    TeacherAssignment,
    User,
    UserRole,
    utcnow,
)
from app.routers.media import build_signed_media_url
from app.schemas.developer import (
    AccessRemovalResponse,
    AssignedTeacherItem,
    AssignTeacherRequest,
    AssignTeacherResponse,
    AudioQaItem,
    AuditLogItem,
    DeveloperAssessmentItem,
    DeveloperCourseAccessResponse,
    DeveloperCourseListItem,
    DeveloperCoursePreviewResponse,
    DeveloperLessonItem,
    DeveloperLessonUpdateRequest,
    DeveloperModuleItem,
    DeveloperQuestionItem,
    DeveloperQuestionUpdateRequest,
    DeveloperSceneItem,
    DeveloperSceneUpdateRequest,
    DocumentExtractionResponse,
    EnrolledStudentItem,
    EnrollStudentRequest,
    EnrollStudentResponse,
    GenerationAttemptItem,
    GenerationJobDetail,
    GenerationJobEventItem,
    GenerationJobSummary,
    ProcessStuckResponse,
    PublishActionResponse,
    RegenerateSceneAudioResponse,
    RegenerateSceneVisualResponse,
    ReviewDecisionRequest,
    ReviewDecisionResponse,
    SourceDocumentSummary,
    SourceReferenceItem,
    StartJobResponse,
    UploadModuleResponse,
)
from app.services.assembly import AssemblyError, assemble_lesson_media
from app.services.audio_qa import run_audio_qa_for_scenes
from app.services.audit import list_audit_logs, record_audit
from app.services.generation_pipeline import (
    ACTIVE_JOB_STATUSES,
    GenerationPipelineError,
    create_generation_job,
    regenerate_scene_audio_in_session,
    retry_generation_job,
    run_generation_job,
    transition_job_status,
)
from app.services.media import get_media_root
from app.services.source_storage import SourceStorageError, save_source_file
from app.services.visual_engine import (
    VisualEngineError,
    fallback_visual_spec,
    render_scene_visual,
)

router = APIRouter(prefix="/developer", tags=["developer"])

DEV_ROLES = ("developer_operator", "platform_admin", "platform_owner")


def _dispatch_job(
    background_tasks: BackgroundTasks,
    job_id: uuid.UUID,
    actor_id: uuid.UUID | None,
) -> None:
    if settings.USE_CELERY_WORKER:
        from app.workers.tasks import run_generation_job_task

        run_generation_job_task.delay(
            str(job_id), str(actor_id) if actor_id else None
        )
    else:
        background_tasks.add_task(run_generation_job, job_id, actor_id)


def _user_has_role(db: Session, user: User, role_name: str) -> bool:
    stmt = (
        select(UserRole.id)
        .join(Role, UserRole.role_id == Role.id)
        .where(UserRole.user_id == user.id, Role.name == role_name)
    )
    return db.scalars(stmt).first() is not None


def _find_user_by_email_and_role(db: Session, email: str, role_name: str) -> User:
    normalized = email.strip().lower()
    user = db.scalars(select(User).where(User.email == normalized)).first()
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No active user found for {normalized}",
        )
    if not _user_has_role(db, user, role_name):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"User {normalized} does not have role '{role_name}'",
        )
    return user


def _source_summary(source: SourceDocument) -> SourceDocumentSummary:
    return SourceDocumentSummary(
        id=source.id,
        institution_id=source.institution_id,
        uploaded_by_id=source.uploaded_by_id,
        course_id=source.course_id,
        original_filename=source.original_filename,
        file_type=source.file_type,
        file_size_bytes=source.file_size_bytes,
        checksum_sha256=source.checksum_sha256,
        storage_key=source.storage_key,
        module_title=source.module_title,
        subject=source.subject,
        language=source.language,
        target_student_level=source.target_student_level,
        teacher_contact_email=source.teacher_contact_email,
        copyright_confirmed=source.copyright_confirmed,
        status=source.status,
        created_at=source.created_at,
        updated_at=source.updated_at,
    )


def _job_summary(job: GenerationJob) -> GenerationJobSummary:
    return GenerationJobSummary(
        id=job.id,
        source_document_id=job.source_document_id,
        institution_id=job.institution_id,
        created_by_id=job.created_by_id,
        course_id=job.course_id,
        status=job.status,
        current_stage=job.current_stage,
        error_message=job.error_message,
        attempt_count=job.attempt_count,
        created_at=job.created_at,
        updated_at=job.updated_at,
        started_at=job.started_at,
        completed_at=job.completed_at,
    )


def _get_course_or_404(db: Session, course_id: uuid.UUID) -> Course:
    course = db.get(Course, course_id)
    if course is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Course not found"
        )
    return course


def _queue_job_for_generation(
    db: Session,
    job: GenerationJob,
    *,
    actor_id: uuid.UUID,
) -> bool:
    """Persist a visible in-progress state before handing work to a worker."""
    previous_status = job.status
    now = utcnow()
    result = db.execute(
        update(GenerationJob)
        .where(
            GenerationJob.id == job.id,
            GenerationJob.status.in_({"received", "uploaded"}),
        )
        .values(status="validating", current_stage="validating", updated_at=now)
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        db.refresh(job)
        return False

    db.add(
        GenerationJobEvent(
            job_id=job.id,
            from_status=previous_status,
            to_status="validating",
            stage="validating",
            actor_id=actor_id,
            message="Generation queued; pipeline starting.",
            created_at=now,
        )
    )
    record_audit(
        db,
        action="generation_job_start",
        entity_type="generation_job",
        entity_id=job.id,
        actor_id=actor_id,
    )
    db.commit()
    db.refresh(job)
    return True


def _get_job_or_404(db: Session, job_id: uuid.UUID) -> GenerationJob:
    job = db.get(GenerationJob, job_id)
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Generation job not found"
        )
    return job


def _to_schema_audio_qa(items: list) -> list[AudioQaItem]:
    result: list[AudioQaItem] = []
    for item in items or []:
        if isinstance(item, AudioQaItem):
            result.append(item)
        elif isinstance(item, dict) and "code" in item:
            result.append(
                AudioQaItem(
                    code=str(item.get("code")),
                    passed=bool(item.get("passed")),
                    message=str(item.get("message") or ""),
                    scene_id=item.get("scene_id"),
                )
            )
        elif hasattr(item, "code") and hasattr(item, "passed"):
            result.append(
                AudioQaItem(
                    code=str(getattr(item, "code")),
                    passed=bool(getattr(item, "passed")),
                    message=str(getattr(item, "message", "") or ""),
                    scene_id=getattr(item, "scene_id", None),
                )
            )
    return result


def _read_scene_audio_meta(
    scene: LessonScene,
) -> tuple[str | None, str | None, str | None]:
    if not scene.word_timings_key:
        return None, None, None
    path = get_media_root() / scene.word_timings_key
    if not path.is_file():
        return None, None, None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return (
            data.get("provider"),
            data.get("model"),
            data.get("cache_key"),
        )
    except Exception:
        return None, None, None


def _scene_audio_qa(scene: LessonScene) -> list[AudioQaItem]:
    if not scene.voice_asset_key:
        return [
            AudioQaItem(
                code="audio_asset_exists",
                passed=False,
                message="Scene has no voice_asset_key.",
                scene_id=scene.scene_id,
            )
        ]
    report = run_audio_qa_for_scenes(
        lesson_key="preview",
        scenes=[
            {
                "scene_id": scene.scene_id,
                "voice_asset_key": scene.voice_asset_key,
                "subtitle_asset_key": scene.subtitle_asset_key,
                "word_timings_key": scene.word_timings_key,
                "duration_ms": scene.duration_ms or scene.target_duration_ms,
            }
        ],
        normalize=False,
        refresh_playback=False,
    )
    return _to_schema_audio_qa(report.items)


def _scene_audio_url(scene: LessonScene) -> str | None:
    if not scene.voice_asset_key:
        return None
    media_root = get_media_root()
    if scene.voice_asset_key.endswith(".wav"):
        mp3_key = scene.voice_asset_key[:-4] + ".mp3"
        if (media_root / mp3_key).is_file():
            return build_signed_media_url(mp3_key)
    return build_signed_media_url(scene.voice_asset_key)


def _serialize_scene(scene: LessonScene) -> DeveloperSceneItem:
    provider, model, cache_key = _read_scene_audio_meta(scene)
    qa_items = _scene_audio_qa(scene)
    return DeveloperSceneItem(
        id=scene.id,
        scene_id=scene.scene_id,
        sequence_index=scene.sequence_index,
        narration_text=scene.narration_text,
        target_duration_ms=scene.target_duration_ms,
        duration_ms=scene.duration_ms,
        voice_asset_key=scene.voice_asset_key,
        visual_asset_key=scene.visual_asset_key,
        subtitle_asset_key=scene.subtitle_asset_key,
        word_timings_key=scene.word_timings_key,
        source_refs=scene.source_refs_json,
        director_metadata=scene.director_metadata_json,
        audio_provider=provider,
        audio_model=model,
        audio_cache_key=cache_key,
        audio_url=_scene_audio_url(scene),
        video_url=build_signed_media_url(scene.visual_asset_key),
        subtitle_url=build_signed_media_url(scene.subtitle_asset_key),
        audio_qa=qa_items,
    )


def _serialize_question(q: Question) -> DeveloperQuestionItem:
    return DeveloperQuestionItem(
        id=q.id,
        sequence_index=q.sequence_index,
        prompt=q.prompt,
        question_type=q.question_type,
        correct_answer=q.correct_answer,
        points=q.points,
        hint=q.hint,
        explanation=q.explanation,
    )


def _serialize_lesson(db: Session, lesson: Lesson) -> DeveloperLessonItem:
    scenes = list(
        db.scalars(
            select(LessonScene)
            .where(LessonScene.lesson_id == lesson.id)
            .order_by(LessonScene.sequence_index.asc())
        ).all()
    )
    assessments = list(
        db.scalars(
            select(Assessment)
            .where(Assessment.lesson_id == lesson.id)
            .order_by(Assessment.created_at.asc())
        ).all()
    )
    assessment_items: list[DeveloperAssessmentItem] = []
    for a in assessments:
        questions = list(
            db.scalars(
                select(Question)
                .where(Question.assessment_id == a.id)
                .order_by(Question.sequence_index.asc())
            ).all()
        )
        assessment_items.append(
            DeveloperAssessmentItem(
                id=a.id,
                title=a.title,
                max_score=a.max_score,
                questions=[_serialize_question(q) for q in questions],
            )
        )

    return DeveloperLessonItem(
        id=lesson.id,
        module_id=lesson.module_id,
        title=lesson.title,
        summary=lesson.summary,
        sequence_index=lesson.sequence_index,
        learning_objective=lesson.learning_objective,
        worked_example=lesson.worked_example,
        recap_text=lesson.recap_text,
        xp_reward=lesson.xp_reward,
        audio_asset_key=lesson.audio_asset_key,
        video_asset_key=lesson.video_asset_key,
        subtitle_asset_key=lesson.subtitle_asset_key,
        video_url=build_signed_media_url(lesson.video_asset_key),
        subtitle_url=build_signed_media_url(lesson.subtitle_asset_key),
        scenes=[_serialize_scene(s) for s in scenes],
        assessments=assessment_items,
    )


def _latest_review_for_course(db: Session, course_id: uuid.UUID) -> PublicationReview | None:
    return db.scalars(
        select(PublicationReview)
        .where(PublicationReview.course_id == course_id)
        .order_by(PublicationReview.created_at.desc())
    ).first()


def _latest_job_for_course(db: Session, course_id: uuid.UUID) -> GenerationJob | None:
    return db.scalars(
        select(GenerationJob)
        .where(GenerationJob.course_id == course_id)
        .order_by(GenerationJob.created_at.desc())
    ).first()


def _serialize_course_preview(db: Session, course: Course) -> DeveloperCoursePreviewResponse:
    modules = list(
        db.scalars(
            select(Module)
            .where(Module.course_id == course.id)
            .order_by(Module.sequence_index.asc())
        ).all()
    )
    module_items: list[DeveloperModuleItem] = []
    for mod in modules:
        lessons = list(
            db.scalars(
                select(Lesson)
                .where(Lesson.module_id == mod.id)
                .order_by(Lesson.sequence_index.asc())
            ).all()
        )
        module_items.append(
            DeveloperModuleItem(
                id=mod.id,
                title=mod.title,
                sequence_index=mod.sequence_index,
                lessons=[_serialize_lesson(db, l) for l in lessons],
            )
        )

    latest_review = _latest_review_for_course(db, course.id)
    latest_job = _latest_job_for_course(db, course.id)

    return DeveloperCoursePreviewResponse(
        id=course.id,
        institution_id=course.institution_id,
        title=course.title,
        description=course.description,
        status=course.status,
        published_at=course.published_at,
        modules=module_items,
        latest_review_decision=latest_review.decision if latest_review else None,
        latest_review_notes=latest_review.notes if latest_review else None,
        latest_review_at=latest_review.created_at if latest_review else None,
        latest_job_status=latest_job.status if latest_job else None,
    )


def _reassemble_lesson_media(db: Session, lesson_id: uuid.UUID) -> dict[str, Any] | None:
    lesson = db.get(Lesson, lesson_id)
    if lesson is None:
        return None
    scenes = list(
        db.scalars(
            select(LessonScene)
            .where(LessonScene.lesson_id == lesson.id)
            .order_by(LessonScene.sequence_index.asc())
        ).all()
    )
    if not scenes:
        return None
    lesson_key = None
    if scenes[0].voice_asset_key and "/" in scenes[0].voice_asset_key:
        lesson_key = scenes[0].voice_asset_key.split("/")[1]
    if not lesson_key:
        lesson_key = f"gen_{lesson.course_id.hex[:8]}_{lesson.sequence_index:02d}"
    scene_dicts = [
        {
            "scene_id": s.scene_id,
            "sequence_index": s.sequence_index,
            "voice_asset_key": s.voice_asset_key,
            "visual_asset_key": s.visual_asset_key,
            "subtitle_asset_key": s.subtitle_asset_key,
            "duration_ms": s.duration_ms or s.target_duration_ms,
        }
        for s in scenes
    ]
    try:
        res = assemble_lesson_media(lesson_key=lesson_key, scenes=scene_dicts)
        if res.assembled_video_key:
            lesson.video_asset_key = res.assembled_video_key
        if res.assembled_audio_key:
            lesson.audio_asset_key = res.assembled_audio_key
        lesson.subtitle_asset_key = res.assembled_subtitle_key
        return res.to_dict()
    except AssemblyError:
        return None


# ---------------------------------------------------------------------------
# Source documents & upload
# ---------------------------------------------------------------------------


@router.post(
    "/sources/upload",
    response_model=UploadModuleResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_source_module(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    module_title: str = Form(...),
    subject: str | None = Form(default=None),
    language: str = Form(default="en"),
    target_student_level: str | None = Form(default=None),
    teacher_contact_email: str | None = Form(default=None),
    copyright_confirmed: bool = Form(default=False),
    institution_id: uuid.UUID | None = Form(default=None),
    start_job: bool = Form(default=True),
    current_user: User = Depends(require_roles(*DEV_ROLES)),
    db: Session = Depends(get_db),
) -> UploadModuleResponse:
    if not copyright_confirmed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Copyright/permission confirmation is required before upload.",
        )
    if not module_title.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="module_title is required.",
        )

    if institution_id is not None:
        inst = db.get(Institution, institution_id)
        if inst is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Institution not found",
            )

    data = await file.read()
    try:
        stored = save_source_file(
            filename=file.filename or "module",
            content_type=file.content_type,
            data=data,
        )
    except SourceStorageError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc

    source = SourceDocument(
        institution_id=institution_id,
        uploaded_by_id=current_user.id,
        original_filename=file.filename or "module",
        file_type=stored.file_type,
        file_size_bytes=stored.file_size_bytes,
        checksum_sha256=stored.checksum_sha256,
        storage_key=stored.storage_key,
        module_title=module_title.strip(),
        subject=subject.strip() if subject else None,
        language=language.strip() or "en",
        target_student_level=target_student_level.strip() if target_student_level else None,
        teacher_contact_email=teacher_contact_email.strip() if teacher_contact_email else None,
        copyright_confirmed=True,
        status="uploaded",
        metadata_json={"original_content_type": file.content_type},
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    db.add(source)
    db.flush()
    source_id = source.id

    job: GenerationJob | None = None
    job_id_val: uuid.UUID | None = None
    if start_job:
        job = create_generation_job(db, source_document=source, actor_id=current_user.id)
        transition_job_status(
            db,
            job,
            "validating",
            stage="validating",
            actor_id=current_user.id,
            message="Generation queued; pipeline starting.",
        )
        job_id_val = job.id

    record_audit(
        db,
        action="source_uploaded",
        entity_type="source_document",
        entity_id=source.id,
        actor_id=current_user.id,
        metadata={
            "filename": source.original_filename,
            "file_type": source.file_type,
            "file_size_bytes": source.file_size_bytes,
            "checksum_sha256": source.checksum_sha256,
            "start_job": start_job,
            "job_id": str(job.id) if job else None,
        },
    )
    db.commit()

    message = "Source uploaded. Start a generation job when ready."
    if job is not None and job_id_val is not None:
        if settings.USE_CELERY_WORKER:
            _dispatch_job(background_tasks, job_id_val, current_user.id)
            message = "Source uploaded and generation job queued via Celery."
        elif settings.SYNC_GENERATION:
            await run_in_threadpool(run_generation_job, job_id_val, current_user.id)
            db.expire_all()
            job = db.get(GenerationJob, job_id_val)
            source = db.get(SourceDocument, source_id)
            if job is not None:
                db.refresh(job)
                message = (
                    f"Generation finished with status: {job.status}."
                    if job.status not in ACTIVE_JOB_STATUSES
                    else "Generation is still running. This page will update automatically."
                )
            if source is not None:
                db.refresh(source)
        else:
            _dispatch_job(background_tasks, job_id_val, current_user.id)
            message = "Generation started. This page will update as each stage finishes."
            db.refresh(source)
            db.refresh(job)
    else:
        db.refresh(source)

    return UploadModuleResponse(
        source_document=_source_summary(source),
        job_id=job_id_val,
        message=message,
    )


@router.get("/sources", response_model=list[SourceDocumentSummary])
def list_source_documents(
    current_user: User = Depends(require_roles(*DEV_ROLES)),
    db: Session = Depends(get_db),
) -> list[SourceDocumentSummary]:
    sources = list(
        db.scalars(select(SourceDocument).order_by(SourceDocument.created_at.desc())).all()
    )
    return [_source_summary(s) for s in sources]


@router.get("/sources/{source_id}")
def get_source_document_detail(
    source_id: uuid.UUID,
    current_user: User = Depends(require_roles(*DEV_ROLES)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    source = db.get(SourceDocument, source_id)
    if source is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Source document not found",
        )

    extraction = db.scalars(
        select(DocumentExtraction)
        .where(DocumentExtraction.source_document_id == source.id)
        .order_by(DocumentExtraction.created_at.desc())
    ).first()

    extraction_payload: DocumentExtractionResponse | None = None
    if extraction is not None:
        refs = list(
            db.scalars(
                select(SourceReference)
                .where(SourceReference.source_document_id == source.id)
                .order_by(SourceReference.sequence_index.asc())
            ).all()
        )
        extraction_payload = DocumentExtractionResponse(
            id=extraction.id,
            source_document_id=extraction.source_document_id,
            status=extraction.status,
            raw_text=extraction.raw_text,
            structure_json=extraction.structure_json,
            page_count=extraction.page_count,
            slide_count=extraction.slide_count,
            created_at=extraction.created_at,
            references=[
                SourceReferenceItem(
                    id=r.id,
                    ref_type=r.ref_type,
                    ref_label=r.ref_label,
                    excerpt=r.excerpt,
                    sequence_index=r.sequence_index,
                )
                for r in refs
            ],
        )

    return {
        "source_document": _source_summary(source),
        "extraction": extraction_payload,
    }


# ---------------------------------------------------------------------------
# Generation jobs
# ---------------------------------------------------------------------------


@router.post("/jobs/process-stuck", response_model=ProcessStuckResponse)
async def process_stuck_jobs_endpoint(
    current_user: User = Depends(require_roles(*DEV_ROLES)),
    db: Session = Depends(get_db),
) -> ProcessStuckResponse:
    stuck = list(
        db.scalars(
            select(GenerationJob)
            .where(GenerationJob.status.in_(list(ACTIVE_JOB_STATUSES)))
            .order_by(GenerationJob.created_at.asc())
        ).all()
    )
    job_ids = [j.id for j in stuck]
    for jid in job_ids:
        await run_in_threadpool(run_generation_job, jid, current_user.id)
    db.expire_all()
    updated_summaries = []
    for jid in job_ids:
        j = db.get(GenerationJob, jid)
        if j is not None:
            updated_summaries.append(f"{str(jid)[:8]}:{j.status}")
    return ProcessStuckResponse(
        processed=len(job_ids),
        job_ids=job_ids,
        message=f"Processed {len(job_ids)} job(s). " + ", ".join(updated_summaries[:5]),
    )


@router.get("/jobs", response_model=list[GenerationJobSummary])
def list_generation_jobs(
    current_user: User = Depends(require_roles(*DEV_ROLES)),
    db: Session = Depends(get_db),
) -> list[GenerationJobSummary]:
    jobs = list(
        db.scalars(select(GenerationJob).order_by(GenerationJob.created_at.desc())).all()
    )
    return [_job_summary(j) for j in jobs]


@router.get("/jobs/{job_id}", response_model=GenerationJobDetail)
def get_generation_job(
    job_id: uuid.UUID,
    current_user: User = Depends(require_roles(*DEV_ROLES)),
    db: Session = Depends(get_db),
) -> GenerationJobDetail:
    job = _get_job_or_404(db, job_id)

    events = list(
        db.scalars(
            select(GenerationJobEvent)
            .where(GenerationJobEvent.job_id == job.id)
            .order_by(GenerationJobEvent.created_at.asc())
        ).all()
    )
    attempts = list(
        db.scalars(
            select(GenerationAttempt)
            .where(GenerationAttempt.job_id == job.id)
            .order_by(GenerationAttempt.attempt_number.asc())
        ).all()
    )

    meta = job.metadata_json or {}
    quality_checks = meta.get("quality_checks", [])
    if not isinstance(quality_checks, list):
        quality_checks = []

    audio_qa_items: list[AudioQaItem] = []
    raw_audio_qa = meta.get("audio_qa", [])
    if isinstance(raw_audio_qa, list):
        audio_qa_items = _to_schema_audio_qa(raw_audio_qa)

    assembly = meta.get("assembly") if isinstance(meta.get("assembly"), dict) else None
    telemetry = meta.get("telemetry") if isinstance(meta.get("telemetry"), dict) else None

    return GenerationJobDetail(
        job=_job_summary(job),
        events=[
            GenerationJobEventItem(
                id=e.id,
                from_status=e.from_status,
                to_status=e.to_status,
                stage=e.stage,
                actor_id=e.actor_id,
                message=e.message,
                payload_json=e.payload_json,
                created_at=e.created_at,
            )
            for e in events
        ],
        attempts=[
            GenerationAttemptItem(
                id=a.id,
                attempt_number=a.attempt_number,
                stage=a.stage,
                status=a.status,
                error_message=a.error_message,
                started_at=a.started_at,
                finished_at=a.finished_at,
            )
            for a in attempts
        ],
        quality_checks=quality_checks,
        audio_qa=audio_qa_items,
        assembly=assembly,
        telemetry=telemetry,
    )


@router.delete("/jobs/{job_id}", response_model=dict[str, str])
def delete_generation_job(
    job_id: uuid.UUID,
    current_user: User = Depends(require_roles(*DEV_ROLES)),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    job = db.scalar(
        select(GenerationJob)
        .where(GenerationJob.id == job_id)
        .with_for_update(skip_locked=True)
    )
    if job is None:
        exists = db.scalar(
            select(GenerationJob.id).where(GenerationJob.id == job_id)
        )
        if exists is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Generation job not found.",
            )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This job is currently being processed. Wait for it to finish before deleting it.",
        )

    unclaimed = (
        job.status in {"received", "uploaded", "validating"}
        and job.attempt_count == 0
        and job.started_at is None
    )
    if job.status in ACTIVE_JOB_STATUSES and not unclaimed:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This job is currently generating. Wait for it to finish before deleting it.",
        )

    deleted_status = job.status
    record_audit(
        db,
        action="generation_job_deleted",
        entity_type="generation_job",
        entity_id=job.id,
        actor_id=current_user.id,
        metadata={
            "status": deleted_status,
            "course_id": str(job.course_id) if job.course_id else None,
            "source_document_id": str(job.source_document_id),
        },
    )
    db.delete(job)
    db.commit()
    return {
        "message": (
            "Job and its pipeline history were deleted. The uploaded source and any course content remain."
        )
    }


@router.post("/jobs/{job_id}/start", response_model=StartJobResponse)
async def start_generation_job(
    job_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(require_roles(*DEV_ROLES)),
    db: Session = Depends(get_db),
) -> StartJobResponse:
    job = _get_job_or_404(db, job_id)
    if job.status in {"failed", "needs_regeneration", "rejected"}:
        retry_generation_job(db, job, actor_id=current_user.id)
        db.refresh(job)
    elif job.status == "awaiting_review" and job.course_id:
        return StartJobResponse(job=_job_summary(job), message="Job is already awaiting review.")
    elif job.status not in {"received", "uploaded"}:
        if job.status in ACTIVE_JOB_STATUSES:
            return StartJobResponse(
                job=_job_summary(job),
                message="Generation is already in progress. This page will update automatically.",
            )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Job cannot be started from status '{job.status}'",
        )

    if not _queue_job_for_generation(db, job, actor_id=current_user.id):
        if job.status in ACTIVE_JOB_STATUSES:
            return StartJobResponse(
                job=_job_summary(job),
                message="Generation is already in progress. This page will update automatically.",
            )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Job cannot be started from status '{job.status}'",
        )

    if settings.USE_CELERY_WORKER:
        _dispatch_job(background_tasks, job.id, current_user.id)
        return StartJobResponse(job=_job_summary(job), message="Generation job queued via Celery.")

    if settings.SYNC_GENERATION:
        await run_in_threadpool(run_generation_job, job.id, current_user.id)
        db.expire_all()
        job = db.get(GenerationJob, job_id)
        if job is not None:
            db.refresh(job)
            return StartJobResponse(
                job=_job_summary(job),
                message=(
                    f"Generation finished with status: {job.status}."
                    if job.status not in ACTIVE_JOB_STATUSES
                    else "Generation is still running. This page will update automatically."
                ),
            )

    _dispatch_job(background_tasks, job.id, current_user.id)
    return StartJobResponse(
        job=_job_summary(job),
        message="Generation started. This page will update as each stage finishes.",
    )


@router.post("/jobs/{job_id}/retry", response_model=StartJobResponse)
async def retry_job_endpoint(
    job_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(require_roles(*DEV_ROLES)),
    db: Session = Depends(get_db),
) -> StartJobResponse:
    job = _get_job_or_404(db, job_id)
    try:
        retry_generation_job(db, job, actor_id=current_user.id)
    except GenerationPipelineError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(exc)
        ) from exc

    if not _queue_job_for_generation(db, job, actor_id=current_user.id):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Job cannot be retried from status '{job.status}'",
        )

    if settings.USE_CELERY_WORKER:
        _dispatch_job(background_tasks, job.id, current_user.id)
        return StartJobResponse(job=_job_summary(job), message="Retry queued via Celery.")

    if settings.SYNC_GENERATION:
        await run_in_threadpool(run_generation_job, job.id, current_user.id)
        db.expire_all()
        job = db.get(GenerationJob, job_id)
        if job is not None:
            db.refresh(job)
            return StartJobResponse(
                job=_job_summary(job),
                message=(
                    f"Retry finished with status: {job.status}."
                    if job.status not in ACTIVE_JOB_STATUSES
                    else "Retry is still running. This page will update automatically."
                ),
            )

    _dispatch_job(background_tasks, job.id, current_user.id)
    return StartJobResponse(
        job=_job_summary(job),
        message="Retry started. This page will update as each stage finishes.",
    )


# ---------------------------------------------------------------------------
# Courses, preview, edits
# ---------------------------------------------------------------------------


@router.get("/courses", response_model=list[DeveloperCourseListItem])
def list_developer_courses(
    current_user: User = Depends(require_roles(*DEV_ROLES)),
    db: Session = Depends(get_db),
) -> list[DeveloperCourseListItem]:
    courses = list(db.scalars(select(Course).order_by(Course.created_at.desc())).all())
    items: list[DeveloperCourseListItem] = []
    for c in courses:
        module_count = int(
            db.scalar(select(func.count(Module.id)).where(Module.course_id == c.id)) or 0
        )
        lesson_count = int(
            db.scalar(select(func.count(Lesson.id)).where(Lesson.course_id == c.id)) or 0
        )
        assigned_teachers_count = int(
            db.scalar(
                select(func.count(TeacherAssignment.id)).where(
                    TeacherAssignment.course_id == c.id
                )
            )
            or 0
        )
        enrolled_students_count = int(
            db.scalar(
                select(func.count(Enrollment.id)).where(
                    Enrollment.course_id == c.id,
                    Enrollment.status == "active",
                )
            )
            or 0
        )
        latest_review = _latest_review_for_course(db, c.id)
        latest_job = _latest_job_for_course(db, c.id)

        items.append(
            DeveloperCourseListItem(
                id=c.id,
                institution_id=c.institution_id,
                title=c.title,
                description=c.description,
                status=c.status,
                published_at=c.published_at,
                created_at=c.created_at,
                updated_at=c.updated_at,
                module_count=module_count,
                lesson_count=lesson_count,
                assigned_teachers_count=assigned_teachers_count,
                enrolled_students_count=enrolled_students_count,
                latest_review_decision=latest_review.decision if latest_review else None,
                latest_review_notes=latest_review.notes if latest_review else None,
                latest_review_at=latest_review.created_at if latest_review else None,
                latest_job_status=latest_job.status if latest_job else None,
            )
        )
    return items


@router.get(
    "/courses/{course_id}/preview",
    response_model=DeveloperCoursePreviewResponse,
)
def preview_course(
    course_id: uuid.UUID,
    current_user: User = Depends(require_roles(*DEV_ROLES)),
    db: Session = Depends(get_db),
) -> DeveloperCoursePreviewResponse:
    course = _get_course_or_404(db, course_id)
    return _serialize_course_preview(db, course)


@router.patch("/lessons/{lesson_id}", response_model=DeveloperLessonItem)
def update_lesson(
    lesson_id: uuid.UUID,
    payload: DeveloperLessonUpdateRequest,
    current_user: User = Depends(require_roles(*DEV_ROLES)),
    db: Session = Depends(get_db),
) -> DeveloperLessonItem:
    lesson = db.get(Lesson, lesson_id)
    if lesson is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Lesson not found"
        )
    updates = payload.model_dump(exclude_unset=True)
    for field, value in updates.items():
        setattr(lesson, field, value)
    record_audit(
        db,
        action="lesson_edited",
        entity_type="lesson",
        entity_id=lesson.id,
        actor_id=current_user.id,
        metadata={"fields": list(updates.keys())},
    )
    db.commit()
    db.refresh(lesson)
    return _serialize_lesson(db, lesson)


@router.patch("/scenes/{scene_row_id}", response_model=DeveloperSceneItem)
def update_scene(
    scene_row_id: uuid.UUID,
    payload: DeveloperSceneUpdateRequest,
    current_user: User = Depends(require_roles(*DEV_ROLES)),
    db: Session = Depends(get_db),
) -> DeveloperSceneItem:
    scene = db.get(LessonScene, scene_row_id)
    if scene is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Scene not found"
        )

    new_text = payload.narration_text.strip() if payload.narration_text is not None else None
    if payload.narration_text is not None and not new_text:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="narration_text cannot be empty",
        )

    try:
        scene, _qa_items = regenerate_scene_audio_in_session(
            db,
            scene.id,
            narration_text=new_text,
        )
    except GenerationPipelineError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc

    _reassemble_lesson_media(db, scene.lesson_id)

    record_audit(
        db,
        action="scene_edited",
        entity_type="lesson_scene",
        entity_id=scene.id,
        actor_id=current_user.id,
        metadata={"scene_id": scene.scene_id},
    )
    db.commit()
    db.refresh(scene)
    return _serialize_scene(scene)


@router.post(
    "/scenes/{scene_row_id}/regenerate-audio",
    response_model=RegenerateSceneAudioResponse,
)
def regenerate_scene_audio_endpoint(
    scene_row_id: uuid.UUID,
    current_user: User = Depends(require_roles(*DEV_ROLES)),
    db: Session = Depends(get_db),
) -> RegenerateSceneAudioResponse:
    scene = db.get(LessonScene, scene_row_id)
    if scene is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Scene not found"
        )
    try:
        scene, qa_items = regenerate_scene_audio_in_session(
            db,
            scene.id,
            narration_text=None,
        )
    except GenerationPipelineError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc

    _reassemble_lesson_media(db, scene.lesson_id)

    record_audit(
        db,
        action="scene_audio_regenerated",
        entity_type="lesson_scene",
        entity_id=scene.id,
        actor_id=current_user.id,
        metadata={"scene_id": scene.scene_id},
    )
    db.commit()
    db.refresh(scene)
    _provider, _model, cache_key = _read_scene_audio_meta(scene)

    return RegenerateSceneAudioResponse(
        scene_row_id=scene.id,
        scene_id=scene.scene_id,
        duration_ms=scene.duration_ms,
        voice_asset_key=scene.voice_asset_key,
        subtitle_asset_key=scene.subtitle_asset_key,
        word_timings_key=scene.word_timings_key,
        visual_asset_key=scene.visual_asset_key,
        audio_cache_key=cache_key,
        audio_qa=_to_schema_audio_qa(qa_items),
        message="Scene audio regenerated and lesson media reassembled.",
    )


@router.post(
    "/scenes/{scene_row_id}/regenerate-visual",
    response_model=RegenerateSceneVisualResponse,
)
def regenerate_scene_visual_endpoint(
    scene_row_id: uuid.UUID,
    current_user: User = Depends(require_roles(*DEV_ROLES)),
    db: Session = Depends(get_db),
) -> RegenerateSceneVisualResponse:
    scene = db.get(LessonScene, scene_row_id)
    if scene is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Scene not found",
        )

    metadata = scene.director_metadata_json or {}
    visual_spec = metadata.get("visual_spec") if isinstance(metadata, dict) else None
    if not isinstance(visual_spec, dict):
        visual_spec = fallback_visual_spec(scene.narration_text)
    duration_ms = int(scene.duration_ms or scene.target_duration_ms or 0)
    if duration_ms <= 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Scene audio duration is required before rendering a visual.",
        )

    lesson = db.get(Lesson, scene.lesson_id)
    if lesson is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Parent lesson not found",
        )
    voice_parts = scene.voice_asset_key.split("/") if scene.voice_asset_key else []
    lesson_key = (
        voice_parts[1]
        if len(voice_parts) > 1
        else f"lesson_{lesson.id.hex[:8]}"
    )

    try:
        rendered = render_scene_visual(
            lesson_key=lesson_key,
            scene_id=scene.scene_id,
            visual_spec=visual_spec,
            visual_timeline=(
                metadata.get("visual_timeline")
                if isinstance(metadata.get("visual_timeline"), list)
                else None
            ),
            style_id=metadata.get("visual_style_id"),
            palette=(
                metadata.get("visual_palette")
                if isinstance(metadata.get("visual_palette"), dict)
                else None
            ),
            duration_ms=duration_ms,
            narration_text=scene.narration_text,
        )
    except VisualEngineError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    scene.visual_asset_key = rendered.asset_key
    result = _reassemble_lesson_media(db, scene.lesson_id)
    if result is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Scene visual rendered, but lesson video assembly failed.",
        )

    record_audit(
        db,
        action="scene_visual_regenerated",
        entity_type="lesson_scene",
        entity_id=scene.id,
        actor_id=current_user.id,
        metadata={"scene_id": scene.scene_id, "cached": rendered.cached},
    )
    db.commit()
    db.refresh(scene)
    return RegenerateSceneVisualResponse(
        scene_row_id=scene.id,
        scene_id=scene.scene_id,
        visual_asset_key=rendered.asset_key,
        video_url=build_signed_media_url(rendered.asset_key),
        duration_ms=rendered.duration_ms,
        checksum_sha256=rendered.checksum_sha256,
        cached=rendered.cached,
        message="Scene visual regenerated and final lesson video reassembled.",
    )


@router.patch("/questions/{question_id}", response_model=DeveloperQuestionItem)
def update_question(
    question_id: uuid.UUID,
    payload: DeveloperQuestionUpdateRequest,
    current_user: User = Depends(require_roles(*DEV_ROLES)),
    db: Session = Depends(get_db),
) -> DeveloperQuestionItem:
    q = db.get(Question, question_id)
    if q is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Question not found"
        )
    updates = payload.model_dump(exclude_unset=True)
    for field, value in updates.items():
        setattr(q, field, value)
    record_audit(
        db,
        action="question_edited",
        entity_type="question",
        entity_id=q.id,
        actor_id=current_user.id,
        metadata={"fields": list(updates.keys())},
    )
    db.commit()
    db.refresh(q)
    return _serialize_question(q)


# ---------------------------------------------------------------------------
# Review & publication
# ---------------------------------------------------------------------------


@router.post("/courses/{course_id}/review", response_model=ReviewDecisionResponse)
def review_course(
    course_id: uuid.UUID,
    payload: ReviewDecisionRequest,
    current_user: User = Depends(require_roles(*DEV_ROLES)),
    db: Session = Depends(get_db),
) -> ReviewDecisionResponse:
    course = _get_course_or_404(db, course_id)
    decision = payload.decision.strip().lower()
    if decision not in {"approved", "rejected", "needs_regeneration"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="decision must be one of: approved, rejected, needs_regeneration",
        )

    latest_job = _latest_job_for_course(db, course.id)

    review = PublicationReview(
        course_id=course.id,
        job_id=latest_job.id if latest_job else None,
        reviewer_id=current_user.id,
        decision=decision,
        notes=payload.notes,
        created_at=utcnow(),
    )
    db.add(review)
    db.flush()

    was_published = course.status == "published" or course.published_at is not None
    if decision in {"rejected", "needs_regeneration"}:
        course.status = "draft"
        course.published_at = None
        course.updated_at = utcnow()
        if was_published:
            record_audit(
                db,
                action="course_unpublished",
                entity_type="course",
                entity_id=course.id,
                actor_id=current_user.id,
                metadata={"reason": f"review_{decision}"},
            )

    if latest_job is not None:
        transition_job_status(
            db,
            latest_job,
            decision,
            stage="review",
            actor_id=current_user.id,
            message=payload.notes or f"Review decision: {decision}",
        )

    record_audit(
        db,
        action=f"course_review_{decision}",
        entity_type="course",
        entity_id=course.id,
        actor_id=current_user.id,
        metadata={
            "review_id": str(review.id),
            "job_id": str(latest_job.id) if latest_job else None,
            "notes": payload.notes,
            "course_status": course.status,
        },
    )
    db.commit()
    db.refresh(review)
    db.refresh(course)

    return ReviewDecisionResponse(
        review_id=review.id,
        course_id=course.id,
        job_id=latest_job.id if latest_job else None,
        decision=decision,
        course_status=course.status,
        message=(
            f"Course marked as {decision}."
            if decision == "approved"
            else f"Course marked as {decision} and unpublished (hidden from portals)."
        ),
    )


@router.post("/courses/{course_id}/publish", response_model=PublishActionResponse)
def publish_course(
    course_id: uuid.UUID,
    current_user: User = Depends(require_roles(*DEV_ROLES)),
    db: Session = Depends(get_db),
) -> PublishActionResponse:
    course = _get_course_or_404(db, course_id)

    lesson_count = int(
        db.scalar(select(func.count(Lesson.id)).where(Lesson.course_id == course.id)) or 0
    )
    if lesson_count == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot publish a course that has zero lessons.",
        )

    latest_job = _latest_job_for_course(db, course.id)
    if latest_job is not None:
        latest_review = _latest_review_for_course(db, course.id)
        if latest_review is None or latest_review.decision != "approved":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Course must be approved in review before publishing.",
            )

    course.status = "published"
    if course.published_at is None:
        course.published_at = utcnow()
    course.updated_at = utcnow()

    if latest_job is not None and latest_job.status != "published":
        transition_job_status(
            db,
            latest_job,
            "published",
            stage="published",
            actor_id=current_user.id,
            message="Course published.",
        )

    record_audit(
        db,
        action="course_published",
        entity_type="course",
        entity_id=course.id,
        actor_id=current_user.id,
        metadata={"job_id": str(latest_job.id) if latest_job else None},
    )
    db.commit()
    db.refresh(course)

    return PublishActionResponse(
        course_id=course.id,
        status=course.status,
        message="Course published to intended students.",
    )


@router.post("/courses/{course_id}/unpublish", response_model=PublishActionResponse)
def unpublish_course(
    course_id: uuid.UUID,
    current_user: User = Depends(require_roles(*DEV_ROLES)),
    db: Session = Depends(get_db),
) -> PublishActionResponse:
    course = _get_course_or_404(db, course_id)
    course.status = "draft"
    course.published_at = None
    course.updated_at = utcnow()
    record_audit(
        db,
        action="course_unpublished",
        entity_type="course",
        entity_id=course.id,
        actor_id=current_user.id,
    )
    db.commit()
    return PublishActionResponse(
        course_id=course.id,
        status=course.status,
        message="Course unpublished and returned to draft.",
    )


@router.post("/courses/{course_id}/archive", response_model=PublishActionResponse)
def archive_course(
    course_id: uuid.UUID,
    current_user: User = Depends(require_roles(*DEV_ROLES)),
    db: Session = Depends(get_db),
) -> PublishActionResponse:
    course = _get_course_or_404(db, course_id)
    course.status = "archived"
    course.updated_at = utcnow()
    record_audit(
        db,
        action="course_archived",
        entity_type="course",
        entity_id=course.id,
        actor_id=current_user.id,
    )
    db.commit()
    return PublishActionResponse(
        course_id=course.id,
        status=course.status,
        message="Course archived and hidden from portals.",
    )


# ---------------------------------------------------------------------------
# Assignments, enrollment & access management
# ---------------------------------------------------------------------------


@router.post("/courses/{course_id}/assign-teacher", response_model=AssignTeacherResponse)
def assign_teacher_to_course(
    course_id: uuid.UUID,
    payload: AssignTeacherRequest,
    current_user: User = Depends(require_roles(*DEV_ROLES)),
    db: Session = Depends(get_db),
) -> AssignTeacherResponse:
    course = _get_course_or_404(db, course_id)
    teacher = _find_user_by_email_and_role(db, payload.teacher_email, "teacher")
    institution_id = payload.institution_id or course.institution_id

    existing = db.scalars(
        select(TeacherAssignment).where(
            TeacherAssignment.teacher_id == teacher.id,
            TeacherAssignment.course_id == course.id,
            TeacherAssignment.class_id == payload.class_id,
        )
    ).first()
    if existing is None:
        existing = TeacherAssignment(
            teacher_id=teacher.id,
            institution_id=institution_id,
            course_id=course.id,
            class_id=payload.class_id,
            created_at=utcnow(),
        )
        db.add(existing)
        db.flush()
        record_audit(
            db,
            action="teacher_assigned",
            entity_type="course",
            entity_id=course.id,
            actor_id=current_user.id,
            metadata={
                "teacher_id": str(teacher.id),
                "teacher_email": teacher.email,
                "assignment_id": str(existing.id),
            },
        )
        db.commit()
        db.refresh(existing)

    return AssignTeacherResponse(
        assignment_id=existing.id,
        teacher_id=teacher.id,
        course_id=course.id,
        message="Teacher assigned to course.",
    )


@router.delete(
    "/courses/{course_id}/assign-teacher/{assignment_id}",
    response_model=AccessRemovalResponse,
)
def unassign_teacher_from_course(
    course_id: uuid.UUID,
    assignment_id: uuid.UUID,
    current_user: User = Depends(require_roles(*DEV_ROLES)),
    db: Session = Depends(get_db),
) -> AccessRemovalResponse:
    course = _get_course_or_404(db, course_id)
    assignment = db.scalars(
        select(TeacherAssignment).where(
            TeacherAssignment.id == assignment_id,
            TeacherAssignment.course_id == course.id,
        )
    ).first()
    if assignment is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Teacher assignment not found for this course",
        )
    teacher_id = str(assignment.teacher_id)
    db.delete(assignment)
    record_audit(
        db,
        action="teacher_unassigned",
        entity_type="course",
        entity_id=course.id,
        actor_id=current_user.id,
        metadata={"assignment_id": str(assignment_id), "teacher_id": teacher_id},
    )
    db.commit()
    return AccessRemovalResponse(removed=True, message="Teacher removed from course.")


@router.post("/courses/{course_id}/enroll-student", response_model=EnrollStudentResponse)
def enroll_student_in_course(
    course_id: uuid.UUID,
    payload: EnrollStudentRequest,
    current_user: User = Depends(require_roles(*DEV_ROLES)),
    db: Session = Depends(get_db),
) -> EnrollStudentResponse:
    course = _get_course_or_404(db, course_id)
    student = _find_user_by_email_and_role(db, payload.student_email, "student")
    institution_id = payload.institution_id or course.institution_id

    existing = db.scalars(
        select(Enrollment).where(
            Enrollment.student_id == student.id,
            Enrollment.course_id == course.id,
        )
    ).first()
    if existing is None:
        existing = Enrollment(
            student_id=student.id,
            institution_id=institution_id,
            course_id=course.id,
            class_id=payload.class_id,
            status="active",
            enrolled_at=utcnow(),
        )
        db.add(existing)
        db.flush()
    elif existing.status != "active":
        existing.status = "active"
        existing.institution_id = institution_id
        if payload.class_id is not None:
            existing.class_id = payload.class_id
        existing.enrolled_at = utcnow()
        db.flush()

    record_audit(
        db,
        action="student_enrolled",
        entity_type="course",
        entity_id=course.id,
        actor_id=current_user.id,
        metadata={
            "student_id": str(student.id),
            "student_email": student.email,
            "enrollment_id": str(existing.id),
        },
    )
    db.commit()
    db.refresh(existing)

    return EnrollStudentResponse(
        enrollment_id=existing.id,
        student_id=student.id,
        course_id=course.id,
        message="Student enrolled in course.",
    )


@router.delete(
    "/courses/{course_id}/enroll-student/{enrollment_id}",
    response_model=AccessRemovalResponse,
)
def unenroll_student_from_course(
    course_id: uuid.UUID,
    enrollment_id: uuid.UUID,
    current_user: User = Depends(require_roles(*DEV_ROLES)),
    db: Session = Depends(get_db),
) -> AccessRemovalResponse:
    course = _get_course_or_404(db, course_id)
    enrollment = db.scalars(
        select(Enrollment).where(
            Enrollment.id == enrollment_id,
            Enrollment.course_id == course.id,
        )
    ).first()
    if enrollment is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Student enrollment not found for this course",
        )
    enrollment.status = "inactive"
    record_audit(
        db,
        action="student_unenrolled",
        entity_type="course",
        entity_id=course.id,
        actor_id=current_user.id,
        metadata={
            "enrollment_id": str(enrollment.id),
            "student_id": str(enrollment.student_id),
        },
    )
    db.commit()
    return AccessRemovalResponse(
        removed=True,
        message="Student enrollment deactivated; student no longer sees this course.",
    )


@router.get("/courses/{course_id}/access", response_model=DeveloperCourseAccessResponse)
def get_course_access(
    course_id: uuid.UUID,
    current_user: User = Depends(require_roles(*DEV_ROLES)),
    db: Session = Depends(get_db),
) -> DeveloperCourseAccessResponse:
    course = _get_course_or_404(db, course_id)

    teacher_rows = db.execute(
        select(TeacherAssignment, User)
        .join(User, User.id == TeacherAssignment.teacher_id)
        .where(TeacherAssignment.course_id == course.id)
        .order_by(TeacherAssignment.created_at.desc())
    ).all()
    teachers = [
        AssignedTeacherItem(
            assignment_id=assignment.id,
            teacher_id=teacher.id,
            email=teacher.email,
            full_name=teacher.full_name,
            institution_id=assignment.institution_id,
            class_id=assignment.class_id,
            created_at=assignment.created_at,
        )
        for assignment, teacher in teacher_rows
    ]

    student_rows = db.execute(
        select(Enrollment, User)
        .join(User, User.id == Enrollment.student_id)
        .where(
            Enrollment.course_id == course.id,
            Enrollment.status == "active",
        )
        .order_by(Enrollment.enrolled_at.desc())
    ).all()
    students = [
        EnrolledStudentItem(
            enrollment_id=enrollment.id,
            student_id=student.id,
            email=student.email,
            full_name=student.full_name,
            institution_identifier=student.institution_identifier,
            institution_id=enrollment.institution_id,
            class_id=enrollment.class_id,
            status=enrollment.status,
            enrolled_at=enrollment.enrolled_at,
        )
        for enrollment, student in student_rows
    ]

    return DeveloperCourseAccessResponse(
        course_id=course.id,
        course_title=course.title,
        course_status=course.status,
        teachers=teachers,
        students=students,
    )


# ---------------------------------------------------------------------------
# Audit logs
# ---------------------------------------------------------------------------


@router.get("/audit-logs", response_model=list[AuditLogItem])
def get_audit_logs(
    action: str | None = Query(default=None),
    entity_type: str | None = Query(default=None),
    entity_id: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    current_user: User = Depends(require_roles(*DEV_ROLES)),
    db: Session = Depends(get_db),
) -> list[AuditLogItem]:
    rows = list_audit_logs(
        db,
        limit=limit,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
    )
    return [
        AuditLogItem(
            id=r.id,
            actor_id=r.actor_id,
            action=r.action,
            entity_type=r.entity_type,
            entity_id=r.entity_id,
            metadata_json=r.metadata_json,
            created_at=r.created_at,
        )
        for r in rows
    ]
