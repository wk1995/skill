# AI Agent 客户端项目

语言：[English](README.md)

使用 Git 仓库，或使用同一个需求目录下的一个或多个 Git 链接工作树，创建本地 AI Agent 客户端项目。适用于在 Codex 桌面端创建单仓或跨仓项目。

## 如何使用

- 「为 `~/repos/android` 下的 Git 仓库创建一个名为 Android 的 Codex 项目。」
- 「在 `~/requirements/bluetooth-reconnect` 下创建名为『蓝牙重连』的 Codex 需求项目。使用 Android 和后端仓库项目，各自从 `main` 创建 `fix/bluetooth-reconnect` 分支的 worktree。」

Git 仓库项目打开仓库的主工作树。需求项目把每个链接工作树作为来源文件夹挂载，磁盘上的这些 worktree 都放在同一个需求目录下。并行需求可以各自使用同一仓库的独立 worktree。你可以为每个仓库指定已有分支或起始引用。

worktree 默认使用 `<需求根目录>/<仓库主工作目录名>`，例如 `bluetooth-reconnect/android` 和 `settings-redesign/android`。同一个需求里遇到仓库目录重名时，可以加仓库所属组织或账号前缀，例如 `mobile--android` 和 `platform--android`。前缀仍无法区分，或同一仓库需要两个 worktree 时，可以指定唯一的目录别名。

在需求项目中以 **Local** 模式开始 Codex 聊天，就可以沿用已有的 worktree。

路径和 worktree 的校验规则见 [Skill 指令](SKILL.md)。Codex 的具体操作随 Codex 构建提供。

## 何时触发

- 为已有 Git 仓库创建本地 Codex 项目。
- 通过一个或多个 Git 仓库项目的链接工作树创建本地 Codex 需求项目。

## 何时不触发

- 仅创建仓库、分支或 worktree 等独立 Git 操作。
- 创建 ChatGPT 项目、远程项目或新聊天，或整理侧边栏。
