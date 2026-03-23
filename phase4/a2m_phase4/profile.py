from __future__ import annotations

from pathlib import Path
from typing import Any

from .api import OpenAIResponseError, ResponsesClient
from .models import AssessmentResult, AssessmentSession, ControlProfile, QuestionResult
from .prompts import (
    ASSESS_SCHEMA,
    CONTROL_PROFILE_SCHEMA,
    QUESTION_SCHEMA,
    assessment_system_prompt,
    build_assessment_user_prompt,
    build_control_profile_user_prompt,
    build_question_user_prompt,
    control_profile_system_prompt,
    question_system_prompt,
)

VALID_EFFORTS = ["none", "low", "medium", "high", "xhigh"]
VALID_VERBOSITY = ["low", "medium", "high"]


def _clean_list(values: Any, *, min_items: int = 0, max_items: int | None = None) -> list[str]:
    items = [str(x).strip() for x in (values or []) if str(x).strip()]
    if max_items is not None:
        items = items[:max_items]
    if len(items) < min_items:
        return []
    return items


def validate_question_payload(data: dict[str, Any]) -> tuple[bool, str]:
    question = str(data.get("question") or "").strip()
    focus = str(data.get("focus") or "").strip()
    expected_signal = _clean_list(data.get("expected_signal"), min_items=1, max_items=4)
    if len(question) < 8:
        return False, "question too short"
    if len(focus) < 3:
        return False, "focus too short"
    if not expected_signal:
        return False, "expected_signal invalid"
    return True, "ok"


def validate_assessment_payload(data: dict[str, Any]) -> tuple[bool, str]:
    linguistic_markers = _clean_list(data.get("linguistic_markers"), min_items=2, max_items=8)
    explanation_style = _clean_list(data.get("recommended_explanation_style"), min_items=2, max_items=6)
    if not linguistic_markers:
        return False, "linguistic_markers invalid"
    if len(str(data.get("tone_guidance") or "").strip()) < 10:
        return False, "tone_guidance too short"
    if len(str(data.get("terminology_guidance") or "").strip()) < 10:
        return False, "terminology_guidance too short"
    if not explanation_style:
        return False, "recommended_explanation_style invalid"
    try:
        confidence_int = int(data.get("confidence"))
    except (TypeError, ValueError):
        return False, "confidence is not an integer"
    if not (0 <= confidence_int <= 100):
        return False, "confidence outside 0..100"
    return True, "ok"


def validate_control_profile_payload(data: dict[str, Any]) -> tuple[bool, str]:
    short_text_fields = [
        "project_label_en",
        "target_role_en",
        "communication_goal_en",
        "audience_summary_en",
        "tone_guidance_en",
        "terminology_guidance_en",
        "control_summary_en",
    ]
    for key in short_text_fields:
        if len(str(data.get(key) or "").strip()) < 6:
            return False, f"{key} too short"
    if str(data.get("output_language") or "").strip() != "English":
        return False, "output_language must be English"
    if not _clean_list(data.get("explanation_style_en"), min_items=2, max_items=6):
        return False, "explanation_style_en invalid"
    if not _clean_list(data.get("emphasize_en"), min_items=2, max_items=6):
        return False, "emphasize_en invalid"
    if not _clean_list(data.get("avoid_en"), min_items=2, max_items=6):
        return False, "avoid_en invalid"
    if not _clean_list(data.get("linguistic_markers_en"), min_items=2, max_items=8):
        return False, "linguistic_markers_en invalid"
    return True, "ok"


class AssessmentEngine:
    def __init__(self, client: ResponsesClient):
        self.client = client

    @staticmethod
    def _effort_candidates(base_effort: str) -> list[str]:
        if base_effort == "none":
            return ["none", "low", "medium"]
        if base_effort == "low":
            return ["low", "medium"]
        if base_effort == "medium":
            return ["medium", "high"]
        return [base_effort]

    def next_question(self, *, session: AssessmentSession, model: str, verbosity: str, base_effort: str) -> QuestionResult:
        turns = [{"question": q.question, "answer": q.answer} for q in session.questions if q.answer.strip()]
        errors: list[str] = []
        for effort in self._effort_candidates(base_effort):
            result = self.client.create_json(
                model=model,
                system_prompt=question_system_prompt(),
                user_prompt=build_question_user_prompt(session.project_label, session.role, session.goal, turns),
                schema_name="phase4_question",
                schema=QUESTION_SCHEMA,
                effort=effort,
                verbosity=verbosity,
                max_output_tokens=220,
            )
            data = result.data
            ok, reason = validate_question_payload(data)
            if ok:
                session.question_effort = effort
                return QuestionResult(
                    question=str(data["question"]).strip(),
                    focus=str(data["focus"]).strip(),
                    expected_signal=_clean_list(data["expected_signal"], min_items=1, max_items=4),
                )
            errors.append(f"{effort}: {reason}")
        raise OpenAIResponseError("Assessment question invalid. " + " | ".join(errors))

    def assess(self, *, session: AssessmentSession, model: str, verbosity: str, base_effort: str) -> AssessmentResult:
        if len(session.questions) < 3:
            raise OpenAIResponseError("Three answered questions are required for the final assessment.")
        errors: list[str] = []
        for effort in self._effort_candidates(base_effort):
            result = self.client.create_json(
                model=model,
                system_prompt=assessment_system_prompt(),
                user_prompt=build_assessment_user_prompt(session),
                schema_name="phase4_assessment",
                schema=ASSESS_SCHEMA,
                effort=effort,
                verbosity=verbosity,
                max_output_tokens=500,
            )
            data = result.data
            ok, reason = validate_assessment_payload(data)
            if ok:
                session.assess_effort = effort
                return AssessmentResult(
                    knowledge_level=str(data["knowledge_level"]),
                    bloom_stage=str(data["bloom_stage"]),
                    estimated_complexity_ceiling=str(data["estimated_complexity_ceiling"]),
                    tone_guidance=str(data["tone_guidance"]).strip(),
                    terminology_guidance=str(data["terminology_guidance"]).strip(),
                    recommended_explanation_style=_clean_list(data["recommended_explanation_style"], min_items=2, max_items=6),
                    linguistic_markers=_clean_list(data["linguistic_markers"], min_items=2, max_items=8),
                    confidence=int(data["confidence"]),
                    needs_followup=bool(data["needs_followup"]),
                    followup_question=str(data.get("followup_question") or "").strip(),
                    reasoning_summary=str(data["reasoning_summary"]).strip(),
                )
            errors.append(f"{effort}: {reason}")
        raise OpenAIResponseError("Assessment profile invalid. " + " | ".join(errors))

    def build_control_profile(self, *, session: AssessmentSession, model: str, verbosity: str, base_effort: str) -> ControlProfile:
        if not session.result:
            raise OpenAIResponseError("Session contains no assessment result yet.")
        errors: list[str] = []
        for effort in self._effort_candidates(base_effort):
            result = self.client.create_json(
                model=model,
                system_prompt=control_profile_system_prompt(),
                user_prompt=build_control_profile_user_prompt(session),
                schema_name="phase4_control_profile",
                schema=CONTROL_PROFILE_SCHEMA,
                effort=effort,
                verbosity=verbosity,
                max_output_tokens=650,
            )
            data = result.data
            ok, reason = validate_control_profile_payload(data)
            if ok:
                return ControlProfile(
                    project_label_en=str(data["project_label_en"]).strip(),
                    target_role_en=str(data["target_role_en"]).strip(),
                    communication_goal_en=str(data["communication_goal_en"]).strip(),
                    audience_summary_en=str(data["audience_summary_en"]).strip(),
                    output_language="English",
                    knowledge_level=str(data["knowledge_level"]).strip(),
                    bloom_stage=str(data["bloom_stage"]).strip(),
                    estimated_complexity_ceiling=str(data["estimated_complexity_ceiling"]).strip(),
                    tone_guidance_en=str(data["tone_guidance_en"]).strip(),
                    terminology_guidance_en=str(data["terminology_guidance_en"]).strip(),
                    explanation_style_en=_clean_list(data["explanation_style_en"], min_items=2, max_items=6),
                    emphasize_en=_clean_list(data["emphasize_en"], min_items=2, max_items=6),
                    avoid_en=_clean_list(data["avoid_en"], min_items=2, max_items=6),
                    linguistic_markers_en=_clean_list(data["linguistic_markers_en"], min_items=2, max_items=8),
                    control_summary_en=str(data["control_summary_en"]).strip(),
                )
            errors.append(f"{effort}: {reason}")
        return fallback_control_profile(session)


def fallback_control_profile(session: AssessmentSession) -> ControlProfile:
    if not session.result:
        raise OpenAIResponseError("Session contains no assessment result yet.")
    r = session.result
    role_en = session.role.strip() or "Target audience"
    goal_en = session.goal.strip() or "Understand the project"
    return ControlProfile(
        project_label_en=session.project_label.strip() or "Unnamed Project",
        target_role_en=role_en,
        communication_goal_en=goal_en,
        audience_summary_en=f"Audience role label: {role_en}. Communication goal label: {goal_en}.",
        output_language="English",
        knowledge_level=r.knowledge_level,
        bloom_stage=r.bloom_stage,
        estimated_complexity_ceiling=r.estimated_complexity_ceiling,
        tone_guidance_en=r.tone_guidance,
        terminology_guidance_en=r.terminology_guidance,
        explanation_style_en=r.recommended_explanation_style[:6] if r.recommended_explanation_style else ["Use a clear structure.", "State uncertainty explicitly."],
        emphasize_en=["Audience relevance and purpose", "Clarity matched to the assessed knowledge level"],
        avoid_en=["Unsupported claims", "Unnecessary low-level implementation detail"],
        linguistic_markers_en=r.linguistic_markers[:8] if r.linguistic_markers else ["Audience-adaptive vocabulary needed", "Mixed confidence"],
        control_summary_en=(
            f"Generate media for the role '{role_en}' with the goal '{goal_en}'. "
            f"Keep the explanation level aligned with knowledge level '{r.knowledge_level}', bloom stage '{r.bloom_stage}', "
            f"and complexity ceiling '{r.estimated_complexity_ceiling}'."
        ),
    )


def render_context_profile(session: AssessmentSession) -> str:
    cp = session.control_profile or fallback_control_profile(session)
    lines = [
        "---\n",
        "profile_type: canonical_control_profile\n",
        "profile_language: en\n",
        "generated_by: phase4\n",
        "requirements_blind: true\n",
        "code_blind: true\n",
        "---\n\n",
        "# Context Profile\n\n",
        "## Purpose\n",
        "This is the canonical English steering profile for downstream media generation. It is not source material. "
        "Use it only to control audience fit, tone, terminology, abstraction level, and explanation depth.\n\n",
        "## Target Profile\n",
        f"- Project label: **{cp.project_label_en}**\n",
        f"- Target role: **{cp.target_role_en}**\n",
        f"- Communication goal: **{cp.communication_goal_en}**\n",
        f"- Output language: **{cp.output_language}**\n",
        f"- Knowledge level: **{cp.knowledge_level}**\n",
        f"- Bloom stage: **{cp.bloom_stage}**\n",
        f"- Complexity ceiling: **{cp.estimated_complexity_ceiling}**\n\n",
        "## Audience Summary\n",
        f"{cp.audience_summary_en}\n\n",
        "## Guidance for Media Generation\n",
        f"- Tone guidance: {cp.tone_guidance_en}\n",
        f"- Terminology guidance: {cp.terminology_guidance_en}\n\n",
        "## Emphasize\n",
    ]
    for item in cp.emphasize_en:
        lines.append(f"- {item}\n")
    lines.append("\n## Avoid\n")
    for item in cp.avoid_en:
        lines.append(f"- {item}\n")
    lines.append("\n## Recommended Explanation Style\n")
    for item in cp.explanation_style_en:
        lines.append(f"- {item}\n")
    lines.append("\n## Linguistic Markers Observed\n")
    for item in cp.linguistic_markers_en:
        lines.append(f"- {item}\n")
    lines.append("\n## Control Summary\n")
    lines.append(f"{cp.control_summary_en}\n")
    return "".join(lines)


def save_context_profile(session: AssessmentSession, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = render_context_profile(session)
    path.write_text(text, encoding="utf-8")
    if path.name == "context_profile.md":
        path.with_name("context_profile_control_en.md").write_text(text, encoding="utf-8")
