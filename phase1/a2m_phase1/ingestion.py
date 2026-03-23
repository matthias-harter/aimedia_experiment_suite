from __future__ import annotations

import json
import shutil
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import List

from .config import DEFAULT_OUTPUT_DIRNAME
from .filters import is_probably_text_file, read_text_with_fallback, should_skip_dir, should_skip_file

BEGIN_MARKER = "========== FILE BEGIN =========="
END_MARKER = "========== FILE END =========="


@dataclass
class FileRecord:
    relative_path: str
    size_bytes: int
    encoding: str
    included_chars: int
    truncated: bool = False
    skipped_reason: str | None = None


@dataclass
class IngestionReport:
    root: str
    created_at: str
    merged_output: str
    summary_output: str
    manifest_output: str
    scanned_files: int = 0
    included_files: int = 0
    skipped_files: int = 0
    truncated_files: int = 0
    total_chars: int = 0
    records: List[FileRecord] = field(default_factory=list)


class RepositoryIngestor:
    def __init__(
        self,
        root: Path,
        output_dir: Path | None = None,
        max_file_chars: int = 120_000,
        max_total_chars: int = 2_500_000,
    ) -> None:
        self.root = root.resolve()
        self.output_dir = (output_dir or (self.root / DEFAULT_OUTPUT_DIRNAME)).resolve()
        self.max_file_chars = max(1000, max_file_chars)
        self.max_total_chars = max(10000, max_total_chars)

    def build(self) -> IngestionReport:
        repo_name = self.root.name
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        batch_dir = self.output_dir / f"ingest-{repo_name}-{stamp}"
        batch_dir.mkdir(parents=True, exist_ok=True)

        merged_path = batch_dir / "merged_codebase.txt"
        summary_path = batch_dir / "ingestion_summary.md"
        manifest_path = batch_dir / "ingestion_manifest.json"

        report = IngestionReport(
            root=str(self.root),
            created_at=datetime.now().isoformat(timespec="seconds"),
            merged_output=str(merged_path),
            summary_output=str(summary_path),
            manifest_output=str(manifest_path),
        )

        total_chars_written = 0
        lines: list[str] = [
            f"# MERGED CODEBASE\n",
            f"ROOT: {self.root}\n",
            f"CREATED_AT: {report.created_at}\n",
            f"NOTE: Delimiter blocks preserve file boundaries for downstream RAG and reverse-engineering steps.\n\n",
        ]

        for path in self._iter_candidate_files():
            report.scanned_files += 1
            relative_path = path.relative_to(self.root).as_posix()

            if should_skip_file(path):
                report.skipped_files += 1
                report.records.append(
                    FileRecord(relative_path=relative_path, size_bytes=path.stat().st_size, encoding="-", included_chars=0, skipped_reason="ignored-pattern")
                )
                continue

            if not is_probably_text_file(path):
                report.skipped_files += 1
                report.records.append(
                    FileRecord(relative_path=relative_path, size_bytes=path.stat().st_size, encoding="-", included_chars=0, skipped_reason="binary-or-nontext")
                )
                continue

            try:
                text, encoding = read_text_with_fallback(path)
            except Exception as exc:
                report.skipped_files += 1
                report.records.append(
                    FileRecord(relative_path=relative_path, size_bytes=path.stat().st_size, encoding="-", included_chars=0, skipped_reason=f"read-error:{type(exc).__name__}")
                )
                continue

            truncated = False
            original_chars = len(text)
            if original_chars > self.max_file_chars:
                text = text[: self.max_file_chars]
                truncated = True

            remaining = self.max_total_chars - total_chars_written
            if remaining <= 0:
                report.skipped_files += 1
                report.records.append(
                    FileRecord(relative_path=relative_path, size_bytes=path.stat().st_size, encoding=encoding, included_chars=0, skipped_reason="total-limit-reached")
                )
                continue

            if len(text) > remaining:
                text = text[:remaining]
                truncated = True

            block = self._format_block(relative_path=relative_path, size_bytes=path.stat().st_size, encoding=encoding, text=text)
            lines.append(block)
            included_chars = len(text)
            total_chars_written += included_chars
            report.total_chars += included_chars
            report.included_files += 1
            if truncated:
                report.truncated_files += 1
            report.records.append(
                FileRecord(
                    relative_path=relative_path,
                    size_bytes=path.stat().st_size,
                    encoding=encoding,
                    included_chars=included_chars,
                    truncated=truncated,
                )
            )

        merged_path.write_text("".join(lines), encoding="utf-8")
        summary_path.write_text(self._build_summary(report), encoding="utf-8")
        manifest_path.write_text(json.dumps(asdict(report), indent=2, ensure_ascii=False), encoding="utf-8")

        # Stable top-level copies make the orchestrator and later phases independent
        # from timestamped batch folders while preserving the original batch layout.
        stable_targets = {
            self.output_dir / "merged_codebase.txt": merged_path,
            self.output_dir / "ingestion_summary.md": summary_path,
            self.output_dir / "ingestion_manifest.json": manifest_path,
        }
        for target, source in stable_targets.items():
            if target.resolve() == source.resolve():
                continue
            shutil.copy2(source, target)
        return report

    def _iter_candidate_files(self):
        import os

        for dirpath, dirnames, filenames in os.walk(self.root):
            current_dir = Path(dirpath)
            if current_dir == self.output_dir or self.output_dir in current_dir.parents:
                dirnames[:] = []
                continue

            dirnames[:] = [
                name for name in dirnames
                if not should_skip_dir(Path(name)) and not (current_dir / name).is_symlink()
            ]

            for filename in sorted(filenames):
                path = current_dir / filename
                if path.is_symlink():
                    continue
                yield path

    @staticmethod
    def _format_block(relative_path: str, size_bytes: int, encoding: str, text: str) -> str:
        return (
            f"{BEGIN_MARKER}\n"
            f"PATH: {relative_path}\n"
            f"SIZE_BYTES: {size_bytes}\n"
            f"ENCODING: {encoding}\n"
            f"CONTENT:\n"
            f"{text}\n"
            f"{END_MARKER}\n\n"
        )

    @staticmethod
    def _build_summary(report: IngestionReport) -> str:
        top_items = sorted(
            (record for record in report.records if not record.skipped_reason),
            key=lambda item: item.included_chars,
            reverse=True,
        )[:20]

        skipped_items = [record for record in report.records if record.skipped_reason][:20]

        lines = [
            "# Phase-1 Ingestion Summary\n\n",
            f"- Root: `{report.root}`\n",
            f"- Erstellt: `{report.created_at}`\n",
            f"- Gescannte Dateien: **{report.scanned_files}**\n",
            f"- Eingeschlossene Dateien: **{report.included_files}**\n",
            f"- Übersprungene Dateien: **{report.skipped_files}**\n",
            f"- Gekürzte Dateien: **{report.truncated_files}**\n",
            f"- Enthaltene Zeichen gesamt: **{report.total_chars}**\n",
            f"- Merged-Datei: `{report.merged_output}`\n",
            f"- Manifest: `{report.manifest_output}`\n\n",
            "## Größte eingebundene Dateien\n\n",
        ]

        if top_items:
            for item in top_items:
                suffix = " (gekürzt)" if item.truncated else ""
                lines.append(f"- `{item.relative_path}` - {item.included_chars} Zeichen{suffix}\n")
        else:
            lines.append("- Keine Textdateien eingebunden.\n")

        lines.append("\n## Übersprungene Dateien (Auszug)\n\n")
        if skipped_items:
            for item in skipped_items:
                lines.append(f"- `{item.relative_path}` - {item.skipped_reason}\n")
        else:
            lines.append("- Keine Übersprünge.\n")

        return "".join(lines)
