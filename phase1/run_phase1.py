from __future__ import annotations

import argparse
import sys
from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from a2m_phase1.config import remember_root
from a2m_phase1.ingestion import RepositoryIngestor
from a2m_phase1.root_selection import ensure_existing_dir, list_recent_roots, pick_recent_root, resolve_root

console = Console()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="run_phase1.py",
        description="Phase 1: Code Ingestion & Preprocessing fuer die Artifact-to-Media-Pipeline",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    ingest = subparsers.add_parser("ingest", help="Repository einlesen und merged_codebase.txt erzeugen")
    ingest.add_argument("--root", type=str, help="Root-Verzeichnis des Repositories")
    ingest.add_argument("--recent", action="store_true", help="Gespeichertes Root-Verzeichnis interaktiv auswaehlen")
    ingest.add_argument("--output-dir", type=str, help="Ausgabeverzeichnis; Standard ist <root>/_artifact_to_media")
    ingest.add_argument("--max-file-chars", type=int, default=120_000, help="Maximale Zeichen pro Datei")
    ingest.add_argument("--max-total-chars", type=int, default=2_500_000, help="Maximale Gesamtzeichen im Merged-Output")

    roots = subparsers.add_parser("roots", help="Zuletzt verwendete Root-Verzeichnisse anzeigen")
    roots.add_argument("--prune", action="store_true", help="Nur existierende Eintraege anzeigen")

    return parser


def cmd_roots(prune: bool) -> int:
    roots = list_recent_roots()
    if not roots:
        console.print("[yellow]Noch keine Root-Verzeichnisse gespeichert.[/yellow]")
        return 0

    table = Table(title="Zuletzt verwendete Root-Verzeichnisse")
    table.add_column("#", style="cyan", no_wrap=True)
    table.add_column("Pfad", style="white")

    for idx, root in enumerate(roots, start=1):
        if prune and not root.exists():
            continue
        table.add_row(str(idx), str(root))

    console.print(table)
    return 0


def cmd_ingest(args: argparse.Namespace) -> int:
    try:
        if args.recent:
            selected = pick_recent_root(console)
            if selected is None:
                return 1
            root = selected
        else:
            root = resolve_root(args.root)

        root = ensure_existing_dir(root)
        output_dir = Path(args.output_dir).expanduser().resolve() if args.output_dir else None

        console.print(
            Panel.fit(
                f"[bold]Phase 1 - Code Ingestion & Preprocessing[/bold]\n\n"
                f"Root: [cyan]{root}[/cyan]\n"
                f"Ausgabe: [cyan]{output_dir or (root / '_artifact_to_media')}[/cyan]",
                border_style="blue",
            )
        )

        ingestor = RepositoryIngestor(
            root=root,
            output_dir=output_dir,
            max_file_chars=args.max_file_chars,
            max_total_chars=args.max_total_chars,
        )

        with console.status("Repository wird analysiert und zusammengefuehrt ...", spinner="dots"):
            report = ingestor.build()

        remember_root(root)

        result = Table(title="Ergebnis")
        result.add_column("Kennzahl", style="cyan")
        result.add_column("Wert", style="white")
        result.add_row("Gescannte Dateien", str(report.scanned_files))
        result.add_row("Eingeschlossene Dateien", str(report.included_files))
        result.add_row("Uebersprungene Dateien", str(report.skipped_files))
        result.add_row("Gekuerzte Dateien", str(report.truncated_files))
        result.add_row("Gesamtzeichen", str(report.total_chars))
        result.add_row("Merged-Datei", report.merged_output)
        result.add_row("Manifest", report.manifest_output)
        result.add_row("Summary", report.summary_output)
        console.print(result)
        console.print("[green]Phase 1 erfolgreich abgeschlossen.[/green]")
        return 0
    except KeyboardInterrupt:
        console.print("\n[yellow]Abbruch durch Benutzer.[/yellow]")
        return 130
    except Exception as exc:
        console.print(f"[bold red]Fehler:[/bold red] {exc}")
        return 1


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    if args.command == "roots":
        return cmd_roots(args.prune)
    if args.command == "ingest":
        return cmd_ingest(args)

    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
