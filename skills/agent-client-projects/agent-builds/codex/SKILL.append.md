## Create the Local Project in Codex

Use the Codex project listing when available to look for an existing local project on the intended host. Inspect the project's source folders in its settings if the listing does not expose the full set.

Use a supported project-creation action if the current client exposes one. Otherwise use the local desktop UI through available computer-use controls. Open the project creation flow from **Projects**, choose **Local**, enter the project name, and add the verified directories under **Source folders** before choosing **Create project**. For a requirement project, add each worktree root individually. If the client adds additional folders after creation, complete the source set through **Edit project**. Use the user's chosen primary worktree when specified; otherwise use the first source in the request order, since Codex uses the primary as the default working directory and for Git operations and automatic discovery of project instructions.

After saving, reopen the project settings and verify its name and complete source set. For an interrupted attempt, inspect the existing project and finish adding missing folders only when it clearly matches this request. Local folder preparation, opening a folder, creating a Git worktree, and creating a chat are separate from verifying project registration.

For repairs, open **Edit project** on the existing local project and record its current sources and primary folder. Once the Git checks pass, add the verified replacements, set the mapped primary, and remove the obsolete source entries from the project settings. Save and reopen the same project to verify the final sources. Use the project settings' source removal action, which changes the folder reference in the project.

If desktop registration is unavailable, report the pending step with the exact project name and source paths. Use supported client actions for registration and leave private client state files and databases alone.

[Open a local project in Codex](https://learn.chatgpt.com/training/codex-lab/index.html?step=project) · [Projects and chats](https://learn.chatgpt.com/docs/projects)
