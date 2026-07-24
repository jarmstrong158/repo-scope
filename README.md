# repo-scope

**A cost-gated tool that produces a structured engineer-read of a GitHub user's
public work — yours or anyone's — without burning tokens blindly or leaving junk
on disk.**

Point it at a profile. It surveys the repos, estimates the token cost of reviewing
them *before anything downloads*, waits for you to approve the spend, fetches into
an isolated scratch dir, synthesizes the review, and then deletes the scratch
files automatically — on success, failure, or abort.

It's built to run as a [Claude Code](https://docs.claude.com/en/docs/claude-code)
skill: four deterministic Python scripts (the "rule" layer) driven by a skill SOP
(the "judgment" layer).

---

## Table of contents

- [Why this exists](#why-this-exists)
- [How it works](#how-it-works)
- [The cost gate](#the-cost-gate)
- [Install](#install)
- [Usage](#usage)
  - [As a Claude Code skill](#as-a-claude-code-skill)
  - [The scripts directly](#the-scripts-directly)
- [Estimate methodology](#estimate-methodology)
- [Safety guarantees](#safety-guarantees)
- [Design: why a skill, not an MCP](#design-why-a-skill-not-an-mcp)
- [Output](#output)
- [Scope boundaries](#scope-boundaries)
- [Requirements](#requirements)
- [Project layout](#project-layout)
- [Roadmap](#roadmap)

---

## Why this exists

Reviewing someone's GitHub by hand is slow; doing it with an LLM is fast but has
two failure modes that this tool is designed to eliminate:

1. **Blind token burn.** Cloning and reading a profile's repos can cost a lot of
   context tokens, and you usually find that out *after* paying. repo-scope prices
   the work off the GitHub Tree API first — **you see the number before a byte
   hits your disk.**
2. **Leftover junk.** Ad-hoc clones get left in random directories. repo-scope
   clones only into an isolated system-temp scratch dir and guarantees cleanup,
   with a sweep that reclaims anything a crashed run might have leaked.

The result is a review you can run on any profile, with a cost you approve up
front and a disk footprint that returns to zero.

---

## How it works

The pipeline is **survey → estimate → approve → fetch → analyze → cleanup**. The
first three steps cost nothing but a few API calls and touch no disk.

```
1. survey    GitHub API → list public repos (size, language, recency)      no disk
2. estimate  Tree API → frozen ignore-list → per-repo + total token cost   no disk
3. GATE      show the cost, wait for explicit approval                     no disk
4. fetch     (only after approval) shallow-clone keep-set into scratch     → scratch
5. analyze   read in fixed order, synthesize the review                    reads scratch
6. cleanup   delete scratch — always, however step 5 ended                 → zero
```

The split is deliberate. The **review itself is judgment** — deciding what
someone's code says about them as an engineer can't be made deterministic, so it
lives in a skill SOP. Everything *around* it is **deterministic operations** with
a contract worth enforcing, so it lives in scripts:

| Script | Contract | Touches disk? |
|---|---|---|
| `survey.py <user>` | GitHub API → public, non-fork repo metadata | No |
| `estimate.py <user> <repo>…` | Tree API → frozen keep-set → token estimate + `confirm_token` | No |
| `fetch.py <user> --token T <repo>…` | Refuses without a matching token; shallow-clones into scratch | Yes (scratch only) |
| `cleanup.py <scratch>` / `--all` | Windows-robust removal, guarded to temp root + `repo-scope-` marker | Removes scratch |

---

## The cost gate

The one expensive mistake is **cloning before the user agreed to the spend.** As a
prose reminder ("don't clone before confirmation") that's bypassable on a rushed
turn. repo-scope makes it a **structural rule**:

- `estimate.py` mints a `confirm_token` — a hash of
  `(methodology version + user + the exact set of repos)`.
- `fetch.py` recomputes that token from the repos it is about to clone and
  **refuses to run** unless the supplied token matches.

So you **cannot clone a scope you didn't price**, and you cannot reuse a token
from one repo set to fetch a different one. When an estimate comes back over
budget, the proposed narrowed scope carries *its own* token — approving the
smaller scope is a distinct, explicit act.

```text
$ python fetch.py octocat --token scope_WRONG octocat/Hello-World
{"ok": false, "error": "GATE: confirm_token does not match this repo set. ..."}
```

---

## Install

repo-scope is a Claude Code skill. Copy this directory into your skills folder:

**PowerShell (Windows):**
```powershell
Copy-Item -Recurse -Force .\repo-scope $env:USERPROFILE\.claude\skills\repo-scope
```

**bash (macOS/Linux):**
```bash
cp -r ./repo-scope ~/.claude/skills/repo-scope
```

Then invoke it from Claude Code with natural language — see below.

> **Note — the installed skill is a COPY, and copies drift.** `cp -r` / `Copy-Item`
> snapshots the repo; the installed skill does not track later commits. Because the
> whole point of this tool is that an estimate means the *same thing* every run, a
> stale copy is a real hazard: it can price a profile under an older ignore-list and
> mint a `confirm_token` under an older `METHODOLOGY_VERSION`. **Re-run the copy after
> every methodology change**, or symlink instead so there is one source of truth:
>
> ```powershell
> # PowerShell, as Administrator (or with Developer Mode enabled)
> New-Item -ItemType SymbolicLink -Path $env:USERPROFILE\.claude\skills\repo-scope -Target (Resolve-Path .)
> ```
> ```bash
> ln -s "$(pwd)" ~/.claude/skills/repo-scope
> ```
>
> To check an existing install for drift:
> ```bash
> diff -r --exclude=.git --exclude=__pycache__ . ~/.claude/skills/repo-scope
> ```

---

## Usage

### As a Claude Code skill

Just ask:

> **review github.com/torvalds**
> **review my github**
> **scope out octocat's repos**

Claude runs the pipeline, shows you the survey table and the cost estimate, waits
for your go, then produces the review and cleans up. You never touch the scripts.

### The scripts directly

Every script prints a JSON result to stdout. You can drive the pipeline by hand:

**1. Survey** — list public, non-fork repos (no download):
```bash
python survey.py octocat
```
```json
{ "ok": true, "user": "octocat", "count": 6,
  "repos": [ { "full_name": "octocat/Hello-World", "language": null,
               "size_kb": 1, "default_branch": "master",
               "pushed_at": "2024-...", "stars": 2400, "archived": false } ] }
```

**2. Estimate** — price the keep-set (no download). Pass repos ranked by
recency/relevance; if it narrows, it keeps them in that order:
```bash
python estimate.py octocat octocat/Hello-World octocat/Spoon-Knife --budget 150000
```
```json
{ "ok": true, "methodology_version": "1", "budget": 150000,
  "per_repo": [ { "full_name": "octocat/Hello-World", "kept_files": 1,
                  "kept_bytes": 13, "est_tokens": 4, "default_branch": "master" } ],
  "total_est_tokens": 364, "over_budget": false,
  "confirm_token": "scope_b42aa14cdd7dbbe5", "proposed_scope": null }
```
If `over_budget` is true, a `proposed_scope` block appears with the kept/dropped
repos, the reduced estimate, and its own `confirm_token`.

**3. Fetch** — clone the approved set into scratch (requires the matching token):
```bash
python fetch.py octocat --token scope_b42aa14cdd7dbbe5 octocat/Hello-World
```
```json
{ "ok": true, "scratch": "/tmp/repo-scope-ab12cd34",
  "repos": [ { "full_name": "octocat/Hello-World",
               "path": "/tmp/repo-scope-ab12cd34/octocat__Hello-World",
               "ref": "7fd1a60b..." } ] }
```

**4. Cleanup** — remove the scratch (run it no matter what):
```bash
python cleanup.py /tmp/repo-scope-ab12cd34   # one scratch dir
python cleanup.py --all                       # sweep any leaked scratch dirs
```

---

## Estimate methodology

The estimate doesn't need to be *perfect* — it needs to be **the same rule every
time**, so a number on one profile means the same thing as a number on another.
The rule is frozen in [`methodology.py`](methodology.py) and documented in
[`METHODOLOGY.md`](METHODOLOGY.md). Changing it is a **versioned** decision: bump
`METHODOLOGY_VERSION` (which is baked into the gate token) and add a changelog
entry.

In short:

1. **Enumerate** via the Tree API (`recursive=1`), reading blob sizes. No clone.
2. **Drop the frozen ignore-list** — `.git`, `node_modules`, `vendor`,
   `dist`/`build`/`out`/`target`, lockfiles, minified/generated files,
   binaries/media/archives, and bulk data files over 200 KB.
3. **Keep** source, README/docs, config, tests.
4. **Size it:** `est_tokens ≈ bytes / ratio` — **3.6** chars/token for code,
   **4.2** for prose. Coarse on purpose: two buckets, not per-extension false
   precision.
5. **Over budget** (default **150,000** tokens): return a proposed narrowed scope
   rather than a wall. The gate makes the final call.

The estimate measures **read-tokens** (the real spend of reading the keep-set into
context), not download bytes — `fetch` may shallow-clone slightly more, but
analysis reads only the keep-set.

---

## Safety guarantees

- **Scratch isolation** — clones land *only* in a system-temp directory named
  `repo-scope-*`, never in a project tree.
- **Guaranteed cleanup** — `fetch` removes its own partial scratch if a clone
  fails mid-run; `cleanup --all` sweeps any leak on the next invocation. Removal
  clears read-only `.git` files (a real Windows gotcha — `shutil.rmtree`'s
  `ignore_errors` silently leaves them) and **verifies the directory is gone**, so
  cleanup can never falsely report success.
- **Guard against deleting the wrong thing** — `cleanup` refuses any path that
  isn't under the system temp root *and* doesn't carry the `repo-scope-` marker.
- **Read-only** — v1 never writes to GitHub, never pushes, never modifies surveyed
  repos.

---

## Design: why a skill, not an MCP

The packaging fork is: *where do you call this from?* repo-scope ships as bundled
scripts + a skill rather than a hosted MCP, on purpose — not just for cost, but
because the tool is **architecturally local**:

- Its core step is **read the keep-set with native file tools, lazily, only what's
  needed.** A hosted MCP would clone server-side and have to stream file contents
  back through tool results — the exact eager token-burn this tool exists to
  prevent — or build a filesystem bridge back to the model.
- The scratch-isolation and same-process cleanup guarantees are **local concepts.**
  Server-side they become someone else's housekeeping.
- The cost gate is **just as hard in a script as in an MCP**, because it lives in
  the script *contract* (estimate mints the receipt, fetch refuses without it), not
  in prose discretion. You don't need a server to make it structural.

The only thing an MCP buys is no-terminal reach — and a 40k-token engineer-review
isn't really consumed on a phone. If that reach ever matters, the clean move is to
expose **only `survey` + `estimate`** (the genuinely portable cost-preview slice)
as a thin read-only MCP, and keep the local skill as the home. The rule layer stays
identical either way.

---

## Output

The review is emitted **structured-first**, then rendered as prose:

- **Structured report** (schema in [`report_schema.json`](report_schema.json)) —
  per-repo records (what it is, architecture, depth signal, notable patterns,
  quality read, category), a cross-repo block (recurring architecture, reuse vs.
  one-off, range, trajectory, strengths, gaps), and an overall engineer-read. This
  is diffable across re-runs and comparable across profiles.
- **Prose read** rendered from that structure — a tight narrative of what the body
  of work says about the person as an engineer.

During analysis, each repo is read in a fixed order: **README → DECISIONS/
ARCHITECTURE docs → entry points → tests → commit-history shape.**

---

## Scope boundaries

**In (v1):** public repos · default branch · cost-gated
survey→estimate→approve→fetch · fixed-order read + synthesis · guaranteed cleanup.

**Out (v1):** private repos (needs auth) · deep PR/issue-history forensics ·
commit-by-commit archaeology · language-specific deep static analysis · any
write-back to GitHub.

---

## Requirements

- **Python 3.12+**
- **git**
- **gh** (optional but recommended) — an authenticated GitHub CLI raises API rate
  limits and is used automatically when present. Without it, repo-scope falls back
  to unauthenticated requests (60/hour).

---

## Project layout

```
repo-scope/
├── SKILL.md            # the skill SOP (gate, read-order, synthesis) — Claude reads this
├── methodology.py      # FROZEN ignore-list, ratios, budget — the consistency spine
├── lib.py              # GitHub API, scratch isolation, confirm-token, robust removal
├── survey.py           # rule: list repos (no clone)
├── estimate.py         # rule: token estimate + confirm-token (no clone)
├── fetch.py            # rule + gate: token-checked shallow clone into scratch
├── cleanup.py          # safety rule: guarded, verified scratch removal
├── report_schema.json  # JSON schema for the structured review
├── METHODOLOGY.md      # human-readable mirror of the frozen rule
└── README.md
```

---

## Roadmap

- Sparse-checkout of the keep-set in `fetch` (currently a shallow full clone;
  bandwidth-only, doesn't affect the token estimate).
- Optional inclusion of forks in `survey` (skipped by default in v1).
- A thin `survey` + `estimate` read-only MCP for no-terminal cost previews.
- Per-language ratio table behind a methodology version bump, if estimates need to
  be tighter.

---

## License

MIT.
