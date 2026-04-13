"""Configuration helpers for paper_reader."""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Optional

from dotenv import find_dotenv, load_dotenv

DEFAULT_DEEPSEEK_BASE_URL = "https://api.deepseek.com"
DEFAULT_MODEL = "deepseek-chat"


def _load_dotenv() -> Optional[Path]:
    dotenv_path = find_dotenv(usecwd=True)
    if dotenv_path:
        load_dotenv(dotenv_path=dotenv_path, override=False)
        return Path(dotenv_path)

    load_dotenv(override=False)
    return None


# Load dotenv on import so every CLI invocation has configuration available.
_load_dotenv()


@dataclass(frozen=True)
class Settings:
    deepseek_api_key: Optional[str]
    deepseek_base_url: str
    default_model: str


def get_dotenv_path() -> Optional[Path]:
    dotenv_path = find_dotenv(usecwd=True)
    return Path(dotenv_path) if dotenv_path else None


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    _load_dotenv()
    return Settings(
        deepseek_api_key=os.getenv("DEEPSEEK_API_KEY") or None,
        deepseek_base_url=os.getenv(
            "DEEPSEEK_BASE_URL",
            DEFAULT_DEEPSEEK_BASE_URL,
        ),
        default_model=os.getenv("DEFAULT_MODEL", DEFAULT_MODEL),
    )


def mask_secret(secret: Optional[str]) -> str:
    if not secret:
        return "<not set>"

    if len(secret) <= 8:
        return "*" * len(secret)

    return f"{secret[:4]}...{secret[-4:]}"
