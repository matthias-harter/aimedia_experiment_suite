from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from typing import Any

import requests

API_URL = "https://api.openai.com/v1/responses"


class OpenAIResponseError(RuntimeError):
    pass


@dataclass
class JsonResponse:
    data: dict[str, Any]
    response_id: str | None
    usage: dict[str, Any] | None
    raw_response: dict[str, Any]


class ResponsesClient:
    def __init__(self, api_key: str | None = None, timeout: int = 90) -> None:
        self.api_key = api_key or os.getenv("OPENAI_API_KEY", "").strip()
        if not self.api_key:
            raise OpenAIResponseError("OPENAI_API_KEY ist nicht gesetzt.")
        self.timeout = timeout

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    def _extract_text(self, payload: dict[str, Any]) -> str:
        output_text = payload.get("output_text")
        if isinstance(output_text, str) and output_text.strip():
            return output_text

        chunks: list[str] = []
        for item in payload.get("output", []) or []:
            if not isinstance(item, dict):
                continue
            if item.get("type") != "message":
                continue
            for content in item.get("content", []) or []:
                if not isinstance(content, dict):
                    continue
                ctype = content.get("type")
                if ctype in {"output_text", "text"} and isinstance(content.get("text"), str):
                    chunks.append(content["text"])
                elif ctype == "json_schema" and isinstance(content.get("json"), str):
                    chunks.append(content["json"])
                elif isinstance(content.get("value"), str):
                    chunks.append(content["value"])
        text = "\n".join(part for part in chunks if part.strip()).strip()
        if text:
            return text
        raise OpenAIResponseError("Konnte Textinhalt in der Responses-API-Antwort nicht extrahieren.")

    def _parse_json_text(self, text: str) -> dict[str, Any]:
        text = text.strip()
        try:
            data = json.loads(text)
            if not isinstance(data, dict):
                raise OpenAIResponseError("JSON-Antwort ist kein Objekt.")
            return data
        except json.JSONDecodeError as exc:
            raise OpenAIResponseError(f"Ungültige JSON-Antwort: {exc}\n{text[:1000]}") from exc

    def _poll_until_ready(self, response_id: str) -> dict[str, Any]:
        url = f"{API_URL}/{response_id}"
        for _ in range(20):
            resp = requests.get(url, headers=self._headers(), timeout=self.timeout)
            if not resp.ok:
                break
            payload = resp.json()
            status = payload.get("status")
            if status not in {"queued", "in_progress"}:
                return payload
            time.sleep(1.0)
        raise OpenAIResponseError("Responses-API-Antwort blieb zu lange in queued/in_progress.")

    def create_json(
        self,
        *,
        model: str,
        system_prompt: str,
        user_prompt: str,
        schema_name: str,
        schema: dict[str, Any],
        effort: str,
        verbosity: str,
        max_output_tokens: int = 300,
        store: bool = False,
    ) -> JsonResponse:
        payload = {
            "model": model,
            "store": store,
            "reasoning": {"effort": effort},
            "max_output_tokens": max_output_tokens,
            "text": {
                "verbosity": verbosity,
                "format": {
                    "type": "json_schema",
                    "name": schema_name,
                    "strict": True,
                    "schema": schema,
                },
            },
            "input": [
                {
                    "role": "system",
                    "content": [
                        {"type": "input_text", "text": system_prompt},
                    ],
                },
                {
                    "role": "user",
                    "content": [
                        {"type": "input_text", "text": user_prompt},
                    ],
                },
            ],
        }

        resp = requests.post(API_URL, headers=self._headers(), json=payload, timeout=self.timeout)
        if not resp.ok:
            body = resp.text
            try:
                body = json.dumps(resp.json(), ensure_ascii=False, indent=2)
            except Exception:
                pass
            raise OpenAIResponseError(f"OpenAI-Aufruf fehlgeschlagen: HTTP {resp.status_code}\n{body}")

        response_payload = resp.json()
        status = response_payload.get("status")
        if status in {"queued", "in_progress"}:
            response_id = response_payload.get("id")
            if not response_id:
                raise OpenAIResponseError("Responses-API meldet laufende Anfrage ohne response id.")
            response_payload = self._poll_until_ready(response_id)
            status = response_payload.get("status")

        if status == "incomplete":
            details = response_payload.get("incomplete_details") or {}
            reason = details.get("reason") or "unknown"
            raise OpenAIResponseError(f"OpenAI-Antwort unvollständig: {reason}")
        if status not in {"completed", None}:
            raise OpenAIResponseError(f"Unerwarteter Responses-Status: {status}")

        text = self._extract_text(response_payload)
        data = self._parse_json_text(text)
        return JsonResponse(
            data=data,
            response_id=response_payload.get("id"),
            usage=response_payload.get("usage"),
            raw_response=response_payload,
        )
