# Personal Skills

语言：[English](README.md) | **中文**

Personal Skills 是一个用于集中管理个人 Agent Skills 的 monorepo。每个 Skill 独立维护自己的内容和版本；仓库计划统一提供 Skill 管理、CLI、MCP Server 和运行时适配能力，并允许单个 Skill 按需贡献自己的 CLI 命令和 MCP tools。

## 当前状态

- 已完成：仓库定位、通用 Skill 约定、声明式 Antigravity / Codex / WorkBuddy / WorkBuddy AI / DeepSeek Harness / OpenCode 适配器、确定性 Agent 构建和 PR 校验。
- 规划中：共享管理包、CLI、MCP Server、安装、registry 发布和自动化发布流程。
- 现在可用：下文列出的 Python 目录校验器和 Agent 构建器。项目级 `skills ...` CLI 命令仍为规划接口。

当前适配层和版本边界见 [Agent Build 架构](docs/agent-build-architecture.md)；[最初的仓库设计](docs/superpowers/specs/2026-07-10-skill-management-architecture-design.md)保留为历史背景。

## 设计原则

- **通用核心**：基础 Skill 遵循 [Agent Skills Specification](https://agentskills.io/specification)，不绑定单一 Agent 产品。
- **开放适配器**：从 `platforms/*/adapter.json` 自动发现 Agent；新增默认适配器不需要修改每个 Skill 或中央分支逻辑。
- **独立版本**：通用 Skill、适配器与生成产物分别维护版本生命周期。
- **渐进扩展**：满足仓库管理文件契约后，仅在确有需要时增加脚本、资料、资产、CLI 命令或 MCP tools。
- **一套核心，两种入口**：CLI 和 MCP Server 复用相同的发现、校验、安装、版本和发布逻辑。
- **显式信任**：远程 Skill 的可执行扩展默认禁用，获得明确确认后才能加载。

## 目标目录

以下为规划目录，不代表所有文件和目录均已实现。

```text
skill/
|-- README.md
|-- README.zh-CN.md
|-- skills/
|   `-- <skill-name>/
|       |-- SKILL.md              # 必需：面向 Agent 的通用入口、版本和触发规则
|       |-- README.md             # 必需：英文使用说明
|       |-- README.zh-CN.md       # 必需：中文使用说明
|       |-- CHANGELOG.md          # 必需：通用 Skill 变更
|       |-- agent-builds/         # 必需边界；各 Agent 覆盖按需添加
|       |   `-- codex/
|       |       `-- agents/openai.yaml
|       |-- extensions.yaml       # 可选：CLI/MCP 扩展声明
|       |-- src/                  # 可选：扩展实现
|       |   |-- core.ts
|       |   |-- cli.ts
|       |   `-- mcp.ts
|       |-- scripts/              # 可选：确定性脚本
|       |-- references/           # 可选：按需加载的资料
|       |-- assets/               # 可选：模板与静态资产
|       `-- tests/                # 可选：行为、脚本和扩展测试
|-- platforms/
|   |-- antigravity/
|   |   |-- adapter.json
|   |   `-- SKILL.append.md
|   |-- codex/
|   |   |-- adapter.json          # 适配器/产物版本与输出布局
|   |   |-- SKILL.append.md       # Codex 通用生成说明
|   |   `-- root/.codex-plugin/plugin.json
|   |-- workbuddy/
|   |   |-- adapter.json
|   |   `-- SKILL.append.md
|   |-- workbuddy-ai/
|   |   |-- adapter.json
|   |   `-- SKILL.append.md
|   |-- dsh/
|   |   |-- adapter.json
|   |   `-- SKILL.append.md
|   `-- opencode/
|       |-- adapter.json
|       `-- SKILL.append.md
|-- scripts/
|   `-- agent_build.py            # 自动发现并构建全部平台适配器
|-- packages/                     # 规划中的共享管理运行时
|   |-- core/                     # Skill 发现、校验、安装和版本管理
|   |-- sdk/                      # Skill CLI/MCP 扩展 API
|   |-- cli/                      # 项目级 CLI
|   `-- mcp-server/               # 项目级 MCP Server
|-- schemas/                      # JSON 契约；关系报告已实现，其余仍为规划项
|   |-- skill.schema.json
|   |-- skillset.schema.json
|   |-- extensions.schema.json
|   `-- skill-relationships.schema.json # 已实现的本机报告契约
|-- tests/
|   |-- contract/
|   `-- integration/
|-- .changes/                     # Skill 独立版本变更记录
|-- package.json
|-- pnpm-workspace.yaml
|-- tsconfig.base.json
`-- dist/                         # 构建产物，不提交
```

Agent Skills 规范只要求 `SKILL.md`，但本仓库额外要求双语使用说明、changelog 和 `agent-builds/` 边界；详见 [AGENTS.md](AGENTS.md)。该边界下的平台目录仅在 Skill 需要覆盖时创建。

## Skills

每个 Skill 都有配套 README，说明使用方法、触发条件和不触发条件。此表由 `python scripts/skill_catalog.py --write` 生成，请勿手动编辑表格行。

<!-- skills-catalog:start -->
| Skill | 用途 | 文档 |
| --- | --- | --- |
| `agent-client-projects` | 注册本地 Git 仓库，在当前空目录或默认父目录下创建需求项目，也可沿用已有需求的仓库另建需求。新分支默认基于各仓库刚拉取的 origin/main 创建。支持在 Codex、Orca 和 WorkBuddy 中关联需求根目录和各个 worktree，审计和修复关联、归拢 worktree，以及保存和恢复布局。 | [README](skills/agent-client-projects/README.zh-CN.md) |
| `build-pipeline-engineering` | `build-pipeline-engineering` 用于配置和执行 Android、Windows、Linux 及插件的可复现可分发构建流水线：从一个确定源码引用完成 build variant 选择、安装包格式选择、环境配置与独立验证、构建输入标识、上传回执核验、签名、运行依赖处理、安装校验与输出上传。对于支持 variant 的目标，未指定时默认使用 `release`；在 GitHub Actions 中，构建输出默认上传到 GitHub Actions Artifacts。 | [README](skills/build-pipeline-engineering/README.zh-CN.md) |
| `choose-project-doc-location` | `choose-project-doc-location` 为项目文档选择路径，并整理指定文件夹或项目下的文档位置。适用于 PRD、技术文档和机器可读状态机规格文件，不管理它们的业务关联或内容 Schema。 | [README](skills/choose-project-doc-location/README.zh-CN.md) |
| `database-engineering` | `database-engineering` 用于 PostgreSQL 和 MySQL 数据库的设计、审查、优化、迁移与排障，结合工作负载证据、版本差异、变更验证和恢复计划开展工作。 | [README](skills/database-engineering/README.zh-CN.md) |
| `email-management` | 通过现有 CLI/MCP 后端管理选定的 QQ、网易、Gmail、飞书及标准 IMAP/SMTP 邮箱，提供仅存本机的账号引用、阅读、搜索、草稿、经授权的发送和基础管理。用于邮箱接入和邮件任务，不用于邮件服务器运维或营销群发。 | [README](skills/email-management/README.zh-CN.md) |
| `fork-repository-maintenance` | Fork Repository Maintenance 支持规划已有 Fork 的接管、选定分支 Fork，在不改变独立个人默认分支的前提下手动同步同名来源分支，单独整合个人功能，并保存或恢复经过验证的 Git bundle 快照。 | [README](skills/fork-repository-maintenance/README.zh-CN.md) |
| `git-commit-message` | 每个仓库的每次 Agent Git 提交前都必须执行提交信息检查，包括“修复后提交并推送/部署”中的提交步骤、amend 和辅助脚本提交，无需用户点名。支持 AI 客户端/模型署名、可选整机与仓库前缀，以及策略和 commit-msg Hook 配置；不用于 Git 只读操作、单独暂存或只推送已有提交。 | [README](skills/git-commit-message/README.zh-CN.md) |
| `git-repo-sync` | 审计并同步多设备或团队共用的 Git 克隆。识别落后、领先、分歧、上游被改写以及上游分支已删除的分支，并报告已合入的 PR 历史。安全快进落后分支，并在归档分支顶端后删除已进入默认分支的本地与远端分支；未合并的陈旧分支只报告，除非显式点名。适用于多设备漂移、squash 合并后的清理和陈旧分支审计；不用于推送提交、解决冲突或同步 Skill 副本。 | [README](skills/git-repo-sync/README.zh-CN.md) |
| `pr-review-loop` | `pr-review-loop` 审查指定的 Pull Request。当前托管账号是 PR 作者，且项目级 Skill 或配置适用，或整机配置列出了该仓库时，可审查、修复、推送并复审。`max_rounds` 限制完成的审查次数；独立的 `comment` 开关控制是否向 PR 评论。本 Skill 定义审查流程。完整修复要求回归证据和 CI 覆盖，提交标识遵循项目策略。适用于：指明某个 PR 并要求审查、审查并修复，或继续已有闭环。不适用于：只要本地报告、同时禁止 PR 评论和代码改动，或只做 PR 管理。 | [README](skills/pr-review-loop/README.zh-CN.md) |
| `runner-fleet` | Runner Fleet 帮助 AI 查询私有仓库可用的 Windows、macOS 和 Ubuntu 共享自托管 runner，选择 GitHub Actions 的 `runs-on` 标签，生成工作流或排查排队和拉取源码超时。 | [README](skills/runner-fleet/README.zh-CN.md) |
| `source-version-train` | `source-version-train` 把需求分支送入按版本划分的集成分支和可见的发布 PR，再生成不可见的发布候选，然后调用打包与发布，最终为实际打包的提交打 Tag。仓库声明的每个产物都必须在打 Tag 和合入默认分支之前存在；完全没有打包流程的仓库可以合入但不打 Tag。它按配置检查 PR 门禁，核对构建回执与合并历史，支持本地恢复并按条件清理。本 Skill 只编排源码：存在产物时由可用的 `build-pipeline-engineering` 打包，发布默认发送到 GitHub Actions Artifacts，不点名其他渠道。 | [README](skills/source-version-train/README.zh-CN.md) |
| `sync-skills` | `sync-skills` 用于管理同一个 Agent Skill 在本仓库、其他项目、本机 Agent 安装目录、生成的 Agent 构建产物和明确指定的外部位置中的等价副本。它会记录稳定身份、来源、版本、摘要、快照与审计时间；比较或同步副本；以离线 HTML、Markdown 和 JSON 报告 Builder 关系；并通过来源记录、构建新鲜度检查和显式开发安装意图，从当前构建初始化原生目录下的安装或修复已登记的 Agent 安装。 | [README](skills/sync-skills/README.zh-CN.md) |
| `test-workbench` | `test-workbench` 管理可复用的网页测试流程，统一测试用例、执行记录与绑定数据版本的测试总结；轮次只冻结明确选中的范围与必要前置依赖。工作台组织版本、方案、轮次、环境/设备、用例依赖、下一步测试、Issue 证据及批注，支持从交付的数据源校验共享历史轮次，并在需要时衔接不同平台的 CI 测试包和 PR 变更。普通 CI 只归档产物，对外发布须明确要求。当前技能版本：`0.1.0`。 | [README](skills/test-workbench/README.zh-CN.md) |
| `version-upgrade-policy` | `version-upgrade-policy` 用于定义、选择、校验和应用项目自身的发布版本，涵盖初始值、升级级别、自定义格式、发布依据、版本 CI 检查，以及写入 AGENTS.md 的长期规则。项目指令要求评估版本影响时，普通代码变更也会触发；仅提及版本号或执行已选定版本的发布时不触发。 | [README](skills/version-upgrade-policy/README.zh-CN.md) |
<!-- skills-catalog:end -->

本机 Skill 清单与跨项目映射见 [Skill 关系报告 PRD](docs/skill-relationship-report-prd.zh-CN.md)、随仓库维护的[技术设计](docs/skill-relationship-report-technical-design.zh-CN.md)和[测试计划](docs/skill-relationship-report-test-plan.zh-CN.md)。实际生成的关系报告仍只保存在本机；当前机器可读契约见 [skill-relationships.schema.json](schemas/skill-relationships.schema.json)。 报告运行时契约以随 Skill 分发的[校验器](skills/sync-skills/scripts/validate_skill_relationship_report.py)为权威。JSON Schema 用作互操作文档；运行时只使用其共享状态词汇，不执行 Draft 2020-12 引擎。

## Pull Request 审查门禁

在宣布 PR 可以合并前，应从干净且已提交的工作区运行 `bash tests/pr-review-gate.sh origin/main`，并执行 [PR 审查手册](docs/pr-review-playbook.md)规定的独立对抗性检查。GitHub Actions 的 required check `skill-catalog` 会调用同一门禁：检查完整 PR diff 与模拟合并结果、在[协同迁移](docs/skill-sync-state-migration.md)完成前保护旧版 `.skill-sync/` 状态、拒绝预期范围外的已跟踪忽略文件、解析 Python 源码，并运行仓库全部校验测试。新的同步状态默认保存到仓库外的 XDG state 目录。门禁全绿是必要条件，但不能替代路径身份、直接入口、递归规则、依赖降级和失败后状态检查。内部 PR 在配置 `SKILL_CATALOG_TOKEN` 后仍可自动提交生成目录；fork PR 必须自行提交两份根 README。

[Skill 来源回归测试](tests/skill-provenance.sh)按四类审查发现分组：盘点与修复的新鲜度、产物与快照执行权限、递归排除、发布及恢复失败。可运行 `bash tests/skill-provenance.sh` 做专项检查；原有必需门禁也会执行该套件。`Skill provenance regressions` 工作流在 PR 和默认分支推送时使用 Python 3.10 分别运行 Ubuntu/macOS 检查。必需检查 `skill-catalog` 等待两个系统的专项检查全部通过。测试使用明确用例 ID，缺失用例会失败，不会静默执行零项测试。

## Skill 结构与版本

最小受管理 Skill：

```text
skills/example-skill/
|-- SKILL.md
|-- README.md
|-- README.zh-CN.md
|-- CHANGELOG.md
`-- agent-builds/
    `-- .gitkeep
```

`SKILL.md` 同时保存通用元数据、独立版本和可选触发规则：

```yaml
---
name: example-skill
description: Use when the user asks for a concrete example Skill workflow.
metadata:
  sync_id: "example-skill"
  version: "1.0.0"
  triggering:
    include:
      - 用户明确要求创建、编辑、校验或发布 example-skill。
      - 当前任务需要复用 example-skill 中定义的流程。
    exclude:
      - 用户只是询问 Skill 仓库总体架构。
      - 当前任务只需要普通代码实现，不涉及 example-skill。
---
```

其中 `name`、`description`、`metadata.sync_id` 和 `metadata.version` 是基础约定。`metadata.sync_id` 是 `sync-skills` 使用的逻辑 Skill 不可变标识；创建 Skill 时确定，后续即使触发名称或目录变化也不得修改。`description` 继续承担兼容 Agent Skills 发现的自然语言触发说明；`metadata.triggering` 是本仓库额外的结构化补充。`include` 表示明确触发时机，`exclude` 表示明确不触发时机。未配置 `metadata.triggering` 时等价于 `include: []` 和 `exclude: []`。`exclude` 优先于 `include`，避免关键词命中导致误触发。

Agent 专属的调用语法、安装路径、UI 元数据和 manifest 不写入通用 `SKILL.md`。平台默认规则放在 `platforms/<agent>/`，单个 Skill 的例外文件放在 `agent-builds/<agent>/`。

带可执行扩展的 Skill 可以增加：

```text
skills/example-skill/
|-- SKILL.md
|-- extensions.yaml
|-- src/
|   |-- core.ts
|   |-- cli.ts
|   `-- mcp.ts
`-- tests/
```

`src/core.ts` 保存 CLI/MCP 共用业务逻辑；`cli.ts` 与 `mcp.ts` 只负责注册和协议适配。

## CLI（规划）

项目级 CLI 计划负责完整的 Skill 生命周期：

```text
skills create <name>
skills list
skills info <name>
skills search <query>
skills validate [name|--all]
skills test [name|--all]
skills link <name> --adapter codex
skills install <source>
skills update <name>
skills uninstall <name>
skills version <name> <major|minor|patch|version>
skills build [--adapter codex]
skills pack <name>
skills publish <name>
skills mcp serve
```

Skill 自定义命令统一使用独立命名空间：

```text
skills run <skill-name> <command> [args]
```

这样可以避免不同 Skill 之间，以及 Skill 命令与项目管理命令之间发生冲突。

## MCP Server（规划）

MCP Server 与 CLI 共享 `packages/core`，计划提供：

- Resources：Skill 目录、元数据、版本和只读说明。
- Prompts：创建、校验和升级 Skill 的可复用提示模板。
- Management tools：搜索、校验、安装、升级和构建 Skill。
- Skill tools：由受信任 Skill 通过 `extensions.yaml` 注册的自定义能力。

管理 tools 使用 `skills__<action>` 命名；Skill tools 使用 `<skill-name>__<tool-name>` 命名。首版使用本地 stdio transport；远程 Streamable HTTP 应在加入认证和来源限制后再启用。

## Agent Build 适配器

现在可以通过通用构建器使用适配器：

```bash
python3 scripts/agent_build.py --list
python3 scripts/agent_build.py --check
python3 scripts/agent_build.py antigravity
python3 scripts/agent_build.py codex
python3 scripts/agent_build.py dsh
python3 scripts/agent_build.py opencode
python3 scripts/agent_build.py workbuddy
python3 scripts/agent_build.py workbuddy-ai
```

构建器扫描 `platforms/`，不硬编码 Agent 清单。新增具有仓库级默认行为的 Agent 时，只需新增 `platforms/<agent>/`；仅在某个 Skill 存在例外时，才新增对应的 `agent-builds/<agent>/`。

## Codex 适配器

Codex 适配器把通用源码构建成标准插件产物：

```text
dist/codex/
|-- .codex-plugin/
|   `-- plugin.json
|-- .agent-build.json
|-- skills/
|   `-- <skill-name>/
|       |-- SKILL.md
|       |-- agents/openai.yaml
|       |-- scripts/
|       |-- references/
|       `-- assets/
```

Codex 插件产物和 Codex 适配器分别拥有自己的版本；二者都不会替代或自动提升通用 Skill 的版本。插件结构依据 [OpenAI 官方插件打包文档](https://developers.openai.com/plugins/build/plugins)。

## 版本与发布

强制遵循[版本升级约束](docs/versioning-policy.zh-CN.md)，采用 `MAJOR.MINOR.PATCH`：
兼容修复和小优化升第三位，兼容的新能力升第二位，存在迁移依据的不兼容改动才升第一位。
小修复不能提升主版本。每次发布只升级一个级别一次，该位可以增加一或更多，并将低位归零。
不改变行为的文档和仓库维护无需提升组件版本。
CI 通过 `python3 scripts/version_guard.py --base <PR-base>` 校验格式、递增和 changelog 声明；
声明的兼容性影响仍需评审。版本校验立即适用，下述打包与发布自动化仍为规划。
`default-branch-version` workflow 也会在默认分支合并或推送后检查整次更新前后的版本，
只允许版本不变，或者选中一位增加一或更多并将低位归零，同级跳号也允许。

- Skill 版本的单一事实源是 `SKILL.md` 中的 `metadata.version`。
- `.changes/` 记录受影响 Skill、升级级别和变更摘要。
- Skill 发布标签格式为 `skill/<skill-name>/v<version>`。
- 生成的 registry 记录版本、来源和 SHA-256 内容摘要。
- 每个 `platforms/<agent>/adapter.json` 分别维护适配器版本和生成产物版本。
- 新增或修改 Agent 支持不会提升 `metadata.version`，除非通用 Skill 行为也发生变化。
- 发布产物按 `<skill-name>/<version>` 保存为不可变副本，源目录不复制历史版本。

## 安全与信任

- 说明型 Skill 不自动获得代码执行权限。
- 远程可执行扩展默认禁用。
- 启用扩展前展示来源、版本、摘要、入口和权限。
- MCP 中会修改状态的 tools 默认要求用户审批。
- 安装和升级完成 schema、路径与摘要校验后再原子替换。
- 密钥不写入 Skill、registry 或构建产物。

## 路线图

1. 完成仓库说明、架构设计和实施计划。
2. 定义 `SKILL.md` frontmatter、`skillset.yaml`、`extensions.yaml` 与 registry schema。
3. 实现 `packages/core` 和 Skill 校验流程。
4. 实现项目级 CLI 与 Skill 自定义命令 SDK。
5. 实现本地 MCP Server 与 Skill tools 注册。
6. 在声明式 Agent 构建之上补充安装和 registry 发布能力。
7. 实现独立版本、打包与发布流程。

## 参考规范

- [Agent Skills Specification](https://agentskills.io/specification)
- [OpenAI plugin packaging](https://developers.openai.com/plugins/build/plugins)
- [Model Context Protocol SDKs](https://modelcontextprotocol.io/docs/sdk)
