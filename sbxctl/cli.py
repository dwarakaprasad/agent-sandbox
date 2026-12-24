"""Command line entry point."""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict

from . import capabilities, config, kits, lifecycle, sbx, validate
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


def create(args):
    lifecycle.create(config.load(args.profile))
    return 0


def delete(args):
    lifecycle.delete(lifecycle.name_of(config.load(args.profile)), args.discard_work)
    return 0


def recreate(args):
    lifecycle.recreate(config.load(args.profile), args.discard_work)
    return 0


def connect(args):
    return lifecycle.connect(config.load(args.profile), args.workdir)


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


def _reference(value):
    if not value or value.startswith("-"):
        raise argparse.ArgumentTypeError("must be a name or reference")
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

    for name, run, text in [
        ("create", create, "create a sandbox and start it"),
        ("start", _on_sandbox(lifecycle.start), "start a sandbox and keep it running"),
        ("stop", _on_sandbox(lifecycle.stop), "stop a sandbox; its files are kept"),
        ("restart", _on_sandbox(lifecycle.restart), "stop and start a sandbox"),
        ("status", status, "show the state of a sandbox"),
        ("validate", validate_sandbox, "check a sandbox and write a report"),
        ("connect", connect, "open a shell in a sandbox"),
        ("delete", delete, "delete a sandbox, unless it holds unpushed work"),
        ("recreate", recreate, "delete a sandbox and create it again"),
    ]:
        command = commands.add_parser(name, help=text)
        command.add_argument("profile", metavar="PROFILE")
        command.set_defaults(run=run)
        if name == "connect":
            command.add_argument("--workdir", metavar="DIR", help="directory inside the workspace to start in")
        if name in ("delete", "recreate"):
            command.add_argument("--discard-work", action="store_true", help="delete even if work would be lost")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return args.run(args)
    except (config.ConfigError, lifecycle.LifecycleError, sbx.SbxError) as exc:
        error(str(exc))
        return 1
    except KeyboardInterrupt:
        info("interrupted")
        return 130
