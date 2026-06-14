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


# ---------------------------------------------------------------------------
# Diagnostics (NOT part of the frozen estimate, NOT mixed into the confirm token).
# These only explain WHY a repo is expensive — they never change the estimate or
# exclude anything. Tuning them is a normal change, not a methodology version bump,
# because the token a fetch is gated on does not depend on them.
# ---------------------------------------------------------------------------

DIAG_TOPN = 5                  # how many largest kept files to report per repo
DIAG_DOMINANT_SHARE = 0.40     # flag when the single largest kept file is >= this
DIAG_MIN_REPO_TOKENS = 20_000  # ...and the repo is at least this big (suppress noise)

# When a dominant file has one of these extensions it is usually bulk/generated
# data rather than reviewable source — a hint the ignore-list may need a versioned
# bump (this is exactly how *.jsonl was caught and added in v2).
DIAG_SUSPICIOUS_EXTS = (
    ".jsonl", ".ndjson", ".json", ".csv", ".tsv", ".txt", ".sql",
    ".geojson", ".ipynb", ".log", ".xml", ".yaml", ".yml", ".parquet", ".sqlite",
)


def _basename(path: str) -> str:
    return posixpath.basename(path)


def diagnose(kept: list[tuple[str, int, int]], repo_tokens: int) -> dict:
    """Given kept (path, bytes, tokens) tuples and the repo total, return the
    largest files and a 'dominated' flag explaining an inflated estimate.
    Purely informational — does not affect the estimate."""
    ranked = sorted(kept, key=lambda t: t[2], reverse=True)
    largest = [
        {
            "path": p,
            "bytes": b,
            "est_tokens": t,
            "pct_of_repo": round(100 * t / repo_tokens, 1) if repo_tokens else 0.0,
        }
        for p, b, t in ranked[:DIAG_TOPN]
    ]
    flags: list[str] = []
    if ranked and repo_tokens >= DIAG_MIN_REPO_TOKENS:
        top_path, _top_bytes, top_tokens = ranked[0]
        if top_tokens >= DIAG_DOMINANT_SHARE * repo_tokens:
            ext = posixpath.splitext(top_path)[1].lower()
            hint = ("looks like bulk/generated data - candidate for an ignore-list "
                    "bump (versioned)" if ext in DIAG_SUSPICIOUS_EXTS
                    else "a single very large source file")
            flags.append(
                f"dominated: {round(100 * top_tokens / repo_tokens)}% of this "
                f"estimate is '{top_path}' ({hint})"
            )
    return {"largest_files": largest, "flags": flags}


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
