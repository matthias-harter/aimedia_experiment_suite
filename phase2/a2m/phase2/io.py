from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from a2m.common.config import DEFAULT_OUTPUT_DIRNAME
from a2m_phase1.ingestion import BEGIN_MARKER, END_MARKER

_HEADER_RE = re.compile(r"^ROOT:\s*(.+)$", re.MULTILINE)
_BLOCK_RE = re.compile(
    re.escape(BEGIN_MARKER)
    + r"\nPATH:\s*(?P<path>.+?)\nSIZE_BYTES:\s*(?P<size>\d+)\nENCODING:\s*(?P<encoding>.+?)\nCONTENT:\n(?P<content>.*?)\n"
    + re.escape(END_MARKER),
    re.DOTALL,
)


@dataclass
class CodeBlock:
    path: str
    size_bytes: int
    encoding: str
    content: str

    @property
    def char_count(self) -> int:
        return len(self.content)


@dataclass
class MergedCodebase:
    root: str | None
    merged_file: Path
    blocks: list[CodeBlock]


def find_latest_merged_file(root: Path, output_dir: Path | None = None) -> Path:
    output_root = (output_dir or (root / DEFAULT_OUTPUT_DIRNAME)).resolve()
    if not output_root.exists():
        raise FileNotFoundError(f"Kein Phase-1-Ausgabeverzeichnis gefunden: {output_root}")
    candidates = sorted(
        [p / "merged_codebase.txt" for p in output_root.glob("ingest-*") if (p / "merged_codebase.txt").exists()],
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    if not candidates:
        raise FileNotFoundError("Keine merged_codebase.txt aus Phase 1 gefunden.")
    return candidates[0]


def load_merged_codebase(path: Path) -> MergedCodebase:
    raw = path.read_text(encoding="utf-8")
    root_match = _HEADER_RE.search(raw)
    root = root_match.group(1).strip() if root_match else None
    blocks = [
        CodeBlock(
            path=m.group("path").strip(),
            size_bytes=int(m.group("size")),
            encoding=m.group("encoding").strip(),
            content=m.group("content"),
        )
        for m in _BLOCK_RE.finditer(raw)
    ]
    if not blocks:
        raise ValueError(f"Keine Datei-Blöcke in {path} gefunden.")
    return MergedCodebase(root=root, merged_file=path.resolve(), blocks=blocks)
