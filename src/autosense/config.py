"""Explicit settings acquisition. Offline execution does not consult live settings."""

import os
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, ValidationError

from .contracts import Contract, Mode
from .errors import ConfigError, MissingCredential

DEFAULT_MODEL = "gemini-3.6-flash"
PROJECT_ENV = (
    Path(__file__).resolve().parents[2] / ".env"
    if Path(__file__).resolve().parent.parent.name == "src"
    else None
)
ALLOWED = {
    "GOOGLE_API_KEY",
    "GEMINI_API_KEY",
    "AUTOSENSE_GEMINI_MODEL",
    "AUTOSENSE_REQUEST_TIMEOUT",
    "AUTOSENSE_MAX_ATTEMPTS",
    "AUTOSENSE_LOG_LEVEL",
    "AUTOSENSE_PORT",
}


def _local_settings(path: Path | None) -> dict[str, str]:
    if path is None:
        return {}
    try:
        if path.is_symlink() or path.is_junction():
            raise ConfigError()
        if not path.exists():
            return {}
        if not path.is_file() or path.stat().st_size > 8192:
            raise ConfigError()
        values = {}
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            name, sep, value = line.partition("=")
            if not sep or name not in ALLOWED or name in values:
                raise ConfigError()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
                value = value[1:-1]
            if not re.fullmatch(r"[A-Za-z0-9._-]*", value):
                raise ConfigError()
            values[name] = value
        return values
    except (OSError, UnicodeError):
        raise ConfigError() from None


class Settings(Contract):
    mode: Mode
    key: SecretStr | None = Field(default=None, repr=False, exclude=True)
    model: str = Field(default=DEFAULT_MODEL, pattern=r"^[a-zA-Z0-9.-]{1,80}$")
    timeout: int = Field(default=30, ge=1, le=30)
    max_attempts: int = Field(default=2, ge=1, le=2)
    log_level: Literal["INFO", "WARNING"] = "INFO"
    host: Literal["127.0.0.1"] = "127.0.0.1"
    port: int = Field(default=8765, ge=1024, le=65535)


def load_settings(mode: Mode, env: Mapping[str, str] | None = None) -> Settings:
    source: Mapping[str, str] = os.environ if env is None else env
    if env is None and mode == "live":
        local = _local_settings(PROJECT_ENV)
        if any(source.get(k) for k in ("GOOGLE_API_KEY", "GEMINI_API_KEY")):
            local.pop("GOOGLE_API_KEY", None)
            local.pop("GEMINI_API_KEY", None)
        source = local | {k: v for k, v in source.items() if k in ALLOWED or k == "AUTOSENSE_HOST"}
    values: dict[str, object] = {
        "mode": mode,
        "log_level": source.get("AUTOSENSE_LOG_LEVEL", "INFO"),
    }
    try:
        values["port"] = int(source.get("AUTOSENSE_PORT", "8765"))
        if "AUTOSENSE_HOST" in source:
            raise ConfigError()
        if mode == "live":
            values.update(
                model=source.get("AUTOSENSE_GEMINI_MODEL", DEFAULT_MODEL),
                timeout=int(source.get("AUTOSENSE_REQUEST_TIMEOUT", "30")),
                max_attempts=int(source.get("AUTOSENSE_MAX_ATTEMPTS", "2")),
            )
            key = (
                source.get("GOOGLE_API_KEY", "").strip() or source.get("GEMINI_API_KEY", "").strip()
            )
            if not key or key.casefold() in {"placeholder", "your-api-key", "changeme"}:
                raise MissingCredential()
            values["key"] = SecretStr(key)
        return Settings.model_validate(values)
    except (ValidationError, ValueError):
        raise ConfigError() from None
