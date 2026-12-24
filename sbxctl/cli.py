"""Command line entry point."""

import argparse
import json
import shlex
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path

from . import capabilities, claude, config, editor, github_app, identities, kits, lifecycle, remote, sbx, steps, validate
from .log import error, info, redact


def _table(rows):
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]
    for row in rows:
        print("  ".join(cell.ljust(width) for cell, width in zip(row, widths)).rstrip())


def _cell(result):
    if result.status == capabilities.MISSING:
        return "missing"
    if result.status == capabilities.MISMATCH:
        return f"{result.version} (conflict)"
    return result.version


def kits_list(_args):
    print("\n".join(sbx.builtin_kits()))
    return 0


def kits_evaluate(args):
    profile = config.load(args.profile)
    required = profile.get("tools", {})
    if not required:
        raise config.ConfigError(f"profile {args.profile} lists no [tools]")
    sandbox = profile.get("sandbox", {})
    templates = args.template or []
    if not args.kit and not templates and sandbox.get("template"):
        templates = [sandbox["template"]]
    names = args.kit or ([] if args.template else kits.DEFAULT_CANDIDATES)
    candidates = list(dict.fromkeys([
        *(kits.Candidate(kit) for kit in names),
        *(kits.Candidate(sandbox.get("kit", "claude"), template) for template in templates),
    ]))

    measured, failed = {}, {}
    with ThreadPoolExecutor(max_workers=kits.PARALLEL) as pool:
        jobs = {item.label: pool.submit(kits.measure, item, required) for item in candidates}
    for kit, job in jobs.items():
        try:
            measured[kit] = job.result()
        except (sbx.SbxError, ValueError) as exc:
            failed[kit] = str(exc)
            error(f"{kit}: could not be measured: {exc}")

    ranked = kits.rank(measured)
    recommended = ranked[0][0] if ranked else None
    if args.json:
        print(json.dumps({
            "recommended": recommended,
            "kits": {kit: [asdict(result) for result in results] for kit, results in ranked},
            "failed": failed,
        }, indent=2))
    elif ranked:
        rows = [["TOOL", "REQUIRED", *(kit for kit, _ in ranked)]]
        for index, (tool, wanted) in enumerate(required.items()):
            rows.append([tool, wanted, *(_cell(results[index]) for _, results in ranked)])
        rows.append(["satisfied", "", *(
            f"{sum(r.status == capabilities.OK for r in results)}/{len(results)}" for _, results in ranked
        )])
        _table(rows)
        print(f"\nBest match among the measured kits: {recommended}")
    return 1 if failed else 0


def _on_sandbox(action):
    """Turn a function of a sandbox name into a command that takes a profile."""

    def run(args):
        action(lifecycle.name_of(config.load(args.profile)))
        return 0

    return run


def _load_checked(name):
    """A profile whose identities exist, checked before anything is changed."""
    profile = config.load(name)
    identities.check_profile(profile)
    return profile


def create(args):
    lifecycle.create(_load_checked(args.profile))
    return 0


def provision(args):
    profile = _load_checked(args.profile)
    lifecycle.require(lifecycle.name_of(profile))
    steps.run(profile, args.only, args.approve_replace)
    return 0


def up(args):
    profile = _load_checked(args.profile)
    name = lifecycle.name_of(profile)
    if name in sbx.names():
        lifecycle.start(name)
    else:
        lifecycle.create(profile)
    steps.run(profile, approved=args.approve_replace)
    directory = lifecycle.existing_workdir(profile, args.workdir)
    code = validate_sandbox(args)
    if code == 0:
        option = f" --workdir {shlex.quote(args.workdir)}" if args.workdir else ""
        info(f"{name}: ready in {directory}; connect with: sbxctl connect {args.profile}{option}")
    return code


def plan(args):
    profile = _load_checked(args.profile)
    name = lifecycle.name_of(profile)
    details = sbx.inspect(name)
    if details is None:
        print(f"{name} does not exist. sbxctl up {args.profile} would create and provision it.")
        return 0
    if details.get("state") != "running":
        raise lifecycle.LifecycleError(f"{name} is not running, so it cannot be examined; start it first")
    for gap in steps.gaps(profile):
        print(gap)
    results = steps.tools.find(name, profile.get("tools", {}))
    rows = [[steps.tools.action(r), r.tool, r.version or "-", r.required] for r in results]
    changes = [row for row in rows if row[0] != steps.tools.KEEP]
    if changes:
        _table([["ACTION", "TOOL", "HAS", "NEEDS"], *changes])
    print(f"{len(rows) - len(changes)} of {len(rows)} tools already match")
    return 0


def delete(args):
    lifecycle.delete(lifecycle.name_of(config.load(args.profile)), args.discard_work)
    return 0


def recreate(args):
    profile = _load_checked(args.profile)
    lifecycle.recreate(profile, args.discard_work)
    steps.run(profile, approved=args.approve_replace)
    return 0


def connect(args):
    return lifecycle.connect(config.load(args.profile), args.workdir)


def code(args):
    editor.open_sandbox(config.load(args.profile), args.workdir)
    return 0


def login(args):
    claude.login(config.load(args.profile))
    return 0


def remote_start(args):
    server = remote.start(config.load(args.profile), args.workdir, args.spawn, args.capacity)
    _table(remote.describe(server))
    return 0


def remote_stop(args):
    profile = config.load(args.profile)
    stopped = remote.stop(profile)
    print(f"{lifecycle.name_of(profile)}: Remote Control " + ("stopped" if stopped else "was not running"))
    return 0


def remote_status(args):
    name = lifecycle.name_of(config.load(args.profile))
    if lifecycle.require(name).get("state") != "running":
        print(f"{name} is not running, so neither is Remote Control")
        return 1
    server = remote.read(name)
    _table(remote.describe(server))
    return 0 if server.state == "connected" else 1


def status(args):
    name = lifecycle.name_of(config.load(args.profile))
    details = sbx.inspect(name)
    if details is None:
        print(f"{name}: does not exist")
        return 1
    rows = [["sandbox", name]]
    for key in ("state", "uptime", "agent", "cpus", "memory", "sessions"):
        if details.get(key) not in (None, ""):
            rows.append([key, str(details[key])])
    _table(rows)
    return 0


def validate_sandbox(args):
    profile = config.load(args.profile)
    checks = validate.run(profile)
    _table([["STATUS", "AREA", "CHECK", "DETAIL"],
            *([c.status, c.area, c.name, redact(c.detail)] for c in checks)])
    info(f"report: {validate.write_report(lifecycle.name_of(profile), checks)}")
    return 1 if any(check.status == validate.FAIL for check in checks) else 0


def _ask(question):
    try:
        answer = input(question).strip()
    except EOFError:
        answer = ""
    if not answer:
        raise config.ConfigError("nothing entered; nothing was saved")
    return answer


def _choose_installation(found):
    if not found:
        raise config.ConfigError("this App is not installed on any account; install it on GitHub first")
    if len(found) == 1:
        return found[0]
    for number, item in enumerate(found, 1):
        print(f"{number}. {item['account']['login']}")
    answer = _ask("Installation number: ")
    if not answer.isdecimal() or not 1 <= int(answer) <= len(found):
        raise config.ConfigError("not one of the listed numbers; nothing was saved")
    return found[int(answer) - 1]


def identity_add(args):
    if args.name in identities.load().get(args.service, {}):
        raise config.ConfigError(f"{args.service} identity {args.name} already exists")
    if args.service != "github":
        key = Path(_ask("Path of the file holding the key: ")).expanduser().absolute()
        identities.read_key(key)
        identities.add(args.service, args.name, {"key_file": str(key)})
        print(f"Saved {args.service} identity {args.name}. The key itself was not tested.")
        return 0
    app = _ask("Client ID (or App ID): ")
    key = Path(_ask("Path of the private key file: ")).expanduser().absolute()
    identities.check_private(key)
    entry = {"app_id" if app.isdecimal() else "client_id": app, "private_key": str(key)}
    jwt = github_app.app_jwt(entry)
    entry["bot"] = github_app.bot_name(jwt)
    chosen = _choose_installation(github_app.installations(jwt))
    entry["installation_id"] = str(chosen["id"])
    github_app.installation_token(entry)  # proves the identity works; the token is dropped
    identities.add(args.service, args.name, entry)
    print(f"Saved {args.service} identity {args.name}: {entry['bot']} on {chosen['account']['login']}")
    return 0


def identity_list(_args):
    rows = [[service, name, entry.get("bot", ""), entry.get("private_key") or entry["key_file"]]
            for service, entries in identities.load().items() for name, entry in entries.items()]
    if rows:
        _table([["SERVICE", "NAME", "BOT", "KEY FILE"], *rows])
    else:
        print("No identities. Add one with: sbxctl identity add github NAME")
    return 0


def identity_remove(args):
    identities.get(args.service, args.name)
    users = [name for name in config.user_profiles()
             if config.load(name).get("identities", {}).get(args.service) == args.name]
    if users:
        raise config.ConfigError(f"{args.name} is used by: {', '.join(users)}")
    identities.remove(args.service, args.name)
    print(f"Removed {args.service} identity {args.name}. Its key file was not touched.")
    return 0


def skills_list(_args):
    print("\n".join(sbx.skills()))
    return 0


def skills_add(args):
    present = sorted(set(args.names) & set(sbx.skills()))
    if present:
        raise config.ConfigError(f"already in the store, so nothing was added: {', '.join(present)}")
    steps.skills.add(args.repository, args.names)
    return 0


def _require_skills(names):
    absent = sorted(set(names) - set(sbx.skills()))
    if absent:
        raise config.ConfigError(f"not in the store: {', '.join(absent)}")


def _confirm_skills(action, names):
    print(f"This will {action} for every sandbox on this machine: {', '.join(names)}")
    try:
        answer = input("Type yes to confirm: ")
    except EOFError:
        answer = ""
    if answer.strip() != "yes":
        raise config.ConfigError("not confirmed; nothing was changed")


def skills_update(args):
    _require_skills(args.names)
    _confirm_skills("replace with the latest version, losing local changes,", args.names)
    sbx.update_skills(args.names)
    print(f"Up to date: {', '.join(args.names)}")
    return 0


def skills_remove(args):
    _require_skills(args.names)
    _confirm_skills("remove", args.names)
    sbx.remove_skills(args.names)
    print(f"Removed: {', '.join(args.names)}. A profile that lists a skill adds it again.")
    return 0


def _skill_name(value):
    if not config.SKILL.fullmatch(value):
        raise argparse.ArgumentTypeError("not a skill name")
    return value


def _capacity(value):
    if not value.isdecimal() or int(value) < 1:
        raise argparse.ArgumentTypeError("must be a whole number of 1 or more")
    return int(value)


def _reference(value):
    if not value or value.startswith("-"):
        raise argparse.ArgumentTypeError("must be a name or reference")
    return value


def _identity_name(value):
    if not identities.NAME.fullmatch(value):
        raise argparse.ArgumentTypeError("use letters, numbers, hyphens and underscores")
    return value


def build_parser():
    parser = argparse.ArgumentParser(prog="sbxctl", description="Provision Docker Sandboxes for Claude Code.")
    commands = parser.add_subparsers(required=True, metavar="COMMAND")

    kits_parser = commands.add_parser("kits", help="find and compare Docker Sandbox kits")
    kits_commands = kits_parser.add_subparsers(required=True, metavar="COMMAND")

    listing = kits_commands.add_parser("list", help="list the kits built into sbx")
    listing.set_defaults(run=kits_list)

    evaluate = kits_commands.add_parser(
        "evaluate", help="measure kits in temporary sandboxes and recommend one"
    )
    evaluate.add_argument("--profile", default="base", help="profile whose [tools] are required (default: base)")
    evaluate.add_argument(
        "--kit", action="append", type=_reference,
        help=f"kit to measure; repeatable (default: {', '.join(kits.DEFAULT_CANDIDATES)})",
    )
    evaluate.add_argument(
        "--template", action="append", type=_reference,
        help="image to measure with the profile's kit; repeatable (default: the profile's template)",
    )
    evaluate.add_argument("--json", action="store_true", help="print JSON")
    evaluate.set_defaults(run=kits_evaluate)

    identity = commands.add_parser("identity", help="manage the GitHub Apps and service keys sandboxes can use")
    identity_commands = identity.add_subparsers(required=True, metavar="COMMAND")
    listing = identity_commands.add_parser("list", help="list identities; never shows keys")
    listing.set_defaults(run=identity_list)
    for name, run, text in [
        ("add", identity_add, "save a GitHub App or the location of a service key"),
        ("remove", identity_remove, "forget an identity; its key file is kept"),
    ]:
        command = identity_commands.add_parser(name, help=text)
        command.add_argument("service", choices=sorted(config.SERVICES))
        command.add_argument("name", metavar="NAME", type=_identity_name)
        command.set_defaults(run=run)

    skills = commands.add_parser("skills", help="manage the skills that all sandboxes share")
    skills_commands = skills.add_subparsers(required=True, metavar="COMMAND")
    listing = skills_commands.add_parser("list", help="list the shared skills")
    listing.set_defaults(run=skills_list)
    for name, run, text in [
        ("add", skills_add, "add skills from a Git repository; never replaces one"),
        ("update", skills_update, "replace skills with their latest version"),
        ("remove", skills_remove, "remove skills"),
    ]:
        command = skills_commands.add_parser(name, help=text)
        if name == "add":
            command.add_argument("repository", metavar="OWNER/REPOSITORY", type=_reference)
        command.add_argument("names", metavar="SKILL", nargs="+", type=_skill_name)
        command.set_defaults(run=run)

    control = commands.add_parser("remote", help="run Claude Code's Remote Control server")
    control_commands = control.add_subparsers(required=True, metavar="COMMAND")
    for name, run, text in [
        ("start", remote_start, "start the server and keep it running"),
        ("stop", remote_stop, "stop the server"),
        ("status", remote_status, "show whether the server is connected"),
    ]:
        command = control_commands.add_parser(name, help=text)
        command.add_argument("profile", metavar="PROFILE")
        if name == "start":
            command.add_argument("--workdir", metavar="DIR", help="directory inside the workspace to serve")
            command.add_argument("--spawn", choices=remote.MODES,
                                 help="where new sessions work: the same directory, a Git worktree each, "
                                      "or only one session (default: the profile's)")
            command.add_argument("--capacity", type=_capacity, metavar="N",
                                 help="most sessions at a time (default: the profile's)")
        command.set_defaults(run=run)

    for name, run, text in [
        ("up", up, "create or start a sandbox, provision it and validate it"),
        ("plan", plan, "show what provision would change, and change nothing"),
        ("create", create, "create a sandbox and start it"),
        ("provision", provision, "bring a sandbox in line with its profile"),
        ("start", _on_sandbox(lifecycle.start), "start a sandbox and keep it running"),
        ("stop", _on_sandbox(lifecycle.stop), "stop a sandbox; its files are kept"),
        ("restart", _on_sandbox(lifecycle.restart), "stop and start a sandbox"),
        ("status", status, "show the state of a sandbox"),
        ("validate", validate_sandbox, "check a sandbox and write a report"),
        ("connect", connect, "open a shell in a sandbox"),
        ("code", code, "open a sandbox in a separate VS Code without your GitHub login"),
        ("login", login, "sign in to Claude Code with claude.ai, if needed"),
        ("delete", delete, "delete a sandbox, unless it holds unpushed work"),
        ("recreate", recreate, "delete a sandbox, create it again and provision it"),
    ]:
        command = commands.add_parser(name, help=text)
        command.add_argument("profile", metavar="PROFILE")
        command.set_defaults(run=run)
        if name in ("up", "connect", "code"):
            command.add_argument("--workdir", metavar="DIR", help="directory inside the workspace to start in")
        if name in ("up", "provision", "recreate"):
            command.add_argument("--approve-replace", action="append", default=[], metavar="TOOL",
                                 choices=list(capabilities.PROBES),
                                 help="allow replacing a tool whose version conflicts; repeatable")
        if name == "provision":
            command.add_argument("--only", choices=list(steps.STEPS), help="run a single step")
        if name in ("delete", "recreate"):
            command.add_argument("--discard-work", action="store_true", help="delete even if work would be lost")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return args.run(args)
    except (config.ConfigError, github_app.GitHubError, lifecycle.LifecycleError, sbx.SbxError) as exc:
        error(str(exc))
        return 1
    except KeyboardInterrupt:
        info("interrupted")
        return 130
