from __future__ import annotations

import argparse
from pathlib import Path

from a2m_phase6.collect import collect_dataset
from a2m_phase6.normalize import normalize_dataset
from a2m_phase6.scoring import score_dataset
from a2m_phase6.compare import compare_scores
from a2m_phase6.runner import run_all


def _artifact_list(value: str) -> list[str]:
    return [v.strip().lower() for v in value.split(",") if v.strip()]


def cmd_collect(args) -> int:
    collect_dataset(args.phase5_root, args.output_dir, _artifact_list(args.artifact_types), language="en")
    return 0


def cmd_normalize(args) -> int:
    rows = collect_dataset(args.phase5_root, args.output_dir, _artifact_list(args.artifact_types), language="en")
    normalize_dataset(
        rows,
        output_dir=args.output_dir,
        openai_api_key=args.openai_api_key or "",
        transcription_model=args.transcription_model,
        audio_chunk_seconds=args.audio_chunk_seconds,
        audio_overlap_seconds=args.audio_overlap_seconds,
        force_audio_chunking=args.force_audio_chunking,
    )
    return 0


def cmd_score(args) -> int:
    rows = collect_dataset(args.phase5_root, args.output_dir, _artifact_list(args.artifact_types), language="en")
    normalized = normalize_dataset(
        rows,
        output_dir=args.output_dir,
        openai_api_key=args.openai_api_key or "",
        transcription_model=args.transcription_model,
        audio_chunk_seconds=args.audio_chunk_seconds,
        audio_overlap_seconds=args.audio_overlap_seconds,
        force_audio_chunking=args.force_audio_chunking,
    )
    score_dataset(normalized, output_dir=args.output_dir, openai_api_key=args.openai_api_key, judge_model=args.judge_model, judge_effort=args.judge_effort, judge_verbosity=args.judge_verbosity, use_openai_judge=not args.no_openai_judge)
    return 0


def cmd_compare(args) -> int:
    rows = collect_dataset(args.phase5_root, args.output_dir, _artifact_list(args.artifact_types), language="en")
    normalized = normalize_dataset(
        rows,
        output_dir=args.output_dir,
        openai_api_key=args.openai_api_key or "",
        transcription_model=args.transcription_model,
        audio_chunk_seconds=args.audio_chunk_seconds,
        audio_overlap_seconds=args.audio_overlap_seconds,
        force_audio_chunking=args.force_audio_chunking,
    )
    scores = score_dataset(normalized, output_dir=args.output_dir, openai_api_key=args.openai_api_key, judge_model=args.judge_model, judge_effort=args.judge_effort, judge_verbosity=args.judge_verbosity, use_openai_judge=not args.no_openai_judge)
    compare_scores(scores, output_dir=args.output_dir)
    return 0


def cmd_all(args) -> int:
    run_all(
        phase5_root=args.phase5_root,
        out_dir=args.output_dir,
        artifact_types=_artifact_list(args.artifact_types),
        openai_api_key=args.openai_api_key,
        transcription_model=args.transcription_model,
        judge_model=args.judge_model,
        judge_effort=args.judge_effort,
        judge_verbosity=args.judge_verbosity,
        use_openai_judge=not args.no_openai_judge,
        force=args.force,
        audio_chunk_seconds=args.audio_chunk_seconds,
        audio_overlap_seconds=args.audio_overlap_seconds,
        force_audio_chunking=args.force_audio_chunking,
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Phase 6 evaluation for AIMEDIA experiment")
    sub = p.add_subparsers(dest="command", required=True)

    def add_shared(sp):
        sp.add_argument("--phase5-root", required=True, type=Path)
        sp.add_argument("--output-dir", required=True, type=Path)
        sp.add_argument("--artifact-types", default="report,audio")
        sp.add_argument("--openai-api-key", default="")
        sp.add_argument("--transcription-model", default="gpt-4o-mini-transcribe")
        sp.add_argument("--judge-model", default="gpt-5.4-2026-03-05")
        sp.add_argument("--judge-effort", default="low")
        sp.add_argument("--judge-verbosity", default="low")
        sp.add_argument("--audio-chunk-seconds", type=int, default=300)
        sp.add_argument("--audio-overlap-seconds", type=int, default=2)
        sp.add_argument("--force-audio-chunking", action="store_true")
        sp.add_argument("--no-openai-judge", action="store_true")
        sp.add_argument("--force", action="store_true")

    for name, func in [("collect", cmd_collect), ("normalize", cmd_normalize), ("score", cmd_score), ("compare", cmd_compare), ("all", cmd_all)]:
        sp = sub.add_parser(name)
        add_shared(sp)
        sp.set_defaults(func=func)
    return p


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
