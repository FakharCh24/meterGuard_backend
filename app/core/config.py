import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent.parent

# Real environment variables win over values in the .env file.
load_dotenv(BACKEND_DIR / ".env")


class Settings:
    database_url: str = os.getenv(
        "DATABASE_URL", f"sqlite:///{(BACKEND_DIR / 'meterguard.db').as_posix()}"
    )
    jwt_secret: str = os.getenv("JWT_SECRET", "dev-secret-change-me")
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = int(os.getenv("JWT_EXPIRE_MINUTES", str(60 * 24 * 7)))
    artifact_dir: Path = Path(
        os.getenv("MODEL_ARTIFACT_DIR", str(BACKEND_DIR / "artifacts"))
    )
    tariff_path: Path = Path(
        os.getenv("TARIFF_PATH", str(BACKEND_DIR / "tariff.json"))
    )
    min_history_months: int = int(os.getenv("MIN_HISTORY_MONTHS", "6"))
    min_anomaly_months: int = int(os.getenv("MIN_ANOMALY_MONTHS", "8"))
    cors_origins: str = os.getenv("CORS_ORIGINS", "*")

    def __init__(self) -> None:
        # Neon, Render and Heroku hand out plain postgres:// or postgresql://
        # URLs. SQLAlchemy 2.1 maps those to the psycopg (v3) driver, but this
        # project installs psycopg2, so name the driver explicitly.
        for prefix in ("postgres://", "postgresql://"):
            if self.database_url.startswith(prefix):
                self.database_url = "postgresql+psycopg2://" + self.database_url[len(prefix):]
                break


settings = Settings()
