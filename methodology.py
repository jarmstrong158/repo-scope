"""
repo-scope — FROZEN estimate methodology.

This module is the consistency spine. The whole point of the tool is that an
estimate means the SAME thing on every profile, so these constants are frozen.
Changing any of them is a VERSIONED decision: bump METHODOLOGY_VERSION and record
why in METHODOLOGY.md. Do not tweak per-run.

The confirmation token (see estimate.py / fetch.py) binds to METHODOLOGY_VERSION,
so an estimate produced under one version cannot authorize a fetch under another.
"""

from __future__ import annotations

import fnmatch
import posixpath

# Bump this (and document in METHODOLOGY.md) whenever the ignore-list, keep
# logic, or ratios change. It is mixed into the confirmation token.
METHODOLOGY_VERSION = "2"

# ---------------------------------------------------------------------------
# Ignore-list (frozen). Paths matching these are NOT counted toward the estimate
# and are NOT read during analysis. Matched against the full POSIX repo path and
# the basename.
# ---------------------------------------------------------------------------

IGNORE_DIRS = (
    ".git",
    "node_modules",
    "vendor",
    "dist",
    "build",
    "out",
    "target",          # rust/java build output
    ".next",
    ".nuxt",
    ".venv",
    "venv",
    "__pycache__",
    ".tox",
    ".gradle",
    ".idea",
    ".vscode",
    "coverage",
    ".pytest_cache",
    ".mypy_cache",
    "Pods",            # cocoapods
)

IGNORE_GLOBS = (
    # lockfiles
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "poetry.lock",
    "Cargo.lock",
    "Gemfile.lock",
    "composer.lock",
    "go.sum",
    # minified / generated
    "*.min.js",
    "*.min.css",
    "*.map",           # source maps
    "*.bundle.js",
    # binaries / media / archives
    "*.png", "*.jpg", "*.jpeg", "*.gif", "*.bmp", "*.ico", "*.webp",
    "*.svg", "*.pdf", "*.psd", "*.ai",
    "*.mp4", "*.mov", "*.avi", "*.webm", "*.mp3", "*.wav", "*.ogg",
    "*.woff", "*.woff2", "*.ttf", "*.eot", "*.otf",
    "*.zip", "*.tar", "*.gz", "*.tgz", "*.bz2", "*.xz", "*.7z", "*.rar",
    "*.jar", "*.war", "*.dll", "*.so", "*.dylib", "*.a", "*.o",
    "*.exe", "*.bin", "*.wasm", "*.class", "*.pyc",
    "*.db", "*.sqlite", "*.sqlite3",
    "*.pdf", "*.parquet", "*.avro",
)

# Data files over this byte threshold are treated as generated/bulk and ignored,
# even if their extension would otherwise be kept. *.jsonl/*.ndjson are the common
# ML training/eval dataset formats and dominate estimates when not thresholded.
DATA_GLOBS = ("*.json", "*.jsonl", "*.ndjson", "*.csv", "*.tsv", "*.xml", "*.yaml", "*.yml")
DATA_SIZE_THRESHOLD = 200_000  # 200 KB

# ---------------------------------------------------------------------------
# Sizing ratios (frozen). bytes / ratio  ->  estimated tokens.
# Coarse 3-bucket split: code is denser (fewer chars/token) than prose.
# A single global constant would be fine; this is two knobs for slightly
# tighter estimates without becoming per-extension false precision.
# ---------------------------------------------------------------------------

RATIO_CODE = 3.6     # chars/token for source code
RATIO_PROSE = 4.2    # chars/token for markdown / plain docs
RATIO_DEFAULT = RATIO_CODE

PROSE_GLOBS = ("*.md", "*.markdown", "*.rst", "*.txt", "*.adoc")

# ---------------------------------------------------------------------------
# Default budget (tokens). If a full estimate exceeds this, estimate.py returns
# a proposed narrowed keep-set rather than a wall. The gate decides.
# ---------------------------------------------------------------------------

DEFAULT_BUDGET = 150_000


def _basename(path: str) -> str:
    return posixpath.basename(path)


def is_ignored(path: str, size: int) -> bool:
    """True if a tree blob at `path` (size bytes) is excluded from the estimate."""
    parts = path.split("/")
    if any(seg in IGNORE_DIRS for seg in parts[:-1]):
        return True
    name = _basename(path)
    for pat in IGNORE_GLOBS:
        if fnmatch.fnmatch(name, pat):
            return True
    if size is not None and size > DATA_SIZE_THRESHOLD:
        for pat in DATA_GLOBS:
            if fnmatch.fnmatch(name, pat):
                return True
    return False


def ratio_for(path: str) -> float:
    name = _basename(path)
    for pat in PROSE_GLOBS:
        if fnmatch.fnmatch(name, pat):
            return RATIO_PROSE
    return RATIO_CODE


def estimate_tokens(path: str, size: int) -> int:
    """Estimated read-tokens for a single kept blob."""
    return round(size / ratio_for(path))
