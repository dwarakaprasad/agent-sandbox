# Security

The goal: Claude can work freely inside a sandbox, but no real credential is in
there to steal.

## Where credentials live

| Credential | On your machine | In the sandbox |
|---|---|---|
| GitHub App private key | the file you chose | nothing |
| GitHub token (lasts one hour) | made when needed, held by `sbx` | a placeholder |
| OpenAI, Google, OpenRouter keys | the files you chose | a placeholder |
| claude.ai login | held by `sbx` | a placeholder |
| Your SSH keys and agent | unchanged | not reachable |

`sbx` runs a proxy on your machine. The sandbox sends requests with a placeholder,
and the proxy adds the real credential on the way out.

Claude's account email address and organization ID are visible in the sandbox.

`sbxctl`'s own files are readable only by you:

| Path | Holds |
|---|---|
| `~/.config/sbxctl/identities.toml` | App IDs and the paths of key files |
| `~/.config/sbxctl/profiles/` | your profiles |
| `~/.local/state/sbxctl/reports/` | validation reports, without credentials |
| `~/.local/share/sbxctl/vscode` | the separate VS Code |

`sbxctl` refuses keys that other users can read, and keys stored inside its own
project folder. It sends no usage data. Its own requests go only to GitHub.

## What a sandbox can still do

Hiding the token doesn't limit what it allows. Anything in the sandbox can, while
the sandbox exists:

- do everything the GitHub App is allowed to do, in every repository of that
  installation, not only those in the profile
- use your Claude plan, and any service key you connected
- send data to any host your network rules allow

Claude Code also works without asking permission first, because Docker's kit turns
its permission questions off inside sandboxes.

So limit the App's repositories and permissions, protect branches on GitHub, and
allow only the hosts you need. Don't put secrets in a repository or a chat.

## Network rules

`[network]` in a profile sets rules for that sandbox only. Your machine-wide rules
in `sbx` stay as they are and still apply, so `sbxctl` can't make a machine-wide
setting stricter for you. To test that blocking works, put a single host in `deny`;
`validate` then checks that the sandbox can't reach it.

## VS Code and your GitHub login

> **Warning: a VS Code that is signed in to GitHub leaks your personal token into
> the sandbox.** It passes the login to extensions on the remote side, such as
> GitHub Copilot and GitHub Pull Requests, without asking. Anything running in the
> sandbox could then read the token. We saw this with VS Code 1.151.1, and found
> no setting or policy in the official documentation that prevents it.

Always open sandboxes with `sbxctl code PROFILE`. It starts a separate VS Code
that has no GitHub login. Your normal VS Code is not used or changed.

- Don't sign in to GitHub in the separate window.
- Don't connect to a sandbox from your normal VS Code while it is signed in.
- Git and `gh` work without a login, because they use the App.

`sbxctl code` and `validate` search the sandbox's VS Code processes for personal
GitHub tokens and fail if they find one. A search only finds a token that is there
at that moment, so a PASS is not a guarantee.

## Shared skills

Claude follows the instructions in a skill, so add only skills you trust. Shared
skills reach every sandbox on your machine. Sandboxes can read them, not change them.

## If something leaks

| What | Do this |
|---|---|
| GitHub App key | On GitHub, open the App's settings, delete that private key and create a new one. |
| Personal GitHub token from VS Code | Close the window. On GitHub, revoke VS Code under Settings > Applications. Recreate the sandbox. |
| Service key | Revoke it at the provider and replace the key file. |
| You no longer trust a sandbox | `sbxctl stop PROFILE`, then `sbxctl delete PROFILE`. To cut GitHub access at once, suspend the App's installation on GitHub. |
