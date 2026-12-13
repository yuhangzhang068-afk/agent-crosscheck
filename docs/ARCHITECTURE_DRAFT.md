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
- Claude Code 自带 review 类技能：**未验证**，不写进架构。
- `AgentClaimGuard`（Apache-2.0）：是"准入闸门"，不判断真伪；不采用实现，只在 README 里说明差异。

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

合计约 2500–3500 行，其中代码约 1500–2200 行。全部是文件与标准库脚本：没有服务器、数据库、网页。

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
- **R8 未验证清单（沿用 SURVEY §4）**：PAL `clink` 认证方式、Claude Code 自带 review 类技能、AgentClaimGuard 字段细节、`claude-in-codex`（仓库名搜索无结果）。

## 5. 需要作者拍板

1. 是否采纳 L4 落点为 `/codex:adversarial-review` 或 `/codex:rescue`（而非 `/codex:review`）。
2. 是否新增 `crosscheck ledger` 这个小命令（schema 校验 + 追加 JSONL）。原里程碑把台账写在 X1 的文档要求里，没有单列命令；没有它，"报告哈希入台账"只能靠人工。
3. 架构是否批准。批准后进入 X1（只写 `docs/PROTOCOL.md` 与 schema，不写检查器代码）。
