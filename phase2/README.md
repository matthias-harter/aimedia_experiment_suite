# Artifact-to-Media Tool - Phase 1 + Phase 2

This package implements:

- **Phase 1**: Code Ingestion & Preprocessing
- **Phase 2**: Reverse engineering via the OpenAI Responses API

## Design decisions for Phase 2

- **Official OpenAI API** instead of unofficial workarounds
- **Hierarchical analysis**: first chunk analyses, then consolidation into an RTM
- **Markdown as the working format** for easy manual validation in Phase 3
- **Traceability** through concrete file paths for each requirement line
- **Secure API key handling** via environment variable or hidden console input

## Installation

```powershell
python -m pip install -r requirements.txt
```

## Set the API key (recommended)

PowerShell, permanently for the current user:

```powershell
[Environment]::SetEnvironmentVariable("OPENAI_API_KEY", "<YOUR_API_KEY>", "User")
```

Open a new terminal, then verify:

```powershell
$env:OPENAI_API_KEY
```

Alternatively, the tool will ask for the key at runtime using hidden input.

## Phase 1

From the repository root or a subfolder of the repository:

```powershell
python run_a2m.py ingest
```

With a remembered root:

```powershell
python run_a2m.py ingest --recent
```

## Phase 2

Use the latest `merged_codebase.txt` automatically:

```powershell
python run_a2m.py reverse-engineer
```

Test preview / chunking only:

```powershell
python run_a2m.py reverse-engineer --dry-run
```

With an explicit snapshot and smaller chunks:

```powershell
python run_a2m.py reverse-engineer --model gpt-5.4-2026-03-05 --effort xhigh --verbosity high --max-chunk-chars 180000
```

With an explicit Phase 1 file:

```powershell
python run_a2m.py reverse-engineer --merged-file C:epo\_artifact_to_media\ingest-myrepo-20260309-120000\merged_codebase.txt
```

## Phase 2 outputs

Under `<repo>\_artifact_to_mediaeverse-<repo>-<timestamp>`, the following files are created, among others:

- `chunk_outputs/chunk_001.md`, ...
- `reduce_input.md`
- `requirements_rtm_raw.md`
- `phase2_manifest.json`
- `final_response.json`

## Next step

The file `requirements_rtm_raw.md` is the draft for **Phase 3**. There it is reviewed manually, corrected, and continued as `validated_requirements.md`.
