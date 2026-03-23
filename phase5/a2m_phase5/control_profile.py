from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests


API_URL = "https://api.openai.com/v1/responses"

CONTROL_PROFILE_SCHEMA = {
    "type": "object",
    "properties": {
        "project_label_en": {"type": "string"},
        "target_role_en": {"type": "string"},
        "communication_goal_en": {"type": "string"},
        "audience_summary_en": {"type": "string"},
        "output_language": {"type": "string", "enum": ["English"]},
        "knowledge_level": {"type": "string", "enum": ["novice", "aware", "practitioner", "expert"]},
        "bloom_stage": {"type": "string", "enum": ["remember", "understand", "apply", "analyze", "evaluate", "create"]},
        "estimated_complexity_ceiling": {"type": "string", "enum": ["low", "medium", "high"]},
        "tone_guidance_en": {"type": "string"},
        "terminology_guidance_en": {"type": "string"},
        "explanation_style_en": {"type": "array", "items": {"type": "string"}},
        "emphasize_en": {"type": "array", "items": {"type": "string"}},
        "avoid_en": {"type": "array", "items": {"type": "string"}},
        "linguistic_markers_en": {"type": "array", "items": {"type": "string"}},
        "control_summary_en": {"type": "string"},
    },
    "required": [
        "project_label_en",
        "target_role_en",
        "communication_goal_en",
        "audience_summary_en",
        "output_language",
        "knowledge_level",
        "bloom_stage",
        "estimated_complexity_ceiling",
        "tone_guidance_en",
        "terminology_guidance_en",
        "explanation_style_en",
        "emphasize_en",
        "avoid_en",
        "linguistic_markers_en",
        "control_summary_en",
    ],
    "additionalProperties": False,
}


@dataclass
class NormalizedProfile:
    markdown_text: str
    source_text: str
    method: str
    model: str | None = None
    source_path: str | None = None


class ProfileNormalizationError(RuntimeError):
    pass


class OpenAIProfileClient:
    def __init__(self, api_key: str | None = None, timeout: int = 90):
        self.api_key = api_key or os.getenv("OPENAI_API_KEY", "")
        if not self.api_key:
            raise ProfileNormalizationError("No OPENAI_API_KEY available for profile normalization.")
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
                if isinstance(content.get("text"), str):
                    chunks.append(content["text"])
                elif isinstance(content.get("value"), str):
                    chunks.append(content["value"])
        text = "\n".join(part for part in chunks if part.strip()).strip()
        if text:
            return text
        raise ProfileNormalizationError("Could not extract text from Responses API payload.")

    def normalize_profile(self, *, raw_profile_text: str, project_label: str, model: str, effort: str, verbosity: str) -> dict[str, Any]:
        payload = {
            "model": model,
            "reasoning": {"effort": effort},
            "max_output_tokens": 700,
            "text": {
                "verbosity": verbosity,
                "format": {
                    "type": "json_schema",
                    "name": "phase5_normalized_control_profile",
                    "strict": True,
                    "schema": CONTROL_PROFILE_SCHEMA,
                },
            },
            "input": [
                {
                    "role": "system",
                    "content": [{"type": "input_text", "text": (
                        "Convert the input into a canonical English-only steering profile for downstream media generation. "
                        "The profile is not source material. Do not add project facts or requirements. Return JSON only."
                    )}],
                },
                {
                    "role": "user",
                    "content": [{"type": "input_text", "text": (
                        f"Project label: {project_label}\n\n"
                        "Normalize the following control profile into canonical English. Preserve audience intent, role, goal, tone, terminology, and explanation depth.\n\n"
                        f"Input profile:\n{raw_profile_text}"
                    )}],
                },
            ],
        }
        resp = requests.post(API_URL, headers=self._headers(), json=payload, timeout=self.timeout)
        if not resp.ok:
            raise ProfileNormalizationError(f"OpenAI normalization failed: HTTP {resp.status_code}\n{resp.text}")
        response_payload = resp.json()
        status = response_payload.get("status")
        if status in {"queued", "in_progress"}:
            rid = response_payload.get("id")
            if not rid:
                raise ProfileNormalizationError("Normalization request is running but has no response id.")
            for _ in range(20):
                poll = requests.get(f"{API_URL}/{rid}", headers=self._headers(), timeout=self.timeout)
                if not poll.ok:
                    break
                response_payload = poll.json()
                if response_payload.get("status") not in {"queued", "in_progress"}:
                    break
                time.sleep(1.0)
        if response_payload.get("status") == "incomplete":
            details = response_payload.get("incomplete_details") or {}
            raise ProfileNormalizationError(f"OpenAI normalization incomplete: {details.get('reason') or 'unknown'}")
        text = self._extract_text(response_payload)
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ProfileNormalizationError(f"Normalization returned invalid JSON: {exc}") from exc
        return data


def is_canonical_english_profile(text: str) -> bool:
    lowered = text.lower()
    return "profile_type: canonical_control_profile" in lowered and "profile_language: en" in lowered


def _clean_list(values: Any, min_items: int, max_items: int) -> list[str]:
    items = [str(x).strip() for x in (values or []) if str(x).strip()]
    if len(items) < min_items:
        return []
    return items[:max_items]


def render_control_profile_from_dict(data: dict[str, Any]) -> str:
    explanation = _clean_list(data.get("explanation_style_en"), 2, 6)
    emphasize = _clean_list(data.get("emphasize_en"), 2, 6)
    avoid = _clean_list(data.get("avoid_en"), 2, 6)
    markers = _clean_list(data.get("linguistic_markers_en"), 2, 8)
    lines = [
        "---\n",
        "profile_type: canonical_control_profile\n",
        "profile_language: en\n",
        "generated_by: phase4_or_phase5\n",
        "requirements_blind: true\n",
        "code_blind: true\n",
        "---\n\n",
        "# Context Profile\n\n",
        "## Purpose\n",
        "This is the canonical English steering profile for downstream media generation. It is not source material. "
        "Use it only to control audience fit, tone, terminology, abstraction level, and explanation depth.\n\n",
        "## Target Profile\n",
        f"- Project label: **{str(data.get('project_label_en') or '').strip()}**\n",
        f"- Target role: **{str(data.get('target_role_en') or '').strip()}**\n",
        f"- Communication goal: **{str(data.get('communication_goal_en') or '').strip()}**\n",
        f"- Output language: **{str(data.get('output_language') or 'English').strip()}**\n",
        f"- Knowledge level: **{str(data.get('knowledge_level') or '').strip()}**\n",
        f"- Bloom stage: **{str(data.get('bloom_stage') or '').strip()}**\n",
        f"- Complexity ceiling: **{str(data.get('estimated_complexity_ceiling') or '').strip()}**\n\n",
        "## Audience Summary\n",
        f"{str(data.get('audience_summary_en') or '').strip()}\n\n",
        "## Guidance for Media Generation\n",
        f"- Tone guidance: {str(data.get('tone_guidance_en') or '').strip()}\n",
        f"- Terminology guidance: {str(data.get('terminology_guidance_en') or '').strip()}\n\n",
        "## Emphasize\n",
    ]
    for item in emphasize:
        lines.append(f"- {item}\n")
    lines.append("\n## Avoid\n")
    for item in avoid:
        lines.append(f"- {item}\n")
    lines.append("\n## Recommended Explanation Style\n")
    for item in explanation:
        lines.append(f"- {item}\n")
    lines.append("\n## Linguistic Markers Observed\n")
    for item in markers:
        lines.append(f"- {item}\n")
    lines.append("\n## Control Summary\n")
    lines.append(f"{str(data.get('control_summary_en') or '').strip()}\n")
    return "".join(lines)


def _assessment_session_control_profile(session_json: Path) -> dict[str, Any] | None:
    try:
        payload = json.loads(session_json.read_text(encoding="utf-8"))
    except Exception:
        return None
    control = payload.get("control_profile")
    if isinstance(control, dict) and control.get("output_language") == "English":
        return control
    return None


def infer_english_profile_path(profile_path: Path) -> Path | None:
    candidates = [
        profile_path.with_name("context_profile_control_en.md"),
        profile_path.with_name("context_profile_en.md"),
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


def normalize_profile_for_phase5(
    *,
    profile_path: Path,
    project_label: str,
    output_dir: Path,
    api_key: str = "",
    model: str = "gpt-5.4-2026-03-05",
    effort: str = "low",
    verbosity: str = "low",
) -> NormalizedProfile:
    raw_text = profile_path.read_text(encoding="utf-8").strip()
    if is_canonical_english_profile(raw_text):
        return NormalizedProfile(markdown_text=raw_text, source_text=raw_text, method="input_profile_already_canonical", source_path=str(profile_path))

    sibling = infer_english_profile_path(profile_path)
    if sibling and sibling.exists():
        sibling_text = sibling.read_text(encoding="utf-8").strip()
        if is_canonical_english_profile(sibling_text):
            return NormalizedProfile(markdown_text=sibling_text, source_text=raw_text, method="sibling_canonical_profile", source_path=str(sibling))

    session_json = profile_path.with_name("assessment_session.json")
    if session_json.exists():
        control = _assessment_session_control_profile(session_json)
        if control:
            text = render_control_profile_from_dict(control)
            return NormalizedProfile(markdown_text=text, source_text=raw_text, method="assessment_session_control_profile", source_path=str(session_json))

    client = OpenAIProfileClient(api_key=api_key)
    data = client.normalize_profile(raw_profile_text=raw_text, project_label=project_label, model=model, effort=effort, verbosity=verbosity)
    text = render_control_profile_from_dict(data)
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "normalized_control_profile_en.md").write_text(text, encoding="utf-8")
    (output_dir / "normalized_control_profile_en.json").write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    return NormalizedProfile(markdown_text=text, source_text=raw_text, method="openai_normalization", model=model, source_path=str(profile_path))
