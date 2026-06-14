# Estimate methodology (FROZEN — v1)

The estimate doesn't need to be *perfect*. It needs to be **the same rule every
time**, so a number on one profile means the same thing as a number on another.
The single source of truth is [`methodology.py`](methodology.py); this file is the
human-readable mirror. **Changing the rule is a versioned decision**, not a per-run
tweak: bump `METHODOLOGY_VERSION` and add a changelog entry below.

The methodology version is mixed into the `confirm_token`, so an estimate produced
under one version cannot authorize a fetch under another.

## The rule

1. **Enumerate** with the GitHub Tree API (`?recursive=1`), reading blob sizes.
   **No clone.**
2. **Apply the frozen ignore-list** — drop it from the count and from later reads:
   - **Dirs:** `.git`, `node_modules`, `vendor`, `dist`, `build`, `out`, `target`,
     `.next`, `.nuxt`, `.venv`/`venv`, `__pycache__`, `.tox`, `.gradle`, `.idea`,
     `.vscode`, `coverage`, `.pytest_cache`, `.mypy_cache`, `Pods`.
   - **Lockfiles:** `package-lock.json`, `yarn.lock`, `pnpm-lock.yaml`,
     `poetry.lock`, `Cargo.lock`, `Gemfile.lock`, `composer.lock`, `go.sum`.
   - **Minified/generated:** `*.min.js`, `*.min.css`, `*.map`, `*.bundle.js`.
   - **Binaries/media/archives:** images, av, fonts, archives, compiled objects,
     databases (full list in `methodology.py`).
   - **Bulk data:** `*.json/jsonl/ndjson/csv/tsv/xml/yaml/yml` **over 200 KB**
     (`*.jsonl`/`*.ndjson` are the common ML training/eval dataset formats).
3. **Keep-set** = everything else: source, README/docs, config, tests.
4. **Size it:** `est_tokens ≈ bytes / ratio`, summed over the keep-set.
   - Code: **3.6** chars/token.
   - Prose (`*.md/markdown/rst/txt/adoc`): **4.2** chars/token.
   - Coarse on purpose — two buckets, not per-extension false precision.
5. **Report** per-repo and total token estimates.
6. **Over budget** (default **150,000** tokens): return a `proposed_scope` that
   keeps repos in caller-supplied order (= priority) until it fits, never fewer
   than one. The gate — not the script — makes the final call.

## Why these choices

- **Tree API over clone:** the user sees the price *before* a byte lands on their
  machine. An abort at the gate leaves zero footprint.
- **Read-tokens, not download-bytes:** the estimate measures what it will cost to
  *read the keep-set into context*, which is the real spend. `fetch` may shallow-
  clone slightly more (it pulls whole repos), but analysis reads only the keep-set.

## Changelog

- **v2** — add `*.jsonl` and `*.ndjson` to the size-thresholded bulk-data list.
  Large fine-tuning datasets (e.g. `finetune/dataset.jsonl`) were dominating
  estimates — in one repo, 95% of a 2.15M-token estimate was two `.jsonl`
  datasets rather than reviewable source.
- **v1** — initial frozen methodology.
