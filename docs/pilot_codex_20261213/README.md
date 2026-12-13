# Codex reviewer pilot (2026-12-13)

A small, blind trial of a second model as the reviewer role. **It is a pilot, not a benchmark row**: 8 packs, one run, no repeats. It shows the reviewer role works end to end and which kind of error it caught; it does not give a rate.

## Setup

- Packs: `bench --seed 7 --n 20` output; 6 injected packs (number_changed, direction_flipped x2, unsupported_causal, sample_n_wrong, missing_reference) and 2 clean packs, split into two briefs of 4 packs each (`brief_A.txt`, `brief_B.txt`). Pack order was shuffled and renamed `P1`..`P4`; the briefs never name an error type or say how many errors exist.
- Each brief is a condensed rendering of the pack (report with line numbers, the claims as one line each, `de.csv` in full, group counts, the list of files and columns that exist). `abundance.csv` was left out for length, so mean-abundance claims were not judged. The brief uses a short reviewer instruction written for this pilot, not `prompts/reviewer.md`.
- The reviewer was Codex called through a local dispatcher as a light agent: model `gpt-6-luna` at `low` reasoning effort (taken from the dispatcher's log, about 29 seconds per call), text only, no file access. This is the lightweight tier, not the strongest model available, so the result says little about what a stronger reviewer would do.
- Raw replies are `codex_reply_A.json` and `codex_reply_B.json`; `blind_key.json` maps `P1`.. to the pack that was shown. Truth comes from `bench_out/truth.json` of the same seed.

## Result

| shown as | injected error | Codex finding | verdict |
|---|---|---|---|
| A / P1 | number_changed (report says 29 samples, data says 20) | wrong-count at line 4 (no claim id) | caught |
| A / P2 | none | no finding | correct |
| A / P3 | direction_flipped | wrong-direction, C005, line 6 | caught |
| A / P4 | unsupported_causal | unsupported-causal, C005, line 6 | caught |
| B / P1 | sample_n_wrong | wrong-count, C001, line 4 (plus one duplicate of the same issue) | caught |
| B / P2 | missing_reference (claim C003 names a column that does not exist) | none | **missed** |
| B / P3 | direction_flipped | wrong-direction, C005, line 6 | caught |
| B / P4 | none | no finding | correct |

5 of 6 injected errors caught, 0 findings on 2 clean packs. A hit means the finding points at the injected claim or line; category names were not required to match.

## What this does and does not show

- The reviewer caught the two kinds of error `verify` cannot see (a flipped direction word, an unearned causal word) and missed the one `verify` catches by construction (a claim that points at a column that is not there). The three components cover different errors, which is the design. With one pack per type this is an observation, not a measured rate.
- 6 injected packs and 2 clean packs cannot support a recall or false-positive rate. Do not quote 5/6 as one.
- The generator writes simple, uniform reports, so the errors are easy to see for a language model. A real analysis is harder.
- The brief was condensed by hand and omitted the abundance table; a reviewer working from the full pack might do better or worse.
