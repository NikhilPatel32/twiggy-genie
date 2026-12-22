import os
from pathlib import Path
from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parents[2]
load_dotenv(ROOT_DIR / ".env")


class Settings:
    def __init__(self):
        self.APP_NAME = os.getenv("APP_NAME", "Twiggy Genie")
        self.APP_ENV = os.getenv("APP_ENV", "development")
        self.DEBUG = os.getenv("DEBUG", "false").lower() == "true"
        self.DATABASE_URL = os.getenv("DATABASE_URL", "")
        if not self.DATABASE_URL.startswith("postgresql+psycopg://"):
            raise RuntimeError(
                "Set DATABASE_URL to postgresql+psycopg://... in root .env"
            )
        self.FRONTEND_ORIGIN = os.getenv("FRONTEND_ORIGIN", "http://localhost:5173")
        self.DATA_DIR = Path(os.getenv("DATA_DIR", str(ROOT_DIR / "data")))
        self.CONFIRMATION_EXPIRY_SECONDS = int(
            os.getenv("CONFIRMATION_EXPIRY_SECONDS", "300")
        )
        self.HIGH_VALUE_ORDER_THRESHOLD = int(
            os.getenv("HIGH_VALUE_ORDER_THRESHOLD", "2000")
        )
        self.DEFAULT_DELIVERY_SPEED_KMPH = float(
            os.getenv("DEFAULT_DELIVERY_SPEED_KMPH", "20")
        )
        self.ACCESS_TOKEN_EXPIRE_MINUTES = int(
            os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "1440")
        )
        self.GOOGLE_MAPS_API_KEY = os.getenv("GOOGLE_MAPS_API_KEY", "")
        self.GOOGLE_GEOCODING_ENABLED = (
            os.getenv("GOOGLE_GEOCODING_ENABLED", "false").lower() == "true"
        )
        self.GOOGLE_ROUTES_ENABLED = (
            os.getenv("GOOGLE_ROUTES_ENABLED", "false").lower() == "true"
        )
        self.ORDER_STEP_SECONDS = float(os.getenv("ORDER_STEP_SECONDS", "15"))
        self.SIMULATOR_ENABLED = (
            os.getenv("SIMULATOR_ENABLED", "true").lower() == "true"
        )
        self.EVAL_TOKEN_ENABLED = (
            os.getenv("EVAL_TOKEN_ENABLED", "true").lower() == "true"
        )
        if (
            min(
                self.CONFIRMATION_EXPIRY_SECONDS,
                self.HIGH_VALUE_ORDER_THRESHOLD,
                self.DEFAULT_DELIVERY_SPEED_KMPH,
                self.ACCESS_TOKEN_EXPIRE_MINUTES,
                self.ORDER_STEP_SECONDS,
            )
            <= 0
        ):
            raise RuntimeError("Business settings must be positive")
        if (
            self.GOOGLE_GEOCODING_ENABLED or self.GOOGLE_ROUTES_ENABLED
        ) and not self.GOOGLE_MAPS_API_KEY:
            raise RuntimeError("Google Maps enabled but API key is missing")


settings = Settings()
