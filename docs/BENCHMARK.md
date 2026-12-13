# BENCHMARK · crosscheck/0.2

Real numbers from a real run. Everything below was produced by the command in the next
section on synthetic packs; no model was called and no number in the AI reviewer row
exists yet.

## How to reproduce

```bash
python3 examples/synth_omics/make_pack.py --seed 7 --out .cache/pack
python3 -m crosscheck bench --seed 7 --n 20 --out .cache/bench_out
```

Run on 2026-12-13 with Python 3.14.7, standard library only, about 0.5 s.
Outputs: `.cache/bench_out/truth.json` (one entry per injected pack, with the error type,
the altered claim and the altered report line) and `.cache/bench_out/bench_report.json`.

## Result

```
crosscheck bench  seed=7  n=20  (140 injected packs, 20 clean packs)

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

Columns: `injected` is the number of packs with that single implanted error;
`verify` and `heuristic` are detected / injected, where "detected" means the tool produced
a non-`VERIFIED` result or a finding on the claim (or the line) that was altered;
`false_VERIFIED` counts packs where `verify` returned `VERIFIED` on the altered claim.

## What each row means

| Error type | How it is implanted | What `verify` returns | What `heuristic-baseline` returns |
|---|---|---|---|
| `number_changed` | a number inside a `text_number` quote in `report.md` is changed; `claims.json` untouched | `UNVERIFIABLE` ×20 (the quote no longer exists in the text) | nothing: no rule looks at a bare number |
| `sample_n_wrong` | a `sample_n` `expected` is shifted by 1–3, and the same number is changed in `report.md`, so the report stays self-consistent | `REFUTED` ×20 (the count in `data/samples.csv` disagrees) | nothing |
| `direction_flipped` | "上调" becomes "下调" in the report and `asserts_direction` is flipped with it; the data is untouched | `VERIFIED` ×20 — the numbers are right, so nothing is wrong to see | H2 `error` ×20 (the cell value and the sentence point in opposite directions) |
| `missing_reference` | `params.file` is changed to a file that does not exist, or `column` to a column that does not exist | `REFUTED` ×20 | nothing |
| `unsupported_causal` | "与……相关/关联" becomes "导致……" in the report | `VERIFIED` ×20 — no number changed | H1 `warn` ×20 |
| `group_swap` | the two group names are swapped on one report line that names exactly one group ("与 B 组丰度上调相关" becomes "与 A 组丰度上调相关"); data and claims untouched | `VERIFIED` ×20 — every value claim still holds | H3 `warn` ×20 (directional sentences now attribute the direction to different groups) |
| `unit_mismatch` | two lines that state the same metric get two different units ("11.815 mg" and "10.346 g"); the numbers are untouched | `VERIFIED` ×20 — the quoted numbers are unchanged | H4 `warn` ×20 (one metric, two units) |

## What neither tool catches

Four of the seven implanted error types are invisible to `verify` by construction:
`direction_flipped`, `unsupported_causal`, `group_swap` and `unit_mismatch` change
wording, not values, and in every case the claims stay internally consistent. They are
the reason the 80/140 false `VERIFIED` exists. All 80 come from these four rows and from
no other source.

A false `VERIFIED` is the safety failure of this tool: it means a wrong claim was
accepted. 80/140 = 0.57, with a 95% Wilson upper bound of 0.6504. That number is honest
and should be read as: on this benchmark, the deterministic checker alone would have let
more than half of the implanted errors through. On the three rows it is built for it
accepted 0 of 60 (95% Wilson upper bound 0.0602).

The complementary gap is the heuristic's: it catches nothing in the three rows where
numbers, sample sizes or references are wrong, because H1 to H4 only look at causal
wording, direction signs, group names and units.

## Clean packs

On 20 clean packs (seeds 7–26) `verify` produced 280 results, none of them non-`VERIFIED`,
and `heuristic-baseline` produced 0 findings. So on this pack shape both tools have a
false-positive rate of 0 — which only says that the generator and the checkers were
written together; it is not evidence about real reports. H3 and H4 are the rules most
likely to fire on a real report: a report that discusses only one of several groups, or
one that writes a metric with a unit on some lines and without one on others, gets a
warning that is not an error.

## Limits of this benchmark

- Synthetic packs only, one fixed shape (9-line report, 14 claims, 3 CSVs). No real
  analysis was checked.
- 20 injections per type, 140 in total. One seed (7).
- `group_swap` and `unit_mismatch` were designed together with H3 and H4, so their 20/20
  is a check that the rules do what they were written to do, not a measurement of how
  often those errors occur or how well a general rule would find them.
- The AI reviewer row is empty. Nothing in this repository calls a model, and the row
  will be filled in by whoever runs a second model against these packs and scores its
  reports with `python3 -m crosscheck score-review <reports.json> --truth .cache/bench_out/truth.json`;
  until then the comparison between tools and an AI reviewer is unmeasured. The fake
  reviewer report in `tests/fixtures/` exists only to test that scoring and is not an AI
  result.
- The scoring counts a pack as detected only when the tool flags the altered claim or
  line. A tool that flags something else in the same pack is not credited.

## AI reviewer pilot

Two blind pilots of a second model in the reviewer role (16 injected packs, 4 clean) are written up in
[`docs/pilot_codex_20261213/README.md`](pilot_codex_20261213/README.md). It caught 13 of 16
injected errors and raised nothing on 4 clean packs, including the kinds `verify` cannot
see; it missed mostly `missing_reference`, which `verify` catches by construction;
`group_swap` was not tested. It is a pilot, not a rate.
