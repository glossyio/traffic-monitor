"""Render tmsetup templates and check what the device gets. Off-device; no Ansible run needed."""

import ast
import configparser
import json
import re
import subprocess
from pathlib import Path

import pins
import pytest
import yaml
from required_tools import missing_tool, needs
from tmsetup_render import REPO, load_role_yaml, render

needs_node = needs("node")

LOCATIONS = load_role_yaml("vars/main.yml")["tmsetup_revproxy_locations"]


def location(name):
    return render(f"container/revproxy/tm/locations/{name}.j2", **load_role_yaml("vars/main.yml"))


def test_data_export_downloads_are_proxied_to_node_red():
    """ui-database's download links are root-relative (/storefiles?files=...), so they need their own location (#211)."""
    assert "storefiles.conf" in LOCATIONS
    conf = location("storefiles.conf")
    assert "location /storefiles {" in conf
    assert "proxy_pass http://127.0.0.1:1880;" in conf
    assert "proxy_buffering off;" in conf
    assert "proxy_read_timeout 30m;" in conf


def published_ports(unit_text):
    return [line.split("=", 1)[1] for line in unit_text.splitlines() if line.startswith("PublishPort=")]


def test_pod_publishes_app_ports_on_loopback_only():
    pod = render("container/traffic-monitor.pod.j2", tmsetup_mqtt_lan_open=False)
    assert published_ports(pod) == [
        "127.0.0.1:1880:1880",
        "127.0.0.1:1883:1883",
        "127.0.0.1:5000:5000",
        "127.0.0.1:8971:8971",
    ]


def test_pod_opens_mqtt_to_the_network_only_with_a_broker_login():
    # Task 10 sets tmsetup_mqtt_lan_open when node-red-tm.env has a broker login
    pod = render("container/traffic-monitor.pod.j2", tmsetup_mqtt_lan_open=True)
    assert "1883:1883" in published_ports(pod)
    assert "127.0.0.1:1883:1883" not in published_ports(pod)


HANDOVER_DIR = load_role_yaml("vars/main.yml").get("tmsetup_tm_control_handover_dir", "")
DEVICES_FILE = "/run/traffic-monitor/node-red-devices.env"
DEVICES_LAST = "/var/lib/traffic-monitor/node-red-devices.last"
DEVICES_WAIT = 15
QUADLET = next((p for p in ("/usr/libexec/podman/quadlet", "/usr/lib/podman/quadlet") if Path(p).exists()), None)


def node_red_unit():
    return render(
        "container/node-red-tm/node-red-tm.container.j2",
        tmsetup_codedir="/opt/traffic-monitor",
        tmsetup_codeowner="tmowner",
        tmsetup_codegroup="tmgroup",
        tmsetup_codeowner_uid=1000,
        tmsetup_tm_control_handover_dir=HANDOVER_DIR,
        tmsetup_libexec_dir=load_role_yaml("vars/main.yml")["tmsetup_libexec_dir"],
        tmsetup_radar_paths=load_role_yaml("defaults/main.yml")["tmsetup_radar_paths"],
    ).splitlines()


def migration_starts():
    """The ExecStartPre= lines that run the schema and the config conversions, without the folder's and the radar
    ports' list."""
    return [line for line in node_red_unit()
            if line.startswith("ExecStartPre=") and HANDOVER_DIR not in line and DEVICES_FILE not in line]


def test_node_red_converts_a_bearing_at_its_start_after_the_schema():
    """The installer's pass may not change a key that a running engine compares: the old Node-RED is still up then,
    and its config watch would start a deployment. So the start converts config.yml's bearing, before any flow runs,
    as the code owner (who owns config.yml), and a failure never keeps Node-RED down: the flows read a bearing too."""
    starts = migration_starts()
    assert len(starts) == 7
    assert all(line.startswith("ExecStartPre=-") for line in starts)
    assert "tmdb_migrate.py" in starts[0]
    assert starts[1] == (
        "ExecStartPre=-/usr/sbin/runuser -u tmowner -- /usr/bin/timeout 60 /usr/local/bin/tm-control migrate "
        "--node-red-headings /opt/traffic-monitor/node-red-tm/config/config.yml"
    )


def test_node_red_sees_the_handover_folder_read_only():
    """The control app puts a download's chosen pictures in a folder under its state directory, and Node-RED's tar
    reads them there: the container gets the folder at /handover and can't write to it."""
    volumes = [line for line in node_red_unit() if line.startswith("Volume=") and HANDOVER_DIR in line]
    assert volumes == ["Volume=/var/lib/tm-control/handover:/handover:ro"]


def test_node_red_makes_the_handover_folder_again_before_each_start():
    """Podman can't start a container whose mount source is missing, so a folder removed by hand mustn't keep Node-RED
    down (counting stops with it): the unit makes the folder before every start, first, and ignores a failure."""
    unit = node_red_unit()
    service = unit[unit.index("[Service]"):]
    pre = [line for line in service if line.startswith("ExecStartPre=") and HANDOVER_DIR in line]
    assert pre == ["ExecStartPre=-/usr/bin/install -d -o tmowner -g tmgroup -m 0700 /var/lib/tm-control/handover"]
    first = [line for line in service if line.startswith("ExecStartPre=")][0]
    assert first == pre[0]
    source = [line for line in unit if line.startswith("Volume=") and HANDOVER_DIR in line][0].split("=", 1)[1].split(":")[0]
    assert pre[0].split()[-1] == source


def test_node_red_moves_a_hand_set_cosine_angle_at_its_start_after_the_headings():
    """Every start of Node-RED converts an old file, after the headings' line and before any flow runs, rather than
    the installer's pass once, so a config.yml put back from an old backup is converted too."""
    unit = node_red_unit()
    starts = [line for line in unit if line.startswith("ExecStartPre=") and HANDOVER_DIR not in line]
    assert starts[2] == (
        "ExecStartPre=-/usr/sbin/runuser -u tmowner -- /usr/bin/timeout 60 /usr/local/bin/tm-control migrate "
        "--node-red-cosine /opt/traffic-monitor/node-red-tm/config/config.yml"
    )
    assert unit.index(starts[1]) < unit.index(starts[2])
    above = []
    for line in reversed(unit[:unit.index(starts[2])]):
        if not line.startswith("#"):
            break
        above.append(line)
    comment = " ".join(above)
    assert "installer" in comment and "backup" in comment
    assert "config watch" not in comment


def test_node_red_renames_the_streets_keys_at_its_start_after_the_cosine_line():
    """Every start of Node-RED renames the street's keys in an old file, after the cosine line and before any flow
    runs, so a config.yml put back from an older backup is converted too. The installer's pass doesn't: it runs while
    the old Node-RED is up, whose engine would read no street and rewrite the open row with empty street facts."""
    unit = node_red_unit()
    starts = migration_starts()
    assert starts[3] == (
        "ExecStartPre=-/usr/sbin/runuser -u tmowner -- /usr/bin/timeout 60 /usr/local/bin/tm-control migrate "
        "--node-red-street /opt/traffic-monitor/node-red-tm/config/config.yml"
    )
    assert unit.index(starts[2]) < unit.index(starts[3])
    above = []
    for line in reversed(unit[:unit.index(starts[3])]):
        if not line.startswith("#"):
            break
        above.append(line)
    comment = " ".join(above)
    assert "backup" in comment and "every start" in comment
    assert "Node-RED anyway" in comment


def test_node_red_moves_a_hand_set_radar_setting_at_its_start_after_the_street_line():
    """Every start of Node-RED moves a hand-set R>, M>, or speed unit command into the radar's key, after the cosine
    and street lines (the cosine step reads the list first) and before any flow runs, so a config.yml put back from an
    older backup is converted too."""
    unit = node_red_unit()
    starts = migration_starts()
    assert starts[4] == (
        "ExecStartPre=-/usr/sbin/runuser -u tmowner -- /usr/bin/timeout 60 /usr/local/bin/tm-control migrate "
        "--node-red-radar-settings /opt/traffic-monitor/node-red-tm/config/config.yml"
    )
    assert unit.index(starts[3]) < unit.index(starts[4]) < unit.index(starts[5])
    above = []
    for line in reversed(unit[:unit.index(starts[4])]):
        if not line.startswith("#"):
            break
        above.append(line)
    comment = " ".join(above)
    assert "backup" in comment and "every start" in comment
    assert "Node-RED anyway" in comment


def test_node_red_removes_a_sensors_own_coordinates_at_its_start_after_the_radar_settings_line():
    """Every start of Node-RED removes lat and lon from a sensor's own deployment block, before any flow runs, so a
    config.yml put back from an older backup is converted too. The installer's pass doesn't: it runs while the old
    Node-RED is up, and v0.7.1's engine starts a new deployment when a sensor's lat or lon changes."""
    unit = node_red_unit()
    starts = migration_starts()
    assert starts[5] == (
        "ExecStartPre=-/usr/sbin/runuser -u tmowner -- /usr/bin/timeout 60 /usr/local/bin/tm-control migrate "
        "--node-red-coordinates /opt/traffic-monitor/node-red-tm/config/config.yml"
    )
    assert unit.index(starts[4]) < unit.index(starts[5]) < unit.index(starts[6])
    above = []
    for line in reversed(unit[:unit.index(starts[5])]):
        if not line.startswith("#"):
            break
        above.append(line)
    comment = " ".join(above)
    assert "installer" in comment and "0.7.1" in comment
    assert "backup" in comment and "every start" in comment
    assert "Node-RED anyway" in comment


def test_node_red_replaces_the_serial_in_old_rows_at_its_start():
    """Every start of Node-RED puts the device id in place of the serial number in deployment rows written before the
    id existed, after the schema's line and before any flow runs, so a database put back from an older copy is
    converted too. It reads two lines of the env file and prints a count, never a value."""
    unit = node_red_unit()
    starts = migration_starts()
    assert starts[6] == (
        "ExecStartPre=-/usr/sbin/runuser -u tmowner -- /usr/bin/timeout 30 /usr/bin/python3 "
        "/opt/traffic-monitor/node-red-tm/schema/tmdb_device_id.py --db /opt/traffic-monitor/node-red-tm/db/tmdb.sqlite "
        "--env /opt/traffic-monitor/node-red-tm/node-red-tm.env"
    )
    assert unit.index(starts[0]) < unit.index(starts[6])
    above = []
    for line in reversed(unit[:unit.index(starts[6])]):
        if not line.startswith("#"):
            break
        above.append(line)
    comment = " ".join(above)
    assert "backup" in comment and "never a value" in comment


def seconds(limit):
    """A limit as systemd or timeout(1) writes it here: whole seconds, or with an m, min, or s suffix, or several such
    parts with a space between, as systemd adds them up."""
    if " " in limit:
        return sum(seconds(part) for part in limit.split())
    for suffix, factor in (("min", 60), ("m", 60), ("s", 1)):
        if limit.endswith(suffix):
            return int(limit[:-len(suffix)]) * factor
    return int(limit)


def test_node_reds_start_lines_fit_its_start_timeout():
    """Every start line has its own limit, and together they leave 90 s of the unit's start timeout for Node-RED
    itself, so a slow migration or conversion ends with its own message, not with systemd stopping the start."""
    unit = node_red_unit()
    [timeout] = [line.split("=", 1)[1] for line in unit if line.startswith("TimeoutStartSec=")]
    limits = []
    for line in migration_starts():
        assert "/usr/bin/timeout " in line
        limits.append(seconds(line.split("/usr/bin/timeout ", 1)[1].split()[0]))
    # The radar ports' step has no timeout(1): its only wait is its --wait for a port the last start passed.
    [step] = [line for line in unit if line.startswith("ExecStartPre=") and "tm-node-red-devices" in line]
    words = step.split()
    limits.append(int(words[words.index("--wait") + 1]))
    assert sum(limits) <= seconds(timeout) - 90


def test_node_reds_unit_names_no_radar_port():
    """A listed port that is missing keeps Podman from starting the container, and the broker and every count with
    it, so the installer writes none; the optional form is checked when the unit is generated, not at a start."""
    assert not [line for line in node_red_unit() if line.startswith("AddDevice=")]
    template = (REPO / "container" / "node-red-tm" / "node-red-tm.container.j2").read_text()
    assert "tmsetup_radars_confirmed" not in template


def test_node_red_is_given_the_radar_ports_that_exist_at_each_start():
    unit = node_red_unit()
    container, service = unit[unit.index("[Container]"):unit.index("[Service]")], unit[unit.index("[Service]"):]
    assert "PodmanArgs=$TM_NODE_RED_DEVICES" in container
    assert f"EnvironmentFile=-{DEVICES_FILE}" in service
    pre = [line for line in service if line.startswith("ExecStartPre=")]
    assert pre[-2:] == [
        f"ExecStartPre=-/usr/bin/rm -f {DEVICES_FILE}",
        "ExecStartPre=-/usr/bin/python3 -EP /usr/local/libexec/traffic-monitor/tm-node-red-devices "
        f"--out {DEVICES_FILE} --last {DEVICES_LAST} --wait {DEVICES_WAIT} /dev/ttyACM0 /dev/ttyACM1 /dev/ttyACM2 "
        "/dev/ttyACM3",
    ]
    assert "Restart=on-failure" in service
    above = []
    for line in reversed(unit[:unit.index(pre[-2])]):
        if not line.startswith("#"):
            break
        above.append(line)
    comment = " ".join(above)
    assert "last" in comment and "Node-RED anyway" in comment


def test_the_last_starts_list_is_kept_in_the_folder_the_installer_makes():
    """The step never makes a folder; the one the last start's list is kept in is the update folder's, which the
    installer makes (revproxy_setup.yml) under every edge tag."""
    assert str(Path(DEVICES_LAST).parent) == str(Path(load_role_yaml("vars/main.yml")["tmsetup_update_dir"]).parent)


def test_node_reds_unit_keeps_the_run_folder_the_network_jobs_use():
    """The Wi-Fi jobs keep their lock and files in /run/traffic-monitor; a stop of Node-RED must not remove them."""
    unit = node_red_unit()
    service = unit[unit.index("[Service]"):]
    assert "RuntimeDirectory=traffic-monitor" in service and "RuntimeDirectoryPreserve=yes" in service


def test_quadlet_leaves_the_variable_for_systemd(tmp_path):
    """A Quadlet dry run of the lines under test: the variable reaches ExecStart= as written, no --device is baked
    in, and the [Service] lines are passed on. Of [Container] only ContainerName= and PodmanArgs= are kept, with
    Image=localhost/node-red-tm:test: the CI runner's Podman 4 doesn't know .build images, and may not know every
    other key of the unit."""
    if QUADLET is None:
        missing_tool("no Quadlet generator on this machine (install podman)")
    unit, section = [], None
    for line in node_red_unit():
        if line.startswith("["):
            section = line
            unit.append(line)
            if line == "[Container]":
                unit.append("Image=localhost/node-red-tm:test")
        elif section != "[Container]" or line.startswith(("ContainerName=", "PodmanArgs=")):
            unit.append(line)
    units = tmp_path / "units"
    units.mkdir()
    (units / "node-red-tm.container").write_text("\n".join(unit) + "\n")
    result = subprocess.run([QUADLET, "-dryrun"], env={"QUADLET_UNIT_DIRS": str(units), "PATH": "/usr/bin:/bin"},
                            capture_output=True, text=True)
    exec_start = next(line for line in result.stdout.splitlines() if line.startswith("ExecStart="))
    assert " $TM_NODE_RED_DEVICES " in exec_start and "--device" not in exec_start
    lines = result.stdout.splitlines()
    assert f"EnvironmentFile=-{DEVICES_FILE}" in lines and "RuntimeDirectoryPreserve=yes" in lines
    assert "error" not in result.stderr.lower(), result.stderr


def revproxy_unit():
    return render(
        "container/revproxy/revproxy.container.j2",
        tmsetup_codedir="/opt/traffic-monitor",
        tmsetup_update_dir=load_role_yaml("vars/main.yml")["tmsetup_update_dir"],
        tmsetup_revproxy_config_mounts=load_role_yaml("vars/main.yml")["tmsetup_revproxy_config_mounts"],
    ).splitlines()


def test_revproxy_runs_on_the_host_network_outside_the_pod():
    unit = revproxy_unit()
    assert "Network=host" in unit
    assert not any(line.startswith("Pod=") for line in unit)


def test_revproxy_keeps_its_bind_mounted_config():
    unit = revproxy_unit()
    assert "Volume=/opt/traffic-monitor/revproxy/nginx.conf:/etc/nginx/nginx.conf:ro" in unit
    assert "Volume=/opt/traffic-monitor/revproxy/tm:/etc/nginx/tm:ro" in unit


def test_the_revproxy_sees_the_update_folder_read_only():
    """nginx tells a switch under way from the update's resume marker, so it must see the folder, and never write."""
    update_dir = load_role_yaml("vars/main.yml")["tmsetup_update_dir"]
    volumes = [line for line in revproxy_unit() if line.startswith("Volume=") and update_dir in line]
    assert volumes == [f"Volume={update_dir}:{update_dir}:ro"]


def test_the_revproxy_makes_the_update_folder_again_before_each_start():
    """Podman can't start a container whose mount source is missing, so a folder removed by hand mustn't keep the
    only web server down: the unit makes it before every start, and a failure of that step is ignored."""
    update_dir = load_role_yaml("vars/main.yml")["tmsetup_update_dir"]
    unit = revproxy_unit()
    service = unit[unit.index("[Service]"):]
    pre = [line for line in service if line.startswith("ExecStartPre=") and update_dir in line]
    assert pre == [f"ExecStartPre=-/usr/bin/mkdir -p {update_dir}"]
    source = [line for line in unit if line.startswith("Volume=") and update_dir in line][0].split("=", 1)[1].split(":")[0]
    assert pre[0].split()[-1] == source


def test_revproxy_keeps_retrying_while_port_80_is_still_taken():
    """Retry for a few minutes while the old pod releases port 80 during an upgrade, then fail visibly."""
    unit = revproxy_unit()
    unit_section = unit[:unit.index("[Container]")]
    assert "StartLimitIntervalSec=300" in unit_section
    assert "StartLimitBurst=20" in unit_section
    assert "StartLimitIntervalSec=0" not in unit
    assert "RestartSec=5" in unit


def test_revproxy_starts_after_tm_control_but_not_only_with_it():
    """At boot nginx waits for tm-control, softly: a failed tm-control or a stopped pod never keeps it down."""
    unit = revproxy_unit()
    unit_section = unit[:unit.index("[Container]")]
    assert "Wants=tm-control.service" in unit_section
    assert "After=tm-control.service" in unit_section
    hard = ("Requires=", "Requisite=", "BindsTo=", "PartOf=")
    assert not [line for line in unit if line.startswith(hard)]
    assert not [line for line in unit_section if "traffic-monitor" in line or ".pod" in line]  # nothing on the pod


@pytest.mark.parametrize("name", LOCATIONS)
def test_no_location_goes_through_host_containers_internal(name):
    assert "host.containers.internal" not in location(name)


# Which login check each app's location includes. Viewers may open the dashboards and Frigate; the Node-RED editor,
# the camera feeds, and the database downloads are for administrators.
APP_LOCATIONS = {
    "dashboard.conf": "auth-viewer",
    "frigate.conf": "auth-viewer",
    "go2rtc.conf": "auth-admin",
    "legacy-ui.conf": "auth-viewer",
    "nodered.conf": "auth-admin",
    "storefiles.conf": "auth-admin",
}
TM_CONTROL_LOCATIONS = {"tm-control-ui.conf", "tm-control-api.conf", "tm-control-auth.conf"}
IDENTITY_VARIABLES = ["tm_user", "tm_role", "tm_nr_token", "tm_frigate_secret", "tm_redirect"]


def snippet(name):
    return render(f"container/revproxy/tm/snippets/{name}.j2")


def nginx_main_conf(hostname="tm-ab12"):
    """nginx.conf as the role renders it: with the role's variables and the host's hostname fact."""
    variables = {**load_role_yaml("defaults/main.yml"), **load_role_yaml("vars/main.yml")}
    return render("container/revproxy/nginx.conf.j2", ansible_facts={"hostname": hostname}, **variables)


def location_block(conf, header):
    """One location block's text, from its header to the first closing brace at the start of a line."""
    start = conf.index(header)
    return conf[start:conf.index("\n}", start) + 2]


def test_every_listed_location_is_an_app_or_tm_control():
    """A new app location must be added to APP_LOCATIONS, so it can't ship without a login check."""
    assert set(LOCATIONS) == set(APP_LOCATIONS) | TM_CONTROL_LOCATIONS


def top_level_blocks(conf):
    """(header, body) for each top-level { } block of an nginx file, skipping comments and quoted text."""
    blocks, depth, header, body, quote, i = [], 0, "", "", None, 0
    while i < len(conf):
        char = conf[i]
        if quote is None and char == "#":
            i = conf.find("\n", i)
            i = len(conf) if i < 0 else i
            continue
        if quote is None and char in "\"'":
            quote = char
        elif char == quote and conf[i - 1] != "\\":
            quote = None
        elif quote is None and char == "{":
            depth += 1
            if depth == 1:
                i += 1
                continue
        elif quote is None and char == "}":
            depth -= 1
            if depth == 0:
                blocks.append((" ".join(header.split()), body))
                header, body = "", ""
                i += 1
                continue
        if depth == 0:
            header = "" if char == ";" else header + char
        else:
            body += char
        i += 1
    assert depth == 0 and quote is None
    return blocks


def test_top_level_blocks_reads_nested_blocks_and_ignores_braces_in_comments_and_quotes():
    conf = 'location /a/ {\n    if ($x ~ "{") { return 403; }  # }\n    include x;\n}\nlocation ~ "^/b" { return 403; }\n'
    assert top_level_blocks(conf) == [
        ("location /a/", '\n    if ($x ~ "{") { return 403; }  \n    include x;\n'),
        ('location ~ "^/b"', " return 403; "),
    ]


def only_returns(body):
    return re.fullmatch(r"\s*return \d{3};\s*", body) is not None


@pytest.mark.parametrize("name, auth", APP_LOCATIONS.items())
def test_every_app_location_block_includes_exactly_one_auth_snippet_or_only_returns(name, auth):
    """Per location block, so a second block in the same file can't proxy without a login check."""
    blocks = top_level_blocks(location(name))
    assert blocks and all(header.startswith("location ") for header, _ in blocks)
    for header, body in blocks:
        if only_returns(body):
            continue
        assert body.count("/etc/nginx/tm/snippets/auth-") == 1, header
        assert f"include /etc/nginx/tm/snippets/{auth}.conf;" in body, header
    assert any(not only_returns(body) for _, body in blocks)


def test_feeds_checks_the_login_before_its_rules_and_the_api_denial_stays_as_it_is():
    conf = location("go2rtc.conf")
    feeds = location_block(conf, "location /feeds/ {")
    assert feeds.index("include /etc/nginx/tm/snippets/auth-admin.conf;") < feeds.index("if (")
    denied = conf[conf.index("location ~ "):]
    assert "auth-" not in denied and "proxy_pass" not in denied


@pytest.mark.parametrize("name", list(APP_LOCATIONS))
def test_no_app_location_adds_its_own_headers(name):
    """The snippet's add_header Set-Cookie must be the location's only add_header, or the two would interact."""
    assert "add_header" not in location(name)


def test_tm_control_locations_are_listed_and_the_home_page_is_gone():
    nginx_conf = nginx_main_conf()
    assert TM_CONTROL_LOCATIONS <= set(LOCATIONS)
    assert "location / " not in nginx_conf
    assert "include /etc/nginx/tm/locations/*.conf;" in nginx_conf
    assert not (REPO / "container/revproxy/html/index.html.j2").exists()


def test_redirects_keep_the_port_the_browser_used():
    """Relative Location headers, so the login redirect works behind a port-forward or an SSH tunnel."""
    (server,) = [body for header, body in top_level_blocks(nginx_main_conf()) if header == "http"]
    assert "absolute_redirect off;" in dict(top_level_blocks(server))["server"]


def test_snippets_are_listed():
    assert load_role_yaml("vars/main.yml")["tmsetup_revproxy_snippets"] == [
        "proxy-common.conf", "auth-viewer.conf", "auth-admin.conf", "home-button.conf",
    ]


HOME_BUTTON = "include /etc/nginx/tm/snippets/home-button.conf;"
PAGE_LOCATIONS = ["dashboard.conf", "frigate.conf", "go2rtc.conf", "legacy-ui.conf", "nodered.conf"]


@pytest.mark.parametrize("name", LOCATIONS)
def test_only_the_apps_with_pages_get_the_home_button(name):
    assert location(name).count(HOME_BUTTON) == (1 if name in PAGE_LOCATIONS else 0)


def test_home_button_snippet_adds_one_script_line_and_no_header():
    lines = [line.strip() for line in snippet("home-button.conf").splitlines()]
    assert "sub_filter '</head>' '<script src=\"/home-button.js\" defer></script></head>';" in lines
    assert "sub_filter_once on;" in lines
    assert "proxy_set_header Accept-Encoding $tm_page_encoding;" in lines
    assert "proxy_set_header If-None-Match $tm_page_if_none_match;" in lines
    assert "proxy_set_header If-Modified-Since $tm_page_if_modified_since;" in lines
    assert not [line for line in lines if line.startswith("add_header")]


@pytest.mark.parametrize("variable, browser_value", [
    ("tm_page_encoding", "$http_accept_encoding"),
    ("tm_page_if_none_match", "$http_if_none_match"),
    ("tm_page_if_modified_since", "$http_if_modified_since"),
])
def test_only_a_page_load_drops_the_browser_header(variable, browser_value):
    """A page load asks for an uncompressed, whole answer (no 304), so the script line can be added."""
    lines = [line.strip() for line in nginx_main_conf().splitlines()]
    start = lines.index(f"map $http_accept ${variable} {{")
    assert lines[start + 1:start + 4] == [f"default {browser_value};", '"~*text/html" "";', "}"]


@pytest.mark.parametrize("name", ["auth-viewer.conf", "auth-admin.conf"])
def test_auth_snippets_set_every_identity_variable_and_the_error_pages(name):
    conf = snippet(name)
    for variable in IDENTITY_VARIABLES:
        assert f"auth_request_set ${variable} $upstream_http_x_{variable};" in conf
    assert "error_page 401 = @tm_login;" in conf
    # Only a failed check (auth_request's 500) gets the rescue page; an app that is down keeps nginx's 502/504
    assert "error_page 500 =503 /unavailable.html;" in conf.splitlines()
    assert not [line for line in conf.splitlines() if line.startswith("error_page") and "502" in line]


@pytest.mark.parametrize("name", ["auth-viewer.conf", "auth-admin.conf"])
def test_auth_snippets_pass_the_refreshed_session_cookie_to_the_browser(name):
    """auth_request drops the subrequest's Set-Cookie, so verify's rolling refresh is copied onto the response.
    nginx skips an add_header whose value is empty, so a request without a refresh gets no Set-Cookie from it."""
    conf = snippet(name)
    assert "auth_request_set $tm_set_cookie $upstream_http_set_cookie;" in conf
    assert "add_header Set-Cookie $tm_set_cookie;" in conf.splitlines()  # without "always": 2xx and 3xx only


def test_viewer_and_admin_snippets_differ_only_in_the_auth_location():
    viewer = snippet("auth-viewer.conf").splitlines()
    admin = snippet("auth-admin.conf").splitlines()
    assert len(viewer) == len(admin)
    assert [(v, a) for v, a in zip(viewer, admin) if v != a] == [("auth_request /_auth;", "auth_request /_auth_admin;")]


@pytest.mark.parametrize("path, role", [("/_auth", "viewer"), ("/_auth_admin", "admin")])
def test_auth_locations_are_internal_and_name_the_role(path, role):
    block = location_block(location("tm-control-auth.conf"), f"location = {path} {{")
    assert "internal;" in block
    assert "proxy_pass http://127.0.0.1:8090/api/v1/auth/verify;" in block
    assert f"proxy_set_header X-TM-Required-Role {role};" in block
    assert "proxy_set_header X-Original-URI $request_uri;" in block
    assert "proxy_method GET;" in block
    assert "proxy_pass_request_body off;" in block
    assert 'proxy_set_header Content-Length "";' in block
    # The check gets the session cookie, never a credential the client sent as Authorization
    assert 'proxy_set_header Authorization "";' in block
    assert "proxy_set_header Cookie" not in block and "proxy_pass_request_headers" not in block


@pytest.mark.parametrize("name", ["/_auth", "/_auth_admin"])
def test_verify_is_told_the_browsers_address_and_nothing_the_client_sent(name):
    """A download link is checked against the browser's address, so the check must get nginx's own $remote_addr."""
    block = location_block(location("tm-control-auth.conf"), f"location = {name} {{")
    assert "proxy_set_header X-Forwarded-For $remote_addr;" in block
    assert "$proxy_add_x_forwarded_for" not in block and "$http_x_forwarded_for" not in block


def test_failed_logins_redirect_and_the_rescue_page_is_internal():
    conf = location("tm-control-auth.conf")
    assert "location @tm_login { return 302 $tm_redirect; }" in conf
    block = location_block(conf, "location = /unavailable.html {")
    assert "internal;" in block and "root /usr/share/nginx/html;" in block and "ssi on;" in block


def test_the_rescue_pages_location_learns_of_a_switch_from_the_marker_alone():
    """An update's resume marker exists from just before the switch stops anything until the run ends. nginx tests
    for the file and reads nothing in it; the page's location serves the page and proxies nothing."""
    update_dir = load_role_yaml("vars/main.yml")["tmsetup_update_dir"]
    block = location_block(location("tm-control-auth.conf"), "location = /unavailable.html {")
    assert "internal;" in block and "ssi on;" in block
    assert "set $tm_switching 0;" in block
    assert f"if (-f {update_dir}/resume.json) {{ set $tm_switching 1; }}" in block
    assert block.index("set $tm_switching 0;") < block.index("set $tm_switching 1;")
    assert "proxy_pass" not in block and "alias" not in block


def test_the_switching_address_answers_yes_or_no_and_nothing_else():
    update_dir = load_role_yaml("vars/main.yml")["tmsetup_update_dir"]
    block = location_block(location("tm-control-ui.conf"), "location = /update-switching {")
    assert f"if (-f {update_dir}/resume.json) {{ return 204; }}" in block
    assert block.index("return 204;") < block.index("return 404;")
    assert block.count("return ") == 2
    # A bare 404 sends nginx's HTML error page, so the answer has no body only through this named location, whose
    # 204 carries no body and whose status the error_page sets back to 404
    assert "error_page 404 =404 @tm_not_switching;" in block
    empty = location_block(location("tm-control-ui.conf"), "location @tm_not_switching {")
    assert empty.count("return ") == 1 and "return 204;" in empty
    assert 'add_header Cache-Control "no-store" always;' in empty
    assert 'add_header Cache-Control "no-store" always;' in block
    for forbidden in ("auth_request", "include", "root", "alias", "proxy_pass", "try_files"):
        assert forbidden not in block


def test_verify_is_unreachable_from_the_network():
    """A prefix match, so /api/v1/auth/verify%0A (decoded to a trailing newline) or a trailing slash can't miss it
    and fall through to /api/. ^~ wins over regex locations too. Nothing through /api/ carries a required role."""
    blocks = dict(top_level_blocks(location("tm-control-api.conf")))
    assert blocks["location ^~ /api/v1/auth/verify"].strip() == "return 404;"
    assert "location = /api/v1/auth/verify" not in blocks
    assert 'proxy_set_header X-TM-Required-Role "";' in blocks["location /api/"]


def test_api_and_logout_are_proxied_to_tm_control_on_loopback():
    conf = location("tm-control-api.conf")
    api = location_block(conf, "location /api/ {")
    assert "proxy_pass http://127.0.0.1:8090/api/;" in api
    assert "include /etc/nginx/tm/snippets/proxy-common.conf;" in api
    logout = conf[conf.index("location = /logout {"):]
    assert "proxy_pass http://127.0.0.1:8090/logout;" in logout
    assert "include /etc/nginx/tm/snippets/proxy-common.conf;" in logout
    assert "auth-" not in conf  # tm-control checks its own API calls


def test_model_uploads_stream_to_tm_control_with_a_larger_body_limit():
    """Only the upload location raises nginx's 1 MB body limit, and it streams the body instead of spooling it."""
    conf = location("tm-control-api.conf")
    blocks = dict(top_level_blocks(conf))
    upload = blocks["location ^~ /api/v1/models/upload/"]
    assert "client_max_body_size 100m;" in upload
    assert "proxy_request_buffering off;" in upload
    assert "proxy_buffering off;" in upload
    assert "proxy_pass http://127.0.0.1:8090/api/v1/models/upload/;" in upload
    assert "include /etc/nginx/tm/snippets/proxy-common.conf;" in upload
    assert 'proxy_set_header X-TM-Required-Role "";' in upload
    assert conf.index("location ^~ /api/v1/models/upload/") < conf.index("location /api/ {")
    for name in LOCATIONS:
        text = location(name)
        assert text.count("client_max_body_size") == (1 if name == "tm-control-api.conf" else 0), name


def test_ui_root_serves_the_built_app_with_history_fallback():
    """The UI is built into the image, outside the bind-mounted html directory, and stays open for login and setup."""
    conf = location("tm-control-ui.conf")
    blocks = dict(top_level_blocks(conf))
    root = blocks["location /"]
    assert "root /usr/share/nginx/ui;" in root
    assert "try_files $uri $uri/ /index.html;" in root
    assert "auth-" not in conf


def test_ui_page_is_revalidated_and_missing_assets_are_404():
    """After an upgrade, a cached index.html would name deleted assets, and the fallback would answer HTML for the
    missing .js: a blank page. So index.html is always revalidated, and /assets/ never falls back."""
    blocks = dict(top_level_blocks(location("tm-control-ui.conf")))
    assert 'add_header Cache-Control "no-cache" always;' in blocks["location /"]
    assets = blocks["location /assets/"]
    assert "root /usr/share/nginx/ui;" in assets
    assert "try_files $uri =404;" in assets
    assert "index.html" not in assets
    # Without "always", so only a found asset is cached for good, never a 404
    assert 'add_header Cache-Control "public, max-age=31536000, immutable";' in assets


def test_ui_root_declares_utf8_for_the_license_notice():
    """third-party-licenses.txt is plain text with © and other non-ASCII characters. Without a charset nginx sends
    text/plain bare, and a browser may show it as mojibake. It sits in the root location, not /assets/."""
    blocks = dict(top_level_blocks(location("tm-control-ui.conf")))
    assert "charset utf-8;" in blocks["location /"]
    assert "charset" not in blocks["location /assets/"]


def test_the_charts_library_is_revalidated_and_never_falls_back_to_the_page():
    """/vendor/ holds the charts library the Monitoring dashboard loads, with its license texts. Its name stays when
    its version changes, so it is revalidated like index.html; a missing file is a 404, never index.html, which a
    browser would fail to run as a script. It needs no login and gets no home button line."""
    blocks = dict(top_level_blocks(location("tm-control-ui.conf")))
    vendor = blocks["location /vendor/"]
    assert "root /usr/share/nginx/ui;" in vendor
    assert "try_files $uri =404;" in vendor
    assert "index.html" not in vendor
    assert 'add_header Cache-Control "no-cache" always;' in vendor
    assert "charset utf-8;" in vendor
    assert "auth-" not in vendor and "sub_filter" not in vendor and "home-button" not in vendor


def test_unavailable_page_names_cockpit_and_the_service():
    page = render(
        "container/revproxy/html/unavailable.html.j2",
        tmsetup_homepage_colors=load_role_yaml("defaults/main.yml")["tmsetup_homepage_colors"],
        tmsetup_homepage_font="Helvetica",
    )
    assert '<a href="http://<!--# echo var="host" -->:9090/">http://<!--# echo var="host" -->:9090/</a>' in page
    assert "<title>Traffic Monitor unavailable</title>" in page
    assert "tm-control.service" in page and "sudo systemctl restart tm-control.service" in page
    assert "<script" not in page and ".local" not in page


def test_the_rescue_page_says_an_update_is_running_only_while_one_switches():
    page = render(
        "container/revproxy/html/unavailable.html.j2",
        tmsetup_homepage_colors=load_role_yaml("defaults/main.yml")["tmsetup_homepage_colors"],
        tmsetup_homepage_font="Helvetica",
    )
    assert page.count('<!--# if expr="$tm_switching = 1" -->') == 1
    assert page.count("<!--# else -->") == 1 and page.count("<!--# endif -->") == 1
    switching, other = page[page.index("<!--# if"):].split("<!--# else -->")
    other = other.split("<!--# endif -->")[0]
    head = page[:page.index("<!--# if")]
    assert "updat" in switching.lower()
    assert '<meta http-equiv="refresh" content="30">' in switching
    assert "refresh" not in head and "refresh" not in other
    # While an update switches, nobody is told to start the control app: the update starts it again
    assert "tm-control.service" not in switching and "tm-control.service" in other
    link = '<a href="http://<!--# echo var="host" -->:9090/">http://<!--# echo var="host" -->:9090/</a>'
    assert link in switching and link in other
    assert "hour" in switching and "restart" in switching.lower()


@pytest.mark.parametrize("name", LOCATIONS)
def test_no_location_carries_a_secret_value(name):
    assert "tmsetup_secrets" not in (REPO / f"container/revproxy/tm/locations/{name}.j2").read_text()


def test_cockpit_serves_its_own_port_at_the_root():
    """A UrlRoot makes Cockpit answer 404 at :9090/, and a root named for one of Cockpit's own packages (as /system
    was) breaks that package's links."""
    conf = configparser.ConfigParser()
    conf.read(REPO / "script/ansible/roles/tmsetup/files/cockpit.conf")
    assert dict(conf["WebService"]) == {"allowunencrypted": "true", "loginto": "false"}


def test_nginx_does_not_proxy_cockpit():
    assert "cockpit.conf" not in LOCATIONS
    assert not (REPO / "container/revproxy/tm/locations/cockpit.conf.j2").exists()
    assert all("9090" not in location(name) for name in LOCATIONS)


def test_go2rtc_is_proxied_on_loopback():
    assert "proxy_pass http://127.0.0.1:1984/;" in location("go2rtc.conf")


def test_feeds_accepts_only_get_and_plain_stream_names():
    conf = location("go2rtc.conf")
    assert "limit_except GET { deny all; }" in conf
    assert 'if ($arg_src !~ "^[A-Za-z0-9_-]*$") { return 403; }' in conf
    assert 'if ($args !~ "^([a-z0-9_]+(=[^&]*)?(&|$))*$") { return 403; }' in conf
    assert 'if ($args ~ "(^|&)dst(=|&|$)") { return 403; }' in conf


def denied_api_pattern():
    return re.search(r'location ~ "([^"]+)" \{\s*return 403;', location("go2rtc.conf")).group(1)


def src_pattern():
    return re.search(r'\$arg_src !~ "([^"]+)"', location("go2rtc.conf")).group(1)


def args_pattern():
    return re.search(r'\$args !~ "([^"]+)"', location("go2rtc.conf")).group(1)


def dst_pattern():
    return re.search(r'\$args ~ "([^"]+)"', location("go2rtc.conf")).group(1)


@pytest.mark.parametrize(
    "path, denied",
    [
        ("/feeds/", False),
        ("/feeds/stream.html", False),
        ("/feeds/video-rtc.js", False),
        ("/feeds/api/ws", False),
        ("/feeds/api/streams", False),
        ("/feeds/api/frame.jpeg", False),
        ("/feeds/api/stream.mp4", False),
        ("/feeds/api/stream.m3u8", False),
        ("/feeds/api/stream.mjpeg", False),
        ("/feeds/api/hls/playlist.m3u8", False),
        ("/feeds/api/hls/segment.ts", False),
        ("/feeds/api/hls/segment.m4s", False),
        ("/feeds/api/hls/init.mp4", False),
        ("/feeds/api", True),
        ("/feeds/api/", True),
        ("/feeds/api/config", True),
        ("/feeds/api/log", True),
        ("/feeds/api/exit", True),
        ("/feeds/api/restart", True),
        ("/feeds/api/webrtc", True),
        ("/feeds/api/streams/extra", True),
        ("/feeds/api/streamsX", True),
        ("/feeds/api/hls/", True),
    ],
)
def test_feeds_denies_go2rtc_api_paths_beyond_viewing(path, denied):
    assert bool(re.search(denied_api_pattern(), path)) is denied


@pytest.mark.parametrize(
    "src, allowed",
    [
        ("picam_h265_detect", True),
        ("", True),
        ("exec:id", False),
        ("exec%3Aid", False),
        ("rtsp://192.168.1.20/live", False),
        ("ffmpeg:picam_h265_detect#video=h264", False),
        ("a b", False),
    ],
)
def test_feeds_accepts_only_stream_names_as_src(src, allowed):
    assert bool(re.search(src_pattern(), src)) is allowed


@pytest.mark.parametrize(
    "args, allowed",
    [
        ("", True),
        ("src=picam_h265_detect", True),
        ("src=a&src=b&mode=webrtc%2Cmse&width=50%25&background=false", True),
        ("id=Ab12cd", True),
        ("%73rc=rtsp://192.0.2.1/x", False),
        ("SRC=picam_h265_detect&src=rtsp://192.0.2.1/x", False),
        ("Src=rtsp://192.0.2.1/x", False),
        ("s+rc=rtsp://192.0.2.1/x", False),
    ],
)
def test_feeds_accepts_only_plain_parameter_names(args, allowed):
    """nginx matches $arg_src ignoring case and undecoded; go2rtc decodes names and is case-sensitive."""
    assert bool(re.search(args_pattern(), args)) is allowed


@pytest.mark.parametrize(
    "args, denied",
    [
        ("dst=0", True),
        ("dst=", True),
        ("dst", True),
        ("src=a&dst=b", True),
        ("dst=picam_h265_detect", True),
        ("src=a", False),
        ("xdst=1", False),
        ("dstx=1", False),
        ("", False),
    ],
)
def test_feeds_refuses_any_dst_parameter(args, denied):
    """nginx's if ($arg_dst) is false for dst= and dst=0, so the check matches the name in $args."""
    assert bool(re.search(dst_pattern(), args)) is denied


TM_CONTROL_DIR = "/usr/local/lib/traffic-monitor/tm-control"


def test_tm_control_wrapper_runs_only_the_root_owned_copy():
    script = render("script/ansible/roles/tmsetup/templates/tm-control/tm-control.j2", tmsetup_tm_control_dir=TM_CONTROL_DIR)
    assert script.splitlines()[0] == f"#!{TM_CONTROL_DIR}/venv/bin/python -EP"
    assert f'sys.path.insert(0, "{TM_CONTROL_DIR}/backend")' in script
    ast.parse(script)


SECRETS = {"go2rtc_rtsp_password": "s3cret", "frigate_proxy_secret": "placeholder-secret", "frigate_plus_api_key": ""}
# Shaped like a Frigate+ key (Frigate's own pattern); the same value as tm-control's tests, kept here on its own
PLACEHOLDER_KEY = "tmdev000-0000-0000-0000-000000000001:0123456789abcdef0123456789abcdef01234567"
CREDENTIALED_INPUT = "rtsp://{FRIGATE_GO2RTC_RTSP_USER}:{FRIGATE_GO2RTC_RTSP_PASSWORD}@host.containers.internal:8554/picam_h265_detect"


def go2rtc_config():
    return yaml.safe_load(render(
        "script/ansible/roles/tmsetup/templates/go2rtc.yaml.j2",
        tmsetup_go2rtc_rtsp_user="frigate", tmsetup_secrets=SECRETS,
    ))


def test_go2rtc_api_is_loopback_only_and_rtsp_needs_credentials():
    config = go2rtc_config()
    assert config["api"] == {"listen": "127.0.0.1:1984"}
    assert config["rtsp"] == {"listen": ":8554", "username": "frigate", "password": "s3cret"}
    assert set(config["streams"]) == {"picam_h265_detect", "picam_h265_detect_hr"}


def test_go2rtc_loads_no_webrtc_and_runs_only_allowed_commands():
    config = go2rtc_config()
    assert "webrtc" not in config["app"]["modules"]
    assert "webrtc" not in config
    for name, source in config["streams"].items():
        if source.startswith("exec:"):
            assert source[len("exec:"):].split()[0] in config["exec"]["allow_paths"], name


def test_both_camera_streams_read_the_whole_sensor():
    streams = go2rtc_config()["streams"]
    sizes = {"picam_h265_detect": "--width 1536 --height 864", "picam_h265_detect_hr": "--width 2304 --height 1296"}
    assert set(streams) == set(sizes)
    for name, size in sizes.items():
        assert " --mode 2304:1296 " in streams[name], name  # the sensor's 1536:864 mode is a crop of the middle
        assert f" {size} " in streams[name] and " --hdr " in streams[name], name


def test_new_frigate_configs_read_go2rtc_with_credentials():
    config = frigate_config(tmsetup_detectors={})
    assert config["cameras"]["picam_h265"]["ffmpeg"]["inputs"][0]["path"] == CREDENTIALED_INPUT


def test_new_frigate_configs_keep_object_snapshots_off_mqtt():
    """Frigate publishes a cropped snapshot of each object on MQTT unless the camera turns it off (#256)."""
    config = frigate_config(tmsetup_detectors={})
    assert config["cameras"]["picam_h265"]["mqtt"] == {"enabled": False}


def test_frigate_env_carries_the_go2rtc_credentials():
    lines = render(
        "container/frigate/frigate.env.j2",
        tmsetup_frigate_rtsp_password="password", tmsetup_frigate_mqtt_user="mqtt_user",
        tmsetup_frigate_mqtt_password="mqtt_pass", tmsetup_codedir="/opt/traffic-monitor",
        tmsetup_frigate_version="0.18.1",
        tmsetup_go2rtc_rtsp_user="frigate", tmsetup_secrets=SECRETS, tmsetup_mqtt_broker_login=NO_LOGIN,
    ).splitlines()
    assert "FRIGATE_GO2RTC_RTSP_USER=frigate" in lines
    assert "FRIGATE_GO2RTC_RTSP_PASSWORD=s3cret" in lines
    assert "FRIGATE_RTSP_PASSWORD=password" in lines  # operators' own variable is untouched


def test_new_frigate_configs_use_proxy_auth():
    """nginx logs people in and passes who they are; Frigate trusts that only with the proxy secret."""
    config = frigate_config(tmsetup_detectors={})
    assert config["auth"] == {"enabled": False}
    assert config["proxy"] == {
        "header_map": {"user": "x-forwarded-user", "role": "x-forwarded-groups"},
        "auth_secret": "{FRIGATE_PROXY_AUTH_SECRET}",
        "default_role": "viewer",
        "logout_url": "/logout",
    }
    assert config["tls"] == {"enabled": False}


CORAL_FILE = load_role_yaml("vars/main.yml")["tmsetup_frigate_coral_model_file"]
# The vars file's dict, with its path expanded as Ansible's lazy templating does when a template reads it
CORAL_MODEL = {**load_role_yaml("vars/main.yml")["tmsetup_frigate_coral_model"],
               "path": f"/config/model_cache/{CORAL_FILE}"}
CORAL_PCI = {"edgetpu_pci": {"dev_path_available": True, "exists": True, "frigate_type": "edgetpu",
                             "frigate_device": "pci", "dev_path": "/dev/apex_0"}}
# A Frigate+ model id is 32 hex characters; this one is made up
KEPT = {"path": "plus://0123456789abcdef0123456789abcdef", "labelmap": {2: "vehicle"}}
HAILO = {"hailo8l": {"dev_path_available": True, "exists": True, "frigate_type": "hailo8l",
                     "frigate_device": "PCIe", "dev_path": "/dev/hailo0"}}
HAILO_MODEL = {"model_type": "yolo-generic", "width": 320, "height": 320, "input_tensor": "nhwc",
               "input_pixel_format": "rgb", "input_dtype": "int", "labelmap_path": "/labelmap/coco-80.txt"}
MODEL_VARS = {"tmsetup_frigate_coral_model_file": CORAL_FILE, "tmsetup_frigate_coral_model": CORAL_MODEL,
              "tmsetup_frigate_hailo_model": load_role_yaml("vars/main.yml").get("tmsetup_frigate_hailo_model"),
              "tmsetup_frigate_cpu_model": load_role_yaml("vars/main.yml").get("tmsetup_frigate_cpu_model")}


def frigate_text(**variables):
    return render("container/frigate/config/config.yml.j2", **{**MODEL_VARS, **variables})


def frigate_config(**variables):
    return yaml.safe_load(frigate_text(**variables))


def test_a_kept_model_section_replaces_the_detector_default():
    config = frigate_config(tmsetup_detectors=CORAL_PCI, tmsetup_frigate_coral_model_file=CORAL_FILE,
                            tmsetup_frigate_coral_model=CORAL_MODEL, tmsetup_frigate_model_keep=KEPT)
    assert config["model"] == KEPT  # a plus:// path, a nested labelmap, an int key: all round-trip
    assert config["detectors"] == {"edgetpu_pci": {"type": "edgetpu", "device": "pci"}}


def test_a_kept_model_section_is_written_on_a_device_without_a_coral():
    assert frigate_config(tmsetup_detectors={}, tmsetup_frigate_model_keep=KEPT)["model"] == KEPT


def kept_model_text(keep):
    """The rendered model section's text, from model: up to the blank line(s) and ffmpeg: that follow it."""
    text = frigate_text(tmsetup_detectors={}, tmsetup_frigate_model_keep=keep)
    return text[text.index("\nmodel:\n") + 1:text.index("ffmpeg:\n")]


def test_a_kept_model_section_keeps_its_key_order():
    keep = {"path": "plus://0123456789abcdef0123456789abcdef", "model_type": "yolo-generic", "width": 320,
            "height": 320}
    text = kept_model_text(keep)
    assert text.splitlines()[1:5] == ["  path: plus://0123456789abcdef0123456789abcdef", "  model_type: yolo-generic",
                                      "  width: 320", "  height: 320"]


def test_a_kept_model_section_with_mixed_labelmap_keys_renders():
    """from_yaml reads `0: car` as an int key and `bike: x` as a str one; sorting them would raise outside the
    rescue that guards reading the section."""
    keep = {"path": "/config/model_cache/my_yolo.onnx", "labelmap": {2: "vehicle", "bike": "bicycle", 0: "person"}}
    assert frigate_config(tmsetup_detectors={}, tmsetup_frigate_model_keep=keep)["model"] == keep
    assert kept_model_text(keep).splitlines()[2:6] == ["  labelmap:", "    2: vehicle", "    bike: bicycle",
                                                       "    0: person"]


def test_a_kept_model_section_is_followed_by_one_blank_line_as_the_coral_default_is():
    assert kept_model_text(KEPT).endswith("\n  labelmap:\n    2: vehicle\n\n")  # KEPT's last key, then one blank
    coral = frigate_text(tmsetup_detectors=CORAL_PCI,
                         tmsetup_frigate_coral_model_file=CORAL_FILE, tmsetup_frigate_coral_model=CORAL_MODEL)
    assert "\n  labelmap:\n    5: car\n    7: car\n\nffmpeg:\n" in coral


def test_without_a_kept_section_the_coral_default_names_the_installers_model():
    for keep in ({"tmsetup_frigate_model_keep": {}}, {}):
        config = frigate_config(tmsetup_detectors=CORAL_PCI, tmsetup_frigate_coral_model_file=CORAL_FILE,
                                tmsetup_frigate_coral_model=CORAL_MODEL, **keep)
        assert config["model"] == {
            "model_type": "yolo-generic",
            "width": 512,
            "height": 512,
            "path": f"/config/model_cache/{CORAL_FILE}",
            "labelmap_path": "/config/labels-coco17.txt",
            "labelmap": {5: "car", 7: "car"},
        }


def test_the_coral_default_section_renders_from_the_vars_dict():
    raw = load_role_yaml("vars/main.yml")["tmsetup_frigate_coral_model"]
    assert list(raw) == ["model_type", "width", "height", "path", "labelmap_path", "labelmap"]
    assert raw["path"] == "/config/model_cache/{{ tmsetup_frigate_coral_model_file }}"
    config = frigate_config(tmsetup_detectors=CORAL_PCI, tmsetup_frigate_coral_model_file=CORAL_FILE,
                            tmsetup_frigate_coral_model=CORAL_MODEL)
    assert config["model"] == CORAL_MODEL
    assert list(config["model"]) == list(raw)


def test_the_coral_default_calls_a_bus_and_a_truck_a_car():
    model = frigate_config(tmsetup_detectors=CORAL_PCI)["model"]
    assert list(model) == ["model_type", "width", "height", "path", "labelmap_path", "labelmap"]
    assert model["labelmap"] == {5: "car", 7: "car"}  # whole-number keys, as Frigate reads them


def test_a_hailo_device_gets_the_settings_frigate_documents_for_its_default_model():
    config = frigate_config(tmsetup_detectors=HAILO)
    assert config["model"] == HAILO_MODEL and list(config["model"]) == list(HAILO_MODEL)
    assert "path" not in config["model"]  # Frigate picks the file for the board it finds
    assert config["detectors"] == {"hailo8l": {"type": "hailo8l", "device": "PCIe"}}
    fresh = {"hailo8l": {"fresh_install": True, "frigate_type": "hailo8l", "frigate_device": "PCIe"}}
    assert frigate_config(tmsetup_detectors=fresh)["model"] == HAILO_MODEL  # as the detectors loop counts it


def test_a_device_with_no_accelerator_calls_a_bus_a_car():
    for detectors in ({}, {"hailo8l": {"exists": False, "dev_path_available": False}}):
        assert frigate_config(tmsetup_detectors=detectors)["model"] == {"labelmap": {5: "car"}}


def test_a_coral_wins_over_a_hailo_and_a_kept_section_over_both():
    both = {**CORAL_PCI, **HAILO}
    assert frigate_config(tmsetup_detectors=both)["model"]["path"] == f"/config/model_cache/{CORAL_FILE}"
    assert list(frigate_config(tmsetup_detectors=both)["detectors"]) == ["edgetpu_pci", "hailo8l"]
    for detectors in (both, HAILO, {}):
        assert frigate_config(tmsetup_detectors=detectors, tmsetup_frigate_model_keep=KEPT)["model"] == KEPT


def test_every_default_model_section_is_followed_by_one_blank_line():
    for detectors in (CORAL_PCI, HAILO, {}):
        assert re.search(r"\nmodel:\n(?:  .+\n)+\nffmpeg:\n", frigate_text(tmsetup_detectors=detectors)), detectors


DEFAULT_ZONES = {
    "zone_capture": "0,0,1,0,1,1,0,1",
    "zone_far": "0,0,1,0,1,0.5,0,0.5",
    "zone_near": "0,0.5,1,0.5,1,1,0,1",
    "zone_radar": "0.35,0.3,0.65,0.3,0.65,0.7,0.35,0.7",
}


def test_new_frigate_configs_draw_the_generic_zones_as_fractions():
    zones = frigate_config(tmsetup_detectors={})["cameras"]["picam_h265"]["zones"]
    assert {name: zone["coordinates"] for name, zone in zones.items()} == DEFAULT_ZONES
    for zone in zones.values():
        assert (zone["inertia"], zone["loitering_time"]) == (3, 0)
        points = zone["coordinates"].split(",")
        assert len(points) == 8 and all(0 <= float(point) <= 1 for point in points)
        # Frigate 0.18.2 reads a zone as pixels when any value's text sorts after "1.0", as "1.00" does
        assert not any(point > "1.0" for point in points)


def test_new_frigate_configs_track_cars_and_no_bus_or_truck():
    objects = frigate_config(tmsetup_detectors={})["objects"]
    assert objects["track"] == ["bicycle", "person", "car", "motorcycle", "dog"]
    assert set(objects["filters"]) == {"bicycle", "motorcycle", "person", "dog"}


def test_new_frigate_configs_turn_frigates_version_check_off():
    assert frigate_config(tmsetup_detectors={})["telemetry"] == {"version_check": False}


def test_frigate_env_carries_the_proxy_secret():
    lines = render(
        "container/frigate/frigate.env.j2",
        tmsetup_frigate_rtsp_password="password", tmsetup_frigate_mqtt_user="mqtt_user",
        tmsetup_frigate_mqtt_password="mqtt_pass", tmsetup_codedir="/opt/traffic-monitor",
        tmsetup_frigate_version="0.18.1", tmsetup_go2rtc_rtsp_user="frigate",
        tmsetup_secrets={"go2rtc_rtsp_password": "p", "frigate_proxy_secret": "s", "frigate_plus_api_key": ""},
        tmsetup_mqtt_broker_login=NO_LOGIN,
    ).splitlines()
    assert "FRIGATE_PROXY_AUTH_SECRET=s" in lines


def frigate_plus_lines(key):
    # Only the PLUS_API_KEY line and the comment above it, so a failing assert can't print the other values
    lines = render(
        "container/frigate/frigate.env.j2",
        tmsetup_frigate_rtsp_password="password", tmsetup_frigate_mqtt_user="mqtt_user",
        tmsetup_frigate_mqtt_password="mqtt_pass", tmsetup_codedir="/opt/traffic-monitor",
        tmsetup_frigate_version="0.18.1", tmsetup_go2rtc_rtsp_user="frigate",
        tmsetup_secrets={**SECRETS, "frigate_plus_api_key": key}, tmsetup_mqtt_broker_login=NO_LOGIN,
    ).splitlines()
    (index,) = [index for index, line in enumerate(lines) if line.startswith("PLUS_API_KEY")]
    return lines[index - 1 : index + 1]


def test_frigate_env_renders_the_frigate_plus_key_from_the_secrets():
    """The key is set on the Detection page and kept in the secrets, so -f writes it back rather than blanking it."""
    comment, line = frigate_plus_lines(PLACEHOLDER_KEY)
    assert line == f"PLUS_API_KEY={PLACEHOLDER_KEY}"
    assert comment.startswith("#") and "Detection page" in comment
    assert frigate_plus_lines("")[1] == "PLUS_API_KEY="


def test_frigate_location_uses_the_authenticated_port_and_fixed_identity_headers():
    """Frigate takes the role from X-Forwarded-Groups and also reads the Remote-* headers, so nginx sets the first
    two from the login check and blanks the rest: a header the client sent never reaches Frigate."""
    conf = location("frigate.conf")
    assert "proxy_pass http://127.0.0.1:8971/;" in conf
    assert "5000" not in conf
    for header in [
        "X-Proxy-Secret $tm_frigate_secret",
        "X-Forwarded-User $tm_user",
        "X-Forwarded-Groups $tm_role",
        'Remote-User ""',
        'Remote-Groups ""',
        'Remote-Role ""',
    ]:
        assert f"proxy_set_header {header};" in conf


def test_pod_starts_even_if_its_network_unit_fails_once():
    """A .network reference makes Quadlet add Requires=tmnet-network.service, so one failed start of that unit
    at boot kept the pod down (#232). The pod names the network instead, and orders itself after the unit."""
    network = render("container/tmnet.network.j2").splitlines()
    name = next(line.split("=", 1)[1] for line in network if line.startswith("NetworkName="))
    pod = render("container/traffic-monitor.pod.j2", tmsetup_mqtt_lan_open=False).splitlines()
    assert f"Network={name}" in pod
    assert "Network=tmnet.network" not in pod
    assert "Wants=tmnet-network.service" in pod
    assert "After=tmnet-network.service" in pod


LOGIN = {"username": "tm", "password": "s3cret"}
ENTERED_SECRETS = {"thingsboard_access_token": "tb-placeholder-0001", "plate_recognizer_token": "pr-placeholder-0002",
                   "plate_recognizer_license_key": "pr-placeholder-0003"}
NO_LOGIN = {"username": "", "password": ""}


def mqtt_lines(text):
    # Only the MQTT settings, so a failing assert can't print other values, such as the credential secret
    return [line for line in text.splitlines() if "MQTT_" in line and not line.startswith("#")]


def render_node_red_env(login):
    return render(
        "container/node-red-tm/node-red-tm.env.j2",
        ansible_facts={"hostname": "tm-test"}, tmsetup_raspberry_pi_serial="0000", tmsetup_tm_version="0.0.0",
        tmsetup_device_id="tm-1abebab24d3db63d", tmsetup_mqtt_broker_login=login,
        tmsetup_secrets={"node_red_token_key": "placeholder-token-key",
                         "node_red_internal_token": "placeholder-internal-token", **ENTERED_SECRETS},
    )


def node_red_env(login):
    return mqtt_lines(render_node_red_env(login))


def frigate_env(login):
    return mqtt_lines(render(
        "container/frigate/frigate.env.j2",
        tmsetup_frigate_rtsp_password="password", tmsetup_frigate_mqtt_user="mqtt_user",
        tmsetup_frigate_mqtt_password="mqtt_pass", tmsetup_codedir="/opt/traffic-monitor",
        tmsetup_frigate_version="0.18.1", tmsetup_go2rtc_rtsp_user="frigate", tmsetup_secrets=SECRETS,
        tmsetup_mqtt_broker_login=login,
    ))


def test_node_red_env_template_carries_the_device_id_beside_the_serial():
    lines = render_node_red_env(NO_LOGIN).splitlines()
    assert lines.index("TM_RPI_SN=0000") < lines.index("TM_DEVICE_ID=tm-1abebab24d3db63d")


def test_env_templates_render_the_broker_login():
    assert "TM_MQTT_BROKER_USERNAME=tm" in node_red_env(LOGIN)
    assert "TM_MQTT_BROKER_PASSWORD=s3cret" in node_red_env(LOGIN)
    assert "FRIGATE_MQTT_USER=tm" in frigate_env(LOGIN)
    assert "FRIGATE_MQTT_PASSWORD=s3cret" in frigate_env(LOGIN)


def test_env_templates_without_a_login():
    assert "TM_MQTT_BROKER_USERNAME=" in node_red_env(NO_LOGIN)
    assert "TM_MQTT_BROKER_PASSWORD=" in node_red_env(NO_LOGIN)
    assert "FRIGATE_MQTT_USER=mqtt_user" in frigate_env(NO_LOGIN)


def test_node_red_env_template_carries_the_token_key():
    """settings.js reads TM_NR_TOKEN_KEY to check the editor login nginx passes on."""
    lines = render_node_red_env(NO_LOGIN).splitlines()
    key = lines.index("TM_NR_TOKEN_KEY=placeholder-token-key")
    assert lines[key - 1].startswith("# ")
    assert lines[key - 2].startswith("NODE_RED_CREDENTIAL_SECRET=")


def test_node_red_env_template_has_the_internal_token():
    """The flows check GET /tm-internal/status's X-TM-Internal-Token header against TM_INTERNAL_TOKEN."""
    lines = render_node_red_env(NO_LOGIN).splitlines()
    token = lines.index("TM_INTERNAL_TOKEN=placeholder-internal-token")
    assert lines[token - 1].startswith("# ")


def test_node_red_env_template_carries_the_entered_tokens():
    """The flows read both tokens from the environment; their values come from the secrets directory."""
    lines = render_node_red_env(NO_LOGIN).splitlines()
    for line, page in (("TM_THINGSBOARD_ACCESS_TOKEN=tb-placeholder-0001", "Sharing page"),
                       ("TM_PLATE_RECOGNIZER_TOKEN=pr-placeholder-0002", "Device page")):
        index = lines.index(line)
        assert lines[index - 1].startswith("# ") and page in lines[index - 1]


def test_plate_recognizer_env_template_renders_from_the_secrets():
    text = render("container/plate-recognizer/plate-recognizer.env.j2", tmsetup_secrets=ENTERED_SECRETS)
    lines = text.splitlines()
    assert [line for line in lines if line and not line.startswith("#")] == [
        "TOKEN=pr-placeholder-0002", "LICENSE_KEY=pr-placeholder-0003", "WORKERS=2"]
    assert any(line.startswith("# ") for line in lines)
    assert "YYYYY" not in text and "XXXXX" not in text


def test_node_red_config_template_has_no_secret_key():
    """config.yml holds no secret: the ThingsBoard token is an entered secret, set on the Sharing page."""
    values = {**load_role_yaml("defaults/main.yml"), "tmsetup_latitude": 0.0, "tmsetup_longitude": 0.0,
              "tmsetup_heading_deg": 0}
    text = render("container/node-red-tm/config/config.yml.j2", **values)
    assert "access_token" not in text
    assert "addons" not in text
    assert set(yaml.safe_load(text)["thingsboard"]) == {"enabled", "host", "protocol"}


@pytest.mark.parametrize("heading, expected", [(90, 90), (0, 0), ("", None)], ids=["90", "0", "blank"])
def test_node_red_config_template_writes_the_heading(heading, expected):
    """A heading in whole degrees, and a blank one as null (no heading yet); a compass point is never written."""
    values = {**load_role_yaml("defaults/main.yml"), "tmsetup_heading_deg": heading}
    text = render("container/node-red-tm/config/config.yml.j2", **values)
    deployment = yaml.safe_load(text)["deployment"]
    assert "heading_deg" in deployment and deployment["heading_deg"] == expected
    assert "bearing" not in deployment and "bearing" not in text


def test_node_red_config_template_has_no_heading_by_default():
    deployment = yaml.safe_load(render("container/node-red-tm/config/config.yml.j2",
                                       **load_role_yaml("defaults/main.yml")))["deployment"]
    assert "heading_deg" in deployment and deployment["heading_deg"] is None


def test_node_red_config_template_points_the_token_and_choices_at_the_sharing_page():
    text = render("container/node-red-tm/config/config.yml.j2", **load_role_yaml("defaults/main.yml"))
    config = yaml.safe_load(text)
    assert set(config) == {"thingsboard", "deployment", "sensors"}
    assert config["thingsboard"]["enabled"] is False
    assert config["thingsboard"]["host"] == "tb.roadwaybiome.com"
    comments = [line for line in text.splitlines() if line.strip().startswith("#")]
    assert comments[0].strip() == ("# The access token isn't kept in this file. Set it, and choose what's shared, "
                                   "on the control app's Sharing page.")
    assert not any("Device page" in line for line in text.splitlines())


def test_node_red_config_template_gives_the_radar_no_extra_commands():
    """The radar's angles and settings are its typed keys, blank until set, so a new device's file sets none of them and
    holds an empty list of extra commands (a YAML list, not a string)."""
    text = render("container/node-red-tm/config/config.yml.j2", **load_role_yaml("defaults/main.yml"))
    radar = yaml.safe_load(text)["sensors"]["radars"]["TM_RADAR_SERIAL_PORT_00"]
    assert radar == {"enabled": True, "opt_api_commands_array": []}
    assert "            opt_api_commands_array: []\n" in text
    assert "cosine" not in text and "^/" not in text


def test_node_red_config_template_has_no_time_section():
    """Nothing reads time:; the time zone is set in the control app, or at install only with -z (tmsetup_timezone)."""
    config = yaml.safe_load(render("container/node-red-tm/config/config.yml.j2", **load_role_yaml("defaults/main.yml")))
    assert set(config) == {"thingsboard", "deployment", "sensors"}


def test_nodered_location_passes_the_proxy_token():
    """The admin snippet sets $tm_nr_token only for admins; setting the header also replaces one a client sent."""
    conf = location("nodered.conf")
    assert "proxy_set_header x-tm-nr-token $tm_nr_token;" in conf


TM_CONTROL_TEMPLATES = "script/ansible/roles/tmsetup/templates/tm-control"


def tm_control_unit():
    return render(
        f"{TM_CONTROL_TEMPLATES}/tm-control.service.j2",
        tmsetup_codeowner="tmadmin", tmsetup_codegroup="tmadmin", tmsetup_secrets_dir="/etc/traffic-monitor/secrets",
        tmsetup_etc_dir="/etc/traffic-monitor", tmsetup_tm_control_port=8090, tmsetup_codedir="/opt/traffic-monitor",
    ).splitlines()


def test_tm_control_runs_as_the_code_owner_in_a_sandbox():
    unit = tm_control_unit()
    for line in ["User=tmadmin", "Group=tmadmin", "NoNewPrivileges=yes", "ProtectSystem=strict", "ProtectHome=yes",
                 "PrivateTmp=yes", "StateDirectory=tm-control", "StateDirectoryMode=0700", "RuntimeDirectory=tm-control",
                 "RuntimeDirectoryMode=0700", "RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6 AF_NETLINK"]:
        assert line in unit


def test_the_handover_folder_is_under_the_control_apps_state_directory():
    """The role's value, the service's StateDirectory=, and the control app's folder name must name the same path."""
    state_dirs = [line.split("=", 1)[1] for line in tm_control_unit() if line.startswith("StateDirectory=")]
    assert state_dirs == ["tm-control"]
    source = (REPO / "tm-control/backend/tm_control/modules/pictures/handover.py").read_text()
    (folder,) = re.findall(r'^HANDOVER = "([^"]+)"', source, re.MULTILINE)
    assert HANDOVER_DIR == f"/var/lib/{state_dirs[0]}/{folder}"


def test_tm_control_service_explains_why_it_may_open_netlink_sockets():
    """iw reads the Wi-Fi country through generic netlink; without AF_NETLINK it fails and the check is unknown."""
    header = [line for line in tm_control_unit() if line.startswith("#")]
    assert any("AF_NETLINK: iw reads the Wi-Fi country for the Network checks" in line for line in header)


def test_tm_control_service_has_the_video_group():
    """systemd-journal: a finished oneshot job unit is unloaded, so tm-control reads PID 1's job-end entries from the
    journal. video: vcgencmd get_throttled opens /dev/vcio_gencmd, which is root:video, mode 0660."""
    unit = tm_control_unit()
    assert "SupplementaryGroups=systemd-journal video" in unit


def test_tm_control_reads_the_files_tmsetup_writes():
    unit = tm_control_unit()
    assert "ExecStart=/usr/local/bin/tm-control serve" in unit
    assert "Environment=TM_CONTROL_SECRETS_DIR=/etc/traffic-monitor/secrets" in unit
    assert "Environment=TM_CONTROL_MANIFEST=/etc/traffic-monitor/manifest.json" in unit


def test_tm_control_binds_to_loopback_only():
    assert "Environment=TM_CONTROL_BIND=127.0.0.1:8090" in tm_control_unit()


def test_tm_control_writes_only_its_state_and_the_two_config_directories():
    """The Detection page manages Frigate's model_cache and config.yml, and the Location page writes Node-RED's
    config.yml, so these two config directories are the only paths outside the unit's own state and runtime
    directories that it may write."""
    unit = tm_control_unit()
    assert [line for line in unit if line.startswith("ReadWritePaths=")] == [
        "ReadWritePaths=/opt/traffic-monitor/frigate/config",
        "ReadWritePaths=/opt/traffic-monitor/node-red-tm/config"]
    assert unit.index("ReadWritePaths=/opt/traffic-monitor/frigate/config") > unit.index("ProtectSystem=strict")


def test_tm_control_runtime_directory_is_removed_when_it_stops():
    """Job requests live in /run/tm-control/jobs; systemd's default removes the directory when the service stops."""
    assert not any(line.startswith("RuntimeDirectoryPreserve=") for line in tm_control_unit())


JOBS = ["system-password", "set-secret", "network", "network-join"]


def tm_job_unit(job):
    return render(
        f"{TM_CONTROL_TEMPLATES}/tm-job-{job}.service.j2",
        tmsetup_tm_control_dir=TM_CONTROL_DIR, tmsetup_libexec_dir="/usr/local/libexec/traffic-monitor",
        tmsetup_etc_dir="/etc/traffic-monitor", tmsetup_secrets_dir="/etc/traffic-monitor/secrets",
        tmsetup_update_dir="/var/lib/traffic-monitor/update", tmsetup_update_slice="tm-update.slice",
    )


def update_unit(name):
    return render(
        f"{TM_CONTROL_TEMPLATES}/{name}.service.j2",
        tmsetup_libexec_dir="/usr/local/libexec/traffic-monitor", tmsetup_etc_dir="/etc/traffic-monitor",
        tmsetup_update_dir="/var/lib/traffic-monitor/update", tmsetup_update_slice="tm-update.slice",
    )


def unit_section(unit, name):
    lines = unit.splitlines()
    start = lines.index(f"[{name}]") + 1
    end = next((i for i in range(start, len(lines)) if lines[i].startswith("[")), len(lines))
    return lines[start:end]


def test_the_update_job_is_a_root_oneshot_on_the_systems_python():
    unit = update_unit("tm-job-update")
    lines = unit.splitlines()
    assert "Type=oneshot" in lines
    assert "[Install]" not in unit
    assert not any(line.startswith(("User=", "DynamicUser=")) for line in lines)
    assert "StartLimitIntervalSec=0" in unit_section(unit, "Unit")
    assert "Environment=TM_CONTROL_MANIFEST=/etc/traffic-monitor/manifest.json" in lines
    # The update rewrites tm-control's venv while this runs, so the job must not run from it
    assert "ExecStart=/usr/bin/python3 -EP /usr/local/libexec/traffic-monitor/tm-job-update" in lines
    assert "venv" not in "\n".join(line for line in lines if not line.startswith("#"))
    # Never in tm-update.slice: the slice stop in ExecStopPost would stop the job itself
    assert not any(line.startswith("Slice=") for line in lines)


def test_the_update_job_stops_its_builds_and_carries_a_cut_off_switch_on_when_it_ends():
    stops = [line for line in update_unit("tm-job-update").splitlines() if line.startswith("ExecStopPost=")]
    assert stops == [
        "ExecStopPost=-/usr/bin/systemctl stop tm-update.slice",
        "ExecStopPost=-/usr/bin/systemctl start --no-block tm-update-resume.service",
    ]


def test_the_update_job_may_run_for_six_hours():
    assert "TimeoutStartSec=6h" in update_unit("tm-job-update").splitlines()


def test_the_resume_unit_runs_only_with_a_marker_and_at_boot():
    unit = update_unit("tm-update-resume")
    lines = unit.splitlines()
    assert "ConditionPathExists=/var/lib/traffic-monitor/update/resume.json" in unit_section(unit, "Unit")
    assert "WantedBy=multi-user.target" in unit_section(unit, "Install")
    # Order only: a missing app must not stop the resume from running
    assert not any(line.startswith(("Requires=", "Wants=", "BindsTo=")) for line in lines)
    after = next(line for line in lines if line.startswith("After="))
    assert after.split("=", 1)[1].split() == [
        "tm-control.service", "traffic-monitor.service", "revproxy.service", "go2rtc_server.service"]
    assert "Type=oneshot" in lines
    assert "ExecStart=/usr/bin/python3 -EP /usr/local/libexec/traffic-monitor/tm-update-resume" in lines
    assert "TimeoutStartSec=3h" in lines
    stops = [line for line in lines if line.startswith("ExecStopPost=")]
    assert stops == ["ExecStopPost=-/usr/bin/systemctl stop tm-update.slice"]  # and never a start of itself
    assert not any(line.startswith("Slice=") for line in lines)


@pytest.mark.parametrize(("name", "starters", "limit"), [
    ("tm-job-update", ["tm-control starts it through polkit", "tm-update-resume.service"], "TimeoutStartSec is 6h"),
    ("tm-update-resume", ["Starts at boot, and from tm-job-update.service"], "TimeoutStartSec is 3h"),
])
def test_the_update_units_say_what_starts_them_and_why_their_limits_are_what_they_are(name, starters, limit):
    header = update_unit(name).split("[Unit]")[0]
    assert header.startswith(f"# /etc/systemd/system/{name}.service, installed by tmsetup.sh (tm-control tag)")
    comment = " ".join(line.lstrip("# ") for line in header.splitlines())
    for text in starters + [limit]:
        assert text in comment


@pytest.mark.parametrize("job", JOBS)
def test_job_unit_is_a_root_oneshot_without_install(job):
    unit = tm_job_unit(job)
    lines = unit.splitlines()
    assert "Type=oneshot" in lines
    assert "[Install]" not in unit
    assert not any(line.startswith(("User=", "DynamicUser=")) for line in lines)
    assert f"ExecStart={TM_CONTROL_DIR}/venv/bin/python -EP /usr/local/libexec/traffic-monitor/tm-job-{job}" in lines
    assert "Environment=TM_CONTROL_MANIFEST=/etc/traffic-monitor/manifest.json" in lines


@pytest.mark.parametrize("job", JOBS)
def test_job_unit_never_hits_a_start_limit(job):
    """A start refused by the start limit would leave the job queued in tm-control."""
    lines = tm_job_unit(job).splitlines()
    assert "StartLimitIntervalSec=0" in lines[lines.index("[Unit]"):lines.index("[Service]")]


def test_network_unit_names_the_secrets_dir_and_waits_for_networkmanager():
    lines = tm_job_unit("network").splitlines()
    assert "Environment=TM_CONTROL_SECRETS_DIR=/etc/traffic-monitor/secrets" in lines
    assert "After=NetworkManager.service" in lines[lines.index("[Unit]"):lines.index("[Service]")]


def test_the_network_jobs_share_the_retry_units_runtime_directory():
    """The jobs and tm-network-retry take one lock in /run/traffic-monitor and keep their files there; systemd must
    keep the directory between runs."""
    retry = retry_unit("tm-network-retry.service.j2")
    for lines in (tm_job_unit("network").splitlines(), tm_job_unit("network-join").splitlines(), retry):
        assert "RuntimeDirectory=traffic-monitor" in lines
        assert "RuntimeDirectoryPreserve=yes" in lines


def test_the_join_job_waits_for_networkmanager():
    lines = tm_job_unit("network-join").splitlines()
    assert "After=NetworkManager.service" in lines[lines.index("[Unit]"):lines.index("[Service]")]


def test_the_join_job_has_a_time_limit_longer_than_its_countdown():
    """A oneshot has no limit unless it is given one. A run is 10 + 60 + 90 + 45 + 300 + 75 + 45 s at its longest."""
    lines = tm_job_unit("network-join").splitlines()
    limit = next(line for line in lines if line.startswith("TimeoutStartSec="))
    assert int(limit.split("=", 1)[1]) >= 700


def test_the_join_job_gets_time_to_roll_back_when_stopped():
    """A stop sends SIGTERM and the job then rolls back, which takes up to about 45 s more; if systemd still kills it,
    NetworkManager's checkpoint rolls back by itself."""
    lines = tm_job_unit("network-join").splitlines()
    assert "TimeoutStopSec=120" in lines


def test_the_join_unit_says_a_killed_run_is_undone_by_the_checkpoint():
    assert "checkpoint" in tm_job_unit("network-join").split("[Unit]")[0]


def test_set_secret_unit_names_the_secrets_dir():
    lines = tm_job_unit("set-secret").splitlines()
    assert "Environment=TM_CONTROL_SECRETS_DIR=/etc/traffic-monitor/secrets" in lines
    assert "Description=Traffic Monitor job: set an entered secret" in lines


def polkit_rules():
    return render(
        f"{TM_CONTROL_TEMPLATES}/50-traffic-monitor.rules.j2",
        tmsetup_codeowner="tmadmin",
        tmsetup_tm_control_polkit=load_role_yaml("vars/main.yml")["tmsetup_tm_control_polkit"],
    )


TIME_AND_POWER_ACTIONS = [
    "org.freedesktop.timedate1.set-time",
    "org.freedesktop.timedate1.set-timezone",
    "org.freedesktop.timedate1.set-ntp",
    "org.freedesktop.login1.reboot",
    "org.freedesktop.login1.reboot-multiple-sessions",
    "org.freedesktop.login1.power-off",
    "org.freedesktop.login1.power-off-multiple-sessions",
]


def test_polkit_rules_allow_only_named_units_for_the_code_owner():
    rules = polkit_rules()
    assert 'subject.user !== "tmadmin"' in rules
    assert 'action.id === "org.freedesktop.systemd1.manage-units"' in rules
    assert '"tm-job-system-password.service"' in rules
    assert '"tm-job-set-secret.service"' in rules
    assert '"tm-job-network.service"' in rules
    assert '"tm-job-network-join.service"' in rules
    assert '["start", "stop", "restart"]' in rules
    assert '"tm-job-update.service"' in rules
    assert rules.count("polkit.Result.YES") == 3
    # The code-owner test comes first, so neither YES is reached for anyone else
    assert rules.index('subject.user !== "tmadmin"') < rules.index("polkit.Result.YES")


def test_polkit_rules_allow_the_time_and_power_actions():
    rules = polkit_rules()
    actions = "[" + ", ".join(f'"{action}"' for action in TIME_AND_POWER_ACTIONS) + "]"
    assert f"var actions = {actions};" in rules
    assert "actions.indexOf(action.id) >= 0" in rules
    # No other action id: the unit rule names manage-units, and the list is the only other place one appears
    ids = set(re.findall(r'"(org\.freedesktop\.[a-z0-9.-]+)"', rules))
    assert ids == {"org.freedesktop.systemd1.manage-units", *TIME_AND_POWER_ACTIONS}


def test_polkit_allowlist_covers_the_traffic_monitor_units_only():
    polkit = load_role_yaml("vars/main.yml")["tmsetup_tm_control_polkit"]
    assert polkit["units"] == [
        "traffic-monitor.service", "frigate.service", "node-red-tm.service", "plate-recognizer.service",
        "revproxy.service", "go2rtc_server.service", "tm-job-system-password.service", "tm-job-set-secret.service",
        "tm-job-network.service", "tm-job-network-join.service", "tm-network-retry.service",
    ]
    assert polkit["unit_verbs"] == ["start", "stop", "restart"]
    # The update job may be started, never stopped or restarted, and its resume unit not at all
    assert polkit["start_only_units"] == ["tm-job-update.service"]
    assert not set(polkit["start_only_units"]) & set(polkit["units"])
    assert polkit["actions"] == TIME_AND_POWER_ACTIONS


POLKIT_CASES = [  # (unit, verb, allowed)
    ("tm-job-update.service", "start", True), ("tm-job-update.service", "stop", False),
    ("tm-job-update.service", "restart", False), ("tm-update-resume.service", "start", False),
    ("frigate.service", "restart", True), ("tm-job-network.service", "stop", True), ("ssh.service", "start", False),
]


def polkit_answer(user, unit, verb):
    """Run the rendered rule in node with a stub polkit: addRule keeps the function, Result has YES and NOT_HANDLED."""
    script = f"""
        let rule;
        const polkit = {{addRule: (f) => {{ rule = f; }}, Result: {{YES: "YES", NOT_HANDLED: "NOT_HANDLED"}}}};
        {polkit_rules()}
        const lookups = {{unit: {json.dumps(unit)}, verb: {json.dumps(verb)}}};
        const action = {{id: "org.freedesktop.systemd1.manage-units", lookup: (name) => lookups[name]}};
        console.log(rule(action, {{user: {json.dumps(user)}}}));
    """
    return subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout.strip()


@needs_node
@pytest.mark.parametrize(("unit", "verb", "allowed"), POLKIT_CASES)
def test_polkit_decides_each_unit_and_verb(unit, verb, allowed):
    assert polkit_answer("tmadmin", unit, verb) == ("YES" if allowed else "NOT_HANDLED")


@needs_node
@pytest.mark.parametrize(("unit", "verb", "allowed"), POLKIT_CASES)
def test_polkit_gives_another_user_nothing(unit, verb, allowed):
    assert polkit_answer("someone", unit, verb) == "NOT_HANDLED"


def js_brackets_balance(source):
    """A cheap syntax check without node: brackets nest and close, and every string literal closes on its line.
    Whole-line // comments are skipped."""
    source = "\n".join(line for line in source.splitlines() if not line.lstrip().startswith("//"))
    pairs, stack, quote, escaped = {")": "(", "]": "[", "}": "{"}, [], None, False
    for char in source:
        if quote:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = None
            elif char == "\n":
                return False
        elif char in "\"'":
            quote = char
        elif char in "([{":
            stack.append(char)
        elif char in pairs:
            if not stack or stack.pop() != pairs[char]:
                return False
    return quote is None and not stack


def test_polkit_rules_parse_as_javascript():
    assert js_brackets_balance(polkit_rules())
    assert not js_brackets_balance('polkit.addRule(function () { return "x; });')
    assert not js_brackets_balance("polkit.addRule(function () { return [1, 2); });")


def test_homepage_colors_are_css_hex_colors():
    """The colors go into the install manifest and the UI theme."""
    for name, value in load_role_yaml("defaults/main.yml")["tmsetup_homepage_colors"].items():
        assert re.fullmatch(r"#[0-9A-Fa-f]{6}", value), name


def revproxy_containerfile():
    lines = pins.rendered_containerfile("container/revproxy/Containerfile.j2").splitlines()
    return [line for line in lines if line.strip() and not line.startswith("#")]


def test_revproxy_image_builds_the_ui_from_a_pinned_node_image():
    lines = revproxy_containerfile()
    role = load_role_yaml("vars/main.yml")
    assert f"FROM {role['tmsetup_node_image']}@{role['tmsetup_node_image_digest']} AS ui" in lines
    # The package files first, so the npm ci layer is reused while only the sources change
    copy_packages = lines.index("COPY ui/package.json ui/package-lock.json ./")
    npm_ci = lines.index("RUN npm ci --no-audit --no-fund")
    copy_sources = lines.index("COPY ui/ ./")
    assert copy_packages < npm_ci < copy_sources < lines.index("RUN npm run build && chmod -R a+rX dist")
    assert [line for line in lines if line.startswith("FROM ")][-1] == (
        f"FROM docker.io/library/nginx:{role['tmsetup_nginx_version']}@{role['tmsetup_nginx_image_digest']}")
    assert lines[-1] == "COPY --from=ui /ui/dist /usr/share/nginx/ui"


@pytest.mark.parametrize("template", pins.CONTAINERFILES)
def test_every_base_image_is_named_in_full_and_pinned_by_digest(template):
    froms = [line for line in pins.rendered_containerfile(template).splitlines() if line.startswith("FROM ")]
    assert froms, template
    for line in froms:
        assert re.fullmatch(
            r"FROM [a-z0-9.]+\.[a-z]+/[a-z0-9._/-]+:[A-Za-z0-9._-]+@sha256:[0-9a-f]{64}( AS [a-z][a-z0-9-]*)?", line), line


def test_no_two_base_images_share_a_digest():
    digests = [image.digest for image in pins.base_images()]
    assert len(digests) == len(set(digests)) == 5


def test_only_the_plate_recognizer_add_on_is_left_unpinned():
    """A new service's Containerfile is pinned like the rest unless someone adds its folder here on purpose."""
    assert pins.UNPINNED == {"plate-recognizer"}
    folders = {path.parent.name for path in (REPO / "container").glob("*/Containerfile.j2")}
    assert {Path(template).parent.name for template in pins.CONTAINERFILES} == folders - pins.UNPINNED


def test_ffmpeg_is_built_from_one_commit():
    commit = load_role_yaml("vars/main.yml")["tmsetup_frigate_ffmpeg_commit"]
    assert re.fullmatch(r"[0-9a-f]{40}", commit)
    text = pins.rendered_containerfile("container/frigate/Containerfile.j2")
    assert "--branch" not in text and "git clone" not in text
    assert f"fetch --depth 1 https://github.com/jc-kynesim/rpi-ffmpeg.git {commit}" in text
    assert f'test "$(git -C ffmpeg rev-parse HEAD)" = {commit}' in text


def test_node_red_image_installs_its_modules_from_the_lock():
    lines = pins.rendered_containerfile("container/node-red-tm/Containerfile.j2").splitlines()
    copy = lines.index("COPY data/package.json data/package-lock.json ./")
    assert copy < lines.index("RUN npm ci --omit=dev --no-audit --no-fund --no-update-notifier")
    assert not [line for line in lines if "npm install" in line]


def test_revproxy_image_makes_the_built_ui_readable_by_nginx():
    """The sources arrive with no world read (the unarchive task's o=), Vite copies public/ files with their own mode,
    and nginx's worker isn't root: without this, /favicon.svg answers 403."""
    lines = revproxy_containerfile()
    assert lines.index("RUN npm run build && chmod -R a+rX dist") < lines.index(
        "COPY --from=ui /ui/dist /usr/share/nginx/ui")


def test_revproxy_image_puts_the_ui_where_its_location_serves_it():
    """Outside /usr/share/nginx/html, which revproxy.container bind-mounts over the image's copy."""
    copy = revproxy_containerfile()[-1]
    assert f"root {copy.split()[-1]};" in location("tm-control-ui.conf")
    assert ":/usr/share/nginx/html:ro" in "\n".join(revproxy_unit())
    assert not copy.split()[-1].startswith("/usr/share/nginx/html")


def test_revproxy_build_context_leaves_out_the_mounted_config_and_node_modules():
    ignored = (REPO / "container/revproxy/.containerignore").read_text().split()
    assert {"html", "tm", "nginx.conf", "ui/node_modules", "ui/dist"} <= set(ignored)


NETWORK = "script/ansible/roles/tmsetup/templates/network/"
ETC_DIR = "/etc/traffic-monitor"


def hotspot_vars():
    role = load_role_yaml("vars/main.yml")
    return {name: role[name] for name in ("tmsetup_wifi_device", "tmsetup_hotspot_subnet", "tmsetup_hotspot_address")}


def firewall_file():
    return render(NETWORK + "tm-hotspot-firewall.nft.j2", **hotspot_vars())


def test_the_firewall_drops_only_the_hotspot_subnet():
    lines = [line.strip() for line in firewall_file().splitlines()]
    rules = [line for line in lines if line.endswith(" drop")]
    assert rules == [
        'iifname "wlan0" ip saddr 10.42.0.0/24 drop',
        'oifname "wlan0" ip daddr 10.42.0.0/24 drop',
    ]
    assert not [line for line in lines if line.startswith(("iifname", "oifname")) and " ip s" not in line and " ip d" not in line]
    assert "policy accept" in firewall_file()


def test_the_firewall_file_can_be_loaded_twice():
    lines = [line.strip() for line in firewall_file().splitlines()]
    assert lines.index("table inet tm_hotspot") < lines.index("delete table inet tm_hotspot")


def test_the_firewall_unit_loads_before_networkmanager():
    text = render(NETWORK + "tm-hotspot-firewall.service.j2", tmsetup_etc_dir=ETC_DIR)
    lines = text.splitlines()
    before = next(line for line in lines if line.startswith("Before="))
    assert "NetworkManager.service" in before.split("=", 1)[1].split()
    assert "RemainAfterExit=yes" in lines
    assert f"ExecStart=/usr/sbin/nft -f {ETC_DIR}/hotspot-firewall.nft" in lines
    assert f"ExecReload=/usr/sbin/nft -f {ETC_DIR}/hotspot-firewall.nft" in lines


def test_every_name_on_the_hotspot_resolves_to_the_unit():
    text = render(NETWORK + "tm-hotspot-dns.conf.j2", **hotspot_vars())
    assert "address=/#/10.42.0.1" in text.splitlines()


def retry_unit(name, **extra):
    variables = {**hotspot_vars(), "tmsetup_hotspot_profile": "tm-hotspot", "tmsetup_libexec_dir": "/usr/local/libexec/x"}
    return render(NETWORK + name, **variables, **extra).splitlines()


def test_the_retry_runs_after_boot_and_every_five_minutes():
    lines = retry_unit("tm-network-retry.timer.j2")
    assert "OnBootSec=90s" in lines
    assert "OnUnitActiveSec=5min" in lines
    assert "AccuracySec=10s" in lines
    assert "WantedBy=timers.target" in lines


def test_the_retry_keeps_its_state_between_runs():
    lines = retry_unit("tm-network-retry.service.j2")
    assert "RuntimeDirectory=traffic-monitor" in lines
    assert "RuntimeDirectoryPreserve=yes" in lines
    assert "Type=oneshot" in lines
    assert "StartLimitIntervalSec=0" in lines


def test_the_retry_runs_the_root_owned_copy_with_the_system_python():
    lines = retry_unit("tm-network-retry.service.j2")
    assert "ExecStart=/usr/bin/python3 -EP /usr/local/libexec/x/tm-network-retry" in lines
    assert "Environment=TM_WIFI_DEVICE=wlan0 TM_HOTSPOT_PROFILE=tm-hotspot" in lines
    assert "After=NetworkManager.service" in lines


def sign_in(server_addr, host, hostname="tm-ab12"):
    """Whether the sign-in map flags a request that arrived on server_addr with this Host: the first map's pattern
    from the rendered file, applied with Python's re to the value nginx builds ("$server_addr $host")."""
    conf = nginx_main_conf(hostname)
    match = re.search(r'map "\$server_addr \$host" \$tm_sign_in \{(.*?)\n    \}', conf, re.DOTALL)
    assert match
    (pattern,) = re.findall(r'^\s*"~(.*)" 1;$', match.group(1), re.MULTILINE)
    return re.search(pattern, f"{server_addr} {host}") is not None


@pytest.mark.parametrize("host", ["connectivitycheck.gstatic.com", "captive.apple.com", "example.com", "_",
                                  "10.42.0.10", "tm-ab12.local.example.com", "xtm-ab12", "10.42.0.1.example.com"])
def test_a_foreign_host_is_redirected_only_on_the_hotspot_address(host):
    assert sign_in("10.42.0.1", host)
    assert not sign_in("192.168.1.57", host)
    assert not sign_in("127.0.0.1", host)


@pytest.mark.parametrize("host", ["10.42.0.1", "tm-ab12", "tm-ab12.local"])
def test_the_units_own_names_are_served_on_the_hotspot(host):
    assert not sign_in("10.42.0.1", host)


def test_the_hotspot_address_in_the_pattern_is_escaped():
    """The dots are literal: another server address that differs only where a dot is must not match."""
    assert not sign_in("10X42X0X1", "example.com")


def test_the_redirect_goes_to_the_hotspot_address_before_any_location():
    (http,) = [body for header, body in top_level_blocks(nginx_main_conf()) if header == "http"]
    server = dict(top_level_blocks(http))["server"]
    lines = [line.strip() for line in server.splitlines() if line.strip() and not line.strip().startswith("#")]
    redirect = "if ($tm_sign_in) { return 302 http://10.42.0.1/; }"
    # First in the server block, ahead of the locations; absolute, so the phone leaves the foreign name
    assert lines[0] == redirect
    assert lines.count(redirect) == 1
    assert lines.index(redirect) < lines.index("include /etc/nginx/tm/locations/*.conf;")


def test_a_hostname_with_regex_characters_is_escaped():
    assert not sign_in("10.42.0.1", "tm.ab12", hostname="tm.ab12")
    assert sign_in("10.42.0.1", "tmxab12", hostname="tm.ab12")


def test_the_hotspot_map_names_the_hotspot_address_only():
    conf = nginx_main_conf()
    match = re.search(r"map \$server_addr \$tm_on_hotspot \{(.*?)\}", conf, re.DOTALL)
    assert match
    entries = [line.strip() for line in match.group(1).splitlines() if line.strip()]
    assert entries == ['default "";', "10.42.0.1 1;"]


def test_the_api_learns_from_nginx_whether_the_request_came_over_the_hotspot():
    """location /api/ sets X-TM-Hotspot from $tm_on_hotspot (an empty value sends no header, and a client's own is
    replaced either way); no other location sets it. The shared snippet is included in the same location, so the
    location's other proxy_set_header lines are not dropped."""
    wanted = "proxy_set_header X-TM-Hotspot $tm_on_hotspot;"
    api = location("tm-control-api.conf")
    assert wanted in location_block(api, "location /api/ {")
    assert "include /etc/nginx/tm/snippets/proxy-common.conf;" in location_block(api, "location /api/ {")
    assert api.count("proxy_set_header X-TM-Hotspot") == 1
    for name in LOCATIONS:
        if name != "tm-control-api.conf":
            assert "X-TM-Hotspot" not in location(name), name


# --- The device's flows.json: the serial nodes of a radar whose port isn't there are switched off -------------------

FLOWS_TEMPLATE = "script/ansible/roles/tmsetup/templates/node-red-tm/flows.json.j2"
REPO_FLOWS = REPO / "container" / "node-red-tm" / "data" / "flows.json"
RADAR_NAMES = [f"TM_RADAR_SERIAL_PORT_{index:02d}" for index in range(4)]


def device_flows(missing):
    return render(FLOWS_TEMPLATE, tmsetup_radars_missing=missing)


def switched_off(text):
    """The ids of the nodes that differ from the repo's file, each checked to differ only by "d": true."""
    repo = {node["id"]: node for node in json.loads(REPO_FLOWS.read_text(encoding="utf-8"))}
    device = json.loads(text)
    assert [node["id"] for node in device] == list(repo)
    changed = []
    for node in device:
        if node != repo[node["id"]]:
            assert node == {**repo[node["id"]], "d": True}, node["id"]
            changed.append(node["id"])
    return changed


def test_flows_template_with_every_port_there_is_the_repos_file():
    """Read at test time, so a later edit to flows.json is compared as it is: indent 4, key order, non-ASCII,
    and no trailing newline, as Node-RED writes it."""
    assert device_flows([]).encode("utf-8") == REPO_FLOWS.read_bytes()


def test_flows_template_switches_off_a_missing_radars_three_nodes():
    flows = {node["id"]: node for node in json.loads(REPO_FLOWS.read_text(encoding="utf-8"))}
    changed = switched_off(device_flows(["TM_RADAR_SERIAL_PORT_03"]))
    assert sorted(changed) == sorted(["9436149d39191450", "e221212a505a78ac", "1ad62db35274c50d"])
    assert flows["9436149d39191450"]["serialport"] == "${TM_RADAR_SERIAL_PORT_03}"
    assert {flows[node_id]["name"] for node_id in changed} == {"", "receive RADAR_03", "send to RADAR_03"}


def test_flows_template_with_no_radar_switches_off_all_twelve():
    flows = {node["id"]: node for node in json.loads(REPO_FLOWS.read_text(encoding="utf-8"))}
    changed = switched_off(device_flows(RADAR_NAMES))
    assert len(changed) == 12
    assert {flows[node_id]["type"] for node_id in changed} == {"serial-port", "serial in", "serial out"}
    assert [flows[node_id]["type"] for node_id in changed].count("serial-port") == 4


def test_flows_template_ends_without_a_newline_whatever_is_off():
    """Ansible's template module gives the output as many trailing newlines as the template file has, so the file
    itself ends without one (an editor that adds it breaks the byte-for-byte copy)."""
    assert not (REPO / FLOWS_TEMPLATE).read_text().endswith("\n")
    for missing in ([], ["TM_RADAR_SERIAL_PORT_01"]):
        text = device_flows(missing)
        assert not text.endswith("\n") and text.endswith("]")
