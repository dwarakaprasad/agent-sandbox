# Security policy

## Supported versions

Fixes go into the latest release and the `main` branch. Older versions get none.

## Reporting a vulnerability

**Don't describe a vulnerability in a public issue or pull request.** Report it privately
instead:
[Report a vulnerability](https://github.com/dwarakaprasad/agent-sandbox/security/advisories/new).
You need a GitHub account. Only you and the maintainer can see the report.

Leave out real tokens, private keys and unredacted logs, even there.

Please say what an attacker could do, how to reproduce it, and which versions of
`sbxctl`, `sbx`, Claude Code and VS Code you used.

This is a small project without a guaranteed response time.

## What counts

Examples of problems we want to hear about:

- a real credential that reaches a sandbox, a log or a report
- a sandbox that gets GitHub access its profile doesn't give it
- `sbxctl` changing or deleting something it shouldn't

[Security](docs/security.md) explains what `sbxctl` protects, and what a sandbox can do
by design. Report problems in `sbx`, Claude Code, VS Code or GitHub to their makers.
