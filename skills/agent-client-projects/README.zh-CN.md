# AI Agent 客户端项目

语言：[English](README.md)

创建和修复基于 Git 仓库或链接工作树的本地 AI Agent 客户端项目。需求项目的来源一律是从各仓库主工作树派生出的 worktree，不会挂载主工作目录本身。可以替换误挂载的主工作目录，把分散的 worktree 汇总到同一个需求目录，并配置本机默认的需求项目父目录。

## 如何使用

- 「为 `~/repos/android` 下的 Git 仓库创建一个名为 Android 的本地项目。」
- 「在 `~/requirements/bluetooth-reconnect` 下创建名为『蓝牙重连』的需求项目。使用 Android 和后端仓库项目，各自从 `main` 创建 `fix/bluetooth-reconnect` 分支的 worktree。」
- 「修复『glasses 通知需求』项目。把误挂载的仓库主目录换成从主工作树派生的 worktree，把分散的 worktree 移到同一个需求目录。发现任何受影响的工作树有未提交改动就暂停。」
- 「把本机需求项目的默认父目录设为 `~/requirements`。」

Git 仓库项目打开仓库的主工作树。需求项目把每个链接工作树作为来源文件夹挂载，这些 worktree 都从仓库主工作树派生，磁盘上放在同一个需求目录下。并行需求可以各自使用同一仓库的独立 worktree。你可以为每个仓库指定已有分支或起始引用。

worktree 默认使用 `<需求根目录>/<仓库主工作目录名>`，例如 `bluetooth-reconnect/android` 和 `settings-redesign/android`。同一个需求里遇到仓库目录重名时，可以加仓库所属组织或账号前缀，例如 `mobile--android` 和 `platform--android`。前缀仍无法区分，或同一仓库需要两个 worktree 时，可以指定唯一的目录别名。

在需求项目中以 **Local** 模式开始聊天，就可以沿用已有的 worktree。

修复前，Skill 会检查当前项目挂载的每个工作树，以及选作替换项的已有 worktree。发现已暂存、未暂存或未跟踪的改动就暂停。检查通过后，可以迁移干净的链接工作树并保留 Git 登记，再更新原项目的来源文件夹。

默认父目录设为 `~/requirements` 后，「glasses 通知需求」可使用 `~/requirements/glasses 通知需求`，无需再次询问；你也可以为单次操作指定其他路径，它会覆盖默认值。如果既未指定项目路径，也没保存默认父目录，Skill 会先请你确定放在哪里。配置保存在本机的 `$XDG_CONFIG_HOME/agent-client-projects/config.json` 或 `~/.config/agent-client-projects/config.json`。可以用 `unset` 清除已保存的默认值；`set` 会拒绝文件系统根目录和家目录本身。

路径和 worktree 的校验规则见 [Skill 指令](SKILL.md)。客户端的具体操作随各自的 Agent 构建提供，当前构建覆盖 Codex 桌面端。

## 何时触发

- 为已有 Git 仓库创建本地 AI Agent 客户端项目。
- 通过一个或多个 Git 仓库项目的链接工作树创建本地需求项目。
- 替换已有需求项目里的仓库主目录，或归拢分散的 worktree。
- 配置本机需求项目的默认父目录。

## 何时不触发

- 仅创建仓库、分支或 worktree 等独立 Git 操作。
- 创建 ChatGPT 项目、远程项目或新聊天，或仅调整侧边栏顺序。
