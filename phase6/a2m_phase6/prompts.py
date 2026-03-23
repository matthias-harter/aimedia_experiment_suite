from __future__ import annotations

CLAIM_SCHEMA = {
    "type": "object",
    "properties": {
        "claims": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "claim_id": {"type": "string"},
                    "text": {"type": "string"},
                },
                "required": ["claim_id", "text"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["claims"],
    "additionalProperties": False,
}

VERDICT_SCHEMA = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string", "enum": ["supported", "partially_supported", "contradicted", "not_verifiable"]},
        "space": {"type": "string", "enum": ["problem_space", "solution_space", "off_target"]},
        "technical_bleed": {"type": "string", "enum": ["none", "low", "medium", "high"]},
        "evidence_req_ids": {"type": "array", "items": {"type": "string"}},
        "reason": {"type": "string"},
    },
    "required": ["verdict", "space", "technical_bleed", "evidence_req_ids", "reason"],
    "additionalProperties": False,
}

PROFILE_FIT_SCHEMA = {
    "type": "object",
    "properties": {
        "terminology_fit": {"type": "integer"},
        "abstraction_fit": {"type": "integer"},
        "tone_fit": {"type": "integer"},
        "goal_fit": {"type": "integer"},
        "actionability_fit": {"type": "integer"},
        "overall_fit": {"type": "integer"},
        "confidence": {"type": "integer"},
        "rationale": {"type": "string"},
    },
    "required": [
        "terminology_fit",
        "abstraction_fit",
        "tone_fit",
        "goal_fit",
        "actionability_fit",
        "overall_fit",
        "confidence",
        "rationale",
    ],
    "additionalProperties": False,
}


def claim_system_prompt() -> str:
    return (
        "Extract concise, factual claims from an artifact text. "
        "Keep only claims that are semantically meaningful for evaluating conceptual accuracy, "
        "problem-space focus, and stakeholder adaptation. "
        "Ignore filler, greetings, rhetorical transitions, and purely stylistic language."
    )


def build_claim_user_prompt(*, artifact_type: str, project_label: str, text: str, max_claims: int) -> str:
    return (
        f"Project: {project_label}\n"
        f"Artifact type: {artifact_type}\n"
        f"Return at most {max_claims} atomic claims.\n\n"
        "Artifact text:\n"
        f"{text}"
    )


def verdict_system_prompt() -> str:
    return (
        "You are evaluating factual consistency of a generated communication artifact against "
        "human-validated requirements. Only use the supplied requirement evidence. "
        "Label a claim as supported only if the evidence directly justifies it. "
        "Label contradicted if the evidence conflicts with the claim. "
        "Label not_verifiable if the evidence is insufficient. "
        "Also classify whether the claim is oriented to the problem space, the solution space, or is off-target. "
        "Technical bleed is high when the claim foregrounds implementation details instead of stakeholder-relevant meaning."
    )


def build_verdict_user_prompt(*, claim_text: str, role: str, goal: str, evidence_blocks: list[dict[str, str]]) -> str:
    evidence = "\n\n".join(
        f"Requirement {item['req_id']} ({item['category']}): {item['text']}" for item in evidence_blocks
    )
    return (
        f"Target role: {role}\nTarget goal: {goal}\n\n"
        f"Claim:\n{claim_text}\n\n"
        "Candidate requirement evidence:\n"
        f"{evidence}"
    )


def profile_fit_system_prompt() -> str:
    return (
        "Assess how well a generated artifact fits a stakeholder profile. "
        "Use 1 to 5 integer scores, where 5 is the best fit. "
        "Judge terminology, abstraction, tone, goal fit, and actionability."
    )


def build_profile_fit_user_prompt(*, context_profile_text: str, artifact_text: str) -> str:
    return (
        "Context profile:\n"
        f"{context_profile_text}\n\n"
        "Artifact text:\n"
        f"{artifact_text}"
    )
