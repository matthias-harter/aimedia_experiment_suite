from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import List

APP_NAME = "artifact_to_media"
DEFAULT_OUTPUT_DIRNAME = "_artifact_to_media"


@dataclass
class AppState:
    recent_roots: List[str] = field(default_factory=list)


def get_app_dir() -> Path:
    base = os.getenv("APPDATA") or str(Path.home() / ".config")
    app_dir = Path(base) / APP_NAME
    app_dir.mkdir(parents=True, exist_ok=True)
    return app_dir


def get_state_file() -> Path:
    return get_app_dir() / "state.json"


def load_state() -> AppState:
    path = get_state_file()
    if not path.exists():
        return AppState()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        roots = raw.get("recent_roots") or []
        roots = [str(Path(p)) for p in roots if isinstance(p, str)]
        return AppState(recent_roots=roots[:20])
    except Exception:
        return AppState()


def save_state(state: AppState) -> None:
    path = get_state_file()
    payload = {"recent_roots": state.recent_roots[:20]}
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def remember_root(root: Path) -> None:
    state = load_state()
    root_str = str(root.resolve())
    roots = [p for p in state.recent_roots if Path(p) != root.resolve()]
    roots.insert(0, root_str)
    state.recent_roots = roots[:20]
    save_state(state)
