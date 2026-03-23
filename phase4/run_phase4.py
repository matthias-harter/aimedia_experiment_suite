from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Ensure sibling packages like 'common' are importable even when this script is
# executed directly via an absolute path (as done by run_experiment.py).
_SUITE_ROOT = Path(__file__).resolve().parents[1]
if str(_SUITE_ROOT) not in sys.path:
    sys.path.insert(0, str(_SUITE_ROOT))

from rich.console import Console
from rich.panel import Panel
from rich.prompt import Prompt, IntPrompt
from rich.table import Table

from a2m_phase4.api import OpenAIResponseError, ResponsesClient
from a2m_phase4.models import AssessmentSession
from a2m_phase4.profile import AssessmentEngine, VALID_EFFORTS, VALID_VERBOSITY, save_context_profile
from a2m_phase4.prompts import GOAL_OPTIONS, ROLE_OPTIONS

console = Console()


def choose_from_list(title: str, options: list[str], allow_custom: bool = True) -> str:
    table = Table(title=title)
    table.add_column("Nr.", style="cyan", width=4)
    table.add_column("Option", style="white")
    for idx, item in enumerate(options, start=1):
        table.add_row(str(idx), item)
    if allow_custom:
        table.add_row("0", "Freie Eingabe")
    console.print(table)
    choice = IntPrompt.ask(f"{title} auswählen", default=1)
    if allow_custom and choice == 0:
        return Prompt.ask(f"{title} frei eingeben").strip()
    if 1 <= choice <= len(options):
        return options[choice - 1]
    raise SystemExit(f"Ungültige Auswahl für {title}: {choice}")


def infer_project_label(args) -> str:
    if args.project_label:
        return args.project_label.strip()
    return Prompt.ask("Projektlabel", default="Unnamed Project").strip()



from common.experiment_layout import ExperimentPaths, slugify

def output_dir_for(project_label: str, override: str | None, experiment_root: str | None = None, experiment_id: str | None = None, project_slug: str | None = None, profile_id: str | None = None) -> Path:
    if override:
        return Path(override).expanduser().resolve()
    if experiment_root and experiment_id and project_slug and profile_id:
        paths = ExperimentPaths(Path(experiment_root).expanduser().resolve(), experiment_id, project_slug, profile_id)
        return paths.phase_profile('phase4')
    slug = slugify(project_label)
    return Path.cwd() / f"phase4_{slug}"


def cmd_assess(args) -> int:
    project_label = infer_project_label(args)
    out_dir = output_dir_for(project_label, args.output_dir, args.experiment_root, args.experiment_id, args.project_slug, args.profile_id)
    out_dir.mkdir(parents=True, exist_ok=True)

    console.print(Panel.fit(
        "Phase 4 erstellt ein requirements-blindes und code-blindes context_profile.md.\n"
        "Neu: Das finale Steuerprofil wird automatisch als kanonisches englisches Profil gespeichert,\n"
        "damit Phase 5 keine gemischten Steuertexte mehr erzeugt.",
        title="Phase 4",
        border_style="green",
    ))

    role = args.role.strip() if args.role else choose_from_list("Role", ROLE_OPTIONS)
    goal = args.goal.strip() if args.goal else choose_from_list("Goal", GOAL_OPTIONS)

    client = ResponsesClient(api_key=args.api_key)
    engine = AssessmentEngine(client)
    session = AssessmentSession(
        project_label=project_label,
        role=role,
        goal=goal,
        question_effort=args.question_effort,
        assess_effort=args.assess_effort,
        verbosity=args.verbosity,
        model=args.model,
    )

    console.print()
    for idx in range(1, 4):
        console.rule(f"Adaptive Frage {idx}/3")
        question = engine.next_question(
            session=session,
            model=args.model,
            verbosity=args.verbosity,
            base_effort=session.question_effort,
        )
        console.print(f"[bold cyan]Frage:[/bold cyan] {question.question}")
        console.print(f"[dim]Fokus: {question.focus}[/dim]")
        answer = Prompt.ask("Antwort").strip()
        question.answer = answer
        session.questions.append(question)
        session.save_json(out_dir / "assessment_session.json")
        console.print()

    console.rule("Finales Assessment")
    session.result = engine.assess(
        session=session,
        model=args.model,
        verbosity=args.verbosity,
        base_effort=session.assess_effort,
    )
    session.control_profile = engine.build_control_profile(
        session=session,
        model=args.model,
        verbosity=args.verbosity,
        base_effort=args.control_effort,
    )
    session.save_json(out_dir / "assessment_session.json")
    save_context_profile(session, out_dir / "context_profile.md")

    summary = Table(title="Assessment-Ergebnis")
    summary.add_column("Feld", style="cyan")
    summary.add_column("Wert", style="white")
    summary.add_row("Knowledge level", session.result.knowledge_level)
    summary.add_row("Bloom stage", session.result.bloom_stage)
    summary.add_row("Complexity ceiling", session.result.estimated_complexity_ceiling)
    summary.add_row("Confidence", str(session.result.confidence))
    summary.add_row("Question effort", session.question_effort)
    summary.add_row("Assess effort", session.assess_effort)
    summary.add_row("Control profile language", session.control_profile.output_language)
    console.print(summary)
    console.print(f"[green]Gespeichert:[/green] {out_dir / 'context_profile.md'}")
    console.print(f"[green]Zusatzdatei:[/green] {out_dir / 'context_profile_control_en.md'}")
    console.print(f"[green]Session:[/green] {out_dir / 'assessment_session.json'}")
    return 0


def cmd_probe(args) -> int:
    session_path = Path(args.session_json).expanduser().resolve()
    session = AssessmentSession.from_json(session_path)
    client = ResponsesClient(api_key=args.api_key)
    engine = AssessmentEngine(client)

    efforts = [item.strip() for item in args.efforts.split(",") if item.strip()]
    for effort in efforts:
        if effort not in VALID_EFFORTS:
            raise SystemExit(f"Ungültiger effort in probe: {effort}")

    table = Table(title="Probe-Ergebnisse")
    table.add_column("Effort")
    table.add_column("Status")
    table.add_column("Knowledge")
    table.add_column("Bloom")
    table.add_column("Confidence")

    for effort in efforts:
        tmp_session = AssessmentSession(
            project_label=session.project_label,
            role=session.role,
            goal=session.goal,
            question_effort=session.question_effort,
            assess_effort=effort,
            verbosity=session.verbosity,
            model=args.model or session.model,
            questions=session.questions,
        )
        try:
            result = engine.assess(
                session=tmp_session,
                model=args.model or session.model,
                verbosity=args.verbosity or session.verbosity,
                base_effort=effort,
            )
            table.add_row(effort, "ok", result.knowledge_level, result.bloom_stage, str(result.confidence))
        except Exception as exc:
            table.add_row(effort, f"error: {exc}", "-", "-", "-")
    console.print(table)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Phase 4: requirements-blindes Knowledge Assessment & Profiling")
    sub = parser.add_subparsers(dest="command", required=True)

    p_assess = sub.add_parser("assess", help="Interaktives Assessment durchführen")
    p_assess.add_argument("--project-label", default="", help="Neutrales Projektlabel, z.B. Flight Data Recorder")
    p_assess.add_argument("--role", default="", help="Rolle direkt setzen")
    p_assess.add_argument("--goal", default="", help="Ziel direkt setzen")
    p_assess.add_argument("--api-key", default="", help="OpenAI API key; sonst OPENAI_API_KEY")
    p_assess.add_argument("--model", default="gpt-5.4-2026-03-05")
    p_assess.add_argument("--question-effort", default="none", choices=VALID_EFFORTS)
    p_assess.add_argument("--assess-effort", default="low", choices=VALID_EFFORTS)
    p_assess.add_argument("--control-effort", default="low", choices=VALID_EFFORTS, help="Effort für die Normalisierung in das kanonische englische Steuerprofil")
    p_assess.add_argument("--verbosity", default="low", choices=VALID_VERBOSITY)
    p_assess.add_argument('-o','--output-dir', default='', help='Ausgabeverzeichnis')
    p_assess.add_argument('--experiment-root', default='')
    p_assess.add_argument('--experiment-id', default='')
    p_assess.add_argument('--project-slug', default='')
    p_assess.add_argument('--profile-id', default='')
    p_assess.set_defaults(func=cmd_assess)

    p_probe = sub.add_parser("probe", help="Beste effort-Stufe für das finale Assessment testen")
    p_probe.add_argument("session_json", help="Pfad zu assessment_session.json")
    p_probe.add_argument("--api-key", default="")
    p_probe.add_argument("--model", default="")
    p_probe.add_argument("--verbosity", default="")
    p_probe.add_argument("--efforts", default="none,low,medium")
    p_probe.set_defaults(func=cmd_probe)
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        return int(args.func(args))
    except OpenAIResponseError as exc:
        console.print(f"[bold red]Fehler:[/bold red] {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
