from __future__ import annotations

from celery import Celery

from app.config import settings

celery_app = Celery(
    "arcova",
    broker=settings.REDIS_URL,
    backend=settings.REDIS_URL,
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_default_queue="arcova",
    task_track_started=True,
    worker_prefetch_multiplier=1,
)

# Ensure tasks module is discovered when worker starts
celery_app.autodiscover_tasks(["app.workers"])