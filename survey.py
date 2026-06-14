"""
survey(user) — RULE. GitHub API -> public repo metadata. NO CLONE.

Usage:  python survey.py <user>
Output: JSON { ok, user, count, repos: [ {full_name, name, size_kb, language,
              default_branch, pushed_at, stars, forks, archived, fork} ] }

Deterministic: identical output for identical input (modulo upstream changes).
"""

from __future__ import annotations

import sys

from lib import emit, gh_api, _die


def survey(user: str) -> dict:
    raw = gh_api(f"users/{user}/repos?per_page=100&type=owner&sort=pushed")
    if isinstance(raw, dict) and raw.get("message"):
        _die(f"GitHub: {raw['message']}")
    repos = []
    for r in raw:
        if r.get("fork"):
            # v1: skip forks — they dilute a read of the person's own work.
            continue
        repos.append({
            "full_name": r["full_name"],
            "name": r["name"],
            "size_kb": r.get("size", 0),
            "language": r.get("language"),
            "default_branch": r.get("default_branch", "main"),
            "pushed_at": r.get("pushed_at"),
            "stars": r.get("stargazers_count", 0),
            "forks": r.get("forks_count", 0),
            "archived": r.get("archived", False),
        })
    repos.sort(key=lambda x: x["pushed_at"] or "", reverse=True)
    return {"ok": True, "user": user, "count": len(repos), "repos": repos}


if __name__ == "__main__":
    if len(sys.argv) != 2:
        _die("usage: python survey.py <user>")
    emit(survey(sys.argv[1]))
