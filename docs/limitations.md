# Limitations

Tested on Ubuntu 24.04 with `sbx` 0.57.0, Claude Code 2.1.358 and VS Code 1.151.1.

## Not supported

- **Other assistants.** Only Claude Code is set up. Codex and GitHub Copilot are not.
- **Anthropic API keys.** A project that calls the Claude API can't get a key from
  `sbxctl`.
- **Other service keys.** Only OpenAI, Google and OpenRouter work. `sbx` doesn't
  add keys for `groq`, `mistral`, `nebius` and `xai` with the `claude` kit. AWS
  can't work this way, because its tools sign requests with the real key.
- **Host folders.** Nothing from your machine is mounted, so there is no shared
  project folder. Use Git to move work in and out.
- **Several GitHub identities at once.** A sandbox uses one at a time.

## Limits set by other products

- **New Remote Control chats connect slowly.** `sbx` blocks the request Claude
  Code uses to notice them at once, so it checks about every 25 to 35 seconds
  instead. One chat in our tests took several minutes.
- **SSH commands run in Bash.** `sbx` always starts Bash; only interactive logins
  switch to Zsh.
- **Shared skills can't be pinned** to a version, and `sbx skills` is experimental.
- **A signed-in VS Code leaks your GitHub login.** See
  [Security](security.md#vs-code-and-your-github-login).
- **The kit, image, CPUs and memory** of a sandbox are fixed when it is created.
  Changing them needs `recreate`.

## Things to know

- **Deleting a sandbox outside `sbxctl` loses unpushed work.** Only `sbxctl delete`
  and `sbxctl recreate` check for it. They don't look at files that Git ignores.
- **`recreate` starts from nothing.** It installs and configures everything the
  profile asks for, then clones again. Changes you made by hand are gone. A tool
  marked `"present"` may come back in a newer version if Docker's image changed.
- **Pull request permissions and branch protection are not tested.** They belong
  to your App and repository settings, so `validate` reports them as SKIPPED.
- **A push is not tested by `validate`,** because it never writes to a repository.
