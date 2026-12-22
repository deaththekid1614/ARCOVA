from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    APP_ENV: str = "development"
    DATABASE_URL: str = "postgresql+psycopg://arcova:arcova@localhost:5432/arcova"
    REDIS_URL: str = "redis://localhost:6379/0"
    JWT_SIGNING_KEY: str = "change_me_super_secret_key_for_local_dev_only_1234567890"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60

    OBJECT_STORAGE_ENDPOINT: str | None = None
    OBJECT_STORAGE_BUCKET: str | None = None
    OBJECT_STORAGE_ACCESS_KEY: str | None = None
    OBJECT_STORAGE_SECRET_KEY: str | None = None

    AI_TEXT_PROVIDER: str | None = None
    AI_TEXT_API_KEY: str | None = None
    AI_VOICE_PROVIDER: str | None = None
    AI_VOICE_API_KEY: str | None = None
    AI_VIDEO_PROVIDER: str | None = None
    AI_VIDEO_API_KEY: str | None = None

    # Engine selection flags (anti-clash contract)
    VISUAL_ENGINE: str = "placeholder_2d"
    VIDEO_ENGINE: str = "placeholder"

    # Stage 2 — local media + gamification defaults
    MEDIA_DIR: str = "media"
    MEDIA_BASE_URL: str = "http://127.0.0.1:8000/media"
    DAILY_XP_GOAL: int = 50
    XP_LESSON_COMPLETE: int = 10
    XP_ASSESSMENT_BASE: int = 15

    # Stage 3 — internal content operations
    SOURCE_STORAGE_DIR: str = "storage/sources"
    MAX_UPLOAD_MB: int = 20
    USE_CELERY_WORKER: bool = False
    MFA_ISSUER: str = "ARCOVA"
    MFA_TOTP_VALID_WINDOW: int = 1

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()