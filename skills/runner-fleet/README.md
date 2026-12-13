# Runner Fleet

Language: **English** | [中文](README.zh-CN.md)

Runner Fleet helps an AI agent check which Windows, macOS or Ubuntu devices can run a trusted private repository's GitHub Actions jobs and select the matching `runs-on` labels.

## How To Use It

1. In Codex, ask `$skill-installer` to install [skills/runner-fleet](https://github.com/wk1995/skill/tree/main/skills/runner-fleet). Other clients can use the same directory if they support `SKILL.md`. If you already installed the complete bundle from your Hub, use that copy.
2. Connect to your Hub's private network. If `runner-fleet shared --help` is unavailable, open your trusted Hub's CLI and AI skill download panel. Choose the operating system and architecture of the **computer running the AI agent**. Extract the matching package and put its `bin` directory on the agent's PATH, or give the agent the absolute path to the executable. Keep the copy of the skill you just installed. This public directory contains no CLI, Hub address or credentials.
3. Open the target private repository. Ask the agent to check first, then request the specific workflow change you want.

> Use Runner Fleet to check which devices can run this repository. Leave all files unchanged.

> Route only the test job to Ubuntu. Preserve the existing steps and show me the diff.

The CLI infers the repository from Git's `origin`. Use `runner-fleet shared --repo OWNER/REPO --os windows` to specify it explicitly. `runner-fleet workflow` prints a manual test workflow. A readiness check does not reserve capacity or start a job.

## When It Triggers

Use it for Runner Fleet availability checks, selecting self-hosted labels, preparing a manual smoke test, or troubleshooting queue delays and Ubuntu checkout timeouts.

## When It Does Not Trigger

Skip it for unrelated CI questions, GitHub-hosted jobs, runner lifecycle management, credentials, or running untrusted contributions on private devices. See [the skill instructions](SKILL.md) for the decision rules.
