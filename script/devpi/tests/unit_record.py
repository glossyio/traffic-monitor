"""The record of a unit, for the seal's device test: what is on it, taken before it is used and again after the seal,
and the differences the seal is allowed to leave.

take() walks every place the seal's store list names (the control app's own list, imported from the repo, so a new
entry is recorded without a second list) on the Pi, as root, and records each file's path, type, owner, and mode, and
for most files a SHA-256. It never records a file's content, and never a hash of a picture, a clip, a log, a secret,
the setup code, a saved network, a password file, or an SSH host key: those are recorded by path only. Container
images are recorded by name and id, not by their files, which change at every container start. Beside the files: the
network profiles' names and types, each account with whether it has a working password and an SSH key file, the
enabled units, and a few facts (claimed, the setup code's file, which entered secrets are set). No time is recorded.
"""

import base64
import fnmatch
import json
import shlex
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tm-control" / "backend"))
from tm_control.core.manifest import Manifest  # noqa: E402
from tm_control.core.secrets import ENTERED_SECRETS, THINGSBOARD_ACCESS_TOKEN  # noqa: E402
from tm_control.core.settings import Settings  # noqa: E402
from tm_control.seal.refuse import REGULAR_UIDS  # noqa: E402
from tm_control.seal.stores import HISTORY, NM_STATE, Layout, matches, stores  # noqa: E402

MANIFEST = "/etc/traffic-monitor/manifest.json"
IMAGES = "/var/lib/containers"
TOKEN_LINE = "TM_THINGSBOARD_ACCESS_TOKEN="
NM_FOLDER = "/var/lib/NetworkManager"  # its leases name the phones that joined the hotspot: recorded by path only
CONTROL_CODE = "/usr/local/lib/traffic-monitor"  # the control.code entry: where root's run of the seal writes byte code
# What Node-RED, Frigate, and the control app write again at each start, which a fresh unit and a sealed one both
# have but with other bytes, or which only one of them has. Patterns over the record's paths, with the layout's
# folders as {codedir}, {state_dir}, and so on. Each is named here only after a run on a unit showed it.
# What Frigate and Node-RED write for themselves, found by the seal's bench run: each is different (or not yet
# written) after any start, and none holds a user's data.
RESTART_WRITES: tuple[str, ...] = (
    "{codedir}/frigate/config/.exports",  # Frigate, at its start
    "{codedir}/frigate/config/.vacuum",  # Frigate: when it last tidied its database
    "{codedir}/frigate/config/.search_stats.json",  # Frigate, while it runs: not yet there after a fresh start
    "{codedir}/node-red-tm/data/.config.runtime.json",  # Node-RED's instance id (its credential key is in the env)
)
FIELDS = (("sha256", "its contents"), ("type", "its type"), ("owner", "its owner"), ("mode", "its mode"),
          ("target", "its target"))

# Run on the Pi as root with one argument, the plan as base64 JSON. Prints the record as one JSON line.
PI_RECORD = r"""import base64, grp, hashlib, json, os, pwd, stat, subprocess, sys
plan = json.loads(base64.b64decode(sys.argv[1]))

def under(path, prefixes):
    return any(path == p or path.startswith(p.rstrip("/") + "/") for p in prefixes)

def owner(st):
    try: user = pwd.getpwuid(st.st_uid).pw_name
    except KeyError: user = str(st.st_uid)
    try: group = grp.getgrgid(st.st_gid).gr_name
    except KeyError: group = str(st.st_gid)
    return user + ":" + group

def digest(path):
    h = hashlib.sha256()
    if path == plan["env_file"]:
        with open(path, "rb") as f:
            for line in f:
                if not line.startswith(plan["token_line"].encode()):
                    h.update(line)
        return h.hexdigest()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()

files = {}
def note(path):
    try: st = os.lstat(path)
    except OSError: return
    kind = "link" if stat.S_ISLNK(st.st_mode) else "dir" if stat.S_ISDIR(st.st_mode) else \
        "file" if stat.S_ISREG(st.st_mode) else "other"
    name = os.path.basename(path)
    hashed = kind == "file" and not under(path, plan["paths_only"]) and \
        not (name.startswith("ssh_host_") and name.endswith("_key"))
    sha = None
    if hashed:
        try: sha = digest(path)
        except OSError: sha = "unreadable"
    files[path] = {"type": kind, "sha256": sha, "owner": owner(st), "mode": "%04o" % stat.S_IMODE(st.st_mode)}
    if kind == "link" and not under(path, plan["paths_only"]):
        try: files[path]["target"] = os.readlink(path)
        except OSError: files[path]["target"] = "unreadable"

for top in plan["roots"]:
    note(top)
    if os.path.isdir(top) and not os.path.islink(top):
        for folder, dirs, names in os.walk(top):
            dirs[:] = [d for d in dirs if os.path.join(folder, d) not in plan["skip"]]
            for name in dirs + names:
                note(os.path.join(folder, name))

def lines(argv):
    try: return subprocess.run(argv, capture_output=True, text=True, timeout=120).stdout.splitlines()
    except (OSError, subprocess.SubprocessError): return ["(no answer)"]

images = sorted(set(lines(["podman", "images", "--format", "{{.Repository}}:{{.Tag}}@{{.ID}}"])))
wifi = {}
for line in lines(["nmcli", "-t", "-f", "NAME,TYPE", "connection", "show"]):
    name, _, kind = line.rpartition(":")
    wifi[name.replace("\\:", ":").replace("\\\\", "\\")] = kind
shadow = {}
with open("/etc/shadow") as f:
    for line in f:
        parts = line.split(":")
        if len(parts) > 1:
            shadow[parts[0]] = bool(parts[1]) and not parts[1].startswith(("!", "*"))
accounts = {}
for entry in pwd.getpwall():
    if entry.pw_uid == 0 or 1000 <= entry.pw_uid < 60000:
        keys = any(os.path.lexists(os.path.join(entry.pw_dir, ".ssh", n))
                   for n in ("authorized_keys", "authorized_keys2"))
        accounts[entry.pw_name] = {"password": shadow.get(entry.pw_name, False), "keys": keys}
enabled = sorted(line.split()[0] for line in lines(["systemctl", "list-unit-files", "--state=enabled", "--no-legend",
                                                     "--plain"]) if line.split())
claim = lines(["/usr/local/bin/tm-control", "claim-status"])
secrets = {}
for name in plan["secrets"]:
    try:
        with open(os.path.join(plan["secrets_dir"], name)) as f: secrets[name] = bool(f.read().strip())
    except OSError: secrets[name] = False
facts = {"claimed": claim[:1] == ["claimed"], "code_file": os.path.isfile(plan["setup_code_file"]), "secrets": secrets}
print(json.dumps({"files": files, "images": images, "wifi": wifi, "accounts": accounts, "enabled": enabled,
                  "facts": facts}))
"""


def unit_manifest(host) -> Manifest:
    with host.sudo():
        return Manifest.model_validate(json.loads(host.file(MANIFEST).content_string))


def unit_layout(host) -> Layout:
    """The unit's layout: the device's settings, its manifest's values, and the system account's home."""
    manifest = unit_manifest(host)
    home = host.check_output(f"getent passwd {shlex.quote(manifest.installing_user)} | cut -d: -f6").strip()
    return Layout.of(Settings.from_env({}), manifest, Path(home))


def accounts_in_the_way(passwd_text: str, *, system_user: str, code_owner: str, login: str) -> list[str]:
    """One sentence for each account people log in with (getent passwd's text) that the seal would refuse: any but the
    system account, the code owner, and the test's own login, which it names as the bench login. Names only."""
    found = []
    for line in passwd_text.splitlines():
        fields = line.split(":")
        if len(fields) < 3 or not fields[2].isdigit() or int(fields[2]) not in REGULAR_UIDS:
            continue
        if fields[0] not in (system_user, code_owner, login):
            found.append(f"This unit has the account {fields[0]}, which the seal refuses. Remove it, or install the "
                         "unit again, before the seal's test.")
    return found


def wifi_in_the_way(connection: str, hotspot_profile: str) -> list[str]:
    """A sentence when the Wi-Fi device is on a profile other than the hotspot's (nmcli -g GENERAL.CONNECTION device
    show's text), which the seal refuses. The profile isn't named."""
    if connection.strip() in ("", "--", hotspot_profile):
        return []
    return ["This unit's Wi-Fi is joined to a network, which the seal refuses. Use a network cable or the unit's "
            "hotspot for the seal's test."]


def in_the_way_from_the_record(record: dict, *, system_user: str, hotspot_profile: str, secrets_dir: str) -> list[str]:
    """A sentence for each refusal of the seal that the fresh record shows: another account with a working password,
    no hotspot profile, no stored hotspot password. An empty password reads as none here, so that one stays the
    seal's."""
    found = []
    others = sorted(name for name, account in record["accounts"].items()
                    if account.get("password") and name != system_user)
    if others:
        found.append(f"An account other than the system account has a password that works: {', '.join(others)}, "
                     "which the seal refuses. Lock it with sudo passwd -l <name> before the seal's test.")
    if hotspot_profile not in record["wifi"]:
        found.append("This unit has no hotspot profile, which the seal refuses. Run the installer with -t wifi before "
                     "the seal's test.")
    if f"{secrets_dir}/hotspot_password" not in record["files"]:
        found.append("The hotspot's password isn't stored on this unit, which the seal refuses. Run the installer with "
                     "-t wifi before the seal's test.")
    return found


def _layout_paths(layout: Layout) -> dict:
    return {"codedir": str(layout.codedir), "state_dir": str(layout.state_dir), "secrets_dir": str(layout.secrets_dir),
            "system_home": str(layout.system_home), "boot_dir": str(layout.boot_dir),
            "setup_code_file": str(layout.setup_code_file), "update_dir": str(layout.update_dir)}


def take(host, layout: Layout) -> dict:
    """The record of the unit, read over SSH as root. Never a file's content, and never a hash of a picture, a clip,
    a log, a secret, the setup code, a saved network, or a password file."""
    entries = stores(layout)
    roots = sorted({str(entry.path) for entry in entries} - {IMAGES})
    frigate_storage = layout.codedir / "frigate" / "storage"
    plan = {
        "roots": roots,
        "skip": [IMAGES],
        "paths_only": [str(frigate_storage), str(layout.state_dir / "pictures"), str(layout.state_dir / "handover"),
                       "/var/log", "/run", str(layout.secrets_dir), str(layout.setup_code_file),
                       "/etc/NetworkManager/system-connections", "/etc/shadow", NM_FOLDER],
        "env_file": str(layout.codedir / "node-red-tm" / "node-red-tm.env"),
        "token_line": TOKEN_LINE,
        "secrets": list(ENTERED_SECRETS),
        "secrets_dir": str(layout.secrets_dir),
        "setup_code_file": str(layout.setup_code_file),
    }
    encoded = base64.b64encode(json.dumps(plan).encode()).decode()
    with host.sudo():
        result = host.run(f"python3 -c {shlex.quote(PI_RECORD)} {encoded}")
    if result.rc != 0:
        raise AssertionError(f"taking the unit's record exited {result.rc}: "
                             f"{(result.stderr.strip().splitlines() or ['no message'])[-1]}")
    record = json.loads(result.stdout)
    record["layout"] = _layout_paths(layout)
    return record


def _under(path: str, folder: str) -> bool:
    return path == folder or path.startswith(folder.rstrip("/") + "/")


def _rules(layout: dict):
    home, boot, state, code = layout["system_home"], layout["boot_dir"], layout["state_dir"], layout["codedir"]
    restart = [pattern.format(**layout) for pattern in RESTART_WRITES]

    def any_change(path):
        return (path in (f"{layout['secrets_dir']}/{THINGSBOARD_ACCESS_TOKEN}", layout["setup_code_file"],
                         f"{boot}/user-data", f"{boot}/network-config", "/etc/cloud/cloud-init.disabled")
                or any(path.startswith(prefix) for prefix in ("/var/lib/cloud/", "/var/log/", "/run/"))
                or any(fnmatch.fnmatchcase(path, pattern) for pattern in restart)
                or (path.rpartition("/")[0] == NM_FOLDER and matches(path.rpartition("/")[2], NM_STATE)))

    databases = {f"{state}/state.sqlite", f"{code}/node-red-tm/db/tmdb.sqlite", f"{code}/frigate/config/frigate.db"}
    def byte_code(path, entry):
        """Python's caches of code the installer put there: root's run of the seal writes them in the control app's
        root-owned code folder, where its own service can't, so a first install has none. Found by a Hailo run. Only
        there, only a __pycache__ folder or a .pyc file in one, and never a link."""
        if not _under(path, CONTROL_CODE):
            return False
        folder, _, name = path.rpartition("/")
        if name == "__pycache__":
            return entry.get("type") == "dir"
        return folder.rpartition("/")[2] == "__pycache__" and name.endswith(".pyc") and entry.get("type") == "file"

    def appears(path, entry):
        """What the sealed unit may have that the fresh one didn't: the run lock the seal takes (a remote install
        takes none), the empty preview folders Frigate makes while it runs, never a file in them, and Python's byte
        code in the control app's code folder."""
        return (path == f"{layout['update_dir']}/lock" or byte_code(path, entry)
                or (entry.get("type") == "dir" and _under(path, f"{code}/frigate/storage/clips/previews")))

    def gone(path):
        parent, name = path.rpartition("/")[::2]
        return (any(_under(path, f"{home}/{trace}") for trace in (".tmsetup", ".ansible"))
                or (parent == home and (fnmatch.fnmatchcase(name, "tmsetup-*.log") or name in HISTORY))
                or _under(path, "/root/.ansible") or path == "/root/.bash_history")

    # SQLite's files beside a database (a write-ahead log, its shared memory, a rollback journal) come and go with its
    # writes, so either record can have them, as a file, with any bytes; found by the run from a first install. Only the
    # control app and seal-facts open state.sqlite, both as its owner, so its companions must have its owner too
    companions = {f"{database}{suffix}": database for database in databases for suffix in ("-wal", "-shm", "-journal")}

    def companion_in_one(path, entry, record):
        if entry.get("type") != "file":
            return False
        database = companions[path]
        return database != f"{state}/state.sqlite" or entry.get("owner") == record.get(database, {}).get("owner")

    return any_change, databases, gone, appears, companions, companion_in_one


def _sets(kind: str, fresh: set, sealed: set, word: str = "is") -> list[str]:
    found = [f"The {kind} {name} {word} on the sealed unit but wasn't on the fresh one."
             for name in sorted(sealed - fresh)]
    gone = "was enabled on the fresh unit but isn't on the sealed one." if word == "is enabled" else \
        "was on the fresh unit but is gone from the sealed one."
    return found + [f"The {kind} {name} {gone}" for name in sorted(fresh - sealed)]


def differences(fresh: dict, sealed: dict) -> list[str]:
    """One sentence for each difference the seal isn't allowed to leave, naming a path or a name, never content."""
    any_change, databases, gone, appears, companions, companion_in_one = _rules(fresh["layout"])
    found = []
    before, after = fresh["files"], sealed["files"]
    for path in sorted(set(before) | set(after)):
        if any_change(path):
            continue
        if path in companions and (path in before) != (path in after):
            record = before if path in before else after
            if companion_in_one(path, record[path], record):
                continue
        if path not in after:
            if not gone(path):
                found.append(f"{path} was on the fresh unit but is gone from the sealed one.")
        elif path not in before:
            if not appears(path, after[path]):
                found.append(f"{path} is on the sealed unit but wasn't on the fresh one.")
        else:
            fields = [words for key, words in FIELDS if before[path].get(key) != after[path].get(key)
                      and not (key == "sha256" and (path in databases or path in companions))]
            if fields:
                found.append(f"{path} changed: {', '.join(fields)}.")
    found += _sets("image", set(fresh["images"]), set(sealed["images"]))
    found += _sets("network profile", set(fresh["wifi"]), set(sealed["wifi"]))
    found += [f"The network profile {name} changed: its type."
              for name in sorted(set(fresh["wifi"]) & set(sealed["wifi"])) if fresh["wifi"][name] != sealed["wifi"][name]]
    found += _sets("account", set(fresh["accounts"]), set(sealed["accounts"]))
    for name in sorted(set(fresh["accounts"]) & set(sealed["accounts"])):
        was, now = fresh["accounts"][name], sealed["accounts"][name]
        what = [words for key, words in (("password", "a working password"), ("keys", "a key file"))
                if was.get(key) != now.get(key)]
        if what:
            found.append(f"The account {name} changed: {', '.join(what)}.")
    found += _sets("unit", set(fresh["enabled"]), set(sealed["enabled"]), "is enabled")
    was, now = fresh["facts"], sealed["facts"]
    for key in ("claimed", "code_file"):
        if was.get(key) != now.get(key):
            found.append(f"The fact {key} changed: {was.get(key)}, then {now.get(key)}.")
    for name in sorted(set(was.get("secrets", {})) | set(now.get("secrets", {}))):
        if name != THINGSBOARD_ACCESS_TOKEN and was["secrets"].get(name) != now["secrets"].get(name):
            found.append(f"The fact secret {name} changed: {was['secrets'].get(name)}, "
                         f"then {now['secrets'].get(name)}.")
    return found
