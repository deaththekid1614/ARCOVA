from __future__ import annotations

import uuid

from app.workers.celery_app import celery_app


@celery_app.task(name="arcova.run_generation_job")
def run_generation_job_task(job_id: str, actor_id: str | None = None) -> dict:
    from app.services.generation_pipeline import run_generation_job

    run_generation_job(
        uuid.UUID(job_id),
        uuid.UUID(actor_id) if actor_id else None,
    )
    return {"job_id": job_id, "status": "dispatched"}


@celery_app.task(name="arcova.retry_generation_job")
def retry_generation_job_task(job_id: str, actor_id: str | None = None) -> dict:
    from app.db.session import SessionLocal
    from app.models import GenerationJob
    from app.services.generation_pipeline import (
        retry_generation_job,
        run_generation_job_in_session,
    )

    db = SessionLocal()
    try:
        job = db.get(GenerationJob, uuid.UUID(job_id))
        if job is None:
            return {"job_id": job_id, "status": "not_found"}
        retry_generation_job(
            db,
            job,
            actor_id=uuid.UUID(actor_id) if actor_id else None,
        )
        run_generation_job_in_session(
            db,
            job,
            actor_id=uuid.UUID(actor_id) if actor_id else None,
        )
        return {"job_id": job_id, "status": job.status}
    finally:
        db.close()


@celery_app.task(name="arcova.regenerate_scene_audio")
def regenerate_scene_audio_task(
    scene_row_id: str,
    narration_text: str | None = None,
) -> dict:
    """Optional Celery task: regenerate audio/timings/subtitles/QA for one LessonScene."""
    from app.db.session import SessionLocal
    from app.services.generation_pipeline import regenerate_scene_audio_in_session

    db = SessionLocal()
    try:
        scene, qa_items = regenerate_scene_audio_in_session(
            db,
            uuid.UUID(scene_row_id),
            narration_text=narration_text,
        )
        db.commit()
        return {
            "scene_row_id": str(scene.id),
            "scene_id": scene.scene_id,
            "duration_ms": scene.duration_ms,
            "audio_qa_passed": all(getattr(i, "passed", False) for i in qa_items),
        }
    finally:
        db.close()