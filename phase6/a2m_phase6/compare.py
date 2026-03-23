from __future__ import annotations

import csv
import json
from collections import defaultdict
from pathlib import Path

from .models import ArtifactScore, PairwiseDelta
from .text_utils import iqr, mean, median

METRICS = [
    "supported_claim_ratio",
    "partially_supported_claim_ratio",
    "contradicted_claim_ratio",
    "not_verifiable_claim_ratio",
    "hallucination_claim_ratio",
    "problem_space_ratio",
    "solution_space_ratio",
    "off_target_ratio",
    "technical_bleed_ratio",
    "requirement_coverage_ratio",
    "requirement_coverage_functional",
    "requirement_coverage_non_functional",
    "requirement_coverage_business",
    "requirement_coverage_regulatory",
    "requirement_coverage_teleological",
    "profile_fit_terminology",
    "profile_fit_abstraction",
    "profile_fit_tone",
    "profile_fit_goal",
    "profile_fit_actionability",
    "profile_fit_overall",
    "flesch_reading_ease",
    "flesch_kincaid_grade",
    "jargon_density",
    "code_token_density",
    "readability_target_distance",
]

HIGHER_IS_BETTER = {
    "supported_claim_ratio": True,
    "partially_supported_claim_ratio": True,
    "contradicted_claim_ratio": False,
    "not_verifiable_claim_ratio": False,
    "hallucination_claim_ratio": False,
    "problem_space_ratio": True,
    "solution_space_ratio": False,
    "off_target_ratio": False,
    "technical_bleed_ratio": False,
    "requirement_coverage_ratio": True,
    "requirement_coverage_functional": True,
    "requirement_coverage_non_functional": True,
    "requirement_coverage_business": True,
    "requirement_coverage_regulatory": True,
    "requirement_coverage_teleological": True,
    "profile_fit_terminology": True,
    "profile_fit_abstraction": True,
    "profile_fit_tone": True,
    "profile_fit_goal": True,
    "profile_fit_actionability": True,
    "profile_fit_overall": True,
    "flesch_reading_ease": True,
    "flesch_kincaid_grade": False,
    "jargon_density": False,
    "code_token_density": False,
    "readability_target_distance": False,
}


def compare_scores(scores: list[ArtifactScore], *, output_dir: str | Path) -> tuple[list[PairwiseDelta], dict, dict]:
    output_dir = Path(output_dir).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    by_key: dict[tuple[str, str, str], dict[str, ArtifactScore]] = defaultdict(dict)
    for s in scores:
        by_key[(s.project_slug, s.profile_id, s.artifact_type)][s.group.upper()] = s
    deltas: list[PairwiseDelta] = []
    for (project_slug, profile_id, artifact_type), groups in by_key.items():
        if "A" not in groups or "B" not in groups:
            continue
        a = groups["A"]
        b = groups["B"]
        d = PairwiseDelta(
            project_slug=project_slug,
            profile_id=profile_id,
            role=a.role,
            goal=a.goal,
            artifact_type=artifact_type,
            a_artifact_path=a.artifact_path,
            b_artifact_path=b.artifact_path,
        )
        for metric in METRICS:
            setattr(d, f"delta_{metric}", float(getattr(b, metric)) - float(getattr(a, metric)))
        deltas.append(d)

    summary = {}
    for metric in METRICS:
        vals = [getattr(d, f"delta_{metric}") for d in deltas]
        better_b = sum(1 for v in vals if (v > 0 if HIGHER_IS_BETTER[metric] else v < 0))
        summary[metric] = {
            "n_pairs": len(vals),
            "mean_delta_b_minus_a": mean(vals),
            "median_delta_b_minus_a": median(vals),
            "iqr_delta_b_minus_a": iqr(vals),
            "b_wins": better_b,
            "direction_if_positive": "better" if HIGHER_IS_BETTER[metric] else "worse",
        }

    by_artifact = defaultdict(list)
    for d in deltas:
        by_artifact[d.artifact_type].append(d)
    artifact_summary = {}
    for artifact_type, items in by_artifact.items():
        artifact_summary[artifact_type] = {
            metric: {
                "mean_delta_b_minus_a": mean([getattr(d, f"delta_{metric}") for d in items]),
                "median_delta_b_minus_a": median([getattr(d, f"delta_{metric}") for d in items]),
                "n_pairs": len(items),
            }
            for metric in METRICS
        }

    (output_dir / "comparison_deltas.json").write_text(json.dumps([d.to_dict() for d in deltas], indent=2, ensure_ascii=False), encoding="utf-8")
    if deltas:
        with (output_dir / "comparison_deltas.csv").open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(deltas[0].to_dict().keys()))
            writer.writeheader()
            for d in deltas:
                writer.writerow(d.to_dict())
    (output_dir / "comparison_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    (output_dir / "artifact_type_summary.json").write_text(json.dumps(artifact_summary, indent=2, ensure_ascii=False), encoding="utf-8")
    return deltas, summary, artifact_summary
