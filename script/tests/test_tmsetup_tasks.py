"""Checks on the tmsetup role's task and handler files that guard against upgrade mistakes."""

import base64
import os
import re
import subprocess
import sys
from pathlib import Path

import jinja2
import pytest
from required_tools import needs
from tmsetup_render import REPO, ROLE, _environment, evaluate, load_role_yaml

# Every tag whose run renders the pod, revproxy, the broker login, tm-control, or Frigate's credentials. nginx's
# auth snippets need tm-control, so a single-tag run of any of them must install and start all of these.
EDGE_TAGS = {"podman", "frigate", "node-red-tm", "go2rtc", "revproxy", "tm-control"}


HANDOVER_TASK_NODE_RED = "TMSetup - Node-RED-TM Setup - Create the hand-over folder for a download's pictures"
HANDOVER_TASK_TM_CONTROL = "TMSetup - tm-control Service - Create the hand-over folder for a download's pictures"
HANDOVER_FILE = {
    "path": "{{ tmsetup_tm_control_handover_dir }}", "state": "directory",
    "owner": "{{ tmsetup_codeowner }}", "group": "{{ tmsetup_codegroup }}", "mode": "0700",
}


def test_revproxy_restarts_after_the_pod_so_port_80_is_free():
    names = [handler["name"] for handler in load_role_yaml("handlers/main.yml")]
    assert names.index("Restart revproxy.service") > names.index("Restart traffic-monitor.service")


def test_start_services_starts_the_reverse_proxy_after_the_pod():
    start = next(
        task for task in load_role_yaml("tasks/start_services.yml")
        if task["name"] == "TMSetup - Start Services - Start and enable traffic-monitor services"
    )
    assert start["loop"].index("revproxy.service") > start["loop"].index("traffic-monitor.service")


def test_the_update_folder_is_made_before_the_revproxys_unit():
    """The unit bind-mounts the update folder, and Podman won't start a container whose source is missing: a device
    that never ran an update, or a local install, has none."""
    tasks = load_role_yaml("tasks/revproxy_setup.yml")
    names = [task["name"] for task in tasks]
    (folder,) = [task for task in tasks if task["name"] == "TMSetup - revproxy Setup - Create the update folder"]
    (quadlets,) = [i for i, task in enumerate(tasks)
                   if str(task.get("ansible.builtin.template", {}).get("dest", "")).startswith("/etc/containers/systemd/")]
    assert names.index(folder["name"]) < quadlets
    assert folder["become"] is True
    assert folder["ansible.builtin.file"] == {
        "path": "{{ tmsetup_update_dir }}", "state": "directory", "owner": "root", "group": "root", "mode": "0755",
    }


def test_the_handover_folder_is_made_before_node_reds_unit():
    """Node-RED's unit bind-mounts the folder that the control app fills with a download's pictures, and Podman won't
    start a container whose source is missing. With -t node-red-tm alone the control app's tasks don't run, so this
    file makes it too."""
    tasks = load_role_yaml("tasks/node-red-tm_setup.yml")
    names = [task["name"] for task in tasks]
    (folder,) = [task for task in tasks if task["name"] == HANDOVER_TASK_NODE_RED]
    (quadlets,) = [i for i, task in enumerate(tasks)
                   if str(task.get("ansible.builtin.template", {}).get("dest", "")).startswith("/etc/containers/systemd/")]
    assert names.index(folder["name"]) < quadlets
    assert folder["become"] is True
    assert folder["ansible.builtin.file"] == HANDOVER_FILE


def test_the_control_apps_tasks_make_the_handover_folder_too():
    tasks = load_role_yaml("tasks/tm-control_service.yml")
    names = [task["name"] for task in tasks]
    (folder,) = [task for task in tasks if task["name"] == HANDOVER_TASK_TM_CONTROL]
    assert names.index(folder["name"]) == names.index("TMSetup - tm-control Service - Create the state directory") + 1
    assert folder["become"] is True
    assert folder["ansible.builtin.file"] == HANDOVER_FILE


def test_node_reds_start_step_is_installed_under_its_tag_before_its_unit():
    """Node-RED's unit runs tm-node-red-devices from the root-owned folder, so -t node-red-tm alone must put it there
    before the unit is written, in update mode too."""
    imports = [(index, task) for index, task in enumerate(load_role_yaml("tasks/main.yml"))
               if "ansible.builtin.import_tasks" in task]
    by_file = {task["ansible.builtin.import_tasks"]["file"]: (index, task) for index, task in imports}
    scripts_at, scripts = by_file["tm-control_setup.yml"]
    assert "node-red-tm" in scripts["tags"] and scripts_at < by_file["node-red-tm_setup.yml"][0]
    [copy] = [task for task in load_role_yaml("tasks/tm-control_setup.yml")
              if task["name"] == "TMSetup - tm-control Setup - Copy the job scripts"]
    assert "tm-node-red-devices" in copy["loop"] and "when" not in copy
    assert (REPO / "tm-control" / "jobs" / "tm-node-red-devices").is_file()


def secrets_tasks():
    return {task["name"]: task for task in load_role_yaml("tasks/secrets.yml")}


def test_every_task_that_touches_secret_values_hides_its_output():
    for name, task in secrets_tasks().items():
        if name != "TMSetup - Secrets - Create secrets directory":
            assert task.get("no_log") is True, name


def test_existing_secrets_are_never_regenerated():
    generate = secrets_tasks()["TMSetup - Secrets - Generate missing secrets"]["ansible.builtin.copy"]
    assert generate["force"] is False


def test_secrets_are_readable_only_by_root_and_the_code_owner():
    tasks = secrets_tasks()
    directory = tasks["TMSetup - Secrets - Create secrets directory"]["ansible.builtin.file"]
    generate = tasks["TMSetup - Secrets - Generate missing secrets"]["ansible.builtin.copy"]
    assert (directory["owner"], directory["group"], directory["mode"]) == ("root", "{{ tmsetup_codegroup }}", "0750")
    assert (generate["owner"], generate["group"], generate["mode"]) == ("root", "{{ tmsetup_codegroup }}", "0640")


def test_entered_secrets_start_empty_and_are_never_regenerated():
    """A person types these in on the Device page; tmsetup only makes sure each file exists, and an empty file
    means "not set"."""
    task = secrets_tasks()["TMSetup - Secrets - Create missing entered secrets as empty files"]
    create = task["ansible.builtin.copy"]
    assert create["content"] == ""
    assert create["force"] is False
    assert (create["owner"], create["group"], create["mode"]) == ("root", "{{ tmsetup_codegroup }}", "0640")
    assert create["dest"] == "{{ tmsetup_secrets_dir }}/{{ item }}"
    assert task["loop"] == "{{ tmsetup_entered_secret_names }}"
    assert task["no_log"] is True
    assert task["become"] is True
    names = list(secrets_tasks())
    assert names.index("TMSetup - Secrets - Generate missing secrets") < names.index(task["name"])
    assert names.index(task["name"]) < names.index("TMSetup - Secrets - Read secrets")


def test_both_secret_lists_are_read_into_one_fact():
    tasks = secrets_tasks()
    combined = "tmsetup_secret_names + tmsetup_entered_secret_names"
    assert tasks["TMSetup - Secrets - Read secrets"]["loop"] == "{{ " + combined + " }}"
    fact = tasks["TMSetup - Secrets - Set secrets fact"]["ansible.builtin.set_fact"]["tmsetup_secrets"]
    assert f"dict(({combined}) | zip(" in fact
    slurped = {"results": [{"content": "c2VjcmV0LXZhbHVlCg=="}, {"content": ""}]}
    assert evaluate(fact, tmsetup_secret_names=["generated"], tmsetup_entered_secret_names=["entered"],
                    tmsetup_secrets_slurp_register=slurped) == {"generated": "secret-value", "entered": ""}


def test_the_installer_takes_no_secret_value():
    """Entered secrets come from the Device page or the root-owned file, never from an installer variable."""
    defaults = load_role_yaml("defaults/main.yml")
    role_vars = load_role_yaml("vars/main.yml")
    assert "tmsetup_thingsboard_api_key" not in defaults
    for key in [*defaults, *role_vars]:
        assert not key.endswith(("_api_key", "_access_token")), key
    templates = [*(REPO / "container").rglob("*.j2"), *(ROLE / "templates").rglob("*.j2")]
    assert templates
    for template in templates:
        assert "tmsetup_thingsboard_api_key" not in template.read_text(), template


@pytest.mark.parametrize("task_file, key, secret, handler", [
    ("tasks/node-red-tm_setup.yml", "TM_THINGSBOARD_ACCESS_TOKEN", "thingsboard_access_token",
     "Restart node-red-tm.service"),
    ("tasks/node-red-tm_setup.yml", "TM_PLATE_RECOGNIZER_TOKEN", "plate_recognizer_token",
     "Restart node-red-tm.service"),
    ("tasks/plate-recognizer_setup.yml", "TOKEN", "plate_recognizer_token", "Restart plate-recognizer.service"),
    ("tasks/plate-recognizer_setup.yml", "LICENSE_KEY", "plate_recognizer_license_key",
     "Restart plate-recognizer.service"),
])
def test_entered_secret_env_lines_are_written_on_every_run(task_file, key, secret, handler):
    """Like TM_INTERNAL_TOKEN: an existing env file isn't rewritten without -f, so each entered secret's line goes
    in on every run, from the secrets directory."""
    assert secret in load_role_yaml("vars/main.yml")["tmsetup_entered_secret_names"]
    tasks = load_role_yaml(task_file)
    names = [task["name"] for task in tasks]
    (line,) = [task for task in tasks if task.get("ansible.builtin.lineinfile", {}).get("regexp") == f"^{key}="]
    (template,) = [task for task in tasks
                   if str(task.get("ansible.builtin.template", {}).get("dest", "")).endswith(".env")
                   or "node-red-tm.env" in task.get("loop", [])]
    (stat,) = [task for task in tasks
               if str(task.get("ansible.builtin.stat", {}).get("path", "")).endswith(".env")]
    env_path = stat["ansible.builtin.stat"]["path"]
    assert line["when"] == f"{stat['register']}.stat.exists"
    assert line["no_log"] is True
    assert line["become"] is True
    assert line["notify"] == handler
    assert line["ansible.builtin.lineinfile"]["path"] == env_path
    assert line["ansible.builtin.lineinfile"]["line"] == f"{key}={{{{ tmsetup_secrets['{secret}'] }}}}"
    assert "loop" not in line and "tags" not in line
    (quadlets,) = [i for i, task in enumerate(tasks)
                   if str(task.get("ansible.builtin.template", {}).get("dest", "")).startswith("/etc/containers/systemd/")]
    assert names.index(template["name"]) < names.index(stat["name"]) < names.index(line["name"]) < quadlets


def test_secrets_are_read_on_every_run():
    main = load_role_yaml("tasks/main.yml")
    names = [task["name"] for task in main]
    secrets = main[names.index("TMSetup - Main - Generate and read device secrets")]
    assert secrets["tags"] == ["always"]
    assert names.index("TMSetup - Main - Generate and read device secrets") == names.index("TMSetup - Main - Setup base") + 1


def test_tm_control_code_lives_outside_the_code_owners_directory():
    tm_control_dir = load_role_yaml("vars/main.yml")["tmsetup_tm_control_dir"]
    assert tm_control_dir.startswith("/usr/local/")
    assert not tm_control_dir.startswith(load_role_yaml("defaults/main.yml")["tmsetup_codedir"])


def test_tm_control_files_are_root_owned():
    for task in load_role_yaml("tasks/tm-control_setup.yml"):
        for module in ("ansible.builtin.file", "ansible.builtin.copy", "ansible.builtin.template"):
            if module in task and task[module].get("state") != "absent":  # a removed file has no owner
                assert task[module]["owner"] == "root", task["name"]


def test_frigate_and_tm_control_tags_install_tm_control_before_frigate():
    main = load_role_yaml("tasks/main.yml")
    names = [task["name"] for task in main]
    tm_control = main[names.index("TMSetup - Main - Setup tm-control command line")]
    assert set(tm_control["tags"]) == EDGE_TAGS
    assert names.index("TMSetup - Main - Setup tm-control command line") < names.index("TMSetup - Main - Setup Frigate")


def test_go2rtc_tag_gives_frigate_the_rtsp_login():
    """-t go2rtc turns on go2rtc's RTSP login, so the same run must hand it to Frigate."""
    main = load_role_yaml("tasks/main.yml")
    names = [task["name"] for task in main]
    credentials = main[names.index("TMSetup - Main - Give Frigate the go2rtc RTSP login")]
    assert set(credentials["tags"]) == EDGE_TAGS
    assert credentials["ansible.builtin.import_tasks"]["file"] == "frigate_credentials.yml"
    assert names.index("TMSetup - Main - Give Frigate the go2rtc RTSP login") == (
        names.index("TMSetup - Main - Setup Frigate") + 1
    )
    assert names.index("TMSetup - Main - Setup tm-control command line") < (
        names.index("TMSetup - Main - Give Frigate the go2rtc RTSP login")
    )


def frigate_tasks():
    return {task["name"]: task for task in load_role_yaml("tasks/frigate_setup.yml")}


def frigate_credentials_tasks():
    return {task["name"]: task for task in load_role_yaml("tasks/frigate_credentials.yml")}


FRIGATE_ENV_LINES = "TMSetup - Frigate Credentials - Add the go2rtc RTSP login, the proxy secret, and the Frigate+ key to frigate.env"


def test_frigate_credentials_skip_files_a_device_does_not_have_yet():
    """Under -t go2rtc alone, Frigate may not be installed yet."""
    tasks = frigate_credentials_tasks()
    names = list(tasks)
    stat = tasks["TMSetup - Frigate Credentials - Check for Frigate's settings files"]
    assert names[0] == "TMSetup - Frigate Credentials - Check for Frigate's settings files"
    assert stat["register"] == "tmsetup_frigate_settings_stat_register"
    assert stat["loop"] == [
        "{{ tmsetup_codedir }}/frigate/frigate.env",
        "{{ tmsetup_codedir }}/frigate/config/config.yml",
    ]
    env = tasks[FRIGATE_ENV_LINES]
    migrate = tasks["TMSetup - Frigate Credentials - Update Frigate config from older installs"]
    assert env["when"] == "tmsetup_frigate_settings_stat_register.results[0].stat.exists"
    assert migrate["when"] == "tmsetup_frigate_settings_stat_register.results[1].stat.exists"


def test_existing_frigate_env_gets_both_credentials_without_printing_them():
    task = frigate_credentials_tasks()[FRIGATE_ENV_LINES]
    assert task["no_log"] is True
    assert [item["key"] for item in task["loop"]][:2] == ["FRIGATE_GO2RTC_RTSP_USER", "FRIGATE_GO2RTC_RTSP_PASSWORD"]


def test_existing_frigate_env_gets_the_proxy_secret_without_printing_it():
    """-t frigate, -t revproxy, or any edge tag on a device whose frigate.env predates proxy auth (Review Focus 2)."""
    task = frigate_credentials_tasks()[FRIGATE_ENV_LINES]
    assert task["no_log"] is True
    item = next(item for item in task["loop"] if item["key"] == "FRIGATE_PROXY_AUTH_SECRET")
    assert item["value"] == "{{ tmsetup_secrets['frigate_proxy_secret'] }}"
    assert task["notify"] == "Restart frigate.service"


def test_existing_frigate_env_gets_the_frigate_plus_key_without_printing_it():
    """frigate.env isn't overwritten without -f, so every run writes the key set on the Device page into its line,
    and an empty secret blanks it. Entered Secrets has moved a typed key to the secrets file first."""
    task = frigate_credentials_tasks()[FRIGATE_ENV_LINES]
    assert task["no_log"] is True
    assert task["loop"][3] == {"key": "PLUS_API_KEY", "value": "{{ tmsetup_secrets['frigate_plus_api_key'] }}"}
    assert len(task["loop"]) == 4
    assert task["notify"] == "Restart frigate.service"


def test_frigate_config_update_counts_added_settings_as_a_change():
    """migrate prints "updated ..." for the camera inputs and "added proxy auth settings" alone when only those change.

    The line starts with the config's path, so a code dir whose name holds "added" or "updated" must not count.
    """
    task = frigate_credentials_tasks()["TMSetup - Frigate Credentials - Update Frigate config from older installs"]
    changed_when = task["changed_when"]
    for stdout, changed in [
        ("tm-control migrate: /c.yml: up to date", False),
        ("tm-control migrate: /srv/added-updated/c.yml: up to date", False),
        ("tm-control migrate: /c.yml: updated 1 camera input(s), added proxy auth settings (backup: /b)", True),
        ("tm-control migrate: /c.yml: added proxy auth settings (backup: /b)", True),
        ("tm-control migrate: /c.yml: updated 1 camera input(s) (backup: /b)", True),
    ]:
        assert evaluate("{{ %s }}" % changed_when, tmsetup_frigate_migrate_register={"stdout": stdout}) is changed


def test_frigate_env_template_hides_its_diff():
    """frigate.env.j2 renders the go2rtc RTSP password, and a -f run with -a diff would print it into ~/tmsetup-*.log."""
    task = frigate_tasks()["TMSetup - Frigate Setup - Create Frigate container configuration files"]
    assert task["diff"] is False


FRIGATE_TEMPLATE = "TMSetup - Frigate Setup - Create Frigate container configuration files"
MODEL_START = "TMSetup - Frigate Setup - Start with no model section to keep"
MODEL_STAT = "TMSetup - Frigate Setup - Check for an existing Frigate config"
MODEL_SLURP = "TMSetup - Frigate Setup - Read the model section -f keeps"
MODEL_BLOCK = "TMSetup - Frigate Setup - Carry the model section over -f"
MODEL_KEEP = "TMSetup - Frigate Setup - Keep the device's model section across -f"
FORCE = "tmsetup_force_configs | bool"
CORAL_FILE = load_role_yaml("vars/main.yml")["tmsetup_frigate_coral_model_file"]


def conditions(task):
    when = task.get("when", [])
    return when if isinstance(when, list) else [when]


def model_keep_task():
    return {task["name"]: task for task in frigate_tasks()[MODEL_BLOCK]["block"]}[MODEL_KEEP]


def kept_model(config_text):
    """Run the carry-over task's expression on a slurped config.yml, as Ansible would."""
    task = model_keep_task()
    slurped = {"content": base64.b64encode(config_text.encode()).decode()}
    (name, value), = task["vars"].items()
    current = evaluate(value, tmsetup_frigate_config_slurp_register=slurped)
    return evaluate(task["ansible.builtin.set_fact"]["tmsetup_frigate_model_keep"],
                    **{name: current, "tmsetup_frigate_coral_model_file": CORAL_FILE})


def test_the_model_section_is_read_only_under_force():
    """A plain run reads nothing: an operator's edit through Frigate's editor stays as it is (review focus 5)."""
    tasks = frigate_tasks()
    names = list(tasks)
    order = [MODEL_START, MODEL_STAT, MODEL_SLURP, MODEL_BLOCK]
    assert [names.index(name) for name in order] == sorted(names.index(name) for name in order)
    assert names.index(MODEL_BLOCK) < names.index(FRIGATE_TEMPLATE)

    start = tasks[MODEL_START]
    assert "when" not in start
    assert start["ansible.builtin.set_fact"] == {"tmsetup_frigate_model_keep": {}}

    stat = tasks[MODEL_STAT]
    assert conditions(stat) == [FORCE]
    assert stat["become"] is True
    assert stat["ansible.builtin.stat"] == {"path": "{{ tmsetup_codedir }}/frigate/config/config.yml", "get_checksum": False}
    assert stat["register"] == "tmsetup_frigate_config_stat_register"

    slurp = tasks[MODEL_SLURP]
    exists = "tmsetup_frigate_config_stat_register.stat.exists"
    assert conditions(slurp) == [FORCE, exists]  # in this order: the stat is skipped without -f
    assert slurp["become"] is True
    assert slurp["no_log"] is True
    assert slurp["ansible.builtin.slurp"] == {"src": "{{ tmsetup_codedir }}/frigate/config/config.yml"}
    assert slurp["register"] == "tmsetup_frigate_config_slurp_register"

    block = tasks[MODEL_BLOCK]
    assert conditions(block) == [FORCE, exists]
    assert model_keep_task()["no_log"] is True


@pytest.mark.parametrize("path", ["plus://abc", "/config/model_cache/mine.tflite"])
def test_a_chosen_model_section_is_kept(path):
    text = f"detectors:\n  coral:\n    type: edgetpu\nmodel:\n  path: {path}\n  width: 320\ncameras: {{}}\n"
    assert kept_model(text) == {"path": path, "width": 320}


def test_the_installers_own_model_section_is_not_carried():
    """After a hardware change, -t detectors -t frigate -f must re-render the detector default (review focus 2)."""
    text = f"model:\n  model_type: yolo-generic\n  path: /config/model_cache/{CORAL_FILE}\n"
    assert kept_model(text) == {}


@pytest.mark.parametrize("text", [
    "model:\n  width: 320\n",
    "model: plus://abc\n",
    "cameras: {}\n",
    "model:\n  path: ''\n",
    "model:\n  path:\n",
    "model:\n  path: 7\n",
    "model:\n",
    "",
    "- model\n",
    "just text\n",
    "model:\n  labelmap:\n    5: car\n",
    "model:\n  model_type: yolo-generic\n  width: 320\n  height: 320\n  labelmap_path: /labelmap/coco-80.txt\n",
])
def test_a_model_section_without_a_path_or_not_a_mapping_is_not_carried(text):
    assert kept_model(text) == {}


def test_an_unparseable_frigate_config_keeps_the_templates_section():
    """The run that replaces a broken config.yml mustn't stop on it, and the message quotes nothing from it."""
    block = frigate_tasks()[MODEL_BLOCK]
    (keep, debug) = block["rescue"]
    assert keep["ansible.builtin.set_fact"] == {"tmsetup_frigate_model_keep": {}}
    msg = debug["ansible.builtin.debug"]["msg"]
    assert "{{" not in msg
    assert "YAML" in msg
    with pytest.raises(Exception):
        kept_model("model: [unclosed\n")


def test_the_coral_model_file_is_one_variable():
    downloads = frigate_tasks()["TMSetup - Frigate Setup - Coral TPU model - Download the open source yolov9 model"]
    get_url = downloads["ansible.builtin.get_url"]
    assert get_url["dest"] == "{{ tmsetup_codedir }}/frigate/config/model_cache/{{ tmsetup_frigate_coral_model_file }}"
    assert get_url["url"].endswith("/{{ tmsetup_frigate_coral_model_file }}")
    assert load_role_yaml("vars/main.yml")["tmsetup_frigate_coral_model"]["path"] == (
        "/config/model_cache/{{ tmsetup_frigate_coral_model_file }}")
    template = (REPO / "container/frigate/config/config.yml.j2").read_text()
    assert "tmsetup_frigate_coral_model | to_nice_yaml" in template
    # The role and the container templates name the file only through the variable; tm-control's own code and
    # fixtures are pinned to it by their tests
    holders = [
        path.relative_to(REPO).as_posix()
        for top in (ROLE, REPO / "container")
        for path in top.rglob("*")
        if path.is_file() and not path.is_symlink() and CORAL_FILE in path.read_text(errors="ignore")
    ]
    assert holders == ["script/ansible/roles/tmsetup/vars/main.yml"]


@pytest.mark.parametrize("task, variable, url_part", [
    ("TMSetup - Frigate Setup - Coral TPU model - Download the open source yolov9 model",
     "tmsetup_frigate_coral_model_sha256", "/releases/download/{{ tmsetup_frigate_coral_model_release }}/"),
    ("TMSetup - Frigate Setup - Coral TPU model - Download the labels for the open source yolov9 model",
     "tmsetup_frigate_coral_labels_sha256", "/{{ tmsetup_frigate_coral_model_release }}/labels-coco17.txt"),
])
def test_coral_downloads_are_checked_and_come_from_the_release(task, variable, url_part):
    get_url = frigate_tasks()[task]["ansible.builtin.get_url"]
    assert get_url["checksum"] == "sha256:{{ %s }}" % variable
    assert url_part in get_url["url"] and "refs/heads" not in get_url["url"]
    assert get_url["force"] is False  # a file that matches is left alone, with or without the internet
    assert re.fullmatch(r"[0-9a-f]{64}", load_role_yaml("vars/main.yml")[variable])


def test_existing_frigate_config_is_migrated_as_the_code_owner():
    task = frigate_credentials_tasks()["TMSetup - Frigate Credentials - Update Frigate config from older installs"]
    argv = task["ansible.builtin.command"]["argv"]
    assert argv[:4] == ["/usr/sbin/runuser", "-u", "{{ tmsetup_codeowner }}", "--"]
    assert argv[4:6] == ["/usr/local/bin/tm-control", "migrate"]
    assert task["notify"] == "Restart frigate.service"


def test_frigate_config_update_warnings_are_shown():
    """migrate warns on stderr and exits 0; Ansible hides a successful command's stderr without -v."""
    tasks = frigate_credentials_tasks()
    names = list(tasks)
    show = tasks["TMSetup - Frigate Credentials - Show warnings from the Frigate config update"]
    assert names.index("TMSetup - Frigate Credentials - Show warnings from the Frigate config update") == (
        names.index("TMSetup - Frigate Credentials - Update Frigate config from older installs") + 1
    )
    assert show["ansible.builtin.debug"]["msg"] == "{{ tmsetup_frigate_migrate_register.stderr_lines }}"
    assert "'WARNING' in tmsetup_frigate_migrate_register.stderr | default('')" in show["when"]


def entered_secrets_tasks():
    return {task["name"]: task for task in load_role_yaml("tasks/entered_secrets.yml")}


ENTERED_SECRETS_MOVE = "TMSetup - Entered Secrets - Move them to the secrets directory"
NODE_RED_CONFIG = "{{ tmsetup_codedir }}/node-red-tm/config/config.yml"
PLATE_RECOGNIZER_ENV = "{{ tmsetup_codedir }}/plate-recognizer/plate-recognizer.env"
FRIGATE_ENV = "{{ tmsetup_codedir }}/frigate/frigate.env"


def stat_results(*exists):
    return {"results": [{"stat": {"exists": value}} for value in exists]}


def test_every_tag_that_writes_plus_api_key_moves_a_typed_key_first():
    """frigate_setup.yml (frigate.env under -f) and frigate_credentials.yml (the PLUS_API_KEY line on every run) write
    the secret file's value over a key typed into frigate.env, so any tag that runs either must run the move too."""
    main = load_role_yaml("tasks/main.yml")
    imports = {task.get("ansible.builtin.import_tasks", {}).get("file"): (index, task)
               for index, task in enumerate(main)}
    position, entered = imports["entered_secrets.yml"]
    for writer in ("frigate_setup.yml", "frigate_credentials.yml"):
        index, task = imports[writer]
        assert set(task["tags"]) <= set(entered["tags"]), f"{writer}: {set(task['tags']) - set(entered['tags'])}"
        assert position < index, writer


def test_entered_secrets_move_before_any_config_template_renders():
    """-f replaces config.yml and plate-recognizer.env from templates, and -t plate-recognizer alone rewrites the env
    file's TOKEN and LICENSE_KEY lines from the secrets, so each value's only copy moves first (Review Focus 4)."""
    main = load_role_yaml("tasks/main.yml")
    names = [task["name"] for task in main]
    (entered,) = [task for task in main if task.get("ansible.builtin.import_tasks", {}).get("file") == "entered_secrets.yml"]
    service = main[names.index("TMSetup - Main - Setup tm-control service")]
    position = names.index(entered["name"])
    assert position == names.index("TMSetup - Main - Setup tm-control service") + 1
    for later in ("frigate_setup.yml", "node-red-tm_setup.yml", "plate-recognizer_setup.yml"):
        (task,) = [task for task in main if task.get("ansible.builtin.import_tasks", {}).get("file") == later]
        assert position < names.index(task["name"]), later
    assert entered["tags"] == service["tags"] + ["plate-recognizer"]
    assert "when" not in entered  # the add-on's env file may be there even after the add-on was turned off

    tasks = entered_secrets_tasks()
    order = list(tasks)
    stat = tasks["TMSetup - Entered Secrets - Check for config files that may hold one"]
    move = tasks[ENTERED_SECRETS_MOVE]
    show = tasks["TMSetup - Entered Secrets - Show warnings from the move"]
    reread = tasks["TMSetup - Entered Secrets - Re-read the entered secrets"]
    update = tasks["TMSetup - Entered Secrets - Update the secrets fact"]
    assert order == [stat["name"], move["name"], show["name"], reread["name"], update["name"]]

    assert stat["loop"] == [NODE_RED_CONFIG, PLATE_RECOGNIZER_ENV, FRIGATE_ENV]
    assert stat["register"] == "tmsetup_entered_secrets_stat_register"
    assert move["become"] is True and reread["become"] is True
    assert reread["no_log"] is True and update["no_log"] is True
    assert "no_log" not in move  # it prints no value, and its warnings must show
    notify = move["notify"]  # Ansible takes one handler as a string or a list
    assert (notify if isinstance(notify, list) else [notify]) == ["Restart node-red-tm.service"]
    assert move["register"] == "tmsetup_entered_secrets_migrate_register"

    argv = move["ansible.builtin.command"]["argv"]
    base = ["/usr/local/bin/tm-control", "migrate", "--secrets-dir", "/etc/traffic-monitor/secrets"]
    paths = {"tmsetup_codedir": "/opt/tm", "tmsetup_secrets_dir": "/etc/traffic-monitor/secrets"}
    for exists, options in [
        ((True, True, True), ["--node-red-config", "/opt/tm/node-red-tm/config/config.yml",
                              "--plate-recognizer-env", "/opt/tm/plate-recognizer/plate-recognizer.env",
                              "--frigate-env", "/opt/tm/frigate/frigate.env"]),
        ((True, True, False), ["--node-red-config", "/opt/tm/node-red-tm/config/config.yml",
                               "--plate-recognizer-env", "/opt/tm/plate-recognizer/plate-recognizer.env"]),
        ((True, False, False), ["--node-red-config", "/opt/tm/node-red-tm/config/config.yml"]),
        ((False, True, False), ["--plate-recognizer-env", "/opt/tm/plate-recognizer/plate-recognizer.env"]),
        ((False, False, True), ["--frigate-env", "/opt/tm/frigate/frigate.env"]),
    ]:
        rendered = evaluate(argv, tmsetup_entered_secrets_stat_register=stat_results(*exists), **paths)
        assert rendered == base + options, exists
        assert "runuser" not in " ".join(rendered)  # root writes the secret files
        # Node-RED's start converts a bearing (node-red-tm.container.j2): the old Node-RED runs during this pass
        assert "--node-red-headings" not in rendered
        assert "--node-red-coordinates" not in rendered
    for exists, runs in [((False, False, False), False), ((True, False, False), True), ((False, True, False), True),
                         ((False, False, True), True), ((True, True, True), True)]:
        assert evaluate("{{ %s }}" % move["when"],
                        tmsetup_entered_secrets_stat_register=stat_results(*exists)) is runs, exists

    reread_slurp = reread["ansible.builtin.slurp"]
    assert reread["loop"] == "{{ tmsetup_entered_secret_names }}"
    assert reread_slurp["src"] == "{{ tmsetup_secrets_dir }}/{{ item }}"
    fact = update["ansible.builtin.set_fact"]["tmsetup_secrets"]
    slurped = {"results": [{"content": "dGItcGxhY2Vob2xkZXItMzQ1Cg=="}, {"content": ""}]}  # tb-placeholder-345
    assert evaluate(fact, tmsetup_secrets={"generated": "kept", "thingsboard_access_token": ""},
                    tmsetup_entered_secret_names=["thingsboard_access_token", "plate_recognizer_token"],
                    tmsetup_entered_secrets_slurp_register=slurped) == {
        "generated": "kept", "thingsboard_access_token": "tb-placeholder-345", "plate_recognizer_token": ""}


def test_only_node_red_s_start_converts_a_bearing():
    """The installer pass may not change a key a running engine compares, and the old Node-RED runs while it does, so
    no installer task passes --node-red-headings. Only node-red-tm.service's pre-start line does
    (node-red-tm.container.j2), before any flow runs."""
    tasks = [path for path in (ROLE / "tasks").rglob("*") if path.is_file()]
    assert tasks
    assert [path for path in tasks if "--node-red-headings" in path.read_text(encoding="utf-8")] == []
    templates = (ROLE / "templates").resolve()
    container = (ROLE / "templates" / "container").resolve()  # a symlink to the top-level container/
    found = sorted({path.resolve() for root in (templates, container) for path in root.rglob("*")
                    if path.is_file() and "--node-red-headings" in path.read_text(encoding="utf-8", errors="replace")})
    assert found == [REPO / "container" / "node-red-tm" / "node-red-tm.container.j2"]


def test_only_node_red_s_start_removes_a_sensors_own_coordinates():
    """The installer pass may not change a key a running engine compares, and v0.7.1's compares a sensor's lat and
    lon, so no installer task passes --node-red-coordinates. Only node-red-tm.service's pre-start line does."""
    tasks = [path for path in (ROLE / "tasks").rglob("*") if path.is_file()]
    assert tasks
    assert [path for path in tasks if "--node-red-coordinates" in path.read_text(encoding="utf-8")] == []
    templates = (ROLE / "templates").resolve()
    container = (ROLE / "templates" / "container").resolve()  # a symlink to the top-level container/
    found = sorted({path.resolve() for root in (templates, container) for path in root.rglob("*")
                    if path.is_file()
                    and "--node-red-coordinates" in path.read_text(encoding="utf-8", errors="replace")})
    assert found == [REPO / "container" / "node-red-tm" / "node-red-tm.container.j2"]


def test_a_typed_frigate_plus_key_moves_before_frigate_env_is_written():
    """Under -t frigate, frigate_setup.yml renders frigate.env (with -f) and frigate_credentials.yml writes its
    PLUS_API_KEY line from the secret, so a key typed into the file must be in the secret file by then."""
    main = load_role_yaml("tasks/main.yml")

    def position(file):
        (index,) = [index for index, task in enumerate(main)
                    if task.get("ansible.builtin.import_tasks", {}).get("file") == file]
        return index

    for file in ("entered_secrets.yml", "frigate_setup.yml", "frigate_credentials.yml"):
        assert "frigate" in main[position(file)]["tags"], file
    assert position("entered_secrets.yml") < position("frigate_setup.yml") < position("frigate_credentials.yml")


def test_entered_secrets_move_counts_any_moved_line_as_a_change():
    """One run prints a line per file; a change in either counts, whichever line comes last."""
    changed_when = entered_secrets_tasks()[ENTERED_SECRETS_MOVE]["changed_when"]
    for lines, changed in [
        (["tm-control migrate: /c.yml: up to date"], False),
        (["tm-control migrate: /c.yml: up to date", "tm-control migrate: /p.env: up to date"], False),
        (["tm-control migrate: /moved/c.yml: up to date"], False),
        (["tm-control migrate: /c.yml: moved thingsboard.access_token to the secrets file (backup: /b)",
          "tm-control migrate: /p.env: up to date"], True),
        (["tm-control migrate: /c.yml: up to date", "tm-control migrate: /p.env: moved TOKEN to the secrets files"],
         True),
        (["tm-control migrate: /c.yml: removed the empty thingsboard.access_token (backup: /b)"], True),
    ]:
        register = {"stdout_lines": lines, "stdout": "\n".join(lines)}
        assert evaluate("{{ %s }}" % changed_when, tmsetup_entered_secrets_migrate_register=register) is changed, lines


def test_entered_secrets_warnings_are_shown():
    """migrate warns on stderr and exits 0; Ansible hides a successful command's stderr without -v."""
    show = entered_secrets_tasks()["TMSetup - Entered Secrets - Show warnings from the move"]
    assert show["ansible.builtin.debug"]["msg"] == "{{ tmsetup_entered_secrets_migrate_register.stderr_lines }}"
    assert "'WARNING' in tmsetup_entered_secrets_migrate_register.stderr | default('')" in show["when"]


def test_frigate_setup_no_longer_handles_the_rtsp_login():
    assert not [name for name in frigate_tasks() if "RTSP credentials" in name or "older installs" in name]


def test_go2rtc_config_with_the_password_is_root_only_and_never_diffed():
    task = next(t for t in load_role_yaml("tasks/go2rtc_setup.yml") if t["name"] == "TMSetup - Go2rtc Setup - Setup go2rtc rpicam settings")
    template = task["ansible.builtin.template"]
    assert (template["src"], template["owner"], template["mode"]) == ("go2rtc.yaml.j2", "root", "0600")
    assert task["diff"] is False


def mqtt_broker_tasks():
    return {task["name"]: task for task in load_role_yaml("tasks/mqtt_broker.yml")}


POD_AND_PROXY_TAGS = {"podman", "frigate", "node-red-tm", "revproxy", "go2rtc"}


def test_the_pod_and_the_reverse_proxy_always_update_together():
    """On a device installed before M1, a single-tag run must not pair the new pod with the old in-pod nginx, or the reverse."""
    main = load_role_yaml("tasks/main.yml")
    names = [task["name"] for task in main]
    for name in ("TMSetup - Main - Setup Podman",
                 "TMSetup - Main - Read the MQTT broker login",
                 "TMSetup - Main - Setup NGinx Reverse Proxy"):
        assert POD_AND_PROXY_TAGS <= set(main[names.index(name)]["tags"]), name
    assert names.index("TMSetup - Main - Setup Podman") < names.index("TMSetup - Main - Setup NGinx Reverse Proxy")
    assert POD_AND_PROXY_TAGS <= set(main[names.index("TMSetup - Main - Start Services")]["tags"])


def test_broker_login_is_read_on_every_run_that_renders_the_pod():
    main = load_role_yaml("tasks/main.yml")
    names = [task["name"] for task in main]
    login = main[names.index("TMSetup - Main - Read the MQTT broker login")]
    assert set(login["tags"]) == EDGE_TAGS
    secrets = names.index("TMSetup - Main - Generate and read device secrets")
    assert names.index("TMSetup - Main - Read the MQTT broker login") == secrets + 1


def test_broker_login_tasks_hide_the_values():
    for name, task in mqtt_broker_tasks().items():
        if any(module in task for module in ("ansible.builtin.slurp", "ansible.builtin.set_fact", "ansible.builtin.lineinfile")):
            assert task.get("no_log") is True, name


def test_both_broker_keys_are_written_even_when_blank():
    """Node-RED keeps a missing variable's ${...} text, and the broker would then require it as the login."""
    task = mqtt_broker_tasks()["TMSetup - MQTT Broker - Write the broker login to node-red-tm.env"]
    assert [item["key"] for item in task["loop"]] == ["TM_MQTT_BROKER_USERNAME", "TM_MQTT_BROKER_PASSWORD"]
    assert "tmsetup_mqtt_lan_open" not in str(task.get("when", ""))


def test_a_login_change_restarts_both_ends():
    tasks = mqtt_broker_tasks()
    for name in ("TMSetup - MQTT Broker - Write the broker login to node-red-tm.env",
                 "TMSetup - MQTT Broker - Give Frigate the broker login"):
        assert set(tasks[name]["notify"]) == {"Restart frigate.service", "Restart node-red-tm.service"}, name


def test_node_red_env_template_hides_its_diff():
    """node-red-tm.env.j2 renders the broker login, and a -f run with -a diff would print it into ~/tmsetup-*.log."""
    task = next(t for t in load_role_yaml("tasks/node-red-tm_setup.yml")
                if t["name"] == "TMSetup - Node-RED-TM Setup - Create Node-RED-TM Configs")
    assert task["diff"] is False


def test_plate_recognizer_env_template_hides_its_diff():
    """plate-recognizer.env.j2 renders the token and license key; a -f run with -a diff would print them."""
    task = next(t for t in load_role_yaml("tasks/plate-recognizer_setup.yml")
                if t["name"] == "TMSetup - plate-recognizer Setup - Create plate-recognizer environment file")
    assert task["diff"] is False


def test_node_red_token_key_is_written_on_every_run_without_printing_it():
    """A node-red-tm.env from before the proxy login has no TM_NR_TOKEN_KEY, and -t node-red-tm doesn't rewrite
    the file without -f, so the key goes in on its own (Review Focus 4). A changed key restarts Node-RED."""
    tasks = load_role_yaml("tasks/node-red-tm_setup.yml")
    names = [task["name"] for task in tasks]
    (key,) = [task for task in tasks if task.get("ansible.builtin.lineinfile", {}).get("regexp") == "^TM_NR_TOKEN_KEY="]
    stat = tasks[names.index("TMSetup - Node-RED-TM Setup - Check for node-red-tm.env")]
    assert stat["ansible.builtin.stat"]["path"] == "{{ tmsetup_codedir }}/node-red-tm/node-red-tm.env"
    assert key["when"] == f"{stat['register']}.stat.exists"
    assert key["no_log"] is True
    assert key["become"] is True
    assert key["notify"] == "Restart node-red-tm.service"
    assert key["ansible.builtin.lineinfile"]["path"] == "{{ tmsetup_codedir }}/node-red-tm/node-red-tm.env"
    assert key["ansible.builtin.lineinfile"]["line"] == "TM_NR_TOKEN_KEY={{ tmsetup_secrets['node_red_token_key'] }}"
    assert "loop" not in key and "tags" not in key
    quadlets = names.index("TMSetup - Node-RED-TM Setup - Create Podman container and build Quadlets for tm-node-red")
    assert names.index(stat["name"]) < names.index(key["name"]) < quadlets
    main = load_role_yaml("tasks/main.yml")
    setup = next(task for task in main if task.get("ansible.builtin.import_tasks", {}).get("file") == "node-red-tm_setup.yml")
    assert "node-red-tm" in setup["tags"]


def test_node_red_env_gains_the_internal_token_on_every_run():
    """Like TM_NR_TOKEN_KEY: an existing node-red-tm.env isn't rewritten without -f, and Node-RED refuses every
    /tm-internal/ request without TM_INTERNAL_TOKEN, so the token goes in on every -t node-red-tm run."""
    assert "node_red_internal_token" in load_role_yaml("vars/main.yml")["tmsetup_secret_names"]
    tasks = load_role_yaml("tasks/node-red-tm_setup.yml")
    names = [task["name"] for task in tasks]
    (token,) = [task for task in tasks
                if task.get("ansible.builtin.lineinfile", {}).get("regexp") == "^TM_INTERNAL_TOKEN="]
    stat = tasks[names.index("TMSetup - Node-RED-TM Setup - Check for node-red-tm.env")]
    assert token["when"] == f"{stat['register']}.stat.exists"
    assert token["no_log"] is True
    assert token["become"] is True
    assert token["notify"] == "Restart node-red-tm.service"
    assert token["ansible.builtin.lineinfile"]["path"] == "{{ tmsetup_codedir }}/node-red-tm/node-red-tm.env"
    assert token["ansible.builtin.lineinfile"]["line"] == (
        "TM_INTERNAL_TOKEN={{ tmsetup_secrets['node_red_internal_token'] }}")
    assert "loop" not in token and "tags" not in token
    quadlets = names.index("TMSetup - Node-RED-TM Setup - Create Podman container and build Quadlets for tm-node-red")
    assert names.index(stat["name"]) < names.index(token["name"]) < quadlets


def test_node_red_env_refreshes_tm_version_on_every_run():
    """Node-RED reports TM_VERSION in its status and the upload's device attribute, and an existing node-red-tm.env
    isn't rewritten without -f, so an upgraded unit would keep reporting its old version. The version isn't a secret,
    so the task logs."""
    tasks = load_role_yaml("tasks/node-red-tm_setup.yml")
    names = [task["name"] for task in tasks]
    (version,) = [task for task in tasks
                  if task["name"] == "TMSetup - Node-RED-TM Setup - Refresh TM_VERSION in node-red-tm.env"]
    stat = tasks[names.index("TMSetup - Node-RED-TM Setup - Check for node-red-tm.env")]
    assert version["when"] == f"{stat['register']}.stat.exists"
    assert version["become"] is True
    assert "no_log" not in version
    assert version["notify"] == "Restart node-red-tm.service"
    assert version["ansible.builtin.lineinfile"] == {
        "path": "{{ tmsetup_codedir }}/node-red-tm/node-red-tm.env",
        "regexp": "^TM_VERSION=",
        "line": "TM_VERSION={{ tmsetup_tm_version }}",
    }
    assert "loop" not in version and "tags" not in version
    quadlets = names.index("TMSetup - Node-RED-TM Setup - Create Podman container and build Quadlets for tm-node-red")
    token = names.index("TMSetup - Node-RED-TM Setup - Add the internal status token to node-red-tm.env")
    assert names.index(stat["name"]) < token < names.index(version["name"]) < quadlets
    assert "tmsetup_tm_version" in load_role_yaml("vars/main.yml")


def test_the_installer_copies_the_device_id_step():
    tasks = load_role_yaml("tasks/node-red-tm_setup.yml")
    (copy,) = [task for task in tasks
               if task["name"] == "TMSetup - Node-RED-TM Setup - Copy tmdb schema runner and migrations"]
    assert "node-red-tm/schema/tmdb_device_id.py" in copy["loop"]
    assert copy["notify"] == "Restart node-red-tm.service"


def test_node_red_env_gets_the_device_id_on_every_run():
    """The flows write TM_DEVICE_ID on each new deployment row, and an existing node-red-tm.env isn't rewritten
    without -f, so the line is set on every run, as TM_VERSION is. The id isn't a secret, so the task logs."""
    tasks = load_role_yaml("tasks/node-red-tm_setup.yml")
    names = [task["name"] for task in tasks]
    (device_id,) = [task for task in tasks
                    if task["name"] == "TMSetup - Node-RED-TM Setup - Refresh TM_DEVICE_ID in node-red-tm.env"]
    stat = tasks[names.index("TMSetup - Node-RED-TM Setup - Check for node-red-tm.env")]
    assert device_id["when"] == f"{stat['register']}.stat.exists"
    assert device_id["become"] is True
    assert "no_log" not in device_id
    assert device_id["notify"] == "Restart node-red-tm.service"
    assert device_id["ansible.builtin.lineinfile"] == {
        "path": "{{ tmsetup_codedir }}/node-red-tm/node-red-tm.env",
        "regexp": "^TM_DEVICE_ID=",
        "line": "TM_DEVICE_ID={{ tmsetup_device_id }}",
    }
    assert "loop" not in device_id and "tags" not in device_id
    quadlets = names.index("TMSetup - Node-RED-TM Setup - Create Podman container and build Quadlets for tm-node-red")
    version = names.index("TMSetup - Node-RED-TM Setup - Refresh TM_VERSION in node-red-tm.env")
    assert version < names.index(device_id["name"]) < quadlets


def test_installer_says_when_an_update_closes_mqtt_to_the_network():
    tasks = mqtt_broker_tasks()
    stat = tasks["TMSetup - MQTT Broker - Check for the installed pod unit"]
    assert stat["ansible.builtin.stat"]["path"] == "/etc/containers/systemd/traffic-monitor.pod"
    assert stat["register"] == "tmsetup_mqtt_pod_stat_register"
    read = tasks["TMSetup - MQTT Broker - Read the installed pod unit"]
    assert read["ansible.builtin.slurp"]["src"] == "/etc/containers/systemd/traffic-monitor.pod"
    assert read["register"] == "tmsetup_mqtt_pod_register"
    assert "tmsetup_mqtt_pod_stat_register.stat.exists" in str(read["when"])
    notice = tasks["TMSetup - MQTT Broker - Say that port 1883 closes to the network"]
    when = notice["when"] if isinstance(notice["when"], list) else [notice["when"]]
    assert "not tmsetup_mqtt_lan_open" in when
    assert "tmsetup_mqtt_pod_stat_register.stat.exists" in when
    assert "PublishPort=1883:1883" in str(when)
    assert "-t node-red-tm -C mqtt_lan" in notice["ansible.builtin.debug"]["msg"]
    names = list(tasks)
    assert names.index("TMSetup - MQTT Broker - Open port 1883 only with a login") < names.index(
        "TMSetup - MQTT Broker - Say that port 1883 closes to the network")


def main_tasks():
    return {task["name"]: task for task in load_role_yaml("tasks/main.yml")}


def tm_control_service_tasks():
    return {task["name"]: task for task in load_role_yaml("tasks/tm-control_service.yml")}


def tm_control_setup_tasks():
    return {task["name"]: task for task in load_role_yaml("tasks/tm-control_setup.yml")}


def test_everything_the_login_depends_on_renders_together():
    """A -t revproxy or -t frigate run on an M2 device must leave nginx's auth snippets a running tm-control."""
    main = main_tasks()
    for name in ["TMSetup - Main - Read the MQTT broker login", "TMSetup - Main - Setup Podman",
                 "TMSetup - Main - Setup tm-control command line", "TMSetup - Main - Setup tm-control service",
                 "TMSetup - Main - Give Frigate the go2rtc RTSP login", "TMSetup - Main - Setup NGinx Reverse Proxy",
                 "TMSetup - Main - Start Services", "TMSetup - Main - Show the setup code"]:
        assert EDGE_TAGS <= set(main[name]["tags"]), name


def test_tm_control_service_is_installed_before_frigate_and_after_the_package():
    main = main_tasks()
    names = list(main)
    service = names.index("TMSetup - Main - Setup tm-control service")
    assert service == names.index("TMSetup - Main - Setup tm-control command line") + 1
    assert service < names.index("TMSetup - Main - Setup Frigate")
    assert main["TMSetup - Main - Setup tm-control service"]["ansible.builtin.import_tasks"]["file"] == (
        "tm-control_service.yml")


def test_new_secrets_are_generated():
    names = load_role_yaml("vars/main.yml")["tmsetup_secret_names"]
    assert {"tm_control_session_key", "frigate_proxy_secret", "node_red_token_key"} <= set(names)
    assert "go2rtc_rtsp_password" in names


def test_start_services_starts_tm_control_before_the_reverse_proxy():
    start = next(
        task for task in load_role_yaml("tasks/start_services.yml")
        if task["name"] == "TMSetup - Start Services - Start and enable traffic-monitor services"
    )
    assert start["loop"] == ["go2rtc_server.service", "traffic-monitor.service", "tm-control.service", "revproxy.service"]


def test_tm_control_restart_handler_exists():
    handlers = {handler["name"]: handler for handler in load_role_yaml("handlers/main.yml")}
    restart = handlers["Restart tm-control.service"]["ansible.builtin.systemd_service"]
    assert restart["name"] == "tm-control.service"
    assert restart["daemon_reload"] is True
    assert restart["state"] == "{{ 'stopped' if tmsetup_restart_required else 'restarted' }}"


def test_changes_to_what_tm_control_reads_at_startup_restart_it():
    """tm-control reads its code, EULA, manifest, and units only when it starts."""
    setup, service = tm_control_setup_tasks(), tm_control_service_tasks()
    for name in ["TMSetup - tm-control Setup - Copy the tm_control package",
                 "TMSetup - tm-control Setup - Install pinned requirements",
                 "TMSetup - tm-control Setup - Install the tm-control command",
                 "TMSetup - tm-control Setup - Copy the job scripts"]:
        assert setup[name]["notify"] == "Restart tm-control.service", name
    for name in ["TMSetup - tm-control Service - Install the unit files",
                 "TMSetup - tm-control Service - Write the install manifest"]:
        assert service[name]["notify"] == "Restart tm-control.service", name


def test_tm_control_installs_only_from_its_hashed_lock():
    """The device's venv gets exactly the lock's packages, each checked against its hash; the old unhashed list goes."""
    tasks = tm_control_setup_tasks()
    copy = tasks["TMSetup - tm-control Setup - Copy pinned requirements"]["ansible.builtin.copy"]
    assert copy["src"] == "tm-control/backend/requirements.lock"
    lock = copy["dest"]
    assert lock == "{{ tmsetup_tm_control_dir }}/requirements.lock"
    install = tasks["TMSetup - tm-control Setup - Install pinned requirements"]
    variables = {"tmsetup_tm_control_dir": "/usr/local/lib/traffic-monitor/tm-control", "tmsetup_update_mode": False,
                 "tmsetup_update_stage_dir": ""}
    argv = evaluate(install["ansible.builtin.command"]["argv"], **variables)
    assert "--require-hashes" in argv and argv[-1] == fill(lock)
    assert install["notify"] == "Restart tm-control.service"
    assert "'Successfully installed' in tmsetup_tm_control_pip_register.stdout" in install["changed_when"]
    removed = [task["ansible.builtin.file"] for task in tasks.values() if "ansible.builtin.file" in task]
    assert {"path": "{{ tmsetup_tm_control_dir }}/requirements.txt", "state": "absent"} in removed


def test_tm_control_units_go_to_systemd_and_the_rules_to_polkit():
    tasks = tm_control_service_tasks()
    template = tasks["TMSetup - tm-control Service - Install the unit files"]["ansible.builtin.template"]
    assert (template["src"], template["dest"]) == ("tm-control/{{ item }}.j2", "/etc/systemd/system/{{ item }}")
    assert (template["owner"], template["mode"]) == ("root", "0644")
    rules = tasks["TMSetup - tm-control Service - Install the polkit rules"]["ansible.builtin.template"]
    assert rules["dest"] == "/etc/polkit-1/rules.d/50-traffic-monitor.rules"
    assert (rules["owner"], rules["mode"]) == ("root", "0644")
    assert "polkitd" in load_role_yaml("vars/main.yml")["tmsetup_packages"]


def test_the_job_units_are_installed():
    units = tm_control_service_tasks()["TMSetup - tm-control Service - Install the unit files"]
    assert units["loop"] == ["tm-control.service", "tm-job-system-password.service",
                             "tm-job-set-secret.service", "tm-job-network.service",
                             "tm-job-network-join.service", "tm-job-update.service", "tm-update-resume.service"]


def test_the_installer_stops_while_an_update_runs():
    read, stop = load_role_yaml("tasks/main.yml")[:2]
    assert read["tags"] == stop["tags"] == ["always"]
    for task in (read, stop):
        conditions = task["when"] if isinstance(task["when"], list) else [task["when"]]
        assert "not (tmsetup_update_mode | bool)" in conditions
    assert read["loop"] == ["tm-job-update.service", "tm-update-resume.service"]
    assert read["ansible.builtin.command"]["argv"] == [
        "systemctl", "show", "--property=ActiveState", "--value", "{{ item }}"]
    assert read["changed_when"] is False and read["failed_when"] is False
    assert stop["ansible.builtin.fail"]["msg"] == (
        "An update started from the control app is running on this device. Wait for it to end (the Software "
        "update page shows it), then run the installer again.")
    # The refusal's condition: either unit in a state that is not at rest, as systemd reports it
    register = read["register"]
    condition = next(c for c in stop["when"] if register in c)
    expression = _environment().compile_expression(condition, undefined_to_none=False)

    def refuses(*states):
        return expression(**{register: {"results": [{"stdout": f"{state}\n"} for state in states]}})

    for state in ("active", "activating", "deactivating", "reloading"):
        assert refuses("inactive", state) and refuses(state, "inactive")
    assert not refuses("inactive", "inactive")
    assert not refuses("failed", "failed")


def test_the_resume_unit_is_enabled_and_never_started_by_the_installer():
    task = next(t for t in load_role_yaml("tasks/start_services.yml") if "tm-update-resume.service" in str(t))
    systemd = task["ansible.builtin.systemd_service"]
    assert systemd["name"] == "tm-update-resume.service"
    assert systemd["enabled"] is True and systemd["daemon_reload"] is True
    assert "state" not in systemd


def test_configuration_directory_is_root_and_the_code_group_only():
    """Like the secrets directory inside it: tm-control reads the manifest through the code group."""
    task = tm_control_service_tasks()["TMSetup - tm-control Service - Create the configuration directory"]
    directory = task["ansible.builtin.file"]
    assert (directory["path"], directory["state"]) == ("{{ tmsetup_etc_dir }}", "directory")
    assert (directory["owner"], directory["group"], directory["mode"]) == ("root", "{{ tmsetup_codegroup }}", "0750")


def test_setup_code_tasks_hide_the_code_and_write_a_root_only_file():
    tasks = tm_control_service_tasks()
    code_tasks = [n for n in tasks if "setup code" in n.lower() and "Check" not in n and "Remove" not in n]
    assert len(code_tasks) == 3
    for name in code_tasks:
        assert tasks[name].get("no_log") is True, name
    copy = tasks["TMSetup - tm-control Service - Generate a setup code"]["ansible.builtin.copy"]
    assert (copy["dest"], copy["owner"], copy["group"], copy["mode"]) == (
        "{{ tmsetup_etc_dir }}/setup-code", "root", "root", "0600")
    assert copy["force"] is False
    assert "community.general.random_string" in copy["content"]
    assert "ABCDEFGHJKLMNPQRSTUVWXYZ23456789" in copy["content"]


def test_setup_code_is_generated_only_while_unclaimed_and_missing():
    task = tm_control_service_tasks()["TMSetup - tm-control Service - Generate a setup code"]
    assert task["when"] == [
        "tmsetup_tm_control_claim_register.stdout == 'unclaimed'",
        "not tmsetup_tm_control_setup_code_stat_register.stat.exists",
    ]


def test_setup_code_is_removed_once_the_device_is_claimed():
    task = tm_control_service_tasks()["TMSetup - tm-control Service - Remove the setup code once the device is claimed"]
    assert task["ansible.builtin.file"] == {"path": "{{ tmsetup_etc_dir }}/setup-code", "state": "absent"}
    assert task["when"] == "tmsetup_tm_control_claim_register.stdout == 'claimed'"


def test_setup_code_is_pushed_to_tm_control_on_every_unclaimed_run():
    """A run that wrote the code file but failed before handing it over is repaired by the next run."""
    task = tm_control_service_tasks()["TMSetup - tm-control Service - Give tm-control the setup code"]
    command = task["ansible.builtin.command"]
    assert "creates" not in command and "removes" not in command
    assert command["argv"][-1] == "set-setup-code"
    assert command["stdin"] == "{{ tmsetup_tm_control_setup_code_register.content | b64decode | trim }}"
    assert task["when"] == "tmsetup_tm_control_claim_register.stdout == 'unclaimed'"
    assert task["changed_when"] is False


def test_claim_status_is_read_before_any_setup_code_task():
    tasks = tm_control_service_tasks()
    names = list(tasks)
    check = tasks["TMSetup - tm-control Service - Check whether the device is claimed"]
    assert check["register"] == "tmsetup_tm_control_claim_register"
    assert check["changed_when"] is False
    assert names.index("TMSetup - tm-control Service - Create the state directory") < names.index(
        "TMSetup - tm-control Service - Check whether the device is claimed")
    for name in names:
        if "setup code" in name.lower():
            assert names.index(name) > names.index("TMSetup - tm-control Service - Check whether the device is claimed")


def test_state_commands_run_as_the_code_owner():
    commands = [task["ansible.builtin.command"]["argv"] for task in tm_control_service_tasks().values()
                if "ansible.builtin.command" in task and "/usr/local/bin/tm-control" in task["ansible.builtin.command"]["argv"]]
    assert len(commands) == 2
    for argv in commands:
        assert argv[:5] == ["/usr/sbin/runuser", "-u", "{{ tmsetup_codeowner }}", "--", "/usr/local/bin/tm-control"]


def test_state_directory_belongs_to_the_code_owner():
    state = tm_control_service_tasks()["TMSetup - tm-control Service - Create the state directory"]["ansible.builtin.file"]
    assert (state["path"], state["state"], state["owner"], state["group"], state["mode"]) == (
        "/var/lib/tm-control", "directory", "{{ tmsetup_codeowner }}", "{{ tmsetup_codegroup }}", "0700")


def test_manifest_is_root_owned_and_readable_by_the_code_owner():
    manifest = tm_control_service_tasks()["TMSetup - tm-control Service - Write the install manifest"]
    template = manifest["ansible.builtin.template"]
    assert (template["src"], template["dest"]) == ("tm-control/manifest.json.j2", "{{ tmsetup_etc_dir }}/manifest.json")
    assert (template["owner"], template["group"], template["mode"]) == ("root", "{{ tmsetup_codegroup }}", "0640")


def test_git_facts_never_fail_the_install():
    """The repo may belong to another user, and git then refuses it (safe.directory); the manifest says unknown."""
    tasks = {task["name"]: task for task in load_role_yaml("tasks/source_check.yml")}
    for name in ["TMSetup - Source Check - Read the git commit", "TMSetup - Source Check - Read the git branch"]:
        task = tasks[name]
        assert task["become"] is False, name
        assert task["delegate_to"] == "localhost", name
        assert task["changed_when"] is False, name
        assert task["failed_when"] is False, name
        assert task["ansible.builtin.command"]["argv"][:3] == ["git", "-C", "{{ playbook_dir }}/../.."], name


def test_job_script_is_installed_root_owned_outside_codedir():
    tasks = tm_control_setup_tasks()
    copy = tasks["TMSetup - tm-control Setup - Copy the job scripts"]["ansible.builtin.copy"]
    libexec = load_role_yaml("vars/main.yml")["tmsetup_libexec_dir"]
    assert libexec == "/usr/local/libexec/traffic-monitor"
    assert copy["src"] == "tm-control/jobs/{{ item }}"
    assert copy["dest"] == "{{ tmsetup_libexec_dir }}/{{ item }}"
    assert (copy["owner"], copy["group"], copy["mode"]) == ("root", "root", "0755")
    assert "{{ tmsetup_libexec_dir }}" in tasks["TMSetup - tm-control Setup - Create install directories"]["loop"]


JOB_COPY = "TMSetup - tm-control Setup - Copy the job scripts"
JOB_CACHE_REMOVAL = "TMSetup - tm-control Setup - Remove a Python cache folder from the job scripts"


@needs("git")
def test_the_job_copy_names_the_tracked_job_scripts_and_nothing_else():
    """The installer runs from a working copy, whose jobs folder can hold more than git tracks: Python's __pycache__
    once the tests have run there. So the copy names each script, and the names are the folder's tracked files."""
    task = tm_control_setup_tasks()[JOB_COPY]
    listed = subprocess.run(["git", "-C", str(REPO), "ls-files", "-z", "--", "tm-control/jobs"],
                            capture_output=True, text=True, check=True).stdout
    tracked = [Path(path) for path in listed.split("\0") if path]
    assert tracked and all(path.parent == Path("tm-control/jobs") for path in tracked)  # no folder inside it
    assert task["loop"] == sorted(path.name for path in tracked), "the list is the files git tracks there, sorted"
    assert all((REPO / path).is_file() for path in tracked)


def test_no_job_script_is_copied_as_a_folder():
    """ansible.builtin.copy takes all of a folder it is given, so no src under jobs/ may name one, here or in the
    Wi-Fi tasks, which copy two of the scripts for -t wifi alone."""
    sources = []
    for file in ("tasks/tm-control_setup.yml", "tasks/wifi_setup.yml"):
        for task in load_role_yaml(file):
            src = str(task.get("ansible.builtin.copy", {}).get("src", ""))
            if src.startswith("tm-control/jobs"):
                sources += [src.replace("{{ item }}", item) for item in task.get("loop", [""])]
    assert len(sources) == len(tm_control_setup_tasks()[JOB_COPY]["loop"]) + 2
    for src in sources:
        assert (REPO / src).is_file() and not src.endswith("/"), src


def test_a_cache_folder_already_in_the_job_folder_is_removed():
    """An install from before the copy named its files could leave __pycache__ there. Only that one path goes."""
    tasks = tm_control_setup_tasks()
    names = list(tasks)
    remove = tasks[JOB_CACHE_REMOVAL]
    assert names.index(JOB_CACHE_REMOVAL) == names.index(JOB_COPY) + 1
    assert remove["become"] is True and "when" not in remove and "notify" not in remove and "loop" not in remove
    assert remove["ansible.builtin.file"] == {"path": "{{ tmsetup_libexec_dir }}/__pycache__", "state": "absent"}


# Every folder a task copies whole from the working copy the installer runs from, with why that is all right. Such a
# copy takes whatever the folder holds, tracked or not, so a new one is a decision: add it here with its reason, or
# name its files, as the job scripts are named.
WHOLE_FOLDER_COPIES = {
    "utils/": "the code owner's helper scripts; nothing imports them, so no cache folder is made beside them",
    "tm-control/backend/tm_control": "a Python package, where Python keeps cache folders on the device too",
    "container/node-red-tm/schema/migrations/": "SQL files only; a later task removes what the checkout doesn't have",
}


def _tasks_with_blocks(tasks):
    for task in tasks:
        yield task
        for part in ("block", "rescue", "always"):
            yield from _tasks_with_blocks(task.get(part) or [])


def test_the_folders_copied_whole_from_the_working_copy_are_the_known_ones():
    """A source this can't work out counts as a folder, so it is looked at too: Jinja other than a listed loop's
    item, or an item with no list to read it from."""
    found = set()
    for file in sorted((ROLE / "tasks").glob("*.yml")):
        for task in _tasks_with_blocks(load_role_yaml(f"tasks/{file.name}") or []):
            for module in ("ansible.builtin.copy", "ansible.legacy.copy", "copy"):
                copy = task.get(module)
                if not isinstance(copy, dict) or copy.get("remote_src") or "src" not in copy:
                    continue
                items = task["loop"] if isinstance(task.get("loop"), list) else []
                for src in [str(copy["src"]).replace("{{ item }}", str(item)) for item in items] or [str(copy["src"])]:
                    if "{{" in src or (ROLE / "files" / src).is_dir():
                        found.add(src)
    assert found == set(WHOLE_FOLDER_COPIES)


def test_setup_code_notice_is_the_last_task_and_runs_only_while_unclaimed():
    main = load_role_yaml("tasks/main.yml")
    notice = main[-1]
    assert notice["name"] == "TMSetup - Main - Show the setup code"
    assert [task["name"] for task in main][-2] == "TMSetup - Main - Start Services"
    assert "tmsetup_tm_control_claim_register.stdout | default('') == 'unclaimed'" in notice["when"]
    assert "no_log" not in notice  # the one place the installer shows the code, on purpose
    msg = notice["ansible.builtin.debug"]["msg"]
    assert "{{ tmsetup_tm_control_setup_code_register.content | b64decode | trim }}" in msg
    assert "The code works once." in msg


def revproxy_tasks():
    return {task["name"]: task for task in load_role_yaml("tasks/revproxy_setup.yml")}


def test_revproxy_renders_every_snippet_in_the_check_and_the_deployment():
    role_vars = load_role_yaml("vars/main.yml")
    snippets, locations = role_vars["tmsetup_revproxy_snippets"], role_vars["tmsetup_revproxy_locations"]
    tasks = revproxy_tasks()
    (check_file,) = load_role_yaml("tasks/revproxy_nginx_check.yml")
    check_block = {task["name"]: task for task in check_file["block"]}
    check = check_block["TMSetup - revproxy Setup - Render NGinx config for the check"]
    assert evaluate(check["loop"], tmsetup_revproxy_snippets=snippets, tmsetup_revproxy_locations=locations) == (
        ["nginx.conf"] + [f"tm/snippets/{name}" for name in snippets] + [f"tm/locations/{name}" for name in locations])
    deployed = tasks["TMSetup - revproxy Setup - Create NGinx config file"]
    assert evaluate(deployed["loop"], tmsetup_revproxy_snippets=snippets) == (
        ["revproxy/nginx.conf"] + [f"revproxy/tm/snippets/{name}" for name in snippets])
    assert deployed["ansible.builtin.template"]["src"] == "container/{{ item }}.j2"


def test_revproxy_no_longer_writes_the_hand_written_home_page():
    tasks = revproxy_tasks()
    names = list(tasks)
    assert "TMSetup - revproxy Setup - Create NGinx home page" not in names
    # nginx serves the bind-mounted html directory at once, so both run only after the check passed
    check = names.index("TMSetup - revproxy Setup - Check NGinx config before deploying it")
    assert check < names.index("TMSetup - revproxy Setup - Remove the old home page")
    assert check < names.index("TMSetup - revproxy Setup - Create the rescue page")
    assert tasks["TMSetup - revproxy Setup - Remove the old home page"]["ansible.builtin.file"] == {
        "path": "{{ tmsetup_codedir }}/revproxy/html/index.html", "state": "absent"}
    page = tasks["TMSetup - revproxy Setup - Create the rescue page"]["ansible.builtin.template"]
    assert (page["src"], page["dest"], page["mode"]) == (
        "container/revproxy/html/unavailable.html.j2", "{{ tmsetup_codedir }}/revproxy/html/unavailable.html", "0644")


COPY_UI = "TMSetup - revproxy Setup - Copy the control app's UI sources"


def ui_copy_tasks():
    block = revproxy_tasks()[COPY_UI]
    return {task["name"]: task for task in block["block"] + block["always"]}


def test_node_image_for_the_ui_build_is_pinned():
    assert load_role_yaml("vars/main.yml")["tmsetup_node_image"] == "docker.io/library/node:22.23.4-alpine"


def test_rsync_is_not_installed_for_the_ui_copy():
    """The UI sources travel as an archive (synchronize can't use a sudo password), so nothing needs rsync."""
    assert "rsync" not in load_role_yaml("vars/main.yml")["tmsetup_packages"]


def test_ui_sources_are_copied_without_node_modules_before_the_image_build():
    names = list(revproxy_tasks())
    assert names.index(COPY_UI) < names.index("TMSetup - revproxy Setup - Create NGinx Containerfile")
    tasks = ui_copy_tasks()
    # The script's own behavior (git's file list, the no-git fallback, the exclusions) is in test_pack_ui_sources.py
    pack = tasks["TMSetup - revproxy Setup - Pack the UI sources"]
    assert pack["ansible.builtin.command"]["argv"] == [
        "bash",
        "{{ role_path }}/files/pack-ui-sources.sh",
        "{{ role_path }}/files/tm-control",
        "{{ tmsetup_revproxy_ui_archive_register['path'] }}",
    ]
    assert pack["changed_when"] is False
    unpack = tasks["TMSetup - revproxy Setup - Unpack the UI sources"]
    assert unpack["become"] is True
    assert unpack["ansible.builtin.unarchive"] == {
        "src": "{{ tmsetup_revproxy_ui_archive_register['path'] }}",
        "dest": "{{ tmsetup_codedir }}/revproxy",
        "owner": "{{ tmsetup_codeowner }}",
        "group": "{{ tmsetup_codegroup }}",
        "mode": "u=rwX,g=rX,o=",
        "list_files": True,
    }


def test_ui_archive_is_made_and_removed_on_the_controller_without_sudo():
    """A remote install's controller is a laptop: no sudo there, and the archive goes in its temp directory."""
    tasks = ui_copy_tasks()
    for name in ("TMSetup - revproxy Setup - Create a temporary file for the UI sources",
                 "TMSetup - revproxy Setup - Pack the UI sources",
                 "TMSetup - revproxy Setup - Remove the temporary UI sources file"):
        assert (tasks[name]["delegate_to"], tasks[name]["become"]) == ("localhost", False), name
    assert revproxy_tasks()[COPY_UI]["always"][0]["name"] == "TMSetup - revproxy Setup - Remove the temporary UI sources file"


def test_ui_sources_no_longer_in_the_repo_are_deleted_from_the_device():
    tasks = ui_copy_tasks()
    remove = tasks["TMSetup - revproxy Setup - Remove UI sources that are no longer in the repo"]
    assert remove["ansible.builtin.file"]["state"] == "absent"
    # Files only: the archive lists directories too, but only files are compared, so a directory is never deleted
    # with everything in it.
    assert tasks["TMSetup - revproxy Setup - Find the deployed UI sources"]["ansible.builtin.find"]["file_type"] == "file"
    deployed = {"files": [{"path": f"/opt/traffic-monitor/revproxy/ui/{name}"}
                          for name in ("package.json", "src/main.ts", "src/old.ts", "old-dir/x.ts")]}
    for unpacked in (["ui/package.json", "ui/src/main.ts"],  # files alone
                     ["ui/", "ui/package.json", "ui/src/", "ui/src/main.ts"]):  # files and their directories
        stale = evaluate(remove["loop"], tmsetup_codedir="/opt/traffic-monitor",
                         tmsetup_revproxy_ui_find_register=deployed,
                         tmsetup_revproxy_ui_unpack_register={"files": unpacked})
        assert sorted(stale) == ["ui/old-dir/x.ts", "ui/src/old.ts"]  # `difference` doesn't keep order


def test_ui_source_changes_restart_the_proxy():
    tasks = ui_copy_tasks()
    for name in ("TMSetup - revproxy Setup - Unpack the UI sources",
                 "TMSetup - revproxy Setup - Remove UI sources that are no longer in the repo"):
        assert tasks[name]["notify"] == "Restart revproxy.service", name


def test_build_context_ignore_file_is_copied_before_the_build():
    tasks = revproxy_tasks()
    names = list(tasks)
    copy = tasks["TMSetup - revproxy Setup - Create NGinx build ignore file"]["ansible.builtin.copy"]
    assert (copy["src"], copy["dest"]) == ("container/revproxy/.containerignore",
                                           "{{ tmsetup_codedir }}/revproxy/.containerignore")
    assert names.index("TMSetup - revproxy Setup - Create NGinx build ignore file") < names.index(
        "TMSetup - revproxy Setup - Build container")


BUILD_INPUTS = ("tmsetup_revproxy_ui_unpack_register", "tmsetup_revproxy_ui_stale_register",
                "tmsetup_revproxy_containerfile_register", "tmsetup_revproxy_containerignore_register")


@pytest.mark.parametrize("changed", BUILD_INPUTS)
def test_image_is_rebuilt_when_its_build_inputs_change(changed):
    """A .build unit that already ran stays active, so `started` alone would keep the old image until a reboot."""
    build = revproxy_tasks()["TMSetup - revproxy Setup - Build container"]["ansible.builtin.systemd_service"]
    registers = {name: {"changed": name == changed} for name in BUILD_INPUTS}
    assert evaluate(build["state"], **registers) == "restarted"


def test_image_build_is_only_started_when_nothing_changed():
    build = revproxy_tasks()["TMSetup - revproxy Setup - Build container"]["ansible.builtin.systemd_service"]
    assert evaluate(build["state"], **{name: {"changed": False} for name in BUILD_INPUTS}) == "started"
    tasks = revproxy_tasks()
    for name, register in (("TMSetup - revproxy Setup - Create NGinx Containerfile", BUILD_INPUTS[2]),
                           ("TMSetup - revproxy Setup - Create NGinx build ignore file", BUILD_INPUTS[3])):
        assert tasks[name]["register"] == register, name
    copy = ui_copy_tasks()
    assert copy["TMSetup - revproxy Setup - Unpack the UI sources"]["register"] == BUILD_INPUTS[0]
    assert copy["TMSetup - revproxy Setup - Remove UI sources that are no longer in the repo"]["register"] == BUILD_INPUTS[1]


def test_ui_source_directory_belongs_to_the_code_owner():
    directories = revproxy_tasks()["TMSetup - revproxy Setup - Create NGinx directory"]["loop"]
    assert {"path": "{{ tmsetup_codedir }}/revproxy/ui", "mode": "0750"} in directories


@pytest.mark.parametrize("line, found", [
    ("Bus 002 Device 002: ID 1a6e:089a Global Unichip Corp.", True),  # before the runtime loads the firmware
    ("Bus 002 Device 003: ID 18d1:9302 Google Inc.", True),  # after it (#217)
    ("Bus 001 Device 001: ID 1d6b:0002 Linux Foundation 2.0 root hub", False),
])
def test_coral_usb_probe_matches_both_usb_ids(line, found):
    """detectors_check.yml runs check_exists in a shell; here lsusb is a function that prints one synthetic line."""
    check_exists = load_role_yaml("defaults/main.yml")["tmsetup_detectors"]["edgetpu_usb"]["check_exists"]
    assert check_exists.startswith("lsusb | ")
    script = f'lsusb() {{ printf "%s\\n" "$LSUSB_LINE"; }}\n{check_exists} >/dev/null'
    result = subprocess.run(["bash", "-c", script], env={"LSUSB_LINE": line, "PATH": "/usr/bin:/bin"}, check=False)
    assert (result.returncode == 0) is found


def wifi_tasks():
    return {task["name"]: task for task in load_role_yaml("tasks/wifi_setup.yml")}


def wanted_country(given, read_rc, read_stdout):
    task = wifi_tasks()["TMSetup - WiFi Setup - Set the Wi-Fi country"]
    return evaluate(
        task["vars"]["tmsetup_wifi_country_wanted"],
        tmsetup_wifi_country=given,
        tmsetup_wifi_country_register={"rc": read_rc, "stdout": read_stdout},
    )


def test_a_given_country_wins_and_is_upper_cased():
    assert wanted_country("gb", 0, "US") == "GB"


def test_the_devices_own_country_is_kept():
    assert wanted_country("", 0, "DE") == "DE"


def test_a_device_without_a_country_gets_us():
    assert wanted_country("", 1, "") == "US"


def test_the_wifi_tools_are_installed_before_anything_uses_them():
    names = list(wifi_tasks())
    assert names[0] == "TMSetup - WiFi Setup - Install the Wi-Fi tools"


def wifi_task_list():
    return load_role_yaml("tasks/wifi_setup.yml")


HOTSPOT_TASK = "TMSetup - WiFi Setup - Create or adopt the hotspot"
RADIO_TASK = "TMSetup - WiFi Setup - Turn the Wi-Fi radio on"


def test_the_old_wifi_check_is_removed_from_upgraded_devices():
    tasks = wifi_task_list()
    cron = next(t for t in tasks if "ansible.builtin.cron" in t)
    assert cron["ansible.builtin.cron"]["state"] == "absent"
    assert cron["ansible.builtin.cron"]["name"] == "Traffic Monitor Wifi Check"
    sudoers = next(t for t in tasks if "community.general.sudoers" in t)
    assert sudoers["community.general.sudoers"]["state"] == "absent"
    removed = [
        t for t in tasks
        if "ansible.builtin.file" in t and t["ansible.builtin.file"].get("state") == "absent"
    ]
    assert len(removed) == 1
    assert removed[0]["ansible.builtin.file"]["path"] == "{{ tmsetup_codedir }}/utils/{{ item }}"
    assert sorted(removed[0]["loop"]) == ["network-wlan-ap", "wlan_check.sh"]


def test_the_old_wifi_scripts_are_gone_from_the_repo():
    assert not (REPO / "utils" / "wlan_check.sh").exists()
    assert not (REPO / "utils" / "network-wlan-ap").exists()
    for path in ("tasks/wifi_setup.yml", "handlers/main.yml"):
        for task in load_role_yaml(path):
            text = str(task)
            if "state': 'absent'" in text:
                continue
            assert "wlan_check" not in text and "network-wlan-ap" not in text, task["name"]


def test_the_old_backup_script_is_removed_from_the_repo_and_the_device():
    assert not (REPO / "utils" / "backup").exists()
    tasks = load_role_yaml("tasks/base_setup.yml")
    names = [t["name"] for t in tasks]
    copy_at = names.index("TMSetup - Base Setup - Copy utils files to codedir")
    remove_at = names.index("TMSetup - Base Setup - Remove the old backup script")
    assert remove_at == copy_at + 1
    task = tasks[remove_at]
    assert task["become"] is True
    assert task["ansible.builtin.file"] == {
        "path": "{{ tmsetup_codedir }}/utils/backup",
        "state": "absent",
    }


def test_the_firewall_and_dns_files_come_before_the_hotspot_profile():
    tasks = wifi_task_list()
    index = {t["name"]: i for i, t in enumerate(tasks)}

    def dest_of(task):
        for module in ("ansible.builtin.template", "ansible.builtin.copy"):
            if module in task:
                return task[module]["dest"]
        return None

    position = {dest_of(t): i for i, t in enumerate(tasks) if dest_of(t)}
    hotspot = index[HOTSPOT_TASK]
    assert position["{{ tmsetup_etc_dir }}/hotspot-firewall.nft"] < hotspot
    assert position["/etc/NetworkManager/dnsmasq-shared.d/tm-hotspot.conf"] < hotspot
    assert position["/etc/systemd/system/tm-hotspot-firewall.service"] < hotspot
    assert position["{{ tmsetup_libexec_dir }}/tm-hotspot-setup"] < hotspot
    assert index[RADIO_TASK] > hotspot


def test_the_hotspot_task_hides_its_output_and_reports_change_from_the_helper():
    task = wifi_tasks()[HOTSPOT_TASK]
    assert task["no_log"] is True
    assert task["register"] == "tmsetup_wifi_hotspot_register"
    assert "from_json" in task["changed_when"] and "changed" in task["changed_when"]
    argv = task["ansible.builtin.command"]["argv"]
    assert argv[:3] == ["/usr/bin/python3", "-EP", "{{ tmsetup_libexec_dir }}/tm-hotspot-setup"]
    assert "{{ tmsetup_secrets_dir }}/hotspot_password" in argv
    assert "{{ tmsetup_hotspot_address }}/{{ tmsetup_hotspot_subnet.split('/')[1] }}" in argv


def test_the_hotspots_name_is_made_by_the_helper_and_never_from_the_serial():
    argv = wifi_tasks()[HOTSPOT_TASK]["ansible.builtin.command"]["argv"]
    assert argv[argv.index("--ssid-prefix") + 1] == "TM-"
    assert "--ssid" not in argv
    assert "tmsetup_raspberry_pi_serial" not in (ROLE / "tasks" / "wifi_setup.yml").read_text()


def test_the_hotspot_task_hands_the_helper_the_units_hostname():
    argv = wifi_tasks()[HOTSPOT_TASK]["ansible.builtin.command"]["argv"]
    assert argv[argv.index("--hostname") + 1] == "{{ ansible_facts['hostname'] }}"
    assert argv.index("--hostname") > argv.index("--ssid-prefix")


def test_the_radio_is_turned_on_only_when_the_hotspot_is_wanted():
    conditions = wifi_tasks()[RADIO_TASK]["when"]
    text = " ".join(conditions) if isinstance(conditions, list) else conditions
    assert "autoconnect" in text
    assert "tmsetup_wifi_hotspot_register" in text


def test_no_wifi_task_restarts_networkmanager_except_the_two_conf_files():
    notifying = {
        t["name"] for t in wifi_task_list() if "Restart NetworkManager service" in (t.get("notify") or [])
        or t.get("notify") == "Restart NetworkManager service"
    }
    assert notifying == {
        "TMSetup - WiFi Setup - Copy wifi powersave config",
        "TMSetup - WiFi Setup - Copy network connectivity check config",
    }


def test_the_firewall_unit_is_started_with_the_services():
    task = next(
        t for t in load_role_yaml("tasks/start_services.yml") if "tm-hotspot-firewall.service" in str(t)
    )
    systemd = task["ansible.builtin.systemd_service"]
    assert systemd["name"] == "{{ item }}"
    assert "tm-hotspot-firewall.service" in task["loop"]
    assert systemd["state"] == "started"
    assert systemd["enabled"] is True


def test_the_retry_timer_is_enabled_and_started_with_the_firewall():
    task = next(
        t for t in load_role_yaml("tasks/start_services.yml") if "tm-hotspot-firewall.service" in str(t)
    )
    assert task["loop"] == ["tm-hotspot-firewall.service", "tm-network-retry.timer"]
    assert task["ansible.builtin.systemd_service"]["daemon_reload"] is True
    assert task["ansible.builtin.systemd_service"]["enabled"] is True


def test_the_retry_script_and_its_units_are_installed_by_the_wifi_tasks():
    tasks = wifi_task_list()
    names = [t["name"] for t in tasks]
    script = tasks[names.index("TMSetup - WiFi Setup - Copy the Wi-Fi retry script")]["ansible.builtin.copy"]
    assert script["src"] == "tm-control/jobs/tm-network-retry"
    assert script["dest"] == "{{ tmsetup_libexec_dir }}/tm-network-retry"
    assert (script["owner"], script["group"], script["mode"]) == ("root", "root", "0755")
    units = tasks[names.index("TMSetup - WiFi Setup - Install the Wi-Fi retry units")]
    assert units["loop"] == ["tm-network-retry.service", "tm-network-retry.timer"]
    template = units["ansible.builtin.template"]
    assert template["src"] == "network/{{ item }}.j2" and template["dest"] == "/etc/systemd/system/{{ item }}"
    for item in units["loop"]:
        assert (ROLE / "templates/network" / f"{item}.j2").is_file()


def test_a_changed_firewall_file_reloads_rather_than_restarts():
    handler = next(h for h in load_role_yaml("handlers/main.yml") if h["name"] == "Reload the hotspot firewall")
    assert handler["ansible.builtin.systemd_service"]["state"] == "reloaded"
    assert handler["ansible.builtin.systemd_service"]["name"] == "tm-hotspot-firewall.service"
    firewall = next(t for t in wifi_task_list() if "hotspot-firewall.nft" in str(t.get("ansible.builtin.template", {})))
    assert firewall["notify"] == "Reload the hotspot firewall" or "Reload the hotspot firewall" in firewall["notify"]
    unit = (ROLE / "templates/network/tm-hotspot-firewall.service.j2").read_text()
    assert "ExecReload=" in unit


def test_the_firewall_unit_is_started_before_the_hotspot_profile_exists():
    tasks = wifi_task_list()
    names = [t["name"] for t in tasks]
    start = next(
        i for i, t in enumerate(tasks)
        if t.get("ansible.builtin.systemd_service", {}).get("name") == "tm-hotspot-firewall.service"
    )
    systemd = tasks[start]["ansible.builtin.systemd_service"]
    assert systemd["state"] == "started"
    assert systemd["enabled"] is True
    assert systemd["daemon_reload"] is True
    assert start > names.index("TMSetup - WiFi Setup - Install the hotspot firewall unit")
    assert start > names.index("TMSetup - WiFi Setup - Install the hotspot firewall rules")
    assert start < names.index(HOTSPOT_TASK)


def test_a_refusal_from_the_helper_stops_the_install_with_its_sentence():
    tasks = wifi_task_list()
    names = [t["name"] for t in tasks]
    helper = tasks[names.index(HOTSPOT_TASK)]
    assert helper["no_log"] is True
    assert helper["failed_when"] is False
    stop_name = "TMSetup - WiFi Setup - Stop if the hotspot couldn't be set up"
    assert names.index(stop_name) == names.index(HOTSPOT_TASK) + 1
    stop = tasks[names.index(stop_name)]
    assert "no_log" not in stop
    assert "tmsetup_wifi_hotspot_register.stderr" in stop["ansible.builtin.fail"]["msg"]
    assert stop["when"] == "tmsetup_wifi_hotspot_register.rc != 0"


def test_nothing_parses_the_helpers_output_when_it_refused():
    register = {"rc": 1, "stdout": "", "stderr": "No Wi-Fi device wlan0."}
    helper = wifi_tasks()[HOTSPOT_TASK]
    assert evaluate("{{ " + helper["changed_when"] + " }}", tmsetup_wifi_hotspot_register=register) is False
    ok = {"rc": 0, "stdout": '{"changed": true, "autoconnect": true}', "stderr": ""}
    assert evaluate("{{ " + helper["changed_when"] + " }}", tmsetup_wifi_hotspot_register=ok) is True
    radio = wifi_tasks()[RADIO_TASK]["when"]
    assert radio[0] == "tmsetup_wifi_hotspot_register.rc == 0"


def test_the_hotspots_dns_directory_is_created_before_the_dns_file():
    tasks = wifi_task_list()
    names = [t["name"] for t in tasks]
    made = tasks[names.index("TMSetup - WiFi Setup - Create the hotspot's DNS directory")]
    directory = made["ansible.builtin.file"]
    assert directory["path"] == "/etc/NetworkManager/dnsmasq-shared.d"
    assert directory["state"] == "directory"
    assert (directory["owner"], directory["group"], directory["mode"]) == ("root", "root", "0755")
    assert made["become"] is True
    assert names.index(made["name"]) < names.index("TMSetup - WiFi Setup - Make every name on the hotspot resolve to this device")


def test_no_installer_task_reads_the_hotspot_password():
    """The hotspot password stays in its root-only file: the one task that names it hands the helper the file's path
    after --password-file, and no other task, handler or template names it, so Ansible never holds its value."""
    mentions = []
    for path in sorted(ROLE.rglob("*")):
        if path.is_file() and not path.is_symlink() and "hotspot_password" in path.read_text(errors="replace"):
            mentions.append(path.relative_to(ROLE).as_posix())
    assert mentions == ["tasks/wifi_setup.yml"]
    tasks = [task for task in load_role_yaml("tasks/wifi_setup.yml") if "hotspot_password" in str(task)]
    (task,) = tasks
    argv = task["ansible.builtin.command"]["argv"]
    assert argv[argv.index("--password-file") + 1] == "{{ tmsetup_secrets_dir }}/hotspot_password"
    assert [arg for arg in argv if "hotspot_password" in arg] == ["{{ tmsetup_secrets_dir }}/hotspot_password"]
    assert "slurp" not in str(task) and "lookup" not in str(task)


def test_the_setup_code_notice_points_at_the_card():
    notice = load_role_yaml("tasks/main.yml")[-1]
    assert notice["name"] == "TMSetup - Main - Show the setup code"
    msg = " ".join(notice["ansible.builtin.debug"]["msg"].split())
    assert msg.endswith("The code works once. For the device's hotspot name and password, run sudo tm-control card on it.")
    assert "hotspot_password" not in msg and "tmsetup_secrets" not in msg


def test_the_default_upload_host_is_the_maintainers_server():
    """The role's two values for the maintainer's server agree, and neither is the old placeholder."""
    defaults = load_role_yaml("defaults/main.yml")
    role_vars = load_role_yaml("vars/main.yml")
    assert defaults["tmsetup_thingsboard_server"] == role_vars["tmsetup_sharing_maintainer_host"]
    assert defaults["tmsetup_thingsboard_server"] != "tb.server.com"
    assert role_vars["tmsetup_sharing_public_map_live"] is False


def test_the_upload_lists_file_is_copied_and_restarts_node_red():
    """settings.js reads upload-lists.json only when Node-RED starts, so a changed file restarts it, as a changed
    flows.json or settings.js does."""
    task = next(t for t in load_role_yaml("tasks/node-red-tm_setup.yml")
                if t["name"] == "TMSetup - Node-RED-TM Setup - Copy relevant static files for node red deployment")
    assert "node-red-tm/data/upload-lists.json" in task["loop"]
    assert task["notify"] == "Restart node-red-tm.service"


def test_the_reboot_flag_default_resolves_from_the_defaults_alone():
    """tmsetup.sh always passes the path; a run without it (the tests, an unattended run) gets the default."""
    defaults = load_role_yaml("defaults/main.yml")
    assert defaults["tmsetup_tmp_dir"] == "~/.tmsetup"
    # A template with text around the expression, which evaluate() leaves as it is; StrictUndefined fails on a typo
    path = jinja2.Environment(undefined=jinja2.StrictUndefined).from_string(defaults["tmsetup_reboot_touch_file"])
    assert path.render(**defaults) == "~/.tmsetup/reboot-required"


def test_the_node_red_lock_is_copied_beside_package_json_for_the_image_build():
    """The Containerfile copies both from data/ in the build folder, and npm ci installs what the lock lists."""
    task = next(t for t in load_role_yaml("tasks/node-red-tm_setup.yml")
                if t["name"] == "TMSetup - Node-RED-TM Setup - Copy relevant static files for node red deployment")
    assert {"node-red-tm/data/package.json", "node-red-tm/data/package-lock.json"} <= set(task["loop"])


def test_the_installer_sets_no_time_zone_unless_asked():
    """The device always has a zone (the imager's or the image's) and the Date and time page changes it, so a run of
    the installer sets the clock's zone only when `-z` gives one. A place's zone is a separate fact."""
    assert load_role_yaml("defaults/main.yml")["tmsetup_timezone"] == ""
    task = next(
        task for task in load_role_yaml("tasks/base_setup.yml")
        if task["name"] == "TMSetup - Base Setup - Set timezone"
    )
    assert task["when"] == ["not (tmsetup_update_mode | bool)", "tmsetup_timezone | length > 0"]
    assert task["community.general.timezone"]["name"] == "{{ tmsetup_timezone }}"

    def runs(**variables):
        return all(evaluate("{{ (" + condition + ") }}", **variables) for condition in task["when"])

    assert runs(tmsetup_update_mode=False, tmsetup_timezone="") is False
    assert runs(tmsetup_update_mode=False, tmsetup_timezone="Europe/Berlin") is True
    # an update never sets the clock's zone, even with one given
    assert runs(tmsetup_update_mode=True, tmsetup_timezone="Europe/Berlin") is False


# --- update mode ----------------------------------------------------------------------------------------------------
# `tmsetup_update_mode` installs from the files an earlier run staged under `tmsetup_update_stage_dir`: no internet,
# no package index, and nothing that asks a question.

STAGE = "/var/lib/traffic-monitor/update/stage"
UPDATE_VARS = {"tmsetup_update_stage_dir": STAGE, "tmsetup_dpkg_architecture": "arm64",
               "tmsetup_frigate_coral_model_file": "model.tflite", "tmsetup_tm_control_dir": "/usr/local/lib/traffic-monitor/tm-control",
               "tmsetup_tm_control_claim_register": {"stdout": "unclaimed"},
               # a zone given with -z, so the Set timezone task's own condition holds and only the switch decides
               "tmsetup_timezone": "Europe/Berlin"}
CORAL_PRESENT = {"edgetpu_pci": {"dev_path_available": True, "exists": True},
                 "edgetpu_usb": {"dev_path_available": False, "exists": False}}
CORAL_ABSENT = {"edgetpu_pci": {"dev_path_available": False, "exists": False},
                "edgetpu_usb": {"dev_path_available": False, "exists": False}}


def role_tasks(name):
    return {task["name"]: task for task in load_role_yaml(f"tasks/{name}.yml")}


def holds(task, update_mode, **extra):
    """True when every `when` of the task holds, with the update switch as given."""
    variables = {**UPDATE_VARS, "tmsetup_update_mode": update_mode, "tmsetup_detectors": CORAL_PRESENT, **extra}
    return all(evaluate("{{ (%s) }}" % condition if isinstance(condition, str) else condition, **variables)
               for condition in conditions(task))


UPDATE_SKIPS = [("main", "TMSetup - Main - Setup WiFI"), ("main", "TMSetup - Main - Detector - Install Detectors"),
                ("main", "TMSetup - Main - Show the setup code"), ("base_setup", "TMSetup - Base Setup - Set timezone")]


@pytest.mark.parametrize("file, name", UPDATE_SKIPS)
def test_update_mode_skips_what_an_update_must_not_touch(file, name):
    task = role_tasks(file)[name]
    assert not holds(task, True)
    assert holds(task, False)


BACKPORTS_ADD = "TMSetup - Base Setup - Add backports repository"
BACKPORTS_CHECK = "TMSetup - Base Setup - Check that apt can read its sources"
BACKPORTS_REMOVE_OLD = "TMSetup - Base Setup - Remove the old backports source file"
BACKPORTS_REFRESH = "TMSetup - Base Setup - Refresh the package index for backports"


def test_update_mode_never_refreshes_a_package_index():
    seen = []
    for file in ("base_setup", "podman_setup"):
        for task in load_role_yaml(f"tasks/{file}.yml"):
            if "ansible.builtin.apt" in task:
                seen.append(task["name"])
                update = evaluate(task["ansible.builtin.apt"].get("update_cache", False), tmsetup_update_mode=True)
                assert not update or not holds(task, True, tmsetup_backports_register={"changed": True}), task["name"]
    assert BACKPORTS_REFRESH in seen and len(seen) >= 6


def test_a_normal_run_still_refreshes_the_index_where_it_did():
    tasks = role_tasks("base_setup")
    aptitude = tasks["TMSetup - Base Setup - Install aptitude for better package management"]["ansible.builtin.apt"]
    assert evaluate(aptitude["update_cache"], tmsetup_update_mode=False) is True
    refresh = tasks[BACKPORTS_REFRESH]
    assert refresh["ansible.builtin.apt"] == {"update_cache": True}
    # the task above refreshes the index on every run, so this one is only for a source file that just changed
    assert holds(refresh, False, tmsetup_backports_register={"changed": True})
    assert not holds(refresh, False, tmsetup_backports_register={"changed": False})


def test_backports_is_one_source_file():
    """The .list file of installers before #533 goes: apt warns about a source that two files configure. It goes after
    the new file is there, so a run cut off in between leaves the device with backports."""
    tasks = role_tasks("base_setup")
    add = tasks[BACKPORTS_ADD]
    assert add["become"] is True and add["register"] == "tmsetup_backports_register"
    source = add["ansible.builtin.deb822_repository"]
    assert source["name"] == "backports"  # the module writes /etc/apt/sources.list.d/<name>.sources
    assert source["types"] == "deb"
    # it would run `apt update` and install python3-debian itself, in an update's switch too
    assert "install_python_debian" not in source
    assert source["uris"] == "http://deb.debian.org/debian" and source["components"] == "main"
    assert source["signed_by"] == "/usr/share/keyrings/debian-archive-keyring.gpg"
    assert fill(source["suites"], ansible_facts={"distribution_release": "trixie"}) == "trixie-backports"
    remove = tasks[BACKPORTS_REMOVE_OLD]
    assert remove["become"] is True and "when" not in remove
    assert remove["ansible.builtin.file"] == {"path": "/etc/apt/sources.list.d/backports.list", "state": "absent"}
    names = list(tasks)
    order = [BACKPORTS_ADD, BACKPORTS_CHECK, BACKPORTS_REMOVE_OLD, BACKPORTS_REFRESH,
             "TMSetup - Base Setup - Install required packages from backports"]
    assert names[names.index(BACKPORTS_ADD):][:5] == order


def test_the_installer_stops_when_apt_cannot_read_its_sources_with_the_new_file():
    """apt reads none of its sources when two of them list one suite with different Signed-By values, such as ours and
    a debian.sources that someone added backports to. The check runs in every mode, because it needs no internet, and
    reads only. As root, because for a file it may not read apt only warns."""
    guard = role_tasks("base_setup")[BACKPORTS_CHECK]
    assert set(guard) == {"name", "block", "rescue"}  # no condition, and nothing that ignores the failure
    (check,) = guard["block"]
    assert set(check) == {"name", "become", "ansible.builtin.command", "changed_when"}
    assert check["ansible.builtin.command"] == {"argv": ["apt-cache", "policy"]}
    assert check["become"] is True and check["changed_when"] is False


def test_a_source_file_apt_cannot_read_is_taken_back_before_the_installer_stops():
    """The old backports.list is still there at this point (test_backports_is_one_source_file holds the order), so the
    device ends with the sources it started with. A file from an earlier run isn't this run's to delete."""
    remove, stop = role_tasks("base_setup")[BACKPORTS_CHECK]["rescue"]
    assert remove["become"] is True
    assert remove["ansible.builtin.file"] == {"path": "/etc/apt/sources.list.d/backports.sources", "state": "absent"}
    for update_mode in (True, False):
        assert holds(remove, update_mode, tmsetup_backports_register={"changed": True})
        assert not holds(remove, update_mode, tmsetup_backports_register={"changed": False})
    assert set(stop) == {"name", "ansible.builtin.fail"}  # it always stops
    message = fill(stop["ansible.builtin.fail"]["msg"], ansible_facts={"distribution_release": "trixie"})
    for part in ("trixie-backports", "Signed-By", "/etc/apt/sources.list ", "/etc/apt/sources.list.d/"):
        assert part in message, part


def test_the_repository_modules_python_library_is_installed_first():
    """deb822_repository fails without python3-debian. In tmsetup_packages, an update downloads it before its switch."""
    names = list(role_tasks("base_setup"))
    assert "python3-debian" in load_role_yaml("vars/main.yml")["tmsetup_packages"]
    assert names.index("TMSetup - Base Setup - Install required packages") < names.index(BACKPORTS_ADD)


@pytest.mark.parametrize("playbook", ["setup.yml", "update_prepare.yml"])
def test_the_playbooks_load_without_a_deprecation_warning(playbook):
    """Ansible names a deprecated module when it loads the tasks, at the top of every run. A later Ansible removes the
    module, so replace it rather than hide the warning. A syntax check doesn't load a file reached through
    include_tasks, so a deprecated module in one of those isn't seen here."""
    result = subprocess.run(
        [sys.executable, "-m", "ansible", "playbook", "-i", "localhost", playbook, "--syntax-check"],
        cwd=REPO / "script" / "ansible", stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=120,
        env={**os.environ, "ANSIBLE_DEPRECATION_WARNINGS": "true"})
    assert result.returncode == 0, result.stderr
    assert "DEPRECATION" not in result.stdout + result.stderr


def fill(text, **variables):
    """A path or value with {{ variables }} inside it, filled in."""
    return _environment().from_string(text).render(**{**UPDATE_VARS, **variables})


def staged_twin(tasks, original_name):
    twin = tasks[original_name + " from the update's stage"]
    assert list(tasks).index(twin["name"]) == list(tasks).index(original_name) + 1
    return tasks[original_name], twin


def test_go2rtc_comes_from_the_stage_in_update_mode():
    tasks = role_tasks("go2rtc_setup")
    (download, twin) = staged_twin(tasks, "TMSetup - Go2rtc Setup - Install go2rtc driver")
    assert not holds(download, True) and holds(download, False)
    assert holds(twin, True) and not holds(twin, False)
    get_url, copy = download["ansible.builtin.get_url"], twin["ansible.builtin.copy"]
    assert copy["remote_src"] is True
    assert fill(copy["src"]) == f"{STAGE}/go2rtc_linux_arm64"
    for key in ("dest", "owner", "group", "mode"):
        assert copy[key] == get_url[key], key
    assert twin["become"] is True and twin["notify"] == download["notify"]


CORAL_TASKS = [("TMSetup - Frigate Setup - Coral TPU model - Download the open source yolov9 model", "model.tflite"),
               ("TMSetup - Frigate Setup - Coral TPU model - Download the labels for the open source yolov9 model",
                "labels-coco17.txt")]


@pytest.mark.parametrize("name, staged", CORAL_TASKS)
def test_the_coral_files_come_from_the_stage_in_update_mode(name, staged):
    tasks = role_tasks("frigate_setup")
    (download, twin) = staged_twin(tasks, name)
    assert not holds(download, True) and holds(download, False)
    assert holds(twin, True) and not holds(twin, False)
    # the same detector condition as the download's: no Coral, no files
    assert not holds(twin, True, tmsetup_detectors=CORAL_ABSENT)
    assert holds(download, False) and not holds(download, False, tmsetup_detectors=CORAL_ABSENT)
    get_url, copy = download["ansible.builtin.get_url"], twin["ansible.builtin.copy"]
    assert copy["remote_src"] is True
    assert fill(copy["src"]) == f"{STAGE}/coral/{staged}"
    for key in ("dest", "owner", "group", "mode"):
        assert copy.get(key) == get_url.get(key), key
    assert twin["become"] is True


def test_the_package_comes_from_the_staged_archive_in_update_mode():
    tasks = tm_control_setup_tasks()
    (copy_task, twin) = staged_twin(tasks, "TMSetup - tm-control Setup - Copy the tm_control package")
    assert not holds(copy_task, True) and holds(copy_task, False)
    assert holds(twin, True) and not holds(twin, False)
    copy, unarchive = copy_task["ansible.builtin.copy"], twin["ansible.builtin.unarchive"]
    assert unarchive["remote_src"] is True
    assert fill(unarchive["src"]) == f"{STAGE}/tm_control.tar"
    # the archive's one top-level entry is tm_control/, so it unpacks into the directory the copy fills
    assert unarchive["dest"] == copy["dest"].rstrip("/")
    for key in ("owner", "group", "mode"):
        assert unarchive[key] == copy[key], key
    assert twin["become"] is True and twin["notify"] == copy_task["notify"]


def test_pip_installs_offline_from_the_stage_in_update_mode():
    install = tm_control_setup_tasks()["TMSetup - tm-control Setup - Install pinned requirements"]
    argv = evaluate(install["ansible.builtin.command"]["argv"], **UPDATE_VARS, tmsetup_update_mode=True)
    normal = evaluate(install["ansible.builtin.command"]["argv"], **UPDATE_VARS, tmsetup_update_mode=False)
    assert "--no-index" not in normal and "--find-links" not in normal and not any("wheels" in arg for arg in normal)
    offline = ["--no-index", "--find-links", f"{STAGE}/wheels"]
    assert [arg for arg in argv if arg not in offline] == normal
    assert argv[argv.index("--no-index"):][:3] == offline
    assert "--require-hashes" in argv and argv[-1].endswith("requirements.lock")


def test_a_changed_lock_rebuilds_the_venv_in_every_mode():
    tasks = tm_control_setup_tasks()
    names = list(tasks)
    copy = tasks["TMSetup - tm-control Setup - Copy pinned requirements"]
    assert copy["register"] == "tmsetup_tm_control_lock_register"
    remove_name = "TMSetup - tm-control Setup - Remove the venv when its lock changed"
    remove = tasks[remove_name]
    assert remove["ansible.builtin.file"] == {"path": "{{ tmsetup_tm_control_dir }}/venv", "state": "absent"}
    assert remove["become"] is True and remove["when"] == "tmsetup_tm_control_lock_register is changed"
    assert names.index(copy["name"]) < names.index(remove_name) < names.index(
        "TMSetup - tm-control Setup - Create virtual environment")
    for changed in (True, False):
        assert holds(remove, False, tmsetup_tm_control_lock_register={"changed": changed}) is changed
        assert holds(remove, True, tmsetup_tm_control_lock_register={"changed": changed}) is changed


def test_update_mode_starts_the_revproxy_build_and_never_restarts_it():
    build = revproxy_tasks()["TMSetup - revproxy Setup - Build container"]["ansible.builtin.systemd_service"]
    for changed in (True, False):
        registers = {name: {"changed": changed} for name in BUILD_INPUTS}
        assert evaluate(build["state"], tmsetup_update_mode=True, **registers) == "started"
        assert evaluate(build["state"], tmsetup_update_mode=False, **registers) == ("restarted" if changed else "started")


def test_a_normal_run_is_unchanged():
    """With the switch off, the downloads and the copy run as they do on dev, and the twins don't."""
    assert holds(role_tasks("go2rtc_setup")["TMSetup - Go2rtc Setup - Install go2rtc driver"], False)
    assert holds(tm_control_setup_tasks()["TMSetup - tm-control Setup - Copy the tm_control package"], False)
    for name, _ in CORAL_TASKS:
        assert holds(role_tasks("frigate_setup")[name], False)
    for file, name in UPDATE_SKIPS:
        assert holds(role_tasks(file)[name], False), name
    defaults = load_role_yaml("defaults/main.yml")
    assert defaults["tmsetup_update_mode"] is False and defaults["tmsetup_update_stage_dir"] == ""


# --- The device's flows.json: the serial nodes of a radar whose port isn't there are switched off -------------------

NODE_RED_SETUP = "tasks/node-red-tm_setup.yml"
RADAR_PATHS = ["/dev/ttyACM0", "/dev/ttyACM1", "/dev/ttyACM2", "/dev/ttyACM3"]


def node_red_setup_tasks():
    return {task["name"]: task for task in load_role_yaml(NODE_RED_SETUP)}


def radar_port_facts(env_text=None, confirmed=None, radar_paths=RADAR_PATHS):
    """tmsetup_radar_env_ports and tmsetup_radars_missing as the two set_fact tasks build them, from the env file's
    text (None: no file, so its read is skipped) and the confirmed paths (None: no radar found)."""
    tasks = node_red_setup_tasks()
    ports_task = tasks["TMSetup - Node-RED-TM Setup - Find the port of each radar name"]
    missing_task = tasks["TMSetup - Node-RED-TM Setup - List the radar names whose port isn't there"]
    exists = env_text is not None
    slurp = ({"content": base64.b64encode(env_text.encode()).decode()} if exists
             else {"skipped": True, "changed": False})
    variables = {"tmsetup_node_red_env_stat_register": {"stat": {"exists": exists}},
                 "tmsetup_node_red_env_slurp_register": slurp, "tmsetup_radar_paths": radar_paths}
    if confirmed is not None:
        variables["tmsetup_radars_confirmed"] = confirmed
    for key, value in ports_task["vars"].items():
        variables[key] = evaluate(value, **variables)
    ports = evaluate(ports_task["ansible.builtin.set_fact"]["tmsetup_radar_env_ports"], **variables)
    missing = evaluate(missing_task["ansible.builtin.set_fact"]["tmsetup_radars_missing"],
                       **{**variables, "tmsetup_radar_env_ports": ports})
    return ports, missing


def test_the_ports_come_from_the_devices_env_file():
    env = ("TM_NR_TOKEN_KEY=placeholder\nTM_RADAR_SERIAL_PORT_00=/dev/ttyACM1\nTM_RADAR_SERIAL_PORT_01=/dev/ttyACM0\n"
           "TM_RADAR_SERIAL_PORT_02=/dev/ttyACM2\nTM_RADAR_SERIAL_PORT_03=/dev/ttyACM3\n")
    ports, missing = radar_port_facts(env, confirmed=["/dev/ttyACM1"])
    assert ports == {"TM_RADAR_SERIAL_PORT_00": "/dev/ttyACM1", "TM_RADAR_SERIAL_PORT_01": "/dev/ttyACM0",
                     "TM_RADAR_SERIAL_PORT_02": "/dev/ttyACM2", "TM_RADAR_SERIAL_PORT_03": "/dev/ttyACM3"}
    assert missing == ["TM_RADAR_SERIAL_PORT_01", "TM_RADAR_SERIAL_PORT_02", "TM_RADAR_SERIAL_PORT_03"]

    # No env file yet (a first install's check run): the role's paths, in order
    ports, missing = radar_port_facts(None, confirmed=["/dev/ttyACM1"])
    assert ports == dict(zip([f"TM_RADAR_SERIAL_PORT_{index:02d}" for index in range(4)], RADAR_PATHS))
    assert missing == ["TM_RADAR_SERIAL_PORT_00", "TM_RADAR_SERIAL_PORT_02", "TM_RADAR_SERIAL_PORT_03"]


def test_a_name_the_env_file_does_not_give_takes_the_roles_path():
    """A file without a name's line, or with spaces or a CR around the value, and a shorter tmsetup_radar_paths."""
    ports, missing = radar_port_facts("TM_RADAR_SERIAL_PORT_02= /dev/ttyACM0 \r\nOTHER=x\n",
                                      confirmed=["/dev/ttyACM0", "/dev/ttyACM1"])
    assert ports == {"TM_RADAR_SERIAL_PORT_00": "/dev/ttyACM0", "TM_RADAR_SERIAL_PORT_01": "/dev/ttyACM1",
                     "TM_RADAR_SERIAL_PORT_02": "/dev/ttyACM0", "TM_RADAR_SERIAL_PORT_03": "/dev/ttyACM3"}
    assert missing == ["TM_RADAR_SERIAL_PORT_03"]

    ports, missing = radar_port_facts("TM_RADAR_SERIAL_PORT_01=\n", radar_paths=["/dev/ttyACM0"])
    assert ports == {"TM_RADAR_SERIAL_PORT_00": "/dev/ttyACM0", "TM_RADAR_SERIAL_PORT_01": "",
                     "TM_RADAR_SERIAL_PORT_02": "", "TM_RADAR_SERIAL_PORT_03": ""}
    assert missing == [f"TM_RADAR_SERIAL_PORT_{index:02d}" for index in range(4)]  # no radar found at all


def test_the_env_file_is_read_after_it_is_written_and_never_printed():
    """It holds secrets: only its TM_RADAR_SERIAL_PORT_ lines are used, and neither the read nor the fact built
    from its text shows in the output (tmsetup.sh copies all of it into ~/tmsetup-*.log)."""
    tasks = load_role_yaml(NODE_RED_SETUP)
    names = [task["name"] for task in tasks]
    by_name = dict(zip(names, tasks))
    read = by_name["TMSetup - Node-RED-TM Setup - Read node-red-tm.env for the radar ports"]
    ports = by_name["TMSetup - Node-RED-TM Setup - Find the port of each radar name"]
    assert read["ansible.builtin.slurp"]["src"] == "{{ tmsetup_codedir }}/node-red-tm/node-red-tm.env"
    assert read["register"] == "tmsetup_node_red_env_slurp_register"
    assert read["when"] == "tmsetup_node_red_env_stat_register.stat.exists"
    assert (read["no_log"], read["become"]) == (True, True)
    assert ports["no_log"] is True
    order = [names.index(name) for name in (
        "TMSetup Node-RED-TM Setup - Add existing radars to list",  # sic: the task's name has no dash
        "TMSetup - Node-RED-TM Setup - Create Node-RED-TM Configs",
        "TMSetup - Node-RED-TM Setup - Check for node-red-tm.env",
        read["name"], ports["name"],
        "TMSetup - Node-RED-TM Setup - List the radar names whose port isn't there",
        "TMSetup - Node-RED-TM Setup - Write flows.json with the serial nodes of missing radars off",
        "TMSetup - Node-RED-TM Setup - Create Podman container and build Quadlets for tm-node-red",
    )]
    assert order == sorted(order)


def test_the_flows_task_keeps_the_path_owner_and_mode_and_restarts_node_red():
    task = node_red_setup_tasks()[
        "TMSetup - Node-RED-TM Setup - Write flows.json with the serial nodes of missing radars off"]
    assert task["become"] is True
    assert task["notify"] == "Restart node-red-tm.service"
    assert task["ansible.builtin.template"] == {
        "dest": "{{ tmsetup_codedir }}/node-red-tm/data/flows.json",
        "group": "{{ tmsetup_codegroup }}",
        "mode": "0644",
        "owner": "{{ tmsetup_codeowner }}",
        "src": "node-red-tm/flows.json.j2",
    }
    assert (ROLE / "templates" / "node-red-tm" / "flows.json.j2").is_file()
    template = (ROLE / "templates" / "node-red-tm" / "flows.json.j2").read_text()
    assert "lookup('ansible.builtin.file', 'container/node-red-tm/data/flows.json')" in template


def test_flows_json_is_no_longer_in_the_static_copy_loop():
    copy = node_red_setup_tasks()["TMSetup - Node-RED-TM Setup - Copy relevant static files for node red deployment"]
    assert "node-red-tm/data/flows.json" not in copy["loop"]
    assert "node-red-tm/data/flows_cred.json" in copy["loop"]
    writers = [task["name"] for task in load_role_yaml(NODE_RED_SETUP) if "flows.json" in str(task)]
    assert writers == ["TMSetup - Node-RED-TM Setup - Write flows.json with the serial nodes of missing radars off"]


# Jinja tests that Ansible works out on the computer running Ansible, as that user and without become, so on a run
# with -H, or by an account that can't read the install folder, they look at the wrong folder (#507).
CONTROLLER_PATH_TESTS = re.compile(r"\bis\s+(?:not\s+)?(?:exists|file|directory|link|mount|same_file)\b")


def _task_lists(tasks):
    for task in tasks or []:
        yield task
        for key in ("block", "rescue", "always"):
            yield from _task_lists(task.get(key))


def test_no_task_tests_a_path_on_the_computer_running_ansible():
    found = []
    for path in sorted((ROLE / "tasks").glob("*.yml")) + [ROLE / "handlers/main.yml"]:
        for task in _task_lists(load_role_yaml(path.relative_to(ROLE))):
            conditions = task.get("when", [])
            for condition in conditions if isinstance(conditions, list) else [conditions]:
                if CONTROLLER_PATH_TESTS.search(str(condition)):
                    found.append(f"{path.name}: {task.get('name')}")
    assert found == []


def test_the_hailo_driver_clone_is_skipped_when_the_pi_has_it():
    """The skip reads the folder on the Pi, as root: the code owner's install folder is 0750 (#507)."""
    tasks = load_role_yaml("tasks/hailo8_setup.yml")
    names = [task["name"] for task in tasks]
    (look,) = [task for task in tasks if "ansible.builtin.stat" in task]
    (clone,) = [task for task in tasks if "ansible.builtin.git" in task]
    assert names.index(look["name"]) < names.index(clone["name"])
    assert look["become"] is True
    assert look["ansible.builtin.stat"] == {"path": "{{ tmsetup_hailo_driver_dir }}"}
    assert look["register"] == "tmsetup_hailo_driver_dir_register"
    assert clone["when"] == "not tmsetup_hailo_driver_dir_register.stat.exists"


# --- The as-installed copies of the two settings files, which the seal puts back ------------------------------------

COPIES = {"frigate": ("TMSetup - Frigate Setup - Keep the as-installed copy of Frigate's settings",
                      "tmsetup_frigate_configs_register", "frigate/config/config.yml", "frigate-config.yml"),
          "node-red": ("TMSetup - Node-RED-TM Setup - Keep the as-installed copy of Node-RED's settings",
                       "tmsetup_node_red_configs_register", "node-red-tm/config/config.yml", "node-red-config.yml")}
COPY_FILES = {"frigate": "tasks/frigate_setup.yml", "node-red": NODE_RED_SETUP}


@pytest.fixture(params=sorted(COPIES))
def service(request):
    return request.param


def _copy_tasks(service):
    """The task file's tasks in order, and the index of the copy task."""
    tasks = load_role_yaml(COPY_FILES[service])
    names = [task["name"] for task in tasks]
    return tasks, names.index(COPIES[service][0])


@pytest.mark.parametrize("force, changed, kept", [(False, True, True), (True, False, True), (False, False, False)],
                         ids=["first-install", "with-f", "plain-run"])
def test_the_settings_are_copied_on_a_first_install_and_with_f(service, force, changed, kept):
    tasks, at = _copy_tasks(service)
    _, register, _, _ = COPIES[service]
    for task in (tasks[at - 1], tasks[at]):
        result = evaluate("{{ %s }}" % task["when"], tmsetup_force_configs=force,
                          **{register: {"results": [{"changed": changed}, {"changed": False}]}})
        assert bool(result) is kept


def test_the_copy_is_roots_alone(service):
    tasks, at = _copy_tasks(service)
    _, _, file, name = COPIES[service]
    assert tasks[at]["become"] is True
    assert tasks[at]["ansible.builtin.copy"] == {
        "remote_src": True, "src": "{{ tmsetup_codedir }}/" + file,
        "dest": "{{ tmsetup_as_installed_dir }}/" + name, "owner": "root", "group": "root", "mode": "0600"}
    folder = tasks[at - 1]
    assert folder["become"] is True
    assert folder["ansible.builtin.file"] == {
        "path": "{{ tmsetup_as_installed_dir }}", "state": "directory", "owner": "root", "group": "root",
        "mode": "0700"}


def test_the_copy_is_taken_right_after_the_render(service):
    tasks, at = _copy_tasks(service)
    _, register, file, _ = COPIES[service]
    render = tasks[at - 2]
    assert render["register"] == register
    assert render["loop"][0] == {"frigate": file, "node-red": "config/config.yml"}[service]
    assert "ansible.builtin.template" in render


def test_frigates_copy_is_taken_before_its_settings_are_migrated():
    files = [(task.get("ansible.builtin.import_tasks") or {}).get("file") for task in load_role_yaml("tasks/main.yml")]
    assert files.index("frigate_setup.yml") < files.index("frigate_credentials.yml")


def test_the_as_installed_folder_is_beside_the_manifest():
    assert load_role_yaml("vars/main.yml")["tmsetup_as_installed_dir"] == "{{ tmsetup_etc_dir }}/as-installed"
