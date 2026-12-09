"""
Application configuration management using Pydantic Settings.

This module handles environment-based configuration using PostgreSQL schemas.
A single Supabase database is used with separate 'test' and 'prod' schemas.
Environment variables are loaded from .env file in development and from system
environment in production (e.g., Vercel).
"""

import os
from functools import lru_cache
from pathlib import Path
from typing import Literal, Optional

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent.parent


class Settings(BaseSettings):
    """
    Application settings loaded from environment variables.

    Environment Variables:
    - ENVIRONMENT: 'test' or 'production' (default: 'test')
    - SUPABASE_URL: Database URL
    - SUPABASE_PUB_KEY: Database publishable key
    - SUPABASE_SECRET_KEY: Database privileged secret key
    - API_V1_PREFIX: API version prefix (default: '/api/v1')
    - PROJECT_NAME: Project name (default: 'UTESCA Portal')
    - BASE_URL_PUBLIC: Public site base URL (required, no default)
    - BASE_URL_PORTAL: Portal base URL (required, no default)
    """

    # Environment configuration
    ENVIRONMENT: Literal["test", "production"] = "test"

    # API configuration
    API_V1_PREFIX: str = "/api/v1"
    PROJECT_NAME: str = "UTESCA Portal"

    # Server configuration
    SERVER_HOST: str = "127.0.0.1"  # Use 127.0.0.1 for local dev, 0.0.0.0 for Docker/production
    SERVER_PORT: int = 8000
    LOG_LEVEL: str = "INFO"  # Logging level: DEBUG, INFO, WARNING, ERROR, CRITICAL

    # Supabase credentials (single database with test and prod schemas)
    SUPABASE_URL: str
    SUPABASE_PUB_KEY: str
    SUPABASE_SECRET_KEY: str

    # Base URLs for different application contexts (required)
    BASE_URL_PUBLIC: str  # Public site for RSVP links in emails
    BASE_URL_PORTAL: str  # Portal for team member auth redirects

    # Short-lived JWT sessions created after a registration management token
    # has been verified. Required when registration session endpoints are used.
    REGISTRATION_SESSION_SECRET: Optional[str] = None
    REGISTRATION_SESSION_TTL_MINUTES: int = 15
    REGISTRATION_VERIFICATION_TOKEN_TTL_HOURS: int = 24
    REGISTRATION_MANAGEMENT_TOKEN_BEFORE_EVENT_HOURS: int = 24
    REGISTRATION_TICKET_TOKEN_AFTER_EVENT_HOURS: int = 24

    # Email configuration (Resend)
    RESEND_API_KEY: str
    EMAIL_FROM_ADDRESS: str = "no-reply@updates.utesca.ca"
    EMAIL_FROM_NAME: str = "UofT Engineering Students Consulting Association"
    EMAIL_REPLY_TO: str = "uoft.esca@gmail.com"  # Where replies are sent
    EMAIL_LOGO_URL: str = "https://utesca.ca/utesca-logo.png"

    # Email rate limiting (Resend limit: 2 requests/second)
    # Set to 1.8 RPS for safety margin to account for timing precision
    EMAIL_RATE_LIMIT_RPS: float = 1.8

    # CORS settings (for Next.js frontend)
    ALLOWED_ORIGINS: list[str] = [
        "http://localhost:3000",  # Local Next.js dev
        "https://utesca.ca",  # Production frontend
        "https://www.utesca.ca",
        "http://127.0.0.1:3000",
        "http://localhost:3001",
    ]

    # Discord webhook
    DISCORD_WEBHOOK_URL: str

    # Zeffy API key (Settings → Integrations → API), used to verify paid-event registrations
    ZEFFY_API_KEY: Optional[str] = None

    @field_validator("BASE_URL_PUBLIC", "BASE_URL_PORTAL")
    @classmethod
    def validate_base_url(cls, v: str) -> str:
        """
        Validate that base URLs are properly formatted.

        Args:
            v: URL value to validate

        Returns:
            Validated URL with trailing slash removed

        Raises:
            ValueError: If URL doesn't start with http:// or https://
        """
        if not v.startswith(("http://", "https://")):
            raise ValueError("Base URL must start with http:// or https://")
        # Remove trailing slash for consistency
        return v.rstrip("/")

    model_config = SettingsConfigDict(
        env_file=os.path.join(BASE_DIR, ".env"),
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",  # Ignore extra fields in .env
    )

    @property
    def db_schema(self) -> str:
        """
        Get the appropriate PostgreSQL schema based on environment.

        Returns:
            'test' for test environment
            'prod' for production environment
        """
        return "prod" if self.ENVIRONMENT == "production" else "test"

    @property
    def is_production(self) -> bool:
        """Check if running in production environment."""
        return self.ENVIRONMENT == "production"

    @property
    def is_test(self) -> bool:
        """Check if running in test environment."""
        return self.ENVIRONMENT == "test"


@lru_cache
def get_settings() -> Settings:
    """
    Get cached settings instance.

    Uses lru_cache to ensure settings are loaded only once.
    This is the recommended way to access settings throughout the app.

    Usage:
        from core.config import get_settings

        settings = get_settings()
        print(settings.db_schema)  # 'test' or 'prod' based on ENVIRONMENT
    """
    return Settings()  # type: ignore[call-arg]  # BaseSettings loads from env vars


# Convenience export
settings = get_settings()
