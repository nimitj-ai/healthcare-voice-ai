"""
Healthcare Voice AI — Application Settings
Uses pydantic-settings for type-safe env var loading.
"""
from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ─── Application ─────────────────────────────────────────
    app_env: Literal["development", "staging", "production", "test"] = "development"
    app_secret_key: str = "CHANGE_ME_IN_PRODUCTION"
    app_debug: bool = True
    app_port: int = 8000
    app_host: str = "0.0.0.0"
    frontend_origin: str = "http://localhost:3000"

    # ─── Database ─────────────────────────────────────────────
    database_url: str = (
        "postgresql+asyncpg://app_user:app_password@localhost:5432/healthcare_voice_ai"
    )
    database_url_sync: str = (
        "postgresql://app_user:app_password@localhost:5432/healthcare_voice_ai"
    )
    database_pool_size: int = 10
    database_max_overflow: int = 20

    # ─── Redis ────────────────────────────────────────────────
    redis_url: str = "redis://localhost:6379/0"

    # ─── ElevenLabs ───────────────────────────────────────────
    elevenlabs_api_key: str = ""
    elevenlabs_agent_id: str = ""
    elevenlabs_voice_id_en: str = "EXAVITQu4vr4xnSDxMaL"
    elevenlabs_voice_id_hi: str = "EXAVITQu4vr4xnSDxMaL"

    # ─── Mistral AI (Primary Reasoning) ───────────────────────
    mistral_api_key: str = ""
    mistral_model: str = "mistral-medium-latest"

    # ─── Groq ─────────────────────────────────────────────────
    groq_api_key: str = ""
    groq_api_keys: str = ""
    groq_model: str = "qwen/qwen3.8-27b"

    # ─── Gmail / SMTP ─────────────────────────────────────────
    gmail_smtp_host: str = "smtp.gmail.com"
    gmail_smtp_port: int = 587
    gmail_sender_email: str = ""
    gmail_sender_password: str = ""
    gmail_sender_name: str = "City MultiCare Clinic"

    # ─── n8n Webhooks ─────────────────────────────────────────
    n8n_webhook_base_url: str = "http://localhost:5678/webhook"
    n8n_booking_confirmed_webhook: str = "/booking-confirmed"
    n8n_escalation_webhook: str = "/escalation-alert"
    n8n_cancellation_webhook: str = "/appointment-cancelled"
    n8n_webhook_secret: str = ""

    # ─── PII Encryption ───────────────────────────────────────
    pii_encryption_key: str = ""  # base64-encoded 32-byte AES key

    # ─── JWT ──────────────────────────────────────────────────
    jwt_secret_key: str = "CHANGE_ME_JWT_SECRET"
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 60
    jwt_refresh_token_expire_days: int = 7

    # ─── Clinic Info ──────────────────────────────────────────
    clinic_name: str = "City MultiCare Clinic"
    clinic_phone: str = "+91-80-1234-5678"
    clinic_address: str = "123, MG Road, Bangalore - 560001, Karnataka"
    clinic_maps_url: str = "https://maps.google.com/?q=City+MultiCare+Clinic"
    clinic_website: str = "https://citymulticare.example.com"

    # ─── Business Rules ───────────────────────────────────────
    slot_hold_seconds: int = 300
    max_slot_options_offered: int = 3
    booking_days_ahead: int = 14    # how many days into the future slots are offered

    # ─── Rate Limiting ────────────────────────────────────────
    rate_limit_per_minute: int = 60


@lru_cache
def get_settings() -> Settings:
    return Settings()
