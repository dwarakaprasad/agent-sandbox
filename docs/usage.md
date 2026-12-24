# Usage

`PROFILE` is the name of a file in `~/.config/sbxctl/profiles/`, without `.toml`.
Every command has `--help`.

## Commands

| Command | What it does |
|---|---|
| `up PROFILE` | creates or starts the sandbox, provisions it and validates it |
| `plan PROFILE` | shows what `provision` would change; changes nothing |
| `provision PROFILE` | brings the sandbox in line with its profile |
| `validate PROFILE` | checks the sandbox and writes a report |
| `status PROFILE` | shows whether it is running |
| `connect PROFILE` | opens a shell in it |
| `code PROFILE` | opens it in a separate VS Code |
| `login PROFILE` | signs in to Claude Code, if needed |
| `remote start`, `stop`, `status PROFILE` | runs the Remote Control server |
| `create`, `start`, `stop`, `restart PROFILE` | manages the sandbox alone; its files are kept |
| `delete PROFILE`, `recreate PROFILE` | asks for the sandbox's name first |
| `identity add`, `list`, `remove` | manages GitHub Apps and service keys |
| `skills list`, `add`, `update`, `remove` | manages the skills all sandboxes share |
| `kits list`, `evaluate` | compares Docker's kits with the tools you need |

`up`, `connect`, `code` and `remote start` begin in the profile's `workdir`.
`--workdir DIR` chooses another directory for that call only.

`delete` and `recreate` refuse if the sandbox holds uncommitted, stashed or
unpushed work, or files outside a Git repository. Files that Git ignores are not
checked. `--discard-work` skips the check, but still asks for the name.

## Profiles

A profile describes one sandbox. For several sandboxes, write several profiles with
different sandbox names. `extends = "base"` takes the defaults from
`profiles/base.toml`; your profile only holds what differs. A list, such as `allow`,
replaces the default list as a whole.

| Section | Setting | Meaning |
|---|---|---|
| `[sandbox]` | `name` | the sandbox's name in `sbx` |
| | `kit`, `template` | Docker's kit, and the image it runs on |
| | `cpus`, `memory` | for example `4` and `"8g"` |
| `[workspace]` | `repositories` | cloned from GitHub, as `"OWNER/REPOSITORY"` |
| | `workdir` | where to start, inside `/home/agent/workspace` |
| `[identities]` | `github`, `openai`, `google`, `openrouter` | the name of an identity you added |
| `[tools]` | a tool's name | the version it needs |
| `[shell]` | `theme`, `plugins` | for Oh My Zsh |
| `[network]` | `allow`, `deny` | hosts, for this sandbox only |
| `[vscode]` | `extensions` | extension IDs |
| `[[skills]]` | `repo`, `select` | a repository, and the skills to take from it |
| `[remote_control]` | `spawn`, `capacity` | defaults for `remote start` |

`kit`, `template`, `cpus`, `memory` and `name` apply when the sandbox is created. After
changing other settings, run `sbxctl provision PROFILE`.

## Provisioning

Each step looks at the sandbox first and changes only what differs.
`provision --only STEP` runs one step:

| Step | What it does |
|---|---|
| `network` | makes the sandbox's own rules match `[network]`, and removes rules added to it by hand |
| `github` | connects the GitHub App and makes its bot the commit author |
| `services` | connects OpenAI, Google and OpenRouter keys |
| `workspace` | clones missing repositories; leaves existing clones alone |
| `tools` | installs what `[tools]` asks for and the image lacks |
| `shell` | sets up Zsh, the theme, the plugins and `JAVA_HOME` |
| `skills` | adds the shared skills in the profile, if they are missing |
| `vscode` | makes VS Code use Zsh and the App's Git access in the sandbox |

## Tool versions

In `[tools]`, `"present"` accepts any version, `"24"` any 24.x release, and
`">=2.1"` that version or newer. Tools that already match are left alone.

A tool with a conflicting version is never replaced without your approval. The
default image has Node.js 22 and the default profile asks for 24, so a new
sandbox needs:

```bash
sbxctl up PROFILE --approve-replace node
```

Claude Code is the exception: a `>=` minimum updates it without asking.

You can choose versions of Java, Node.js, Go, uv and Claude Code. The other tools
come from the image or from Ubuntu's packages, so they accept only `"present"`.
Docker must come with the image. If your network rules block a download,
`sbxctl` names the host to add to `[network] allow` before installing anything.

## Shell

`connect` and an SSH login open Zsh. Single commands over SSH run in Bash,
because `sbx` always starts Bash there. Both find the same tools and variables.

`sbxctl` manages a marked block in `~/.zshrc`, `~/.zshenv`, `~/.profile` and
`/etc/sandbox-persistent.sh`. Lines you add outside it are kept until the sandbox
is recreated. Commands started directly with `sbx exec NAME COMMAND` find the
tools, but don't load variables such as `JAVA_HOME`.

To use `ssh NAME.sbx`, run `sbx setup ssh` once on your machine. It adds an
`Include` line to `~/.ssh/config`. `validate` reports SSH as PENDING until then.

## VS Code

`sbxctl code PROFILE` opens the sandbox in a separate VS Code, with its own data
folder and no GitHub login. **Don't use your normal VS Code while it is signed in to
GitHub:** it [leaks your personal token](security.md#vs-code-and-your-github-login)
into the sandbox.

Copilot is not available there. Your theme and shortcuts don't carry over, but you can
change them in that window. Extensions are downloaded inside the sandbox, from the two
`vsassets.io` hosts that `base.toml` allows. If your profile has its own
`[network] allow`, repeat them there.

## Claude Code

Claude Code uses your claude.ai login, which `sbx` keeps on your machine and shares
with all your sandboxes. `sbxctl login PROFILE` signs in if needed: follow the link it
shows. Claude Code updates itself in the background; restart a running session to use
the new version.

## Remote Control

Work in a sandbox from claude.ai/code or the Claude mobile app, with nobody at
the sandbox's terminal:

```bash
sbxctl remote start PROFILE [--workdir DIR] [--spawn MODE] [--capacity N]
sbxctl remote status PROFILE
sbxctl remote stop PROFILE
```

| Mode | New sessions work in |
|---|---|
| `same-dir` | the same directory, sharing its files |
| `worktree` | their own Git worktree; needs a repository |
| `session` | one session only; `--capacity` doesn't apply |

The defaults come from `[remote_control]` in the profile. One server runs per
sandbox.

The first start in a repository asks whether you trust the folder and want to
enable Remote Control. Answer in your terminal; it returns by itself. Later
starts ask nothing, until you recreate the sandbox.

- **Your machine must stay on and online.** After about 10 minutes without a
  network the server ends. `remote status` says so; start it again.
- **A new chat can take a while to connect.** The page shows "Connecting to your
  computer" meanwhile. `sbx` 0.57.0 blocks the request Claude uses to notice new
  chats at once, so Claude falls back to checking about every 25 to 35 seconds.
  One chat in our tests took several minutes.
- `restart`, `stop` and a reboot end the server. Start it again afterwards.
- Starting again in the same directory within about four hours brings earlier
  sessions back.
- Claude updates itself, but a running server keeps its version. `remote status`
  says when to stop and start it.
- `sbx` turns off Claude Code's permission questions inside sandboxes, so remote
  sessions act without asking.

This needs a paid Claude plan and `sbx settings set claude.remoteControl true`,
which applies to all sandboxes. The credentials stay on your machine.

## Skills

There are two kinds:

- **Shared skills** live in Docker's store on your machine. Every sandbox can read
  them and none can change them.
- **Project skills** come with a repository, in `.claude/skills`. There is nothing
  to set up.

```bash
sbxctl skills list
sbxctl skills add OWNER/REPOSITORY SKILL...
sbxctl skills update SKILL...   # replaces local changes; asks first
sbxctl skills remove SKILL...   # asks first
```

A profile can list the shared skills it needs:

```toml
[[skills]]
repo = "anthropics/skills"
select = ["pdf"]
```

**Changes to shared skills reach every sandbox on your machine.** A skill that is
already in the store is never replaced by a profile or by `add`, even if it came
from another repository. Always the latest version is installed, because `sbx`
can't pin one. `sbx skills` is experimental, so Docker may change it.

If a project skill has the same name as a shared one, Claude uses the shared one.
`validate` reports this as PENDING.

Only add skills you trust: Claude follows their instructions.

## Identities

```bash
sbxctl identity add github NAME     # asks for the Client ID and key path
sbxctl identity list
sbxctl identity remove github NAME  # never touches the key file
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
helper from there. If you do, run `sbxctl provision PROFILE` again.

## Validation

`sbxctl validate PROFILE` prints a table and saves it as JSON in
`~/.local/state/sbxctl/reports/`. It exits with an error if any check fails.

| Status | Meaning |
|---|---|
| PASS | the check ran and succeeded |
| FAIL | the check ran and failed |
| SKIPPED | it doesn't apply, for example because the profile doesn't ask for it |
| PENDING | it waits for something only you can do |

It never writes to your repositories. It sends one short prompt to Claude's smallest
model each time, which counts towards your plan's usage.

## Comparing kits

```bash
sbxctl kits list
sbxctl kits evaluate
sbxctl kits evaluate --kit codex --template IMAGE
```

Each candidate gets a temporary sandbox, which is removed afterwards.
