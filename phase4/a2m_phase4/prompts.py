from __future__ import annotations

from .models import AssessmentSession

ROLE_OPTIONS = [
    "Marketing Manager",
    "Junior Developer",
    "C-Level Executive",
    "Compliance & Legal Officer",
    "Quality Assurance Analyst",
    "Maintenance Technician",
    "Researcher",
    "Student",
]

GOAL_OPTIONS = [
    "ROI verstehen",
    "Systemarchitektur verstehen",
    "Onboarding beschleunigen",
    "Troubleshooting unterstützen",
    "Regulatorische Risiken verstehen",
    "Executive Summary erhalten",
    "Lernmaterial erstellen",
]

QUESTION_SCHEMA = {
    "type": "object",
    "properties": {
        "question": {"type": "string"},
        "focus": {"type": "string"},
        "expected_signal": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["question", "focus", "expected_signal"],
    "additionalProperties": False,
}

ASSESS_SCHEMA = {
    "type": "object",
    "properties": {
        "knowledge_level": {"type": "string", "enum": ["novice", "aware", "practitioner", "expert"]},
        "bloom_stage": {"type": "string", "enum": ["remember", "understand", "apply", "analyze", "evaluate", "create"]},
        "estimated_complexity_ceiling": {"type": "string", "enum": ["low", "medium", "high"]},
        "tone_guidance": {"type": "string"},
        "terminology_guidance": {"type": "string"},
        "recommended_explanation_style": {"type": "array", "items": {"type": "string"}},
        "linguistic_markers": {"type": "array", "items": {"type": "string"}},
        "confidence": {"type": "integer"},
        "needs_followup": {"type": "boolean"},
        "followup_question": {"type": "string"},
        "reasoning_summary": {"type": "string"},
    },
    "required": [
        "knowledge_level",
        "bloom_stage",
        "estimated_complexity_ceiling",
        "tone_guidance",
        "terminology_guidance",
        "recommended_explanation_style",
        "linguistic_markers",
        "confidence",
        "needs_followup",
        "followup_question",
        "reasoning_summary",
    ],
    "additionalProperties": False,
}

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


def question_system_prompt() -> str:
    return (
        "You generate exactly one short adaptive interview question for an implicit knowledge assessment. "
        "The later experiment compares two input representations, so you must not assume or inject knowledge from source code, requirements, or project documents. "
        "Use only the project label, role, goal, and prior user answers. Return valid JSON only."
    )


def build_question_user_prompt(project_label: str, role: str, goal: str, turns: list[dict[str, str]]) -> str:
    history = []
    for idx, turn in enumerate(turns, start=1):
        history.append(f"Turn {idx} question: {turn['question']}")
        history.append(f"Turn {idx} answer: {turn['answer']}")
    history_text = "\n".join(history) if history else "No prior turns."
    return (
        f"Project label: {project_label}\n"
        f"Role: {role}\n"
        f"Goal: {goal}\n"
        f"Prior turns:\n{history_text}\n\n"
        "Generate the next best question. Constraints:\n"
        "- Ask exactly one question.\n"
        "- Keep it under 28 words if possible.\n"
        "- Diagnose background knowledge, abstraction preference, and comfort with terminology.\n"
        "- Do not mention source code, requirements, architecture diagrams, or notebook uploads.\n"
        "- expected_signal should list 1-4 short clues you hope to observe in the answer."
    )


def assessment_system_prompt() -> str:
    return (
        "You classify a short assessment dialogue for audience-adaptive media generation. "
        "Use only role, goal, and the linguistic form of the user's answers. "
        "Do not introduce project facts. Return compact JSON that is directly usable for downstream media steering."
    )


def build_assessment_user_prompt(session: AssessmentSession) -> str:
    turns = []
    for idx, item in enumerate(session.questions, start=1):
        turns.append(f"Q{idx}: {item.question}")
        turns.append(f"A{idx}: {item.answer}")
    transcript = "\n".join(turns)
    return (
        f"Project label: {session.project_label}\n"
        f"Role: {session.role}\n"
        f"Goal: {session.goal}\n"
        f"Transcript:\n{transcript}\n\n"
        "Classify the user's likely knowledge level and preferred explanation style.\n"
        "Do not add project-specific facts.\n"
        "recommended_explanation_style should contain 2-6 concise bullets.\n"
        "linguistic_markers should contain 2-8 observed markers from the answers.\n"
        "confidence must be an integer from 0 to 100.\n"
        "If needs_followup is false, followup_question should be an empty string."
    )


def control_profile_system_prompt() -> str:
    return (
        "You convert an assessment result into a canonical English-only steering profile for downstream media generation. "
        "This profile is not source material. It must remain requirements-blind and code-blind. "
        "Translate role and goal into natural English when needed. Do not add project facts or requirements. "
        "Return valid JSON only."
    )


def build_control_profile_user_prompt(session: AssessmentSession) -> str:
    if not session.result:
        raise ValueError("AssessmentSession.result is required before building the control profile.")
    r = session.result
    turns = []
    for idx, item in enumerate(session.questions, start=1):
        turns.append(f"Q{idx}: {item.question}")
        turns.append(f"A{idx}: {item.answer}")
    transcript = "\n".join(turns)
    return (
        f"Project label: {session.project_label}\n"
        f"User-selected role label: {session.role}\n"
        f"User-selected goal label: {session.goal}\n"
        f"Knowledge level: {r.knowledge_level}\n"
        f"Bloom stage: {r.bloom_stage}\n"
        f"Estimated complexity ceiling: {r.estimated_complexity_ceiling}\n"
        f"Tone guidance: {r.tone_guidance}\n"
        f"Terminology guidance: {r.terminology_guidance}\n"
        f"Recommended explanation style: {r.recommended_explanation_style}\n"
        f"Linguistic markers: {r.linguistic_markers}\n"
        f"Reasoning summary: {r.reasoning_summary}\n"
        f"Transcript:\n{transcript}\n\n"
        "Create a canonical downstream steering profile in English. Constraints:\n"
        "- output_language must be 'English'.\n"
        "- Keep the profile audience-centric and medium-steering only.\n"
        "- explanation_style_en should contain 2-6 short bullets.\n"
        "- emphasize_en should contain 2-6 short bullets describing what generated media should foreground.\n"
        "- avoid_en should contain 2-6 short bullets describing what generated media should avoid.\n"
        "- linguistic_markers_en should contain 2-8 concise observed markers, translated or normalized into English.\n"
        "- control_summary_en should be a short paragraph that can be embedded into later prompts."
    )
