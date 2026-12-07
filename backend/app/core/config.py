from pydantic_settings import BaseSettings
from pathlib import Path
from pydantic import Field, SecretStr


class Settings(BaseSettings):
    DATABASE_URL: str = "mysql+pymysql://luotu:luotu123@localhost:3306/luotu"
    ANALYTICS_DATABASE_URL: str = "mysql+pymysql://luotu:luotu123@localhost:3306/luotu_analytics"
    DATABASE_POOL_SIZE: int = 20
    DATABASE_MAX_OVERFLOW: int = 30
    DATABASE_POOL_TIMEOUT: int = 60
    DATABASE_POOL_RECYCLE: int = 1800
    CLEAN_BACKGROUND_ENABLED: bool = True
    SECRET_KEY: str = "luotu-change-me-in-production"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24  # 24 小时
    UPLOAD_DIR: str = "./uploads"
    EXPORT_DIR: str = "./exports"
    MAX_UPLOAD_SIZE_MB: int = 2048
    CORS_ORIGINS: list[str] = ["http://localhost:5173", "http://localhost:3000"]
    TRANSLATION_ENABLED: bool = False
    TRANSLATION_PROVIDER: str = "azure"
    TRANSLATION_TARGET_LANG: str = "zh-Hans"
    TRANSLATION_TIMEOUT_SECONDS: int = 10
    AZURE_TRANSLATOR_KEY: str = ""
    AZURE_TRANSLATOR_REGION: str = ""
    AZURE_TRANSLATOR_ENDPOINT: str = "https://api.cognitive.microsofttranslator.com"
    LLM_ENABLED: bool = False
    OPENCODE_API_KEY: SecretStr = SecretStr("")
    LLM_TIMEOUT_SECONDS: float = Field(default=60, ge=1, le=300)
    LLM_MAX_OUTPUT_TOKENS: int = Field(default=4096, ge=1, le=16384)

    model_config = {"env_file": ".env"}


settings = Settings()

# 确保目录存在
Path(settings.UPLOAD_DIR).mkdir(parents=True, exist_ok=True)
Path(settings.EXPORT_DIR).mkdir(parents=True, exist_ok=True)
