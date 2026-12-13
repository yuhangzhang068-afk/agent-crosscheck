# tests/fixtures

`fake_reviewer_report.json` is a **test fixture, not an AI result**. No model
was called to produce it and it must never be presented as one.

It is written by `make_fake_review.py` from a real bench run, following a fixed
rule:

* every second injected case gets one `refuted` finding on the implanted claim
  (or report line) — the reviewer "catches" it;
* every other injected case gets one `supported` finding on the same target —
  the reviewer "misses" it;
* the first clean pack gets one `refuted` finding — a deliberate false positive.

Regenerate it after `crosscheck bench` (the file records the pack hashes of that
run, so it only scores against the same `truth.json` and pack directories):

```bash
python3 -m crosscheck bench --seed 7 --n 20 --out .cache/bench_out
python3 tests/fixtures/make_fake_review.py --truth .cache/bench_out/truth.json \
    --out tests/fixtures/fake_reviewer_report.json
python3 -m crosscheck score-review tests/fixtures/fake_reviewer_report.json \
    --truth .cache/bench_out/truth.json
```

The expected score of the fixture is 70 of 140 caught, 70 false accepts and one
false positive on a clean pack. The tests do not depend on this file's pack
hashes: they build a small bench run in a temporary directory and call
`build_reports()` on it.
