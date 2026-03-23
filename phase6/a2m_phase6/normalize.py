from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from .models import DatasetRow, NormalizedRow
from .openai_api import OpenAIClient, OpenAIPhase6Error
from .text_utils import read_text_file, markdown_to_text


def _normalize_report(row: DatasetRow) -> tuple[str, dict[str, Any], str | None]:
    path = Path(row.artifact_path).expanduser().resolve()
    text = markdown_to_text(read_text_file(path)).strip()
    return text, {"normalization_mode": "direct_text_read", "source_path": str(path)}, None


def _normalize_audio(
    row: DatasetRow,
    *,
    openai_api_key: str,
    transcription_model: str,
    audio_chunk_seconds: int,
    audio_overlap_seconds: int,
    force_audio_chunking: bool,
) -> tuple[str, dict[str, Any], str | None]:
    client = OpenAIClient(openai_api_key)
    payload = client.transcribe_audio(
        audio_path=Path(row.artifact_path),
        model=transcription_model,
        language="en",
        chunk_seconds=audio_chunk_seconds,
        overlap_seconds=audio_overlap_seconds,
        force_chunking=force_audio_chunking,
    )
    text = str(payload.get("text", "")).strip()
    meta = {
        "normalization_mode": "openai_transcription",
        "model": transcription_model,
    }
    extra = payload.get("_transcription_meta")
    if isinstance(extra, dict):
        meta.update(extra)
    meta["raw_response_keys"] = sorted(payload.keys())
    return text, meta, None


def normalize_dataset(
    rows: list[DatasetRow],
    *,
    output_dir: str | Path,
    openai_api_key: str,
    transcription_model: str = "gpt-4o-mini-transcribe",
    audio_chunk_seconds: int = 300,
    audio_overlap_seconds: int = 2,
    force_audio_chunking: bool = False,
) -> list[NormalizedRow]:
    output_dir = Path(output_dir).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    normalized_rows: list[NormalizedRow] = []
    for row in rows:
        text = ""
        meta: dict[str, Any] = {}
        error: str | None = None
        try:
            if row.artifact_type == "report":
                text, meta, error = _normalize_report(row)
            elif row.artifact_type == "audio":
                text, meta, error = _normalize_audio(
                    row,
                    openai_api_key=openai_api_key,
                    transcription_model=transcription_model,
                    audio_chunk_seconds=audio_chunk_seconds,
                    audio_overlap_seconds=audio_overlap_seconds,
                    force_audio_chunking=force_audio_chunking,
                )
            else:
                error = f"Unsupported artifact type: {row.artifact_type}"
        except OpenAIPhase6Error as exc:
            error = str(exc)
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
        nrow = NormalizedRow(
            project_slug=row.project_slug,
            profile_id=row.profile_id,
            role=row.role,
            goal=row.goal,
            group=row.group,
            language=row.language,
            artifact_type=row.artifact_type,
            artifact_path=row.artifact_path,
            normalized_text_path="",
            context_profile_path=row.context_profile_path,
            validated_requirements_path=row.validated_requirements_path,
            normalized_text=text,
            normalization_error=error,
            normalization_meta=meta,
        )
        stem = f"{row.project_slug}__{row.profile_id}__{row.group.lower()}__{row.artifact_type}"
        text_path = output_dir / f"{stem}.txt"
        text_path.write_text(text or "", encoding="utf-8")
        nrow.normalized_text_path = str(text_path)
        normalized_rows.append(nrow)

    (output_dir / "phase6_normalized.json").write_text(
        json.dumps([r.to_dict() for r in normalized_rows], indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    if normalized_rows:
        with (output_dir / "phase6_normalized.csv").open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(normalized_rows[0].to_dict().keys()))
            writer.writeheader()
            for row in normalized_rows:
                writer.writerow(row.to_dict())
    return normalized_rows
