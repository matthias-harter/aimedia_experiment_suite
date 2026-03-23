from __future__ import annotations

import json
from pathlib import Path
import re

from .models import ContextProfile, Requirement
from .text_utils import markdown_to_text, read_text_file

_KEY_RE = re.compile(r"^\s*[-*]?\s*([A-Za-z][A-Za-z /_-]+):\s*(.*?)\s*$")


def load_json(path: str | Path):
    return json.loads(Path(path).expanduser().resolve().read_text(encoding="utf-8"))


def parse_context_profile(path: str | Path) -> ContextProfile:
    p = Path(path).expanduser().resolve()
    text = read_text_file(p)
    cp = ContextProfile(source_path=str(p))
    for line in text.splitlines():
        m = _KEY_RE.match(line)
        if not m:
            continue
        key = m.group(1).strip().lower()
        value = m.group(2).strip()
        if key in {"target role", "role"}:
            cp.role = value
        elif key in {"communication goal", "goal"}:
            cp.goal = value
        elif key in {"knowledge level"}:
            cp.knowledge_level = value
        elif key in {"bloom stage"}:
            cp.bloom_stage = value
        elif key in {"complexity ceiling", "estimated complexity ceiling"}:
            cp.complexity_ceiling = value.lower() if value else "medium"
        elif key in {"tone guidance"}:
            cp.tone_guidance = value
        elif key in {"terminology guidance"}:
            cp.terminology_guidance = value
        elif key in {"recommended explanation style", "explanation style"}:
            cp.explanation_style = [v.strip() for v in re.split(r"[,;]", value) if v.strip()]
        elif key in {"linguistic markers"}:
            cp.linguistic_markers = [v.strip() for v in re.split(r"[,;]", value) if v.strip()]
    return cp


def parse_validated_requirements(path: str | Path) -> list[Requirement]:
    p = Path(path).expanduser().resolve()
    text = read_text_file(p)
    lines = text.splitlines()
    current_category = ""
    current_id = ""
    buffer: list[str] = []
    reqs: list[Requirement] = []

    def flush() -> None:
        nonlocal current_id, buffer
        if current_id:
            body = markdown_to_text("\n".join(buffer)).strip()
            reqs.append(Requirement(req_id=current_id, category=current_category or "Functional", text=body))
        current_id = ""
        buffer = []

    for line in lines:
        if line.startswith("## ") and not line.startswith("### "):
            flush()
            current_category = line[3:].strip()
            continue
        if line.startswith("### "):
            flush()
            current_id = line[4:].strip()
            continue
        if current_id:
            buffer.append(line)

    flush()
    return [r for r in reqs if r.text]
