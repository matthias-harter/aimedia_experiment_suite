from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from .models import DatasetRow
from .parse_inputs import parse_context_profile


def _resolve_path(value: str | None, base_dir: Path) -> Path | None:
    if not value:
        return None
    p = Path(value).expanduser()
    return (base_dir / p).resolve() if not p.is_absolute() else p.resolve()


def _first_existing_path(candidates: list[Path | None]) -> Path | None:
    for p in candidates:
        if p and p.exists():
            return p.resolve()
    return None


def _find_project_root(start: Path) -> Path:
    cur = start.resolve()
    for p in [cur, *cur.parents]:
        if (p / "shared").exists() and (p / "profiles").exists():
            return p
    return cur.parent


def _extract_artifacts(manifest: dict[str, Any]) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []

    for key in ("artifacts", "results", "successful_artifacts"):
        value = manifest.get(key)
        if isinstance(value, list):
            for item in value:
                if isinstance(item, dict) and (
                    item.get("output_path") or item.get("name") or item.get("artifact_type")
                ):
                    candidates.append(item)

    if candidates:
        return candidates

    def walk(obj: Any):
        if isinstance(obj, dict):
            if obj.get("output_path") and (obj.get("name") or obj.get("artifact_type")):
                candidates.append(obj)
            for v in obj.values():
                walk(v)
        elif isinstance(obj, list):
            for v in obj:
                walk(v)

    walk(manifest)

    seen = set()
    out = []
    for item in candidates:
        key = (item.get("name") or item.get("artifact_type"), item.get("output_path"))
        if key not in seen:
            seen.add(key)
            out.append(item)
    return out


def collect_dataset(
    phase5_root: str | Path,
    out_dir: str | Path,
    artifact_types: list[str],
    language: str = "en",
) -> list[DatasetRow]:
    root = Path(phase5_root).expanduser().resolve()
    out = Path(out_dir).expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)
    artifact_types = {a.strip().lower() for a in artifact_types if a.strip()}

    rows: list[DatasetRow] = []

    for manifest_path in sorted(root.rglob("phase5_manifest.json")):
        manifest_dir = manifest_path.parent
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        project_root = _find_project_root(manifest_path)

        group = (manifest.get("group") or manifest_dir.parent.name.replace("group_", "").upper()).upper()
        lang = (manifest.get("language") or manifest_dir.name).lower()
        if lang != language:
            continue

        project_slug = manifest.get("project_slug") or project_root.name
        profile_id = (
            manifest.get("profile_id")
            or (manifest_dir.parents[2].name if len(manifest_dir.parents) >= 3 else "")
        )
        experiment_id = manifest.get("experiment_id", "")
        run_id = manifest.get("run_id", "")
        notebook_id = manifest.get("notebook_id", "")

        # ---- robust context-profile resolution ----
        manifest_profile_candidates = [
            _resolve_path(manifest.get("normalized_context_profile_file"), manifest_dir),
            _resolve_path(manifest.get("context_profile"), manifest_dir),
            _resolve_path(manifest.get("inputs", {}).get("context_profile"), manifest_dir),
            _resolve_path(manifest.get("normalized_context_profile_path"), manifest_dir),
        ]

        inferred_phase4_dir = manifest_dir.parent.parent.parent / "phase4"
        inferred_profile_candidates = [
            inferred_phase4_dir / "context_profile_control_en.md",
            inferred_phase4_dir / "normalized_control_profile_en.md",
            inferred_phase4_dir / "context_profile.md",
        ]

        context_profile = _first_existing_path(
            manifest_profile_candidates + inferred_profile_candidates
        )

        if context_profile is None:
            raise FileNotFoundError(
                "No usable context profile found for Phase 6.\n"
                f"Manifest: {manifest_path}\n"
                f"Tried manifest references: {[str(p) for p in manifest_profile_candidates if p is not None]}\n"
                f"Tried inferred files: {[str(p) for p in inferred_profile_candidates]}"
            )

        cp = parse_context_profile(context_profile)

        # ---- robust validated-requirements resolution ----
        validated_candidates = [
            _resolve_path(manifest.get("validated_requirements"), manifest_dir),
            _resolve_path(manifest.get("validated_requirements_path"), manifest_dir),
            _resolve_path(manifest.get("inputs", {}).get("validated_requirements"), manifest_dir),
            project_root / "shared" / "phase3" / "validated_requirements.md",
        ]
        validated_requirements = _first_existing_path(validated_candidates)

        if validated_requirements is None:
            raise FileNotFoundError(
                "No validated_requirements.md found for Phase 6.\n"
                f"Manifest: {manifest_path}\n"
                f"Tried: {[str(p) for p in validated_candidates if p is not None]}"
            )

        for artifact in _extract_artifacts(manifest):
            artifact_name = (artifact.get("name") or artifact.get("artifact_type") or "").lower()
            if artifact_name == "audio_overview":
                artifact_name = "audio"

            if artifact_name not in artifact_types:
                continue

            artifact_path = _resolve_path(artifact.get("output_path"), manifest_dir)
            if not artifact_path or not artifact_path.exists():
                continue

            rows.append(
                DatasetRow(
                    project_slug=project_slug,
                    profile_id=profile_id,
                    role=cp.role,
                    goal=cp.goal,
                    group=group,
                    language=lang,
                    artifact_type=artifact_name,
                    artifact_path=str(artifact_path.resolve()),
                    manifest_path=str(manifest_path.resolve()),
                    context_profile_path=str(context_profile.resolve()),
                    validated_requirements_path=str(validated_requirements.resolve()),
                    experiment_id=experiment_id,
                    run_id=run_id,
                    notebook_id=notebook_id,
                    artifact_id=str(artifact.get("artifact_id", "")),
                    normalized_context_profile_path=str(context_profile.resolve()),
                )
            )

    json_path = out / "phase6_dataset.json"
    csv_path = out / "phase6_dataset.csv"

    json_path.write_text(
        json.dumps([r.to_dict() for r in rows], indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    if rows:
        with csv_path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0].to_dict().keys()))
            writer.writeheader()
            for row in rows:
                writer.writerow(row.to_dict())

    return rows