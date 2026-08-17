from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    gemini_api_key: str = ""

    gemini_planner_model: str = "gemini-pro-latest"
    gemini_drafter_model: str = "gemini-pro-latest"
    gemini_vision_model: str = "gemini-pro-latest"
    gemini_flash_model: str = "gemini-flash-latest"
    gemini_embed_model: str = "gemini-embedding-001"
    use_local_embeddings: bool = False

    database_url: str = "sqlite+aiosqlite:///./data/app.db"
    chroma_dir: str = "./data/chroma"
    bm25_path: str = "./data/bm25/bm25.pkl"
    upload_dir: str = "./data/uploads"

    tesseract_cmd: str = "tesseract"
    ocr_dpi: int = 400
    ocr_low_conf: int = 75
    text_density_low: float = 0.0005
    non_alpha_high: float = 0.4

    retrieval_top_k: int = 12
    rerank_top_k: int = 6
    rrf_k: int = 60

    max_tool_calls_per_subq: int = 6

    playbook_min_support: int = 2
    playbook_min_confidence: float = 0.5

    cors_origins: str = "http://localhost:3000"

    def ensure_dirs(self) -> None:
        for p in (self.chroma_dir, Path(self.bm25_path).parent, self.upload_dir):
            Path(p).mkdir(parents=True, exist_ok=True)
        db_path = self.database_url.split("///", 1)[-1]
        if db_path and not db_path.startswith(":memory:"):
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


settings = Settings()
settings.ensure_dirs()
