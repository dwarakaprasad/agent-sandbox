# Security policy

## Supported versions

Fixes go into the latest release and the `main` branch. Older versions get none.

## Reporting a vulnerability

**Don't describe a vulnerability in a public issue, discussion or pull request.**

If this repository's **Security** tab shows **Report a vulnerability**, use it. It
reaches only the maintainer. If it doesn't, open an issue that says only that you want
to report a security problem, with no details, and the maintainer will arrange a
private way to talk.

Never include real tokens, private keys or unredacted logs, in private reports either.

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
