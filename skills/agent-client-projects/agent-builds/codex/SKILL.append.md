## Create or Repair a Local Project in Codex

Use the Codex project listing to identify the existing local project and host. A listing that returns only one path verifies that path alone. Use **Edit project → Source folders** or a supported read action that exposes the full set for the same desktop registration. Match the project ID and host or verify the mapping if different interfaces use different IDs. A matching display name alone is insufficient.

Use a supported project-creation action if the current client exposes one. Otherwise use the local desktop UI through available computer-use controls. Open the project creation flow from **Projects**, choose **Local**, enter the project name, and add the verified directories under **Source folders** before choosing **Create project**. For a requirement project, add each worktree root individually. If the client adds additional folders after creation, complete the source set through **Edit project**. Use the user's chosen primary worktree when specified; otherwise use the first source in the request order, since Codex uses the primary as the default working directory and for Git operations and automatic discovery of project instructions.

After saving, verify the project name and complete source set in the active desktop registration. Reopen **Edit project** or use an equivalent supported read action. If an app-server readback shows new roots while the active desktop registration still reports old paths, report that the worktrees are ready and the desktop switch is pending. When the user updates the desktop manually, re-read the full set and check for missing, extra, or duplicate paths. Use the verified registration to resume an interrupted attempt.

For repairs, open **Edit project** on the existing local project and record its current sources and primary folder. Once the Git checks pass, add the verified replacements, set the mapped primary, and remove the obsolete source entries from the project settings. Save and reopen the same project to verify the final sources. Use the project settings' source removal action, which changes the folder reference in the project.

If a supported desktop write action is unavailable, report the pending step with the exact project name and full replacement paths. Use supported client actions for registration and leave private client state files and databases alone.

[Open a local project in Codex](https://learn.chatgpt.com/training/codex-lab/index.html?step=project) · [Projects and chats](https://learn.chatgpt.com/docs/projects)
