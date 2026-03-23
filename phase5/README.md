# Phase 5 - notebooklm-py A/B Experiment with Canonical English Steering Profile

This package implements Phase 5 of the pipeline from the AIMEDIA draft.

## Important methodological correction

`context_profile.md` is **not** uploaded as a NotebookLM source.

Instead, the profile is used exclusively as **steering information**.
From this version onward, Phase 5 expects a **canonical English steering profile**.
If the file is not yet canonical English, Phase 5 automatically attempts normalization:

1. directly from an already existing `context_profile_control_en.md`
2. from `assessment_session.json`, if a control profile is stored there
3. as a fallback via OpenAI normalization

The result is always documented under `prompt_audit/normalized_control_profile_en.md`.

## Goal

- **Group A** uploads only `merged_codebase.txt` as a source.
- **Group B** uploads only `validated_requirements.md` as a source.
- The profile controls tone, abstraction level, audience focus, and terminology.
- The media are generated with **notebooklm-py**.
- For the actual paper, **English** is recommended as the only output language.

## Installation

```powershell
python -m pip install -r requirements.txt
```

Before use, NotebookLM must be authenticated:

```powershell
notebooklm login
```

## Typical run for the paper

```powershell
python run_phase5.py run \
  --project-label "Flight Data Recorder" \
  --group A \
  --language en \
  --artifacts audio,report \
  --report-format briefing-doc \
  --profile-delivery artifacts
```

## New options for profile normalization

- `--openai-api-key ...`
- `--profile-normalization-model gpt-5.4-2026-03-05`
- `--profile-normalization-effort low`
- `--profile-normalization-verbosity low`

These options are used only if the profile is not already available as a canonical English profile.

## Outputs

In addition to the media artifacts, Phase 5 writes the following to `prompt_audit/`:

- `normalized_control_profile_en.md`
- `normalized_control_profile_en.json` (only if OpenAI normalization is required)
- the artifact-specific prompts
- `notebook_config_prompt.txt` when using `--profile-delivery configure|both`

`phase5_manifest.json` also contains:
- the original profile path
- the normalized profile path
- the normalization method used
- a prompt preview for the raw profile and the normalization result
