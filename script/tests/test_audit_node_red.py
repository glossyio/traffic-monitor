"""script/audit_node_red.py judges `npm audit --json` for Node-RED's packages in the Dependency audit
(.github/workflows/dependency-audit.yml): it fails on a high or critical advisory, except for a package it accepts by
name until a date."""

import importlib.util
from datetime import date

import yaml

from tmsetup_render import REPO

SCRIPT = REPO / "script/audit_node_red.py"
WORKFLOW = REPO / ".github/workflows/dependency-audit.yml"

_spec = importlib.util.spec_from_file_location("audit_node_red_under_test", SCRIPT)
audit = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(audit)

LAST_DAY = date(2027, 3, 31)


def advisory(name, severity="high", number=1):
    return {"name": name, "severity": severity, "title": f"A problem in {name}",
            "url": f"https://github.com/advisories/GHSA-{name}-{number}"}


def report(**vulnerabilities):
    """npm's shape: each flagged package with its severity and `via`, advisories (dicts) or the names of the packages
    it is flagged through."""
    return {"vulnerabilities": {
        name: {"name": name, "severity": max((v["severity"] for v in via if isinstance(v, dict)), default="high"),
               "via": via}
        for name, via in vulnerabilities.items()}}


def test_tar_is_accepted_until_its_date():
    assert audit.judge(report(tar=[advisory("tar")]), LAST_DAY) == []


def test_tar_fails_after_its_date():
    problems = audit.judge(report(tar=[advisory("tar")]), date(2027, 4, 1))
    assert len(problems) == 1
    assert "tar" in problems[0] and "2027-03-31" in problems[0]


def test_promzard_is_accepted_until_its_date():
    found = report(promzard=[advisory("promzard")], **{"init-package-json": ["promzard"], "npm": ["init-package-json"]})
    assert audit.judge(found, LAST_DAY) == []
    problems = audit.judge(found, date(2027, 4, 1))
    assert len(problems) == 1
    assert "promzard" in problems[0] and "2027-03-31" in problems[0]


def test_domutils_is_accepted_until_its_date():
    found = report(domutils=[advisory("domutils"), advisory("domutils", number=2)],
                   **{"htmlparser2": ["domutils"], "cheerio": ["htmlparser2"]})
    assert audit.judge(found, LAST_DAY) == []
    problems = audit.judge(found, date(2027, 4, 1))
    assert len(problems) == 2
    assert all("domutils" in problem and "2027-03-31" in problem for problem in problems)


def test_any_other_high_package_fails():
    found = advisory("mongodb", "critical")
    problems = audit.judge(report(mongodb=[found]), LAST_DAY)
    assert len(problems) == 1
    assert "mongodb" in problems[0] and found["url"] in problems[0]


def test_a_package_flagged_only_through_tar_isnt_its_own_problem():
    assert audit.judge(report(tar=[advisory("tar")], **{"node-red": ["tar"]}), LAST_DAY) == []


def test_a_new_cause_beside_tar_still_fails():
    problems = audit.judge(report(tar=[advisory("tar")], **{"node-red": ["tar", advisory("node-red")]}), LAST_DAY)
    assert len(problems) == 1
    assert "node-red" in problems[0]


def test_an_advisory_shared_with_tar_still_fails_for_the_other_package():
    """One GitHub advisory can cover several packages, and npm gives each the same URL."""
    shared = advisory("tar")
    other = dict(shared, name="zlib-thing", severity="critical")
    problems = audit.judge(report(tar=[shared], **{"zlib-thing": [other]}), LAST_DAY)
    assert len(problems) == 1
    assert "zlib-thing" in problems[0]


def test_moderate_findings_pass():
    assert audit.judge(report(cookie=[advisory("cookie", "moderate")]), LAST_DAY) == []


def test_a_report_without_findings_data_fails():
    """npm audit that couldn't reach the registry prints an error and no vulnerabilities: that isn't a pass."""
    assert len(audit.judge({"error": {"code": "ENOTFOUND"}}, LAST_DAY)) == 1
    assert len(audit.judge({}, LAST_DAY)) == 1


def test_the_node_red_job_runs_the_script():
    steps = yaml.safe_load(WORKFLOW.read_text())["jobs"]["node-red"]["steps"]
    runs = "\n".join(step.get("run", "") for step in steps)
    assert "script/audit_node_red.py" in runs
    assert "npm audit --omit=dev --json" in runs
    assert "--audit-level" not in runs
