"""Minimal DeepSeek client using the OpenAI-compatible API."""

from __future__ import annotations

from typing import Any, TypeVar

from pydantic import BaseModel
from tenacity import Retrying, retry_if_exception_type, stop_after_attempt, wait_fixed

from paper_reader.config import get_settings
from paper_reader.llm.structured_output import StructuredOutputError, parse_json_content

try:
    from openai import OpenAI
except ImportError:  # pragma: no cover - guarded at runtime
    OpenAI = None

ModelT = TypeVar("ModelT", bound=BaseModel)


class DeepSeekClientError(Exception):
    """Base exception for DeepSeek client failures."""


class DeepSeekConfigurationError(DeepSeekClientError):
    """Raised when the client is missing required configuration."""


class DeepSeekResponseError(DeepSeekClientError):
    """Raised when the model response is empty or invalid."""


class _TransientDeepSeekError(DeepSeekClientError):
    """Raised for retryable transport errors."""


class DeepSeekClient:
    """Call DeepSeek through its OpenAI-compatible interface."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        default_model: str | None = None,
        timeout: float = 60.0,
        max_retries: int = 3,
        client: Any | None = None,
    ) -> None:
        settings = get_settings()
        self.api_key = api_key if api_key is not None else settings.deepseek_api_key
        self.base_url = base_url or settings.deepseek_base_url
        self.default_model = default_model or settings.default_model
        self.timeout = timeout
        self.max_retries = max_retries

        if client is not None:
            self._client = client
            return

        if OpenAI is None:
            raise DeepSeekConfigurationError(
                "The openai package is not installed."
            )
        if not self.api_key:
            raise DeepSeekConfigurationError(
                "DEEPSEEK_API_KEY is not configured."
            )

        self._client = OpenAI(
            api_key=self.api_key,
            base_url=self.base_url,
            timeout=self.timeout,
        )

    def generate_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_model: type[ModelT],
        model: str | None = None,
        temperature: float = 0.0,
    ) -> ModelT:
        content = self._request_content(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            model=model or self.default_model,
            temperature=temperature,
        )
        try:
            return parse_json_content(content, response_model)
        except StructuredOutputError as exc:
            raise DeepSeekResponseError(str(exc)) from exc

    def _request_content(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        model: str | None,
        temperature: float,
    ) -> str:
        if not model:
            raise DeepSeekConfigurationError("No DeepSeek model is configured.")

        for attempt in Retrying(
            reraise=True,
            stop=stop_after_attempt(self.max_retries),
            wait=wait_fixed(1),
            retry=retry_if_exception_type(_TransientDeepSeekError),
        ):
            with attempt:
                try:
                    response = self._client.chat.completions.create(
                        model=model,
                        temperature=temperature,
                        response_format={"type": "json_object"},
                        messages=[
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_prompt},
                        ],
                    )
                except Exception as exc:  # pragma: no cover - exercised with stubbed failures
                    raise _TransientDeepSeekError("DeepSeek request failed.") from exc

                content = _extract_response_content(response)
                if not content.strip():
                    raise DeepSeekResponseError("DeepSeek response content is empty.")
                return content

        raise DeepSeekResponseError("DeepSeek request did not return content.")


def _extract_response_content(response: Any) -> str:
    choices = getattr(response, "choices", None)
    if not choices:
        raise DeepSeekResponseError("DeepSeek response has no choices.")

    message = getattr(choices[0], "message", None)
    if message is None:
        raise DeepSeekResponseError("DeepSeek response has no message content.")

    content = getattr(message, "content", "")
    if isinstance(content, str):
        return content

    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, dict):
                parts.append(str(item.get("text", "")))
                continue
            text = getattr(item, "text", "")
            if text:
                parts.append(str(text))
        return "\n".join(part for part in parts if part).strip()

    return str(content or "")
