"""The confirm_token gate — the load-bearing safety property of this repo.

METHODOLOGY.md states the contract in one sentence:

    "The methodology version is mixed into the `confirm_token`, so an estimate
     produced under one version cannot authorize a fetch under another."

and lib.scope_token's docstring states the other half:

    "You cannot fetch a scope you did not price."

Both are *claims about behaviour*, and until this file existed nothing checked
either one. The failure mode is silent and total: if the token stopped binding
METHODOLOGY_VERSION, a stale estimate priced under the old ignore-list would
still open the gate, and `fetch` would clone a scope the user was never shown a
price for. Nothing would raise; the tool would simply stop being what it claims.

These tests pin both halves of the binding (version AND exact repo set), and
then drive fetch.fetch() itself so the assertion is about the real gate rather
than a re-implementation of it.
"""

import pytest

import fetch
import lib
import methodology as m

USER = "octocat"
REPOS = ["octocat/alpha", "octocat/beta"]


@pytest.fixture
def no_disk(monkeypatch):
    """Sever fetch from the disk and the network, and record what it TRIED to do.

    Every rejection test below uses this. Without it a 'rejected' fetch could
    pass for entirely the wrong reason: if the gate were deleted, fetch would
    fall through to a real `git clone`, that clone would fail, and _die would
    still raise SystemExit(1) — a green test over a wide-open gate. Asserting
    `no_disk.touched == []` makes the test about the GATE, not about whether a
    network call happened to fail.
    """

    class Recorder:
        def __init__(self):
            self.touched = []

    rec = Recorder()
    monkeypatch.setattr(fetch, "new_scratch",
                        lambda: rec.touched.append("new_scratch") or "/tmp/repo-scope-test")
    monkeypatch.setattr(fetch, "_clone_one",
                        lambda full_name, dest: rec.touched.append(f"clone:{full_name}")
                        or {"full_name": full_name, "path": dest, "ref": "deadbeef"})
    monkeypatch.setattr(fetch, "robust_rmtree", lambda p: rec.touched.append("rmtree"))
    return rec


# ---------------------------------------------------------------------------
# Shape
# ---------------------------------------------------------------------------

def test_token_has_the_documented_shape():
    tok = lib.scope_token(USER, REPOS)
    assert tok.startswith("scope_")
    assert len(tok) == len("scope_") + 16


def test_token_is_deterministic():
    assert lib.scope_token(USER, REPOS) == lib.scope_token(USER, REPOS)


def test_token_is_order_independent():
    """The token binds the SET of repos; input order is priority, not identity."""
    assert lib.scope_token(USER, ["b/two", "a/one"]) == \
        lib.scope_token(USER, ["a/one", "b/two"])


# ---------------------------------------------------------------------------
# THE HEADLINE INVARIANT: the token binds METHODOLOGY_VERSION
# ---------------------------------------------------------------------------

def test_token_changes_when_methodology_version_changes(monkeypatch):
    """An estimate priced under v2 must NOT authorize a fetch under v3.

    This is the single most important assertion in the repo. The ignore-list and
    the ratios are what a version number stands for: if they change, every
    estimate ever produced means something different. Binding the version into
    the token is what stops a pre-change receipt from opening the post-change
    gate.
    """
    under_v2 = lib.scope_token(USER, REPOS)

    monkeypatch.setattr(lib, "METHODOLOGY_VERSION", "3")
    under_v3 = lib.scope_token(USER, REPOS)

    assert under_v2 != under_v3, (
        "confirm_token did not change when METHODOLOGY_VERSION changed. The "
        "gate no longer binds the methodology: an estimate produced under one "
        "ruleset would authorize a fetch under another."
    )


def test_fetch_rejects_a_token_minted_under_a_different_version(monkeypatch, no_disk):
    """End-to-end: mint under v2, bump the version, present it to the gate."""
    stale_token = lib.scope_token(USER, REPOS)

    # The methodology is re-versioned (e.g. the ignore-list gained *.jsonl).
    monkeypatch.setattr(lib, "METHODOLOGY_VERSION", "3")

    with pytest.raises(SystemExit) as exc:
        fetch.fetch(USER, REPOS, stale_token)
    assert exc.value.code == 1
    assert no_disk.touched == [], "refused fetch must not touch the disk"


def test_the_version_is_actually_read_from_the_methodology_module():
    """Guard against the binding being hardcoded rather than sourced."""
    assert lib.METHODOLOGY_VERSION == m.METHODOLOGY_VERSION
    assert m.METHODOLOGY_VERSION in ("2",)  # frozen; see test_methodology_frozen


def test_version_is_a_distinct_field_not_string_concatenation_collision():
    """`v|user|repos` must not collide with a user literally named like a version."""
    monkeypatch_free = lib.scope_token("2|octocat", ["a/b"])
    assert monkeypatch_free != lib.scope_token("octocat", ["a/b"])


# ---------------------------------------------------------------------------
# The token binds the EXACT repo set
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("other_repos", [
    ["octocat/alpha"],                                   # a subset
    ["octocat/alpha", "octocat/beta", "octocat/gamma"],  # a superset
    ["octocat/alpha", "octocat/GAMMA"],                  # a swap
    [],                                                  # empty
])
def test_token_differs_for_a_different_repo_set(other_repos):
    assert lib.scope_token(USER, REPOS) != lib.scope_token(USER, other_repos)


def test_token_differs_for_a_different_user():
    assert lib.scope_token(USER, REPOS) != lib.scope_token("someone-else", REPOS)


@pytest.mark.parametrize("attack", [
    ["octocat/alpha"],                                   # price 2, fetch 1
    ["octocat/alpha", "octocat/beta", "octocat/gamma"],  # price 2, fetch 3
])
def test_fetch_rejects_a_token_minted_for_a_different_repo_set(attack, no_disk):
    """The escalation this gate exists to stop: price a cheap scope, then try to
    clone a bigger one with the cheap scope's receipt."""
    cheap_token = lib.scope_token(USER, REPOS)
    with pytest.raises(SystemExit) as exc:
        fetch.fetch(USER, attack, cheap_token)
    assert exc.value.code == 1
    assert no_disk.touched == [], "refused fetch must not touch the disk"


def test_fetch_rejects_a_token_minted_for_a_different_user(no_disk):
    tok = lib.scope_token(USER, REPOS)
    with pytest.raises(SystemExit) as exc:
        fetch.fetch("someone-else", REPOS, tok)
    assert exc.value.code == 1
    assert no_disk.touched == [], "refused fetch must not touch the disk"


@pytest.mark.parametrize("bogus", ["", "scope_0000000000000000", "not-a-token", None])
def test_fetch_rejects_garbage_tokens(bogus, no_disk):
    with pytest.raises(SystemExit):
        fetch.fetch(USER, REPOS, bogus)
    assert no_disk.touched == [], "refused fetch must not touch the disk"


def test_fetch_refuses_before_creating_any_scratch(no_disk):
    """A rejected fetch must leave ZERO disk footprint — the repo's whole claim.
    If the gate ran after new_scratch(), a refused fetch would still litter."""
    with pytest.raises(SystemExit):
        fetch.fetch(USER, REPOS, "wrong-token")

    assert no_disk.touched == [], (
        "fetch touched the disk before validating the confirm_token; a refused "
        "fetch must not create a scratch dir or start a clone"
    )


# ---------------------------------------------------------------------------
# The happy path still opens (a gate that never opens is not a gate)
# ---------------------------------------------------------------------------

def test_a_matching_token_is_accepted_and_reaches_the_clone(monkeypatch):
    cloned = []
    monkeypatch.setattr(fetch, "new_scratch", lambda: "/tmp/repo-scope-test")
    monkeypatch.setattr(
        fetch, "_clone_one",
        lambda full_name, dest: cloned.append(full_name)
        or {"full_name": full_name, "path": dest, "ref": "deadbeef"},
    )

    good = lib.scope_token(USER, REPOS)
    result = fetch.fetch(USER, REPOS, good)

    assert result["ok"] is True
    assert cloned == REPOS


def test_estimate_mints_a_token_the_gate_accepts(monkeypatch):
    """estimate.py's confirm_token must be exactly what fetch.py recomputes —
    if these two ever drift apart the tool deadlocks (or worse, opens wide)."""
    import estimate as e

    monkeypatch.setattr(e, "estimate_repo", lambda full_name: {
        "full_name": full_name, "default_branch": "main", "kept_files": 1,
        "kept_bytes": 100, "est_tokens": 10, "tree_truncated": False,
        "largest_files": [], "flags": [],
    })

    out = e.estimate(USER, REPOS, budget=1_000_000)
    assert out["methodology_version"] == m.METHODOLOGY_VERSION

    monkeypatch.setattr(fetch, "new_scratch", lambda: "/tmp/repo-scope-test")
    monkeypatch.setattr(fetch, "_clone_one", lambda full_name, dest: {
        "full_name": full_name, "path": dest, "ref": "deadbeef"})

    assert fetch.fetch(USER, REPOS, out["confirm_token"])["ok"] is True


def test_narrowed_proposed_scope_carries_its_own_valid_token(monkeypatch):
    """When over budget, estimate proposes a SMALLER scope. That proposal's token
    must authorize exactly the narrowed set — and NOT the original full set."""
    import estimate as e

    sizes = {"octocat/alpha": 100_000, "octocat/beta": 900_000}
    monkeypatch.setattr(e, "estimate_repo", lambda full_name: {
        "full_name": full_name, "default_branch": "main", "kept_files": 1,
        "kept_bytes": sizes[full_name], "est_tokens": sizes[full_name],
        "tree_truncated": False, "largest_files": [], "flags": [],
    })

    out = e.estimate(USER, REPOS, budget=150_000)
    assert out["over_budget"] is True
    proposed = out["proposed_scope"]
    assert proposed["repos"] == ["octocat/alpha"]

    monkeypatch.setattr(fetch, "new_scratch", lambda: "/tmp/repo-scope-test")
    monkeypatch.setattr(fetch, "_clone_one", lambda full_name, dest: {
        "full_name": full_name, "path": dest, "ref": "deadbeef"})

    # Opens the narrowed scope...
    assert fetch.fetch(USER, proposed["repos"], proposed["confirm_token"])["ok"] is True

    # ...and does NOT open the full scope it was narrowed from.
    with pytest.raises(SystemExit):
        fetch.fetch(USER, REPOS, proposed["confirm_token"])


# ---------------------------------------------------------------------------
# Scratch containment (the "zero disk footprint" claim)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("path", [
    "C:\\Users\\jarms\\repos",
    "/home/user/projects",
    "/",
])
def test_assert_is_scratch_refuses_paths_outside_temp(path):
    with pytest.raises(SystemExit):
        lib.assert_is_scratch(path)


def test_assert_is_scratch_refuses_temp_paths_without_the_marker(tmp_path):
    import tempfile
    import os
    unmarked = os.path.join(tempfile.gettempdir(), "some-other-tool-dir")
    with pytest.raises(SystemExit):
        lib.assert_is_scratch(unmarked)


def test_assert_is_scratch_accepts_a_real_scratch_dir():
    scratch = lib.new_scratch()
    try:
        lib.assert_is_scratch(scratch)  # must not raise
        assert lib.SCRATCH_PREFIX in scratch
    finally:
        lib.robust_rmtree(scratch)


def test_robust_rmtree_actually_removes():
    scratch = lib.new_scratch()
    import os
    with open(os.path.join(scratch, "f.txt"), "w") as fh:
        fh.write("x")
    lib.robust_rmtree(scratch)
    assert not os.path.exists(scratch)
