# sbxctl

Provision Docker Sandboxes for Claude Code from a reusable profile.

**In development.** So far it can compare kits, manage the life of a
sandbox, and give it GitHub access, network rules and cloned repositories. Tool
installation, VS Code, skills and Remote Control are not built yet.

## Usage

Add your GitHub App (see below), copy `profiles/example.toml` to
`~/.config/sbxctl/profiles/NAME.toml`, edit it, then:

```bash
bin/sbxctl up NAME            # create or start, provision and validate
bin/sbxctl provision NAME     # apply profile changes; --only STEP runs one step
bin/sbxctl create NAME        # only create a sandbox and keep it running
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

`provision` can be rerun at any time. Its steps are:

- `network`: makes the sandbox's own rules match `[network]`, and removes rules
  added to it by hand. Machine-wide rules and the kit's rules are not changed.
- `github`: connects the GitHub App and makes the bot the commit author.
- `services`: connects OpenAI, Google and OpenRouter keys.
- `workspace`: clones missing repositories. Existing clones are left alone.

## Identities

```bash
bin/sbxctl identity add github NAME     # asks for the Client ID and key path
bin/sbxctl identity list
bin/sbxctl identity remove github NAME  # never touches the key file
```

`add` signs in to GitHub as your App, lets you pick an installation, and saves
the details to `~/.config/sbxctl/identities.toml`. That file holds the path of
the private key, never the key. Choose the identity in the profile:

```toml
[identities]
github = "NAME"
```

The key and the real token stay on your machine. The sandbox only sees a
placeholder, and `sbx` adds a one-hour token to its GitHub requests.

`openai`, `google` and `openrouter` work the same way, with a file that holds
only the key. OpenRouter also needs `openrouter.ai` in `[network] allow`, unless
your machine-wide rules already allow it. `groq`, `mistral`, `nebius` and `xai`
are not supported, because `sbx` 0.57.0 does not add their keys with the
`claude` kit.

Don't move the `sbxctl` folder while sandboxes use it: `sbx` runs the token
helper from there. If you do, run `sbxctl provision NAME` again.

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
