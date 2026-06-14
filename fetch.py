"""
fetch(user, repos, token) — RULE + GATE. Refuses to clone unless the supplied
confirm_token matches the EXACT repo set (proving an estimate was produced and
shown for this scope). Shallow-clones the keep-set into an isolated scratch dir.

Usage:
  python fetch.py <user> --token <confirm_token> <repo_full_name> [...]

Output: JSON { ok, scratch, repos: [ {full_name, path, ref} ], manifest }

Safety:
  * Clones ONLY into a system-temp scratch dir (lib.new_scratch), never a project tree.
  * If any clone fails, the partial scratch is removed before exiting (try/finally).
  * Cleanup of the successful scratch is the caller's responsibility via cleanup.py,
    which also sweeps leaked scratch dirs as a net.
"""

from __future__ import annotations

import os
import subprocess
import sys

from lib import emit, new_scratch, robust_rmtree, scope_token, _die


def _clone_one(full_name: str, dest: str) -> dict:
    url = f"https://github.com/{full_name}.git"
    subprocess.run(
        ["git", "clone", "--depth", "1", "--single-branch", url, dest],
        capture_output=True, text=True, check=True,
    )
    # Resolve the cloned ref for provenance.
    ref = subprocess.run(
        ["git", "-C", dest, "rev-parse", "HEAD"],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    return {"full_name": full_name, "path": dest, "ref": ref}


def fetch(user: str, repos: list[str], token: str) -> dict:
    expected = scope_token(user, repos)
    if token != expected:
        _die(
            "GATE: confirm_token does not match this repo set. "
            "Run estimate.py for these exact repos and pass its confirm_token. "
            "fetch will not clone an unpriced scope."
        )

    scratch = new_scratch()
    try:
        cloned = []
        for full_name in repos:
            dest = os.path.join(scratch, full_name.replace("/", "__"))
            try:
                cloned.append(_clone_one(full_name, dest))
            except subprocess.CalledProcessError as e:
                _die(f"clone failed for {full_name}: {e.stderr.strip() or e}")
        return {"ok": True, "scratch": scratch, "repos": cloned}
    except BaseException:
        # Any failure or interrupt: do not leak a partial scratch.
        robust_rmtree(scratch)
        raise


if __name__ == "__main__":
    args = sys.argv[1:]
    if "--token" not in args or len(args) < 4:
        _die("usage: python fetch.py <user> --token <confirm_token> <repo_full_name> [...]")
    i = args.index("--token")
    token = args[i + 1] if i + 1 < len(args) else ""
    rest = args[:i] + args[i + 2:]
    user = rest[0]
    repos = rest[1:]
    if not repos:
        _die("no repos given")
    emit(fetch(user, repos, token))
