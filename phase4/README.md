# Phase 4: Knowledge Assessment with Canonical English Control Profile

This variant remains **requirements-blind** and **code-blind**.
It generates the profile exclusively from:
- `project_label`
- `role`
- `goal`
- three adaptive user answers

The key methodological step for the later experimental runs is new here:
`context_profile.md` is now **always stored as a canonical English control profile**.
In addition, the same file is also written as `context_profile_control_en.md`.

This prevents mixed German/English steering prompts in Phase 5.

## Installation

```powershell
python -m pip install -r requirements.txt
```

## Interactive run

```powershell
python run_phase4.py assess --project-label "Flight Data Recorder"
```

## With role and goal set directly

```powershell
python run_phase4.py assess --project-label "Flight Data Recorder" --role "Marketing Manager" --goal "Understand ROI"
```

## Important outputs

- `assessment_session.json`
- `context_profile.md`
- `context_profile_control_en.md`

## Defaults

- Model: `gpt-5.4-2026-03-05`
- `question_effort`: `none`
- `assess_effort`: `low`
- `control_effort`: `low`
- `verbosity`: `low`
