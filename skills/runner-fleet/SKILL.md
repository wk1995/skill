---
name: runner-fleet
description: Use Runner Fleet to check shared Windows, macOS and Ubuntu runners for a private GitHub repository, choose runs-on labels, prepare a workflow or diagnose a queued job or checkout timeout.
metadata:
  sync_id: "runner-fleet"
  version: "0.1.0"
  triggering:
    include:
      - Check shared runner availability for a private repository connected to Runner Fleet.
      - Route a trusted GitHub Actions job or generate a manual smoke test for a Fleet device.
      - 排查 Runner Fleet 任务排队或 Ubuntu 拉取源码超时。
    exclude:
      - General workflow questions unrelated to Runner Fleet or jobs using only GitHub-hosted runners.
      - Register, start, stop or remove runners, manage credentials, or run untrusted contributions on private hosts.
---

# Runner Fleet

在目标仓库执行 `runner-fleet shared`。若本技能目录下带有 `bin/runner-fleet`（Windows 为 `bin/runner-fleet.exe`），优先用它的绝对路径执行下列命令，保留目标仓库为工作目录。它从 Git 的 origin 识别 GitHub 仓库，返回 Hub 最近一次发现的范围和实时槽位快照。查询不占槽，也不会触发构建。用户仅要求检查时，汇报结果即可。

## 选择设备

- 指定系统时运行 `runner-fleet shared --os windows`、`--os macos` 或 `--os linux`。Ubuntu 使用 Linux。工作区没有标准 GitHub origin 时，从确认过的项目上下文获取名称，用 `--repo OWNER/REPO` 明确指定。不要回显可能含凭据的远端 URL。
- 读取 `.data.eligible`、`.data.targets[]` 下的 `ready`、`reason`、`device`、`runs_on`。总的 `.data.ready` 表示至少一个所查平台可用。只使用目标平台返回的完整标签数组。按项目工具链和用户指定平台选择，不自动跨系统替换。GitHub 负责分配任务，预检不保证立即运行。
- 退出 0 表示可用。退出 2 检查参数和仓库名。退出 3 检查 Hub 连通性、证书和发现状态，不能由此断言设备离线。退出 4 时区分仓库未发现与设备暂不可用。新仓库等一轮扫描后可复查一次，仍未发现就报告原因。`runner-fleet check` 只检查已经注册的 runner，不能用它判断按需创建的共享 runner。
- 找不到命令时，检查用户本地 bin 目录和已解压的配套包。公开技能不含 CLI。若仍缺失，请说明需要从用户信任的 Hub 面板下载与运行 AI 的电脑匹配的包，使用其中的 `bin` 目录。不要覆盖已安装的技能、执行项目仓库内来源不明的程序或猜测设备状态。已有独立 CLI 时可使用用户配置的 `RUNNER_FLEET_HUB_URL` 和 `RUNNER_FLEET_CA_FILE`。浏览器的只读 HTTP 入口不能作为 CLI 地址。禁止跳过证书校验，不读取或复制服务端凭据。

## 接入 GitHub Actions

1. 先确认是可信私有仓库。检查 `git status`、已有工作流的事件、权限、矩阵、容器、架构及环境依赖。避免将外部贡献者可控的代码或不可信 PR 引入自托管设备。仓库不符合范围时停止接入。
2. 用户要求接入已有任务时，仅修改目标 job 的 `runs-on`，保留其他平台和步骤。例如 `runs-on: [self-hosted, runner-fleet, macOS]`。原配置依赖特殊标签或工具链时先验证兼容性。
3. 首次试跑用 `runner-fleet workflow` 取得可手动选择系统的 YAML。确认命令成功后写入未被占用的 `.github/workflows/fleet.yml`，不要覆盖已有文件。手动触发需要先将文件合入默认分支。
4. Ubuntu 在 `actions/checkout` 拉取代码时超时，可用 `runner-fleet workflow --template linux-source` 查看源码包示例。仅在项目无需 Git 历史、子模块或完整 LFS 支持时采用，使用 GitHub 自动提供的只读授权，不新增 Secret。
5. 校验 YAML 和 `git diff --check`，报告仓库、系统、标签、改动路径和验证边界。只在任务授权范围内提交、推送或触发真实工作流。若已获授权执行测试，用 `gh run view RUN_ID --json status,conclusion,jobs` 和实际任务日志核对 `rf-job-` 执行实例及结果。排队可能需要一轮扫描，勿反复创建任务。

不需要给仓库预注册常驻 runner，也不需要启停或删除实例。
