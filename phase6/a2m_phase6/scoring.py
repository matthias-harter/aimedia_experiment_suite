from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, Iterable

from .models import ArtifactScore, Claim, NormalizedRow, Requirement
from .openai_api import OpenAIClient, OpenAIPhase6Error
from .parse_inputs import parse_context_profile, parse_validated_requirements
from .text_utils import (
    classify_space,
    code_token_density,
    flesch_kincaid_grade,
    flesch_reading_ease,
    jargon_density,
    lexical_similarity,
    readability_target_distance,
    sentences,
    tokenize,
)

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
                    "support_label": {"type": "string", "enum": ["supported", "partially_supported", "contradicted", "not_verifiable"]},
                    "space_label": {"type": "string", "enum": ["problem_space", "solution_space", "off_target"]},
                    "technical_bleed": {"type": "boolean"},
                    "referenced_requirement_ids": {"type": "array", "items": {"type": "string"}},
                    "support_reason": {"type": "string"},
                },
                "required": ["claim_id", "text", "support_label", "space_label", "technical_bleed", "referenced_requirement_ids", "support_reason"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["claims"],
    "additionalProperties": False,
}

PROFILE_SCHEMA = {
    "type": "object",
    "properties": {
        "terminology": {"type": "number"},
        "abstraction": {"type": "number"},
        "tone": {"type": "number"},
        "goal_fit": {"type": "number"},
        "actionability": {"type": "number"},
        "overall": {"type": "number"},
        "reason": {"type": "string"},
    },
    "required": ["terminology", "abstraction", "tone", "goal_fit", "actionability", "overall", "reason"],
    "additionalProperties": False,
}


def _requirement_cache(path: str, cache: dict[str, list[Requirement]]) -> list[Requirement]:
    if path not in cache:
        cache[path] = parse_validated_requirements(path)
    return cache[path]


def _profile_cache(path: str, cache: dict[str, Any]):
    if path not in cache:
        cache[path] = parse_context_profile(path)
    return cache[path]


def _sentence_claims(text: str) -> list[Claim]:
    claims: list[Claim] = []
    for idx, sent in enumerate(sentences(text), start=1):
        if len(tokenize(sent)) < 4:
            continue
        space_label, bleed = classify_space(sent)
        claims.append(Claim(claim_id=f"C{idx:03d}", text=sent, space_label=space_label, technical_bleed=bleed))
    return claims


def _top_requirements_for_claim(claim: str, requirements: list[Requirement], k: int = 5) -> list[Requirement]:
    ranked = sorted(requirements, key=lambda r: lexical_similarity(claim, r.text), reverse=True)
    return [r for r in ranked[:k] if lexical_similarity(claim, r.text) > 0.02]


def _heuristic_judge_claims(claims: list[Claim], requirements: list[Requirement]) -> list[Claim]:
    for claim in claims:
        top = _top_requirements_for_claim(claim.text, requirements, k=3)
        scores = [(r, lexical_similarity(claim.text, r.text)) for r in top]
        best_r, best_score = (scores[0] if scores else (None, 0.0))
        if best_score >= 0.30:
            claim.support_label = "supported"
        elif best_score >= 0.18:
            claim.support_label = "partially_supported"
        else:
            claim.support_label = "not_verifiable"
        if best_r is not None:
            claim.referenced_requirement_ids = [best_r.req_id]
            claim.support_reason = f"Best lexical match: {best_r.req_id} ({best_score:.2f})"
        else:
            claim.support_reason = "No close requirement match found."
    return claims


def _batched(items: list[Claim], batch_size: int) -> Iterable[list[Claim]]:
    for start in range(0, len(items), batch_size):
        yield items[start:start + batch_size]


def _apply_judged_payload(target_claims: list[Claim], payload: dict[str, Any]) -> list[Claim]:
    by_id = {c.claim_id: c for c in target_claims}
    for item in payload.get("claims", []):
        cid = item.get("claim_id")
        if cid not in by_id:
            continue
        c = by_id[cid]
        c.support_label = item.get("support_label", c.support_label)
        c.space_label = item.get("space_label", c.space_label)
        c.technical_bleed = bool(item.get("technical_bleed", c.technical_bleed))
        c.referenced_requirement_ids = list(item.get("referenced_requirement_ids", c.referenced_requirement_ids))
        c.support_reason = item.get("support_reason", "")
    return target_claims


def _openai_judge_claim_batch(
    batch_claims: list[Claim],
    requirements: list[Requirement],
    client: OpenAIClient,
    model: str,
    effort: str,
    verbosity: str,
) -> list[Claim]:
    claim_lines = "\n".join(f"{c.claim_id}: {c.text}" for c in batch_claims)
    req_lines = "\n".join(f"{r.req_id} [{r.category}]: {r.text[:500]}" for r in requirements[:120])
    system = "You evaluate generated media against human-validated requirements. Judge each claim conservatively."
    user = (
        "Requirements:\n" + req_lines + "\n\n"
        "Claims:\n" + claim_lines + "\n\n"
        "For each claim, assign support_label, space_label, technical_bleed, referenced requirement ids, and a short reason."
    )
    payload = client.create_json(
        model=model,
        system_prompt=system,
        user_prompt=user,
        schema_name="claim_judgement",
        schema=CLAIM_SCHEMA,
        effort=effort,
        verbosity=verbosity,
        max_output_tokens=8000,
    )
    return _apply_judged_payload(batch_claims, payload)


def _openai_judge_claims(
    claims: list[Claim],
    requirements: list[Requirement],
    client: OpenAIClient,
    model: str,
    effort: str,
    verbosity: str,
    *,
    batch_size: int | None = None,
) -> tuple[list[Claim], list[str]]:
    warnings: list[str] = []
    if not claims:
        return claims, warnings
    if not batch_size or len(claims) <= batch_size:
        try:
            return _openai_judge_claim_batch(claims, requirements, client, model, effort, verbosity), warnings
        except OpenAIPhase6Error as exc:
            warnings.append(str(exc))
            return _heuristic_judge_claims(claims, requirements), warnings

    merged: list[Claim] = []
    for batch_index, batch in enumerate(_batched(claims, batch_size), start=1):
        try:
            judged = _openai_judge_claim_batch(batch, requirements, client, model, effort, verbosity)
        except OpenAIPhase6Error as exc:
            warnings.append(f"claim_batch_{batch_index}: {exc}")
            judged = _heuristic_judge_claims(batch, requirements)
        merged.extend(judged)
    return merged, warnings


def _heuristic_profile_fit(text: str, cp) -> dict[str, float]:
    target = (cp.complexity_ceiling or "medium").lower()
    fre = flesch_reading_ease(text)
    jargon = jargon_density(text)
    tone = 4.0 if any(tok in tokenize(text) for tok in tokenize(cp.tone_guidance)) else 3.0
    abstraction = 5.0 - min(4.0, readability_target_distance(text, target) / 15.0)
    terminology = max(1.0, 5.0 - jargon * 20.0) if target == "low" else min(5.0, 2.0 + jargon * 15.0)
    goal_fit = 4.0 if cp.goal and any(tok in tokenize(text) for tok in tokenize(cp.goal)) else 3.0
    actionability = 4.0 if any(w in tokenize(text) for w in ["should", "can", "recommend", "benefit", "allows"]) else 3.0
    overall = max(1.0, min(5.0, (terminology + abstraction + tone + goal_fit + actionability) / 5.0))
    return {
        "terminology": float(max(1.0, min(5.0, terminology))),
        "abstraction": float(max(1.0, min(5.0, abstraction))),
        "tone": float(max(1.0, min(5.0, tone))),
        "goal_fit": float(max(1.0, min(5.0, goal_fit))),
        "actionability": float(max(1.0, min(5.0, actionability))),
        "overall": float(max(1.0, min(5.0, overall))),
        "reason": "heuristic",
    }


def _openai_profile_fit(text: str, cp, client: OpenAIClient, model: str, effort: str, verbosity: str) -> dict[str, Any]:
    system = "You score how well a generated communication artifact matches the target audience profile. Scores are from 1.0 to 5.0."
    user = (
        f"Profile:\nRole: {cp.role}\nGoal: {cp.goal}\nKnowledge level: {cp.knowledge_level}\n"
        f"Complexity ceiling: {cp.complexity_ceiling}\nTone guidance: {cp.tone_guidance}\n"
        f"Terminology guidance: {cp.terminology_guidance}\nExplanation style: {', '.join(cp.explanation_style)}\n\n"
        f"Artifact text:\n{text[:12000]}"
    )
    return client.create_json(
        model=model,
        system_prompt=system,
        user_prompt=user,
        schema_name="profile_fit",
        schema=PROFILE_SCHEMA,
        effort=effort,
        verbosity=verbosity,
        max_output_tokens=2000,
    )


def _coverage_metrics(requirements: list[Requirement], text: str) -> dict[str, float]:
    sents = sentences(text)
    categories = {
        "Functional": [],
        "Non-Functional": [],
        "Business": [],
        "Regulatory/Compliance": [],
        "Teleological": [],
    }
    covered_total = 0
    for req in requirements:
        best = max((lexical_similarity(req.text, s) for s in sents), default=0.0)
        covered = best >= 0.18
        if covered:
            covered_total += 1
        categories.setdefault(req.category, []).append(1.0 if covered else 0.0)
    total = len(requirements) or 1
    return {
        "requirement_coverage_ratio": covered_total / total,
        "requirement_coverage_functional": sum(categories.get("Functional", [])) / max(1, len(categories.get("Functional", []))),
        "requirement_coverage_non_functional": sum(categories.get("Non-Functional", [])) / max(1, len(categories.get("Non-Functional", []))),
        "requirement_coverage_business": sum(categories.get("Business", [])) / max(1, len(categories.get("Business", []))),
        "requirement_coverage_regulatory": sum(categories.get("Regulatory/Compliance", [])) / max(1, len(categories.get("Regulatory/Compliance", []))),
        "requirement_coverage_teleological": sum(categories.get("Teleological", [])) / max(1, len(categories.get("Teleological", []))),
    }


def score_dataset(
    rows: list[NormalizedRow],
    *,
    output_dir: str | Path,
    openai_api_key: str | None = None,
    judge_model: str = "gpt-5.4-2026-03-05",
    judge_effort: str = "low",
    judge_verbosity: str = "low",
    use_openai_judge: bool = True,
) -> list[ArtifactScore]:
    output_dir = Path(output_dir).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    requirement_cache: dict[str, list[Requirement]] = {}
    profile_cache: dict[str, Any] = {}

    client: OpenAIClient | None = None
    client_init_error: str | None = None
    if use_openai_judge:
        try:
            client = OpenAIClient(openai_api_key)
        except Exception as exc:
            client = None
            client_init_error = str(exc)

    scores: list[ArtifactScore] = []
    for row in rows:
        score = ArtifactScore(
            project_slug=row.project_slug,
            profile_id=row.profile_id,
            role=row.role,
            goal=row.goal,
            group=row.group,
            language=row.language,
            artifact_type=row.artifact_type,
            artifact_path=row.artifact_path,
            normalized_text_path=row.normalized_text_path,
            context_profile_path=row.context_profile_path,
            validated_requirements_path=row.validated_requirements_path,
        )

        judge_warnings: list[str] = []
        openai_errors: list[str] = []
        if client_init_error and use_openai_judge:
            judge_warnings.append(f"OpenAI judge unavailable: {client_init_error}")
            openai_errors.append(client_init_error)

        if row.normalization_error:
            score.scoring_error = f"Normalization failed: {row.normalization_error}"
            score.meta = {
                "judge_warning": "; ".join(judge_warnings) if judge_warnings else None,
                "openai_error": "; ".join(openai_errors) if openai_errors else None,
                "judge_mode": "not_run",
                "profile_fit_reason": "normalization_error",
                "claims": [],
            }
            scores.append(score)
            continue

        text = row.normalized_text
        requirements = _requirement_cache(row.validated_requirements_path, requirement_cache)
        cp = _profile_cache(row.context_profile_path, profile_cache)
        claims = _sentence_claims(text)

        claim_judge_mode = "heuristic"
        profile_judge_mode = "heuristic"

        if client is not None:
            batch_size = 40 if row.artifact_type == "audio" else None
            judged_claims, claim_batch_warnings = _openai_judge_claims(
                claims,
                requirements,
                client,
                judge_model,
                judge_effort,
                judge_verbosity,
                batch_size=batch_size,
            )
            claims = judged_claims
            if claim_batch_warnings:
                judge_warnings.extend(claim_batch_warnings)
                openai_errors.extend(claim_batch_warnings)
                claim_judge_mode = "mixed" if len(claim_batch_warnings) < max(1, (len(claims) + (batch_size or len(claims)) - 1) // (batch_size or len(claims))) else "heuristic"
            else:
                claim_judge_mode = "openai"

            try:
                pf = _openai_profile_fit(text, cp, client, judge_model, judge_effort, judge_verbosity)
                profile_judge_mode = "openai"
            except OpenAIPhase6Error as exc:
                judge_warnings.append(f"profile_fit: {exc}")
                openai_errors.append(str(exc))
                pf = _heuristic_profile_fit(text, cp)
                profile_judge_mode = "heuristic"
        else:
            claims = _heuristic_judge_claims(claims, requirements)
            pf = _heuristic_profile_fit(text, cp)

        counts = {
            "supported": 0,
            "partially_supported": 0,
            "contradicted": 0,
            "not_verifiable": 0,
            "problem_space": 0,
            "solution_space": 0,
            "off_target": 0,
            "technical_bleed": 0,
        }
        for c in claims:
            counts[c.support_label or "not_verifiable"] = counts.get(c.support_label or "not_verifiable", 0) + 1
            counts[c.space_label or "off_target"] = counts.get(c.space_label or "off_target", 0) + 1
            counts["technical_bleed"] += 1 if c.technical_bleed else 0

        total_claims = max(1, len(claims))
        score.claim_count = len(claims)
        score.word_count = len(tokenize(text))
        score.supported_claim_ratio = counts["supported"] / total_claims
        score.partially_supported_claim_ratio = counts["partially_supported"] / total_claims
        score.contradicted_claim_ratio = counts["contradicted"] / total_claims
        score.not_verifiable_claim_ratio = counts["not_verifiable"] / total_claims
        score.hallucination_claim_ratio = (counts["contradicted"] + counts["not_verifiable"]) / total_claims
        score.problem_space_ratio = counts["problem_space"] / total_claims
        score.solution_space_ratio = counts["solution_space"] / total_claims
        score.off_target_ratio = counts["off_target"] / total_claims
        score.technical_bleed_ratio = counts["technical_bleed"] / total_claims

        cov = _coverage_metrics(requirements, text)
        for k, v in cov.items():
            setattr(score, k, v)

        score.profile_fit_terminology = float(pf.get("terminology", 0.0))
        score.profile_fit_abstraction = float(pf.get("abstraction", 0.0))
        score.profile_fit_tone = float(pf.get("tone", 0.0))
        score.profile_fit_goal = float(pf.get("goal_fit", 0.0))
        score.profile_fit_actionability = float(pf.get("actionability", 0.0))
        score.profile_fit_overall = float(pf.get("overall", 0.0))
        score.flesch_reading_ease = flesch_reading_ease(text)
        score.flesch_kincaid_grade = flesch_kincaid_grade(text)
        score.jargon_density = jargon_density(text)
        score.code_token_density = code_token_density(text)
        score.readability_target_distance = readability_target_distance(text, cp.complexity_ceiling)

        judge_mode = "heuristic"
        if claim_judge_mode == "openai" and profile_judge_mode == "openai":
            judge_mode = "openai"
        elif claim_judge_mode == "heuristic" and profile_judge_mode == "heuristic":
            judge_mode = "heuristic"
        else:
            judge_mode = "mixed"

        score.meta = {
            "claims": [c.to_dict() for c in claims],
            "profile_fit_reason": pf.get("reason", ""),
            "judge_mode": judge_mode,
            "claim_judge_mode": claim_judge_mode,
            "profile_judge_mode": profile_judge_mode,
            "judge_warning": "; ".join(judge_warnings) if judge_warnings else None,
            "openai_error": "; ".join(openai_errors) if openai_errors else None,
            "openai_judge_attempted": bool(use_openai_judge),
            "openai_judge_available": client is not None,
        }
        if row.artifact_type == "audio":
            score.meta["claim_batching"] = {"enabled": True, "batch_size": 40}
        else:
            score.meta["claim_batching"] = {"enabled": False, "batch_size": None}

        scores.append(score)

    (output_dir / "artifact_scores.json").write_text(
        json.dumps([s.to_dict() for s in scores], indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    if scores:
        with (output_dir / "artifact_scores.csv").open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(scores[0].to_dict().keys()))
            writer.writeheader()
            for s in scores:
                row = s.to_dict().copy()
                row["meta"] = json.dumps(row["meta"], ensure_ascii=False)
                writer.writerow(row)
    return scores
