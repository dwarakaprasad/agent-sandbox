# Changelog

Changes that users will notice, newest first. Versions follow
[Semantic Versioning](https://semver.org/). Before 1.0, a minor version may change
commands or profile settings.

## 0.1.0 (2026-12-24)

First release. Tested on Ubuntu 24.04 with `sbx` 0.57.0, Claude Code 2.1.358 and
VS Code 1.151.1.

- Create, provision and validate a sandbox for Claude Code from a profile, with
  `sbxctl up`.
- Start, stop, restart, delete and recreate sandboxes. Deleting asks for the name and
  refuses to lose unpushed work.
- GitHub access through your own GitHub App, and keys for OpenAI, Google and
  OpenRouter. Real credentials stay outside the sandbox.
- Install only the tools a profile needs and the image lacks. Conflicting versions are
  replaced only with approval.
- Zsh with Oh My Zsh, network rules, and shared skills.
- A separate VS Code without your GitHub login, with `sbxctl code`.
- Claude Code Remote Control, with `sbxctl remote`.

See [Limitations](docs/limitations.md) for what doesn't work yet.
