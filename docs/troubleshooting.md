# Troubleshooting

Start with these. None of them changes the sandbox's setup:

```bash
sbxctl status PROFILE
sbxctl validate PROFILE   # shows what fails, and writes a report
sbxctl plan PROFILE       # shows what provision would change
```

Provisioning can be repeated safely. After fixing a problem, run
`sbxctl provision PROFILE`, or one step with `--only STEP`.

## Setup and profiles

| Message | What to do |
|---|---|
| `profile NAME not found` | Put it in `~/.config/sbxctl/profiles/NAME.toml`. |
| `unknown setting` or `unknown section` | Check the spelling against [Usage](usage.md#profiles). |
| `no github identity named NAME` | Run `sbxctl identity add github NAME`, or correct the name in the profile. |
| `can be read by other users` | Run the `chmod 600` command it shows. |
| `is inside the sbxctl project` | Move the key out of this folder, so it can't be committed. |
| `this App is not installed on any account` | Install the App on GitHub, then add it again. |
| `sbx is not installed or not on PATH` | Install Docker Sandboxes, or open a new terminal. |

## Provisioning

| Message | What to do |
|---|---|
| `these tools have a different version` | Add `--approve-replace TOOL`, or accept the existing version with `"present"` in `[tools]`. |
| `sbxctl cannot install` | Use an image that has the tool, or change `[tools]`. |
| `installing needs network access to` | Add the hosts it names to `[network] allow`, then run `provision` again. |
| `is a clone of another repository`, or `is not a Git repository` | Something else already uses that folder. Move it inside the sandbox. |

**Changed CPUs, memory, kit or image have no effect.** They are fixed when the
sandbox is created. Use `sbxctl recreate PROFILE`.

## GitHub

**Git or `gh` says a private repository doesn't exist, or asks for a login.** The
token was not added. Check, in this order:

1. Is the repository part of the App's installation on GitHub?
2. Is the private key still at the path that `sbxctl identity list` shows?
3. Has the `sbxctl` folder moved? Then run `sbxctl provision PROFILE`.

**A push is rejected.** The App lacks Contents write access, or the branch is
protected. Both are settings on GitHub. After changing the App's permissions,
accept the change on its installation.

**`validate` fails on "no personal GitHub secret for all sandboxes".** `sbx` holds
a GitHub secret that applies to every sandbox and might be used instead of the App.
Look at it with `sbx secret ls`, and remove it if you don't need it.

## Claude Code

**Not signed in:** run `sbxctl login PROFILE`.

**`a real Claude login is stored inside`:** run the `claude auth logout` it shows in
the sandbox, then `sbxctl login PROFILE`.

## SSH and VS Code

**`this machine cannot reach sandboxes over SSH yet`, or SSH is PENDING:** run
`sbx setup ssh` once.

**`VS Code has not connected yet`:** look for a question in its window, answer it,
and run `sbxctl code PROFILE` again.

**`VS Code extensions need network access to`:** a profile with its own `allow` list
replaces the default one. Repeat the two `vsassets.io` hosts from
`profiles/base.toml`.

**A personal GitHub token was found:** follow
[If something leaks](security.md#if-something-leaks).

## Remote Control

**The page shows "Connecting to your computer".** Wait a few minutes: new chats
connect [slowly](limitations.md#limits-set-by-other-products). Check
`sbxctl remote status PROFILE` meanwhile. It should say connected, on the sandbox
you chose on the page.

**`Claude Code asks once whether to trust this folder`:** run the command in a
terminal, not from a script, and answer the questions.

**The server has ended.** It ends when the sandbox stops or your machine is offline
for about 10 minutes. Run `sbxctl remote start PROFILE`.

**It can't connect at all.** Check that `sbx settings get claude.remoteControl` says
`true`.

## Deleting

**`this work exists only in the sandbox`:** push it, or add `--discard-work` to lose it.

**`has host folders mounted, so sbxctl did not create it`:** `sbxctl` leaves such
sandboxes alone. Manage it with `sbx`.
