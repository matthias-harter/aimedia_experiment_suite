from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from common.experiment_layout import (
    ExperimentPaths,
    ensure_project_layout,
    profile_id_from,
    read_json,
    read_profile_meta,
    slugify,
    write_json,
    write_profile_meta,
)

ROOT = Path(__file__).resolve().parent
ALLOWED_PHASE5_ARTIFACTS = [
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
AUTH_KEYWORDS = [
    "authentication",
    "unauthorized",
    "forbidden",
    "invalid credentials",
    "login required",
    "permission denied",
    "401",
    "403",
    "token expired",
    "expired session",
]


# ---------------------------------------------------------------------------
# generic helpers
# ---------------------------------------------------------------------------


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _print_header(title: str) -> None:
    print("\n" + "=" * 78)
    print(title)
    print("=" * 78)


def _prompt(text: str, default: str = "") -> str:
    suffix = f" [{default}]" if default else ""
    value = input(f"{text}{suffix}: ").strip()
    return value or default


def _prompt_yes_no(text: str, *, default: bool = True) -> bool:
    hint = "Y/n" if default else "y/N"
    value = input(f"{text} [{hint}]: ").strip().lower()
    if not value:
        return default
    return value in {"y", "yes", "j", "ja"}


def _comma_split(values: str) -> list[str]:
    return [item.strip() for item in values.split(",") if item.strip()]


def _normalize_artifact_name(name: str) -> str:
    value = (name or "").strip().lower()
    return "audio" if value == "audio_overview" else value


def _read_json_if_exists(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return read_json(path)
    except Exception:
        return {}


def _phase_title(index: int) -> str:
    titles = {
        1: "Phase 1 - Code Ingestion & Preprocessing",
        2: "Phase 2 - Reverse Engineering",
        3: "Phase 3 - Human Validation",
        4: "Phase 4 - Role/Goal Profiling",
        5: "Phase 5 - Mediengenerierung",
        6: "Phase 6 - Evaluation",
    }
    return titles[index]


# ---------------------------------------------------------------------------
# project/profile metadata and state
# ---------------------------------------------------------------------------


def ensure_project_meta(paths: ExperimentPaths, project_label: str, project_root: str) -> dict[str, Any]:
    ensure_project_layout(paths)
    meta = {
        "project_label": project_label,
        "project_slug": paths.project_slug,
        "experiment_id": paths.experiment_id,
        "project_root": str(Path(project_root).expanduser().resolve()),
        "updated_at": _now_iso(),
    }
    write_json(paths.project_meta_path, meta)
    return meta


def load_project_state(paths: ExperimentPaths) -> dict[str, Any]:
    state = _read_json_if_exists(paths.orchestrator_state_path)
    if state:
        return state

    project_meta = _read_json_if_exists(paths.project_meta_path)
    profiles = discover_profiles(paths)
    return {
        "experiment_root": str(paths.experiment_root),
        "experiment_id": paths.experiment_id,
        "project_slug": paths.project_slug,
        "project_label": project_meta.get("project_label", ""),
        "project_root": project_meta.get("project_root", ""),
        "profiles": profiles,
        "selected_artifacts": [],
        "last_completed_phase": 0,
        "updated_at": _now_iso(),
    }


def save_project_state(paths: ExperimentPaths, state: dict[str, Any]) -> None:
    state = dict(state)
    state["experiment_root"] = str(paths.experiment_root)
    state["experiment_id"] = paths.experiment_id
    state["project_slug"] = paths.project_slug
    state["updated_at"] = _now_iso()
    write_json(paths.orchestrator_state_path, state)


def update_project_state(paths: ExperimentPaths, **updates: Any) -> dict[str, Any]:
    state = load_project_state(paths)
    state.update(updates)
    save_project_state(paths, state)
    return state


def ensure_profile(paths: ExperimentPaths, project_label: str, role: str, goal: str) -> dict[str, Any]:
    if not paths.profile_id:
        raise ValueError("profile_id fehlt")
    meta = {
        "project_label": project_label,
        "project_slug": paths.project_slug,
        "experiment_id": paths.experiment_id,
        "profile_id": paths.profile_id,
        "role": role,
        "goal": goal,
        "updated_at": _now_iso(),
    }
    for phase_name in ("phase4", "phase5", "phase6"):
        paths.phase_profile(phase_name).mkdir(parents=True, exist_ok=True)
    write_profile_meta(paths.profile_dir / "profile_meta.json", meta)
    return meta


def discover_profiles(paths: ExperimentPaths) -> list[dict[str, str]]:
    result: list[dict[str, str]] = []
    if not paths.profiles_dir.exists():
        return result
    for meta_path in sorted(paths.profiles_dir.glob("*/profile_meta.json")):
        try:
            meta = read_profile_meta(meta_path)
        except Exception:
            continue
        profile_id = str(meta.get("profile_id") or meta_path.parent.name).strip()
        role = str(meta.get("role") or "").strip()
        goal = str(meta.get("goal") or "").strip()
        if profile_id and role and goal:
            result.append({"profile_id": profile_id, "role": role, "goal": goal})
    # de-duplicate while preserving order
    seen: set[str] = set()
    deduped: list[dict[str, str]] = []
    for item in result:
        if item["profile_id"] in seen:
            continue
        seen.add(item["profile_id"])
        deduped.append(item)
    return deduped


# ---------------------------------------------------------------------------
# completion detection
# ---------------------------------------------------------------------------


def phase1_complete(paths: ExperimentPaths) -> bool:
    return (paths.phase_shared("phase1") / "merged_codebase.txt").exists()


def phase2_complete(paths: ExperimentPaths) -> bool:
    return (paths.phase_shared("phase2") / "requirements_rtm_raw.md").exists()


def phase3_complete(paths: ExperimentPaths) -> bool:
    return (paths.phase_shared("phase3") / "validated_requirements.md").exists()


def phase4_complete(paths: ExperimentPaths, profiles: list[dict[str, str]]) -> bool:
    if not profiles:
        return False
    for profile in profiles:
        p = ExperimentPaths(paths.experiment_root, paths.experiment_id, paths.project_slug, profile["profile_id"])
        if not (p.phase_profile("phase4") / "context_profile.md").exists():
            return False
    return True


def _manifest_contains_artifacts(manifest_path: Path, wanted: list[str]) -> bool:
    if not manifest_path.exists():
        return False
    try:
        manifest = read_json(manifest_path)
    except Exception:
        return False

    artifacts = manifest.get("artifacts") or []
    seen: set[str] = set()
    for item in artifacts:
        if not isinstance(item, dict):
            continue
        name = _normalize_artifact_name(str(item.get("name") or item.get("artifact_type") or ""))
        status = str(item.get("status") or "").strip().lower()
        output_path = item.get("output_path")
        if name and output_path and status in {"completed", "complete", "3", "artifact_status_completed"}:
            output_file = Path(str(output_path))
            if not output_file.is_absolute():
                output_file = (manifest_path.parent / output_file).resolve()
            if output_file.exists():
                seen.add(name)
    return set(wanted).issubset(seen)


def phase5_complete(paths: ExperimentPaths, profiles: list[dict[str, str]], artifacts: list[str]) -> bool:
    if not profiles or not artifacts:
        return False
    for profile in profiles:
        p = ExperimentPaths(paths.experiment_root, paths.experiment_id, paths.project_slug, profile["profile_id"])
        for group in ("A", "B"):
            manifest_path = p.phase5_group(group, "en") / "phase5_manifest.json"
            if not _manifest_contains_artifacts(manifest_path, artifacts):
                return False
    return True


def phase6_complete(paths: ExperimentPaths, profiles: list[dict[str, str]]) -> bool:
    if not profiles:
        return False
    for profile in profiles:
        p = ExperimentPaths(paths.experiment_root, paths.experiment_id, paths.project_slug, profile["profile_id"])
        if not (p.phase_profile("phase6") / "phase6_result.json").exists():
            return False
    return True


def auto_start_phase(paths: ExperimentPaths, state: dict[str, Any]) -> int | None:
    profiles = state.get("profiles") or discover_profiles(paths)
    artifacts = [str(x).strip().lower() for x in (state.get("selected_artifacts") or []) if str(x).strip()]

    if not phase1_complete(paths):
        return 1
    if not phase2_complete(paths):
        return 2
    if not phase3_complete(paths):
        return 3
    if not phase4_complete(paths, profiles):
        return 4
    if not artifacts or not phase5_complete(paths, profiles, artifacts):
        return 5
    if not phase6_complete(paths, profiles):
        return 6
    return None


# ---------------------------------------------------------------------------
# phase invocation helpers
# ---------------------------------------------------------------------------


def _run_plain(cmd: list[str], *, env: dict[str, str] | None = None) -> int:
    print(">>", " ".join(str(x) for x in cmd))
    completed = subprocess.run(cmd, check=False, env=env)
    return int(completed.returncode)


def _capture_and_stream(cmd: list[str], *, env: dict[str, str] | None = None) -> tuple[int, str]:
    print(">>", " ".join(str(x) for x in cmd))
    process = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        stdin=None,
        text=True,
        bufsize=1,
        env=env,
    )
    collected: list[str] = []
    assert process.stdout is not None
    for line in process.stdout:
        print(line, end="")
        collected.append(line)
    returncode = int(process.wait())
    return returncode, "".join(collected)


def _looks_like_notebooklm_auth_failure(output: str) -> bool:
    text = (output or "").lower()
    if not any(keyword in text for keyword in AUTH_KEYWORDS):
        return False
    notebooklm_hints = ["notebooklm", "google", "storage_state", "from_storage", "auth_storage"]
    return any(hint in text for hint in notebooklm_hints)


def _try_notebooklm_login() -> bool:
    _print_header("NotebookLM-Authentifizierung wird erneuert")
    exe = shutil.which("notebooklm")
    if not exe:
        print("Der Befehl 'notebooklm' wurde nicht gefunden. Bitte notebooklm-py bzw. die CLI installieren.")
        return False
    rc = subprocess.run([exe, "login"], check=False).returncode
    return rc == 0


# ---------------------------------------------------------------------------
# legacy subcommands (kept for backward compatibility)
# ---------------------------------------------------------------------------


def cmd_init_project(args) -> int:
    project_slug = args.project_slug or slugify(args.project_label)
    paths = ExperimentPaths(Path(args.experiment_root).resolve(), args.experiment_id, project_slug)
    ensure_project_layout(paths)
    ensure_project_meta(paths, args.project_label, getattr(args, "project_root", str(Path.cwd())))
    print(paths.project_dir)
    return 0


def cmd_create_profile(args) -> int:
    project_slug = args.project_slug or slugify(args.project_label)
    profile_id = args.profile_id or profile_id_from(args.role, args.goal)
    paths = ExperimentPaths(Path(args.experiment_root).resolve(), args.experiment_id, project_slug, profile_id)
    ensure_project_layout(ExperimentPaths(paths.experiment_root, paths.experiment_id, paths.project_slug))
    ensure_profile(paths, args.project_label, args.role, args.goal)
    print(paths.profile_dir)
    return 0


def _profile_meta(args):
    project_slug = args.project_slug or slugify(args.project_label)
    profile_id = args.profile_id or profile_id_from(args.role or "", args.goal or "")
    paths = ExperimentPaths(Path(args.experiment_root).resolve(), args.experiment_id, project_slug, profile_id)
    meta_path = paths.profile_dir / "profile_meta.json"
    meta = read_profile_meta(meta_path) if meta_path.exists() else {
        "role": args.role,
        "goal": args.goal,
        "profile_id": profile_id,
    }
    return paths, meta


def cmd_phase3_export(args) -> int:
    project_slug = args.project_slug or slugify(args.project_label)
    paths = ExperimentPaths(Path(args.experiment_root).resolve(), args.experiment_id, project_slug)
    out = paths.phase_shared("phase3") / "requirements_review.xlsx"
    return _run_plain([sys.executable, str(ROOT / "phase3" / "run_phase3.py"), "export", str(args.input_md), "-o", str(out)])


def cmd_phase3_import(args) -> int:
    project_slug = args.project_slug or slugify(args.project_label)
    paths = ExperimentPaths(Path(args.experiment_root).resolve(), args.experiment_id, project_slug)
    out = paths.phase_shared("phase3")
    return _run_plain([sys.executable, str(ROOT / "phase3" / "run_phase3.py"), "import", str(args.input_xlsx), "-o", str(out)])


def cmd_phase3_paper(args) -> int:
    project_slug = args.project_slug or slugify(args.project_label)
    paths = ExperimentPaths(Path(args.experiment_root).resolve(), args.experiment_id, project_slug)
    out = paths.phase_shared("phase3") / "paper_tables"
    csv = args.validation_log_csv or (paths.phase_shared("phase3") / "validation_log.csv")
    return _run_plain([sys.executable, str(ROOT / "phase3" / "run_phase3.py"), "paper", str(csv), "-o", str(out)])


def cmd_phase4(args) -> int:
    paths, meta = _profile_meta(args)
    cmd = [
        sys.executable,
        str(ROOT / "phase4" / "run_phase4.py"),
        "assess",
        "--project-label",
        args.project_label,
        "--role",
        meta["role"],
        "--goal",
        meta["goal"],
        "--experiment-root",
        str(args.experiment_root),
        "--experiment-id",
        args.experiment_id,
        "--project-slug",
        paths.project_slug,
        "--profile-id",
        meta["profile_id"],
        "-o",
        str(paths.phase_profile("phase4")),
    ]
    if args.api_key:
        cmd += ["--api-key", args.api_key]
    return _run_plain(cmd)


def cmd_phase5(args) -> int:
    paths, meta = _profile_meta(args)
    p4 = paths.phase_profile("phase4") / "context_profile.md"
    merged = paths.phase_shared("phase1") / "merged_codebase.txt"
    validated = paths.phase_shared("phase3") / "validated_requirements.md"
    base = [
        sys.executable,
        str(ROOT / "phase5" / "run_phase5.py"),
        args.subcommand,
        "--project-label",
        args.project_label,
        "--project-slug",
        paths.project_slug,
        "--profile-id",
        meta["profile_id"],
        "--experiment-id",
        args.experiment_id,
        "--root",
        str(paths.project_dir),
        "--merged-codebase",
        str(merged),
        "--validated-requirements",
        str(validated),
        "--context-profile",
        str(p4),
        "--output-dir",
        str(paths.project_dir),
        "--artifacts",
        args.artifacts,
        "--profile-delivery",
        args.profile_delivery,
    ]
    if args.subcommand == "run":
        base += ["--group", args.group, "--language", "en"]
    else:
        base += ["--languages", "en"]
    return _run_plain(base)


def cmd_phase6(args) -> int:
    paths, meta = _profile_meta(args)
    phase5_root = paths.phase_profile("phase5")
    out = paths.phase_profile("phase6")
    return _run_plain([
        sys.executable,
        str(ROOT / "phase6" / "run_phase6.py"),
        "all",
        "--phase5-root",
        str(phase5_root),
        "--output-dir",
        str(out),
        "--artifact-types",
        args.artifact_types,
    ])


# ---------------------------------------------------------------------------
# interactive orchestrator
# ---------------------------------------------------------------------------


def _choose_phase5_artifacts(defaults: list[str] | None = None) -> list[str]:
    defaults = [item for item in (defaults or []) if item in ALLOWED_PHASE5_ARTIFACTS]
    _print_header("Phase 5 - Medienauswahl")
    print("Bitte gewünschte Medien auswählen (mehrere Nummern mit Komma trennen):")
    for idx, name in enumerate(ALLOWED_PHASE5_ARTIFACTS, start=1):
        marker = "*" if name in defaults else " "
        print(f"  {idx:2d}. [{marker}] {name}")
    default_numbers = ",".join(str(ALLOWED_PHASE5_ARTIFACTS.index(item) + 1) for item in defaults)
    raw = _prompt("Auswahl", default_numbers or "1,2")
    selected: list[str] = []
    for item in _comma_split(raw):
        if item.isdigit():
            index = int(item)
            if 1 <= index <= len(ALLOWED_PHASE5_ARTIFACTS):
                selected.append(ALLOWED_PHASE5_ARTIFACTS[index - 1])
                continue
        lowered = item.lower()
        if lowered in ALLOWED_PHASE5_ARTIFACTS:
            selected.append(lowered)
    deduped: list[str] = []
    for item in selected:
        if item not in deduped:
            deduped.append(item)
    if not deduped:
        raise SystemExit("Es wurde kein gültiger Artefakttyp ausgewählt.")
    return deduped


def _prompt_for_profiles(project_label: str, paths: ExperimentPaths, state: dict[str, Any]) -> list[dict[str, str]]:
    _print_header("Phase 4 - Role/Goal-Profile")
    existing = state.get("profiles") or discover_profiles(paths)
    profiles: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in existing:
        pid = str(item.get("profile_id") or "").strip()
        role = str(item.get("role") or "").strip()
        goal = str(item.get("goal") or "").strip()
        if pid and role and goal and pid not in seen:
            profiles.append({"profile_id": pid, "role": role, "goal": goal})
            seen.add(pid)

    if profiles:
        print("Bereits bekannte Profile:")
        for idx, item in enumerate(profiles, start=1):
            print(f"  {idx}. {item['role']} -> {item['goal']} ({item['profile_id']})")

    while True:
        add_more = not profiles or _prompt_yes_no("Weiteres Role-Goal-Profil anlegen?", default=not profiles)
        if not add_more:
            break
        role = _prompt("Role", "Marketing Manager").strip()
        goal = _prompt("Goal", "Understand ROI").strip()
        pid = profile_id_from(role, goal)
        if pid in seen:
            print(f"Profil bereits vorhanden: {role} -> {goal} ({pid})")
            continue
        profile_paths = ExperimentPaths(paths.experiment_root, paths.experiment_id, paths.project_slug, pid)
        ensure_profile(profile_paths, project_label, role, goal)
        profiles.append({"profile_id": pid, "role": role, "goal": goal})
        seen.add(pid)

    if not profiles:
        raise SystemExit("Mindestens ein Role-Goal-Profil ist erforderlich.")
    return profiles


def _prepare_context(paths: ExperimentPaths, state: dict[str, Any], args: argparse.Namespace) -> tuple[ExperimentPaths, dict[str, Any]]:
    project_label_default = args.project_label or state.get("project_label") or ""
    project_root_default = args.project_root or state.get("project_root") or ""
    experiment_root = Path(args.experiment_root or state.get("experiment_root") or ".").expanduser().resolve()
    experiment_id = (args.experiment_id or state.get("experiment_id") or "").strip()
    project_label = (project_label_default or "").strip()
    project_root = (project_root_default or "").strip()

    if not project_label:
        project_label = _prompt("Projekt-Label", "Flight Data Recorder")
    if not experiment_id:
        experiment_id = _prompt("Experiment-ID", "aimedia2026")
    if not args.experiment_root and not state.get("experiment_root"):
        experiment_root = Path(_prompt("Experiment-Root", str(experiment_root))).expanduser().resolve()
    if not project_root:
        project_root = _prompt("Root des zu analysierenden Projekts", str(Path.cwd()))

    project_slug = args.project_slug or state.get("project_slug") or slugify(project_label)
    paths = ExperimentPaths(experiment_root, experiment_id, project_slug)
    ensure_project_layout(paths)
    ensure_project_meta(paths, project_label, project_root)

    state = load_project_state(paths)
    state["project_label"] = project_label
    state["project_root"] = str(Path(project_root).expanduser().resolve())
    save_project_state(paths, state)
    return paths, state


def _determine_start_phase(paths: ExperimentPaths, state: dict[str, Any], requested: str) -> int:
    if requested and requested != "auto":
        return int(requested)

    detected = auto_start_phase(paths, state)
    if detected is not None:
        print(f"Automatisch ermittelte Startphase: {detected} ({_phase_title(detected)})")
        return detected

    print("Alle Phasen scheinen bereits abgeschlossen zu sein.")
    if _prompt_yes_no("Trotzdem manuell mit einer Phase neu starten?", default=False):
        return int(_prompt("Startphase", "6"))
    return 7


def _run_phase1(paths: ExperimentPaths, state: dict[str, Any], *, env: dict[str, str]) -> None:
    _print_header(_phase_title(1))
    project_root = str(Path(state["project_root"]).expanduser().resolve())
    cmd = [
        sys.executable,
        str(ROOT / "phase1" / "run_phase1.py"),
        "ingest",
        "--root",
        project_root,
        "--output-dir",
        str(paths.phase_shared("phase1")),
    ]
    rc = _run_plain(cmd, env=env)
    if rc != 0 or not phase1_complete(paths):
        raise RuntimeError("Phase 1 ist fehlgeschlagen.")
    update_project_state(paths, last_completed_phase=1)


def _run_phase2(paths: ExperimentPaths, *, env: dict[str, str]) -> None:
    _print_header(_phase_title(2))
    project_root = str(read_json(paths.project_meta_path).get("project_root") or "")
    merged = paths.phase_shared("phase1") / "merged_codebase.txt"
    cmd = [
        sys.executable,
        str(ROOT / "phase2" / "run_a2m.py"),
        "reverse-engineer",
        "--root",
        project_root,
        "--output-dir",
        str(paths.phase_shared("phase2")),
        "--merged-file",
        str(merged),
    ]
    rc = _run_plain(cmd, env=env)
    if rc != 0 or not phase2_complete(paths):
        raise RuntimeError("Phase 2 ist fehlgeschlagen.")
    update_project_state(paths, last_completed_phase=2)


def _run_phase3(paths: ExperimentPaths, *, env: dict[str, str]) -> None:
    _print_header(_phase_title(3))
    raw_md = paths.phase_shared("phase2") / "requirements_rtm_raw.md"
    xlsx = paths.phase_shared("phase3") / "requirements_review.xlsx"
    out_dir = paths.phase_shared("phase3")

    reuse_existing = xlsx.exists()
    if reuse_existing:
        reuse_existing = _prompt_yes_no(
            f"Vorhandene Review-Datei wiederverwenden? {xlsx}",
            default=True,
        )
    if not reuse_existing:
        rc = _run_plain([
            sys.executable,
            str(ROOT / "phase3" / "run_phase3.py"),
            "export",
            str(raw_md),
            "-o",
            str(xlsx),
        ], env=env)
        if rc != 0:
            raise RuntimeError("Phase 3 Export ist fehlgeschlagen.")

    print("\nDie Excel-Datei muss nun manuell geprüft und bearbeitet werden:")
    print(f"  {xlsx}")
    input("Wenn die Bearbeitung abgeschlossen und gespeichert ist, Enter drücken ...")

    rc = _run_plain([
        sys.executable,
        str(ROOT / "phase3" / "run_phase3.py"),
        "import",
        str(xlsx),
        "-o",
        str(out_dir),
    ], env=env)
    if rc != 0 or not phase3_complete(paths):
        raise RuntimeError("Phase 3 Import ist fehlgeschlagen.")
    update_project_state(paths, last_completed_phase=3)


def _run_phase4(paths: ExperimentPaths, state: dict[str, Any], *, env: dict[str, str]) -> dict[str, Any]:
    profiles = _prompt_for_profiles(state["project_label"], paths, state)
    update_project_state(paths, profiles=profiles)

    for profile in profiles:
        profile_paths = ExperimentPaths(paths.experiment_root, paths.experiment_id, paths.project_slug, profile["profile_id"])
        output_file = profile_paths.phase_profile("phase4") / "context_profile.md"
        if output_file.exists():
            print(f"Phase 4 bereits vorhanden für {profile['role']} -> {profile['goal']}; übersprungen.")
            continue
        _print_header(f"{_phase_title(4)} | {profile['role']} -> {profile['goal']}")
        cmd = [
            sys.executable,
            str(ROOT / "phase4" / "run_phase4.py"),
            "assess",
            "--project-label",
            state["project_label"],
            "--role",
            profile["role"],
            "--goal",
            profile["goal"],
            "--experiment-root",
            str(paths.experiment_root),
            "--experiment-id",
            paths.experiment_id,
            "--project-slug",
            paths.project_slug,
            "--profile-id",
            profile["profile_id"],
            "-o",
            str(profile_paths.phase_profile("phase4")),
        ]
        rc = _run_plain(cmd, env=env)
        if rc != 0 or not output_file.exists():
            raise RuntimeError(f"Phase 4 ist fehlgeschlagen für Profil {profile['profile_id']}.")

    update_project_state(paths, last_completed_phase=4, profiles=profiles)
    return load_project_state(paths)


def _run_phase5(paths: ExperimentPaths, state: dict[str, Any], *, env: dict[str, str]) -> dict[str, Any]:
    artifacts = state.get("selected_artifacts") or []
    if artifacts:
        if _prompt_yes_no(f"Bisherige Medienauswahl wiederverwenden ({', '.join(artifacts)})?", default=True):
            selected = [str(x).strip().lower() for x in artifacts if str(x).strip()]
        else:
            selected = _choose_phase5_artifacts(artifacts)
    else:
        selected = _choose_phase5_artifacts([])

    update_project_state(paths, selected_artifacts=selected)
    state = load_project_state(paths)
    profiles = state.get("profiles") or discover_profiles(paths)
    if not profiles:
        raise RuntimeError("Für Phase 5 wurden keine Profile gefunden.")

    for profile in profiles:
        profile_paths = ExperimentPaths(paths.experiment_root, paths.experiment_id, paths.project_slug, profile["profile_id"])
        if phase5_complete(paths, [profile], selected):
            print(f"Phase 5 bereits vollständig für Profil {profile['profile_id']}; übersprungen.")
            continue

        _print_header(f"{_phase_title(5)} | {profile['role']} -> {profile['goal']}")
        cmd = [
            sys.executable,
            str(ROOT / "phase5" / "run_phase5.py"),
            "run-both",
            "--project-label",
            state["project_label"],
            "--project-slug",
            paths.project_slug,
            "--profile-id",
            profile["profile_id"],
            "--experiment-id",
            paths.experiment_id,
            "--root",
            str(paths.project_dir),
            "--merged-codebase",
            str(paths.phase_shared("phase1") / "merged_codebase.txt"),
            "--validated-requirements",
            str(paths.phase_shared("phase3") / "validated_requirements.md"),
            "--context-profile",
            str(profile_paths.phase_profile("phase4") / "context_profile.md"),
            "--output-dir",
            str(paths.project_dir),
            "--artifacts",
            ",".join(selected),
            "--profile-delivery",
            "artifacts",
            "--languages",
            "en",
        ]
        rc, output = _capture_and_stream(cmd, env=env)
        if rc != 0 and _looks_like_notebooklm_auth_failure(output):
            print("\nAuthentifizierungsfehler erkannt. 'notebooklm login' wird ausgeführt ...")
            if _try_notebooklm_login():
                rc, output = _capture_and_stream(cmd, env=env)
        if rc != 0 or not phase5_complete(paths, [profile], selected):
            raise RuntimeError(f"Phase 5 ist fehlgeschlagen für Profil {profile['profile_id']}.")

    update_project_state(paths, last_completed_phase=5, selected_artifacts=selected)
    return load_project_state(paths)


def _run_phase6(paths: ExperimentPaths, state: dict[str, Any], *, env: dict[str, str]) -> None:
    _print_header(_phase_title(6))
    selected = [str(x).strip().lower() for x in (state.get("selected_artifacts") or []) if str(x).strip()]
    evaluation_artifacts = [item for item in selected if item in {"audio", "report"}]
    if not evaluation_artifacts:
        print("Für Phase 6 werden aktuell nur 'audio' und 'report' unterstützt. Phase 6 wird übersprungen.")
        update_project_state(paths, last_completed_phase=6)
        return

    profiles = state.get("profiles") or discover_profiles(paths)
    for profile in profiles:
        profile_paths = ExperimentPaths(paths.experiment_root, paths.experiment_id, paths.project_slug, profile["profile_id"])
        result_file = profile_paths.phase_profile("phase6") / "phase6_result.json"
        if result_file.exists():
            print(f"Phase 6 bereits vorhanden für Profil {profile['profile_id']}; übersprungen.")
            continue
        _print_header(f"{_phase_title(6)} | {profile['role']} -> {profile['goal']}")
        cmd = [
            sys.executable,
            str(ROOT / "phase6" / "run_phase6.py"),
            "all",
            "--phase5-root",
            str(profile_paths.phase_profile("phase5")),
            "--output-dir",
            str(profile_paths.phase_profile("phase6")),
            "--artifact-types",
            ",".join(evaluation_artifacts),
        ]
        rc = _run_plain(cmd, env=env)
        if rc != 0 or not result_file.exists():
            raise RuntimeError(f"Phase 6 ist fehlgeschlagen für Profil {profile['profile_id']}.")
    update_project_state(paths, last_completed_phase=6)


def orchestrate(args: argparse.Namespace) -> int:
    if not os.getenv("OPENAI_API_KEY", "").strip():
        print("OPENAI_API_KEY ist nicht gesetzt. Bitte Umgebungsvariable setzen; Abbruch.")
        return 2

    env = os.environ.copy()
    bootstrap_slug = args.project_slug or (slugify(args.project_label) if args.project_label else "") or "project"
    bootstrap_root = Path(args.experiment_root or ".").expanduser().resolve()
    bootstrap_experiment_id = args.experiment_id or "pending"
    bootstrap_paths = ExperimentPaths(bootstrap_root, bootstrap_experiment_id, bootstrap_slug)
    bootstrap_state = load_project_state(bootstrap_paths) if bootstrap_paths.project_dir.exists() else {}

    paths, state = _prepare_context(bootstrap_paths, bootstrap_state, args)
    start_phase = _determine_start_phase(paths, state, args.start_phase)
    if start_phase > 6:
        print("Keine weitere Phase auszuführen.")
        return 0

    try:
        for phase in range(start_phase, 7):
            if phase == 1:
                _run_phase1(paths, state, env=env)
            elif phase == 2:
                _run_phase2(paths, env=env)
            elif phase == 3:
                _run_phase3(paths, env=env)
            elif phase == 4:
                state = _run_phase4(paths, load_project_state(paths), env=env)
            elif phase == 5:
                state = _run_phase5(paths, load_project_state(paths), env=env)
            elif phase == 6:
                _run_phase6(paths, load_project_state(paths), env=env)
        print("\nAlle angeforderten Phasen wurden abgeschlossen.")
        print(f"Projektverzeichnis: {paths.project_dir}")
        return 0
    except KeyboardInterrupt:
        print("\nAbbruch durch Benutzer.")
        return 130
    except Exception as exc:
        print(f"\nFehler: {exc}")
        print(f"Der aktuelle Fortschritt wurde in {paths.orchestrator_state_path} gespeichert.")
        return 1


# ---------------------------------------------------------------------------
# parser / main
# ---------------------------------------------------------------------------


def build_legacy_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="AIMEDIA experiment orchestrator")
    sub = p.add_subparsers(dest="cmd", required=True)

    def add_common(sp):
        sp.add_argument("--experiment-root", required=True)
        sp.add_argument("--experiment-id", required=True)
        sp.add_argument("--project-label", required=True)
        sp.add_argument("--project-slug", default="")

    s = sub.add_parser("init-project")
    add_common(s)
    s.add_argument("--project-root", default="")
    s.set_defaults(func=cmd_init_project)

    s = sub.add_parser("create-profile")
    add_common(s)
    s.add_argument("--role", required=True)
    s.add_argument("--goal", required=True)
    s.add_argument("--profile-id", default="")
    s.set_defaults(func=cmd_create_profile)

    s = sub.add_parser("phase3-export")
    add_common(s)
    s.add_argument("input_md")
    s.set_defaults(func=cmd_phase3_export)

    s = sub.add_parser("phase3-import")
    add_common(s)
    s.add_argument("input_xlsx")
    s.set_defaults(func=cmd_phase3_import)

    s = sub.add_parser("phase3-paper")
    add_common(s)
    s.add_argument("--validation-log-csv", default="")
    s.set_defaults(func=cmd_phase3_paper)

    s = sub.add_parser("phase4")
    add_common(s)
    s.add_argument("--role", default="")
    s.add_argument("--goal", default="")
    s.add_argument("--profile-id", default="")
    s.add_argument("--api-key", default="")
    s.set_defaults(func=cmd_phase4)

    s = sub.add_parser("phase5-run")
    add_common(s)
    s.add_argument("--role", default="")
    s.add_argument("--goal", default="")
    s.add_argument("--profile-id", default="")
    s.add_argument("--artifacts", default="report")
    s.add_argument("--profile-delivery", default="artifacts")
    s.add_argument("--group", choices=["A", "B"], required=True)
    s.set_defaults(func=cmd_phase5, subcommand="run")

    s = sub.add_parser("phase5-run-both")
    add_common(s)
    s.add_argument("--role", default="")
    s.add_argument("--goal", default="")
    s.add_argument("--profile-id", default="")
    s.add_argument("--artifacts", default="report")
    s.add_argument("--profile-delivery", default="artifacts")
    s.set_defaults(func=cmd_phase5, subcommand="run-both")

    s = sub.add_parser("phase6")
    add_common(s)
    s.add_argument("--role", default="")
    s.add_argument("--goal", default="")
    s.add_argument("--profile-id", default="")
    s.add_argument("--artifact-types", default="report")
    s.set_defaults(func=cmd_phase6)
    return p


def build_orchestrator_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="AIMEDIA 2026: interaktiver Orchestrator für Phase 1 bis 6"
    )
    p.add_argument("--experiment-root", default="")
    p.add_argument("--experiment-id", default="")
    p.add_argument("--project-label", default="")
    p.add_argument("--project-root", default="")
    p.add_argument("--project-slug", default="")
    p.add_argument("--start-phase", choices=["auto", "1", "2", "3", "4", "5", "6"], default="auto")
    return p


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    legacy_commands = {
        "init-project",
        "create-profile",
        "phase3-export",
        "phase3-import",
        "phase3-paper",
        "phase4",
        "phase5-run",
        "phase5-run-both",
        "phase6",
    }
    if argv and argv[0] in legacy_commands:
        parser = build_legacy_parser()
        args = parser.parse_args(argv)
        return int(args.func(args))

    parser = build_orchestrator_parser()
    args = parser.parse_args(argv)
    return int(orchestrate(args))


if __name__ == "__main__":
    raise SystemExit(main())
