from dataclasses import dataclass, field
import os
import re
from urllib.parse import urlsplit

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

API_ORIGIN = "https://tapi.bale.ai"
_FAKE_ORIGINS = {"http://bale-fake:8080", "http://127.0.0.1:8080"}


def enabled() -> bool:
    return os.getenv("BALE_ENABLED", "false").lower() in {"1", "true"}


def bot_link() -> str:
    username = os.getenv("BALE_BOT_USERNAME", "").strip().removeprefix("@")
    return f"https://ble.ir/{username}" if re.fullmatch(r"[A-Za-z0-9_]{3,64}", username) else ""


def _number(name: str, default: int, low: int, high: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except ValueError:
        raise ImproperlyConfigured(f"{name} must be an integer.") from None
    if not low <= value <= high:
        raise ImproperlyConfigured(f"{name} must be between {low} and {high}.")
    return value


def web_url(path: str) -> str:
    """Only server-constructed paths are appended to the configured CRM origin."""
    base = str(getattr(settings, "WEB_URL", "")).rstrip("/")
    try:
        url = urlsplit(base)
    except ValueError:
        return ""
    if url.scheme not in {"http", "https"} or not url.hostname or url.username or url.query or url.fragment:
        return ""
    return base + "/" + path.lstrip("/")


@dataclass(frozen=True)
class Config:
    token: str = field(repr=False)
    api_origin: str
    username: str
    poll_seconds: int
    batch_size: int
    retry_limit: int
    retention_days: int

    @classmethod
    def from_env(cls) -> "Config":
        name = os.getenv("BALE_BOT_USERNAME", "").strip().removeprefix("@")
        token = os.getenv("BALE_BOT_TOKEN", "").strip()
        # Compose secrets can be mounted without propagating the token to the API container.
        path = os.getenv("BALE_BOT_TOKEN_FILE")
        if path and not token:
            try:
                with open(path, encoding="utf-8") as file:
                    token = file.read(512).strip()
            except OSError:
                raise ImproperlyConfigured("Unable to read BALE_BOT_TOKEN_FILE.") from None
        origin = os.getenv("BALE_API_BASE_URL", API_ORIGIN).rstrip("/")
        if origin != API_ORIGIN and not (origin in _FAKE_ORIGINS and token == "fake:test"):
            raise ImproperlyConfigured("BALE_API_BASE_URL is outside the Bale API allowlist.")
        if not re.fullmatch(r"[0-9]{4,}:[A-Za-z0-9_-]{12,128}", token) and not (
            origin in _FAKE_ORIGINS and token == "fake:test"
        ):
            raise ImproperlyConfigured("Set a valid BALE_BOT_TOKEN or BALE_BOT_TOKEN_FILE.")
        if name and not re.fullmatch(r"[A-Za-z0-9_]{3,64}", name):
            raise ImproperlyConfigured("BALE_BOT_USERNAME is invalid.")
        return cls(
            token, origin, name,
            _number("BALE_POLL_TIMEOUT_SECONDS", 15, 1, 30),
            _number("BALE_DELIVERY_BATCH_SIZE", 20, 1, 100),
            _number("BALE_RETRY_LIMIT", 8, 1, 20),
            _number("BALE_RETENTION_DAYS", 14, 2, 90),
        )
