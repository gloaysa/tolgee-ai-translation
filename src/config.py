"""
Configuration management for Tolgee Translation Automation.

This module loads and validates all configuration from environment variables.
It uses Pydantic specifically to ensure strong typing and validation of:
- Tolgee credentials
- Groq AI settings
- Translation preferences (languages, batch sizes)
"""

import os
from typing import List

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    # Tolgee configuration
    tolgee_api_url: str = Field(
        default="http://localhost:8181", description="Tolgee server URL"
    )
    tolgee_api_key: str = Field(..., description="Tolgee API key for authentication")
    tolgee_project_id: int = Field(..., description="Tolgee project ID")

    # Groq configuration
    ai_api_url: str = Field(
        default="https://api.groq.com/openai/v1/chat/completions",
        description="Api url of your AI provider",
    )
    ai_api_key: str = Field(..., description="Groq API key for AI translations")
    ai_model: str = Field(
        default="llama-3.3-70b-versatile",
        description="Groq model to use for translations",
    )

    # Translation settings
    base_language: str = Field(
        default="en", description="Base language code (source for translations)"
    )
    target_languages: str = Field(
        default="es,fr,de", description="Comma-separated list of target language codes"
    )
    batch_size: int = Field(
        default=20, description="Number of keys to translate in a single API call"
    )
    max_retries: int = Field(
        default=3, description="Maximum number of retries for failed API calls"
    )

    # Rate limiting
    tolgee_requests_per_second: int = Field(
        default=10, description="Maximum number of requests per second to Tolgee API"
    )

    # Pagination
    tolgee_page_size: int = Field(
        default=50, description="Number of keys per page when fetching from Tolgee"
    )

    # Label configuration
    review_label: str = Field(
        default="ai-review", description="Label to add to AI-translated keys"
    )

    # Logging
    log_level: str = Field(
        default="DEBUG", description="Logging level (DEBUG, INFO, WARNING, ERROR)"
    )

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", case_sensitive=False, extra="ignore"
    )

    @field_validator("target_languages")
    @classmethod
    def validate_target_languages(cls, v: str) -> str:
        """Validate target languages format."""
        if not v or not v.strip():
            raise ValueError("target_languages cannot be empty")
        return v

    def get_target_languages_list(self) -> List[str]:
        """
        Helper: Get target languages as a list.

        Splits the comma-separated string into a clean list of language codes.
        """
        return [lang.strip() for lang in self.target_languages.split(",")]


# Global settings instance
_settings = None


def get_settings() -> Settings:
    """
    Get or create the global settings instance.

    Singleton pattern to avoid reloading environment variables multiple times.
    """
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings


def reload_settings() -> Settings:
    """Force reload settings from environment."""
    global _settings
    _settings = Settings()
    return _settings
