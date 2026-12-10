# AI Agent 客户端项目

语言：[English](README.md)

审计、创建和修复基于 Git 仓库或链接工作树的本地 AI Agent 客户端项目。可以核对已登记的来源目录，替换误挂载的主工作目录，归拢 worktree，保存和恢复需求项目布局，并配置本机默认父目录。

## 如何使用

- 「只读检查哪些本地项目属于需求项目，并列出修复建议。」
- 「为 `~/repos/android` 下的 Git 仓库创建一个名为 Android 的本地项目。」
- 「在 `~/requirements/bluetooth-reconnect` 下创建名为『蓝牙重连』的需求项目。使用 Android 和后端仓库项目，各自从 `main` 创建 `fix/bluetooth-reconnect` 分支的 worktree。」
- 「修复『glasses 通知需求』项目。把误挂载的仓库主目录换成从主工作树派生的 worktree，把分散的 worktree 移到同一个需求目录。发现任何受影响的工作树有未提交改动就暂停。」
- 「保存『眼镜健康』项目的当前 Git 布局，方便以后恢复来源目录。」
- 「按项目配置恢复『眼镜健康』丢失的 worktree 和客户端来源目录。」
- 「把本机需求项目的默认父目录设为 `~/requirements`。」

Git 仓库项目打开仓库的主工作树。需求项目把每个链接工作树作为来源文件夹挂载，这些 worktree 都从仓库主工作树派生，永远不是主工作目录本身。需求目录必须位于任何 Git 工作树之外。请求中的第一个来源默认作为主来源，除非你另行指定。如果需求分支已在主工作树检出，你也尚未指定新分支名，Skill 可以从已核实的起始提交创建以需求目录命名的分支。主工作树里未提交的改动不会带进新 worktree，Skill 会报告每个 worktree 的起始提交。

worktree 默认使用 `<需求根目录>/<仓库主工作目录名>`，例如 `bluetooth-reconnect/android` 和 `settings-redesign/android`。同一个需求里遇到仓库目录重名时，可以加仓库所属组织或账号前缀，例如 `mobile--android` 和 `platform--android`。前缀仍无法区分，或同一仓库需要两个 worktree 时，可以指定唯一的目录别名。

在需求项目中以 **Local** 模式开始聊天，就可以沿用已有的 worktree。

创建需求项目，或修复一个全部来源都位于需求根目录内的项目时，Skill 会把 `.agent-client-project.json` 保存到需求根目录。已有项目可以补建配置，分支或提交变更后也可以请 Skill 刷新。文件记录主来源，以及每个 worktree 的本机仓库主目录、相对路径、分支、完整提交、可用的上游引用和已初始化的子模块。恢复时，Skill 会核对完整布局，补回缺失的 worktree，再验证原项目的来源登记。恢复依赖 Git 中可用的提交，未提交改动需要另外备份。

修复前，Skill 会检查当前项目挂载的每个工作树，以及选作替换项的已有 worktree。切换来源前会验证所需的已初始化子模块，包括嵌套子模块。发现已暂存、未暂存或未跟踪的改动就暂停。通过检查的 worktree 默认直接迁移。要保留原路径，可以明确说「不迁移已有 worktree」。桌面端无法更新来源时，Skill 会先完成 Git 修复，再列出需要手动切换的路径。被其他项目共用的 worktree 保留原路径，Skill 会为当前需求另建一个 worktree。

默认父目录设为 `~/requirements` 后，「glasses 通知需求」可使用 `~/requirements/glasses 通知需求`，无需再次询问。单次操作指定的路径会覆盖默认值。可以保留项目显示名，并使用 `glasses-notifications` 之类的目录别名。如果既未指定项目路径，也没保存默认父目录，Skill 会先请你确定放在哪里。配置保存在本机的 `$XDG_CONFIG_HOME/agent-client-projects/config.json`；Windows 上未设置该变量时保存在 `%APPDATA%\agent-client-projects\config.json`；其余情况保存在 `~/.config/agent-client-projects/config.json`。可以用 `unset` 清除已保存的默认值；`set` 会拒绝文件系统根目录、家目录本身，以及任何位于 Git 工作树内的路径。Windows 上请用 `python` 或 `py -3` 代替 `python3`。

路径和 worktree 的校验规则见 [Skill 指令](SKILL.md)。客户端的具体操作随各自的 Agent 构建提供，当前构建提供 Codex 适配层。

## 何时触发

- 只读审计已有本地项目，或在修改来源目录前制定修复方案。
- 为已有 Git 仓库创建本地 AI Agent 客户端项目。
- 通过一个或多个 Git 仓库项目的链接工作树创建本地需求项目。
- 替换已有需求项目里的仓库主目录，或归拢分散的 worktree。
- 保存或刷新需求项目布局，或据此恢复丢失的 worktree 和客户端来源目录。
- 配置本机需求项目的默认父目录。

## 何时不触发

- 仅创建仓库、分支或 worktree 等独立 Git 操作。
- 创建 ChatGPT 项目、远程项目或新聊天，或仅调整侧边栏顺序。
