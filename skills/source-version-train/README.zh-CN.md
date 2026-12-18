# 源码版本列车

语言：[English](README.md) | **中文**

`source-version-train` 把需求分支送入按版本划分的集成分支和可见的发布 PR，再生成不可见的发布候选，然后调用打包与发布，最终为实际打包的提交打 Tag。仓库声明的每个产物都必须在打 Tag 和合入默认分支之前存在；完全没有打包流程的仓库可以合入但不打 Tag。它按配置检查 PR 门禁，核对构建回执与合并历史，支持本地恢复并按条件清理。本 Skill 只编排源码：存在产物时由可用的 `build-pipeline-engineering` 打包，发布默认发送到 GitHub Actions Artifacts，不点名其他渠道。

## 如何使用

请尽可能提供仓库、需求或分支名称、版本号和目标代码阶段：

```text
使用 source-version-train 为这个需求创建功能分支。
将 feature/login 和 feature/report 选入 dev_1.4.0。
列出已经满足代码集成条件的需求 PR。
将通过评审的代码提升到 publish_1.4.0，并完成源码 Tag。
```

该 Skill 会解析默认分支，在版本确定前保留独立需求分支，检查 PR 就绪状态，并按选定的目标版本初始化仓库内全部版本值。集成分支和发布分支的名称只由仓库的 `integration_template` 与 `publish_template` 决定，默认分别是 `dev_<version>` 和 `publish_<version>`；仓库可以替换这两个模板，不会额外叠加前缀。

升级到 4.0 时，将旧清理配置拆成打标签前失败和最终校验通过后两个开关，隐藏引用迁到 `refs/release-candidates/`，已合入的需求状态改读 `integrated`。在 Skill 目录中运行 `python3 scripts/code_release_train.py inventory --config .release/code-release-train.yml`，将路径换成项目配置。诊断、本地恢复和清理见[辅助工具说明](references/code-train-contract.md#finalization-verification-helper)。只有明确授权并验证通过后才能删除远端引用。

操作步骤、门禁、重试与恢复规则，以及最终校验方式见 [SKILL.md](SKILL.md)；分支、门禁、打包、发布、Tag 与最终合入的要求见[源码列车契约](references/code-train-contract.md)。本 README 不再重复这些流程。

## 何时触发

适用于需求分支、版本范围选择、`dev_<version>` 集成、PR 中可见的受保护 `publish_<version>` 分支、不可见 release 候选、代码门禁、源码版本元数据或源码 Tag。

## 何时不触发

不要用于实现签名、打包、校验和生成、构建输出保留或单个发布目的地。打包实现使用 `build-pipeline-engineering`。普通代码修改如果不涉及版本列车，也不触发本 Skill。
