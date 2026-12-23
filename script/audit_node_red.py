#!/usr/bin/env python3
"""Judge `npm audit --json` for Node-RED's packages (container/node-red-tm/data/package-lock.json).

The Dependency audit (.github/workflows/dependency-audit.yml) pipes npm's report in. Every high or critical advisory
fails the job, except one for a package in ACCEPTED, until that entry's date. A package flagged only because it
depends on a flagged one isn't judged: its own advisories are. A report without findings data (npm couldn't reach the
registry, say) fails too.

Standard library only. It reads stdin and makes no request of its own.
"""

import json
import sys
from datetime import date
from typing import NamedTuple

FAILING = ("high", "critical")


class Accepted(NamedTuple):
    reason: str
    until: date


# A package is accepted by name, not by advisory: a package with many advisories gets new ones often, and each would
# turn the job red with nothing to do about it. After its date the job fails until someone looks again.
ACCEPTED: dict[str, Accepted] = {
    "tar": Accepted("Only Node-RED's module installer uses it, for a module an admin installs. Node-RED 5.0.10 pins it; "
                    "look again at each Node-RED release.", date(2027, 3, 31)),
    "promzard": Accepted("Only `npm init` loads it, and Node-RED runs only npm install and npm remove. It is bundled in "
                         "the npm Node-RED pins, and no version has a fix; look again at each Node-RED release.",
                         date(2027, 3, 31)),
    "domutils": Accepted("Only Node-RED's html node uses it, and our flows have none. The fix is in 4.1.0, and the HTML "
                         "parser Node-RED pins asks for 2.x; look again at each Node-RED release.", date(2027, 3, 31)),
}


def advisories(report):
    """Each high or critical advisory in the report once, by its package and URL: one GitHub advisory can cover
    several packages, and npm gives each the same URL."""
    found = {}
    for entry in report["vulnerabilities"].values():
        for via in entry.get("via", []):
            if isinstance(via, dict) and via.get("severity") in FAILING:
                found.setdefault((via.get("name"), via.get("url") or repr(via)), via)
    return list(found.values())


def has_findings_data(report):
    return isinstance(report, dict) and isinstance(report.get("vulnerabilities"), dict)


def judge(report, today):
    """One line per problem; empty when there is none."""
    if not has_findings_data(report):
        error = report.get("error") if isinstance(report, dict) else None
        code = error.get("code") if isinstance(error, dict) else None
        return [f"npm audit gave no findings data ({code or 'no vulnerabilities in its answer'}), so nothing was judged"]
    problems = []
    for found in advisories(report):
        name = found.get("name", "?")
        line = f"{name} ({found.get('severity')}): {found.get('title', '')} {found.get('url', '')}".rstrip()
        accepted = ACCEPTED.get(name)
        if accepted is None:
            problems.append(line)
        elif today > accepted.until:
            problems.append(f"{line}; {name} was accepted until {accepted.until.isoformat()}, which has passed")
    return problems


def accepted_in(report, today):
    """The accepted packages, still in force, that the report has high or critical advisories for."""
    if not has_findings_data(report):
        return []
    names = {found.get("name") for found in advisories(report)}
    return sorted(name for name, accepted in ACCEPTED.items() if name in names and today <= accepted.until)


def main():
    today = date.today()
    try:
        report = json.load(sys.stdin)
    except json.JSONDecodeError:
        report = None
    problems = judge(report, today)
    for name in accepted_in(report, today):
        accepted = ACCEPTED[name]
        print(f"Accepted until {accepted.until.isoformat()}: {name}. {accepted.reason}")
    for problem in problems:
        print(f"Problem: {problem}")
    if not problems:
        print("No high or critical advisory outside the accepted packages.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
