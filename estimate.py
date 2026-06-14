"""
estimate(user, repos) — RULE. Tree API -> frozen keep-set -> token estimate.
NO CLONE. Mints the confirmation token that fetch.py requires.

Usage:
  python estimate.py <user> <repo_full_name> [<repo_full_name> ...]
                     [--budget N]

Output: JSON {
  ok, user, methodology_version, budget,
  per_repo: [ {full_name, kept_files, kept_bytes, est_tokens, default_branch} ],
  total_est_tokens, over_budget,
  confirm_token,                # receipt for THIS exact repo set
  proposed_scope: {...} | null  # present only when over_budget
}

The estimate is intentionally a fixed rule, not a per-run vibe: same input -> same
number, so estimates are comparable across profiles. See methodology.py.
"""

from __future__ import annotations

import sys

from lib import emit, gh_api, scope_token, _die
from methodology import (
    METHODOLOGY_VERSION, DEFAULT_BUDGET, is_ignored, estimate_tokens, diagnose,
)


def _default_branch(full_name: str) -> str:
    info = gh_api(f"repos/{full_name}")
    if isinstance(info, dict) and info.get("message"):
        _die(f"GitHub: {info['message']} ({full_name})")
    return info.get("default_branch", "main")


def estimate_repo(full_name: str) -> dict:
    branch = _default_branch(full_name)
    tree = gh_api(f"repos/{full_name}/git/trees/{branch}?recursive=1")
    if isinstance(tree, dict) and tree.get("message"):
        _die(f"GitHub: {tree['message']} ({full_name})")
    truncated = bool(tree.get("truncated"))
    kept: list[tuple[str, int, int]] = []
    for node in tree.get("tree", []):
        if node.get("type") != "blob":
            continue
        path = node["path"]
        size = node.get("size", 0)
        if is_ignored(path, size):
            continue
        kept.append((path, size, estimate_tokens(path, size)))
    est_tokens = sum(t for _, _, t in kept)
    diag = diagnose(kept, est_tokens)
    return {
        "full_name": full_name,
        "default_branch": branch,
        "kept_files": len(kept),
        "kept_bytes": sum(b for _, b, _ in kept),
        "est_tokens": est_tokens,
        "tree_truncated": truncated,
        "largest_files": diag["largest_files"],
        "flags": diag["flags"],
    }


def estimate(user: str, repos: list[str], budget: int) -> dict:
    per_repo = [estimate_repo(r) for r in repos]
    total = sum(r["est_tokens"] for r in per_repo)
    over = total > budget

    proposed = None
    if over:
        # Deterministic narrowing: keep repos in input order (caller passes them
        # ranked by recency/relevance) until we fit under budget; always keep >=1.
        chosen: list[dict] = []
        running = 0
        for r in per_repo:
            if chosen and running + r["est_tokens"] > budget:
                continue
            chosen.append(r)
            running += r["est_tokens"]
        chosen_names = [r["full_name"] for r in chosen]
        proposed = {
            "repos": chosen_names,
            "dropped": [r["full_name"] for r in per_repo if r["full_name"] not in chosen_names],
            "est_tokens": running,
            "confirm_token": scope_token(user, chosen_names),
        }

    # Roll repo-level flags up so the gate can surface "why expensive" without
    # re-scanning. Diagnostic only — does not affect the estimate or the token.
    flagged = [
        {"full_name": r["full_name"], "flags": r["flags"]}
        for r in per_repo if r["flags"]
    ]

    return {
        "ok": True,
        "user": user,
        "methodology_version": METHODOLOGY_VERSION,
        "budget": budget,
        "per_repo": per_repo,
        "total_est_tokens": total,
        "over_budget": over,
        "confirm_token": scope_token(user, repos),
        "proposed_scope": proposed,
        "diagnostics": {"flagged_repos": flagged},
    }


if __name__ == "__main__":
    args = sys.argv[1:]
    if len(args) < 2:
        _die("usage: python estimate.py <user> <repo_full_name> [...] [--budget N]")
    budget = DEFAULT_BUDGET
    if "--budget" in args:
        i = args.index("--budget")
        try:
            budget = int(args[i + 1])
        except (IndexError, ValueError):
            _die("--budget needs an integer")
        args = args[:i] + args[i + 2:]
    user = args[0]
    repos = args[1:]
    if not repos:
        _die("no repos given")
    emit(estimate(user, repos, budget))
