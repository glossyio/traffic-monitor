"""The seal's list of stores against the rest of the repo: the control app's settings, the folders the containers mount,
the folders the installer makes, the secret lists, and the copies the installer keeps. A new place the software keeps
data, with no entry in the list, fails one of these."""

import dataclasses
import fnmatch
import json
import re
import sys
from pathlib import Path

from tmsetup_render import REPO, ROLE, load_role_yaml

sys.path.insert(0, str(REPO / "tm-control" / "backend"))

# These need tm-control/backend on sys.path.
from tm_control.app import create_app  # noqa: E402
from tm_control.core import jobs  # noqa: E402
from tm_control.core.manifest import Manifest  # noqa: E402
from tm_control.core.secrets import DEVICE_SECRETS, ENTERED_SECRETS, HOTSPOT_PASSWORD, THINGSBOARD_ACCESS_TOKEN  # noqa: E402
from tm_control.core.settings import Settings  # noqa: E402
from tm_control.seal.stores import REMOVE, FRIGATE_COPY, NODE_RED_COPY, NODE_RED_DATA_KEEP, Layout, speaks_for, stores  # noqa: E402

MANIFEST = Manifest.model_validate(
    json.loads((REPO / "tm-control" / "backend" / "tests" / "fixtures" / "manifest.json").read_text()))
LAYOUT = Layout.of(Settings.from_env({}), MANIFEST, Path("/home/owner"))
STORES = stores(LAYOUT)
STATIC_DATA_FILES = "TMSetup - Node-RED-TM Setup - Copy relevant static files for node red deployment"
ROLE_VARS = {**load_role_yaml("defaults/main.yml"), **load_role_yaml("vars/main.yml")}

# Folders the installer makes whose path the role's variables alone don't give, each with why it needs no entry
RUN_TIME_FOLDERS = {
    "{{ tmsetup_update_work_dir }}/build/frigate-tm": "inside the update folder, which tm-update passes",
    "{{ tmsetup_update_work_dir }}/build/node-red-tm": "inside the update folder, which tm-update passes",
    "{{ tmsetup_update_work_dir }}/build/node-red-tm/data": "inside the update folder, which tm-update passes",
    "{{ tmsetup_update_work_dir }}/build/revproxy": "inside the update folder, which tm-update passes",
    "{{ tmsetup_update_work_dir }}/build/revproxy/ui": "inside the update folder, which tm-update passes",
    "{{ tmsetup_update_stage_dir }}": "inside the update folder, which tm-update passes",
    "{{ tmsetup_update_stage_dir }}/wheels": "inside the update folder, which tm-update passes",
    "{{ tmsetup_update_stage_dir }}/coral": "inside the update folder, which tm-update passes",
    '{{ tmsetup_revproxy_check_dir_register["path"] }}/{{ item }}': "a throwaway folder for nginx -t, removed at once",
}


def rendered(value):
    """A role value with every variable of vars/main.yml and defaults/main.yml filled in, however deep."""
    for _ in range(10):
        if "{{" not in value:
            return value
        value = re.sub(r"\{\{\s*(\w+)\s*\}\}", lambda match: str(ROLE_VARS[match.group(1)]), value)
    raise AssertionError(value)


def renders_from_the_role(value):
    names = re.findall(r"\{\{\s*([^}]*?)\s*\}\}", value)
    return all(re.fullmatch(r"\w+", name) and ROLE_VARS.get(name) not in (None, "") for name in names)


def test_every_settings_path_has_an_entry():
    settings = Settings.from_env({})
    for field in dataclasses.fields(settings):
        value = getattr(settings, field.name)
        if not isinstance(value, Path) or field.name == "eula_path":  # the license text: a file of the code
            continue
        assert speaks_for(value, STORES) is not None, field.name


def _unit_lines(prefix):
    """The host side of each line that starts with prefix in the four *.container.j2 units, rendered."""
    paths = []
    for unit in sorted((REPO / "container").glob("*/*.container.j2")):
        for line in unit.read_text().splitlines():
            if not line.startswith(prefix):
                continue
            value = line[len(prefix):].removeprefix("-")
            if "{{ mount['path'] }}" in value:
                values = [value.replace("{{ mount['path'] }}", mount["path"])
                          for mount in ROLE_VARS["tmsetup_revproxy_config_mounts"]]
            else:
                values = [value]
            paths += [rendered(item.split(":", 1)[0]) for item in values]
    return paths


def test_every_folder_a_container_mounts_has_an_entry():
    paths = _unit_lines("Volume=") + _unit_lines("EnvironmentFile=")
    assert "/opt/traffic-monitor/frigate/storage" in paths
    for path in paths:
        assert speaks_for(Path(path), STORES) is not None, path


def _directory_tasks():
    for task_file in sorted((ROLE / "tasks").glob("*.yml")):
        todo = list(load_role_yaml(f"tasks/{task_file.name}") or [])
        while todo:
            task = todo.pop()
            for key in ("block", "rescue", "always"):
                todo += task.get(key) or []
            module = task.get("ansible.builtin.file")
            if isinstance(module, dict) and module.get("state") == "directory":
                yield task, module


def test_every_folder_the_installer_makes_has_an_entry():
    seen = 0
    for task, module in _directory_tasks():
        items = task.get("loop") or [None]
        for item in items:
            path = module["path"]
            if item is not None:
                item_path = item["path"] if isinstance(item, dict) else item
                path = path.replace("{{ item['path'] }}", item_path).replace('{{ item["path"] }}', item_path)
                if path == module["path"]:
                    path = path.replace("{{ item }}", item_path)
            if not renders_from_the_role(path):
                assert path in RUN_TIME_FOLDERS or module["path"] in RUN_TIME_FOLDERS, (task["name"], path)
                continue
            seen += 1
            assert speaks_for(Path(rendered(path)), STORES) is not None, (task["name"], path)
    assert seen > 20


FILE_MODULES = ("ansible.builtin.copy", "ansible.builtin.template", "ansible.builtin.get_url")
# Entries that may remove a file an install task writes, and why.
REMOVED_ON_PURPOSE = {"code.tmp": "the installer's scratch folder: what it writes there is used during the install"}


def _file_tasks():
    for task_file in sorted((ROLE / "tasks").glob("*.yml")):
        todo = list(load_role_yaml(f"tasks/{task_file.name}") or [])
        while todo:
            task = todo.pop()
            for key in ("block", "rescue", "always"):
                todo += task.get(key) or []
            for name in FILE_MODULES:
                module = task.get(name)
                if isinstance(module, dict) and isinstance(module.get("dest"), str):
                    yield task, module["dest"]


def _removed_by_the_seal(path):
    entry = speaks_for(path, STORES)
    if entry is None or entry.mark != REMOVE:
        return None
    if entry.path == path:
        return entry
    inside = path.relative_to(entry.path).parts[0]
    if inside in entry.keep or (entry.only and not any(fnmatch.fnmatch(inside, pattern) for pattern in entry.only)):
        return None
    return entry


def test_the_seal_removes_no_file_the_installer_writes():
    """A file an install task writes (a model's labels, a unit, a setting) is what a fresh install holds: the seal
    keeps or resets it, never removes it, so a folder the seal empties lists it in its keep-list."""
    seen = 0
    for task, dest in _file_tasks():
        if not renders_from_the_role(dest):
            continue
        seen += 1
        entry = _removed_by_the_seal(Path(rendered(dest)))
        assert entry is None or entry.key in REMOVED_ON_PURPOSE, (task["name"], dest, entry.key)
    assert seen > 40


def test_every_secret_has_an_entry_and_no_entry_names_another():
    keys = {entry.key: entry for entry in STORES}
    assert {key for key in keys if key.startswith("secret.")} == {
        "secret." + name for name in (*DEVICE_SECRETS, HOTSPOT_PASSWORD)}
    assert {key.removeprefix("secret.") for key, entry in keys.items() if entry.empty} == (
        set(ENTERED_SECRETS) - {THINGSBOARD_ACCESS_TOKEN})
    for key, entry in keys.items():
        if key.startswith("secret."):
            assert entry.path == LAYOUT.secrets_dir / key.removeprefix("secret.")


def test_the_seal_leaves_in_node_reds_data_what_the_installer_puts_there():
    [static] = [task for task in load_role_yaml("tasks/node-red-tm_setup.yml")
                if task["name"] == STATIC_DATA_FILES]
    names = {Path(item).name for item in static["loop"]}
    assert all(item.startswith("node-red-tm/data/") for item in static["loop"])
    assert set(NODE_RED_DATA_KEEP) - {"node_modules"} == names | {"flows.json"}


def test_the_seal_reads_the_copies_the_installer_keeps():
    names = set()
    for task_file in ("tasks/frigate_setup.yml", "tasks/node-red-tm_setup.yml"):
        for task in load_role_yaml(task_file):
            if "as-installed copy" in task["name"]:
                names.add(Path(task["ansible.builtin.copy"]["dest"]).name)
    assert names == {FRIGATE_COPY, NODE_RED_COPY}
    assert Path(rendered(ROLE_VARS["tmsetup_as_installed_dir"])) == Settings.from_env({}).as_installed_dir


def test_nothing_lets_the_control_app_start_the_seal(tmp_path, monkeypatch):
    polkit = ROLE_VARS["tmsetup_tm_control_polkit"]
    units = [*polkit["units"], *polkit.get("start_only_units", [])]
    assert not [unit for unit in units if "seal" in unit]
    assert not [name for name in jobs.JOB_NAMES if "seal" in name]
    monkeypatch.chdir(tmp_path)
    app = create_app(Settings.from_env({"TM_CONTROL_FAKE": "1"}))
    assert not [route.path for route in app.routes if "seal" in getattr(route, "path", "")]


def test_the_seal_waits_for_the_units_an_update_waits_for():
    sys.path.insert(0, str(REPO / "script"))
    from tm_update import health

    from tm_control.seal import command

    assert command.APP_UNITS == health.UNITS


def test_the_seal_asks_the_port_the_installer_gives_the_service():
    assert Settings.from_env({}).port == int(load_role_yaml("vars/main.yml")["tmsetup_tm_control_port"])
