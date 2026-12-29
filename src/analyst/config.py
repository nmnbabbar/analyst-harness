from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field, PositiveInt, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="ANALYST_",
        extra="ignore",
    )

    data_dir: Path = Path("var")
    api_token: SecretStr | None = Field(None, min_length=24, repr=False)
    gmail_client_file: Path | None = None
    gmail_polling: bool = False
    gmail_sending: bool = False
    gmail_auto_reply: bool = False
    gmail_mailbox: str = "analyst.harness@gmail.com"
    max_artifact_bytes: PositiveInt = 16 * 1024 * 1024
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    log_format: Literal["terminal", "json"] = "terminal"
    langsmith_tracing: bool = Field(True, validation_alias="LANGSMITH_TRACING")
    langsmith_api_key: SecretStr | None = Field(
        None, validation_alias="LANGSMITH_API_KEY", repr=False
    )
    trace_content: bool = False
    langsmith_agent_id: str | None = Field(
        None,
        validation_alias="LANGSMITH_AGENT_ID",
        pattern=r"^[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?$",
    )
    langsmith_agent_environment: Literal[
        "local", "development", "staging", "production"
    ] = Field("local", validation_alias="LANGSMITH_AGENT_ENVIRONMENT")
    langsmith_project: str | None = Field(None, validation_alias="LANGSMITH_PROJECT")
    langsmith_endpoint: str | None = Field(None, validation_alias="LANGSMITH_ENDPOINT")
    langsmith_workspace_id: str | None = Field(
        None, validation_alias="LANGSMITH_WORKSPACE_ID"
    )
    gemini_api_key: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("GEMINI_API_KEY", "ANALYST_GEMINI_API_KEY"),
        repr=False,
    )
    gemini_model: str = Field(
        default="gemini-3.1-flash-lite", pattern=r"^gemini-[a-zA-Z0-9.-]+$"
    )

    @property
    def model_configured(self) -> bool:
        return bool(
            self.gemini_api_key and self.gemini_api_key.get_secret_value().strip()
        )
