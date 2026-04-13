"""Path helpers for repository-relative storage."""

from __future__ import annotations

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
INPUT_ROOT = PROJECT_ROOT / "input"
CACHE_ROOT = PROJECT_ROOT / "cache"
TEXT_CACHE_ROOT = CACHE_ROOT / "text"
PROMPTS_ROOT = PROJECT_ROOT / "prompts"
GOLDENS_ROOT = PROJECT_ROOT / "goldens"
OUTPUT_ROOT = PROJECT_ROOT / "output"
EVALS_OUTPUT_ROOT = OUTPUT_ROOT / "evals"


def get_project_root() -> Path:
    return PROJECT_ROOT


def get_input_root() -> Path:
    return INPUT_ROOT


def get_text_cache_root() -> Path:
    return TEXT_CACHE_ROOT


def get_prompts_root() -> Path:
    return PROMPTS_ROOT


def get_goldens_root() -> Path:
    return GOLDENS_ROOT


def get_output_root() -> Path:
    return OUTPUT_ROOT


def get_evals_output_root() -> Path:
    return EVALS_OUTPUT_ROOT
