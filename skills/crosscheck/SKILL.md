---
name: crosscheck
description: Use when an AI wrote a data analysis (report + data files) and you want an independent check. Covers writing a checkable pack as the producer, and getting a second model (for example Codex through codex-plugin-cc) to review the pack as the reviewer. Use it for "check this report", "have Codex review this analysis", "write claims.json", "cross-check my figures".
license: MIT
---

# crosscheck

Two jobs: **produce a pack** that a program can check, and **get a second model to review
that pack**. Everything in this skill is usage instructions; v0.1 of this repository calls
no model and stores no key.

Read first: `docs/PROTOCOL.md` (roles, verdicts, the six primitives).
Coding agents working inside this repository should also read `AGENTS.md`.
Read when acting as producer: `prompts/producer.md`.
Read when acting as reviewer: `prompts/reviewer.md`.

## 1. Producer (Claude Code or any agent)

1. Write the pack exactly as `prompts/producer.md` describes: `report.md`, `claims.json`,
   `manifest.json`, `data/*.csv`. One claim per checkable sentence, `expected` taken from
   the data, `locator` pointing at the sentence's line.
2. Run the two programs on it:

   ```bash
   python3 -m crosscheck verify <pack_dir> --out verify_report.json
   python3 -m crosscheck heuristic-baseline <pack_dir> --out heuristic_report.json
   ```

3. Read the output line by line. `REFUTED` → fix the report or the claim, not the
   tolerance. `UNVERIFIABLE` → usually the quote was edited after the claim was written.
   `INVALID` → malformed claim. `heuristic-baseline` `error` → the direction word in the
   sentence does not match the sign of the value; `warn` → a causal word on a line that
   only shows an association.
4. Do not weaken a claim to make the checker pass. A claim that stays `UNVERIFIABLE` is
   honest; a claim tuned until it is `VERIFIED` is not a check.

## 2. Reviewer (a second model, e.g. Codex via codex-plugin-cc)

The reviewer must be a different model session from the producer. It reads the pack and
the two reports, and writes one JSON object that conforms to
`schemas/review_report.schema.json`.

### Run it through the plugin

From Claude Code, with the plugin installed and signed in (it needs Node.js ≥ 18.18 and a
ChatGPT subscription or an OpenAI API key; crosscheck itself never sees the key):

```
/codex:adversarial-review [--wait|--background] [--base <ref>] [--scope auto|working-tree|branch] [focus text]
```

- `--scope auto` picks the target from git status, `--scope working-tree` reviews the
  working tree (untracked files count as reviewable), `--scope branch --base <ref>`
  reviews a branch against a base ref.
- The underlying entry point is
  `node "${CLAUDE_PLUGIN_ROOT}/scripts/codex-companion.mjs" adversarial-review "$ARGUMENTS"`.
- Without `--json` the command prints rendered text. With `--json` it prints
  `{status, threadId, rawOutput, touchedFiles, reasoningSummary}`; save `rawOutput` to a
  file and treat that file as the reviewer's answer.
- A pack is not a diff. To have the reviewer write its own file (for example a review
  report next to the pack) use `/codex:rescue`, which goes through `task` and accepts
  `--write`, `--prompt-file <file>` and `--json`.

Then give the reviewer the contract: pass `prompts/reviewer.md` as the prompt (or as
`--prompt-file`), point it at the pack directory, `verify_report.json` and
`heuristic_report.json`, and require JSON-only output.

We have not run the plugin headless; treat the `--json` shape above as what the plugin's
source documents, not as a tested guarantee.

### Check the answer

```bash
python3 -c "import json; from crosscheck.minischema import validate; e=validate(json.load(open('review_report.json')), json.load(open('schemas/review_report.schema.json'))); print(e or 'valid')"
```

Run it from the repository root (or from an installed `crosscheck`). An invalid report is
not a review. Ask again once; if it is still invalid, say so and stop — do not repair the
model's answer by hand and present it as its finding.

### Record it

Once the report is valid, append it to the ledger (the command refuses to write anything
when the report does not conform):

```bash
python3 -m crosscheck ledger append review_report.json --pack <pack_dir> --ledger ledger.jsonl
python3 -m crosscheck ledger verify ledger.jsonl
```

### Score it against the benchmark

When the pack is one of the benchmark's implanted packs, score the reviewer's reports with
the truth file of that run (no model is called; the reports must already exist):

```bash
python3 -m crosscheck score-review review_reports.json --truth .cache/bench_out/truth.json
```

A report is matched to its case by `pack_sha256`, and a catch is credited only when a
`refuted` or `unverifiable` finding names the implanted `claim_id` or report `line`. A
finding with neither is never credited, so give every finding a claim id or a `line`.

### Audit before you act

The reviewer is a peer, not an authority. Go through its findings one by one and put each
in exactly one bucket:

- **keep** — the evidence is in the data or the text, and it matters.
- **rewrite** — the point is real, the stated reason or severity is not.
- **drop** — no evidence, or a style issue, or the program already covered it.
- **new** — something you noticed while reading its findings.

Fix loop: at most **3 rounds** of fix → re-run `verify` → re-review. If the same finding
survives three rounds, it goes to the author instead of being argued further.

### If the plugin is not available

Fail soft. Say that the second model is unavailable, and continue with what you have:

- the pack plus `verify_report.json` and `heuristic_report.json` is still a complete
  deliverable, and
- the pack can be handed to **any** second model by a human: give it `prompts/reviewer.md`
  and the three inputs, and require output that conforms to
  `schemas/review_report.schema.json`.

Never fill the reviewer column of the benchmark, or a review report, from memory.

## 3. What the two programs do not do

`verify` recomputes six kinds of values and nothing else; it cannot see a direction word,
an unearned causal claim, a swapped group name or two units for one metric.
`heuristic-baseline` is four rules, not an AI, and its output says so (`"is_ai": false`).
The reviewer exists for the rest. See `docs/BENCHMARK.md` for what each of them missed on
the implanted-error run.
