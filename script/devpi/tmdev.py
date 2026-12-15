#!/usr/bin/env python3
"""Deploy to dev Pis, run commands on them, and record PR checks in the local run log.

Hosts and their connection details come from the dev-Pi inventory, and every deploy,
command, and check lands in the run log (see devlog.py and README.md). Run it with the
repo's dev venv, from any directory:

    .venv/bin/python script/devpi/tmdev.py pi-login
    .venv/bin/python script/devpi/tmdev.py hosts
    .venv/bin/python script/devpi/tmdev.py deploy tm-dev-01 -- -t revproxy
    .venv/bin/python script/devpi/tmdev.py run tm-dev-01 -- systemctl is-active frigate.service
    .venv/bin/python script/devpi/tmdev.py test tm-dev-01
"""

import argparse
import collections
import getpass
import json
import os
import re
import secrets
import shlex
import signal
import subprocess
import sys
import threading
import time
from contextlib import contextmanager, nullcontext
from pathlib import Path

import devlog
import factory
import factory_insert
import factory_unit
from devlog import DevPiError

SSH_OPTIONS = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=10"]
# On-Pi deploys copy the working tree here (relative to the login's home), minus git-ignored
# files and what tmsetup.sh doesn't use; docs/ alone is about 34 MB.
ON_PI_DIR = "tm-src"
ON_PI_EXCLUDES = ["/.git", "/.venv", "/docs", "/static"]
# A deploy installs any commit or branch, so it tells the installer's folder-version check to let it through. This is
# a variable and not `-x` because a checkout older than the flag rejects `-x` as an invalid option, while an older role
# ignores the variable.
ALLOW_OTHER_VERSION = ["-a", "e tmsetup_allow_other_version=true"]
STATUSES = ("pass", "fail", "manual", "skip")
# The Pi login tmdev uses: key-only, with passwordless sudo, separate from the owner's account.
DEFAULT_LOGIN = "tmdev"
DEFAULT_KEY = "tm_dev"
LOGIN_NAME = re.compile(r"^[a-z_][a-z0-9_-]{0,31}$")
PUBLIC_KEY = re.compile(r"^(ssh-|ecdsa-|sk-)\S+ \S+")


def log(message):
    print(f"tmdev: {message}", file=sys.stderr, flush=True)


def get_host(name):
    hosts = devlog.load_hosts()
    if name not in hosts:
        raise DevPiError(f"unknown host {name!r}; the inventory has: {', '.join(hosts)}")
    return hosts[name]


def ssh_command(name, hostvars):
    """Return the ssh argv (without a remote command) and the user@host destination for an inventory host."""
    options = list(SSH_OPTIONS)
    if key := hostvars.get("ansible_ssh_private_key_file"):
        options += ["-i", str(Path(key).expanduser())]
    if port := hostvars.get("ansible_port"):
        options += ["-p", str(port)]
    host = hostvars.get("ansible_host", name)
    user = hostvars.get("ansible_user")
    return ["ssh", *options], f"{user}@{host}" if user else host


def stream(argv, save_to=None, shell=False, cwd=None, env=None):
    """Run argv, echo its redacted output, optionally save that output too, and return the exit code."""
    with (subprocess.Popen(argv, shell=shell, executable="/bin/bash" if shell else None, cwd=cwd, env=env,
                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           text=True, errors="replace") as proc,
          open(save_to, "w") if save_to else nullcontext() as saved):
        for line in proc.stdout:
            line = devlog.redact(line)
            sys.stdout.write(line)
            sys.stdout.flush()
            if saved:
                saved.write(line)
    return proc.returncode


def source_tree(path):
    """A checkout to deploy or check instead of this one: the top of a git work tree with script/tmsetup.sh."""
    path = Path(path).expanduser().resolve()
    top = subprocess.run(["git", "-C", str(path), "rev-parse", "--show-toplevel"],
                         capture_output=True, text=True).stdout.strip()
    if not top or Path(top) != path or not (path / "script" / "tmsetup.sh").is_file():
        raise DevPiError(f"{path} isn't the top of a traffic-monitor checkout (a git work tree with script/tmsetup.sh)")
    return path


# --- PR checks -------------------------------------------------------------------------------

LEGACY_MARKER = "active-check"  # the one global marker older tmdev versions wrote


def marker_path(host):
    """The open check's marker for host: a file in the log folder holding its run directory."""
    return devlog.log_dir() / f"{LEGACY_MARKER}-{host}"


def write_marker(path, run):
    staged = path.with_name(f".{path.name}.{os.getpid()}.new")
    staged.write_text(str(run.dir.relative_to(devlog.log_dir())))
    os.replace(staged, path)


def read_marker(path):
    """The check a marker points at, or None; a marker whose run directory has no meta.json is removed. An empty one
    is left alone: an old tmdev writes the global marker in place, so another session can catch it mid-write."""
    try:
        name = path.read_text().strip()
    except FileNotFoundError:
        return None
    if not name:
        return None
    directory = devlog.log_dir() / name
    if not (directory / "meta.json").exists():
        path.unlink(missing_ok=True)
        return None
    try:
        return devlog.Run.load(directory)
    except (OSError, ValueError) as exc:
        raise DevPiError(f"can't read the open check in {directory} ({exc}); try again; if it stays, repair its meta.json") from exc


def open_checks():
    """{host: open check}, one per host. An old global marker counts as the open check of the host its meta.json
    names, unless that host has a marker of its own."""
    checks = {}
    for path in sorted(devlog.log_dir().glob(f"{LEGACY_MARKER}-*")):
        if (run := read_marker(path)) is not None:
            checks[path.name.removeprefix(f"{LEGACY_MARKER}-")] = run
    if (run := read_marker(devlog.log_dir() / LEGACY_MARKER)) is not None:
        checks.setdefault(run.meta["host"], run)
    return checks


def host_check(host):
    """host's open check, or None; never another host's."""
    return open_checks().get(host)


def describe(checks):
    return ", ".join(f"{host} ({run.dir})" for host, run in checks.items())


def check_source(run):
    """The check's --src checkout, or None; fails if that checkout has since been removed."""
    return source_tree(run.meta["src"]) if run and run.meta.get("src") else None


def pick_check(host=None, required=True):
    """The open check to act on: host's with --host, else the only one open. With two or more open, --host is needed.
    With none open, an error, or None when required is false."""
    checks = open_checks()
    if host is not None:
        if host not in checks:
            raise DevPiError(f"no check is open on {host}; open checks: {describe(checks) or 'none'}")
        return checks[host]
    if len(checks) > 1:
        raise DevPiError(f"{len(checks)} checks are open; name one with --host: {describe(checks)}")
    if checks:
        return next(iter(checks.values()))
    if required:
        raise DevPiError("no check is open; start one with: tmdev.py check start --host HOST --title TEXT")
    return None


def latest_items(run):
    """Checklist items in first-recorded order; recording an item again replaces its status."""
    path = run.dir / "items.jsonl"
    items = {}
    if path.exists():
        for line in path.read_text().splitlines():
            item = json.loads(line)
            items[item["item"]] = item
    return list(items.values())


def write_checklist(run):
    meta = run.meta
    if meta["kind"] == UNIT_KIND:
        title = meta["title"]
    else:
        title = (f"PR {meta['pr']} check" if meta["pr"] else "Check") + f": {meta['title']}"
    lines = [
        f"# {title}",
        "",
        f"- Host: {meta['host']}",
        f"- Run directory: {run.dir}",
        f"- Code: {devlog.code_label(meta['code'])} ({meta['code']['worktree']})",
        *([f"- Tools: {devlog.code_label(meta['tool'])} ({meta['tool']['worktree']})"] if meta.get("tool") else []),
        f"- Opened: {meta['started']}" + (f", closed: {meta['finished']}" if meta.get("finished") else ""),
        f"- Last deploy to this host when the check opened: {devlog.deploy_label(meta.get('deploy'))}",
    ]
    if meta.get("deploy_at_close") not in (None, meta.get("deploy")):
        lines.append(f"- Last deploy when it closed: {devlog.deploy_label(meta['deploy_at_close'])}")
    if meta.get("result"):
        lines.append(f"- Result: **{meta['result']}**")
    lines += ["", "| # | Item | Status | Evidence | Note |", "|---|---|---|---|---|"]
    for number, item in enumerate(latest_items(run), 1):
        cells = [str(number), item["item"], item["status"].upper(), ", ".join(item["evidence"]), item["note"]]
        lines.append("| " + " | ".join(cell.replace("|", "\\|") for cell in cells) + " |")
    lines += ["", "In the run directory, commands.log lists each command with its exit code, "
                  "and cmd-NNN.out holds its output."]
    (run.dir / "checklist.md").write_text("\n".join(lines) + "\n")


def check_start(args):
    if args.host != "local":
        get_host(args.host)
    src = source_tree(args.src) if args.src else None
    # log.lock from the host's check to its marker, so two sessions can't both find the host free. Nothing in here
    # may take log.lock again (Run.finish does): a second open of it in this process would wait forever.
    with devlog.index_lock():
        if (run := host_check(args.host)) is not None:
            raise DevPiError(f"a check is already open on {args.host} ({run.dir}); end it first")
        run = devlog.Run.start("check", args.host, pr=args.pr, code=devlog.code_state(src) if src else None,
                               src=str(src) if src else None, title=args.title, deploy=devlog.last_deploy(args.host))
        write_marker(marker_path(args.host), run)
    write_checklist(run)
    log(f"check open on {args.host}: {run.dir}")
    return 0


def check_item(args):
    run = pick_check(args.host)
    missing = [name for name in args.evidence if not (run.dir / f"{name}.out").exists()]
    if missing:
        raise DevPiError(f"no such command output in this check: {', '.join(missing)}")
    record = {"time": devlog.stamp(devlog.utc_now()), "item": args.text, "status": args.status,
              "evidence": args.evidence, "note": args.note}
    with open(run.dir / "items.jsonl", "a") as items:
        items.write(json.dumps(record) + "\n")
    write_checklist(run)
    return 0


def check_status(args):
    run = pick_check(args.host)
    write_checklist(run)
    print((run.dir / "checklist.md").read_text(), end="")
    return 0


def check_end(args):
    run = pick_check(args.host)
    host = run.meta["host"]
    items = latest_items(run)
    counts = collections.Counter(item["status"] for item in items)
    if counts["fail"]:
        result, ok = f"fail ({counts['fail']} of {len(items)})", False
    elif counts["manual"]:
        result, ok = f"pending ({counts['manual']} manual)", False
    elif not items:
        result, ok = "no items", False
    elif not counts["pass"]:
        result, ok = f"nothing passed ({counts['skip']} skipped)", False
    else:
        result, ok = f"pass ({counts['pass']} passed, {counts['skip']} skipped)", True
    run.meta["deploy_at_close"] = devlog.last_deploy(run.meta["host"])
    run.finish(result, ok)
    write_checklist(run)
    # Remove whichever marker points at this run: the host's own, or the old global one. Never one naming another run.
    for path in (marker_path(host), devlog.log_dir() / LEGACY_MARKER):
        if (named := read_marker(path)) is not None and named.dir == run.dir:
            path.unlink(missing_ok=True)
    print((run.dir / "checklist.md").read_text(), end="")
    return 0 if ok else 1


def check_reopen(args):
    directory = devlog.log_dir() / "runs" / Path(args.run_dir).name
    if not (directory / "meta.json").is_file():
        raise DevPiError(f"no run named {directory.name} in {directory.parent}; see tmdev.py log")
    run = devlog.Run.load(directory)
    if run.meta["kind"] != "check":
        raise DevPiError(f"{directory} is a {run.meta['kind']} run, not a check")
    host = run.meta["host"]
    with devlog.index_lock():  # as in check_start: from the host's check to its marker, and no Run.finish inside
        if (other := host_check(host)) is not None:
            raise DevPiError(f"a check is already open on {host} ({other.dir}); end it first")
        # Ending it again records a new result; until then the checklist shows it as open.
        for key in ("finished", "result", "ok", "deploy_at_close", "code_at_finish"):
            run.meta.pop(key, None)
        run.save()
        write_checklist(run)
        write_marker(marker_path(host), run)
    log(f"check reopened: {directory}; ending it again adds a new row to the log")
    return 0


# --- A unit's record ------------------------------------------------------------------------
# Each unit prepared for someone else has one open record at a time: a run of kind "unit" whose checklist holds the
# fixed items below, so a later command reads what an earlier one recorded. It isn't a check, so the check commands
# never see it. A note is redacted, and no command records a setup code, a password, or a token.

UNIT_KIND = "unit"
UNIT_MARKER = "factory-unit"  # the marker file is "<UNIT_MARKER>-<name>" in the log folder
CARD, INSTALLED, CLAIMED, TOKEN_SET, TESTS, LIVE_PASS, AIR_QUALITY, SEALED = (
    "Card made", "Installed", "Claimed", "Access token set", "Device tests", "Live pass", "Air quality reading",
    "Sealed")


def unit_marker(name):
    return devlog.log_dir() / f"{UNIT_MARKER}-{name}"


def unit_record(name, create=True, src=None):
    """The unit's open record; a new one when it has none and create is true, else None."""
    path = unit_marker(name)
    with devlog.index_lock():  # as in check_start: from the unit's record to its marker, and no Run.finish inside
        run = read_marker(path)
        made = run is None and create
        if made:
            run = devlog.Run.start(UNIT_KIND, name, code=devlog.code_state(src) if src else None,
                                   src=str(src) if src else None, title=f"Unit {name}",
                                   deploy=devlog.last_deploy(name))
            write_marker(path, run)
    if made:
        write_checklist(run)
    return run


def record(name, item, status, note=""):
    """Record one of the unit's items; recording it again replaces its status."""
    if status not in STATUSES:
        raise DevPiError(f"{status!r} isn't a status: {', '.join(STATUSES)}")
    run = unit_record(name)
    row = {"time": devlog.stamp(devlog.utc_now()), "item": item, "status": status, "evidence": [],
           "note": devlog.redact(note)}
    with open(run.dir / "items.jsonl", "a") as items:
        items.write(json.dumps(row) + "\n")
    write_checklist(run)


def recorded(name):
    """{item: its newest row} of the unit's open record; {} with none."""
    run = unit_record(name, create=False)
    return {item["item"]: item for item in latest_items(run)} if run else {}


def close_record(name, result, ok):
    """Finish the unit's record, which adds its row to the log, and remove its marker."""
    run = unit_record(name, create=False)
    if run is None:
        return
    run.finish(result, ok)
    write_checklist(run)
    path = unit_marker(name)
    if (named := read_marker(path)) is not None and named.dir == run.dir:
        path.unlink(missing_ok=True)


# --- Pi login --------------------------------------------------------------------------------

def public_key_path(key):
    """The .pub file for a key given as a name in ~/.ssh (tm_dev) or as a path to either half of the pair."""
    path = Path("~/.ssh", key) if "/" not in key else Path(key)
    path = path.expanduser()
    # Never read the private half: point at the .pub file next to it.
    return path if path.suffix == ".pub" else path.with_name(path.name + ".pub")


def read_public_key(path):
    """The one-line OpenSSH public key in path, which must be a .pub file."""
    try:
        key = path.read_text().strip()
    except OSError as exc:
        raise DevPiError(f"can't read {path}: {exc.strerror}") from exc
    if "PRIVATE KEY" in key or "\n" in key or not PUBLIC_KEY.match(key):
        raise DevPiError(f"{path} doesn't hold a single OpenSSH public key")
    return key


def cloud_init_user(login, key):
    return f"""\
# Add this entry to the users: list in user-data on the card's boot partition, after
# Raspberry Pi Imager writes the card and before the Pi's first boot. Match the other
# entries' indentation, and keep a single users: list.
  - name: {login}
    shell: /bin/bash
    lock_passwd: true
    ssh_authorized_keys:
      - {json.dumps(key)}
    sudo: ALL=(ALL) NOPASSWD:ALL
"""


def shell_setup(login, key):
    staged = f"/tmp/090-{login}"
    return f"""\
# Run these on the Pi, logged in as your own account; sudo asks for your password.
sudo useradd --create-home --shell /bin/bash {login}
echo {shlex.quote(f"{login} ALL=(ALL) NOPASSWD: ALL")} > {staged}
sudo visudo -cf {staged} && sudo install -m 440 -o root -g root {staged} /etc/sudoers.d/090-{login}
rm {staged}
sudo install -d -m 700 -o {login} -g {login} /home/{login}/.ssh
echo {shlex.quote(key)} | sudo tee /home/{login}/.ssh/authorized_keys >/dev/null
sudo chown {login}:{login} /home/{login}/.ssh/authorized_keys
sudo chmod 600 /home/{login}/.ssh/authorized_keys
"""


def cmd_pi_login(args):
    """Print the setup for a key-only Pi login with passwordless sudo: a cloud-init user, or shell commands."""
    login, key = DEFAULT_LOGIN, DEFAULT_KEY
    if args.host:
        hostvars = get_host(args.host)
        login = hostvars.get("ansible_user", login)
        key = hostvars.get("ansible_ssh_private_key_file", key)
    login = args.login or login
    if not LOGIN_NAME.match(login):
        raise DevPiError(f"{login!r} isn't a valid login name")
    key = read_public_key(public_key_path(args.key or key))
    print(shell_setup(login, key) if args.shell else cloud_init_user(login, key), end="")
    return 0


# --- Units for other people ------------------------------------------------------------------

def cmd_factory_card(args):
    """Give a freshly written card a unit's name, the bench login, and key-only SSH, and list the unit in the
    factory inventory. The inventory records the unit before the card is written, so a code that reached a card is
    always listed; a card that can't be written leaves its code used."""
    login = args.login or DEFAULT_LOGIN
    if not LOGIN_NAME.match(login):
        raise DevPiError(f"{login!r} isn't a valid login name")
    if not re.fullmatch(r"[A-Za-z]{2}", args.country):
        raise DevPiError("--country takes a two-letter country code, such as US")
    country = args.country.upper()
    public = public_key_path(args.key or DEFAULT_KEY)
    key = read_public_key(public)
    user_data = factory.check_boot(args.boot)
    try:
        text = user_data.read_text()
    except UnicodeDecodeError:
        raise DevPiError(factory.NOT_CLOUD_CONFIG) from None
    except OSError as exc:
        raise DevPiError(f"can't read {user_data}: {exc.strerror}") from None
    path = factory.inventory_path()
    with factory.locked(path):
        inventory = factory.load(path)
        listed = factory.units(inventory)
        again = factory.card_name(text, login)
        again = again if again in listed else None
        name = again or "tm-" + factory.new_code(factory.issued(inventory))
        edited, system = factory.edit_user_data(text, hostname=name, login=login, public_key=key)
        entry = factory.unit_entry(address=args.address or f"{name}.local", login=login,
                                   key_file=str(public.with_suffix("").absolute()), system_user=system,
                                   country=country,
                                   ai=args.ai, air_quality=args.air_quality,
                                   carded=devlog.utc_now().strftime("%Y-%m-%dT%H:%M:%SZ"))
        factory.add_unit(inventory, name, entry)
        factory.save(path, inventory)
        try:
            factory.write_user_data(user_data, edited)
        except OSError as exc:
            why = exc.strerror or type(exc).__name__
            if again:
                factory.add_unit(inventory, name, listed[name])  # a card named before stays listed as it was
            else:
                factory.remove_unit(inventory, name)
            try:
                factory.save(path, inventory)
            except DevPiError as also:
                raise DevPiError(f"The card couldn't be written ({why}), and then {also} It lists {name}, whose"
                                 " card was not written.") from None
            raise DevPiError(f"The card couldn't be written ({why}). No unit was added; the code {name[3:]} stays"
                             " used.") from None
    if again:
        print(f"{name}: this card already had its name. Written again.")
    else:
        print(f"{name}: the card is ready. Its hotspot will be TM-{name[3:].upper()}.")
    print("Unmount the card before you take it out.")
    print(f"{'Still in' if again else 'Added to'} {path} (system account: {system}, Wi-Fi country: {country}).")
    return 0


VERSION_LINE = re.compile(r"""^tmsetup_tm_version:[ \t]*['"]?([^'"\s#]+)""", re.MULTILINE)
REHEARSAL_HINT = ". Check out a release tag, or add --rehearsal for a unit that won't ship."
# What one install run takes once for all its units: (its words, where a unit's entry holds it).
SHARED = (("bench login", ("ansible_user",)), ("SSH key", ("ansible_ssh_private_key_file",)),
          ("system account", ("tm_factory", "system_user")), ("Wi-Fi country", ("tm_factory", "wifi_country")))
INSTALLED_AGAIN = "installed again since"
INSTALL_UNFINISHED = "the install didn't finish"


def refuse(sentences):
    """Print each refusal and give the refusal status."""
    for sentence in sentences:
        log(f"ERROR: {sentence}")
    return 2


def factory_units(names):
    """{name: entry} for the units named, in order, from the factory inventory."""
    inventory = factory.load(factory.inventory_path())
    return {name: factory.unit(inventory, name) for name in names}


def checkout_version(src):
    text = (src / "script" / "ansible" / "roles" / "tmsetup" / "vars" / "main.yml").read_text()
    match = VERSION_LINE.search(text)
    if match is None:
        raise DevPiError(f"{src} has no tmsetup_tm_version in the role's vars/main.yml")
    return match.group(1)


def git_out(src, *args):
    result = subprocess.run(["git", "-C", str(src), *args], capture_output=True, text=True)
    return result.stdout.strip() if result.returncode == 0 else None


def release_refusals(src, version):
    """Why the checkout isn't a clean release, in fixed words; [] when it is."""
    sentences = []
    if git_out(src, "status", "--porcelain"):
        sentences.append("this checkout has changes" + REHEARSAL_HINT)
    if version.endswith("-dev"):
        sentences.append(f"this checkout is {version}, not a release" + REHEARSAL_HINT)
    if git_out(src, "describe", "--exact-match", "--tags", "--match", "v*", "HEAD") != f"v{version}":
        sentences.append(f"this checkout isn't at the release tag v{version}" + REHEARSAL_HINT)
    return sentences


def shared_refusals(units):
    """The units of one run must agree on what the installer takes once."""
    def value(entry, keys):
        for key in keys:
            entry = entry.get(key) if isinstance(entry, dict) else None
        return entry

    names = list(units)
    sentences = []
    for other in names[1:]:
        for words, keys in SHARED:
            if value(units[names[0]], keys) != value(units[other], keys):
                sentences.append(f"{names[0]} and {other} can't share a run: their {words} differs. Install them in"
                                 " separate runs.")
    return sentences


def mark_tests_not_run(name):
    """Tests recorded before an install no longer speak for what is installed."""
    items = recorded(name)
    for item in (TESTS, LIVE_PASS, AIR_QUALITY):
        if item in items:
            record(name, item, "skip", INSTALLED_AGAIN)


def cmd_factory_install(args):
    """Install a release on one or more units over the bench login, in one tmsetup.sh -H run."""
    names = [name for name in args.units.split(",") if name]
    units = factory_units(names)
    src = source_tree(args.src) if args.src else devlog.REPO_ROOT
    version = checkout_version(src)
    sentences = shared_refusals(units)
    if not args.rehearsal:
        sentences += release_refusals(src, version)
    if sentences:
        return refuse(sentences)
    commit = git_out(src, "rev-parse", "HEAD") or ""
    first = units[names[0]]
    with devlog.remote_install_lock():
        clients = {name: factory_unit.Unit(name, entry) for name, entry in units.items()}
        silent = []
        for name, client in clients.items():
            try:
                client.ssh("true")  # takes the unit's host key the first time
            except DevPiError as exc:
                silent.append(f"{name} doesn't answer over SSH ({exc}). Nothing was installed.")
        if silent:
            return refuse(silent)
        argv = ["bash", str(src / "script" / "tmsetup.sh"), "-y", "-L", "/dev/null",
                "-H", ",".join(client.address for client in clients.values()), "-l", first["ansible_user"],
                "-a", f"-private-key={Path(first['ansible_ssh_private_key_file']).expanduser()}",
                "-w", first["tm_factory"]["wifi_country"],
                "-a", f"e tmsetup_installing_user={first['tm_factory']['system_user']}"]
        if args.rehearsal:
            argv += ALLOW_OTHER_VERSION
        if args.force_configs:
            argv.append("-f")  # -y answers its question
        new = {name: not recorded(name) for name in names}
        for name in names:
            unit_record(name, src=src)
        runs = {name: devlog.Run.start("deploy", name, code=devlog.code_state(src), mode="factory",
                                       rehearsal=bool(args.rehearsal), tmsetup_args=argv[2:],
                                       previous_deploy=devlog.last_deploy(name)) for name in names}
        log(f"installing {devlog.code_label(runs[names[0]].meta['code'])} on {', '.join(names)}; "
            f"log: {runs[names[0]].dir}")
        try:
            code = stream(argv, runs[names[0]].dir / "tmsetup.log")
        except BaseException as exc:
            for run in runs.values():
                run.finish(f"error ({type(exc).__name__})", False)
            for name in names:
                mark_tests_not_run(name)
                record(name, INSTALLED, "fail", INSTALL_UNFINISHED)  # a pass from before no longer speaks for it
                print(f"{name}: not installed: {INSTALL_UNFINISHED}.")
            raise
    every = True
    for name, client in clients.items():
        if code:
            result, why = f"fail (exit {code})", f"the installer exited {code}"
        elif not client.wait_until_answering():
            result, why = "fail (no answer)", "the unit doesn't answer after the install"
        else:
            try:
                manifest = client.manifest()
            except DevPiError:
                manifest = {}
            if manifest.get("commit") == commit:
                result, why = "pass", None
            else:
                result, why = "fail (another commit)", "the unit doesn't name this commit"
        runs[name].finish(result, why is None)
        if new[name]:
            record(name, CARD, "pass", units[name].get("tm_factory", {}).get("carded") or "")
        mark_tests_not_run(name)
        if why is None:
            note = f"{manifest.get('tm_version')} ({commit[:7]}), {manifest.get('channel')}"
            note += ", rehearsal" if args.rehearsal else ""
            note += ", settings rewritten" if args.force_configs else ""
            record(name, INSTALLED, "pass", note)
            print(f"{name}: installed {note}.")
        else:
            every = False
            record(name, INSTALLED, "fail", why)
            print(f"{name}: not installed: {why}.")
    return 0 if every else 1


def terminal():
    """Whether a person is at this command: its standard input is a terminal."""
    return sys.stdin.isatty()


def save_login(path, name, username=None, password=None):
    """Set (or, with no username, clear) the unit's bench account in the factory inventory, under its lock."""
    with factory.locked(path):
        inventory = factory.load(path)
        if username is None:
            factory.clear_login(inventory, name)
        else:
            factory.set_login(inventory, name, username, password)
        factory.save(path, inventory)


def bench_session(name):
    """The unit's client and a session with its bench account, or a refusal."""
    entry = factory_units([name])[name]
    login = entry.get("tm_control_login")
    if not isinstance(login, dict) or not login.get("username") or not login.get("password"):
        raise DevPiError(f"{name} has no bench account yet. Run factory claim first.")
    client = factory_unit.Unit(name, entry)
    return client, client.session(login["username"], login["password"])


def cmd_factory_claim(args):
    """Claim an unclaimed unit with a bench account whose password this command makes and keeps in the inventory."""
    name, path = args.unit, factory.inventory_path()
    entry = factory_units([name])[name]
    client = factory_unit.Unit(name, entry)
    status = client.setup_status()
    if status is None:
        raise DevPiError(f"{name} doesn't answer. Is it on the bench network, and installed?")
    if status.get("claimed"):
        login = entry.get("tm_control_login")
        if isinstance(login, dict) and login.get("username") and login.get("password"):
            try:
                client.session(login["username"], login["password"])
            except DevPiError:
                pass
            else:
                record(name, CLAIMED, "pass")
                print(f"{name}: already claimed with the bench account.")
                return 0
        raise DevPiError(f"{name} is claimed, and not with a bench account this inventory knows. factory claim only"
                         " claims an unclaimed unit.")
    client.setup_code()  # refuses a unit with no setup code before a login is kept
    password = secrets.token_urlsafe(24)
    save_login(path, name, factory.BENCH_USER, password)  # before the claim: a claim that went through keeps its login
    # Only a refusal or a claim never sent clears it. Anything else, Ctrl-C among it, may have come after the unit took
    # the claim: the login stays. A login kept for a unit that isn't claimed is replaced by the next run.
    try:
        client.claim(factory.BENCH_USER, password)
    except (factory_unit.ClaimRefused, factory_unit.ClaimNotSent):
        save_login(path, name)  # the unit didn't take it
        raise
    except factory_unit.ClaimUnanswered:
        # The unit may have taken it: the login stays, and the next run's session tells.
        raise DevPiError(f"{name} didn't answer the claim, so its bench password stays in the factory inventory. Run "
                         "factory claim again: it finds out whether the claim went through.") from None
    except factory_unit.ClaimErrored as exc:
        raise DevPiError(f"{name} answered the claim with an error ({exc.status}), so its bench password stays in the "
                         "factory inventory. Run factory claim again: it finds out whether the claim went "
                         "through.") from None
    finally:
        del password
    record(name, CLAIMED, "pass")
    print(f"{name}: claimed with the bench account. Its password is in the factory inventory until the unit is sealed.")
    return 0


def cmd_factory_token(args):
    """Enter the access token through the unit's control app. It is read without echo, or as the first line of a
    pipe, and never taken as an argument. Nothing else changes: sharing stays off."""
    name = args.unit
    client, cookie = bench_session(name)
    if terminal():
        token = getpass.getpass(f"Access token for {name} (not shown): ")
    else:
        token = sys.stdin.readline()
    token = token.strip()
    if not token:
        raise DevPiError("no access token was given. Nothing was sent.")
    try:
        client.set_token(cookie, token)
    finally:
        del token
    if not client.token_set(cookie):
        raise DevPiError(f"{name}'s control app doesn't list the access token as set.")
    record(name, TOKEN_SET, "pass")
    print(f"{name}: the access token is set. Sharing stays off until the owner turns it on.")
    return 0


LIVE_PASS_QUESTION = ("This turns object detection on for {name}'s camera until the pass ends. Frigate records what "
                      "the camera\nsees in that time, and the seal removes it. Continue? [y/N] ")
NOT_OFF = ("DETECTION MAY STILL BE ON for {name}. Open its Cameras page and turn Frigate detection off, then run this"
           " again.")
DEVICE_TESTS = Path(__file__).resolve().parent / "tests"


def ask(prompt):
    return input(prompt)


def run_device_tests(argv, env):
    return subprocess.run(argv, env=env, stdin=subprocess.DEVNULL).returncode


@contextmanager
def signals_interrupt():
    """For the block, a hang-up or a terminate is an interrupt, so the live pass's clean-up runs for those too."""
    def interrupt(number, frame):
        raise KeyboardInterrupt

    numbers = (signal.SIGHUP, signal.SIGTERM)
    before = {number: signal.signal(number, interrupt) for number in numbers}
    try:
        yield
    finally:
        for number, handler in before.items():
            signal.signal(number, handler)


def newest_suite(name, after):
    """The newest suite row for the unit among the rows past the first `after`."""
    rows = [row for row in devlog.read_index()[after:] if row["kind"] == "suite" and row["host"] == name]
    return rows[-1] if rows else None


def air_quality_result(run_dir):
    """pass, fail, or skip from the outcomes of test_environmental.py's tests in a suite run."""
    path = devlog.log_dir() / run_dir / "results.jsonl"
    outcomes = [row["outcome"] for row in map(json.loads, path.read_text().splitlines() if path.exists() else [])
                if row["test"].startswith("test_environmental.py::")]
    if any(outcome in ("failed", "error") for outcome in outcomes):
        return "fail", f"{outcomes.count('failed') + outcomes.count('error')} of {len(outcomes)} failed"
    if "passed" in outcomes:
        return "pass", f"{outcomes.count('passed')} passed"
    return "skip", "no air quality test ran"


def cmd_factory_test(args):
    """The device tests, the ones that restart services and the unit included, then one live pass."""
    name = args.unit
    entry = factory_units([name])[name]
    login = entry.get("tm_control_login")
    if not isinstance(login, dict) or not login.get("username") or not login.get("password"):
        raise DevPiError(f"{name} has no bench account yet. Run factory claim first.")
    if not args.checks_only and not terminal():
        raise DevPiError("factory test asks before it turns detection on, so it needs a terminal. Run it in one, or "
                         "add --checks-only for the device tests alone.")
    if not args.live_only:
        env = dict(os.environ, TM_DEV_INVENTORY=str(factory.inventory_path()), TM_DEV_HOSTS=name,
                   TM_DEV_DISRUPTIVE="1")
        env.pop("TM_DEV_WIPE", None)  # never the tests that remove everything
        before = len(devlog.read_index())
        argv = [sys.executable, "-m", "pytest", str(DEVICE_TESTS), "-p", "no:cacheprovider", "-rfEs"]
        code = run_device_tests(argv, env)
        row = newest_suite(name, before)
        if row is None:
            record(name, TESTS, "fail", f"no suite was logged (pytest exited {code})")
            return 1
        ok = bool(row["ok"]) and code == 0
        record(name, TESTS, "pass" if ok else "fail", f"{row['result']} ({row['run']})")
        if (entry.get("tm_expect") or {}).get("environmental"):
            record(name, AIR_QUALITY, *air_quality_result(row["run"]))
        if not ok:
            print(f"{name}: the device tests failed: {row['result']}. No live pass on a unit that failed a check.")
            return 1
        print(f"{name}: the device tests passed: {row['result']}.")
    if args.checks_only:
        return 0
    if ask(LIVE_PASS_QUESTION.format(name=name)).strip().lower() not in ("y", "yes"):
        print("No live pass. Detection wasn't turned on.")
        return 2
    client, cookie = bench_session(name)
    with signals_interrupt():
        result = factory_unit.live_pass(client, cookie, say=print)
    # Each record comes before its line: after a hang-up, printing can fail.
    if not result.off:
        record(name, LIVE_PASS, "fail", "detection not confirmed off")
        print(NOT_OFF.format(name=name))
        return 3
    if result.passed:
        record(name, LIVE_PASS, "pass", f"event after {result.seconds:.0f} s; detection off confirmed")
        print(f"{name}: the live pass passed: an event with a radar speed after {result.seconds:.0f} s. Detection "
              "is off.")
        return 0
    record(name, LIVE_PASS, "fail", result.why)
    print(f"{name}: the live pass failed: {result.why}. Detection is off.")
    return 1


SEAL_CONFIRM = "Sealing removes everything on {name} and can't be undone. Type the unit's name to go on: "
SEAL_QUESTION = ("The card for {name} is open. Print it now, on a printer you control, and close its window.\n"
                 "The unit waits 15 minutes. Did it print, and can you read every line? Type yes to finish the unit: ")
SEAL_PROMPT = "seal: Is the card on paper? Type printed and press Enter: "  # the seal's own, answered by this command
SEAL_ASK = "seal: The card is the line on standard output."  # the seal's words for a script, not for the person
SEAL_LAST_WORDS = "seal: After printed,"  # the seal's last line before it waits; this command's question comes after
LAST_WORDS_WAIT = 5
SEAL_ENDED = {
    1: "The unit refused, and nothing on it changed.",
    4: "The seal failed after it began removing. The bench login still works: read the lines above, and run factory"
       " seal again.",
    255: "The connection dropped. The seal goes on by itself and stops at its answer: wait a few minutes, then run"
         " factory seal again.",
}
NOT_SEALED = ("{name} is not sealed. Its bench login still works. Destroy the page if any of it printed: the next run "
              "makes a new card.")
BAD_CARD = "The unit's card isn't what this command expects. Nothing was printed."
STOPPED, FAILED = 3, 4  # the seal's statuses for no answer in time and for a failure after it began
DOWN_SECONDS, DOWN_EVERY, DOWN_QUIET, STOP_SECONDS = 180, 5, 20, 120  # down: DOWN_QUIET s with no answer at all
COMMIT_NOTE = re.compile(r"\(([0-9a-f]{7})\)")


def start_seal(argv):
    """The seal over SSH, with three pipes."""
    return subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                            errors="replace", bufsize=1)


def forget_host_key(address):
    subprocess.run(["ssh-keygen", "-R", address], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL)


def seal_refusals(name, entry, client, args):
    """Every reason not to start the seal, in fixed words; [] when there is none. Changes nothing."""
    items = recorded(name)
    sentences = []

    def passed(item):
        return items.get(item, {}).get("status") == "pass"

    if not (passed(INSTALLED) and passed(CLAIMED)):
        sentences.append(f"{name} hasn't been installed and claimed by factory install and factory claim. Run them "
                         "first.")
    if not args.untested and not (passed(TESTS) and passed(LIVE_PASS)):
        sentences.append(f"{name} hasn't passed its device tests and live pass on what is installed. Run factory test,"
                         " or add --untested.")
    try:
        manifest = client.manifest()
    except DevPiError as exc:
        sentences.append(f"{name}'s manifest couldn't be read ({exc}).")
        manifest = None
    installed_note = items.get(INSTALLED, {}).get("note", "")
    if manifest is not None:
        note = COMMIT_NOTE.search(installed_note)
        if note and not str(manifest.get("commit") or "").startswith(note.group(1)):
            sentences.append(f"{name} was installed again since its record. Run factory install and factory test for"
                             " it.")
        if not args.rehearsal and (str(manifest.get("tm_version") or "").endswith("-dev")
                                   or manifest.get("modified") is not False
                                   or "rehearsal" in installed_note.split(", ")):  # a clean checkout off its tag
            sentences.append(f"{name} runs a version that isn't a release. Add --rehearsal for a unit that won't ship.")
    status = client.setup_status() if not args.no_token else None
    if not args.no_token and not (passed(CLAIMED) and status is not None and status.get("claimed") is False):
        # An unclaimed unit this flow claimed is one whose seal stopped after removing the accounts, the bench
        # account among them: no login can ask it, and the card's token_set is checked before anything prints.
        try:
            login = entry.get("tm_control_login") or {}
            if not client.token_set(client.session(login.get("username"), login.get("password"))):
                sentences.append(f"{name} has no access token. Run factory token, or add --no-token.")
        except DevPiError as exc:
            sentences.append(f"whether {name} has an access token couldn't be read ({exc}).")
    for check in (lambda: factory_insert.load_template(factory_insert.template_path()), factory_insert.page_dir,
                  factory_insert.opener):
        try:
            check()
        except DevPiError as exc:
            sentences.append(str(exc))
    return sentences


def show_progress(stream_in, save_to, last_words):
    """Print each progress line of the seal as it comes, redacted, and save it. The seal's own question and its words
    for a script are left out: this command asks the person. last_words is set once the seal has said what its last
    step does, and when its output ends."""
    with open(save_to, "a") as saved:
        for line in stream_in:
            line = devlog.redact(line.replace(SEAL_PROMPT, ""))
            if not line.strip() or line.startswith(SEAL_ASK):
                continue
            saved.write(line)
            saved.flush()
            try:
                sys.stdout.write(line)
                sys.stdout.flush()
            except (OSError, ValueError):
                pass
            if line.startswith(SEAL_LAST_WORDS):
                last_words.set()  # once it is shown
    last_words.set()


def answer(process, word):
    """Write the answer and close the seal's input; False when the seal has already gone."""
    try:
        process.stdin.write(f"{word}\n")
        process.stdin.flush()
        process.stdin.close()
        return True
    except (BrokenPipeError, OSError, ValueError):
        return False


def stop_waiting(process):
    """End the seal's wait without an answer (the end of its input), then let it end."""
    try:
        process.stdin.close()
    except (OSError, ValueError):
        pass
    end(process)


def end(process):
    try:
        process.wait(timeout=STOP_SECONDS)
    except subprocess.TimeoutExpired:
        process.kill()


def wait_until_down(name, client, process, progress):
    """After printed: None once the unit hasn't answered for DOWN_QUIET seconds in a row, else the command's status,
    with the record and the words already given."""
    deadline, quiet_since = client.clock() + DOWN_SECONDS, None
    while True:
        status = process.poll()  # 0 or 255 are a seal that got as far as dropping the session: wait for the quiet
        if status == STOPPED:
            record(name, SEALED, "fail", "the unit stopped waiting")
            print("The unit stopped waiting. " + NOT_SEALED.format(name=name))
            return 1
        if status == FAILED:
            progress.join(timeout=5)  # its own Failed line first
            record(name, SEALED, "fail", "the last step failed")
            print(f"{name}'s last step failed and it stays up, not sealed: read the seal's lines above. Don't ship it, "
                  "and destroy the card that printed.")
            return 1
        answered = client.answering()
        now = client.clock()
        if answered:
            quiet_since = None  # one lost answer isn't a unit powered down: the quiet starts over
        else:
            quiet_since = now if quiet_since is None else quiet_since
            if now - quiet_since >= DOWN_QUIET:
                return None
        if quiet_since is None and now >= deadline:
            record(name, SEALED, "fail", "the unit is still up")
            print(f"{name} didn't power down, so its last step failed. The card that printed is its card. Log in to "
                  "Cockpit with the card's system account and read the journal for tm-seal.")
            return 1
        client.sleep(DOWN_EVERY)


def cmd_factory_seal(args):
    """Start the unit's own seal, print its card from memory-backed storage, and give the unit its answer."""
    if not terminal():
        raise DevPiError("factory seal asks a person to type the unit's name and to say the card printed, so it needs"
                         " a terminal.")
    factory_insert.remove_pages()
    name, path = args.unit, factory.inventory_path()
    entry = factory_units([name])[name]
    client = factory_unit.Unit(name, entry)
    sentences = seal_refusals(name, entry, client, args)
    if sentences:
        return refuse(sentences)
    if ask(SEAL_CONFIRM.format(name=name)).strip() != name:
        print(f"Not sealed: that isn't {name}'s name. Nothing changed.")
        return 2
    run = unit_record(name)
    process = start_seal([*client.ssh_argv(), f"sudo tm-control seal --name {shlex.quote(name)} --bench-login "
                                              f"{shlex.quote(str(entry['ansible_user']))}"])
    last_words = threading.Event()
    progress = threading.Thread(target=show_progress, args=(process.stderr, run.dir / "seal.log", last_words),
                                daemon=True)
    progress.start()
    line = process.stdout.readline()
    if not line:
        status = process.wait()
        progress.join(timeout=5)
        words = SEAL_ENDED.get(status, f"The seal ended with status {status}.")
        record(name, SEALED, "fail", words)
        print(words)
        return 1
    held = {}
    try:
        try:
            held["card"] = factory_insert.read_card(line)
            if held["card"]["hostname"] != name or (not args.no_token and held["card"]["token_set"] is not True):
                raise DevPiError(BAD_CARD)
        except DevPiError:
            answer(process, "no")
            end(process)
            record(name, SEALED, "fail", "the card wasn't the unit's")
            print(BAD_CARD)
            print(NOT_SEALED.format(name=name))
            return 1
        finally:
            del line
        try:
            held["page"] = factory_insert.render(factory_insert.load_template(factory_insert.template_path()),
                                                 factory_insert.fields(held["card"], args.rehearsal))
            factory_insert.open_page(factory_insert.write_page(held.pop("page"), name))
            last_words.wait(LAST_WORDS_WAIT)
            reply = ask(SEAL_QUESTION.format(name=name)).strip()
        except (DevPiError, KeyboardInterrupt) as exc:
            factory_insert.remove_pages()
            if process.poll() is None:
                if isinstance(exc, KeyboardInterrupt):
                    stop_waiting(process)
                else:
                    answer(process, "no")
                    end(process)
            record(name, SEALED, "fail", "interrupted at the answer" if isinstance(exc, KeyboardInterrupt)
                   else "the page couldn't be shown")
            if isinstance(exc, DevPiError):
                print(str(exc))
            print(NOT_SEALED.format(name=name))
            return 1
        factory_insert.remove_pages()
        if process.poll() is not None:
            record(name, SEALED, "fail", "the unit stopped waiting")
            print("The unit stopped waiting. " + NOT_SEALED.format(name=name))
            return 1
        if reply != "yes":
            answer(process, "no")
            end(process)
            record(name, SEALED, "fail", "stopped at the answer")
            print(NOT_SEALED.format(name=name))
            return 1
        if not answer(process, "printed"):
            record(name, SEALED, "fail", "the unit stopped waiting")
            print("The unit stopped waiting. " + NOT_SEALED.format(name=name))
            return 1
        token_on_card = held["card"]["token_set"] is True
    finally:
        factory_insert.remove_pages()
        held.clear()
    try:
        ended = wait_until_down(name, client, process, progress)
    except KeyboardInterrupt:  # after the answer: the unit seals by itself, so say what is known
        record(name, SEALED, "fail", "interrupted while powering down")
        print(f"Stopped waiting for {name} to power down. It was told to finish: if its power light turns red, it is "
              "sealed and the card that printed is its card. Its record stays open, and it stays in the factory "
              "inventory.")
        return 1
    if ended is not None:
        return ended
    if process.poll() is None:
        process.kill()  # the connection ends with the unit; don't wait for SSH to notice
    progress.join(timeout=5)
    record(name, SEALED, "pass", devlog.stamp(devlog.utc_now()))
    record(name, TOKEN_SET, "pass" if token_on_card else "skip", "as on the card")
    close_record(name, "pass (sealed)", True)
    with factory.locked(path):
        inventory = factory.load(path)
        factory.remove_unit(inventory, name)  # its code stays issued
        factory.save(path, inventory)
    forget_host_key(client.address)
    print(f"{name} has stopped answering and is powering down. When its power light turns red, unplug it and put the "
          "card in its box.")
    return 0


def cmd_factory_status(args):
    """With no unit, one line per unit in the factory inventory; with one, its record's checklist."""
    path = factory.inventory_path()
    inventory = factory.load(path)
    listed = factory.units(inventory)
    if args.unit:
        factory.unit(inventory, args.unit)
        run = unit_record(args.unit, create=False)
        if run is None:
            print(f"{args.unit} has no record yet: its first factory command starts one.")
            return 0
        write_checklist(run)
        print((run.dir / "checklist.md").read_text(), end="")
        return 0
    if not listed:
        print(f"No units in {path}")
        return 0
    for name, entry in listed.items():
        expect = entry.get("tm_expect") or {}
        items = "".join(f"  {item}={row['status']}" for item, row in recorded(name).items())
        print(f"{name}  {entry.get('ansible_host', name)}  ai={expect.get('ai_coprocessor', '?')}"
              f"  air_quality={'yes' if expect.get('environmental') else 'no'}{items}")
    return 0


# --- commands --------------------------------------------------------------------------------

def cmd_hosts(args):
    for name, hostvars in devlog.load_hosts().items():
        expect = hostvars.get("tm_expect", {})
        _, destination = ssh_command(name, hostvars)
        print(f"{name}  {destination}  pii_free={expect.get('pii_free', False)}"
              f"  ai={expect.get('ai_coprocessor', '?')}  radars={len(expect.get('radars') or [])}"
              f"  cameras={len(expect.get('cameras') or [])}  environmental={len(expect.get('environmental') or [])}")
    return 0


def cmd_run(args):
    """Run a command on a dev Pi, or on this machine with host 'local', and log it.

    A Pi's command is logged in that host's open check, never another host's, otherwise in
    adhoc/<date>/. A local command is logged in the open check (with two or more open, the one
    --host names), and runs in its --src checkout if it has one, otherwise in the current
    directory, with this interpreter's venv first on PATH, so `python -m pytest` works in a
    --src worktree.

    The words after -- are joined with spaces and run by a shell (bash here, the login shell on
    the Pi), as ssh does. Quote a compound command as one word: -- 'cmd1; cmd2'.
    """
    command = " ".join(args.extra)
    if not command:
        raise DevPiError("no command given; put it after --, e.g. tmdev.py run tm-dev-01 -- uptime")
    if args.check_host is not None and args.host != "local":
        raise DevPiError("--host is only for run local; a Pi's command goes to that host's check")
    check = pick_check(args.check_host, required=False) if args.host == "local" else host_check(args.host)
    cwd = env = None
    if args.host == "local":
        cwd = check_source(check) or os.getcwd()
        env = {**os.environ, "PATH": os.pathsep.join([str(Path(sys.executable).parent), os.environ.get("PATH", "")])}
        where, argv, shell = f"local:{cwd}", command, True
    else:
        ssh, destination = ssh_command(args.host, get_host(args.host))
        where, argv, shell = args.host, [*ssh, destination, command], False
    directory = check.dir if check else devlog.log_dir() / "adhoc" / f"{devlog.utc_now():%Y-%m-%d}"
    directory.mkdir(parents=True, exist_ok=True)
    number = len(list(directory.glob("cmd-*.out")))
    while True:  # reserve the name, since another session may be logging into this directory too
        number += 1
        name = f"cmd-{number:03d}"
        try:
            open(directory / f"{name}.out", "x").close()
            break
        except FileExistsError:
            continue
    started, clock = devlog.utc_now(), time.monotonic()
    code = stream(argv, directory / f"{name}.out", shell, cwd, env)
    with open(directory / "commands.log", "a") as commands:
        commands.write(f"{name}  {devlog.stamp(started)}  {where}  exit={code}  {time.monotonic() - clock:.1f}s\n"
                       f"    $ {devlog.redact(command)}\n")
    log(f"{name}: exit {code}, output saved in {directory / name}.out")
    return code


def deploy_remote(name, hostvars, src, tmsetup_args, log_file):
    """Run src's tmsetup.sh against the Pi over SSH, using the inventory's connection details."""
    # stream() saves the redacted output; tmsetup.sh's own log would be unredacted.
    argv = ["bash", str(src / "script" / "tmsetup.sh"), "-y", "-L", "/dev/null",
            "-H", hostvars.get("ansible_host", name)]
    if user := hostvars.get("ansible_user"):
        argv += ["-l", user]
    if key := hostvars.get("ansible_ssh_private_key_file"):
        argv += ["-a", f"-private-key={Path(key).expanduser()}"]
    if port := hostvars.get("ansible_port"):
        argv += ["-a", f"e ansible_port={port}"]
    if codedir := hostvars.get("tmsetup_codedir"):
        argv += ["-d", codedir]
    with devlog.remote_install_lock():  # tmsetup.sh -H writes one inventory file for every remote run
        return stream(argv + ALLOW_OTHER_VERSION + tmsetup_args, log_file)


def source_args(src):
    """tmsetup.sh arguments that hand the installer the commit and branch of src, and whether src has changes, since
    the copy on the Pi has no .git.

    The branch is left out when it has a character the role wouldn't record (tmsetup.sh splits its arguments on
    spaces and lets the shell expand them), and everything is left out when src isn't a checkout. Changes are an
    edited tracked file or a new file git doesn't ignore, which is what `git status --porcelain` lists.
    """
    def git(*args):
        result = subprocess.run(["git", "-C", str(src), "rev-parse", *args], capture_output=True, text=True)
        return result.stdout.strip() if result.returncode == 0 else None

    commit = git("HEAD")
    if not commit or not re.fullmatch(r"[0-9a-f]{40}", commit):
        return []
    args = ["-a", f"e tmsetup_source_commit={commit}"]
    branch = git("--abbrev-ref", "HEAD")
    if branch and re.fullmatch(r"[A-Za-z0-9._/-]{1,200}", branch):
        args += ["-a", f"e tmsetup_source_branch={branch}"]
    status = subprocess.run(["git", "-C", str(src), "status", "--porcelain"], capture_output=True, text=True)
    if status.returncode == 0 and status.stdout.strip():
        args += ["-a", "e tmsetup_source_modified=true"]
    return args


def deploy_on_pi(name, hostvars, src, tmsetup_args, log_file):
    """Copy the src working tree to ~/tm-src on the Pi and run tmsetup.sh there, as a local install."""
    ssh, destination = ssh_command(name, hostvars)
    rsync = ["rsync", "-a", "--delete", "--filter=:- .gitignore", *(f"--exclude={path}" for path in ON_PI_EXCLUDES),
             "-e", shlex.join(ssh), f"{src}/", f"{destination}:{ON_PI_DIR}/"]
    code = stream(rsync, log_file.with_name("rsync.log"))
    if code:
        log(f"rsync to {name} failed with exit {code}")
        return code
    tmsetup_args = [*source_args(src), *ALLOW_OTHER_VERSION, *tmsetup_args]  # before the caller's, so a caller's own value wins
    if codedir := hostvars.get("tmsetup_codedir"):
        tmsetup_args = ["-d", codedir, *tmsetup_args]
    remote = f"cd {ON_PI_DIR} && bash script/tmsetup.sh -y {shlex.join(tmsetup_args)}"
    return stream([*ssh, destination, remote], log_file)


def cmd_deploy(args):
    """Deploy --src, else the host's open check's --src, else this checkout; --pr defaults to that check's."""
    hostvars = get_host(args.host)
    check = host_check(args.host)
    src = source_tree(args.src) if args.src else check_source(check) or devlog.REPO_ROOT
    pr = args.pr or (check.meta["pr"] if check else None)
    run = devlog.Run.start("deploy", args.host, pr=pr, code=devlog.code_state(src),
                           mode="on-pi" if args.on_pi else "remote", tmsetup_args=args.extra,
                           previous_deploy=devlog.last_deploy(args.host))
    log(f"deploying {devlog.code_label(run.meta['code'])} to {args.host} ({run.meta['mode']}); log: {run.dir}")
    deploy = deploy_on_pi if args.on_pi else deploy_remote
    try:
        code = deploy(args.host, hostvars, src, args.extra, run.dir / "tmsetup.log")
    except BaseException as exc:
        # Log the row anyway, or last_deploy() would credit later checks to the previous deploy.
        run.finish(f"error ({type(exc).__name__})", False)
        raise
    run.finish("pass" if code == 0 else f"fail (exit {code})", code == 0)
    log(f"deploy {run.meta['result']}; logged in {run.dir}")
    return code


def cmd_test(args):
    """Run the device tests against a host, a comma list of hosts, or the whole tm_dev group; pytest options go after --."""
    one_host = "," not in args.host and args.host != devlog.INVENTORY_GROUP
    if args.wipe is not None and (args.wipe != args.host or not one_host):
        raise DevPiError(f"--wipe {args.wipe} doesn't name the one host under test ({args.host}). The test that "
                         "removes everything runs on one host, named both times: tmdev.py test <host> --wipe <host>")
    for name in args.host.split(","):
        if name != devlog.INVENTORY_GROUP:
            get_host(name)
    env = dict(os.environ, TM_DEV_HOSTS=args.host, TM_DEV_DISRUPTIVE="1" if args.disruptive else "0")
    env.pop("TM_DEV_WIPE", None)  # only --wipe sets it, never the shell
    if args.wipe is not None:
        env["TM_DEV_WIPE"] = args.wipe
    # No pytest cache: its entries would name the host inside the repo.
    argv = [sys.executable, "-m", "pytest", str(Path(__file__).resolve().parent / "tests"),
            "-p", "no:cacheprovider", "-rfEs", *args.extra]
    return subprocess.run(argv, env=env, stdin=subprocess.DEVNULL).returncode


def cmd_log(args):
    root = devlog.log_dir()
    if args.path:
        print(root)
        return 0
    path = root / "LOG.md"
    if not path.exists():
        print(f"No runs logged yet in {root}")
        return 0
    lines = path.read_text().splitlines()
    header = devlog.LOG_TABLE.splitlines()[0]
    if header not in lines:
        raise DevPiError(f"{path} has no table header line ({header}); was it edited?")
    table = lines.index(header)
    rows = lines[table + 2:]
    print("\n".join(lines[table:table + 2] + rows[-args.n:]))
    print(f"\n{len(rows)} runs in {path}\nThe Run column is relative to {root}/")
    return 0


FACTORY_ACTIONS = {"card": cmd_factory_card, "install": cmd_factory_install, "claim": cmd_factory_claim,
                   "token": cmd_factory_token, "test": cmd_factory_test, "seal": cmd_factory_seal,
                   "status": cmd_factory_status}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    extra = []
    if "--" in argv:
        cut = argv.index("--")
        argv, extra = argv[:cut], argv[cut + 1:]

    parser = argparse.ArgumentParser(description="Deploy to dev Pis, run commands on them, and log PR checks.")
    commands = parser.add_subparsers(dest="command", required=True)
    pi_login = commands.add_parser("pi-login",
                                   help="print the setup for a Pi's tmdev login (cloud-init entry, or --shell)")
    pi_login.add_argument("host", nargs="?", help="take the login and key from this inventory host")
    pi_login.add_argument("--login", help=f"login name (default: the host's ansible_user, else {DEFAULT_LOGIN})")
    pi_login.add_argument("--key", metavar="NAME|PATH",
                          help=f"SSH key: a name in ~/.ssh, or a path; its .pub file is used "
                               f"(default: the host's key, else {DEFAULT_KEY})")
    pi_login.add_argument("--shell", action="store_true", help="print shell commands for a Pi that's already running")
    factory_group = commands.add_parser(
        "factory", help="prepare units for other people (card, install, claim, token, test, seal, status)")
    factory_actions = factory_group.add_subparsers(dest="action", required=True)
    factory_card = factory_actions.add_parser(
        "card", help="name a freshly written card, give it the bench login and key-only SSH, and list the unit in "
                     "the factory inventory; run it before the unit's first boot")
    factory_card.add_argument("boot", help="the card's boot partition, mounted")
    factory_card.add_argument("--ai", required=True, choices=factory.AI, help="the unit's AI accelerator")
    factory_card.add_argument("--air-quality", action="store_true", help="the unit has the air quality monitor")
    factory_card.add_argument("--country", default="US", help="the unit's Wi-Fi country, two letters (default: US)")
    factory_card.add_argument("--login", help=f"the bench login's name (default: {DEFAULT_LOGIN})")
    factory_card.add_argument("--key", metavar="NAME|PATH",
                              help=f"SSH key: a name in ~/.ssh, or a path; its .pub file is used "
                                   f"(default: {DEFAULT_KEY})")
    factory_card.add_argument("--address", help="how the bench reaches the unit (default: <name>.local)")
    factory_install = factory_actions.add_parser(
        "install", help="install a release on one or more units over the bench login, in one run")
    factory_install.add_argument("units", metavar="UNIT[,UNIT...]", help="units from the factory inventory")
    factory_install.add_argument("--src", metavar="DIR", help="the checkout to install from (default: this one)")
    factory_install.add_argument("--rehearsal", action="store_true",
                                 help="install from a checkout with changes or that isn't a release, for a unit that "
                                      "won't ship")
    factory_install.add_argument("--force-configs", action="store_true",
                                 help="rewrite the unit's settings files as installed (the installer's -f), so a "
                                      "detection model chosen on the Detection page is kept by the seal")
    factory_claim = factory_actions.add_parser(
        "claim", help="claim an installed unit with a bench account; its password goes in the factory inventory")
    factory_claim.add_argument("unit")
    factory_token = factory_actions.add_parser(
        "token", help="enter the unit's access token through its control app (asked for, never an argument); "
                      "sharing stays off")
    factory_token.add_argument("unit")
    factory_test = factory_actions.add_parser(
        "test", help="run the device tests, the disruptive ones included, then one live pass with detection on")
    factory_test.add_argument("unit")
    only = factory_test.add_mutually_exclusive_group()
    only.add_argument("--checks-only", action="store_true", help="the device tests alone")
    only.add_argument("--live-only", action="store_true", help="the live pass alone")
    factory_seal = factory_actions.add_parser(
        "seal", help="start the unit's own seal, print its card, and give the unit its answer")
    factory_seal.add_argument("unit")
    factory_seal.add_argument("--no-token", action="store_true", help="seal a unit that has no access token")
    factory_seal.add_argument("--untested", action="store_true",
                              help="seal a unit that hasn't passed its device tests and live pass")
    factory_seal.add_argument("--rehearsal", action="store_true",
                              help="seal a unit whose version isn't a release; its card says it is a rehearsal unit")
    factory_status = factory_actions.add_parser(
        "status", help="list the units in the factory inventory with what their records hold, or show one record")
    factory_status.add_argument("unit", nargs="?", help="show this unit's record")
    commands.add_parser("hosts", help="list the dev Pis in the inventory")
    deploy = commands.add_parser("deploy",
                                 help="run a checkout's tmsetup.sh for a dev Pi; tmsetup.sh options go after --")
    deploy.add_argument("host")
    deploy.add_argument("--src", metavar="DIR",
                        help="checkout to deploy (default: this host's open check's --src, else this checkout)")
    deploy.add_argument("--on-pi", action="store_true",
                        help=f"copy the working tree to ~/{ON_PI_DIR} on the Pi and run tmsetup.sh there")
    deploy.add_argument("--pr", type=int, help="PR number to show in the log (default: this host's open check's)")
    run = commands.add_parser("run", help="run a command and log it; the command goes after --, and a shell "
                                          "runs it (quote a compound command: -- 'cmd1; cmd2')")
    run.add_argument("host", help="inventory host name, or 'local' for this machine")
    run.add_argument("--host", dest="check_host", metavar="HOST",
                     help="with local: the check to log in and whose --src to run in (needed when two or more are open)")
    check = commands.add_parser("check", help="record a PR check (start, item, status, end, reopen)")
    actions = check.add_subparsers(dest="action", required=True)
    start = actions.add_parser("start", help="open a check on a host, which has at most one open; "
                                             "later run commands on that host are logged in it")
    start.add_argument("--host", required=True, help="inventory host name, or 'local' for off-device checks")
    start.add_argument("--pr", type=int)
    start.add_argument("--title", required=True)
    start.add_argument("--src", metavar="DIR",
                       help="checkout under test, e.g. a worktree of the PR's branch (default: this checkout); "
                            "deploys and local commands in the check use it")
    item = actions.add_parser("item", help="record a checklist item; recording it again replaces its status")
    item.add_argument("text")
    item.add_argument("status", choices=STATUSES, help="'manual' means waiting on the developer")
    item.add_argument("--evidence", nargs="+", default=[], metavar="cmd-NNN", help="commands that show the result")
    item.add_argument("--note", default="")
    status = actions.add_parser("status", help="show the open check's checklist")
    end = actions.add_parser("end", help="close the check and add its row to the log")
    for action in (item, status, end):
        action.add_argument("--host", help="the check's host (needed when two or more checks are open)")
    reopen = actions.add_parser("reopen", help="reopen a closed check, e.g. to record manual results, "
                                               "unless its host has another check open")
    reopen.add_argument("run_dir")
    test = commands.add_parser("test", help="run the device tests and log the results; pytest options go after --")
    test.add_argument("host", nargs="?", default=devlog.INVENTORY_GROUP,
                      help=f"inventory host name, or names separated by commas (default: every host in {devlog.INVENTORY_GROUP})")
    test.add_argument("--disruptive", action="store_true", help="also restart the pod and reboot the Pi")
    test.add_argument("--wipe", metavar="HOST",
                      help="also run the tests that remove everything on the unit (the seal); name the host again")
    show = commands.add_parser("log", help="show the newest rows of the run log")
    show.add_argument("-n", type=int, default=20, help="number of rows (default 20)")
    show.add_argument("--path", action="store_true", help="print the log directory and exit")
    args = parser.parse_args(argv)
    args.extra = extra

    handlers = {"pi-login": cmd_pi_login, "factory": lambda a: FACTORY_ACTIONS[a.action](a),
                "hosts": cmd_hosts, "deploy": cmd_deploy, "run": cmd_run,
                "test": cmd_test, "log": cmd_log,
                "check": lambda a: {"start": check_start, "item": check_item, "status": check_status,
                                    "end": check_end, "reopen": check_reopen}[a.action](a)}
    try:
        return handlers[args.command](args)
    except DevPiError as exc:
        log(f"ERROR: {exc}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
