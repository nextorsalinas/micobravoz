"""Application configuration and domain constants."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

CATEGORIES: tuple[str, ...] = (
    "Peinados",
    "Cortes",
    "Uñas",
    "Maquillaje",
    "Servicio capilar",
    "Otros",
)


@dataclass(frozen=True)
class Settings:
    """Runtime settings loaded from environment variables."""

    pey_api_key: str
    pey_api_base_url: str
    pey_webhook_secret: str
    gemini_api_key: str
    gemini_live_model: str
    gemini_text_model: str
    aws_region: str = "us-east-2"
    dynamodb_cobros_table: str = ""
    dynamodb_citas_table: str = ""
    dynamodb_tienda_cobros_table: str = ""
    max_charge_amount: float = 2000.0
    rate_limit_per_minute: int = 15
    dedup_window_seconds: int = 30
    woocommerce_webhook_url: str = ""
    woocommerce_webhook_secret: str = ""
    woocommerce_api_token: str = ""

    @property
    def gemini_configured(self) -> bool:
        """Return True when Gemini API key is available."""
        return bool(self.gemini_api_key)


def build_genai_client(settings: Settings):
    """Create a Google GenAI client using an API key."""
    from google import genai

    return genai.Client(api_key=settings.gemini_api_key)


def get_settings() -> Settings:
    """Return a fresh Settings snapshot from environment variables."""
    return Settings(
        pey_api_key=os.getenv("PEY_API_KEY", "").strip(),
        pey_api_base_url=os.getenv("PEY_API_BASE_URL", "https://api.pey.mx").strip().rstrip("/"),
        pey_webhook_secret=os.getenv("PEY_WEBHOOK_SECRET", "").strip(),
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_live_model=os.getenv(
            "GEMINI_LIVE_MODEL",
            "gemini-2.5-flash-native-audio-preview-12-2025",
        ).strip(),
        gemini_text_model=os.getenv("GEMINI_TEXT_MODEL", "gemini-2.5-flash").strip(),
        aws_region=os.getenv("AWS_REGION", "us-east-2").strip() or "us-east-2",
        dynamodb_cobros_table=os.getenv("DYNAMODB_COBROS_TABLE", "").strip(),
        dynamodb_citas_table=os.getenv("DYNAMODB_CITAS_TABLE", "").strip(),
        dynamodb_tienda_cobros_table=os.getenv("DYNAMODB_TIENDA_COBROS_TABLE", "").strip(),
        max_charge_amount=float(os.getenv("MAX_CHARGE_AMOUNT", "2000").strip() or "2000"),
        rate_limit_per_minute=int(os.getenv("RATE_LIMIT_PER_MINUTE", "15").strip() or "15"),
        dedup_window_seconds=int(os.getenv("DEDUP_WINDOW_SECONDS", "30").strip() or "30"),
        woocommerce_webhook_url=os.getenv("WOOCOMMERCE_WEBHOOK_URL", "").strip(),
        woocommerce_webhook_secret=os.getenv("WOOCOMMERCE_WEBHOOK_SECRET", "").strip(),
        woocommerce_api_token=os.getenv("WOOCOMMERCE_API_TOKEN", "").strip(),
    )
