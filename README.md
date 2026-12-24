# sbxctl

Provision Docker Sandboxes for Claude Code from a reusable profile.

**In development.** So far it can compare kits, manage the life of a
sandbox, and set up GitHub access, network rules, repositories, tools, the shell,
VS Code, Claude Code, skills and Remote Control.

## Usage

Add your GitHub App (see below), copy `profiles/example.toml` to
`~/.config/sbxctl/profiles/NAME.toml`, edit it, then:

```bash
bin/sbxctl up NAME            # create or start, provision and validate
bin/sbxctl plan NAME          # show what provision would change
bin/sbxctl provision NAME     # apply profile changes; --only STEP runs one step
bin/sbxctl create NAME        # only create a sandbox and keep it running
bin/sbxctl status NAME
bin/sbxctl validate NAME      # check it and write a JSON report
bin/sbxctl connect NAME       # open a shell; --workdir DIR chooses where
bin/sbxctl login NAME         # sign in to Claude Code, if needed
bin/sbxctl code NAME          # open it in a separate VS Code
bin/sbxctl remote start NAME  # work from claude.ai/code or the Claude app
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
- `tools`: installs what `[tools]` asks for and the image lacks.
- `shell`: sets up Zsh with your Oh My Zsh theme and plugins, and `JAVA_HOME`.

- `skills`: adds the shared skills listed in the profile, if they are missing.
- `vscode`: tells VS Code, in the sandbox only, to use Zsh and the bot's Git access.

`connect`, `code` and `up` start in the profile's `workdir`; `--workdir DIR` chooses
another for that call.

### Shell

`connect` and an SSH login open Zsh. Single commands over SSH run in Bash,
because `sbx` always starts Bash there. Both find the same tools and variables.

`sbxctl` manages a marked block in `~/.zshrc`, `~/.zshenv`, `~/.profile` and
`/etc/sandbox-persistent.sh`. Lines you add outside it are kept until the sandbox
is recreated. Commands started directly with `sbx exec NAME COMMAND` find the
tools, but don't load variables such as `JAVA_HOME`.

To use `ssh NAME.sbx`, run `sbx setup ssh` once on your machine. It adds an
`Include` line to `~/.ssh/config`. `validate` reports SSH as PENDING until then.

### Tool versions

In `[tools]`, `"present"` accepts any version, `"24"` any 24.x release, and
`">=2.1"` that version or newer. Tools that already match are left alone.

A tool with a conflicting version is never replaced without your approval. The
default image has Node.js 22 and the default profile asks for 24, so a new
sandbox needs:

```bash
bin/sbxctl up NAME --approve-replace node
```

Claude Code is the exception: a `>=` minimum updates it without asking.

You can choose versions of Java, Node.js, Go, uv and Claude Code. The other tools
come from the image or from Ubuntu's packages, so they accept only `"present"`.
Docker must come with the image. If your network rules block a download,
`sbxctl` names the host to add to `[network] allow` before installing anything.

## VS Code

> **Warning: a VS Code that is signed in to GitHub leaks your personal token into
> the sandbox.** It passes the login to extensions on the remote side, such as
> GitHub Copilot and GitHub Pull Requests, without asking. Anything running in the
> sandbox could then read the token. We saw this with VS Code 1.151.1, and found
> no setting or policy in the official documentation that prevents it.

Always open sandboxes with `sbxctl code NAME`. It starts a separate VS Code with
its own data folder, `~/.local/share/sbxctl/vscode`, which has no GitHub login.
Your normal VS Code is not used or changed.

- **Don't sign in to GitHub in that window,** and don't connect to a sandbox from
  your normal VS Code while it is signed in.
- Git and `gh` work without a login, because they use the bot.
- Copilot is not available there. The Claude Code extension is installed.
- Your theme and shortcuts don't carry over. You can change them in that window.

`sbxctl code` and `validate` search the sandbox's VS Code processes for personal
GitHub tokens and fail if they find one. A search can only find a token that is
there at that moment. If one is found, close the window, revoke VS Code's access
under GitHub > Settings > Applications, and recreate the sandbox.

This needs VS Code on your machine and `sbx setup ssh`. Extensions are downloaded
inside the sandbox, from the two addresses that `base.toml` allows. If your
profile has its own `[network] allow`, repeat them there.

## Claude Code sign-in

Claude Code uses your claude.ai login. `sbx` keeps that login on your machine and
shares it with all your sandboxes, so you normally sign in once, not once per
sandbox. Inside a sandbox there is only a placeholder. Your account's email
address and organization ID are visible there.

`sbxctl login NAME` signs in if needed. It opens nothing itself: follow the link
it shows. API keys are not supported.

`validate` checks that the login works and that no real token is in the sandbox.
It sends one short prompt to Claude's smallest model each time, which counts
towards your plan's usage.

Claude Code updates itself in the background. Restart a running session to use
the new version.

## Remote Control

Work in a sandbox from claude.ai/code or the Claude mobile app, with nobody at
the sandbox's terminal:

```bash
bin/sbxctl remote start NAME [--workdir DIR] [--spawn MODE] [--capacity N]
bin/sbxctl remote status NAME
bin/sbxctl remote stop NAME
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
  Some chats have taken several minutes.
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
bin/sbxctl skills list
bin/sbxctl skills add OWNER/REPOSITORY SKILL...
bin/sbxctl skills update SKILL...   # replaces local changes; asks first
bin/sbxctl skills remove SKILL...   # asks first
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
