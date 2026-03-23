from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import json
import re
from typing import Iterable

from .models import Group, Language, Phase5Inputs


@dataclass
class AutoDetectResult:
    merged_codebase: Path | None
    validated_requirements: Path | None
    context_profile: Path | None


def slugify(text: str) -> str:
    value = re.sub(r"[^a-zA-Z0-9]+", "_", text.strip())
    return value.strip("_").lower() or "project"


def newest_match(root: Path, filename: str) -> Path | None:
    matches = [p for p in root.rglob(filename) if p.is_file()]
    if not matches:
        return None
    return max(matches, key=lambda p: p.stat().st_mtime)


def autodetect_inputs(root: Path) -> AutoDetectResult:
    root = root.expanduser().resolve()
    return AutoDetectResult(
        merged_codebase=newest_match(root, "merged_codebase.txt"),
        validated_requirements=newest_match(root, "validated_requirements.md"),
        context_profile=newest_match(root, "context_profile.md") or newest_match(root, "context_profile_control_en.md"),
    )


def build_inputs(
    project_label: str,
    group: Group,
    language: Language,
    root: Path,
    merged_codebase: Path | None,
    validated_requirements: Path | None,
    context_profile: Path | None,
    profile_id: str = '',
    project_slug: str = '',
    experiment_id: str = '',
) -> Phase5Inputs:
    auto = autodetect_inputs(root)

    primary: Path | None
    if group == "A":
        primary = merged_codebase or auto.merged_codebase
        wanted = "merged_codebase.txt"
    else:
        primary = validated_requirements or auto.validated_requirements
        wanted = "validated_requirements.md"

    profile = context_profile or auto.context_profile

    missing: list[str] = []
    if primary is None:
        missing.append(wanted)
    if profile is None:
        missing.append("context_profile.md")
    if missing:
        raise FileNotFoundError(
            f"Folgende Eingabedateien konnten nicht gefunden werden: {', '.join(missing)}"
        )

    return Phase5Inputs(
        project_label=project_label,
        group=group,
        language=language,
        primary_source=primary.resolve(),
        context_profile=profile.resolve(),
        profile_id=profile_id,
        project_slug=project_slug or slugify(project_label),
        experiment_id=experiment_id,
    )


def output_dir(base_dir: Path, project_label: str, group: Group, language: Language, profile_id: str = '') -> Path:
    base = base_dir.expanduser().resolve()

    # If base_dir already points at the project root created by the experiment suite,
    # do not append the project slug again.
    looks_like_project_root = (base / "shared").exists() or (base / "profiles").exists()
    root = base if looks_like_project_root else (base / slugify(project_label)).resolve()

    if profile_id:
        return (root / 'profiles' / profile_id / 'phase5' / f'group_{group.lower()}' / language).resolve()
    return (root / f'group_{group.lower()}' / language).resolve()


def ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def comma_split(values: str | None, allowed: Iterable[str]) -> list[str]:
    allowed_set = {v.strip() for v in allowed}
    if not values:
        return []
    result: list[str] = []
    for raw in values.split(","):
        item = raw.strip()
        if not item:
            continue
        if item not in allowed_set:
            raise ValueError(f"Ungültiger Wert: {item}. Erlaubt: {', '.join(sorted(allowed_set))}")
        result.append(item)
    return result
