"""Path helpers for repository-relative storage."""

from __future__ import annotations

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
INPUT_ROOT = PROJECT_ROOT / "input"
CACHE_ROOT = PROJECT_ROOT / "cache"
TEXT_CACHE_ROOT = CACHE_ROOT / "text"


def get_project_root() -> Path:
    return PROJECT_ROOT


def get_input_root() -> Path:
    return INPUT_ROOT


def get_text_cache_root() -> Path:
    return TEXT_CACHE_ROOT
