---
name: repo-scope
description: >-
  Produce a structured, cost-gated review of a GitHub user's public work — yours
  or anyone's. Use when the user says "review github.com/<user>", "review my
  github", "scope out <user>'s repos", or wants an engineer-read of someone's
  public code. Surveys and prices the work BEFORE anything downloads, waits for
  explicit approval, fetches into isolated scratch, synthesizes the review, and
  guarantees cleanup. Never clones before the user approves the cost.
---

# repo-scope

A cost-gated survey → estimate → **approve** → fetch → analyze → cleanup pipeline
for reviewing a GitHub user's public work. The rule layer (deterministic ops) is
four bundled scripts; this skill is the SOP for the gate, the read-order, and the
synthesis (the judgment that can't be made deterministic).

**Scripts live next to this file.** Run them from the skill directory with
`python <script>.py`. Each prints a JSON result to stdout.

## Hard rules (do not deviate)

1. **Never run `fetch.py` before the user has seen the estimate and said go.**
   The script enforces this too — `fetch` refuses without a `confirm_token` that
   matches the exact repo set — but you must also honor it as workflow: present
   the cost, get an explicit yes, *then* fetch.
2. **Cleanup always runs.** After analysis ends — success, failure, or the user
   bailing — run `cleanup.py <scratch>`. If anything went sideways, run
   `cleanup.py --all` to sweep leaked scratch dirs. Never leave a clone on disk.
3. **Read-only.** v1 never writes to GitHub, never pushes, never modifies surveyed
   repos. It only reads public data.

## Workflow

### 1. Survey (no download)
```
python survey.py <user>
```
Lists public, non-fork repos with size, language, recency, stars. Show the user a
compact table. Nothing has hit disk.

### 2. Estimate (no download)
Pass the repos worth considering (default: all, or the user's narrowed set),
ranked by recency/relevance — `estimate.py` keeps them in input order when it
narrows, so order = priority:
```
python estimate.py <user> <user>/<repo> [<user>/<repo> ...] [--budget N]
```
It applies the **frozen** ignore-list and tokens/byte ratios (see methodology.py /
METHODOLOGY.md) and returns a per-repo + total token estimate, a `confirm_token`,
and — if over budget — a `proposed_scope` with its own token.

### 3. Gate (the spend decision)
Present the per-repo and total estimate plainly. Then **wait**.
- If under budget: ask for explicit approval to fetch.
- If `over_budget`: show the `proposed_scope` (which repos it keeps/drops and the
  reduced estimate) and let the user accept it, edit it, or raise `--budget`. Each
  distinct repo set has its own `confirm_token` — use the one for the set the user
  actually approves.
- **If `diagnostics.flagged_repos` is non-empty: surface it before asking.** A flag
  means one or a few large files dominate that repo's estimate — quote the file
  path and its share (from the repo's `flags` / `largest_files`) so the cost is
  explained, not just stated. Then offer the obvious choices: drop that repo from
  the scope, or — if the dominating file is bulk/generated data the ignore-list
  doesn't cover yet — flag it as a candidate for a versioned ignore-list bump
  (see METHODOLOGY.md). Do **not** silently exclude the file from this run; the
  estimate is frozen, and ad-hoc exclusion would break cross-profile comparability.

Do not proceed without a clear yes. Nothing is on disk yet; an abort here costs
nothing.

### 4. Fetch (only after approval)
```
python fetch.py <user> --token <confirm_token> <user>/<repo> [...]
```
Use the `confirm_token` for the **exact** approved set. Shallow-clones into an
isolated scratch dir (system temp). Returns `scratch` and per-repo clone paths +
refs. Record the `scratch` path — you need it for cleanup.

### 5. Analyze (the review — judgment)
For each fetched repo, read in this fixed order (skip what's absent):
1. **README** — stated intent, scope, maturity.
2. **DECISIONS / ARCHITECTURE / DESIGN docs** — depth signal; how they think.
3. **Entry points** — `main`, `index`, `app`, `cmd/`, route/handler roots.
4. **Tests** — presence, coverage breadth, what they bother to test.
5. **Commit-history shape** — `git -C <path> log --oneline -50` and
   `git -C <path> log --format='%ad' --date=short | sort | uniq -c` for cadence.
   (Shallow clone: history is limited; read trajectory from what's available and
   from `pushed_at` across repos.)

Judge, don't just summarize: which repos are deep vs. one-off, reuse vs.
copy-paste, whether tests/docs/decision-logs show care, trajectory over time.

### 6. Output — structured-first, then prose
Produce **both**, structure first so it's diffable across runs and profiles:

- **Structured report** (per the schema in `report_schema.json`): per-repo records
  (what it is, architecture, depth_signal, patterns, quality_read), a cross-repo
  block (recurring architecture, reuse-vs-oneoff, range, trajectory, strengths,
  gaps), and an overall engineer-read.
- **Prose read** rendered from that structure: a tight narrative of what the body
  of work says about the person as an engineer — strengths, gaps, trajectory.

### 7. Cleanup (guaranteed)
```
python cleanup.py <scratch>
```
Run it no matter how step 5/6 ended. If the run was interrupted or you're unsure a
scratch leaked, `python cleanup.py --all`.

## Scope boundaries
**In (v1):** public repos, default branch, the cost gate, fixed-order read +
synthesis, guaranteed cleanup.
**Out (v1):** private repos, PR/issue forensics, commit-by-commit archaeology,
language-specific deep static analysis, any write-back to GitHub.
