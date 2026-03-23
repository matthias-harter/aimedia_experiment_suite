# Phase 1 - Artifact-to-Media Pipeline

This package implements **Phase 1: Code Ingestion & Preprocessing**.

## CLI design decision

The most user-friendly CLI strategy for Windows is:

1. **Default case without an explicit path:** the tool is started directly **in the repository root** or in one of its subfolders.
2. **Automatic root detection:** the tool walks upward from the current location and searches for typical repository markers such as `.git`, `pyproject.toml`, `package.json`, `Cargo.toml`, or `go.mod`.
3. **Fallback:** if no marker is found, the current working directory is used.
4. **Remembered roots for later runs:** previously used roots are stored and can later be selected interactively again via `--recent`.

As a result, the user normally does **not have to enter any long path at all**.

## Installation

```powershell
cd phase1_artifact_tool
python -m venv .venv
.\.venv\Scriptsctivate
pip install -r requirements.txt
```

## Usage

### 1. Standard case: start in the repository

```powershell
cd C:\Path	o\myepo
python C:\Path	o\phase1_artifact_toolun_phase1.py ingest
```

### 2. Start inside a subfolder of the repository

```powershell
cd C:\Path	o\myepo\src\module
python C:\Path	o\phase1_artifact_toolun_phase1.py ingest
```

The tool detects the repository root automatically.

### 3. Provide the root explicitly

```powershell
python run_phase1.py ingest --root C:\Path	oepo
```

### 4. Re-select a previously used root

```powershell
python run_phase1.py ingest --recent
```

### 5. Show stored roots

```powershell
python run_phase1.py roots
```

## Outputs

By default, a folder named `_artifact_to_media` is created in the repository root, with a timestamped subfolder inside it. The following files are generated there:

- `merged_codebase.txt` - merged codebase with delimiters for each file
- `ingestion_manifest.json` - machine-readable log of all included / skipped files
- `ingestion_summary.md` - short summary for the researcher

## Important rules of the Phase 1 implementation

- Dependencies and build artifacts such as `.git`, `node_modules`, `dist`, `build`, `venv`, `__pycache__`, etc. are skipped.
- Binary files and typical non-text files are discarded.
- Text files receive clear delimiters so that later RAG or reverse-engineering steps can recognize file boundaries.
- Very large files can be truncated per file or globally.
- Symlinks are not followed.

## Example delimiter structure

```text
========== FILE BEGIN ==========
PATH: src/main.py
SIZE_BYTES: 18342
ENCODING: utf-8
CONTENT:
<file content>
========== FILE END ==========
```
