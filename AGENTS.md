# AGENTS.md

Instructions for coding agents working in this repository (Codex, Claude Code or any
other). Everything here runs on the Python standard library: this repository calls no
model, needs no key and has no runtime dependency.

## 1. If you are asked to review a pack — the reviewer role

You are the second, independent model. You read a pack and the two reports a program
already produced, and you write **one JSON object**.

**Read, in this order:**

1. `docs/PROTOCOL.md` — roles, verdicts, the six primitives.
2. `prompts/reviewer.md` — the contract you must follow; it is the authority.
3. `schemas/review_report.schema.json` — the exact shape of your answer.
4. The pack: `report.md`, `claims.json`, `data/*.csv`.
5. `verify_report.json` and `heuristic_report.json`, if they exist.

**Do not modify the pack.** Not `report.md`, not `claims.json`, not `data/`, not
`manifest.json` — not even to fix something you found. Write only your own JSON file.
A reviewer that edits the pack is no longer a reviewer.

**Your output** is one JSON object, with no prose around it, conforming to
`schemas/review_report.schema.json`:

- `schema`: `"crosscheck.review/0.1"`.
- `reviewer`: `{"id": "<who you are>", "model": "<the model you are>"}`.
- `pack_sha256`: copied from `verify_report.json` (the value `crosscheck verify` prints).
  Do not compute your own hash and do not reuse another pack's value.
- `findings`: a list; every finding carries `claim_id` (a claim id from `claims.json`, or
  `null`), `severity`, `category`, `verdict`, `rationale`, `suggested_fix`, `confidence`.
  Add `line` (a 1-based line of `report.md`) when the finding is not about one claim.
  No other fields are allowed.

**Rules that decide whether your review is usable:**

- When you cannot tell, write `unverifiable`. Never guess, never leave a claim unchecked
  and call the pack clean.
- Every finding cites something: a claim id or a line number, plus the value you read from
  the data.
- No style issues. Only things that make a reader believe something the data does not
  support.
- An empty review (`"findings": []`) is a legal, correct result when the pack holds up.
- Do not repeat what `verify` or `heuristic-baseline` already reported as if it were your
  own finding. Your job is what a program cannot see: meaning, direction words, earned
  causality, missing caveats.

**Check your answer before you hand it over** (from the repository root):

```bash
python3 -c "import json; from crosscheck.minischema import validate; e=validate(json.load(open('review_report.json')), json.load(open('schemas/review_report.schema.json'))); print(e or 'valid')"
```

An invalid report is not a review. If it is invalid, fix your own output and check again;
do not ask a human to repair it, and never present a hand-edited report as the review.

## 2. If you are asked to score a review

```bash
python3 -m crosscheck score-review <review_reports.json> --truth <bench_out>/truth.json
```

It reads reports that already exist and calls no model. `tests/fixtures/fake_reviewer_report.json`
is a **test fixture written by a script, not an AI result** — never quote its numbers as a
model's performance, and never fill the AI reviewer row of the benchmark from memory. That
row is filled only by scoring a real review report.

## 3. If you are asked to change the code

- Standard library only. No new runtime dependency; a development-only tool is a
  conversation, not a commit.
- Before every commit, run the gate and make sure both parts pass:

  ```bash
  python3 tools/scan_secrets.py && python3 -m unittest discover -s tests
  ```

- Never commit a real e-mail address, a credential or an absolute path of a local machine;
  the scanner blocks them on purpose. Commits use the GitHub noreply identity configured
  for this repository.
- Do not push unless you were asked to.
- Numbers in `README.md` and `docs/BENCHMARK.md` come from real runs of
  `python3 -m crosscheck bench`; paste the output, do not retype an estimate.
- If you change `examples/synth_omics/make_pack.py`, regenerate
  `tests/fixtures/fake_reviewer_report.json` — it records the pack hashes of a bench run.
