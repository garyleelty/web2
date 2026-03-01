from pydantic_settings import BaseSettings
from pydantic import Field
from typing import Optional
from functools import lru_cache


class Settings(BaseSettings):
    api_key: str = Field(default="web2api-default-key", alias="API_KEY")
    jwt_secret: str = Field(default="web2api-jwt-secret", alias="JWT_SECRET")
    encryption_key: str = Field(default="web2api-encryption-key-32b!", alias="ENCRYPTION_KEY")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    browser_headless: bool = Field(default=False, alias="BROWSER_HEADLESS")
    browser_timeout: int = Field(default=30000, alias="BROWSER_TIMEOUT")
    session_storage_path: str = Field(default="./data/sessions", alias="SESSION_STORAGE_PATH")
    server_host: str = Field(default="0.0.0.0", alias="SERVER_HOST")
    server_port: int = Field(default=8000, alias="SERVER_PORT")

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8", "extra": "ignore"}


@lru_cache
def get_settings() -> Settings:
    return Settings()
