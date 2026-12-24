"""Make the sandbox's own network rules match the profile.

Machine-wide rules and the kit's rules are never changed.
"""

from .. import lifecycle, sbx
from ..log import info


def apply(profile):
    name = lifecycle.name_of(profile)
    settings = profile.get("network", {})
    wanted = {(decision, host) for decision in ("deny", "allow") for host in settings.get(decision, [])}
    present = set()
    for rule in sbx.network_rules(name):
        rules = {(rule["decision"], host) for host in rule["resources"]}
        if rules <= wanted:
            present |= rules
        else:
            sbx.remove_network_rule(name, rule["id"])
            info(f"{name}: removed network rule: {rule['decision']} {', '.join(rule['resources'])}")
    for decision, host in sorted(wanted - present, reverse=True):  # deny first
        sbx.add_network_rule(name, decision, host)
        info(f"{name}: added network rule: {decision} {host}")
