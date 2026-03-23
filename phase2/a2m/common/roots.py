from __future__ import annotations

from pathlib import Path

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


def find_repo_root(start: Path) -> Path | None:
    current = start.resolve()
    for candidate in [current, *current.parents]:
        if any((candidate / marker).exists() for marker in REPO_MARKERS):
            return candidate
    return None


def resolve_root(explicit_root: str | None) -> Path:
    if explicit_root:
        return Path(explicit_root).expanduser().resolve()
    return find_repo_root(Path.cwd()) or Path.cwd().resolve()


def ensure_existing_dir(path: Path) -> Path:
    if not path.exists():
        raise FileNotFoundError(f"Verzeichnis nicht gefunden: {path}")
    if not path.is_dir():
        raise NotADirectoryError(f"Kein Verzeichnis: {path}")
    return path


def list_recent_roots() -> list[Path]:
    roots: list[Path] = []
    for raw in load_state().recent_roots:
        path = Path(raw)
        if path.exists() and path.is_dir():
            roots.append(path)
    return roots


def pick_recent_root(console: Console) -> Path | None:
    roots = list_recent_roots()
    if not roots:
        console.print("[yellow]Keine gespeicherten Root-Verzeichnisse gefunden.[/yellow]")
        return None

    console.print("[bold]Zuletzt verwendete Root-Verzeichnisse[/bold]")
    for idx, root in enumerate(roots, start=1):
        console.print(f"  [cyan]{idx}[/cyan]  {root}")

    choice = IntPrompt.ask("Nummer wählen", default=1)
    if not 1 <= choice <= len(roots):
        raise ValueError("Ungültige Auswahl.")
    return roots[choice - 1]
