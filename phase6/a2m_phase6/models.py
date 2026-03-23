from __future__ import annotations

from dataclasses import dataclass, asdict, field
from typing import Any


@dataclass
class Requirement:
    req_id: str
    category: str
    text: str
    rationale: str = ""
    evidence_paths: str = ""
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ContextProfile:
    role: str = ""
    goal: str = ""
    knowledge_level: str = ""
    bloom_stage: str = ""
    complexity_ceiling: str = "medium"
    tone_guidance: str = ""
    terminology_guidance: str = ""
    explanation_style: list[str] = field(default_factory=list)
    linguistic_markers: list[str] = field(default_factory=list)
    source_path: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class DatasetRow:
    project_slug: str
    profile_id: str
    role: str
    goal: str
    group: str
    language: str
    artifact_type: str
    artifact_path: str
    manifest_path: str
    context_profile_path: str
    validated_requirements_path: str
    experiment_id: str = ""
    run_id: str = ""
    notebook_id: str = ""
    artifact_id: str = ""
    normalized_context_profile_path: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class NormalizedRow:
    project_slug: str
    profile_id: str
    role: str
    goal: str
    group: str
    language: str
    artifact_type: str
    artifact_path: str
    normalized_text_path: str
    context_profile_path: str
    validated_requirements_path: str
    normalized_text: str = ""
    normalization_error: str | None = None
    normalization_meta: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Claim:
    claim_id: str
    text: str
    support_label: str = ""
    space_label: str = ""
    technical_bleed: bool = False
    referenced_requirement_ids: list[str] = field(default_factory=list)
    support_reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ArtifactScore:
    project_slug: str
    profile_id: str
    role: str
    goal: str
    group: str
    language: str
    artifact_type: str
    artifact_path: str
    normalized_text_path: str
    context_profile_path: str
    validated_requirements_path: str
    word_count: int = 0
    claim_count: int = 0
    supported_claim_ratio: float = 0.0
    partially_supported_claim_ratio: float = 0.0
    contradicted_claim_ratio: float = 0.0
    not_verifiable_claim_ratio: float = 0.0
    hallucination_claim_ratio: float = 0.0
    problem_space_ratio: float = 0.0
    solution_space_ratio: float = 0.0
    off_target_ratio: float = 0.0
    technical_bleed_ratio: float = 0.0
    requirement_coverage_ratio: float = 0.0
    requirement_coverage_functional: float = 0.0
    requirement_coverage_non_functional: float = 0.0
    requirement_coverage_business: float = 0.0
    requirement_coverage_regulatory: float = 0.0
    requirement_coverage_teleological: float = 0.0
    profile_fit_terminology: float = 0.0
    profile_fit_abstraction: float = 0.0
    profile_fit_tone: float = 0.0
    profile_fit_goal: float = 0.0
    profile_fit_actionability: float = 0.0
    profile_fit_overall: float = 0.0
    flesch_reading_ease: float = 0.0
    flesch_kincaid_grade: float = 0.0
    jargon_density: float = 0.0
    code_token_density: float = 0.0
    readability_target_distance: float = 0.0
    scoring_error: str | None = None
    meta: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class PairwiseDelta:
    project_slug: str
    profile_id: str
    role: str
    goal: str
    artifact_type: str
    a_artifact_path: str
    b_artifact_path: str
    delta_supported_claim_ratio: float = 0.0
    delta_partially_supported_claim_ratio: float = 0.0
    delta_contradicted_claim_ratio: float = 0.0
    delta_not_verifiable_claim_ratio: float = 0.0
    delta_hallucination_claim_ratio: float = 0.0
    delta_problem_space_ratio: float = 0.0
    delta_solution_space_ratio: float = 0.0
    delta_off_target_ratio: float = 0.0
    delta_technical_bleed_ratio: float = 0.0
    delta_requirement_coverage_ratio: float = 0.0
    delta_requirement_coverage_functional: float = 0.0
    delta_requirement_coverage_non_functional: float = 0.0
    delta_requirement_coverage_business: float = 0.0
    delta_requirement_coverage_regulatory: float = 0.0
    delta_requirement_coverage_teleological: float = 0.0
    delta_profile_fit_terminology: float = 0.0
    delta_profile_fit_abstraction: float = 0.0
    delta_profile_fit_tone: float = 0.0
    delta_profile_fit_goal: float = 0.0
    delta_profile_fit_actionability: float = 0.0
    delta_profile_fit_overall: float = 0.0
    delta_flesch_reading_ease: float = 0.0
    delta_flesch_kincaid_grade: float = 0.0
    delta_jargon_density: float = 0.0
    delta_code_token_density: float = 0.0
    delta_readability_target_distance: float = 0.0
    meta: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
