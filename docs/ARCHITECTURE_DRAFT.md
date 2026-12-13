# ARCHITECTURE_DRAFT：融合架构草案（X0 之后、X1 之前的门禁件）

- 日期：2026-12-13。依据：`docs/research/SURVEY.md` 的实查结果。
- 状态：**待作者批准**。批准前不写 X1 代码。
- 本草案不调用任何外部模型接口，不写入任何 Key；所有"AI 审查"环节只描述用法，不实现。

## 1. 用哪些现成件，各放哪一层

| 层 | 职责 | 用什么 | 谁写 |
|---|---|---|---|
| L0 产出 | 产出分析/代码与主张 | Claude Code 会话（作者机器） | 不属于本项目 |
| L1 产物包 | 把结论、主张、证据指针、数据打成一个可哈希的目录 | 约定 + `manifest.json` | **我们**（约定与 schema） |
| L2 确定性检查 | 数值、计数、哈希、样本量逐条核对 | `crosscheck verify` | **我们**（纯标准库） |
| L3 启发式基线 | 规则程序抓因果措辞、方向写反、组名互换、单位不一致 | `crosscheck heuristic-baseline` | **我们**（规则程序，非 AI） |
| L4 AI 审查 | 语义与未覆盖项的独立第二方审查 | `openai/codex-plugin-cc` v1.0.6（Apache-2.0）的 `/codex:adversarial-review` 或 `/codex:rescue` | 借调用层，**我们只写用法** |
| L5 报告与台账 | 审查报告 schema 校验 + 追加式 JSONL | `crosscheck ledger` | **我们** |
| L6 基准 | 植入错误、记真值、给召回/精确/分类型漏检 | `crosscheck bench` | **我们** |

**不采用的现成件及理由：**

- `PAL MCP`（`BeehiveInnovations/pal-mcp-server` v9.8.2，Apache-2.0）：作为 L4 备选记录，**不作主路径**。它的 `codereview` / `consensus` 产出自由文本，不产出"主张-证据-verdict"结构；`consensus` 是多模型投票，不是独立第二方按固定规则审；`clink` 能否复用 Codex CLI 登录态未验证。
- `codex-plugin-cc` 的 `/codex:review`：**不用**。它只审 git 状态（working-tree / branch diff）、只读、不接受自定义关注点，审不了非 diff 的产物包。
- `codex-plugin-cc` 的 review gate（Stop hook）：**不启用**。README 自带警告，可能形成长时间 Claude/Codex 循环并快速消耗额度。
- LLM 评估框架（promptfoo / deepeval / ragas / inspect_ai / openai-evals）：**不采用**。它们靠 LLM 打分并引入第三方依赖，与"不调模型、纯标准库、确定性可测"冲突。只借一个概念：faithfulness＝结论能否由证据推出。
- Claude Code 自带 `/code-review`：**已确认不采用**。据作者环境的技能说明，它针对当前 diff 或指定 PR／分支／路径，与 `/codex:review` 同类，审不了产物包。来源是技能说明，**未实测**。
- `AgentClaimGuard`（Apache-2.0）：**确实不适用**作 L2 底座，源码级依据见 §6；只借三处字段设计。

## 2. 它们之间怎么连（数据流）

```
L0 产出者
   │  写出
   ▼
L1 产物包  report.md + claims.json + data/*.csv + manifest.json
   │                                    │
   │ manifest 记录各文件 sha256        │
   ├──────────────┬─────────────────────┤
   ▼              ▼                     ▼
L2 verify    L3 heuristic-baseline   L4 AI 审查（Codex）
   │              │                     │  读产物包 + L2/L3 结果，
   │              │                     │  按 prompts/ 写 review_report.json
   └──────┬───────┴─────────────────────┘
          ▼
L5 ledger：schema 校验 → 追加 ledger.jsonl
          {ts, reviewer_id, pack_sha256, report_sha256, verdict 汇总}

L6 bench（旁路，不进主流程）
   干净产物包 → 植入错误生成器 → truth.json
   → 分别跑 L2 / L3 → 打分器对比 truth → 召回率 / 精确率 / 分类型漏检
```

连接约定（X1 要写死）：

- **同一个 id 空间**：`claims.json` 每条主张有稳定 id；L2、L3、L4 的每条发现都必须引用它；L6 的真值也用它。否则打分会被文本匹配污染。
- **AI 审查者读 L2/L3 的结果，不重算数值**：它的职责是语义类与未覆盖项，避免重复劳动和"两个模型算出不同数"的噪声。
- **报告落盘**：L4 的结论必须写成文件（`review_report.json`），L5 才能算哈希入台账；stdout 只作人工查看。
- **台账只记哈希与汇总**，不复制报告正文，保持追加式、可审计。
- **L3 与 L4 结果永不混排**：所有输出、报告、README 统一叫 `heuristic-baseline`，不得用"AI 审查者"描述它。

## 3. 我们自己写的部分与规模

| 模块 | 形态 | 预估规模 | 备注 |
|---|---|---|---|
| `docs/PROTOCOL.md` | 文档 | 300–400 行 | 角色、流程、证据指针定位规则、id 规则、建设性条文 |
| `schemas/review_report.schema.json` | JSON Schema | ~120 行 | 借 codex 的 severity 四档与 `confidence` 0–1、`additionalProperties: false` 风格 |
| `schemas/claims.schema.json` | JSON Schema | ~100 行 | 主张清单与证据指针 |
| `crosscheck verify` | Python 标准库 | 400–600 行 | 固定 6–8 个检查原语，**不做通用表达式求值** |
| `crosscheck heuristic-baseline` | Python 标准库 | 200–300 行 | 关键词识别因果措辞、数值符号对比判方向、组名集合对比、单位关键词 |
| `crosscheck ledger` | Python 标准库 | ~120 行 | schema 校验 + 追加 JSONL（**超出原里程碑清单，见 §4 待确认**） |
| `crosscheck bench` 生成器 | Python 标准库 | 250–350 行 | 7 类植入错误 + 真值 |
| `crosscheck bench` 打分器 | Python 标准库 | 200–250 行 | 召回 / 精确 / 分类型漏检；预留导入外部审查结果 |
| `skills/crosscheck/SKILL.md` + `AGENTS.md` + `prompts/` | 文本 | 400–600 行 | 只写用法，不实现调用层 |
| 合成组学示例 + `docs/DATA.md` | 脚本 + 文档 | 150–250 行 | 100% 脚本生成，组名 A/B，物种名 `Taxon_01`，写明随机种子 |
| `README.md` | 文档 | ~200 行 | Built on / What we added 两栏、实测基准表、诚实限制 |
| 测试 + CI | Python + yml | 300–400 行 + ~30 行 | 只在 ubuntu 跑标准库测试 |

合计约 2500–3500 行，其中代码约 1500–2200 行。全部是文件与标准库脚本：没有服务器、数据库、网页。本表是**全量规模**；v0.1 的最小路径与 v0.2 的推迟项见 §7。

## 4. 已知风险与未验证假设

**必须先答的两个（作者点名）：**

- **R1 `codex-plugin-cc` 能否非交互调用**：只在一条路径上成立——`commands/review.md` 写明前台执行 `node "${CLAUDE_PLUGIN_ROOT}/scripts/codex-companion.mjs" review "$ARGUMENTS"` 并把 stdout 原样返回，因此"前台 `--wait` + stdout 落盘成文件"可行。**headless / 无 Claude Code 会话未验证**，且按规则我不能实测。缓解：X4 只写这条路径；台账只依赖落盘文件，不依赖会话。
- **R2 是否需要订阅或 Key**：README "Requirements" 原文为 "ChatGPT subscription (incl. Free) or OpenAI API key."，并说明使用本机 Codex CLI 的登录态、不另起 runtime。**作者有 ChatGPT 订阅 → 满足，不需要 OpenAI API Key。** 本仓库仍不写入任何 Key，只在文档写明前提。

**其余风险：**

- **R3 上游维护**：codex-plugin-cc 最近推送 2026-07-08（距今约 5 个月）、555 个 open issue、依赖 Codex app server 协议（`prebuild` 需 `codex app-server generate-ts`）。缓解：不 vendor、不依赖其内部实现；X4 写明"插件不可用时退化为人工把产物包交给任意第二模型按 `prompts/` 审"。
- **R4 AI 产出不保证合规 JSON**：L5 做 schema 校验，校验失败记为 invalid、不入台账，不猜不补。
- **R5 语义类召回率本地无数字**：L4 结果由 Claude Code 在作者机器上回填；L6 本地只给 L2 与 L3 两个数字，并明确写出"确定性检查抓不住的比例"与"启发式基线抓不住的比例"。
- **R6 L3 被误读成 AI**：命名与文档统一为 `heuristic-baseline`，输出文件、报告表、README 均不得与 AI 结果混排。
- **R7 Python 版本**：本机 3.14.4，X6 的 CI 版本需对齐。
- **R8 仍未验证**：PAL `clink` 的认证方式（是否复用 Codex CLI 登录态）；`claude-in-codex`（仓库名搜索无结果）。已解除：Claude Code 自带 `/code-review`（见 §1）、AgentClaimGuard 的字段与实现（见 §6）。

## 5. 裁定状态

已裁定：L4 落点用 `/codex:adversarial-review` 或 `/codex:rescue`（采纳）；新增 `crosscheck ledger`（批准）；架构有条件批准。

待裁定（见 §7.3）：`crosscheck ledger` 是否随 v0.1 一起做；heuristic-baseline 在 v0.1 只做 2 类规则是否接受；bench 在 v0.1 只植入 5 类错误是否接受。

## 6. AgentClaimGuard 与 reverify 的实测评估（2026-12-13）

### 6.0 读了什么

- **AgentClaimGuard** `main` 分支源码（codeload 压缩包取到临时目录，**未安装、未运行**）：README 全文 395 行；`pyproject.toml`；`agentclaimguard/core/` 全部 7 个模块（claim / evidence / tool_result / result / policy / verifier / runtime）；`agentclaimguard/validators/` 全部 5 个模块；`extractors/claims.py` 前 60 行；`policies/generic_numeric.yaml`；`examples/numeric_conclusion/`（`policy.yaml`、`sample_blocked.json`）；`docs/concepts.md`、`docs/limitations.md`、`docs/support_checkers.md`、`docs/schema_spec.md`、`docs/evaluation.md`。README 引用的 9 个文件逐个核对，全部存在。
- **reverify** `main` 分支源码（同样方式）：`pyproject.toml`；`reverify/verifier.py` 的 verdict 常量、`Claim` dataclass、`Verifier.verify` / `verify_all` / `receipt` / `_result` / `_apply_dependencies` / `summarize` / `claim_key`；`reverify/ledger.py` 的记录结构与 `_EVIDENCE_KEEP`；`EXAMPLE.md` 前 50 行；`BENCHMARK.md` 的指标定义行。
- 未安装的原因：AgentClaimGuard 运行依赖 pydantic 与 PyYAML，按规则 5 装之前须先问作者；结论已由源码确定，试装不改变结论。

### 6.1 AgentClaimGuard：结论 = 确实不适用（作 L2 底座）

字段（`core/claim.py`、`core/evidence.py`、`core/tool_result.py` 原文）：

```
Claim      : id, text, type, verdict(可选上游), evidence_refs[], tool_result_refs[], confidence(0–1), metadata{}
Evidence   : id, type, source, locator, content(str), metadata{}
ToolResult : id, tool_name, status(success|error|skipped), input, output, evidence_refs[], metadata{}
```

五个 validator 全部读完，做的事只有这些：

| validator | 实际检查 |
|---|---|
| citation_binding | `evidence_refs` / `tool_result_refs` 是否都能在表里找到 |
| evidence_required | 引用到的证据里，某 `type` 的条数是否 ≥ `min_count` |
| tool_required | 某 `tool_name` 的结果是否存在且 `status == "success"` |
| forbidden_verdict | 无引用／数值主张无工具结果／无证据却给确定性 verdict／以 `model_memory` 为权威 |
| conflict_check | 证据 `metadata` 里显式标注的冲突 |

**没有一个比较数值。** `locator` 是纯字符串，没有任何代码解释它；`content` 是自由文本，不解析。

决定性证据（`docs/limitations.md` 原文）："It does not independently recalculate the business metric unless a calculator tool result is provided and referenced."——即使提供了工具结果，它也只检查 `status == "success"`，不重算。它的 numeric 示例（`examples/numeric_conclusion/sample_blocked.json`）：主张"Revenue increased by 15%"配两条 `source_fact`、不配 calculator 结果 → `blocked / tool_required / insufficient_evidence`。115 与 100 是否等于 15%，它从不看。

**回答三个问题：**

1. **能否作 L2 底座、只补我们的原语？** 不能。文件哈希、CSV 单元格值、行列数、带容差均值、文本数值一致、样本量 n——六个原语都需要"取实际值 → 比较 → 容差"，它一个都不提供。以它为底座等于我们写全部核心逻辑，只借到 pydantic 模型与 YAML 策略加载器。
2. **与 `claims.json` 是否兼容？改我们的格式去适配它是否更划算？** 不兼容，且不划算。
   - 兼容的四处：稳定 id、`type` 作策略键、`confidence` 0–1、`metadata` 逃生舱、`evidence_refs` 引用式绑定（不内联证据）——这几点我们本来就要做。
   - 不兼容的三处关键：① 它是 claims + evidence + tool_results **三张表**，证据内容放在 `Evidence.content` 自由文本里，我们要的是**结构化证据指针 + 期望值 + 容差**；② 它的 `verdict` 是"上游给的 verdict"（可为空），输出 status 是 8 档（passed / blocked / need_check / insufficient_evidence / conflicting_evidence / tool_required / tool_error / repair_required），语义是"是否允许输出"，不是"主张是否被证据支持"；③ 它没有 `depends_on`、没有 `observe`、没有 severity / rationale / suggested_fix。
   - 适配代价：引入 pydantic + PyYAML（放弃纯标准库）；把证据指针塞进 `metadata`（它不解释）；把期望值与容差塞进 `ToolResult.input/output` 假装成工具结果（它只看 status）。形似神不似，还丢掉最核心的确定性比较。
3. **依赖、许可证、安装方式对"纯标准库"的影响**：许可证 Apache-2.0（`pyproject.toml` 的 `license = "Apache-2.0"`；README 末尾 "Copyright 2026 Hao Peng (彭浩)"），可借鉴字段设计并致谢。安装方式是 `pip install agentclaimguard`（PyPI），可选 extras 含 fastapi / langgraph / langchain。**运行依赖 `pydantic>=2.6` 与 `PyYAML>=6.0`，不是纯标准库**；`requires-python >= 3.10`。要用它当运行时底座就得放弃纯标准库，并按规则 5 在工作区虚拟环境里装（需你批准）。我没有安装。

**仍然借它三处**（写进 PROTOCOL 的字段对照）：Claim 的 `id / type / confidence / metadata` 骨架；`evidence_refs` 引用式绑定；`Violation` 的 `claim_id / type / message / required / found / refs / details`——其中 `required` 与 `found` 这一对，正是我们"期望值 vs 实际值"要的东西。

**顺带发现**：它 `docs/support_checkers.md` 的 v0.5 设计稿里，`SupportCheckResult.status` 是 `supported | unsupported | contradicted | unknown`，与我们的四档几乎同构，说明四档设计是已知模式。建议第三档仍叫 `unverifiable` 而不改成 `unknown`：建设性规则要求"不确定必须用 unverifiable"，语义更明确。

### 6.2 reverify：结论 = 借格式

版本 0.11.0，MIT，`requires-python >= 3.8`，**`dependencies = []`**（纯标准库核心；capstone / unicorn / lief / z3 / angr 都是可选升级）。借它的格式零依赖负担。

主张格式（`verifier.py` 的 `Claim` 原文）：`{kind, params, note, id, depends_on, observe}`。`kind` 是固定原语名（`SUPPORTED` 元组列了 22 个，如 `bytes_at`、`export_present`），`params` 是该原语的参数。**这与"固定 6–8 个检查原语、不做通用表达式求值"是同一个设计**，我们的核心设计决策有现成先例，字段名可直接对齐。

结果记录（`_result()` 原文）：`{id, kind, note, depends_on, verdict, detail, evidence, params}`，verdict 取 `VERIFIED / REFUTED / INCONCLUSIVE / OBSERVED / INVALIDATED`。

**建议对齐的六处：**

| reverify 的做法 | 我们的对应 |
|---|---|
| `kind` + `params` 固定原语 | `claims.json` 的 `kind` + `params`，只允许 6–8 个 kind |
| `evidence` 是**结构化 dict**，失败时同时带 `expected` 与 `actual`（还会给"最接近的候选"这类旁证） | 我们的 evidence 必须是结构化对象，含 expected / actual / tolerance |
| `note` 永不参与判定、单独渲染 | `rationale` / `suggested_fix` 归入同一类"不参与判定"的字段 |
| `depends_on` + `INVALIDATED`（依赖被推翻则下游作废，并保留 `verdict_before_invalidation`） | "样本量 n 错了 → 均值与百分比结论一并作废" |
| `observe: true`（不主张值，只让工具报值） | 报告没写这个数值时先观察，再判 unverifiable |
| `receipt()`：产物 sha256 + 工具版本 + Python + 平台 + 生成时间 + 复现命令 | 台账的"可复现凭据"字段 |

**基准口径也借**：`BENCHMARK.md` 把 **false VERIFIED（错误主张被接受）** 当作安全失败、要求为 0，并给 95% Wilson 上界来解释"0 of N 说明了什么、没说明什么"。我们的 bench 除了召回率与精确率，应照抄这个诚实口径。

**不借它的两处**：`kind` 全是二进制逆向专用（字节、节区、导出表、模拟执行），与 CSV／文本／统计无关；它的 ledger 是**按产物 sha256 建档的单个 JSON**（facts / refuted / observed / runs），目的是让核实过的事实跨上下文重置存活，**不是**追加式审计台账——我们仍要追加式 JSONL 加报告哈希，只借"只存已核实的值、区分 facts / refuted / observed"的思路。

## 7. v0.1 最小路径与 v0.2 推迟

### 7.1 v0.1（目标 3–4 个工作日，约 1600–1800 行）

一条最小但完整的链路：产出 → 确定性检查 → 植入错误基准 → 报告模板，能跑通、有实测数字。

| 内容 | 形态 | 预估 |
|---|---|---|
| `docs/PROTOCOL.md` 精简版（角色、流程、id 规则、证据指针定位规则、四档 verdict、建设性条文、与 AgentClaimGuard / reverify 的字段对照） | 文档 | ~200 行 |
| `schemas/claims.schema.json` + `schemas/review_report.schema.json` | JSON Schema | ~150 行 |
| `crosscheck verify`：6 个原语（文件存在与 sha256、CSV 单元格值、CSV 行列数、列均值带容差、文本数值一致、样本量 n 与样本表一致） | Python 标准库 | ~400 行 |
| `crosscheck heuristic-baseline` 最小版：只做 2 类（因果措辞关键词、方向符号对比） | Python 标准库 | ~120 行 |
| 合成组学示例生成脚本 + `docs/DATA.md`（A/B 组、`Taxon_01`、固定种子） | 脚本 + 文档 | ~150 行 |
| `crosscheck bench` 最小版：植入 5 类错误（数值改动、样本量写错、方向写反、引用不存在的文件或列、无依据因果）+ 真值 + 打分器 | Python 标准库 | ~300 行 |
| `prompts/`（审查者、产出者）+ `skills/crosscheck/SKILL.md` 精简版 | 文本 | ~150 行 |
| 测试（verify + bench + heuristic-baseline） | Python | ~200 行 |
| `README.md` 骨架（是什么、Built on / What we added、三分钟上手、基准表、限制） | 文档 | ~120 行 |

台账在 v0.1 只写**格式规范**（写在 PROTOCOL 里），不实现命令。

**风险与退路**：时间风险集中在 `verify` 的 6 个原语与"文本中的数值"定位规则。若 X2 超时，先砍 bench 的植入类型数（5 → 3），**不动 verify 的原语数量**——原语是协议的一部分，砍它会连带改 schema。

### 7.2 推迟到 v0.2

- `crosscheck ledger`（schema 校验 + 追加 JSONL，约 120 行）。
- verify 的 `depends_on` / `INVALIDATED` 与 `observe` 模式。
- bench 的另外 2 类植入错误：组名互换、单位不一致；heuristic-baseline 对应的组名与单位规则。
- "导入外部审查结果"接口（v0.1 只在 schema 里预留字段）。
- `AGENTS.md`（面向 Codex）。
- GitHub Actions CI（v0.1 只保证测试能跑）。
- 与 OmicsFlow 嵌套的说明。
- README 完整中文版（v0.1 英文为主 + 中文摘要段）。

### 7.3 与既有决定的冲突（按规则 10 报告，不自行取消）

1. **台账**：你已批准新增 `crosscheck ledger`，但在规模控制下我把它放进 v0.2，v0.1 只有格式规范。**需要你裁定**：接受推迟，还是 v0.1 就做（+约 120 行，v0.1 变成约 1750–1950 行）。
2. **heuristic-baseline**：你已决定"两条路都走、两个数字都进基准表"。我按增量原则保留了它，但 v0.1 只做 2 类规则（因果措辞、方向符号），另外 2 类（组名、单位）随 bench 的对应植入类型一起推到 v0.2。**需要你确认**这个缩减。
3. **bench 错误类型**：HANDOFF 列了 7 类，v0.1 做 5 类，v0.2 补 2 类。
