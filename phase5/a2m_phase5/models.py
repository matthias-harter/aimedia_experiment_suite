from __future__ import annotations

from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any, Literal

Group = Literal["A", "B"]
Language = Literal["de", "en"]
ArtifactName = Literal[
    "audio",
    "report",
    "video",
    "quiz",
    "flashcards",
    "infographic",
    "slide-deck",
    "data-table",
    "mind-map",
]


@dataclass
class Phase5Inputs:
    project_label: str
    group: Group
    language: Language
    primary_source: Path
    context_profile: Path
    profile_id: str = ''
    project_slug: str = ''
    experiment_id: str = ''

    def to_dict(self) -> dict:
        data = asdict(self)
        data["primary_source"] = str(self.primary_source)
        data["context_profile"] = str(self.context_profile)
        return data


@dataclass
class UploadedSource:
    source_id: str
    title: str | None
    path: Path

    def to_dict(self) -> dict:
        return {
            "source_id": self.source_id,
            "title": self.title,
            "path": str(self.path),
        }


@dataclass
class ArtifactResult:
    name: ArtifactName | str
    task_id: str
    output_path: Path
    status: str
    url: str | None = None
    artifact_id: str | None = None
    meta: dict[str, Any] | None = None

    def to_dict(self) -> dict:
        data = {
            "name": self.name,
            "task_id": self.task_id,
            "output_path": str(self.output_path),
            "status": self.status,
            "url": self.url,
            "artifact_id": self.artifact_id,
        }
        if self.meta:
            data["meta"] = self.meta
        return data
