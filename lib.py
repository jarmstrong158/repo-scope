"""
repo-scope — shared helpers: GitHub API access, scratch isolation, confirm token.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request

from methodology import METHODOLOGY_VERSION

# A stable, recognizable prefix so scratch dirs are obvious and cleanup can
# refuse to operate on anything that isn't ours.
SCRATCH_PREFIX = "repo-scope-"
ESTIMATE_FILENAME = ".scope-estimate.json"


# ---------------------------------------------------------------------------
# GitHub API
# ---------------------------------------------------------------------------

def _gh_available() -> bool:
    return shutil.which("gh") is not None


def gh_api(path: str) -> object:
    """GET an api.github.com path. Prefers authenticated `gh api`, falls back to
    unauthenticated urllib (60 req/hr). `path` is like 'users/foo/repos?per_page=100'."""
    if _gh_available():
        try:
            out = subprocess.run(
                ["gh", "api", path, "--paginate"],
                capture_output=True, text=True, check=True,
            )
            text = out.stdout.strip()
            # --paginate concatenates JSON arrays as ][ — stitch them.
            if "]\n[" in text or "][" in text:
                text = text.replace("]\n[", ",").replace("][", ",")
            return json.loads(text) if text else []
        except subprocess.CalledProcessError as e:
            _die(f"gh api failed for '{path}': {e.stderr.strip() or e}")
    # Fallback: unauthenticated.
    url = f"https://api.github.com/{path}"
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json",
                                               "User-Agent": "repo-scope"})
    try:
        with urllib.request.urlopen(req) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        if e.code == 403:
            _die("GitHub rate limit hit (unauthenticated). Run `gh auth login` for higher limits.")
        if e.code == 404:
            _die(f"Not found: {url}")
        _die(f"GitHub API error {e.code} for {url}")
    except urllib.error.URLError as e:
        _die(f"Network error reaching GitHub: {e.reason}")


# ---------------------------------------------------------------------------
# Scratch isolation
# ---------------------------------------------------------------------------

def new_scratch() -> str:
    """Create an isolated scratch dir in the system temp area. Never inside a
    user project tree. Returns the absolute path."""
    return tempfile.mkdtemp(prefix=SCRATCH_PREFIX)


def _on_rm_error(func, path, _exc):
    """rmtree handler: on Windows, cloned .git objects are read-only and block
    deletion. Clear the read-only bit and retry the failed op."""
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except OSError:
        pass


def robust_rmtree(path: str) -> None:
    """Remove a tree even when it contains read-only files (Windows git clones).
    Verifies the path is gone afterward and raises if it is not — no silent
    'ignore_errors' masking, because a leaked scratch dir defeats the tool."""
    if not os.path.exists(path):
        return
    try:
        shutil.rmtree(path, onexc=_on_rm_error)        # Python 3.12+
    except TypeError:
        shutil.rmtree(path, onerror=_on_rm_error)      # older Pythons
    if os.path.exists(path):
        _die(f"cleanup failed: '{path}' still exists after removal")


def assert_is_scratch(path: str) -> None:
    """Guard: refuse to treat a path as scratch unless it is clearly ours and
    under the system temp root. cleanup uses this so it can never rm a real dir."""
    real = os.path.realpath(path)
    tmp_root = os.path.realpath(tempfile.gettempdir())
    if not real.startswith(tmp_root + os.sep):
        _die(f"refusing: '{real}' is not under temp root '{tmp_root}'")
    if SCRATCH_PREFIX not in os.path.basename(real):
        _die(f"refusing: '{real}' lacks the '{SCRATCH_PREFIX}' scratch marker")


# ---------------------------------------------------------------------------
# Confirmation token (the gate)
# ---------------------------------------------------------------------------

def scope_token(user: str, repo_full_names: list[str]) -> str:
    """Deterministic receipt binding (methodology version + user + exact repo set).
    estimate.py prints it; fetch.py recomputes it from what it is about to clone
    and refuses on mismatch. You cannot fetch a scope you did not price."""
    payload = METHODOLOGY_VERSION + "|" + user + "|" + "|".join(sorted(repo_full_names))
    return "scope_" + hashlib.sha256(payload.encode()).hexdigest()[:16]


# ---------------------------------------------------------------------------
# small utilities
# ---------------------------------------------------------------------------

def emit(obj: object) -> None:
    """Print a JSON result to stdout (the script's machine-readable return)."""
    print(json.dumps(obj, indent=2))


def _die(msg: str) -> None:
    print(json.dumps({"ok": False, "error": msg}), file=sys.stderr)
    sys.exit(1)
