# BORROW_CHECK_V01：借用扫描（C0b）

- 日期：2026-12-13。执行者：豆包。时间盒：30 分钟（实际约 35 分钟）。
- 方法：GitHub REST API（未登录，只读 GET）+ `git clone --depth 1` / `codeload.github.com` 压缩包，下载到 `.cache/vendor/`（不入库、不推送）后**只读**，不执行其中任何脚本、不安装其依赖。
- 裁定规则（来自 `TODO.md` C0b）：**某个 MIT / Apache 工具能替我们省 >100 行且不引入运行时依赖，就并入**（保留许可证与来源登记）；运行时依赖保持为零，开发依赖（如 jsonschema）允许。

## 0. 结论先行

**没有任何一个工具满足并入条件。** 四个点名工具里：reverify 与 codex-plugin-cc 借格式与用法（不复制代码）；frictionless-py 因 21 个运行时依赖被排除；jsonschema 只作开发期可选的交叉校验，不进项目依赖。自搜的 30 个仓库里，离"主张-证据-verdict"最近的四个人选全部带运行时依赖（LLM SDK / pydantic / fastapi）或不是 Python 标准库，均不并入。补充核实的 attest / flow-next / skill-codex（见 §9）同样不并入，只借设计与写法。

| 工具 | 许可证 | 版本 / 提交 | 运行时依赖 | 裁定 |
|---|---|---|---|---|
| `2akouwu/reverify` | MIT | 0.11.0 / `f32ea84`（2026-09-07） | 无（`dependencies = []`） | **借格式**：结果记录、verdict 常量、`receipt()` 字段、基准口径。不复制代码 |
| `frictionlessdata/frictionless-py` | MIT | `a89290d`（HEAD，2026-12-13 取） | 21 个（petl / attrs / pydantic / typer / jsonschema / requests …） | **不并入**：违反"运行时零依赖" |
| `python-jsonschema/jsonschema` | MIT | 4.27.0 / `c17aa66` | attrs、jsonschema-specifications、referencing、rpds-py；`requires-python >= 3.12` | **仅开发期可选**：C6 用标准库最小校验器；本机**没有**可用的 jsonschema（见 §3），不写入项目依赖 |
| `openai/codex-plugin-cc` | Apache-2.0 | 1.0.6 / `db52e28` | Node.js ≥ 18.18；需 ChatGPT 订阅或 OpenAI API Key | **借用法**：命令参数与输出格式写进 `skills/crosscheck/SKILL.md`，不 vendor、不实现调用层 |
| `peace-orefejo/attest` | Apache-2.0 | `9a4cc11`（PyPI `agent-attest`） | anthropic、pydantic、typer、instructor 等 7 个 | **不并入**（必须调模型）；**借设计**：verdict / disposition 命名与"缺 verdict 不得算通过"的规则，见 §9 |
| `gmickel/flow-next` | MIT | `9316425` | 插件形态（Claude Code / Codex / Cursor） | **不并入**；作为 README 相关工作，并借"门禁凭据（fail closed）"的思路，见 §9 |
| `Arystos/skill-codex` | MIT | 0.10.0 / `91b25a6` | Node；经 MCP 调 Codex CLI | **不并入**；借它 SKILL.md 里调用与审计第二方意见的写法，见 §9 |

## 1. reverify（MIT，2akouwu/reverify）

读到的文件：`reverify/verifier.py`（1264 行）、`reverify/ledger.py`（627 行）、`BENCHMARK.md`、`EXAMPLE.md`、`pyproject.toml`、`LICENSE`。

### 1.1 可直接照抄做法的部分

| reverify 的做法（原文位置） | 我们的做法 |
|---|---|
| 模块级 verdict 字符串常量（`verifier.py` L69–73：`VERIFIED / REFUTED / INCONCLUSIVE / OBSERVED / INVALIDATED`） | 四档常量 `VERIFIED / REFUTED / UNVERIFIABLE / INVALID`；第三档按已定决定叫 `UNVERIFIABLE` |
| `Claim` dataclass + `from_dict()`（L82–123）：`kind` 必填，`params` 缺省时把非元字段当参数；`note` 明确"never verified" | `claims.json` 的 `kind` + `params` + 可选 `note`；`note` / `text` 不参与判定（SPEC §4 已如此规定） |
| 分发：`getattr(self, f"_check_{claim.kind}")`，找不到 → `INCONCLUSIVE`（L225–239） | 同样按 `kind` 分发；**不同点**：未知 `kind` 我们给 `INVALID`（SPEC §3），不是 UNVERIFIABLE |
| 结果记录 `_result()`（L1022–1032）：`{id, kind, note, depends_on, verdict, detail, evidence, params}` | `{id, kind, verdict, evidence, detail}`（SPEC §4）；`depends_on` 推迟到 v0.2 |
| 失败时 `evidence` 同时带 `expected` 与 `actual`，并附旁证（`_check_int_at` L337–347：`actual` + `expected` + `nearest_offset_of_expected`） | 失败必须同时有 `expected` 与 `actual`；旁证只在便宜时给（例如 `text_number` 抽出数字列表、`csv_cell` 给出匹配行数） |
| `receipt()`（L196–215）：`binary_sha256`、`binary_size`、工具版本、`python`、`platform`、`engines`、`generated`（UTC ISO8601）、`replay`（复现命令） | verify 报告里带同构的 `receipt`：`pack_sha256`、`crosscheck` 版本、`python`、`platform`、`generated`、`replay`。字段清单照抄，代码自己写（约 15 行） |
| `ledger.py` 的 `_EVIDENCE_KEEP` 白名单 + `compact_evidence()`（L61–68、L148–150）：入台账只留白名单里的证据键 | 我们的 evidence 本身很小，不需要白名单；v0.2 台账再借这个思路 |
| `BENCHMARK.md` L28–30 的口径：**false VERIFIED**（错误主张被接受）是安全失败、必须为 0；用 **95% Wilson 上界**解释"0 of N 说明了什么、没说明什么" | `bench` 同时输出召回率与 false VERIFIED + Wilson 上界（SPEC §7.5 已规定） |

### 1.2 明确不借的部分

- 22 个 `kind` 全是二进制逆向专用（字节、节区、导入表、模拟执行、调用图），与 CSV / 文本 / 统计无关。
- CORE 风格的"信息量加权"（`base_weight` / `derivable_from_facts` / `grounded_score`，L1061–1235）：需要事实表与先验，超出 v0.1。
- `depends_on` + `INVALIDATED` 传播（L1039–1052）：v0.2 再做。
- 它的 ledger 是**按产物 sha256 建档的单个 JSON**（facts / refuted / observed / runs），目的是让已核实事实跨上下文存活，不是追加式审计台账；我们仍按已定决定写追加式 JSONL 的**格式规范**（v0.2 实现）。

## 2. frictionless-py（MIT）

- 证据：`pyproject.toml`（HEAD `a89290d`）`dependencies` 共 21 项：`petl`、`marko`、`attrs`、`jinja2`、`pyyaml`、`isodate`、`rfc3986`、`chardet`、`pydantic`、`requests`、`humanize`、`tabulate`、`jsonschema`、`referencing`、`simpleeval`、`typer`、`validators`、`python-slugify`、`python-dateutil`、`typing-extensions`。
- 裁定：**不并入**。它能替我们做的只有"更稳地读 CSV + 表格 schema 校验"，而 `csv.DictReader` 读表只要十几行；代价是 21 个运行时依赖，与"纯标准库"直接冲突。
- 下载情况：完整压缩包体积大、下载多次超时，**只读到 `pyproject.toml`**；结论完全由依赖清单决定，不依赖其余源码。

## 3. jsonschema（MIT）

- 版本 4.27.0（仓库 HEAD 的 `CHANGELOG.rst` 首条），提交 `c17aa66`，`requires-python >= 3.12`，依赖 `attrs`、`jsonschema-specifications`、`referencing`、`rpds-py`。HANDOFF 记的 4.26.0 是 PyPI 上的版本，两者不冲突（本项目两个版本都不用）。
- 裁定：**不进项目依赖**。C6 按 SPEC 用 `tests/` 里一个只用标准库的最小校验函数（必填字段 + `additionalProperties`）。本机 `python3 -c "import jsonschema"` 虽不报错，但解析到的是没有分发元数据的命名空间包（`__file__` 为 `None`、`importlib.metadata.version("jsonschema")` 抛 `PackageNotFoundError`），**不可用**；按规则我们不在项目里装依赖，因此也不做安装后的交叉校验。
- 学到的一条写法：schema 用 `additionalProperties: false` + `required` 的严格风格，与 codex 的 `review-output.schema.json` 一致，我们两个 schema 照此写。

## 4. openai/codex-plugin-cc（Apache-2.0）

读到的文件：`plugins/codex/commands/{adversarial-review,rescue,review}.md`、`plugins/codex/prompts/adversarial-review.md`、`plugins/codex/schemas/review-output.schema.json`、`plugins/codex/scripts/codex-companion.mjs`（1073 行）与 `scripts/lib/{args,render,codex}.mjs`、`README.md`、`plugins/codex/.claude-plugin/plugin.json`（版本 1.0.6）。

### 4.1 真实入口与参数（原文）

`scripts/codex-companion.mjs` 的 `printUsage()`（L75–86）：

```
node scripts/codex-companion.mjs review [--wait|--background] [--base <ref>] [--scope <auto|working-tree|branch>]
node scripts/codex-companion.mjs adversarial-review [--wait|--background] [--base <ref>] [--scope <auto|working-tree|branch>] [focus text]
node scripts/codex-companion.mjs task [--background] [--write] [--resume-last|--resume|--fresh] [--model <model|spark>] [--effort <none|minimal|low|medium|high|xhigh>] [prompt]
node scripts/codex-companion.mjs status [job-id] [--all] [--json]
node scripts/codex-companion.mjs result [job-id] [--json]
node scripts/codex-companion.mjs cancel [job-id] [--json]
```

- `commands/adversarial-review.md` L47–54：前台执行 `node "${CLAUDE_PLUGIN_ROOT}/scripts/codex-companion.mjs" adversarial-review "$ARGUMENTS"`，并要求**原样返回 stdout**。
- 参数解析（L712–719）：`review` / `adversarial-review` 接受 `--base`、`--scope`、`--model`、`--cwd` 与布尔 `--json`、`--background`、`--wait`；**位置参数拼成 focus text**。
- `task`（L762–769）额外接受 `--prompt-file`、`--write`、`--resume-last|--resume|--fresh`，提示词可来自位置参数、文件或管道 stdin。
- `commands/review.md` 路径要求把 stdout 原样返回；`/codex:review` 不接受 focus text（L274–280 明确报错并建议改用 `adversarial-review`）。
- README "Requirements"（L16–20）：**ChatGPT subscription (incl. Free) or OpenAI API key**；**Node.js 18.18 or later**。

### 4.2 输出格式（原文）

- `schemas/review-output.schema.json`（87 行）：顶层 `verdict`（`approve` | `needs-attention`）、`summary`、`findings`、`next_steps`，`additionalProperties: false`；每条 finding 必填 `severity`（`critical` | `high` | `medium` | `low`）、`title`、`body`、`file`、`line_start`、`line_end`、`confidence`（0–1）、`recommendation`。
- 该 schema 被作为 `outputSchema` 传给 app server（`codex-companion.mjs` L68、L415；`lib/codex.mjs` L1141），`lib/render.mjs` L28–66 按 `verdict` / `findings` 解析，说明模型输出是符合该 schema 的 JSON。
- **stdout 的两种形态**（L91–101、L661–664）：不带 `--json` 时打印**渲染后的文本**（`Verdict: …`、逐条 finding）；带 `--json` 时打印 payload `{status, threadId, rawOutput, touchedFiles, reasoningSummary}`，`rawOutput` 才是模型的原始输出。要落盘成文件就取 `--json` 的 `rawOutput`。
- 与我们的关系：字段骨架重叠、语义不同——它用 `file` + 行号定位、用置信度表达不确定；我们要的是"被审主张 + 证据指针 + 四档 verdict"。**只借风格**：`additionalProperties: false`、severity 分档、`confidence` 0–1。

### 4.3 目标选择带来的用法约束（重要）

`adversarial-review` 的审查目标是 **git 状态**：`working-tree` / `branch` / `--base <ref>`（`commands/adversarial-review.md` L42–45）。命令文档 L28 写明"把未跟踪的文件或目录也当作可审对象"。因此：

- 产物包必须放进一个 git 工作区（未跟踪目录即可）才审得到；
- 真正与 diff 无关的任意任务走 `task`（即 `/codex:rescue`），并用 `--write` 让 Codex 直接把 `review_report.json` 写盘。

### 4.4 不采用 / 未验证

- 不启用 review gate（Stop hook）、不用 `/codex:review`（理由见 `docs/ARCHITECTURE_DRAFT.md` §1）。
- **未验证**：headless（无 Claude Code 会话）调用；`--json` 的 `rawOutput` 在真实运行中是否严格通过 schema（本仓库不调用任何模型，按规则不实测）。
- 上游维护风险：最近推送 2026-07-08；不 vendor、不依赖内部实现，上游变动不会破坏本仓库。

## 5. AgentClaimGuard（Apache-2.0）

本轮未重复下载：源码级评估已在 `docs/ARCHITECTURE_DRAFT.md` §6.1 完成，结论是**不作底座**，只借三处字段设计（`id / type / confidence / metadata` 骨架、`evidence_refs` 引用式绑定、`required` 与 `found` 这一对"期望 vs 实际"）。

## 6. 自搜：三组关键词各看前 10（GitHub `search/repositories`，按 stars 排序）

| 关键词 | 命中总数 | 值得注意的前几名 |
|---|---|---|
| `llm review claims verification` | 54 | `nexpeakcore/deepseek-harness-pr-review`（MIT，43★，"verifies PR descriptions claim-by-claim"）、`PyModel/verdict-mcp`（MIT，2★，"Typed judgment tools for coding agents over MCP: verify claims…"）、`peace-orefejo/attest`（Apache-2.0，20★，见下） |
| `agent output verification` | 566 | `QWED-AI/qwed-verification`（Apache-2.0，81★，"deterministic verification of LLM outputs"）、`peace-orefejo/attest`（Apache-2.0，20★，"verifies each claim against the agent's real tool outputs"） |
| `ai report fact check` | 236 | `BharathxD/ClaimeAI`（MIT，109★，LangGraph 事实核查，2025-10 后无更新）、`hherb/bmlibrarian_lite`（**AGPL-3.0**，只读不并入） |

逐一查了最接近的四个的依赖清单（只读 `pyproject.toml` / `package.json`）：

| 仓库 | 运行时依赖 | 裁定 |
|---|---|---|
| `peace-orefejo/attest` | `anthropic`、`pydantic`、`typer`、`python-dotenv`、`instructor`、`regex`、`pyyaml` | 不并入：必须调模型 + 7 个依赖 |
| `QWED-AI/qwed-verification` | `fastapi`、`uvicorn`、`pydantic[email]` 等（另有 Dockerfile、`qwed_sdk/`） | 不并入：服务化 + 重依赖 |
| `nexpeakcore/deepseek-harness-pr-review` | `deepseek-harness-sdk`、`pyyaml` | 不并入：绑定自家 SDK，且面向 PR 而非产物包 |
| `PyModel/verdict-mcp` | 根 `package.json` 无依赖，但为 `packages/*` monorepo、Node ≥ 22 | 不并入：非 Python 标准库；**未深查**各子包 |

结论：自搜没有找到"零运行时依赖 + 面向数据分析产物 + 主张级确定性核对"的现成件；这与 `docs/research/SURVEY.md` §3 的判断一致。**只记录，不并入。**

## 7. 本轮对实现的影响（写进后续步骤）

1. `verify.py`：按 reverify 的 `_result()` / verdict 常量 / `receipt()` 字段清单写，evidence 失败必带 `expected` + `actual`。
2. `bench.py` + `stats.py`：false VERIFIED 必须单列，并给 Wilson 上界。
3. `schemas/*.json`：照 codex 的严格风格（`additionalProperties: false` + `required`）。
4. `skills/crosscheck/SKILL.md`：写清 `adversarial-review` 的参数、git 目标限制、`--json` 的 `rawOutput` 落盘方式，以及"非 diff 任务用 `task --write`"；同时写明插件不可用时退化为人工把 pack 交给任意第二模型按 `prompts/reviewer.md` 审。

## 8. 未验证清单

- frictionless-py：除 `pyproject.toml` 外的源码**未读**（压缩包下载超时）。
- codex-plugin-cc：headless 调用、`--json` 实际输出、额度消耗**均未实测**（不调模型）。
- `PyModel/verdict-mcp` 子包依赖未查。
- attest：只读了 `results.py` 与 `checks/claim_findings.py` 两个文件（结论只用到这两处）；未读其 docs 站与基准。
- flow-next：只读了 README 与 `references/fix-gate-receipt.md`；未读 `impl-review` / `spec-completion-review` 的完整流程。
- skill-codex：只读了 `skills/codex-bridge/SKILL.md`；未读其 MCP server 实现。
- 各仓库"最近推送时间"只是 API 字段，不代表维护质量。

## 9. 补充核实（按 `../BORROW_FINDINGS_20261213.md` C 节）

> 这一节是 C0b 的补充：审查者已查过的三件（attest、flow-next、skill-codex）在这里读源码确认，并写清对我们实现的影响。

### 9.1 attest（Apache-2.0，`peace-orefejo/attest`，提交 `9a4cc11`）

读到的文件：`src/attest/results.py`、`src/attest/checks/claim_findings.py`、`pyproject.toml`（依赖 `anthropic`、`pydantic`、`typer`、`python-dotenv`、`instructor`、`regex`、`pyyaml`）。

**它的结果形状**（`results.py` 原文）：

- `Finding`：`severity`（`pass` | `warn` | `fail`）、`verdict`（字符串）、`subject`、`reason`、`evidence`（引文，可空）、`step`、`metadata`、`disposition`。
- `CheckResult`：`check`、`passed`、`score`、`summary`、`findings[]`、`metadata`、`prompt_version`。
- `Report`：`results[]`、`metadata`，以及计算字段 `overall_score`、`passed`、`checks_passed`、`verdict`（`pass` | `review` | `block`，取所有 finding 里最严的 disposition）、`blocking[]`、`scores`、`claim_coverage`。
- 主张级三档（`claim_findings.py` L12–20）：`supported` → `pass`，`unsupported` → `fail`，`unverifiable` → `warn`。

**两条值得借的规则**（原文语义）：

1. `with_missing_claims()`（L113–127）："A verifier that drops claims must not make the answer look verified: a missing verdict is inconclusive (`checked` is false), never a pass."——**缺 verdict 记为 unverifiable，绝不算通过**。这正是我们"不确定必须写 unverifiable，不得猜"的现成先例。
2. `claim_coverage`（`results.py` L131–150）：把"被核对的主张占比"与"得分"分开报——"1 claim checked out of 40 can still score 1.0"。我们的 bench 表里召回率与 false VERIFIED 本来就是分开的两列，口径一致。

**对我们的影响**：

- `schemas/review_report.schema.json` **保持 SPEC §8 的字段与四档不变**（`supported` | `refuted` | `unverifiable`），在 `PROTOCOL.md` 里加一张**映射表**：attest 的 `pass / review / block` ↔ 我们的四档 verdict；并注明它主张级用 `unsupported`、我们用 `refuted`（语义相同：证据不支持）。不直接改 SPEC 的枚举，因为 C6 的校验测试与 bench 的判定都按 SPEC 写。
- README "相关工作"写清差异：attest 核对的是**智能体运行记录（工具输出）**，我们核对的是**分析产物包里的数值、样本量、方向、哈希**。
- **不写"首创"**（HANDOFF 与 BORROW_FINDINGS 都要求）。

### 9.2 flow-next（MIT，`gmickel/flow-next`，提交 `9316425`）

- README L14："It can have Claude Code build a feature and Codex review it. To block the change, the reviewer has to show how it breaks. The builder fixes it and sends the change back for another look."；L115："By default, One looks for a reviewer from another model family. A reviewer rechecks the fixes."
- 门禁凭据（`plugins/flow-next/references/fix-gate-receipt.md`）：只有"完整门禁命令 + 树干净 + 命令串完全一致"才发 receipt，**任何不确定就不发（fail closed）**，后续门禁宁可重跑。
- 差异：它是**写代码**场景（spec → PR）的跨模型评审；我们面向**数据分析产物**（报告 + 主张 + 数据文件），不重叠。
- 借一条思路：我们的 verify 报告带 `receipt`（复现命令 + 哈希），同样遵循"不确定就不发凭据"——报告里的 `pack_sha256` 与 `replay` 命令只由实际运行产生。

### 9.3 skill-codex（MIT，`Arystos/skill-codex` 0.10.0，提交 `91b25a6`）

读 `skills/codex-bridge/SKILL.md`（231 行）。它是经 MCP 工具 `codex_exec` 调 Codex CLI 的桥，**不是**我们用的 `codex-plugin-cc` 路径；只借它写"第二方意见"的规矩：

1. 审查提示词固定要求结构化字段：severity、category、file/line、description、suggested fix，并明确"不要报风格问题""空审查是合法结果"。
2. **审计每条 finding 再采信**：逐条分类 keep / rewrite / drop / new，只有带证据的才留下；"Codex is a peer, not an authority"。
3. 修复循环**最多 3 轮**，防止额度失控。
4. **Fail soft**：Codex 不可用（未装、认证过期、离线）就说明并继续，不卡住用户。

这四条写进 `prompts/reviewer.md` 与 `skills/crosscheck/SKILL.md`：审查者必须按 schema 输出、每条 finding 引用 claim id 或行号、缺证据写 `unverifiable`、修复循环设上限、插件不可用时退化为人工交给任意第二模型。

### 9.4 Callimachus（AGPL-3.0，`SNatangelo/Callimachus`）

**只记录，不下载、不并入**（AGPL 只读和评估）。它做科学稿件的引用与论点核验，与本项目方向相邻；按 BORROW_FINDINGS 的要求由审查者评估。
