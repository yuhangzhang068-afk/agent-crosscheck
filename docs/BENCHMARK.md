# BENCHMARK · crosscheck/0.1

Real numbers from a real run. Everything below was produced by the command in the next
section on synthetic packs; no model was called and no number in the AI reviewer row
exists yet.

## How to reproduce

```bash
python3 examples/synth_omics/make_pack.py --seed 7 --out .cache/pack
python3 -m crosscheck bench --seed 7 --n 20 --out .cache/bench_out
```

Run on 2026-12-13 with Python 3.14.7, standard library only, about 0.35 s.
Outputs: `.cache/bench_out/truth.json` (one entry per injected pack, with the error type
and the claim id that was altered) and `.cache/bench_out/bench_report.json`.

## Result

```
error_type           injected    verify   heuristic  false_VERIFIED
number_changed             20     20/20        0/20               0
sample_n_wrong             20     20/20        0/20               0
direction_flipped          20      0/20       20/20              20
missing_reference         20     20/20        0/20               0
unsupported_causal         20      0/20       20/20              20
ai_reviewer (Codex)         -       TBD         TBD               -

TBD = 待 Claude Code 回填（本仓库不调用任何模型，这一栏没有数字）
clean packs: verify non-VERIFIED 0/280 results, heuristic findings 0
false VERIFIED (verify accepted the injected claim): 40/100  95% Wilson upper bound 0.4980
```

Columns: `injected` is the number of packs with that single implanted error;
`verify` and `heuristic` are detected / injected, where "detected" means the tool produced
a non-`VERIFIED` result or a finding on the claim (or the line) that was altered;
`false_VERIFIED` counts packs where `verify` returned `VERIFIED` on the altered claim.

## What each row means

| Error type | How it is implanted | What `verify` returns | What `heuristic-baseline` returns |
|---|---|---|---|
| `number_changed` | a number inside a `text_number` quote in `report.md` is changed; `claims.json` untouched | `UNVERIFIABLE` ×20 (the quote no longer exists in the text) | nothing: both rules need a direction or a causal word |
| `sample_n_wrong` | a `sample_n` `expected` is shifted by 1–3, and the same number is changed in `report.md`, so the report stays self-consistent | `REFUTED` ×20 (the count in `data/samples.csv` disagrees) | nothing |
| `direction_flipped` | "上调" becomes "下调" in the report and `asserts_direction` is flipped with it; the data is untouched | `VERIFIED` ×20 — the numbers are right, so nothing is wrong to see | H2 `error` ×20 (the cell value and the sentence point in opposite directions) |
| `missing_reference` | `params.file` is changed to a file that does not exist, or `column` to a column that does not exist | `REFUTED` ×20 | nothing |
| `unsupported_causal` | "与……相关/关联" becomes "导致……" in the report | `VERIFIED` ×20 — no number changed | H1 `warn` ×20 |

## What neither tool catches

Two of the five implanted error types are invisible to `verify` by construction:
`direction_flipped` and `unsupported_causal` change wording, not values, and in both
cases the claims were made internally consistent. They are the reason the 40/100 false
`VERIFIED` exists. All 40 come from these two rows and from no other source.

A false `VERIFIED` is the safety failure of this tool: it means a wrong claim was
accepted. 40/100 = 0.40, with a 95% Wilson upper bound of 0.4980. That number is honest
and should be read as: on this benchmark, the deterministic checker alone would have let
two fifths of the implanted errors through.

The complementary gap is the heuristic's: it catches nothing in the three rows where
numbers, sample sizes or references are wrong, because H1 and H2 only look at causal
wording and direction signs.

## Clean packs

On 20 clean packs (seeds 7–26) `verify` produced 280 results, none of them non-`VERIFIED`,
and `heuristic-baseline` produced 0 findings. So on this pack shape both tools have a
false-positive rate of 0 — which only says that the generator and the checkers were
written together; it is not evidence about real reports.

## Limits of this benchmark

- Synthetic packs only, one fixed shape (9-line report, 14 claims, 3 CSVs). No real
  analysis was checked.
- 20 injections per type, 100 in total. One seed (7).
- The five implanted types are the v0.1 set. Two more (swapped group names, mismatched
  units) are deferred to v0.2, and the benchmark says nothing about them.
- The AI reviewer row is empty. Nothing in this repository calls a model, and the row
  will be filled in by whoever runs a second model against these packs; until then the
  comparison between tools and an AI reviewer is unmeasured.
- The scoring counts a pack as detected only when the tool flags the altered claim or
  line. A tool that flags something else in the same pack is not credited.

## AI reviewer pilot

A blind pilot of a second model in the reviewer role, 8 packs and one run, is written up in
[`docs/pilot_codex_20261213/README.md`](pilot_codex_20261213/README.md). It caught 5 of 6
injected errors and raised nothing on 2 clean packs, including both kinds `verify` cannot
see; it missed the one `verify` catches by construction. It is a pilot, not a rate.
