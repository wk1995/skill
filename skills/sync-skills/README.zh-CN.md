# 同步 Skills

语言：[English](README.md) | **中文**

`sync-skills` 用于管理同一个 Agent Skill 在本仓库、其他项目、本机 Agent 安装目录、生成的 Agent 构建产物和明确指定的外部位置中的等价副本。它会记录稳定身份、来源、版本、摘要、快照与审计时间；比较或同步副本；以离线 HTML、Markdown 和 JSON 报告 Builder 关系；并通过来源记录、构建新鲜度检查和显式开发安装意图，从当前构建初始化原生目录下的安装或修复已登记的 Agent 安装。

## 如何使用

在 Skill 管理仓库中运行随附 CLI：

```bash
python3 skills/sync-skills/scripts/skill_sync.py --help
```

请使用 `SKILL.md` 中不可变的 `metadata.sync_id` 标识 Skill，不要使用目录名或展示名称作为身份。一个同步组可以包含以下位置角色：

| 角色 | 含义 |
| --- | --- |
| `repo` | 本 Skill 仓库中的便携源码，通常位于 `skills/<skill-name>` |
| `local` | 明确路径中的机器级用户副本或 Agent 安装 |
| `project` | 另一个项目工作区拥有的副本 |
| `external` | 其他明确副本，例如插件 checkout 或 staging 目录 |

仓库外的位置请使用绝对路径。不要登记符号链接、重复登记同一物理目录，也不要登记互相嵌套的路径。

### 创建或扩展同步组

登记便携仓库副本和等价的物理副本：

```bash
python3 skills/sync-skills/scripts/skill_sync.py link my-skill-id \
  --name my-skill \
  --repo skills/my-skill \
  --local /absolute/path/to/my-skill \
  --skill-url https://github.com/example/my-skill \
  --repo-url https://github.com/example/skills
```

对于需要参与普通角色同步的便携副本，在指定同步组 ID 的 `link` 命令中使用 `--project /absolute/path/to/my-skill` 或 `--external /absolute/path/to/my-skill` 登记。

使用 `link-location` 登记额外的命名项目或外部位置以供关系盘点，或登记本机 Agent 安装以供盘点和修复：

```bash
python3 skills/sync-skills/scripts/skill_sync.py link-location my-skill-id \
  --location-id project:app-a \
  --kind project \
  --project-id app-a \
  --path /projects/app-a/skills/my-skill
```

`link` 和 `link-location` 只登记关系，不会让存在差异的副本自动变成一致。选择同步来源前，使用 `status` 检查通过 `link` 或 `convert` 登记的角色。通过 `link-location` 登记的命名位置请用 `relationships` 检查：普通 `status`、`versions`、`sync`、角色快照、当前角色 `diff` 和角色回滚都不包含这些位置。Agent 修复快照使用独立的本机安装回滚路径，见下文。

1.1.0 登记在 `~/.agents/skills/<skill>` 的中国版 WorkBuddy 安装仍然是合法的 `workbuddy` 位置，不要把它重标成 `codex`。Skill 已经出现在 `~/.workbuddy/skills/<skill>` 之后，可以用 `--replace` 把登记路径迁到产品根，同时保持 `agent_id` 为 `workbuddy`。如果旧版把同一路径错误登记成另一个 Agent，且旧路径不属于共享根，也可以在校验新 Agent 根后迁移身份；共享根上的重标仍会被拒绝。另一个 Agent 保持自己的登记；同一路径不能再为另一个 Agent 增加第二个 location ID。匹配的 legacy `roles.local` 只有在没有其他 Agent 解析旧路径或新路径时才跟着迁移，因此共享的 `~/.agents/skills` 角色会留在原地。只有显式位置与 legacy 角色指向同一物理路径，或 legacy 角色由其他 Agent 共享时，显式位置才会抑制它；不同路径的候选会继续按歧义拒绝。它不复制 Skill 文件，也不改 `kind`/`project_id`/`source_id`。同组同路径再登记第二个 location ID 现在会被拒绝，除非显式使用 `--replace`（它会退役先前的 ID）。匹配的 Agent 安装快照会一并改写，因此之后仍可 rollback：

```bash
python3 skills/sync-skills/scripts/skill_sync.py link-location my-skill-id \
  --location-id local:workbuddy \
  --kind local \
  --agent-id workbuddy \
  --path ~/.workbuddy/skills/my-skill \
  --replace
python3 skills/sync-skills/scripts/skill_sync.py repair-agent-install my-skill-id \
  --agent workbuddy
```

安装前会先对本机根分类：只被一个 Builder 声明的根是该 Agent 的 native 根；被多个 Builder 共享的根（如 `~/.agents/skills`）是兼容兜底，因为同一物理目录只能承载一种 Agent 构建变体。当 `repair-agent-install` 找不到该 Agent 已登记的本机安装且恰好存在一个已解析的 native 根时，会登记 `local:<agent>` 并安装到 `<native-root>/<skill-name>`。存在多个 native 根或仅有共享根时会失败关闭，要求先用 `link-location` 指定路径。已有的共享根登记继续有效；要迁到 native 根，先用 `link-location --replace` 改登记路径，再运行 `repair-agent-install --prune-retired`。

当某个命名位置阻塞新的登记时，使用 `unlink-location` 从 registry 移除它。该命令只修改 registry 元数据，不会删除或修改位置中的文件：

```bash
python3 skills/sync-skills/scripts/skill_sync.py unlink-location my-skill-id \
  --location-id project:app-a
```

### 转换现有副本

使用 `convert` 将经过校验的来源物化到新位置，并同时登记两处位置：

```bash
python3 skills/sync-skills/scripts/skill_sync.py convert my-skill-id \
  --source-path /absolute/path/to/my-skill \
  --source-role local \
  --target-path skills/my-skill \
  --target-role repo
```

来源必须包含有效的 `SKILL.md`。目标可以不存在、为空目录或为已有 Skill；已有目标 Skill 会在替换前创建快照。执行前请核实来源和目标的物理路径：`convert` 会解析符号链接，并可能覆盖目标链接指向的目录。来源与目标重叠，或路径与其他已登记位置冲突时会被拒绝。复制前请遵循 [SKILL.md](SKILL.md) 中的检查和信任规则。

### 检查状态、历史与差异

```bash
python3 skills/sync-skills/scripts/skill_sync.py status my-skill-id
python3 skills/sync-skills/scripts/skill_sync.py versions my-skill-id
python3 skills/sync-skills/scripts/skill_sync.py snapshots my-skill-id
python3 skills/sync-skills/scripts/skill_sync.py diff my-skill-id \
  --role local \
  --from-snapshot 20260720T120000Z \
  --to-current
```

- `status` 显示已登记角色、版本、摘要与分歧状态。无分歧结果仅覆盖这些角色；命名位置请使用 `relationships` 检查。
- `status.registered_agent_installs` 展示已登记 Agent 安装位置及保存的来源证据；`clean` 仍只表示角色副本是否一致。
- `status.retired_installs` 与 `status.orphaned_installs` 列出本组已不再管理的安装路径；只要有残留副本还在磁盘上，`clean` 就为 false。用 `link-location` 改变目标路径时会记录原路径，而不是悄悄留下第二个可被发现的副本；`--prune-retired` 会先做快照，且仅当该副本 `SKILL.md` 带有本组的 `metadata.sync_id` 时才删除。
- `versions` 显示曾观察到的版本及其创建/更新时间。
- `snapshots` 列出变更前创建的恢复点。
- `diff` 比较快照、当前角色或明确路径，并报告新增、删除、修改的文本及二进制文件。

### 同步与回滚

副本存在差异时，建议明确指定来源：

```bash
python3 skills/sync-skills/scripts/skill_sync.py sync my-skill-id --source repo
```

`sync` 覆盖角色前会为所有现有角色副本创建快照。仅通过 `link-location` 登记的命名位置不会参与同步，也不会包含在这些快照中。如果多份副本都发生过变化且未指定来源，同步会停止并报告冲突。版本号本身不能证明正式发布状态或内容新旧。在已配置的默认分支上，版本和内容不同必须先核对来源与差异，再显式指定 `--source`；无法确定来源时不会按修改时间自动选择。

项目或已安装 Skill 旁的 `pr-review-loop.yml` 留在原位置，不参与同步复制、快照、摘要或关系报告；同步、Agent 安装修复和回滚会保留目标原有的配置。要把内容一致的旧整机配置迁入所有 Agent 共用的文件，运行：

```bash
python3 skills/sync-skills/scripts/skill_sync.py upgrade-machine-policy
```

命令写入 `$XDG_STATE_HOME/skill/pr-review-loop.yml`；未设置时写入 `$HOME/.local/state/skill/pr-review-loop.yml`。共用文件已存在时不改动；旧文件内容不一致时停止且不写入。

从角色快照恢复所有现有已登记角色，或只恢复指定角色：

```bash
python3 skills/sync-skills/scripts/skill_sync.py rollback my-skill-id \
  --snapshot 20260720T120000Z

python3 skills/sync-skills/scripts/skill_sync.py rollback my-skill-id \
  --snapshot 20260720T120000Z \
  --roles local project
```

回滚不会删除选中的快照，并会在替换当前内容前创建新的回滚前快照。

### 重命名但不改变身份

为旧版名称键控 registry 分配第一个稳定 sync ID：

```bash
python3 skills/sync-skills/scripts/skill_sync.py rename old-skill-name \
  --to my-skill-id \
  --name new-skill-name
```

对于已经拥有稳定 ID 的同步组，`--to` 必须等于当前 ID。只使用 `--name` 修改展示/触发名称；现有稳定 sync ID 不可替换。

### 盘点 Builder 关系

生成本机 HTML、JSON 和 Markdown 报告：

```bash
python3 skills/sync-skills/scripts/skill_sync.py relationships
python3 skills/sync-skills/scripts/skill_sync.py relationships --format html
python3 skills/sync-skills/scripts/skill_sync.py relationships \
  --project app-a=/projects/app-a/skills \
  --strict
```

支持的 Builder 来自 `platforms/*/adapter.json`，报告不依赖硬编码 Agent 列表。报告遵循 `便携源码 -> 同 Agent 的 manifest-v2 构建 -> 本机安装` 推导链，包含显式登记的项目和多层本机位置，按物理路径去重，并报告构建缺失、身份不完整、内容分歧和冲突。

报告默认写入 checkout 专属的仓库外状态目录。如果使用 `--output-dir`，目标必须位于仓库和所有 Skill 输入树之外。使用 `--strict` 时，新报告只要含有问题或未关联副本就返回退出码 2；健康的 `synced` 与 `project-only` 项会通过。

默认 `--format all` 会生成三种格式。打开命令结果中的 `report_paths.html`，即可浏览离线报表：
汇总数据、动态 Builder 列、按名称/状态/路径搜索、仅看异常 Skill、可展开的构建与安装详情，
以及全部警告。搜索只筛选 Skill 表格，警告始终显示。同一 Agent 的多个安装会全部保留，
即使对应构建缺失也会展示。页面不加载远程资源；关闭 JavaScript 后仍可阅读全部记录，
但搜索和筛选不可用。

使用 `--format html`、`--format json` 或 `--format markdown` 可单独生成一种格式；
`--format both` 仍表示 JSON + Markdown。只有选定文件会被刷新，其他已有格式可能保留旧快照。
运行默认命令可同时刷新三种格式，成功的变更操作也会刷新这三份默认报表。HTML 是静态快照，
不是实时监控。全部格式共用私有权限、路径保护和替换失败回滚机制。

### 将本仓库全部 Skill 同步到本机

可以这样提出请求：“把本仓库当前全部 Skill 同步到本机 Agent 安装目录，并处理构建覆盖不完整的问题。”
流程会盘点当前源码和已声明的 Builders；除非你限定 Agent 范围，否则为所有受支持的 Builder
补齐缺失或过期构建，再仅安装到选定的本机目标。盘点命令本身不会构建；构建所有 adapter
也不代表会向每个发现的安装根目录写入内容。

完成报告会分别说明构建覆盖、选定安装的结果和全机警告。版本或内容零漂移不代表缺失构建或
身份问题已经解决。旧机器路径需要经核实后修正登记；已删除或拆分的 Skill 需要在备份后按
用户选择退役，不能自动恢复或改写身份。其他本机 Skill 的元数据警告会保留，直到能够从各自
来源修复。详细流程和恢复边界见[仓库到本机同步流程](references/sync-model.md#repository-to-machine-synchronization)。

### 修复已登记的 Agent 安装

先构建当前 adapter 产物，再从可信 manifest-v2 构建修复已登记安装：

```bash
python3 scripts/agent_build.py codex --force
python3 skills/sync-skills/scripts/skill_sync.py repair-agent-install my-skill-id \
  --agent codex
```

默认会保留存在分歧的安装。只有确实希望替换时才添加 `--discard-local-changes`，并且替换前仍会创建快照。修复会检查 Skill 身份、内容和文件执行权限；遇到不同的非空 sync ID 会拒绝操作；可信构建已经安装时可安全重复执行。普通 `sync` 只用于便携副本，绝不能用它把便携源码直接复制进 Agent 安装目录。

修复前应从选定源码重新构建。通用内容、Agent 覆盖文件、适配器输入、构建器代码和执行权限必须与构建指纹匹配，即使安装文件已一致也会检查。缺少指纹的旧 manifest-v2 构建仍可用于盘点，但安装前必须重建。

明确要求从功能分支、脏工作区、分离 HEAD 或未知来源进行测试安装时，增加 `--allow-development`。它与授权替换本机差异的 `--discard-local-changes` 独立。日常安装使用干净的默认分支构建。外部注册表的安装位置 `provenance` 记录构建及安装核验时的提交、分支、URL、脏状态、指纹和 `test_install`；开发来源信息不会写入通用 Skill 文件。开发变更保留在 `[Unreleased]`，发布收尾时再确定一次版本。

缺少输入或权限证据的旧清单会标记为 `rebuild_required`，严格报告将其视为旧构建。关系报告会比较构建时和当前的输入指纹，即使通用文件字节未变也会标记旧构建。产物文件的执行权限记录在 `output_modes`；执行权限被改动的产物会在安装前被拒绝。新 Agent 快照通过 `original_modes` 记录原权限，回滚会在恢复前核验；旧快照保持兼容。

### 迁移旧版仓库状态

运行期 registry、快照、报告和锁应放在仓库外、按 checkout 隔离的 XDG 状态目录中。下面的命令会复制并校验旧版 `.skill-sync/` 状态，而不会删除来源：

```bash
python3 skills/sync-skills/scripts/skill_sync.py migrate-state
```

迁移会保留文件权限，拒绝不安全路径和不同的已有目标；对相同目标重复运行时不会产生额外变更。在所有协作者都已迁移或备份，并通过独立变更处理旧目录前，请保留 `.skill-sync/`。

完整操作和信任规则见 [SKILL.md](SKILL.md)；身份、冲突、快照、版本与 Agent 构建策略见[同步模型](references/sync-model.md)。

## 何时触发

在以下情况使用本 Skill：

- 链接、转换、同步、比较、审计或回滚 Skill 副本；
- 涉及同一个 Skill 的仓库、项目、机器级、Agent 构建或明确外部副本；
- 需要稳定身份、来源 URL、版本历史、摘要、快照、审计时间或文件差异；
- 盘点本机 Skills、支持的 Builders、生成构建、Agent 安装或关联项目；
- 在唯一的原生根目录初始化 Agent 安装，或修复不完整或存在分歧的已登记 Agent 安装；
- 将已登记本机安装的路径迁到受支持根，或修复非共享旧根上的错误 Agent 身份；
- 将旧版仓库内 Skill 同步状态迁移到仓库外。

## 何时不触发

在以下情况不要使用本 Skill：

- 只是使用某个 Skill 的业务工作流，并不管理它的副本或安装；
- 只创建或修改一个 Skill 的行为，不涉及副本管理；
- 普通应用或仓库工作，与 Skill 同步、转换、盘点、修复或回滚无关；
- 在没有明确同路径、非共享旧根迁移时，把已登记安装重标到另一个 Agent。

## 退出码与恢复

`link`、`link-location`、`unlink-location`、`convert`、`sync`、`rollback`、`rename` 和 `repair-agent-install` 返回退出码 **2** 时，表示变更已成功，但报告刷新失败（`report_status: stale`）。此时只运行返回的 `report_retry_command`，不要重复执行变更。退出码 0 表示请求的操作和报告刷新都已完成。

对于只读的 `relationships --strict`，退出码 **2** 表示新生成的报告中存在问题或未关联副本。不加 `--strict` 时，问题仍会保留在报告中，但不改变命令退出状态。

修复快照可通过 `rollback <sync-id> --snapshot <snapshot-id> --roles local` 恢复。若安装恢复失败，请保留返回的 staging 目录和快照路径。随 Skill 分发的[关系报告校验器](scripts/validate_skill_relationship_report.py)是权威的可执行报告契约；[JSON Schema](references/skill-relationships.schema.json)是说明性的互操作文档。运行时校验只读取共享状态词汇，不执行 Draft 2020-12 约束。
