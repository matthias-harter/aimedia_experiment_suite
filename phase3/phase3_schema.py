from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re

CATEGORIES = ["Functional", "Non-Functional", "Business", "Regulatory/Compliance", "Teleological"]
HUMAN_STATUS = ["accept", "edit", "reject", "new"]
ERROR_TYPES = ["", "hallucination", "missing_requirement", "misclassification", "mapping_error", "too_technical", "too_vague", "duplicate", "compliance_gap"]
YES_NO = ["yes", "no"]
HEADER = [
    "req_id", "category", "requirement_text_raw", "rationale", "evidence_paths",
    "llm_confidence", "validation_notes_raw", "human_status", "human_corrected_text",
    "error_type", "review_notes", "include_in_final",
]
TABLE_LINE_RE = re.compile(r"^\|.*\|$")


@dataclass
class RequirementRow:
    req_id: str
    category: str
    requirement_text_raw: str
    rationale: str
    evidence_paths: str
    llm_confidence: str
    validation_notes_raw: str
    human_status: str = ""
    human_corrected_text: str = ""
    error_type: str = ""
    review_notes: str = ""
    include_in_final: str = "yes"

    def final_text(self) -> str:
        return (self.human_corrected_text or self.requirement_text_raw).strip()


def parse_markdown_table(md_text: str) -> list[RequirementRow]:
    lines = md_text.splitlines()
    blocks: list[list[str]] = []
    current: list[str] = []
    for line in lines:
        if TABLE_LINE_RE.match(line.strip()):
            current.append(line.rstrip())
        elif current:
            blocks.append(current)
            current = []
    if current:
        blocks.append(current)
    if not blocks:
        raise ValueError("Keine Markdown-Tabelle gefunden.")
    table = max(blocks, key=len)
    headers = [c.strip() for c in table[0].strip("|").split("|")]
    normalized = [h.lower() for h in headers]
    wanted = ["rtm id", "category", "requirement", "rationale", "evidence paths", "confidence", "validation notes"]
    if not all(col in normalized for col in wanted):
        raise ValueError("RTM-Tabelle hat nicht die erwarteten Spalten.")
    idx = {name: normalized.index(name) for name in wanted}
    rows: list[RequirementRow] = []
    for raw_line in table[2:]:
        parts = [c.strip() for c in raw_line.strip("|").split("|")]
        if len(parts) < len(headers):
            parts += [""] * (len(headers) - len(parts))
        row = RequirementRow(
            req_id=parts[idx["rtm id"]],
            category=parts[idx["category"]],
            requirement_text_raw=parts[idx["requirement"]],
            rationale=parts[idx["rationale"]],
            evidence_paths=parts[idx["evidence paths"]],
            llm_confidence=parts[idx["confidence"]],
            validation_notes_raw=parts[idx["validation notes"]],
        )
        if row.req_id or row.requirement_text_raw:
            rows.append(row)
    if not rows:
        raise ValueError("Keine Requirement-Zeilen aus der RTM extrahiert.")
    return rows


def latex_escape(text: str) -> str:
    mapping = {
        "\\": r"\textbackslash{}",
        "&": r"\&",
        "%": r"\%",
        "$": r"\$",
        "#": r"\#",
        "_": r"\_",
        "{": r"\{",
        "}": r"\}",
        "~": r"\textasciitilde{}",
        "^": r"\textasciicircum{}",
    }
    return "".join(mapping.get(ch, ch) for ch in str(text))


def ensure_parent(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    return path
