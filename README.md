# AIMEDIA Experiment Suite

Experiment suite for the six-phase research setup from the AIMEDIA 2026 project.

## Quick start

The orchestrator can now be started without a subcommand and will ask interactively for any missing information:

```bash
python run_experiment.py
```

Optionally, the most important parameters can be passed directly:

```bash
python run_experiment.py \
  --experiment-root ../experiment-root \
  --experiment-id aimedia2026 \
  --project-label "Flight Data Recorder" \
  --project-root ../repos/flight-data-recorder
```

If `OPENAI_API_KEY` is not set, the orchestrator aborts in a controlled manner before starting.

## Standardized folder structure

Project outputs are stored under:

```text
<experiment-root>/experiments/<experiment-id>/<project-slug>/
├── project_meta.json
├── orchestrator_state.json
├── shared/
│   ├── phase1/
│   ├── phase2/
│   └── phase3/
└── profiles/
    └── <profile-id>/
        ├── profile_meta.json
        ├── phase4/
        ├── phase5/
        └── phase6/
```

Phase 1 and Phase 2 keep their timestamp-based batch subfolders for traceability,
but they also create stable top-level files inside the respective phase folder so that later phases and reruns can access them reliably.

## Interactive workflow

- **Phase 1:** ingest repository
- **Phase 2:** reverse engineering
- **Phase 3:** export Excel review, wait for manual editing, import validated requirements
- **Phase 4:** create any number of role/goal profiles and run the assessment for each profile
- **Phase 5:** select media types and generate artifacts for groups A/B
- **Phase 6:** evaluation for supported artifacts (`audio`, `report`)

If NotebookLM encounters an authentication error during Phase 5, the orchestrator automatically tries to run `notebooklm login` and repeats the run.

## Legacy commands

The previous subcommands remain available, for example:

```bash
python run_experiment.py phase6 --experiment-root ... --experiment-id ... --project-label ...
```

## Local smoke tests

```bash
python -m unittest discover -s tests -p 'test_*.py'
```
