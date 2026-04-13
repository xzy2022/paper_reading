"""CLI entrypoints for paper_reader."""

from __future__ import annotations

import typer

from paper_reader.config import get_dotenv_path, get_settings, mask_secret

app = typer.Typer(
    no_args_is_help=True,
    help="CLI utilities for the paper_reader project.",
)


@app.callback()
def callback() -> None:
    """paper_reader CLI."""


@app.command("config")
def config_command() -> None:
    """Show the active configuration loaded from .env and the process environment."""
    settings = get_settings()
    dotenv_path = get_dotenv_path()

    typer.echo("paper_reader configuration")
    typer.echo(f".env found: {'yes' if dotenv_path else 'no'}")
    typer.echo(f".env path: {dotenv_path if dotenv_path else '<not found>'}")
    typer.echo(f"DEEPSEEK_BASE_URL: {settings.deepseek_base_url}")
    typer.echo(f"DEFAULT_MODEL: {settings.default_model}")
    typer.echo(f"DEEPSEEK_API_KEY set: {'yes' if settings.deepseek_api_key else 'no'}")
    typer.echo(f"DEEPSEEK_API_KEY masked: {mask_secret(settings.deepseek_api_key)}")


def main() -> None:
    app()
