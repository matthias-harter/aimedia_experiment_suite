from __future__ import annotations

from pathlib import Path

IGNORED_DIR_NAMES = {
    ".git",
    ".hg",
    ".svn",
    ".idea",
    ".vscode",
    ".vs",
    "node_modules",
    "dist",
    "build",
    "out",
    "target",
    "bin",
    "obj",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
    ".venv",
    "venv",
    "env",
    "site-packages",
    "coverage",
    ".coverage",
    ".next",
    ".nuxt",
    ".cache",
}

IGNORED_FILE_NAMES = {
    ".DS_Store",
    "Thumbs.db",
    "package-lock.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    "poetry.lock",
    "Pipfile.lock",
    ".gitignore",
    ".gitattributes",
}

IGNORED_SUFFIXES = {
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".ico", ".svg", ".pdf",
    ".zip", ".rar", ".7z", ".gz", ".tar", ".tgz",
    ".exe", ".dll", ".so", ".dylib", ".class", ".jar", ".war",
    ".pyc", ".pyo", ".pyd", ".o", ".obj", ".a", ".lib",
    ".mp3", ".wav", ".mp4", ".avi", ".mov", ".mkv",
    ".woff", ".woff2", ".ttf", ".otf", ".eot",
    ".sqlite", ".db", ".mdb", ".accdb",
    ".xlsx", ".xls", ".docx", ".pptx", ".odt", ".odp",
    ".iso", ".img", ".bin",
}

TEXT_SUFFIX_ALLOWLIST = {
    ".py", ".pyw", ".c", ".h", ".cpp", ".cc", ".cxx", ".hpp", ".hh",
    ".cs", ".java", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".sql", ".php",
    ".rb", ".go", ".rs", ".swift", ".kt", ".kts", ".scala", ".r", ".m",
    ".vhd", ".vhdl", ".v", ".sv", ".tcl", ".sh", ".ps1", ".bat", ".cmd",
    ".yaml", ".yml", ".json", ".toml", ".ini", ".cfg", ".conf", ".env",
    ".html", ".htm", ".css", ".scss", ".sass", ".less", ".xml", ".xsd",
    ".md", ".txt", ".rst", ".tex", ".csv",
}

LOWER_IGNORED_DIR_NAMES = {name.lower() for name in IGNORED_DIR_NAMES}
LOWER_IGNORED_FILE_NAMES = {name.lower() for name in IGNORED_FILE_NAMES}

def should_skip_dir(path: Path) -> bool:
    return path.name.lower() in LOWER_IGNORED_DIR_NAMES


def should_skip_file(path: Path) -> bool:
    lower_name = path.name.lower()
    suffix = path.suffix.lower()
    return lower_name in LOWER_IGNORED_FILE_NAMES or suffix in IGNORED_SUFFIXES


def is_probably_text_file(path: Path, sample_size: int = 4096) -> bool:
    suffix = path.suffix.lower()
    if suffix in TEXT_SUFFIX_ALLOWLIST:
        return True
    if suffix in IGNORED_SUFFIXES:
        return False

    try:
        chunk = path.read_bytes()[:sample_size]
    except Exception:
        return False

    if not chunk:
        return True
    if b"\x00" in chunk:
        return False

    text_like = sum(byte in b"\t\n\r\f\b" or 32 <= byte <= 126 for byte in chunk)
    ratio = text_like / max(len(chunk), 1)
    return ratio > 0.75


def read_text_with_fallback(path: Path) -> tuple[str, str]:
    encodings = ["utf-8", "utf-8-sig", "cp1252", "latin-1"]
    raw = path.read_bytes()
    for encoding in encodings:
        try:
            return raw.decode(encoding), encoding
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace"), "utf-8-replace"
