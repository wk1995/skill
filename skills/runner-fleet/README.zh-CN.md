# Runner Fleet

语言：[English](README.md) | **中文**

Runner Fleet 帮助 AI 查询私有仓库可用的 Windows、macOS 和 Ubuntu 共享自托管 runner，选择 GitHub Actions 的 `runs-on` 标签，生成工作流或排查排队和拉取源码超时。

## 如何使用

1. 在 Codex 中请 `$skill-installer` 安装 [skills/runner-fleet](https://github.com/wk1995/skill/tree/main/skills/runner-fleet)。其他支持 `SKILL.md` 的客户端也可以使用这个目录。如果已经从自己的 Hub 安装过完整包，直接使用已有技能即可。
2. 连上 Hub 所在的私网。如果 `runner-fleet shared --help` 不可用，打开你信任的 Hub 面板，展开「下载 CLI 和 AI 技能」。按**运行 AI 的电脑**选择系统和架构。解压后将包里的 `bin` 目录加入 AI 的 PATH，或把可执行文件的绝对路径告诉 AI。保留刚装好的技能即可。公开目录不包含 CLI、Hub 地址或凭据。
3. 在目标私有仓库中先让 AI 做一次检查，再按需改动工作流。

> 用 Runner Fleet 检查这个仓库能用哪几台设备，只查询，不改文件。

> 只把 test 任务接到 Ubuntu，保留现有步骤，先给我看改动。

CLI 默认从 Git 的 `origin` 识别仓库。也可以用 `runner-fleet shared --repo OWNER/REPO --os windows` 明确指定。`runner-fleet workflow` 会输出可手动触发的测试工作流。预检不会预留槽位或启动任务。

## 何时触发

需要查询 Runner Fleet 设备可用性、选择自托管标签、准备手动试跑，或排查任务排队和 Ubuntu 拉取源码超时时使用。

## 何时不触发

普通 CI 咨询、仅使用 GitHub 托管设备的任务、runner 启停和注册、凭据管理，以及在私有设备上执行不可信代码的请求都不适用。完整规则见 [技能说明](SKILL.md)。
