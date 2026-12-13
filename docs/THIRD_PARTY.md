# Third-party notices

No third-party code is included in this repository. Everything under `crosscheck/`,
`tests/`, `tools/`, `examples/` and `schemas/` was written for this project and uses only
the Python standard library. The runtime dependency list is empty.

The projects below were read to borrow **formats, field names and usage notes**. Each was
downloaded to a local cache directory outside version control, read, and never installed,
executed or vendored.

## Borrowed from

| Project | License | Version / commit read | Files read | What was borrowed | What was not |
|---|---|---|---|---|---|
| [reverify](https://github.com/2akouwu/reverify) | MIT | 0.11.0, `f32ea84ccd6bb2aff90eca711ccfdbf04e6b8923` | `reverify/verifier.py`, `reverify/ledger.py`, `BENCHMARK.md`, `EXAMPLE.md`, `pyproject.toml`, `LICENSE` | fixed `kind` + `params` primitives; the result record shape; verdict constants; `receipt()` field list; reporting false VERIFIED with a 95% Wilson upper bound | its 22 binary-analysis primitives; its per-artifact ledger; any code |
| [AgentClaimGuard](https://github.com/konoeph/AgentClaimGuard) | Apache-2.0 | `main`, `5b2646620709fedc2873470622501623f065ee25` | README, `agentclaimguard/core/*`, `agentclaimguard/validators/*`, `policies/generic_numeric.yaml`, `docs/*`, `examples/numeric_conclusion/*` | claim field skeleton (`id`, `type`, `confidence`, free-form metadata); reference-style evidence binding; the `required` / `found` pair behind `expected` / `actual` | its validators (none recompute a value); pydantic / PyYAML runtime; any code |
| [codex-plugin-cc](https://github.com/openai/codex-plugin-cc) | Apache-2.0 | 1.0.6, `db52e28f4d9ded852ab3942cea316258ae4ef346` | `commands/adversarial-review.md`, `commands/rescue.md`, `prompts/adversarial-review.md`, `schemas/review-output.schema.json`, `scripts/codex-companion.mjs` | command parameters and output shapes documented in `skills/crosscheck/SKILL.md`; strict schema style (`additionalProperties: false`, everything required); severity ladder and confidence field | the plugin itself; any call layer; the headless path was not tested |
| [attest](https://github.com/peace-orefejo/attest) | Apache-2.0 | `9a4cc119934992e1fd09a3cb3055560a121a1b1f` | `src/attest/results.py`, `src/attest/checks/claim_findings.py`, `pyproject.toml` | the rule "a missing verdict is never a pass"; the `pass` / `review` / `block` mapping in `docs/PROTOCOL.md`; reporting claim coverage separately from the score | its model calls and its seven runtime dependencies; any code |
| [flow-next](https://github.com/gmickel/flow-next) | MIT | `93164259028c92f2a06342bca8955a8232f8e870` | README, `plugins/flow-next/references/fix-gate-receipt.md` | the fail-closed receipt idea: a receipt is issued only when the run is fully known | its plugin and workflow; any code |
| [skill-codex](https://github.com/Arystos/skill-codex) | MIT | 0.10.0, `91b25a6dc444605d47bb91411da5a049ab022cc2` | `skills/codex-bridge/SKILL.md` | four rules for using a second model's opinion: structured fields, no style issues, an empty review is legal; audit each finding before acting; cap the fix loop at three rounds; fail soft | its MCP bridge; any code |

## Examined, nothing borrowed

| Project | License | Why it was not used |
|---|---|---|
| [frictionless-py](https://github.com/frictionlessdata/frictionless-py) | MIT | 21 runtime dependencies; only `pyproject.toml` was read (the archive download timed out) |
| [jsonschema](https://github.com/python-jsonschema/jsonschema) | MIT | 4.27.0; not added as a dependency, and not available on the machine used, so schema checks use the small validator in `crosscheck/minischema.py` |
| [Callimachus](https://github.com/SNatangelo/Callimachus) | AGPL-3.0 | recorded only; not downloaded, not read, not merged |
| GitHub search candidates (`deepseek-harness-pr-review`, `verdict-mcp`, `qwed-verification`, `ClaimeAI`, `bmlibrarian_lite`) | mixed | dependency manifests read only; each carries an SDK, a framework or a non-Python runtime |

Full notes, including what was not verified, are in
[`docs/research/BORROW_CHECK_V01.md`](research/BORROW_CHECK_V01.md).

## This project

MIT, Copyright (c) 2026 Zhang Yuhang (张宇航). See [`LICENSE`](../LICENSE).
