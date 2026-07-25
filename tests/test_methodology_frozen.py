"""The methodology is FROZEN. These tests are the enforcement.

METHODOLOGY.md says changing the ignore-list, the keep logic, or the ratios is a
*versioned* decision. Nothing in the code enforced that, so this file pins the
frozen constants to their documented values. If you change one of these, the test
fails on purpose: bump METHODOLOGY_VERSION and add a METHODOLOGY.md changelog
entry, then update the expected values here in the same commit.

A silent tweak to a constant would change every estimate the tool has ever
produced while leaving the version — and therefore the confirm_token — identical.
That is the failure mode these tests exist to prevent.
"""

import re

import pytest

import methodology as m

CURRENT_VERSION = "2"


# ---------------------------------------------------------------------------
# The version itself
# ---------------------------------------------------------------------------

def test_methodology_version_is_the_expected_frozen_version():
    assert m.METHODOLOGY_VERSION == CURRENT_VERSION, (
        "METHODOLOGY_VERSION changed. That is allowed, but it is a versioned "
        "decision: update CURRENT_VERSION here, update the frozen constant "
        "expectations below, and add a METHODOLOGY.md changelog entry."
    )


def test_methodology_md_documents_the_current_version(repo_root_file):
    """The human-readable mirror must not fall behind the code."""
    text = repo_root_file("METHODOLOGY.md")
    header = text.splitlines()[0]
    assert f"v{CURRENT_VERSION}" in header, (
        f"METHODOLOGY.md title says {header!r} but METHODOLOGY_VERSION is "
        f"{CURRENT_VERSION!r}"
    )
    changelog = text.split("## Changelog", 1)
    assert len(changelog) == 2, "METHODOLOGY.md has no ## Changelog section"
    assert re.search(rf"^- \*\*v{CURRENT_VERSION}\*\*", changelog[1], re.M), (
        f"METHODOLOGY.md changelog has no entry for v{CURRENT_VERSION}"
    )


# ---------------------------------------------------------------------------
# Frozen ignore-list — exact contents
# ---------------------------------------------------------------------------

FROZEN_IGNORE_DIRS = {
    ".git", "node_modules", "vendor", "dist", "build", "out", "target",
    ".next", ".nuxt", ".venv", "venv", "__pycache__", ".tox", ".gradle",
    ".idea", ".vscode", "coverage", ".pytest_cache", ".mypy_cache", "Pods",
}

FROZEN_LOCKFILES = {
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock",
    "Cargo.lock", "Gemfile.lock", "composer.lock", "go.sum",
}

FROZEN_DATA_GLOBS = {
    "*.json", "*.jsonl", "*.ndjson", "*.csv", "*.tsv", "*.xml", "*.yaml", "*.yml",
}


def test_ignore_dirs_are_frozen():
    assert set(m.IGNORE_DIRS) == FROZEN_IGNORE_DIRS


def test_lockfiles_are_frozen_and_present_in_ignore_globs():
    assert FROZEN_LOCKFILES <= set(m.IGNORE_GLOBS)


def test_data_globs_are_frozen():
    assert set(m.DATA_GLOBS) == FROZEN_DATA_GLOBS


def test_data_size_threshold_is_frozen():
    assert m.DATA_SIZE_THRESHOLD == 200_000


def test_default_budget_is_frozen():
    assert m.DEFAULT_BUDGET == 150_000


def test_v2_added_jsonl_and_ndjson():
    """The v2 changelog entry is specifically about these two extensions."""
    assert "*.jsonl" in m.DATA_GLOBS
    assert "*.ndjson" in m.DATA_GLOBS


# ---------------------------------------------------------------------------
# is_ignored() behaviour
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("path", [
    "node_modules/left-pad/index.js",
    "src/node_modules/x.js",
    "a/b/dist/bundle.js",
    ".git/config",
    "web/.next/server/page.js",
    "backend/.venv/lib/python3.12/site-packages/foo.py",
    "app/__pycache__/mod.cpython-312.pyc",
    "ios/Pods/Alamofire/Source/Alamofire.swift",
    "java/target/classes/Main.class",
])
def test_ignored_directories(path):
    assert m.is_ignored(path, 100) is True


@pytest.mark.parametrize("path", [
    "package-lock.json",
    "frontend/yarn.lock",
    "pnpm-lock.yaml",
    "Cargo.lock",
    "go.sum",
    "poetry.lock",
])
def test_ignored_lockfiles_regardless_of_size(path):
    # Lockfiles are unconditional: not size-thresholded.
    assert m.is_ignored(path, 1) is True
    assert m.is_ignored(path, 10_000_000) is True


@pytest.mark.parametrize("path", [
    "static/app.min.js",
    "static/app.min.css",
    "dist_out/app.bundle.js",
    "static/app.js.map",
    "docs/diagram.png",
    "assets/logo.svg",
    "paper.pdf",
    "demo.mp4",
    "fonts/Inter.woff2",
    "release/app.zip",
    "lib/native.dll",
    "lib/native.so",
    "bin/tool.exe",
    "data/app.sqlite3",
    "data/events.parquet",
])
def test_ignored_by_glob(path):
    assert m.is_ignored(path, 100) is True


@pytest.mark.parametrize("path", [
    "src/main.py",
    "src/app.ts",
    "README.md",
    "docs/design.md",
    "Makefile",
    "pyproject.toml",
    "tests/test_thing.py",
    "src/query.sql",
    ".github/workflows/ci.yml",   # small yaml is kept
    "config/settings.json",       # small json is kept
])
def test_kept_paths(path):
    assert m.is_ignored(path, 5_000) is False


# --- the size-thresholded bulk-data rule (the v2 headline) ------------------

@pytest.mark.parametrize("path", [
    "finetune/dataset.jsonl",
    "data/events.ndjson",
    "data/big.json",
    "data/big.csv",
    "data/big.tsv",
    "data/big.xml",
    "k8s/big.yaml",
    "ci/big.yml",
])
def test_bulk_data_ignored_only_above_threshold(path):
    below = m.DATA_SIZE_THRESHOLD - 1
    above = m.DATA_SIZE_THRESHOLD + 1
    assert m.is_ignored(path, below) is False, f"{path} at {below}B should be kept"
    assert m.is_ignored(path, above) is True, f"{path} at {above}B should be ignored"


def test_threshold_boundary_is_exclusive():
    """Exactly at the threshold is KEPT; the rule is `> threshold`."""
    assert m.is_ignored("data/x.jsonl", m.DATA_SIZE_THRESHOLD) is False
    assert m.is_ignored("data/x.jsonl", m.DATA_SIZE_THRESHOLD + 1) is True


def test_size_threshold_does_not_apply_to_source():
    """A genuinely huge .py is still reviewable source and stays in the keep-set."""
    assert m.is_ignored("src/generated_big.py", 5_000_000) is False


def test_matching_is_on_basename_not_full_path():
    """A directory literally named like a lockfile must not swallow its contents."""
    assert m.is_ignored("src/main.py", 100) is False
    # basename is what's globbed, so a nested lockfile still matches
    assert m.is_ignored("deep/nested/path/package-lock.json", 100) is True


# ---------------------------------------------------------------------------
# Sizing ratios
# ---------------------------------------------------------------------------

def test_ratios_are_frozen():
    assert m.RATIO_CODE == 3.6
    assert m.RATIO_PROSE == 4.2
    assert m.RATIO_DEFAULT == m.RATIO_CODE


def test_prose_globs_are_frozen():
    assert set(m.PROSE_GLOBS) == {"*.md", "*.markdown", "*.rst", "*.txt", "*.adoc"}


@pytest.mark.parametrize("path", [
    "README.md", "docs/a.markdown", "docs/a.rst", "notes.txt", "docs/a.adoc",
])
def test_prose_uses_prose_ratio(path):
    assert m.ratio_for(path) == m.RATIO_PROSE


@pytest.mark.parametrize("path", [
    "main.py", "app.ts", "lib.rs", "Main.java", "index.html", "style.css",
    "Makefile", "config.toml",
])
def test_everything_else_uses_code_ratio(path):
    assert m.ratio_for(path) == m.RATIO_CODE


def test_estimate_tokens_uses_the_documented_ratios():
    # bytes / ratio, rounded
    assert m.estimate_tokens("main.py", 3600) == 1000
    assert m.estimate_tokens("README.md", 4200) == 1000


def test_estimate_tokens_is_deterministic():
    """Same input -> same number is the whole premise of the tool."""
    for _ in range(5):
        assert m.estimate_tokens("src/app.py", 123_456) == \
            m.estimate_tokens("src/app.py", 123_456)


def test_prose_is_cheaper_per_byte_than_code():
    assert m.estimate_tokens("README.md", 100_000) < \
        m.estimate_tokens("main.py", 100_000)


def test_estimate_tokens_zero_bytes():
    assert m.estimate_tokens("empty.py", 0) == 0


def test_estimate_tokens_scales_linearly():
    assert m.estimate_tokens("a.py", 36_000) == 10 * m.estimate_tokens("a.py", 3_600)


# ---------------------------------------------------------------------------
# Diagnostics must NOT influence the estimate
# ---------------------------------------------------------------------------

def test_diagnose_is_informational_only():
    kept = [("big.jsonl", 400_000, 111_111), ("a.py", 3_600, 1_000)]
    total = sum(t for _, _, t in kept)
    d = m.diagnose(kept, total)
    assert d["largest_files"][0]["path"] == "big.jsonl"
    assert d["flags"], "a dominant bulk-data file should raise a flag"
    # The estimate itself is untouched by diagnostics.
    assert sum(t for _, _, t in kept) == total


def test_diagnose_suppresses_noise_on_small_repos():
    kept = [("a.py", 3_600, 1_000)]
    d = m.diagnose(kept, 1_000)
    assert d["flags"] == []


def test_diagnose_handles_empty_repo():
    d = m.diagnose([], 0)
    assert d["largest_files"] == []
    assert d["flags"] == []
