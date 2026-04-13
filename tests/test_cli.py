"""CLI tests for the Phase 0 scaffold."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from typer.testing import CliRunner

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"

if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

import paper_reader.config as config_module
from paper_reader.cli import app
from paper_reader.config import get_settings

runner = CliRunner()
ENV_VAR_NAMES = (
    "DEEPSEEK_API_KEY",
    "DEEPSEEK_BASE_URL",
    "DEFAULT_MODEL",
)
FIXTURE_ENV_PATH = PROJECT_ROOT / "tests" / "fixtures" / "deepseek.env"


def clear_settings_cache() -> None:
    get_settings.cache_clear()


def unset_deepseek_env(monkeypatch) -> None:
    for env_name in ENV_VAR_NAMES:
        monkeypatch.delenv(env_name, raising=False)
    clear_settings_cache()


def normalized_lines(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if line.strip()]


def test_help_command(monkeypatch) -> None:
    unset_deepseek_env(monkeypatch)

    result = runner.invoke(app, ["--help"])

    assert result.exit_code == 0
    assert "config" in result.stdout


def test_config_reads_env_file_and_masks_key(monkeypatch) -> None:
    unset_deepseek_env(monkeypatch)
    monkeypatch.setattr(
        config_module,
        "find_dotenv",
        lambda *args, **kwargs: str(FIXTURE_ENV_PATH),
    )
    clear_settings_cache()
    result = runner.invoke(app, ["config"])

    assert result.exit_code == 0
    assert ".env found: yes" in result.stdout
    assert "DEEPSEEK_BASE_URL: https://example.deepseek.local" in result.stdout
    assert "DEFAULT_MODEL: deepseek-reasoner" in result.stdout
    assert "DEEPSEEK_API_KEY set: yes" in result.stdout
    assert "DEEPSEEK_API_KEY masked: sk-t...7890" in result.stdout


def test_config_uses_defaults_without_env(monkeypatch) -> None:
    unset_deepseek_env(monkeypatch)
    monkeypatch.setattr(
        config_module,
        "find_dotenv",
        lambda *args, **kwargs: "",
    )
    clear_settings_cache()
    result = runner.invoke(app, ["config"])

    assert result.exit_code == 0
    assert ".env found: no" in result.stdout
    assert "DEEPSEEK_BASE_URL: https://api.deepseek.com" in result.stdout
    assert "DEFAULT_MODEL: deepseek-chat" in result.stdout
    assert "DEEPSEEK_API_KEY set: no" in result.stdout
    assert "DEEPSEEK_API_KEY masked: <not set>" in result.stdout


def test_python_module_entrypoint_matches_cli(monkeypatch) -> None:
    unset_deepseek_env(monkeypatch)
    monkeypatch.chdir(PROJECT_ROOT)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-test-1234567890")
    monkeypatch.setenv("DEEPSEEK_BASE_URL", "https://example.deepseek.local")
    monkeypatch.setenv("DEFAULT_MODEL", "deepseek-reasoner")
    clear_settings_cache()

    cli_result = runner.invoke(app, ["config"])
    assert cli_result.exit_code == 0

    env = os.environ.copy()
    current_pythonpath = env.get("PYTHONPATH")
    env["PYTHONPATH"] = (
        str(SRC_ROOT)
        if not current_pythonpath
        else os.pathsep.join([str(SRC_ROOT), current_pythonpath])
    )

    module_result = subprocess.run(
        [sys.executable, "-m", "paper_reader", "config"],
        cwd=PROJECT_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert module_result.returncode == 0
    assert normalized_lines(module_result.stdout) == normalized_lines(cli_result.stdout)
