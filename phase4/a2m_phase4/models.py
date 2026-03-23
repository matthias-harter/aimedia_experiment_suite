from __future__ import annotations

from dataclasses import dataclass, asdict, field
from pathlib import Path
from typing import Any
import json


@dataclass
class QuestionResult:
    question: str
    focus: str
    expected_signal: list[str]
    answer: str = ""


@dataclass
class AssessmentResult:
    knowledge_level: str
    bloom_stage: str
    estimated_complexity_ceiling: str
    tone_guidance: str
    terminology_guidance: str
    recommended_explanation_style: list[str]
    linguistic_markers: list[str]
    confidence: int
    needs_followup: bool
    followup_question: str
    reasoning_summary: str


@dataclass
class ControlProfile:
    project_label_en: str
    target_role_en: str
    communication_goal_en: str
    audience_summary_en: str
    output_language: str
    knowledge_level: str
    bloom_stage: str
    estimated_complexity_ceiling: str
    tone_guidance_en: str
    terminology_guidance_en: str
    explanation_style_en: list[str]
    emphasize_en: list[str]
    avoid_en: list[str]
    linguistic_markers_en: list[str]
    control_summary_en: str


@dataclass
class AssessmentSession:
    project_label: str
    role: str
    goal: str
    question_effort: str
    assess_effort: str
    verbosity: str
    model: str
    questions: list[QuestionResult] = field(default_factory=list)
    result: AssessmentResult | None = None
    control_profile: ControlProfile | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def save_json(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")

    @classmethod
    def from_json(cls, path: Path) -> "AssessmentSession":
        payload = json.loads(path.read_text(encoding="utf-8"))
        questions = [QuestionResult(**q) for q in payload.get("questions", [])]
        result_payload = payload.get("result")
        result = AssessmentResult(**result_payload) if result_payload else None
        control_payload = payload.get("control_profile")
        control_profile = ControlProfile(**control_payload) if control_payload else None
        return cls(
            project_label=payload["project_label"],
            role=payload["role"],
            goal=payload["goal"],
            question_effort=payload["question_effort"],
            assess_effort=payload["assess_effort"],
            verbosity=payload["verbosity"],
            model=payload["model"],
            questions=questions,
            result=result,
            control_profile=control_profile,
        )
