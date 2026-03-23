from __future__ import annotations

import json
import time
from dataclasses import dataclass
from getpass import getpass
from typing import Any

import requests


@dataclass
class OpenAIConfig:
    model: str
    effort: str = "xhigh"
    verbosity: str = "high"
    max_output_tokens: int = 30_000
    timeout_seconds: int = 600
    poll_interval_seconds: float = 2.0
    poll_timeout_seconds: int = 900


class OpenAIResponsesClient:
    def __init__(self, api_key: str, config: OpenAIConfig, base_url: str = "https://api.openai.com/v1") -> None:
        if not api_key:
            raise ValueError("API-Key fehlt.")
        self.api_key = api_key
        self.config = config
        self.base_url = base_url.rstrip("/")
        self.session = requests.Session()
        self.session.headers.update(
            {
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            }
        )

    @staticmethod
    def resolve_api_key(env_names: tuple[str, ...] = ("OPENAI_API_KEY", "A2M_OPENAI_API_KEY")) -> str:
        import os

        for name in env_names:
            value = os.getenv(name)
            if value:
                return value.strip()
        return getpass("OpenAI API key eingeben (Eingabe verborgen): ").strip()

    def create_markdown(self, system_prompt: str, user_input: str, *, max_attempts: int = 4) -> tuple[str, dict[str, Any]]:
        last_error: Exception | None = None
        for attempt in range(1, max_attempts + 1):
            try:
                payload = {
                    "model": self.config.model,
                    "instructions": system_prompt,
                    "input": user_input,
                    "reasoning": {"effort": self.config.effort},
                    "text": {"format": {"type": "text"}, "verbosity": self.config.verbosity},
                    "max_output_tokens": self.config.max_output_tokens,
                }
                response = self.session.post(
                    f"{self.base_url}/responses",
                    data=json.dumps(payload),
                    timeout=self.config.timeout_seconds,
                )
                if response.status_code >= 400:
                    message = self._safe_error_message(response)
                    raise RuntimeError(f"HTTP {response.status_code}: {message}")
                data = response.json()
                data = self._wait_for_terminal_response(data)
                status = str(data.get("status") or "").strip().lower()
                if status == "failed":
                    raise RuntimeError(self._build_status_message(data))

                text = self._extract_text(data)
                if status == "incomplete":
                    detail = self._build_status_message(data)
                    if text.strip():
                        return text, data
                    raise RuntimeError(detail)

                if not text.strip():
                    raise RuntimeError(self._build_status_message(data))
                return text, data
            except Exception as exc:
                last_error = exc
                if attempt >= max_attempts:
                    break
                time.sleep(min(2 ** attempt, 12))
        raise RuntimeError(f"OpenAI-Aufruf fehlgeschlagen: {last_error}")

    def _wait_for_terminal_response(self, data: dict[str, Any]) -> dict[str, Any]:
        response_id = data.get("id")
        status = str(data.get("status") or "").strip().lower()
        if status not in {"queued", "in_progress"} or not response_id:
            return data

        deadline = time.monotonic() + max(5, self.config.poll_timeout_seconds)
        latest = data
        while time.monotonic() < deadline:
            time.sleep(max(0.5, self.config.poll_interval_seconds))
            fetched = self._retrieve_response(str(response_id))
            latest = fetched
            status = str(fetched.get("status") or "").strip().lower()
            if status not in {"queued", "in_progress"}:
                return fetched
        raise RuntimeError(
            f"Response {response_id} blieb bis zum Poll-Timeout im Status '{status or 'unknown'}'."
        )

    def _retrieve_response(self, response_id: str) -> dict[str, Any]:
        response = self.session.get(f"{self.base_url}/responses/{response_id}", timeout=self.config.timeout_seconds)
        if response.status_code >= 400:
            message = self._safe_error_message(response)
            raise RuntimeError(f"HTTP {response.status_code} beim Abruf von {response_id}: {message}")
        return response.json()

    @staticmethod
    def _safe_error_message(response: requests.Response) -> str:
        try:
            data = response.json()
            if isinstance(data, dict):
                err = data.get("error")
                if isinstance(err, dict):
                    return str(err.get("message") or err)
                return str(data)
        except Exception:
            pass
        return response.text[:500]

    @staticmethod
    def _build_status_message(data: dict[str, Any]) -> str:
        status = str(data.get("status") or "unknown")
        reason = None
        incomplete = data.get("incomplete_details")
        if isinstance(incomplete, dict):
            reason = incomplete.get("reason")
        error_message = None
        err = data.get("error")
        if isinstance(err, dict):
            error_message = err.get("message") or err.get("code")
        usage = data.get("usage") or {}
        output_tokens = usage.get("output_tokens")
        reasoning_tokens = None
        if isinstance(usage, dict):
            details = usage.get("output_tokens_details") or {}
            if isinstance(details, dict):
                reasoning_tokens = details.get("reasoning_tokens")
        suffix_parts = []
        if reason:
            suffix_parts.append(f"reason={reason}")
        if output_tokens is not None:
            suffix_parts.append(f"output_tokens={output_tokens}")
        if reasoning_tokens is not None:
            suffix_parts.append(f"reasoning_tokens={reasoning_tokens}")
        if error_message:
            suffix_parts.append(f"error={error_message}")
        suffix = "; ".join(suffix_parts)
        advice = ""
        if reason == "max_output_tokens":
            advice = (
                " Erhöhe --map-max-output-tokens/--reduce-max-output-tokens deutlich "
                "oder verringere --max-chunk-chars bzw. reasoning effort."
            )
        return f"Response-Status: {status}" + (f" ({suffix})" if suffix else "") + advice

    @classmethod
    def _extract_text(cls, data: dict[str, Any]) -> str:
        output_text = data.get("output_text")
        if isinstance(output_text, str) and output_text.strip():
            return output_text
        if isinstance(output_text, list):
            texts = [str(x) for x in output_text if str(x).strip()]
            if texts:
                return "\n".join(texts)

        collected: list[str] = []

        def walk(value: Any) -> None:
            if value is None:
                return
            if isinstance(value, str):
                return
            if isinstance(value, list):
                for item in value:
                    walk(item)
                return
            if not isinstance(value, dict):
                return

            item_type = value.get("type")
            if item_type in {"output_text", "text", "summary_text", "reasoning_text"}:
                text_value = value.get("text") or value.get("value")
                if isinstance(text_value, str) and text_value.strip():
                    collected.append(text_value)
            elif item_type == "refusal":
                refusal = value.get("refusal")
                if isinstance(refusal, str) and refusal.strip():
                    collected.append(refusal)

            for nested_key in ("content", "summary", "output"):
                nested_value = value.get(nested_key)
                if nested_value is not None:
                    walk(nested_value)

        walk(data.get("output"))
        if collected:
            return "\n\n".join(part for part in collected if part.strip())
        return ""
