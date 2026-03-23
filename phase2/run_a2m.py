from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Ensure sibling phase packages are importable when the script is executed directly.
_SCRIPT_DIR = Path(__file__).resolve().parent
_SUITE_ROOT = _SCRIPT_DIR.parent
_PHASE1_DIR = _SUITE_ROOT / 'phase1'
for _path in (str(_SUITE_ROOT), str(_PHASE1_DIR)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from rich.panel import Panel
from rich.table import Table

from a2m.common.config import remember_root
from a2m.common.console import console
from a2m.common.roots import ensure_existing_dir, list_recent_roots, pick_recent_root, resolve_root
from a2m_phase1.ingestion import RepositoryIngestor
from a2m.phase2.chunking import build_chunks
from a2m.phase2.io import find_latest_merged_file, load_merged_codebase
from a2m.phase2.pipeline import ReverseEngineeringPipeline, build_client


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="run_a2m.py",
        description="Artifact-to-Media-Pipeline: Phase 1 und Phase 2",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    ingest = subparsers.add_parser("ingest", help="Phase 1: Repository einlesen und merged_codebase.txt erzeugen")
    ingest.add_argument("--root", type=str, help="Root-Verzeichnis des Repositories")
    ingest.add_argument("--recent", action="store_true", help="Gespeichertes Root-Verzeichnis interaktiv auswählen")
    ingest.add_argument("--output-dir", type=str, help="Ausgabeverzeichnis; Standard ist <root>/_artifact_to_media")
    ingest.add_argument("--max-file-chars", type=int, default=120_000, help="Maximale Zeichen pro Datei")
    ingest.add_argument("--max-total-chars", type=int, default=2_500_000, help="Maximale Gesamtzeichen im Merged-Output")

    reverse = subparsers.add_parser("reverse-engineer", help="Phase 2: Reverse Engineering über die OpenAI API")
    reverse.add_argument("--root", type=str, help="Root-Verzeichnis des Repositories")
    reverse.add_argument("--recent", action="store_true", help="Gespeichertes Root-Verzeichnis interaktiv auswählen")
    reverse.add_argument("--merged-file", type=str, help="Direkter Pfad zu merged_codebase.txt; sonst neueste Phase-1-Datei")
    reverse.add_argument("--output-dir", type=str, help="Ausgabeverzeichnis; Standard ist <root>/_artifact_to_media")
    reverse.add_argument("--model", default="gpt-5.4-2026-03-05", help="OpenAI-Modell/Snapshot")
    reverse.add_argument("--effort", choices=["none", "low", "medium", "high", "xhigh"], default="xhigh")
    reverse.add_argument("--verbosity", choices=["low", "medium", "high"], default="high")
    reverse.add_argument("--max-chunk-chars", type=int, default=250_000, help="Maximale Zeichen pro Analyse-Chunk")
    reverse.add_argument("--map-max-output-tokens", type=int, default=25_000)
    reverse.add_argument("--reduce-max-output-tokens", type=int, default=35_000)
    reverse.add_argument("--force", action="store_true", help="Vorhandene Chunk-Ausgaben überschreiben")
    reverse.add_argument("--dry-run", action="store_true", help="Nur prüfen und Chunking anzeigen, kein API-Aufruf")

    roots = subparsers.add_parser("roots", help="Zuletzt verwendete Root-Verzeichnisse anzeigen")
    roots.add_argument("--prune", action="store_true", help="Nur existierende Einträge anzeigen")
    return parser


def resolve_root_from_args(args: argparse.Namespace) -> Path:
    if getattr(args, "recent", False):
        selected = pick_recent_root(console)
        if selected is None:
            raise SystemExit(1)
        return ensure_existing_dir(selected)
    return ensure_existing_dir(resolve_root(getattr(args, "root", None)))


def cmd_roots(prune: bool) -> int:
    roots = list_recent_roots()
    if not roots:
        console.print("[yellow]Noch keine Root-Verzeichnisse gespeichert.[/yellow]")
        return 0
    table = Table(title="Zuletzt verwendete Root-Verzeichnisse")
    table.add_column("#", style="cyan", no_wrap=True)
    table.add_column("Pfad", style="white")
    shown = 0
    for idx, root in enumerate(roots, start=1):
        if prune and not root.exists():
            continue
        shown += 1
        table.add_row(str(idx), str(root))
    if shown == 0:
        console.print("[yellow]Keine existierenden Einträge gefunden.[/yellow]")
        return 0
    console.print(table)
    return 0


def cmd_ingest(args: argparse.Namespace) -> int:
    root = resolve_root_from_args(args)
    output_dir = Path(args.output_dir).expanduser().resolve() if args.output_dir else None
    console.print(
        Panel.fit(
            f"[bold]Phase 1 - Code Ingestion & Preprocessing[/bold]\n\n"
            f"Root: [cyan]{root}[/cyan]\n"
            f"Ausgabe: [cyan]{output_dir or (root / '_artifact_to_media')}[/cyan]",
            border_style="blue",
        )
    )
    ingestor = RepositoryIngestor(root=root, output_dir=output_dir, max_file_chars=args.max_file_chars, max_total_chars=args.max_total_chars)
    with console.status("Repository wird analysiert und zusammengeführt ...", spinner="dots"):
        report = ingestor.build()
    remember_root(root)

    table = Table(title="Ergebnis")
    table.add_column("Kennzahl", style="cyan")
    table.add_column("Wert", style="white")
    table.add_row("Gescannte Dateien", str(report.scanned_files))
    table.add_row("Eingeschlossene Dateien", str(report.included_files))
    table.add_row("Übersprungene Dateien", str(report.skipped_files))
    table.add_row("Gekürzte Dateien", str(report.truncated_files))
    table.add_row("Gesamtzeichen", str(report.total_chars))
    table.add_row("Merged-Datei", report.merged_output)
    table.add_row("Manifest", report.manifest_output)
    table.add_row("Summary", report.summary_output)
    console.print(table)
    console.print("[green]Phase 1 erfolgreich abgeschlossen.[/green]")
    return 0


def cmd_reverse_engineer(args: argparse.Namespace) -> int:
    root = resolve_root_from_args(args)
    output_dir = Path(args.output_dir).expanduser().resolve() if args.output_dir else None
    merged_file = Path(args.merged_file).expanduser().resolve() if args.merged_file else find_latest_merged_file(root, output_dir)
    remember_root(root)

    codebase = load_merged_codebase(merged_file)
    chunks = build_chunks(codebase, args.max_chunk_chars)
    preview = Table(title="Phase 2 - Analysevorschau")
    preview.add_column("Kennzahl", style="cyan")
    preview.add_column("Wert", style="white")
    preview.add_row("Root", str(root))
    preview.add_row("Merged-Datei", str(codebase.merged_file))
    preview.add_row("Blöcke", str(len(codebase.blocks)))
    preview.add_row("Chunks", str(len(chunks)))
    preview.add_row("Modell", args.model)
    preview.add_row("Reasoning effort", args.effort)
    preview.add_row("Verbosity", args.verbosity)
    preview.add_row("Max chars / Chunk", str(args.max_chunk_chars))
    console.print(preview)

    chunk_table = Table(title="Chunking")
    chunk_table.add_column("Chunk", style="cyan")
    chunk_table.add_column("Dateien")
    chunk_table.add_column("Zeichen")
    chunk_table.add_column("Beispielpfade")
    for chunk in chunks[:12]:
        sample = ", ".join(chunk.paths[:3]) + (" ..." if len(chunk.paths) > 3 else "")
        chunk_table.add_row(str(chunk.index), str(chunk.file_count), str(chunk.char_count), sample)
    console.print(chunk_table)
    if args.dry_run:
        console.print("[yellow]Dry-run: kein API-Aufruf ausgeführt.[/yellow]")
        return 0

    client = build_client(model=args.model, effort=args.effort, verbosity=args.verbosity)
    pipeline = ReverseEngineeringPipeline(
        root=root,
        client=client,
        output_dir=output_dir,
        merged_file=merged_file,
        max_chunk_chars=args.max_chunk_chars,
        map_max_output_tokens=args.map_max_output_tokens,
        reduce_max_output_tokens=args.reduce_max_output_tokens,
        force=args.force,
    )

    with console.status("Phase 2 läuft: Reverse Engineering via OpenAI API ...", spinner="dots"):
        report = pipeline.run()

    result = Table(title="Phase 2 - Ergebnis")
    result.add_column("Kennzahl", style="cyan")
    result.add_column("Wert", style="white")
    result.add_row("Batch-Verzeichnis", report.batch_dir)
    result.add_row("Draft-RTM", report.draft_rtm_file)
    result.add_row("Manifest", report.manifest_file)
    result.add_row("Chunk-Anzahl", str(report.chunk_count))
    console.print(result)
    console.print("[green]Phase 2 erfolgreich abgeschlossen.[/green]")
    return 0


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        if args.command == "roots":
            return cmd_roots(args.prune)
        if args.command == "ingest":
            return cmd_ingest(args)
        if args.command == "reverse-engineer":
            return cmd_reverse_engineer(args)
        parser.print_help()
        return 1
    except KeyboardInterrupt:
        console.print("\n[yellow]Abbruch durch Benutzer.[/yellow]")
        return 130
    except SystemExit as exc:
        return int(exc.code)
    except Exception as exc:
        console.print(f"[bold red]Fehler:[/bold red] {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
