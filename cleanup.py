"""
cleanup(scratch) — SAFETY RULE. Removes a scratch dir, with a guard that refuses
anything that is not a repo-scope scratch dir under the system temp root.

Usage:
  python cleanup.py <scratch_path>     # remove one scratch dir
  python cleanup.py --all              # sweep ALL leaked repo-scope scratch dirs

The --all sweep is the net: even if a run aborts between fetch and cleanup, the
next invocation reclaims the leaked dir. Because the guard (lib.assert_is_scratch)
ties removal to the temp root + 'repo-scope-' marker, cleanup can never touch a
real directory.
"""

from __future__ import annotations

import os
import sys
import tempfile

from lib import emit, assert_is_scratch, robust_rmtree, SCRATCH_PREFIX, _die


def cleanup_one(path: str) -> dict:
    assert_is_scratch(path)
    existed = os.path.isdir(path)
    robust_rmtree(path)
    return {"removed": path, "existed": existed}


def cleanup_all() -> dict:
    tmp = tempfile.gettempdir()
    removed = []
    for name in os.listdir(tmp):
        if name.startswith(SCRATCH_PREFIX):
            p = os.path.join(tmp, name)
            if os.path.isdir(p):
                assert_is_scratch(p)
                robust_rmtree(p)
                removed.append(p)
    return {"removed": removed, "count": len(removed)}


if __name__ == "__main__":
    args = sys.argv[1:]
    if len(args) != 1:
        _die("usage: python cleanup.py <scratch_path> | --all")
    if args[0] == "--all":
        emit({"ok": True, **cleanup_all()})
    else:
        emit({"ok": True, **cleanup_one(args[0])})
