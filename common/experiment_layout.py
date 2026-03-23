from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import hashlib
import json
import re
from typing import Any


def slugify(text: str) -> str:
    value = re.sub(r"[^a-zA-Z0-9]+", "_", text.strip())
    return value.strip('_').lower() or 'item'


def profile_id_from(role: str, goal: str) -> str:
    raw = f"{role.strip()}__{goal.strip()}".encode('utf-8')
    return hashlib.sha1(raw).hexdigest()[:12]


@dataclass
class ExperimentPaths:
    experiment_root: Path
    experiment_id: str
    project_slug: str
    profile_id: str | None = None

    @property
    def experiment_dir(self) -> Path:
        return self.experiment_root / 'experiments' / self.experiment_id

    @property
    def project_dir(self) -> Path:
        return self.experiment_dir / self.project_slug

    @property
    def shared_dir(self) -> Path:
        return self.project_dir / 'shared'

    @property
    def profiles_dir(self) -> Path:
        return self.project_dir / 'profiles'

    @property
    def profile_dir(self) -> Path:
        if not self.profile_id:
            raise ValueError('profile_id erforderlich')
        return self.profiles_dir / self.profile_id

    @property
    def project_meta_path(self) -> Path:
        return self.project_dir / 'project_meta.json'

    @property
    def orchestrator_state_path(self) -> Path:
        return self.project_dir / 'orchestrator_state.json'

    def phase_shared(self, phase: str) -> Path:
        return self.shared_dir / phase

    def phase_profile(self, phase: str) -> Path:
        return self.profile_dir / phase

    def phase5_group(self, group: str, language: str = 'en') -> Path:
        return self.phase_profile('phase5') / f'group_{group.lower()}' / language


def ensure_project_layout(paths: ExperimentPaths) -> None:
    paths.phase_shared('phase1').mkdir(parents=True, exist_ok=True)
    paths.phase_shared('phase2').mkdir(parents=True, exist_ok=True)
    paths.phase_shared('phase3').mkdir(parents=True, exist_ok=True)
    paths.profiles_dir.mkdir(parents=True, exist_ok=True)


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding='utf-8')


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding='utf-8'))


def write_profile_meta(path: Path, payload: dict) -> None:
    write_json(path, payload)


def read_profile_meta(path: Path) -> dict:
    return read_json(path)
