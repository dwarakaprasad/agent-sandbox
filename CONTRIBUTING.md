# Contributing

Bug reports, documentation fixes and code are welcome. For anything larger than a small
fix, open an issue first so we can agree on the approach.

Found a security problem? Follow the [security policy](SECURITY.md) instead of opening
a public issue about it.

## Set up

You need Python 3.12 and Git. There is nothing to install: `sbxctl` uses only the
standard library.

```bash
git clone https://github.com/dwarakaprasad/agent-sandbox.git
cd agent-sandbox
python3 -m unittest
```

The unit tests need no `sbx`, GitHub App or Claude account.

## Make a change

1. Create a branch. `main` accepts changes only through pull requests.
2. Add or update tests for the behavior you change.
3. Run `python3 -m unittest`.
4. If the change affects a real sandbox, try it in a throwaway one and say in the pull
   request what you ran.
5. Update the guides in `docs/` if commands, settings or messages change.
6. Open a pull request. GitHub runs the unit tests, and ShellCheck on `installers/`.
   Both must pass before it can be merged.

## Ground rules

- **No real credential may enter a sandbox,** a log or a report.
- **Look before changing.** A provisioning step reads the current state, changes only
  what differs, and can be repeated safely.
- **Never report PASS for a check that didn't run.**
- **Ask before replacing or deleting** something the user may want to keep.
- Use only Python's standard library, and documented features of `sbx` where they exist.
- Never commit personal data: no tokens, keys, email addresses or real profiles. Use
  made-up names in tests and examples.

## Where things are

| Folder | Holds |
|---|---|
| `sbxctl/` | the program; `sbx.py` makes nearly all calls to `sbx` |
| `sbxctl/steps/` | provisioning steps |
| `sbxctl/validate/` | checks |
| `installers/` | one Bash script per tool |
| `profiles/` | the default profile and an example |
| `tests/` | unit tests |

Contributions are licensed under the [Apache License 2.0](LICENSE).
