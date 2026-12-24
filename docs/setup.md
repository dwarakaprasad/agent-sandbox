# Setup

You do this once per machine. After that, a new sandbox takes one command.

## 1. Check the requirements

- Ubuntu 24.04 with Python 3.12, Git and `openssl`. Other systems are untested.
- Docker Sandboxes: `sbx` installed and signed in. `sbxctl` was tested with 0.57.0.
- A paid Claude plan. Claude Code signs in with claude.ai; API keys are not
  supported.
- A GitHub App you control, to work with private repositories or to push.
- VS Code, if you want to use `sbxctl code`.

## 2. Prepare `sbx`

```bash
sbx setup ssh                                # for SSH and VS Code
sbx settings set claude.remoteControl true   # only for Remote Control
```

Both affect your whole machine. The first adds an `Include` line to
`~/.ssh/config`. The second applies to every sandbox.

## 3. Get `sbxctl`

Clone this repository to a place where it can stay. `sbx` runs a helper from this
folder to renew GitHub tokens. If you move it later, run
`sbxctl provision PROFILE` for each sandbox.

The examples in these guides write `sbxctl`. Either call it as `bin/sbxctl` from
this folder, or link it into a folder on your `PATH`:

```bash
ln -s "$PWD/bin/sbxctl" ~/.local/bin/sbxctl
```

## 4. Create and add your GitHub App

On GitHub, create an App, install it on the repositories Claude may work with,
and download a private key. These repository permissions cover normal work:

| Permission | Access | Needed for |
|---|---|---|
| Contents | Read and write | clone, fetch, push |
| Pull requests | Read and write | `gh pr create` |
| Metadata | Read | always required by GitHub |

Grant more only if you need it, because the sandbox gets everything the App may do.
Protect important branches on GitHub: `sbxctl` doesn't restrict what the App can push.

Then keep the key private and add the App:

```bash
chmod 600 /path/to/private-key.pem
sbxctl identity add github my-bot
```

It asks for the App's Client ID and the path of the key, signs in to GitHub to
check them, and lets you pick an installation if there are several. It saves the
path of the key, never the key, in `~/.config/sbxctl/identities.toml`.

## 5. Write a profile

```bash
mkdir -p ~/.config/sbxctl/profiles
cp profiles/example.toml ~/.config/sbxctl/profiles/my-project.toml
```

Edit the copy: the sandbox name, your repositories and the identity you just
added. [Usage](usage.md#profiles) explains every setting.

## 6. Create the sandbox

```bash
sbxctl up my-project --approve-replace node
```

`--approve-replace node` is needed because Docker's image has Node.js 22 and the
default profile asks for 24. Later runs of `up` don't need it.

The command ends with a table of checks. Every line should say PASS, SKIPPED or
PENDING. PENDING lines say what to do.

If Claude Code isn't signed in yet, run `sbxctl login my-project` and follow the
link. `sbx` keeps this login on your machine for all sandboxes, so you normally do
it only once.

## Steps that can't be automated

| Step | When |
|---|---|
| Create the GitHub App and download its key | once |
| Sign in to claude.ai | once per machine |
| Answer Remote Control's trust questions | at the first start in a repository, and again after `recreate` |
| Accept the prompts of the separate VS Code | the first time you use it |
| Type the sandbox's name to delete or recreate it | every time |
