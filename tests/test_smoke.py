from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import sys

SUITE_ROOT = Path(__file__).resolve().parents[1]
if str(SUITE_ROOT) not in sys.path:
    sys.path.insert(0, str(SUITE_ROOT))

from common.experiment_layout import ExperimentPaths, ensure_project_layout, write_json
import run_experiment


class SmokeTests(unittest.TestCase):
    def test_phase1_ingestion_writes_stable_outputs(self) -> None:
        sys.path.insert(0, str(SUITE_ROOT / "phase1"))
        from a2m_phase1.ingestion import RepositoryIngestor

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            out = Path(tmp) / "out"
            (root / "src").mkdir(parents=True)
            (root / "src" / "main.py").write_text("print('hello')\n", encoding="utf-8")
            report = RepositoryIngestor(root=root, output_dir=out).build()
            self.assertTrue((out / "merged_codebase.txt").exists())
            self.assertTrue((out / "ingestion_manifest.json").exists())
            self.assertTrue((out / "ingestion_summary.md").exists())
            self.assertTrue(Path(report.merged_output).exists())

    def test_auto_start_phase_detection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            paths = ExperimentPaths(base, "exp1", "demo")
            ensure_project_layout(paths)
            write_json(paths.project_meta_path, {
                "project_label": "Demo",
                "project_slug": "demo",
                "experiment_id": "exp1",
                "project_root": str(base / "repo"),
            })
            state = run_experiment.load_project_state(paths)
            self.assertEqual(run_experiment.auto_start_phase(paths, state), 1)

            (paths.phase_shared("phase1") / "merged_codebase.txt").write_text("x", encoding="utf-8")
            self.assertEqual(run_experiment.auto_start_phase(paths, state), 2)

            (paths.phase_shared("phase2") / "requirements_rtm_raw.md").write_text("x", encoding="utf-8")
            self.assertEqual(run_experiment.auto_start_phase(paths, state), 3)

    def test_manifest_contains_requested_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest_path = root / "phase5_manifest.json"
            report = root / "report.md"
            audio = root / "audio.mp3"
            report.write_text("ok", encoding="utf-8")
            audio.write_text("ok", encoding="utf-8")
            write_json(manifest_path, {
                "artifacts": [
                    {"name": "report", "status": "completed", "output_path": str(report)},
                    {"name": "audio", "status": "completed", "output_path": str(audio)},
                ]
            })
            self.assertTrue(run_experiment._manifest_contains_artifacts(manifest_path, ["report", "audio"]))
            self.assertFalse(run_experiment._manifest_contains_artifacts(manifest_path, ["video"]))


    def test_orchestrator_runs_phases_in_order_with_mocks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"OPENAI_API_KEY": "dummy"}, clear=True):
            base = Path(tmp)
            args = run_experiment.build_orchestrator_parser().parse_args([
                "--experiment-root", str(base),
                "--experiment-id", "exp1",
                "--project-label", "Demo Project",
                "--project-root", str(base / "repo"),
                "--start-phase", "1",
            ])
            calls: list[int] = []

            def mark_phase(phase: int):
                def _inner(paths, *phase_args, **phase_kwargs):
                    calls.append(phase)
                    if phase == 1:
                        (paths.phase_shared("phase1") / "merged_codebase.txt").parent.mkdir(parents=True, exist_ok=True)
                        (paths.phase_shared("phase1") / "merged_codebase.txt").write_text("x", encoding="utf-8")
                    elif phase == 2:
                        (paths.phase_shared("phase2") / "requirements_rtm_raw.md").parent.mkdir(parents=True, exist_ok=True)
                        (paths.phase_shared("phase2") / "requirements_rtm_raw.md").write_text("x", encoding="utf-8")
                    elif phase == 3:
                        (paths.phase_shared("phase3") / "validated_requirements.md").parent.mkdir(parents=True, exist_ok=True)
                        (paths.phase_shared("phase3") / "validated_requirements.md").write_text("x", encoding="utf-8")
                    elif phase == 4:
                        profile = {"profile_id": "p1", "role": "Marketing Manager", "goal": "Understand ROI"}
                        ppaths = run_experiment.ExperimentPaths(paths.experiment_root, paths.experiment_id, paths.project_slug, "p1")
                        (ppaths.phase_profile("phase4") / "context_profile.md").parent.mkdir(parents=True, exist_ok=True)
                        (ppaths.phase_profile("phase4") / "context_profile.md").write_text("x", encoding="utf-8")
                        run_experiment.update_project_state(paths, profiles=[profile])
                        return run_experiment.load_project_state(paths)
                    elif phase == 5:
                        ppaths = run_experiment.ExperimentPaths(paths.experiment_root, paths.experiment_id, paths.project_slug, "p1")
                        for group in ("A", "B"):
                            out_dir = ppaths.phase5_group(group, "en")
                            out_dir.mkdir(parents=True, exist_ok=True)
                            artifact = out_dir / f"{group.lower()}_report.md"
                            artifact.write_text("ok", encoding="utf-8")
                            run_experiment.write_json(out_dir / "phase5_manifest.json", {
                                "artifacts": [{"name": "report", "status": "completed", "output_path": str(artifact)}]
                            })
                        run_experiment.update_project_state(paths, selected_artifacts=["report"])
                        return run_experiment.load_project_state(paths)
                    elif phase == 6:
                        ppaths = run_experiment.ExperimentPaths(paths.experiment_root, paths.experiment_id, paths.project_slug, "p1")
                        (ppaths.phase_profile("phase6") / "phase6_result.json").parent.mkdir(parents=True, exist_ok=True)
                        (ppaths.phase_profile("phase6") / "phase6_result.json").write_text("{}", encoding="utf-8")
                return _inner

            with mock.patch.object(run_experiment, "_run_phase1", side_effect=mark_phase(1)),                  mock.patch.object(run_experiment, "_run_phase2", side_effect=mark_phase(2)),                  mock.patch.object(run_experiment, "_run_phase3", side_effect=mark_phase(3)),                  mock.patch.object(run_experiment, "_run_phase4", side_effect=mark_phase(4)),                  mock.patch.object(run_experiment, "_run_phase5", side_effect=mark_phase(5)),                  mock.patch.object(run_experiment, "_run_phase6", side_effect=mark_phase(6)):
                rc = run_experiment.orchestrate(args)

            self.assertEqual(rc, 0)
            self.assertEqual(calls, [1, 2, 3, 4, 5, 6])

    def test_orchestrator_respects_missing_openai_key(self) -> None:
        args = run_experiment.build_orchestrator_parser().parse_args([])
        with mock.patch.dict(os.environ, {}, clear=True):
            rc = run_experiment.orchestrate(args)
        self.assertEqual(rc, 2)


if __name__ == "__main__":
    unittest.main()
