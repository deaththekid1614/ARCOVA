from __future__ import annotations

import threading

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.db.session import SessionLocal
from app.routers import auth, developer, media, student, teacher
from app.services.generation_pipeline import ensure_main_institution, resume_stuck_jobs

app = FastAPI(
    title="ARCOVA API",
    version="0.5.0",
    description="Shared backend API for ARCOVA student, teacher, and internal portals.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:5174",
        "http://127.0.0.1:5174",
        "http://localhost:5175",
        "http://127.0.0.1:5175",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(student.router)
app.include_router(teacher.router)
app.include_router(media.router)
app.include_router(developer.router)


def _startup_bootstrap() -> None:
    db = SessionLocal()
    try:
        ensure_main_institution(db)
        db.commit()
    except Exception:
        db.rollback()
    finally:
        db.close()
    try:
        resume_stuck_jobs()
    except Exception:
        pass


@app.on_event("startup")
def _on_startup() -> None:
    threading.Thread(target=_startup_bootstrap, daemon=True).start()


@app.get("/health", tags=["health"])
def health_check() -> dict[str, str]:
    return {
        "status": "ok",
        "environment": settings.APP_ENV,
        "service": "arcova-api",
    }