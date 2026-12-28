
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
    ASSET_STORAGE_BACKEND: str = "local"
    OBJECT_STORAGE_REGION: str = "us-east-1"
    OBJECT_STORAGE_KEY_PREFIX: str = ""

    # AI text generation — Stage 5B
    AI_LESSON_DIRECTOR_TEXT_PROVIDER: str | None = None
    AI_LESSON_DIRECTOR_TEXT_API_KEY: str | None = None
    AI_LESSON_DIRECTOR_TEXT_MODEL: str | None = None
    AI_LESSON_DIRECTOR_TEXT_API_BASE_URL: str | None = None
    AI_VISUAL_DIRECTOR_TEXT_PROVIDER: str | None = None
    AI_VISUAL_DIRECTOR_TEXT_API_KEY: str | None = None
    AI_VISUAL_DIRECTOR_TEXT_MODEL: str | None = None
    AI_VISUAL_DIRECTOR_TEXT_API_BASE_URL: str | None = None
    # Legacy shared text-provider fields remain supported for older .env files.
    AI_TEXT_PROVIDER: str | None = None
    AI_TEXT_API_KEY: str | None = None
    AI_TEXT_MODEL: str | None = None
    AI_TEXT_API_BASE_URL: str | None = None
    AI_TEXT_TIMEOUT_SECONDS: int = 60
    AI_TEXT_MAX_RETRIES: int = 2
    AI_TEXT_MAX_OUTPUT_TOKENS: int = 4096
    AI_TEXT_REPAIR_ATTEMPTS: int = 1
    AI_TEXT_TOKENS_PER_MINUTE: int = 8000

    # AI voice generation
    AI_VOICE_PROVIDER: str = "kokoro"
    AI_VOICE_API_KEY: str | None = None
    AI_VOICE_API_BASE_URL: str = "https://api.groq.com/openai/v1"
    AI_VOICE_TIMEOUT_SECONDS: int = 60
    AI_VOICE_ALIGNMENT_PROVIDER: str = "auto"
    GROQ_TTS_MODEL: str = "canopylabs/orpheus-v1-english"
    GROQ_TTS_VOICE: str = "daniel"
    GROQ_STT_MODEL: str = "whisper-large-v3-turbo"

    # AI video generation
    AI_VIDEO_PROVIDER: str | None = None
    AI_VIDEO_API_KEY: str | None = None

    # Engine selection flags (anti-clash contract)
    VISUAL_ENGINE: str = "pillow_ffmpeg"
    VIDEO_ENGINE: str = "ffmpeg"
    VISUAL_RENDER_WIDTH: int = 1280
    VISUAL_RENDER_HEIGHT: int = 720
    VISUAL_RENDER_TIMEOUT_SECONDS: int = 120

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
    CELERY_WORKER_CONCURRENCY: int = 2
    CELERY_TASK_SOFT_TIME_LIMIT_SECONDS: int = 3300
    CELERY_TASK_TIME_LIMIT_SECONDS: int = 3600
    MFA_ISSUER: str = "ARCOVA"
    MFA_TOTP_VALID_WINDOW: int = 1

    # Stage 4 — audio/voice pipeline
    VOICE_DEFAULT_PROFILE: str = "alby_default"
    VOICE_DEFAULT_MODEL: str = "local-synth-v1"
    AUDIO_SAMPLE_RATE: int = 24000
    AUDIO_CHANNELS: int = 1
    AUDIO_LOUDNESS_LUFS: float = -16.0
    AUDIO_TRUE_PEAK_DB: float = -1.5
    AUDIO_PLAYBACK_FORMAT: str = "mp3"
    AUDIO_PLAYBACK_BITRATE: str = "128k"
    AUDIO_CACHE_ENABLED: bool = True
    ASSEMBLY_VIDEO_FPS: int = 24
    ASSEMBLY_SYNC_POLICY: str = "extend_visual_never_truncate_narration"

    # Stage 4/5 persistence & reliability
    # Return the operator response promptly and continue generation in the
    # configured background path so the portal can keep polling job state.
    SYNC_GENERATION: bool = False
    MAIN_INSTITUTION_CODE: str = "ARCOVA-MAIN"
    MAIN_INSTITUTION_NAME: str = "ARCOVA Academy"

    # Stage 5A — real TTS (Kokoro) + word alignment (faster-whisper)
    KOKORO_REPO_ID: str = "hexgrad/Kokoro-82M"
    KOKORO_LANG_CODE: str = "a"
    KOKORO_VOICE: str = "af_heart"
    KOKORO_SPEED: float = 1.0
    KOKORO_DEVICE: str = "cpu"

    WHISPER_MODEL_SIZE: str = "base"
    WHISPER_DEVICE: str = "cpu"
    WHISPER_COMPUTE_TYPE: str = "int8"

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
