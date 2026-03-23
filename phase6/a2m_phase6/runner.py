from __future__ import annotations

import json
from pathlib import Path

from .collect import collect_dataset
from .compare import compare_scores
from .export_tex import export_tables
from .normalize import normalize_dataset
from .scoring import score_dataset


def run_all(
    *,
    phase5_root: str | Path,
    out_dir: str | Path,
    artifact_types: list[str],
    openai_api_key: str | None = None,
    transcription_model: str = "gpt-4o-mini-transcribe",
    judge_model: str = "gpt-5.4-2026-03-05",
    judge_effort: str = "low",
    judge_verbosity: str = "low",
    use_openai_judge: bool = True,
    force: bool = False,
    audio_chunk_seconds: int = 300,
    audio_overlap_seconds: int = 2,
    force_audio_chunking: bool = False,
) -> dict:
    out_dir = Path(out_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    dataset = collect_dataset(phase5_root=phase5_root, out_dir=out_dir, artifact_types=artifact_types, language="en")
    normalized = normalize_dataset(
        dataset,
        output_dir=out_dir,
        openai_api_key=openai_api_key or "",
        transcription_model=transcription_model,
        audio_chunk_seconds=audio_chunk_seconds,
        audio_overlap_seconds=audio_overlap_seconds,
        force_audio_chunking=force_audio_chunking,
    )
    scores = score_dataset(normalized, output_dir=out_dir, openai_api_key=openai_api_key, judge_model=judge_model, judge_effort=judge_effort, judge_verbosity=judge_verbosity, use_openai_judge=use_openai_judge)
    deltas, summary, artifact_summary = compare_scores(scores, output_dir=out_dir)
    paper_dir = out_dir / "paper_tables"
    export_tables(output_dir=paper_dir, dataset_rows=[r.to_dict() for r in dataset], scores=scores, deltas=deltas, summary=summary, artifact_summary=artifact_summary)
    result = {
        "dataset_rows": len(dataset),
        "normalized_rows": len(normalized),
        "scored_rows": len(scores),
        "paired_deltas": len(deltas),
        "paper_tables_dir": str(paper_dir),
        "output_dir": str(out_dir),
        "audio_chunk_seconds": audio_chunk_seconds,
        "audio_overlap_seconds": audio_overlap_seconds,
        "force_audio_chunking": force_audio_chunking,
    }
    (out_dir / "phase6_result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result
