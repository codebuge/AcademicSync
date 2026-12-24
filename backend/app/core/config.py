from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import Optional

class Settings(BaseSettings):
    PROJECT_NAME: str = "Summer GPA Tracker & Transcript Parser"
    API_V1_STR: str = "/api"
    SECRET_KEY: Optional[str] = None
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 7  # 7 days

    # Database
    DATABASE_URL: str = "sqlite:///./gpa_tracker.db"

    # Supabase config
    SUPABASE_URL: Optional[str] = None
    SUPABASE_SERVICE_ROLE_KEY: Optional[str] = None
    SUPABASE_JWT_SECRET: Optional[str] = None

    # OCR & Google Vision
    GOOGLE_VISION_API_KEY: Optional[str] = None
    GOOGLE_APPLICATION_CREDENTIALS: Optional[str] = None

    # Anthropic API — used only by coach.py to narrate pre-computed numbers.
    # Absent key = coach fails closed and the API returns structured
    # recommendations with source_validated: false.
    ANTHROPIC_API_KEY: Optional[str] = None

    # Email reminders (app/send_reminders.py). No SMTP_HOST = the feature is off.
    SMTP_HOST: Optional[str] = None
    SMTP_PORT: int = 587
    SMTP_USER: Optional[str] = None
    SMTP_PASSWORD: Optional[str] = None
    EMAIL_FROM: Optional[str] = None  # defaults to SMTP_USER
    APP_URL: str = "http://localhost:3000"  # for links in emails

    # Academic standing thresholds.
    # ponytail: settings rather than a `standing_thresholds` table — there is
    # no institution dimension in this schema yet, so a table would be a
    # single unvarying row. When multi-university support lands (backlog
    # Tier 2 #7), move these to institution_grade_scales' sibling table and
    # read them per institution; the notification code already takes them as
    # parameters rather than reading the settings directly.
    PROBATION_CGPA: float = 2.0
    HONORS_CGPA: float = 3.5

    # Grade replacement policy for retaken courses:
    #   replace  -> the newer attempt supersedes the original
    #   best_of  -> the highest-scoring attempt counts, others are dropped
    #   all      -> every attempt counts (no replacement)
    RETAKE_POLICY: str = "replace"

    # Redis for rate limiting (standard Redis URL or Upstash REST)
    REDIS_URL: Optional[str] = None
    UPSTASH_REDIS_REST_URL: Optional[str] = None
    UPSTASH_REDIS_REST_TOKEN: Optional[str] = None

    # CORS allowed origins (comma-separated)
    ALLOWED_ORIGINS: str = "http://localhost:3000,http://127.0.0.1:3000"

    # Environment
    RAILWAY_ENVIRONMENT: Optional[str] = None

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

settings = Settings()

