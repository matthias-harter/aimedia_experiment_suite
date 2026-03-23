# Phase 6 Evaluation (chunked audio transcription)

This package evaluates Phase 5 artifacts for the AIMEDIA paper.

## Scope
- English only
- Primary artifact: `report`
- Secondary robustness artifact: `audio`
- Gold standard: `validated_requirements.md`

## What changed in this build
Audio normalization now supports **local chunking**:
- default chunk size: 300 seconds
- default overlap: 2 seconds
- long audio is split locally with `ffmpeg`/`ffprobe`
- each chunk is transcoded to WAV (16 kHz mono) and transcribed separately
- chunk transcripts are merged with simple word-overlap deduplication

## Requirements
- Python packages from `requirements.txt`
- `ffmpeg` and `ffprobe` must be installed and available on `PATH` for:
  - audio chunking
  - WAV fallback transcoding

## Typical usage
```powershell
python -m pip install -r requirements.txt
python run_phase6.py all --phase5-root <PHASE5_ROOT> --output-dir <PHASE6_OUT> --artifact-types report,audio
```

To force chunking even for shorter files:
```powershell
python run_phase6.py all --phase5-root <PHASE5_ROOT> --output-dir <PHASE6_OUT> --artifact-types audio --force-audio-chunking
```

To change chunk settings:
```powershell
python run_phase6.py all --phase5-root <PHASE5_ROOT> --output-dir <PHASE6_OUT> --artifact-types audio --audio-chunk-seconds 300 --audio-overlap-seconds 2
```
