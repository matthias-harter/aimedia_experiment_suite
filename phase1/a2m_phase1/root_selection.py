from __future__ import annotations

from pathlib import Path
from typing import Iterable, Optional

from rich.console import Console
from rich.prompt import IntPrompt

from .config import load_state

REPO_MARKERS = (
    ".git",
    "pyproject.toml",
    "setup.py",
    "package.json",
    "Cargo.toml",
    "go.mod",
    ".sln",
)


def find_repo_root(start: Path) -> Optional[Path]:
    current = start.resolve()
    for candidate in [current, *current.parents]:
        if any((candidate / marker).exists() for marker in REPO_MARKERS):
            return candidate
    return None


def resolve_root(explicit_root: str | None) -> Path:
    if explicit_root:
        return Path(explicit_root).expanduser().resolve()
    detected = find_repo_root(Path.cwd())
    return detected or Path.cwd().resolve()


def list_recent_roots() -> list[Path]:
    state = load_state()
    roots: list[Path] = []
    for entry in state.recent_roots:
        path = Path(entry)
        if path.exists() and path.is_dir():
            roots.append(path)
    return roots


def pick_recent_root(console: Console) -> Optional[Path]:
    roots = list_recent_roots()
    if not roots:
        console.print("[yellow]Keine gespeicherten Root-Verzeichnisse gefunden.[/yellow]")
        return None

    console.print("[bold]Zuletzt verwendete Root-Verzeichnisse[/bold]")
    for idx, root in enumerate(roots, start=1):
        console.print(f"  [cyan]{idx}[/cyan]  {root}")

    choice = IntPrompt.ask("Nummer wählen", default=1)
    if choice < 1 or choice > len(roots):
        raise ValueError("Ungültige Auswahl.")
    return roots[choice - 1]


def ensure_existing_dir(path: Path) -> Path:
    if not path.exists():
        raise FileNotFoundError(f"Verzeichnis nicht gefunden: {path}")
    if not path.is_dir():
        raise NotADirectoryError(f"Kein Verzeichnis: {path}")
    return path


def iter_parent_chain(path: Path) -> Iterable[Path]:
    current = path.resolve()
    yield current
    yield from current.parents
