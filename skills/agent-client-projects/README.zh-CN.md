# AI Agent 客户端项目

语言：[English](README.md)

注册本地 Git 仓库，在当前空目录或默认父目录下创建需求项目，也可沿用已有需求的仓库另建需求。新分支默认基于各仓库刚拉取的 origin/main 创建。支持在 Codex、Orca 和 WorkBuddy 中关联需求根目录和各个 worktree，审计和修复关联、归拢 worktree，以及保存和恢复布局。

## 如何使用

### 从空目录开始新需求

1. 「从已有本地项目中注册 Android 和 iOS 仓库。」也可以提供仓库绝对路径。Skill 会把主工作目录和可选的本地基础分支保存在默认父目录配置旁的 `repositories.json` 中。
2. 打开空目录，例如 `~/requirements/glasses-health`，然后说「新建眼镜健康需求，涉及 Android 和 iOS，两个仓库都用 feature/glasses-health 分支，同时关联到 Codex、Orca 和 WorkBuddy。」
3. 打开的目录本身就是需求根目录，里面会有两个 worktree 和 `.agent-client-project.json`。创建前也可以要求只读预览。

单次指定的路径优先。未指定时优先使用 Git 工作树之外的当前空目录，其次使用默认父目录下的需求子目录。隐藏文件也算内容。系统根目录、家目录、默认父目录本身和已保存需求的子目录不会被自动选中。如果明确说「只用当前空目录」，目录不合适时会暂停。

创建新分支前，Skill 默认从各仓库拉取最新的 `origin/main`，直接提供路径时也一样。任一仓库拉取失败，本次不会创建任何 worktree。可在注册时指定本地基础分支，也可在本次需求中指定起点，后者优先。已有分支和已保存的布局保留原来的提交。

可以随时要求列出、更新或取消仓库别名。临时指定路径或分支只影响本次操作。取消注册会保留仓库和已有项目。详见[仓库注册命令](references/repository-registry.md)。

### 在需求 A 中创建需求 B

在 A 的根目录、任一 worktree 或其子目录中直接说「创建需求 B」。默认沿用 A 记录的全部主仓库和主来源。B 会在配置的默认父目录下单独建目录，未配置时与 A 同级。各仓库以 B 的目录名创建新分支，起点使用注册时指定的基础分支，未指定时拉取最新的 `origin/main`。A 的功能提交和未提交改动都留在 A 中。

也可以说「只为 Android 创建需求 B」，或「基于本地 develop 分支创建需求 B」。

### 其他常用请求

- 「只读检查哪些本地项目属于需求项目，并列出修复建议。」
- 「为 `~/repos/android` 下的 Git 仓库创建一个名为 Android 的本地项目。」
- 「在 `~/requirements/bluetooth-reconnect` 下创建名为『蓝牙重连』的需求项目。使用 Android 和后端仓库项目，各自从 `main` 创建 `fix/bluetooth-reconnect` 分支的 worktree。」
- 「修复『glasses 通知需求』项目。把误挂载的仓库主目录换成从主工作树派生的 worktree，把分散的 worktree 移到同一个需求目录。发现任何受影响的工作树有未提交改动就暂停。」
- 「保存『眼镜健康』项目的当前 Git 布局，方便以后恢复来源目录。」
- 「按项目配置恢复『眼镜健康』丢失的 worktree 和客户端来源目录。」
- 「把本机需求项目的默认父目录设为 `~/requirements`。」

Git 仓库项目打开仓库的主工作树。需求项目同时关联专属根目录和每个从仓库主工作树派生的 worktree。需求目录必须位于任何 Git 工作树之外。请求中的第一个 worktree 默认作为主来源，除非你另行指定。如果需求分支已在主工作树检出，你也尚未指定新分支名，Skill 可以从已核实的起始提交创建以需求目录命名的分支。主工作树里未提交的改动不会带进新 worktree，Skill 会报告每个 worktree 的起始提交。

worktree 默认使用 `<需求根目录>/<仓库主工作目录名>`，例如 `bluetooth-reconnect/android` 和 `settings-redesign/android`。同一个需求里遇到仓库目录重名时，可以加仓库所属组织或账号前缀，例如 `mobile--android` 和 `platform--android`。前缀仍无法区分，或同一仓库需要两个 worktree 时，可以指定唯一的目录别名。

### 选择客户端

- 「为 Android 和 iOS 创建『眼镜健康』需求，在 Codex、Orca 和 WorkBuddy 中关联同一个需求根目录和两个 worktree，Android 为主来源。」
- 「用 `~/requirements/bluetooth-reconnect` 下已有的 Android 和后端 worktree 创建 Orca 项目『蓝牙重连』，以 Android 为主来源。」
- 「按刚才保存的布局创建同名 WorkBuddy 分组，复用两个 worktree，把 Android 设为主要文件夹。」
- 「只读对比 Orca 项目、WorkBuddy 分组和已保存的布局，分别列出哪些目录没关联、哪些 worktree 已丢失。」

以 `~/requirements/glasses-health` 为例，每个目标客户端都要核对以下三个路径。

| 路径 | Codex 来源文件夹 | [Orca](references/orca-projects.md) | [WorkBuddy](references/workbuddy-groups.md) 分组 |
| --- | --- | --- | --- |
| `glasses-health/` | 需求根目录 | 文件夹工作空间 | 关联文件夹 |
| `glasses-health/android/` | 主来源 | 关联 worktree | 主要文件夹 |
| `glasses-health/ios/` | 来源文件夹 | 关联 worktree | 关联文件夹 |

已有项目可以直接说「补上需求根目录，保留现有 worktree 和主来源」。根目录可从布局文件所在位置确定，无需转换旧配置。如果客户端合并或拒绝父子目录，Skill 会列出仍未完成的关联。在 Codex 中以 **Local** 模式开始聊天即可复用已有 worktree。

国内版 WorkBuddy 一个分组最多关联 16 个本地文件夹，包含 1 个需求根目录和最多 15 个 worktree。国际版 WorkBuddy AI 是独立产品，具体操作以该版本提供的功能为准。

要预览已保存的布局，在 Skill 目录下运行对应命令，传入需求目录的绝对路径。命令只检查 Git 并输出待登记清单。实际登记和回读验证由 Skill 通过客户端支持的操作完成。如果无法操作客户端，Skill 会列出待办步骤。

```bash
python3 scripts/project_config.py plan "$HOME/requirements/glasses-health" --client codex
python3 scripts/project_config.py plan "$HOME/requirements/glasses-health" --client orca
python3 scripts/project_config.py plan "$HOME/requirements/glasses-health" --client workbuddy
```

如果 WorkBuddy 分组要用其他名称，可以在对应命令后加 `--group-name "移动端健康"`，已保存的项目名称保持不变。

### 保存、恢复与修复

创建需求项目，或修复一个全部来源都位于需求根目录内的项目时，Skill 会把 `.agent-client-project.json` 保存到需求根目录。已有项目可以补建配置，分支或提交变更后也可以请 Skill 刷新。文件记录主来源，以及每个 worktree 的本机仓库主目录、相对路径、分支、完整提交、可用的上游引用和已初始化的子模块。恢复时，Skill 会核对完整布局，补回缺失的 worktree，再验证原项目的来源登记。恢复依赖 Git 中可用的提交，未提交改动需要另外备份。

修复前，Skill 会检查当前项目挂载的每个工作树，以及选作替换项的已有 worktree。切换来源前会验证所需的已初始化子模块，包括嵌套子模块。发现已暂存、未暂存或未跟踪的改动就暂停。通过检查的 worktree 默认直接迁移。首次迁移前会统一补齐所有目标的父目录，包括尚未创建的需求根目录。要保留原路径，可以明确说「不迁移已有 worktree」。桌面端无法更新来源时，Skill 会先完成 Git 修复，再列出需要手动切换的路径。被其他项目共用的 worktree 保留原路径，Skill 会为当前需求另建一个 worktree。

未选中可用空目录时，若默认父目录为 `~/requirements`，「glasses 通知需求」可使用 `~/requirements/glasses 通知需求`，无需再次询问。单次操作指定的路径会覆盖默认值。可以保留项目显示名，并使用 `glasses-notifications` 之类的目录别名。如果无法确定目标目录，Skill 会先请你确定放在哪里。配置保存在本机的 `$XDG_CONFIG_HOME/agent-client-projects/config.json`；Windows 上未设置该变量时保存在 `%APPDATA%\agent-client-projects\config.json`；其余情况保存在 `~/.config/agent-client-projects/config.json`。可以用 `unset` 清除已保存的默认值；`set` 会拒绝文件系统根目录、家目录本身，以及任何位于 Git 工作树内的路径。Windows 上请用 `python` 或 `py -3` 代替 `python3`。

路径和 worktree 的校验规则见 [Skill 指令](SKILL.md)。在其他受支持的 Agent 中使用时，指定要操作的目标客户端即可。

## 何时触发

- 在现有需求中另建独立需求，可以省略仓库和分支名。
- 管理本地仓库别名和基础分支，或在空目录中使用已注册的仓库发起新需求。
- 在 Codex、Orca 或 WorkBuddy 中登记、审计或补回需求根目录与各个 worktree，或跨客户端复用已有布局。
- 只读审计已有本地项目，或在修改来源目录前制定修复方案。
- 为已有 Git 仓库创建本地 AI Agent 客户端项目。
- 通过一个或多个 Git 仓库项目的链接工作树创建本地需求项目。
- 替换已有需求项目里的仓库主目录，或归拢分散的 worktree。
- 保存或刷新需求项目布局，或据此恢复丢失的 worktree 和客户端来源目录。
- 配置本机需求项目的默认父目录。

## 何时不触发

- 仅创建仓库、分支或 worktree 等独立 Git 操作。
- 创建 ChatGPT 项目、远程项目或新聊天，仅在分组间移动任务，或仅调整侧边栏顺序。
