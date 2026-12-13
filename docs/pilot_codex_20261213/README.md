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

## Round 2 (same day): 10 more injected packs, 2 clean

Same method, a more compact brief (`round2/brief_*.txt`, replies in `round2/codex_reply_*.json`, packs in `round2/blind_key.json`), same light-tier reviewer (`gpt-6-luna`, low effort, from the dispatcher log). Hits are scored by hand: a finding counts when it names the injected claim or its report line.

| error type | round 1 | round 2 | both |
|---|---|---|---|
| number_changed | 1/1 | 1/1 | 2/2 |
| sample_n_wrong | 1/1 | 1/1 | 2/2 |
| direction_flipped | 2/2 | 2/2 | 4/4 |
| unsupported_causal | 1/1 | 2/2 | 3/3 |
| missing_reference | 0/1 | 1/2 | **1/3** |
| unit_mismatch | not run | 1/2 | 1/2 |
| group_swap | not run | not run | **not tested** |
| clean packs with a finding | 0/2 | 0/2 | 0/4 |

13 of 16 injected errors caught, nothing raised on 4 clean packs. What did not happen:

- `group_swap` was **not tested**. The batch holding two group_swap packs timed out twice (480 s and 600 s) and one earlier six-pack batch also timed out; a later call was refused because the subscription quota was used up. No result was invented for them.
- The misses are concentrated: `missing_reference` (2 of 3 missed) and one `unit_mismatch`. The first is the kind `verify` catches deterministically, which supports the split of work, but with 2 to 3 packs per type these are observations, not rates.
- The brief was condensed by hand and omitted the abundance table; the reviewer is the lightweight tier. A stronger model, a full pack or `prompts/reviewer.md` could do better or worse.
