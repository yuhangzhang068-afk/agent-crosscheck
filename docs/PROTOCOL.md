# PROTOCOL · crosscheck/0.1

crosscheck is a way to get a second, independent check on an AI-written data analysis.
The protocol fixes four roles, a pack format, six verification primitives, four verdicts
and one rule that overrides everything else: **when a checker cannot tell, it must say
`unverifiable`; it must never guess, and a missing verdict is never a pass.**

v0.1 ships the deterministic checker, a rule-based baseline, an implanted-error benchmark
and the two schemas. It does not call any model.

## 1. Roles

| Role | Who | Does | Must not |
|---|---|---|---|
| Producer | an AI agent writing an analysis (e.g. Claude Code) | writes `report.md`, `claims.json`, `data/*.csv`, `manifest.json` | change data after the claims are written; edit its own verdicts |
| Deterministic checker | `python3 -m crosscheck verify` | recomputes values from the pack with six fixed primitives | call a model; infer a value it cannot read |
| Heuristic baseline | `python3 -m crosscheck heuristic-baseline` | four rules: causal wording (H1), direction sign (H2), group names (H3), units (H4) | be described as an AI; its output carries `"is_ai": false` |
| AI reviewer | a second, independent model (e.g. Codex via `codex-plugin-cc`) | reads the pack plus both reports, writes a review report | modify files in the pack; report style issues |

The producer and the AI reviewer must not be the same model session.

## 2. Data flow

```
producer ──► pack ──┬─► verify ──────────────► verify_report.json ────┐
                    │                                                  ├─► AI reviewer ──► review_report.json
                    └─► heuristic-baseline ─► heuristic_report.json ──┘
```

The two programs are cheap and run first. The AI reviewer only reads; it judges what the
programs could not see (direction, causal wording, unsupported inference).

## 3. Pack layout

```
pack/
  report.md        the written analysis, one sentence per numbered line
  claims.json      every checkable sentence, one entry per claim
  manifest.json    {"schema":"crosscheck.manifest/0.1","files":{"report.md":"<sha256>", ...}}
  data/*.csv       the data the sentences are computed from
```

`manifest.json` lists `report.md` and the data files. `claims.json` is not listed in it.
v0.1 does not check the manifest itself: a pack whose data was edited after the manifest
was written is not detected unless a claim covers the file.

## 4. Ids and locators

- `id` is `C001`, `C002`, … and unique inside the pack. It is the only thing every tool
  and every finding uses to refer to a claim, so it is never renumbered.
- `locator` is `<file>#L<line>`, for example `report.md#L5`. Line numbers are 1-based.
- `text`, `note`, `rationale` and `suggested_fix` never take part in a verdict.
- Paths in `params` are relative to the pack directory. An absolute path or a path
  containing `..` is `INVALID`, never read.

## 5. The six primitives

Every numeric comparison is `abs(actual - expected) <= tol`; `tol` defaults to `0`.

| `kind` | `params` | Verdict logic |
|---|---|---|
| `file_hash` | `file`, `sha256` | file missing → `REFUTED` (`actual: null`); equal → `VERIFIED`; otherwise `REFUTED` |
| `csv_cell` | `file`, `where{col: val}`, `column`, `expected`, `tol` | exactly one matching row → compare; 0 rows → `REFUTED`; 2+ rows → `UNVERIFIABLE`; missing file or column → `REFUTED` |
| `csv_shape` | `file`, `rows?`, `cols?` | row count excludes the header; only the given fields are checked |
| `csv_column_mean` | `file`, `column`, `where?`, `expected`, `tol` | `statistics.fmean`; empty set → `UNVERIFIABLE` |
| `sample_n` | `file`, `where?`, `expected` | counts matching rows, integer equality |
| `text_number` | `file`, `quote`, `value`, `tol` | `quote` not found → `UNVERIFIABLE`; found → every number inside the quote is compared, any within `tol` → `VERIFIED`, otherwise `REFUTED` with the numbers that were found |

A `kind` outside these six is `INVALID`. A file that exists but whose value cannot be read
is `UNVERIFIABLE` (generic rule, so every primitive can produce all three outcomes).

Every result is `{id, kind, verdict, evidence: {expected, actual, tol, ...}, detail}`, and a
failure always carries both `expected` and `actual`.

## 6. Verdicts

| Verdict | Meaning |
|---|---|
| `VERIFIED` | the value was read and agrees |
| `REFUTED` | the value was read and disagrees, or the referenced file, row or column does not exist |
| `UNVERIFIABLE` | the primitive could not get a value: quote not found, several rows match, empty set |
| `INVALID` | the claim itself is malformed: unknown `kind`, bad path, wrong field type |

**The constructive rule.** A checker that cannot tell writes `UNVERIFIABLE`. It does not
pick the likelier answer, and a claim that was never checked is not counted as verified.
The review schema uses the same idea for the AI reviewer: `supported`, `refuted`,
`unverifiable`, with `unverifiable` mandatory whenever the reviewer cannot tell.

Mapping to attest's report-level dispositions (`pass` / `review` / `block`):

| crosscheck findings | attest disposition |
|---|---|
| every finding `supported` | `pass` |
| at least one `unverifiable`, none `refuted` | `review` |
| at least one `refuted` | `block` |

attest uses `unsupported` where crosscheck uses `refuted`; the meaning is the same
(the evidence does not support the claim).

## 7. Exit codes

| Command | 0 | 1 | 2 | 3 |
|---|---|---|---|---|
| `verify` | all `VERIFIED` | any `REFUTED` or `INVALID` | only `UNVERIFIABLE` | pack-level error (missing `claims.json`, unreadable file) |
| `heuristic-baseline` | no findings | any `error` | only `warn` | — |
| `bench` | finished | — | — | — |
| `ledger append` | line written | report invalid, nothing written | — | unreadable report, pack or manifest |
| `ledger verify` | every line sound | at least one problem | — | unreadable ledger |

## 8. Receipt and replay

A verify report ends with a `receipt`: `pack_sha256`, tool version, Python version,
platform, generation time and the exact command to replay the run. The fields are only
filled from a real run. If a field is not known, the receipt says so instead of guessing;
a report without a complete receipt is not a gate credential.

## 9. Ledger

An append-only JSONL file, one line per review:

```json
{"ts":"2026-12-13T08:00:00.000000Z","reviewer_id":"codex","pack_sha256":"<64 hex>","report_sha256":"<64 hex>","summary":"findings=1 refuted=1 unverifiable=0 supported=0"}
```

`schemas/review_report.schema.json` declares this shape under `$defs.ledger_entry`.

```bash
python3 -m crosscheck ledger append review_report.json --pack <pack_dir> --ledger ledger.jsonl
python3 -m crosscheck ledger verify ledger.jsonl
```

`append` validates the report against the review-report schema first. A report that does
not conform is reported as invalid, **nothing is written**, and the exit code is 1. A
conforming report becomes one line with all five fields; the line never contains a path
of the local machine. `ts` is UTC ISO-8601 with microseconds, and a second append of the
same report is allowed but never repeats the previous timestamp. Exit codes: `0` written
or sound, `1` invalid report / ledger with problems, `3` unreadable input.

Two limits, so nobody reads more into a ledger than it can carry:

- `pack_sha256` in a ledger line is the sha256 of the sorted `"<relpath> <sha256>"` listing
  of the files `manifest.json` declares, so it identifies the pack as the producer
  described it. It is a different value from the `pack_sha256` in a verify report, which
  covers every file in the directory.
- The line format has no integrity chain. `ledger verify` checks that every line is valid
  JSON, carries all five fields, has sha256-shaped hashes and a UTC ISO-8601 timestamp; an
  edit that keeps the format is not detectable from the ledger alone. To check one line,
  compare its `report_sha256` with the sha256 of the report file.

## 10. Field mapping and acknowledgements

Formats were borrowed; no code was vendored and the runtime has zero dependencies.

| Source | Borrowed | Our field |
|---|---|---|
| reverify (MIT) | fixed `kind` + `params` primitives; result record; verdict constants; `receipt`; false-VERIFIED + Wilson reporting | `kind`, `params`, `evidence`, `receipt`, bench's `false_VERIFIED` column |
| AgentClaimGuard (Apache-2.0) | stable `id`, `type` as policy key, `confidence` 0–1, free-form `metadata`, reference-style evidence binding, `required` / `found` pair | `id`, `type`, `confidence`, `note`, `locator`, `evidence.expected` / `evidence.actual` |
| attest (Apache-2.0) | "a missing verdict is never a pass"; claim coverage reported separately from the score | `UNVERIFIABLE`, and the two separate columns in the benchmark |
| codex-plugin-cc (Apache-2.0) | strict schema style (`additionalProperties: false`, everything `required`), severity ladder, `confidence` 0–1, structured findings | `schemas/*.json`, `findings[].severity`, `findings[].confidence` |

What is different: reverify's primitives are binary-analysis checks; AgentClaimGuard
checks that references and tool results exist, it does not recompute a number; attest
checks an agent run's tool outputs; codex-plugin-cc reviews a git diff. crosscheck
recomputes values inside a data-analysis pack and compares them with what the report says.
