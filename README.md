# sbxctl

Create ready-to-use [Docker Sandboxes](https://docs.docker.com/ai/sandboxes/) for
Claude Code from a reusable profile, without putting real credentials in them.

```bash
sbxctl up my-project        # create, set up and check a sandbox
sbxctl connect my-project   # open a shell in it
```

- **One profile, one command.** A short file lists the repositories, tool versions,
  shell, network rules, extensions and skills. The same file gives an equivalent
  sandbox again.
- **No real tokens inside.** GitHub access goes through your own GitHub App. The
  sandbox sees placeholders; `sbx` adds the real credentials on your machine.
- **No shared folders.** Repositories are cloned inside the sandbox. Nothing from
  your projects on this machine is mounted.
- **Installs only what is missing.** It never replaces a conflicting tool without
  your approval.
- **Work from anywhere.** Use the terminal, VS Code, or Claude Code Remote Control in
  a browser or on your phone.
- **Checks that really ran.** `sbxctl validate` tests access, isolation and tools in
  the running sandbox.

## Get started

You need Ubuntu 24.04, Python 3.12, a signed-in `sbx`, a paid Claude plan and a GitHub
App. Follow [Setup](docs/setup.md).

> **Warning:** open sandboxes in VS Code only with `sbxctl code`. A normal VS Code that
> is signed in to GitHub
> [leaks your personal token](docs/security.md#vs-code-and-your-github-login) into the
> sandbox.

## Documentation

- [Setup](docs/setup.md): prepare your machine and create the first sandbox
- [Usage](docs/usage.md): commands, profiles, Remote Control and skills
- [Security](docs/security.md): where credentials live and what a sandbox can do
- [Limitations](docs/limitations.md): what doesn't work, and why
- [Troubleshooting](docs/troubleshooting.md): messages and what to do about them

## Contributing

Bug reports and pull requests are welcome; start with [Contributing](CONTRIBUTING.md).
Report vulnerabilities as the [security policy](SECURITY.md) describes, not in a public
issue. The [changelog](CHANGELOG.md) lists what changed in each release.

## License

[Apache License 2.0](LICENSE)
