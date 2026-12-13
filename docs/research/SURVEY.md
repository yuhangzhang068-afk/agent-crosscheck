# SURVEY：借鉴调研（X0）

- 查证日期：2026-12-13
- 方法：GitHub REST API（未认证，`curl` + `jq`）取硬字段；`raw.githubusercontent.com` 读原文并摘录。
- 本机无 `gh` CLI；未登录、未创建账号、未调用任何模型接口。
- 所有"最近提交"均取 API 的 `pushed_at`，它只说明仓库推送时间，不等于维护质量。
- 查不到的一律写"未验证"，不写推断。

## 0. 结论先行：预设是否成立

原预设：**调用层借官方插件；我们做协议、证据检查、植入错误基准、Skill 封装。**

**成立，但有三处修正，会影响 X4 的写法：**

1. **`/codex:review` 不是我们要的落点。** 它只审 git 状态（working-tree / branch diff），只读、不可加自定义关注点；我们的产物包（报告 + 主张清单 + 证据指针）不是代码 diff。AI 审查这一步实际要靠 `/codex:adversarial-review`（可加 focus text，目标选择与 review 相同）或 `/codex:rescue`（把任意任务委托给 Codex），并把产物包放进工作区让它读文件。
2. **"可非交互调用"只在一条路径上成立。** 插件本身不是独立 CLI，但它的真实执行入口是一个 Node 脚本，`--wait` 前台执行并把结果打到 stdout，因此"前台执行 + stdout 落盘成文件"可行（台账要记报告哈希，落盘即可）。完全无人值守（headless、无 Claude Code 会话）**未验证**，且按规则我不能实测。
3. **PAL MCP 那条路能否复用 ChatGPT 订阅登录态未验证。** 它默认走 API provider，需要相应 API Key；`clink` 桥接 Codex CLI 时是否完全复用 CLI 登录态，我没有实查。X4 只能写成"由作者自行配置"，不能写成确定事实。

## 1. 逐项核实

### 1.1 openai/codex-plugin-cc

来源：<https://github.com/openai/codex-plugin-cc>（API `repos`、README、`package.json`、`plugins/codex/.claude-plugin/plugin.json`、`plugins/codex/commands/review.md`、`plugins/codex/schemas/review-output.schema.json`，均取自 `main` 分支）

| 项 | 实查结果 |
|---|---|
| 许可证 | Apache-2.0（API `license.spdx_id=apache-2.0`；`package.json` 写 `"license": "Apache-2.0"`） |
| 版本 | 1.0.6（`plugin.json` 与 `package.json` 一致；最新 tag `v1.0.6`） |
| 最新发布 | v1.0.6，2026-07-08 |
| 最近推送 | 2026-07-08T00:17:31Z（距查证日约 5 个月无新提交） |
| 仓库状态 | `archived=false`，stars 35,885，forks 2,509，open issues 555，创建于 2026-03-30 |
| 运行环境 | Node.js >= 18.18.0（`package.json` 的 `engines`） |
| 认证要求 | README "Requirements" 原文：**"ChatGPT subscription (incl. Free) or OpenAI API key."** 并注明用量计入 Codex 额度。FAQ 原文："This plugin uses your local Codex CLI authentication."、"Does the plugin use a separate Codex runtime? No." |
| 与作者的关系 | **作者有 ChatGPT 订阅 → 满足认证要求，不需要 OpenAI API Key。** 本项目仍不写入任何 key，只在文档里说明前提。 |

命令与能力（README 与 `commands/review.md` 原文要点）：

- `/codex:review`：只读；目标为当前未提交改动，或 `--base <ref>` 的分支对比；支持 `--wait` / `--background` / `--scope auto|working-tree|branch`；**不支持自定义 focus text**。
- `/codex:adversarial-review`：同样只读、同样目标选择，但**可 steerable**，可在参数后追加关注文本（例："challenge whether this was the right caching and retry design"）。
- `/codex:rescue`：把任务交给 `codex:codex-rescue` 子代理，支持 `--background` / `--wait` / `--resume` / `--fresh` / `--model` / `--effort`；不带 `--model` 时由 Codex 自行选默认。
- `/codex:transfer`、`/codex:status`、`/codex:result`、`/codex:cancel`、`/codex:setup`；`/codex:setup` 可开 review gate（Stop hook），README 带警告原文："The review gate can create a long-running Claude/Codex loop and may drain usage limits quickly."

非交互路径（`commands/review.md` 原文）：

```bash
node "${CLAUDE_PLUGIN_ROOT}/scripts/codex-companion.mjs" review "$ARGUMENTS"
```

命令要求"Return the command stdout verbatim"；后台模式由 Claude Code 的 `Bash(..., run_in_background: true)` 实现。因此**前台 `--wait` + stdout 落盘**是不依赖交互问答的路径；headless 未验证。

自带输出 schema（`plugins/codex/schemas/review-output.schema.json`）：

- 顶层：`verdict`（`approve` | `needs-attention`）、`summary`、`findings`、`next_steps`，`additionalProperties: false`。
- 每条 finding 必填：`severity`（`critical` | `high` | `medium` | `low`）、`title`、`body`、`file`、`line_start`、`line_end`、`confidence`（0–1 数值）、`recommendation`。

**与我们的关系**：字段骨架高度重叠但语义不同——它以 `file` + 行号定位、以置信度表达不确定性；我们要的是"被审主张 + 证据指针 + 四档 verdict"。可借的是风格，不是结构（见 §3）。

维护风险：5 个月无新提交 + 555 个 open issue + 依赖 Codex app server 协议（`prebuild` 需 `codex app-server generate-ts`）。我们不依赖它的实现、也不 vendor 代码，只在 X4 写用法，因此上游变动不会破坏本仓库。

### 1.2 BeehiveInnovations/pal-mcp-server（原 zen-mcp-server）

来源：<https://github.com/BeehiveInnovations/pal-mcp-server>

| 项 | 实查结果 |
|---|---|
| 改名 | HANDOFF 里的 `BeehiveInnovations/zen-mcp-server` **已不存在**（API 返回 404）；现仓库为 `pal-mcp-server`，由 GitHub 搜索确认 |
| 许可证 | API 报 `NOASSERTION`，但 `LICENSE` 正文是 Apache License 2.0 全文，末尾为 "Copyright 2025 Beehive Innovations"。**以 LICENSE 原文为准：Apache-2.0**（GitHub 未能自动识别） |
| 版本 | 9.8.2（`pyproject.toml` 的 `version` 与最新 tag `v9.8.2` 一致） |
| 最近推送 | 2026-11-23T06:46:29Z（活跃） |
| 仓库状态 | `archived=false`，stars 11,908，open issues 159，创建于 2025-06-08 |
| 运行环境 | `requires-python >= 3.9`；依赖 `mcp`、`google-genai`、`openai`、`pydantic`、`python-dotenv` |
| 认证要求 | README 安装段原文："Handles everything: setup, config, API keys from system environment."；"Don't forget to add your API keys under env" |

能力（README 原文要点）：

- 工具含 `codereview`（"Professional reviews with severity levels and actionable feedback"）、`consensus`（"Get expert opinions from multiple AI models with stance steering"）、`precommit`、`debug`、`planner`、`thinkdeep`、`chat`。
- `clink`（CLI + Link）：把外部 CLI（Gemini CLI、Codex CLI、Claude Code）作为隔离子代理拉起，可指定 `planner` / `codereviewer` 等角色，README 示例原文：`clink with codex codereviewer to audit auth module for security issues`。
- **未验证**：`clink` 是否完全复用 Codex CLI 的登录态（若是，则可复用作者的 ChatGPT 订阅而不必配 OpenAI API Key）。我没有实查 `docs/tools/clink.md`。

**与我们的关系**：`codereview` / `consensus` 产出的是自由文本审查意见，不产出"主张-证据-verdict"结构，也不做确定性证据核对。`consensus` 的多模型共识**不是**交叉审核——我们要的是独立第二方按固定规则审，不是投票。记录为备选，不采用。

### 1.3 反向方案

- `claude-in-codex`：**GitHub 仓库名搜索无结果 → 未验证**（HANDOFF 提到，我查不到，可能是别名或已删除）。
- `cc-plugin-codex`：存在多个同名仓库。最活跃的是 `sendbird/cc-plugin-codex`（Apache-2.0，241 stars，pushed 2026-12-09，描述 "An open-source plugin that runs inside Codex and lets you use Claude Code and Claude models for review, rescue, and tracked background workflows"）。其余：pejmanjohn/cc-plugin-codex（MIT，13 stars）、robinebers/cc-plugin-codex（MIT，9）、lzhgus/cc-plugin-codex（Apache-2.0，12）、andiradulescu/cc-plugin-codex（无许可证，4）。方向与本项目相反（在 Codex 里调 Claude），只记录，不采用。

### 1.4 Claude Code 自带的代码审查类技能

**未验证。** 本次没有实查 Claude Code 官方文档或仓库里的 review 类技能清单，因此不写任何结论。

## 2. 自搜：相关方法与开源项目

| 项目 | 许可证 | 规模 / 活跃度 | 是什么 | 与我们的关系 |
|---|---|---|---|---|
| [2akouwu/reverify](https://github.com/2akouwu/reverify) | MIT | 1,362 stars，pushed 2026-11-01 | "the model proposes a claim, the tool checks it against the actual artifact, and it comes back **VERIFIED / REFUTED with evidence**"；CLI（`reverify verify`）+ MCP server；自带 BENCHMARK.md | **最接近的同类思路**。领域是二进制逆向工程，检查原语为 RE 专用。借立场与数字口径，不借实现 |
| [konoeph/AgentClaimGuard](https://github.com/konoeph/AgentClaimGuard) | Apache-2.0 | 52 stars，pushed 2026-06-17，PyPI `agentclaimguard` | "a lightweight claim-level evidence and policy gate for LLM agent claims" | **最接近的现成物**，但它是准入闸门。README 自陈原文："does not decide whether a claim is true by itself. It verifies whether a claim is allowed to be returned under a user-defined evidence and tool policy. It is not a full factuality verifier, hallucination detector, semantic entailment engine" |
| [shmsw25/FActScore](https://github.com/shmsw25/FActScore) | MIT | 466 stars，pushed 2025-04-13（**已停止维护**） | 把长文本拆成原子事实逐条核（EMNLP 2023） | 借"拆成原子主张再逐条判定"的粒度思路；不借实现（需检索外部知识库） |
| [vibrantlabsai/ragas](https://github.com/vibrantlabsai/ragas) | Apache-2.0 | 16,595 stars，pushed 2026-11-14 | RAG 评测，含 faithfulness 等指标，指标内部用 LLM 打分 | 原 `explodinggradients/ragas` **已改名**。只借"faithfulness = 结论能否由证据推出"这个概念；不采用实现 |
| [boxed/mutmut](https://github.com/boxed/mutmut) / [sixty-north/cosmic-ray](https://github.com/sixty-north/cosmic-ray) | BSD-3-Clause / MIT | 1,641 stars（pushed 2026-12-06）/ 671 stars（pushed 2026-11-26） | Python 变异测试 | 借方法论：植入已知变异 → 记真值 → 统计"杀死 / 存活"（即召回 / 漏检）。我们的 X3 是同一方法用在"报告 + 数据"上 |

同类只做记录、不采用（都是"用 LLM 打分"的框架，与本项目"不调模型、确定性可测"的定位不同）：`promptfoo/promptfoo`（MIT，28,302 stars，pushed 2026-12-13，内置 `llm-rubric` / `factuality`）、`confident-ai/deepeval`（Apache-2.0，20,212 stars，pushed 2026-12-12）、`UKGovernmentBEIS/inspect_ai`（MIT，3,517 stars，pushed 2026-12-13）、`openai/evals`（API 报 `NOASSERTION`，未读 LICENSE 原文，19,883 stars，pushed 2026-04-14）。

相邻方向、同样只记录：`PrimeFoldTools/Andon`（MIT，173 stars，pushed 2026-12-11，"Stop hooks that stop AI coding agents from claiming 'done' without proof"）——是"没证据不许说完成"的 hook 闸门，不做主张级证据核对。

**reverify 的基准数字（README 原文）**：在 71 个真实 Windows 系统文件上，模型的教科书答案错 97%，reverify 全部抓住且从未接受错误主张（0 of 71）。这说明两件事：① 这个方向已经有人做成并且拿得出数字；② 我们必须在 README 里把差异写清楚（领域是数据/统计报告而非二进制；我们多了协议、台账、植入错误基准与 heuristic-baseline），不能含糊地声称"首创"。

## 3. 三栏结论

### 借什么

- **调用层**：`openai/codex-plugin-cc`（Apache-2.0）。只在 X4 写用法，不实现、不 vendor、不依赖其内部结构。
- **报告字段风格**：severity 四档命名（critical / high / medium / low）、`confidence` 用 0–1 数值、`additionalProperties: false` 的严格风格、顶层 `next_steps`。
- **立场与措辞**：reverify 的"模型提议、确定性工具裁决、VERIFIED / REFUTED 附证据"；AgentClaimGuard 的"No evidence, no claim"。
- **主张粒度**：FActScore 的原子事实拆分。
- **基准方法**：mutmut / cosmic-ray 的"植入—真值—杀死率"。
- **基准数字口径**：reverify 同时给"抓住多少"和"误接受多少"——我们的 X3 精确率要对应后者。

### 补什么（现成方案都缺的部分）

- 没有任何一个现成方案做**面向数据分析产物**的确定性核对（报告里的数值、样本量、方向、组名 与 数据文件逐条比对）。reverify 是二进制，AgentClaimGuard 是准入策略，ragas / promptfoo / deepeval 靠 LLM 打分。
- 没有"主张清单 + 稳定 id + 证据指针"的开放格式；codex 自带 schema 以 `file` + 行号定位，无法指向 CSV 单元格与列统计量。
- 没有**面向审查者**的植入错误基准；变异测试评估的是测试套件，不是审查者。
- 没有把"确定性检查抓不住的比例"当作结论来量化的做法。
- 没有追加式台账（时间 / 审查者标识 / 产物包哈希 / 报告哈希 / 结论汇总）。

### 自己做什么

- 协议 `docs/PROTOCOL.md` 与报告 schema（含稳定 claim id、四档 verdict、证据指针、建设性规则）。
- 确定性证据检查器（固定 6–8 个原语，不做通用表达式求值）。
- 植入错误生成器 + 打分器 + `heuristic-baseline` 审查者（规则程序，非 AI，不与 AI 审查者结果混排）。
- Skill / AGENTS.md / 提示词（只写用法）。
- 合成组学示例、`docs/DATA.md`、README、测试与 CI。

### 需要作者确认的修正

1. AI 审查的落点改为 `/codex:adversarial-review` 或 `/codex:rescue`，不是 `/codex:review`；产物包需放进工作区。X4 按此写。
2. "可非交互"仅指"前台 `--wait` + stdout 落盘"，headless 未验证。
3. PAL MCP 是否需要 API Key 未验证，X4 写成"由作者自行配置"。

## 4. 未验证清单

- `claude-in-codex`：仓库名搜索无结果。
- Claude Code 自带 review 类技能：未实查。
- `codex-plugin-cc` 的 headless / 无会话调用：未实测（规则不允许我调用模型）。
- PAL `clink` 的认证方式（是否复用 Codex CLI 登录态）：未实查 `docs/tools/clink.md`。
- AgentClaimGuard 的策略 DSL 与 claim 字段细节：只读了 README 前 30 行。
- `openai/evals` 的许可证：API 报 `NOASSERTION`，未读 LICENSE 原文。
- 各仓库"最近提交时间"仅为 API `pushed_at`，不代表维护质量。

## 5. 用时

约 55 分钟（时间盒 60 分钟内）。
