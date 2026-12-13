# crosscheck

**crosscheck cross-checks an AI-written data analysis.** It recomputes every number the
report states from the data files, flags causal wording, direction, group-name and unit
errors with four plain rules, and measures both with an implanted-error benchmark — all in
the Python standard library, with no model call and no dependency.

中文摘要：crosscheck 是一个纯标准库的"AI 产出交叉审核"工具包。它把报告里每句带数字的结论写成可核对的主张（`claims.json`），用六个固定原语从数据文件重算并给出六档判定；用四条规则（非 AI）抓因果措辞、方向写反、组名不一致与单位不一致；再用一个植入 7 类错误、共 140 个包的基准，实测每个工具能抓到什么、抓不到什么。v0.2 另加：审查报告台账、主张之间的依赖与失效、只报实际值的观察主张、给外部审查报告打分的 `score-review`、`AGENTS.md` 与 CI。本仓库不调用任何模型，AI 审查者那一栏留空待回填。

## Benchmark (real run, `seed=7`, `n=20`, 7 error types)

```
error_type           injected    verify   heuristic  false_VERIFIED
number_changed             20     20/20        0/20               0
sample_n_wrong             20     20/20        0/20               0
direction_flipped          20      0/20       20/20              20
missing_reference         20     20/20        0/20               0
unsupported_causal         20      0/20       20/20              20
group_swap                 20      0/20       20/20              20
unit_mismatch              20      0/20       20/20              20
ai_reviewer (Codex)         -       n/a         n/a               -

n/a = not measured by this command; score a reviewer's report with `crosscheck score-review` (it calls no model, so this row has no numbers)
clean packs: verify non-VERIFIED 0/280 results, heuristic findings 0
false VERIFIED (verify accepted the injected claim): 80/140  95% Wilson upper bound 0.6504
```

How to read the last line: the 80 accepted errors are all in the four rows `verify`
cannot see by design (a flipped direction word, an unearned causal claim, a swapped group
name, two units for one metric) — none of them changes a number. On the three rows it is
built for it accepted 0 of 60 injected errors (95% Wilson upper bound 0.0602). The
heuristic caught all 80 of the other kind, but its rules and the generator were written
together, so that is a sanity check, not evidence of coverage on real reports.

And what a broken pack looks like (`report.md` edited, one value changed in `data/de.csv`):

```
? C002 text_number UNVERIFIABLE  expected=20 actual=None  (quote not found)
✗ C003 csv_cell REFUTED  expected=1.315 actual=9.9  (value differs)
10/14 VERIFIED, 2 REFUTED, 2 UNVERIFIABLE, 0 INVALID
```

Details and the per-row verdicts: [`docs/BENCHMARK.md`](docs/BENCHMARK.md).

First look at the AI reviewer row, as two blind pilots (16 injected packs and 4 clean, not a
rate): Codex (a light-tier model, `gpt-6-luna` at low effort) caught 13 of 16, raised nothing
on the 4 clean packs, and missed mostly `missing_reference`, the kind `verify` catches
deterministically. `group_swap` was not tested. [Details and caveats](docs/pilot_codex_20261213/README.md).

## Three minutes

Python 3.12 or newer (run on 3.14.7), standard library only. From the repository root:

```bash
python3 examples/synth_omics/make_pack.py --seed 7 --out .cache/pack
python3 -m crosscheck verify .cache/pack --out .cache/verify_report.json
python3 -m crosscheck heuristic-baseline .cache/pack --out .cache/heuristic_report.json
python3 -m crosscheck bench --seed 7 --n 20 --out .cache/bench_out
```

Real output of the first three, in a clean output directory (the path in the first line is
whatever `--out` you pass):

```
wrote pack seed=7 -> .cache/pack (14 claims, 6 files)
14/14 VERIFIED, 0 REFUTED, 0 UNVERIFIABLE, 0 INVALID          # verify, exit 0
heuristic-baseline (rule program, not an AI)
0 finding(s)                                                    # exit 0
```

`verify` exit codes: `0` all verified, `1` something refuted or invalid, `2` only
unverifiable, `3` pack-level error. `heuristic-baseline`: `0` nothing, `1` an error,
`2` warnings only. `bench` always exits `0`. The fourth command prints the table above.

`score-review` scores review reports that already exist against the benchmark truth, and
calls no model:

```bash
python3 -m crosscheck score-review tests/fixtures/fake_reviewer_report.json \
    --truth .cache/bench_out/truth.json
```

`tests/fixtures/fake_reviewer_report.json` is a **test fixture, not an AI result**: a script
writes it from `truth.json` (half of the implanted errors caught, half missed, one false
positive on a clean pack) so the scoring logic can be tested. Its numbers say nothing about
any model, and the AI reviewer row of the benchmark stays empty until a real review is scored.

### Install (optional)

Nothing needs installing: every command above runs from the repository root. To get the
`crosscheck` command on your path, install the project into a virtual environment. It has no
dependencies, so nothing else is pulled in:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e .
.venv/bin/crosscheck --help
.venv/bin/crosscheck verify .cache/pack
```

Tested in a throwaway virtual environment on macOS, Python 3.14.7: `pip list` showed
`crosscheck` and `pip` only, `--help` listed the five sub-commands, and `verify` on a clean
pack printed `14/14 VERIFIED, 0 REFUTED, 0 UNVERIFIABLE, 0 INVALID` with exit code 0. Not
tested on Windows, and not tested on Python 3.12 or 3.13.

## How it works

A **pack** is a report, the data it was computed from, and `claims.json`: one entry per
checkable sentence, with an id, a line number, a primitive and the value the data is
supposed to have.

| Primitive | Checks |
|---|---|
| `file_hash` | a file's sha256 |
| `csv_cell` | one cell, selected by a `where` match, against an expected value and a tolerance |
| `csv_shape` | row and column counts |
| `csv_column_mean` | the mean of a column, optionally filtered, with a tolerance |
| `sample_n` | the number of rows matching a filter |
| `text_number` | that a quoted sentence in a text file contains the stated number |

Verdicts: `VERIFIED`, `REFUTED`, `UNVERIFIABLE`, `INVALID`, plus two from v0.2 —
`INVALIDATED` (a claim that rests on a refuted or invalid claim; `verdict_before_invalidation`
keeps what its own check said) and `OBSERVED` (a claim with `observe: true`, which states no
expected value and only reports the actual one). A claim may name the claims it rests on with
`depends_on: ["C001"]`; a circular chain is `INVALID`. The rule that matters is the
constructive one: **a checker that cannot tell writes `UNVERIFIABLE`; it never guesses, and
a claim that was never checked does not count as verified.**

`heuristic-baseline` is four rules, not an AI, and says so in its output: H1 flags causal
wording on a line that only shows an association, H2 flags a direction word that
contradicts the sign of the value, H3 flags group names the data does not have and
directional sentences that attribute their direction to different groups, H4 flags one
metric written with two different units. A second model reviews what both programs cannot
see; `prompts/reviewer.md` and `skills/crosscheck/SKILL.md` describe how, and
`schemas/review_report.schema.json` fixes the shape of its answer. Roles, data flow and
field rules: [`docs/PROTOCOL.md`](docs/PROTOCOL.md).

## Built on

Formats and ideas were borrowed; no code was vendored and the runtime has zero
dependencies. See [`docs/THIRD_PARTY.md`](docs/THIRD_PARTY.md) and
[`docs/research/BORROW_CHECK_V01.md`](docs/research/BORROW_CHECK_V01.md).

- **reverify** (MIT) — fixed `kind` + `params` primitives, the result record, verdict
  constants, the `receipt` fields, and reporting false-VERIFIED with a Wilson bound.
- **AgentClaimGuard** (Apache-2.0) — the claim skeleton (`id`, `type`, `confidence`,
  free-form metadata), reference-style evidence binding, the `required` / `found` pair.
- **attest** (Apache-2.0) — "a missing verdict is never a pass", and reporting claim
  coverage separately from the score.
- **codex-plugin-cc** (Apache-2.0) — the strict schema style, the severity ladder and
  confidence field, and the reviewer invocation documented in the skill.
- **flow-next** (MIT) — a receipt is issued only when the run is fully known (fail closed).

## What we added

- Six primitives aimed at data-analysis packs: file hash, CSV cell, CSV shape, column
  mean with tolerance, sample count, and a number inside a quoted sentence.
- Four verdicts with the constructive rule, and evidence that always carries both
  `expected` and `actual` on failure.
- `heuristic-baseline`: four rules, explicitly not an AI, so the benchmark can compare a
  rule program with a model on the same packs.
- An implanted-error benchmark: 7 error types × 20 packs, a truth file, per-type recall,
  clean-pack false positives, false VERIFIED and its 95% Wilson upper bound.
- Two JSON Schemas (`claims`, `review_report`) and a standard-library subset validator
  that checks the generated packs against them.
- An append-only ledger of review reports (`crosscheck ledger append` / `verify`).
- `crosscheck score-review`: scores review reports that already exist against the benchmark
  truth — per-type recall, false accepts with a 95% Wilson upper bound, false positives on
  clean packs — without calling a model.
- `depends_on` with transitive invalidation, and `observe` claims that report a value instead
  of asserting one.
- `AGENTS.md` for coding agents (how to be the reviewer, what never to touch) and a CI
  workflow that runs the secret scan and the tests on Python 3.12 and 3.13.
- A protocol document, a producer prompt, a reviewer prompt and a skill for driving a
  second model.

## How this was built

Built with AI coding agents under human direction, and checked the way it checks others.

- **Direction.** The requirements, the architecture and every decision to publish are the
  author's. A one-page fusion architecture (what is borrowed, what is filled in, what is
  written from scratch) was approved before any code was written.
- **Execution.** Qoder and Doubao worked from written step lists with an acceptance command per
  step; Claude Code planned the steps and reviewed the results. The `Co-Authored-By` trailer
  on each commit names the agent that wrote it.
- **Borrow first.** Each step began with a search of existing open-source work; the candidates,
  licences and reasons are in [`docs/research/`](docs/research/).
- **Independent verification.** Before every push the tests were re-run in a clean clone by an
  agent other than the one that wrote the code. A blind pilot with Codex as the reviewer is in
  [`docs/pilot_codex_20261213/`](docs/pilot_codex_20261213/README.md). What was not run is
  marked as not verified.

## Limits

- **The deterministic checker cannot see meaning.** In the benchmark it accepted 80 of
  140 implanted errors: a flipped direction word, an unearned causal claim, a swapped
  group name and two units for one metric all leave the numbers intact. That is the whole
  reason a second model is part of the design.
- **The heuristic is four rules.** It caught nothing in the three numeric rows, and its
  0 false positives on clean packs is weak evidence, because the generator and the rules
  were written together. On a real report H1 will warn on legitimate causal sentences,
  for example after an intervention, and H3 on a report that discusses only one of several
  groups; a warning is not an error.
- **No AI reviewer was run.** The benchmark row is empty on purpose. Nothing in this
  repository calls a model, and no number for that row should be filled in from memory.
- **The manifest is not checked**, and `claims.json` is not listed in it. Data edited
  after the manifest was written is caught only if a claim covers the file.
- **The benchmark is small and synthetic**: one pack shape, 20 injections per type, one
  seed, and no real analysis.
- **Still not implemented**: a real AI reviewer run against these packs, and a published
  package. Everything on the v0.2 list is in: the ledger, the two extra error types,
  `depends_on` / `observe`, `score-review`, `AGENTS.md` and CI.
- **`score-review` matches reports to cases by `pack_sha256`.** A report that carries a
  different hash convention lands in "unmatched" instead of being scored, and a finding
  with neither a claim id nor a line is never credited.
- **Schema validation** uses a small standard-library subset validator, not a full JSON
  Schema implementation; it covers the keywords these two schemas use.

## Related work

- **reverify** — <https://github.com/2akouwu/reverify>: a verifier for binary-analysis
  claims with a fixed primitive set and a receipt. Same shape, different domain.
- **attest** — <https://github.com/peace-orefejo/attest>: checks an agent run's tool
  outputs and claims with a `pass` / `review` / `block` report. We borrow its verdict
  discipline; we recompute values inside a pack instead of reading a run log.
- **AgentClaimGuard** — <https://github.com/konoeph/AgentClaimGuard>: checks that a
  claim's evidence references and tool results exist. It does not recompute a number, so
  it cannot stand in for the six primitives.
- **flow-next** — <https://github.com/gmickel/flow-next>: one model builds a feature and
  another reviews it, with a fail-closed gate receipt. It reviews code changes; we check
  data-analysis artifacts.
- **codex-plugin-cc** — <https://github.com/openai/codex-plugin-cc>: runs a second model
  as an adversarial reviewer over a git target. We document its usage for the reviewer
  role and reuse its review-output field style.

Also examined and not merged: frictionless-py (table validation), jsonschema (the schema
library itself), skill-codex (a different Codex bridge), Callimachus (AGPL, recorded
only). The search notes are in `docs/research/BORROW_CHECK_V01.md`.

## Layout

```
crosscheck/        pack.py verify.py heuristic.py bench.py stats.py cli.py
                   ledger.py score_review.py minischema.py
schemas/           claims.schema.json review_report.schema.json
examples/synth_omics/make_pack.py     synthetic pack generator (fixed seed)
prompts/           producer.md reviewer.md
skills/crosscheck/SKILL.md
AGENTS.md          instructions for coding agents (reviewer role, commit gate)
.github/workflows/ci.yml              secret scan + tests on Python 3.12 / 3.13
docs/              PROTOCOL.md DATA.md BENCHMARK.md THIRD_PARTY.md research/
tests/             unittest, standard library only; fixtures/ holds the fake reviewer report
tools/             scan_secrets.py (pre-commit scan)
```

Run the tests with `python3 -m unittest discover -s tests`.

## License

MIT, see [`LICENSE`](LICENSE) and [`docs/THIRD_PARTY.md`](docs/THIRD_PARTY.md).
