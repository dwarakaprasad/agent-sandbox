# sbxctl

Provision Docker Sandboxes for Claude Code from a reusable profile.

**In development.** So far it can compare kits and manage the life of a
sandbox. GitHub access, tool installation, VS Code, skills and Remote Control
are not built yet.

## Usage

Copy `profiles/example.toml` to `~/.config/sbxctl/profiles/NAME.toml`, edit it,
then:

```bash
bin/sbxctl create NAME        # create a sandbox and keep it running
bin/sbxctl status NAME
bin/sbxctl validate NAME      # check it and write a JSON report
bin/sbxctl connect NAME       # open a shell; --workdir DIR chooses where
bin/sbxctl stop NAME          # files are kept
bin/sbxctl start NAME
bin/sbxctl restart NAME
bin/sbxctl delete NAME        # asks for the name; refuses to lose unpushed work
bin/sbxctl recreate NAME
```

No host folder is ever mounted. The one exception is Docker's own skills store,
which `sbx` mounts read-only.

`delete` and `recreate` refuse if the sandbox holds uncommitted, stashed or
unpushed work, or files outside a Git repository. Files that Git ignores are not
checked. `--discard-work` skips the check, but still asks for the name.

## Comparing kits

```bash
bin/sbxctl kits list
bin/sbxctl kits evaluate
bin/sbxctl kits evaluate --kit codex --template IMAGE
```

Each candidate gets a temporary sandbox, which is removed afterwards.

## Requirements

Requires Ubuntu 24.04, Python 3.12 and a signed-in `sbx`. Other systems are
untested.

Run the tests with `python3 -m unittest`.
