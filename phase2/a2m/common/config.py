from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

APP_NAME = "artifact_to_media"
DEFAULT_OUTPUT_DIRNAME = "_artifact_to_media"


@dataclass
class AppState:
    recent_roots: list[str] = field(default_factory=list)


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
        roots = [str(Path(p)) for p in raw.get("recent_roots", []) if isinstance(p, str)]
        return AppState(recent_roots=roots[:20])
    except Exception:
        return AppState()


def save_state(state: AppState) -> None:
    get_state_file().write_text(
        json.dumps({"recent_roots": state.recent_roots[:20]}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def remember_root(root: Path) -> None:
    state = load_state()
    resolved = str(root.resolve())
    roots = [p for p in state.recent_roots if Path(p).resolve() != root.resolve()]
    roots.insert(0, resolved)
    state.recent_roots = roots[:20]
    save_state(state)
