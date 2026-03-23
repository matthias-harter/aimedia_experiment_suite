from __future__ import annotations

from collections import Counter
from pathlib import Path
import re

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")
_WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9_\-']*")
_CODE_TOKEN_RE = re.compile(
    r"[A-Za-z_]+\.[A-Za-z0-9_]+|"
    r"[A-Za-z_][A-Za-z0-9_]*\(|"
    r"[A-Za-z_][A-Za-z0-9_]*_[A-Za-z0-9_]+|"
    r"[A-Z]{2,}[A-Z0-9_]+"
)
_MD_CODE_BLOCK_RE = re.compile(r"```.*?```", re.DOTALL)
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\([^\)]+\)")
_MD_INLINE_CODE_RE = re.compile(r"`([^`]+)`")
_MD_HEADING_RE = re.compile(r"^#{1,6}\s*", re.MULTILINE)
_MD_LIST_BULLET_RE = re.compile(r"^\s*[-*+]\s+", re.MULTILINE)
_WHITESPACE_RE = re.compile(r"\s+")

TECHNICAL_TERMS = {
    "api", "latency", "throughput", "firmware", "sensor", "buffer", "interrupt", "compliance",
    "telemetry", "backend", "frontend", "database", "microcontroller", "embedded", "kernel",
    "protocol", "thread", "memory", "cache", "deployment", "container", "pipeline", "dataset",
    "regulatory", "requirement", "authentication", "encryption", "checksum", "teleological",
    "non-functional", "functional", "architecture", "module", "logging", "timing", "scheduler",
}

PROBLEM_TERMS = {
    "business", "purpose", "goal", "benefit", "stakeholder", "roi", "customer", "value",
    "safety", "compliance", "risk", "reliability", "availability", "trust", "explain", "decision",
    "operational", "workflow", "process", "teaching", "learning", "insight", "management", "marketing",
}

SOLUTION_TERMS = {
    "class", "function", "method", "thread", "pointer", "memory", "api", "library", "module",
    "implementation", "algorithm", "loop", "buffer", "driver", "kernel", "parser", "endpoint",
    "firmware", "container", "build", "compile", "token", "index", "vector", "sql", "python",
}


def read_text_file(path: str | Path) -> str:
    p = Path(path).expanduser().resolve()
    raw = p.read_bytes()
    for enc in ("utf-8", "utf-8-sig", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def markdown_to_text(text: str) -> str:
    text = _MD_CODE_BLOCK_RE.sub(" ", text)
    text = _MD_LINK_RE.sub(r"\1", text)
    text = _MD_INLINE_CODE_RE.sub(r"\1", text)
    text = _MD_HEADING_RE.sub("", text)
    text = _MD_LIST_BULLET_RE.sub("", text)
    text = text.replace("|", " ")
    return _WHITESPACE_RE.sub(" ", text).strip()


def sentences(text: str) -> list[str]:
    parts = [p.strip() for p in _SENTENCE_SPLIT_RE.split(text) if p.strip()]
    return parts if parts else ([text.strip()] if text.strip() else [])


def words(text: str) -> list[str]:
    return [m.group(0) for m in _WORD_RE.finditer(text)]


def tokenize(text: str) -> list[str]:
    return [w.lower() for w in words(text)]


def count_syllables(word: str) -> int:
    w = re.sub(r"[^a-z]", "", word.lower())
    if not w:
        return 1
    vowels = "aeiouy"
    count = 0
    prev = False
    for ch in w:
        is_v = ch in vowels
        if is_v and not prev:
            count += 1
        prev = is_v
    if w.endswith("e") and count > 1:
        count -= 1
    return max(count, 1)


def flesch_reading_ease(text: str) -> float:
    ws = words(text)
    sents = max(len(sentences(text)), 1)
    if not ws:
        return 0.0
    syllables = sum(count_syllables(w) for w in ws)
    asl = len(ws) / sents
    asw = syllables / len(ws)
    return 206.835 - 1.015 * asl - 84.6 * asw


def flesch_kincaid_grade(text: str) -> float:
    ws = words(text)
    sents = max(len(sentences(text)), 1)
    if not ws:
        return 0.0
    syllables = sum(count_syllables(w) for w in ws)
    asl = len(ws) / sents
    asw = syllables / len(ws)
    return 0.39 * asl + 11.8 * asw - 15.59


def jargon_density(text: str) -> float:
    toks = tokenize(text)
    return 0.0 if not toks else sum(tok in TECHNICAL_TERMS for tok in toks) / len(toks)


def code_token_density(text: str) -> float:
    ws = words(text)
    return 0.0 if not ws else len(_CODE_TOKEN_RE.findall(text)) / len(ws)


def readability_target_distance(text: str, complexity_ceiling: str) -> float:
    fre = flesch_reading_ease(text)
    ranges = {
        "low": (60.0, 100.0),
        "medium": (30.0, 70.0),
        "high": (0.0, 50.0),
    }
    lo, hi = ranges.get((complexity_ceiling or "").strip().lower(), (30.0, 70.0))
    if lo <= fre <= hi:
        return 0.0
    return lo - fre if fre < lo else fre - hi


def lexical_similarity(a: str, b: str) -> float:
    ta = Counter(tokenize(a))
    tb = Counter(tokenize(b))
    if not ta or not tb:
        return 0.0
    shared = sum((ta & tb).values())
    union = sum((ta | tb).values())
    jaccard = shared / union if union else 0.0
    containment = shared / min(sum(ta.values()), sum(tb.values())) if min(sum(ta.values()), sum(tb.values())) else 0.0
    return 0.65 * jaccard + 0.35 * containment


def classify_space(text: str) -> tuple[str, bool]:
    toks = set(tokenize(text))
    problem_hits = sum(tok in PROBLEM_TERMS for tok in toks)
    solution_hits = sum(tok in SOLUTION_TERMS for tok in toks)
    bleed = code_token_density(text) > 0.06 or solution_hits >= 2
    if problem_hits > solution_hits and problem_hits >= 1:
        return "problem_space", bleed
    if solution_hits > problem_hits and solution_hits >= 1:
        return "solution_space", bleed
    return "off_target", bleed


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


def median(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    n = len(ordered)
    mid = n // 2
    return float(ordered[mid]) if n % 2 else float((ordered[mid - 1] + ordered[mid]) / 2)


def mean(values: list[float]) -> float:
    return float(sum(values) / len(values)) if values else 0.0


def iqr(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    q1 = ordered[len(ordered) // 4]
    q3 = ordered[(3 * len(ordered)) // 4]
    return float(q3 - q1)


def short_excerpt(text: str, limit: int = 140) -> str:
    text = _WHITESPACE_RE.sub(" ", text).strip()
    return text if len(text) <= limit else text[: max(0, limit - 1)].rstrip() + "…"
