import os
from pathlib import Path

from dotenv import load_dotenv

# Project root directory
ROOT_DIR = Path(__file__).resolve().parents[2]

# Load environment variables from the root .env file
load_dotenv(ROOT_DIR / ".env")


class Settings:
    def __init__(self):
        # Application configuration
        self.APP_NAME = os.getenv("APP_NAME", "Twiggy Genie")
        self.APP_ENV = os.getenv("APP_ENV", "development")
        self.DEBUG = os.getenv("DEBUG", "false").lower() == "true"

        # Database configuration
        self.DATABASE_URL = os.getenv("DATABASE_URL")

        # Frontend configuration
        self.FRONTEND_ORIGIN = os.getenv("FRONTEND_ORIGIN", "http://localhost:5173")

        # Dataset directory
        self.DATA_DIR = ROOT_DIR / "data"

        # Business configuration
        self.CONFIRMATION_EXPIRY_SECONDS = int(
            os.getenv("CONFIRMATION_EXPIRY_SECONDS", "300")
        )

        self.HIGH_VALUE_ORDER_THRESHOLD = int(
            os.getenv("HIGH_VALUE_ORDER_THRESHOLD", "2000")
        )

        self.DEFAULT_DELIVERY_SPEED_KMPH = float(
            os.getenv("DEFAULT_DELIVERY_SPEED_KMPH", "20")
        )

        self.validate()

    def validate(self):
        if not self.DATABASE_URL:
            raise RuntimeError(
                "DATABASE_URL is missing. "
                "Configure it in the project root .env file."
            )

        if not self.DATABASE_URL.startswith("postgresql+psycopg://"):
            raise RuntimeError("DATABASE_URL must use the postgresql+psycopg driver.")

        if self.CONFIRMATION_EXPIRY_SECONDS <= 0:
            raise RuntimeError("CONFIRMATION_EXPIRY_SECONDS must be positive.")

        if self.HIGH_VALUE_ORDER_THRESHOLD <= 0:
            raise RuntimeError("HIGH_VALUE_ORDER_THRESHOLD must be positive.")

        if self.DEFAULT_DELIVERY_SPEED_KMPH <= 0:
            raise RuntimeError("DEFAULT_DELIVERY_SPEED_KMPH must be positive.")


settings = Settings()
