from __future__ import annotations

import argparse
import asyncio
from datetime import datetime
from pathlib import Path

from rich.console import Console
from rich.panel import Panel

from a2m_phase5.control_profile import ProfileNormalizationError
from a2m_phase5.io import build_inputs, comma_split, write_json, output_dir
from a2m_phase5.notebooklm_runner import Phase5Error, run_phase5_job


console = Console()
ALLOWED_ARTIFACTS = [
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


def parse_int_csv(value: str) -> list[int]:
    items: list[int] = []
    for raw in (value or "").split(","):
        raw = raw.strip()
        if not raw:
            continue
        number = int(raw)
        if number < 0:
            raise argparse.ArgumentTypeError("Retry-Werte müssen >= 0 sein.")
        items.append(number)
    if not items:
        raise argparse.ArgumentTypeError("Mindestens ein Retry-Wert ist erforderlich.")
    return items


def notebook_title(project_label: str, group: str, language: str, profile_id: str = '') -> str:
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    suffix = f' | profile {profile_id}' if profile_id else ''
    return f"AIMEDIA | {project_label}{suffix} | Group {group} | {language} | {ts}"


async def _run_one(args, group: str, language: str) -> dict:
    inputs = build_inputs(
        project_label=args.project_label,
        group=group,
        language=language,
        root=args.root,
        merged_codebase=args.merged_codebase,
        validated_requirements=args.validated_requirements,
        context_profile=args.context_profile,
        profile_id=args.profile_id,
        project_slug=args.project_slug,
        experiment_id=args.experiment_id,
    )
    out_dir = output_dir(args.output_dir, args.project_label, group, language, args.profile_id)
    return await run_phase5_job(
        inputs=inputs,
        out_dir=out_dir,
        auth_storage=args.auth_storage,
        notebook_title=notebook_title(args.project_label, group, language, args.profile_id),
        audio_format=args.audio_format,
        audio_length=args.audio_length,
        report_format=args.report_format,
        report_append=args.report_append,
        video_format=args.video_format,
        video_style=args.video_style,
        quiz_quantity=args.quiz_quantity,
        quiz_difficulty=args.quiz_difficulty,
        quiz_output_format=args.quiz_output_format,
        flashcards_quantity=args.flashcards_quantity,
        flashcards_difficulty=args.flashcards_difficulty,
        flashcards_output_format=args.flashcards_output_format,
        infographic_orientation=args.infographic_orientation,
        infographic_detail=args.infographic_detail,
        slide_format=args.slide_format,
        slide_length=args.slide_length,
        slide_download_format=args.slide_download_format,
        data_table_instructions=args.data_table_instructions,
        artifacts=args.artifacts,
        source_timeout=args.source_timeout,
        source_poll_interval=args.source_poll_interval,
        artifact_timeout=args.artifact_timeout,
        artifact_poll_interval=args.artifact_poll_interval,
        artifact_retry_waits=args.artifact_retry_waits,
        delete_notebook=args.delete_notebook,
        profile_delivery=args.profile_delivery,
        chat_response_length=args.chat_response_length,
        profile_normalization_model=args.profile_normalization_model,
        profile_normalization_effort=args.profile_normalization_effort,
        profile_normalization_verbosity=args.profile_normalization_verbosity,
        openai_api_key=args.openai_api_key,
    )


async def cmd_run(args) -> int:
    try:
        manifest = await _run_one(args, args.group, args.language)
    except (FileNotFoundError, Phase5Error, ProfileNormalizationError, ValueError) as exc:
        console.print(f"[red]Fehler:[/red] {exc}")
        return 1

    console.print(Panel.fit(
        f"Projekt: {manifest['project_label']}\n"
        f"Gruppe: {manifest['group']}\n"
        f"Sprache: {manifest['language']}\n"
        f"Notebook-ID: {manifest['notebook_id']}",
        title="Phase 5 abgeschlossen",
        border_style="green",
    ))
    for art in manifest["artifacts"]:
        status = str(art.get("status", "unknown")).strip().lower()
        is_completed = status in {"completed", "complete", "3", "artifact_status_completed"}
        color = "green" if is_completed else "red"
        display_status = "completed" if is_completed else art.get("status", "unknown")
        console.print(f"[{color}]{art['name']}[/{color}]: {art['output_path']} ({display_status})")
    if manifest.get("failed_artifacts"):
        console.print(f"[yellow]Nicht erfolgreich generiert:[/yellow] {', '.join(manifest['failed_artifacts'])}")
    console.print(f"Manifest: {(output_dir(args.output_dir, args.project_label, args.group, args.language, args.profile_id) / 'phase5_manifest.json').resolve()}")
    return 0


async def cmd_run_both(args) -> int:
    summaries = []
    for language in args.languages:
        for group in ["A", "B"]:
            console.rule(f"Phase 5 - Gruppe {group} - {language}")
            try:
                manifest = await _run_one(args, group, language)
            except (FileNotFoundError, Phase5Error, ProfileNormalizationError, ValueError) as exc:
                console.print(f"[red]Fehler in Gruppe {group} / {language}:[/red] {exc}")
                return 1
            summaries.append(manifest)
            if manifest.get("failed_artifacts"):
                console.print(f"[yellow]Teilweise fehlgeschlagen:[/yellow] Gruppe {group} / {language}: {', '.join(manifest['failed_artifacts'])}")
            await asyncio.sleep(5)

    summary_path = Path(args.output_dir).resolve() / "phase5_summary.json"
    write_json(summary_path, {"runs": summaries})
    console.print(f"[green]Alle Läufe abgeschlossen.[/green] Zusammenfassung: {summary_path}")
    return 0


def add_shared_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--project-label", required=True, help="Anzeigename des Projekts")
    parser.add_argument("--project-slug", default="", help=argparse.SUPPRESS)
    parser.add_argument("--profile-id", default="", help=argparse.SUPPRESS)
    parser.add_argument("--experiment-id", default="", help=argparse.SUPPRESS)
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="Wurzelverzeichnis für die Auto-Erkennung")
    parser.add_argument("--merged-codebase", type=Path, help="Expliziter Pfad zu merged_codebase.txt")
    parser.add_argument("--validated-requirements", type=Path, help="Expliziter Pfad zu validated_requirements.md")
    parser.add_argument("--context-profile", type=Path, help="Expliziter Pfad zu context_profile.md")
    parser.add_argument("--output-dir", type=Path, default=Path("phase5_output"), help="Basisverzeichnis für Outputs")
    parser.add_argument("--auth-storage", type=Path, help="Optionaler Pfad zu NotebookLM storage_state.json")
    parser.add_argument(
        "--artifacts",
        type=lambda s: comma_split(s, ALLOWED_ARTIFACTS),
        default=["audio", "report"],
        help="Kommagetrennt: audio,report,video,quiz,flashcards,infographic,slide-deck,data-table,mind-map",
    )

    parser.add_argument("--audio-format", choices=["deep-dive", "brief", "critique", "debate"], default="deep-dive")
    parser.add_argument("--audio-length", choices=["short", "default", "long"], default="default")

    parser.add_argument("--report-format", choices=["briefing-doc", "study-guide", "blog-post", "custom"], default="briefing-doc")
    parser.add_argument("--report-append", help="Zusätzliche Report-Anweisung; wird bei kompatiblen notebooklm-Versionen verwendet oder als Fallback-Prompt genutzt")

    parser.add_argument("--video-format", choices=["explainer", "brief"], default="explainer")
    parser.add_argument("--video-style", choices=["auto-select", "classic", "whiteboard", "kawaii", "anime"], default="auto-select")

    parser.add_argument("--quiz-quantity", choices=["fewer", "standard"], default="standard")
    parser.add_argument("--quiz-difficulty", choices=["easy", "medium", "hard"], default="medium")
    parser.add_argument("--quiz-output-format", choices=["json", "markdown", "html"], default="json")

    parser.add_argument("--flashcards-quantity", choices=["fewer", "standard"], default="standard")
    parser.add_argument("--flashcards-difficulty", choices=["easy", "medium", "hard"], default="medium")
    parser.add_argument("--flashcards-output-format", choices=["json", "markdown", "html"], default="json")

    parser.add_argument("--infographic-orientation", choices=["landscape", "portrait", "square"], default="landscape")
    parser.add_argument("--infographic-detail", choices=["concise", "standard", "detailed"], default="standard")

    parser.add_argument("--slide-format", choices=["detailed-deck", "presenter-slides"], default="detailed-deck")
    parser.add_argument("--slide-length", choices=["default", "short"], default="default")
    parser.add_argument("--slide-download-format", choices=["pdf", "pptx"], default="pdf")

    parser.add_argument("--data-table-instructions", help="Optionale Zusatzanweisung für Data Table")
    parser.add_argument("--profile-delivery", choices=["configure", "artifacts", "inline", "both"], default="artifacts", help="Wie context_profile.md genutzt wird: artefaktspezifische Prompts, Notebook-Konfiguration oder beides. Für reproduzierbare Mediensteuerung wird 'artifacts' empfohlen.")
    parser.add_argument("--chat-response-length", choices=["shorter", "default", "longer"], default="default", help="Antwortlänge für die Notebook-Konfiguration bei --profile-delivery configure/both. Hinweis: Diese Konfiguration wird nicht als primärer Steuerkanal für Artefakte vorausgesetzt.")

    parser.add_argument("--source-timeout", type=int, default=900)
    parser.add_argument("--source-poll-interval", type=int, default=5)
    parser.add_argument("--artifact-timeout", type=int, default=1800)
    parser.add_argument("--artifact-poll-interval", type=int, default=10)
    parser.add_argument("--artifact-retry-waits", type=parse_int_csv, default=[60, 180, 300], help="Wartezeiten in Sekunden vor erneuten Generierungsversuchen, z. B. 60,180,300")
    parser.add_argument("--delete-notebook", action="store_true", help="Notebook nach Download löschen")

    parser.add_argument("--openai-api-key", default="", help="Optional OpenAI API key for profile normalization; otherwise OPENAI_API_KEY")
    parser.add_argument("--profile-normalization-model", default="gpt-5.4-2026-03-05", help="OpenAI model used only if Phase 5 must normalize a non-canonical profile")
    parser.add_argument("--profile-normalization-effort", choices=["none", "low", "medium", "high", "xhigh"], default="low")
    parser.add_argument("--profile-normalization-verbosity", choices=["low", "medium", "high"], default="low")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Phase 5: Mediengenerierung via notebooklm-py mit sauberem Split zwischen Gruppe A und B."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_run = sub.add_parser("run", help="Einen einzelnen Lauf für Gruppe A oder B ausführen")
    add_shared_arguments(p_run)
    p_run.add_argument("--group", choices=["A", "B"], required=True)
    p_run.add_argument("--language", choices=["de", "en"], default="en")
    p_run.set_defaults(func=cmd_run)

    p_both = sub.add_parser("run-both", help="A und B nacheinander ausführen")
    add_shared_arguments(p_both)
    p_both.add_argument(
        "--languages",
        type=lambda s: comma_split(s, ["de", "en"]),
        default=["en"],
        help="Kommagetrennt: de,en oder nur de bzw. en",
    )
    p_both.set_defaults(func=cmd_run_both)
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return asyncio.run(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
