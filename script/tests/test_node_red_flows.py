"""Check Node-RED's flows.json off-device."""

import copy
import json
import os
import re
import shlex
import shutil
import sqlite3
import subprocess
import sys
import textwrap
import time
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
import yaml
from required_tools import missing_tool, needs, needs_node_sqlite, node_has_sqlite
from tmsetup_render import REPO, load_role_yaml, render

sys.path.insert(0, str(REPO / "tm-control" / "backend"))

from tm_control.modules.setup_history import snapshot  # noqa: E402  (needs tm-control/backend on sys.path)
from tm_control.modules.location import mounting  # noqa: E402
from tm_control.modules.location.coordinates import read_heading  # noqa: E402
from tm_control.modules.location.zones import read_zone  # noqa: E402
from tm_control.adapters.nodered import NodeRedError  # noqa: E402
from tm_control.core import radar_settings  # noqa: E402
from tm_control.fake import FakeNodeRed  # noqa: E402
from tm_control.modules.location.config import Deployment  # noqa: E402
from tm_control.modules.location.places import MapDisplay, Survey  # noqa: E402
from tm_control.modules.sharing import public_map as the_public_map  # noqa: E402
from tm_control.modules.sharing import sent as what_is_sent  # noqa: E402
from tm_control.modules.sharing.consents import Consent, Level  # noqa: E402
from tm_control.modules.sharing.follow import wanted_block  # noqa: E402
from tm_control.modules.sharing.download import (  # noqa: E402
    APPROXIMATE_TABLE,
    CONSENT_TABLE,
    EXACT_TABLE,
    MAP_TABLE,
    copy_request,
    map_part,
    preview,
    shown,
    stored_rows,
)
from tm_control.modules.sharing.in_force import InForce  # noqa: E402

FLOWS = Path(__file__).resolve().parents[2] / "container" / "node-red-tm" / "data" / "flows.json"
needs_node = needs("node")


def test_http_errors_set_msg_status_code():
    """The http response node takes its status from msg.statusCode. A status put on msg.res is ignored, so the reply is a 200 (#223)."""
    flows = json.loads(FLOWS.read_text())
    offenders = [node["name"] for node in flows if node["type"] == "function" and "msg.res.statusCode" in node["func"]]
    assert offenders == []


def test_download_headers_wait_for_the_first_chunk():
    """Headers set before tar runs make the browser save an early error as a small ".tar.gz" holding the message."""
    flows = json.loads(FLOWS.read_text())
    setters = sorted(node["name"] for node in flows if node["type"] == "function" and "Content-Disposition" in node["func"])
    assert setters == ["download chunks"]


def test_database_download_tars_a_copy():
    """Node-RED keeps writing tmdb.sqlite, so tar reads a VACUUM INTO copy instead of the live file."""
    flows = json.loads(FLOWS.read_text())

    def one(name):
        [node] = [node for node in flows if node.get("name") == name]
        return node

    assert one("zip files")["addpay"] == "tarArgs"
    copy = one("copy database for download")
    assert (copy["type"], copy["sqlquery"], copy["mydb"]) == ("sqlite", "msg.topic", "2f60c1ab30a6fc8f")
    assert "VACUUM INTO" in one("copy database first?")["func"]
    assert set(one("catch database copy")["scope"]) == {copy["id"], one("copy database first?")["id"],
                                                        one("write locations into the copy")["id"]}


def test_download_names_cannot_become_tar_options():
    """tar gets each requested name as an argument, so a name with spaces or a leading "-" could add tar options."""
    flows = json.loads(FLOWS.read_text())
    [validate] = [node for node in flows if node.get("name") == "Validate filenames, setup tar"]
    assert '!/^[A-Za-z0-9][A-Za-z0-9._-]*$/.test(fileName)' in validate["func"]
    assert "msg.tarArgs = ' -C ' + baseDir + ' --' + filepath;" in validate["func"]
    assert "msg.tarArgs = ' -C ' + msg.snapshot + ' -- tmdb.sqlite';" in validate["func"]


def test_mqtt_nodes_keep_their_ids():
    """flows_cred.json stores the broker login by node id, so these nodes must keep their ids (Task 10)."""
    types = {node["id"]: node["type"] for node in json.loads(FLOWS.read_text())}
    assert types.get("9ca3b6ed1a6334c0") == "aedes broker"
    assert types.get("a5d65dd0e3566daa") == "mqtt-broker"


def test_flows_cred_is_still_encrypted():
    assert list(json.loads((FLOWS.parent / "flows_cred.json").read_text())) == ["$"]


def _download_nodes():
    """The data download group's nodes by name, and every node by id."""
    flows = json.loads(FLOWS.read_text())
    by_id = {node["id"]: node for node in flows}
    by_name = {}
    for node in flows:
        if node.get("g") == "c3e71a6b79637b6f" and node.get("name"):
            by_name.setdefault(node["name"], node)
    return by_name, by_id


def test_refused_download_hides_the_processing_window():
    """A refused request must also close the "compressing file(s)" window, or it stays open."""
    by_name, _ = _download_nodes()
    assert "8f8958d08aa3a85d" in by_name["Test for error"]["wires"][1]


def test_repeated_files_parameter_is_handled():
    """?files=a&files=b makes msg.payload.files an array, which has no split()."""
    by_name, _ = _download_nodes()
    assert "Array.isArray(msg.payload.files)" in by_name["Validate filenames, setup tar"]["func"]


def test_database_copy_checks_free_space_and_records_the_cancel_count():
    """The copy must not fill the disk, and "stop if cancelled" needs the Cancel count from when the copy started."""
    by_name, _ = _download_nodes()
    func = by_name["copy database first?"]["func"]
    assert "statfsSync" in func
    assert 'msg.cancelCountAtCopy = flow.get("downloadCancelCount") || 0;' in func
    assert "copyStartedAt" not in func
    assert func.index("statfsSync") < func.index("mkdirSync(msg.snapshot")


def test_cancel_stops_a_database_download_during_the_copy():
    """tar hasn't started while the copy runs, so Cancel's kill signal alone can't stop it."""
    by_name, by_id = _download_nodes()
    stop = by_name["stop if cancelled"]
    assert by_name["copy database for download"]["wires"] == [[stop["id"]]]
    assert stop["outputs"] == 2
    assert stop["wires"][0] == [by_name["write locations into the copy"]["id"]]
    assert set(stop["wires"][1]) == {"8a12d83e700bcaa6", "9297900926075b54"}
    assert '(flow.get("downloadCancelCount") || 0) !== msg.cancelCountAtCopy' in stop["func"]
    assert "Date.now()" not in stop["func"]
    remember = by_name["remember Cancel"]
    assert remember["id"] in by_id["88d154342ef138bf"]["wires"][0]
    assert 'flow.set("downloadCancelCount", (flow.get("downloadCancelCount") || 0) + 1);' in remember["func"]


def test_database_copies_left_by_a_restart_are_removed_at_start():
    """A restart mid-download leaves its copy under /db/snapshot, and nothing else would remove it for an hour."""
    by_name, by_id = _download_nodes()
    cleanup = by_name["remove database copies left by a restart"]
    starts = [node for node in by_id.values() if node["type"] == "inject" and node.get("once") is True and cleanup["id"] in node["wires"][0]]
    assert len(starts) == 1 and starts[0]["repeat"] == ""
    # Runs before a download can start, so it can't remove a copy a download is making
    assert float(starts[0]["onceDelay"]) == 0.1
    assert '"/db/snapshot"' in cleanup["func"]
    for name in ("on start", "remove database copies left by a restart", "stop if cancelled", "remember Cancel"):
        assert by_name[name]["id"] in by_id["c3e71a6b79637b6f"]["nodes"]


def test_failed_removal_of_the_database_copy_still_answers_the_download():
    """An error from rmSync would stop the function before it ends or fails the response."""
    by_name, _ = _download_nodes()
    func = by_name["handle end of file or error"]["func"]
    removal = func.index("rmSync(msg.snapshot")
    assert func.rindex("try {", 0, removal) < removal < func.index("} catch (err) {", removal)


def test_only_tar_exit_0_ends_a_download():
    """With pictures, tar exits 1 with a short archive when the folder goes while it reads, so only exit 0 may end a download."""
    by_name, _ = _download_nodes()
    func = by_name["handle end of file or error"]["func"]
    assert func.count("msg.payload.code === 0") == 1
    assert func.count("_res.end()") == 1
    branch = func.index("if (msg.payload.code === 0) {")
    assert branch < func.index("_res.end()") < func.index("return null;", branch)


def test_database_copies_in_progress_count_against_free_space():
    """Copies run one after another, so a download that arrives while another is copying must leave room for both."""
    by_name, _ = _download_nodes()
    func = by_name["copy database first?"]["func"]
    assert 'const copies = flow.get("databaseCopiesInProgress") || 0;' in func
    assert "Math.max(copies * size - written, 0) + size * (rebuilt ? 2 : 1) + 256 * 1024 * 1024" in func
    increment = func.index('flow.set("databaseCopiesInProgress", copies + 1);')
    assert func.index("throw new Error(") < increment < func.index("msg.countsAsCopy = true;") < func.index("mkdirSync(msg.snapshot")


SPACE_CHECK = textwrap.dedent(r"""
    const vm = require("vm"), path = require("path");
    const input = JSON.parse(require("fs").readFileSync(0, "utf8"));
    const GB = 1024 ** 3, size = 3 * GB;
    const files = { "/db/tmdb.sqlite": size, ["/db/snapshot/earlier/" + input.name]: size };
    const fs = {
        existsSync: (p) => p === "/db/snapshot",
        readdirSync: () => ["earlier"],
        statSync: (p) => {
            if (p === "/db/snapshot/earlier") return { mtimeMs: Date.now() };
            if (p in files) return { size: files[p] };
            throw new Error("ENOENT");
        },
        statfsSync: () => ({ bavail: (4 * GB) / 4096, bsize: 4096 }),
        mkdirSync: () => {},
        rmSync: () => {},
    };
    const flowStore = { databaseCopiesInProgress: 1 };
    const context = vm.createContext({
        Date, Math,
        global: { get: (key) => ({ fs, path })[key] },
        flow: { get: (key) => flowStore[key], set: (key, value) => { flowStore[key] = value; } },
    });
    let outcome = "allowed";
    try {
        new vm.Script("(function(msg, node) {" + input.func + "\n})").runInContext(context)({ snapshot: "/db/snapshot/new" }, {});
    } catch (err) {
        outcome = "refused";
    }
    process.stdout.write(outcome);
""")


@needs_node
@pytest.mark.parametrize("name", ["tmdb.sqlite", "tmdb-no-locations.sqlite", "tmdb-approximate-locations.sqlite",
                                  "tmdb-exact-locations.sqlite"])
def test_free_space_counts_an_earlier_copy_under_any_name(name):
    """One earlier 3 GB copy is fully written and still streaming, and 4 GB is free: enough for this copy."""
    by_name, _ = _download_nodes()
    result = subprocess.run(["node", "-e", SPACE_CHECK], capture_output=True, text=True, timeout=30,
                            input=json.dumps({"func": by_name["copy database first?"]["func"], "name": name}))
    assert result.returncode == 0, result.stderr
    assert result.stdout == "allowed"


SPACE_RULE = textwrap.dedent(r"""
    const vm = require("vm"), path = require("path");
    const input = JSON.parse(require("fs").readFileSync(0, "utf8"));
    const GB = 1024 ** 3, size = 3 * GB;
    // input.written: how much of the earlier copies is on the disk, all under /db/snapshot/earlier
    const files = { "/db/tmdb.sqlite": size, "/db/snapshot/earlier/tmdb.sqlite": input.written * GB };
    const fs = {
        existsSync: (p) => p === "/db/snapshot",
        readdirSync: () => ["earlier"],
        statSync: (p) => {
            if (p === "/db/snapshot/earlier") return { mtimeMs: Date.now() };
            if (p in files) return { size: files[p] };
            throw new Error("ENOENT");
        },
        statfsSync: () => ({ bavail: (input.free * GB) / 4096, bsize: 4096 }),
        mkdirSync: () => {},
        rmSync: () => {},
    };
    const flowStore = { databaseCopiesInProgress: input.copies, copyRequests: input.requests };
    const context = vm.createContext({
        Date, Math, Object,
        global: { get: (key) => ({ fs, path })[key] },
        flow: { get: (key) => flowStore[key], set: (key, value) => { flowStore[key] = value; } },
    });
    let outcome = "allowed";
    try {
        new vm.Script("(function(msg, node) {" + input.func + "\n})").runInContext(context)(input.msg, {});
    } catch (err) {
        outcome = "refused";
    }
    process.stdout.write(outcome);
""")

ROUNDED = {"location": "approximate", "rounded_rows": True, "places": []}
EMPTIED_ROWS = {"location": "approximate", "rounded_rows": False, "places": []}
NO_LOCATION = {"location": "none", "rounded_rows": False, "places": []}


def space_rule(free, msg, requests, copies=0, written=0):
    by_name, _ = _download_nodes()
    result = subprocess.run(["node", "-e", SPACE_RULE], capture_output=True, text=True, timeout=30,
                            input=json.dumps({"func": by_name["copy database first?"]["func"], "free": free,
                                              "msg": msg, "requests": requests, "copies": copies,
                                              "written": written}))
    assert result.returncode == 0, result.stderr
    return result.stdout


NEW = "/db/snapshot/new"


@needs_node
@pytest.mark.parametrize("request_, outcome", [
    (None, "allowed"), (ROUNDED, "allowed"), (EMPTIED_ROWS, "refused"), (NO_LOCATION, "refused")],
    ids=["plain", "rounded", "emptied", "none"])
def test_a_copy_that_will_be_rebuilt_leaves_room_for_its_vacuum(request_, outcome):
    """#423: "write locations into the copy" rebuilds a copy whose rows it empties with a VACUUM, which needs about
    the copy's size again while it runs. A 3 GB database with 5 GB free: room for a copy and 256 MB, not for a
    second copy's size as well."""
    msg = {"snapshot": NEW} if request_ is None else {"snapshot": NEW, "copyKind": request_["location"]}
    requests = {} if request_ is None else {NEW: request_}
    assert space_rule(5, msg, requests) == outcome


@needs_node
def test_a_rebuilt_copy_still_waiting_leaves_room_for_its_vacuum():
    """An earlier copy, fully written, will still be rebuilt: a plain download after it leaves room for that VACUUM,
    and room for one VACUUM is enough, since the writer runs them one at a time."""
    earlier = {"/db/snapshot/earlier": NO_LOCATION}
    assert space_rule(5, {"snapshot": NEW}, earlier, copies=1, written=3) == "refused"
    assert space_rule(6.5, {"snapshot": NEW}, earlier, copies=1, written=3) == "allowed"
    both = {**earlier, NEW: NO_LOCATION}
    assert space_rule(6.5, {"snapshot": NEW, "copyKind": "none"}, both, copies=1, written=3) == "allowed"


@needs_node
def test_starting_the_flows_drops_the_copy_requests():
    """A ticket from before the flows restarted makes no copy: the requests kept under tickets and those claimed for
    copies are dropped at start."""
    by_name, _ = _download_nodes()
    cleanup = by_name["remove database copies left by a restart"]
    claimed = {"location": "exact", "rounded_rows": True, "places": [PLACE]}
    result = run_functions([(cleanup, {})], flow={"copyRequests": {"/db/snapshot/x1": claimed}},
                           context={"database_copies": {TICKET: held_request()}})
    assert result["flow"]["copyRequests"] == {} and result["global"]["database_copies"] == {}
    assert "45.52252" not in json.dumps(result["results"])


def test_every_end_of_a_database_copy_releases_its_count():
    """A count left behind would refuse every later database download until Node-RED restarts."""
    by_name, _ = _download_nodes()
    release = 'flow.set("databaseCopiesInProgress", Math.max((flow.get("databaseCopiesInProgress") || 0) - 1, 0));'
    for name in ("handle end of file or error", "database copy failed", "stop if cancelled"):
        func = by_name[name]["func"]
        assert func.count(release) == 1, name
        guard = func.index("if (msg.countsAsCopy) {")
        assert guard < func.index(release) < func.index("delete msg.countsAsCopy;"), name
    stop = by_name["stop if cancelled"]["func"]
    # Only the stop path: a copy that goes on to tar is released by "handle end of file or error"
    assert stop.index("!== msg.cancelCountAtCopy") < stop.index(release) < stop.index('msg.payload = "Download stopped";')
    cleanup = by_name["remove database copies left by a restart"]["func"]
    assert 'flow.set("databaseCopiesInProgress", 0);' in cleanup


# GET /tm-internal/status: what tm-control's status page reads from Node-RED (config-load errors, the tmdb schema
# version, the radars), kept in global.tm_status by nodes on init-config and capture-radar.

INIT_DEFAULTS = "94136e5a6f092bb6"  # init config defaults
SET_CONFIG = "b0252bd49dc8e61d"  # sets global.config after a load
CONFIG_SOURCES = {"ecc317fcd059b4c3", "5ffb7c9c38b8c5b0"}  # the inject at start and the watch on config.yml
CONFIG_FILE_IN, CONFIG_YAML = "7e988d24a7912d71", "a328d3aa7640102a"
TMDB = "2f60c1ab30a6fc8f"
SERIAL_IN = {
    "926ac6db07adc540": "TM_RADAR_SERIAL_PORT_00",
    "917b8f4b46895cee": "TM_RADAR_SERIAL_PORT_01",
    "9353b933e36e8b9e": "TM_RADAR_SERIAL_PORT_02",
    "e221212a505a78ac": "TM_RADAR_SERIAL_PORT_03",
}
RADAR_NAMES = sorted(SERIAL_IN.values())
TOKEN = "placeholder-internal-token"

# Runs function nodes the way Node-RED 5.0.8 does: each node's On Start code once, then its body with msg, env,
# global, flow, and node. The code runs in a vm context that holds only the names the function node's sandbox has
# (10-function.js: console, util, Buffer, URL, URLSearchParams, Date, RED, context, flow, global, env, the timer
# functions, promisify), so a host-only global such as structuredClone or fetch is a ReferenceError here too, as it
# is on the device. Global context is one object for all the steps, read and written by dotted keys like Node-RED's
# memory store, so a test can run several nodes in turn. Flow context is a plain object read and written by key.
HARNESS = r"""
const vm = require("vm");
const util = require("util");
const input = JSON.parse(require("fs").readFileSync(0, "utf8"));
const store = input.global;
// functionGlobalContext's modules (settings.js): global.get answers Node's own, and they are not in the context
// printed below
const modules = Object.fromEntries(input.modules.map((name) => [name, require("node:" + name)]));
const global = {
    get: (key) => (key in modules ? modules[key]
        : key.split(".").reduce((value, part) => (value == null ? undefined : value[part]), store)),
    set: (key, value) => {
        const parts = key.split(".");
        let target = store;
        for (const part of parts.slice(0, -1)) {
            if (typeof target[part] !== "object" || target[part] === null) target[part] = {};
            target = target[part];
        }
        target[parts[parts.length - 1]] = value;
    },
};
const flowStore = input.flow;
const flow = {
    get: (key) => flowStore[key],
    set: (key, value) => { flowStore[key] = value; },
};
const env = { get: (name) => input.env[name] };
const sandbox = {
    console, util, Buffer, URL, URLSearchParams, Date, RED: { util: {} }, context: {}, flow, global, env,
    setTimeout, clearTimeout, setInterval, clearInterval, promisify: util.promisify,
};
const context = vm.createContext(sandbox);
const started = new Set();
const results = [];
for (const step of input.steps) {
    const logged = [];
    // Each entry records whether a msg came with it: Node-RED gives an error to catch nodes only then
    const log = (level) => (text, msg) => logged.push([level, String(text), msg !== undefined]);
    const node = { error: log("error"), warn: log("warn"), log: log("log"), status: () => {} };
    // a step that names a time sees the clock stopped there: Date.now() and new Date() answer it
    if (step.now === null) {
        context.Date = Date;
    } else {
        const now = step.now;
        context.Date = class extends Date {
            constructor(...args) { if (args.length === 0) { super(now); } else { super(...args); } }
            static now() { return now; }
        };
    }
    if (step.initialize && !started.has(step.id)) {
        new vm.Script("(function(node) {" + step.initialize + "\n})").runInContext(context)(node);
    }
    started.add(step.id);
    let result;
    try {
        result = new vm.Script("(function(msg, node) {" + step.func + "\n})").runInContext(context)(step.msg, node);
    } catch (err) {
        // Node-RED logs an error a function throws, with the msg, for the catch nodes
        logged.push(["error", String(err.message), true]);
    }
    // a key whose value is undefined vanishes in JSON, so the payload's keys are reported on their own
    const payload = result == null ? undefined : result.payload;
    const keys = payload !== null && typeof payload === "object" && !Array.isArray(payload) ? Object.keys(payload) : null;
    results.push({ result: result === undefined ? null : result, logged, keys });
}
// Ends the process itself once the output is written: a function's pending timer (a database copy request's ten
// minutes) must not hold a test for as long as the timer.
process.stdout.write(JSON.stringify({ results, global: store, flow: flowStore }), () => process.exit(0));
"""


def run_functions(steps, env=None, context=None, flow=None, modules=(), tz=None):
    """Run (node, msg) steps under node; returns each step's return value and log, and the global context after.

    A step may be (node, msg, now): its function then sees the clock stopped at now, in milliseconds.
    modules names what functionGlobalContext holds beyond the context ("fs", "path", "sqlite"): global.get answers
    Node's module for each. A step whose function throws gets the result null and the error's message in its log.
    tz, a zone name, is the time zone node runs in (the device's clock zone)."""
    payload = {
        "modules": list(modules),
        "env": env or {},
        "global": context or {},
        "flow": flow or {},
        "steps": [{"id": node["id"], "func": node["func"], "initialize": node.get("initialize", ""), "msg": msg,
                   "now": rest[0] if rest else None}
                  for node, msg, *rest in steps],
    }
    # node:sqlite prints an ExperimentalWarning on stderr under Node 22; the tests read stdout only
    result = subprocess.run(["node", "--disable-warning=ExperimentalWarning", "-e", HARNESS],
                            input=json.dumps(payload), capture_output=True, text=True, timeout=30,
                            env={**os.environ, "TZ": tz} if tz else None)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def method_body(node, opening):
    """The body of one method in a template's format: from the line opening to its matching brace, dedented."""
    text = node["format"]
    start = text.index(opening) + len(opening)
    depth = 1
    for end in range(start, len(text)):
        depth += {"{": 1, "}": -1}.get(text[end], 0)
        if depth == 0:
            return textwrap.dedent(text[start:end].strip("\n").rstrip() + "\n")
    raise AssertionError(f"{node['id']}: {opening!r} has no closing brace")


# Runs a template method's body as a function whose this is THIS plus a send that collects what it sends
METHOD_HARNESS = r"""
const sent = [];
const self = { ...THIS, send: (msg) => sent.push(msg) };
new Function(BODY).call(self);
console.log(JSON.stringify(sent));
"""


def run_method(body, this, tz):
    """Runs a template method's body under node in the zone tz (the browser's); returns the messages it sent."""
    script = METHOD_HARNESS.replace("THIS", json.dumps(this)).replace("BODY", json.dumps(body))
    result = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30,
                            env={**os.environ, "TZ": tz})
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


# West and east of UTC, with and without daylight saving time, and two half-hour zones
ZONES = ["America/Los_Angeles", "Europe/Berlin", "Asia/Kolkata", "America/St_Johns"]


def epoch(local, zone, fold=0):
    """Epoch seconds of a wall-clock time in zone; fold=1 picks the second of a time a clock change repeats."""
    return datetime.fromisoformat(local).replace(tzinfo=ZoneInfo(zone), fold=fold).timestamp()


@needs_node
def test_the_harness_stops_the_clock_for_a_step_that_names_a_time():
    """Date.now() and new Date() answer the step's time; new Date(value) still makes that date; a step without a time
    gets the real clock."""
    node = {"id": "clock", "func": "return {payload: [Date.now(), new Date().getTime(), new Date(5).getTime()]};"}
    out = run_functions([(node, {}, SENT_AT), (node, {})])
    assert out["results"][0]["result"]["payload"] == [SENT_AT, SENT_AT, 5]
    real_now, real_date, five = out["results"][1]["result"]["payload"]
    assert real_now > SENT_AT and real_date >= real_now and five == 5


def tab_id(flows, label):
    [tab] = [node for node in flows if node["type"] == "tab" and node["label"] == label]
    return tab["id"]


def named(flows, name):
    [node] = [node for node in flows if node.get("name") == name]
    return node


def endpoint_nodes():
    """The status endpoint's nodes: http in, the token check, the status builder, and the two responses."""
    flows = json.loads(FLOWS.read_text())
    by_id = {node["id"]: node for node in flows}
    [endpoint] = [node for node in flows if node["type"] == "http in" and node.get("url") == "/tm-internal/status"]
    [[check_id]] = endpoint["wires"]
    [[build_id], [refused_id]] = by_id[check_id]["wires"]
    [[answer_id]] = by_id[build_id]["wires"]
    return endpoint, by_id[check_id], by_id[build_id], by_id[answer_id], by_id[refused_id]


def test_tm_internal_status_endpoint_exists():
    flows = json.loads(FLOWS.read_text())
    endpoint, check, build, answer, refused = endpoint_nodes()
    assert endpoint["method"] == "get"
    assert endpoint["z"] == tab_id(flows, "init-config")
    assert check["type"] == "function" and check["outputs"] == 2
    assert "x-tm-internal-token" in check["func"] and "TM_INTERNAL_TOKEN" in check["func"]
    assert build["type"] == "function" and "tm_status" in build["func"]
    assert (answer["type"], answer["statusCode"]) == ("http response", "")
    assert (refused["type"], str(refused["statusCode"])) == ("http response", "401")


@needs_node
@pytest.mark.parametrize("env, header, allowed", [
    ({}, "anything", False),
    ({}, "", False),
    ({}, None, False),
    ({"TM_INTERNAL_TOKEN": ""}, "", False),
    ({"TM_INTERNAL_TOKEN": ""}, None, False),
    ({"TM_INTERNAL_TOKEN": TOKEN}, None, False),
    ({"TM_INTERNAL_TOKEN": TOKEN}, "", False),
    ({"TM_INTERNAL_TOKEN": TOKEN}, "wrong", False),
    ({"TM_INTERNAL_TOKEN": TOKEN}, TOKEN + " ", False),
    ({"TM_INTERNAL_TOKEN": TOKEN}, TOKEN.upper(), False),
    ({"TM_INTERNAL_TOKEN": TOKEN}, TOKEN, True),
], ids=["unset", "unset-empty-header", "unset-no-header", "empty", "empty-no-header", "no-header", "empty-header",
        "wrong", "trailing-space", "case", "right"])
def test_tm_internal_token_check_fails_closed(env, header, allowed):
    """Review Focus 5: the right header passes; anything else, and every request without a token, gets the 401."""
    _, check, *_ = endpoint_nodes()
    headers = {} if header is None else {"x-tm-internal-token": header}
    [step] = run_functions([(check, {"req": {"headers": headers}, "payload": {}})], env=env)["results"]
    passed, refused = step["result"]
    if allowed:
        assert passed is not None and refused is None
    else:
        assert passed is None and refused["payload"] == {"error": "unauthorized"}


def test_init_config_no_longer_reads_time():
    func = named(json.loads(FLOWS.read_text()), "init config defaults")["func"]
    assert "payload.time" not in func
    assert "npt_set" not in func


@needs_node
def test_init_config_defaults_loads_the_new_config_template():
    """A new device's config.yml has no time: section; init config defaults must still pass it on."""
    values = {**load_role_yaml("defaults/main.yml"), "tmsetup_latitude": 0.0, "tmsetup_longitude": 0.0,
              "tmsetup_heading_deg": 0}
    config = yaml.safe_load(render("container/node-red-tm/config/config.yml.j2", **values))
    defaults = named(json.loads(FLOWS.read_text()), "init config defaults")
    [step] = run_functions([(defaults, {"payload": config})])["results"]
    assert step["logged"] == []
    assert step["result"]["payload"]["sensors"]["radars"]["TM_RADAR_SERIAL_PORT_00"]["enabled"] is True


TB_ENV = {"TM_THINGSBOARD_ACCESS_TOKEN": "tb-placeholder-0001"}


@needs_node
def test_thingsboard_without_a_host_is_a_config_error():
    """This init config defaults error passes msg, so the catch records it in tm_status.config.errors. The lat and
    lon checks stay log-only: they flag values that aren't coordinates, and tm-control checks those keys. An old
    bearing that isn't a compass point is no error here: it reads as no heading, and tm-control reports it."""
    flows = json.loads(FLOWS.read_text())
    defaults = named(flows, "init config defaults")
    assert INIT_DEFAULTS in named(flows, "catch: config.yml load errors")["scope"]
    values = {**load_role_yaml("defaults/main.yml"), "tmsetup_latitude": 0.0, "tmsetup_longitude": 0.0,
              "tmsetup_heading_deg": 0}
    config = yaml.safe_load(render("container/node-red-tm/config/config.yml.j2", **values))
    config["thingsboard"] = {"enabled": True}
    config["deployment"] = {"lat": "north", "lon": "west", "bearing": "up"}
    [step] = run_functions([(defaults, {"payload": config})], env=TB_ENV)["results"]
    # The key each message names ("Node-RED config.yml key thingsboard.host needs ..."), and whether msg came with it
    errors = {text.split()[3]: with_msg for level, text, with_msg in step["logged"] if level == "error"}
    assert errors == {"thingsboard.host": True, "deployment.lat": False, "deployment.lon": False}
    assert step["result"]["payload"]["thingsboard"]["enabled"] is False


def new_device_config():
    """The config.yml a new device gets, with its coordinates set to 0.0 and its heading to 0."""
    values = {**load_role_yaml("defaults/main.yml"), "tmsetup_latitude": 0.0, "tmsetup_longitude": 0.0,
              "tmsetup_heading_deg": 0}
    return yaml.safe_load(render("container/node-red-tm/config/config.yml.j2", **values))


def init_defaults_thingsboard(thingsboard, env):
    """Run init config defaults on a new device's config with this thingsboard section; returns it and the log."""
    config = new_device_config()
    config["thingsboard"] = thingsboard
    defaults = named(json.loads(FLOWS.read_text()), "init config defaults")
    [step] = run_functions([(defaults, {"payload": config})], env=env)["results"]
    return step["result"]["payload"]["thingsboard"], step["logged"]


@needs_node
@pytest.mark.parametrize("given, url", [
    ({"host": "tb.example.invalid"}, "https://tb.example.invalid"),
    ({"host": "tb.example.invalid", "protocol": ""}, "https://tb.example.invalid"),
    ({"host": "tb.example.invalid", "protocol": "http"}, "http://tb.example.invalid"),
    ({"host": "tb.example.invalid", "protocol": "https", "port": 8443}, "https://tb.example.invalid:8443"),
    ({"host": "http://tb.example.invalid", "protocol": "https"}, "http://tb.example.invalid"),
    ({"host": "HTTPS://tb.example.invalid"}, "HTTPS://tb.example.invalid"),
], ids=["default-https", "empty-protocol", "http", "port", "scheme-in-host-wins", "scheme-in-host-any-case"])
def test_thingsboard_url_honours_protocol(given, url):
    """The upload URL gets protocol's scheme, https when it's missing; a host that already has a scheme keeps it."""
    thingsboard, logged = init_defaults_thingsboard({"enabled": True, **given}, TB_ENV)
    assert thingsboard["url"] == url
    assert thingsboard["enabled"] is True
    assert logged == []


@needs_node
@pytest.mark.parametrize("host", ["", None], ids=["empty", "null"])
def test_thingsboard_with_an_empty_host_is_a_config_error(host):
    thingsboard, logged = init_defaults_thingsboard({"enabled": True, "host": host}, TB_ENV)
    assert [(level, text.split()[3], with_msg) for level, text, with_msg in logged] == [
        ("error", "thingsboard.host", True)]
    assert thingsboard["enabled"] is False


@needs_node
def test_thingsboard_is_off_without_a_token():
    thingsboard, logged = init_defaults_thingsboard({"enabled": True, "host": "tb.example.invalid"}, {})
    assert thingsboard["enabled"] is False
    [(level, text, _)] = logged
    assert level == "warn" and "TM_THINGSBOARD_ACCESS_TOKEN" in text
    thingsboard, logged = init_defaults_thingsboard({"enabled": False, "host": "tb.example.invalid"}, {})
    assert thingsboard["enabled"] is False
    assert logged == []


@needs_node
def test_thingsboard_switch_still_sees_http_for_https():
    """tb protocol? routes on http or mqtt, so the function still rewrites https after building the URL."""
    thingsboard, _ = init_defaults_thingsboard({"enabled": True, "host": "tb.example.invalid", "protocol": "https"},
                                               TB_ENV)
    assert thingsboard["protocol"] == "http"
    assert thingsboard["url"] == "https://tb.example.invalid"


def test_thingsboard_url_nodes_take_the_token_from_the_environment():
    """The token is rendered from Node-RED's environment by template nodes: an http request node's URL sees only msg."""
    flows = json.loads(FLOWS.read_text())
    by_id = {node["id"]: node for node in flows}
    for node in (by_id["9c944328e288b2dc"], by_id["d739b10ce5fa8f40"]):
        assert node["type"] == "template"
        assert (node["field"], node["fieldType"], node["syntax"]) == ("url", "msg", "mustache")
        assert "{{{env.TM_THINGSBOARD_ACCESS_TOKEN}}}" in node["template"]
        assert "{{{global.config.thingsboard.url}}}" in node["template"]


# ThingsBoard keeps one value per device, key, and millisecond, so two events in one camera frame (a bicycle and its
# rider) would keep only the second (#258). "unique ts per key" moves a telemetry item to the next free millisecond.
TB_TAB, TB_HTTP_GROUP = "f7932be9acc7391c", "43087a735f896849"
TB_TYPE_SWITCH, TB_TELEMETRY_URL, TB_ATTRIBUTES_URL = "dd3f9ef16332021c", "9c944328e288b2dc", "d739b10ce5fa8f40"
MINUTE = 60_000
SENT_AT = 1_780_000_000_000  # the clock when the first message arrives


def unique_ts_node():
    return named(json.loads(FLOWS.read_text()), "unique ts per key")


def telemetry(ts, *keys, frame_time=None):
    """A telemetry message as the upload gate passes it on: {ts, values} with a value for each key."""
    values = {key: {"frame_time": frame_time if frame_time is not None else ts / 1000} for key in keys}
    return {"type": "telemetry", "payload": {"ts": ts, "values": values}}


def sent_ts(*steps):
    """Run (msg, now) steps through unique ts per key in turn; returns each message's ts and the run."""
    node = unique_ts_node()
    out = run_functions([(node, msg, now) for msg, now in steps])
    return [step["result"]["payload"]["ts"] for step in out["results"]], out


def test_unique_ts_sits_between_the_type_switch_and_the_telemetry_url():
    """Only telemetry passes it: the switch's output 1 goes through it to the URL, output 2 (attributes) is unchanged."""
    flows = json.loads(FLOWS.read_text())
    by_id = {node["id"]: node for node in flows}
    node = named(flows, "unique ts per key")
    assert (node["type"], node["z"], node["g"]) == ("function", TB_TAB, TB_HTTP_GROUP)
    assert node["id"] in by_id[TB_HTTP_GROUP]["nodes"]
    assert by_id[TB_TYPE_SWITCH]["wires"] == [[node["id"]], [TB_ATTRIBUTES_URL]]
    assert node["wires"] == [[TB_TELEMETRY_URL]]
    assert node["outputs"] == 1
    sources = [other["id"] for other in flows for wire in other.get("wires", []) if TB_TELEMETRY_URL in wire]
    assert sources == [node["id"]]


@needs_node
def test_unique_ts_gives_each_key_its_own_millisecond():
    """The issue's expected results, in order."""
    ts, _ = sent_ts(
        (telemetry(1000.5, "event"), SENT_AT),
        (telemetry(1000.5, "event"), SENT_AT),
        (telemetry(1000.5, "event"), SENT_AT + 1),
        # an older frame after newer ones keeps its own millisecond
        (telemetry(999, "event"), SENT_AT + 2),
        # another key has its own memory
        (telemetry(1003, "radar"), SENT_AT + 3),
        # the first millisecond free for both keys: 1002 is the event's, 1003 the radar's
        (telemetry(1002, "event", "radar"), SENT_AT + 4),
        # eleven minutes later the earlier ones are forgotten
        (telemetry(1000, "event"), SENT_AT + 11 * MINUTE),
    )
    assert ts == [1000, 1001, 1002, 999, 1003, 1004, 1000]


@needs_node
def test_unique_ts_checks_the_items_keys_and_records_the_ts_for_each():
    """A ts is taken only when one of the item's own keys sent it, and the ts an item ends on is recorded for every
    key in it."""
    ts, _ = sent_ts(
        (telemetry(1000, "event"), SENT_AT),
        # the event's 1000 doesn't take the radar's
        (telemetry(1000, "radar"), SENT_AT),
        (telemetry(2000, "event", "radar"), SENT_AT),
        # 2000 was recorded for both keys
        (telemetry(2000, "radar"), SENT_AT),
        (telemetry(2000, "event"), SENT_AT),
    )
    assert ts == [1000, 1000, 2000, 2001, 2001]


@needs_node
def test_unique_ts_remembers_for_ten_minutes():
    ts, _ = sent_ts(
        (telemetry(1000, "event"), SENT_AT),
        (telemetry(1000, "event"), SENT_AT + 10 * MINUTE),
        (telemetry(1000, "event"), SENT_AT + 10 * MINUTE + 1),
    )
    # the second is ten minutes after the first, which is still remembered; the third comes after the first no longer
    # counts (the sweep that ran with the second, a millisecond too early, still holds it), but the second's 1001 does
    assert ts == [1000, 1001, 1000]


@needs_node
def test_unique_ts_forgets_old_entries():
    """The memory holds what was sent in the last ten minutes, plus at most a minute's worth of older entries, so it
    doesn't grow with the device's uptime: the sweep runs at most once a minute."""
    _, out = sent_ts(
        (telemetry(1000, "event", "radar"), SENT_AT),
        (telemetry(5000, "radar"), SENT_AT + MINUTE),
        (telemetry(2000, "event"), SENT_AT + 11 * MINUTE),
        # within a minute of the last sweep nothing is swept, though 5000 is now older than ten minutes
        (telemetry(3000, "event"), SENT_AT + 11 * MINUTE + 30_000),
    )
    assert out["flow"]["sent_ts"] == {"event": {"2000": SENT_AT + 11 * MINUTE, "3000": SENT_AT + 11 * MINUTE + 30_000},
                                      "radar": {"5000": SENT_AT + MINUTE}}
    assert out["flow"]["sent_ts_swept_at"] == SENT_AT + 11 * MINUTE


@needs_node
def test_unique_ts_removes_a_key_whose_entries_are_all_swept():
    _, out = sent_ts(
        (telemetry(1000, "radar"), SENT_AT),
        (telemetry(2000, "event"), SENT_AT + 11 * MINUTE),
    )
    assert out["flow"]["sent_ts"] == {"event": {"2000": SENT_AT + 11 * MINUTE}}


@needs_node
def test_unique_ts_keeps_entries_from_after_a_clock_that_went_back():
    """An entry stamped later than now (the clock was set back) still counts, and is stamped now, so it is kept for
    ten minutes from now rather than held until the clock is past it again. A clock earlier than the last sweep sweeps
    at once, which stamps every such entry now, not only the ones the new message checks."""
    back = SENT_AT - 60 * MINUTE
    ts, out = sent_ts(
        (telemetry(1000, "event"), SENT_AT),
        (telemetry(2000, "event"), SENT_AT),
        (telemetry(1000, "event"), back),
    )
    assert ts == [1000, 2000, 1001]
    assert out["flow"]["sent_ts"] == {"event": {"1000": back, "2000": back, "1001": back}}
    assert out["flow"]["sent_ts_swept_at"] == back


@needs_node
def test_unique_ts_keeps_an_entry_from_half_a_second_ahead():
    """A step back that doesn't reach the last sweep runs no sweep: the entry from after now still counts."""
    ts, out = sent_ts(
        (telemetry(2000, "event"), SENT_AT),
        (telemetry(1000, "event"), SENT_AT + 30_000),
        (telemetry(1000, "event"), SENT_AT + 29_500),
    )
    assert ts == [2000, 1000, 1001]
    assert out["flow"] == {"sent_ts": {"event": {"2000": SENT_AT, "1000": SENT_AT + 29_500, "1001": SENT_AT + 29_500}},
                           "sent_ts_swept_at": SENT_AT}


@needs_node
def test_unique_ts_leaves_a_ts_too_large_to_count_on():
    """A ts whose whole part isn't a safe integer (2**53 and up) is left as it came and not remembered."""
    ts, out = sent_ts(
        (telemetry(2**53, "event"), SENT_AT),
        (telemetry(2**53, "event"), SENT_AT),
    )
    assert ts == [2**53, 2**53]
    assert out["flow"]["sent_ts"] == {}


@needs_node
def test_unique_ts_leaves_a_ts_that_would_move_past_the_largest_safe_integer():
    """The largest safe integer is kept once; a ts that would have to move past it is left as it came and not
    remembered."""
    ts, out = sent_ts(
        (telemetry(2**53 - 1, "event"), SENT_AT),
        (telemetry(2**53 - 1, "event"), SENT_AT),
        (telemetry(2**53 - 1, "event"), SENT_AT),
        # nothing is recorded for the radar either
        (telemetry(2**53 - 1, "event", "radar"), SENT_AT),
    )
    assert ts == [2**53 - 1] * 4
    assert out["flow"]["sent_ts"] == {"event": {str(2**53 - 1): SENT_AT}}


@needs_node
def test_unique_ts_changes_only_ts():
    """frame_time and time stay exact for the server; the message's type and every value pass on as they came."""
    msg = telemetry(1000.5, "event", frame_time=1.0005)
    msg["payload"]["values"]["event"]["time"] = 1.0004
    [step] = run_functions([(unique_ts_node(), msg, SENT_AT)])["results"]
    assert step["result"] == {"type": "telemetry",
                              "payload": {"ts": 1000, "values": {"event": {"frame_time": 1.0005, "time": 1.0004}}}}
    assert step["logged"] == []


@needs_node
def test_unique_ts_moves_each_item_of_a_batch():
    """The radar's batches are lists of {ts, values}: an item that shares a millisecond with one before it moves, and
    an item without a ts (ThingsBoard gives it the server's time) or with one that isn't a number is left alone."""
    batch = [telemetry(1000, "radar")["payload"], telemetry(1000, "radar")["payload"], {"values": {"radar": {}}},
             {"ts": None, "values": {"radar": {}}}, telemetry(1000.9, "radar")["payload"]]
    [step] = run_functions([(unique_ts_node(), {"type": "telemetry", "payload": batch}, SENT_AT)])["results"]
    assert [item.get("ts", "absent") for item in step["result"]["payload"]] == [1000, 1001, "absent", None, 1002]
    assert step["logged"] == []


@needs_node
def test_plate_recognizer_token_comes_from_the_environment():
    flows = json.loads(FLOWS.read_text())
    by_id = {node["id"]: node for node in flows}
    msg = {"frigate_event": {"frame_time": 1761800000.5}, "frigate_event_api_thumbnail": "thumbnail"}
    context = {"config": {"addons": {"plate_recognizer": {"url": "http://plate-recognizer:8080"}}}}
    [step] = run_functions([(by_id["ce5360091646c733"], msg)], env={"TM_PLATE_RECOGNIZER_TOKEN": "pr-placeholder-0002"},
                           context=context)["results"]
    assert step["result"]["headers"]["Authorization"] == "Token pr-placeholder-0002"
    assert step["result"]["url"] == "http://plate-recognizer:8080/v1/plate-reader/"
    switch = by_id["5e642eb684a874ef"]
    assert (switch["propertyType"], switch["property"]) == ("env", "TM_PLATE_RECOGNIZER_TOKEN")
    assert switch["rules"] == [{"t": "nempty"}]
    assert switch["name"] == "is there a plate_recognizer token?"
    assert switch["wires"] == [["53d832d8012b843b"]]


def test_no_flow_reads_a_secret_from_config():
    for node in json.loads(FLOWS.read_text()):
        for key in ("func", "template", "url", "property"):
            text = str(node.get(key, ""))
            assert "access_token" not in text, (node["id"], key)
            assert "addons.plate_recognizer.token" not in text, (node["id"], key)


@needs_node
@pytest.mark.parametrize("given, expected, errors", [
    ({}, {"survey_id": None}, set()),
    ({"survey_id": "3f9a1c2e-si"}, {"survey_id": "3f9a1c2e-si"}, set()),
    ({"survey_id": "3F9A1C2E-si"}, {"survey_id": "3f9a1c2e-si"}, set()),
    ({"survey_id": "home"}, {"survey_id": None}, {"deployment.survey_id"}),
], ids=["defaults", "set", "case-folded", "not-a-survey-id"])
def test_init_config_defaults_survey_keys(given, expected, errors):
    """survey_id is a valid id or null; a bad value is logged and dropped."""
    config = new_device_config()
    config["deployment"].update(given)
    defaults = named(json.loads(FLOWS.read_text()), "init config defaults")
    [step] = run_functions([(defaults, {"payload": config})])["results"]
    deployment = step["result"]["payload"]["deployment"]
    assert {key: deployment[key] for key in expected} == expected
    logged = [text for level, text, _ in step["logged"] if level == "error"]
    assert {text.split()[3] for text in logged} == errors


@needs_node
@pytest.mark.parametrize("value", ["none", "1", "x", 7], ids=["none", "one", "text", "number"])
def test_init_config_ignores_database_precision(value):
    """A database_precision key left in config.yml (by an old install or a hand edit) is dropped and logged nowhere:
    the database stores two decimals whatever it says."""
    config = new_device_config()
    config["deployment"]["database_precision"] = value
    defaults = named(json.loads(FLOWS.read_text()), "init config defaults")
    [step] = run_functions([(defaults, {"payload": config})])["results"]
    assert "database_precision" not in step["result"]["payload"]["deployment"]
    assert step["logged"] == []


@needs_node
@pytest.mark.parametrize("coordinates", [
    {"lat": "", "lon": ""},
    {"lat": None, "lon": None},
    {},
    {"lat": "45.52252", "lon": "-122.69120"},
], ids=["empty", "null", "missing", "quoted-number"])
def test_init_config_defaults_allows_blank_coordinates(coordinates):
    """Blank coordinates mean no location yet, and a number quoted in YAML is still a number; neither is an error."""
    config = new_device_config()
    config["deployment"] = {"heading_deg": None, **coordinates}
    defaults = named(json.loads(FLOWS.read_text()), "init config defaults")
    [step] = run_functions([(defaults, {"payload": config})])["results"]
    assert [text for level, text, _ in step["logged"] if level == "error"] == []
    deployment = step["result"]["payload"]["deployment"]
    expected = {key: coordinates.get(key) or "" for key in ("lat", "lon")}
    assert {key: deployment[key] for key in ("lat", "lon")} == expected


MISSING = object()


def init_defaults(config):
    """Run init config defaults on config; returns its payload and its errors, each with whether msg came with it."""
    defaults = named(json.loads(FLOWS.read_text()), "init config defaults")
    [step] = run_functions([(defaults, {"payload": config})])["results"]
    return step["result"]["payload"], [(text, with_msg) for level, text, with_msg in step["logged"] if level == "error"]


TIMEZONE_ERROR = "Node-RED config.yml key deployment.timezone is not a time zone name; ignoring it"


@needs_node
@pytest.mark.parametrize("given, expected, errors", [
    ("America/New_York", "America/New_York", []),
    (" Europe/Berlin ", "Europe/Berlin", []),
    (MISSING, None, []),
    (None, None, []),
    ("", None, []),
    (5, None, [TIMEZONE_ERROR]),
    ("not a zone!", None, [TIMEZONE_ERROR]),
    ("../../etc/passwd", None, [TIMEZONE_ERROR]),
    ("a/b/c/d", None, [TIMEZONE_ERROR]),
    ("America/" + "x" * 57, None, [TIMEZONE_ERROR]),
], ids=["zone", "trimmed", "missing", "null", "empty", "number", "words", "path", "four-parts", "65-characters"])
def test_init_config_defaults_timezone(given, expected, errors):
    """deployment.timezone is a zone name by its shape, trimmed, or null; a blank one is null with no error, and
    anything else is null and an error that names the key, never the value."""
    config = new_device_config()
    config["deployment"].pop("timezone", None)
    if given is not MISSING:
        config["deployment"]["timezone"] = given
    payload, logged = init_defaults(config)
    assert payload["deployment"]["timezone"] == expected
    assert [text for text, _ in logged] == errors
    assert all(str(given) not in text for text, _ in logged)
    assert all(sensor["deployment"]["timezone"] == expected
               for kind in payload["sensors"].values() for sensor in kind.values()
               if isinstance(sensor, dict) and sensor.get("enabled") is True)


def heading_config(top, camera=None):
    """A new device's config.yml with this top-level deployment block, and this one for the camera unless None (the
    radar has none)."""
    config = new_device_config()
    config["deployment"] = {key: value for key, value in config["deployment"].items() if key != "heading_deg"}
    config["deployment"].update(top)
    if camera is not None:
        config["sensors"]["cameras"]["picam_h265"]["deployment"] = camera
    return config


def headings(payload):
    """The top level's heading, the camera's, and the radar's."""
    sensors = payload["sensors"]
    return (payload["deployment"]["heading_deg"], sensors["cameras"]["picam_h265"]["deployment"]["heading_deg"],
            sensors["radars"]["TM_RADAR_SERIAL_PORT_00"]["deployment"]["heading_deg"])


def heading_error(path):
    return (f"{path}.heading_deg isn't a whole number from 0 to 359", True)


CAMERA_PATH = "sensors.cameras.picam_h265.deployment"
BAD_HEADINGS = [360, -1, 40.5, "40", True]


@needs_node
@pytest.mark.parametrize("top, sensor, expected, errors", [
    ({}, None, (None, None, None), []),
    ({"heading_deg": 90}, None, (90, 90, 90), []),
    ({"heading_deg": 90}, {}, (90, 90, 90), []),
    ({"heading_deg": 90}, {"lat": 0.0}, (90, 90, 90), []),
    ({"heading_deg": 90}, {"heading_deg": 40}, (90, 40, 90), []),
    ({"heading_deg": 90}, {"heading_deg": None}, (90, None, 90), []),
    ({"heading_deg": 90}, {"heading_deg": ""}, (90, None, 90), []),
    ({"heading_deg": 0}, {"heading_deg": 359}, (0, 359, 0), []),
    ({"heading_deg": 359}, None, (359, 359, 359), []),
    *[({"heading_deg": bad}, None, (None, None, None), ["deployment"]) for bad in BAD_HEADINGS],
    *[({"heading_deg": 90}, {"heading_deg": bad}, (90, None, 90), [CAMERA_PATH]) for bad in BAD_HEADINGS],
], ids=["no-key", "top-reaches-no-block", "top-reaches-empty-block", "top-reaches-block-without-a-heading",
        "sensor-wins", "sensor-null-overrides", "sensor-blank-overrides", "zero-and-359", "top-359",
        *[f"top-{bad!r}" for bad in BAD_HEADINGS], *[f"sensor-{bad!r}" for bad in BAD_HEADINGS]])
def test_init_config_defaults_heading(top, sensor, expected, errors):
    """A whole number from 0 to 359 is kept, a blank one is none, and anything else is none and a config error (given
    with msg, so the catch records it) that names the key's path and never the value. A sensor's block that has a
    heading (or an old bearing) settles its own; one without takes the top level's."""
    payload, logged = init_defaults(heading_config(top, sensor))
    assert headings(payload) == expected
    assert logged == [heading_error(path) for path in errors]


@needs_node
@pytest.mark.parametrize("top", ["", None, MISSING], ids=["empty", "null", "missing"])
@pytest.mark.parametrize("sensor", [None, {"heading_deg": ""}, {"heading_deg": None}],
                         ids=["no-block", "sensor-empty", "sensor-null"])
def test_init_config_defaults_allows_a_blank_heading(top, sensor):
    """A blank heading means none yet, at the top level and per sensor, and is no error."""
    payload, logged = init_defaults(heading_config({} if top is MISSING else {"heading_deg": top}, sensor))
    assert headings(payload) == (None, None, None)
    assert logged == []


@needs_node
@pytest.mark.parametrize("block", [None, [], "text", 5], ids=["null", "list", "text", "number"])
def test_a_sensors_deployment_that_isnt_a_mapping_takes_the_top_levels(block):
    """A sensor's deployment: key with nothing under it reads as null (as when its last hand-set key is taken out).
    That, or anything else that isn't a mapping, is no block: the sensor takes the top level's, as with no key, and
    the load goes on."""
    config = new_device_config()
    sensors = [("cameras", "picam_h265"), ("radars", "TM_RADAR_SERIAL_PORT_00")]
    assert all(config["sensors"][kind][name]["enabled"] is True and "deployment" not in config["sensors"][kind][name]
               for kind, name in sensors)
    without, _ = init_defaults(copy.deepcopy(config))
    for kind, name in sensors:
        config["sensors"][kind][name]["deployment"] = block
    payload, logged = init_defaults(config)
    assert logged == []
    assert payload == without
    assert all(payload["sensors"][kind][name]["deployment"]["lat"] == payload["deployment"]["lat"]
               for kind, name in sensors)


@needs_node
@pytest.mark.parametrize("top, camera, expected", [
    ({"bearing": "NE"}, None, (45, 45, 45)),
    ({"heading_deg": 90}, {"bearing": " NE "}, (90, 45, 90)),
    ({"bearing": "sw", "heading_deg": None}, {"bearing": "nw", "heading_deg": ""}, (225, 315, 225)),
    ({"bearing": "ne", "heading_deg": 100}, {"bearing": "ne", "heading_deg": 100}, (100, 100, 100)),
    ({"bearing": "up"}, None, (None, None, None)),
    ({"heading_deg": 90}, {"bearing": "up"}, (90, None, 90)),
    ({"heading_deg": 90}, {"bearing": None}, (90, None, 90)),
], ids=["top-ne", "sensor-ne", "blank-heading-beside-a-bearing", "heading-wins", "top-not-a-point",
        "sensor-not-a-point", "sensor-blank-bearing"])
def test_init_config_defaults_reads_an_old_bearing_as_its_centre(top, camera, expected):
    """A file from before headings may still say bearing: one of the eight points, trimmed and lower-cased, is its
    centre, and anything else is none. It is no error here (tm-control's Status page reports it), and the bearing key
    is gone afterwards."""
    payload, logged = init_defaults(heading_config(top, camera))
    assert headings(payload) == expected
    assert logged == []
    blocks = [payload["deployment"], *(sensor["deployment"] for kind in payload["sensors"].values()
                                       for sensor in (kind or {}).values() if sensor.get("enabled") is True)]
    assert len(blocks) == 3 and not any("bearing" in block for block in blocks)


# One table of top-level deployment blocks, read by the flows and by tm-control's read_heading. JavaScript can't tell
# 40.0 from 40, so both read it as 40; the Status check and migrate go through read_heading.
HEADING_BLOCKS = [
    {},
    {"heading_deg": 0},
    {"heading_deg": 40},
    {"heading_deg": 359},
    {"heading_deg": 40.0},
    {"heading_deg": 360},
    {"heading_deg": -1},
    {"heading_deg": 40.5},
    {"heading_deg": "40"},
    {"heading_deg": True},
    {"heading_deg": False},
    {"heading_deg": [40]},
    {"heading_deg": None},
    {"heading_deg": ""},
    {"bearing": "ne"},
    {"bearing": " SW "},
    {"bearing": "n"},
    {"bearing": "up"},
    {"bearing": ""},
    {"bearing": None},
    {"bearing": 90},
    {"bearing": True},
    {"heading_deg": None, "bearing": "w"},
    {"heading_deg": "", "bearing": "nw"},
    {"heading_deg": 100, "bearing": "ne"},
    {"heading_deg": 400, "bearing": "ne"},
    {"heading_deg": "40", "bearing": "ne"},
    {"heading_deg": 0, "bearing": "s"},
]


@needs_node
def test_the_flows_read_a_heading_as_the_control_app_does():
    """Each block goes through init config defaults, at the top level and as a camera's own block, and through
    read_heading; the answers are the same. Moving one rule means moving both."""
    for block in HEADING_BLOCKS:
        expected = read_heading(block)
        top, _ = init_defaults(heading_config(copy.deepcopy(block)))
        assert top["deployment"]["heading_deg"] == expected, block
        if block:  # an empty block takes the top level's heading
            own, _ = init_defaults(heading_config({"heading_deg": 90}, copy.deepcopy(block)))
            assert headings(own)[1] == expected, block


# One table of values for deployment.timezone, read by the flows and by tm-control's read_zone. Moving one rule means
# moving both, whitespace included: JavaScript's trim and Python's strip don't agree about \x1c or \ufeff. ABSENT
# stands for no `timezone` key at all (in the file's block, or in a request's body).
ABSENT = object()
ZONE_VALUES = [
    "America/New_York", " Europe/Berlin ", "Asia/Tokyo\n", "UTC", "Etc/GMT+5", "America/Argentina/Buenos_Aires",
    "Mars/Olympus", None, ABSENT, "", "   ", 5, True, ["Asia/Tokyo"], "not a zone!", "../../etc/passwd", "a/b/c/d",
    "/Asia/Tokyo", "Asia/Tokyo/", "Asia//Tokyo", "a" * 64, "a" * 65, "\x1cAsia/Tokyo", "\ufeffAsia/Tokyo",
    "\u00a0Asia/Tokyo\u3000",
    # Whitespace JavaScript's trim and Python's strip both remove (or both keep), each around a valid name
    "\x1fAsia/Tokyo\x1f", "\x85Asia/Tokyo\x85", "\vAsia/Tokyo\f", " Asia/Tokyo ", "\u1680Asia/Tokyo\u200a",
    "\u2028Asia/Tokyo\u2029", "\u202fAsia/Tokyo\u205f", "\u2028\u2029Asia/Tokyo\u202f\u205f", "\u200bAsia/Tokyo",
    "\u180eAsia/Tokyo",
]


def given_zone(value):
    """The config.yml's deployment block with this value for timezone (no key at all for ABSENT)."""
    config = new_device_config()
    config["deployment"].pop("timezone", None)
    if value is not ABSENT:
        config["deployment"]["timezone"] = value
    return config


@needs_node
def test_the_flows_read_a_zone_as_the_control_app_does():
    """Each value goes through init config defaults and through read_zone; the answers are the same."""
    for value in ZONE_VALUES:
        payload, _ = init_defaults(given_zone(value))
        assert payload["deployment"]["timezone"] == read_zone(value), repr(value)


@needs_node
def test_the_correction_endpoint_validates_a_zone_as_the_control_app_reads_it():
    """The third copy of the rule: for every value, "tm-internal: validate timezone correction" (the request body is
    {"timezone": value}) passes the zone read_zone reads and refuses what it doesn't read. The two values where a
    request's meaning differs from a file's are stated here, not folded into the comparison: null in a body is a
    request to clear the zone, so it passes with a null zone though read_zone(None) is None too; and a body with no
    `timezone` key is refused, since a correction must say which zone it makes."""
    validator = named(json.loads(FLOWS.read_text()), "tm-internal: validate timezone correction")
    for value in ZONE_VALUES:
        body = {} if value is ABSENT else {"timezone": value}
        [step] = run_functions([(validator, {"req": {"params": {"id": SURVEY_ID}}, "payload": body})])["results"]
        passed, refused = step["result"]
        zone = read_zone(value)
        if value is None:
            assert refused is None and passed["params"] == {"$survey_id": SURVEY_ID, "$timezone": None}
        elif value is ABSENT:
            assert passed is None and refused["statusCode"] == 400 and refused["payload"] == bad_request("timezone")
        elif zone is None:
            assert passed is None and refused["statusCode"] == 400 and refused["payload"] == bad_request("timezone"), \
                repr(value)
        else:
            assert refused is None and passed["params"] == {"$survey_id": SURVEY_ID, "$timezone": zone}, repr(value)


# The other four facts of how a sensor is mounted, beside its heading: each a value within its limits, rounded, or
# None for none yet. A config error names the key's path and never the value.
MOUNTING_KEYS = ("pitch_deg", "height_m", "view_distance_m", "mount")
MOUNTING_ERRORS = {
    "pitch_deg": "isn't a number from 0 to 90",
    "height_m": "isn't a number above 0 and at most 100",
    "view_distance_m": "isn't a number from 0 to 1000",
    "mount": "isn't 1 to 32 lower-case letters, digits, or underscores",
}
CAMERA_KEY = ("cameras", "picam_h265")
GIVEN_MOUNTING = {"pitch_deg": 14.94, "height_m": 2.134, "view_distance_m": 7.951, "mount": "tripod"}
KEPT_MOUNTING = {"pitch_deg": 14.9, "height_m": 2.13, "view_distance_m": 7.95, "mount": "tripod"}
BAD_MOUNTING = [("pitch_deg", 91), ("pitch_deg", -1), ("pitch_deg", "15"), ("pitch_deg", True), ("height_m", 0),
                ("height_m", 101), ("height_m", "2"), ("view_distance_m", -1), ("view_distance_m", 1001),
                ("mount", "Tripod!"), ("mount", "m" * 33), ("mount", 5)]


def camera_mounting(payload):
    """The camera's heading and its other four."""
    deployment = payload["sensors"]["cameras"]["picam_h265"]["deployment"]
    return {key: deployment[key] for key in ("heading_deg", *MOUNTING_KEYS)}


@needs_node
@pytest.mark.parametrize("given, expected, errors", [
    ({}, dict.fromkeys(MOUNTING_KEYS), []),
    (dict.fromkeys(MOUNTING_KEYS), dict.fromkeys(MOUNTING_KEYS), []),
    (dict.fromkeys(MOUNTING_KEYS, ""), dict.fromkeys(MOUNTING_KEYS), []),
    (GIVEN_MOUNTING, KEPT_MOUNTING, []),
    *[({**GIVEN_MOUNTING, key: bad}, {**KEPT_MOUNTING, key: None}, [key]) for key, bad in BAD_MOUNTING],
], ids=["no-key", "null", "empty", "rounded", *[f"{key}-{bad!r}"[:40] for key, bad in BAD_MOUNTING]])
def test_init_config_defaults_mounting_keys(given, expected, errors):
    payload, logged = init_defaults(heading_config({"heading_deg": 90}, {"heading_deg": 40, **given}))
    assert camera_mounting(payload) == {"heading_deg": 40, **expected}
    assert logged == [(f"{CAMERA_PATH}.{key} {MOUNTING_ERRORS[key]}", True) for key in errors]


@needs_node
def test_init_config_defaults_mounting_keys_reach_every_enabled_sensor():
    """A sensor with no block of its own (the radar) gets the four too, each None when nothing sets it."""
    payload, logged = init_defaults(heading_config({"heading_deg": 90}, {"heading_deg": 40}))
    radar = payload["sensors"]["radars"]["TM_RADAR_SERIAL_PORT_00"]["deployment"]
    assert {key: radar[key] for key in MOUNTING_KEYS} == dict.fromkeys(MOUNTING_KEYS)
    assert logged == []


@needs_node
@pytest.mark.parametrize("key, value", [("pitch_deg", 0), ("pitch_deg", 90), ("height_m", 0.01), ("height_m", 100),
                                        ("view_distance_m", 0), ("view_distance_m", 1000)])
def test_init_config_defaults_limits_are_inclusive(key, value):
    payload, logged = init_defaults(heading_config({"heading_deg": 90}, {"heading_deg": 40, key: value}))
    assert camera_mounting(payload)[key] == value
    assert logged == []


# Where a radar points and what the street in its view looks like: the angle into the road, the street's six facts, and
# the intersection tick, which a camera has too. Each is a value within its limits or None; a config error names the
# key's path and never the value. A radar's key on another kind of sensor is None with no error.
STREET_KEYS = ("lane_distance_m", "lane_width_m", "lanes_inbound", "lanes_outbound", "turn_lane", "inbound_side",
               "intersection")
AIM_KEYS = ("road_angle_deg", *STREET_KEYS)
AIM_ERRORS = {
    "road_angle_deg": "isn't a number from 0 to 89",
    "lane_distance_m": "isn't a number from 0 to 100",
    "lane_width_m": "isn't a number above 0 and at most 10",
    "lanes_inbound": "isn't a whole number from 0 to 3",
    "lanes_outbound": "isn't a whole number from 0 to 3",
    "turn_lane": "isn't true or false",
    "inbound_side": "isn't near or far",
    "intersection": "isn't true or false",
}
RADAR_DEPLOYMENT_PATH = "sensors.radars.TM_RADAR_SERIAL_PORT_00.deployment"
GIVEN_AIM = {"road_angle_deg": 20.04, "lane_distance_m": 2.7, "lane_width_m": 3.4, "lanes_inbound": 1,
             "lanes_outbound": 2, "turn_lane": True, "inbound_side": "near", "intersection": True}
KEPT_AIM = {**GIVEN_AIM, "road_angle_deg": 20.0}
BAD_AIM = [("road_angle_deg", 90), ("road_angle_deg", -1), ("road_angle_deg", "20"), ("lane_distance_m", -1),
           ("lane_distance_m", 101), ("lane_width_m", 0), ("lane_width_m", 10.01), ("lanes_inbound", 4),
           ("lanes_inbound", 1.5), ("lanes_inbound", "2"), ("turn_lane", "yes"), ("inbound_side", "left"),
           ("intersection", "yes please"), ("intersection", 1)]


def aim_config(radar=None, camera=None, top=None):
    """A new device's config.yml with these deployment blocks for the radar and the camera (None: no block of its own)
    and this much more in the top-level block."""
    config = heading_config({"heading_deg": 90, **(top or {})}, camera)
    if radar is not None:
        config["sensors"]["radars"]["TM_RADAR_SERIAL_PORT_00"]["deployment"] = radar
    return config


def aim_of(payload, sensor_type, sensor_name):
    deployment = payload["sensors"][sensor_type][sensor_name]["deployment"]
    return {key: deployment[key] for key in AIM_KEYS}


def radar_aim(payload):
    return aim_of(payload, "radars", "TM_RADAR_SERIAL_PORT_00")


def camera_aim(payload):
    return aim_of(payload, "cameras", "picam_h265")


@needs_node
@pytest.mark.parametrize("given, expected, errors", [
    ({}, dict.fromkeys(AIM_KEYS), []),
    (GIVEN_AIM, KEPT_AIM, []),
    *[({**GIVEN_AIM, key: bad}, {**KEPT_AIM, key: None}, [key]) for key, bad in BAD_AIM],
], ids=["no-key", "given", *[f"{key}-{bad!r}"[:40] for key, bad in BAD_AIM]])
def test_init_config_defaults_aim_keys(given, expected, errors):
    payload, logged = init_defaults(aim_config({"heading_deg": 180, **given}))
    assert radar_aim(payload) == expected
    assert logged == [(f"{RADAR_DEPLOYMENT_PATH}.{key} {AIM_ERRORS[key]}", True) for key in errors]


@needs_node
@pytest.mark.parametrize("key, value", [("road_angle_deg", 0), ("road_angle_deg", 89), ("lane_distance_m", 0),
                                        ("lane_distance_m", 100), ("lane_width_m", 0.01), ("lane_width_m", 10),
                                        ("lanes_inbound", 0), ("lanes_inbound", 3), ("lanes_outbound", 0),
                                        ("lanes_outbound", 3), ("inbound_side", "far")])
def test_init_config_defaults_aim_limits_are_inclusive(key, value):
    payload, logged = init_defaults(aim_config({"heading_deg": 180, key: value}))
    assert radar_aim(payload)[key] == value
    assert logged == []


@needs_node
@pytest.mark.parametrize("value", [False, None, "", MISSING], ids=["false", "null", "empty", "missing"])
def test_false_and_blank_ticks_are_empty(value):
    ticks = {} if value is MISSING else {"turn_lane": value, "intersection": value}
    payload, logged = init_defaults(aim_config({"heading_deg": 180, **ticks}, {"heading_deg": 40, **ticks}))
    assert (radar_aim(payload)["turn_lane"], radar_aim(payload)["intersection"]) == (None, None)
    assert camera_aim(payload)["intersection"] is None
    assert logged == []


@needs_node
def test_a_radars_keys_on_a_camera_are_dropped_without_an_error():
    """The camera's own block, or the top-level block handed down, may set a radar's keys, even wrong ones: on a
    camera each is None, with no error, and the camera keeps its intersection."""
    payload, logged = init_defaults(aim_config(camera={"heading_deg": 40, **GIVEN_AIM, "lanes_inbound": 4}))
    assert camera_aim(payload) == {**dict.fromkeys(STREET_KEYS[:-1]), "road_angle_deg": None, "intersection": True}
    assert logged == []
    payload, logged = init_defaults(aim_config(top={**GIVEN_AIM, "inbound_side": "left"}))
    assert camera_aim(payload) == {**dict.fromkeys(AIM_KEYS), "intersection": True}
    assert radar_aim(payload) == {**KEPT_AIM, "inbound_side": None}
    assert logged == [(f"{RADAR_DEPLOYMENT_PATH}.inbound_side {AIM_ERRORS['inbound_side']}", True)]


@needs_node
@pytest.mark.parametrize("value, expected, errors", [
    (True, True, []), ("yes", None, ["intersection"]), (1, None, ["intersection"]),
], ids=["ticked", "yes", "one"])
def test_a_camera_keeps_its_own_intersection(value, expected, errors):
    payload, logged = init_defaults(aim_config(camera={"heading_deg": 40, "intersection": value}))
    assert camera_aim(payload)["intersection"] is expected
    assert radar_aim(payload)["intersection"] is None
    assert logged == [(f"{CAMERA_PATH}.{key} {AIM_ERRORS[key]}", True) for key in errors]


@needs_node
def test_an_air_quality_monitor_has_none_of_the_eight():
    config = aim_config()
    config["sensors"]["airquality_monitors"]["sensorname01"]["enabled"] = True
    config["sensors"]["airquality_monitors"]["sensorname01"]["deployment"] = {**GIVEN_AIM, "lanes_outbound": 9}
    payload, logged = init_defaults(config)
    assert aim_of(payload, "airquality_monitors", "sensorname01") == dict.fromkeys(AIM_KEYS)
    assert logged == []


OLD_STREET_KEYS = ("lanes_toward", "lanes_away", "toward_side")  # the names before inbound and outbound


def test_the_flows_name_none_of_the_old_street_keys():
    """No flow and no upload list reads or writes the street's names from before: tm-control migrate renames them in
    config.yml before Node-RED starts, and 0015 renames tmdb's columns."""
    for path in (FLOWS, UPLOAD_LISTS):
        text = path.read_text()
        assert [key for key in OLD_STREET_KEYS if key in text] == [], path.name


@needs_node
def test_an_old_street_key_is_not_read():
    """A radar's block that still holds the old names gives no street and no message: nothing falls back to them."""
    config = aim_config({"heading_deg": 180, "lanes_toward": 2, "lanes_away": 1, "toward_side": "far"})
    defaults = named(json.loads(FLOWS.read_text()), "init config defaults")
    [step] = run_functions([(defaults, {"payload": config})])["results"]
    deployment = step["result"]["payload"]["sensors"]["radars"]["TM_RADAR_SERIAL_PORT_00"]["deployment"]
    assert {key: deployment[key] for key in ("lanes_inbound", "lanes_outbound", "inbound_side")} == dict.fromkeys(
        ("lanes_inbound", "lanes_outbound", "inbound_side"))
    assert step["logged"] == []


# The rounding edges are chosen on the doubles' exact values: 90.05, 100.005 and 1000.005 are held a hair below the half
# and round back inside, 0.005 and -0.005 a hair above it, and 0.004 rounds to 0, which a height refuses.
LIMIT_EDGES = {
    "pitch_deg": [0, 90, 90.04, 90.05, 90.06, 91, -0.04, -0.05, -0.06, -1, 14.96, 0.04, "15", True, [1]],
    "height_m": [0.01, 100, 0, 0.004, 0.005, 100.004, 100.005, 100.006, 101, -2, 3.665, "2", False, [1]],
    "view_distance_m": [0, 1000, -0.004, -0.005, 1000.004, 1000.005, 1000.006, 1001, -1, 13.664, "7", True, [1]],
    "mount": ["tripod", "a" * 32, "a" * 33, "Tripod", " tripod", "tripod ", "tripod\n", "a b", "a-b", "é", 5, True, [1]],
}


@needs_node
def test_mounting_limits_match_the_control_apps():
    """Each limit, one step past it and the rounding edges go through both copies the flows hold of the table (init
    config defaults, on what config.yml gives, and the validator of a mounting correction, on what the control app
    sends), and what each keeps or refuses is what mounting.read keeps or refuses."""
    flows = json.loads(FLOWS.read_text())
    defaults = named(flows, "init config defaults")
    validator = named(flows, "tm-internal: validate mounting correction")
    cases = [(key, value) for key, values in LIMIT_EDGES.items() for value in values]
    expected = [getattr(mounting.read(*CAMERA_KEY, {key: value}), key) for key, value in cases]
    assert any(value is None for value in expected) and any(value is not None for value in expected)

    steps = [(defaults, {"payload": heading_config({"heading_deg": 90}, {"heading_deg": 40, key: value})})
             for key, value in cases]
    for (key, value), step, want in zip(cases, run_functions(steps)["results"], expected):
        camera = step["result"]["payload"]["sensors"]["cameras"]["picam_h265"]["deployment"]
        assert camera[key] == want, (key, value)
        errors = [text for level, text, with_msg in step["logged"] if level == "error"]
        assert errors == ([] if want is not None else [f"{CAMERA_PATH}.{key} {MOUNTING_ERRORS[key]}"]), (key, value)

    steps = [(validator, {"req": {"params": {"id": DEPLOYMENT_ID}}, "payload": mounting_body(**{key: value})})
             for key, value in cases]
    for (key, value), step, want in zip(cases, run_functions(steps)["results"], expected):
        passed, refused = step["result"]
        if want is None:
            assert passed is None and refused["payload"] == bad_request(key), (key, value)
        else:
            assert refused is None and passed["params"][f"${key}"] == want, (key, value)


# The same table for the eight facts of where a radar points: each limit, one step past it, and the rounding edges (the
# doubles' exact values, as above), through "init config defaults" on a radar's own block. A blank tick or side is none
# with no error; a false tick is none with no error.
RADAR_KEY = ("radars", "TM_RADAR_SERIAL_PORT_00")
AIM_LIMIT_EDGES = {
    "road_angle_deg": [0, 89, 89.04, 89.05, 89.06, 90, -0.04, -0.05, -0.06, -1, 20.04, 0.04, "20", True, [1]],
    "lane_distance_m": [0, 100, 100.004, 100.005, 100.006, 101, -0.004, -0.005, -0.006, -1, 2.665, "2", True, [1]],
    "lane_width_m": [0.01, 10, 0, 0.004, 0.005, 10.004, 10.005, 10.006, 11, -2, 3.665, "3", False, [1]],
    "lanes_inbound": [0, 3, 2, 4, -1, 1.5, 2.0, 1e30, "2", True, False, [1]],
    "lanes_outbound": [0, 3, 2, 4, -1, 1.5, 2.0, 1e30, "2", True, False, [1]],
    "turn_lane": [True, False, None, "", "yes", "true", 1, 0, [1]],
    "inbound_side": ["near", "far", None, "", "Near", "left", "near ", 5, True, [1]],
    "intersection": [True, False, None, "", "yes please", 1, 0, [1]],
}


def _is_blank_or_false(key, value):
    """A value the flows read as none without an error: blank, or a tick that is false."""
    return value is None or (isinstance(value, str) and value == "") or (
        key in ("turn_lane", "intersection") and value is False)


@needs_node
def test_aim_limits_match_the_control_apps():
    """Each limit of the eight, one step past it, and the rounding edges go through "init config defaults" on what
    config.yml gives, and what it keeps or refuses is what mounting.read keeps or refuses. A deployment: block with
    nothing under it, or anything else that isn't a mapping, is no block in both, on a radar and on a camera."""
    flows = json.loads(FLOWS.read_text())
    defaults = named(flows, "init config defaults")
    validator = named(flows, "tm-internal: validate mounting correction")
    cases = [(key, value) for key, values in AIM_LIMIT_EDGES.items() for value in values]
    expected = [getattr(mounting.read(*RADAR_KEY, {key: value}), key) for key, value in cases]
    assert any(value is None for value in expected) and any(value is not None for value in expected)

    steps = [(defaults, {"payload": aim_config({"heading_deg": 180, key: value})}) for key, value in cases]
    for (key, value), step, want in zip(cases, run_functions(steps)["results"], expected):
        radar = step["result"]["payload"]["sensors"]["radars"]["TM_RADAR_SERIAL_PORT_00"]["deployment"]
        assert radar[key] == want and isinstance(radar[key], bool) == isinstance(want, bool), (key, value)
        errors = [text for level, text, with_msg in step["logged"] if level == "error"]
        refused = want is None and not _is_blank_or_false(key, value)
        assert errors == ([f"{RADAR_DEPLOYMENT_PATH}.{key} {AIM_ERRORS[key]}"] if refused else []), (key, value)

    # the angle into the road is the one of the eight the correction's validator takes
    edges = AIM_LIMIT_EDGES["road_angle_deg"]
    steps = [(validator, {"req": {"params": {"id": DEPLOYMENT_ID}}, "payload": mounting_body(road_angle_deg=value)})
             for value in edges]
    for value, step in zip(edges, run_functions(steps)["results"]):
        want = mounting.read(*RADAR_KEY, {"road_angle_deg": value}).road_angle_deg
        passed, refused = step["result"]
        if want is None:
            assert passed is None and refused["payload"] == bad_request("road_angle_deg"), value
        else:
            assert refused is None and passed["params"]["$road_angle_deg"] == want, value

    # no block
    for block in (None, [], "text", 5):
        config = aim_config()
        for kind, name in (RADAR_KEY, CAMERA_KEY):
            config["sensors"][kind][name]["deployment"] = block
        payload, logged = init_defaults(config)
        assert logged == []
        for kind, name in (RADAR_KEY, CAMERA_KEY):
            read = mounting.read(kind, name, block)
            assert aim_of(payload, kind, name) == {key: getattr(read, key) for key in AIM_KEYS}, (kind, block)


# The radar's cosine keys: each a number that rounds to 0 through 89 at one decimal, else 0.
COSINE_VALUES = [MISSING, None, "", 0, 89, 18.94, 18.56, 0.04, 0.05, 89.04, 89.05, 89.06, 89.96, -0.04, -0.05, -1, 90,
                 12.25, "20", True, False, [20]]


@needs_node
def test_cosine_keys_are_read_as_the_control_app_reads_them():
    """Both keys, over each value and its neighbour in the list, go through "init config defaults" on a radar's entry
    and through mounting.read_cosine; they give the same two numbers."""
    pairs = list(zip(COSINE_VALUES, COSINE_VALUES[1:] + COSINE_VALUES[:1]))
    keys = ("cosine_inbound_deg", "cosine_outbound_deg")
    defaults = named(json.loads(FLOWS.read_text()), "init config defaults")
    configs = [dict(zip(keys, pair)) for pair in pairs]
    steps = [(defaults, {"payload": radar_config(**given)}) for given in configs]
    kept = []
    for given, step in zip(configs, run_functions(steps)["results"]):
        radar = step["result"]["payload"]["sensors"]["radars"][RADAR_NAME]
        read = {key: value for key, value in given.items() if value is not MISSING}
        assert (radar["cosine_inbound_deg"], radar["cosine_outbound_deg"]) == mounting.read_cosine(read), given
        kept.append(mounting.read_cosine(read))
    assert any(pair != (0, 0) for pair in kept) and any(0 in pair for pair in kept)
    # an entry that isn't a mapping is read as zero in both
    assert mounting.read_cosine(None) == (0, 0)


# The radar's setup: the Traffic Monitor's own commands, then the extra commands from opt_api_commands_array, then the
# two cosine angles from their typed keys, each with one decimal. A ^/ command reaches the radar only from the keys. A
# config error names the key's path and never the value.
RADAR_NAME = "TM_RADAR_SERIAL_PORT_00"
RADAR_PATH = f"sensors.radars.{RADAR_NAME}"
FIXED_RADAR_COMMANDS = ["OJ", "US", "F2", "S2", "K+", "IG", "ON", "OU", "OT", "Oh", "Oc", "@O", "@|300\n", "OM",
                        "M>20\n", "OS", "R>5\n", "O3"]
ZERO_COSINE = ["^/+0.0\n", "^/-0.0\n"]
EXTRAS = f"{RADAR_PATH}.opt_api_commands_array"
EXTRAS_NOT_A_LIST = (f"{EXTRAS} isn't a list of text", True)
EXTRAS_HOLD_A_COSINE = (f"{EXTRAS} holds a cosine command (^/), which is never sent from "
                        "there. Set cosine_inbound_deg and cosine_outbound_deg, or use the Mounting page.", True)
EXTRAS_NOT_PRINTABLE = (f"{EXTRAS} holds an entry that isn't 1 to 80 printable characters, which is never sent.", True)
EXTRAS_HOLD_A_SPEED_MIN = (f"{EXTRAS} holds a slowest-speed command (R>), which is never sent from there. Set "
                           "speed_min.", True)
EXTRAS_HOLD_A_MAGNITUDE_MIN = (f"{EXTRAS} holds a signal-threshold command (M>), which is never sent from there. Set "
                               "magnitude_min.", True)
EXTRAS_HOLD_A_SPEED_UNIT = (f"{EXTRAS} holds a speed unit command, which is never sent from there. Set speed_unit.",
                            True)
EXTRAS_TOO_MANY = (f"{EXTRAS} holds more than 20 commands; the rest are never sent.", True)
# The list's error for each reason core/radar_settings gives for refusing an entry
EXTRAS_ERROR = {
    "empty": EXTRAS_NOT_PRINTABLE, "characters": EXTRAS_NOT_PRINTABLE, "too_long": EXTRAS_NOT_PRINTABLE,
    "cosine": EXTRAS_HOLD_A_COSINE, "speed_min": EXTRAS_HOLD_A_SPEED_MIN, "magnitude_min": EXTRAS_HOLD_A_MAGNITUDE_MIN,
    "speed_unit": EXTRAS_HOLD_A_SPEED_UNIT,
}
BAD_COSINE = ["20", True, -1, 90, 89.96, [20]]


def cosine_error(key):
    return (f"{RADAR_PATH}.{key} isn't a number from 0 to 89", True)


def radar_config(**keys):
    """A new device's config.yml with these keys set on its radar; MISSING takes a key out."""
    config = new_device_config()
    radar = config["sensors"]["radars"][RADAR_NAME]
    for key, value in keys.items():
        if value is MISSING:
            radar.pop(key, None)
        else:
            radar[key] = value
    return config


def radar_setup(config):
    """The radar's entry after init config defaults, and the node's errors."""
    payload, errors = init_defaults(config)
    return payload["sensors"]["radars"][RADAR_NAME], errors


@needs_node
@pytest.mark.parametrize("given, expected, errors", [
    ({}, (0, 0), []),
    ({"cosine_inbound_deg": None, "cosine_outbound_deg": ""}, (0, 0), []),
    ({"cosine_inbound_deg": 18.94, "cosine_outbound_deg": 18.56}, (18.9, 18.6), []),
    ({"cosine_inbound_deg": 0, "cosine_outbound_deg": 89}, (0, 89), []),
    *[({"cosine_inbound_deg": bad, "cosine_outbound_deg": 18.6}, (0, 18.6), ["cosine_inbound_deg"])
      for bad in BAD_COSINE],
    *[({"cosine_inbound_deg": 18.9, "cosine_outbound_deg": bad}, (18.9, 0), ["cosine_outbound_deg"])
      for bad in BAD_COSINE],
], ids=["missing", "blank", "rounded", "limits", *[f"inbound-{bad!r}" for bad in BAD_COSINE],
        *[f"outbound-{bad!r}" for bad in BAD_COSINE]])
def test_cosine_keys(given, expected, errors):
    """A blank angle is 0. A number is rounded to one decimal, then must be 0 to 89; anything else is 0 for that key
    and one config error, given with msg so the catch records it, that names the key's path and holds no value."""
    radar, logged = radar_setup(radar_config(**given))
    assert (radar["cosine_inbound_deg"], radar["cosine_outbound_deg"]) == expected
    assert radar["api_commands"][-2:] == [f"^/+{expected[0]:.1f}\n", f"^/-{expected[1]:.1f}\n"]
    assert logged == [cosine_error(key) for key in errors]


@needs_node
def test_the_cosine_commands_come_last():
    radar, logged = radar_setup(radar_config(cosine_inbound_deg=18.9, cosine_outbound_deg=18.6,
                                             opt_api_commands_array='["OL", "R<60\\n"]'))
    assert radar["api_commands"] == [*FIXED_RADAR_COMMANDS, "OL", "R<60\n", "^/+18.9\n", "^/-18.6\n"]
    assert logged == []


@needs_node
def test_a_new_devices_radar_is_sent_what_it_was():
    """The installer's file sends the radar the same 0 in both directions that its old extra commands did, and the
    unit, threshold, and slowest speed it was always sent."""
    radar, logged = radar_setup(new_device_config())
    assert radar["api_commands"] == [*FIXED_RADAR_COMMANDS, *ZERO_COSINE]
    assert logged == []


@needs_node
def test_a_cosine_command_in_the_extras_is_never_sent():
    """Each entry whose trimmed text starts with ^/ is left out; the radar is sent the keys' angles, and the list gets
    one error by its path."""
    radar, logged = radar_setup(radar_config(
        cosine_inbound_deg=12.5, opt_api_commands_array='["OL", "^/+20.0\\n", "  ^/-20.0\\n", "R<60\\n"]'))
    assert radar["api_commands"] == [*FIXED_RADAR_COMMANDS, "OL", "R<60\n", "^/+12.5\n", "^/-0.0\n"]
    assert logged == [EXTRAS_HOLD_A_COSINE]


@needs_node
def test_extra_commands_as_a_list():
    """A YAML list of text is read: each entry is sent between the Traffic Monitor's own commands and the angles, a
    command of three characters or more with a line feed after it."""
    radar, logged = radar_setup(radar_config(opt_api_commands_array=["OL", "R<60"]))
    assert radar["api_commands"] == [*FIXED_RADAR_COMMANDS, "OL", "R<60\n", *ZERO_COSINE]
    assert logged == []


@needs_node
def test_extra_commands_in_the_old_string():
    """A string that holds a JSON list of text, as older files have, is read the same way."""
    radar, logged = radar_setup(radar_config(opt_api_commands_array='["OL", "R<60\\n"]'))
    assert radar["api_commands"] == [*FIXED_RADAR_COMMANDS, "OL", "R<60\n", *ZERO_COSINE]
    assert logged == []


@needs_node
def test_an_entry_keeps_its_own_ending():
    radar, logged = radar_setup(radar_config(opt_api_commands_array=["OL\n", "K=2\r"]))
    assert radar["api_commands"] == [*FIXED_RADAR_COMMANDS, "OL\n", "K=2\r", *ZERO_COSINE]
    assert logged == []


@needs_node
@pytest.mark.parametrize("entry, error", [
    ("R>3", EXTRAS_HOLD_A_SPEED_MIN), (" R>3\n", EXTRAS_HOLD_A_SPEED_MIN), ("M>30", EXTRAS_HOLD_A_MAGNITUDE_MIN),
    ("UK", EXTRAS_HOLD_A_SPEED_UNIT), ("^/+20.0\n", EXTRAS_HOLD_A_COSINE),
])
def test_an_owned_command_in_the_extras_is_never_sent(entry, error):
    """A command one of the radar's keys sets is left out, even listed twice; the entries beside it are sent, and the
    list gets that kind's error once, by its path."""
    radar, logged = radar_setup(radar_config(opt_api_commands_array=["OL", entry, "R<60", entry]))
    assert radar["api_commands"] == [*FIXED_RADAR_COMMANDS, "OL", "R<60\n", *ZERO_COSINE]
    assert logged == [error]


@needs_node
def test_entries_that_are_not_commands():
    """A list that holds anything but text is no list: nothing extra is sent. In a list of text, an entry that isn't 1
    to 80 printable characters is left out, and the list gets one error for all of them."""
    not_commands = ["", "   ", "x" * 81, "R<60é"]
    radar, logged = radar_setup(radar_config(opt_api_commands_array=["OL", *not_commands, 5, {"a": 1}]))
    assert radar["api_commands"] == [*FIXED_RADAR_COMMANDS, *ZERO_COSINE]
    assert logged == [EXTRAS_NOT_A_LIST]
    for value in (["OL", *not_commands], json.dumps(["OL", *not_commands])):
        radar, logged = radar_setup(radar_config(opt_api_commands_array=value))
        assert radar["api_commands"] == [*FIXED_RADAR_COMMANDS, "OL", *ZERO_COSINE]
        assert logged == [EXTRAS_NOT_PRINTABLE]


@needs_node
def test_the_twenty_first_command_is_not_sent():
    """The first 20 entries are read; the rest are neither sent nor checked, and the list gets one error."""
    entries = [f"K{n}" for n in range(1, 21)] + ["R>3", "K21", "", "K23", "K24"]
    assert len(entries) == 25 and radar_settings.COMMANDS_MAX == 20
    radar, logged = radar_setup(radar_config(opt_api_commands_array=entries))
    assert radar["api_commands"] == [*FIXED_RADAR_COMMANDS, *[radar_settings.sent(entry) for entry in entries[:20]],
                                     *ZERO_COSINE]
    assert logged == [EXTRAS_TOO_MANY]
    radar, logged = radar_setup(radar_config(opt_api_commands_array=entries[:20]))
    assert len(radar["api_commands"]) == len(FIXED_RADAR_COMMANDS) + 20 + len(ZERO_COSINE)
    assert logged == []


@needs_node
def test_each_kind_of_error_is_given_once_in_the_tables_order():
    radar, logged = radar_setup(radar_config(opt_api_commands_array=[
        "US", "M>1", "R>1", "^/+1", "x" * 81, "", "OL", "UK", "R<60é", "^/-1"] + ["OL"] * 11))
    assert radar["api_commands"] == [*FIXED_RADAR_COMMANDS, *["OL"] * 11, *ZERO_COSINE]
    assert logged == [EXTRAS_NOT_PRINTABLE, EXTRAS_HOLD_A_COSINE, EXTRAS_HOLD_A_SPEED_MIN, EXTRAS_HOLD_A_MAGNITUDE_MIN,
                      EXTRAS_HOLD_A_SPEED_UNIT, EXTRAS_TOO_MANY]


# Entries for the flows and core/radar_settings to agree on, each sent alone: a range of commands, every line ending,
# the lengths about the limit, characters outside printable ASCII, and each reason's own cases and near misses.
SHARED_EXTRAS = [
    "OL", "O", "R<60", "R<60\n", "R<60\r\n", "OL\n", "K=2\r", "OL\r\n", " OL", "OL ", "$C=my network", "uC", "r>3",
    "m>30", "UCC", "x" * radar_settings.COMMAND_MAX, "x" * radar_settings.COMMAND_MAX + "\n",
    "x" * (radar_settings.COMMAND_MAX + 1), "", " ", "   ", "\n", "\r\n", "\n\n", "R<60é", "R>é", "A\tB", "OL\u00a0",
    "\U0001f600", "R>3", " R>3\n", "  R>", "M>30", "M>", "UC", "UF", "UK", "UM", "US", " US ", "UK\n",
    "^/" + "x" * radar_settings.COMMAND_MAX, "^", "^/", "^/+", "^/+20.0\n", "^/-0.00\n", "  ^/-20.0\n", "\t^/+5",
    "^/+abc", "^/+95", "^/20", "^/x", "x^/+20", "R^/+5\n", "OL ^/+5", "^ /+5", "/^+5", "^/+12.34\r\n", "\n^/-1",
]


@needs_node
def test_the_flows_send_what_the_control_app_says():
    """Each entry, alone in a list in either form, is sent as radar_settings.sent gives it, or left out when that is
    None, with the error for radar_settings' reason; no error holds the entry."""
    assert set(EXTRAS_ERROR) == set(radar_settings.REASONS)
    defaults = named(json.loads(FLOWS.read_text()), "init config defaults")
    values = [value for entry in SHARED_EXTRAS for value in ([entry], json.dumps([entry]))]
    steps = [(defaults, {"payload": radar_config(opt_api_commands_array=value)}) for value in values]
    refused = set()
    for value, step in zip(values, run_functions(steps)["results"]):
        [entry] = value if isinstance(value, list) else json.loads(value)
        reason = radar_settings.refusal(radar_settings.split_ending(entry)[0])
        commands = step["result"]["payload"]["sensors"]["radars"][RADAR_NAME]["api_commands"]
        errors = [(text, with_msg) for level, text, with_msg in step["logged"] if level == "error"]
        line = radar_settings.sent(entry)
        assert commands == [*FIXED_RADAR_COMMANDS, *([] if line is None else [line]), *ZERO_COSINE], repr(value)
        assert errors == ([] if reason is None else [EXTRAS_ERROR[reason]]), repr(value)
        if len(entry.strip()) >= 4:
            assert all(entry.strip() not in text for text, _ in errors), repr(value)
        refused.add(reason)
    assert refused == {None, *radar_settings.REASONS}  # every reason, and some entries sent


@needs_node
def test_no_debug_node_on_the_radar_tabs_writes_to_the_journal():
    """A debug node with console on writes what it is given to Node-RED's log, which can hold a radar's command."""
    flows = json.loads(FLOWS.read_text())
    tabs = {tab_id(flows, label) for label in ("capture-radar", "init-config")}
    debug = [node for node in flows if node["type"] == "debug" and node.get("z") in tabs]
    assert debug  # the tabs are found
    assert [node["id"] for node in debug if node.get("console") in (True, "true")] == []


@needs_node
@pytest.mark.parametrize("value, extras, errors", [
    ("not json", [], [EXTRAS_NOT_A_LIST]),
    ('{"a": 1}', [], [EXTRAS_NOT_A_LIST]),
    ('"OL"', [], [EXTRAS_NOT_A_LIST]),
    (5, [], [EXTRAS_NOT_A_LIST]),
    ("   ", [], [EXTRAS_NOT_A_LIST]),
    (True, [], [EXTRAS_NOT_A_LIST]),
    ({"a": "OL"}, [], [EXTRAS_NOT_A_LIST]),
    (["OL"], ["OL"], []),
    ('["OL", 5]', [], [EXTRAS_NOT_A_LIST]),
    ('["^/+1.0\\n", 5]', [], [EXTRAS_NOT_A_LIST]),
    (["OL", 5], [], [EXTRAS_NOT_A_LIST]),
    (["OL", {"a": 1}], [], [EXTRAS_NOT_A_LIST]),
    (["OL", None], [], [EXTRAS_NOT_A_LIST]),
    (["OL", ["R<60"]], [], [EXTRAS_NOT_A_LIST]),
    ('[["OL"]]', [], [EXTRAS_NOT_A_LIST]),
    ("[]", [], []),
    ([], [], []),
    ("", [], []),
    (None, [], []),
    (MISSING, [], []),
], ids=["not-json", "json-object", "json-text", "number", "spaces", "true", "yaml-mapping", "yaml-list",
        "an-item-not-text", "an-item-not-text-beside-a-cosine", "yaml-number", "yaml-mapping-in-a-list", "yaml-null",
        "yaml-list-in-a-list", "json-list-in-a-list", "empty-list", "empty-yaml-list", "empty", "null", "missing"])
def test_extra_commands_that_do_not_parse(value, extras, errors):
    """A value that isn't a list of text, in either form, even one item that isn't text, sends no extra command and is
    one error for the radar; a blank value, or an empty list, is no extra commands and no error."""
    radar, logged = radar_setup(radar_config(opt_api_commands_array=value))
    assert radar["api_commands"] == [*FIXED_RADAR_COMMANDS, *extras, *ZERO_COSINE]
    assert logged == errors


@needs_node
def test_a_radar_that_is_off_gets_its_commands_too():
    """A radar that is off has its list built as one that is on (it is sent when it's switched on); an entry with
    nothing under it stays as it is."""
    config = radar_config(enabled=False, cosine_inbound_deg=12.5, opt_api_commands_array='["OL"]')
    config["sensors"]["radars"]["TM_RADAR_SERIAL_PORT_01"] = None
    payload, logged = init_defaults(config)
    radars = payload["sensors"]["radars"]
    assert radars[RADAR_NAME]["api_commands"] == [*FIXED_RADAR_COMMANDS, "OL", "^/+12.5\n", "^/-0.0\n"]
    assert radars["TM_RADAR_SERIAL_PORT_01"] is None
    assert logged == []


# A radar's own settings: its speed unit, slowest speed, and signal threshold are typed keys, sent where US, R>5, and
# M>20 stand in the fixed list. Nothing set is the list as it was.
UNIT_AT = FIXED_RADAR_COMMANDS.index("US")
SPEED_MIN_AT = FIXED_RADAR_COMMANDS.index("R>5\n")
MAGNITUDE_MIN_AT = FIXED_RADAR_COMMANDS.index("M>20\n")


def setting_error(key, text):
    return (f"{RADAR_PATH}.{key} {text}", True)


UNIT_ERROR = setting_error("speed_unit", f"isn't one of {', '.join(radar_settings.UNITS)}")
SPEED_MIN_ERROR = setting_error("speed_min", "isn't a number from 0 to 10000")
MAGNITUDE_MIN_ERROR = setting_error("magnitude_min", "isn't a whole number from 0 to 65535")


def settings_commands(unit, magnitude_min, speed_min):
    """The fixed list with the three commands in place."""
    commands = list(FIXED_RADAR_COMMANDS)
    commands[UNIT_AT], commands[MAGNITUDE_MIN_AT], commands[SPEED_MIN_AT] = unit, magnitude_min, speed_min
    return [*commands, *ZERO_COSINE]


def unit_case(word):
    """(the word, its command) and (the unit's default slowest speed, its command), as the control app's table has them."""
    unit = radar_settings.UNITS[word]
    return (word, unit.command), (unit.speed_min_default, f"R>{radar_settings.number_text(unit.speed_min_default)}\n")


DEFAULT = radar_settings.DEFAULT_UNIT
OTHER_UNITS = [word for word in radar_settings.UNITS if word != DEFAULT]
NO_BLANK_THRESHOLD = (radar_settings.MAGNITUDE_MIN_DEFAULT, f"M>{radar_settings.MAGNITUDE_MIN_DEFAULT}\n")


@needs_node
@pytest.mark.parametrize("given, unit, speed_min, magnitude_min", [
    ({}, *unit_case(DEFAULT), NO_BLANK_THRESHOLD),
    *[({"speed_unit": word}, *unit_case(word), NO_BLANK_THRESHOLD) for word in OTHER_UNITS],
    ({"speed_min": 7, "magnitude_min": 30}, unit_case(DEFAULT)[0], (7, "R>7\n"), (30, "M>30\n")),
    ({"speed_min": 2.24}, unit_case(DEFAULT)[0], (2.2, "R>2.2\n"), NO_BLANK_THRESHOLD),
    ({"speed_min": 0, "magnitude_min": 0}, unit_case(DEFAULT)[0], (0, "R>0\n"), (0, "M>0\n")),
    ({"speed_unit": None, "speed_min": "", "magnitude_min": MISSING}, *unit_case(DEFAULT), NO_BLANK_THRESHOLD),
    ({"speed_unit": OTHER_UNITS[-1], "speed_min": 300.04, "magnitude_min": 65535}, unit_case(OTHER_UNITS[-1])[0],
     (300, "R>300\n"), (65535, "M>65535\n")),
], ids=["nothing", *OTHER_UNITS, "typed", "rounded", "zeros", "blanks", "last-unit-typed"])
def test_radar_setting_keys(given, unit, speed_min, magnitude_min):
    """Each key sets its own command in the list's own place; a blank key is the unit's default. The entry holds what
    is in force: the unit's word, and the two numbers as sent (no trailing .0)."""
    radar, logged = radar_setup(radar_config(**given))
    assert radar["api_commands"] == settings_commands(unit[1], magnitude_min[1], speed_min[1])
    assert (radar["speed_unit"], radar["speed_min"], radar["magnitude_min"]) == (
        unit[0], speed_min[0], magnitude_min[0])
    assert logged == []


BAD_SETTINGS = [
    ("speed_unit", "kmh", UNIT_ERROR), ("speed_unit", "km-per-hr", UNIT_ERROR), ("speed_unit", "US", UNIT_ERROR),
    ("speed_unit", "MPH", UNIT_ERROR),
    ("speed_unit", " mph", UNIT_ERROR), ("speed_unit", 5, UNIT_ERROR), ("speed_unit", True, UNIT_ERROR),
    ("speed_unit", ["mph"], UNIT_ERROR), ("speed_unit", "constructor", UNIT_ERROR),
    ("speed_min", "5", SPEED_MIN_ERROR), ("speed_min", True, SPEED_MIN_ERROR), ("speed_min", -0.1, SPEED_MIN_ERROR),
    ("speed_min", 10000.06, SPEED_MIN_ERROR), ("speed_min", [5], SPEED_MIN_ERROR), ("speed_min", 1e300, SPEED_MIN_ERROR),
    ("magnitude_min", 20.5, MAGNITUDE_MIN_ERROR), ("magnitude_min", -1, MAGNITUDE_MIN_ERROR),
    ("magnitude_min", 65536, MAGNITUDE_MIN_ERROR), ("magnitude_min", "20", MAGNITUDE_MIN_ERROR),
    ("magnitude_min", True, MAGNITUDE_MIN_ERROR), ("magnitude_min", [20], MAGNITUDE_MIN_ERROR),
]


@needs_node
@pytest.mark.parametrize("key, bad, error", BAD_SETTINGS, ids=[f"{key}-{bad!r}" for key, bad, _ in BAD_SETTINGS])
def test_radar_setting_keys_that_do_not_read(key, bad, error):
    """A value that doesn't count is read as blank: the default's command, and one config error, given with msg, that
    names the key's path and holds no value."""
    radar, logged = radar_setup(radar_config(**{key: bad}))
    assert not (isinstance(bad, str) and bad in radar_settings.UNITS)  # a unit's own word would read
    (word, command), (speed_min, speed_min_command) = unit_case(DEFAULT)
    assert radar["api_commands"] == settings_commands(command, NO_BLANK_THRESHOLD[1], speed_min_command)
    assert (radar["speed_unit"], radar["speed_min"], radar["magnitude_min"]) == (
        word, speed_min, radar_settings.MAGNITUDE_MIN_DEFAULT)
    assert logged == [error]


@needs_node
def test_a_bad_unit_still_gives_the_other_keys_their_say():
    """A unit that isn't read is the default unit; a typed slowest speed stays."""
    radar, logged = radar_setup(radar_config(speed_unit="kmh", speed_min=9, magnitude_min=-1))
    assert radar["api_commands"] == settings_commands(unit_case(DEFAULT)[0][1], NO_BLANK_THRESHOLD[1], "R>9\n")
    assert logged == [UNIT_ERROR, MAGNITUDE_MIN_ERROR]


SPEED_MIN_VALUES = [MISSING, None, "", 0, 5, 7, 2.2, 2.24, 2.25, 0.04, 0.05, 0.049999, 9999.94, 9999.95, 10000, 10000.04,
                    10000.05, 10000.06, -0.04, -0.05, -0.06, 1e300, 224.0, 7.25, 1.005, "5", True, False, [5]]
MAGNITUDE_MIN_VALUES = [MISSING, None, "", 0, 20, 20.0, 20.5, 65535, 65535.0, 65535.5, 65536, -1, -0.0, 1e300, "20",
                        True, False, [20]]


@needs_node
def test_radar_setting_tables_match_the_control_apps():
    """The unit table, the defaults, and both limits are the control app's: every unit's command and default, and each
    value over the lists above, go through the node and through core/radar_settings, and give the same answers."""
    configs = [{"speed_unit": word} for word in radar_settings.UNITS]
    configs += [{"speed_min": value} for value in SPEED_MIN_VALUES]
    configs += [{"magnitude_min": value} for value in MAGNITUDE_MIN_VALUES]
    configs += [{"speed_unit": word, "speed_min": 1.25} for word in radar_settings.UNITS]
    defaults = named(json.loads(FLOWS.read_text()), "init config defaults")
    steps = [(defaults, {"payload": radar_config(**given)}) for given in configs]
    for given, step in zip(configs, run_functions(steps)["results"]):
        radar = step["result"]["payload"]["sensors"]["radars"][RADAR_NAME]
        read = {key: value for key, value in given.items() if value is not MISSING}
        word, speed_min, magnitude_min = radar_settings.expected(
            radar_settings.read_unit(read.get("speed_unit")), radar_settings.read_speed_min(read.get("speed_min")),
            radar_settings.read_magnitude_min(read.get("magnitude_min")))
        assert (radar["speed_unit"], radar["speed_min"], radar["magnitude_min"]) == (word, speed_min, magnitude_min), given
        commands = radar["api_commands"]
        assert commands[UNIT_AT] == radar_settings.UNITS[word].command, given
        assert commands[SPEED_MIN_AT] == f"R>{radar_settings.number_text(speed_min)}\n", given
        assert commands[MAGNITUDE_MIN_AT] == f"M>{radar_settings.number_text(magnitude_min)}\n", given
        # a blank or unread slowest speed is the unit's own default, which the table fixes
        if "speed_min" not in given or radar_settings.read_speed_min(read.get("speed_min")) is None:
            assert speed_min == radar_settings.UNITS[word].speed_min_default
    # one step past each limit is refused by both
    assert radar_settings.read_speed_min(radar_settings.SPEED_MIN_MAX + 0.1) is None
    assert radar_settings.read_magnitude_min(radar_settings.MAGNITUDE_MIN_MAX + 1) is None
    assert radar_settings.read_speed_min(radar_settings.SPEED_MIN_MAX) == radar_settings.SPEED_MIN_MAX
    assert radar_settings.read_magnitude_min(radar_settings.MAGNITUDE_MIN_MAX) == radar_settings.MAGNITUDE_MIN_MAX


@needs_node
def test_a_radar_that_is_off_is_settled_too():
    """A radar that is off has its three settings read and its list built as one that is on; an entry with nothing under
    it stays as it is."""
    word = OTHER_UNITS[0]
    config = radar_config(enabled=False, speed_unit=word, speed_min=10, magnitude_min=45)
    config["sensors"]["radars"]["TM_RADAR_SERIAL_PORT_01"] = None
    payload, logged = init_defaults(config)
    radars = payload["sensors"]["radars"]
    assert radars[RADAR_NAME]["api_commands"] == settings_commands(radar_settings.UNITS[word].command, "M>45\n", "R>10\n")
    assert (radars[RADAR_NAME]["speed_unit"], radars[RADAR_NAME]["speed_min"],
            radars[RADAR_NAME]["magnitude_min"]) == (word, 10, 45)
    assert radars["TM_RADAR_SERIAL_PORT_01"] is None
    assert logged == []


def test_the_setup_node_sends_the_commands_between_the_clock_and_power_on():
    """The radar's list goes after the clock and the time zone and before PA and A!, so the angles are the last
    settings it is sent."""
    func = named(json.loads(FLOWS.read_text()), "init: radar settings, ~4-sec each")["func"]
    order = ['"PI"', '"C=" + ', '"CZ" + ', "...radarConfig.api_commands", '"PA"', '"A!"']
    positions = [func.index(text) for text in order]
    assert positions == sorted(positions)
    assert all(func.count(text) == 1 for text in order)


def test_config_template_has_the_survey_keys():
    """A new device starts with no survey; the Location page sets survey_id later."""
    deployment = new_device_config()["deployment"]
    assert "survey_id" in deployment and deployment["survey_id"] is None


def test_the_config_template_has_no_precision():
    assert "database_precision" not in (FLOWS.parent.parent / "config" / "config.yml.j2").read_text()
    assert "database_precision" not in new_device_config()["deployment"]


def test_schema_version_is_recorded():
    """tm-control compares tmdb's user_version with the newest migration, and never opens the database itself."""
    flows = json.loads(FLOWS.read_text())
    by_id = {node["id"]: node for node in flows}
    [read] = [node for node in flows if node["type"] == "sqlite" and "PRAGMA user_version" in node.get("sql", "")]
    assert read["z"] == tab_id(flows, "init-config")
    assert (read["sqlquery"], read["mydb"]) == ("fixed", TMDB)
    [[record_id]] = read["wires"]
    assert "tm_status.schema_version" in by_id[record_id]["func"]


def test_each_config_load_resets_the_status_and_reads_the_schema_version():
    """The inject at start and the watch on config.yml start a load; its errors and the schema read follow it."""
    flows = json.loads(FLOWS.read_text())
    by_id = {node["id"]: node for node in flows}
    start = named(flows, "tm-internal: config load started")
    assert {node["id"] for node in flows if start["id"] in sum(node.get("wires", []), [])} == CONFIG_SOURCES
    for source in CONFIG_SOURCES:
        assert by_id[source]["wires"] == [[start["id"]]]
    [read] = [node for node in flows if node["type"] == "sqlite" and "PRAGMA user_version" in node.get("sql", "")]
    assert set(start["wires"][0]) == {CONFIG_FILE_IN, read["id"]}
    catch = named(flows, "catch: config.yml load errors")
    assert catch["type"] == "catch"
    assert set(catch["scope"]) == {CONFIG_FILE_IN, CONFIG_YAML, INIT_DEFAULTS}
    assert catch["wires"] == [[named(flows, "tm-internal: record config error")["id"]]]
    loaded = named(flows, "tm-internal: config loaded")
    pickers = [node_id for node_id in by_id[SET_CONFIG]["wires"][0] if by_id[node_id]["type"] == "link out"]
    assert by_id[SET_CONFIG]["wires"] == [["ac8b2de05ec27001", loaded["id"], *pickers]] and len(pickers) == 1
    # A load that set global.config clears the upload's results: they were about the last load's server and token
    assert 'global.set("tm_status.upload", { last_ok_at: null, last_failure_at: null, last_failure: null });' in (
        loaded["func"])


def test_radar_status_follows_the_four_serial_nodes():
    flows = json.loads(FLOWS.read_text())
    by_id = {node["id"]: node for node in flows}
    [status] = [node for node in flows if node["type"] == "status" and node["z"] == tab_id(flows, "capture-radar")]
    assert set(status["scope"]) == set(SERIAL_IN)
    [[port_status_id]] = status["wires"]
    for serial_id, name in SERIAL_IN.items():
        assert f'"{serial_id}": "{name}"' in by_id[port_status_id]["func"]
        first, reading = by_id[serial_id]["wires"][0]
        assert by_id[first]["type"] == "switch"  # the existing enabled? check, unchanged
        assert f'"tm_status.radars.{name}.last_reading_at"' in by_id[reading]["func"]


def status_step():
    """The status endpoint's builder as a step, with an empty request."""
    _, _, build, _, _ = endpoint_nodes()
    return (build, {"req": {"headers": {}}, "payload": {}})


@needs_node
def test_status_answers_before_the_first_config_load():
    [step] = run_functions([status_step()], env={"TM_VERSION": "9.9.9"})["results"]
    body = step["result"]["payload"]
    assert body["status"] == "ok"
    assert body["tm_version"] == "9.9.9"
    assert 0 <= body["uptime_seconds"] <= 5
    assert body["config"] == {"loaded_at": None, "errors": []}
    assert body["schema_version"] is None
    assert body["database_bytes"] is None
    assert body["deployment"] is None
    assert body["radars"] == {name: {"enabled": False, "port_open": False, "last_reading_at": None, "info": None}
                              for name in RADAR_NAMES}


@needs_node
def test_config_errors_are_kept_until_the_next_load():
    """Only an error's first line: a YAML error goes on to quote config.yml, which can hold the ThingsBoard token."""
    flows = json.loads(FLOWS.read_text())
    start = named(flows, "tm-internal: config load started")
    record = named(flows, "tm-internal: record config error")
    yaml_error = {"error": {"message": "bad indentation of a mapping entry (5:5)\n\n 4 |     access_token: tb-token-1\n"
                                       " 5 |   x\n---------^"}}
    out = run_functions([
        (start, {"payload": "/config/config.yml"}),
        (record, yaml_error),
        (record, yaml_error),  # the watch can fire twice for one save
        (record, {"error": {"message": "TypeError: Cannot read properties of undefined (reading 'enabled')"}}),
        status_step(),
        (start, {"payload": "/config/config.yml"}),
        status_step(),
    ])
    first, _, _, _, before, _, after = out["results"]
    assert first["result"] == {"payload": "/config/config.yml"}  # passed on to the file read
    config = before["result"]["payload"]["config"]
    assert config["errors"] == ["bad indentation of a mapping entry (5:5)",
                                "TypeError: Cannot read properties of undefined (reading 'enabled')"]
    assert config["loaded_at"].endswith("Z")
    assert "tb-token-1" not in json.dumps(out)
    assert after["result"]["payload"]["config"]["errors"] == []
    assert after["result"]["payload"]["config"]["loaded_at"] >= config["loaded_at"]


@needs_node
@pytest.mark.parametrize("payload, expected", [([{"user_version": 3}], 3), ([{"user_version": 0}], 0), ([], None),
                                               ([{"user_version": "3"}], None), (None, None)])
def test_schema_version_is_reported(payload, expected):
    flows = json.loads(FLOWS.read_text())
    [read] = [node for node in flows if node["type"] == "sqlite" and "PRAGMA user_version" in node.get("sql", "")]
    record = {node["id"]: node for node in flows}[read["wires"][0][0]]
    out = run_functions([(record, {"payload": payload}), status_step()])
    assert out["results"][1]["result"]["payload"]["schema_version"] == expected


@needs_node
def test_radars_report_config_port_and_last_reading():
    flows = json.loads(FLOWS.read_text())
    by_id = {node["id"]: node for node in flows}
    loaded = named(flows, "tm-internal: config loaded")
    [status] = [node for node in flows if node["type"] == "status" and node["z"] == tab_id(flows, "capture-radar")]
    port_status = by_id[status["wires"][0][0]]
    reading_00 = by_id[by_id["926ac6db07adc540"]["wires"][0][1]]

    def port(serial_id, text):
        return (port_status, {"status": {"text": text, "source": {"id": serial_id, "type": "serial in"}}})

    config = {"deployment": {"survey_id": None, "lat": 0.0, "lon": 0.0, "heading_deg": 0},
              "sensors": {"radars": {"TM_RADAR_SERIAL_PORT_00": {"enabled": True},
                                     "TM_RADAR_SERIAL_PORT_01": {"enabled": False}}}}
    out = run_functions([
        (loaded, {"payload": config}),
        port("926ac6db07adc540", "node-red:common.status.connected"),
        port("917b8f4b46895cee", "node-red:common.status.connected"),
        port("917b8f4b46895cee", "node-red:common.status.not-connected"),
        port("9353b933e36e8b9e", "serial.status.stopped"),
        (reading_00, {"payload": '{"speed":12.3}', "port": "/dev/ttyACM0"}),
        status_step(),
    ], context={"config": config})
    body = out["results"][-1]["result"]["payload"]
    assert body["deployment"] == {"survey_id": None}
    radars = body["radars"]
    assert sorted(radars) == RADAR_NAMES
    assert radars["TM_RADAR_SERIAL_PORT_00"]["enabled"] is True
    assert radars["TM_RADAR_SERIAL_PORT_00"]["port_open"] is True
    assert radars["TM_RADAR_SERIAL_PORT_00"]["last_reading_at"].endswith("Z")
    assert radars["TM_RADAR_SERIAL_PORT_01"] == {"enabled": False, "port_open": False, "last_reading_at": None,
                                                 "info": None}
    assert radars["TM_RADAR_SERIAL_PORT_02"]["port_open"] is False
    assert radars["TM_RADAR_SERIAL_PORT_03"] == {"enabled": False, "port_open": False, "last_reading_at": None,
                                                 "info": None}


RADAR_JUNCTION, RADAR_DIRECTOR = "05a58d9ee463c696", "e9bd400bfc06d988"  # where the hourly time sync goes
RADAR_REPLIES = "05e485cfcada03a3"  # where the radars' parsed lines pass


def test_a_reopened_radar_port_gets_the_time_through_the_radar_director():
    """A radar that lost power restarts its clock at zero, and its readings carry that clock's time. So when a port
    opens, the port-status node sends that radar the time, the way the hourly sync does, a few seconds later: while
    the port opens, Linux echoes the start of the radar's greeting back to it, and the radar drops a command that
    follows that echo within a moment (seen on a bench unit)."""
    flows = json.loads(FLOWS.read_text())
    by_id = {node["id"]: node for node in flows}
    port_status = named(flows, "tm-internal: radar port status")
    [[delay_id]] = port_status["wires"]
    delay = by_id[delay_id]
    assert (delay["type"], delay["pauseType"], delay["timeout"], delay["timeoutUnits"]) == (
        "delay", "delay", "5", "seconds")
    assert delay["z"] == port_status["z"] and delay["g"] == port_status["g"]
    assert delay_id in by_id[port_status["g"]]["nodes"]
    # The time is read after the delay, as the hourly sync reads it, so the radar isn't set 5 seconds behind.
    [[set_time_id]] = delay["wires"]
    set_time = by_id[set_time_id]
    hourly = named(flows, "init: sync radar time, every 60-min")
    assert set_time["type"] == "change" and set_time["g"] == port_status["g"]
    assert set_time["rules"] == [{"t": "set", "p": "payload", "pt": "msg", "to": hourly["payload"], "tot": "jsonata"}]
    assert set_time["wires"] == [[RADAR_JUNCTION]]
    assert by_id[RADAR_JUNCTION]["wires"] == [[RADAR_DIRECTOR]]
    assert hourly["wires"] == [[RADAR_JUNCTION]]


@needs_node
def test_a_reopened_radar_port_is_sent_the_time_only_when_enabled():
    """Only to an enabled radar: the radar director's "enabled?" switch sends anything for a disabled radar, or one
    whose config isn't loaded yet, on as PI (idle), which would idle a radar that's about to be set up."""
    flows = json.loads(FLOWS.read_text())
    port_status = named(flows, "tm-internal: radar port status")

    def port(serial_id, text):
        return (port_status, {"status": {"text": text, "source": {"id": serial_id, "type": "serial in"}}})

    config = {"sensors": {"radars": {"TM_RADAR_SERIAL_PORT_00": {"enabled": True},
                                     "TM_RADAR_SERIAL_PORT_01": {"enabled": False}}}}
    out = run_functions([
        port("926ac6db07adc540", "node-red:common.status.connected"),
        port("926ac6db07adc540", "node-red:common.status.not-connected"),
        port("917b8f4b46895cee", "node-red:common.status.connected"),
        port("9353b933e36e8b9e", "node-red:common.status.connected"),
    ], context={"config": config})
    opened, closed, disabled, unconfigured = (step["result"] for step in out["results"])
    assert opened == {"topic": "TM_RADAR_SERIAL_PORT_00"}  # the change node after the delay adds the time
    assert closed is None and disabled is None and unconfigured is None
    assert out["global"]["tm_status"]["radars"]["TM_RADAR_SERIAL_PORT_00"]["port_open"] is False
    # Before config.yml's first load, nothing is sent; startup's own time sync follows 30 seconds after the start.
    [early] = run_functions([port("926ac6db07adc540", "node-red:common.status.connected")])["results"]
    assert early["result"] is None


@needs_node
def test_a_radar_removed_from_the_config_is_no_longer_enabled():
    flows = json.loads(FLOWS.read_text())
    loaded = named(flows, "tm-internal: config loaded")
    before = {"sensors": {"radars": {"TM_RADAR_SERIAL_PORT_00": {"enabled": True}}}}
    after = {"deployment": {"survey_id": None, "lat": None, "lon": None,
                            "heading_deg": None},
             "sensors": {"radars": {}}}
    out = run_functions([(loaded, {}), status_step()], context={"config": before})
    assert out["results"][1]["result"]["payload"]["radars"]["TM_RADAR_SERIAL_PORT_00"]["enabled"] is True
    out = run_functions([(loaded, {}), status_step()], context={**out["global"], "config": after})
    body = out["results"][1]["result"]["payload"]
    assert body["radars"]["TM_RADAR_SERIAL_PORT_00"]["enabled"] is False
    assert body["deployment"] == {"survey_id": None}


@needs_node
def test_status_names_the_survey_and_no_precision():
    """tm-control's status page shows which survey the device records, never the exact location, and no precision,
    also when config.yml still has the key."""
    flows = json.loads(FLOWS.read_text())
    loaded = named(flows, "tm-internal: config loaded")
    config = {"deployment": {"survey_id": "3f9a1c2e-si", "database_precision": "1", "lat": 45.52252,
                             "lon": -122.69120, "heading_deg": 0},
              "sensors": {"radars": {}}}
    out = run_functions([(loaded, {}), status_step()], context={"config": config})
    assert out["global"]["tm_status"]["deployment"] == {"survey_id": "3f9a1c2e-si"}
    assert out["results"][1]["result"]["payload"]["deployment"] == {"survey_id": "3f9a1c2e-si"}


def test_no_init_config_node_puts_coordinates_in_tm_status():
    """tm_status.deployment holds the survey only. The engine's tm_status.deployments (the rounded tmdb rows) may
    hold coordinates."""
    flows = json.loads(FLOWS.read_text())
    tab = tab_id(flows, "init-config")
    offenders = [node["name"] for node in flows if node["type"] == "function" and node["z"] == tab
                 and re.search(r"tm_status\.deployment\b", node["func"]) and "lat" in node["func"]]
    assert offenders == []


def test_deployment_attribute_has_no_top_level_coordinates():
    """The deployments client attribute names the survey at the top level; only the per-sensor rows, which tmdb
    stores rounded, carry coordinates."""
    template = {node["id"]: node for node in json.loads(FLOWS.read_text())}["9b0f7197fe82bbfa"]["template"]
    for key in ("lat", "lon", "heading_deg"):
        assert f"global.config.deployment.{key}" not in template
    top = template[template.index('"deploymentTopLevel"'):]
    assert '"survey_id": "{{global.config.deployment.survey_id}}"' in top


def test_the_deployments_attribute_has_no_precision():
    """deploymentTopLevel holds survey_id alone: the database stores one precision, so there is nothing to name."""
    template = {node["id"]: node for node in json.loads(FLOWS.read_text())}["9b0f7197fe82bbfa"]["template"]
    top = template[template.index('"deploymentTopLevel"'):]
    assert re.findall(r'"(\w+)":', top) == ["deploymentTopLevel", "survey_id"]
    assert "precision" not in top


def render_deployments_template(rows, survey_id="s"):
    """What the template renders for these rows: Mustache's two forms the template uses, a section over a list and
    a variable (a missing or null value is empty text, a number its digits). `survey_id` is the file's, None for
    none."""
    template = {node["id"]: node for node in json.loads(FLOWS.read_text())}["9b0f7197fe82bbfa"]["template"]
    template = template.replace("{{global.config.deployment.survey_id}}", survey_id or "")

    def section(match):
        return "".join(variables(match.group(1), row) for row in rows)

    def variables(text, row):
        return re.sub(r"\{\{(\w+)\}\}", lambda m: "" if row.get(m.group(1)) is None else str(row[m.group(1)]), text)

    rendered = re.sub(r"\{\{#payload\.currentDeployment\}\}(.*?)\{\{/payload\.currentDeployment\}\}", section,
                      template, flags=re.S)
    return json.loads(rendered)["deployments"]


def test_the_deployments_attribute_carries_the_heading():
    rows = [{"sensorName": "picam_h265", "sensorType": "cameras", "lat": 45.52, "lon": -122.69, "heading_deg": 45,
             "id": "a-d"},
            {"sensorName": "TM_RADAR_SERIAL_PORT_00", "sensorType": "radars", "lat": 45.52, "lon": -122.69,
             "heading_deg": None, "id": "b-d"},
            {"sensorName": "aq", "sensorType": "airquality_monitors", "lat": 45.52, "lon": -122.69, "id": "c-d"},
            {"sensorName": "TM_RADAR_SERIAL_PORT_01", "sensorType": "radars", "lat": 45.52, "lon": -122.69,
             "heading_deg": 0, "id": "d-d"}]
    sent = render_deployments_template(rows)
    assert sent["picam_h265"]["heading_deg"] == "45"
    assert sent["TM_RADAR_SERIAL_PORT_01"]["heading_deg"] == "0"  # north, the value a falsy check would lose
    assert sent["TM_RADAR_SERIAL_PORT_00"]["heading_deg"] == ""
    assert sent["aq"]["heading_deg"] == ""
    assert all("bearing" not in value for value in sent.values())


def test_the_deployments_attribute_has_no_time_zone():
    """The place's time zone rides in the engine's rows and tmdb, never in the client attribute (plan Decision 12)."""
    template = named(json.loads(FLOWS.read_text()), "set deployment client side attribute payload")["template"]
    assert "timezone" not in template


def test_only_the_config_reader_still_says_bearing():
    """After PR 1 nothing writes a bearing: of every node (its name and info included), only the node that reads an
    old config.yml's key still holds the word."""
    flows = json.loads(FLOWS.read_text())
    holders = {node["id"] for node in flows if "bearing" in json.dumps(node).lower()}
    assert holders == {"94136e5a6f092bb6"}


# The deployment engine on init-config: after each config load it compares every enabled sensor's open deployment
# row with config.yml's survey id and that sensor's heading, and writes the rows that start, end, or change.

ENGINE_SURVEY = "3f9a1c2e-si"
ENGINE_PLACE = {"survey_id": ENGINE_SURVEY, "lat": 45.52252, "lon": -122.69120}
ENGINE_SQL = {
    "close deployment": "UPDATE deployment SET entryEndDateTime = $ended WHERE id = $id",
    "insert deployment": "INSERT INTO deployment (id, entryStartDateTime, lat, lon, heading_deg, sensorType, "
                         "sensorName, deviceName, survey_id, location_precision, pitch_deg, height_m, view_distance_m, "
                         "mount, timezone, road_angle_deg, lane_distance_m, lane_width_m, lanes_inbound, "
                         "lanes_outbound, turn_lane, inbound_side, intersection) VALUES ($id, $started, $lat, $lon, "
                         "$heading_deg, $sensorType, $sensorName, $deviceName, $survey_id, $location_precision, "
                         "$pitch_deg, $height_m, $view_distance_m, $mount, $timezone, $road_angle_deg, "
                         "$lane_distance_m, $lane_width_m, $lanes_inbound, $lanes_outbound, $turn_lane, $inbound_side, "
                         "$intersection)",
    "rewrite deployment": "UPDATE deployment SET survey_id = $survey_id, lat = $lat, lon = $lon, "
                          "location_precision = $location_precision, heading_deg = $heading_deg, "
                          "timezone = $timezone, lane_distance_m = $lane_distance_m, lane_width_m = $lane_width_m, "
                          "lanes_inbound = $lanes_inbound, lanes_outbound = $lanes_outbound, turn_lane = $turn_lane, "
                          "inbound_side = $inbound_side, intersection = $intersection WHERE id = $id",
}
OPEN_ROWS_SQL = ("SELECT id, entryStartDateTime, lat, lon, heading_deg, sensorType, sensorName, deviceName, "
                 "survey_id, location_precision, pitch_deg, height_m, view_distance_m, mount, timezone, "
                 "road_angle_deg, lane_distance_m, lane_width_m, lanes_inbound, lanes_outbound, turn_lane, "
                 "inbound_side, intersection FROM deployment WHERE entryEndDateTime IS NULL ORDER BY sensorType, sensorName, entryStartDateTime DESC;")
ROW_KEYS = {"id", "entryStartDateTime", "entryEndDateTime", "lat", "lon", "heading_deg", "sensorType", "sensorName",
            "deviceName", "survey_id", "location_precision", "pitch_deg", "height_m", "view_distance_m", "mount",
            "timezone", *AIM_KEYS}
# A rewrite that writes none of the street's facts
NO_STREET_PARAMS = {f"${key}": None for key in STREET_KEYS}


def engine_sensors(camera_deployment=None, radar_deployment=None):
    camera_deployment = {"heading_deg": 0} if camera_deployment is None else camera_deployment
    radar_deployment = {"heading_deg": 180} if radar_deployment is None else radar_deployment
    return {"cameras": {"picam_h265": {"enabled": True, "deployment": camera_deployment}},
            "radars": {"TM_RADAR_SERIAL_PORT_00": {"enabled": True, "deployment": radar_deployment},
                       "TM_RADAR_SERIAL_PORT_01": {"enabled": False}}}


def open_row(sensor_type, sensor_name, heading, survey_id=ENGINE_SURVEY, lat=45.5, lon=-122.7, precision=1,
             started=10, row_id=None, pitch_deg=None, height_m=None, view_distance_m=None, mount=None,
             timezone=None, road_angle_deg=None, lane_distance_m=None, lane_width_m=None, lanes_inbound=None,
             lanes_outbound=None, turn_lane=None, inbound_side=None, intersection=None):
    """An open deployment row as the open-rows SELECT returns it."""
    return {"id": row_id or f"{started}-{sensor_name}-d",
            "entryStartDateTime": started, "lat": lat, "lon": lon, "heading_deg": heading, "sensorType": sensor_type,
            "sensorName": sensor_name, "deviceName": "tm-1abebab24d3db63d", "survey_id": survey_id,
            "location_precision": precision, "pitch_deg": pitch_deg, "height_m": height_m,
            "view_distance_m": view_distance_m, "mount": mount, "timezone": timezone,
            "road_angle_deg": road_angle_deg, "lane_distance_m": lane_distance_m, "lane_width_m": lane_width_m,
            "lanes_inbound": lanes_inbound, "lanes_outbound": lanes_outbound, "turn_lane": turn_lane,
            "inbound_side": inbound_side, "intersection": intersection}


def camera_row(**kwargs):
    return open_row("cameras", "picam_h265", kwargs.pop("heading", 0), **kwargs)


def radar_row(**kwargs):
    return open_row("radars", "TM_RADAR_SERIAL_PORT_00", kwargs.pop("heading", 180), **kwargs)


class EngineRun:
    """One run of the engine: its four outputs as lists of messages, and the global context and log after it."""

    def __init__(self, out):
        [step] = out["results"]
        self.close, self.insert, self.rewrite, self.result = (
            [] if output is None else output if isinstance(output, list) else [output] for output in step["result"])
        self.global_context = out["global"]
        self.logged = step["logged"]

    @property
    def payload(self):
        [message] = self.result
        return message["payload"]

    def written(self):
        return self.close + self.insert + self.rewrite


def engine(sensors, open_rows, deployment, env=None):
    flows = json.loads(FLOWS.read_text())
    out = run_functions([(named(flows, "deployment engine"), {"sensors": sensors, "sqlActiveDeployments": open_rows})],
                        env={"TM_DEVICE_ID": "tm-1abebab24d3db63d", **(env or {})},
                        context={"config": {"deployment": deployment, "sensors": sensors}})
    return EngineRun(out)


def deployment_ids(run):
    sensors = run.global_context["config"]["sensors"]
    return {name: sensor.get("deployment", {}).get("id") for kind in sensors.values() for name, sensor in kind.items()}


@needs_node
def test_engine_inserts_a_row_per_enabled_sensor_on_a_fresh_database():
    run = engine(engine_sensors(), [], ENGINE_PLACE)
    assert run.close == [] and run.rewrite == []
    params = {message["params"]["$sensorName"]: message["params"] for message in run.insert}
    assert set(params) == {"picam_h265", "TM_RADAR_SERIAL_PORT_00"}
    for name, heading, sensor_type in [("picam_h265", 0, "cameras"), ("TM_RADAR_SERIAL_PORT_00", 180, "radars")]:
        row = params[name]
        assert {key: row[key] for key in ("$survey_id", "$lat", "$lon", "$location_precision", "$deviceName",
                                          "$heading_deg", "$sensorType")} == {
            "$survey_id": ENGINE_SURVEY, "$lat": 45.52, "$lon": -122.69, "$location_precision": 2,
            "$deviceName": "tm-1abebab24d3db63d", "$heading_deg": heading, "$sensorType": sensor_type}
        assert re.fullmatch(r"\d{13}-[0-9a-f]{8}-d", row["$id"])
        assert isinstance(row["$started"], int)
    current = run.payload["currentDeployment"]
    assert len(current) == 2 and all(set(row) == ROW_KEYS for row in current)
    assert run.payload["updatedDeployment"] == []
    assert deployment_ids(run) == {"picam_h265": params["picam_h265"]["$id"],
                                   "TM_RADAR_SERIAL_PORT_00": params["TM_RADAR_SERIAL_PORT_00"]["$id"],
                                   "TM_RADAR_SERIAL_PORT_01": None}
    assert run.global_context["tm_status"]["deployments"] == current


@needs_node
def test_the_engine_writes_the_device_id_and_never_the_serial():
    run = engine(engine_sensors(), [], ENGINE_PLACE,
                 env={"TM_DEVICE_ID": "tm-1abebab24d3db63d", "TM_RPI_SN": "1000000089abcdef"})
    assert len(run.insert) == 2
    assert {message["params"]["$deviceName"] for message in run.insert} == {"tm-1abebab24d3db63d"}


@needs_node
@pytest.mark.parametrize("device_id", ["", None], ids=["empty", "none"])
def test_the_engine_writes_no_device_name_without_the_id(device_id):
    """An env file without the id (an installer run that stopped between its steps) gives new rows no device name,
    never the serial."""
    run = engine(engine_sensors(), [], ENGINE_PLACE,
                 env={"TM_DEVICE_ID": device_id, "TM_RPI_SN": "1000000089abcdef"})
    assert len(run.insert) == 2
    assert [message["params"]["$deviceName"] for message in run.insert] == [None, None]


def test_no_node_reads_the_serial():
    assert "TM_RPI_SN" not in FLOWS.read_text()


def test_the_old_dashboards_device_line_shows_the_id():
    flows = json.loads(FLOWS.read_text())
    [node] = [node for node in flows if node["id"] == "0dccfc4a6467f7f4"]
    assert node["rules"][0] == {"t": "set", "p": "deviceAttributes.deviceName", "pt": "global",
                                "to": "TM_DEVICE_ID", "tot": "env"}


def test_the_flows_hold_no_sample_serial():
    """A sample row in a node's code shows a made-up device id as its deviceName, never a serial number."""
    samples = set(re.findall(r'\\"deviceName\\": \\"([^"\\]*)\\"', FLOWS.read_text()))
    assert samples == {"tm-1abebab24d3db63d"}


@needs_node
@pytest.mark.parametrize("precision", [MISSING, "none", "1", "2"], ids=["missing", "none", "one", "two"])
def test_engine_stores_two_decimals_whatever_the_file_says(precision):
    """The database stores two decimal places, about 1 km: a database_precision key that reaches the engine (the
    flows ignore it) changes nothing."""
    place = dict(ENGINE_PLACE)
    if precision is not MISSING:
        place["database_precision"] = precision
    run = engine(engine_sensors(), [], place)
    assert {(m["params"]["$lat"], m["params"]["$lon"], m["params"]["$location_precision"]) for m in run.insert} == {
        (45.52, -122.69, 2)}


@needs_node
@pytest.mark.parametrize("zone", [None, "America/New_York"], ids=["no-zone", "zone"])
def test_engine_leaves_matching_open_rows_alone(zone):
    rows = [camera_row(timezone=zone), radar_row(timezone=zone)]
    run = engine(engine_sensors(), rows, {**ENGINE_PLACE, "timezone": zone})
    assert run.written() == []
    assert run.payload["currentDeployment"] == [{**row, "entryEndDateTime": None} for row in rows]
    assert deployment_ids(run) == {"picam_h265": rows[0]["id"], "TM_RADAR_SERIAL_PORT_00": rows[1]["id"],
                                   "TM_RADAR_SERIAL_PORT_01": None}


@needs_node
def test_engine_adopts_an_open_row_without_a_survey():
    camera = camera_row(survey_id=None, lat=None, lon=None, precision=None)
    run = engine(engine_sensors(), [camera, radar_row()], ENGINE_PLACE)
    assert run.close == [] and run.insert == []
    assert [message["params"] for message in run.rewrite] == [
        {"$id": camera["id"], "$survey_id": ENGINE_SURVEY, "$lat": 45.52, "$lon": -122.69, "$location_precision": 2,
         "$heading_deg": 0, "$timezone": None, **NO_STREET_PARAMS}]
    [current] = [row for row in run.payload["currentDeployment"] if row["id"] == camera["id"]]
    assert (current["survey_id"], current["lat"], current["lon"], current["location_precision"]) == (
        ENGINE_SURVEY, 45.52, -122.69, 2)


@needs_node
def test_engine_starts_a_deployment_on_a_new_survey_or_heading():
    rows = [camera_row(survey_id="aaaaaaaa-si"), radar_row(heading=90)]
    run = engine(engine_sensors(), rows, ENGINE_PLACE)
    assert {message["params"]["$id"] for message in run.close} == {row["id"] for row in rows}
    assert all(isinstance(message["params"]["$ended"], int) for message in run.close)
    assert {(m["params"]["$sensorName"], m["params"]["$survey_id"], m["params"]["$heading_deg"])
            for m in run.insert} == {("picam_h265", ENGINE_SURVEY, 0), ("TM_RADAR_SERIAL_PORT_00", ENGINE_SURVEY, 180)}
    assert run.rewrite == []
    updated = run.payload["updatedDeployment"]
    assert {row["id"] for row in updated} == {row["id"] for row in rows}
    ended = {message["params"]["$id"]: message["params"]["$ended"] for message in run.close}
    assert all(row["entryEndDateTime"] == ended[row["id"]] for row in updated)
    assert {row["id"] for row in run.payload["currentDeployment"]} == {m["params"]["$id"] for m in run.insert}
    # from no heading to one, and back
    for row_heading, sensor_heading in ((None, 0), (0, None)):
        camera = camera_row(heading=row_heading)
        run = engine(engine_sensors({"heading_deg": sensor_heading}), [camera, radar_row()], ENGINE_PLACE)
        assert [message["params"]["$id"] for message in run.close] == [camera["id"]]
        assert [(m["params"]["$sensorName"], m["params"]["$heading_deg"]) for m in run.insert] == [
            ("picam_h265", sensor_heading)]
        assert run.rewrite == []


@needs_node
@pytest.mark.parametrize("row_heading, sensor_heading", [(0, 1), (359, 0), (45, 315)],
                         ids=["one-degree", "across-north", "across-the-dial"])
def test_engine_starts_a_deployment_on_any_change_of_heading(row_heading, sensor_heading):
    camera = camera_row(heading=row_heading)
    run = engine(engine_sensors({"heading_deg": sensor_heading}), [camera, radar_row()], ENGINE_PLACE)
    assert [message["params"]["$id"] for message in run.close] == [camera["id"]]
    assert [m["params"]["$heading_deg"] for m in run.insert] == [sensor_heading]


@needs_node
@pytest.mark.parametrize("given", ["45", 45.5, 360, -1, True, "ne"])
def test_engine_reads_only_a_whole_heading_from_0_to_359(given):
    """The engine checks a heading itself, as init config defaults does: anything else is none."""
    run = engine(engine_sensors({"heading_deg": given}), [camera_row(heading=None), radar_row()], ENGINE_PLACE)
    assert run.written() == []
    run = engine(engine_sensors({"heading_deg": given}), [], ENGINE_PLACE)
    assert [m["params"]["$heading_deg"] for m in run.insert if m["params"]["$sensorName"] == "picam_h265"] == [None]


@needs_node
@pytest.mark.parametrize("row_heading", [270, 1, None])
def test_engine_adopts_only_when_the_heading_matches(row_heading):
    camera = camera_row(survey_id=None, heading=row_heading)
    run = engine(engine_sensors(), [camera, radar_row()], ENGINE_PLACE)
    assert [message["params"]["$id"] for message in run.close] == [camera["id"]]
    assert [message["params"]["$sensorName"] for message in run.insert] == ["picam_h265"]
    assert run.rewrite == []


# How the camera is mounted, as a row stores it and as config.yml says it (the file's tilt as 15.0)
MOUNTED = {"heading_deg": 40, "pitch_deg": 15, "height_m": 2.13, "view_distance_m": 7.95, "mount": "tripod"}
MOUNTED_PARAMS = ("$heading_deg", "$pitch_deg", "$height_m", "$view_distance_m", "$mount")


def mounted_row(**values):
    """An open camera row mounted as MOUNTED, but for values."""
    mounted = {**MOUNTED, **values}
    return camera_row(heading=mounted.pop("heading_deg"), **mounted)


@needs_node
def test_engine_keeps_rows_from_before_the_columns():
    """An open row read before the columns existed has none of their keys; a sensor with none set, in a file with no
    zone, matches it."""
    rows = [{key: value for key, value in row.items() if key not in (*MOUNTING_KEYS, "timezone")}
            for row in (camera_row(), radar_row())]
    run = engine(engine_sensors(), rows, ENGINE_PLACE)
    assert run.written() == []


@needs_node
def test_engine_keeps_a_row_whose_mounting_matches():
    camera = mounted_row()
    run = engine(engine_sensors({**MOUNTED, "pitch_deg": 15.0}), [camera, radar_row()], ENGINE_PLACE)
    assert run.written() == []


MOUNTING_CHANGES = [
    ("heading_deg", 40, 41), ("heading_deg", 40, None), ("heading_deg", None, 40),
    ("pitch_deg", 15, 14.9), ("pitch_deg", 15, None), ("pitch_deg", None, 15),
    ("height_m", 2.13, 2.14), ("height_m", 2.13, None), ("height_m", None, 2.13),
    ("view_distance_m", 7.95, 0), ("view_distance_m", 7.95, None), ("view_distance_m", None, 7.95),
    ("mount", "tripod", "pole"), ("mount", "tripod", None), ("mount", None, "tripod"),
]


@needs_node
@pytest.mark.parametrize("key, row_value, file_value", MOUNTING_CHANGES)
def test_engine_starts_a_deployment_when_a_mounting_value_changes(key, row_value, file_value):
    camera = mounted_row(**{key: row_value})
    sensor = {**MOUNTED, key: file_value}
    run = engine(engine_sensors(sensor), [camera, radar_row()], ENGINE_PLACE)
    assert [message["params"]["$id"] for message in run.close] == [camera["id"]]
    [inserted] = run.insert
    assert tuple(inserted["params"][param] for param in MOUNTED_PARAMS) == tuple(sensor.values())
    assert run.rewrite == []


@needs_node
def test_engine_adopts_only_when_the_mounting_matches_too():
    """A row from before any survey is adopted only when it is mounted as the file says; else it ends."""
    camera = mounted_row(survey_id=None)
    run = engine(engine_sensors(MOUNTED), [camera, radar_row()], ENGINE_PLACE)
    assert run.close == [] and run.insert == [] and [m["params"]["$id"] for m in run.rewrite] == [camera["id"]]
    camera = mounted_row(survey_id=None, height_m=3.66)
    run = engine(engine_sensors(MOUNTED), [camera, radar_row()], ENGINE_PLACE)
    assert [message["params"]["$id"] for message in run.close] == [camera["id"]]
    assert [message["params"]["$height_m"] for message in run.insert] == [2.13]
    assert run.rewrite == []


@needs_node
def test_engine_without_a_survey_id_holds_a_mounting_change():
    camera = mounted_row(height_m=3.66)
    run = engine(engine_sensors(MOUNTED), [camera, radar_row()], {**ENGINE_PLACE, "survey_id": None})
    assert run.written() == []


@needs_node
def test_engine_rows_for_thingsboard_carry_the_mounting():
    run = engine(engine_sensors(MOUNTED), [mounted_row(height_m=3.66), radar_row()], ENGINE_PLACE)
    rows = run.payload["updatedDeployment"] + run.payload["currentDeployment"]
    assert len(rows) == 3 and all(set(row) == ROW_KEYS for row in rows)
    [ended] = run.payload["updatedDeployment"]
    assert ended["height_m"] == 3.66
    [started] = [row for row in run.payload["currentDeployment"] if row["sensorName"] == "picam_h265"]
    assert {key: started[key] for key in MOUNTED} == MOUNTED


# Where the radar points and the street it faces, as config.yml says them (after init config defaults) and as a row
# stores them (a tick as 1). The angle into the road starts a deployment as the mounting does; the other seven are
# written into the open row in place.
AIMED = {"road_angle_deg": 20.0, "lane_distance_m": 2.7, "lane_width_m": 3.4, "lanes_inbound": 1, "lanes_outbound": 2,
         "turn_lane": True, "inbound_side": "near", "intersection": True}
AIMED_ROW = {**AIMED, "turn_lane": 1, "intersection": 1}
AIM_PARAMS = tuple(f"${key}" for key in AIM_KEYS)


def aimed_radar_row(**values):
    """An open radar row aimed as AIMED, but for values (as a row stores them)."""
    return radar_row(**{**AIMED_ROW, **values})


def aimed_sensors(**values):
    """The sensors with the radar aimed as AIMED, but for values (as config.yml says them)."""
    return engine_sensors(radar_deployment={"heading_deg": 180, **AIMED, **values})


def as_row(key, value):
    """A file's value as a row stores it: a tick is 1."""
    return 1 if key in ("turn_lane", "intersection") and value is True else value


@needs_node
def test_engine_keeps_rows_from_before_the_aim_columns():
    """An open row read before the eight columns existed has none of their keys; a sensor with none set matches it,
    and the row passed on carries the eight, each None."""
    rows = [{key: value for key, value in row.items() if key not in AIM_KEYS} for row in (camera_row(), radar_row())]
    run = engine(engine_sensors(), rows, ENGINE_PLACE)
    assert run.written() == []
    current = run.payload["currentDeployment"]
    assert len(current) == 2 and all(set(row) == ROW_KEYS for row in current)
    assert all(row[key] is None for row in current for key in AIM_KEYS)


@needs_node
def test_engine_keeps_an_aimed_row_that_matches():
    run = engine(aimed_sensors(), [camera_row(), aimed_radar_row()], ENGINE_PLACE)
    assert run.written() == []


@needs_node
@pytest.mark.parametrize("row_value, file_value", [(20, 30), (20, None), (None, 20)],
                         ids=["changed", "cleared", "set"])
def test_engine_starts_a_deployment_when_the_road_angle_changes(row_value, file_value):
    radar = aimed_radar_row(road_angle_deg=row_value)
    sensors = aimed_sensors(road_angle_deg=file_value)
    run = engine(sensors, [camera_row(), radar], ENGINE_PLACE)
    assert [message["params"]["$id"] for message in run.close] == [radar["id"]]
    [inserted] = run.insert
    assert inserted["params"]["$sensorName"] == "TM_RADAR_SERIAL_PORT_00"
    assert tuple(inserted["params"][param] for param in AIM_PARAMS) == tuple(
        as_row(key, value) for key, value in {**AIMED, "road_angle_deg": file_value}.items())
    assert run.rewrite == []


STREET_CHANGES = [
    ("lane_distance_m", None, 2.7), ("lane_distance_m", 2.7, 3.0), ("lane_distance_m", 2.7, None),
    ("lane_width_m", None, 3.4), ("lane_width_m", 3.4, 3.0), ("lane_width_m", 3.4, None),
    ("lanes_inbound", None, 1), ("lanes_inbound", 1, 0), ("lanes_inbound", 1, None),
    ("lanes_outbound", None, 2), ("lanes_outbound", 2, 3), ("lanes_outbound", 2, None),
    ("turn_lane", None, True), ("turn_lane", 1, None),
    ("inbound_side", None, "near"), ("inbound_side", "near", "far"), ("inbound_side", "near", None),
    ("intersection", None, True), ("intersection", 1, None),
]


@needs_node
@pytest.mark.parametrize("key, row_value, file_value", STREET_CHANGES)
def test_engine_heals_the_streets_facts_in_place(key, row_value, file_value):
    radar = aimed_radar_row(**{key: row_value})
    run = engine(aimed_sensors(**{key: file_value}), [camera_row(), radar], ENGINE_PLACE)
    assert run.close == [] and run.insert == []
    [rewritten] = run.rewrite
    assert rewritten["params"] == rewritten_params(radar, **{key: as_row(key, file_value)})
    assert rewritten["params"]["$id"] == radar["id"]
    assert deployment_ids(run)["TM_RADAR_SERIAL_PORT_00"] == radar["id"]
    [current] = [row for row in run.payload["currentDeployment"] if row["id"] == radar["id"]]
    assert current[key] == as_row(key, file_value)
    assert run.payload["updatedDeployment"] == []


@needs_node
@pytest.mark.parametrize("row_value, file_value", [(None, True), (1, None)], ids=["set", "cleared"])
def test_engine_heals_a_cameras_intersection_in_place(row_value, file_value):
    camera = camera_row(intersection=row_value)
    run = engine(engine_sensors({"heading_deg": 0, "intersection": file_value}), [camera, radar_row()],
                 ENGINE_PLACE)
    assert run.close == [] and run.insert == []
    assert [m["params"] for m in run.rewrite] == [rewritten_params(camera, intersection=as_row("intersection",
                                                                                                 file_value))]


@needs_node
def test_a_rewrite_leaves_the_rows_road_angle():
    """A rewrite never writes the angle into the road: a street's fact healed, or the place's zone, leaves the row's
    own angle."""
    radar = aimed_radar_row(lane_width_m=3.0)
    run = engine(aimed_sensors(), [camera_row(), radar], ENGINE_PLACE)
    [rewritten] = run.rewrite
    assert "$road_angle_deg" not in rewritten["params"]
    radar = aimed_radar_row()
    run = engine(aimed_sensors(), [camera_row(), radar], {**ENGINE_PLACE, "timezone": "Europe/Berlin"})
    assert run.close == [] and run.insert == []
    [rewritten] = [m for m in run.rewrite if m["params"]["$id"] == radar["id"]]
    assert "$road_angle_deg" not in rewritten["params"]
    [current] = [row for row in run.payload["currentDeployment"] if row["id"] == radar["id"]]
    assert current["road_angle_deg"] == 20.0


@needs_node
def test_engine_heals_nothing_without_a_survey_id():
    """While the file names no survey a row is left as it is: no fact is healed, and nothing is rewritten."""
    radar = aimed_radar_row(lanes_inbound=3, inbound_side="far", turn_lane=None)
    place = {**ENGINE_PLACE, "survey_id": None}
    assert engine(aimed_sensors(), [camera_row(), radar], place).written() == []
    radar = aimed_radar_row(lanes_inbound=3, lat=45.52, lon=-122.69, precision=2)
    assert engine(aimed_sensors(), [camera_row(), radar], place).written() == []


@needs_node
def test_engine_adopts_an_aimed_row_and_takes_the_files_street():
    """A row from before any survey is adopted only at the file's angle into the road, and takes the file's seven."""
    radar = aimed_radar_row(survey_id=None, lanes_outbound=0)
    run = engine(aimed_sensors(), [camera_row(), radar], ENGINE_PLACE)
    assert run.close == [] and run.insert == []
    assert [m["params"] for m in run.rewrite] == [rewritten_params(
        radar, survey_id=ENGINE_SURVEY, lanes_outbound=2, lat=45.52, lon=-122.69, location_precision=2)]
    radar = aimed_radar_row(survey_id=None, road_angle_deg=25.0)
    run = engine(aimed_sensors(), [camera_row(), radar], ENGINE_PLACE)
    assert [m["params"]["$id"] for m in run.close] == [radar["id"]]
    assert [m["params"]["$road_angle_deg"] for m in run.insert] == [20.0]


@needs_node
def test_engine_rows_for_thingsboard_carry_the_eight():
    radar = aimed_radar_row(road_angle_deg=30.0)
    run = engine(aimed_sensors(), [camera_row(), radar], ENGINE_PLACE)
    rows = run.payload["updatedDeployment"] + run.payload["currentDeployment"]
    assert len(rows) == 3 and all(set(row) == ROW_KEYS for row in rows)
    [ended] = run.payload["updatedDeployment"]
    assert {key: ended[key] for key in AIM_KEYS} == {**AIMED_ROW, "road_angle_deg": 30.0}
    [started] = [row for row in run.payload["currentDeployment"] if row["sensorName"] == "TM_RADAR_SERIAL_PORT_00"]
    assert {key: started[key] for key in AIM_KEYS} == AIMED_ROW


@needs_node
def test_a_ticked_row_stores_one_and_an_unticked_one_nothing():
    run = engine(aimed_sensors(), [], ENGINE_PLACE)
    [radar] = [m["params"] for m in run.insert if m["params"]["$sensorName"] == "TM_RADAR_SERIAL_PORT_00"]
    assert (radar["$turn_lane"], radar["$intersection"]) == (1, 1)
    for unticked in (None, False):
        run = engine(aimed_sensors(turn_lane=unticked, intersection=unticked), [], ENGINE_PLACE)
        [radar] = [m["params"] for m in run.insert if m["params"]["$sensorName"] == "TM_RADAR_SERIAL_PORT_00"]
        assert (radar["$turn_lane"], radar["$intersection"]) == (None, None)


# The place's time zone: each row that starts takes config.yml's, and an open row of the same place whose zone differs
# is rewritten with it. The zone never starts or ends a deployment.

def rewritten_params(row, **values):
    """The parameters of the rewrite of this open row that changes only values (as $-less keys)."""
    params = {"$id": row["id"], "$survey_id": row["survey_id"], "$lat": row["lat"], "$lon": row["lon"],
              "$location_precision": row["location_precision"], "$heading_deg": row["heading_deg"],
              "$timezone": row["timezone"], **{f"${key}": row[key] for key in STREET_KEYS}}
    return {**params, **{f"${key}": value for key, value in values.items()}}


def in_id_order(params):
    return sorted(params, key=lambda each: each["$id"])


@needs_node
def test_engine_inserts_rows_with_the_places_zone():
    run = engine(engine_sensors(), [], {**ENGINE_PLACE, "timezone": "America/New_York"})
    assert len(run.insert) == 2
    assert all(message["params"]["$timezone"] == "America/New_York" for message in run.insert)
    current = run.payload["currentDeployment"]
    assert len(current) == 2 and all(row["timezone"] == "America/New_York" for row in current)
    assert all(set(row) == ROW_KEYS for row in current)


@needs_node
@pytest.mark.parametrize("row_zone, file_zone", [
    (None, "America/New_York"), ("America/New_York", None), ("America/New_York", "Asia/Tokyo"),
], ids=["set", "cleared", "changed"])
def test_engine_never_starts_a_deployment_for_a_zone(row_zone, file_zone):
    rows = [camera_row(timezone=row_zone), radar_row(timezone=row_zone)]
    run = engine(engine_sensors(), rows, {**ENGINE_PLACE, "timezone": file_zone})
    assert run.close == [] and run.insert == []
    assert in_id_order(m["params"] for m in run.rewrite) == in_id_order(
        rewritten_params(row, timezone=file_zone) for row in rows)
    assert deployment_ids(run) == {"picam_h265": rows[0]["id"], "TM_RADAR_SERIAL_PORT_00": rows[1]["id"],
                                   "TM_RADAR_SERIAL_PORT_01": None}
    assert all(row["timezone"] == file_zone for row in run.payload["currentDeployment"])
    assert run.payload["updatedDeployment"] == []


@needs_node
def test_engine_without_a_survey_id_leaves_the_zone():
    """With no survey in the file a row's zone stays as it is, whatever zone the file names."""
    rows = [camera_row(timezone="America/New_York"), radar_row(timezone="America/New_York")]
    place = {**ENGINE_PLACE, "survey_id": None}
    assert engine(engine_sensors(), rows, place).written() == []
    assert engine(engine_sensors(), rows, {**place, "timezone": "Asia/Tokyo"}).written() == []


@needs_node
def test_engine_adopts_a_row_with_the_zone():
    camera = camera_row(survey_id=None, lat=None, lon=None, precision=None)
    run = engine(engine_sensors(), [camera, radar_row(timezone="Asia/Tokyo")],
                 {**ENGINE_PLACE, "timezone": "Asia/Tokyo"})
    assert run.close == [] and run.insert == []
    assert [message["params"] for message in run.rewrite] == [
        {"$id": camera["id"], "$survey_id": ENGINE_SURVEY, "$lat": 45.52, "$lon": -122.69, "$location_precision": 2,
         "$heading_deg": 0, "$timezone": "Asia/Tokyo", **NO_STREET_PARAMS}]


@needs_node
def test_engine_sets_the_zone_and_sends_the_rows_own_location():
    """A zone change rewrites the zone alone: the rewrite carries the row's own lat, lon, and location_precision,
    also when the file's place is somewhere else."""
    rows = [camera_row(lat=45.52, lon=-122.69, precision=2), radar_row(lat=45.5, lon=-122.7, precision=1)]
    run = engine(engine_sensors(), rows, {**ENGINE_PLACE, "lat": 47.0, "lon": -120.0, "timezone": "Europe/Berlin"})
    assert run.close == [] and run.insert == []
    assert in_id_order(m["params"] for m in run.rewrite) == in_id_order(
        rewritten_params(row, timezone="Europe/Berlin") for row in rows)


@needs_node
def test_engine_records_the_zone_with_no_location():
    """Review Focus 5: "No location stored" still records the place's zone."""
    run = engine(engine_sensors(), [], {**ENGINE_PLACE, "lat": None, "lon": None, "timezone": "America/New_York"})
    assert len(run.insert) == 2
    assert all((m["params"]["$lat"], m["params"]["$lon"], m["params"]["$location_precision"],
                m["params"]["$timezone"]) == (None, None, None, "America/New_York") for m in run.insert)


@needs_node
def test_engine_never_compares_coordinates():
    run = engine(engine_sensors(), [camera_row(), radar_row()], {**ENGINE_PLACE, "lat": 45.6})
    assert run.written() == []


@needs_node
def test_engine_ignores_coordinates_under_a_sensor():
    sensors = engine_sensors({"heading_deg": 0, "lat": 40.0, "lon": -100.0})
    run = engine(sensors, [], ENGINE_PLACE)
    [camera] = [m["params"] for m in run.insert if m["params"]["$sensorName"] == "picam_h265"]
    assert (camera["$lat"], camera["$lon"]) == (45.52, -122.69)


@needs_node
@pytest.mark.parametrize("row_values", [
    {"lat": 45.5, "lon": -122.7, "precision": 1},
    {"lat": 45.52, "lon": -122.69, "precision": 2},
    {"lat": None, "lon": None, "precision": None},
], ids=["one-place", "two-places", "no-location"])
def test_engine_leaves_an_open_rows_location_as_stored(row_values):
    """An open row keeps the location it was stored with: one at 1 place, and one with no location while the file
    has one, are not rewritten, and a zone change rewrites the zone alone with the row's own lat, lon, and
    location_precision."""
    rows = [camera_row(**row_values), radar_row(**row_values)]
    assert engine(engine_sensors(), rows, ENGINE_PLACE).written() == []
    run = engine(engine_sensors(), rows, {**ENGINE_PLACE, "timezone": "Europe/Berlin"})
    assert run.close == [] and run.insert == []
    assert in_id_order(m["params"] for m in run.rewrite) == in_id_order(
        rewritten_params(row, timezone="Europe/Berlin") for row in rows)
    assert {(row["lat"], row["lon"], row["location_precision"]) for row in run.payload["currentDeployment"]} == {
        (row_values["lat"], row_values["lon"], row_values["precision"])}


@needs_node
@pytest.mark.parametrize("place", [
    {**ENGINE_PLACE, "lat": ""},
    {**ENGINE_PLACE, "lon": ""},
    {**ENGINE_PLACE, "lat": None, "lon": None},
], ids=["lat-blank", "lon-blank", "both-null"])
def test_engine_stores_null_for_none_or_missing_coordinates(place):
    """Review Focus 4: a half-blank location stores no coordinates at all, and no precision."""
    run = engine(engine_sensors(), [], place)
    assert len(run.insert) == 2
    assert all((m["params"]["$lat"], m["params"]["$lon"], m["params"]["$location_precision"]) == (None, None, None)
               for m in run.insert)
    assert [text for level, text, _ in run.logged if level == "error"] == []


@needs_node
def test_engine_without_a_survey_id_creates_missing_rows_and_closes_nothing():
    camera = camera_row(survey_id="aaaaaaaa-si", heading=270)
    run = engine(engine_sensors(), [camera], {**ENGINE_PLACE, "survey_id": None})
    assert run.close == [] and run.rewrite == []
    assert [(m["params"]["$sensorName"], m["params"]["$survey_id"]) for m in run.insert] == [
        ("TM_RADAR_SERIAL_PORT_00", None)]
    assert camera["id"] in {row["id"] for row in run.payload["currentDeployment"]}


@needs_node
def test_engine_without_a_survey_id_holds_a_heading_change():
    """With no survey_id in the file a turned sensor keeps its open row, heading and all, until a place is chosen."""
    rows = [camera_row(heading=90), radar_row(heading=None)]
    run = engine(engine_sensors(), rows, {**ENGINE_PLACE, "survey_id": None})
    assert run.written() == []
    assert {row["id"]: row["heading_deg"] for row in run.payload["currentDeployment"]} == {
        rows[0]["id"]: 90, rows[1]["id"]: None}


@needs_node
def test_engine_keeps_a_converted_row_with_an_unconverted_file():
    """The upgrade converts each row's bearing to its centre, and config.yml may still say bearing when Node-RED
    reads it: init config defaults reads the same heading from it, so no deployment starts."""
    config = new_device_config()
    config["deployment"] = {key: value for key, value in config["deployment"].items() if key != "heading_deg"}
    config["deployment"].update({**ENGINE_PLACE, "bearing": "ne"})
    config["sensors"]["radars"]["TM_RADAR_SERIAL_PORT_00"]["deployment"] = {"bearing": "SW"}
    payload, logged = init_defaults(config)
    assert logged == []
    rows = [camera_row(heading=45), radar_row(heading=225)]
    run = engine(payload["sensors"], rows, payload["deployment"])
    assert run.written() == []
    assert [text for level, text, _ in run.logged if level == "error"] == []
    turned = engine(payload["sensors"], [camera_row(heading=90), radar_row(heading=225)], payload["deployment"])
    assert [(m["params"]["$sensorName"], m["params"]["$heading_deg"]) for m in turned.insert] == [("picam_h265", 45)]


@needs_node
def test_engine_rounds_string_coordinates():
    """Review Focus 1: a coordinate quoted in YAML arrives as a string and is stored as the rounded number."""
    run = engine(engine_sensors(), [], {**ENGINE_PLACE, "lat": "45.52252", "lon": "-122.69120"})
    assert {(m["params"]["$lat"], m["params"]["$lon"], m["params"]["$location_precision"]) for m in run.insert} == {
        (45.52, -122.69, 2)}
    run = engine(engine_sensors(), [], {**ENGINE_PLACE, "lat": "north"})
    assert {(m["params"]["$lat"], m["params"]["$lon"], m["params"]["$location_precision"]) for m in run.insert} == {
        (None, None, None)}
    errors = [text for level, text, _ in run.logged if level == "error"]
    assert len(errors) == 1 and "deployment.lat" in errors[0]


@needs_node
def test_engine_rounds_halves_away_from_zero():
    """As SQLite's ROUND does in the migration; JavaScript's Math.round would give -0.12 (the values are exact in
    binary, so the tie is real)."""
    run = engine(engine_sensors(), [], {**ENGINE_PLACE, "lat": 0.125, "lon": -0.125})
    assert {(m["params"]["$lat"], m["params"]["$lon"]) for m in run.insert} == {(0.13, -0.13)}


@needs_node
@pytest.mark.parametrize("survey_id", [ENGINE_SURVEY, None], ids=["survey", "no-survey"])
def test_engine_closes_duplicate_open_rows(survey_id):
    """Review Focus 2: two open rows for one sensor (left by the old engine) leave one, the newest, open."""
    older, newer = camera_row(started=10, row_id="10-00000001-d"), camera_row(started=20, row_id="20-00000002-d")
    run = engine(engine_sensors(), [older, newer, radar_row()], {**ENGINE_PLACE, "survey_id": survey_id})
    assert [message["params"]["$id"] for message in run.close] == [older["id"]]
    assert run.insert == [] and run.rewrite == []
    assert newer["id"] in {row["id"] for row in run.payload["currentDeployment"]}
    assert older["id"] not in {row["id"] for row in run.payload["currentDeployment"]}
    assert [row["id"] for row in run.payload["updatedDeployment"]] == [older["id"]]


@needs_node
def test_engine_skips_disabled_sensors():
    disabled = open_row("radars", "TM_RADAR_SERIAL_PORT_01", 90, survey_id="aaaaaaaa-si")
    run = engine(engine_sensors(), [camera_row(), radar_row(), disabled], ENGINE_PLACE)
    assert run.written() == []
    assert disabled["id"] not in {row["id"] for row in run.payload["currentDeployment"]}


@needs_node
def test_engine_closes_the_row_of_a_sensor_that_left_the_file():
    gone = open_row("cameras", "main_st", 0)
    run = engine(engine_sensors(), [camera_row(), radar_row(), gone], ENGINE_PLACE)
    assert [c["params"]["$id"] for c in run.close] == [gone["id"]] and run.insert == []
    assert gone["id"] in {row["id"] for row in run.payload["updatedDeployment"]}
    assert gone["id"] not in {row["id"] for row in run.payload["currentDeployment"]}


@needs_node
@pytest.mark.parametrize("sensors", [None, "broken"])
def test_engine_closes_nothing_without_a_sensors_object(sensors):
    assert engine(sensors, [camera_row()], ENGINE_PLACE).written() == []


@needs_node
def test_engine_closes_an_empty_blocks_rows_and_keeps_an_empty_entrys_row():
    """`cameras:` with nothing under it lists no camera; `main_st:` with nothing under it is a camera that is off."""
    radars = engine_sensors()["radars"]
    run = engine({"cameras": None, "radars": radars}, [camera_row(), radar_row()], ENGINE_PLACE)
    assert [c["params"]["$id"] for c in run.close] == [camera_row()["id"]] and run.insert == []
    off = open_row("cameras", "main_st", 0)
    run = engine({"cameras": {"picam_h265": {"enabled": True, "deployment": {"heading_deg": 0}}, "main_st": None},
                  "radars": radars}, [camera_row(), radar_row(), off], ENGINE_PLACE)
    assert run.written() == []
    assert [text for level, text, _ in run.logged if level == "error"] == []


def test_engine_wiring():
    flows = json.loads(FLOWS.read_text())
    by_id = {node["id"]: node for node in flows}
    engine_node = named(flows, "deployment engine")
    assert engine_node["z"] == tab_id(flows, "init-config")
    assert engine_node["outputs"] == 4
    assert "node.send" not in engine_node["func"] and "node.done" not in engine_node["func"]
    for output, name in zip(engine_node["wires"][:3], ENGINE_SQL):
        [target] = [by_id[node_id] for node_id in output]
        assert (target["type"], target["name"], target["sqlquery"], target["mydb"]) == ("sqlite", name, "prepared",
                                                                                         TMDB)
        assert target["z"] == engine_node["z"]
        assert " ".join(target["sql"].split()).rstrip(";") == ENGINE_SQL[name]
    assert engine_node["wires"][3] == ["05c37560dd57ea90"]
    assert "24efdc7f1231f7f0" not in by_id and "bc398ad5de3bd112" not in by_id
    assert " ".join(by_id["696c3a7b0b83f7b5"]["template"].split()) == OPEN_ROWS_SQL
    assert by_id["6d2f607b324415b4"]["wires"] == [[engine_node["id"]]]
    group = by_id[engine_node["g"]]
    assert set(group["nodes"]) >= {target_id for output in engine_node["wires"] for target_id in output}
    assert not {"24efdc7f1231f7f0", "bc398ad5de3bd112"} & set(group["nodes"])


# The camera pickers on the two dashboards: each tab's change node sets the options and the selection, and its
# dropdown shows them. A start-up inject fills them once, and each config load fills them again.

PICKERS = {  # tab: (start-up inject, change node, dropdown, the options property)
    "ui-monitoring": ("e3b795e05d7650b2", "f50a7968e032532a", "bb08a223f0aaef0f", "options"),
    "Dashboard 2 - Monitoring": ("22bc03eebc06aa57", "2e49ae46131b1b63", "3132d36d148e80d2", "ui_update.options"),
}


def test_the_pickers_refill_on_every_config_load():
    flows = json.loads(FLOWS.read_text())
    by_id = {node["id"]: node for node in flows}
    [link_out] = [by_id[node_id] for node_id in by_id[SET_CONFIG]["wires"][0] if by_id[node_id]["type"] == "link out"]
    assert link_out["z"] == tab_id(flows, "init-config") and link_out["mode"] == "link"
    assert link_out["id"] in by_id[link_out["g"]]["nodes"]
    links_in = [by_id[node_id] for node_id in link_out["links"]]
    assert sorted(link_in["z"] for link_in in links_in) == sorted(tab_id(flows, tab) for tab in PICKERS)
    for tab, (inject, change, dropdown, _) in PICKERS.items():
        [link_in] = [node for node in links_in if node["z"] == tab_id(flows, tab)]
        assert link_in["type"] == "link in" and link_in["links"] == [link_out["id"]]
        assert link_in["wires"] == [[change]]
        assert link_in["id"] in by_id[by_id[change]["g"]]["nodes"]
        assert change in by_id[inject]["wires"][0]  # the start-up fill stays
        assert dropdown in by_id[change]["wires"][0]
    for node_id in [link_out["id"], *link_out["links"]]:
        assert re.fullmatch(r"[0-9a-f]{16}", node_id)


def test_the_pickers_keep_a_selection_that_is_still_there_and_label_from_camera_labels():
    flows = json.loads(FLOWS.read_text())
    by_id = {node["id"]: node for node in flows}
    for tab, (_, change, _, options_property) in PICKERS.items():
        rules = {rule["p"]: rule for rule in by_id[change]["rules"]}
        assert set(rules) == {"payload", options_property}
        assert all(rule["t"] == "set" and rule["pt"] == "msg" and rule["tot"] == "jsonata" for rule in rules.values())
        # the selection: the tab's own, while camera_labels still lists it; else the file's first camera
        payload = rules["payload"]["to"]
        assert '$flowContext("camera_selection")' in payload and '$keys($globalContext("camera_labels"))' in payload
        assert '$keys($globalContext("config.sensors.cameras"))[0]' in payload
        # the options: one per camera_labels entry, labelled from it, valued with the key, and always a list
        options = " ".join(rules[options_property]["to"].split())
        assert options.startswith("[") and options.endswith("]")
        assert '$each($globalContext("camera_labels"), function($label, $key)' in options
        assert "config.sensors.cameras" not in options

    def options_of(tab):
        _, change, _, options_property = PICKERS[tab]
        [rule] = [rule for rule in by_id[change]["rules"] if rule["p"] == options_property]
        return " ".join(rule["to"].split())

    assert "{ $label: $key }" in options_of("ui-monitoring")  # ui_dropdown: {<label>: <value>}
    assert '{ "label": $label, "value": $key }' in options_of("Dashboard 2 - Monitoring")  # ui-dropdown


RADAR_PICKERS = {  # tab: (radar change node, radar dropdown)
    "ui-monitoring": ("59d0c8b142295eee", "62c9240d45e9c8d6"),
    "Dashboard 2 - Monitoring": ("f3ebd7067c32beb0", "95215b45c821d24a"),
}


def test_the_radar_pickers_keep_a_selection_that_is_still_there():
    """Only the camera change node feeds a tab's radar change node (at start-up and on each config load; a viewer's
    camera choice doesn't), so a radar the file still lists stays selected, else the camera's camera_radar."""
    flows = json.loads(FLOWS.read_text())
    by_id = {node["id"]: node for node in flows}
    for tab, (radar_change, radar_dropdown) in RADAR_PICKERS.items():
        camera_change = PICKERS[tab][1]
        feeds = {node["id"] for node in flows if any(radar_change in output for output in node.get("wires", []))}
        assert feeds == {camera_change}
        assert sorted(by_id[camera_change]["wires"][0]) == sorted([PICKERS[tab][2], radar_change])
        assert radar_dropdown in by_id[radar_change]["wires"][0]
        [payload] = [rule for rule in by_id[radar_change]["rules"] if rule["p"] == "payload"]
        assert (payload["t"], payload["pt"], payload["tot"]) == ("set", "msg", "jsonata")
        assert '$flowContext("radar_selection")' in payload["to"]
        assert '$keys($globalContext("config.sensors.radars"))' in payload["to"]
        assert '$globalContext("config.sensors.cameras." & payload & ".camera_radar")' in payload["to"]


# The per-survey endpoints tm-control calls on loopback, each behind its own copy of the status endpoint's token check.

STATUS_TOKEN_CHECK = "cbc268130cc14c58"
TM_INTERNAL_PATHS = {"/tm-internal/status", "/tm-internal/deployments", "/tm-internal/surveys/usage",
                     "/tm-internal/surveys/:id/events",
                     "/tm-internal/surveys/:id/location", "/tm-internal/deployments/:id/heading",
                     "/tm-internal/deployments/:id/mounting", "/tm-internal/surveys/:id/recorded",
                     "/tm-internal/surveys/:id/timezone", "/tm-internal/database/copy",
                     "/tm-internal/setup", "/tm-internal/cameras/:key/objects", "/tm-internal/surveys/:id/counted",
                     "/tm-internal/events/span"}
TM_INTERNAL_METHODS = {"/tm-internal/status": "get", "/tm-internal/deployments": "get",
                       "/tm-internal/surveys/usage": "get", "/tm-internal/surveys/:id/events": "get",
                       "/tm-internal/surveys/:id/location": "post", "/tm-internal/deployments/:id/heading": "post",
                       "/tm-internal/deployments/:id/mounting": "post", "/tm-internal/surveys/:id/recorded": "get",
                       "/tm-internal/surveys/:id/timezone": "post", "/tm-internal/database/copy": "post",
                       "/tm-internal/setup": "post", "/tm-internal/cameras/:key/objects": "get",
                       "/tm-internal/surveys/:id/counted": "get", "/tm-internal/events/span": "get"}
RECORDED_SQL = (
    "SELECT d.id AS id, CASE d.sensorType WHEN 'cameras' THEN EXISTS (SELECT 1 FROM events WHERE deployment_id = d.id) "
    "WHEN 'radars' THEN EXISTS (SELECT 1 FROM radar_dov WHERE time >= d.entryStartDateTime / 1000.0 - 86400 "
    "AND deployment_id = d.id) END AS recorded FROM deployment d "
    "WHERE d.survey_id = $survey_id AND d.entryEndDateTime IS NULL")
COUNTED_SQL = (
    "SELECT d.sensorName AS camera, MAX(EXISTS (SELECT 1 FROM events e WHERE e.deployment_id = d.id "
    "AND e.entered_zones LIKE '%zone_capture%')) AS counted FROM deployment d "
    "WHERE d.survey_id = $survey_id AND d.sensorType = 'cameras' AND d.entryEndDateTime IS NULL "
    "GROUP BY d.sensorName")
SURVEY_SQL = {
    "/tm-internal/deployments": ("read survey deployments",
                                 "SELECT id, entryStartDateTime, entryEndDateTime, lat, lon, heading_deg, "
                                 "sensorType, sensorName, survey_id, location_precision, pitch_deg, height_m, "
                                 "view_distance_m, mount, road_angle_deg, lane_distance_m, lane_width_m, "
                                 "lanes_inbound, lanes_outbound, turn_lane, inbound_side, intersection FROM deployment "
                                 "WHERE survey_id = $survey_id "
                                 "ORDER BY entryStartDateTime"),
    "/tm-internal/surveys/usage": ("read survey usage",
                                   "SELECT survey_id, MIN(entryStartDateTime) AS first_start, MAX(entryEndDateTime) "
                                   "AS last_end, SUM(entryEndDateTime IS NULL) AS open_count, COUNT(*) AS "
                                   "deployment_count FROM deployment GROUP BY survey_id"),
    "/tm-internal/surveys/:id/events": ("read survey events",
                                        "SELECT COUNT(*) AS event_count, MIN(start_time) AS first_event, "
                                        "MAX(start_time) AS last_event FROM events WHERE deployment_id IN (SELECT id "
                                        "FROM deployment WHERE survey_id = $survey_id)"),
    "/tm-internal/surveys/:id/recorded": ("read survey recorded", RECORDED_SQL),
    "/tm-internal/surveys/:id/counted": ("read survey counted", COUNTED_SQL),
    "/tm-internal/events/span": ("read event span",
                                 "SELECT COUNT(*) AS event_count, MIN(start_time) AS first_event, "
                                 "MAX(start_time) AS last_event FROM events"),
}
VALIDATORS = {"/tm-internal/deployments": "tm-internal: validate survey query",
              "/tm-internal/surveys/:id/location": "tm-internal: validate location correction",
              "/tm-internal/deployments/:id/heading": "tm-internal: validate heading correction",
              "/tm-internal/deployments/:id/mounting": "tm-internal: validate mounting correction",
              "/tm-internal/surveys/:id/recorded": "tm-internal: validate recorded path",
              "/tm-internal/surveys/:id/counted": "tm-internal: validate counted path",
              "/tm-internal/surveys/:id/timezone": "tm-internal: validate timezone correction",
              "/tm-internal/surveys/:id/events": "tm-internal: validate survey path",
              "/tm-internal/database/copy": "tm-internal: validate database copy",
              "/tm-internal/setup": "tm-internal: validate setup",
              "/tm-internal/cameras/:key/objects": "tm-internal: validate objects path"}
# A refusal's status: the response node's own, or "" where the validator sets msg.statusCode (setup answers 400 or 503)
REFUSAL_STATUS = {"/tm-internal/setup": "", "/tm-internal/cameras/:key/objects": "404"}


def tm_internal_endpoints():
    flows = json.loads(FLOWS.read_text())
    endpoints = {node["url"]: node for node in flows
                 if node["type"] == "http in" and node.get("url", "").startswith("/tm-internal/")}
    return flows, {node["id"]: node for node in flows}, endpoints


def reachable(by_id, start_ids):
    """Every node a message can reach from start_ids, following wires."""
    seen, todo = set(), list(start_ids)
    while todo:
        node_id = todo.pop()
        if node_id not in seen:
            seen.add(node_id)
            todo.extend(target for output in by_id[node_id].get("wires", []) for target in output)
    return [by_id[node_id] for node_id in seen]


def sql_text(node):
    return " ".join(node["sql"].split()).rstrip(";")


def test_every_tm_internal_endpoint_checks_the_token_first():
    flows, by_id, endpoints = tm_internal_endpoints()
    assert set(endpoints) == TM_INTERNAL_PATHS
    for url, endpoint in endpoints.items():
        assert endpoint["method"] == TM_INTERNAL_METHODS[url], url
        assert endpoint["z"] == tab_id(flows, "init-config"), url
        [[check_id]] = endpoint["wires"]
        check = by_id[check_id]
        assert check["type"] == "function" and check["outputs"] == 2, url
        assert check["name"] == "tm-internal: check token", url
        assert check["func"] == by_id[STATUS_TOKEN_CHECK]["func"], url
        refused = reachable(by_id, check["wires"][1])
        assert [(node["type"], str(node["statusCode"])) for node in refused] == [("http response", "401")], url


def test_refused_requests_reach_no_sql():
    """Review Focus 5: a request without the token, or with a malformed value, answers before any sqlite node."""
    _, by_id, endpoints = tm_internal_endpoints()
    for url in TM_INTERNAL_PATHS - {"/tm-internal/status"}:
        [[check_id]] = endpoints[url]["wires"]
        refusals = list(by_id[check_id]["wires"][1])
        if url in VALIDATORS:
            [validate_id] = by_id[check_id]["wires"][0]
            validator = by_id[validate_id]
            assert (validator["type"], validator["name"], validator["outputs"]) == ("function", VALIDATORS[url], 2)
            refusals += validator["wires"][1]
            bad = reachable(by_id, validator["wires"][1])
            expected = REFUSAL_STATUS.get(url, "400")
            assert [(node["type"], str(node["statusCode"])) for node in bad] == [("http response", expected)], url
        assert [node["type"] for node in reachable(by_id, refusals) if node["type"] != "http response"] == [], url


@pytest.mark.parametrize("url", sorted(SURVEY_SQL))
def test_survey_reads_run_one_prepared_statement(url):
    _, by_id, endpoints = tm_internal_endpoints()
    [[check_id]] = endpoints[url]["wires"]
    [[before_id], _] = by_id[check_id]["wires"]
    [[query_id]] = by_id[before_id]["wires"][:1]
    query = by_id[query_id]
    name, sql = SURVEY_SQL[url]
    assert (query["type"], query["name"], query["sqlquery"], query["mydb"]) == ("sqlite", name, "prepared", TMDB)
    assert sql_text(query) == sql
    [[shape_id]] = query["wires"]
    [[answer_id]] = by_id[shape_id]["wires"]
    assert by_id[shape_id]["type"] == "function"
    assert (by_id[answer_id]["type"], by_id[answer_id]["statusCode"]) == ("http response", "")


def test_the_precision_route_is_gone():
    """The control app no longer sets a precision: the route, its validator, its two statements, and its answers are
    out of the flows, and no wire, link, group, or catch scope still names a removed node."""
    flows = json.loads(FLOWS.read_text())
    ids = {node["id"] for node in flows}
    assert not [node for node in flows if node["type"] == "http in" and "precision" in node.get("url", "")]
    names = {node.get("name", "") for node in flows}
    assert not {name for name in names if "precision" in name and name != "location_precision"}
    assert not [node["id"] for node in flows if "precision" in node.get("sql", "")
                and "location_precision" not in node["sql"]]
    for node in flows:
        wired = {target for output in node.get("wires", []) for target in output}
        assert wired <= ids, (node["id"], wired - ids)
        for key in ("links", "nodes", "scope"):
            if isinstance(node.get(key), list):
                assert set(node[key]) <= ids, (node["id"], key, set(node[key]) - ids)


def test_survey_endpoints_sit_with_the_status_endpoint():
    flows, by_id, endpoints = tm_internal_endpoints()
    status_group = by_id[endpoints["/tm-internal/status"]["g"]]
    own_groups = {"/tm-internal/setup", OBJECTS_URL}
    for urls in (TM_INTERNAL_PATHS - {"/tm-internal/status"} - own_groups, *({url} for url in sorted(own_groups))):
        new = reachable(by_id, [endpoints[url]["id"] for url in urls])
        groups = {node["g"] for node in new}
        assert len(groups) == 1
        [group_id] = groups
        assert by_id[group_id]["g"] == status_group["id"] and group_id in status_group["nodes"]
        assert set(by_id[group_id]["nodes"]) >= {node["id"] for node in new}
    assert by_id[endpoints["/tm-internal/setup"]["g"]]["name"] == "tm-control setup history: POST /tm-internal/setup"
    assert by_id[endpoints[OBJECTS_URL]["g"]]["name"] == OBJECTS_GROUP


SURVEY_ID = "3f9a1c2e-si"


def bad_request(detail):
    return {"error": "bad_request", "detail": detail}


@needs_node
@pytest.mark.parametrize("name, msg, ok", [
    ("tm-internal: validate survey query", {"req": {"query": {"survey_id": "3f9a1c2e-si"}}}, True),
    ("tm-internal: validate survey query", {"req": {"query": {"survey_id": "x' OR 1=1"}}}, False),
    ("tm-internal: validate survey query", {"req": {"query": {"survey_id": "3F9A1C2E-si"}}}, False),
    ("tm-internal: validate survey query", {"req": {"query": {"survey_id": ["3f9a1c2e-si", "3f9a1c2e-si"]}}}, False),
    ("tm-internal: validate survey query", {"req": {"query": {}}}, False),
    ("tm-internal: validate survey path", {"req": {"params": {"id": "3f9a1c2e-si"}}}, True),
    ("tm-internal: validate survey path", {"req": {"params": {"id": "3f9a1c2e"}}}, False),
    ("tm-internal: validate survey path", {"req": {"params": {"id": "3f9a1c2e-si "}}}, False),
    ("tm-internal: validate recorded path", {"req": {"params": {"id": "3f9a1c2e-si"}}}, True),
    ("tm-internal: validate recorded path", {"req": {"params": {"id": "3f9a1c2e"}}}, False),
    ("tm-internal: validate recorded path", {"req": {"params": {"id": "3f9a1c2e-si "}}}, False),
    ("tm-internal: validate counted path", {"req": {"params": {"id": "3f9a1c2e-si"}}}, True),
    ("tm-internal: validate counted path", {"req": {"params": {"id": "3f9a1c2e"}}}, False),
    ("tm-internal: validate counted path", {"req": {"params": {"id": "3f9a1c2e-si "}}}, False),
])
def test_tm_internal_validators(name, msg, ok):
    validator = named(json.loads(FLOWS.read_text()), name)
    [step] = run_functions([(validator, msg)])["results"]
    passed, refused = step["result"]
    if not ok:
        assert passed is None
        assert refused["statusCode"] == 400 and refused["payload"] == bad_request("survey_id")
        return
    assert refused is None
    assert passed["params"] == {"$survey_id": SURVEY_ID}


@needs_node
def test_survey_usage_binds_no_parameters():
    """A prepared sqlite node refuses a message without msg.params, and the usage request has nothing to bind."""
    _, by_id, endpoints = tm_internal_endpoints()
    [[check_id]] = endpoints["/tm-internal/surveys/usage"]["wires"]
    [[params_id], _] = by_id[check_id]["wires"]
    [step] = run_functions([(by_id[params_id], {"req": {}, "payload": {}})])["results"]
    assert step["result"]["params"] == {}


@needs_node
def test_event_span_binds_no_parameters():
    """The seal asks how long the whole unit has recorded: nothing to bind, and a prepared node needs msg.params."""
    _, by_id, endpoints = tm_internal_endpoints()
    [[check_id]] = endpoints["/tm-internal/events/span"]["wires"]
    [[params_id], _] = by_id[check_id]["wires"]
    [step] = run_functions([(by_id[params_id], {"req": {}, "payload": {}})])["results"]
    assert step["result"]["params"] == {}


def test_event_span_statement_is_in_the_database_error_catch():
    flows = json.loads(FLOWS.read_text())
    query = named(flows, "read event span")
    catch = named(flows, "catch: tm-internal query errors")
    assert query["id"] in catch["scope"] and query["g"] == catch["g"]


def shape(url):
    _, by_id, endpoints = tm_internal_endpoints()
    [[check_id]] = endpoints[url]["wires"]
    for node in reachable(by_id, [check_id]):
        if node["type"] == "function" and any(by_id[t]["type"] == "http response" and by_id[t]["statusCode"] == ""
                                              for output in node["wires"] for t in output):
            return node
    raise AssertionError(url)


@needs_node
@pytest.mark.parametrize("row, expected", [
    ({"event_count": 12, "first_event": 1761800000.5, "last_event": 1762500000.25},
     {"event_count": 12, "first_event": 1761800000.5, "last_event": 1762500000.25}),
    ({"event_count": 0, "first_event": None, "last_event": None},
     {"event_count": 0, "first_event": None, "last_event": None}),
], ids=["events", "no-events"])
def test_event_span_answer(row, expected):
    [step] = run_functions([(shape("/tm-internal/events/span"), {"req": {}, "params": {}, "payload": [row]})])["results"]
    assert step["result"]["payload"] == expected


DEPLOYMENT_ROW = {"id": "1761800000000-0a1b2c3d-d", "entryStartDateTime": "2026-10-30T12:00:00.000Z",
                  "entryEndDateTime": None, "lat": 45.5, "lon": -122.7, "heading_deg": 0, "sensorType": "camera",
                  "sensorName": "picam_h265", "survey_id": SURVEY_ID, "location_precision": 1}


@needs_node
@pytest.mark.parametrize("rows", [[DEPLOYMENT_ROW], []], ids=["rows", "none"])
def test_deployments_answer(rows):
    msg = {"params": {"$survey_id": SURVEY_ID}, "payload": rows}
    [step] = run_functions([(shape("/tm-internal/deployments"), msg)])["results"]
    assert step["result"]["payload"] == {"deployments": rows}
    assert step["result"].get("statusCode") in (None, 200)


@needs_node
@pytest.mark.parametrize("rows", [
    [{"survey_id": SURVEY_ID, "first_start": "2026-10-30T12:00:00.000Z", "last_end": None, "open_count": 2,
      "deployment_count": 3}],
    [],
], ids=["rows", "none"])
def test_survey_usage_answer(rows):
    msg = {"params": {}, "payload": rows}
    [step] = run_functions([(shape("/tm-internal/surveys/usage"), msg)])["results"]
    assert step["result"]["payload"] == {"surveys": rows}


@needs_node
@pytest.mark.parametrize("row, expected", [
    ({"event_count": 12, "first_event": 1761800000.5, "last_event": 1761890000.25},
     {"event_count": 12, "first_event": 1761800000.5, "last_event": 1761890000.25}),
    ({"event_count": 0, "first_event": None, "last_event": None},
     {"event_count": 0, "first_event": None, "last_event": None}),
], ids=["events", "no-events"])
def test_survey_events_answer(row, expected):
    msg = {"params": {"$survey_id": SURVEY_ID}, "req": {"params": {"id": SURVEY_ID}}, "payload": [row]}
    [step] = run_functions([(shape("/tm-internal/surveys/:id/events"), msg)])["results"]
    assert step["result"]["payload"] == {"survey_id": SURVEY_ID, **expected}


def test_database_errors_answer_500():
    """A failed query must still answer, or tm-control waits for a reply that never comes. The setup history's four
    writes carry no request (their messages hold only params), so only its two reads can answer: the request is
    already answered by then, and a failed write is tried again with the next snapshot."""
    flows, by_id, endpoints = tm_internal_endpoints()
    queries = {node["id"] for node in reachable(by_id, [endpoints[url]["id"] for url in TM_INTERNAL_PATHS])
               if node["type"] == "sqlite"}
    assert len(queries) == 16
    writes = {node["id"] for node in flows if node["type"] == "sqlite"
              and node.get("name") in ("close setup_device", "insert setup_device", "close setup_camera",
                                       "insert setup_camera")}
    assert len(writes) == 4 and writes < queries
    catches = [node for node in flows if node["type"] == "catch" and set(node.get("scope") or []) & queries]
    assert set().union(*(set(node["scope"]) for node in catches)) == queries - writes
    for catch in catches:
        answers = [node for node in reachable(by_id, [catch["id"]]) if node["type"] == "http response"]
        assert [str(node["statusCode"]) for node in answers] == ["500"]


def test_flows_json_round_trips_through_json_dumps():
    """Pins the serialisation every flows.json edit relies on: Node-RED's own, 4 spaces, no trailing newline."""
    text = FLOWS.read_text()
    assert text == json.dumps(json.loads(text), indent=4, ensure_ascii=False)


def test_tm_internal_correction_endpoints_exist():
    flows, by_id, endpoints = tm_internal_endpoints()
    for url in ("/tm-internal/surveys/:id/location", "/tm-internal/deployments/:id/heading"):
        assert endpoints[url]["method"] == "post", url
        [[check_id]] = endpoints[url]["wires"]
        assert by_id[check_id]["name"] == "tm-internal: check token", url


# GET /tm-internal/cameras/:key/objects: tm-control's people check asks Node-RED what Frigate is tracking on one
# camera. Node-RED publishes frigate/onConnect, Frigate answers on frigate/camera_activity, and only each object's
# label and stationary leave Node-RED. A question Frigate leaves unanswered is answered after 3 seconds.

OBJECTS_URL = "/tm-internal/cameras/:key/objects"
OBJECTS_GROUP = "tm-control people check: GET /tm-internal/cameras/:key/objects"
STATUS_GROUP = "d9d94c0d493873b9"
BROKER = "a5d65dd0e3566daa"
OBJECTS_FUNCTIONS = ("tm-internal: validate objects path", "tm-internal: start objects ask",
                     "tm-internal: answer objects asks")
OBJECTS_CAMERAS = {"picam_h265": "camera_1_3fa9c2"}
OBJECT_ID = "1764000000.123456-k3x9q2"
TRACKED_PERSON = {"id": OBJECT_ID, "label": "person", "stationary": True, "area": 5120, "ratio": 0.42, "score": 0.87,
                  "sub_label": "A Name", "current_zones": ["zone_capture"]}
DETECTING = {"detect": True, "enabled": True, "snapshots": False, "record": False}
NO_LIST = {"answered": True, "objects": None}


def objects_functions():
    flows = json.loads(FLOWS.read_text())
    return tuple(named(flows, name) for name in OBJECTS_FUNCTIONS)


def objects_request(key):
    """The message http in hands on, after the token check and the validator."""
    return {"req": {"params": {"key": key}, "headers": {}}, "res": {"held": key}, "payload": {}, "cameraKey": key}


def camera_activity(cameras):
    return {"topic": "frigate/camera_activity", "payload": cameras}


def camera_entry(objects, config=DETECTING):
    return {"motion": False, "objects": objects, "config": config}


def ask_and_answer(answer_msg, cameras=OBJECTS_CAMERAS):
    """One question for camera_1_3fa9c2, then one message to the answering function; returns the answer's step."""
    _, start, answer = objects_functions()
    run = run_functions([(start, objects_request("camera_1_3fa9c2")), (answer, answer_msg)],
                        context={"frigate_cameras": cameras}, flow={})
    assert [step["logged"] for step in run["results"]] == [[], []]
    assert run["flow"]["objects_asks"] == {}
    return run["results"][1]


def the_reply(step):
    [[reply]] = step["result"]
    assert reply["statusCode"] == 200
    return reply


def test_the_objects_route_is_wired():
    flows, by_id, endpoints = tm_internal_endpoints()
    endpoint = endpoints[OBJECTS_URL]
    assert endpoint["method"] == "get"
    [[check_id]] = endpoint["wires"]
    check = by_id[check_id]
    assert (check["type"], check["name"], check["outputs"]) == ("function", "tm-internal: check token", 2)
    assert check["func"] == by_id[STATUS_TOKEN_CHECK]["func"]
    [[validate_id], [refused_id]] = check["wires"]
    assert (by_id[refused_id]["type"], by_id[refused_id]["statusCode"]) == ("http response", "401")
    validate = by_id[validate_id]
    assert (validate["type"], validate["name"], validate["outputs"]) == ("function", OBJECTS_FUNCTIONS[0], 2)
    [[start_id], [unknown_id]] = validate["wires"]
    assert (by_id[unknown_id]["type"], by_id[unknown_id]["statusCode"]) == ("http response", "404")
    start = by_id[start_id]
    assert (start["type"], start["name"], start["outputs"]) == ("function", OBJECTS_FUNCTIONS[1], 2)
    [[publish_id], [timer_id]] = start["wires"]
    publish = by_id[publish_id]
    assert (publish["type"], publish["name"], publish["topic"], publish["qos"], publish["retain"], publish["broker"]) \
        == ("mqtt out", "ask frigate what it is tracking", "frigate/onConnect", "0", "false", BROKER)
    timer = by_id[timer_id]
    assert (timer["type"], timer["name"], timer["pauseType"], timer["timeout"], timer["timeoutUnits"]) \
        == ("delay", "no answer after 3 s", "delay", "3", "seconds")
    [[answer_id]] = timer["wires"]
    [listen] = [node for node in flows if node["type"] == "mqtt in" and node["topic"] == "frigate/camera_activity"]
    assert (listen["qos"], listen["datatype"], listen["broker"]) == ("0", "auto-detect", BROKER)
    assert listen["wires"] == [[answer_id]]
    answer = by_id[answer_id]
    assert (answer["type"], answer["name"], answer["outputs"]) == ("function", OBJECTS_FUNCTIONS[2], 1)
    [[response_id]] = answer["wires"]
    assert (by_id[response_id]["type"], by_id[response_id]["statusCode"]) == ("http response", "")
    route = [endpoint["id"], check_id, refused_id, validate_id, unknown_id, start_id, publish_id, timer_id,
             listen["id"], answer_id, response_id]
    group = by_id[endpoint["g"]]
    assert (group["type"], group["name"], group["g"], group["z"]) == ("group", OBJECTS_GROUP, STATUS_GROUP,
                                                                      tab_id(flows, "init-config"))
    assert sorted(group["nodes"]) == sorted(route)
    assert group["id"] in by_id[STATUS_GROUP]["nodes"]
    for node_id in route:
        assert (by_id[node_id]["z"], by_id[node_id]["g"]) == (tab_id(flows, "init-config"), group["id"]), node_id
    # The new group sits inside the status group, below the setup history group
    status, setup = by_id[STATUS_GROUP], by_id[endpoints["/tm-internal/setup"]["g"]]
    assert group["y"] > setup["y"] + setup["h"]
    assert status["y"] + status["h"] > group["y"] + group["h"] and status["x"] < group["x"]
    assert group["x"] + group["w"] < status["x"] + status["w"]


@needs_node
@pytest.mark.parametrize("key, cameras, known", [
    ("camera_1_3fa9c2", OBJECTS_CAMERAS, True),
    ("picam_h265", OBJECTS_CAMERAS, False),
    ("", OBJECTS_CAMERAS, False),
    (None, OBJECTS_CAMERAS, False),
    ("__proto__", OBJECTS_CAMERAS, False),
    ("camera_1_3fa9c2", None, False),
    ("camera_1_3fa9c2", ["camera_1_3fa9c2"], False),
], ids=["key", "frigate-name", "empty", "missing", "proto", "global-unset", "global-a-list"])
def test_objects_validator(key, cameras, known):
    validate, _, _ = objects_functions()
    msg = {"req": {"params": {} if key is None else {"key": key}, "headers": {}}}
    [step] = run_functions([(validate, msg)], context={} if cameras is None else {"frigate_cameras": cameras})["results"]
    assert step["logged"] == []
    passed, refused = step["result"]
    if known:
        assert refused is None and passed["cameraKey"] == key
    else:
        assert passed is None and refused["payload"] == {"error": "unknown_camera"}


@needs_node
def test_a_question_publishes_on_connect_and_starts_the_timer():
    _, start, _ = objects_functions()
    first, second = objects_request("camera_1_3fa9c2"), objects_request("camera_2_8d41e0")
    run = run_functions([(start, first), (start, second)], context={"frigate_cameras": OBJECTS_CAMERAS}, flow={})
    assert run["results"][0]["result"] == [{"topic": "frigate/onConnect", "payload": ""}, {"ask": 1}]
    assert run["results"][1]["result"] == [{"topic": "frigate/onConnect", "payload": ""}, {"ask": 2}]
    assert run["flow"]["objects_asks"] == {"1": {"key": "camera_1_3fa9c2", "msg": first},
                                           "2": {"key": "camera_2_8d41e0", "msg": second}}
    assert run["flow"]["objects_ask_seq"] == 2
    assert [step["logged"] for step in run["results"]] == [[], []]


@needs_node
def test_an_answer_lists_label_and_stationary_only():
    step = ask_and_answer(camera_activity({"picam_h265": camera_entry([TRACKED_PERSON])}))
    reply = the_reply(step)
    assert reply["payload"] == {"answered": True, "objects": [{"label": "person", "stationary": True}]}
    # The kept request message itself is answered: its res is what the http response node writes to
    assert reply["res"] == {"held": "camera_1_3fa9c2"}
    text = json.dumps(reply)
    for kept_in_node_red in ("A Name", OBJECT_ID, "zone_capture", "picam_h265", "0.87"):
        assert kept_in_node_red not in text


@needs_node
def test_person_verified_is_person():
    labels = [{"label": label, "stationary": False} for label in ("person-verified", "car-verified", "-verified")]
    reply = the_reply(ask_and_answer(camera_activity({"picam_h265": camera_entry(labels)})))
    assert [item["label"] for item in reply["payload"]["objects"]] == ["person", "car", "unknown"]


@needs_node
@pytest.mark.parametrize("payload", [
    {"picam_h265": camera_entry([], {**DETECTING, "detect": False})},
    {"picam_h265": camera_entry([TRACKED_PERSON], {**DETECTING, "detect": False})},
    {"picam_h265": {"motion": False, "objects": [TRACKED_PERSON]}},
    {"picam_h265": camera_entry([TRACKED_PERSON], {**DETECTING, "detect": "true"})},
    {"picam_h265": camera_entry([TRACKED_PERSON], {**DETECTING, "enabled": False})},
    {"picam_h265": {**camera_entry([TRACKED_PERSON]), "enabled": False}},
    {"picam_h265": {"motion": False, "config": DETECTING}},
    {"picam_h265": camera_entry({"0": TRACKED_PERSON})},
    {},
    {"camera_1_3fa9c2": camera_entry([TRACKED_PERSON])},
    "{\"picam_h265\": {}}",
    None,
    7,
    [camera_entry([TRACKED_PERSON])],
], ids=["detect-off-empty", "detect-off-person", "config-missing", "detect-a-string", "config-disabled",
        "entry-disabled", "objects-missing", "objects-an-object", "camera-missing", "camera-under-its-key", "a-string",
        "null", "a-number", "a-list"])
def test_no_list_when_frigate_has_none_to_trust(payload):
    """Detection off is how every unit is installed: Frigate still answers, with no objects, and that is no list."""
    reply = the_reply(ask_and_answer(camera_activity(payload)))
    assert reply["payload"] == NO_LIST


@needs_node
def test_an_odd_object_is_listed_as_unknown():
    odd = [7, None, {}, {"label": 5}, {"label": "a" * 65}, {"label": "car", "stationary": "true"},
           {"label": "car", "stationary": 1}, {"label": "a" * 64, "stationary": True}]
    reply = the_reply(ask_and_answer(camera_activity({"picam_h265": camera_entry(odd)})))
    unknown = {"label": "unknown", "stationary": False}
    assert reply["payload"] == {"answered": True, "objects": [unknown] * 5 + [
        {"label": "car", "stationary": False}, {"label": "car", "stationary": False},
        {"label": "a" * 64, "stationary": True}]}


@needs_node
def test_one_answer_serves_every_waiting_question():
    _, start, answer = objects_functions()
    cameras = {"picam_h265": "camera_1_3fa9c2", "usb_cam": "camera_2_8d41e0"}
    car = {**TRACKED_PERSON, "label": "car", "stationary": False}
    message = camera_activity({"picam_h265": camera_entry([TRACKED_PERSON]), "usb_cam": camera_entry([car, car])})
    run = run_functions([(start, objects_request("camera_1_3fa9c2")), (start, objects_request("camera_2_8d41e0")),
                         (answer, message)], context={"frigate_cameras": cameras}, flow={})
    [replies] = run["results"][2]["result"]
    assert [(reply["res"], reply["statusCode"], reply["payload"]) for reply in replies] == [
        ({"held": "camera_1_3fa9c2"}, 200, {"answered": True, "objects": [{"label": "person", "stationary": True}]}),
        ({"held": "camera_2_8d41e0"}, 200, {"answered": True, "objects": [{"label": "car", "stationary": False}] * 2}),
    ]
    assert run["flow"]["objects_asks"] == {}


@needs_node
def test_the_timer_answers_a_question_frigate_left_unanswered():
    reply = the_reply(ask_and_answer({"ask": 1}))
    assert reply["payload"] == {"answered": False, "objects": None}
    assert reply["res"] == {"held": "camera_1_3fa9c2"}


@needs_node
def test_a_late_timer_or_a_stray_answer_does_nothing():
    _, start, answer = objects_functions()
    activity = camera_activity({"picam_h265": camera_entry([TRACKED_PERSON])})
    run = run_functions([(answer, activity), (answer, {"ask": 1}), (start, objects_request("camera_1_3fa9c2")),
                         (answer, activity), (answer, {"ask": 1}), (answer, activity), (answer, {"ask": 2})],
                        context={"frigate_cameras": OBJECTS_CAMERAS}, flow={})
    results = [step["result"] for step in run["results"]]
    assert results[0] is None and results[1] is None
    assert results[3] is not None
    assert results[4:] == [None, None, None]
    assert all(step["logged"] == [] for step in run["results"])
    assert run["flow"]["objects_asks"] == {}


def test_the_objects_functions_log_nothing():
    for node in objects_functions():
        for call in ("node.warn", "node.error", "node.log", "console."):
            assert call not in node["func"], (node["name"], call)
        # Each says what it is for, that only label and stationary leave, and why detection off is no list
        opening = node["func"].split("\n\n")[0]
        assert opening.startswith("//") and "label" in opening and "stationary" in opening, node["name"]
        assert "detection" in opening.lower(), node["name"]


TICKET = "0123456789abcdef0123456789abcdef"
NAME = "ab" * 16  # the folder of reference pictures a download names (32 lowercase hex characters)
PLACE = {"survey_id": "3f9a1c2e-si", "lat": 45.52252, "lon": -122.6912}
# An approximate place as the control app hands it over: the size-4 area of the docs' example point
AREA_PLACE = {"survey_id": "3f9a1c2e-si", "lat": 45.5225, "lon": -122.6925, "radius_m": 340}
# The size-32 area of the same point, for an approximate copy whose rows are emptied
WIDE_PLACE = {"survey_id": "3f9a1c2e-si", "lat": 45.535, "lon": -122.695, "radius_m": 2719}
NONE_BODY = {"ticket": TICKET, "location": "none", "rounded_rows": False, "places": []}
APPROXIMATE_BODY = {"ticket": TICKET, "location": "approximate", "rounded_rows": True, "places": [AREA_PLACE]}
EXACT_BODY = {"ticket": TICKET, "location": "exact", "rounded_rows": True, "places": [PLACE]}
COPY_VALIDATOR = "tm-internal: validate database copy"


def copy_msg(body):
    return {"req": {}, "payload": body}


def copy_validator():
    return named(json.loads(FLOWS.read_text()), COPY_VALIDATOR)


COPY_CASES = [
    (NONE_BODY, None),
    (APPROXIMATE_BODY, None),
    ({**APPROXIMATE_BODY, "rounded_rows": False}, None),
    ({**APPROXIMATE_BODY, "places": []}, None),
    ({**APPROXIMATE_BODY, "places": [{**AREA_PLACE, "radius_m": 1}]}, None),
    ({**APPROXIMATE_BODY, "places": [{**AREA_PLACE, "radius_m": 5000}]}, None),
    ({**APPROXIMATE_BODY, "places": [{**AREA_PLACE, "radius_m": 340.0}]}, None),  # JSON can't tell 340.0 from 340
    (EXACT_BODY, None),
    ({**EXACT_BODY, "ticket": TICKET.upper()}, "ticket"),
    ({**EXACT_BODY, "ticket": TICKET[:-1]}, "ticket"),
    ({key: value for key, value in EXACT_BODY.items() if key != "ticket"}, "ticket"),
    ("ticket=x", "ticket"),
    ({**EXACT_BODY, "location": "rounded"}, "location"),
    ({**EXACT_BODY, "location": "Exact"}, "location"),
    ({key: value for key, value in EXACT_BODY.items() if key != "location"}, "location"),
    ({**NONE_BODY, "places": [PLACE]}, "places"),
    ({key: value for key, value in NONE_BODY.items() if key != "places"}, "places"),
    ({**NONE_BODY, "rounded_rows": True}, "rounded_rows"),
    ({**APPROXIMATE_BODY, "places": [{**AREA_PLACE, "radius_m": 0}]}, "places"),
    ({**APPROXIMATE_BODY, "places": [{**AREA_PLACE, "radius_m": 5001}]}, "places"),
    ({**APPROXIMATE_BODY, "places": [{**AREA_PLACE, "radius_m": 1.5}]}, "places"),
    ({**APPROXIMATE_BODY, "places": [{**AREA_PLACE, "radius_m": "340"}]}, "places"),
    ({**APPROXIMATE_BODY, "places": [{**AREA_PLACE, "radius_m": True}]}, "places"),
    ({**APPROXIMATE_BODY, "places": [PLACE]}, "places"),
    ({key: value for key, value in APPROXIMATE_BODY.items() if key != "rounded_rows"}, "rounded_rows"),
    ({**APPROXIMATE_BODY, "rounded_rows": "false"}, "rounded_rows"),
    ({**EXACT_BODY, "places": []}, "places"),
    ({**EXACT_BODY, "rounded_rows": False}, "rounded_rows"),
    ({**EXACT_BODY, "places": "3f9a1c2e-si"}, "places"),
    ({**EXACT_BODY, "places": ["3f9a1c2e-si"]}, "places"),
    ({**EXACT_BODY, "places": [PLACE, PLACE]}, "places"),
    ({**APPROXIMATE_BODY, "places": [AREA_PLACE, AREA_PLACE]}, "places"),
    ({**EXACT_BODY, "places": [{**PLACE, "lat": "45.52252"}]}, "places"),
    ({**EXACT_BODY, "places": [{**PLACE, "lon": None}]}, "places"),
    ({**EXACT_BODY, "places": [{**PLACE, "lat": 90.5}]}, "places"),
    ({**EXACT_BODY, "places": [{**PLACE, "lon": -180.5}]}, "places"),
    ({**EXACT_BODY, "places": [{**PLACE, "survey_id": "x' OR 1=1"}]}, "places"),
    ({**EXACT_BODY, "places": [{**PLACE, "survey_id": "3F9A1C2E-si"}]}, "places"),
]


# The request's optional pictures: the name of a folder of reference pictures, 32 lowercase hex characters. The key may
# be left out, but not be null, so the control app sends it only with a name.
PICTURE_CASES = [
    ({**NONE_BODY, "pictures": NAME}, None),
    ({**APPROXIMATE_BODY, "pictures": NAME}, None),
    ({**EXACT_BODY, "pictures": NAME}, None),
    ({**EXACT_BODY, "pictures": ""}, "pictures"),
    ({**EXACT_BODY, "pictures": NAME[:-1]}, "pictures"),
    ({**EXACT_BODY, "pictures": NAME + "a"}, "pictures"),
    ({**EXACT_BODY, "pictures": NAME.upper()}, "pictures"),
    ({**EXACT_BODY, "pictures": "../" + NAME[3:]}, "pictures"),
    ({**EXACT_BODY, "pictures": 7}, "pictures"),
    ({**EXACT_BODY, "pictures": True}, "pictures"),
    ({**EXACT_BODY, "pictures": None}, "pictures"),
]

# The request's optional map: the public map's choices, for a copy with a location. The consent says which kind of
# server the choice is for (never a host), the copy's own location, whether the map is on, and the notice's version;
# the places are the areas (or street blocks) the control app worked out. Node-RED checks the shape only.
MAP_CONSENT = {"target": "maintainer", "location": "exact", "public_map": True, "notice_version": "2026-12"}
MAP_PLACE = {**AREA_PLACE, "mode": "area"}
MAP_PART = {"consent": MAP_CONSENT, "places": [MAP_PLACE]}


def mapped(body=EXACT_BODY, places=(MAP_PLACE,), **consent):
    """body with a map part: MAP_CONSENT at the body's own location, changed by consent, and these places."""
    return {**body, "map": {"consent": {**MAP_CONSENT, "location": body["location"], **consent},
                            "places": list(places)}}


def map_places(count):
    return [{"survey_id": f"{n:08x}-si", "mode": "area", "lat": 45.0, "lon": -122.0, "radius_m": 680}
            for n in range(count)]


COPY_MAP_CASES = [
    ({**EXACT_BODY, "map": MAP_PART}, None),
    (mapped(places=[{**MAP_PLACE, "mode": "block"}]), None),  # an exact copy takes a street block
    (mapped(notice_version=None), None),
    (mapped(notice_version="own-server"), None),
    (mapped(notice_version="pre-consent"), None),
    (mapped(target="own"), None),
    (mapped(APPROXIMATE_BODY), None),
    (mapped(public_map=False, places=[]), None),
    (mapped(places=map_places(200)), None),
    (mapped(NONE_BODY, places=[]), "map"),
    ({**EXACT_BODY, "map": None}, "map"),
    ({**EXACT_BODY, "map": [MAP_CONSENT, [MAP_PLACE]]}, "map"),
    ({**EXACT_BODY, "map": "maintainer"}, "map"),
    ({**EXACT_BODY, "map": {"places": [MAP_PLACE]}}, "map"),
    ({**EXACT_BODY, "map": {"consent": MAP_CONSENT}}, "map"),
    (mapped(target="tb.example.invalid"), "map"),
    (mapped(target="own:tb.example.invalid"), "map"),
    (mapped(target=None), "map"),
    (mapped(location="approximate"), "map"),
    (mapped(APPROXIMATE_BODY, location="exact"), "map"),
    (mapped(public_map=1), "map"),
    (mapped(public_map="true"), "map"),
    (mapped(public_map=None), "map"),
    (mapped(notice_version=""), "map"),
    (mapped(notice_version="v" * 33), "map"),
    (mapped(notice_version="2026 12"), "map"),
    (mapped(notice_version=7), "map"),
    ({**EXACT_BODY, "map": {"consent": {key: value for key, value in MAP_CONSENT.items() if key != "notice_version"},
                            "places": [MAP_PLACE]}}, "map"),
    (mapped(public_map=False), "map"),
    (mapped(places=map_places(201)), "map"),
    (mapped(places=[MAP_PLACE, {**MAP_PLACE, "mode": "block"}]), "map"),
    (mapped(places=[{**MAP_PLACE, "survey_id": "3F9A1C2E-si"}]), "map"),
    (mapped(places=[{**MAP_PLACE, "mode": "exact"}]), "map"),
    (mapped(places=[{**MAP_PLACE, "lat": "45.0"}]), "map"),
    (mapped(places=[{**MAP_PLACE, "lat": None}]), "map"),
    (mapped(places=[{**MAP_PLACE, "lat": 91}]), "map"),
    (mapped(places=[{**MAP_PLACE, "lon": 181}]), "map"),
    (mapped(places=[{**MAP_PLACE, "radius_m": 0}]), "map"),
    (mapped(places=[{**MAP_PLACE, "radius_m": 5001}]), "map"),
    (mapped(places=[{**MAP_PLACE, "radius_m": 340.5}]), "map"),
    (mapped(places=[{**MAP_PLACE, "radius_m": "340"}]), "map"),
    (mapped(places=[{key: value for key, value in MAP_PLACE.items() if key != "mode"}]), "map"),
    (mapped(places=[{key: value for key, value in MAP_PLACE.items() if key != "radius_m"}]), "map"),
    # An approximate copy lists no street block (ruling R7): a second check of what download.map_part holds
    (mapped(APPROXIMATE_BODY, places=[{**MAP_PLACE, "mode": "block"}]), "map"),
    (mapped(APPROXIMATE_BODY, places=[*map_places(1), {**map_places(2)[1], "mode": "block"}]), "map"),
]


@needs_node
@pytest.mark.parametrize("body, detail", COPY_CASES + PICTURE_CASES)
def test_copy_request_is_validated(body, detail):
    [step] = run_functions([(copy_validator(), copy_msg(body))])["results"]
    passed, refused = step["result"]
    assert step["logged"] == []
    if detail is None:
        assert refused is None
        assert passed["databaseCopy"] == {**body, "pictures": body.get("pictures"), "map": None}
        assert "payload" not in passed
        return
    assert passed is None
    assert refused["statusCode"] == 400 and refused["payload"] == bad_request(detail)
    for value in ("45.52252", "122.6912", "45.5225", "122.6925"):
        assert value not in json.dumps(refused)


@needs_node
@pytest.mark.parametrize("body", [NONE_BODY, APPROXIMATE_BODY, EXACT_BODY], ids=["none", "approximate", "exact"])
def test_the_validator_passes_the_name_or_null(body):
    """The folder's name goes on to the keeper as msg.databaseCopy.pictures; a request without the key has null."""
    named_one, plain = (run_functions([(copy_validator(), copy_msg(given))])["results"][0]["result"][0]["databaseCopy"]
                        for given in ({**body, "pictures": NAME}, body))
    assert named_one["pictures"] == NAME
    assert plain["pictures"] is None
    assert {key: value for key, value in named_one.items() if key != "pictures"} == {
        key: value for key, value in plain.items() if key != "pictures"}


@needs_node
@pytest.mark.parametrize("body", [EXACT_BODY, APPROXIMATE_BODY, {**EXACT_BODY, "ticket": "x"},
                                  {**APPROXIMATE_BODY, "rounded_rows": None}],
                         ids=["exact-passed", "approximate-passed", "exact-refused", "approximate-refused"])
def test_copy_validator_leaves_no_request_body_on_either_output(body):
    """The init-config tab's catch-all feeds a full-message debug node, so the posted request must not stay on msg.req."""
    steps = [(copy_validator(), {"req": {"body": body, "headers": {}}, "payload": body}),
             (copy_validator(), {"payload": body})]
    for step in run_functions(steps)["results"]:
        [output] = [msg for msg in step["result"] if msg is not None]
        assert "body" not in output.get("req", {})
        # passed on: no payload; refused: the payload is the 400's answer
        assert ("payload" not in output) if "databaseCopy" in output else output["statusCode"] == 400
        # the request itself goes on to "keep database copy request" in msg.databaseCopy; nothing else on msg holds it
        rest = json.dumps({key: value for key, value in output.items() if key != "databaseCopy"})
        assert "45.52" not in rest and "122.69" not in rest


@needs_node
@pytest.mark.parametrize("body", [EXACT_BODY, APPROXIMATE_BODY], ids=["exact", "approximate"])
def test_copy_request_accepts_the_largest_list_and_refuses_one_more(body):
    def places(count):
        extra = {"radius_m": 680} if body["location"] == "approximate" else {}
        return [{"survey_id": f"{n:08x}-si", "lat": 45.0, "lon": -122.0, **extra} for n in range(count)]

    [ok, too_many] = run_functions([(copy_validator(), copy_msg({**body, "places": places(10000)})),
                                    (copy_validator(), copy_msg({**body, "places": places(10001)}))])["results"]
    assert ok["result"][1] is None and len(ok["result"][0]["databaseCopy"]["places"]) == 10000
    assert too_many["result"][0] is None and too_many["result"][1]["payload"] == bad_request("places")


@needs_node
def test_copy_request_keeps_only_its_keys_per_place():
    """An approximate place keeps four keys, an exact one three; the request keeps its own six (pictures and map are
    null when left out)."""
    approximate = {**APPROXIMATE_BODY, "size": 4, "places": [{**AREA_PLACE, "description": "x"}]}
    exact = {**EXACT_BODY, "places": [{**PLACE, "radius_m": 340, "description": "x"}]}
    [first, second] = run_functions([(copy_validator(), copy_msg(approximate)),
                                     (copy_validator(), copy_msg(exact))])["results"]
    assert first["result"][0]["databaseCopy"] == {**APPROXIMATE_BODY, "pictures": None, "map": None}
    assert second["result"][0]["databaseCopy"] == {**EXACT_BODY, "pictures": None, "map": None}


@needs_node
@pytest.mark.parametrize("body, detail", COPY_MAP_CASES)
def test_copy_validator_takes_or_refuses_the_map_part(body, detail):
    [step] = run_functions([(copy_validator(), copy_msg(body))])["results"]
    passed, refused = step["result"]
    assert step["logged"] == []
    if detail is None:
        assert refused is None
        assert passed["databaseCopy"]["map"] == body["map"]
        assert passed["databaseCopy"]["places"] == body["places"]
        assert "payload" not in passed
        return
    assert passed is None
    assert refused["statusCode"] == 400 and refused["payload"] == bad_request(detail)
    for value in ("45.52252", "122.6912", "45.5225", "122.6925", "tb.example.invalid", "2026-12"):
        assert value not in json.dumps(refused)


@needs_node
def test_copy_validator_keeps_only_the_map_parts_keys():
    body = {**EXACT_BODY, "map": {"consent": {**MAP_CONSENT, "host": "tb.example.invalid"},
                                  "places": [{**MAP_PLACE, "name": "x", "size": 4}], "live": True}}
    [step] = run_functions([(copy_validator(), copy_msg(body))])["results"]
    assert step["result"][0]["databaseCopy"]["map"] == MAP_PART


@needs_node
def test_a_request_without_a_map_part_has_none():
    [step] = run_functions([(copy_validator(), copy_msg(EXACT_BODY))])["results"]
    assert step["result"][0]["databaseCopy"]["map"] is None


DEVICE_FACTS = ["tm_version", "tm_commit", "frigate_version", "unit_system", "detector", "model_id", "model_file",
                "model_sha256", "model_kind", "model_title", "model_trained_at", "model_base", "model_type",
                "model_width", "model_height", "labels_available"]
CAMERA_FACTS = ["detect_width", "detect_height", "detect_fps", "stationary_threshold", "stationary_interval",
                "lens_hfov", "labels_tracked", "thresholds", "zones", "masks", "profile"]
SETUP_CONTEXT = {"config": {"sensors": {"cameras": {"cam_a": {"enabled": True}, "cam_b": {"enabled": False}}}},
                 "tm_status": {"schema_version": 7}}
GOOD_SETUP = {"complete": True,
              "device": {**dict.fromkeys(DEVICE_FACTS), "tm_version": "0.8.0", "model_width": 320,
                         "labels_available": ["car", "person"]},
              "cameras": {"cam_a": {**dict.fromkeys(CAMERA_FACTS), "detect_width": 1536, "zones": [], "masks": {}}}}


def validate_setup(body, context=SETUP_CONTEXT):
    validator = named(json.loads(FLOWS.read_text()), "tm-internal: validate setup")
    [step] = run_functions([(validator, {"req": {"body": body}, "payload": body})], context=context)["results"]
    return step


def with_device(**changes):
    return {**GOOD_SETUP, "device": {**GOOD_SETUP["device"], **changes}}


def with_camera(**changes):
    return {**GOOD_SETUP, "cameras": {"cam_a": {**GOOD_SETUP["cameras"]["cam_a"], **changes}}}


@needs_node
@pytest.mark.parametrize("body, status, detail", [
    ("text", 400, "body"), ({}, 400, "complete"), ({"complete": "yes"}, 400, "complete"),
    ({**GOOD_SETUP, "device": None}, 400, "device"),
    (with_device(frigate_camera="x"), 400, "device.frigate_camera"),
    (with_device(model_width="320"), 400, "device.model_width"),
    (with_device(model_height=240.5), 400, "device.model_height"),
    (with_device(labels_available="car"), 400, "device.labels_available"),
    (with_device(labels_available=["car", 5]), 400, "device.labels_available"),
    (with_device(tm_version="x" * 129), 400, "device.tm_version"),
    (with_device(tm_version=""), 400, "device.tm_version"),
    (with_device(model_kind=7), 400, "device.model_kind"),
    ({**GOOD_SETUP, "cameras": None}, 400, "cameras"),
    ({**GOOD_SETUP, "cameras": {"cam_a": "text"}}, 400, "cameras"),
    (with_camera(friendly_name="x"), 400, "cameras.friendly_name"),
    (with_camera(zones="z"), 400, "cameras.zones"),
    (with_camera(masks=[]), 400, "cameras.masks"),
    (with_camera(thresholds=[1]), 400, "cameras.thresholds"),
    (with_camera(labels_tracked=[None]), 400, "cameras.labels_tracked"),
    (with_camera(detect_fps=30.5), 400, "cameras.detect_fps"),
    (with_camera(lens_hfov="90"), 400, "cameras.lens_hfov"),
    (with_camera(profile="p" * 129), 400, "cameras.profile"),
], ids=lambda value: value if isinstance(value, str) and len(value) < 24 else None)
def test_validate_setup_refuses(body, status, detail):
    step = validate_setup(body)
    passed, refused = step["result"]
    assert passed is None
    assert refused["statusCode"] == status and refused["payload"] == bad_request(detail)
    assert step["logged"] == []
    assert "body" not in refused.get("req", {})


@needs_node
@pytest.mark.parametrize("where, fact", [("device", fact) for fact in DEVICE_FACTS]
                         + [("cameras", fact) for fact in CAMERA_FACTS])
def test_validate_setup_refuses_a_missing_fact(where, fact):
    """Every fact key is present in a snapshot, so one that is missing is refused by name."""
    body = json.loads(json.dumps(GOOD_SETUP))
    target = body["device"] if where == "device" else body["cameras"]["cam_a"]
    del target[fact]
    passed, refused = validate_setup(body)["result"]
    assert passed is None
    assert refused["statusCode"] == 400 and refused["payload"] == bad_request(f"{where}.{fact}")


@needs_node
def test_validate_setup_accepts_a_complete_snapshot_and_keeps_the_listed_fields():
    step = validate_setup(GOOD_SETUP)
    passed, refused = step["result"]
    assert refused is None and step["logged"] == []
    assert passed["setup"] == GOOD_SETUP
    assert list(passed["setup"]["device"]) == DEVICE_FACTS
    assert list(passed["setup"]["cameras"]["cam_a"]) == CAMERA_FACTS
    assert "payload" not in passed and "body" not in passed["req"]


@needs_node
def test_validate_setup_accepts_a_null_json_fact():
    """Ruling R1: a JSON fact is null when unknown, as every other fact is."""
    nulls = dict.fromkeys(["labels_available"])
    body = {**with_device(**nulls), "cameras": {"cam_a": dict.fromkeys(CAMERA_FACTS)}}
    passed, refused = validate_setup(body)["result"]
    assert refused is None and passed["setup"] == body


@needs_node
@pytest.mark.parametrize("body", [{"complete": False}, {"complete": False, "device": {"frigate_camera": "x"},
                                                         "cameras": {"street_cam": {}}, "extra": 1}])
def test_validate_setup_accepts_an_incomplete_snapshot(body):
    """Anything beside complete in such a body is dropped, and it needs neither the config nor the schema version."""
    step = validate_setup(body, context={})
    passed, refused = step["result"]
    assert refused is None and passed["setup"] == {"complete": False}
    assert "payload" not in passed and "body" not in passed["req"]
    assert step["logged"] == []


@needs_node
def test_validate_setup_keeps_only_config_cameras():
    camera = GOOD_SETUP["cameras"]["cam_a"]
    body = {**GOOD_SETUP, "cameras": {"cam_a": camera, "street_cam": {"anything": "goes"}, "toString": camera}}
    step = validate_setup(body)
    passed, refused = step["result"]
    assert refused is None
    assert passed["setup"]["cameras"] == {"cam_a": camera}
    assert step["logged"] == [] and "street_cam" not in json.dumps(passed)


@needs_node
@pytest.mark.parametrize("context", [{}, {"tm_status": {"schema_version": 7}},
                                     {"config": SETUP_CONTEXT["config"]},
                                     {"config": SETUP_CONTEXT["config"], "tm_status": {"schema_version": None}},
                                     {"config": {"sensors": {}}, "tm_status": {"schema_version": 7}}],
                         ids=["nothing", "no-config", "no-schema-version", "null-schema-version", "no-cameras"])
def test_validate_setup_waits_for_the_config_and_the_schema_version(context):
    step = validate_setup(GOOD_SETUP, context=context)
    passed, refused = step["result"]
    assert passed is None
    assert refused["statusCode"] == 503 and refused["payload"] == {"error": "not_ready"}
    assert step["logged"] == []


@needs_node
def test_validate_setup_caps_a_json_fact():
    def bare(n):
        return [{"key": "z" * 100, "enabled": True, "corners": [], "distances": [], "inertia": None,
                 "loitering_time": None, "speed_threshold": None, "objects": [], "filters": {}} for _ in range(n)]
    ok, big = bare(50), bare(200)
    assert len(json.dumps(ok, separators=(",", ":"))) < 16384 < len(json.dumps(big, separators=(",", ":")))
    assert validate_setup(with_camera(zones=ok))["result"][1] is None
    passed, refused = validate_setup(with_camera(zones=big))["result"]
    assert passed is None and refused["payload"] == bad_request("cameras.zones")


FRIGATE_CAMERA = {
    "detect": {"width": 1536, "height": 864, "fps": 10, "stationary": {"interval": 50, "threshold": 50}},
    "objects": {
        "track": ["car", "person"],
        "mask": {"o1": {"friendly_name": "Drive", "enabled": False, "coordinates": "0.2,0.2,0.3,0.2,0.3,0.3"}},
        "filters": {"car": {"min_area": 100, "max_area": 2000.5, "min_ratio": 0.1, "max_ratio": 9, "threshold": 0.7,
                            "min_score": 0.5, "mask": {"f1": {"coordinates": "0,0,0.5,0,0.5,0.5"}}},
                    "person": {"mask": "0.1,0.1,0.2,0.1,0.2,0.2"}},
    },
    "motion": {"mask": {"m1": {"friendly_name": "Sky", "coordinates": "0,0,1,0,1,0.1"}}},
    "zones": {
        "zone_capture": {
            "friendly_name": "Oak Ave", "color": [1, 2, 3], "enabled": True, "inertia": 3, "loitering_time": 0,
            "coordinates": "0.1,0.2,0.9,0.2,0.9,0.8,0.1,0.8", "distances": ["5.0", "2", "5", "2"],
            "speed_threshold": 12.5, "objects": ["car", "person"],
            "filters": {"car": {"min_area": 50, "threshold": 0.6}},
        },
        "zone_far": {"enabled": False, "coordinates": "0.1,0.1,0.2,0.1", "loitering_time": 30},
    },
}


def setup_with(**changes):
    """A snapshot whose camera is built by the control app from a Frigate camera with every zone field, all three
    kinds of mask, and filters; `changes` replace some of its facts."""
    camera = snapshot.camera_facts(FRIGATE_CAMERA, None)
    return {**GOOD_SETUP, "cameras": {"cam_a": {**camera, **changes}}}


@needs_node
def test_validate_setup_accepts_what_the_control_app_builds():
    """The nested half of the field rule: what snapshot.camera_facts puts inside zones, masks, and thresholds is what
    the validator accepts, and every part of it is there to be checked."""
    body = setup_with()
    camera = body["cameras"]["cam_a"]
    assert [zone["key"] for zone in camera["zones"]] == ["zone_capture", "zone_far"]
    assert camera["zones"][0]["filters"] == {"car": {"min_area": 50, "threshold": 0.6}}
    assert camera["zones"][1]["inertia"] is None and camera["zones"][1]["corners"] == []
    assert set(camera["masks"]) == {"motion", "objects", "object_filters"}
    assert camera["masks"]["objects"][0]["enabled"] is False
    assert set(camera["masks"]["object_filters"]) == {"car", "person"}
    assert set(camera["thresholds"]["car"]) == {"min_area", "max_area", "min_ratio", "max_ratio", "threshold",
                                                 "min_score"}
    passed, refused = validate_setup(body)["result"]
    assert refused is None and passed["setup"] == body


ZONE = snapshot.camera_facts(FRIGATE_CAMERA, None)["zones"][0]
MASK = {"enabled": True, "corners": [[0.1, 0.2], [0.3, 0.2], [0.3, 0.4]]}
MASKS = {"motion": [MASK], "objects": [], "object_filters": {"car": [MASK]}}
BAD_NUMBERS = ["1", None, True, [1], {"a": 1}]


def zone_with(**changes):
    return [{**ZONE, **changes}]


def without(mapping, key):
    return {name: value for name, value in mapping.items() if name != key}


@needs_node
@pytest.mark.parametrize("fact, value", [
    # one more key, and a friendly_name, in a zone, a mask, the masks mapping, and a filter set
    ("zones", zone_with(friendly_name="Oak Ave")), ("zones", zone_with(color="#010203")),
    ("zones", zone_with(filters={"car": {"min_area": 1, "friendly_name": "x"}})),
    ("masks", {**MASKS, "friendly_name": "Drive"}), ("masks", {**MASKS, "id": "m1"}),
    ("masks", {"motion": [{**MASK, "friendly_name": "Sky"}], "objects": [], "object_filters": {}}),
    ("masks", {"motion": [], "objects": [{**MASK, "id": "o1"}], "object_filters": {}}),
    ("masks", {"motion": [], "objects": [], "object_filters": {"car": [{**MASK, "friendly_name": "x"}]}}),
    ("thresholds", {"car": {"min_area": 1, "friendly_name": "x"}}), ("thresholds", {"car": {"mask": 1}}),
    # a zone, the masks mapping, or a mask with a key missing
    *[("zones", [without(ZONE, key)]) for key in ZONE],
    *[("masks", without(MASKS, key)) for key in MASKS],
    ("masks", {"motion": [{"corners": MASK["corners"]}], "objects": [], "object_filters": {}}),
    ("masks", {"motion": [{"enabled": True}], "objects": [], "object_filters": {}}),
    # a wrong type in each zone field
    *[("zones", zone_with(**{field: value})) for field in ZONE for value in ["x", {"a": 1}, [None], 7]
      if not (field in ("inertia", "loitering_time", "speed_threshold") and value == 7)
      and not (field == "key" and value == "x")],
    ("zones", zone_with(key="")), ("zones", zone_with(key=None)), ("zones", zone_with(enabled=None)),
    ("zones", zone_with(enabled=1)), ("zones", zone_with(inertia=3.5)), ("zones", zone_with(inertia="3")),
    ("zones", zone_with(loitering_time=True)), ("zones", zone_with(speed_threshold="12")),
    ("zones", zone_with(speed_threshold=True)),
    ("zones", zone_with(corners=[[0.1, 0.2, 0.3]])), ("zones", zone_with(corners=[[0.1]])),
    ("zones", zone_with(corners=[[0.1, "0.2"]])), ("zones", zone_with(corners=[[0.1, None]])),
    ("zones", zone_with(corners=[0.1, 0.2])), ("zones", zone_with(corners=[{"x": 1, "y": 2}])),
    ("zones", zone_with(distances=["5"])), ("zones", zone_with(distances=[None])),
    ("zones", zone_with(objects=[3])), ("zones", zone_with(objects=["car", None])),
    ("zones", zone_with(filters=[])), ("zones", zone_with(filters={"car": []})),
    ("zones", zone_with(filters={"car": {"min_area": "1"}})), ("zones", zone_with(filters={"car": {"min_area": None}})),
    ("zones", ["zone_far"]), ("zones", [None]), ("zones", [[]]), ("zones", {"zone_far": ZONE}),
    # a wrong type in the masks and their parts
    ("masks", []), ("masks", "none"), ("masks", {"motion": MASK, "objects": [], "object_filters": {}}),
    ("masks", {"motion": [], "objects": None, "object_filters": {}}),
    ("masks", {"motion": [], "objects": [], "object_filters": []}),
    ("masks", {"motion": [], "objects": [], "object_filters": {"car": MASK}}),
    ("masks", {"motion": [], "objects": [], "object_filters": {"car": [1]}}),
    ("masks", {"motion": ["m1"], "objects": [], "object_filters": {}}),
    ("masks", {"motion": [{**MASK, "enabled": "yes"}], "objects": [], "object_filters": {}}),
    ("masks", {"motion": [{**MASK, "enabled": None}], "objects": [], "object_filters": {}}),
    ("masks", {"motion": [{**MASK, "corners": "0,0,1,1"}], "objects": [], "object_filters": {}}),
    ("masks", {"motion": [{**MASK, "corners": [[0, 1, 2]]}], "objects": [], "object_filters": {}}),
    ("masks", {"motion": [{**MASK, "corners": [[0, "1"]]}], "objects": [], "object_filters": {}}),
    ("masks", {"motion": [], "objects": [], "object_filters": {"car": [{**MASK, "corners": None}]}}),
    # a wrong type in thresholds and filter sets
    ("thresholds", []), ("thresholds", {"car": []}), ("thresholds", {"car": None}), ("thresholds", {"car": "x"}),
    *[("thresholds", {"car": {"min_area": value}}) for value in BAD_NUMBERS],
    *[("zones", zone_with(filters={"car": {"threshold": value}})) for value in BAD_NUMBERS],
], ids=lambda value: None)
def test_validate_setup_refuses_what_is_wrong_inside(fact, value):
    """Anything wrong inside zones, masks, or thresholds is refused by the fact's name, and no further."""
    passed, refused = validate_setup(with_camera(**{fact: value}))["result"]
    assert passed is None
    assert refused["statusCode"] == 400 and refused["payload"] == bad_request(f"cameras.{fact}")


@needs_node
@pytest.mark.parametrize("fact, value", [
    ("zones", []), ("zones", zone_with(corners=[], distances=[], objects=[], filters={}, inertia=None,
                                       loitering_time=None, speed_threshold=None)),
    ("zones", zone_with(corners=[[-0.1, 1.2], [0, 0], [1, 1]], speed_threshold=0, inertia=0)),
    ("masks", {}), ("masks", {"motion": [], "objects": [], "object_filters": {}}),
    ("masks", {"motion": [{"enabled": False, "corners": []}], "objects": [], "object_filters": {"car": []}}),
    ("thresholds", {}), ("thresholds", {"car": {}}), ("thresholds", {"car": {"min_area": 0, "threshold": -1.5}}),
])
def test_validate_setup_accepts_the_empty_and_odd_but_well_formed(fact, value):
    passed, refused = validate_setup(with_camera(**{fact: value}))["result"]
    assert refused is None and passed["setup"]["cameras"]["cam_a"][fact] == value


@needs_node
@pytest.mark.parametrize("fact, build", [("zones", lambda number: zone_with(speed_threshold=number)),
                                         ("zones", lambda number: zone_with(distances=[number])),
                                         ("zones", lambda number: zone_with(corners=[[number, 0]])),
                                         ("masks", lambda number: {"motion": [{**MASK, "corners": [[0, number]]}],
                                                                   "objects": [], "object_filters": {}}),
                                         ("thresholds", lambda number: {"car": {"min_area": number}})])
def test_validate_setup_refuses_a_number_that_is_not_finite(fact, build):
    """JSON has no NaN or infinity, but a body with 400 digits parses to one in JavaScript, so each place that takes a
    number refuses it."""
    for number in (10**400, -(10**400)):
        passed, refused = validate_setup(with_camera(**{fact: build(number)}))["result"]
        assert passed is None and refused["payload"] == bad_request(f"cameras.{fact}")


@needs_node
def test_validate_setup_refuses_more_than_32_cameras():
    body = {**GOOD_SETUP, "cameras": {f"c{n}": GOOD_SETUP["cameras"]["cam_a"] for n in range(33)}}
    passed, refused = validate_setup(body)["result"]
    assert passed is None and refused["payload"] == bad_request("cameras")


# The setup engine: after the validator and two reads of the open rows, it compares the snapshot with the open
# rows and writes only what differs.

SETUP_JSON = {"labels_available", "labels_tracked", "thresholds", "zones", "masks"}
SETUP_DEVICE_COLUMNS = ["id", "started", "ended", *[
    fact for name in DEVICE_FACTS for fact in ([name, "schema_version"] if name == "tm_commit" else [name])]]
SETUP_CAMERA_COLUMNS = ["id", "started", "ended", "camera", *CAMERA_FACTS]
SETUP_ZONE = {"key": "zone_capture", "enabled": True, "corners": [[0.1, 0.2], [0.9, 0.2], [0.9, 0.8]],
              "distances": [4.5, 4.5], "inertia": 3, "loitering_time": 0, "speed_threshold": 3.0,
              "objects": ["car", "person"], "filters": {}}
SETUP_SNAPSHOT = {
    "complete": True,
    "device": {**dict.fromkeys(DEVICE_FACTS), "tm_version": "0.8.0", "frigate_version": "0.16.2",
               "model_sha256": "aa" * 32, "model_kind": "local", "model_width": 320, "model_height": 320,
               "labels_available": ["car", "person"]},
    "cameras": {"cam_a": {**dict.fromkeys(CAMERA_FACTS), "detect_width": 1536, "detect_height": 864,
                          "detect_fps": 5, "stationary_threshold": 10, "labels_tracked": ["car", "person"],
                          "thresholds": {"person": {"min_area": 100}, "car": {"min_area": 50}},
                          "zones": [SETUP_ZONE], "masks": {"motion": [], "objects": [], "object_filters": {}}}},
}


def canon(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def setup_row(facts, columns, row_id, started=100, **more):
    """An open row as SELECT * returns it: the JSON facts as canonical text."""
    row = dict.fromkeys(columns)
    row.update({column: canon(value) if column in SETUP_JSON and value is not None and not isinstance(value, str)
                else value
                for column, value in {**facts, **more}.items()})
    return {**row, "id": row_id, "started": started}


def open_device(schema=7, started=100, row_id="100-aaaaaaaa-sd", **changes):
    facts = {**SETUP_SNAPSHOT["device"], "schema_version": schema, **changes}
    return setup_row(facts, SETUP_DEVICE_COLUMNS, row_id, started)


def open_camera(key="cam_a", started=100, row_id="100-bbbbbbbb-sc", **changes):
    facts = {**SETUP_SNAPSHOT["cameras"]["cam_a"], **changes}
    return setup_row(facts, SETUP_CAMERA_COLUMNS, row_id, started, camera=key)


class SetupRun:
    """One run of the setup engine: its five outputs as lists of messages, the sixth (the upload's, or None), the
    global and flow context, and the log."""

    def __init__(self, out, before, after):
        [step] = out["results"]
        (self.close_device, self.insert_device, self.close_camera, self.insert_camera, self.answers, upload) = (
            [] if output is None else output if isinstance(output, list) else [output] for output in step["result"])
        self.upload = upload[0] if upload else None
        self.global_context, self.flow_context, self.logged = out["global"], out["flow"], step["logged"]
        self.before, self.after = before, after

    @property
    def answer(self):
        [message] = self.answers
        return message

    def written(self):
        return self.close_device + self.insert_device + self.close_camera + self.insert_camera

    def in_time(self, value):
        return isinstance(value, int) and self.before <= value <= self.after


def setup_engine(setup, devices=(), cameras=(), context=None, flow=None):
    before = int(time.time() * 1000)
    msg = {"req": {"headers": {}}, "res": {}, "setup": setup, "openDevice": list(devices),
           "openCameras": list(cameras)}
    node = named(json.loads(FLOWS.read_text()), "setup engine")
    out = run_functions([(node, msg)], context=SETUP_CONTEXT if context is None else context, flow=flow)
    return SetupRun(out, before, int(time.time() * 1000) + 1)


# The sixth output hands setup rows to the ThingsBoard upload: each row that opened or closed, and every open row
# after a start, when the upload is turned on or its server changes, and once a day.

UPLOAD_URL = "https://tb.example.org"
SETUP_KEPT_ON_THE_UNIT = {"model_title", "model_file", "profile"}
UPLOAD_ON = {"enabled": True, "url": UPLOAD_URL}
DAY_MS = 86_400_000


def with_upload(thingsboard=UPLOAD_ON):
    config = dict(SETUP_CONTEXT["config"])
    if thingsboard is not None:
        config["thingsboard"] = thingsboard
    return {**SETUP_CONTEXT, "config": config}


def sent_columns(columns):
    return [column for column in columns if column not in SETUP_KEPT_ON_THE_UNIT]


def current_flow():
    return {"setup_sent": {"to": UPLOAD_URL, "at": int(time.time() * 1000) - 1000, "captured": ["cam_a"]}}


def open_cam_b():
    return open_camera("cam_b", row_id="1-cccccccc-sc")


def ids(rows):
    return [row["id"] for row in rows]


@needs_node
def test_setup_engine_sends_each_opened_and_closed_row():
    run = setup_engine(SETUP_SNAPSHOT, [open_device(frigate_version="0.15.0")], [open_camera()],
                       context=with_upload(), flow=current_flow())
    assert run.in_time(run.upload["payload"]["ts"]) and set(run.upload) == {"payload"}
    assert set(run.upload["payload"]) == {"ts", "device", "cameras"}
    closed, opened = run.upload["payload"]["device"]
    assert run.upload["payload"]["cameras"] == []
    assert closed["id"] == "100-aaaaaaaa-sd" and run.in_time(closed["ended"]) and closed["frigate_version"] == "0.15.0"
    assert opened["id"] == run.insert_device[0]["params"]["$id"] and opened["ended"] is None
    assert opened["frigate_version"] == "0.16.2"
    for row in (closed, opened):
        assert list(row) == sent_columns(SETUP_DEVICE_COLUMNS)
        assert row["labels_available"] == ["car", "person"] and row["schema_version"] == 7
    # the changes alone went out: the open rows weren't due, so the time of the last full send stays
    assert run.flow_context["setup_sent"]["to"] == UPLOAD_URL and run.flow_context["setup_sent"]["at"] < run.before


@needs_node
@pytest.mark.parametrize("snapshot", [SETUP_SNAPSHOT, {"complete": False}], ids=["unchanged", "incomplete"])
def test_setup_engine_sends_nothing_when_nothing_changed_and_nothing_is_due(snapshot):
    flow = current_flow()
    run = setup_engine(snapshot, [open_device()], [open_camera()], context=with_upload(), flow=flow)
    assert run.upload is None and run.flow_context == flow


@needs_node
@pytest.mark.parametrize("sent", [
    None, lambda now: {"to": "https://other.example.org", "at": now - 1000, "captured": ["cam_a"]},
    lambda now: {"to": UPLOAD_URL, "at": now - DAY_MS, "captured": ["cam_a"]},
    lambda now: {"to": UPLOAD_URL, "at": now + 60_000, "captured": ["cam_a"]},
    lambda now: {"to": UPLOAD_URL, "at": "yesterday", "captured": ["cam_a"]}, "text",
], ids=["absent", "another-server", "a-day-ago", "in-the-future", "not-a-number", "not-a-mapping"])
def test_setup_engine_sends_the_open_rows_when_they_are_due(sent):
    now = int(time.time() * 1000)
    flow = {} if sent is None else {"setup_sent": sent(now) if callable(sent) else sent}
    run = setup_engine(SETUP_SNAPSHOT, [open_device()], [open_camera(), open_cam_b()], context=with_upload(), flow=flow)
    payload = run.upload["payload"]
    assert run.in_time(payload["ts"]) and run.written() == []
    assert ids(payload["device"]) == ["100-aaaaaaaa-sd"]
    assert sorted(row["camera"] for row in payload["cameras"]) == ["cam_a", "cam_b"]
    assert all(row["ended"] is None for row in payload["device"] + payload["cameras"])
    assert list(payload["cameras"][0]) == sent_columns(SETUP_CAMERA_COLUMNS)
    assert set(run.flow_context["setup_sent"]) == {"to", "at", "captured"}
    assert run.flow_context["setup_sent"]["to"] == UPLOAD_URL and run.flow_context["setup_sent"]["captured"] == ["cam_a"]
    assert run.in_time(run.flow_context["setup_sent"]["at"])


@needs_node
def test_setup_engine_sends_each_row_once_when_due_and_changed():
    run = setup_engine(SETUP_SNAPSHOT, [open_device()], [open_camera(zones=[]), open_cam_b()], context=with_upload())
    payload = run.upload["payload"]
    cameras = payload["cameras"]
    assert sorted((row["camera"], row["ended"] is None) for row in cameras) == [
        ("cam_a", False), ("cam_a", True), ("cam_b", True)]
    [closed] = [row for row in cameras if row["ended"] is not None]
    [opened] = [row for row in cameras if row["camera"] == "cam_a" and row["ended"] is None]
    assert run.in_time(closed["ended"]) and closed["zones"] == [] and opened["zones"] == [SETUP_ZONE]
    assert ids(payload["device"]) == ["100-aaaaaaaa-sd"]
    every = ids(payload["device"]) + ids(cameras)
    assert len(every) == len(set(every)) == 4
    assert run.in_time(run.flow_context["setup_sent"]["at"])


OFF_ZONE = {**SETUP_ZONE, "key": "1420_oak_st", "enabled": False}


@needs_node
def test_setup_engine_sends_each_device_row_once_when_due_and_changed():
    run = setup_engine(SETUP_SNAPSHOT, [open_device(frigate_version="0.15.0")], [open_camera(), open_cam_b()],
                       context=with_upload())
    devices = run.upload["payload"]["device"]
    assert sorted(row["ended"] is None for row in devices) == [False, True]
    assert len(ids(devices)) == len(set(ids(devices))) == 2 and "100-aaaaaaaa-sd" in ids(devices)
    assert [row["ended"] is None for row in devices if row["id"] == "100-aaaaaaaa-sd"] == [False]


@needs_node
def test_setup_engine_sends_each_id_once_with_older_rows_and_a_camera_gone_when_due():
    older_device = open_device(started=50, row_id="50-aaaaaaaa-sd")
    older_camera = open_camera(started=50, row_id="50-bbbbbbbb-sc")
    run = setup_engine(SETUP_SNAPSHOT, [open_device(), older_device],
                       [open_camera(), older_camera, open_camera("cam_gone", row_id="1-dddddddd-sc")],
                       context=with_upload())
    payload = run.upload["payload"]
    assert sorted(ids(payload["device"])) == ["100-aaaaaaaa-sd", "50-aaaaaaaa-sd"]
    assert sorted(ids(payload["cameras"])) == sorted(["100-bbbbbbbb-sc", "50-bbbbbbbb-sc", "1-dddddddd-sc"])
    ended = {row["id"]: row["ended"] is not None for row in payload["device"] + payload["cameras"]}
    assert ended == {"100-aaaaaaaa-sd": False, "50-aaaaaaaa-sd": True, "100-bbbbbbbb-sc": False,
                     "50-bbbbbbbb-sc": True, "1-dddddddd-sc": True}


@needs_node
def test_setup_engine_sends_only_the_zones_that_are_on():
    snapshot = {**SETUP_SNAPSHOT, "cameras": {"cam_a": {**SETUP_SNAPSHOT["cameras"]["cam_a"],
                                                        "zones": [SETUP_ZONE, OFF_ZONE]}}}
    run = setup_engine(snapshot, [open_device()], [], context=with_upload(), flow=current_flow())
    # the unit saves every zone; the upload carries the ones that are on
    assert "1420_oak_st" in run.insert_camera[0]["params"]["$zones"]
    [row] = run.upload["payload"]["cameras"]
    assert row["zones"] == [SETUP_ZONE]
    assert "1420_oak_st" not in json.dumps(run.upload)


@needs_node
def test_setup_engine_sends_a_zone_once_it_is_turned_on():
    on = {**OFF_ZONE, "enabled": True}
    snapshot = {**SETUP_SNAPSHOT, "cameras": {"cam_a": {**SETUP_SNAPSHOT["cameras"]["cam_a"],
                                                        "zones": [SETUP_ZONE, on]}}}
    run = setup_engine(snapshot, [open_device()], [open_camera(zones=[SETUP_ZONE, OFF_ZONE])],
                       context=with_upload(), flow=current_flow())
    closed, opened = run.upload["payload"]["cameras"]
    assert closed["ended"] is not None and closed["zones"] == [SETUP_ZONE]
    assert opened["ended"] is None and opened["zones"] == [SETUP_ZONE, on]


@needs_node
def test_setup_engine_leaves_out_the_zones_of_a_camera_that_is_not_captured():
    snapshot = {**SETUP_SNAPSHOT, "cameras": {}}
    run = setup_engine(snapshot, [open_device()], [open_cam_b(), open_camera("cam_gone", row_id="1-dddddddd-sc")],
                       context=with_upload())
    by_camera = {row["camera"]: row for row in run.upload["payload"]["cameras"]}
    assert set(by_camera) == {"cam_b", "cam_gone"}
    assert by_camera["cam_b"]["zones"] is None and by_camera["cam_b"]["ended"] is None
    assert by_camera["cam_b"]["detect_width"] == 1536 and by_camera["cam_b"]["labels_tracked"] == ["car", "person"]
    assert by_camera["cam_gone"]["zones"] is None and by_camera["cam_gone"]["ended"] is not None
    assert "zone_capture" not in json.dumps(run.upload)
    # the row on the unit keeps its zones: nothing was written
    assert run.written() == [{"params": {"$ended": run.written()[0]["params"]["$ended"], "$id": "1-dddddddd-sc"}}]


@needs_node
@pytest.mark.parametrize("sensors", [{"cameras": "text"}, {"cameras": ["cam_a"]}, {}, None],
                         ids=["text", "list", "no-cameras", "no-sensors"])
def test_setup_engine_leaves_out_every_zone_without_a_cameras_mapping(sensors):
    config = {key: value for key, value in with_upload()["config"].items() if key != "sensors"}
    if sensors is not None:
        config["sensors"] = sensors
    run = setup_engine(SETUP_SNAPSHOT, [open_device()], [open_camera(), open_cam_b()],
                       context={**SETUP_CONTEXT, "config": config})
    cameras = run.upload["payload"]["cameras"]
    assert sorted(row["camera"] for row in cameras) == ["cam_a", "cam_b"]
    assert all(row["zones"] is None for row in cameras)
    assert "zone_capture" not in json.dumps(run.upload) and run.flow_context["setup_sent"]["captured"] == []


@needs_node
@pytest.mark.parametrize("captured", [[], ["cam_a", "cam_b"], MISSING, "cam_a"],
                         ids=["none", "another-camera-too", "absent", "text"])
def test_setup_engine_sends_the_open_rows_again_when_the_captured_cameras_change(captured):
    mark = {"to": UPLOAD_URL, "at": int(time.time() * 1000) - 1000}
    if captured is not MISSING:
        mark["captured"] = captured
    run = setup_engine(SETUP_SNAPSHOT, [open_device()], [open_camera(), open_cam_b()], context=with_upload(),
                       flow={"setup_sent": mark})
    payload = run.upload["payload"]
    assert run.written() == [] and ids(payload["device"]) == ["100-aaaaaaaa-sd"]
    assert sorted(row["camera"] for row in payload["cameras"]) == ["cam_a", "cam_b"]
    assert run.flow_context["setup_sent"]["captured"] == ["cam_a"]
    assert run.flow_context["setup_sent"]["to"] == UPLOAD_URL and run.in_time(run.flow_context["setup_sent"]["at"])


@needs_node
def test_setup_engine_waits_for_a_complete_snapshot_to_send_the_open_rows():
    run = setup_engine({"complete": False}, [open_device()], [open_camera("cam_gone", row_id="1-dddddddd-sc")],
                       context=with_upload())
    payload = run.upload["payload"]
    assert payload["device"] == [] and ids(payload["cameras"]) == ["1-dddddddd-sc"]
    assert run.in_time(payload["cameras"][0]["ended"])
    assert "setup_sent" not in run.flow_context


@needs_node
@pytest.mark.parametrize("thingsboard", [{"enabled": False, "url": UPLOAD_URL}, None, {"enabled": True},
                                         {"enabled": True, "url": ""}, {"enabled": "true", "url": UPLOAD_URL}],
                         ids=["off", "no-block", "no-url", "empty-url", "enabled-not-true"])
def test_setup_engine_sends_nothing_while_the_upload_is_off(thingsboard):
    run = setup_engine(SETUP_SNAPSHOT, [open_device(frigate_version="0.15.0")], [open_camera()],
                       context=with_upload(thingsboard), flow=current_flow())
    assert run.upload is None and len(run.written()) == 2 and "setup_sent" not in run.flow_context
    turned_on = setup_engine(SETUP_SNAPSHOT, [open_device()], [open_camera(), open_cam_b()], context=with_upload(),
                             flow=run.flow_context)
    payload = turned_on.upload["payload"]
    assert len(payload["device"]) == 1 and len(payload["cameras"]) == 2


@needs_node
def test_setup_engine_never_sends_a_kept_name():
    kept = {"model_title": "12 Oak St bikes", "model_file": "oak_st.tflite"}
    snapshot = {**SETUP_SNAPSHOT, "device": {**SETUP_SNAPSHOT["device"], **kept},
                "cameras": {"cam_a": {**SETUP_SNAPSHOT["cameras"]["cam_a"], "profile": "1420_oak_st"}}}
    run = setup_engine(snapshot, [open_device(frigate_version="0.15.0", **kept)],
                       [open_camera(profile="1420_oak_st", detect_fps=6)], context=with_upload())
    payload = run.upload["payload"]
    assert len(payload["device"]) == 2 and len(payload["cameras"]) == 2
    # the rows the unit saves do carry the names: the engine leaves them out of what it hands on
    assert run.insert_device[0]["params"]["$model_title"] == "12 Oak St bikes"
    text = json.dumps(run.upload)
    for name in ("12 Oak St bikes", "oak_st.tflite", "1420_oak_st", *SETUP_KEPT_ON_THE_UNIT):
        assert name not in text


@needs_node
def test_setup_engine_sends_a_json_fact_it_cannot_read_as_null():
    run = setup_engine(SETUP_SNAPSHOT, [open_device(labels_available="{not json")], [open_camera()],
                       context=with_upload(), flow=current_flow())
    closed, opened = run.upload["payload"]["device"]
    assert closed["labels_available"] is None and opened["labels_available"] == ["car", "person"]


def test_setup_rows_reach_the_upload_through_the_telemetry_group():
    flows = json.loads(FLOWS.read_text())
    by_id = {node["id"]: node for node in flows}
    engine, out = named(flows, "setup engine"), named(flows, "setup rows")
    link_in, fmt = named(flows, "setup rows link in"), named(flows, "format setup telemetry")
    radar_out = named(flows, "radar setup rows")
    assert engine["wires"][5] == [out["id"]] and out["links"] == [link_in["id"]]
    assert link_in["links"] == [out["id"], radar_out["id"]] and radar_out["links"] == [link_in["id"]]
    assert (radar_out["type"], radar_out["z"], radar_out["g"]) == ("link out", tab_id(flows, "capture-radar"),
                                                                   RADAR_INFO_GROUP)
    assert (out["type"], out["z"]) == ("link out", engine["z"])
    assert (link_in["type"], link_in["z"], fmt["z"]) == ("link in", tab_id(flows, "thingsboard"), link_in["z"])
    assert link_in["wires"] == [[fmt["id"]]] and fmt["wires"] == [["8c521232f464d27a"]]
    group = by_id[fmt["g"]]
    assert (group["name"], group["g"], link_in["g"]) == ("setup", "2f27e270200485b9", group["id"])
    assert by_id[group["g"]]["name"] == "thingsboard telemetry" and group["id"] in by_id[group["g"]]["nodes"]
    assert sorted(group["nodes"]) == sorted([link_in["id"], fmt["id"]])
    assert out["id"] in by_id[engine["g"]]["nodes"]


@needs_node
def test_format_setup_telemetry():
    payload = {"ts": 1795000000000, "device": [{"id": "1-aaaaaaaa-sd", "ended": None}],
               "cameras": [{"id": "1-bbbbbbbb-sc", "camera": "cam_a", "ended": 5}]}
    [step] = run_functions([(named(json.loads(FLOWS.read_text()), "format setup telemetry"), {"payload": payload})])[
        "results"]
    assert step["result"] == {"payload": {"ts": 1795000000000, "values": {"setup": {
        "device": payload["device"], "cameras": payload["cameras"]}}}}
    # a message from the radar engine has only the radars: no key for the lists it doesn't carry
    radars = {"ts": 1795000000000, "radars": [{"id": "1-cccccccc-sr", "radar": "TM_RADAR_SERIAL_PORT_00", "ended": None}]}
    [step] = run_functions([(named(json.loads(FLOWS.read_text()), "format setup telemetry"), {"payload": radars})])[
        "results"]
    assert step["result"] == {"payload": {"ts": 1795000000000, "values": {"setup": {"radars": radars["radars"]}}}}


# Prepared sqlite nodes with nothing to bind: an upstream function sets msg.params = {} for them ("tm-internal: usage
# params"). Anywhere else a statement with no parameter is fixed, because a prepared node refuses a message without
# msg.params.
PREPARED_WITHOUT_PARAMETERS = {"dce8e3e7d11d02ac", "6693bfc865cc8fa5"}  # survey usage, event span


def test_prepared_sqlite_nodes_bind_something_and_fixed_ones_do_not():
    flows = json.loads(FLOWS.read_text())
    bad = []
    for node in flows:
        if node["type"] != "sqlite" or node.get("sqlquery") not in ("prepared", "fixed"):
            continue
        binds = re.search(r"\$\w+", node.get("sql", "")) is not None
        if node["sqlquery"] == "prepared" and not binds and node["id"] not in PREPARED_WITHOUT_PARAMETERS:
            bad.append((node["id"], node.get("name"), "prepared, no parameter"))
        if node["sqlquery"] == "fixed" and binds:
            bad.append((node["id"], node.get("name"), "fixed, binds a parameter"))
    assert bad == []


def test_setup_chain_is_wired():
    flows, by_id, endpoints = tm_internal_endpoints()
    [[check_id]] = endpoints["/tm-internal/setup"]["wires"]
    [[validate_id], _] = by_id[check_id]["wires"]
    [[read_device]] = by_id[validate_id]["wires"][:1]
    expected = [("read open setup_device", "SELECT * FROM setup_device WHERE ended IS NULL ORDER BY started DESC, "
                                           "id DESC", "openDevice"),
                ("read open setup_camera", "SELECT * FROM setup_camera WHERE ended IS NULL ORDER BY started DESC, "
                                           "id DESC", "openCameras")]
    node_id = read_device
    for name, sql, target in expected:
        query = by_id[node_id]
        assert (query["type"], query["name"], query["sqlquery"], query["mydb"]) == ("sqlite", name, "fixed", TMDB)
        assert sql_text(query) == sql
        [[change_id]] = query["wires"]
        change = by_id[change_id]
        assert change["type"] == "change"
        assert [(rule["t"], rule["p"], rule["pt"], rule["to"], rule["tot"]) for rule in change["rules"]] == [
            ("set", target, "msg", "payload", "msg")]
        [[node_id]] = change["wires"]
    engine = by_id[node_id]
    assert (engine["type"], engine["name"], engine["outputs"]) == ("function", "setup engine", 6)
    names = ["close setup_device", "insert setup_device", "close setup_camera", "insert setup_camera"]
    for output, name in zip(engine["wires"][:4], names):
        [target] = output
        assert (by_id[target]["type"], by_id[target]["name"], by_id[target]["sqlquery"]) == ("sqlite", name, "prepared")
        assert by_id[target]["mydb"] == TMDB and by_id[target]["wires"] == [[]]
    [answer] = engine["wires"][4]
    assert (by_id[answer]["type"], by_id[answer]["statusCode"]) == ("http response", "")
    [rows] = engine["wires"][5]
    assert (by_id[rows]["type"], by_id[rows]["name"], by_id[rows]["g"]) == ("link out", "setup rows", engine["g"])


@needs_node
def test_setup_engine_starts_rows_on_an_empty_database():
    run = setup_engine(SETUP_SNAPSHOT)
    [device], [camera] = run.insert_device, run.insert_camera
    assert run.close_device == [] and run.close_camera == []
    assert set(device) == {"params"} and set(camera) == {"params"}
    assert set(device["params"]) == {"$" + column for column in SETUP_DEVICE_COLUMNS if column != "ended"}
    assert set(camera["params"]) == {"$" + column for column in SETUP_CAMERA_COLUMNS if column != "ended"}
    d, c = device["params"], camera["params"]
    assert run.in_time(d["$started"]) and run.in_time(c["$started"]) and d["$started"] == c["$started"]
    assert re.fullmatch(r"\d{13}-[0-9a-f]{8}-sd", d["$id"]) and re.fullmatch(r"\d{13}-[0-9a-f]{8}-sc", c["$id"])
    assert d["$schema_version"] == 7 and c["$camera"] == "cam_a"
    assert (d["$tm_version"], d["$model_width"], c["$detect_fps"], c["$lens_hfov"]) == ("0.8.0", 320, 5, None)
    assert d["$labels_available"] == '["car","person"]'
    assert c["$thresholds"] == '{"car":{"min_area":50},"person":{"min_area":100}}'
    assert c["$zones"] == canon([{**SETUP_ZONE, "speed_threshold": 3}])
    assert c["$masks"] == '{"motion":[],"object_filters":{},"objects":[]}'
    assert all(isinstance(c["$" + name], str) for name in SETUP_JSON - {"labels_available"})
    assert run.answer["statusCode"] == 200 and run.answer["payload"] == {"changed": 2, "cameras": ["cam_a"]}
    assert set(run.answer) >= {"req", "res"} and "setup" not in run.answer


@needs_node
def test_setup_engine_changes_nothing_when_nothing_differs():
    run = setup_engine(SETUP_SNAPSHOT, [open_device()], [open_camera()])
    assert run.written() == [] and run.answer["payload"] == {"changed": 0, "cameras": []} and run.answer["statusCode"] == 200


@needs_node
def test_setup_engine_ignores_order_and_number_form():
    zones = '[{"speed_threshold": 3, "objects": ["car","person"], "key": "zone_capture", "inertia": 3, ' \
            '"filters": {}, "enabled": true, "distances": [4.5,4.5], "loitering_time": 0, ' \
            '"corners": [[0.1, 0.2], [0.9, 0.2], [0.9, 0.8]]}]'
    thresholds = '{"person": {"min_area": 100}, "car": {"min_area": 50}}'
    run = setup_engine(SETUP_SNAPSHOT, [open_device()], [open_camera(zones=zones, thresholds=thresholds)])
    assert run.written() == [] and run.answer["payload"] == {"changed": 0, "cameras": []}
    assert SETUP_ZONE["speed_threshold"] == 3.0 and '"speed_threshold": 3,' in zones


@needs_node
def test_setup_engine_treats_null_and_a_missing_value_alike_and_writes_null_as_sql_null():
    snapshot = {**SETUP_SNAPSHOT, "cameras": {"cam_a": {**SETUP_SNAPSHOT["cameras"]["cam_a"], "zones": None}}}
    row = open_camera(zones=None)
    del row["lens_hfov"]
    assert setup_engine(snapshot, [open_device()], [row]).written() == []
    fresh = setup_engine(snapshot)
    params = fresh.insert_camera[0]["params"]
    assert params["$zones"] is None and params["$profile"] is None and params["$lens_hfov"] is None


@needs_node
@pytest.mark.parametrize("which, change, schema", [
    ("device", {"device": {"model_sha256": "bb" * 32}}, 7),
    ("device", {}, 8),
    ("camera", {"cameras": {"cam_a": {"zones": [{**SETUP_ZONE, "inertia": 4}]}}}, 7),
], ids=["a device fact", "the schema version", "a camera fact"])
def test_setup_engine_closes_and_opens_when_a_fact_differs(which, change, schema):
    snapshot = {**SETUP_SNAPSHOT, "device": {**SETUP_SNAPSHOT["device"], **change.get("device", {})},
                "cameras": {"cam_a": {**SETUP_SNAPSHOT["cameras"]["cam_a"],
                             **change.get("cameras", {}).get("cam_a", {})}}}
    context = {**SETUP_CONTEXT, "tm_status": {"schema_version": schema}}
    run = setup_engine(snapshot, [open_device()], [open_camera()], context=context)
    if which == "device":
        closed, opened, untouched = run.close_device, run.insert_device, (run.close_camera, run.insert_camera)
        old_id = "100-aaaaaaaa-sd"
    else:
        closed, opened, untouched = run.close_camera, run.insert_camera, (run.close_device, run.insert_device)
        old_id = "100-bbbbbbbb-sc"
    assert untouched == ([], [])
    [close], [insert] = closed, opened
    assert close["params"]["$id"] == old_id and set(close["params"]) == {"$ended", "$id"} and set(close) == {"params"}
    assert run.in_time(close["params"]["$ended"]) and close["params"]["$ended"] == insert["params"]["$started"]
    assert insert["params"]["$id"] != old_id and run.answer["payload"] == {"changed": 1, "cameras": ["cam_a"] if which == "camera" else []}


@needs_node
def test_setup_engine_leaves_everything_alone_for_an_incomplete_snapshot():
    run = setup_engine({"complete": False}, [open_device()], [open_camera()])
    assert run.written() == [] and run.answer["statusCode"] == 200 and run.answer["payload"] == {"changed": 0, "cameras": []}


@needs_node
def test_setup_engine_keeps_the_row_of_a_camera_the_snapshot_leaves_out():
    run = setup_engine(SETUP_SNAPSHOT, [open_device()], [open_camera(), open_camera("cam_b", row_id="1-cccccccc-sc")])
    assert run.written() == [] and run.answer["payload"] == {"changed": 0, "cameras": []}


@needs_node
@pytest.mark.parametrize("setup", [{"complete": False}, SETUP_SNAPSHOT], ids=["incomplete", "complete"])
def test_setup_engine_ends_the_row_of_a_camera_that_left_the_config(setup):
    gone = open_camera("cam_gone", row_id="1-dddddddd-sc")
    run = setup_engine(setup, [open_device()], [open_camera(), gone])
    assert run.close_device == [] and run.insert_device == [] and run.insert_camera == []
    [close] = run.close_camera
    assert close["params"]["$id"] == "1-dddddddd-sc" and run.in_time(close["params"]["$ended"])
    assert run.answer["payload"] == {"changed": 0, "cameras": []}


@needs_node
@pytest.mark.parametrize("context", [{"tm_status": {"schema_version": 7}},
                                     {"config": {"sensors": {"cameras": ["cam_a"]}}, "tm_status": {"schema_version": 7}},
                                     {"config": {"sensors": {"cameras": None}}, "tm_status": {"schema_version": 7}},
                                     {"config": {}, "tm_status": {"schema_version": 7}}],
                         ids=["no config", "a list", "null", "no sensors"])
def test_setup_engine_ends_no_row_without_a_cameras_mapping(context):
    run = setup_engine({"complete": False}, [open_device()], [open_camera("cam_gone", row_id="1-dddddddd-sc")],
                       context=context)
    assert run.written() == []


@needs_node
def test_setup_engine_closes_the_older_of_two_open_rows():
    older_device, newer_device = open_device(started=50, row_id="50-aaaaaaaa-sd"), open_device()
    older_camera, newer_camera = open_camera(started=50, row_id="50-bbbbbbbb-sc"), open_camera()
    for devices, cameras in [([older_device, newer_device], [older_camera, newer_camera]),
                             ([newer_device, older_device], [newer_camera, older_camera])]:
        run = setup_engine(SETUP_SNAPSHOT, devices, cameras)
        assert [m["params"]["$id"] for m in run.close_device] == ["50-aaaaaaaa-sd"]
        assert [m["params"]["$id"] for m in run.close_camera] == ["50-bbbbbbbb-sc"]
        assert run.insert_device == [] and run.insert_camera == [] and run.answer["payload"] == {"changed": 0, "cameras": []}
    # the newer row is the one compared: it differs, so it closes too and a row opens
    differs = {**SETUP_SNAPSHOT, "device": {**SETUP_SNAPSHOT["device"], "model_height": 240}}
    run = setup_engine(differs, [older_device, newer_device], [])
    assert sorted(m["params"]["$id"] for m in run.close_device) == ["100-aaaaaaaa-sd", "50-aaaaaaaa-sd"]
    assert len(run.insert_device) == 1


# The answer names the cameras whose row opened, so the control app can take a reference picture of each.
@needs_node
def test_setup_engine_answers_the_cameras_whose_row_opened():
    other = {**SETUP_SNAPSHOT["cameras"]["cam_a"], "detect_fps": 10}
    snapshot = {**SETUP_SNAPSHOT, "cameras": {"cam_a": SETUP_SNAPSHOT["cameras"]["cam_a"], "cam_b": other}}
    run = setup_engine(snapshot, [open_device()], [open_camera(), open_cam_b()])
    assert run.answer["payload"] == {"changed": 1, "cameras": ["cam_b"]}
    assert [m["params"]["$camera"] for m in run.insert_camera] == ["cam_b"]


@needs_node
def test_setup_engine_answers_every_camera_on_an_empty_database():
    cameras = SETUP_SNAPSHOT["cameras"]["cam_a"]
    snapshot = {**SETUP_SNAPSHOT, "cameras": {"cam_b": cameras, "cam_a": cameras}}
    run = setup_engine(snapshot)
    assert run.answer["payload"] == {"changed": 3, "cameras": ["cam_a", "cam_b"]}


@needs_node
def test_setup_engine_answers_no_camera_for_a_device_row():
    run = setup_engine(SETUP_SNAPSHOT, [open_device(frigate_version="0.15.0")], [open_camera()])
    assert run.answer["payload"] == {"changed": 1, "cameras": []}


@needs_node
def test_setup_engine_answers_no_camera_for_a_row_that_only_closed():
    run = setup_engine(SETUP_SNAPSHOT, [open_device()], [open_camera(), open_camera("cam_gone", row_id="1-dddddddd-sc")])
    assert len(run.close_camera) == 1 and run.answer["payload"] == {"changed": 0, "cameras": []}


@needs_node
def test_setup_engine_answers_no_camera_for_an_incomplete_snapshot():
    run = setup_engine({"complete": False}, [], [])
    assert run.answer["payload"] == {"changed": 0, "cameras": []}


@needs_node
def test_the_setup_answer_holds_two_keys():
    run = setup_engine(SETUP_SNAPSHOT, [open_device()], [open_camera(zones=[])], context=with_upload())
    assert set(run.answer["payload"]) == {"changed", "cameras"}
    assert set(run.upload) == {"payload"} and set(run.upload["payload"]) == {"ts", "device", "cameras"}
    assert all(set(row) <= set(sent_columns(SETUP_CAMERA_COLUMNS)) for row in run.upload["payload"]["cameras"])


def iso_ms(text):
    return int(datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp() * 1000)


@needs_node
def test_setup_engine_records_what_arrived():
    first = setup_engine(SETUP_SNAPSHOT)
    status = first.global_context["tm_status"]["setup"]
    assert set(status) == {"received_at", "complete", "changed_at"}
    assert status["complete"] is True and status["received_at"].endswith("Z")
    assert first.before <= iso_ms(status["received_at"]) <= first.after
    assert status["changed_at"] == status["received_at"]
    seen = {"received_at": "2026-01-01T00:00:00.000Z", "complete": True, "changed_at": "2026-01-01T00:00:00.000Z"}
    context = {**SETUP_CONTEXT, "tm_status": {"schema_version": 7, "setup": seen}}
    same = setup_engine(SETUP_SNAPSHOT, [open_device()], [open_camera()], context=context)
    status = same.global_context["tm_status"]["setup"]
    assert same.before <= iso_ms(status["received_at"]) <= same.after
    assert (status["complete"], status["changed_at"]) == (True, seen["changed_at"])
    assert same.global_context["tm_status"]["schema_version"] == 7
    incomplete = setup_engine({"complete": False}, [open_device()], [open_camera()], context=context)
    status = incomplete.global_context["tm_status"]["setup"]
    assert (status["complete"], status["changed_at"]) == (False, seen["changed_at"])
    assert incomplete.before <= iso_ms(status["received_at"]) <= incomplete.after


@needs_node
def test_setup_engine_logs_nothing():
    for run in [setup_engine(SETUP_SNAPSHOT), setup_engine(SETUP_SNAPSHOT, [open_device()], [open_camera()]),
                setup_engine({"complete": False}, [open_device()], [open_camera("cam_gone")]),
                setup_engine(SETUP_SNAPSHOT, [open_device(schema=6)], [open_camera(zones=[])])]:
        assert run.logged == []


def test_setup_inserts_name_every_column():
    """The field rule's Node-RED half: each insert names the table's columns but ended, and the engine's parameters
    are those names with a dollar sign."""
    flows = json.loads(FLOWS.read_text())
    for name, columns in (("insert setup_device", SETUP_DEVICE_COLUMNS), ("insert setup_camera", SETUP_CAMERA_COLUMNS),
                          ("insert setup_radar", SETUP_RADAR_COLUMNS)):
        expected = [column for column in columns if column != "ended"]
        match = re.fullmatch(r"INSERT INTO (\w+) \(([^)]*)\) VALUES \(([^)]*)\)", sql_text(named(flows, name)))
        assert match and match[1] == name.split()[1]
        assert match[2].split(", ") == expected
        assert match[3].split(", ") == ["$" + column for column in expected]
    for name, table in (("close setup_device", "setup_device"), ("close setup_camera", "setup_camera"),
                        ("close setup_radar", "setup_radar")):
        assert sql_text(named(flows, name)) == f"UPDATE {table} SET ended = $ended WHERE id = $id"


@needs_node
def test_setup_fields_agree():
    """The field rule: the snapshot's fact lists (the control app's constants, not copies), the fields the validator
    accepts, the engine's insert parameters, the tables' columns, and the view's columns say the same thing."""
    device_facts, camera_facts = list(snapshot.DEVICE_FACTS), list(snapshot.CAMERA_FACTS)
    assert (device_facts, camera_facts) == (DEVICE_FACTS, CAMERA_FACTS)
    device_columns = ["id", "started", "ended", *[
        column for name in device_facts for column in ([name, "schema_version"] if name == "tm_commit" else [name])]]
    camera_columns = ["id", "started", "ended", "camera", *camera_facts]
    body = {"complete": True, "device": dict.fromkeys(device_facts),
            "cameras": {"cam_a": dict.fromkeys(camera_facts)}}
    passed, refused = validate_setup(body)["result"]
    assert refused is None and passed["setup"] == body
    for where, bad in (("device", {**body, "device": {**body["device"], "extra": None}}),
                       ("cameras", {**body, "cameras": {"cam_a": {**body["cameras"]["cam_a"], "extra": None}}})):
        passed, refused = validate_setup(bad)["result"]
        assert passed is None and refused["payload"] == bad_request(f"{where}.extra")
    run = setup_engine(body, context=with_upload())
    [device], [camera] = run.insert_device, run.insert_camera
    # the upload: each list is its table's columns less the names kept on the unit, and a row the engine hands to the
    # upload has exactly those keys
    lists = upload_lists()
    assert lists["setup_device"] == [column for column in device_columns if column not in SETUP_KEPT_ON_THE_UNIT]
    assert lists["setup_camera"] == [column for column in camera_columns if column not in SETUP_KEPT_ON_THE_UNIT]
    [sent_device], [sent_camera] = run.upload["payload"]["device"], run.upload["payload"]["cameras"]
    assert list(sent_device) == lists["setup_device"] and list(sent_camera) == lists["setup_camera"]
    assert set(device["params"]) == {"$" + column for column in device_columns if column != "ended"}
    assert set(camera["params"]) == {"$" + column for column in camera_columns if column != "ended"}
    db = sqlite3.connect(":memory:")
    db.executescript(SCHEMA_SQL.read_text())
    columns = lambda table: [row[1] for row in db.execute(f"PRAGMA table_info({table})")]
    assert columns("setup_device") == device_columns
    assert columns("setup_camera") == camera_columns
    # the radar's: the engine's own fact list, what it inserts, and the table, in the table's order
    radar_facts = engine_radar_facts()
    assert radar_facts == RADAR_FACTS
    radar_columns = ["id", "started", "ended", "radar", *[column for column, _ in radar_facts], "other_answers"]
    assert radar_columns == SETUP_RADAR_COLUMNS
    [insert] = radar_engine({RADAR: RADAR_ANSWERS}).insert
    assert list(insert["params"]) == ["$" + column for column in radar_columns if column != "ended"]
    assert columns("setup_radar") == radar_columns
    # the radar's other answers: the engine's list, the stored-only keys, and the upload's list
    assert engine_other_answers() == RADAR_OTHER
    assert engine_stored_only() == RADAR_STORED_ONLY
    keys = [key for key, _, _ in RADAR_OTHER]
    assert set(RADAR_STORED_ONLY) <= set(keys)
    assert lists["setup_radar_other_answers"] == keys
    assert len(keys) == 36 and len(set(keys)) == 36
    assert all(re.fullmatch(r"[a-z][a-z0-9_]*", key) for key in keys)
    assert not set(keys) & set(radar_columns)
    assert {reader for _, _, reader in RADAR_OTHER} <= {"text", "number", "leading"}
    assert [key for key, _, reader in RADAR_OTHER if reader == "leading"] == ["q2_count"]
    radar_keys = [answer for _, answer, _ in RADAR_OTHER]
    assert len(set(radar_keys)) == len(radar_keys)
    assert not set(radar_keys) & ({answer for _, answer in RADAR_FACTS} | {"Unit"})
    view = columns("events_with_setup")
    own = len(columns("events"))
    assert view[own:] == (["setup_device_id", *["setup_" + name for name in device_columns[3:]],
                          "setup_camera_id", *["camera_" + name for name in camera_facts],
                          "setup_radar_id", *["radar_" + column for column in radar_columns[4:]]])
    db.close()


def test_the_control_apps_json_limit_is_below_the_validators():
    """The snapshot records a JSON fact over JSON_MAX as empty; the validator refuses one over its own MAX_JSON, so the
    control app's limit must leave room under it."""
    func = named(json.loads(FLOWS.read_text()), "tm-internal: validate setup")["func"]
    limit = int(re.search(r"const MAX_JSON = (\d+);", func)[1])
    assert snapshot.JSON_MAX < limit
    assert snapshot.TEXT_MAX == int(re.search(r"value\.length > (\d+)", func)[1])


@needs_node
def test_status_reports_the_setup_history():
    [step] = run_functions([status_step()])["results"]
    assert step["result"]["payload"]["setup"] is None
    seen = {"received_at": "2026-10-28T22:54:55.000Z", "complete": True, "changed_at": None}
    [step] = run_functions([status_step()], context={"tm_status": {"setup": seen}})["results"]
    assert step["result"]["payload"]["setup"] == seen


# The radar setup engine: after "create radarInfo payload" (each radar's answers to its setup's queries, by name) and
# a read of the open setup_radar rows, it compares the answers with the open rows and writes only what differs.

RADAR = "TM_RADAR_SERIAL_PORT_00"
# each column of setup_radar after radar, and the answer it comes from
RADAR_FACTS = [("part_number", "Product"), ("firmware_version", "Version"),
               ("cosine_inbound_deg", "InboundSensorAngleDegrees"),
               ("cosine_outbound_deg", "OutboundSensorAngleDegrees"), ("speed_unit", "Units"),
               ("sampling_rate", "SamplingRate"), ("speed_min", "RequiredMinSpeed"), ("magnitude_min", "MagnitudeMin")]
SETUP_RADAR_COLUMNS = ["id", "started", "ended", "radar", *[column for column, _ in RADAR_FACTS], "other_answers"]
# the radar's other answers, kept together in other_answers: the key there, the radar's key, and the reader
RADAR_OTHER = [
    ("hardware_revision", "rev", "text"),
    ("flash", "flash", "number"),
    ("features", "features", "text"),
    ("build", "Build", "text"),
    ("manufacture_date", "MfgDate", "text"),
    ("frequency_ghz", "Frequency_GHz", "number"),
    ("power", "Power", "text"),
    ("operation_mode", "OperationMode", "text"),
    ("speed_max", "RequiredMaxSpeed", "number"),
    ("magnitude_max", "MagnitudeMax", "number"),
    ("required_direction", "RequiredDirection", "text"),
    ("inbound_velocity_factor", "InboundVelocityFactor", "number"),
    ("outbound_velocity_factor", "OutboundVelocityFactor", "number"),
    ("sample_size", "SampleSize", "number"),
    ("fft_size", "FFTSize", "number"),
    ("fft_scale", "FFTScale", "number"),
    ("resolution", "Resolution", "number"),
    ("report_count", "ReportCount", "number"),
    ("format_digits", "FormatDigits", "number"),
    ("output_speed", "OutputSpeed", "text"),
    ("output_json", "OutputJSON", "text"),
    ("output_time", "OutputTime", "text"),
    ("output_human_readable_time", "OutputHumanReadableTime", "text"),
    ("output_magnitude", "OutputMagnitude", "text"),
    ("output_units", "OutputUnits", "text"),
    ("output_leds", "OutputLEDs", "text"),
    ("output_binary", "OutputBinary", "text"),
    ("output_classifier", "OutputClassifier", "text"),
    ("output_radar_object", "OutputRadarObject", "text"),
    ("output_detected_object", "OutputDetectedObject", "text"),
    ("output_interval_report", "OutputIntervalReport", "text"),
    ("ignore_watchdog_for_usb_tx", "IgnoreWatchdogForUSBTX", "text"),
    ("power_mode", "PowerMode", "text"),
    ("clock", "Clock", "number"),
    ("clock_timezone", "TZ", "text"),
    ("q2_count", "Q2COUNT", "leading"),
]
# those the device sets at every setup or that move by themselves: kept with the row, never a reason to start one
RADAR_STORED_ONLY = ["frequency_ghz", "power_mode", "clock", "clock_timezone", "q2_count"]
# what a radar says that isn't kept: the serial number, a question it didn't know, the question echoed, the flow's own
# deployment id, and the radar's note that it restored its saved settings
RADAR_KEYS_LEFT_OUT = {"SerialNumber", "UnknownCommand", "OutputFeature", "deployment_id", "INFO"}
# three recorded rounds: two of an OPS9243-A a few minutes apart with nothing changed (mph), then one of the bench's
# OPS243-A set to km/h; no serial number is in a round
RADAR_ROUNDS = json.loads((REPO / "script" / "tests" / "fixtures" / "radar_rounds.json").read_text())["rounds"]
# the eight answers of an OPS243-A on firmware 1.2.1, and the other answers of the recorded round 1
RADAR_ANSWERS = {
    "Product": "OPS243-A", "Version": "1.2.1", "Units": "mph", "SamplingRate": 20000, "RequiredMinSpeed": 5,
    "MagnitudeMin": 20, "InboundSensorAngleDegrees": 0, "OutboundSensorAngleDegrees": 0,
    "SerialNumber": "SN-PLACEHOLDER", "INFO": "Saved settings restored", "UnknownCommand": "^?",
    **{key: RADAR_ROUNDS[0][key] for _, key, _ in RADAR_OTHER},
}
RADAR_ROW_FACTS = {"part_number": "OPS243-A", "firmware_version": "1.2.1", "cosine_inbound_deg": 0.0,
                   "cosine_outbound_deg": 0.0, "speed_unit": "mph", "sampling_rate": 20000, "speed_min": 5.0,
                   "magnitude_min": 20.0}
# the other_answers RADAR_ANSWERS gives, written out so the kinds are pinned: flash a number, manufacture_date text,
# q2_count the number its answer starts with, and no speed_max, because the radar answers No Maximum Speed
RADAR_ROW_OTHER = {
    "hardware_revision": "D2", "flash": 1024, "features": "UART", "build": "20240410_1350",
    "manufacture_date": "2409", "frequency_ghz": 24.348, "power": "Max", "operation_mode": "Pedestrian Mode",
    "magnitude_max": 65536, "required_direction": "Either", "inbound_velocity_factor": 1.31,
    "outbound_velocity_factor": 1.31, "sample_size": 1024, "fft_size": 1024, "fft_scale": 1, "resolution": 0.2715,
    "report_count": 3, "format_digits": 2, "output_speed": "enabled", "output_json": "enabled",
    "output_time": "enabled", "output_human_readable_time": "disabled", "output_magnitude": "enabled",
    "output_units": "enabled", "output_leds": "enabled", "output_binary": "disabled", "output_classifier": "disabled",
    "output_radar_object": "disabled", "output_detected_object": "enabled", "output_interval_report": "immediate", "ignore_watchdog_for_usb_tx": "enabled",
    "power_mode": "Active Continuously", "clock": 1796410975, "clock_timezone": "GMT-0800", "q2_count": 1161,
}
RADAR_CONFIG = {"sensors": {"radars": {RADAR: {"enabled": True}, "TM_RADAR_SERIAL_PORT_01": {"enabled": False}}}}
UPLOAD_RADAR_CONFIG = {**RADAR_CONFIG, "thingsboard": UPLOAD_ON}


def engine_radar_facts():
    """The engine's own list of (column, answer key), read from its code."""
    func = named(json.loads(FLOWS.read_text()), "radar setup engine")["func"]
    block = re.search(r"const FACTS = \[(.*?)\n\];", func, re.DOTALL)[1]
    return re.findall(r'\["(\w+)", "(\w+)", "\w+"\]', block)


def engine_other_answers():
    """The engine's own list of (key in other_answers, the radar's key, reader), read from its code."""
    func = named(json.loads(FLOWS.read_text()), "radar setup engine")["func"]
    block = re.search(r"const OTHER = \[(.*?)\n\];", func, re.DOTALL)[1]
    return re.findall(r'\["(\w+)", "(\w+)", "(\w+)"\]', block)


def engine_stored_only():
    """The engine's own list of the other answers it keeps but never compares, read from its code."""
    func = named(json.loads(FLOWS.read_text()), "radar setup engine")["func"]
    return re.findall(r'"(\w+)"', re.search(r"const STORED_ONLY = \[(.*?)\];", func, re.DOTALL)[1])


def open_radar(radar=RADAR, started=100, row_id="100-cccccccc-sr", **changes):
    """An open row as SELECT * returns it."""
    return {"id": row_id, "started": started, "ended": None, "radar": radar, **RADAR_ROW_FACTS,
            "other_answers": json.dumps(RADAR_ROW_OTHER), **changes}


def other_answers_of(insert):
    """The object an insert's $other_answers holds, or None."""
    text = insert["params"]["$other_answers"]
    return None if text is None else json.loads(text)


def as_open_row(insert):
    """The row an insert writes, as SELECT * returns it while it is open."""
    return {"ended": None, **{name[1:]: value for name, value in insert["params"].items()}}


class RadarRun:
    """One run of the radar setup engine: its two outputs as lists of messages, the third (the upload's, or None),
    the global and flow context, and the log."""

    def __init__(self, out, before, after):
        step = out["results"][0]
        self.close, self.insert, upload = ([] if output is None else output if isinstance(output, list) else [output]
                                           for output in step["result"])
        self.upload = upload[0] if upload else None
        self.global_context, self.flow_context, self.logged = out["global"], out["flow"], step["logged"]
        self.results = out["results"]
        self.before, self.after = before, after

    def written(self):
        return self.close + self.insert

    def info(self, radar=RADAR):
        return self.global_context.get("tm_status", {}).get("radars", {}).get(radar, {}).get("info")

    def in_time(self, value):
        return isinstance(value, int) and self.before <= value <= self.after


def radar_engine(info, open_rows=(), config=MISSING, context=None, then=(), flow=None):
    """Run the engine on one round's answers (msg.radarInfo: answers by radar name) and the open rows, then the steps
    in then (with the same global context). With info MISSING the message has no radarInfo, as the hourly check's has."""
    before = int(time.time() * 1000)
    msg = {"payload": list(open_rows), "topic": ""}
    if info is not MISSING:
        msg["radarInfo"] = info
    node = named(json.loads(FLOWS.read_text()), "radar setup engine")
    store = copy.deepcopy(context) if context is not None else {}
    if config is not MISSING:
        store["config"] = config
    elif "config" not in store:
        store["config"] = RADAR_CONFIG
    out = run_functions([(node, msg), *then], context=store, flow=flow)
    return RadarRun(out, before, int(time.time() * 1000) + 1)


@needs_node
def test_a_first_round_starts_a_row():
    run = radar_engine({RADAR: RADAR_ANSWERS})
    assert run.close == []
    [insert] = run.insert
    assert set(insert) == {"params"}
    params = insert["params"]
    assert params == {**params, "$radar": RADAR, **{"$" + column: value for column, value in RADAR_ROW_FACTS.items()}}
    assert set(params) == {"$" + column for column in SETUP_RADAR_COLUMNS if column != "ended"}
    assert re.fullmatch(r"\d{13}-[0-9a-f]{8}-sr", params["$id"])
    assert run.in_time(params["$started"]) and params["$id"].startswith(str(params["$started"]) + "-")


@needs_node
def test_a_row_is_written_with_the_other_answers_column():
    """The insert node's parameters end with $other_answers, and the row the engine hands the upload ends with
    other_answers."""
    sql = sql_text(named(json.loads(FLOWS.read_text()), "insert setup_radar"))
    match = re.fullmatch(r"INSERT INTO setup_radar \(([^)]*)\) VALUES \(([^)]*)\)", sql)
    assert match and match[1].split(", ")[-1] == "other_answers" and match[2].split(", ")[-1] == "$other_answers"
    run = radar_engine({RADAR: RADAR_ANSWERS}, config=UPLOAD_RADAR_CONFIG)
    [insert] = run.insert
    assert list(insert["params"])[-1] == "$other_answers"
    [row] = run.upload["payload"]["radars"]
    assert list(row)[-1] == "other_answers"


@needs_node
def test_a_first_round_keeps_the_other_answers():
    [insert] = radar_engine({RADAR: RADAR_ANSWERS}).insert
    assert isinstance(insert["params"]["$other_answers"], str)
    other = other_answers_of(insert)
    assert other == RADAR_ROW_OTHER
    assert list(other) == [key for key, _, _ in RADAR_OTHER if key in RADAR_ROW_OTHER]


@needs_node
def test_the_same_answers_write_nothing():
    run = radar_engine({RADAR: RADAR_ANSWERS}, [open_radar()])
    assert run.written() == []
    # the stored text's key order and spacing don't matter
    reordered = json.dumps(dict(reversed(list(RADAR_ROW_OTHER.items()))), indent=1)
    assert radar_engine({RADAR: RADAR_ANSWERS}, [open_radar(other_answers=reordered)]).written() == []


def changed(answer, reader):
    """Another value for one of the radar's other answers, and how the engine keeps it."""
    if reader == "text":
        return "changed", "changed"
    if answer == "RequiredMaxSpeed":
        return 100, 100
    value = float(RADAR_ANSWERS[answer]) + 1
    return value, value


@needs_node
@pytest.mark.parametrize("key, answer, reader", [(key, answer, reader) for key, answer, reader in RADAR_OTHER if key not in RADAR_STORED_ONLY],
                         ids=[key for key, _, _ in RADAR_OTHER if key not in RADAR_STORED_ONLY])
def test_each_compared_other_answer_alone_starts_a_row(key, answer, reader):
    value, kept = changed(answer, reader)
    run = radar_engine({RADAR: {**RADAR_ANSWERS, answer: value}}, [open_radar()])
    [close], [insert] = run.close, run.insert
    assert close["params"]["$id"] == "100-cccccccc-sr"
    assert other_answers_of(insert) == {**RADAR_ROW_OTHER, key: kept}
    assert {name: insert["params"]["$" + name] for name in RADAR_ROW_FACTS} == RADAR_ROW_FACTS


STORED_ONLY_CHANGES = {  # the radar's key, another answer, and how the engine keeps it
    "frequency_ghz": ("Frequency_GHz", 24.327, 24.327),
    "power_mode": ("PowerMode", "Idle", "Idle"),
    "clock": ("Clock", 1796500000, 1796500000),
    "clock_timezone": ("TZ", "GMT+0100", "GMT+0100"),
    "q2_count": ("Q2COUNT", "1200 (~24000 counts/sec) @t=1796500000.000", 1200),
}


@needs_node
@pytest.mark.parametrize("key", RADAR_STORED_ONLY)
def test_a_stored_only_answer_never_starts_a_row(key):
    answer, value, kept = STORED_ONLY_CHANGES[key]
    assert radar_engine({RADAR: {**RADAR_ANSWERS, answer: value}}, [open_radar()]).written() == []
    removed = {name: held for name, held in RADAR_ANSWERS.items() if name != answer}
    assert radar_engine({RADAR: removed}, [open_radar()]).written() == []
    run = radar_engine({RADAR: {**RADAR_ANSWERS, answer: value, "Version": "1.2.2"}}, [open_radar()])
    [insert] = run.insert
    assert other_answers_of(insert)[key] == kept and insert["params"]["$firmware_version"] == "1.2.2"


@needs_node
def test_an_other_answer_the_radar_did_not_give_has_no_key():
    answers = {name: value for name, value in RADAR_ANSWERS.items() if name != "Build"}
    [insert] = radar_engine({RADAR: answers}).insert
    other = other_answers_of(insert)
    assert "build" not in other and other == {key: value for key, value in RADAR_ROW_OTHER.items() if key != "build"}
    # a compared answer lost from a round ends the row, and the new row is without it
    run = radar_engine({RADAR: answers}, [open_radar()])
    [close], [insert] = run.close, run.insert
    assert close["params"]["$id"] == "100-cccccccc-sr" and "build" not in other_answers_of(insert)


@needs_node
def test_no_other_answer_at_all_is_null():
    eight = {answer: RADAR_ANSWERS[answer] for _, answer in RADAR_FACTS}
    run = radar_engine({RADAR: eight}, config=UPLOAD_RADAR_CONFIG)
    [insert] = run.insert
    assert insert["params"]["$other_answers"] is None
    [row] = run.upload["payload"]["radars"]
    assert row["other_answers"] is None


@needs_node
@pytest.mark.parametrize("answer, value", [
    ("Build", {"a": 1}), ("Build", [1]), ("Build", True), ("Build", None), ("Build", "x" * 33), ("Build", "a\tb"),
    ("Build", ""), ("FFTSize", "fast"),
], ids=["mapping", "list", "true", "null", "33-characters", "a-tab", "empty", "not-a-number"])
def test_an_other_answer_that_is_not_plain_is_left_out(answer, value):
    run = radar_engine({RADAR: {**RADAR_ANSWERS, answer: value}})
    [insert] = run.insert
    key = {radar_key: key for key, radar_key, _ in RADAR_OTHER}[answer]
    assert other_answers_of(insert) == {name: kept for name, kept in RADAR_ROW_OTHER.items() if name != key}
    assert run.logged == []


@needs_node
@pytest.mark.parametrize("value, expected", [
    ("1150 (~23000 counts/sec) @t=1796405005.283", 1150), (1150, 1150), ("1150", 1150),
    ("(~23000 counts/sec) @t=1796405005.283", None), ("1150counts/sec", None), ("", None), (True, None),
    (None, None), ([1150], None), ({"count": 1150}, None),
], ids=["the-radars-text", "a-number", "bare-text", "no-leading-number", "glued-to-letters", "empty", "true", "null",
        "list", "mapping"])
def test_the_leading_reader_reads_the_number_a_text_starts_with(value, expected):
    run = radar_engine({RADAR: {**RADAR_ANSWERS, "Q2COUNT": value}})
    [insert] = run.insert
    other = other_answers_of(insert)
    if expected is None:
        assert "q2_count" not in other
    else:
        assert other["q2_count"] == expected and type(other["q2_count"]) is int
    assert run.logged == []


@needs_node
def test_no_maximum_speed_has_no_key():
    [insert] = radar_engine({RADAR: {**RADAR_ANSWERS, "RequiredMaxSpeed": "No Maximum Speed"}}).insert
    assert "speed_max" not in other_answers_of(insert)
    for value in (100, "100"):
        [insert] = radar_engine({RADAR: {**RADAR_ANSWERS, "RequiredMaxSpeed": value}}).insert
        assert other_answers_of(insert)["speed_max"] == 100
    # a maximum given closes the row that had none, and taking it away closes the row that had it
    run = radar_engine({RADAR: {**RADAR_ANSWERS, "RequiredMaxSpeed": 100}}, [open_radar()])
    [close], [insert] = run.close, run.insert
    assert other_answers_of(insert)["speed_max"] == 100
    with_maximum = as_open_row(insert)
    run = radar_engine({RADAR: {**RADAR_ANSWERS, "RequiredMaxSpeed": "No Maximum Speed"}}, [with_maximum])
    [close], [insert] = run.close, run.insert
    assert close["params"]["$id"] == with_maximum["id"] and "speed_max" not in other_answers_of(insert)


@needs_node
def test_numeric_text_and_identifiers_keep_their_kinds():
    for answers, key, expected in (({"flash": "1024"}, "flash", 1024), ({"MfgDate": "2445"}, "manufacture_date", "2445"),
                                   ({"MfgDate": "0445"}, "manufacture_date", "0445"),
                                   ({"Build": "20240423_1615"}, "build", "20240423_1615")):
        [insert] = radar_engine({RADAR: {**RADAR_ANSWERS, **answers}}).insert
        kept = other_answers_of(insert)[key]
        assert kept == expected and type(kept) is type(expected)


@needs_node
@pytest.mark.parametrize("stored", [None, "not json", "[1]", "7"], ids=["null", "not-json", "a-list", "a-number"])
def test_a_row_from_before_the_column_is_replaced_once(stored):
    run = radar_engine({RADAR: RADAR_ANSWERS}, [open_radar(other_answers=stored)])
    [close], [insert] = run.close, run.insert
    assert close["params"]["$id"] == "100-cccccccc-sr" and other_answers_of(insert) == RADAR_ROW_OTHER
    assert radar_engine({RADAR: RADAR_ANSWERS}, [as_open_row(insert)]).written() == []


@needs_node
def test_only_listed_answers_are_kept():
    run = radar_engine({RADAR: {**RADAR_ANSWERS, "Surprise": "kept-on-the-unit"}}, [open_radar(part_number="OPS243-C")],
                       config=UPLOAD_RADAR_CONFIG)
    [insert] = run.insert
    assert set(other_answers_of(insert)) <= {key for key, _, _ in RADAR_OTHER}
    seen = json.dumps([run.close, run.insert, run.upload, run.global_context, run.flow_context, run.logged])
    assert "SN-PLACEHOLDER" not in seen and "kept-on-the-unit" not in seen


@needs_node
def test_the_recorded_rounds_make_one_row():
    """Two rounds of the same radar in the same settings make one row."""
    first, second = RADAR_ROUNDS[:2]
    [insert] = radar_engine({RADAR: first}).insert
    assert radar_engine({RADAR: second}, [as_open_row(insert)]).written() == []


@needs_node
def test_the_kmph_round_closes_the_mph_row_and_opens_its_own():
    """The third recorded round is the bench radar in km/h. Against a row of the same radar in mph with the minimum
    speed the control app defaults to for mph, nothing differs but the unit's answers, so it closes that row and opens
    one in km/h with the unit's own minimum speed."""
    mph = {**RADAR_ROUNDS[2], "Unit": "mph", "Units": "mph", "RequiredMinSpeed": 5}
    [first] = radar_engine({RADAR: mph}).insert
    run = radar_engine({RADAR: RADAR_ROUNDS[2]}, [as_open_row(first)])
    [closed] = run.close
    [opened] = run.insert
    assert closed["params"]["$id"] == first["params"]["$id"]
    assert opened["params"]["$speed_unit"] == "kmph"
    assert opened["params"]["$speed_min"] == 8
    assert opened["params"]["$magnitude_min"] == 20


def test_the_kmph_round_has_the_control_apps_default_minimum_speed():
    """The round's unit answers are km/h, and its minimum speed is the control app's default for that unit."""
    kmph = RADAR_ROUNDS[2]
    assert kmph["Unit"] == "kmph" and kmph["Units"] == "kmph"
    assert kmph["RequiredMinSpeed"] == radar_settings.UNITS["kmph"].speed_min_default


@needs_node
def test_one_count_step_with_its_frequency_writes_nothing():
    """The radar works its frequency out from the count it measures, so one step of the count moves both."""
    first = RADAR_ROUNDS[0]
    [insert] = radar_engine({RADAR: first}).insert
    second = {**first, "Q2COUNT": "1160 (~23200 counts/sec) @t=1796411202.309", "Frequency_GHz": 24.327}
    assert radar_engine({RADAR: second}, [as_open_row(insert)]).written() == []


def test_the_recorded_frequency_follows_from_the_count():
    for answers in RADAR_ROUNDS:
        count = int(re.match(r"\d+", answers["Q2COUNT"])[0])
        assert round(count * 20 * 2**20 / 1e9, 3) == answers["Frequency_GHz"]


def test_the_docs_list_the_other_answers():
    """The docs' table of the radar's other answers names the engine's keys in its order, and marks No exactly the
    keys that never start a row."""
    text = (REPO / "docs" / "data-and-payloads" / "setup-history.md").read_text()
    section = text.split("### The radar's other answers", 1)[1].split("\n#", 1)[0]
    rows = [[cell.strip() for cell in line.strip().strip("|").split("|")]
            for line in section.splitlines() if line.startswith("| `")]
    assert [(key.strip("`"), answer.strip("`")) for key, answer, *_ in rows] == [
        (key, answer) for key, answer, _ in RADAR_OTHER]
    assert {row[0].strip("`") for row in rows if row[-1] == "No"} == set(RADAR_STORED_ONLY)


def test_every_recorded_key_is_accounted_for():
    known = {answer for _, answer in RADAR_FACTS} | {"Unit"} | {answer for _, answer, _ in RADAR_OTHER}
    assert len(RADAR_ROUNDS) == 3
    for answers in RADAR_ROUNDS:
        assert set(answers) <= known | RADAR_KEYS_LEFT_OUT
        assert answers.get("SerialNumber", "SN-PLACEHOLDER") == "SN-PLACEHOLDER"


@needs_node
def test_the_radars_upload_rows_carry_the_other_answers_as_an_object():
    run = radar_engine({RADAR: RADAR_ANSWERS}, config=UPLOAD_RADAR_CONFIG)
    [row] = run.upload["payload"]["radars"]
    assert row["other_answers"] == RADAR_ROW_OTHER
    run = radar_engine({RADAR: RADAR_ANSWERS}, [open_radar()], config=UPLOAD_RADAR_CONFIG, flow={})
    [row] = run.upload["payload"]["radars"]
    assert row["id"] == "100-cccccccc-sr" and row["other_answers"] == RADAR_ROW_OTHER
    run = radar_engine({RADAR: RADAR_ANSWERS}, [open_radar(other_answers="not json")], config=UPLOAD_RADAR_CONFIG,
                       flow=radar_flow())
    [closed] = [row for row in run.upload["payload"]["radars"] if row["id"] == "100-cccccccc-sr"]
    assert closed["other_answers"] is None


@needs_node
@pytest.mark.parametrize("column, key, value", [
    ("part_number", "Product", "OPS243-C"),
    ("firmware_version", "Version", "1.2.2"),
    ("cosine_inbound_deg", "InboundSensorAngleDegrees", 20.5),
    ("cosine_outbound_deg", "OutboundSensorAngleDegrees", 12),
    ("speed_unit", "Units", "kmh"),
    ("sampling_rate", "SamplingRate", 10000),
    ("speed_min", "RequiredMinSpeed", 2.5),
    ("magnitude_min", "MagnitudeMin", 30),
], ids=[column for column, _ in RADAR_FACTS])
def test_each_fact_alone_starts_a_row(column, key, value):
    run = radar_engine({RADAR: {**RADAR_ANSWERS, key: value}}, [open_radar()])
    [close], [insert] = run.close, run.insert
    assert close == {"params": {"$ended": close["params"]["$ended"], "$id": "100-cccccccc-sr"}}
    assert run.in_time(close["params"]["$ended"]) and close["params"]["$ended"] == insert["params"]["$started"]
    assert insert["params"]["$" + column] == value and insert["params"]["$id"] != "100-cccccccc-sr"
    others = {name: held for name, held in RADAR_ROW_FACTS.items() if name != column}
    assert {name: insert["params"]["$" + name] for name in others} == others


@needs_node
@pytest.mark.parametrize("answers", [{}, {"INFO": "Saved settings restored"},
                                     {key: value for key, value in RADAR_ANSWERS.items() if key != "Product"},
                                     {**RADAR_ANSWERS, "Product": "  "}, {**RADAR_ANSWERS, "Product": 243}],
                         ids=["nothing", "only INFO", "every key but Product", "a blank Product", "a number"])
def test_a_round_without_a_part_number_changes_nothing(answers):
    had = {**RADAR_ROW_FACTS, "answered_at": "2026-11-01T00:00:00.000Z"}
    context = {"tm_status": {"radars": {RADAR: {"enabled": True, "info": had}}}}
    for rows in ([], [open_radar()]):
        run = radar_engine({RADAR: answers}, rows, context=context)
        assert run.written() == []
        assert run.info() == had


@needs_node
def test_an_answer_the_radar_did_not_give_is_empty():
    answers = {key: value for key, value in RADAR_ANSWERS.items()
               if key not in ("InboundSensorAngleDegrees", "OutboundSensorAngleDegrees")}
    [insert] = radar_engine({RADAR: answers}).insert
    assert insert["params"]["$cosine_inbound_deg"] is None and insert["params"]["$cosine_outbound_deg"] is None
    row = open_radar(cosine_inbound_deg=None, cosine_outbound_deg=None)
    assert radar_engine({RADAR: answers}, [row]).written() == []
    # and an empty one stored is not a 0 answered
    assert len(radar_engine({RADAR: RADAR_ANSWERS}, [row]).insert) == 1


@needs_node
@pytest.mark.parametrize("key, value, column, expected", [
    ("RequiredMinSpeed", "5.000", "speed_min", 5),
    ("RequiredMinSpeed", " 2.5 ", "speed_min", 2.5),
    ("RequiredMinSpeed", "abc", "speed_min", None),
    ("RequiredMinSpeed", "", "speed_min", None),
    ("RequiredMinSpeed", True, "speed_min", None),
    ("RequiredMinSpeed", "0x10", "speed_min", None),
    ("RequiredMinSpeed", "Infinity", "speed_min", None),
    ("RequiredMinSpeed", "1e400", "speed_min", None),
    ("RequiredMinSpeed", [5], "speed_min", None),
    ("InboundSensorAngleDegrees", "20.0", "cosine_inbound_deg", 20),
    ("SamplingRate", 20000.5, "sampling_rate", None),
    ("SamplingRate", "10000", "sampling_rate", 10000),
    ("SamplingRate", "10000.5", "sampling_rate", None),
    ("Version", " 1.2.1 ", "firmware_version", "1.2.1"),
    ("Version", 1.2, "firmware_version", None),
    ("Version", "x" * 33, "firmware_version", None),
    ("Version", "x" * 32, "firmware_version", "x" * 32),
    ("Version", "1.2é", "firmware_version", None),
    ("Version", "1.2\t1", "firmware_version", None),
])
def test_a_number_sent_as_text_is_read(key, value, column, expected):
    [insert] = radar_engine({RADAR: {**RADAR_ANSWERS, key: value}}).insert
    assert insert["params"]["$" + column] == expected
    assert type(insert["params"]["$" + column]) is type(expected)


@needs_node
def test_the_unit_falls_back_to_unit():
    answers = {key: value for key, value in RADAR_ANSWERS.items() if key != "Units"}
    [insert] = radar_engine({RADAR: {**answers, "Unit": "kmh"}}).insert
    assert insert["params"]["$speed_unit"] == "kmh"
    [insert] = radar_engine({RADAR: {**RADAR_ANSWERS, "Unit": "kmh"}}).insert
    assert insert["params"]["$speed_unit"] == "mph"
    [insert] = radar_engine({RADAR: answers}).insert
    assert insert["params"]["$speed_unit"] is None


@needs_node
def test_a_radar_config_no_longer_lists_has_its_row_ended():
    gone = open_radar("TM_RADAR_SERIAL_PORT_02", row_id="1-dddddddd-sr")
    for info in ({RADAR: RADAR_ANSWERS}, {}, {"TM_RADAR_SERIAL_PORT_02": RADAR_ANSWERS}):
        run = radar_engine(info, [open_radar(), gone])
        [close] = run.close
        assert close["params"]["$id"] == "1-dddddddd-sr" and run.in_time(close["params"]["$ended"])
        assert run.insert == []
        assert run.info("TM_RADAR_SERIAL_PORT_02") is None
    # Without a sensors.radars mapping nothing ends for this reason
    for config in ({}, {"sensors": {}}, {"sensors": {"radars": None}}, {"sensors": {"radars": [RADAR]}}, None):
        assert radar_engine({}, [open_radar(), gone], config=config).written() == []


@needs_node
def test_a_radar_that_did_not_answer_keeps_its_row():
    other = open_radar("TM_RADAR_SERIAL_PORT_01", row_id="1-eeeeeeee-sr")
    run = radar_engine({RADAR: RADAR_ANSWERS}, [open_radar(), other])
    assert run.written() == []
    assert radar_engine({}, [open_radar(), other]).written() == []


@needs_node
def test_two_open_rows_for_one_radar_leave_the_newest():
    older, newer = open_radar(started=50, row_id="50-cccccccc-sr"), open_radar()
    for rows in ([older, newer], [newer, older]):
        run = radar_engine({RADAR: RADAR_ANSWERS}, rows)
        assert [m["params"]["$id"] for m in run.close] == ["50-cccccccc-sr"] and run.insert == []
    # the newer row is the one compared: it differs, so it closes too and a row opens
    run = radar_engine({RADAR: {**RADAR_ANSWERS, "Version": "1.2.2"}}, [older, newer])
    assert sorted(m["params"]["$id"] for m in run.close) == ["100-cccccccc-sr", "50-cccccccc-sr"]
    assert len(run.insert) == 1
    # and a round with no part number still leaves one open row
    run = radar_engine({RADAR: {}}, [older, newer])
    assert [m["params"]["$id"] for m in run.close] == ["50-cccccccc-sr"] and run.insert == []


def strings_in(value):
    """Every text in value, keys included, at any depth."""
    if isinstance(value, dict):
        return [text for key, item in value.items() for text in [key, *strings_in(item)]]
    if isinstance(value, list):
        return [text for item in value for text in strings_in(item)]
    return [value] if isinstance(value, str) else []


@needs_node
def test_the_serial_number_goes_nowhere():
    func = named(json.loads(FLOWS.read_text()), "radar setup engine")["func"]
    assert "serialnumber" not in func.lower().replace("_", "")
    # the engine names no answer key but the eight, Unit, and the other answers' (those in lower case, rev, flash, and
    # features, are held by test_setup_fields_agree)
    keys = set(re.findall(r'"([A-Z]\w*)"', func))
    assert keys == ({key for _, key in RADAR_FACTS} | {"Unit"}
                    | {answer for _, answer, _ in RADAR_OTHER if answer[0].isupper()})
    for rows in ([], [open_radar(part_number="OPS243-C")]):
        run = radar_engine({RADAR: RADAR_ANSWERS, "TM_RADAR_SERIAL_PORT_01": {**RADAR_ANSWERS, "Version": "9"}}, rows,
                           then=[status_step()])
        assert run.insert
        for where in (run.written(), run.global_context["tm_status"], run.logged, run.results[1]["result"]):
            assert "SN-PLACEHOLDER" not in json.dumps(where)
            assert not any("serialnumber" in text.lower().replace("_", "") for text in strings_in(where))


@needs_node
def test_the_radar_engine_logs_nothing():
    for run in [radar_engine({RADAR: RADAR_ANSWERS}), radar_engine({RADAR: RADAR_ANSWERS}, [open_radar()]),
                radar_engine({RADAR: {**RADAR_ANSWERS, "Version": None}}, [open_radar()]),
                radar_engine({RADAR: {}}, [open_radar()]), radar_engine({}, [open_radar("gone")]),
                radar_engine({"__proto__": RADAR_ANSWERS, RADAR: "text"}, [{"id": 5}, None, "row"]),
                radar_engine(None, [open_radar()])]:
        assert run.logged == []


@needs_node
def test_the_radar_engine_without_answers_writes_nothing():
    assert radar_engine(None, [open_radar("gone"), open_radar(started=50, row_id="50-x-sr")]).written() == []


# The third output hands the radars' setup rows to the ThingsBoard upload, by the rule the setup history's engine
# follows: each row that closed or opened in this round, and every open row when none was sent to this server yet or a
# day has passed (the flow context's setup_radar_sent). The hourly check runs the engine with no answers: the day rule
# only, and no write. It checks often so that open rows go again 24 to 25 hours after they last went: the start's own
# round sets the mark about 11 s after the flows start, so a check once a day would always find it just short of a day.

def radar_flow(**mark):
    return {"setup_radar_sent": {"to": UPLOAD_URL, "at": int(time.time() * 1000) - 1000, **mark}}


def radar_ids(rows):
    return [row["id"] for row in rows]


@needs_node
def test_the_radar_engine_sends_the_rows_it_wrote():
    run = radar_engine({RADAR: {**RADAR_ANSWERS, "Version": "1.2.2"}}, [open_radar()], config=UPLOAD_RADAR_CONFIG,
                       flow=radar_flow())
    assert set(run.upload) == {"payload"} and set(run.upload["payload"]) == {"ts", "radars"}
    assert run.in_time(run.upload["payload"]["ts"])
    closed, opened = run.upload["payload"]["radars"]
    assert closed["id"] == "100-cccccccc-sr" and run.in_time(closed["ended"]) and closed["firmware_version"] == "1.2.1"
    assert opened["id"] == run.insert[0]["params"]["$id"] and opened["ended"] is None
    assert opened["firmware_version"] == "1.2.2" and opened["radar"] == RADAR
    for row in (closed, opened):
        assert list(row) == SETUP_RADAR_COLUMNS
        assert {column: row[column] for column in RADAR_ROW_FACTS if column != "firmware_version"} == {
            column: value for column, value in RADAR_ROW_FACTS.items() if column != "firmware_version"}
    # the changes alone went out: the open rows weren't due, so the mark stays
    assert run.flow_context == radar_flow(at=run.flow_context["setup_radar_sent"]["at"])
    assert run.flow_context["setup_radar_sent"]["at"] < run.before
    # a first row, a radar the config dropped, and an older duplicate go out too
    older, gone = open_radar(started=50, row_id="50-cccccccc-sr"), open_radar("gone", row_id="1-dddddddd-sr")
    run = radar_engine({RADAR: RADAR_ANSWERS}, [open_radar(), older, gone], config=UPLOAD_RADAR_CONFIG,
                       flow=radar_flow())
    sent = run.upload["payload"]["radars"]
    assert sorted(radar_ids(sent)) == ["1-dddddddd-sr", "50-cccccccc-sr"] and all(run.in_time(r["ended"]) for r in sent)
    run = radar_engine({RADAR: RADAR_ANSWERS}, config=UPLOAD_RADAR_CONFIG, flow=radar_flow())
    [opened] = run.upload["payload"]["radars"]
    assert opened["ended"] is None and opened["id"] == run.insert[0]["params"]["$id"]


@needs_node
def test_a_round_that_changes_nothing_sends_nothing_that_is_not_due():
    flow = radar_flow()
    for info in ({RADAR: RADAR_ANSWERS}, {RADAR: {}}, {}):
        run = radar_engine(info, [open_radar()], config=UPLOAD_RADAR_CONFIG, flow=flow)
        assert run.upload is None and run.written() == [] and run.flow_context == flow


@needs_node
@pytest.mark.parametrize("sent", [
    None, lambda now: {"to": "https://other.example.org", "at": now - 1000},
    lambda now: {"to": UPLOAD_URL, "at": now - DAY_MS}, lambda now: {"to": UPLOAD_URL, "at": now + 60_000},
    lambda now: {"to": UPLOAD_URL, "at": "yesterday"}, "text",
], ids=["absent", "another-server", "a-day-ago", "in-the-future", "not-a-number", "not-a-mapping"])
def test_open_rows_go_again_after_a_day_and_not_before(sent):
    now = int(time.time() * 1000)
    flow = {} if sent is None else {"setup_radar_sent": sent(now) if callable(sent) else sent}
    other = open_radar("TM_RADAR_SERIAL_PORT_01", row_id="1-eeeeeeee-sr")
    run = radar_engine({RADAR: RADAR_ANSWERS}, [open_radar(), other], config=UPLOAD_RADAR_CONFIG, flow=flow)
    payload = run.upload["payload"]
    assert run.written() == [] and run.in_time(payload["ts"])
    assert sorted(radar_ids(payload["radars"])) == ["1-eeeeeeee-sr", "100-cccccccc-sr"]
    assert all(row["ended"] is None and list(row) == SETUP_RADAR_COLUMNS for row in payload["radars"])
    assert set(run.flow_context["setup_radar_sent"]) == {"to", "at"}
    assert run.flow_context["setup_radar_sent"]["to"] == UPLOAD_URL and run.in_time(run.flow_context["setup_radar_sent"]["at"])


@needs_node
def test_a_row_that_is_due_and_changed_is_sent_once():
    run = radar_engine({RADAR: {**RADAR_ANSWERS, "Version": "1.2.2"}},
                       [open_radar(), open_radar("TM_RADAR_SERIAL_PORT_01", row_id="1-eeeeeeee-sr")],
                       config=UPLOAD_RADAR_CONFIG)
    sent = run.upload["payload"]["radars"]
    assert sorted((row["radar"], row["ended"] is None) for row in sent) == [
        ("TM_RADAR_SERIAL_PORT_00", False), ("TM_RADAR_SERIAL_PORT_00", True), ("TM_RADAR_SERIAL_PORT_01", True)]
    assert len(set(radar_ids(sent))) == 3 and run.in_time(run.flow_context["setup_radar_sent"]["at"])


@needs_node
@pytest.mark.parametrize("thingsboard", [{"enabled": False, "url": UPLOAD_URL}, None, {"enabled": True},
                                         {"enabled": True, "url": ""}, {"enabled": "true", "url": UPLOAD_URL}],
                         ids=["off", "no-block", "no-url", "empty-url", "enabled-not-true"])
def test_nothing_is_sent_with_the_upload_off(thingsboard):
    config = {**RADAR_CONFIG, **({} if thingsboard is None else {"thingsboard": thingsboard})}
    run = radar_engine({RADAR: {**RADAR_ANSWERS, "Version": "1.2.2"}}, [open_radar()], config=config,
                       flow=radar_flow())
    assert run.upload is None and len(run.written()) == 2 and "setup_radar_sent" not in run.flow_context
    check = radar_engine(MISSING, [open_radar()], config=config, flow=radar_flow())
    assert check.upload is None and "setup_radar_sent" not in check.flow_context
    turned_on = radar_engine({RADAR: RADAR_ANSWERS}, [open_radar()], config=UPLOAD_RADAR_CONFIG,
                             flow=run.flow_context)
    assert radar_ids(turned_on.upload["payload"]["radars"]) == ["100-cccccccc-sr"]


@needs_node
def test_open_rows_are_not_due_a_little_short_of_a_day():
    # the start's round set the mark 11 s after the start; a check a day after the start finds it 11 s short
    run = radar_engine(MISSING, [open_radar()], config=UPLOAD_RADAR_CONFIG,
                       flow=radar_flow(at=int(time.time() * 1000) - DAY_MS + 11_000))
    assert run.upload is None and run.written() == []
    run = radar_engine(MISSING, [open_radar()], config=UPLOAD_RADAR_CONFIG,
                       flow=radar_flow(at=int(time.time() * 1000) - DAY_MS))
    assert radar_ids(run.upload["payload"]["radars"]) == ["100-cccccccc-sr"]


@needs_node
def test_the_hourly_check_writes_no_row():
    older, gone = open_radar(started=50, row_id="50-cccccccc-sr"), open_radar("gone", row_id="1-dddddddd-sr")
    for info in (MISSING, None, "text"):
        run = radar_engine(info, [open_radar(), older, gone], config=UPLOAD_RADAR_CONFIG, flow=radar_flow(at=1))
        assert run.written() == [] and run.logged == [] and run.global_context.get("tm_status") is None
        # the day rule only: the open rows, one per radar, those the config lists
        assert radar_ids(run.upload["payload"]["radars"]) == ["100-cccccccc-sr"]
        assert run.upload["payload"]["radars"][0]["ended"] is None and run.in_time(run.upload["payload"]["ts"])
        assert run.in_time(run.flow_context["setup_radar_sent"]["at"])
    # not due: nothing, and the mark stays
    flow = radar_flow()
    run = radar_engine(MISSING, [open_radar()], config=UPLOAD_RADAR_CONFIG, flow=flow)
    assert run.upload is None and run.flow_context == flow and run.written() == []
    # no rows: nothing to send, and the day isn't spent
    run = radar_engine(MISSING, [], config=UPLOAD_RADAR_CONFIG, flow={})
    assert run.upload is None


@needs_node
def test_the_radars_upload_rows_hold_no_serial_number():
    run = radar_engine({RADAR: RADAR_ANSWERS}, [open_radar(part_number="OPS243-C")], config=UPLOAD_RADAR_CONFIG)
    texts = strings_in(run.upload)
    assert "SN-PLACEHOLDER" not in json.dumps(run.upload)
    assert not any("serialnumber" in text.lower().replace("_", "") for text in texts)
    assert run.logged == []


RADAR_ROWS_CHECK = "check hourly whether the radars' setup rows are due"


def test_the_radars_setup_rows_reach_the_setup_link():
    flows = json.loads(FLOWS.read_text())
    by_id = {node["id"]: node for node in flows}
    engine, out = named(flows, "radar setup engine"), named(flows, "radar setup rows")
    check, read = named(flows, RADAR_ROWS_CHECK), named(flows, "read open setup_radar")
    link_in = named(flows, "setup rows link in")
    assert engine["wires"][2] == [out["id"]] and out["links"] == [link_in["id"]] and out["id"] in link_in["links"]
    assert (check["type"], check["once"], check["crontab"], check["wires"]) == ("inject", False, "", [[read["id"]]])
    # checked every hour, so open rows go again at most an hour after they are due
    assert check["repeat"] == "3600"
    assert check["props"] == [] or all(prop["p"] == "payload" for prop in check["props"])
    for node in (check, out):
        assert (node["z"], node["g"]) == (engine["z"], engine["g"])
        assert node["id"] in by_id[engine["g"]]["nodes"]


@needs_node
def test_status_carries_each_radars_answers():
    [step] = run_functions([status_step()])["results"]
    assert {name: radar["info"] for name, radar in step["result"]["payload"]["radars"].items()} == dict.fromkeys(
        RADAR_NAMES)
    run = radar_engine({RADAR: RADAR_ANSWERS}, then=[status_step()],
                       context={"tm_status": {"radars": {RADAR: {"enabled": True, "port_open": True}}}})
    radars = run.results[1]["result"]["payload"]["radars"]
    info = radars[RADAR]["info"]
    assert list(info) == [column for column, _ in RADAR_FACTS] + ["answered_at"]
    assert {column: info[column] for column, _ in RADAR_FACTS} == RADAR_ROW_FACTS
    assert info["answered_at"].endswith("Z") and run.before <= iso_ms(info["answered_at"]) <= run.after
    assert (radars[RADAR]["enabled"], radars[RADAR]["port_open"]) == (True, True)
    assert all(radars[name]["info"] is None for name in RADAR_NAMES if name != RADAR)
    # the control app's fixture has the same shape
    fixture = json.loads((REPO / "tm-control" / "backend" / "tests" / "fixtures" / "nodered_status.json").read_text())
    assert {name: list(radar) for name, radar in fixture["radars"].items()} == {
        name: list(radar) for name, radar in radars.items()}
    assert list(fixture["radars"][RADAR]["info"]) == list(info)
    # the same answers again: no write, and the time moves
    seen = {"radars": {RADAR: {"enabled": True, "info": {**info, "answered_at": "2026-01-01T00:00:00.000Z"}}}}
    again = radar_engine({RADAR: RADAR_ANSWERS}, [open_radar()], context={"tm_status": seen})
    assert again.written() == [] and again.info()["answered_at"] != "2026-01-01T00:00:00.000Z"
    assert again.global_context["tm_status"]["radars"][RADAR]["enabled"] is True


RADAR_INFO_PAYLOAD = "59d61701c38da429"  # capture-radar: create radarInfo payload
RADAR_INFO_GLOBAL = "9e95f569494a21dc"
RADAR_INFO_GROUP = "805c5feafbb3610b"  # collect radarInfo, initialize
# the radarinfo attribute's nodes, removed: the link out on capture-radar, and the link in and its function on
# thingsboard
RADARINFO_NODES = ("50c56047654010ea", "66bace5cf805a4fb", "22f397ac5c294b6e")
RADAR_QUERY = "8c434de19f88fefc"  # init: query radar settings, ~4.5-sec each


def test_nothing_makes_a_radarinfo_attribute():
    text = FLOWS.read_text()
    assert "radarinfo" not in text
    flows = json.loads(text)
    ids = {node["id"] for node in flows}
    assert not ids & set(RADARINFO_NODES)
    for node in flows:
        assert not set(RADARINFO_NODES) & {target for output in node.get("wires") or [] for target in output}
        assert not set(RADARINFO_NODES) & set(node.get("links") or [])
        assert not set(RADARINFO_NODES) & set(node.get("nodes") or [])
    assert {node["id"]: node for node in flows}[RADAR_INFO_PAYLOAD]["wires"] == [[RADAR_INFO_GLOBAL,
                                                                                  "3b7d2f9c1e5a4086"]]


def test_the_round_does_not_ask_for_the_serial_number():
    func = {node["id"]: node for node in json.loads(FLOWS.read_text())}[RADAR_QUERY]["func"]
    questions = re.findall(r'"([^"]*)"', re.search(r"const attribute_array = \[(.*?)\];", func, re.DOTALL)[1])
    assert questions == ["PI", "?P", "?D", "?V", "?B", "??", "U?", "u?", "F?", "O?", "?F", "t?", "s?", "^?", "PA"]


def test_the_radar_chain_is_wired():
    flows = json.loads(FLOWS.read_text())
    by_id = {node["id"]: node for node in flows}
    tab = tab_id(flows, "capture-radar")
    [targets] = by_id[RADAR_INFO_PAYLOAD]["wires"]
    assert RADAR_INFO_GLOBAL in targets and len(targets) == 2
    assert by_id[RADAR_INFO_GLOBAL]["rules"][0]["p"] == "deviceAttributes.radarInfo"
    [keep_id] = [target for target in targets if target != RADAR_INFO_GLOBAL]
    keep = by_id[keep_id]
    assert (keep["type"], keep["name"]) == ("change", "keep the radar's answers")
    assert [(rule["t"], rule["p"], rule["pt"], rule["to"], rule["tot"]) for rule in keep["rules"]] == [
        ("set", "radarInfo", "msg", "payload", "msg")]
    [[read_id]] = keep["wires"]
    read = by_id[read_id]
    assert (read["type"], read["name"], read["sqlquery"], read["mydb"]) == (
        "sqlite", "read open setup_radar", "fixed", TMDB)
    assert sql_text(read) == "SELECT * FROM setup_radar WHERE ended IS NULL ORDER BY started DESC, id DESC"
    [[engine_id]] = read["wires"]
    engine = by_id[engine_id]
    assert (engine["type"], engine["name"], engine["outputs"]) == ("function", "radar setup engine", 3)
    [[close_id], [insert_id], [rows_id]] = engine["wires"]
    assert by_id[rows_id]["name"] == "radar setup rows" and by_id[rows_id]["type"] == "link out"
    close, insert = by_id[close_id], by_id[insert_id]
    for node, name in ((close, "close setup_radar"), (insert, "insert setup_radar")):
        assert (node["type"], node["name"], node["sqlquery"], node["mydb"]) == ("sqlite", name, "prepared", TMDB)
        assert node["wires"] == [[]]
    assert sql_text(close) == "UPDATE setup_radar SET ended = $ended WHERE id = $id"
    expected = [column for column in SETUP_RADAR_COLUMNS if column != "ended"]
    assert sql_text(insert) == (f"INSERT INTO setup_radar ({', '.join(expected)}) "
                                f"VALUES ({', '.join('$' + column for column in expected)})")
    chain = [keep, read, engine, close, insert]
    assert all(node["z"] == tab and node.get("g") == RADAR_INFO_GROUP for node in chain)
    assert {node["id"] for node in chain} <= set(by_id[RADAR_INFO_GROUP]["nodes"])
    assert "-sr" in engine["func"]


# One radar setup at a time: two config loads a few seconds apart started two setups whose question rounds
# overlapped, and the second round's start dropped the first round's answers. A guard on capture-radar, between
# "init-config link in" (through "open and close radar ports") and "delete msg.payload", waits 2 s for the loads to
# settle, runs one setup at a time, and starts the latest waiting load when the running setup's own round ends (or
# 30 s after a setup whose round never says so). The message the guard sends comes back as its round's end, so the
# end carries the id the guard stamped on it (radarSetupId). Not _msgid: Node-RED gives each message a function node
# sends the _msgid of the message the node was handling, so a setup started when a round ends goes out with that
# round's id.

INIT_CONFIG_LINK_IN = "a6b986e24a80c93b"  # capture-radar: init-config link in
DELETE_PAYLOAD = "365eb222a89dd7bd"  # delete msg.payload
RADAR_SETTINGS = "a0b880e68f9b7198"  # init: radar settings, ~4-sec each
ROUND_START = "3e9d121913d7feae"  # the junction that starts the question round
ROUND_COMPLETE = "7eb7b4b61d38b789"  # radar query complete?
ROUND_END = "ae11d5c9948bf4e1"  # set flow.radarCollectInfo = false, complete
RADAR_INFO_JOIN = "c113788ccfa879b4"
MANUAL_SETTINGS, MANUAL_QUERY = "cca525a755c918da", "6a21bd2e9204bac0"
GUARD_NAME, ROUND_ENDED_NAME = "one radar setup at a time", "radar round ended"
GUARD_KEYS = ("radarSetupRunning", "radarSetupWaiting")
GUARD_START = 1_800_000_000_000  # the fake clock's start, in ms

# Runs one function node under a fake clock: Date and the timer functions are the harness's, so a test says when
# each message arrives and reads when each one left. Messages and timers run in time order (at the same time, the
# messages first, in the order given); what the node sends, with node.send or by returning it, is copied when sent.
# The timers keep their own clock: an event {at, step} moves Date alone by step ms, as a change of the system clock
# does, and every time a test reads (an event's, a send's) is on the timers' clock. As in Node-RED, each message the
# node sends gets the _msgid of the message its run was handling (a timer's callback belongs to the run that set
# it). An event {at, endOf: k} is the end of the k-th setup's round: what the node sent for it, less its payload,
# with the tag's topic and complete set, as the round passes it back. An event {at, world} replaces what global.get
# reads from then on. A node with several outputs sends an array: each message in it is recorded with its output's
# number.
GUARD_HARNESS = r"""
const vm = require("vm");
const util = require("util");
const input = JSON.parse(require("fs").readFileSync(0, "utf8"));
const START = input.start;
let now = START;
let skew = 0;
let seq = 0;
const timers = new Map();
const setTimeoutFake = (fn, ms, ...args) => {
    seq += 1;
    timers.set(seq, { at: now + Math.max(0, Number(ms) || 0), seq, fn: () => fn(...args) });
    return seq;
};
class FakeDate extends Date {
    constructor(...args) { if (args.length === 0) { super(now + skew); } else { super(...args); } }
    static now() { return now + skew; }
}
const flowStore = input.flow;
const flow = { get: (key) => flowStore[key], set: (key, value) => { flowStore[key] = value; } };
const nodeStore = input.context || {};
const sent = [];
const logged = [];
const copied = (msg, msgid) => JSON.parse(JSON.stringify({ ...msg, _msgid: msgid }));
const stamped = (msgid) => (msg) => {
    if (Array.isArray(msg)) {
        msg.forEach((each, output) => {
            if (each != null) sent.push({ at: now - START, output, msg: copied(each, msgid) });
        });
    } else if (msg != null) {
        sent.push({ at: now - START, msg: copied(msg, msgid) });
    }
};
const log = (level) => (text) => logged.push([level, String(text)]);
const nodeFor = (msgid) => ({ send: stamped(msgid), error: log("error"), warn: log("warn"), log: log("log"),
                               status: () => {}, done: () => {}, on: () => {} });
const node = nodeFor(undefined);
let globalStore = input.global || {};
const lookup = (path) => path.split(".").reduce((at, key) => (at == null ? undefined : at[key]), globalStore);
const sandbox = {
    console, util, Buffer, URL, URLSearchParams, Date: FakeDate, RED: { util: {} },
    context: { get: (key) => nodeStore[key], set: (key, value) => { nodeStore[key] = value; } }, flow,
    global: { get: lookup, set: () => {} }, env: { get: () => undefined },
    setTimeout: setTimeoutFake, clearTimeout: (id) => { timers.delete(id); },
    setInterval: () => { throw new Error("setInterval is not faked"); }, clearInterval: () => {},
    promisify: util.promisify,
};
const context = vm.createContext(sandbox);
const guarded = (run) => { try { run(); } catch (err) { logged.push(["error", String(err.message)]); } };
if (input.initialize) {
    guarded(() => new vm.Script("(function(node) {" + input.initialize + "\n})").runInContext(context)(node));
}
const body = new vm.Script("(function(msg, node) {" + input.func + "\n})").runInContext(context);
const messages = input.events.map((event) => ({ at: START + event.at, msg: event.msg, step: event.step,
                                                endOf: event.endOf, world: event.world }));
const roundEnd = (k) => {
    if (!sent[k - 1]) throw new Error("no setup " + k + " to end");
    const { payload, ...rest } = sent[k - 1].msg;
    return { ...rest, topic: input.endTopic, complete: true };
};
const run = (msg) => { const each = nodeFor(msg._msgid); stamped(msg._msgid)(body(msg, each)); };
const end = START + input.until;
for (let steps = 0; ; steps += 1) {
    if (steps > 100000) throw new Error("the node keeps setting timers");
    let timer = null;
    for (const each of timers.values()) {
        if (timer === null || each.at < timer.at || (each.at === timer.at && each.seq < timer.seq)) timer = each;
    }
    const messageAt = messages.length ? messages[0].at : Infinity;
    const timerAt = timer ? timer.at : Infinity;
    if (Math.min(messageAt, timerAt) > end) break;
    if (messageAt <= timerAt) {
        const { at, msg, step, endOf, world } = messages.shift();
        now = at;
        if (step !== undefined) {
            skew += step;
        } else if (world !== undefined) {
            globalStore = world;
        } else if (endOf !== undefined) {
            guarded(() => run(roundEnd(endOf)));
        } else {
            guarded(() => run(msg));
        }
    } else {
        now = timer.at;
        timers.delete(timer.seq);
        guarded(timer.fn);
    }
}
process.stdout.write(JSON.stringify({ sent, logged, flow: flowStore, context: nodeStore }), () => process.exit(0));
"""


def guard_nodes():
    flows = json.loads(FLOWS.read_text())
    return named(flows, GUARD_NAME), named(flows, ROUND_ENDED_NAME)


def load(n):
    """A config load as "init config defaults" passes it on: the config as payload; n tells the loads apart."""
    return {"_msgid": f"load-{n}", "topic": "", "payload": {"sensors": {"radars": {RADAR: {"enabled": True}}}},
            "load": n}


def round_end(k=None):
    """What reaches the guard when a question round ends: the round's message, tagged by "radar round ended". The
    round of the k-th setup the guard started carries what the guard sent for it (the harness builds it then); with
    no k, a round started by hand in the editor, which carries the inject's own message."""
    if k is None:
        return {"_msgid": "manual-round", "topic": ROUND_ENDED_NAME, "complete": True}
    return ("endOf", k)


def clock_step(ms):
    """A change of the system clock by ms (Date moves; the timers don't)."""
    return ("step", ms)


def event(at, msg):
    if isinstance(msg, tuple):
        return {"at": at, msg[0]: msg[1]}
    return {"at": at, "msg": msg}


def run_timed(node, events, until, flow=None, context=None, world=None, end_topic=""):
    """Run a function node on (ms after the start, msg) events until the given ms, under the harness's clock;
    returns the harness's output: sent, logged, flow, and context (the node's own). world is what global.get reads
    until a ("world", ...) event replaces it."""
    payload = {"start": GUARD_START, "until": until, "flow": flow or {}, "context": context or {},
               "global": world or {}, "func": node["func"], "initialize": node.get("initialize", ""),
               "endTopic": end_topic, "events": [event(at, msg) for at, msg in events]}
    result = subprocess.run(["node", "-e", GUARD_HARNESS], input=json.dumps(payload), capture_output=True, text=True,
                            timeout=30)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def run_guard(events, until, flow=None):
    """Run the guard on (ms after the start, msg) events until the given ms; returns (sent, logged, flow): sent as
    (ms, msg) pairs."""
    guard, tag = guard_nodes()
    [rule] = tag["rules"]
    out = run_timed(guard, events, until, flow=flow, end_topic=rule["to"])
    return [(item["at"], item["msg"]) for item in out["sent"]], out["logged"], out["flow"]


def started(sent):
    """(ms, load) for each setup the guard started."""
    return [(at, msg["load"]) for at, msg in sent]


def running(msg, free_after=30_000):
    """The guard's record of the setup it sent msg for."""
    return {"id": msg["radarSetupId"], "freeAfterMs": free_after}


def as_loaded(msg):
    """A message the guard sent, less what the guard and Node-RED set on it: the load it started."""
    return {key: value for key, value in msg.items() if key not in ("radarSetupId", "radarSetupRadars", "_msgid")}


@needs_node
def test_a_burst_of_loads_starts_one_setup():
    loads = [(0, load(1)), (500, load(2)), (1000, load(3))]
    sent, logged, flow = run_guard(loads, until=32_999)
    assert started(sent) == [(3000, 3)]
    assert as_loaded(sent[0][1]) == as_loaded(load(3))
    assert logged == []
    assert flow == {"radarSetupRunning": running(sent[0][1]), "radarSetupWaiting": None}
    # its fallback, with no round's end, empties the record 30 s after the start
    sent, _, flow = run_guard(loads, until=60_000)
    assert started(sent) == [(3000, 3)] and flow == {"radarSetupRunning": None, "radarSetupWaiting": None}


@needs_node
def test_a_load_during_a_round_waits_for_its_end():
    # the bench's case: a second save 3 s after the first, and a round that takes about 9 s
    sent, logged, _ = run_guard([(0, load(1)), (3000, load(2)), (11_000, round_end(1)), (20_000, round_end(2))],
                                until=60_000)
    assert started(sent) == [(2000, 1), (11_000, 2)]
    assert logged == []


@needs_node
def test_a_setup_started_by_a_rounds_end_is_freed_by_its_own():
    # setup 2 starts in the run that handles setup 1's end, so Node-RED gives it setup 1's _msgid; its own end must
    # still free the way, and load 3 start then, not at the fallback
    events = [(0, load(1)), (3000, load(2)), (11_000, round_end(1)), (12_000, load(3)), (20_000, round_end(2))]
    sent, logged, flow = run_guard(events, until=120_000)
    assert started(sent) == [(2000, 1), (11_000, 2), (20_000, 3)]
    assert sent[1][1]["_msgid"] == sent[0][1]["_msgid"]
    assert len({msg["radarSetupId"] for _, msg in sent}) == 3
    # and so on, a setup after a setup, each freed by its own end
    events = [(0, load(1)), (3000, load(2)), (11_000, round_end(1)), (12_000, load(3)), (20_000, round_end(2)),
              (21_000, load(4)), (29_000, round_end(3)), (38_000, round_end(4))]
    sent, logged, flow = run_guard(events, until=120_000)
    assert started(sent) == [(2000, 1), (11_000, 2), (20_000, 3), (29_000, 4)]
    assert logged == [] and flow == {"radarSetupRunning": None, "radarSetupWaiting": None}


@needs_node
def test_loads_waiting_on_a_round_collapse_to_the_latest():
    events = [(0, load(1)), (4000, load(2)), (5000, load(3)), (6000, load(4)), (11_000, round_end(1)),
              (20_000, round_end(2))]
    sent, logged, flow = run_guard(events, until=120_000)
    assert started(sent) == [(2000, 1), (11_000, 4)]
    assert as_loaded(sent[1][1]) == as_loaded(load(4))
    assert logged == []
    assert flow == {"radarSetupRunning": None, "radarSetupWaiting": None}


@needs_node
def test_a_load_just_after_a_round_ends_still_waits_its_2_s():
    sent, _, _ = run_guard([(0, load(1)), (10_000, load(2)), (11_000, round_end(1))], until=60_000)
    assert started(sent) == [(2000, 1), (12_000, 2)]


@needs_node
def test_a_round_that_never_ends_frees_the_way_after_30_s():
    sent, logged, _ = run_guard([(0, load(1)), (5000, load(2))], until=120_000)
    assert started(sent) == [(2000, 1), (32_000, 2)]
    assert logged == []
    # and a load that comes after the 30 s starts 2 s later
    sent, _, _ = run_guard([(0, load(1)), (40_000, load(2))], until=120_000)
    assert started(sent) == [(2000, 1), (42_000, 2)]


@needs_node
def test_a_late_end_from_an_older_setup_starts_nothing():
    # the fallback freed setup 1 at 32 s and started setup 2; setup 1's own end then arrives at 33 s
    events = [(0, load(1)), (5000, load(2)), (33_000, round_end(1)), (34_000, load(3))]
    sent, logged, flow = run_guard(events, until=120_000)
    assert started(sent) == [(2000, 1), (32_000, 2), (62_000, 3)]
    assert logged == []
    # setup 2's own end still frees the way
    sent, _, _ = run_guard(events + [(41_000, round_end(2))], until=120_000)
    assert started(sent) == [(2000, 1), (32_000, 2), (41_000, 3)]


@needs_node
def test_a_round_started_by_hand_frees_nothing():
    # "query radar settings, manually" during a setup, with a load waiting: its end at 6 s starts nothing
    sent, logged, flow = run_guard([(0, load(1)), (3000, load(2)), (6000, round_end())], until=10_000)
    assert started(sent) == [(2000, 1)]
    assert flow["radarSetupRunning"] == running(sent[0][1]) and flow["radarSetupWaiting"]["msg"] == load(2)
    sent, logged, _ = run_guard([(0, load(1)), (3000, load(2)), (6000, round_end()), (11_000, round_end(1))],
                                until=60_000)
    assert started(sent) == [(2000, 1), (11_000, 2)]
    assert logged == []


@needs_node
@pytest.mark.parametrize("step", [60_000, -60_000, 3_600_000, -3_600_000], ids=["1-min-on", "1-min-back",
                                                                                 "1-h-on", "1-h-back"])
def test_a_change_of_the_clock_during_a_setup_starts_nothing(step):
    # the Device page sets the clock, and a Pi with no clock battery steps its clock when NTP first answers
    sent, logged, _ = run_guard([(0, load(1)), (3000, load(2)), (4000, clock_step(step)), (11_000, round_end(1))],
                                until=60_000)
    assert started(sent) == [(2000, 1), (11_000, 2)]
    assert logged == []
    # with no end, the fallback still frees the way 30 s after the setup started, on the timers' clock
    sent, _, _ = run_guard([(0, load(1)), (3000, load(2)), (4000, clock_step(step))], until=120_000)
    assert started(sent) == [(2000, 1), (32_000, 2)]
    # and a load that comes after the change still waits its 2 s
    sent, _, _ = run_guard([(0, load(1)), (4000, clock_step(step)), (11_000, round_end(1)), (20_000, load(2))],
                           until=120_000)
    assert started(sent) == [(2000, 1), (22_000, 2)]


def load_with_radars(n, radars):
    """A config load whose sensors.radars is radars."""
    return {**load(n), "payload": {"sensors": {"radars": radars}}}


@needs_node
@pytest.mark.parametrize("radars, free_after", [
    ({name: {"enabled": True} for name in RADAR_NAMES}, 120_000),
    ({RADAR_NAMES[0]: {"enabled": True}, RADAR_NAMES[1]: {"enabled": True}, RADAR_NAMES[2]: {"enabled": False},
      RADAR_NAMES[3]: None}, 60_000),
    ({name: {"enabled": False} for name in RADAR_NAMES}, 30_000),
    ({}, 30_000),
    (None, 30_000),
], ids=["four enabled", "two of four enabled", "none enabled", "no radars", "no radars mapping"])
def test_the_fallback_gives_30_s_for_each_enabled_radar(radars, free_after):
    # a setup and its round take about 8 to 9 s for each radar, so four radars can take over 30 s
    events = [(0, load_with_radars(1, radars)), (5000, load(2))]
    sent, logged, _ = run_guard(events, until=2000 + free_after - 1)
    assert started(sent) == [(2000, 1)]
    sent, _, _ = run_guard(events, until=300_000)
    assert started(sent) == [(2000, 1), (2000 + free_after, 2)]
    assert logged == []
    # counted from the config the running setup started with, not the waiting one's
    sent, _, _ = run_guard([(0, load(1)), (5000, load_with_radars(2, radars))], until=300_000)
    assert started(sent) == [(2000, 1), (32_000, 2)]


@needs_node
@pytest.mark.parametrize("config, names", [
    ({"sensors": {"radars": {name: {"enabled": False} for name in RADAR_NAMES}}}, []),
    ({"sensors": {"radars": {RADAR_NAMES[0]: {"enabled": False}, RADAR_NAMES[1]: {"enabled": True}}}},
     [RADAR_NAMES[1]]),
    ({"sensors": {"radars": {RADAR_NAMES[0]: {"enabled": True}, RADAR_NAMES[1]: None,
                             RADAR_NAMES[2]: {"enabled": True}}}}, [RADAR_NAMES[0], RADAR_NAMES[2]]),
    ({"sensors": {}}, []),
    (None, []),
], ids=["none on", "one on", "two on", "no radars", "no config"])
def test_a_setup_names_the_radars_that_were_on_in_its_load(config, names):
    # a load that comes while the setup runs changes nothing about it
    sent, logged, _ = run_guard([(0, {**load(1), "payload": config}), (3000, load(2))], until=10_000)
    assert [(at, msg["load"], msg.get("radarSetupRadars")) for at, msg in sent] == [(2000, 1, names)]
    assert logged == []


# Runs one of the two nodes that send a setup's commands: Node-RED runs a function node's code as an async function,
# and these wait between commands. The waits pass at once here; global.get answers config.sensors.radars.
SENDER_HARNESS = r"""
const input = JSON.parse(require("fs").readFileSync(0, "utf8"));
const AsyncFunction = (async () => {}).constructor;
const sent = [];
const node = { send: (msg) => sent.push([msg.topic, msg.payload]), done: () => {} };
const global = { get: (key) => (key === "config.sensors.radars" ? input.radars : undefined) };
new AsyncFunction("msg", "node", "global", "setTimeout", input.func)(
    input.msg, node, global, (fn) => setImmediate(fn)
).then((result) => process.stdout.write(JSON.stringify({ sent, result })));
"""


def run_sender(node_id, msg, radars):
    """What a sender sends for msg with these radars in global.config, as (radar name, command) pairs, less the
    clock command, whose value is the time; and the message it passes on."""
    node = {node["id"]: node for node in json.loads(FLOWS.read_text())}[node_id]
    result = subprocess.run(["node", "-e", SENDER_HARNESS], capture_output=True, text=True, timeout=30,
                            input=json.dumps({"func": node["func"], "msg": msg, "radars": radars}))
    assert result.returncode == 0, result.stderr
    out = json.loads(result.stdout)
    return [(name, command) for name, command in out["sent"] if not command.startswith("C=")], out["result"]


@needs_node
@pytest.mark.parametrize("node_id", [RADAR_SETTINGS, RADAR_QUERY], ids=["settings", "query"])
def test_a_setup_writes_only_to_the_radars_it_covers(node_id):
    # global.config is the newest load's, which can have turned on a radar whose port is still being opened
    first, second, off = RADAR_NAMES[:3]
    radars = {first: {"enabled": True, "api_commands": ["US"]}, second: {"enabled": True, "api_commands": ["UK"]},
              off: {"enabled": False}}
    # a round started by hand names no radars and goes to each one that is on
    everything, passed_on = run_sender(node_id, {"topic": ""}, radars)
    assert list(dict.fromkeys(name for name, _ in everything)) == [first, second]
    assert passed_on == {"topic": "", "complete": True}
    for covered in ([first], [second], [first, second], [], [off]):
        sent, passed_on = run_sender(node_id, {"radarSetupRadars": covered}, radars)
        assert sent == [each for each in everything if each[0] in covered], covered
        # the names stay on the message: the round's questions go to the same radars
        assert passed_on == {"radarSetupRadars": covered, "complete": True}


@needs_node
def test_a_round_end_without_a_setup_changes_nothing():
    # a round started by hand ends while no setup runs, or while a load is still settling
    sent, logged, flow = run_guard([(0, round_end()), (1000, load(1)), (2000, round_end())], until=60_000)
    assert started(sent) == [(3000, 1)]
    assert logged == []
    sent, _, flow = run_guard([(0, round_end())], until=60_000)
    assert sent == [] and flow == {"radarSetupRunning": None, "radarSetupWaiting": None}


@needs_node
def test_the_start_still_sets_up_the_radar():
    # Node-RED's start (and a deploy) starts the guard empty, whatever an earlier run left
    left = {"radarSetupRunning": {"id": "left-over", "freeAfterMs": 30_000},
            "radarSetupWaiting": {"msg": load(0), "at": GUARD_START}}
    for flow in ({}, left):
        sent, logged, _ = run_guard([(0, load(1))], until=600_000, flow=flow)
        assert started(sent) == [(2000, 1)]
        assert logged == []
    # and the start's message goes from the guard to "init: radar settings" through "delete msg.payload"
    flows = json.loads(FLOWS.read_text())
    by_id = {node["id"]: node for node in flows}
    guard, _ = guard_nodes()
    ports = named(flows, PORTS_NAME)
    assert by_id[INIT_CONFIG_LINK_IN]["wires"] == [[ports["id"]]]
    assert ports["wires"][5] == [guard["id"]]
    assert guard["wires"] == [[DELETE_PAYLOAD]]
    assert by_id[DELETE_PAYLOAD]["wires"] == [[RADAR_SETTINGS]]


@needs_node
def test_the_manual_injects_bypass_the_guard():
    flows = json.loads(FLOWS.read_text())
    by_id = {node["id"]: node for node in flows}
    guard, tag = guard_nodes()
    assert by_id[MANUAL_SETTINGS]["wires"] == [[RADAR_SETTINGS]]
    assert by_id[MANUAL_QUERY]["wires"] == [[ROUND_START]]
    # their messages reach the guard only as a round's end, through the tag
    untagged = {**by_id, tag["id"]: {**tag, "wires": [[]]}}
    for inject in (MANUAL_SETTINGS, MANUAL_QUERY):
        assert by_id[inject]["type"] == "inject"
        assert guard["id"] not in {node["id"] for node in reachable(untagged, [inject])}
        assert guard["id"] in {node["id"] for node in reachable(by_id, [inject])}
    # and that end carries the inject's own message, not a setup's, so it frees nothing: the guard neither starts
    # a waiting load early nor forgets the setup that runs
    sent, logged, flow = run_guard([(0, load(1)), (3000, load(2)), (5000, round_end())], until=31_999)
    assert started(sent) == [(2000, 1)] and flow["radarSetupRunning"] == running(sent[0][1]) and logged == []


# Every node from the guard to the tag passes on the message it got (a copy, where a wire splits, keeps every
# property), so the round's end that reaches the guard carries the radarSetupId the guard stamped on it. A node that
# sent a new message instead, or dropped the property, would leave every setup to the fallback.
GUARD_TO_TAG = [DELETE_PAYLOAD, RADAR_SETTINGS, "09952039b0ab86aa", ROUND_START, "8c434de19f88fefc", ROUND_COMPLETE,
                ROUND_END]


def test_the_round_end_carries_the_setups_message():
    flows = json.loads(FLOWS.read_text())
    by_id = {node["id"]: node for node in flows}
    guard, tag = guard_nodes()
    chain = [guard["id"], *GUARD_TO_TAG, tag["id"]]
    for here, there in zip(chain, chain[1:]):
        assert there in by_id[here]["wires"][0], (here, there)
    for node_id in GUARD_TO_TAG:
        node = by_id[node_id]
        assert node["type"] in ("change", "switch", "junction", "function"), node_id
        if node["type"] == "function":
            # the same msg, returned on its one output, and never replaced
            assert node["outputs"] == 1 and re.search(r"\nreturn msg;\s*$", node["func"]), node_id
            assert not re.search(r"(^|[^.\w])msg\s*=[^=]", node["func"]), node_id
            assert "radarSetupId" not in node["func"] and "delete msg" not in node["func"], node_id
        if node["type"] == "change":
            assert all(rule["t"] in ("set", "delete") for rule in node["rules"]), node_id
            assert all(rule["pt"] != "msg" or rule["p"] not in ("radarSetupId", "radarSetupRadars", "")
                       for rule in node["rules"]), node_id
        if node["type"] == "switch":
            assert node.get("checkall", "true") == "true" and len(node["wires"]) == len(node["rules"])
    assert all(rule["p"] != "radarSetupId" for rule in tag["rules"])
    assert '"radarSetupId"' in guard["func"]


def test_the_radar_setup_chain_is_wired():
    flows = json.loads(FLOWS.read_text())
    by_id = {node["id"]: node for node in flows}
    tab = tab_id(flows, "capture-radar")
    guard, tag = guard_nodes()
    # the order: init-config link in, the port node, the guard, delete msg.payload, init: radar settings
    ports = named(flows, PORTS_NAME)
    assert (guard["type"], guard["outputs"], guard["z"]) == ("function", 1, tab)
    assert by_id[INIT_CONFIG_LINK_IN]["wires"] == [[ports["id"]]]
    assert ports["wires"][5] == [guard["id"]]
    assert guard["wires"] == [[DELETE_PAYLOAD]]
    # the round's end: the answers still go to the join first, and a copy, tagged, goes back to the guard
    assert by_id[ROUND_COMPLETE]["wires"] == [[ROUND_END]]
    assert by_id[ROUND_END]["wires"] == [[RADAR_INFO_JOIN, tag["id"]]]
    assert (tag["type"], tag["z"], tag["wires"]) == ("change", tab, [[guard["id"]]])
    assert [(rule["t"], rule["p"], rule["pt"], rule["to"], rule["tot"]) for rule in tag["rules"]] == [
        ("set", "topic", "msg", ROUND_ENDED_NAME, "str")]
    assert f'"{ROUND_ENDED_NAME}"' in guard["func"]
    # nothing else reaches the guard
    assert sorted(node["id"] for node in flows for output in node.get("wires") or [] if guard["id"] in output) == \
        sorted([ports["id"], tag["id"]])
    # each sits in the group of the nodes beside it: the guard with the link in (none), the tag with the round's end
    assert guard.get("g") == by_id[INIT_CONFIG_LINK_IN].get("g") == by_id[DELETE_PAYLOAD].get("g")
    assert tag["g"] == by_id[ROUND_END]["g"] == RADAR_INFO_GROUP
    assert tag["id"] in by_id[RADAR_INFO_GROUP]["nodes"]
    # its state: the two flow keys, set empty at each start, and it logs nothing
    for key in GUARD_KEYS:
        assert f'"{key}"' in guard["func"]
        assert f'flow.set("{key}", null);' in guard["initialize"]
    assert not re.search(r"node\.(warn|log|error|trace|debug)\(", guard["func"] + guard["initialize"])
    assert "global." not in guard["func"] and "context." not in guard["func"]


# A radar's port follows config.yml: "open and close radar ports" stands between "init-config link in" and the
# guard. The serial nodes open every port when the flows start, before config.yml is read; this node closes the ones
# whose radar isn't on, opens one when its radar is turned on, and holds a load back until every port it wants has
# been started. What it must never do (seen on a device): start a port that is still in the serial module's pool
# (every reading then arrives twice), or stop one that is still opening (it stays open with nobody holding it).

PORTS_NAME = "open and close radar ports"
PORT_CONTROLS = ["ad9ac74fc03164d8", "d064adafdf1c7c13", "2573d02b808112d6", "ad264b5e17a3558c"]
RADAR_00 = "TM_RADAR_SERIAL_PORT_00"
RADAR_DIRECTOR_IN = "05a58d9ee463c696"  # the junction in front of "radar director"
IDLE_OUTPUT, LOAD_OUTPUT = 4, 5


def radars_load(n, **enabled):
    """A load whose sensors.radars holds the named radars: radars_load(1, r00=True) turns TM_RADAR_SERIAL_PORT_00 on."""
    radars = {f"TM_RADAR_SERIAL_PORT_{name[1:]}": {"enabled": on} for name, on in enabled.items()}
    return {"_msgid": f"load-{n}", "topic": "", "payload": {"sensors": {"radars": radars}}, "load": n}


def is_open(*indexes):
    """A ("world", ...) event: tm_status.radars.<name>.port_open is true for these radars and false for the rest."""
    return ("world", {"tm_status": {"radars": {name: {"port_open": index in indexes}
                                               for index, name in enumerate(RADAR_NAMES)}}})


def run_ports(events, until, context=None):
    """(controls, idles, passed, logged, context): controls as (ms, radar index, enabled), idles as (ms, radar
    name), passed as (ms, load n), all in the order sent."""
    out = run_timed(named(json.loads(FLOWS.read_text()), PORTS_NAME), events, until, context=context)
    loads = {msg["load"]: msg for _, msg in events if isinstance(msg, dict)}
    controls, idles, passed = [], [], []
    for item in out["sent"]:
        at, output = item["at"], item["output"]
        msg = {key: value for key, value in item["msg"].items() if key != "_msgid"}
        if output < IDLE_OUTPUT:
            assert msg == {"payload": {"enabled": msg["payload"]["enabled"]}}
            controls.append((at, output, msg["payload"]["enabled"]))
        elif output == IDLE_OUTPUT:
            assert msg == {"topic": msg["topic"], "payload": "PI"}
            idles.append((at, msg["topic"]))
        else:
            # the load goes on as it came
            assert msg == {key: value for key, value in loads[msg["load"]].items() if key != "_msgid"}
            passed.append((at, msg["load"]))
    return controls, idles, passed, out["logged"], out["context"]


def since(at, sends):
    """The sends at or after the given ms."""
    return [send for send in sends if send[0] >= at]


UNUSED_CLOSED = [(3200, 1, False), (3200, 2, False), (3200, 3, False)]
ON_AND_ABSENT = [(0, is_open()), (200, radars_load(1, r00=True)), (20_000, radars_load(2, r00=True))]
TURNED_OFF = [(0, is_open(0)), (200, radars_load(1, r00=True)), (10_000, radars_load(2, r00=False)),
              (11_100, is_open())]
OFF_THEN_ON = [(0, is_open(0)), (200, radars_load(1, r00=True)), (10_000, radars_load(2, r00=False)),
               (10_300, radars_load(3, r00=True)), (11_100, is_open()), (12_600, is_open(0))]


@needs_node
def test_an_ordinary_start_closes_the_unused_ports_and_passes_the_load():
    controls, idles, passed, logged, _ = run_ports([(0, is_open(0)), (200, radars_load(1, r00=True))], until=60_000)
    assert controls == UNUSED_CLOSED
    assert idles == []
    assert passed == [(3200, 1)]
    assert logged == []


@needs_node
def test_a_radar_that_is_on_and_absent_is_started_once():
    controls, idles, passed, logged, _ = run_ports(ON_AND_ABSENT, until=60_000)
    assert controls == [(3200, 0, False), *UNUSED_CLOSED, (3700, 0, True)]
    assert idles == []
    assert passed == [(5700, 1), (20_000, 2)]
    assert logged == []


@needs_node
def test_turning_off_an_open_radar_idles_it_then_closes_its_port():
    controls, idles, passed, logged, _ = run_ports(TURNED_OFF, until=60_000)
    assert since(10_000, idles) == idles == [(10_000, RADAR_00)]
    assert since(10_000, passed) == [(10_000, 2)]
    assert since(10_000, controls) == [(11_000, 0, False)]
    assert logged == []
    # the load leaves after the idle command
    out = run_timed(named(json.loads(FLOWS.read_text()), PORTS_NAME), TURNED_OFF, until=60_000)
    assert [item["output"] for item in out["sent"] if item["at"] == 10_000] == [IDLE_OUTPUT, LOAD_OUTPUT]


@needs_node
def test_turning_off_a_radar_whose_port_is_not_open_sends_no_idle():
    events = [(0, is_open()), (200, radars_load(1, r00=True)), (10_000, radars_load(2, r00=False))]
    controls, idles, passed, logged, _ = run_ports(events, until=60_000)
    assert idles == []
    assert since(10_000, controls) == [(10_000, 0, False)]
    assert since(10_000, passed) == [(10_000, 2)]
    assert logged == []


@needs_node
def test_turning_on_a_radar_reopens_its_port_before_the_load_passes():
    events = [*TURNED_OFF, (20_000, radars_load(3, r00=True)), (20_600, is_open(0))]
    controls, idles, passed, logged, _ = run_ports(events, until=60_000)
    assert since(20_000, controls) == [(20_000, 0, False), (20_500, 0, True)]
    assert since(20_000, idles) == []
    assert since(20_000, passed) == [(22_500, 3)]
    assert logged == []


@needs_node
def test_a_load_for_a_radar_that_is_on_and_open_changes_nothing():
    events = [(0, is_open(0)), (200, radars_load(1, r00=True)), (10_000, radars_load(2, r00=True))]
    controls, idles, passed, logged, _ = run_ports(events, until=60_000)
    assert since(10_000, controls) == []
    assert idles == []
    assert since(10_000, passed) == [(10_000, 2)]
    assert logged == []


@needs_node
def test_off_then_on_inside_a_second_ends_open_and_set_up_once():
    controls, idles, passed, logged, _ = run_ports(OFF_THEN_ON, until=60_000)
    assert idles == [(10_000, RADAR_00)]
    assert since(10_000, controls) == [(11_000, 0, False), (12_000, 0, False), (12_500, 0, True)]
    assert since(10_000, passed) == [(10_000, 2), (14_500, 3)]
    assert logged == []


@needs_node
def test_off_then_on_inside_a_second_sets_the_radar_up_once():
    # what the port node passes on goes to the guard: the load that turned the radar off starts a setup at 12 s, when
    # config.yml already says on and the port is still closed, so that setup must not cover the radar
    controls, _, passed, _, _ = run_ports(OFF_THEN_ON, until=60_000)
    loads = {msg["load"]: msg for _, msg in OFF_THEN_ON if isinstance(msg, dict)}
    events = [(at, loads[n]) for at, n in since(10_000, passed)] + [(12_100, round_end(1)), (25_000, round_end(2))]
    sent, logged, _ = run_guard(sorted(events, key=lambda each: each[0]), until=60_000)
    assert [(at, msg.get("radarSetupRadars")) for at, msg in sent] == [(12_000, []), (16_500, [RADAR_00])]
    [port_started] = [at for at, index, enabled in controls if (index, enabled) == (0, True)]
    assert sent[1][0] >= port_started + 2000
    assert logged == []


@needs_node
def test_on_then_off_inside_a_second_ends_closed():
    events = [*TURNED_OFF, (20_000, radars_load(3, r00=True)), (20_200, radars_load(4, r00=False)),
              (20_600, is_open(0)), (23_600, is_open())]
    controls, idles, passed, logged, _ = run_ports(events, until=60_000)
    assert since(20_000, controls) == [(20_000, 0, False), (20_500, 0, True), (23_500, 0, False)]
    assert since(20_000, idles) == [(22_500, RADAR_00)]
    # load 3 never reaches the guard: the newer one replaced it
    assert since(20_000, passed) == [(20_200, 4)]
    assert logged == []


@needs_node
def test_a_radar_turned_off_and_on_twice_is_started_twice():
    # a stop ends what the node knows of the start before it, or the second turn on would start nothing
    events = [*TURNED_OFF, (20_000, radars_load(3, r00=True)), (20_600, is_open(0)),
              (30_000, radars_load(4, r00=False)), (31_100, is_open()),
              (40_000, radars_load(5, r00=True)), (40_600, is_open(0))]
    controls, idles, passed, logged, _ = run_ports(events, until=60_000)
    assert since(20_000, controls) == [(20_000, 0, False), (20_500, 0, True), (31_000, 0, False),
                                       (40_000, 0, False), (40_500, 0, True)]
    assert since(20_000, idles) == [(30_000, RADAR_00)]
    assert since(20_000, passed) == [(22_500, 3), (30_000, 4), (42_500, 5)]
    assert logged == []


@needs_node
@pytest.mark.parametrize("enabled", ["true", 1])
def test_only_true_turns_a_radar_on(enabled):
    controls, idles, passed, logged, _ = run_ports([(0, is_open(0)), (200, radars_load(1, r00=enabled))], until=60_000)
    assert controls == [*UNUSED_CLOSED, (4200, 0, False)]
    assert idles == [(3200, RADAR_00)]
    assert passed == [(3200, 1)]
    assert logged == []


@needs_node
@pytest.mark.parametrize("port_open", ["true", 1])
def test_only_true_says_a_port_is_open(port_open):
    world = ("world", {"tm_status": {"radars": {RADAR_00: {"port_open": port_open}}}})
    controls, idles, passed, logged, _ = run_ports([(0, world), (200, radars_load(1, r00=True))], until=60_000)
    assert controls == [(3200, 0, False), *UNUSED_CLOSED, (3700, 0, True)]
    assert idles == []
    assert passed == [(5700, 1)]
    assert logged == []


@needs_node
def test_a_second_radar_is_started_on_its_own_output_and_holds_the_load():
    events = [(0, is_open(0)), (200, radars_load(1, r00=True, r01=True))]
    controls, idles, passed, logged, _ = run_ports(events, until=60_000)
    assert controls == [*UNUSED_CLOSED, (3700, 1, True)]
    assert idles == []
    assert passed == [(5700, 1)]
    assert logged == []


@needs_node
def test_a_newer_load_replaces_one_that_waits():
    events = [(0, is_open()), (200, radars_load(1, r00=True)), (4000, radars_load(2, r00=True))]
    _, _, passed, logged, _ = run_ports(events, until=60_000)
    assert passed == [(5700, 2)]
    assert logged == []


@needs_node
def test_a_storm_of_loads_keeps_the_spacing():
    # 20 loads 100 ms apart, 00 off and on in turn, ending on; the port's status follows what the node sends
    storm = [(10_000 + 100 * k, radars_load(2 + k, r00=k % 2 == 1)) for k in range(20)]
    turned = [(11_000, 0, False), (12_000, 0, False), (12_500, 0, True)]
    world = [(at + 100, is_open(0) if enabled else is_open()) for at, _, enabled in turned]
    events = sorted([(0, is_open(0)), (200, radars_load(1, r00=True)), *storm, *world], key=lambda each: each[0])
    controls, idles, passed, logged, _ = run_ports(events, until=60_000)
    assert since(10_000, controls) == turned
    # a start only 500 ms after a stop of the same port, and nothing for that port in the 2 s after a start
    port = [(at, enabled) for at, index, enabled in controls if index == 0]
    for k, (at, enabled) in enumerate(port):
        if enabled:
            assert k > 0 and port[k - 1] == (at - 500, False)
            assert all(later >= at + 2000 for later, _ in port[k + 1:])
    assert idles == [(10_000, RADAR_00)]
    # a load that turns the radar off passes at once; of the ones that turn it on only the last does, 2 s after the
    # start
    off = [(at, msg["load"]) for k, (at, msg) in enumerate(storm) if k % 2 == 0]
    assert since(10_000, passed) == [*off, (14_500, 21)]
    assert logged == []


@needs_node
@pytest.mark.parametrize("payload", [{"sensors": {}}, None, {"sensors": {"radars": [{"enabled": True}]}}],
                         ids=["no radars", "no config", "a list"])
def test_a_config_without_radars_closes_every_port(payload):
    events = [(0, is_open(0)), (200, {**radars_load(1), "payload": payload})]
    controls, idles, passed, logged, _ = run_ports(events, until=60_000)
    assert controls == [*UNUSED_CLOSED, (4200, 0, False)]
    assert idles == [(3200, RADAR_00)]
    assert passed == [(3200, 1)]
    assert logged == []


@needs_node
def test_a_change_of_the_clock_changes_nothing():
    events = sorted([*ON_AND_ABSENT, (3300, clock_step(3_600_000)), (3600, clock_step(-7_200_000))],
                    key=lambda each: each[0])
    assert run_ports(events, until=60_000)[:4] == run_ports(ON_AND_ABSENT, until=60_000)[:4]
    assert "Date" not in named(json.loads(FLOWS.read_text()), PORTS_NAME)["func"]


@needs_node
def test_a_deploy_empties_the_record():
    # every serial node is built again and has tried its port again, so what the node remembers holds no more
    left = {"state": {"starting": False, "held": None, "ports": {
        name: {"want": False, "stopped": True, "started": False, "busy": False} for name in RADAR_NAMES}}}
    controls, idles, passed, logged, _ = run_ports([(0, is_open(0)), (200, radars_load(1, r00=True))], until=60_000,
                                                   context=left)
    assert controls == UNUSED_CLOSED
    assert idles == []
    assert passed == [(3200, 1)]
    assert logged == []


def test_the_port_node_sits_between_the_config_link_and_the_guard():
    flows = json.loads(FLOWS.read_text())
    by_id = {node["id"]: node for node in flows}
    ports = named(flows, PORTS_NAME)
    guard, tag = guard_nodes()
    assert (ports["type"], ports["outputs"], ports["z"]) == ("function", 6, tab_id(flows, "capture-radar"))
    assert by_id[INIT_CONFIG_LINK_IN]["wires"] == [[ports["id"]]]
    assert ports["wires"] == [[control] for control in PORT_CONTROLS] + [[RADAR_DIRECTOR_IN], [guard["id"]]]
    # nothing but the port node and the round's tag reaches the guard
    assert sorted(node["id"] for node in flows for output in node.get("wires") or [] if guard["id"] in output) == \
        sorted([ports["id"], tag["id"]])


def test_each_port_control_holds_its_radars_port():
    flows = json.loads(FLOWS.read_text())
    by_id = {node["id"]: node for node in flows}
    for index, control_id in enumerate(PORT_CONTROLS):
        control = by_id[control_id]
        assert control["type"] == "serial control"
        port = by_id[control["serial"]]
        assert (port["type"], port["serialport"]) == ("serial-port", f"${{TM_RADAR_SERIAL_PORT_0{index}}}")
        assert control["wires"] == [[]]
    assert [node["id"] for node in flows if node["type"] == "serial control"] == PORT_CONTROLS


# The serial module holds a write to a stopped port for ever, and "every minute" alone would add one each minute, so
# a message for a radar that is off becomes PI (idle mode) only while its port is open.
SEND_ENABLED = ["998194b1b9bc29ba", "6603f07036f13602", "99c67a76992c8de8", "2ea13e7fb927749d"]
PORT_OPEN = ["210c8f4e55440d47", "ad180c2820290f3e", "b029b9c52a39bb0f", "a7ecbbdee05b6152"]
SET_PI_MODE = ["17f2bd782fa7cc56", "066f88dde7da13c1", "1541dc8a3c363ce5", "975c56420517a092"]
SERIAL_OUT = ["7c7577ee1b447bf6", "97c84e89eb5bd113", "3b4f896b6f34c759", "1ad62db35274c50d"]


def test_a_radar_that_is_off_is_written_to_only_while_its_port_is_open():
    flows = json.loads(FLOWS.read_text())
    by_id = {node["id"]: node for node in flows}
    for name, enabled, is_open_id, idle, send in zip(RADAR_NAMES, SEND_ENABLED, PORT_OPEN, SET_PI_MODE, SERIAL_OUT):
        port = by_id[by_id[send]["serial"]]
        assert (by_id[send]["type"], port["serialport"]) == ("serial out", f"${{{name}}}")
        assert by_id[enabled]["property"] == f"config.sensors.radars.{name}.enabled"
        assert by_id[enabled]["wires"] == [[send], [is_open_id]]
        gate = by_id[is_open_id]
        assert (gate["type"], gate["name"], gate["outputs"]) == ("switch", "port open?", 1)
        assert (gate["property"], gate["propertyType"]) == (f"tm_status.radars.{name}.port_open", "global")
        assert gate["rules"] == [{"t": "true"}]
        assert gate["wires"] == [[idle]]
        assert by_id[idle]["wires"] == [[send]]
        # nothing else reaches "set PI mode"
        assert [node["id"] for node in flows for output in node.get("wires") or [] if idle in output] == [is_open_id]


@needs_node
def test_status_reports_the_database_size(tmp_path):
    database = tmp_path / "tmdb.sqlite"
    database.write_bytes(b"\0" * 5000)
    [step] = run_functions([status_step()], env={"TM_DATABASE_PATH_TMDB": str(database)},
                           modules=("fs",))["results"]
    body = step["result"]["payload"]
    assert body["database_bytes"] == 5000
    assert list(body)[list(body).index("schema_version") + 1] == "database_bytes"
    assert step["logged"] == []


@needs_node
@pytest.mark.parametrize("variable, exists, modules", [
    (False, True, ("fs",)),
    (True, False, ("fs",)),
    (True, True, ()),
], ids=["no-path", "no-file", "no-fs"])
def test_status_answers_without_the_database_size(tmp_path, variable, exists, modules):
    database = tmp_path / "tmdb.sqlite"
    if exists:
        database.write_bytes(b"\0" * 5000)
    env = {"TM_DATABASE_PATH_TMDB": str(database)} if variable else {}
    [step] = run_functions([status_step()], env=env, modules=modules)["results"]
    body = step["result"]["payload"]
    assert body["status"] == "ok"
    assert body["database_bytes"] is None
    assert step["logged"] == []


def keep_node():
    return named(json.loads(FLOWS.read_text()), "tm-internal: keep database copy request")


def handed_over(ticket=TICKET, body=EXACT_BODY):
    """The message the validator hands the keeper: the request under msg.databaseCopy."""
    return {"databaseCopy": {**body, "ticket": ticket}}


NO_KEY = object()


def held_request(body=EXACT_BODY, expires=None, pictures=NO_KEY, map=NO_KEY):
    """A request as the keeper holds it in database_copies, under its ticket. A request kept by older flows has no
    pictures key and no map key; one kept now has the folder's name or null, and the map part or null."""
    entry = {key: body[key] for key in ("location", "rounded_rows", "places")}
    if pictures is not NO_KEY:
        entry["pictures"] = pictures
    if map is not NO_KEY:
        entry["map"] = map
    return {**entry, "expires": time.time() * 1000 + 60000 if expires is None else expires}


@needs_node
@pytest.mark.parametrize("body", [NONE_BODY, APPROXIMATE_BODY, EXACT_BODY], ids=["none", "approximate", "exact"])
def test_keep_stores_the_request_for_ten_minutes_and_answers_204(body):
    before = time.time() * 1000
    result = run_functions([(keep_node(), handed_over(body=body))])
    [step] = result["results"]
    kept = result["global"]["database_copies"][TICKET]
    assert set(kept) == {"location", "rounded_rows", "places", "pictures", "map", "expires"}
    assert kept["pictures"] is None and kept["map"] is None
    assert (kept["location"], kept["rounded_rows"], kept["places"]) == (
        body["location"], body["rounded_rows"], body["places"])
    assert 595000 <= kept["expires"] - before <= 605000
    msg = step["result"]
    assert msg["statusCode"] == 204 and msg["payload"] == "" and "databaseCopy" not in msg
    assert "45.52" not in json.dumps(msg)
    assert step["logged"] == []


@needs_node
def test_keep_answers_that_it_took_the_pictures():
    """200 {"pictures": true} for a request with a folder, so a control app can tell flows that took it from flows
    that predate the key (they answer 204 and ignore it)."""
    other = "f" * 32
    run = run_functions([
        (keep_node(), handed_over(body={**EXACT_BODY, "pictures": NAME})),
        (keep_node(), handed_over(ticket=other, body={**EXACT_BODY, "pictures": None})),
    ])
    named_one, plain = run["results"]
    assert named_one["result"]["statusCode"] == 200 and named_one["result"]["payload"] == {"pictures": True}
    assert plain["result"]["statusCode"] == 204 and plain["result"]["payload"] == ""
    for step in (named_one, plain):
        assert "databaseCopy" not in step["result"] and step["logged"] == []
    kept = run["global"]["database_copies"]
    assert kept[TICKET]["pictures"] == NAME and kept[other]["pictures"] is None


@needs_node
@pytest.mark.parametrize("pictures, map_part, status, answer", [
    (False, False, 204, ""),
    (True, False, 200, {"pictures": True}),
    (False, True, 200, {"map": True}),
    (True, True, 200, {"pictures": True, "map": True}),
], ids=["neither", "pictures", "map", "both"])
def test_keep_answers_which_parts_it_took(pictures, map_part, status, answer):
    """The answer names each optional part these flows took, so a control app can tell them from flows that predate
    a key (they ignore it and leave it out of the answer)."""
    body = {**EXACT_BODY, "pictures": NAME if pictures else None, "map": MAP_PART if map_part else None}
    run = run_functions([(keep_node(), handed_over(body=body))])
    [step] = run["results"]
    assert step["result"]["statusCode"] == status and step["result"]["payload"] == answer
    assert "databaseCopy" not in step["result"] and step["logged"] == []
    kept = run["global"]["database_copies"][TICKET]
    assert kept["map"] == (MAP_PART if map_part else None)
    assert kept["pictures"] == (NAME if pictures else None)


@needs_node
def test_keep_drops_expired_requests_and_keeps_at_most_four():
    now = time.time() * 1000
    old = "f" * 32
    current = {f"{n:032x}": held_request(expires=now + 100000 * (n + 1)) for n in range(1, 5)}
    context = {"database_copies": {old: held_request(expires=now - 1000), **current}}
    result = run_functions([(keep_node(), handed_over())], context=context)
    kept = result["global"]["database_copies"]
    soonest = f"{1:032x}"
    assert old not in kept and soonest not in kept
    assert len(kept) == 4 and TICKET in kept
    assert set(kept) == {TICKET, f"{2:032x}", f"{3:032x}", f"{4:032x}"}


@needs_node
def test_keep_replaces_a_ticket_it_already_holds():
    context = {"database_copies": {TICKET: held_request(NONE_BODY)}}
    result = run_functions([(keep_node(), handed_over())], context=context)
    kept = result["global"]["database_copies"][TICKET]
    assert (kept["location"], kept["places"]) == ("exact", [PLACE])


def test_keep_sets_a_timer_that_matches_the_download_links_life():
    func = keep_node()["func"]
    assert "setTimeout(" in func and "600000" in func and "DownloadGrants.TTL" in func


@needs_node
def test_the_harness_ends_the_process_without_waiting_for_a_timer():
    started = time.monotonic()
    run_functions([(keep_node(), handed_over())])
    assert time.monotonic() - started < 10


LOCATION_SQL = ("UPDATE deployment SET lat = ROUND($lat, location_precision), "
                "lon = ROUND($lon, location_precision) WHERE survey_id = $survey_id "
                "AND location_precision IS NOT NULL")


def correction_chain(url):
    """The validator, the prepared statement, and the answer of a correction endpoint."""
    _, by_id, endpoints = tm_internal_endpoints()
    [[check_id]] = endpoints[url]["wires"]
    [[validate_id], _] = by_id[check_id]["wires"]
    [[query_id], _] = by_id[validate_id]["wires"]
    [[answer_id]] = by_id[query_id]["wires"]
    return by_id[validate_id], by_id[query_id], by_id[answer_id], by_id[answer_id]["wires"][0][0], by_id


def test_correction_chains_run_one_prepared_statement_and_answer_204():
    for url, name, sql in (("/tm-internal/surveys/:id/location", "re-round survey coordinates", LOCATION_SQL),
                           ("/tm-internal/deployments/:id/heading", "rewrite deployment heading",
                            "UPDATE deployment SET heading_deg = $heading_deg WHERE id = $id")):
        validator, query, answer, response_id, by_id = correction_chain(url)
        assert validator["outputs"] == 2
        assert (query["type"], query["name"], query["sqlquery"], query["mydb"]) == ("sqlite", name, "prepared", TMDB)
        assert sql_text(query) == sql
        assert (by_id[response_id]["type"], by_id[response_id]["statusCode"]) == ("http response", "")


@needs_node
@pytest.mark.parametrize("answer_url", ["/tm-internal/surveys/:id/location", "/tm-internal/deployments/:id/heading"])
def test_correction_answers_204(answer_url):
    _, _, answer, *_ = correction_chain(answer_url)
    [step] = run_functions([(answer, {"params": {}, "payload": []})])["results"]
    assert step["result"]["statusCode"] == 204 and step["result"]["payload"] == ""


def location_msg(survey_id, body):
    return {"req": {"params": {"id": survey_id}}, "payload": body}


@needs_node
@pytest.mark.parametrize("survey_id, body, detail", [
    (SURVEY_ID, {"lat": 45.52252, "lon": -122.6912}, None),
    (SURVEY_ID, {"lat": 90, "lon": -180}, None),
    (SURVEY_ID, {"lat": -90, "lon": 180}, None),
    (SURVEY_ID, {"lat": "45", "lon": -122}, "lat"),
    (SURVEY_ID, {"lat": 45, "lon": "-122"}, "lon"),
    (SURVEY_ID, {"lat": 91, "lon": 0}, "lat"),
    (SURVEY_ID, {"lat": 0, "lon": -180.5}, "lon"),
    (SURVEY_ID, {"lat": None, "lon": 0}, "lat"),
    (SURVEY_ID, {"lat": 0}, "lon"),
    (SURVEY_ID, {}, "lat"),
    (SURVEY_ID, "lat=1&lon=2", "lat"),
    (SURVEY_ID.upper(), {"lat": 45.0, "lon": -122.0}, "survey_id"),
    ("3f9a1c2e", {"lat": 45.0, "lon": -122.0}, "survey_id"),
    ("3f9a1c2e-si ", {"lat": 45.0, "lon": -122.0}, "survey_id"),
    (SURVEY_ID.upper(), {"lat": "x", "lon": "y"}, "survey_id"),
])
def test_location_correction_validates_the_id_and_the_pair(survey_id, body, detail):
    validator = named(json.loads(FLOWS.read_text()), "tm-internal: validate location correction")
    [step] = run_functions([(validator, location_msg(survey_id, body))])["results"]
    passed, refused = step["result"]
    if detail is None:
        assert refused is None
        assert passed["params"] == {"$survey_id": survey_id, "$lat": body["lat"], "$lon": body["lon"]}
        return
    assert passed is None
    assert refused["statusCode"] == 400 and refused["payload"] == bad_request(detail)


DEPLOYMENT_ID = "1761800000000-0a1b2c3d-d"


@needs_node
@pytest.mark.parametrize("deployment_id, body, detail, stored", [
    (DEPLOYMENT_ID, {"heading_deg": 45}, None, 45),
    (DEPLOYMENT_ID, {"heading_deg": 0}, None, 0),
    (DEPLOYMENT_ID, {"heading_deg": 359}, None, 359),
    (DEPLOYMENT_ID, {"heading_deg": 90.0}, None, 90),
    (DEPLOYMENT_ID, {"heading_deg": None}, None, None),
    (DEPLOYMENT_ID, {"heading_deg": 360}, "heading_deg", None),
    (DEPLOYMENT_ID, {"heading_deg": -1}, "heading_deg", None),
    (DEPLOYMENT_ID, {"heading_deg": 45.5}, "heading_deg", None),
    (DEPLOYMENT_ID, {"heading_deg": "45"}, "heading_deg", None),
    (DEPLOYMENT_ID, {"heading_deg": "ne"}, "heading_deg", None),
    (DEPLOYMENT_ID, {"heading_deg": True}, "heading_deg", None),
    (DEPLOYMENT_ID, {"heading_deg": False}, "heading_deg", None),
    (DEPLOYMENT_ID, {"heading_deg": [45]}, "heading_deg", None),
    (DEPLOYMENT_ID, {"bearing": "ne"}, "heading_deg", None),
    (DEPLOYMENT_ID, {}, "heading_deg", None),
    (DEPLOYMENT_ID, "heading_deg=45", "heading_deg", None),
    ("1761800000000-0A1B2C3D-d", {"heading_deg": 45}, "deployment_id", None),
    ("0a1b2c3d-d", {"heading_deg": 45}, "deployment_id", None),
    ("x-1761800000000-0a1b2c3d-d", {"heading_deg": 45}, "deployment_id", None),
    ("1761800000000-0a1b2c3d-d ", {"heading_deg": 45}, "deployment_id", None),
    ("1761800000000-0a1b2c3d-d", {"heading_deg": 360}, "heading_deg", None),
    ("nope", {"heading_deg": 360}, "deployment_id", None),
])
def test_heading_correction_validates_the_id_and_the_heading(deployment_id, body, detail, stored):
    validator = named(json.loads(FLOWS.read_text()), "tm-internal: validate heading correction")
    msg = {"req": {"params": {"id": deployment_id}}, "payload": body}
    [step] = run_functions([(validator, msg)])["results"]
    passed, refused = step["result"]
    if detail is None:
        assert refused is None
        assert passed["params"] == {"$id": deployment_id, "$heading_deg": stored}
        return
    assert passed is None
    assert refused["statusCode"] == 400 and refused["payload"] == bad_request(detail)


FULL_MOUNTING = {"heading_deg": 40, "pitch_deg": 15, "height_m": 3.66, "view_distance_m": 13.66, "mount": "pole",
                 "road_angle_deg": 20.0}
MOUNTING_PARAMS = ("$heading_deg", "$pitch_deg", "$height_m", "$view_distance_m", "$mount", "$road_angle_deg")


def mounting_body(**changes):
    return {**FULL_MOUNTING, **changes}


def without(body, key):
    return {name: value for name, value in body.items() if name != key}


@needs_node
@pytest.mark.parametrize("deployment_id, body, detail", [
    (DEPLOYMENT_ID, mounting_body(), None),
    (DEPLOYMENT_ID, {key: None for key in FULL_MOUNTING}, None),
    (DEPLOYMENT_ID, mounting_body(heading_deg=0, pitch_deg=0, view_distance_m=0), None),
    (DEPLOYMENT_ID, mounting_body(heading_deg=359, pitch_deg=90, height_m=100, view_distance_m=1000), None),
    (DEPLOYMENT_ID, mounting_body(pitch_deg=14.9, height_m=3.67, view_distance_m=13.66, mount="a_" * 16), None),
    (DEPLOYMENT_ID, mounting_body(mount="x" * 32), None),
    (DEPLOYMENT_ID, without(mounting_body(), "heading_deg"), "heading_deg"),
    (DEPLOYMENT_ID, without(mounting_body(), "pitch_deg"), "pitch_deg"),
    (DEPLOYMENT_ID, without(mounting_body(), "height_m"), "height_m"),
    (DEPLOYMENT_ID, without(mounting_body(), "view_distance_m"), "view_distance_m"),
    (DEPLOYMENT_ID, without(mounting_body(), "mount"), "mount"),
    (DEPLOYMENT_ID, without(mounting_body(), "road_angle_deg"), "road_angle_deg"),
    (DEPLOYMENT_ID, mounting_body(road_angle_deg=0), None),
    (DEPLOYMENT_ID, mounting_body(road_angle_deg=89), None),
    (DEPLOYMENT_ID, mounting_body(road_angle_deg=90), "road_angle_deg"),
    (DEPLOYMENT_ID, mounting_body(road_angle_deg=89.06), "road_angle_deg"),
    (DEPLOYMENT_ID, mounting_body(road_angle_deg=-0.06), "road_angle_deg"),
    (DEPLOYMENT_ID, mounting_body(road_angle_deg=-1), "road_angle_deg"),
    (DEPLOYMENT_ID, mounting_body(road_angle_deg="20"), "road_angle_deg"),
    (DEPLOYMENT_ID, mounting_body(road_angle_deg=True), "road_angle_deg"),
    (DEPLOYMENT_ID, mounting_body(road_angle_deg=[20]), "road_angle_deg"),
    (DEPLOYMENT_ID, mounting_body(road_angle_deg=90, mount="Pole"), "mount"),
    (DEPLOYMENT_ID, {}, "heading_deg"),
    (DEPLOYMENT_ID, "heading_deg=40", "heading_deg"),
    (DEPLOYMENT_ID, mounting_body(heading_deg=360), "heading_deg"),
    (DEPLOYMENT_ID, mounting_body(heading_deg=-1), "heading_deg"),
    (DEPLOYMENT_ID, mounting_body(heading_deg=40.5), "heading_deg"),
    (DEPLOYMENT_ID, mounting_body(pitch_deg=90.06), "pitch_deg"),
    (DEPLOYMENT_ID, mounting_body(pitch_deg=-0.05), "pitch_deg"),
    (DEPLOYMENT_ID, mounting_body(height_m=0), "height_m"),
    (DEPLOYMENT_ID, mounting_body(height_m=0.004), "height_m"),
    (DEPLOYMENT_ID, mounting_body(height_m=100.006), "height_m"),
    (DEPLOYMENT_ID, mounting_body(view_distance_m=-0.005), "view_distance_m"),
    (DEPLOYMENT_ID, mounting_body(view_distance_m=1000.006), "view_distance_m"),
    (DEPLOYMENT_ID, mounting_body(mount=""), "mount"),
    (DEPLOYMENT_ID, mounting_body(mount="Pole"), "mount"),
    (DEPLOYMENT_ID, mounting_body(mount="x" * 33), "mount"),
    (DEPLOYMENT_ID, mounting_body(mount="a b"), "mount"),
    (DEPLOYMENT_ID, mounting_body(mount=5), "mount"),
    (DEPLOYMENT_ID, mounting_body(heading_deg="40"), "heading_deg"),
    (DEPLOYMENT_ID, mounting_body(pitch_deg="40"), "pitch_deg"),
    (DEPLOYMENT_ID, mounting_body(height_m="3.66"), "height_m"),
    (DEPLOYMENT_ID, mounting_body(view_distance_m="13"), "view_distance_m"),
    (DEPLOYMENT_ID, mounting_body(pitch_deg=True), "pitch_deg"),
    (DEPLOYMENT_ID, mounting_body(height_m=False), "height_m"),
    (DEPLOYMENT_ID, mounting_body(view_distance_m=[1]), "view_distance_m"),
    (DEPLOYMENT_ID, mounting_body(pitch_deg="40", height_m=0), "pitch_deg"),
    ("1761800000000-0A1B2C3D-d", mounting_body(), "deployment_id"),
    ("0a1b2c3d-d", mounting_body(), "deployment_id"),
    ("1761800000000-0a1b2c3d-d ", mounting_body(), "deployment_id"),
    ("nope", mounting_body(heading_deg=360), "deployment_id"),
])
def test_mounting_correction_is_validated(deployment_id, body, detail):
    validator = named(json.loads(FLOWS.read_text()), "tm-internal: validate mounting correction")
    msg = {"req": {"params": {"id": deployment_id}}, "payload": body}
    [step] = run_functions([(validator, msg)])["results"]
    passed, refused = step["result"]
    if detail is None:
        assert refused is None
        assert list(passed["params"]) == ["$id", *MOUNTING_PARAMS]
        assert passed["params"]["$id"] == deployment_id
        assert {name[1:]: value for name, value in passed["params"].items() if name != "$id"} == body
        return
    assert passed is None
    assert refused["statusCode"] == 400 and refused["payload"] == bad_request(detail)
    assert json.dumps(body) not in json.dumps(refused["payload"])


@needs_node
def test_mounting_correction_rounds_as_the_defaults_node_does():
    """The same limits, checked after rounding (one decimal for tilt, two for lengths), so the two never disagree."""
    validator = named(json.loads(FLOWS.read_text()), "tm-internal: validate mounting correction")
    for given, stored in (((14.96, 3.665, 13.664, 20.04), (15.0, 3.67, 13.66, 20.0)),
                          ((90.04, 100.004, 1000.004, 89.04), (90.0, 100.0, 1000.0, 89.0)),
                          ((-0.04, 0.005, -0.004, -0.04), (0, 0.01, 0, 0))):
        body = mounting_body(pitch_deg=given[0], height_m=given[1], view_distance_m=given[2], road_angle_deg=given[3])
        [step] = run_functions([(validator, {"req": {"params": {"id": DEPLOYMENT_ID}}, "payload": body})])["results"]
        params = step["result"][0]["params"]
        assert (params["$pitch_deg"], params["$height_m"], params["$view_distance_m"],
                params["$road_angle_deg"]) == stored


def test_mounting_correction_runs_one_prepared_statement_and_answers_204():
    validator, query, answer, response_id, by_id = correction_chain("/tm-internal/deployments/:id/mounting")
    assert validator["outputs"] == 2
    assert (query["type"], query["name"], query["sqlquery"], query["mydb"]) == (
        "sqlite", "rewrite deployment mounting", "prepared", TMDB)
    assert sql_text(query) == ("UPDATE deployment SET heading_deg = $heading_deg, pitch_deg = $pitch_deg, "
                               "height_m = $height_m, view_distance_m = $view_distance_m, mount = $mount, "
                               "road_angle_deg = $road_angle_deg WHERE id = $id")
    assert (by_id[response_id]["type"], by_id[response_id]["statusCode"]) == ("http response", "")
    assert answer["name"] == "tm-internal: answer mounting correction"


@needs_node
def test_mounting_correction_answers_204():
    _, _, answer, *_ = correction_chain("/tm-internal/deployments/:id/mounting")
    [step] = run_functions([(answer, {"params": {}, "payload": []})])["results"]
    assert step["result"]["statusCode"] == 204 and step["result"]["payload"] == ""


def test_the_mounting_correction_leaves_the_heading_correction_alone():
    validator, query, *_ = correction_chain("/tm-internal/deployments/:id/heading")
    assert validator["name"] == "tm-internal: validate heading correction"
    assert query["name"] == "rewrite deployment heading"


TIMEZONE_SQL = "UPDATE deployment SET timezone = $timezone WHERE survey_id = $survey_id"


def test_timezone_correction_runs_one_prepared_statement_and_answers_204():
    validator, query, answer, response_id, by_id = correction_chain("/tm-internal/surveys/:id/timezone")
    assert validator["outputs"] == 2
    assert (query["type"], query["name"], query["sqlquery"], query["mydb"]) == (
        "sqlite", "rewrite survey timezone", "prepared", TMDB)
    assert sql_text(query) == TIMEZONE_SQL
    assert (by_id[response_id]["type"], by_id[response_id]["statusCode"]) == ("http response", "")
    assert answer["name"] == "tm-internal: answer timezone correction"


@needs_node
def test_timezone_correction_answers_204():
    _, _, answer, *_ = correction_chain("/tm-internal/surveys/:id/timezone")
    [step] = run_functions([(answer, {"params": {}, "payload": []})])["results"]
    assert step["result"]["statusCode"] == 204 and step["result"]["payload"] == ""


def test_timezone_statement_is_in_the_database_error_catch():
    flows = json.loads(FLOWS.read_text())
    query = named(flows, "rewrite survey timezone")
    catch = named(flows, "catch: tm-internal query errors")
    assert query["id"] in catch["scope"] and query["g"] == catch["g"]


@needs_node
@pytest.mark.parametrize("survey_id, body, zone, detail", [
    (SURVEY_ID, {"timezone": "America/New_York"}, "America/New_York", None),
    (SURVEY_ID, {"timezone": None}, None, None),
    (SURVEY_ID, {"timezone": " Asia/Tokyo "}, "Asia/Tokyo", None),
    (SURVEY_ID, {"timezone": "UTC"}, "UTC", None),
    (SURVEY_ID, {"timezone": "Etc/GMT+5"}, "Etc/GMT+5", None),
    (SURVEY_ID, {"timezone": "America/Argentina/Buenos_Aires"}, "America/Argentina/Buenos_Aires", None),
    (SURVEY_ID, {"timezone": "x" * 64}, "x" * 64, None),
    (SURVEY_ID, {}, None, "timezone"),
    (SURVEY_ID, {"zone": "Europe/Berlin"}, None, "timezone"),
    (SURVEY_ID, "timezone=Europe/Berlin", None, "timezone"),
    (SURVEY_ID, {"timezone": 5}, None, "timezone"),
    (SURVEY_ID, {"timezone": True}, None, "timezone"),
    (SURVEY_ID, {"timezone": ["Europe/Berlin"]}, None, "timezone"),
    (SURVEY_ID, {"timezone": ""}, None, "timezone"),
    (SURVEY_ID, {"timezone": "   "}, None, "timezone"),
    (SURVEY_ID, {"timezone": "not a zone!"}, None, "timezone"),
    (SURVEY_ID, {"timezone": "../../etc/passwd"}, None, "timezone"),
    (SURVEY_ID, {"timezone": "A/B/C/D"}, None, "timezone"),
    (SURVEY_ID, {"timezone": "Europe/"}, None, "timezone"),
    (SURVEY_ID, {"timezone": "x" * 65}, None, "timezone"),
    (SURVEY_ID.upper(), {"timezone": "Europe/Berlin"}, None, "survey_id"),
    ("3f9a1c2e", {"timezone": "Europe/Berlin"}, None, "survey_id"),
    ("3f9a1c2e-si ", {"timezone": "Europe/Berlin"}, None, "survey_id"),
    (SURVEY_ID.upper(), {"timezone": 5}, None, "survey_id"),
])
def test_timezone_correction_is_validated(survey_id, body, zone, detail):
    validator = named(json.loads(FLOWS.read_text()), "tm-internal: validate timezone correction")
    msg = {"req": {"params": {"id": survey_id}}, "payload": body}
    [step] = run_functions([(validator, msg)])["results"]
    passed, refused = step["result"]
    if detail is None:
        assert refused is None
        assert passed["params"] == {"$survey_id": survey_id, "$timezone": zone}
        return
    assert passed is None
    assert refused["statusCode"] == 400 and refused["payload"] == bad_request(detail)
    assert json.dumps(body) not in json.dumps(refused["payload"])


def test_timezone_correction_rewrites_every_row_of_the_place():
    query = named(json.loads(FLOWS.read_text()), "rewrite survey timezone")
    con = sqlite3.connect(":memory:")
    con.executescript(SCHEMA_SQL.read_text())
    for deployment_id, ended, survey_id, zone in (("open-d", None, SURVEY_ID, "Asia/Tokyo"),
                                                  ("closed-d", 1761800005000, SURVEY_ID, None),
                                                  ("other-d", None, "7b2e9d41-si", "Asia/Tokyo")):
        con.execute("INSERT INTO deployment (id, entryStartDateTime, entryEndDateTime, sensorType, sensorName, "
                    "survey_id, timezone) VALUES (?, 1761800000000, ?, 'cameras', 'x', ?, ?)",
                    (deployment_id, ended, survey_id, zone))
    con.execute(query["sql"], {"survey_id": SURVEY_ID, "timezone": "Europe/Berlin"})
    zones = dict(con.execute("SELECT id, timezone FROM deployment"))
    assert zones == {"open-d": "Europe/Berlin", "closed-d": "Europe/Berlin", "other-d": "Asia/Tokyo"}
    con.execute(query["sql"], {"survey_id": SURVEY_ID, "timezone": None})
    zones = dict(con.execute("SELECT id, timezone FROM deployment"))
    assert zones == {"open-d": None, "closed-d": None, "other-d": "Asia/Tokyo"}


def recorded_database():
    con = sqlite3.connect(":memory:")
    con.executescript(SCHEMA_SQL.read_text())
    start = 1761800000000
    rows = [("c-open", "cameras", None, "3f9a1c2e-si"), ("c-quiet", "cameras", None, "3f9a1c2e-si"),
            ("r-open", "radars", None, "3f9a1c2e-si"), ("r-quiet", "radars", None, "3f9a1c2e-si"),
            ("r-old", "radars", None, "3f9a1c2e-si"), ("r-day", "radars", None, "3f9a1c2e-si"),
            ("a-open", "airquality_monitors", None, "3f9a1c2e-si"),
            ("c-closed", "cameras", start + 5000, "3f9a1c2e-si"), ("c-other", "cameras", None, "7b2e9d41-si")]
    for deployment_id, sensor_type, ended, survey_id in rows:
        con.execute("INSERT INTO deployment (id, entryStartDateTime, entryEndDateTime, sensorType, sensorName, "
                    "survey_id) VALUES (?, ?, ?, ?, 'x', ?)", (deployment_id, start, ended, sensor_type, survey_id))
    for deployment_id in ("c-open", "c-closed", "c-other"):
        con.execute("INSERT INTO events (id, camera, deployment_id) VALUES (?, 'camera_1', ?)",
                    ("e-" + deployment_id, deployment_id))
    seconds = start / 1000.0
    for deployment_id, time in (("r-open", seconds + 60), ("r-old", seconds - 86401), ("r-day", seconds - 86399),
                                ("a-open", seconds + 60)):
        con.execute("INSERT INTO radar_dov (time, deployment_id) VALUES (?, ?)", (time, deployment_id))
    con.row_factory = sqlite3.Row
    return con


def test_survey_recorded_statement():
    query = named(json.loads(FLOWS.read_text()), "read survey recorded")
    assert sql_text(query) == RECORDED_SQL
    con = recorded_database()
    rows = {row["id"]: row["recorded"] for row in con.execute(query["sql"], {"survey_id": "3f9a1c2e-si"})}
    assert rows == {"c-open": 1, "c-quiet": 0, "r-open": 1, "r-quiet": 0, "r-old": 0, "r-day": 1, "a-open": None}
    plan = " ".join(row[3] for row in con.execute("EXPLAIN QUERY PLAN " + query["sql"], {"survey_id": "x"}))
    assert "radar_dov" in plan and "time" in plan


@needs_node
@pytest.mark.parametrize("rows, expected", [
    ([{"id": "a-d", "recorded": 1}, {"id": "b-d", "recorded": 0}, {"id": "c-d", "recorded": None}],
     {"a-d": True, "b-d": False, "c-d": None}),
    ([{"id": "a-d", "recorded": 1}], {"a-d": True}),
    ([], {}),
], ids=["all-three", "one", "none"])
def test_survey_recorded_answer(rows, expected):
    msg = {"params": {"$survey_id": SURVEY_ID}, "payload": rows}
    [step] = run_functions([(shape("/tm-internal/surveys/:id/recorded"), msg)])["results"]
    assert step["result"]["payload"] == {"deployments": expected}
    assert step["result"].get("statusCode") in (None, 200)


def counted_database():
    """Open camera rows at 3f9a1c2e-si: c-counted (an event with ["zone_capture","zone_near"]), c-other-zone
    (["zone_near"]), c-null (entered_zones NULL), c-empty ('[]'), c-quiet (no event), c-twice (two open rows, one with a
    counting event). Also: a closed row of c-quiet with a counting event, c-elsewhere open at 7b2e9d41-si with one,
    and an open radars row."""
    con = sqlite3.connect(":memory:")
    con.executescript(SCHEMA_SQL.read_text())
    start = 1761800000000
    rows = [("c-counted-d", "cameras", "c-counted", None, SURVEY_ID),
            ("c-other-zone-d", "cameras", "c-other-zone", None, SURVEY_ID),
            ("c-null-d", "cameras", "c-null", None, SURVEY_ID),
            ("c-empty-d", "cameras", "c-empty", None, SURVEY_ID),
            ("c-quiet-d", "cameras", "c-quiet", None, SURVEY_ID),
            ("c-quiet-closed-d", "cameras", "c-quiet", start + 5000, SURVEY_ID),
            ("c-twice-1-d", "cameras", "c-twice", None, SURVEY_ID),
            ("c-twice-2-d", "cameras", "c-twice", None, SURVEY_ID),
            ("c-elsewhere-d", "cameras", "c-elsewhere", None, "7b2e9d41-si"),
            ("r-open-d", "radars", "r-open", None, SURVEY_ID)]
    for deployment_id, sensor_type, name, ended, survey_id in rows:
        con.execute("INSERT INTO deployment (id, entryStartDateTime, entryEndDateTime, sensorType, sensorName, "
                    "survey_id) VALUES (?, ?, ?, ?, ?, ?)", (deployment_id, start, ended, sensor_type, name, survey_id))
    counting = '["zone_capture","zone_near"]'
    for deployment_id, zones in (("c-counted-d", counting), ("c-other-zone-d", '["zone_near"]'), ("c-null-d", None),
                                 ("c-empty-d", "[]"), ("c-quiet-closed-d", counting), ("c-twice-2-d", counting),
                                 ("c-elsewhere-d", counting), ("r-open-d", counting)):
        con.execute("INSERT INTO events (id, camera, deployment_id, entered_zones) VALUES (?, 'camera_1', ?, ?)",
                    ("e-" + deployment_id, deployment_id, zones))
    con.row_factory = sqlite3.Row
    return con


def test_survey_counted_statement():
    query = named(json.loads(FLOWS.read_text()), "read survey counted")
    assert sql_text(query) == COUNTED_SQL
    con = counted_database()
    rows = {row["camera"]: row["counted"] for row in con.execute(query["sql"], {"survey_id": "3f9a1c2e-si"})}
    assert rows == {"c-counted": 1, "c-other-zone": 0, "c-null": 0, "c-empty": 0, "c-quiet": 0, "c-twice": 1}
    plan = " ".join(row[3] for row in con.execute("EXPLAIN QUERY PLAN " + query["sql"], {"survey_id": "x"}))
    assert "index_events_deployment_id" in plan


def test_first_count_uses_the_dashboards_zone_test():
    flows = json.loads(FLOWS.read_text())
    test = "entered_zones LIKE '%zone_capture%'"
    assert test in named(flows, "read survey counted")["sql"]
    assert test in next(n for n in flows if n["id"] == "170ddffb726db9e0")["func"]


@needs_node
@pytest.mark.parametrize("rows, expected", [
    ([{"camera": "a", "counted": 1}, {"camera": "b", "counted": 0}], {"a": True, "b": False}),
    ([], {}),
], ids=["two", "none"])
def test_survey_counted_answer(rows, expected):
    msg = {"params": {"$survey_id": SURVEY_ID}, "payload": rows}
    [step] = run_functions([(shape("/tm-internal/surveys/:id/counted"), msg)])["results"]
    assert step["result"]["payload"] == {"cameras": expected}
    assert step["result"].get("statusCode") in (None, 200)


def test_the_old_bearing_correction_path_is_gone():
    flows = json.loads(FLOWS.read_text())
    assert not [node for node in flows if node["type"] == "http in" and node.get("url", "").endswith("/bearing")]


def test_survey_usage_counts_rows_without_a_survey():
    query = named(json.loads(FLOWS.read_text()), "read survey usage")
    sql = sql_text(query)
    assert "WHERE" not in sql.upper()
    assert sql.endswith("GROUP BY survey_id")
    answer = named(json.loads(FLOWS.read_text()), "tm-internal: answer survey usage")
    assert "no survey" in answer["func"]


# capture-events' "append config" maps Frigate's camera name to the sensors.cameras key, from the map "init config
# defaults" builds on each load. Frigate's name stays on the device: it is never in a log line, and every node after
# "append config" sees the key.

APPEND_CONFIG = "8eaa1d06a29a5d2b"  # append config, deployment properties
UNLISTED_WARNING = ("An event from a Frigate camera that config.yml doesn't list was dropped. "
                    "Open the control app's Cameras page.")


def node_by_id(node_id):
    [node] = [node for node in json.loads(FLOWS.read_text()) if node["id"] == node_id]
    return node


def config_with_cameras(cameras):
    config = new_device_config()
    config["sensors"]["cameras"] = cameras
    return config


def load_config(config, context=None):
    """Run init config defaults on config; returns its step and the global context with global.config set, as
    "set global.config" does after a load."""
    run = run_functions([(node_by_id(INIT_DEFAULTS), {"payload": config})], context=context)
    [step] = run["results"]
    return step, {**run["global"], "config": step["result"]["payload"]}


def frigate_event(camera, payload=None):
    return {"frigate_event": {"camera": camera, "id": "1.0-abc"}, "payload": {} if payload is None else payload}


def frigate_payload(camera, **parts):
    """msg.payload as Frigate sends an end message: the event's state before and after, each with the camera."""
    return {"type": "end", "before": {"camera": camera, "id": "1.0-abc"}, "after": {"camera": camera, "id": "1.0-abc"},
            **parts}


def append_events(cameras, context, payload=None):
    """Run append config on one event per camera, in one run; returns the steps and the global context after."""
    append = node_by_id(APPEND_CONFIG)
    run = run_functions([(append, frigate_event(camera, payload)) for camera in cameras], context=context)
    return run["results"], run["global"]


def append_config(config, camera, context=None, payload=None):
    _, context = load_config(config, context)
    [step], context = append_events([camera], context, payload)
    return step, context


@needs_node
def test_init_defaults_maps_frigate_names_to_keys():
    config = config_with_cameras({
        "camera_1_3fa9c2": {"frigate_camera": "oak_ave_wide"},
        "picam_h265": {},
        "main_st": {"frigate_camera": ""},
    })
    step, context = load_config(config)
    assert context["frigate_cameras"] == {"oak_ave_wide": "camera_1_3fa9c2", "picam_h265": "picam_h265",
                                          "main_st": "main_st"}
    assert context["camera_labels"] == {"camera_1_3fa9c2": "camera_1_3fa9c2 (oak_ave_wide)",
                                        "picam_h265": "picam_h265", "main_st": "main_st"}
    assert context["tm_warned"] == {}
    assert "frigate_cameras" not in step["result"]["payload"] and "camera_labels" not in step["result"]["payload"]
    # The payload becomes global.config: Frigate's names live only in the two maps.
    stored = json.dumps(step["result"]["payload"])
    assert "oak_ave_wide" not in stored and "frigate_camera" not in stored
    assert step["logged"] == []


@needs_node
def test_a_duplicate_frigate_camera_is_a_config_error_that_names_only_keys():
    config = config_with_cameras({
        "camera_1_3fa9c2": {"frigate_camera": "oak_ave_wide", "enabled": True},
        "camera_2_b07e11": {"frigate_camera": "oak_ave_wide", "enabled": True},
    })
    step, context = load_config(config)
    assert context["frigate_cameras"] == {"oak_ave_wide": "camera_1_3fa9c2"}
    [(level, text, with_msg)] = [entry for entry in step["logged"] if "same Frigate camera" in entry[1]]
    assert (level, with_msg) == ("error", True) and "oak_ave_wide" not in text
    assert "camera_1_3fa9c2" in text and "camera_2_b07e11" in text
    assert all("oak_ave_wide" not in text for _, text, _ in step["logged"])


@needs_node
def test_append_config_records_the_key_not_frigates_name():
    config = config_with_cameras({
        "camera_1_3fa9c2": {"frigate_camera": "oak_ave_wide", "enabled": True,
                            "camera_radar": "TM_RADAR_SERIAL_PORT_00"},
    })
    step, _ = append_config(config, "oak_ave_wide")
    assert step["result"]["frigate_event"]["camera"] == "camera_1_3fa9c2"
    assert step["result"]["enabled"] is True and step["result"]["radarEnabled"] is True
    assert step["result"]["frigate_event"]["radarName"] == "TM_RADAR_SERIAL_PORT_00"
    assert "oak_ave_wide" not in json.dumps(step["result"])
    assert step["logged"] == []


@needs_node
def test_append_config_puts_the_key_on_the_whole_frigate_message():
    """msg.payload.before and .after carried Frigate's name on, and "match radar speed to event" keeps
    the whole payload. In the live flow frigate_event is the same object as payload.after; here they are separate."""
    config = config_with_cameras({"camera_1_3fa9c2": {"frigate_camera": "oak_ave_wide", "enabled": True}})
    step, _ = append_config(config, "oak_ave_wide", payload=frigate_payload("oak_ave_wide"))
    result = step["result"]
    assert "oak_ave_wide" not in json.dumps(result)
    assert result["frigate_event"]["camera"] == "camera_1_3fa9c2"
    assert result["payload"]["before"]["camera"] == "camera_1_3fa9c2"
    assert result["payload"]["after"]["camera"] == "camera_1_3fa9c2"
    assert result["payload"]["after"]["id"] == "1.0-abc" and set(result["payload"]) == {"type", "before", "after"}


@needs_node
@pytest.mark.parametrize("payload", [
    {}, {"type": "end", "before": None, "after": None}, {"type": "end", "before": None, "after": {"id": "1.0-abc"}},
    {"type": "end", "before": "x", "after": []},
], ids=["no-before-after", "null", "after-without-camera", "not-objects"])
def test_append_config_survives_a_payload_without_before_and_after(payload):
    config = config_with_cameras({"camera_1_3fa9c2": {"frigate_camera": "oak_ave_wide", "enabled": True}})
    step, _ = append_config(config, "oak_ave_wide", payload=payload)
    assert step["result"]["frigate_event"]["camera"] == "camera_1_3fa9c2"
    assert step["result"]["payload"] == payload  # nothing added, nothing removed
    assert step["logged"] == []


@needs_node
def test_an_event_from_an_unlisted_camera_is_dropped_without_throwing():
    """Issue #54."""
    step, _ = append_config(new_device_config(), "oak_ave_tele")
    assert step["result"] is None


@needs_node
def test_unknown_camera_warns_once_per_config_load():
    """Review Focus 4: a busy road on an unlisted camera logs one warning per config load, and it names no camera."""
    _, context = load_config(new_device_config())
    steps, _ = append_events(["oak_ave_tele", "main_st", "oak_ave_tele"], context)
    assert [step["result"] for step in steps] == [None, None, None]
    all_logged = [entry for step in steps for entry in step["logged"]]
    assert [text for level, text, _ in all_logged if level == "warn"] == [UNLISTED_WARNING]


@needs_node
def test_a_missing_radar_is_treated_like_a_disabled_one():
    """Issue #255: the event is recorded, with no radar."""
    config = config_with_cameras({
        "camera_1_3fa9c2": {"frigate_camera": "oak_ave_wide", "enabled": True,
                            "camera_radar": "TM_RADAR_SERIAL_PORT_03"},
    })
    step, _ = append_config(config, "oak_ave_wide")
    assert step["result"]["enabled"] is True and step["result"]["radarEnabled"] is False
    assert "radarName" not in step["result"]["frigate_event"]
    assert [level for level, text, _ in step["logged"] if "TM_RADAR_SERIAL_PORT_03" in text] == ["warn"]
    assert all("oak_ave_wide" not in text for _, text, _ in step["logged"])


@needs_node
def test_append_config_survives_an_empty_entry():
    """Review Focus 2: an entry with nothing under it is a camera that is off; "camera enabled?" drops its events."""
    step, _ = append_config(config_with_cameras({"main_st": None}), "main_st")
    assert step["result"] is not None and step["result"].get("enabled") is not True
    assert step["result"]["frigate_event"]["camera"] == "main_st"


@needs_node
@pytest.mark.parametrize("cameras", [None, {}], ids=["block-empty", "no-entries"])
def test_init_defaults_survives_a_cameras_block_with_no_entries(cameras):
    step, context = load_config(config_with_cameras(cameras))
    assert step["logged"] == []
    assert (context["frigate_cameras"], context["camera_labels"]) == ({}, {})


@needs_node
@pytest.mark.parametrize("camera, warning", [
    ("oak_ave_tele", UNLISTED_WARNING),
    ("oak_ave_wide", "Camera camera_1_3fa9c2 is paired with radar TM_RADAR_SERIAL_PORT_03, which isn't in config.yml; "
                     "recording its events without a radar."),
], ids=["unlisted", "missing-radar"])
def test_a_new_config_load_warns_again(camera, warning):
    """Each warning is logged once per name per config load: a second load resets tm_warned."""
    config = config_with_cameras({
        "camera_1_3fa9c2": {"frigate_camera": "oak_ave_wide", "enabled": True,
                            "camera_radar": "TM_RADAR_SERIAL_PORT_03"},
    })
    _, context = load_config(config)
    first, context = append_events([camera, camera], context)
    _, context = load_config(config, context)
    second, _ = append_events([camera, camera], context)
    for steps in (first, second):
        assert [text for step in steps for level, text, _ in step["logged"] if level == "warn"] == [warning]
    assert all(name not in text for step in second for _, text, _ in step["logged"]
               for name in ("oak_ave_wide", "oak_ave_tele"))


# What leaves the device and what the Frigate API is asked, by key. Plate Recognizer is sent the camera's name in
# config.yml and the regions the admin set (issue #249), ThingsBoard gets no copy of the config, and the node that
# asks Frigate for its daily summary maps the key back to the name Frigate uses.

PR_FORMAT = "ce5360091646c733"  # plate-recognizer: format http request
PR_ROW = "f76c2b5b2b99096a"  # plate-recognizer: write params for plate_recognizer insert
SUMMARY = "eb140f61419c6a08"  # ui-monitoring: structure frigate api/summary
DEFAULT_REGIONS = ["us", "us-or", "us-wa"]


def plate_request(regions=MISSING, camera="camera_1_3fa9c2"):
    plate_recognizer = {"url": "http://plate-recognizer:8080"}
    if regions is not MISSING:
        plate_recognizer["regions"] = regions
    msg = {"frigate_event": {"frame_time": 1761800000.5, "camera": camera}, "frigate_event_api_thumbnail": "thumbnail"}
    [step] = run_functions([(node_by_id(PR_FORMAT), msg)],
                           env={"TM_PLATE_RECOGNIZER_TOKEN": "pr-placeholder-0002"},
                           context={"config": {"addons": {"plate_recognizer": plate_recognizer}}})["results"]
    return step["result"]["payload"]


@needs_node
def test_plate_recognizer_is_sent_the_cameras_key_and_the_configured_regions():
    payload = plate_request(regions=["gb"])
    assert payload["camera_id"] == {"value": "camera_1_3fa9c2"}
    assert json.loads(payload["regions"]["value"]) == ["gb"]


@needs_node
@pytest.mark.parametrize("regions", [MISSING, None, [], "us", [1, 2]],
                         ids=["missing", "null", "empty", "a-string", "not-strings"])
def test_plate_recognizer_regions_default(regions):
    assert json.loads(plate_request(regions=regions)["regions"]["value"]) == DEFAULT_REGIONS


@needs_node
def test_the_plate_row_stores_the_cameras_key():
    msg = {"frigate_event": {"id": "1.0-abc", "camera": "camera_1_3fa9c2"},
           "payload": {"filename": "x.jpg", "camera_id": "something-else", "results": []}}
    [step] = run_functions([(node_by_id(PR_ROW), msg)])["results"]
    assert step["result"]["payload"]["camera_id"] == "camera_1_3fa9c2"
    assert step["result"]["params"]["$camera_id"] == "camera_1_3fa9c2"


def thingsboard_nodes():
    flows = json.loads(FLOWS.read_text())
    tab = tab_id(flows, "thingsboard")
    return flows, [node for node in flows if node.get("z") == tab]


def test_the_settings_are_not_uploaded():
    flows, nodes = thingsboard_nodes()
    assert [node["id"] for node in nodes
            if "config_tm" in node.get("func", "") or "config_tm" in node.get("template", "")] == []
    by_id = {node["id"]: node for node in flows}
    capture_radar = tab_id(flows, "capture-radar")
    links = by_id["2fa46892748adc43"]["links"]
    assert links and all(by_id[link]["z"] == capture_radar for link in links)


def test_backup_and_restore_are_gone():
    flows, nodes = thingsboard_nodes()
    assert [node["id"] for node in nodes if node["type"] in ("ui_button", "ui_template", "ui_toast")] == []
    assert [node["id"] for node in nodes
            if any("backup" in str(node.get(key, "")).lower() for key in ("name", "func", "template"))] == []
    assert [node["id"] for node in flows if node["type"] == "ui_group" and node.get("name") == "Backup & Restore"] == []
    assert {node["id"] for node in nodes if node["type"] == "http request"} == {"677a57bbf3619854"}


def test_no_reference_to_a_removed_node():
    flows = json.loads(FLOWS.read_text())
    ids = {node["id"] for node in flows}
    missing = []
    for node in flows:
        references = [target for output in node.get("wires", []) for target in output]
        references += node.get("links", []) + node.get("nodes", [])
        references += [node[key] for key in ("g", "group", "z") if node.get(key)]
        missing += [(node["id"], target) for target in references if target not in ids]
    assert missing == []


@needs_node
def test_flow_tests_run_in_the_function_nodes_sandbox():
    """Node-RED's function nodes don't have structuredClone (or fetch): the harness must not either."""
    node = {"id": "sandbox", "func": "return { payload: typeof structuredClone + ' ' + typeof fetch + ' ' + typeof JSON };"}
    [step] = run_functions([(node, {})])["results"]
    assert step["result"]["payload"] == "undefined undefined object"


def summary_rows():
    today = "2026-11-10"
    return [
        {"camera": "oak_ave_wide", "day": today, "label": "car", "count": 4},
        {"camera": "oak_ave_tele", "day": today, "label": "car", "count": 100},
        {"camera": "oak_ave_wide", "day": today, "label": "bicycle", "count": 1},
    ]


@needs_node
def test_the_frigate_summary_chart_follows_the_selected_cameras_key():
    rows = [{**row, "day": "2099-01-01"} for row in summary_rows()]
    run = run_functions([(node_by_id(SUMMARY), {"payload": rows})],
                        context={"frigate_cameras": {"oak_ave_wide": "camera_1_3fa9c2",
                                                     "oak_ave_tele": "camera_2_b07e11"}},
                        flow={"camera_selection": "camera_1_3fa9c2"})
    [chart] = run["results"][0]["result"]["payload"]
    assert chart["series"] == ["car", "bicycle"]
    assert [[point["y"] for point in series] for series in chart["data"]] == [[4], [1]]


@needs_node
def test_the_frigate_summary_chart_is_empty_without_the_map():
    rows = [{**row, "day": "2099-01-01"} for row in summary_rows()]
    run = run_functions([(node_by_id(SUMMARY), {"payload": rows})], flow={"camera_selection": "camera_1_3fa9c2"})
    [chart] = run["results"][0]["result"]["payload"]
    assert chart["series"] == [] and chart["data"] == []


@needs_node
def test_the_frigate_summary_chart_is_empty_with_no_camera_selected():
    """An unmapped camera's frigate_cameras lookup is undefined, as is an unset selection: they must not match."""
    rows = [{**row, "day": "2099-01-01"} for row in summary_rows()]
    run = run_functions([(node_by_id(SUMMARY), {"payload": rows})],
                        context={"frigate_cameras": {"oak_ave_wide": "camera_1_3fa9c2"}}, flow={})
    [chart] = run["results"][0]["result"]["payload"]
    assert chart["series"] == [] and chart["data"] == []


def test_every_node_that_asks_frigate_for_a_camera_by_name_maps_the_key_back():
    """Nodes that call Frigate's API (frigate:5000): version, events/summary, config (for the frigate facts, and
    again for the watch log's camera switches), and the thumbnail and snapshot of an event id. None puts a camera
    name in its URL. Frigate's summary lists every camera by Frigate's name, and the one node that picks a camera
    out of it is "structure frigate api/summary" (eb140f61419c6a08), which compares with flow.camera_selection (a
    key). Every function that reads camera_selection and isn't a query of tmdb (which stores the key) must map the
    key back through frigate_cameras."""
    flows = json.loads(FLOWS.read_text())
    calls = [node for node in flows if "frigate:5000" in (node.get("url") or "")]
    assert len(calls) == 6 and not [node["id"] for node in calls if "camera" in node["url"]]
    selects = [node["id"] for node in flows
               if "camera_selection" in (node.get("func") or "") and "SELECT" not in node["func"]]
    assert selects == [SUMMARY]
    assert 'global.get("frigate_cameras")' in node_by_id(SUMMARY)["func"]


# Data downloads from Android's sign-in window: it hands a download to a helper that sends no login cookie, so both
# download templates ask tm-control for a one-time link first, and fall back to the plain address.

LINK_PAGES = {"26223a9168dd0050": "async downloadUrl(files) {", "70073189458c7166": "async function downloadUrl(files) {"}


def download_url_body(node):
    """The body of the template's downloadUrl: from its opening line in LINK_PAGES to the matching brace, dedented."""
    return method_body(node, LINK_PAGES[node["id"]])


def test_both_download_pages_ask_the_control_app_for_a_link():
    _, by_id = _download_nodes()
    bodies = {download_url_body(by_id[node]) for node in LINK_PAGES}
    assert len(bodies) == 1
    [body] = bodies
    assert "'/api/v1/auth/download-link'" in body and "JSON.stringify({ files })" in body
    for node in LINK_PAGES:
        assert ":href" not in by_id[node]["format"]
        assert "window.location.href = await" in by_id[node]["format"]


# Runs downloadUrl's body as an async function of (files, fetch), with a fetch that answers ANSWER (or throws for null)
DOWNLOAD_URL_HARNESS = r"""
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
const calls = [];
const fetch = async (url, options) => {
    calls.push({ url, method: options.method, headers: options.headers, body: options.body,
                 signal: options.signal instanceof AbortSignal });
    const answer = ANSWER;
    if (answer === null) throw new TypeError("Failed to fetch");
    return answer;
};
new AsyncFunction("files", "fetch", BODY)("a.json", fetch).then((url) => console.log(JSON.stringify({ url, calls })));
"""


@needs_node
@pytest.mark.parametrize(
    "answer, expected",
    [
        (
            '{"ok": true, "json": async () => ({"url": "/storefiles?files=a.json&tm_token=T"})}',
            "/storefiles?files=a.json&tm_token=T",
        ),
        ('{"ok": false}', "/storefiles?files=a.json"),  # a viewer's 403
        ("null", "/storefiles?files=a.json"),  # fetch throws: the control app doesn't answer
    ],
    ids=["link", "refused", "no-answer"],
)
def test_a_download_falls_back_to_the_plain_address(answer, expected):
    _, by_id = _download_nodes()
    body = download_url_body(by_id["26223a9168dd0050"])
    script = DOWNLOAD_URL_HARNESS.replace("ANSWER", answer).replace("BODY", json.dumps(body))
    result = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    out = json.loads(result.stdout)
    assert out["url"] == expected
    assert out["calls"] == [{
        "url": "/api/v1/auth/download-link",
        "method": "POST",
        "headers": {"Content-Type": "application/json"},
        "body": '{"files":"a.json"}',
        "signal": True,
    }]


def test_a_download_says_it_is_gzip():
    _, by_id = _download_nodes()
    assert "'Content-Type', 'application/gzip'" in by_id["857384c653c6a46c"]["func"]
    assert "octet-stream" not in by_id["857384c653c6a46c"]["func"]


# What leaves the unit for ThingsBoard, and how the server answered. The sharing: block in config.yml says what an
# operator chose on the Sharing page, and for which server. Every upload passes the "upload gate", which sends only
# the listed kinds of data, deployment rows at the precision tmdb stores, and, on the deployments attribute, what was
# chosen. "record upload result" keeps how the server answered the last upload for GET /tm-internal/status.

UPLOAD_REQUEST = "677a57bbf3619854"  # thingsboard: tb post http api
ENABLED_SWITCH = "93aa421659d2c20b"  # thingsboard: thingsboard.enabled
RATE_LIMIT = "21944450ecc08385"  # thingsboard: the rate limit after thingsboard.enabled
PROTOCOL_SWITCH = "9b8c2bcc16a637fd"  # thingsboard: tb protocol?
TB_CATCH = "695200d405f2d323"  # thingsboard: the tab's catch node
CONFIG_LOADED = "2b50b0bfb900ff09"  # init-config: tm-internal: config loaded
SHARING_OFF = {"target": None, "host": None, "location": "none", "rounded_rows": False, "approximate_location": None,
               "public_map": False, "public_places": {}, "notice_version": None}
# The docs' example place, 45.52252, -122.69120 (GATE_PLACE), and its areas at each size: the square's fixed cases
# (tm-control/backend/tests/fixtures/square_cases.json). Node-RED works none of them out; the control app writes them.
DOCS_AREAS = {1: (45.523125, -122.690625, 85), 2: (45.52375, -122.69125, 170), 4: (45.5225, -122.6925, 340),
              8: (45.52, -122.69, 680), 32: (45.535, -122.695, 2719)}
AREA = {"survey_id": "3f9a1c2e-si", "lat": 45.5225, "lon": -122.6925, "radius_m": 340}  # size 4
MAP_AREA_PLACE = {"mode": "area", "lat": 45.5225, "lon": -122.6925, "radius_m": 340}
MAP_BLOCK_PLACE = {"mode": "block", "lat": 45.0025, "lon": -122.0025, "radius_m": 341}
OTHER_SURVEY = "7c41d09b-si"
SHARING_ON = {"target": "maintainer", "host": "tb.example.invalid", "location": "exact", "rounded_rows": True,
              "approximate_location": None, "public_map": True,
              "public_places": {"3f9a1c2e-si": MAP_AREA_PLACE, OTHER_SURVEY: MAP_BLOCK_PLACE}, "notice_version": "2026-12"}
SHARING_AREA = {**SHARING_ON, "location": "approximate", "rounded_rows": True, "approximate_location": AREA,
                "public_map": False, "public_places": {}}
# The host rule, shared with tm-control: trim, lower-case, drop a leading http:// or https://, drop one trailing /.
SHARING_HOST_CASES = [
    ("tb.example.invalid", "tb.example.invalid"),
    ("HTTPS://TB.Example.invalid/", "tb.example.invalid"),
    ("http://tb.example.invalid", "tb.example.invalid"),
    ("https://tb.example.invalid/", "tb.example.invalid"),
    ("  tb.example.invalid  ", "tb.example.invalid"),
    ("tb.example.invalid//", "tb.example.invalid/"),
    ("https://", None),
    ("", None),
    ("   ", None),
    (42, None),
    (None, None),
]
GATE_PLACE = {"survey_id": "3f9a1c2e-si", "lat": 45.52252, "lon": -122.69120}
GATE_THINGSBOARD = {"host": "tb.example.invalid", "url": "https://tb.example.invalid"}
GATE_ADDED = {"consents", "approximate_location", "exact_location", "public_map"}
# what consents says for a server the block wasn't made for: the rows as stored, and nothing beside them
CONSENTS_OFF = {"share_data": True, "location": "approximate", "public_map": False, "notice_version": None,
                "target": None}
UPLOAD_LISTS = FLOWS.parent / "upload-lists.json"
EVENT_COLUMNS = [
    "id", "camera", "label", "sub_label", "top_score", "frame_time", "start_time", "end_time", "entered_zones",
    "score", "area", "ratio", "motionless_count", "position_changes", "attributes", "direction_calc", "speed_calc",
    "provenance", "deployment_id", "radarName", "path_data", "box", "best_box", "best_frame_time", "frigate_speed",
    "frigate_speed_unit", "frigate_velocity_angle", "speed_unit", "speed_source", "radar_readings", "direction_source",
    "stationary_time", "stops", "zone_times",
]
DEPLOYMENT_COLUMNS = ["id", "entryStartDateTime", "entryEndDateTime", "lat", "lon", "sensorType", "sensorName",
                      "deviceName", "survey_id", "location_precision", "heading_deg", "pitch_deg", "height_m",
                      "view_distance_m", "mount", "timezone", "road_angle_deg", "lane_distance_m", "lane_width_m",
                      "lanes_inbound", "lanes_outbound", "turn_lane", "inbound_side", "intersection"]
AIM = {"road_angle_deg": 20.0, "lane_distance_m": 2.5, "lane_width_m": 3.5, "lanes_inbound": 1, "lanes_outbound": 1,
       "turn_lane": 1, "inbound_side": "near", "intersection": 1}
MOUNTING = {"heading_deg": 40, "pitch_deg": 15.0, "height_m": 3.66, "view_distance_m": 13.66, "mount": "pole"}
# event fields that are saved and never uploaded; adding one is a decision
KEPT_ON_THE_UNIT = {"path_data", "box", "best_box"}
LISTS_WARNING = "ThingsBoard upload: the lists of what is shared didn't load, so nothing is sent."


def upload_lists():
    return json.loads(UPLOAD_LISTS.read_text())


TS = 1761800000000
GATE_ROW = {"id": "1761800000000-0a1b2c3d-d", "entryStartDateTime": TS, "lat": 45.52, "lon": -122.69,
            "location_precision": 2, "heading_deg": 0, "sensorType": "cameras", "sensorName": "picam_h265",
            "survey_id": "3f9a1c2e-si"}
TICK = 1761800100  # a five-minute mark
TICK_MS = TICK * 1000
WATCH_CAMERA_COLUMNS = ["time", "camera", "config_enabled", "deployment_id", "frigate_answers", "camera_answers",
                        "camera_fps", "process_fps", "skipped_fps", "detection_fps", "detection_enabled", "camera_on"]
WATCH_RADAR_COLUMNS = ["time", "radar", "config_enabled", "deployment_id", "port_open", "last_reading_at",
                       "radar_answers", "radar_on"]
STATS_WARNING = "Watch log: a frigate/stats message couldn't be read, so it wasn't counted."
EMPTY_WINDOW = {"since": TICK_MS - 300000, "messages": 0, "cameras": {}, "switches": {}, "radars": {}}
WATCH_SENSORS = {
    "cameras": {"camera_1_3fa9c2": {"enabled": True, "deployment": {"id": "1761700000000-0a1b2c3d-d"}},
                "side_st": {"enabled": False}},
    "radars": {"TM_RADAR_SERIAL_PORT_00": {"enabled": True, "deployment": {"id": "1761700000000-4e5f6a7b-d"}},
               "TM_RADAR_SERIAL_PORT_01": {"enabled": False}},
}
WATCH_WINDOW = {"since": TICK_MS - 300000, "messages": 5, "cameras": {"camera_1_3fa9c2": {
    "messages": 5, "camera_fps": 25.0, "process_fps": 24.5, "skipped_fps": 0.0, "detection_fps": 2.0,
    "detection_off": 0}}, "switches": {"camera_1_3fa9c2": {"answers": 5, "off": 0}},
    "radars": {"TM_RADAR_SERIAL_PORT_00": {"checks": 5, "port_closed": 0, "answers": 5, "idle": 0, "unknown": 0}}}
RADAR_STATUS = {"TM_RADAR_SERIAL_PORT_00": {"enabled": True, "port_open": True,
                                            "last_reading_at": "2025-10-30T04:54:58.400Z"}}
NO_NUMBERS = {"camera_answers": 0, "camera_fps": None, "process_fps": None, "skipped_fps": None,
              "detection_fps": None, "detection_enabled": None}
CAMERA_ROWS = [
    {"time": TICK, "camera": "camera_1_3fa9c2", "config_enabled": 1, "deployment_id": "1761700000000-0a1b2c3d-d",
     "frigate_answers": 5, "camera_answers": 5, "camera_fps": 5.0, "process_fps": 4.9, "skipped_fps": 0.0,
     "detection_fps": 0.4, "detection_enabled": 1, "camera_on": 1},
    {"time": TICK, "camera": "side_st", "config_enabled": 0, "deployment_id": None, "frigate_answers": 5, **NO_NUMBERS,
     "camera_on": None},
]
RADAR_ROWS = [
    {"time": TICK, "radar": "TM_RADAR_SERIAL_PORT_00", "config_enabled": 1, "deployment_id": "1761700000000-4e5f6a7b-d",
     "port_open": 1, "last_reading_at": 1761800098.4, "radar_answers": 5, "radar_on": 1},
    {"time": TICK, "radar": "TM_RADAR_SERIAL_PORT_01", "config_enabled": 0, "deployment_id": None, "port_open": 0,
     "last_reading_at": None, "radar_answers": 0, "radar_on": None},
]
SETUP_SENT_DEVICE = {**dict.fromkeys(sent_columns(SETUP_DEVICE_COLUMNS)),
                     "id": "100-aaaaaaaa-sd", "started": 100, "ended": None, "tm_version": "0.8.0", "schema_version": 11,
                     "frigate_version": "0.16.2", "model_sha256": "aa" * 32, "labels_available": ["car", "person"]}
SETUP_SENT_CAMERA = {**dict.fromkeys(sent_columns(SETUP_CAMERA_COLUMNS)),
                     "id": "100-bbbbbbbb-sc", "started": 100, "ended": 200, "camera": "cam_a", "detect_width": 1536,
                     "labels_tracked": ["car"], "zones": [{"key": "zone_capture", "enabled": True}], "masks": {}}
SETUP_SENT_RADAR = {**dict.fromkeys(sent_columns(SETUP_RADAR_COLUMNS)),
                    "id": "100-cccccccc-sr", "started": 100, "ended": None, "radar": "TM_RADAR_SERIAL_PORT_00",
                    "part_number": "OPS243-A", "firmware_version": "1.2.1", "cosine_inbound_deg": 0.0,
                    "cosine_outbound_deg": 0.0, "speed_unit": "mph", "sampling_rate": 20000, "speed_min": 5.0,
                    "magnitude_min": 20.0,
                    "other_answers": {key: RADAR_ROW_OTHER[key] for key in ("hardware_revision", "fft_size",
                                                                             "clock_timezone")}}
SETUP_VALUE = {"device": [SETUP_SENT_DEVICE], "cameras": [SETUP_SENT_CAMERA]}
GATE_TELEMETRY = {
    "event": {"id": "1761800000.0-abc", "label": "car", "camera": "picam_h265", "frame_time": 1761800000.0},
    "radar": {"radar_dov": {"time": 1761800000, "velocity": 12.3, "radarName": "TM_RADAR_SERIAL_PORT_00"}},
    "airquality": {"entryDateTime": 1761800000, "pm025": 4.0, "sensorName": "aq"},
    "deployments": {"updatedDeployment": [{**GATE_ROW, "entryEndDateTime": TS}], "currentDeployment": [GATE_ROW]},
    "watch": {"cameras": [CAMERA_ROWS[0]], "radars": [RADAR_ROWS[0]]},
    "setup": SETUP_VALUE,
}
GATE_ATTRIBUTES = {
    "deployments": {
        "picam_h265": {"sensorType": "cameras", "lat": "45.52", "lon": "-122.69", "heading_deg": "0",
                       "id": "1761800000000-0a1b2c3d-d"},
        "deploymentTopLevel": {"survey_id": "3f9a1c2e-si"},
    },
}


# A block in the shape the control app wrote before the location choice (a development unit's)
OLD_SHARING = {"target": "maintainer", "host": "tb.example.invalid", "exact_location": True,
               "public_map": "rounded_point", "notice_version": "2026-11"}


@needs_node
@pytest.mark.parametrize("given, expected", [
    (MISSING, SHARING_OFF),
    ({**SHARING_ON, "host": "HTTPS://TB.Example.invalid/"}, SHARING_ON),
    (SHARING_AREA, SHARING_AREA),
    ({"location": "approximate"}, {**SHARING_OFF, "location": "approximate"}),
    ({"location": "Exact"}, SHARING_OFF),
    ({"location": True}, SHARING_OFF),
    ({"rounded_rows": "true"}, SHARING_OFF),
    ({"rounded_rows": 1}, SHARING_OFF),
    ({"public_map": "rounded_point"}, SHARING_OFF),
    ({"public_map": "block"}, SHARING_OFF),
    ({"approximate_location": [AREA]}, SHARING_OFF),
    ({"approximate_location": "3f9a1c2e-si"}, SHARING_OFF),
    ({"approximate_location": {**AREA, "radius_m": 0}},
     {**SHARING_OFF, "approximate_location": {**AREA, "radius_m": 0}}),
    ({"public_places": [MAP_AREA_PLACE]}, SHARING_OFF),
    ({"public_places": None}, SHARING_OFF),
    ({"public_places": {"x": "y"}}, {**SHARING_OFF, "public_places": {"x": "y"}}),
    (OLD_SHARING, {**SHARING_OFF, "target": "maintainer", "host": "tb.example.invalid", "notice_version": "2026-11"}),
    (["maintainer"], SHARING_OFF),
    (None, SHARING_OFF),
    ({"target": "own"}, {**SHARING_OFF, "target": "own"}),
    ({"target": "everyone"}, SHARING_OFF),
    ({"notice_version": 3}, SHARING_OFF),
] + [({"host": given}, {**SHARING_OFF, "host": expected}) for given, expected in SHARING_HOST_CASES],
    ids=["missing", "all-on", "area", "approximate", "location-capitalised", "location-bool", "rounded-rows-string",
         "rounded-rows-number", "public-map-old-value", "public-map-block", "area-a-list", "area-text",
         "area-shape-left-to-the-gate", "places-a-list", "places-empty", "places-left-to-the-gate", "old-shape",
         "list", "empty", "target-own", "target-unknown", "notice-version-number"]
    + [f"host-{index}" for index in range(len(SHARING_HOST_CASES))])
def test_init_config_defaults_sharing(given, expected):
    """sharing: always has all eight keys; anything that isn't one of a key's values is that key's coarser value (an
    area or the places only by type: the gate checks their shape), and a missing block logs nothing."""
    config = new_device_config()
    config.pop("sharing", None)
    if given is not MISSING:
        config["sharing"] = given
    [step] = run_functions([(node_by_id(INIT_DEFAULTS), {"payload": config})])["results"]
    assert step["result"]["payload"]["sharing"] == expected
    assert step["logged"] == []


def gate_node():
    return named(json.loads(FLOWS.read_text()), "upload gate")


GATE_SENSORS = {"cameras": {"cam_a": {"enabled": True}}}


def gate_run(msgs, sharing=None, thingsboard=None, deployment=None, lists=MISSING, sensors=MISSING):
    """Run the upload gate on each message in turn, with this config and the upload lists (upload-lists.json unless
    given; none at all for None); returns the run (results, global). The config captures cam_a (sensors.cameras)
    unless sensors says otherwise; None leaves the block out."""
    config = {"sharing": SHARING_OFF if sharing is None else sharing,
              "thingsboard": {"enabled": True, **(GATE_THINGSBOARD if thingsboard is None else thingsboard)},
              "deployment": GATE_PLACE if deployment is None else deployment}
    if sensors is MISSING:
        config["sensors"] = GATE_SENSORS
    elif sensors is not None:
        config["sensors"] = sensors
    context = {"config": config, "tm_warned": {}}
    if lists is MISSING:
        context["upload_lists"] = upload_lists()
    elif lists is not None:
        context["upload_lists"] = lists
    gate = gate_node()
    return run_functions([(gate, msg) for msg in msgs], context=context)


def gate(msg, sharing=None, thingsboard=None, deployment=None, lists=MISSING, sensors=MISSING):
    """The upload gate's output for one message (None when it sends nothing), and its log."""
    [step] = gate_run([msg], sharing, thingsboard, deployment, lists, sensors)["results"]
    return step["result"], step["logged"]


def attributes(payload, **kwargs):
    out, _ = gate({"type": "attributes", "payload": payload}, **kwargs)
    return None if out is None else out["payload"]


def deployments_attribute(**kwargs):
    return attributes({"deployments": GATE_ATTRIBUTES["deployments"]}, **kwargs)


@needs_node
def test_gate_passes_each_listed_kind():
    for kind, values in GATE_TELEMETRY.items():
        item = {"ts": TS, "values": {kind: values}}
        out, logged = gate({"type": "telemetry", "payload": item})
        assert out["payload"] == item, kind
        assert logged == [], kind
    for key, value in GATE_ATTRIBUTES.items():
        out, logged = gate({"type": "attributes", "payload": {key: value}})
        assert logged == [], key
        if key == "deployments":
            assert {k: v for k, v in out["payload"].items() if k not in GATE_ADDED} == {key: value}
            assert set(out["payload"]) == {key} | GATE_ADDED
        else:
            assert out["payload"] == {key: value}, key


@needs_node
def test_gate_drops_an_unlisted_key_and_warns_once():
    surprise = {"ts": TS, "values": {"event": GATE_TELEMETRY["event"], "surprise": {"note": "kept-on-the-unit"}}}
    settings = {"config_tm": {"thingsboard": {"host": "tb.example.invalid"}, "note": "kept-on-the-unit"}}
    run = gate_run([{"type": "telemetry", "payload": surprise}, {"type": "telemetry", "payload": surprise},
                    {"type": "attributes", "payload": settings}])
    first, second, third = run["results"]
    for step in (first, second):
        assert step["result"]["payload"] == {"ts": TS, "values": {"event": GATE_TELEMETRY["event"]}}
    assert third["result"] is None
    warnings = [text for step in run["results"] for level, text, _ in step["logged"] if level == "warn"]
    assert len(warnings) == 2
    assert "surprise" in warnings[0] and "config_tm" in warnings[1]
    assert all(entry[0] == "warn" for step in run["results"] for entry in step["logged"])
    logged = json.dumps([step["logged"] for step in run["results"]])
    assert "kept-on-the-unit" not in logged and "tb.example.invalid" not in logged and "note" not in logged
    assert run["global"]["tm_warned"] == {"upload:surprise": True, "upload:config_tm": True}


@needs_node
def test_gate_passes_a_radar_array_item_by_item():
    radar = {"ts": TS, "values": {"radar": GATE_TELEMETRY["radar"]}}
    unlisted = {"ts": TS + 1, "values": {"surprise": 1}}
    out, _ = gate({"type": "telemetry", "payload": [radar, unlisted, radar]})
    assert out["payload"] == [radar, radar]
    out, _ = gate({"type": "telemetry", "payload": [unlisted, unlisted]})
    assert out is None


GATE_DEVICE_ID = "tm-1abebab24d3db63d"
DEVICE_NAME_WARNING = "ThingsBoard upload: left out a device name that isn't a device ID."
NOT_A_DEVICE_ID = ["1000000089abcdef", "2000000089abcdef", "undefined", "tm-1ABEBAB24D3DB63D", "tm-1abebab24d3db63",
                   " tm-1abebab24d3db63d", 12]


def device_name_telemetry(name):
    """A deployments value with three rows that hold this device name: one ended, two open."""
    row = {**GATE_ROW, "deviceName": name}
    return {"ts": TS, "values": {"deployments": {
        "updatedDeployment": [{**row, "entryEndDateTime": TS}],
        "currentDeployment": [row, {**row, "id": "1761800000001-0a1b2c3d-d", "sensorName": "TM_RADAR_SERIAL_PORT_00",
                                    "sensorType": "radars"}]}}}


def device_name_attribute(name):
    """The deployments attribute with its camera row holding this device name."""
    rows = GATE_ATTRIBUTES["deployments"]
    return {"deployments": {**rows, "picam_h265": {**rows["picam_h265"], "deviceName": name}}}


def without_device_name(value):
    """A copy of a telemetry item or an attribute with every deployment row's deviceName removed."""
    def strip(row):
        return {k: v for k, v in row.items() if k != "deviceName"}
    if "values" in value:
        return {**value, "values": {"deployments": {key: [strip(row) for row in rows] for key, rows in
                                                    value["values"]["deployments"].items()}}}
    return {"deployments": {name: row if name == "deploymentTopLevel" else strip(row)
                            for name, row in value["deployments"].items()}}


def gate_attribute_rows(payload):
    out, logged = gate({"type": "attributes", "payload": payload})
    return out["payload"]["deployments"], logged


@needs_node
def test_gate_sends_a_device_id_as_it_is():
    item = device_name_telemetry(GATE_DEVICE_ID)
    out, logged = gate({"type": "telemetry", "payload": item})
    assert out["payload"] == item
    assert logged == []
    payload = device_name_attribute(GATE_DEVICE_ID)
    rows, logged = gate_attribute_rows(payload)
    assert rows == payload["deployments"]
    assert logged == []


@needs_node
@pytest.mark.parametrize("name", [None, ""], ids=["null", "empty"])
def test_gate_sends_a_row_with_no_device_name_as_it_is(name):
    item = device_name_telemetry(name)
    out, logged = gate({"type": "telemetry", "payload": item})
    assert out["payload"] == item
    assert logged == []
    payload = device_name_attribute(name)
    rows, logged = gate_attribute_rows(payload)
    assert rows == payload["deployments"]
    assert rows["picam_h265"]["deviceName"] == name
    assert logged == []


@needs_node
@pytest.mark.parametrize("name", NOT_A_DEVICE_ID,
                         ids=["serial", "other-serial", "undefined", "upper-case", "15-characters", "leading-space",
                              "number"])
def test_gate_leaves_out_a_device_name_that_is_not_a_device_id(name):
    """A row whose deviceName isn't a device id (tm- and 16 lower-case hex characters) goes without it, in telemetry
    and in the deployments attribute, with one warning a message that never holds the value."""
    item = device_name_telemetry(name)
    out, logged = gate({"type": "telemetry", "payload": item})
    assert out["payload"] == without_device_name(item)
    assert [entry[:2] for entry in logged] == [["warn", DEVICE_NAME_WARNING]]
    payload = device_name_attribute(name)
    rows, attribute_logged = gate_attribute_rows(payload)
    assert rows == without_device_name(payload)["deployments"]
    assert [entry[:2] for entry in attribute_logged] == [["warn", DEVICE_NAME_WARNING]]
    if isinstance(name, str):
        for sent in (out, rows, logged, attribute_logged):
            assert name.strip() not in json.dumps(sent)


@needs_node
def test_gate_drops_a_row_left_with_only_a_bad_device_name():
    alone = {"deviceName": "1000000089abcdef"}
    item = {"ts": TS, "values": {"deployments": {"updatedDeployment": [alone], "currentDeployment": [GATE_ROW, alone]}}}
    out, logged = gate({"type": "telemetry", "payload": item})
    assert out["payload"]["values"]["deployments"] == {"updatedDeployment": [], "currentDeployment": [GATE_ROW]}
    assert [entry[:2] for entry in logged] == [["warn", DEVICE_NAME_WARNING]]
    payload = {"deployments": {**GATE_ATTRIBUTES["deployments"], "TM_RADAR_SERIAL_PORT_00": alone}}
    rows, _ = gate_attribute_rows(payload)
    assert rows == GATE_ATTRIBUTES["deployments"]


def deployment_row(**changes):
    row = {**GATE_ROW, "lat": 45.52252, "lon": -122.69120}
    for key, value in changes.items():
        if value is MISSING:
            row.pop(key, None)
        else:
            row[key] = value
    return row


@needs_node
@pytest.mark.parametrize("row, lat, lon", [
    (deployment_row(location_precision=MISSING), 45.52, -122.69),
    (deployment_row(location_precision=2), 45.52, -122.69),
    (deployment_row(location_precision=1), 45.5, -122.7),
    (deployment_row(location_precision=5), 45.52, -122.69),
    (deployment_row(location_precision=0), 46.0, -123.0),
    (deployment_row(location_precision=None), None, None),
    (deployment_row(location_precision="none"), None, None),
    (deployment_row(location_precision=1.5), None, None),
    (deployment_row(location_precision=-1), None, None),
    (deployment_row(location_precision=1, lat=-0.05, lon=0.05), -0.1, 0.1),
    (deployment_row(location_precision=MISSING, lat=-0.005, lon=0.005), -0.01, 0.01),
    (deployment_row(location_precision=2, lat=None, lon=None), None, None),
], ids=["no-key-is-2", "two", "one", "five-is-two", "zero", "null", "none", "fraction", "negative",
        "half-away-from-zero", "no-key-half-away", "no-location"])
def test_gate_rounds_a_row_to_its_own_places_and_never_past_two(row, lat, lon):
    """lat and lon to the row's own location_precision, at most 2 places, half away from zero; a row without the key
    is at 2, and null, none, a fraction, or a negative is no location."""
    payload = {"ts": TS, "values": {"deployments": {"updatedDeployment": [row], "currentDeployment": [row]}}}
    out, _ = gate({"type": "telemetry", "payload": payload})
    deployments = out["payload"]["values"]["deployments"]
    for rows in (deployments["updatedDeployment"], deployments["currentDeployment"]):
        [sent] = rows
        assert (sent["lat"], sent["lon"]) == (lat, lon)
        assert {k: v for k, v in sent.items() if k not in ("lat", "lon")} == {
            k: v for k, v in row.items() if k not in ("lat", "lon")}


@needs_node
@pytest.mark.parametrize("unit", ["none", "1", "2", "x", 7], ids=["none", "one", "two", "text", "number"])
def test_gate_ignores_database_precision(unit):
    """A database_precision key that is still in the config changes nothing: the rows go out as the gate always
    rounds them, and the attribute's rows too."""
    place = {**GATE_PLACE, "database_precision": unit}
    for row, lat, lon in [(deployment_row(location_precision=MISSING), 45.52, -122.69),
                          (deployment_row(location_precision=1), 45.5, -122.7),
                          (deployment_row(location_precision=None), None, None)]:
        payload = {"ts": TS, "values": {"deployments": {"updatedDeployment": [row], "currentDeployment": [row]}}}
        out, _ = gate({"type": "telemetry", "payload": payload}, deployment=place)
        [sent] = out["payload"]["values"]["deployments"]["currentDeployment"]
        assert (sent["lat"], sent["lon"]) == (lat, lon)
    sent = deployments_attribute(deployment=place)["deployments"]
    assert (sent["picam_h265"]["lat"], sent["picam_h265"]["lon"]) == ("45.52", "-122.69")


@needs_node
@pytest.mark.parametrize("lat, lon, row_lat, row_lon, places", [
    (45.52252, -122.69120, 45.52, -122.69, 2), (None, None, None, None, None)], ids=["a-location", "no-location"])
def test_gate_leaves_the_engines_rows_as_they_are(lat, lon, row_lat, row_lon, places):
    """The engine rounds the same way, so the rows it sends (a new one, one it closes, one it keeps) pass unchanged."""
    place = {**ENGINE_PLACE, "lat": lat, "lon": lon}
    run = engine(engine_sensors({"heading_deg": 270}), [camera_row(lat=row_lat, lon=row_lon, precision=places),
                                                         radar_row()], place)
    [step] = run_functions([(named(json.loads(FLOWS.read_text()), "format deployment telemetry"),
                             {"payload": run.payload})])["results"]
    out, logged = gate({"type": "telemetry", "payload": step["result"]["payload"]}, deployment=place)
    assert out["payload"] == step["result"]["payload"] and logged == []
    assert run.payload["updatedDeployment"] and run.payload["currentDeployment"]


@needs_node
@pytest.mark.parametrize("lat, lon", [(45.52252, -122.69120), (None, None)], ids=["a-location", "no-location"])
def test_gate_keeps_a_places_time_zone_with_and_without_a_location(lat, lon):
    """The zone is not a location: the rows the engine sends with one pass the gate with it, rounding or not."""
    place = {**ENGINE_PLACE, "lat": lat, "lon": lon, "timezone": "America/New_York"}
    run = engine(engine_sensors(), [], place)
    out, logged = gate({"type": "telemetry", "payload": {"ts": TS, "values": {"deployments": run.payload}}},
                       deployment=place)
    rows = out["payload"]["values"]["deployments"]["currentDeployment"]
    assert rows and all(row["timezone"] == "America/New_York" for row in rows)
    assert logged == []


@needs_node
@pytest.mark.parametrize("given, expected", [
    (("45.52252", "-122.69120"), ("45.52", "-122.69")),
    (("", ""), ("", "")),
    (("-0.005", "0.005"), ("-0.01", "0.01")),
], ids=["strings", "empty", "half-away-from-zero"])
def test_gate_re_rounds_the_deployments_attribute(given, expected):
    """The attribute's per-sensor rows hold strings (a template renders them) and no location_precision: they go out
    as strings, at 2 places. deploymentTopLevel names the survey and holds no coordinates."""
    rows = {"picam_h265": {"sensorType": "cameras", "lat": given[0], "lon": given[1], "heading_deg": "0", "id": "x-d"},
            "deploymentTopLevel": {"survey_id": "3f9a1c2e-si"}}
    sent = attributes({"deployments": rows})["deployments"]
    assert (sent["picam_h265"]["lat"], sent["picam_h265"]["lon"]) == expected
    assert sent["deploymentTopLevel"] == rows["deploymentTopLevel"]


def deployments_telemetry(**kwargs):
    """The two lists of deployment rows the gate sends of GATE_TELEMETRY's, with this config."""
    payload = {"ts": TS, "values": {"deployments": GATE_TELEMETRY["deployments"]}}
    out, _ = gate({"type": "telemetry", "payload": payload}, **kwargs)
    return out["payload"]["values"]["deployments"]


def assert_rows_emptied(attribute, telemetry):
    """The attribute's rows (text) have lat and lon ''; the telemetry's rows (numbers) have lat, lon, and
    location_precision null; every other field is as it was."""
    stored = GATE_ATTRIBUTES["deployments"]
    assert attribute["deployments"]["picam_h265"] == {**stored["picam_h265"], "lat": "", "lon": ""}
    assert attribute["deployments"]["deploymentTopLevel"] == stored["deploymentTopLevel"]
    for key, rows in GATE_TELEMETRY["deployments"].items():
        assert telemetry[key] == [{**row, "lat": None, "lon": None, "location_precision": None} for row in rows], key


def assert_rows_as_stored(attribute, telemetry):
    assert attribute["deployments"] == GATE_ATTRIBUTES["deployments"]
    assert telemetry == GATE_TELEMETRY["deployments"]


def area_of(size, survey_id="3f9a1c2e-si"):
    lat, lon, radius_m = DOCS_AREAS[size]
    return {"survey_id": survey_id, "lat": lat, "lon": lon, "radius_m": radius_m}


def warnings_of(logged):
    return [text for level, text, _ in logged if level == "warn"]


@needs_node
def test_gate_adds_the_attributes_to_the_deployments_attribute():
    sent = deployments_attribute()
    assert set(sent) == {"deployments"} | GATE_ADDED
    assert sent["consents"] == CONSENTS_OFF
    assert sent["approximate_location"] == {}
    assert sent["exact_location"] == {}
    assert sent["public_map"] == {}


# What the Sharing page shows as sent is what the gate sends: the same block, through "init config defaults", and the
# same rows, as the template renders them, through the gate, against sent.preview (the control app's answer).
SENT_CHOICES = [Level("none", None), *(Level("approximate", size) for size in (1, 2, 4, 8, 32)),
                Level("exact", None)]
# The open rows of the place in use: (sensorName, lat, lon, location_precision). Each holds no more digits than its
# precision, as stored rows do (the deployment engine stores both together, and migration 0002 rounded the older rows):
# so the gate's two-place re-round of the attribute's rows, which carry no precision, and the preview's smaller of the
# row's precision and two coincide.
SENT_DATABASES = {
    "stored": [("picam", 45.52, -122.69, 2)],
    "no-location": [("picam", None, None, None)],
    "one-place": [("picam", 45.5, -122.7, 1)],
    "no-sensor": [],
}
SENT_PLACES = {
    "docs-point": Deployment(survey_id="3f9a1c2e-si", lat=45.52252, lon=-122.6912, survey_id_invalid=False,
                             coordinates_invalid=False, timezone=None),
    "no-location": Deployment(survey_id="3f9a1c2e-si", lat=None, lon=None, survey_id_invalid=False,
                              coordinates_invalid=False, timezone=None),
    "no-survey": Deployment(survey_id=None, lat=45.52252, lon=-122.6912, survey_id_invalid=False,
                            coordinates_invalid=False, timezone=None),
}
SENT_SHARE = Consent(consent="share_data", granted=True, notice_version="2026-12", at="", user_id=None, note=None)


def sent_by_the_gate(place, level, rows):
    """The gate's deployments attribute for the block `level` asks for, kept to what the preview answers: each sensor's
    lat and lon (text to a number, '' to None), deploymentTopLevel, and the area and the exact point when they aren't {}.
    The upload goes over https, as the preview takes it to."""
    block = wanted_block("maintainer", "tb.example.invalid", SENT_SHARE, level, place, False)
    config = new_device_config()
    config["sharing"] = block.model_dump()
    config["thingsboard"] = {"enabled": True, "host": "tb.example.invalid", "protocol": "https"}
    config["deployment"] = {"survey_id": place.survey_id, "lat": place.lat, "lon": place.lon}
    [step] = run_functions([(node_by_id(INIT_DEFAULTS), {"payload": config})],
                           env={"TM_THINGSBOARD_ACCESS_TOKEN": "tb-placeholder-0001"})["results"]
    loaded = step["result"]["payload"]
    assert loaded["thingsboard"]["enabled"] is True
    assert loaded["thingsboard"]["url"] == "https://tb.example.invalid"
    # the rows as the deployment engine hands them to the template: the precision is not among them
    current = [{"sensorName": name, "sensorType": "cameras", "lat": lat, "lon": lon, "heading_deg": 0, "id": f"{name}-d"}
               for name, lat, lon, _ in rows]
    rendered = render_deployments_template(current, place.survey_id)
    sent = attributes({"deployments": rendered}, sharing=loaded["sharing"], thingsboard=loaded["thingsboard"],
                      deployment=loaded["deployment"])

    def number(text):
        return None if text in ("", None) else float(text)

    kept = {name: {"lat": number(row["lat"]), "lon": number(row["lon"])}
            for name, row in sent["deployments"].items() if name != "deploymentTopLevel"}
    kept["deploymentTopLevel"] = sent["deployments"]["deploymentTopLevel"]
    answer = {"deployments": kept}
    for key in ("approximate_location", "exact_location"):
        if sent[key] != {}:
            answer[key] = sent[key]
    return answer


def shown_as_sent(place, level, rows):
    return what_is_sent.preview(
        place, level,
        [{"sensorName": name, "lat": lat, "lon": lon, "location_precision": precision, "entryEndDateTime": None}
         for name, lat, lon, precision in rows],
    ).payload


@needs_node
@pytest.mark.parametrize("level", SENT_CHOICES, ids=lambda level: f"{level.location}-{level.size}")
@pytest.mark.parametrize("database", SENT_DATABASES)
@pytest.mark.parametrize("place", SENT_PLACES)
def test_what_is_sent_is_what_the_gate_sends(place, database, level):
    rows = SENT_DATABASES[database]
    assert shown_as_sent(SENT_PLACES[place], level, rows) == sent_by_the_gate(SENT_PLACES[place], level, rows)


# What the public map is given is what the gate sends: the list the follow step writes for the place (public_map.entries,
# through wanted_block and "init config defaults"), sent by the gate under the level and the upload's protocol, against
# public_map.preview (the control app's answer for the deploy review and the Sharing form).
MAP_CHOICES = [("off", 8), *(("area", size) for size in (1, 2, 4, 8, 32)), ("exact", 4)]
MAP_CASES = [(display, size, level, protocol)
             for display, size in MAP_CHOICES
             for level in SENT_CHOICES
             if the_public_map.allowed(MapDisplay(display, size), level, "maintainer")
             for protocol in ("https", "http")]


@needs_node
@pytest.mark.parametrize("display, size, level, protocol", MAP_CASES,
                         ids=[f"{display}-{size}-{level.location}-{level.size}-{protocol}"
                              for display, size, level, protocol in MAP_CASES])
def test_the_public_map_preview_is_what_the_gate_sends(display, size, level, protocol):
    place = Survey(id="3f9a1c2e-si", description=None, lat=45.52252, lon=-122.6912, status="used", source="ui",
                   created_at="", updated_at="", headings=[], timezone=None, keep_pictures=False,
                   map_display=display, map_size=size)
    deployment = SENT_PLACES["docs-point"]
    block = wanted_block("maintainer", "tb.example.invalid", SENT_SHARE, level, deployment, True,
                         the_public_map.entries([place], level, "maintainer").places)
    config = new_device_config()
    config["sharing"] = block.model_dump()
    config["thingsboard"] = {"enabled": True, "host": "tb.example.invalid", "protocol": protocol}
    config["deployment"] = {"survey_id": deployment.survey_id, "lat": deployment.lat, "lon": deployment.lon}
    [step] = run_functions([(node_by_id(INIT_DEFAULTS), {"payload": config})],
                           env={"TM_THINGSBOARD_ACCESS_TOKEN": "tb-placeholder-0001"})["results"]
    loaded = step["result"]["payload"]
    assert loaded["thingsboard"]["url"] == f"{protocol}://tb.example.invalid"
    sent = attributes({"deployments": GATE_ATTRIBUTES["deployments"]}, sharing=loaded["sharing"],
                      thingsboard=loaded["thingsboard"], deployment=loaded["deployment"])
    asked = the_public_map.preview(place, MapDisplay(display, size), level, "maintainer", protocol == "https")
    assert sent["public_map"] == asked.payload["public_map"]
    assert asked.listed == bool(sent["public_map"]["places"])


SHARING_NONE = {**SHARING_ON, "location": "none", "rounded_rows": False, "public_map": False, "public_places": {}}


@needs_node
@pytest.mark.parametrize("sharing", [
    SHARING_NONE,
    {**SHARING_AREA, "rounded_rows": False, "approximate_location": area_of(32)},
], ids=["none", "size-32"])
def test_gate_empties_the_rows_when_the_choice_says_so(sharing):
    """No location and size 32 send no rounded location: each row's own types say how it is emptied."""
    assert_rows_emptied(deployments_attribute(sharing=sharing), deployments_telemetry(sharing=sharing))


@needs_node
def test_gate_empties_the_rows_for_no_location_whatever_rounded_rows_says():
    """A hand edit that pairs `location: none` with `rounded_rows: true` sends no coordinates: No location empties the
    rows whatever `rounded_rows` says. Every other field goes as it was, and nothing goes beside the rows."""
    config = new_device_config()
    config["sharing"] = {**SHARING_NONE, "rounded_rows": True}
    [step] = run_functions([(node_by_id(INIT_DEFAULTS), {"payload": config})])["results"]
    sharing = step["result"]["payload"]["sharing"]
    assert (sharing["location"], sharing["rounded_rows"]) == ("none", True)
    sent = deployments_attribute(sharing=sharing)
    assert_rows_emptied(sent, deployments_telemetry(sharing=sharing))
    assert sent["consents"]["location"] == "none"
    assert (sent["approximate_location"], sent["exact_location"], sent["public_map"]) == ({}, {}, {})


@needs_node
@pytest.mark.parametrize("sharing", [
    *[{**SHARING_AREA, "approximate_location": area_of(size)} for size in (1, 2, 4, 8)],
    SHARING_ON,
], ids=["size-1", "size-2", "size-4", "size-8", "exact"])
def test_gate_sends_the_rows_as_stored_for_the_finer_choices(sharing):
    assert_rows_as_stored(deployments_attribute(sharing=sharing), deployments_telemetry(sharing=sharing))


@needs_node
def test_gate_sends_the_rows_as_stored_without_a_block():
    """A unit with no sharing: block (init config defaults gives it no host) sends what it sent before the choice."""
    sent = deployments_attribute(sharing=SHARING_OFF)
    assert_rows_as_stored(sent, deployments_telemetry(sharing=SHARING_OFF))
    assert sent["consents"] == CONSENTS_OFF
    assert (sent["approximate_location"], sent["exact_location"], sent["public_map"]) == ({}, {}, {})


@needs_node
def test_gate_sends_the_rows_as_stored_with_a_block_for_another_server():
    sharing = {**SHARING_NONE, "host": "other.example.invalid"}
    sent = deployments_attribute(sharing=sharing)
    assert_rows_as_stored(sent, deployments_telemetry(sharing=sharing))
    assert sent["consents"] == CONSENTS_OFF
    assert (sent["approximate_location"], sent["exact_location"], sent["public_map"]) == ({}, {}, {})


@needs_node
def test_gate_empties_the_rows_of_an_old_block_made_for_this_server():
    """Review Focus 1: new flows meet the old block (exact_location: true, no location, no rounded_rows). Nothing
    exact goes, and the rows go out emptied until the control app rewrites the block."""
    config = new_device_config()
    config["sharing"] = OLD_SHARING
    [step] = run_functions([(node_by_id(INIT_DEFAULTS), {"payload": config})])["results"]
    sharing = step["result"]["payload"]["sharing"]
    sent = deployments_attribute(sharing=sharing)
    assert_rows_emptied(sent, deployments_telemetry(sharing=sharing))
    assert sent["consents"] == {"share_data": True, "location": "none", "public_map": False,
                                "notice_version": "2026-11", "target": "maintainer"}
    assert (sent["approximate_location"], sent["exact_location"], sent["public_map"]) == ({}, {}, {})


@needs_node
@pytest.mark.parametrize("value", [MISSING, "true", 1], ids=["missing", "string", "number"])
def test_gate_empties_the_rows_when_rounded_rows_is_missing_or_not_true(value):
    sharing = {key: item for key, item in SHARING_AREA.items() if key != "rounded_rows"}
    if value is not MISSING:
        sharing["rounded_rows"] = value
    assert_rows_emptied(deployments_attribute(sharing=sharing), deployments_telemetry(sharing=sharing))


@needs_node
def test_gate_sends_the_area_as_given():
    sent, logged = gate({"type": "attributes", "payload": {"deployments": GATE_ATTRIBUTES["deployments"]}},
                        sharing=SHARING_AREA)
    assert sent["payload"]["approximate_location"] == AREA
    assert sent["payload"]["consents"]["location"] == "approximate"
    assert sent["payload"]["exact_location"] == {}
    assert logged == []
    # only the four keys go, a whole number written as 340.0 among them (YAML's float is JS's 340)
    sent = deployments_attribute(sharing={**SHARING_AREA, "approximate_location": {**AREA, "note": "x"}})
    assert sent["approximate_location"] == AREA


@needs_node
@pytest.mark.parametrize("area", [
    {**AREA, "radius_m": 0},
    {**AREA, "radius_m": 5001},
    {**AREA, "radius_m": 1.5},
    {**AREA, "radius_m": "340"},
    {**AREA, "radius_m": True},
    {**AREA, "lat": 91},
    {**AREA, "lon": -181},
    {**AREA, "lon": "-122.6925"},
    {**AREA, "survey_id": "3F9A1C2E-si"},
    {**AREA, "survey_id": "3f9a1c2e"},
    {key: value for key, value in AREA.items() if key != "lat"},
    [AREA],
    "3f9a1c2e-si",
], ids=["radius-0", "radius-5001", "radius-fraction", "radius-text", "radius-bool", "lat-91", "lon-181", "lon-text",
        "survey-upper-case", "survey-other-form", "no-lat", "a-list", "text"])
def test_gate_leaves_out_an_area_it_cannot_trust(area):
    sent, logged = gate({"type": "attributes", "payload": {"deployments": GATE_ATTRIBUTES["deployments"]}},
                        sharing={**SHARING_AREA, "approximate_location": area})
    assert sent["payload"]["approximate_location"] == {}
    [warning] = warnings_of(logged)
    assert "approximate location" in warning
    for value in ("45.5225", "122.6925", "340", "3f9a1c2e", "3F9A1C2E", "tb.example.invalid"):
        assert value not in json.dumps(logged)


@needs_node
def test_gate_leaves_out_an_area_for_another_survey():
    """Review Focus 2: an area that names another place than the file's never goes beside this place's rows."""
    sent, logged = gate({"type": "attributes", "payload": {"deployments": GATE_ATTRIBUTES["deployments"]}},
                        sharing={**SHARING_AREA, "approximate_location": {**AREA, "survey_id": OTHER_SURVEY}})
    assert sent["payload"]["approximate_location"] == {}
    [warning] = warnings_of(logged)
    assert OTHER_SURVEY not in warning and "3f9a1c2e-si" not in warning and "340" not in warning
    sent = deployments_attribute(sharing=SHARING_AREA, deployment={**GATE_PLACE, "survey_id": None})
    assert sent["approximate_location"] == {}


@needs_node
@pytest.mark.parametrize("location", ["none", "exact"])
def test_gate_sends_no_area_unless_the_location_is_approximate(location):
    sent = deployments_attribute(sharing={**SHARING_AREA, "location": location})
    assert sent["approximate_location"] == {}
    assert sent["consents"]["location"] == location


@needs_node
def test_gate_sends_no_area_and_no_warning_when_the_block_has_none():
    """The place in use has no location: the control app writes no area, which is no fault."""
    for empty in (None, {}):
        sent, logged = gate({"type": "attributes", "payload": {"deployments": GATE_ATTRIBUTES["deployments"]}},
                            sharing={**SHARING_AREA, "approximate_location": empty})
        assert sent["payload"]["approximate_location"] == {} and logged == []


@needs_node
def test_gate_sends_the_exact_location_only_for_the_exact_choice():
    sent = deployments_attribute(sharing=SHARING_ON)
    assert sent["consents"] == {"share_data": True, "location": "exact", "public_map": True,
                                "notice_version": "2026-12", "target": "maintainer"}
    assert sent["exact_location"] == {"survey_id": "3f9a1c2e-si", "lat": 45.52252, "lon": -122.6912}
    assert sent["approximate_location"] == {}
    sent = deployments_attribute(sharing=SHARING_ON,
                                 thingsboard={**GATE_THINGSBOARD, "url": "http://tb.example.invalid"})
    assert sent["exact_location"] == {}
    assert sent["consents"]["location"] == "exact"
    sent = deployments_attribute(sharing=SHARING_ON,
                                 thingsboard={**GATE_THINGSBOARD, "url": "HTTPS://tb.example.invalid"})
    assert sent["exact_location"] == {"survey_id": "3f9a1c2e-si", "lat": 45.52252, "lon": -122.6912}
    for location in ("approximate", "none", "Exact"):
        sent = deployments_attribute(sharing={**SHARING_ON, "location": location})
        assert sent["exact_location"] == {}, location


@needs_node
def test_gate_sends_no_exact_location_to_a_host_the_choice_was_not_made_for():
    sent = deployments_attribute(sharing=SHARING_ON, thingsboard={"host": "other.example.invalid",
                                                                  "url": "https://other.example.invalid"})
    assert sent["exact_location"] == {}
    assert sent["public_map"] == {}
    assert sent["consents"]["location"] == "approximate"
    assert sent["consents"]["public_map"] is False
    sent = deployments_attribute(sharing={**SHARING_ON, "host": None},
                                 thingsboard={"url": "https://tb.example.invalid"})
    assert (sent["consents"]["location"], sent["exact_location"]) == ("approximate", {})


@needs_node
@pytest.mark.parametrize("sharing, thingsboard", [
    (SHARING_ON, {"host": "other.example.invalid", "url": "https://other.example.invalid"}),
    ({**SHARING_ON, "host": None}, GATE_THINGSBOARD),
    (SHARING_ON, {"url": "https://tb.example.invalid"}),
], ids=["other-host", "no-block-host", "no-upload-host"])
def test_gate_names_no_target_or_notice_for_a_server_the_choice_was_not_made_for(sharing, thingsboard):
    """The consents attribute describes the server it is sent to: the block's target and notice version go only to
    the host the block was made for."""
    sent = deployments_attribute(sharing=sharing, thingsboard=thingsboard)
    assert sent["consents"] == CONSENTS_OFF


@needs_node
def test_gate_names_the_target_and_notice_for_the_server_the_choice_was_made_for():
    sent = deployments_attribute(sharing={**SHARING_NONE, "target": "own"})
    assert (sent["consents"]["target"], sent["consents"]["notice_version"]) == ("own", "2026-12")


@needs_node
@pytest.mark.parametrize("given, expected", SHARING_HOST_CASES,
                         ids=[f"host-{index}" for index in range(len(SHARING_HOST_CASES))])
def test_gate_compares_hosts_by_the_shared_rule(given, expected):
    """thingsboard.host is normalised by the same rule as sharing.host before the two are compared."""
    sent = deployments_attribute(sharing=SHARING_ON, thingsboard={"host": given, "url": "https://tb.example.invalid"})
    assert sent["consents"]["location"] == ("exact" if expected == "tb.example.invalid" else "approximate")


@needs_node
def test_gate_exact_location_needs_a_point_and_reads_quoted_numbers():
    sent = deployments_attribute(sharing=SHARING_ON, deployment={**GATE_PLACE, "lat": ""})
    assert sent["exact_location"] == {}
    sent = deployments_attribute(sharing=SHARING_ON, deployment={**GATE_PLACE, "lat": "45.522520", "lon": "-122.69120"})
    assert sent["exact_location"] == {"survey_id": "3f9a1c2e-si", "lat": 45.52252, "lon": -122.6912}
    sent = deployments_attribute(sharing=SHARING_ON, deployment={**GATE_PLACE, "survey_id": None})
    assert sent["exact_location"] == {}


@needs_node
def test_gate_public_map_lists_the_places():
    def public_map(sharing, thingsboard=None):
        out, logged = gate({"type": "attributes", "payload": {"deployments": GATE_ATTRIBUTES["deployments"]}},
                           sharing=sharing, thingsboard=thingsboard)
        return out["payload"], warnings_of(logged)

    both = {"places": {"3f9a1c2e-si": MAP_AREA_PLACE, OTHER_SURVEY: MAP_BLOCK_PLACE}}
    area_only = {"places": {"3f9a1c2e-si": MAP_AREA_PLACE}}
    sent, warnings = public_map(SHARING_ON)
    assert (sent["public_map"], sent["consents"]["public_map"], warnings) == (both, True, [])
    # an own target sends the places as the maintainer's does
    assert public_map({**SHARING_ON, "target": "own"})[0]["public_map"] == both
    # a block goes only with the exact location over https
    for sharing, thingsboard in [({**SHARING_ON, "location": "approximate"}, None),
                                 ({**SHARING_ON, "location": "none"}, None),
                                 (SHARING_ON, {**GATE_THINGSBOARD, "url": "http://tb.example.invalid"})]:
        sent, warnings = public_map(sharing, thingsboard)
        assert sent["public_map"] == area_only
        [warning] = warnings
        assert "block" in warning and OTHER_SURVEY not in warning and "45.0025" not in warning
    sent, warnings = public_map({**SHARING_ON, "public_map": False})
    assert (sent["public_map"], sent["consents"]["public_map"], warnings) == ({}, False, [])
    sent, warnings = public_map({**SHARING_ON, "public_map": "true"})
    assert (sent["public_map"], sent["consents"]["public_map"]) == ({}, False)
    sent, warnings = public_map({**SHARING_ON, "public_places": {}})
    assert (sent["public_map"], warnings) == ({"places": {}}, [])
    # only the four keys of a place go
    sent, _ = public_map({**SHARING_ON, "public_places": {"3f9a1c2e-si": {**MAP_AREA_PLACE, "note": "x"}}})
    assert sent["public_map"] == area_only


@needs_node
@pytest.mark.parametrize("places", [
    {"3f9a1c2e-si": {**MAP_AREA_PLACE, "mode": "point"}},
    {"3f9a1c2e-si": {**MAP_AREA_PLACE, "mode": None}},
    {"not-a-survey": MAP_AREA_PLACE},
    {"3f9a1c2e-si": {**MAP_AREA_PLACE, "radius_m": 0}},
    {"3f9a1c2e-si": {**MAP_AREA_PLACE, "lat": 91}},
    {"3f9a1c2e-si": {**MAP_AREA_PLACE, "lon": "-122.6925"}},
    {"3f9a1c2e-si": [MAP_AREA_PLACE]},
    [MAP_AREA_PLACE],
], ids=["mode-point", "no-mode", "key-not-a-survey", "radius-0", "lat-91", "lon-text", "place-a-list",
        "places-a-list"])
def test_gate_leaves_out_a_public_place_it_cannot_trust(places):
    out, logged = gate({"type": "attributes", "payload": {"deployments": GATE_ATTRIBUTES["deployments"]}},
                       sharing={**SHARING_ON, "public_places": places})
    assert out["payload"]["public_map"] == {"places": {}}
    [warning] = warnings_of(logged)
    for value in ("45.5225", "122.6925", "340", "3f9a1c2e", "not-a-survey"):
        assert value not in warning


@needs_node
def test_gate_never_turns_a_block_into_an_area():
    for location in ("approximate", "none"):
        sharing = {**SHARING_ON, "location": location, "approximate_location": None}
        sent = deployments_attribute(sharing=sharing)
        assert OTHER_SURVEY not in sent["public_map"]["places"]
        assert OTHER_SURVEY not in json.dumps(sent)
        assert sent["approximate_location"] == {}


@needs_node
def test_gate_judges_a_waiting_message_by_the_config_it_is_sent_under():
    """Review Focus 5: a message that waited in the rate limit while the choice was made No location leaves emptied."""
    msg = {"type": "attributes", "payload": {"deployments": GATE_ATTRIBUTES["deployments"]}}
    telemetry = {"type": "telemetry", "payload": {"ts": TS, "values": {"deployments": GATE_TELEMETRY["deployments"]}}}
    config = {"sharing": SHARING_AREA, "thingsboard": {"enabled": True, **GATE_THINGSBOARD}, "deployment": GATE_PLACE}
    change = {"id": "change-the-config", "func": "global.set('config', msg.config); return null;"}
    run = run_functions([(gate_node(), msg), (gate_node(), telemetry),
                         (change, {"config": {**config, "sharing": SHARING_NONE}}),
                         (gate_node(), msg), (gate_node(), telemetry)],
                        context={"config": config, "tm_warned": {}, "upload_lists": upload_lists()})
    before, before_telemetry, changed, after, after_telemetry = [step["result"] for step in run["results"]]
    assert changed is None
    before, before_telemetry = before["payload"], before_telemetry["payload"]
    after, after_telemetry = after["payload"], after_telemetry["payload"]
    assert_rows_as_stored(before, before_telemetry["values"]["deployments"])
    assert before["approximate_location"] == AREA
    assert_rows_emptied(after, after_telemetry["values"]["deployments"])
    assert after["approximate_location"] == {} and after["consents"]["location"] == "none"


def test_the_gate_holds_no_rule_for_the_square():
    """Node-RED does no geometry: the control app works out every area, and the gate passes it on."""
    flows = json.loads(FLOWS.read_text())
    for node_id in ("ae3349867027d005", INIT_DEFAULTS):
        func = node_by_id(node_id)["func"]
        for word in ("1250", "0.00125", "111320", "111_320", "Math.cos"):
            assert word not in func, (node_id, word)
    assert named(flows, "upload gate")["id"] == "ae3349867027d005"


@needs_node
@pytest.mark.parametrize("given, expected", [("2026-12", "2026-12"), ("", None), (3, None), (None, None)])
def test_gate_reads_notice_version_as_init_config_defaults_does(given, expected):
    sent = deployments_attribute(sharing={**SHARING_ON, "notice_version": given})
    assert sent["consents"]["notice_version"] == expected


@needs_node
@pytest.mark.parametrize("msg", [
    {"type": "settings", "payload": {"event": {}}},
    {"payload": {"ts": TS, "values": {"event": {}}}},
    {"type": "attributes", "payload": "radarinfo"},
    {"type": "telemetry", "payload": None},
    {"type": "telemetry"},
], ids=["unknown-type", "no-type", "attributes-not-a-mapping", "telemetry-null", "no-payload"])
def test_gate_sends_nothing_it_cannot_read(msg):
    out, logged = gate(msg)
    assert out is None
    assert all(level == "warn" for level, _, _ in logged)


@needs_node
@pytest.mark.parametrize("msg", [
    {"type": "attributes", "payload": {"deployments": "picam_h265"}},
    {"type": "attributes", "payload": {"deployments": [GATE_ATTRIBUTES["deployments"]]}},
    {"type": "telemetry", "payload": {"ts": TS, "values": {"deployments": [GATE_ROW]}}},
    {"type": "telemetry", "payload": {"ts": TS, "values": {"deployments": {"surprise": [GATE_ROW]}}}},
    {"type": "telemetry", "payload": {"ts": TS, "values": {"deployments": {"updatedDeployment": "kept-on-the-unit"}}}},
], ids=["attribute-not-a-mapping", "attribute-a-list", "telemetry-not-a-mapping", "telemetry-unknown-key-only",
        "telemetry-list-not-an-array"])
def test_gate_leaves_out_a_deployments_value_it_cannot_read(msg):
    out, logged = gate(msg)
    assert out is None
    assert logged and all(level == "warn" for level, _, _ in logged)
    assert "kept-on-the-unit" not in json.dumps(logged)


@needs_node
def test_gate_keeps_the_rest_when_a_deployments_attribute_is_left_out():
    out, _ = gate({"type": "attributes", "payload": {"deployments": "picam_h265", "other": "kept"}},
                  lists={**upload_lists(), "attributes": ["deployments", "other"]})
    assert out["payload"] == {"other": "kept"}


@needs_node
def test_gate_keeps_only_the_two_lists_of_telemetry_deployments_and_only_arrays():
    deployments = {"currentDeployment": [GATE_ROW], "updatedDeployment": "kept-on-the-unit",
                   "surprise": [{"note": "kept-on-the-unit"}]}
    out, logged = gate({"type": "telemetry", "payload": {"ts": TS, "values": {"deployments": deployments}}})
    assert out["payload"] == {"ts": TS, "values": {"deployments": {"currentDeployment": [GATE_ROW]}}}
    assert "kept-on-the-unit" not in json.dumps(logged)
    assert all(level == "warn" for level, _, _ in logged)


@needs_node
def test_gate_drops_rows_that_are_not_mappings():
    rows = [GATE_ROW, "kept-on-the-unit", None, ["kept-on-the-unit"], 7]
    payload = {"ts": TS, "values": {"deployments": {"updatedDeployment": rows, "currentDeployment": [GATE_ROW]}}}
    out, logged = gate({"type": "telemetry", "payload": payload})
    assert out["payload"]["values"]["deployments"] == {"updatedDeployment": [GATE_ROW], "currentDeployment": [GATE_ROW]}
    assert logged and "kept-on-the-unit" not in json.dumps(logged)
    attribute = {**GATE_ATTRIBUTES["deployments"], "picam_h265": "kept-on-the-unit", "extra": None}
    sent = attributes({"deployments": attribute})["deployments"]
    assert set(sent) == {"deploymentTopLevel"}
    assert sent["deploymentTopLevel"] == GATE_ATTRIBUTES["deployments"]["deploymentTopLevel"]


@needs_node
def test_gate_warns_once_about_a_shape_it_cannot_read():
    bad = {"type": "attributes", "payload": {"deployments": "picam_h265"}}
    run = gate_run([bad, bad])
    warnings = [text for step in run["results"] for level, text, _ in step["logged"] if level == "warn"]
    assert len(warnings) == 1 and "picam_h265" not in warnings[0]


@needs_node
@pytest.mark.parametrize("thingsboard", [
    {**GATE_THINGSBOARD, "enabled": False},
    {**GATE_THINGSBOARD, "enabled": "true"},
    {**GATE_THINGSBOARD, "enabled": None},
    {**GATE_THINGSBOARD, "enabled": 1},
], ids=["off", "string", "null", "number"])
def test_gate_sends_nothing_while_the_upload_is_off(thingsboard):
    """A message that waited in the rate limit while Share data was turned off is not sent on."""
    item = {"ts": TS, "values": {"event": GATE_TELEMETRY["event"]}}
    for msg in ({"type": "telemetry", "payload": item}, {"type": "attributes", "payload": {"deployments": GATE_ATTRIBUTES["deployments"]}}):
        [step] = run_functions([(gate_node(), msg)], context={
            "config": {"sharing": SHARING_OFF, "thingsboard": thingsboard, "deployment": GATE_PLACE},
            "tm_warned": {}})["results"]
        assert step["result"] is None and step["logged"] == []


@needs_node
def test_gate_sends_nothing_without_a_thingsboard_block():
    [step] = run_functions([(gate_node(), {"type": "telemetry", "payload": {"ts": TS, "values": {"event": {}}}})],
                           context={"config": {"sharing": SHARING_OFF}, "tm_warned": {}})["results"]
    assert step["result"] is None and step["logged"] == []


@needs_node
def test_gate_sends_only_the_type_and_the_payload():
    """Properties an upstream node left on msg (headers, cookies) would reach the http request node: none pass."""
    item = {"ts": TS, "values": {"event": GATE_TELEMETRY["event"]}}
    out, _ = gate({"type": "telemetry", "payload": item, "headers": {"x-note": "kept-on-the-unit"}, "topic": "t"})
    assert out == {"type": "telemetry", "payload": item}


def test_everything_uploaded_passes_the_gate():
    """The gate comes after the rate limit: a message waiting there is judged under the config it is sent with, the
    one the URL templates read."""
    flows, nodes = thingsboard_nodes()
    by_id = {node["id"]: node for node in flows}
    gate = named(flows, "upload gate")
    assert gate["z"] == tab_id(flows, "thingsboard")
    assert (gate["type"], gate["outputs"], gate["initialize"], gate["finalize"]) == ("function", 1, "", "")
    def into(node_id):
        return [node["id"] for node in flows if node_id in sum(node.get("wires", []), [])]

    assert by_id[ENABLED_SWITCH]["wires"] == [[RATE_LIMIT]] and into(RATE_LIMIT) == [ENABLED_SWITCH]
    assert by_id[RATE_LIMIT]["wires"] == [[gate["id"]]] and into(gate["id"]) == [RATE_LIMIT]
    assert gate["wires"] == [[PROTOCOL_SWITCH]] and into(PROTOCOL_SWITCH) == [gate["id"]]
    downstream = {node["id"] for node in reachable(by_id, [gate["id"]])}
    assert UPLOAD_REQUEST in downstream
    cut = {**by_id, gate["id"]: {**gate, "wires": [[]]}}
    starts = [node["id"] for node in nodes if node["id"] not in downstream]
    assert UPLOAD_REQUEST not in {node["id"] for node in reachable(cut, starts)}
    assert {node["id"] for node in nodes if node["type"] == "http request"} == {UPLOAD_REQUEST}


def test_upload_lists_file():
    lists = upload_lists()
    assert list(lists) == ["telemetry", "attributes", "event", "deployment", "watch_camera", "watch_radar",
                           "setup_device", "setup_camera", "setup_radar", "setup_radar_other_answers"]
    assert lists["telemetry"] == ["event", "radar", "airquality", "deployments", "watch", "setup"]
    assert lists["attributes"] == ["deployments"]
    assert lists["event"] == [name for name in EVENT_COLUMNS if name not in KEPT_ON_THE_UNIT]
    assert lists["deployment"] == DEPLOYMENT_COLUMNS
    assert lists["watch_camera"] == WATCH_CAMERA_COLUMNS and lists["watch_radar"] == WATCH_RADAR_COLUMNS
    assert lists["setup_device"] == sent_columns(SETUP_DEVICE_COLUMNS)
    assert lists["setup_camera"] == sent_columns(SETUP_CAMERA_COLUMNS)
    assert lists["setup_radar"] == sent_columns(SETUP_RADAR_COLUMNS) == SETUP_RADAR_COLUMNS
    assert lists["setup_radar_other_answers"] == [key for key, _, _ in RADAR_OTHER]
    assert all(len(names) == len(set(names)) for names in lists.values())
    # one name per line, so two changes that each add a field merge without touching the same line
    assert all(line.count('"') <= 2 for line in UPLOAD_LISTS.read_text().splitlines())


EVENT_TELEMETRY = "4bec488857c0553f"  # thingsboard: format event telemetry
POSITIONS = {"path_data": [[[0.25, 0.5], 1761800000.1], [[0.75, 0.55], 1761800003.9]],
             "box": [0.75, 0.5, 0.25, 0.25], "best_box": [0.25, 0.25, 0.25, 0.25]}
DWELL = {"stationary_time": 2.5, "stops": 1, "zone_times": {"zone_near": {"time": 1.2, "stationary": 0}}}


def kept_on_the_unit_in(node):
    [names] = re.findall(r"const KEPT_ON_THE_UNIT = (\[[^\]]*\]);", node["func"])
    return set(json.loads(names))


def test_positions_are_the_event_fields_kept_on_the_unit():
    assert {"path_data", "box", "best_box"} <= KEPT_ON_THE_UNIT
    assert not KEPT_ON_THE_UNIT & set(upload_lists()["event"])
    assert {"stationary_time", "stops", "zone_times"} <= set(upload_lists()["event"])
    assert kept_on_the_unit_in(node_by_id(EVENT_TELEMETRY)) == KEPT_ON_THE_UNIT


@needs_node
def test_the_event_is_sent_without_its_positions():
    event = {**GATE_TELEMETRY["event"], **POSITIONS, **DWELL}
    [step] = run_functions([(node_by_id(EVENT_TELEMETRY), {"payload": event})])["results"]
    sent = step["result"]["payload"]
    assert sent["ts"] == event["frame_time"] * 1000
    assert sent["values"]["event"] == {**GATE_TELEMETRY["event"], **DWELL}
    out, logged = gate({"type": "telemetry", "payload": sent})
    assert out["payload"]["values"]["event"] == {**GATE_TELEMETRY["event"], **DWELL} and logged == []


@needs_node
def test_gate_keeps_an_events_positions_on_the_unit():
    event = {**GATE_TELEMETRY["event"], **POSITIONS, **DWELL}
    out, logged = gate({"type": "telemetry", "payload": {"ts": TS, "values": {"event": event}}})
    assert out["payload"]["values"]["event"] == {**GATE_TELEMETRY["event"], **DWELL}
    assert sorted(warnings_of(logged)) == sorted(
        f"ThingsBoard upload: left out event.{name}, which isn't on the list of what is shared."
        for name in POSITIONS)
    assert "0.25" not in json.dumps(logged)


def test_an_events_positions_are_still_saved():
    """The upload's list is not the table's: the three stay columns of events, and the insert still writes them."""
    assert {"path_data", "box", "best_box"} <= set(EVENT_COLUMNS)


STOPPED_NODES = {
    "99dfff63ac837bc8", "24c1b5f3bff3834c", "521115ddd5741eea",  # thingsboard: system-metrics
    "d367cb76b239682f", "e507fdc9cbf67095",                      # thingsboard: the sysinfo attributes
    "3c299af3b0814ea5", "d046a343ebc5fe81", "486556a1e7fce8cf",  # system: the metrics group, the join, the link
}
OS_NODE_TYPES = {"OS", "Drives", "Uptime", "CPUs", "Loadavg", "Memory", "NetworkIntf"}
SYSTEM_LINES = ["fe2e9d1af38b2ca8", "ab89cf1a793d2be5", "b6bb1e836852dc04", "c0a27f9a895a1a94",
                "0dccfc4a6467f7f4", "8fd2b9ab457b5065"]  # system: set global.deviceAttributes.<name>


def test_nothing_makes_system_metrics_or_sysinfo():
    nodes = json.loads(FLOWS.read_text())
    assert not STOPPED_NODES & {node["id"] for node in nodes}
    assert not [node["id"] for node in nodes if node["type"] in OS_NODE_TYPES]
    assert not [node["id"] for node in nodes if node["type"] == "function"
                and ("sysinfo_" in node["func"] or "system_metrics" in node["func"])]
    package = json.loads((FLOWS.parent / "package.json").read_text())
    assert "node-red-contrib-os" not in package["dependencies"]
    lists = upload_lists()
    assert "system_metrics" not in lists["telemetry"]
    assert not [name for name in lists["attributes"] if name.startswith("sysinfo_")]


def test_the_old_dashboards_system_lines_keep_their_text_nodes():
    for node_id in SYSTEM_LINES:
        [wired] = node_by_id(node_id)["wires"]
        assert [node_by_id(target)["type"] for target in wired] == ["ui_text"]


def test_the_lists_readme_names_every_list():
    readme = (UPLOAD_LISTS.parent / "README.md").read_text()
    assert [key for key in upload_lists() if f"`{key}`" not in readme] == []


def test_the_gate_holds_no_list_of_its_own():
    func = gate_node()["func"]
    assert 'global.get("upload_lists")' in func
    assert "const TELEMETRY" not in func and "const ATTRIBUTES" not in func and '"airquality"' not in func


@needs_node
@pytest.mark.parametrize("lists", [
    None, {}, [], "event", {"telemetry": ["event"], "attributes": []},
    {"telemetry": "event", "attributes": [], "event": []},
    {"telemetry": ["event"], "attributes": [], "event": ["id", 7]},
    {key: names for key, names in upload_lists().items() if key != "watch_camera"},
    {**upload_lists(), "watch_radar": ["time", 7]},
    {key: names for key, names in upload_lists().items() if key != "deployment"},
    {**upload_lists(), "deployment": ["id", 7]},
    {key: names for key, names in upload_lists().items() if key != "setup_device"},
    {**upload_lists(), "setup_camera": ["id", 7]},
    {key: names for key, names in upload_lists().items() if key != "setup_radar"},
    {**upload_lists(), "setup_radar": ["id", 7]},
    {key: names for key, names in upload_lists().items() if key != "setup_radar_other_answers"},
    {**upload_lists(), "setup_radar_other_answers": ["clock", 7]},
], ids=["missing", "empty", "list", "text", "no-event-list", "telemetry-not-a-list", "a-name-that-is-not-text",
        "no-watch-camera-list", "watch-radar-name-not-text", "no-deployment-list", "deployment-name-not-text",
        "no-setup-device-list", "setup-camera-name-not-text", "no-setup-radar-list", "setup-radar-name-not-text",
        "no-setup-radar-other-answers-list", "setup-radar-other-answers-name-not-text"])
def test_gate_sends_nothing_without_readable_lists(lists):
    msgs = [{"type": "telemetry", "payload": {"ts": TS, "values": {"event": GATE_TELEMETRY["event"]}}},
            {"type": "attributes", "payload": {"deployments": GATE_ATTRIBUTES["deployments"]}}]
    run = gate_run(msgs, lists=lists)
    assert [step["result"] for step in run["results"]] == [None, None]
    assert [entry for step in run["results"] for entry in step["logged"]] == [["warn", LISTS_WARNING, False]]
    assert run["global"]["tm_warned"] == {"upload:lists": True}


@needs_node
def test_gate_keeps_only_the_listed_event_fields():
    event = {**GATE_TELEMETRY["event"], "surprise": "kept-on-the-unit"}
    item = {"type": "telemetry", "payload": {"ts": TS, "values": {"event": event}}}
    run = gate_run([item, item])
    for step in run["results"]:
        assert step["result"]["payload"] == {"ts": TS, "values": {"event": GATE_TELEMETRY["event"]}}
    warnings = [text for step in run["results"] for _, text, _ in step["logged"]]
    assert warnings == ["ThingsBoard upload: left out event.surprise, which isn't on the list of what is shared."]
    assert "kept-on-the-unit" not in json.dumps(run["results"])
    assert run["global"]["tm_warned"] == {"upload:event.surprise": True}


@needs_node
@pytest.mark.parametrize("event", ["text", ["id"], None, 7, {"surprise": 1}],
                         ids=["text", "list", "null", "number", "no-listed-field"])
def test_gate_leaves_out_an_event_it_cannot_read(event):
    radar = GATE_TELEMETRY["radar"]
    out, _ = gate({"type": "telemetry", "payload": {"ts": TS, "values": {"event": event, "radar": radar}}})
    assert out["payload"] == {"ts": TS, "values": {"radar": radar}}
    out, _ = gate({"type": "telemetry", "payload": {"ts": TS, "values": {"event": event}}})
    assert out is None


WATCH_VALUE = {"cameras": [CAMERA_ROWS[0]], "radars": [RADAR_ROWS[0]]}


def watch_item(value):
    return {"type": "telemetry", "payload": {"ts": TICK_MS, "values": {"watch": value}}}


@needs_node
def test_gate_keeps_only_the_listed_deployment_fields():
    """A telemetry row goes out with the listed fields, the five and the eight of the radar's aim among them, and a
    key that isn't listed is named once as deployment.<key>, never with its value."""
    row = {**GATE_ROW, **MOUNTING, **AIM}
    unlisted = {**row, "note": "kept-on-the-unit"}
    payload = {"ts": TS, "values": {"deployments": {"updatedDeployment": [unlisted], "currentDeployment": [unlisted]}}}
    out, logged = gate({"type": "telemetry", "payload": payload})
    assert out["payload"]["values"]["deployments"] == {"updatedDeployment": [row], "currentDeployment": [row]}
    assert logged == [["warn", "ThingsBoard upload: left out deployment.note, which isn't on the list of what is "
                               "shared.", False]]
    assert "kept-on-the-unit" not in json.dumps(logged)


@needs_node
def test_gate_cuts_the_deployments_attribute_rows_too():
    """Each sensor's entry is cut to the list; deploymentTopLevel is as it was."""
    top = {"survey_id": "3f9a1c2e-si"}
    sensor = {"sensorType": "cameras", "lat": "45.52", "lon": "-122.69", "heading_deg": "0", "id": "x-d",
              "note": "kept-on-the-unit"}
    sent = attributes({"deployments": {"picam_h265": sensor, "deploymentTopLevel": top}})["deployments"]
    assert sent["deploymentTopLevel"] == top
    assert sent["picam_h265"] == {key: value for key, value in sensor.items() if key != "note"}
    out, logged = gate({"type": "attributes", "payload": {"deployments": {"picam_h265": sensor,
                                                                          "deploymentTopLevel": top}}})
    assert [text for _, text, _ in logged] == [
        "ThingsBoard upload: left out deployment.note, which isn't on the list of what is shared."]
    assert "kept-on-the-unit" not in json.dumps(logged)


@needs_node
def test_gate_drops_a_deployment_row_with_no_listed_field():
    rows = [{"surprise": "kept-on-the-unit"}, GATE_ROW]
    payload = {"ts": TS, "values": {"deployments": {"updatedDeployment": rows, "currentDeployment": [GATE_ROW]}}}
    out, logged = gate({"type": "telemetry", "payload": payload})
    assert out["payload"]["values"]["deployments"] == {"updatedDeployment": [GATE_ROW], "currentDeployment": [GATE_ROW]}
    assert "kept-on-the-unit" not in json.dumps(logged)
    sent = attributes({"deployments": {"picam_h265": {"surprise": "kept-on-the-unit"},
                                       "deploymentTopLevel": {"survey_id": "x-si"}}})["deployments"]
    assert set(sent) == {"deploymentTopLevel"}


@needs_node
def test_gate_still_re_rounds_a_cut_row():
    """location_precision is on the list, so the row is cut first and then re-rounded by it."""
    row = {**deployment_row(location_precision=1), **MOUNTING, "note": "kept-on-the-unit"}
    payload = {"ts": TS, "values": {"deployments": {"updatedDeployment": [row], "currentDeployment": [row]}}}
    out, _ = gate({"type": "telemetry", "payload": payload})
    deployments = out["payload"]["values"]["deployments"]
    for rows in deployments.values():
        [sent] = rows
        assert (sent["lat"], sent["lon"]) == (45.5, -122.7)
        assert {key: sent[key] for key in MOUNTING} == MOUNTING and "note" not in sent


def test_every_deployment_row_key_is_on_the_upload_list():
    """What the engine's rows and the attribute's template write is all on the list, so no key is left out unseen."""
    listed = set(upload_lists()["deployment"])
    assert ROW_KEYS <= listed
    template = named(json.loads(FLOWS.read_text()), "set deployment client side attribute payload")["template"]
    written = set(re.findall(r'^\s*"(\w+)": "\{\{', template, re.M)) - {"survey_id"}
    assert written and written <= listed


@needs_node
def test_gate_keeps_only_the_listed_watch_fields():
    value = {"cameras": [{**CAMERA_ROWS[0], "surprise": "kept-on-the-unit"}],
             "radars": [{**RADAR_ROWS[0], "note": "kept-on-the-unit"}], "extra": [1]}
    run = gate_run([watch_item(value), watch_item(value)])
    for step in run["results"]:
        assert step["result"]["payload"] == {"ts": TICK_MS, "values": {"watch": WATCH_VALUE}}
    warnings = [text for step in run["results"] for _, text, _ in step["logged"]]
    assert sorted(warnings) == sorted(
        f"ThingsBoard upload: left out {key}, which isn't on the list of what is shared."
        for key in ("watch.extra", "watch_camera.surprise", "watch_radar.note"))
    assert "kept-on-the-unit" not in json.dumps(run["results"])


@needs_node
@pytest.mark.parametrize("value", [
    "text", ["cameras"], None, 7, {}, {"extra": []}, {"cameras": "all", "radars": 7}, {"cameras": [], "radars": []},
    {"cameras": ["text", None, 7]}, {"cameras": [{"surprise": 1}]},
], ids=["text", "list", "null", "number", "empty", "no-listed-key", "not-lists", "no-rows", "rows-not-mappings",
        "no-listed-field"])
def test_gate_leaves_out_watch_rows_it_cannot_read(value):
    radar = GATE_TELEMETRY["radar"]
    out, _ = gate({"type": "telemetry", "payload": {"ts": TICK_MS, "values": {"watch": value, "radar": radar}}})
    assert out["payload"] == {"ts": TICK_MS, "values": {"radar": radar}}
    out, _ = gate(watch_item(value))
    assert out is None


def setup_item(value):
    return {"type": "telemetry", "payload": {"ts": TS, "values": {"setup": value}}}


@needs_node
def test_gate_passes_the_setup_rows_field_by_field():
    value = {"device": [{**SETUP_SENT_DEVICE, "surprise": "kept-on-the-unit"}],
             "cameras": [{**SETUP_SENT_CAMERA, "note": "kept-on-the-unit"}], "extra": [1]}
    run = gate_run([setup_item(value), setup_item(value)])
    for step in run["results"]:
        assert step["result"]["payload"] == {"ts": TS, "values": {"setup": SETUP_VALUE}}
    warnings = [text for step in run["results"] for _, text, _ in step["logged"]]
    assert sorted(warnings) == sorted(
        f"ThingsBoard upload: left out {key}, which isn't on the list of what is shared."
        for key in ("setup.extra", "setup_device.surprise", "setup_camera.note"))
    assert "kept-on-the-unit" not in json.dumps(run["results"])


@needs_node
def test_gate_cuts_a_kept_name_that_reaches_it():
    """The engine leaves model_title, model_file, and profile out already; the gate is the second check."""
    kept = {"model_title": "12 Oak St bikes", "model_file": "oak_st.tflite", "profile": "1420_oak_st"}
    value = {"device": [{**SETUP_SENT_DEVICE, "model_title": kept["model_title"], "model_file": kept["model_file"]}],
             "cameras": [{**SETUP_SENT_CAMERA, "profile": kept["profile"]}]}
    run = gate_run([setup_item(value)])
    [step] = run["results"]
    assert step["result"]["payload"] == {"ts": TS, "values": {"setup": SETUP_VALUE}}
    assert sorted(text for _, text, _ in step["logged"]) == sorted(
        f"ThingsBoard upload: left out {key}, which isn't on the list of what is shared."
        for key in ("setup_device.model_title", "setup_device.model_file", "setup_camera.profile"))
    # no kept value is in what is sent, in a warning, or in what the gate remembers (the labels name fields only)
    text = json.dumps(run["results"]) + json.dumps(run["global"])
    assert not [value for value in kept.values() if value in text]


@needs_node
def test_gate_cuts_setup_radar_rows_to_their_list():
    value = {"radars": [{**SETUP_SENT_RADAR, "serial_number": "SN-PLACEHOLDER"}]}
    run = gate_run([setup_item(value), setup_item(value)])
    for step in run["results"]:
        assert step["result"]["payload"] == {"ts": TS, "values": {"setup": {"radars": [SETUP_SENT_RADAR]}}}
    warnings = [text for step in run["results"] for _, text, _ in step["logged"]]
    assert warnings == ["ThingsBoard upload: left out setup_radar.serial_number, which isn't on the list of what is shared."]
    assert "SN-PLACEHOLDER" not in json.dumps(run["results"]) + json.dumps(run["global"])
    # beside the other lists, in one message
    out, _ = gate(setup_item({**SETUP_VALUE, "radars": [SETUP_SENT_RADAR]}))
    assert out["payload"]["values"]["setup"] == {**SETUP_VALUE, "radars": [SETUP_SENT_RADAR]}


OTHER_NOT_A_MAPPING = "ThingsBoard upload: left out a radar's other answers that aren't a mapping."
OTHER_VALUE = "ThingsBoard upload: left out one of a radar's other answers that isn't text or a number."


def radar_setup_item(other):
    return setup_item({"radars": [{**SETUP_SENT_RADAR, "other_answers": other}]})


def sent_radar(step):
    [row] = step["result"]["payload"]["values"]["setup"]["radars"]
    return row


@needs_node
def test_gate_leaves_out_a_radarinfo_attribute():
    out, logged = gate({"type": "attributes",
                        "payload": {"radarinfo": {RADAR: {"Product": "OPS243-C", "SerialNumber": "SN-PLACEHOLDER"}}}})
    assert out is None
    assert [text for _, text, _ in logged] == [
        "ThingsBoard upload: left out radarinfo, which isn't on the list of what is shared."]


@needs_node
def test_gate_keeps_only_the_listed_other_answers():
    other = {**SETUP_SENT_RADAR["other_answers"], "serial_number": "SN-PLACEHOLDER", "Surprise": 1}
    run = gate_run([radar_setup_item(other), radar_setup_item(other)])
    for step in run["results"]:
        assert sent_radar(step) == SETUP_SENT_RADAR
    warnings = [text for step in run["results"] for _, text, _ in step["logged"]]
    assert sorted(warnings) == sorted(
        f"ThingsBoard upload: left out setup_radar_other_answers.{key}, which isn't on the list of what is shared."
        for key in ("serial_number", "Surprise"))
    assert "SN-PLACEHOLDER" not in json.dumps(run["results"]) + json.dumps(run["global"])


@needs_node
@pytest.mark.parametrize("other, warning", [
    ("text", OTHER_NOT_A_MAPPING), (["a"], OTHER_NOT_A_MAPPING), (7, OTHER_NOT_A_MAPPING), (True, OTHER_NOT_A_MAPPING),
    ({}, None), ({"Surprise": 1},
                 "ThingsBoard upload: left out setup_radar_other_answers.Surprise, which isn't on the list of what is "
                 "shared."),
], ids=["text", "list", "number", "true", "empty", "nothing-listed"])
def test_gate_leaves_out_other_answers_it_cannot_read(other, warning):
    out, logged = gate(radar_setup_item(other))
    [row] = out["payload"]["values"]["setup"]["radars"]
    assert row == {**SETUP_SENT_RADAR, "other_answers": None}
    assert [text for _, text, _ in logged] == ([] if warning is None else [warning])


@needs_node
@pytest.mark.parametrize("value", [{"a": 1}, [1], None, True], ids=["mapping", "list", "null", "true"])
def test_gate_leaves_out_an_other_answer_that_is_not_text_or_a_number(value):
    other = {"fft_size": 1024, "build": value}
    run = gate_run([radar_setup_item(other), radar_setup_item(other)])
    for step in run["results"]:
        assert sent_radar(step)["other_answers"] == {"fft_size": 1024}
    assert [text for step in run["results"] for _, text, _ in step["logged"]] == [OTHER_VALUE]


@needs_node
def test_gate_passes_a_radar_row_without_other_answers():
    out, logged = gate(radar_setup_item(None))
    assert out["payload"]["values"]["setup"]["radars"] == [{**SETUP_SENT_RADAR, "other_answers": None}]
    assert logged == []


@needs_node
def test_every_setup_radar_column_is_on_the_upload_list():
    """The table's thirteen columns are on the list, in the table's order, and the engine's row has no others."""
    db = sqlite3.connect(":memory:")
    db.executescript(SCHEMA_SQL.read_text())
    table = [row[1] for row in db.execute("PRAGMA table_info(setup_radar)")]
    db.close()
    assert len(table) == 13 and upload_lists()["setup_radar"] == table
    run = radar_engine({RADAR: RADAR_ANSWERS}, config=UPLOAD_RADAR_CONFIG)
    [row] = run.upload["payload"]["radars"]
    assert list(row) == table


@needs_node
@pytest.mark.parametrize("value", [
    "text", ["device"], None, 7, {}, {"extra": []}, {"device": "all", "cameras": 7}, {"device": [], "cameras": []},
    {"device": ["text", None, 7]}, {"cameras": [{"surprise": 1}]}, {"radars": [{"surprise": 1}]},
    {"radars": "all"}, {"radars": ["text", None]},
], ids=["text", "list", "null", "number", "empty", "no-listed-key", "not-lists", "no-rows", "rows-not-mappings",
        "no-listed-field", "radar-no-listed-field", "radars-not-a-list", "radar-rows-not-mappings"])
def test_gate_leaves_out_setup_rows_it_cannot_read(value):
    radar = GATE_TELEMETRY["radar"]
    out, _ = gate({"type": "telemetry", "payload": {"ts": TS, "values": {"setup": value, "radar": radar}}})
    assert out["payload"] == {"ts": TS, "values": {"radar": radar}}
    out, _ = gate(setup_item(value))
    assert out is None


@needs_node
def test_gate_keeps_the_setup_list_that_has_rows():
    out, logged = gate(setup_item({"device": [SETUP_SENT_DEVICE, "text"], "cameras": []}))
    assert out["payload"]["values"]["setup"] == {"device": [SETUP_SENT_DEVICE]}
    assert logged == [["warn", "ThingsBoard upload: left out setup rows that aren't mappings.", False]]


ZONES_WARNING = "ThingsBoard upload: left out setup zones that are off or whose camera isn't captured."
ZONE_ON = {"key": "zone_capture", "enabled": True}
ZONE_OFF = {"key": "1420_oak_st", "enabled": False}


@needs_node
def test_gate_cuts_zones_that_are_off():
    value = {"cameras": [{**SETUP_SENT_CAMERA, "zones": [ZONE_ON, ZONE_OFF]}]}
    run = gate_run([setup_item(value), setup_item(value)])
    for step in run["results"]:
        assert step["result"]["payload"] == {"ts": TS, "values": {"setup": {"cameras": [SETUP_SENT_CAMERA]}}}
    assert [text for step in run["results"] for _, text, _ in step["logged"]] == [ZONES_WARNING]
    assert run["global"]["tm_warned"] == {"upload:setup_zones": True}
    assert "1420_oak_st" not in json.dumps(run["results"]) + json.dumps(run["global"])


@needs_node
@pytest.mark.parametrize("camera, zones, sensors", [
    ("cam_b", [ZONE_ON], {"cameras": {"cam_a": {"enabled": True}, "cam_b": {"enabled": False}}}),
    ("cam_b", [ZONE_ON], {"cameras": {"cam_a": {"enabled": True}, "cam_b": {"enabled": "true"}}}),
    ("cam_gone", [ZONE_ON], MISSING), ("constructor", [ZONE_ON], MISSING), ("cam_a", [ZONE_ON], None),
    ("cam_a", [ZONE_ON], {"cameras": ["cam_a"]}), ("cam_a", "zone_capture", MISSING),
    ("cam_a", {"zone_capture": ZONE_ON}, MISSING),
], ids=["disabled", "enabled-not-true", "not-in-the-config", "not-an-own-key", "no-sensors", "cameras-not-a-mapping",
        "zones-text", "zones-mapping"])
def test_gate_cuts_the_zones_of_a_camera_that_is_not_captured(camera, zones, sensors):
    row = {**SETUP_SENT_CAMERA, "camera": camera, "zones": zones}
    run = gate_run([setup_item({"cameras": [row]})], sensors=sensors)
    [step] = run["results"]
    expected = {key: value for key, value in row.items() if key != "zones"}
    assert step["result"]["payload"] == {"ts": TS, "values": {"setup": {"cameras": [expected]}}}
    assert [text for _, text, _ in step["logged"]] == [ZONES_WARNING]
    assert "zone_capture" not in json.dumps(step["logged"])


@needs_node
@pytest.mark.parametrize("camera", ["cam_a", "cam_b"])
def test_gate_passes_a_row_without_zones(camera):
    row = {**SETUP_SENT_CAMERA, "camera": camera, "zones": None}
    out, logged = gate(setup_item({"cameras": [row]}))
    assert out["payload"]["values"]["setup"] == {"cameras": [row]} and logged == []


@needs_node
def test_gate_passes_every_zone_that_is_on():
    row = {**SETUP_SENT_CAMERA, "zones": [ZONE_ON, {**ZONE_OFF, "enabled": True}]}
    out, logged = gate(setup_item({"cameras": [row]}))
    assert out["payload"]["values"]["setup"] == {"cameras": [row]} and logged == []


@needs_node
def test_the_engines_rows_pass_the_gate_unchanged():
    """The engine and the gate each apply the zone rule; what the engine sends, the gate lets through as it is."""
    snapshot = {**SETUP_SNAPSHOT, "cameras": {"cam_a": {**SETUP_SNAPSHOT["cameras"]["cam_a"],
                                                        "zones": [SETUP_ZONE, OFF_ZONE]}}}
    run = setup_engine(snapshot, [open_device(frigate_version="0.15.0")],
                       [open_cam_b(), open_camera("cam_gone", row_id="1-dddddddd-sc")], context=with_upload())
    sent = run.upload["payload"]
    assert {row["camera"]: row["zones"] for row in sent["cameras"]}["cam_b"] is None
    [formatted] = run_functions([(named(json.loads(FLOWS.read_text()), "format setup telemetry"), run.upload)])[
        "results"]
    out, logged = gate({**formatted["result"], "type": "telemetry"}, sensors=SETUP_CONTEXT["config"]["sensors"])
    assert logged == []
    assert out["payload"]["values"]["setup"] == {key: sent[key] for key in ("device", "cameras") if sent[key]}


@needs_node
def test_gate_sends_no_setup_rows_while_the_upload_is_off():
    out, _ = gate(setup_item(SETUP_VALUE), thingsboard={"enabled": False})
    assert out is None


@needs_node
def test_gate_keeps_the_list_that_has_rows():
    out, logged = gate(watch_item({"cameras": [CAMERA_ROWS[0], "text"], "radars": []}))
    assert out["payload"]["values"]["watch"] == {"cameras": [CAMERA_ROWS[0]]}
    assert logged == [["warn", "ThingsBoard upload: left out watch rows that aren't mappings.", False]]


@needs_node
def test_watch_rows_are_sent_as_one_telemetry_value():
    flows = json.loads(FLOWS.read_text())
    by_id = {node["id"]: node for node in flows}
    out, link_in, fmt = named(flows, "watch link out"), named(flows, "watch link in"), named(flows, "format watch telemetry")
    assert out["links"] == [link_in["id"]] and link_in["links"] == [out["id"]]
    assert (link_in["type"], link_in["z"], fmt["z"]) == ("link in", tab_id(flows, "thingsboard"), link_in["z"])
    assert link_in["wires"] == [[fmt["id"]]] and fmt["wires"] == [["8c521232f464d27a"]]
    group = by_id[fmt["g"]]
    assert (group["name"], group["g"], link_in["g"]) == ("watch", "2f27e270200485b9", group["id"])
    payload = {"time": TICK, "cameras": CAMERA_ROWS, "radars": RADAR_ROWS}
    [step] = run_functions([(fmt, {"payload": payload, "params": {"$time": TICK}})])["results"]
    assert step["result"] == {"payload": {"ts": TICK_MS, "values": {"watch": {"cameras": CAMERA_ROWS,
                                                                              "radars": RADAR_ROWS}}}}
    assert gate({"type": "telemetry", "payload": step["result"]["payload"]})[0]["payload"] == step["result"]["payload"]


def record_node():
    return named(json.loads(FLOWS.read_text()), "record upload result")


EARLIER = "2026-11-13T00:00:00.000Z"


@needs_node
@pytest.mark.parametrize("code, failure", [
    (200, None), (204, None),
    (401, "refused"), (403, "refused"),
    (400, "rejected"), (404, "rejected"), (429, "rejected"),
    (500, "server_error"), (503, "server_error"),
    ("ECONNREFUSED", "unreachable"), (MISSING, "unreachable"), ("401", "unreachable"),
], ids=lambda value: str(value) if value is not MISSING else "missing")
def test_upload_result_is_classed_by_status_code(code, failure):
    msg = {} if code is MISSING else {"statusCode": code}
    before = {"last_ok_at": EARLIER, "last_failure_at": EARLIER, "last_failure": "rejected"}
    run = run_functions([(record_node(), msg)], context={"tm_status": {"upload": before}})
    [step] = run["results"]
    assert step["result"] is None and step["logged"] == []
    upload = run["global"]["tm_status"]["upload"]
    assert set(upload) == {"last_ok_at", "last_failure_at", "last_failure"}
    if failure is None:
        assert upload["last_ok_at"] > EARLIER and upload["last_ok_at"].endswith("Z")
        assert (upload["last_failure_at"], upload["last_failure"]) == (EARLIER, "rejected")
    else:
        assert upload["last_ok_at"] == EARLIER
        assert upload["last_failure_at"] > EARLIER and upload["last_failure_at"].endswith("Z")
        assert upload["last_failure"] == failure


@needs_node
def test_upload_result_starts_from_nothing():
    run = run_functions([(record_node(), {"statusCode": 200})])
    upload = run["global"]["tm_status"]["upload"]
    assert upload["last_ok_at"].endswith("Z")
    assert (upload["last_failure_at"], upload["last_failure"]) == (None, None)


@needs_node
def test_upload_result_keeps_nothing_else():
    url = "https://tb.example.invalid/api/v1/tb-placeholder-0001/telemetry"
    answered = {"statusCode": 401, "payload": "tb-placeholder-0001 is not a device", "url": url,
                "headers": {"x-token": "tb-placeholder-0001"}, "responseUrl": url}
    caught = {"payload": {"values": {"event": {}}}, "url": url,
              "error": {"message": f"RequestError: connect ECONNREFUSED : {url}",
                        "source": {"id": UPLOAD_REQUEST, "type": "http request", "name": "tb post http api"}}}
    run = run_functions([(record_node(), answered), (record_node(), caught)])
    assert "tb-placeholder-0001" not in json.dumps(run["global"])
    assert "tb.example.invalid" not in json.dumps(run["global"])
    assert all(step["logged"] == [] for step in run["results"])
    assert run["global"]["tm_status"]["upload"]["last_failure"] == "unreachable"


@needs_node
def test_a_caught_error_counts_only_when_it_came_from_the_upload():
    def caught(source_id):
        return {"error": {"message": "Error", "source": {"id": source_id, "type": "function", "name": "x"}}}

    run = run_functions([(record_node(), caught(UPLOAD_REQUEST))])
    upload = run["global"]["tm_status"]["upload"]
    assert upload["last_failure"] == "unreachable" and upload["last_failure_at"].endswith("Z")
    assert upload["last_ok_at"] is None
    for other in ("4bec488857c0553f", None):
        run = run_functions([(record_node(), caught(other))])
        assert "tm_status" not in run["global"]
    run = run_functions([(record_node(), {"error": None})])
    assert "tm_status" not in run["global"]


@needs_node
def test_status_reports_the_upload():
    loaded = node_by_id(CONFIG_LOADED)
    nulls = {"last_ok_at": None, "last_failure_at": None, "last_failure": None}
    config = {"thingsboard": {"enabled": True}, "deployment": {}, "sensors": {"radars": {}}}
    out = run_functions([status_step()], context={"config": config})
    assert out["results"][0]["result"]["payload"]["upload"] == {"enabled": True, **nulls}
    out = run_functions([(record_node(), {"statusCode": 503}), status_step()], context={"config": config})
    upload = out["results"][1]["result"]["payload"]["upload"]
    assert upload == {"enabled": True, **out["global"]["tm_status"]["upload"]}
    assert upload["last_failure"] == "server_error" and upload["last_failure_at"].endswith("Z")
    off = {**config, "thingsboard": {"enabled": False}}
    out = run_functions([(loaded, {}), status_step()], context={**out["global"], "config": off})
    assert out["results"][1]["result"]["payload"]["upload"] == {"enabled": False, **nulls}
    [step] = run_functions([status_step()])["results"]
    assert step["result"]["payload"]["upload"] == {"enabled": False, **nulls}


def test_upload_result_wiring():
    flows, nodes = thingsboard_nodes()
    by_id = {node["id"]: node for node in flows}
    record = named(flows, "record upload result")
    assert record["z"] == tab_id(flows, "thingsboard")
    assert (record["type"], record["outputs"], record["wires"]) == ("function", 0, [])
    feeding = {node["id"] for node in flows if record["id"] in sum(node.get("wires", []), [])}
    assert feeding == {UPLOAD_REQUEST, TB_CATCH}
    assert by_id[UPLOAD_REQUEST]["wires"] == [["df6ac2f42ac6d8c7", record["id"]]]
    assert by_id[TB_CATCH]["wires"] == [["5fc376fb123914c0", record["id"]]]
    assert by_id[TB_CATCH]["scope"] is None  # every node on the tab; the record node keeps only the upload's
    func = record["func"]
    for forbidden in ("msg.payload", "msg.url", "msg.headers", "error.message", "node.warn", "node.error", "node.log"):
        assert forbidden not in func, forbidden


FINALIZE = "a8aeffd2e5bc17f2"  # capture-events: event finalize output
EVENT_PARAMS = "a96d834e3571c549"  # capture-events: write params for events insert
EVENT_INSERT = "61d6a19c99c60e0b"  # capture-events: tmdb.events, Prepared Statement
JSON_COLUMNS = {"entered_zones", "attributes", "provenance", "path_data", "box", "best_box", "zone_times"}
SCHEMA_SQL = FLOWS.parents[1] / "schema" / "schema.sql"
EVENT = {
    "id": "1761800000.123456-abc123", "camera": "camera_1_3fa9c2", "label": "car", "sub_label": None,
    "top_score": 0.91, "frame_time": 1761800004.2, "start_time": 1761800000.1, "end_time": 1761800004.3,
    "entered_zones": ["zone_near", "zone_far"], "score": 0.88, "area": 57600, "ratio": 1.78, "motionless_count": 0,
    "position_changes": 3, "attributes": {}, "deployment_id": "1761800000000-0a1b2c3d-d",
}


def finalize_msg(direction=None, speed=None, readings=None, radar="TM_RADAR_SERIAL_PORT_00", fields=MISSING,
                 source=MISSING, tally=MISSING):
    """The message "event finalize output" gets: the event under its camera's key, and what the speed nodes found."""
    found = {"status_radarMatch": speed is not None, "calc_event_direction": direction, "calc_event_speed": speed,
             "calc_radar_readings": readings}
    if source is not MISSING:
        found["calc_direction_source"] = source
    msg = {"frigate_event": {**EVENT, **({"radarName": radar} if radar else {})}, "radarEnabled": radar is not None,
           "payload": found, "event_direction_speed": found}
    if fields is not MISSING:
        msg["frigate_fields"] = fields
    if tally is not MISSING:
        msg["time_tally"] = tally
    return msg


def event_keys():
    [step] = run_functions([(node_by_id(FINALIZE), finalize_msg("inbound", 22.5, 7))])["results"]
    return step["keys"]


def event_insert():
    """The INSERT's columns and the parameter each one takes."""
    match = re.fullmatch(r"\s*INSERT INTO events \(([^)]*)\)\s*VALUES \((.*)\);\s*", node_by_id(EVENT_INSERT)["sql"],
                         re.DOTALL)
    return ([name.strip() for name in match[1].split(",")], [value.strip() for value in match[2].split(",")])


@needs_node
def test_event_fields_agree():
    """One list of event fields, in one order: what finalize builds, what the INSERT names, what its parameters are,
    what the table has, and (less what is kept on the unit) what the upload gate lets through."""
    assert event_keys() == EVENT_COLUMNS
    names, values = event_insert()
    assert names == EVENT_COLUMNS
    assert all(value in (f"${name}", f"json(${name})") for name, value in zip(names, values, strict=True))
    [step] = run_functions([(node_by_id(EVENT_PARAMS), {"payload": {name: None for name in EVENT_COLUMNS}})])["results"]
    assert list(step["result"]["params"]) == [f"${name}" for name in EVENT_COLUMNS]
    con = sqlite3.connect(":memory:")
    con.executescript(SCHEMA_SQL.read_text())
    assert {row[1] for row in con.execute("PRAGMA table_info(events)")} >= set(EVENT_COLUMNS)
    assert upload_lists()["event"] == [name for name in EVENT_COLUMNS if name not in KEPT_ON_THE_UNIT]


@needs_node
def test_event_params_bind_only_the_columns():
    payload = {**EVENT, "direction_calc": "inbound", "provenance": ["frigate"], "surprise": "no column"}
    del payload["sub_label"]
    [step] = run_functions([(node_by_id(EVENT_PARAMS), {"payload": payload})])["results"]
    params = step["result"]["params"]
    assert "$surprise" not in params and len(params) == len(EVENT_COLUMNS)
    assert params["$sub_label"] is None and params["$speed_calc"] is None and params["$radarName"] is None
    assert params["$entered_zones"] == '["zone_near","zone_far"]'
    assert params["$attributes"] == "{}" and params["$provenance"] == '["frigate"]'
    assert params["$top_score"] == 0.91 and params["$motionless_count"] == 0
    assert step["result"]["payload"]["entered_zones"] == ["zone_near", "zone_far"]  # the payload isn't changed


@needs_node
@pytest.mark.parametrize("column", sorted(JSON_COLUMNS))
@pytest.mark.parametrize("absent", [True, False], ids=["absent", "null"])
def test_event_params_keep_a_missing_json_column_empty(column, absent):
    """Today an absent one becomes the text "undefined", which json() refuses, so the row is lost, and a null one
    becomes the text "null"."""
    payload = {name: None for name in EVENT_COLUMNS if not (absent and name == column)}
    [step] = run_functions([(node_by_id(EVENT_PARAMS), {"payload": payload})])["results"]
    assert step["result"]["params"][f"${column}"] is None


SET_FRIGATE_EVENT = "76911cc7f28e7da2"  # capture-events: set frigate_event from payload.after
VETTED = ["amazon", "an_post", "canada_post", "dhl", "dpd", "fedex", "gls", "nzpost", "postnl", "postnord",
          "purolator", "royal_mail", "ups", "usps"]


def vet(sub_label):
    after = {"camera": "oak_ave_wide", "id": "1.0-abc", "sub_label": sub_label}
    msg = {"frigate_event": dict(after), "payload": {"type": "end", "before": dict(after), "after": dict(after)}}
    [step] = run_functions([(named(json.loads(FLOWS.read_text()), "vet sub_label"), msg)])["results"]
    return step


@needs_node
@pytest.mark.parametrize("given, kept", [
    (["amazon", 0.91], "amazon"), ("ups", "ups"), (["royal_mail", 0.5], "royal_mail"),
    (["Jane Doe", 0.97], None), ("ABC123", None), (["Amazon", 0.9], None), (["amazon ", 0.9], None),
    (["my_custom_class", 0.8], None), (None, None), ([], None), ([["amazon"], 0.9], None),
    ({"text": "amazon"}, None), (42, None), ("", None),
])
def test_only_a_vetted_sub_label_is_kept(given, kept):
    step = vet(given)
    result = step["result"]
    assert result["frigate_event"]["sub_label"] == kept
    assert result["payload"]["after"]["sub_label"] == kept and result["payload"]["before"]["sub_label"] == kept
    assert step["logged"] == []
    if kept is None and given:
        assert "Jane Doe" not in json.dumps(step) and "ABC123" not in json.dumps(step)


@needs_node
def test_vetting_survives_a_message_without_before_or_after():
    node = named(json.loads(FLOWS.read_text()), "vet sub_label")
    for payload in ({}, {"before": None, "after": None}, "text", None):
        [step] = run_functions([(node, {"frigate_event": {"sub_label": ["Jane Doe", 0.9]}, "payload": payload})])["results"]
        assert step["result"]["frigate_event"]["sub_label"] is None


def test_the_vetted_list_is_frigates_logo_labels():
    func = named(json.loads(FLOWS.read_text()), "vet sub_label")["func"]
    assert "const VETTED = " + json.dumps(VETTED) + ";" in func


def test_every_event_is_vetted_before_any_other_node_reads_it():
    flows = json.loads(FLOWS.read_text())
    by_id = {node["id"]: node for node in flows}
    vetting = named(flows, "vet sub_label")
    assert by_id[SET_FRIGATE_EVENT]["wires"] == [[vetting["id"]]]
    assert (vetting["type"], vetting["outputs"], vetting["z"]) == ("function", 1, tab_id(flows, "capture-events"))
    assert [node["id"] for node in flows if vetting["id"] in sum(node.get("wires", []), [])] == [SET_FRIGATE_EVENT]
    assert APPEND_CONFIG in {node["id"] for node in reachable(by_id, [vetting["id"]])}


FRIGATE_CONFIG = {
    "ui": {"unit_system": "imperial", "timezone": None},
    "cameras": {
        "oak_ave_wide": {"detect": {"width": 1280, "height": 720, "fps": 10}, "zones": {}},
        "side_gate": {"detect": {"width": 1920, "height": 1080}},
        "no_size": {"detect": {"width": 0, "height": None}},
        "text_size": {"detect": {"width": "1280", "height": "720"}},
        "odd": "text",
    },
}
FACTS = {"unit_system": "imperial", "detect": {"oak_ave_wide": {"width": 1280, "height": 720},
                                                "side_gate": {"width": 1920, "height": 1080}}}


def keep_facts(msg, flow=None):
    node = named(json.loads(FLOWS.read_text()), "keep frigate facts")
    run = run_functions([(node, msg)], flow={} if flow is None else flow)
    return run["results"][0], run["flow"]


@needs_node
@pytest.mark.parametrize("tries", [None, 5], ids=["first-read", "a-later-try"])
def test_frigate_facts_are_kept(tries):
    msg = {"statusCode": 200, "payload": FRIGATE_CONFIG}
    if tries is not None:
        msg["tries"] = tries
    step, flow = keep_facts(msg)
    assert flow == {"frigate_facts": FACTS}
    assert step["result"] is None and step["logged"] == []


@needs_node
@pytest.mark.parametrize("ui, expected", [
    ({"unit_system": "metric"}, "metric"), ({"unit_system": "imperial"}, "imperial"), ({"unit_system": "Metric"}, None),
    ({"unit_system": None}, None), ({}, None), (None, None), ("metric", None),
])
def test_the_unit_system_is_one_of_frigates_two_or_unknown(ui, expected):
    _, flow = keep_facts({"statusCode": 200, "payload": {**FRIGATE_CONFIG, "ui": ui}})
    assert flow["frigate_facts"]["unit_system"] == expected


UNREADABLE_ANSWERS = [
    {"statusCode": 500, "payload": FRIGATE_CONFIG}, {"statusCode": 200, "payload": "<html>"},
    {"statusCode": 200, "payload": None}, {"statusCode": 200, "payload": []}, {"payload": FRIGATE_CONFIG},
    {"statusCode": 200, "payload": {"ui": {"unit_system": "metric"}}},
    {"statusCode": "ECONNREFUSED", "payload": "Error: connect ECONNREFUSED : http://frigate:5000/api/config"},
]
UNREADABLE_IDS = ["error", "text", "null", "list", "no-status", "no-cameras", "refused"]


@needs_node
@pytest.mark.parametrize("msg", UNREADABLE_ANSWERS, ids=UNREADABLE_IDS)
def test_an_answer_that_cannot_be_read_keeps_the_last_facts(msg):
    """With facts in hand a failed read asks nothing more: the ten-minute read comes round."""
    before = {"frigate_facts": {"unit_system": "metric", "detect": {"oak_ave_wide": {"width": 640, "height": 360}}}}
    step, flow = keep_facts({**msg, "tries": 3}, flow=json.loads(json.dumps(before)))
    assert flow == before and step["result"] is None and step["logged"] == []


@needs_node
@pytest.mark.parametrize("msg", UNREADABLE_ANSWERS, ids=UNREADABLE_IDS)
def test_without_facts_an_answer_that_cannot_be_read_asks_again(msg):
    """Frigate says it is online before its API listens, so the read that follows fails; it is tried again.

    The retry is a new message holding only its count: the failed one carries the answer's headers, which the request
    node would send back to Frigate as request headers.
    """
    answer = {**msg, "headers": {"content-type": "text/html", "server": "nginx"}, "responseUrl": "x", "_msgid": "a1"}
    step, flow = keep_facts(answer)
    assert step["result"] == [None, {"tries": 1}]
    assert flow == {} and step["logged"] == []


@needs_node
@pytest.mark.parametrize("tries, expected", [
    (1, 2), (2, 3), (19, 20), (0, 1), (None, 1), ("3", 1), (2.5, 1), (-1, 1), ([4], 1),
], ids=["1", "2", "19", "0", "null", "text", "fraction", "negative", "list"])
def test_each_try_counts_up_in_a_new_message(tries, expected):
    step, _ = keep_facts({"statusCode": 500, "payload": "<html>", "headers": {"server": "nginx"}, "tries": tries})
    assert step["result"] == [None, {"tries": expected}]


@needs_node
@pytest.mark.parametrize("tries", [20, 21])
def test_it_stops_asking_after_twenty_tries(tries):
    """Node-RED's request node logs each failed try, so the tries are bounded."""
    step, flow = keep_facts({"statusCode": 500, "payload": "<html>", "tries": tries})
    assert step["result"] is None and flow == {} and step["logged"] == []


def forget_facts(payload, flow):
    node = named(json.loads(FLOWS.read_text()), "forget frigate facts")
    run = run_functions([(node, {"topic": "frigate/available", "payload": payload, "retain": True})], flow=flow)
    return run["results"][0], run["flow"]


@needs_node
@pytest.mark.parametrize("payload", ["stopped", "offline", "restarting", ""])
def test_frigate_going_away_forgets_the_facts(payload):
    """A box or a unit from before Frigate restarts is never applied after it: a new detect size may come with it."""
    step, flow = forget_facts(payload, {"frigate_facts": json.loads(json.dumps(FACTS)), "other": 1})
    assert flow == {"other": 1}
    assert step["result"] is None and step["logged"] == []


@needs_node
def test_after_forgetting_the_next_failed_read_asks_again():
    flows = json.loads(FLOWS.read_text())
    forget, keep = named(flows, "forget frigate facts"), named(flows, "keep frigate facts")
    run = run_functions([(forget, {"payload": "offline"}), (keep, {"statusCode": 500, "payload": "<html>"})],
                        flow={"frigate_facts": json.loads(json.dumps(FACTS))})
    assert [step["result"] for step in run["results"]] == [None, [None, {"tries": 1}]]
    assert run["flow"] == {}


def test_frigate_facts_are_read_at_start_when_frigate_comes_back_and_every_ten_minutes():
    flows = json.loads(FLOWS.read_text())
    by_id = {node["id"]: node for node in flows}
    keep = named(flows, "keep frigate facts")
    forget = named(flows, "forget frigate facts")
    [request] = [node for node in flows if node["type"] == "http request" and keep["id"] in sum(node["wires"], [])]
    assert (request["method"], request["url"], request["ret"]) == ("GET", "http://frigate:5000/api/config", "obj")
    sources = [node for node in flows if request["id"] in sum(node.get("wires", []), [])]
    assert sorted(node["type"] for node in sources) == ["delay", "inject", "switch"]
    inject = next(node for node in sources if node["type"] == "inject")
    assert (inject["once"], str(inject["onceDelay"]), str(inject["repeat"])) == (True, "10", "600")
    switch = next(node for node in sources if node["type"] == "switch")
    assert (switch["property"], switch["rules"]) == ("payload", [{"t": "eq", "v": "online", "vt": "str"},
                                                                 {"t": "else"}])
    assert (switch["outputs"], switch["wires"]) == (2, [[request["id"]], [forget["id"]]])
    [available] = [node for node in flows if switch["id"] in sum(node.get("wires", []), [])]
    assert (available["type"], available["topic"], available["broker"]) == ("mqtt in", "frigate/available",
                                                                           "a5d65dd0e3566daa")
    delay = next(node for node in sources if node["type"] == "delay")
    assert (delay["pauseType"], str(delay["timeout"]), delay["timeoutUnits"]) == ("delay", "15", "seconds")
    assert (keep["outputs"], keep["wires"]) == (2, [[], [delay["id"]]])
    assert [node["id"] for node in flows if delay["id"] in sum(node.get("wires", []), [])] == [keep["id"]]
    assert (forget["type"], forget["outputs"], forget["wires"]) == ("function", 1, [[]])
    capture = tab_id(flows, "capture-events")
    nodes = (keep, request, inject, switch, available, delay, forget)
    assert {node["z"] for node in nodes} == {capture}
    group = by_id[keep["g"]]
    assert group["name"] == "frigate facts" and {node["g"] for node in nodes} == {group["id"]}
    assert set(group["nodes"]) == {node["id"] for node in nodes}
    for node in nodes:
        assert group["x"] < node["x"] < group["x"] + group["w"] and group["y"] < node["y"] < group["y"] + group["h"]


AFTER = {
    "id": "1761800000.123456-abc123", "camera": "oak_ave_wide", "label": "car", "sub_label": None,
    "frame_time": 1761800004.2, "start_time": 1761800000.1, "end_time": 1761800004.3,
    "box": [960, 360, 1280, 540], "snapshot": {"frame_time": 1761800002.1, "box": [320, 180, 640, 360], "score": 0.9},
    "average_estimated_speed": 38.6, "velocity_angle": 172.4, "entered_zones": ["zone_near", "zone_far"],
    "path_data": [[[0.25, 0.5], 1761800000.1], [[0.5, 0.52], 1761800002.1], [[0.8751, 0.55], 1761800004.2]],
}
METRIC = {"unit_system": "metric", "detect": {"oak_ave_wide": {"width": 1280, "height": 720}}}
FIELDS = {
    "path_data": AFTER["path_data"], "box": [0.75, 0.5, 0.25, 0.25], "best_box": [0.25, 0.25, 0.25, 0.25],
    "best_frame_time": 1761800002.1, "frigate_speed": 38.6, "frigate_speed_unit": "kph",
    "frigate_velocity_angle": 172.4,
}
NO_FIELDS = dict.fromkeys(FIELDS)


def frigate_fields(facts=METRIC, **changes):
    node = named(json.loads(FLOWS.read_text()), "frigate fields")
    msg = {"frigate_event": {**AFTER, **changes}, "payload": {"type": "end"}}
    [step] = run_functions([(node, msg)], flow={} if facts is None else {"frigate_facts": facts})["results"]
    assert step["logged"] == []
    assert step["result"]["frigate_event"] == msg["frigate_event"]  # the event itself is left alone
    return step["result"]["frigate_fields"]


@needs_node
def test_frigate_fields_from_an_end_message():
    fields = frigate_fields()
    assert fields == FIELDS and list(fields) == list(FIELDS)
    assert "oak_ave_wide" not in json.dumps(fields)


@needs_node
@pytest.mark.parametrize("facts", [None, {"unit_system": None, "detect": {}},
                                   {"unit_system": "metric", "detect": {"another_camera": {"width": 1280, "height": 720}}}],
                         ids=["not-read-yet", "empty", "another-camera"])
def test_without_the_cameras_facts_there_are_no_boxes(facts):
    fields = frigate_fields(facts)
    assert fields["box"] is None and fields["best_box"] is None
    assert fields["path_data"] == AFTER["path_data"] and fields["best_frame_time"] == 1761800002.1
    assert fields["frigate_speed"] == 38.6 and fields["frigate_velocity_angle"] == 172.4
    assert fields["frigate_speed_unit"] == ("kph" if facts and facts["unit_system"] else None)


@needs_node
def test_imperial_is_mph():
    assert frigate_fields({**METRIC, "unit_system": "imperial"})["frigate_speed_unit"] == "mph"


@needs_node
@pytest.mark.parametrize("speed", [0, 0.0, -3.2, None, "38", MISSING])
def test_frigates_zero_is_no_estimate(speed):
    after = dict(AFTER)
    if speed is MISSING:
        del after["average_estimated_speed"]
    else:
        after["average_estimated_speed"] = speed
    node = named(json.loads(FLOWS.read_text()), "frigate fields")
    [step] = run_functions([(node, {"frigate_event": after})], flow={"frigate_facts": METRIC})["results"]
    fields = step["result"]["frigate_fields"]
    assert (fields["frigate_speed"], fields["frigate_speed_unit"], fields["frigate_velocity_angle"]) == (None, None, None)
    assert fields["box"] == FIELDS["box"]


@needs_node
def test_a_long_path_keeps_a_hundred_points_first_and_last():
    path = [[[round(index / 250, 4), 0.5], 1761800000.0 + index] for index in range(250)]
    kept = frigate_fields(path_data=path)["path_data"]
    assert kept == [path[int(index * 249 / 99 + 0.5)] for index in range(100)]
    assert kept[0] == path[0] and kept[-1] == path[-1]
    assert frigate_fields(path_data=path[:100])["path_data"] == path[:100]
    assert len(frigate_fields(path_data=path[:101])["path_data"]) == 100


@needs_node
def test_a_path_holds_numbers_only():
    good = AFTER["path_data"]
    mixed = [good[0], [[0.1, 0.2], "t"], ["x"], [[0.1], 1.0], [[None, 0.2], 1.0], {"a": 1}, "Jane Doe", good[1],
             [[0.1, 0.2, 0.3], 1.0], [[0.1, 0.2], 1.0, 2.0], good[2]]
    assert frigate_fields(path_data=mixed)["path_data"] == good
    for path in ("Jane Doe", None, {}, [], [["x"]], 7):
        assert frigate_fields(path_data=path)["path_data"] is None


@needs_node
@pytest.mark.parametrize("box", [[960, 360, 1280], [960, 360, 1280, "540"], [1280, 360, 960, 540], None, "box",
                                 [960, 360, 1280, 540, 1], [960, 360, 1280, None]])
def test_a_box_that_is_not_four_numbers_in_order_is_empty(box):
    fields = frigate_fields(box=box, snapshot={"frame_time": "soon", "box": box})
    assert (fields["box"], fields["best_box"], fields["best_frame_time"]) == (None, None, None)


@needs_node
@pytest.mark.parametrize("snapshot", [None, "text", {}, MISSING])
def test_an_event_without_a_best_frame(snapshot):
    after = {key: value for key, value in AFTER.items() if key != "snapshot"}
    node = named(json.loads(FLOWS.read_text()), "frigate fields")
    event = after if snapshot is MISSING else {**after, "snapshot": snapshot}
    [step] = run_functions([(node, {"frigate_event": event})], flow={"frigate_facts": METRIC})["results"]
    fields = step["result"]["frigate_fields"]
    assert (fields["best_box"], fields["best_frame_time"], fields["box"]) == (None, None, FIELDS["box"])


@needs_node
def test_frigate_fields_survive_an_event_that_is_not_a_mapping():
    node = named(json.loads(FLOWS.read_text()), "frigate fields")
    for event in (None, "text", []):
        [step] = run_functions([(node, {"frigate_event": event})], flow={"frigate_facts": METRIC})["results"]
        assert step["result"]["frigate_fields"] == NO_FIELDS


def test_frigate_fields_are_worked_out_while_frigates_name_is_on_the_event():
    flows = json.loads(FLOWS.read_text())
    fields, vetting = named(flows, "frigate fields"), named(flows, "vet sub_label")
    assert vetting["wires"] == [[fields["id"]]] and fields["wires"] == [[APPEND_CONFIG]]
    assert [node["id"] for node in flows if APPEND_CONFIG in sum(node.get("wires", []), [])] == [fields["id"]]


MEDIAN = "c123fc5ed5e14e8a"  # capture-events: calculate median per direction
MATCH = "673e45159a2dfccf"  # capture-events: match radar speed to event, assign direction
DOV_PARAMS = "1acba66197b7b0fa"  # capture-radar: write params for radar_dov insert
FRIGATE_MESSAGE = {"type": "end", "before": {"id": "1.0-abc"}, "after": {"id": "1.0-abc"}}


def match(zone_direction, medians, counts=None, radar=True, entered=None, **extra):
    """The match node on one event; extra goes on the message as it is (msg.intersection, say)."""
    event = {"id": "1.0-abc", **({"calc_zone_direction": zone_direction} if zone_direction else {}),
             **({"entered_zones": entered} if entered is not None else {})}
    msg = {"frigate_event": event, "radarEnabled": radar, "payload": medians if radar else FRIGATE_MESSAGE,
           "radar_reading_counts": counts or {}, **extra}
    [step] = run_functions([(node_by_id(MATCH), msg)])["results"]
    found = step["result"]["payload"]
    return (found.get("calc_event_direction"), found.get("calc_event_speed"), found["status_radarMatch"],
            found.get("calc_radar_readings"), found.get("calc_direction_source"))


MATCH_TABLE = [
    ("inbound", {"inbound": 22.5, "outbound": -30.0}, {"inbound": 7, "outbound": 2},
     ("inbound", 22.5, True, 7, "zones_radar")),
    ("inbound", {"inbound": 22.5}, {"inbound": 4}, ("inbound", 22.5, True, 4, "zones_radar")),
    ("inbound", {"outbound": -30.0}, {"outbound": 5}, ("inbound", None, False, None, "zones_radar_opposite")),
    (None, {"outbound": -30.0}, {"outbound": 5}, ("outbound", -30.0, True, 5, "radar")),
    (None, {"inbound": 22.5, "outbound": -30.0}, {"inbound": 7, "outbound": 2}, (None, None, False, None, None)),
    ("outbound", {}, {}, ("outbound", None, False, None, "zones")),
    (None, {}, {}, (None, None, False, None, None)),
    ("inbound", {"inbound": 0}, {"inbound": 3}, ("inbound", 0, True, 3, "zones_radar")),
    (None, {"outbound": 0}, {"outbound": 1}, ("outbound", 0, True, 1, "radar")),
    ("inbound", {"inbound": 0, "outbound": -30.0}, {"inbound": 3, "outbound": 2}, ("inbound", 0, True, 3, "zones_radar")),
    # a reading with no direction is grouped under "null" by "calculate median per direction"
    ("outbound", {"inbound": 22.5, "null": 3.0}, {"inbound": 4, "null": 1},
     ("outbound", None, False, None, "zones_radar_opposite")),
]
MATCH_IDS = ["match-of-two", "match", "other-direction-only", "radars-direction", "two-and-no-zones", "none", "nothing",
             "zero-match", "zero-assigned", "zero-of-two", "other-direction-and-no-direction"]


@needs_node
@pytest.mark.parametrize("zones, medians, counts, expected", MATCH_TABLE, ids=MATCH_IDS)
def test_direction_and_speed_with_a_radar(zones, medians, counts, expected):
    assert match(zones, medians, counts) == expected


@needs_node
def test_the_statuses_stay_when_the_radar_saw_only_the_other_direction():
    event = {"id": "1.0-abc", "calc_zone_direction": "inbound"}
    found = {}
    for medians in ({"outbound": -30.0}, {"outbound": -30.0, "null": 3.0}):
        msg = {"frigate_event": event, "radarEnabled": True, "payload": medians, "radar_reading_counts": {}}
        [step] = run_functions([(node_by_id(MATCH), msg)])["results"]
        found[len(medians)] = step["result"]["payload"]
    assert "status_match_event_radar_direction" not in found[1] and found[1]["status_radarMatch"] is False
    assert found[2]["status_match_event_radar_direction"] == "radar_speed_direction_mismatch"


@needs_node
@pytest.mark.parametrize("zones", ["inbound", "outbound", None])
def test_a_camera_without_a_radar_gets_its_direction_from_the_zones(zones):
    assert match(zones, None, radar=False) == (zones, None, False, None, "zones" if zones else None)


NO_ZONE = "entered no zone"
DIRECTION_TABLE = [
    # zones' direction (or NO_ZONE), radar medians (None: no enabled radar)
    #   -> direction_calc, direction_source, speed_calc, speed_source; Frigate's speed is 38.6 kph, 23.98 mph
    ("outbound", {"outbound": -30.0, "inbound": 20.0}, ("outbound", "zones_radar", -30.0, "radar")),
    ("inbound", {"inbound": 22.5}, ("inbound", "zones_radar", 22.5, "radar")),
    ("outbound", {"inbound": 22.5}, ("outbound", "zones_radar_opposite", -23.98, "frigate")),
    ("inbound", {"outbound": -30.0}, ("inbound", "zones_radar_opposite", 23.98, "frigate")),
    ("outbound", {}, ("outbound", "zones", -23.98, "frigate")),
    ("inbound", None, ("inbound", "zones", 23.98, "frigate")),
    ("outbound", None, ("outbound", "zones", -23.98, "frigate")),
    (None, {"outbound": -30.0}, ("outbound", "radar", -30.0, "radar")),
    (None, {"inbound": 0}, ("inbound", "radar", 0, "radar")),
    (None, {"inbound": 22.5, "outbound": -30.0}, (None, None, 23.98, "frigate")),
    (None, {}, (None, None, 23.98, "frigate")),
    (None, None, (None, None, 23.98, "frigate")),
    (NO_ZONE, None, (None, None, 23.98, "frigate")),
]
DIRECTION_IDS = ["zones-radar-of-two", "zones-radar", "opposite-outbound", "opposite-inbound", "zones-radar-none",
                 "zones-no-radar-inbound", "zones-no-radar-outbound", "radar", "radar-zero", "no-direction-two",
                 "no-direction-none", "no-direction-no-radar", "no-zone"]


def direction_and_speed(zones, medians):
    """The match node (or, for an object that entered no zone, the skip node), then "event finalize output"."""
    radar = medians is not None
    event = {**EVENT, **({"radarName": "TM_RADAR_SERIAL_PORT_00"} if radar else {}),
             **({"calc_zone_direction": zones} if zones not in (None, NO_ZONE) else {})}
    msg = {"frigate_event": event, "radarEnabled": radar, "payload": medians if radar else FRIGATE_MESSAGE,
           "radar_reading_counts": {direction: 3 for direction in (medians or {})}}
    node = named(json.loads(FLOWS.read_text()), "skip camera direction calc AND radar lookup") if zones == NO_ZONE \
        else node_by_id(MATCH)
    [step] = run_functions([(node, msg)])["results"]
    found = step["result"]["payload"]
    payload, step, _ = finalize({**step["result"], "event_direction_speed": found, "frigate_fields": FIELDS})
    assert step["logged"] == []
    return payload


@needs_node
@pytest.mark.parametrize("zones, medians, expected", DIRECTION_TABLE, ids=DIRECTION_IDS)
def test_direction_source_says_how_the_direction_was_decided(zones, medians, expected):
    payload = direction_and_speed(zones, medians)
    assert (payload["direction_calc"], payload["direction_source"], payload["speed_calc"],
            payload["speed_source"]) == expected


@needs_node
@pytest.mark.parametrize("zones, medians, expected", DIRECTION_TABLE, ids=DIRECTION_IDS)
def test_speed_calc_is_negative_only_when_the_direction_is_outbound(zones, medians, expected):
    """One rule for every event: a negative speed_calc means outbound, and without a direction the speed is
    Frigate's, positive, and its sign says nothing."""
    payload = direction_and_speed(zones, medians)
    speed, direction = payload["speed_calc"], payload["direction_calc"]
    if speed:
        assert (speed < 0) == (direction == "outbound")
    if direction is None:
        assert payload["speed_source"] in (None, "frigate") and (speed is None or speed >= 0)
    if payload["speed_source"] == "radar":
        assert direction is not None


@needs_node
def test_medians_come_with_the_number_of_readings():
    rows = [{"direction": "inbound", "velocity": value, "unit": "mph"} for value in (21.0, 22.0, 26.0)]
    rows += [{"direction": "outbound", "velocity": value, "unit": "mph"} for value in (-30.0, -32.0)]
    [step] = run_functions([(node_by_id(MEDIAN), {"payload": rows})])["results"]
    assert step["result"]["payload"] == {"inbound": 22.0, "outbound": -31.0}
    assert step["result"]["radar_reading_counts"] == {"inbound": 3, "outbound": 2}
    [step] = run_functions([(node_by_id(MEDIAN), {"payload": []})])["results"]
    assert step["result"]["payload"] == {} and step["result"]["radar_reading_counts"] == {}


@needs_node
def test_the_last_unit_each_radar_reported_is_remembered():
    reading = {"time": 1761800000.5, "unit": "mph", "direction": "inbound", "DetectedObjectVelocity": 21.3,
               "radarName": "TM_RADAR_SERIAL_PORT_00", "deployment_id": "1761800000000-0a1b2c3d-d"}
    other = {**reading, "radarName": "TM_RADAR_SERIAL_PORT_01", "unit": "kmph"}
    no_unit = {key: value for key, value in reading.items() if key != "unit"}
    node = node_by_id(DOV_PARAMS)
    run = run_functions([(node, {"payload": dict(reading)}), (node, {"payload": other}), (node, {"payload": no_unit})])
    assert run["global"]["radar_units"] == {"TM_RADAR_SERIAL_PORT_00": "mph", "TM_RADAR_SERIAL_PORT_01": "kmph"}
    assert run["results"][0]["result"]["params"] == {
        "$time": 1761800000.5, "$unit": "mph", "$direction": "inbound", "$velocity": 21.3,
        "$radarName": "TM_RADAR_SERIAL_PORT_00", "$deployment_id": "1761800000000-0a1b2c3d-d"}


RADARS_ON = {"TM_RADAR_SERIAL_PORT_00": {"enabled": True}}
NO_SPEED = {"speed_calc": None, "speed_unit": None, "speed_source": None, "radar_readings": None}


def finalize(msg, radars=None, units=None):
    context = {"config": {"sensors": {"radars": RADARS_ON if radars is None else radars}},
               "radar_units": units or {}, "tm_warned": {}}
    run = run_functions([(node_by_id(FINALIZE), msg)], context=context)
    [step] = run["results"]
    payload = step["result"]["payload"]
    return {key: payload.get(key) for key in step["keys"]}, step, run["global"]


def speed_of(payload):
    return {key: payload[key] for key in NO_SPEED}


@needs_node
def test_a_radar_speed_is_saved_with_frigates_beside_it():
    payload, step, _ = finalize(finalize_msg("inbound", 22.5, 7, fields=FIELDS), units={"TM_RADAR_SERIAL_PORT_00": "mph"})
    assert list(payload) == EVENT_COLUMNS and step["logged"] == []
    assert speed_of(payload) == {"speed_calc": 22.5, "speed_unit": "mph", "speed_source": "radar", "radar_readings": 7}
    assert {key: payload[key] for key in FIELDS} == FIELDS
    assert payload["direction_calc"] == "inbound" and payload["provenance"] == ["frigate", "radar"]


@needs_node
@pytest.mark.parametrize("direction, units, expected", [
    ("outbound", {}, {"speed_calc": -23.98, "speed_unit": "mph"}),
    ("inbound", {}, {"speed_calc": 23.98, "speed_unit": "mph"}),
    (None, {}, {"speed_calc": 23.98, "speed_unit": "mph"}),
    ("outbound", {"TM_RADAR_SERIAL_PORT_00": "mps"}, {"speed_calc": -10.72, "speed_unit": "mps"}),
])
def test_frigates_speed_fills_in_when_the_radar_gave_none(direction, units, expected):
    payload, step, _ = finalize(finalize_msg(direction, None, None, fields=FIELDS), units=units)
    assert speed_of(payload) == {**expected, "speed_source": "frigate", "radar_readings": None}
    assert payload["frigate_speed"] == 38.6 and payload["frigate_speed_unit"] == "kph"
    assert payload["provenance"] == ["frigate"] and step["logged"] == []


@needs_node
@pytest.mark.parametrize("radars", [{}, {"TM_RADAR_SERIAL_PORT_00": {"enabled": False}},
                                    {"TM_RADAR_SERIAL_PORT_00": None}, "text"],
                         ids=["none", "disabled", "empty-entry", "not-a-mapping"])
def test_a_device_without_a_radar_keeps_frigates_unit(radars):
    msg = finalize_msg("outbound", None, None, radar=None, fields=FIELDS)
    payload, _, _ = finalize(msg, radars=radars)
    assert speed_of(payload) == {"speed_calc": -38.6, "speed_unit": "kph", "speed_source": "frigate",
                                 "radar_readings": None}
    assert payload["radarName"] is None


@needs_node
def test_a_camera_without_a_radar_uses_the_units_of_the_devices_radar():
    """One device's speed_calc stays in one unit."""
    imperial = {**FIELDS, "frigate_speed": 30.0, "frigate_speed_unit": "mph"}
    msg = finalize_msg("inbound", None, None, radar=None, fields=imperial)
    radars = {"TM_RADAR_SERIAL_PORT_01": {"enabled": True}, "TM_RADAR_SERIAL_PORT_00": {"enabled": False}}
    payload, _, _ = finalize(msg, radars=radars, units={"TM_RADAR_SERIAL_PORT_01": "kmph"})
    assert speed_of(payload) == {"speed_calc": 48.28, "speed_unit": "kmph", "speed_source": "frigate",
                                 "radar_readings": None}


@needs_node
@pytest.mark.parametrize("direction, source, expected", [
    ("inbound", "zones_radar", "zones_radar"), ("outbound", "zones", "zones"),
    ("outbound", "zones_radar_opposite", "zones_radar_opposite"), ("inbound", "radar", "radar"),
    (None, "zones", None), ("inbound", "frigate", None), ("inbound", "", None), ("inbound", None, None),
    ("inbound", MISSING, None), ("inbound", ["zones"], None),
], ids=["zones-radar", "zones", "opposite", "radar", "no-direction", "other-word", "empty", "null", "missing", "list"])
def test_direction_source_is_one_of_its_words_or_empty(direction, source, expected):
    payload, step, _ = finalize(finalize_msg(direction, None, None, fields=FIELDS, source=source))
    assert payload["direction_source"] == expected
    assert list(payload).index("direction_source") == EVENT_COLUMNS.index("direction_source")
    assert step["logged"] == []


# Where a camera's view takes in an intersection (its own deployment.intersection ticked), the radar's readings may
# belong to cross traffic: a radar speed needs an event that entered zone_radar going a way the radar saw. An event
# that didn't enter zone_radar takes no radar reading, and its direction, the zones', is zones_intersection. Nothing
# is taken from the radar alone. Unticked, nothing changes.
CROSSING = ["zone_capture", "zone_near", "zone_far"]
IN_RADAR_ZONE = ["zone_capture", "zone_radar", "zone_near", "zone_far"]


def at_intersection(entered, zone_direction, medians, intersection=True, fields=FIELDS):
    """The match node on an event of a camera with an enabled radar, then "event finalize output"; returns what the
    match node found and the event's row."""
    event = {**EVENT, "entered_zones": entered, "radarName": "TM_RADAR_SERIAL_PORT_00",
             **({"calc_zone_direction": zone_direction} if zone_direction else {})}
    msg = {"frigate_event": event, "radarEnabled": True, "intersection": intersection, "payload": medians,
           "radar_reading_counts": {direction: 3 for direction in medians}}
    [step] = run_functions([(node_by_id(MATCH), msg)])["results"]
    assert step["logged"] == []
    found = step["result"]["payload"]
    payload, step, _ = finalize({**step["result"], "event_direction_speed": found, "frigate_fields": fields})
    assert step["logged"] == []
    return found, payload


@needs_node
@pytest.mark.parametrize("intersection", [False, MISSING], ids=["unticked", "absent"])
@pytest.mark.parametrize("zones, medians, counts, expected", MATCH_TABLE, ids=MATCH_IDS)
def test_unticked_events_are_matched_as_before(zones, medians, counts, expected, intersection):
    """Even for an event that didn't enter zone_radar."""
    extra = {} if intersection is MISSING else {"intersection": intersection}
    entered = CROSSING if zones else ["zone_capture"]
    assert match(zones, medians, counts, entered=entered, **extra) == expected


@needs_node
@pytest.mark.parametrize("entered, zones, medians, expected", [
    (CROSSING, "inbound", {"inbound": 22.5}, ("inbound", "zones_intersection")),
    (CROSSING, "outbound", {"outbound": -30.0, "inbound": 20.0}, ("outbound", "zones_intersection")),
    (CROSSING, "inbound", {"inbound": 0}, ("inbound", "zones_intersection")),
    (["zone_capture"], None, {"outbound": -30.0}, (None, None)),
], ids=["one-way", "both-ways", "zero", "no-zone-direction"])
def test_at_an_intersection_a_speed_needs_zone_radar(entered, zones, medians, expected):
    found, payload = at_intersection(entered, zones, medians, fields=NO_FIELDS)
    assert found["status_match_event_radar_direction"] == "intersection_no_zone_radar"
    assert found["status_radarMatch"] is False and found.get("calc_event_speed") is None
    assert "calc_radar_readings" not in found
    assert (payload["direction_calc"], payload["direction_source"]) == expected
    assert speed_of(payload) == NO_SPEED and payload["provenance"] == ["frigate"]


@needs_node
@pytest.mark.parametrize("zones, medians, speed", [
    ("inbound", {"inbound": 22.5}, 22.5),
    ("outbound", {"outbound": -30.0, "inbound": 20.0}, -30.0),
    ("inbound", {"inbound": 0}, 0),
], ids=["one-way", "both-ways", "zero"])
def test_at_an_intersection_a_matching_event_in_zone_radar_gets_its_speed(zones, medians, speed):
    found, payload = at_intersection(IN_RADAR_ZONE, zones, medians)
    assert found == at_intersection(IN_RADAR_ZONE, zones, medians, intersection=False)[0]
    assert found["status_match_event_radar_direction"] == "radar_speed_direction_match"
    assert (payload["direction_calc"], payload["direction_source"]) == (zones, "zones_radar")
    assert speed_of(payload) == {"speed_calc": speed, "speed_unit": "mph", "speed_source": "radar",
                                 "radar_readings": 3}
    assert payload["provenance"] == ["frigate", "radar"]


@needs_node
@pytest.mark.parametrize("medians", [{"outbound": -30.0}, {"inbound": 0}, {"inbound": 22.5, "outbound": -30.0}, {}],
                         ids=["outbound", "zero", "both-ways", "none"])
def test_at_an_intersection_nothing_is_taken_from_the_radar_alone(medians):
    found, payload = at_intersection(["zone_capture", "zone_radar"], None, medians, fields=NO_FIELDS)
    assert found["status_match_event_radar_direction"] == "intersection_no_zone_direction"
    assert found["status_radarMatch"] is False and found.get("calc_event_speed") is None
    assert found.get("calc_event_direction") is None and found.get("calc_direction_source") is None
    assert (payload["direction_calc"], payload["direction_source"]) == (None, None)
    assert speed_of(payload) == NO_SPEED and payload["provenance"] == ["frigate"]


@needs_node
@pytest.mark.parametrize("medians", [{"outbound": -30.0}, {"outbound": -30.0, "null": 3.0}],
                         ids=["other-way", "other-way-and-no-direction"])
def test_at_an_intersection_the_radars_other_direction_is_as_today(medians):
    found, payload = at_intersection(IN_RADAR_ZONE, "inbound", medians)
    assert found == at_intersection(IN_RADAR_ZONE, "inbound", medians, intersection=False)[0]
    assert (payload["direction_calc"], payload["direction_source"]) == ("inbound", "zones_radar_opposite")
    assert speed_of(payload) == {"speed_calc": 23.98, "speed_unit": "mph", "speed_source": "frigate",
                                 "radar_readings": None}


@needs_node
@pytest.mark.parametrize("zones, medians, speed", [
    ("inbound", {"inbound": 22.5}, 23.98), ("outbound", {"outbound": -30.0}, -23.98),
], ids=["inbound", "outbound"])
def test_frigates_speed_still_fills_in(zones, medians, speed):
    _, payload = at_intersection(CROSSING, zones, medians)
    assert speed_of(payload) == {"speed_calc": speed, "speed_unit": "mph", "speed_source": "frigate",
                                 "radar_readings": None}
    assert (payload["direction_calc"], payload["direction_source"]) == (zones, "zones_intersection")
    assert payload["provenance"] == ["frigate"] and payload["frigate_speed"] == 38.6


@needs_node
@pytest.mark.parametrize("zones", ["inbound", "outbound", None])
def test_at_an_intersection_a_camera_without_a_radar_is_as_today(zones):
    """The rule withholds a radar's readings: a camera with no enabled radar has none to withhold, so its events keep
    zones, which says there was no radar."""
    entered = CROSSING if zones else ["zone_capture"]
    assert match(zones, None, radar=False, entered=entered, intersection=True) == \
        match(zones, None, radar=False, entered=entered) == (zones, None, False, None, "zones" if zones else None)


@needs_node
def test_the_event_keeps_its_radars_name():
    step, _ = append_config(aim_config(camera={"heading_deg": 40, "intersection": True}), "picam_h265")
    result = step["result"]
    assert result["intersection"] is True and result["radarEnabled"] is True
    assert result["frigate_event"]["radarName"] == "TM_RADAR_SERIAL_PORT_00"
    _, payload = at_intersection(CROSSING, "inbound", {"inbound": 22.5})
    assert payload["radarName"] == "TM_RADAR_SERIAL_PORT_00" and payload["direction_source"] == "zones_intersection"


@needs_node
@pytest.mark.parametrize("radar, camera, top, expected", [
    (None, None, None, False),
    ({"heading_deg": 180, "intersection": True}, None, None, False),
    ({"heading_deg": 180, "intersection": True}, {"heading_deg": 40}, None, False),
    (None, {"heading_deg": 40, "intersection": True}, None, True),
    (None, None, {"intersection": True}, True),
    (None, {"heading_deg": 40, "intersection": "yes"}, None, False),
], ids=["none", "radar-alone", "radar-and-camera-block", "camera", "handed-down", "not-a-tick"])
def test_the_tick_is_read_from_the_cameras_own_block(radar, camera, top, expected):
    """A ticked radar alone doesn't turn the rule on for its camera; the top level's tick, handed down, is the
    camera's own."""
    step, _ = append_config(aim_config(radar, camera, top), "picam_h265")
    assert step["result"]["intersection"] is expected
    assert step["result"]["radarEnabled"] is True


@needs_node
@pytest.mark.parametrize("direction, source, expected", [
    ("inbound", "zones_intersection", "zones_intersection"), ("outbound", "zones_intersection", "zones_intersection"),
    (None, "zones_intersection", None), ("inbound", "intersection", None), ("inbound", "zones_crossing", None),
    ("inbound", "Zones_Intersection", None),
], ids=["inbound", "outbound", "no-direction", "intersection", "other-word", "letter-case"])
def test_finalize_keeps_zones_intersection_and_still_drops_an_unknown_source(direction, source, expected):
    payload, step, _ = finalize(finalize_msg(direction, None, None, fields=FIELDS, source=source))
    assert payload["direction_source"] == expected and step["logged"] == []


@needs_node
@pytest.mark.parametrize("radars, units, expected", [
    ({"TM_RADAR_SERIAL_PORT_00": {"enabled": True, "speed_unit": "kmph"}}, {}, {"speed_calc": 38.6, "speed_unit": "kmph"}),
    ({"TM_RADAR_SERIAL_PORT_00": {"enabled": True, "speed_unit": "mps"}}, {}, {"speed_calc": 10.72, "speed_unit": "mps"}),
    # the radar's own last reading still wins over the key
    ({"TM_RADAR_SERIAL_PORT_00": {"enabled": True, "speed_unit": "kmph"}}, {"TM_RADAR_SERIAL_PORT_00": "mph"},
     {"speed_calc": 23.98, "speed_unit": "mph"}),
    # no key (or one the flow can't convert to) is miles per hour, as before
    ({"TM_RADAR_SERIAL_PORT_00": {"enabled": True}}, {}, {"speed_calc": 23.98, "speed_unit": "mph"}),
    ({"TM_RADAR_SERIAL_PORT_00": {"enabled": True, "speed_unit": 7}}, {}, {"speed_calc": 23.98, "speed_unit": "mph"}),
], ids=["kmph", "mps", "reading-wins", "no-key", "bad-key"])
def test_before_a_radars_first_reading_its_unit_key_is_the_unit(radars, units, expected):
    payload, _, _ = finalize(finalize_msg("inbound", None, None, fields=FIELDS), radars=radars, units=units)
    assert speed_of(payload) == {**expected, "speed_source": "frigate", "radar_readings": None}


@needs_node
def test_a_camera_whose_radar_has_a_unit_key_uses_it_before_the_first_reading():
    radars = {"TM_RADAR_SERIAL_PORT_00": {"enabled": True, "speed_unit": "kmph"},
              "TM_RADAR_SERIAL_PORT_01": {"enabled": True, "speed_unit": "fps"}}
    msg = finalize_msg("inbound", None, None, fields=FIELDS)
    msg["radarEnabled"] = True
    msg["frigate_event"]["radarName"] = "TM_RADAR_SERIAL_PORT_01"
    payload, _, _ = finalize(msg, radars=radars)
    assert payload["speed_unit"] == "fps" and payload["speed_source"] == "frigate"


@needs_node
def test_a_radar_speed_of_zero_is_saved():
    payload, _, _ = finalize(finalize_msg("inbound", 0, 3, fields=FIELDS))
    assert speed_of(payload) == {"speed_calc": 0, "speed_unit": "mph", "speed_source": "radar", "radar_readings": 3}


@needs_node
@pytest.mark.parametrize("fields", [
    {**FIELDS, "frigate_speed_unit": None}, {**FIELDS, "frigate_speed": None, "frigate_speed_unit": None,
                                             "frigate_velocity_angle": None}, NO_FIELDS, MISSING, None, "text",
], ids=["unit-not-read", "no-estimate", "nothing", "missing", "null", "text"])
def test_no_speed_without_a_radar_speed_or_a_usable_frigate_speed(fields):
    payload, step, _ = finalize(finalize_msg("inbound", None, None, fields=fields))
    assert speed_of(payload) == NO_SPEED and step["logged"] == []
    assert list(payload) == EVENT_COLUMNS
    expected = fields if isinstance(fields, dict) else NO_FIELDS
    assert {key: payload[key] for key in FIELDS} == expected


@needs_node
def test_a_radar_unit_the_flow_cannot_convert_to_gets_no_fallback_and_one_warning():
    msg = finalize_msg("inbound", None, None, fields=FIELDS)
    context = {"config": {"sensors": {"radars": RADARS_ON}}, "radar_units": {"TM_RADAR_SERIAL_PORT_00": "furlongs"},
               "tm_warned": {}}
    run = run_functions([(node_by_id(FINALIZE), msg), (node_by_id(FINALIZE), msg)], context=context)
    for step in run["results"]:
        assert step["result"]["payload"].get("speed_calc") is None
        assert step["result"]["payload"].get("speed_source") is None
    warnings = [text for step in run["results"] for _, text, _ in step["logged"]]
    assert warnings == ["Frigate's speed wasn't used for speed_calc: this flow can't convert to the radar's unit furlongs."]
    assert run["global"]["tm_warned"] == {"speed_unit:furlongs": True}


@needs_node
def test_event_params_turn_the_new_lists_into_json_text():
    payload, _, _ = finalize(finalize_msg("inbound", 22.5, 7, fields=FIELDS))
    [step] = run_functions([(node_by_id(EVENT_PARAMS), {"payload": payload})])["results"]
    params = step["result"]["params"]
    assert json.loads(params["$path_data"]) == FIELDS["path_data"]
    assert params["$box"] == "[0.75,0.5,0.25,0.25]" and params["$best_box"] == "[0.25,0.25,0.25,0.25]"
    assert params["$radar_readings"] == 7 and params["$speed_source"] == "radar"


def run_chain(names_or_ids, msg, context, flow):
    """Run nodes one after another, each on the message the one before returned; None if one of them drops it."""
    flows = json.loads(FLOWS.read_text())
    by_id = {node["id"]: node for node in flows}
    for name in names_or_ids:
        node = by_id.get(name) or named(flows, name)
        run = run_functions([(node, msg)], context=context, flow=flow)
        msg, context, flow = run["results"][0]["result"], run["global"], run["flow"]
        if msg is None:
            return None
    return msg


@needs_node
def test_a_made_up_event_on_a_camera_without_a_radar_becomes_a_row():
    """The whole chain of function nodes, then the node's own INSERT against the migrated schema."""
    config = config_with_cameras({"camera_1_3fa9c2": {"frigate_camera": "oak_ave_wide", "enabled": True}})
    config["sensors"]["radars"] = {}
    _, context = load_config(config)
    after = {**AFTER, "sub_label": ["Jane Doe", 0.97], "entered_zones": ["zone_near", "zone_far"], "top_score": 0.91,
             "score": 0.88, "area": 57600, "ratio": 1.78, "motionless_count": 0, "position_changes": 3,
             "attributes": {}}
    msg = {"frigate_event": after, "payload": {"type": "end", "before": dict(after), "after": after}}
    msg = run_chain(["vet sub_label", "frigate fields", APPEND_CONFIG,
                     "calculate direction based on frigate event zones", MATCH], msg, context,
                    {"frigate_facts": METRIC})
    msg = {**msg, "event_direction_speed": msg["payload"]}
    msg = run_chain([FINALIZE, EVENT_PARAMS], msg, context, {})
    con = sqlite3.connect(":memory:")
    con.executescript(SCHEMA_SQL.read_text())
    con.execute(node_by_id(EVENT_INSERT)["sql"], {key[1:]: value for key, value in msg["params"].items()})
    row = con.execute("SELECT camera, sub_label, direction_calc, speed_calc, speed_unit, speed_source, radar_readings, "
                      "frigate_speed, frigate_speed_unit, json_array_length(path_data), json_extract(box, '$[0]'), "
                      "best_frame_time, radarName, direction_source, stationary_time, stops, zone_times "
                      "FROM events").fetchone()
    assert row == ("camera_1_3fa9c2", None, "outbound", -38.6, "kph", "frigate", None, 38.6, "kph", 3, 0.75,
                   1761800002.1, None, "zones", None, None, None)
    assert "Jane Doe" not in json.dumps(msg) and "oak_ave_wide" not in json.dumps(msg["payload"])


@needs_node
def test_a_made_up_run_of_messages_becomes_a_row_with_its_times():
    """STOP's messages through the tally node, then the end message through the same chain and the INSERT."""
    config = config_with_cameras({"camera_1_3fa9c2": {"frigate_camera": "oak_ave_wide", "enabled": True}})
    config["sensors"]["radars"] = {}
    _, context = load_config(config)
    messages = one_object(STOP)
    after = {**AFTER, **messages[-1]["payload"]["after"], "sub_label": ["Jane Doe", 0.97],
             "entered_zones": ["zone_stop"], "top_score": 0.91, "score": 0.88, "area": 57600, "ratio": 1.78,
             "motionless_count": 0, "position_changes": 3, "attributes": {}}
    messages[-1]["payload"]["after"] = after
    msg, flow = run_tally(messages)
    msg = run_chain(["vet sub_label", "frigate fields", APPEND_CONFIG,
                     "calculate direction based on frigate event zones", MATCH], {**msg, "frigate_event": after},
                    context, {**flow, "frigate_facts": METRIC})
    msg = {**msg, "event_direction_speed": msg["payload"]}
    msg = run_chain([FINALIZE, EVENT_PARAMS], msg, context, {})
    con = sqlite3.connect(":memory:")
    con.executescript(SCHEMA_SQL.read_text())
    con.execute(node_by_id(EVENT_INSERT)["sql"], {key[1:]: value for key, value in msg["params"].items()})
    row = con.execute("SELECT stationary_time, stops, json_extract(zone_times, '$.zone_stop.time'), "
                      "json_extract(zone_times, '$.zone_stop.stationary') FROM events").fetchone()
    assert row == (26.0, 1, 41, 26)


SPEED_STATS = "584504e6c8935eaf"  # ui-monitoring: query events, daily cum car counts in zone_radar with speed_calc


@needs_node
def test_the_car_speed_statistics_count_each_source(clock_zone):
    clock_zone("UTC")
    con = sqlite3.connect(":memory:")
    con.executescript(SCHEMA_SQL.read_text())
    # 11:00 on the day that started at 04:00; a car at 03:00 belongs to the day before and is left out
    today = epoch("2026-06-10T11:00:00", "UTC")
    zones = '["zone_capture", "zone_radar"]'
    rows = [("a", 22.0, "radar"), ("b", -31.0, "radar"), ("c", 27.0, None), ("d", 24.5, "frigate"),
            ("e", -19.0, "frigate"), ("f", None, None)]
    con.executemany("INSERT INTO events (id, camera, label, frame_time, entered_zones, speed_calc, speed_source) "
                    "VALUES (?, 'camera_1_3fa9c2', 'car', ?, ?, ?, ?)",
                    [(name, today, zones, speed, source) for name, speed, source in rows]
                    + [("before 04:00", epoch("2026-06-10T03:00:00", "UTC"), zones, 40.0, "radar")])
    con.row_factory = sqlite3.Row
    result = dict(con.execute(daily_query(SPEED_STATS, "2026-06-10 12:00:00")).fetchone())
    assert list(result)[:3] == ["count", "count_radar", "count_frigate"]
    assert (result["count"], result["count_radar"], result["count_frigate"]) == (5, 3, 2)
    assert result["max_speed"] == 31.0


# The watch log: what Frigate's stats reports and the radar facts add up to over five minutes, one row each in
# watch_camera and watch_radar. "keep frigate stats" adds the reports up; the mark node starts and closes the windows.


def camera_stats(camera_fps=5.0, detection_enabled=True, **changes):
    return {"camera_fps": camera_fps, "process_fps": 4.5, "skipped_fps": 0.0, "detection_fps": 0.5,
            "detection_enabled": detection_enabled, "pid": 123, "ffmpeg_pid": 456, **changes}


def keep_stats(payloads, window=MISSING):
    """Run "keep frigate stats" on each payload in turn, with one camera that config.yml lists under another key."""
    flow = {} if window is None else {"watch_window": copy.deepcopy(EMPTY_WINDOW if window is MISSING else window)}
    node = named(json.loads(FLOWS.read_text()), "keep frigate stats")
    return run_functions([(node, {"topic": "frigate/stats", "payload": payload}) for payload in payloads],
                         context={"frigate_cameras": {"oak_ave_wide": "camera_1_3fa9c2"}, "tm_warned": {}}, flow=flow)


@needs_node
def test_reports_are_added_up_under_the_cameras_key():
    run = keep_stats([
        {"cameras": {"oak_ave_wide": camera_stats(5.0), "back_lane": camera_stats(9.0)}, "service": {"uptime": 60}},
        {"cameras": {"oak_ave_wide": camera_stats(4.0, detection_enabled=False)}},
    ])
    assert run["flow"]["watch_window"] == {**EMPTY_WINDOW, "messages": 2, "cameras": {"camera_1_3fa9c2": {
        "messages": 2, "camera_fps": 9.0, "process_fps": 9.0, "skipped_fps": 0.0, "detection_fps": 1.0,
        "detection_off": 1}}}
    assert [step["result"] for step in run["results"]] == [None, None]
    assert [step["logged"] for step in run["results"]] == [[], []]
    # Frigate's names, the listed camera's and the unlisted one's, are kept nowhere
    kept = json.dumps([run["flow"], run["results"]])
    assert "oak_ave_wide" not in kept and "back_lane" not in kept


@needs_node
def test_a_frigate_with_no_cameras_still_answered():
    assert keep_stats([{"cameras": {}}])["flow"]["watch_window"] == {**EMPTY_WINDOW, "messages": 1}


@needs_node
@pytest.mark.parametrize("payload", ["online", None, 7, [], {}, {"cameras": []}, {"cameras": "none"}],
                         ids=["text", "null", "number", "list", "no-cameras-key", "cameras-list", "cameras-text"])
def test_a_report_that_cannot_be_read_is_not_counted(payload):
    run = keep_stats([payload, payload])
    assert run["flow"]["watch_window"] == EMPTY_WINDOW
    assert [entry for step in run["results"] for entry in step["logged"]] == [["warn", STATS_WARNING, False]]
    assert run["global"]["tm_warned"] == {"watch:stats": True}


@needs_node
@pytest.mark.parametrize("entry", [
    None, "busy", camera_stats(camera_fps="5.0"), camera_stats(detection_enabled=1),
    {key: value for key, value in camera_stats().items() if key != "detection_fps"},
], ids=["null", "text", "fps-as-text", "detection-as-number", "an-fps-missing"])
def test_a_camera_entry_that_cannot_be_read_is_left_out(entry):
    run = keep_stats([{"cameras": {"oak_ave_wide": entry}}])
    assert run["flow"]["watch_window"] == {**EMPTY_WINDOW, "messages": 1}
    assert run["results"][0]["logged"] == []


@needs_node
def test_before_the_first_mark_nothing_is_kept():
    run = keep_stats([{"cameras": {"oak_ave_wide": camera_stats()}}], window=None)
    assert run["flow"] == {} and run["results"][0]["logged"] == []


def test_frigate_stats_reach_the_keeper():
    flows = json.loads(FLOWS.read_text())
    by_id = {node["id"]: node for node in flows}
    keep = named(flows, "keep frigate stats")
    [source] = [node for node in flows if keep["id"] in sum(node.get("wires", []), [])]
    assert (source["type"], source["topic"], source["broker"], source["qos"], source["datatype"]) == (
        "mqtt in", "frigate/stats", "a5d65dd0e3566daa", "0", "auto-detect")
    assert (keep["type"], keep["outputs"], keep["wires"], keep["initialize"], keep["finalize"]) == (
        "function", 1, [[]], "", "")
    group = by_id[keep["g"]]
    assert group["name"] == "watch log" and group["z"] == keep["z"] == source["z"] == tab_id(flows, "system")
    assert source["g"] == group["id"] and {keep["id"], source["id"]} <= set(group["nodes"])


def frigate_switches(**cameras):
    """Frigate's /api/config answer, cut down to cameras with the given enabled values."""
    return {"statusCode": 200, "payload": {
        "cameras": {name: {"enabled": on, "detect": {"enabled": False}} for name, on in cameras.items()}, "mqtt": {}}}


def keep_switch(messages, window=MISSING):
    """Run "keep frigate camera switch" on each message in turn, with one camera config.yml lists under another key."""
    flow = {} if window is None else {"watch_window": copy.deepcopy(EMPTY_WINDOW if window is MISSING else window)}
    node = named(json.loads(FLOWS.read_text()), "keep frigate camera switch")
    return run_functions([(node, message) for message in messages],
                         context={"frigate_cameras": {"oak_ave_wide": "camera_1_3fa9c2"}, "tm_warned": {}}, flow=flow)


@needs_node
def test_frigates_answers_are_counted_under_the_cameras_key():
    run = keep_switch([frigate_switches(oak_ave_wide=True, back_lane=False), frigate_switches(oak_ave_wide=False)])
    assert run["flow"]["watch_window"] == {**EMPTY_WINDOW,
                                           "switches": {"camera_1_3fa9c2": {"answers": 2, "off": 1}}}
    assert [step["result"] for step in run["results"]] == [None, None]
    assert [step["logged"] for step in run["results"]] == [[], []]
    # Frigate's names, the listed camera's and the unlisted one's, are kept nowhere
    kept = json.dumps([run["flow"], run["results"], run["global"]["tm_warned"]])
    assert "oak_ave_wide" not in kept and "back_lane" not in kept


@needs_node
@pytest.mark.parametrize("message", [
    {"statusCode": 503, "payload": "Service Unavailable"},
    {"statusCode": "ECONNREFUSED", "payload": "RequestError: connect ECONNREFUSED : http://frigate:5000/api/config"},
    {"payload": frigate_switches(oak_ave_wide=True)["payload"]},
    {"statusCode": 200, "payload": "text"}, {"statusCode": 200, "payload": None}, {"statusCode": 200, "payload": {}},
    {"statusCode": 200, "payload": {"cameras": []}},
], ids=["an-error-status", "no-connection", "no-status", "text", "null", "no-cameras-key", "cameras-list"])
def test_an_answer_that_cannot_be_read_is_no_answer(message):
    run = keep_switch([message])
    assert run["flow"]["watch_window"] == EMPTY_WINDOW
    assert run["results"][0]["result"] is None and run["results"][0]["logged"] == []


@needs_node
@pytest.mark.parametrize("camera", [None, "on", {}, {"enabled": 1}, {"enabled": "true"}, {"enabled": None}],
                         ids=["null", "text", "no-enabled", "a-number", "text-true", "null-enabled"])
def test_a_camera_whose_switch_cannot_be_read_is_left_out(camera):
    run = keep_switch([{"statusCode": 200, "payload": {"cameras": {"oak_ave_wide": camera}}}])
    assert run["flow"]["watch_window"] == EMPTY_WINDOW and run["results"][0]["logged"] == []


@needs_node
def test_before_the_first_mark_no_answer_is_kept():
    run = keep_switch([frigate_switches(oak_ave_wide=True)], window=None)
    assert run["flow"] == {} and run["results"][0]["logged"] == []


@needs_node
def test_a_window_opened_before_this_change_takes_answers():
    """A deploy in the middle of a window leaves one without `switches`."""
    run = keep_switch([frigate_switches(oak_ave_wide=True)],
                      window={"since": TICK_MS - 300000, "messages": 0, "cameras": {}})
    assert run["flow"]["watch_window"]["switches"] == {"camera_1_3fa9c2": {"answers": 1, "off": 0}}


def test_each_stats_report_asks_frigate_for_its_configuration():
    flows = json.loads(FLOWS.read_text())
    by_id = {node["id"]: node for node in flows}
    keep = named(flows, "keep frigate camera switch")
    ask = named(flows, "frigate api/config, watch log")
    base = by_id["c58a1e3d7f96b024"]  # the base PR's request node, which this one copies
    same = ("type", "method", "ret", "paytoqs", "url", "tls", "persist", "proxy", "insecureHTTPParser", "authType",
            "senderr", "headers")
    assert {field: ask[field] for field in same} == {field: base[field] for field in same}
    assert ask["url"] == "http://frigate:5000/api/config" and ask["wires"] == [[keep["id"]]]
    [source] = [node for node in flows if ask["id"] in sum(node.get("wires", []), [])]
    assert (source["type"], source["topic"]) == ("mqtt in", "frigate/stats")
    assert source["wires"] == [[named(flows, "keep frigate stats")["id"], ask["id"]]]
    assert (keep["type"], keep["outputs"], keep["wires"], keep["initialize"], keep["finalize"]) == (
        "function", 1, [[]], "", "")
    group = by_id[keep["g"]]
    assert group["name"] == "watch log" and ask["g"] == group["id"] and {keep["id"], ask["id"]} <= set(group["nodes"])
    assert keep["z"] == ask["z"] == tab_id(flows, "system")


def watch_tick(window=WATCH_WINDOW, config=MISSING, radars=RADAR_STATUS, now=TICK_MS):
    """Run "watch rows" on one mark. Returns its three outputs (camera messages, radar messages, the upload
    message), each None when it sent none, and the flow context after."""
    context = {"tm_status": {"radars": radars}}
    if config is not None:
        context["config"] = {"sensors": WATCH_SENSORS} if config is MISSING else config
    flow = {} if window is None else {"watch_window": copy.deepcopy(window)}
    node = named(json.loads(FLOWS.read_text()), "watch rows")
    run = run_functions([(node, {"payload": now})], context=context, flow=flow)
    [step] = run["results"]
    assert step["logged"] == []
    outputs = step["result"] if step["result"] is not None else [None, None, None]
    return (*outputs, run["flow"])


@needs_node
def test_a_whole_window_gives_a_row_per_sensor():
    cameras, radars, upload, flow = watch_tick()
    assert [msg["payload"] for msg in cameras] == CAMERA_ROWS
    assert [msg["payload"] for msg in radars] == RADAR_ROWS
    assert [list(msg["payload"]) for msg in cameras] == [WATCH_CAMERA_COLUMNS] * 2
    assert [list(msg["payload"]) for msg in radars] == [WATCH_RADAR_COLUMNS] * 2
    for msg in cameras + radars:
        assert msg["params"] == {f"${name}": value for name, value in msg["payload"].items()}
    assert upload == {"payload": {"time": TICK, "cameras": CAMERA_ROWS, "radars": RADAR_ROWS}}
    assert flow["watch_window"] == {"since": TICK_MS, "messages": 0, "cameras": {}, "switches": {}, "radars": {}}


@needs_node
@pytest.mark.parametrize("counts, expected", [
    ({"answers": 5, "idle": 0, "unknown": 0}, (5, 1)), ({"answers": 7, "idle": 0, "unknown": 0}, (7, 1)),
    ({"answers": 2, "idle": 0, "unknown": 0}, (2, 1)), ({"answers": 5, "idle": 1, "unknown": 0}, (5, 0)),
    ({"answers": 5, "idle": 5, "unknown": 0}, (5, 0)), ({"answers": 5, "idle": 1, "unknown": 2}, (5, 0)),
    ({"answers": 5, "idle": 0, "unknown": 1}, (5, None)), ({"answers": 0, "idle": 0, "unknown": 0}, (0, None)),
], ids=["on", "on-with-a-setups-answers", "on-in-the-few-answers", "idle-once", "idle-throughout", "idle-and-unknown",
        "a-text-not-known", "no-answer"])
def test_the_radars_row_says_how_often_it_answered_and_whether_it_was_on(counts, expected):
    window = copy.deepcopy(WATCH_WINDOW)
    window["radars"]["TM_RADAR_SERIAL_PORT_00"].update(counts)
    _, radars, upload, _ = watch_tick(window=window)
    row = radars[0]["payload"]
    assert (row["radar_answers"], row["radar_on"]) == expected
    assert radars[0]["params"]["$radar_on"] == expected[1] and upload["payload"]["radars"][0] == row


@needs_node
@pytest.mark.parametrize("entry", [MISSING, None, "broken", {}, {"answers": "5", "idle": 0, "unknown": 0},
                                   {"answers": 5, "unknown": 0}],
                         ids=["none", "null", "text", "empty", "answers-as-text", "no-idle-count"])
def test_a_radar_whose_checks_cannot_be_read_answered_nothing_that_counts(entry):
    window = copy.deepcopy(WATCH_WINDOW)
    window["radars"] = {} if entry is MISSING else {"TM_RADAR_SERIAL_PORT_00": entry}
    _, radars, _, _ = watch_tick(window=window)
    row = radars[0]["payload"]
    assert row["radar_on"] is None and row["port_open"] == 1
    assert row["radar_answers"] == (5 if entry == {"answers": 5, "unknown": 0} else 0)


@needs_node
def test_a_port_that_was_closed_at_any_check_was_not_open_for_the_window():
    window = copy.deepcopy(WATCH_WINDOW)
    window["radars"]["TM_RADAR_SERIAL_PORT_00"]["port_closed"] = 1
    _, radars, _, _ = watch_tick(window=window)
    assert radars[0]["payload"] == {**RADAR_ROWS[0], "port_open": 0}


@needs_node
def test_when_frigate_did_not_answer_every_camera_still_has_its_row():
    cameras, _, _, _ = watch_tick(window=EMPTY_WINDOW)
    assert [msg["payload"] for msg in cameras] == [
        {**CAMERA_ROWS[0], "frigate_answers": 0, **NO_NUMBERS, "camera_on": None},
        {**CAMERA_ROWS[1], "frigate_answers": 0}]


@needs_node
def test_frigate_answering_without_the_camera_is_not_frigate_not_answering():
    cameras, _, _, _ = watch_tick(window={**EMPTY_WINDOW, "messages": 5})
    assert [(msg["payload"]["frigate_answers"], msg["payload"]["camera_answers"], msg["payload"]["camera_fps"])
            for msg in cameras] == [(5, 0, None), (5, 0, None)]


@needs_node
def test_frigate_answers_is_the_windows_message_count_on_every_row():
    cameras, _, _, _ = watch_tick(window={**WATCH_WINDOW, "messages": 2})
    assert [msg["payload"]["frigate_answers"] for msg in cameras] == [2, 2]


@needs_node
def test_detection_off_in_any_report_is_off_for_the_window():
    window = copy.deepcopy(WATCH_WINDOW)
    window["cameras"]["camera_1_3fa9c2"]["detection_off"] = 1
    cameras, _, _, _ = watch_tick(window=window)
    assert cameras[0]["payload"]["detection_enabled"] == 0


NO_FRAME_RATES = {"camera_fps": None, "process_fps": None, "skipped_fps": None, "detection_fps": None}


@needs_node
@pytest.mark.parametrize("off", [1, 5], ids=["turned-off-partway", "off-all-window"])
def test_a_camera_off_in_frigate_is_off_for_the_window_and_has_no_frame_rates(off):
    """Frigate keeps reporting the last frame rates of a camera that is off, so the row leaves them out. What
    Frigate said about its reports and its detection switch stays."""
    window = copy.deepcopy(WATCH_WINDOW)
    window["switches"]["camera_1_3fa9c2"] = {"answers": 5, "off": off}
    cameras, _, upload, _ = watch_tick(window=window)
    assert cameras[0]["payload"] == {**CAMERA_ROWS[0], **NO_FRAME_RATES, "camera_on": 0}
    assert cameras[0]["params"]["$camera_on"] == 0 and cameras[0]["params"]["$camera_fps"] is None
    assert upload["payload"]["cameras"][0] == cameras[0]["payload"]


@needs_node
@pytest.mark.parametrize("switches", [
    {}, None, "broken", {"camera_1_3fa9c2": None}, {"camera_1_3fa9c2": {"answers": 0, "off": 0}},
    {"camera_1_3fa9c2": {"answers": "5", "off": 0}}, {"camera_1_3fa9c2": {"answers": 5}},
], ids=["none", "null", "text", "null-entry", "no-answers", "answers-as-text", "no-off-count"])
def test_without_an_answer_the_switch_is_unknown_and_the_frame_rates_stay(switches):
    cameras, _, _, _ = watch_tick(window={**copy.deepcopy(WATCH_WINDOW), "switches": switches})
    assert cameras[0]["payload"] == {**CAMERA_ROWS[0], "camera_on": None}


@needs_node
def test_frigates_switch_is_recorded_for_a_camera_its_reports_leave_out():
    window = {**EMPTY_WINDOW, "messages": 5, "switches": {"side_st": {"answers": 5, "off": 5}}}
    cameras, _, _, _ = watch_tick(window=window)
    assert cameras[1]["payload"] == {**CAMERA_ROWS[1], "camera_on": 0}


@needs_node
def test_a_window_with_no_report_says_nothing_about_the_switch():
    """An answer to the last report of the window before can land just after the mark."""
    window = {**EMPTY_WINDOW, "switches": {"camera_1_3fa9c2": {"answers": 1, "off": 0}}}
    cameras, _, _, _ = watch_tick(window=window)
    assert (cameras[0]["payload"]["frigate_answers"], cameras[0]["payload"]["camera_on"]) == (0, None)


@needs_node
@pytest.mark.parametrize("age, rows", [(295000, True), (300000, True), (305000, True), (120000, False),
                                       (294000, False), (306000, False), (900000, False), (-3600000, False)])
def test_only_a_window_about_five_minutes_long_gives_rows(age, rows):
    """Not the first mark after a start, a mark after a missed one, or one after the clock jumped."""
    cameras, radars, upload, flow = watch_tick(window={**WATCH_WINDOW, "since": TICK_MS - age})
    assert (cameras is not None, radars is not None, upload is not None) == (rows, rows, rows)
    assert flow["watch_window"] == {"since": TICK_MS, "messages": 0, "cameras": {}, "switches": {}, "radars": {}}


@needs_node
@pytest.mark.parametrize("window, config", [
    (None, MISSING), (WATCH_WINDOW, None), (WATCH_WINDOW, {}), (WATCH_WINDOW, {"sensors": "broken"}),
    (WATCH_WINDOW, {"sensors": {"cameras": None, "radars": []}}),
], ids=["first-mark", "no-config", "no-sensors", "sensors-text", "nothing-listed"])
def test_no_rows_without_a_window_or_sensors(window, config):
    cameras, radars, upload, flow = watch_tick(window=window, config=config)
    assert (cameras, radars, upload) == (None, None, None)
    assert flow["watch_window"] == {"since": TICK_MS, "messages": 0, "cameras": {}, "switches": {}, "radars": {}}


@needs_node
def test_rows_follow_config_yml_as_it_is_at_the_mark():
    """A camera that left config.yml gets no row; an entry with nothing under it is a camera that is off."""
    config = {"sensors": {"cameras": {"new_key": None}, "radars": {}}}
    cameras, radars, upload, _ = watch_tick(config=config)
    assert [msg["payload"] for msg in cameras] == [
        {"time": TICK, "camera": "new_key", "config_enabled": 0, "deployment_id": None, "frigate_answers": 5,
         **NO_NUMBERS, "camera_on": None}]
    assert radars is None
    assert upload["payload"] == {"time": TICK, "cameras": [cameras[0]["payload"]], "radars": []}


@needs_node
@pytest.mark.parametrize("now", [TICK_MS - 40, TICK_MS + 40, TICK_MS + 2000])
def test_the_time_is_the_five_minute_mark(now):
    cameras, _, _, _ = watch_tick(window={**WATCH_WINDOW, "since": now - 300000}, now=now)
    assert cameras[0]["payload"]["time"] == TICK


@needs_node
@pytest.mark.parametrize("status", [None, {}, {"TM_RADAR_SERIAL_PORT_00": {"port_open": "yes",
                                                                           "last_reading_at": "not a time"}}])
def test_a_radar_the_status_knows_nothing_about_is_not_open(status):
    _, radars, _, _ = watch_tick(radars=status)
    assert [(msg["payload"]["port_open"], msg["payload"]["last_reading_at"]) for msg in radars] == [(0, None)] * 2


POWER_WARNING = "Watch log: a radar gave a power state this version doesn't know, so its radar_on is empty."
NO_CHECKS = {"checks": 0, "port_closed": 0, "answers": 0, "idle": 0, "unknown": 0}


def radar_check(window=MISSING, config=MISSING, radars=RADAR_STATUS):
    """Run "radar minute check" once. Returns what it sent (None when nothing) and the flow context after."""
    context = {"tm_status": {"radars": radars}}
    if config is not None:
        context["config"] = {"sensors": WATCH_SENSORS} if config is MISSING else config
    flow = {} if window is None else {"watch_window": copy.deepcopy(EMPTY_WINDOW if window is MISSING else window)}
    node = named(json.loads(FLOWS.read_text()), "radar minute check")
    run = run_functions([(node, {"payload": TICK_MS})], context=context, flow=flow)
    [step] = run["results"]
    assert step["logged"] == []
    return step["result"], run["flow"]


@needs_node
def test_each_minute_every_enabled_radar_is_asked_its_power_state():
    """A radar that config.yml switches off isn't asked: the director would turn the question into PI. Its port is
    still noted."""
    sent, flow = radar_check()
    assert sent == [[{"topic": "TM_RADAR_SERIAL_PORT_00", "payload": "P?"}]]
    assert flow["watch_window"]["radars"] == {
        "TM_RADAR_SERIAL_PORT_00": {**NO_CHECKS, "checks": 1},
        "TM_RADAR_SERIAL_PORT_01": {**NO_CHECKS, "checks": 1, "port_closed": 1}}


@needs_node
@pytest.mark.parametrize("status", [{}, None, {"TM_RADAR_SERIAL_PORT_00": {"port_open": False}},
                                    {"TM_RADAR_SERIAL_PORT_00": {"port_open": "true"}}],
                         ids=["unknown-radar", "no-status", "closed", "text"])
def test_a_port_that_is_not_open_at_a_check_is_counted(status):
    sent, flow = radar_check(radars=status)
    assert flow["watch_window"]["radars"]["TM_RADAR_SERIAL_PORT_00"] == {**NO_CHECKS, "checks": 1, "port_closed": 1}
    assert sent == [[{"topic": "TM_RADAR_SERIAL_PORT_00", "payload": "P?"}]]  # asked all the same


@needs_node
def test_checks_add_up_over_the_window():
    window = copy.deepcopy(WATCH_WINDOW)
    _, flow = radar_check(window=window)
    assert flow["watch_window"]["radars"]["TM_RADAR_SERIAL_PORT_00"] == {**NO_CHECKS, "checks": 6, "answers": 5}


@needs_node
@pytest.mark.parametrize("window, config", [
    (None, MISSING), (MISSING, None), (MISSING, {}), (MISSING, {"sensors": "broken"}),
    (MISSING, {"sensors": {"radars": []}}), (MISSING, {"sensors": {"radars": {}}}),
], ids=["no-window", "no-config", "empty-config", "broken-sensors", "radars-list", "no-radars"])
def test_no_check_without_a_window_or_radars(window, config):
    sent, flow = radar_check(window=window, config=config)
    assert sent is None
    assert flow == ({} if window is None else {"watch_window": EMPTY_WINDOW})


def power_answer(mode, radar="TM_RADAR_SERIAL_PORT_00"):
    """A radar's answer to P?, PA, or PI as it reaches the keeper: parsed, with the radar's name added."""
    return {"payload": {"PowerMode": mode, "radarName": radar, "deployment_id": "1761700000000-4e5f6a7b-d"}}


def keep_power(messages, window=MISSING):
    flow = {} if window is None else {"watch_window": copy.deepcopy(EMPTY_WINDOW if window is MISSING else window)}
    node = named(json.loads(FLOWS.read_text()), "keep radar power")
    return run_functions([(node, message) for message in messages], context={"tm_warned": {}}, flow=flow)


@needs_node
@pytest.mark.parametrize("mode, counted", [
    ("Active Continuously", {}), ("Continuous", {}), ("active continuously", {}),
    ("Idle or Pulse", {"idle": 1}), ("Idle", {"idle": 1}), ("IDLE", {"idle": 1}),
], ids=["active", "the-api-notes-word", "lower-case", "idle", "idle-short", "upper-case"])
def test_a_power_answer_is_counted_for_its_radar(mode, counted):
    run = keep_power([power_answer(mode)])
    assert run["flow"]["watch_window"]["radars"] == {"TM_RADAR_SERIAL_PORT_00": {**NO_CHECKS, "answers": 1, **counted}}
    assert run["results"][0]["result"] is None and run["results"][0]["logged"] == []


@needs_node
def test_a_power_state_this_version_does_not_know_is_counted_apart_and_warned_of_once():
    run = keep_power([power_answer("Hibernating"), power_answer("Hibernating")])
    assert run["flow"]["watch_window"]["radars"] == {
        "TM_RADAR_SERIAL_PORT_00": {**NO_CHECKS, "answers": 2, "unknown": 2}}
    assert [entry for step in run["results"] for entry in step["logged"]] == [["warn", POWER_WARNING, False]]
    assert run["global"]["tm_warned"] == {"watch:power": True}


@needs_node
@pytest.mark.parametrize("payload", [
    "text", None, {}, {"PowerMode": "Active Continuously"}, {"PowerMode": 1, "radarName": "TM_RADAR_SERIAL_PORT_00"},
    {"PowerMode": "Active Continuously", "radarName": 7}, {"PowerMode": "Active Continuously", "radarName": ""},
], ids=["text", "null", "empty", "no-radar", "mode-as-number", "radar-as-number", "empty-radar"])
def test_a_power_answer_that_cannot_be_read_is_not_counted(payload):
    run = keep_power([{"payload": payload}])
    assert run["flow"]["watch_window"] == EMPTY_WINDOW and run["results"][0]["logged"] == []


@needs_node
def test_before_the_first_mark_no_power_answer_is_kept():
    run = keep_power([power_answer("Active Continuously")], window=None)
    assert run["flow"] == {} and run["results"][0]["logged"] == []


def test_the_radars_are_asked_every_minute_and_their_answers_reach_the_keeper():
    flows = json.loads(FLOWS.read_text())
    by_id = {node["id"]: node for node in flows}
    system, radar_tab = tab_id(flows, "system"), tab_id(flows, "capture-radar")
    check, keep = named(flows, "radar minute check"), named(flows, "keep radar power")
    [inject] = [node for node in flows if check["id"] in sum(node.get("wires", []), [])]
    assert (inject["type"], inject["name"], inject["crontab"], inject["repeat"], inject["once"]) == (
        "inject", "every minute", "*/1 0-23 * * *", "", False)
    ask_out, ask_in = named(flows, "radar check link out"), named(flows, "radar check link in")
    assert check["wires"] == [[ask_out["id"]]] and (check["outputs"], keep["outputs"], keep["wires"]) == (1, 1, [[]])
    assert (ask_out["links"], ask_in["links"], ask_in["wires"]) == ([ask_in["id"]], [ask_out["id"]], [[RADAR_JUNCTION]])
    picked = named(flows, "a power state answer?")
    assert (picked["type"], picked["property"], picked["propertyType"], picked["rules"]) == (
        "switch", "payload", "msg", [{"t": "hask", "v": "PowerMode", "vt": "str"}])
    assert picked["id"] in by_id[RADAR_REPLIES]["wires"][0]
    answer_out, answer_in = named(flows, "radar power link out"), named(flows, "radar power link in")
    assert picked["wires"] == [[answer_out["id"]]]
    assert (answer_out["links"], answer_in["links"], answer_in["wires"]) == (
        [answer_in["id"]], [answer_out["id"]], [[keep["id"]]])
    group = by_id[check["g"]]
    on_system = (inject, check, ask_out, answer_in, keep)
    assert group["name"] == "watch log" and {node["g"] for node in on_system} == {group["id"]}
    assert {node["id"] for node in on_system} <= set(group["nodes"]) and {node["z"] for node in on_system} == {system}
    assert {node["z"] for node in (ask_in, picked, answer_out)} == {radar_tab}


@needs_node
@pytest.mark.parametrize("line, a_reading", [
    ('{"DetectedObjectVelocity":"3.2"}', True), ('{"Clock":"54"}', True), ("garbled", True),
    ('{"PowerMode" : "Active Continuously"}', False), ('{"PowerMode" : "Idle or Pulse"}', False),
    ('{"Power" : "Max"}', False),
])
def test_an_answer_to_the_minute_check_is_not_a_reading(line, a_reading):
    flows = json.loads(FLOWS.read_text())
    for number in range(4):
        node = named(flows, f"tm-internal: RADAR_0{number} last reading")
        run = run_functions([(node, {"payload": line})], context={})
        radar = ((run["global"].get("tm_status") or {}).get("radars") or {}).get(f"TM_RADAR_SERIAL_PORT_0{number}")
        assert (radar is not None and "last_reading_at" in radar) == a_reading
        assert run["results"][0]["result"] is None and run["results"][0]["logged"] == []


def watch_insert(table):
    """The INSERT for a watch table: its node, its columns, and the parameter each one takes."""
    [node] = [node for node in json.loads(FLOWS.read_text())
              if node["type"] == "sqlite" and f"INSERT INTO {table} " in node.get("sql", "")]
    match = re.fullmatch(rf"\s*INSERT INTO {table} \(([^)]*)\)\s*VALUES \((.*)\);\s*", node["sql"], re.DOTALL)
    return node, [name.strip() for name in match[1].split(",")], [value.strip() for value in match[2].split(",")]


WATCH_TABLES = {"watch_camera": WATCH_CAMERA_COLUMNS, "watch_radar": WATCH_RADAR_COLUMNS}


def test_watch_fields_agree():
    """For each table, one list of fields in one order: what "watch rows" builds (checked above), what the INSERT
    names, what its parameters are, and what the table has."""
    con = sqlite3.connect(":memory:")
    con.executescript(SCHEMA_SQL.read_text())
    for table, columns in WATCH_TABLES.items():
        node, names, values = watch_insert(table)
        assert names == columns and values == [f"${name}" for name in columns]
        assert (node["sqlquery"], node["mydb"]) == ("prepared", TMDB)
        assert [row[1] for row in con.execute(f"PRAGMA table_info({table})")] == columns
        assert upload_lists()[table] == columns


def test_the_watch_log_is_written_every_five_minutes():
    flows = json.loads(FLOWS.read_text())
    by_id = {node["id"]: node for node in flows}
    rows = named(flows, "watch rows")
    [inject] = [node for node in flows if rows["id"] in sum(node.get("wires", []), [])]
    assert (inject["type"], inject["crontab"], inject["repeat"], inject["once"], inject["payloadType"]) == (
        "inject", "*/5 0-23 * * *", "", False, "date")
    camera_insert, radar_insert = watch_insert("watch_camera")[0], watch_insert("watch_radar")[0]
    link = named(flows, "watch link out")
    assert (rows["type"], rows["outputs"], rows["initialize"], rows["finalize"]) == ("function", 3, "", "")
    assert rows["wires"] == [[camera_insert["id"]], [radar_insert["id"]], [link["id"]]]
    assert (link["type"], link["mode"]) == ("link out", "link")
    nodes = (inject, rows, camera_insert, radar_insert, link)
    group = by_id[rows["g"]]
    assert group["name"] == "watch log" and {node["g"] for node in nodes} == {group["id"]}
    assert {node["id"] for node in nodes} <= set(group["nodes"])
    assert {node["z"] for node in nodes} == {tab_id(flows, "system")}
    for node_id in group["nodes"]:
        node = by_id[node_id]
        assert group["x"] < node["x"] < group["x"] + group["w"] and group["y"] < node["y"] < group["y"] + group["h"]


# Time stopped and time in each zone. Frigate sends no times, only whether the object is stationary and which zones
# it is in, on every frigate/events message. "tally time stopped and time in zones" adds the time between messages
# up for each object, from its new message to its end, and hands the totals to the end message as msg.time_tally.

TALLY = "tally time stopped and time in zones"
T0 = 1761800000.0  # the first frame's time
TALLY_ID = "1761800000.0-abc123"


def frigate_message(kind, at, before_at, stationary=False, zones=(), event_id=TALLY_ID):
    """One frigate/events message, cut down to what the tally reads, with a camera name and a sub-label that must go
    no further. Times are seconds after T0. An end message's end_time is five seconds after its last frame."""
    after = {"id": event_id, "camera": "oak_ave_wide", "sub_label": ["Jane Doe", 0.97], "frame_time": T0 + at,
             "end_time": T0 + at + 5 if kind == "end" else None, "stationary": stationary,
             "current_zones": list(zones)}
    return {"topic": "frigate/events",
            "payload": {"type": kind, "before": {"id": event_id, "frame_time": T0 + before_at}, "after": after}}


def one_object(steps, event_id=TALLY_ID):
    """Frigate's messages for one object, from (type, seconds after T0, stationary, zones) steps. Each message's
    `before` holds the frame time of the message before it, as Frigate's does."""
    messages, last = [], steps[0][1]
    for kind, at, stationary, zones in steps:
        messages.append(frigate_message(kind, at, last, stationary, zones, event_id))
        last = at
    return messages


def run_tally(messages, flow=None):
    """Run the tally node on each message in turn. Returns the message the last one sent on and the flow context
    after. Every message must go on with its payload as it came, and nothing may be logged."""
    node = named(json.loads(FLOWS.read_text()), TALLY)
    run = run_functions([(node, copy.deepcopy(msg)) for msg in messages], context={"tm_warned": {}}, flow=flow or {})
    for step, msg in zip(run["results"], messages, strict=True):
        assert step["logged"] == [] and step["result"]["payload"] == msg["payload"]
    return run["results"][-1]["result"], run["flow"]


DRIVE_THROUGH = [("new", 0, False, []), ("update", 1, False, ["zone_far"]),
                 ("update", 2.5, False, ["zone_far", "zone_radar"]), ("update", 4, False, ["zone_near"]),
                 ("end", 5.5, False, ["zone_near"])]
STOP = [("new", 0, False, []), ("update", 2, False, ["zone_stop"]), ("update", 14, True, ["zone_stop"]),
        ("update", 40, False, ["zone_stop"]), ("update", 43, False, []), ("end", 45, False, [])]
STOP_TALLY = {"stationary_time": 26, "stops": 1, "zone_times": {"zone_stop": {"time": 41, "stationary": 26}},
              "stopped": [[T0 + 14, T0 + 40]]}


@needs_node
def test_a_drive_through_has_its_time_in_each_zone_and_no_stop():
    """The last stretch ends at the last frame the object was seen in: zone_near has 1.5 seconds, not 6.5."""
    out, flow = run_tally(one_object(DRIVE_THROUGH))
    assert out["time_tally"] == {"stationary_time": 0, "stops": 0, "stopped": [], "zone_times": {
        "zone_far": {"time": 3, "stationary": 0}, "zone_radar": {"time": 1.5, "stationary": 0},
        "zone_near": {"time": 1.5, "stationary": 0}}}
    assert flow["time_tallies"] == {}


@needs_node
def test_a_stop_in_a_zone_runs_from_frigates_flag_to_the_frame_the_object_moved_in():
    out, flow = run_tally(one_object(STOP))
    assert out["time_tally"] == STOP_TALLY and flow["time_tallies"] == {}


@needs_node
def test_until_the_end_the_figures_stay_in_the_tally():
    out, flow = run_tally(one_object(STOP)[:-1])
    assert out["time_tally"] is None
    assert flow["time_tallies"] == {TALLY_ID: {
        "at": T0 + 43, "stationary": False, "zones": [], "stationary_time": 26, "stops": 1,
        "zone_times": {"zone_stop": {"time": 41, "stationary": 26}}, "stopped": [[T0 + 14, T0 + 40]],
        "stopped_since": None, "broken": False}}
    # Frigate's name for the camera and the sub-label are kept nowhere
    assert "oak_ave_wide" not in json.dumps(flow) and "Jane Doe" not in json.dumps(flow)


@needs_node
def test_two_stops_are_counted_and_added_up():
    steps = [("new", 0, False, ["zone_a"]), ("update", 12, True, ["zone_a"]), ("update", 20, False, ["zone_a"]),
             ("update", 30, False, ["zone_b"]), ("update", 45, True, ["zone_b"]), ("update", 50, False, ["zone_b"]),
             ("end", 52, False, ["zone_b"])]
    out, _ = run_tally(one_object(steps))
    assert out["time_tally"] == {"stationary_time": 13, "stops": 2, "stopped": [[T0 + 12, T0 + 20], [T0 + 45, T0 + 50]],
                                 "zone_times": {"zone_a": {"time": 30, "stationary": 8},
                                                "zone_b": {"time": 22, "stationary": 5}}}


@needs_node
def test_an_object_that_is_stationary_when_first_heard_of_has_one_stop():
    out, _ = run_tally(one_object([("new", 0, True, ["zone_bay"]), ("update", 30, False, ["zone_bay"]),
                                   ("end", 34, False, [])]))
    assert out["time_tally"] == {"stationary_time": 30, "stops": 1, "stopped": [[T0, T0 + 30]],
                                 "zone_times": {"zone_bay": {"time": 34, "stationary": 30}}}


@needs_node
def test_no_figure_says_more_than_six_hours():
    """Parked for a little over six hours, with an update a minute, as Frigate sends them."""
    steps = [("new", 0, False, ["zone_bay"]), ("update", 12, True, ["zone_bay"])]
    steps += [("update", 12 + 60 * minute, True, ["zone_bay"]) for minute in range(1, 362)]
    steps += [("update", 21700, False, ["zone_bay"]), ("end", 21708, False, [])]
    out, _ = run_tally(one_object(steps))
    assert out["time_tally"] == {"stationary_time": 21600, "stops": 1, "stopped": [[T0 + 12, T0 + 21700]],
                                 "zone_times": {"zone_bay": {"time": 21600, "stationary": 21600}}}


@needs_node
def test_figures_are_rounded_to_two_decimals():
    out, _ = run_tally(one_object([("new", 0, False, ["zone_a"]), ("end", 0.123456, False, ["zone_a"])]))
    assert out["time_tally"]["zone_times"] == {"zone_a": {"time": 0.12, "stationary": 0}}


@needs_node
def test_an_object_first_heard_of_after_a_restart_gets_no_figures():
    """Node-RED restarted while Frigate was following it: no tally is started by an update or an end."""
    for count in (1, 2, 5):
        out, flow = run_tally(one_object(STOP)[count:])
        assert out["time_tally"] is None and flow.get("time_tallies", {}) == {}


@needs_node
def test_a_missed_message_leaves_the_figures_empty():
    messages = one_object(STOP)
    del messages[3]  # the update at 40 never arrived, so the next one's `before` isn't the last message seen
    _, flow = run_tally(messages[:-1])
    assert flow["time_tallies"][TALLY_ID]["broken"] is True
    out, flow = run_tally(messages)
    assert out["time_tally"] is None and flow["time_tallies"] == {}


@needs_node
def test_time_running_backwards_leaves_the_figures_empty():
    messages = [frigate_message("new", 3, 3), frigate_message("update", 1, 3), frigate_message("end", 5, 1)]
    out, _ = run_tally(messages)
    assert out["time_tally"] is None


@needs_node
@pytest.mark.parametrize("stationary", [False, True], ids=["moving", "stationary"])
@pytest.mark.parametrize("gap, whole", [(300, True), (300.5, False), (7200, False)])
def test_more_than_five_minutes_between_two_messages_leaves_the_figures_empty(stationary, gap, whole):
    """The clock was set forward, or the camera stalled: Frigate's chain of messages is whole, but the time between
    two of them isn't time the object was watched."""
    steps = [("new", 0, False, ["zone_bay"]), ("update", 12, stationary, ["zone_bay"]),
             ("update", 12 + gap, stationary, ["zone_bay"]), ("update", 14 + gap, False, ["zone_bay"]),
             ("end", 16 + gap, False, [])]
    out, flow = run_tally(one_object(steps))
    assert (out["time_tally"] is not None) is whole and flow["time_tallies"] == {}
    if whole:
        assert out["time_tally"]["zone_times"] == {
            "zone_bay": {"time": 16 + gap, "stationary": 2 + gap if stationary else 0}}


@needs_node
def test_a_gap_before_the_end_message_counts_too():
    out, _ = run_tally(one_object([("new", 0, False, ["zone_bay"]), ("end", 301, False, ["zone_bay"])]))
    assert out["time_tally"] is None


@needs_node
def test_a_second_new_message_starts_the_tally_again():
    steps = [("new", 0, False, ["zone_a"]), ("update", 5, False, ["zone_a"]), ("new", 6, False, []),
             ("end", 8, False, [])]
    out, _ = run_tally(one_object(steps))
    assert out["time_tally"] == {"stationary_time": 0, "stops": 0, "stopped": [], "zone_times": {}}


@needs_node
def test_at_most_300_objects_are_followed_and_the_one_heard_of_longest_ago_goes_first():
    ids = [f"{T0 + i}-{i:06d}" for i in range(301)]
    messages = [frigate_message("new", i, i, event_id=ids[i]) for i in range(300)]
    messages.append(frigate_message("update", 300, 0, event_id=ids[0]))
    messages.append(frigate_message("new", 301, 301, event_id=ids[300]))
    _, flow = run_tally(messages)
    assert len(flow["time_tallies"]) == 300
    assert ids[1] not in flow["time_tallies"] and {ids[0], ids[2], ids[300]} <= set(flow["time_tallies"])


@needs_node
@pytest.mark.parametrize("later, kept", [(86400, True), (86401, False)])
def test_an_object_not_heard_of_for_more_than_a_day_is_dropped(later, kept):
    messages = [frigate_message("new", 0, 0), frigate_message("new", later, later, event_id="1761886400.0-zzz999")]
    _, flow = run_tally(messages)
    assert (TALLY_ID in flow["time_tallies"]) is kept and "1761886400.0-zzz999" in flow["time_tallies"]


@needs_node
def test_only_the_twenty_longest_stops_are_kept():
    steps = [("new", 0, False, [])]
    at = 0
    for length in [30, 5] + [40] * 20:  # the 5-second stop is the shortest of 22, then the 30-second one
        steps += [("update", at + 10, True, []), ("update", at + 10 + length, False, [])]
        at += 10 + length
    steps.append(("end", at + 1, False, []))
    out, _ = run_tally(one_object(steps))
    lengths = sorted(round(to - start) for start, to in out["time_tally"]["stopped"])
    assert lengths == [40] * 20 and out["time_tally"]["stops"] == 22
    assert out["time_tally"]["stationary_time"] == 835


@needs_node
@pytest.mark.parametrize("zones, expected", [
    ("zone_a", []), (None, []), ({"zone_a": 1}, []),
    (["zone_a", 7, None, "zone_a", "zone_b", ""], ["zone_a", "zone_b"]),
    ([f"zone_{i}" for i in range(60)], [f"zone_{i}" for i in range(50)]),
], ids=["text", "null", "mapping", "junk-in-the-list", "more-than-fifty"])
def test_only_zone_names_are_tallied_and_at_most_fifty(zones, expected):
    messages = one_object([("new", 0, False, []), ("end", 2, False, [])])
    for msg in messages:
        msg["payload"]["after"]["current_zones"] = zones
    out, _ = run_tally(messages)
    assert list(out["time_tally"]["zone_times"]) == expected


@needs_node
@pytest.mark.parametrize("payload", [
    "online", None, 7, [], {}, {"type": "end"}, {"type": "end", "after": None},
    {"type": "end", "after": {"id": "", "frame_time": T0}}, {"type": "end", "after": {"id": 7, "frame_time": T0}},
    {"type": "end", "after": {"id": TALLY_ID, "frame_time": "soon"}},
    {"type": "sideways", "before": {"frame_time": T0}, "after": {"id": TALLY_ID, "frame_time": T0}},
], ids=["text", "null", "number", "list", "empty", "no-after", "after-null", "no-id", "id-number", "time-text",
        "unknown-type"])
def test_a_message_that_is_not_frigates_shape_goes_on_untouched(payload):
    out, flow = run_tally([{"topic": "frigate/events", "payload": payload, "time_tally": {"stationary_time": 999}}])
    assert out["time_tally"] is None and flow.get("time_tallies", {}) == {}


@needs_node
@pytest.mark.parametrize("flow", [{"time_tallies": "junk"}, {"time_tallies": [1]}, {"time_tallies": {TALLY_ID: "junk"}}])
def test_junk_in_flow_context_is_replaced(flow):
    out, _ = run_tally(one_object(STOP), flow=flow)
    assert out["time_tally"] == STOP_TALLY


def test_every_frigate_event_message_passes_the_tally_first():
    flows = json.loads(FLOWS.read_text())
    by_id = {node["id"]: node for node in flows}
    tally, source, switch = named(flows, TALLY), by_id["f20c74c0ccfd256c"], by_id["2deec9d340d5ed26"]
    assert (source["type"], source["topic"]) == ("mqtt in", "frigate/events")
    assert source["wires"] == [["86c86b0d82d13028", tally["id"]]] and by_id["86c86b0d82d13028"]["type"] == "debug"
    assert tally["wires"] == [[switch["id"]]] and switch["name"] == 'payload.type == "end"'
    assert [node["id"] for node in flows if switch["id"] in sum(node.get("wires", []), [])] == [tally["id"]]
    assert (tally["type"], tally["outputs"], tally["initialize"], tally["finalize"]) == ("function", 1, "", "")
    group = by_id[tally["g"]]
    assert group["id"] == "0a5faeac9fbd6d55" and tally["id"] in group["nodes"] and tally["z"] == source["z"]
    assert group["x"] < tally["x"] < group["x"] + group["w"] and group["y"] < tally["y"] < group["y"] + group["h"]


def saved_times(tally=MISSING):
    [step] = run_functions([(node_by_id(FINALIZE), finalize_msg("inbound", 22.5, 7, tally=tally))])["results"]
    payload = step["result"]["payload"]
    assert step["logged"] == [] and "stopped" not in payload
    return payload["stationary_time"], payload["stops"], payload["zone_times"]


@needs_node
def test_the_times_are_saved_with_the_event():
    assert saved_times(STOP_TALLY) == (26, 1, {"zone_stop": {"time": 41, "stationary": 26}})
    assert saved_times({**STOP_TALLY, "stationary_time": 0, "stops": 0, "zone_times": {}}) == (0, 0, {})


@needs_node
@pytest.mark.parametrize("tally", [
    MISSING, None, "text", [], {}, {key: value for key, value in STOP_TALLY.items() if key != "stops"},
    {**STOP_TALLY, "stops": 1.5}, {**STOP_TALLY, "stops": -1}, {**STOP_TALLY, "stationary_time": "26"},
    {**STOP_TALLY, "stationary_time": -1}, {**STOP_TALLY, "zone_times": []}, {**STOP_TALLY, "zone_times": None},
    {**STOP_TALLY, "zone_times": {"zone_stop": {"time": 41}}},
    {**STOP_TALLY, "zone_times": {"zone_stop": {"time": "41", "stationary": 0}}},
    {**STOP_TALLY, "zone_times": {"zone_stop": 41}},
])
def test_times_that_are_not_whole_are_all_left_empty(tally):
    assert saved_times(tally) == (None, None, None)


@needs_node
def test_zone_times_is_stored_as_json_text():
    payload = {name: None for name in EVENT_COLUMNS} | {"zone_times": STOP_TALLY["zone_times"], "stops": 1,
                                                        "stationary_time": 26}
    [step] = run_functions([(node_by_id(EVENT_PARAMS), {"payload": payload})])["results"]
    params = step["result"]["params"]
    assert (params["$stationary_time"], params["$stops"]) == (26, 1)
    assert json.loads(params["$zone_times"]) == STOP_TALLY["zone_times"]


PULL_SPEED = "b39062019fac1a66"  # capture-events: pull speed, direction for event period


def radar_query(tally=MISSING):
    msg = {"frigate_event": {"start_time": T0 + 0.4, "end_time": T0 + 49.6, "radarName": "TM_RADAR_SERIAL_PORT_00"}}
    if tally is not MISSING:
        msg["time_tally"] = tally
    [step] = run_functions([(node_by_id(PULL_SPEED), msg)])["results"]
    assert step["logged"] == []
    return step["result"]["topic"]


def radar_seconds(tally=MISSING):
    """Which readings the event's query returns, out of one a second from 10 before T0 to 70 after, for this radar
    and for another one. As whole seconds after T0."""
    con = sqlite3.connect(":memory:")
    con.executescript(SCHEMA_SQL.read_text())
    con.executemany("INSERT INTO radar_dov (time, radarName, direction, velocity) VALUES (?, ?, 'inbound', 20)",
                    [(T0 + second, name) for second in range(-10, 71)
                     for name in ("TM_RADAR_SERIAL_PORT_00", "TM_RADAR_SERIAL_PORT_01")])
    # the flow's query names the radar in double quotes, which not every build of SQLite takes as text
    rows = con.execute(radar_query(tally).replace('"', "'")).fetchall()
    assert {row[4] for row in rows} <= {"TM_RADAR_SERIAL_PORT_00"}
    return sorted(round(row[0] - T0) for row in rows)


WHOLE_WINDOW = list(range(-2, 53))  # two seconds before the start to two after the end


@needs_node
def test_an_event_that_never_stopped_gets_the_query_it_gets_today():
    assert radar_seconds() == WHOLE_WINDOW
    for tally in (None, {**STOP_TALLY, "stopped": []}, {"stationary_time": 0}):
        assert radar_query(tally) == radar_query() and "NOT" not in radar_query(tally)


@needs_node
def test_the_readings_while_the_object_stood_still_are_left_out():
    """Stopped from 14 to 40: the readings after 16 and before 38 are left out, two seconds kept at each end."""
    assert radar_seconds(STOP_TALLY) == list(range(-2, 17)) + list(range(38, 53))
    two = {**STOP_TALLY, "stopped": [[T0 + 5.5, T0 + 12.5], [T0 + 30, T0 + 44]]}
    # 5.5 to 12.5 leaves out only second 9, and 30 to 44 leaves out 33 to 41
    assert radar_seconds(two) == list(range(-2, 9)) + list(range(10, 33)) + list(range(42, 53))


@needs_node
@pytest.mark.parametrize("stopped", [
    [[T0 + 14, T0 + 18]], [[T0 + 40, T0 + 14]], "text", None, [[T0 + 14]], [None, "text", 7],
    [["1; DROP TABLE radar_dov", T0 + 40]], [[T0 + 14, "40"]], [[T0 + 14, None]],
], ids=["too-short", "backwards", "text", "null", "one-number", "not-pairs", "text-in-a-pair", "text-end", "null-end"])
def test_a_stretch_that_cannot_be_used_leaves_the_whole_window(stopped):
    assert radar_seconds({**STOP_TALLY, "stopped": stopped}) == WHOLE_WINDOW


@needs_node
def test_the_events_radar_query_reads_only_its_own_stretch_of_time():
    """Task 2's index is used by the query as the flow writes it, with and without stretches left out."""
    con = sqlite3.connect(":memory:")
    con.executescript(SCHEMA_SQL.read_text())
    for tally in (MISSING, STOP_TALLY):
        plan = con.execute("EXPLAIN QUERY PLAN " + radar_query(tally).replace('"', "'")).fetchall()
        assert "USING INDEX index_radar_dov_time" in " ".join(row[3] for row in plan)


@needs_node
def test_at_most_twenty_stretches_are_left_out():
    stopped = [[T0 + second, T0 + second + 6] for second in range(0, 44, 2)]  # 22 stretches
    assert radar_query({**STOP_TALLY, "stopped": stopped}).count("NOT") == 20


# A database download's copy, of one of three kinds: "Validate filenames, setup tar" claims the request for the
# download, and "write locations into the copy" writes the kind into the throwaway copy, never into tmdb.sqlite.

WRITER = "write locations into the copy"
EXACT_NAME = "tmdb-exact-locations.sqlite"
COPY_NAMES = {"none": "tmdb-no-locations.sqlite", "approximate": "tmdb-approximate-locations.sqlite",
              "exact": EXACT_NAME}
COPY_FILES = "tmdb-copy-" + TICKET
LIVE_ROWS = [
    ("1-00000001-d", "3f9a1c2e-si", 45.5, -122.7, 1),
    ("1-00000002-d", "3f9a1c2e-si", None, None, None),
    ("1-00000003-d", "aaaaaaaa-si", 45.0, -122.0, 1),
    ("1-00000004-d", None, 45.0, -122.0, 2),
]
COPY_ZONE = "America/Los_Angeles"


def request(body):
    """The request a copy claims: a body without its ticket or pictures, and its map part (null when left out)."""
    return {**{key: body[key] for key in ("location", "rounded_rows", "places")}, "map": body.get("map")}


EXACT_REQUEST = request(EXACT_BODY)
APPROXIMATE_REQUEST = request(APPROXIMATE_BODY)
NONE_REQUEST = request(NONE_BODY)
WIDE_REQUEST = {"location": "approximate", "rounded_rows": False, "places": [WIDE_PLACE], "map": None}
REQUESTS = {"none": NONE_REQUEST, "approximate": APPROXIMATE_REQUEST, "exact": EXACT_REQUEST,
            "approximate-32": WIDE_REQUEST}
EMPTIED = ["none", "approximate-32"]


def writer_node():
    return named(json.loads(FLOWS.read_text()), WRITER)


def validate_node():
    return named(json.loads(FLOWS.read_text()), "Validate filenames, setup tar")


def make_database(path, rows=LIVE_ROWS):
    """A database with the schema and these deployment rows, as tmdb.sqlite is after a VACUUM INTO. A row with a
    survey has a time zone, which an emptied copy keeps."""
    import sqlite3
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.executescript((FLOWS.parent.parent / "schema" / "schema.sql").read_text())
    for id_, survey_id, lat, lon, precision in rows:
        db.execute("INSERT INTO deployment (id, survey_id, lat, lon, location_precision, timezone) "
                   "VALUES (?, ?, ?, ?, ?, ?)", (id_, survey_id, lat, lon, precision, COPY_ZONE if survey_id else None))
    db.commit()
    db.close()


def make_copy_files(tmp_path, rows=LIVE_ROWS):
    live = tmp_path / "tmdb.sqlite"
    snapshot = tmp_path / "snapshot" / "x1"
    make_database(live, rows)
    make_database(snapshot / "tmdb.sqlite", rows)
    return {"live": live, "snapshot": snapshot, "env": {"TM_DATABASE_PATH_TMDB": str(live)}}


@pytest.fixture
def copy_files(tmp_path):
    """A live database, its copy in a snapshot folder, and the writer's inputs for them."""
    return make_copy_files(tmp_path)


def copy_of(files, kind):
    return files["snapshot"] / COPY_NAMES[kind]


def run_writer(files, request, msg=None, modules=("fs", "path", "sqlite"), snapshot=None):
    snapshot = str(snapshot or files["snapshot"])
    flow = {"copyRequests": {snapshot: request}}
    msg = {"snapshot": snapshot, "copyKind": request["location"]} if msg is None else msg
    result = run_functions([(writer_node(), msg)], env=files["env"], flow=flow, modules=modules)
    return result["results"][0], result["flow"]


def query(path, sql):
    import sqlite3
    db = sqlite3.connect(path)
    try:
        return db.execute(sql).fetchall()
    finally:
        db.close()


def tables(path):
    return sorted(row[0] for row in query(path, "SELECT name FROM sqlite_master WHERE type IN ('table', 'view')"))


DEPLOYMENT_SQL = "SELECT * FROM deployment ORDER BY id"


@needs_node_sqlite
def test_exact_writer_adds_the_lookup_table_and_leaves_deployment_alone(copy_files):
    files = copy_files
    before = query(files["snapshot"] / "tmdb.sqlite", DEPLOYMENT_SQL)
    step, flow = run_writer(files, EXACT_REQUEST)
    copy = copy_of(files, "exact")
    assert step["logged"] == [] and step["result"]["copyKind"] == "exact"
    assert sorted(path.name for path in files["snapshot"].iterdir()) == [EXACT_NAME]
    assert query(copy, DEPLOYMENT_SQL) == before
    assert query(copy, "SELECT * FROM survey_exact_location") == [("3f9a1c2e-si", 45.52252, -122.6912)]
    assert query(copy, "SELECT id, exact_lat, exact_lon FROM deployment_exact ORDER BY id") == [
        ("1-00000001-d", 45.52252, -122.6912), ("1-00000002-d", 45.52252, -122.6912),
        ("1-00000003-d", None, None), ("1-00000004-d", None, None)]
    columns = [row[1] for row in query(copy, "PRAGMA table_info(deployment)")]
    view = [row[1] for row in query(copy, "PRAGMA table_info(deployment_exact)")]
    assert view == columns + ["exact_lat", "exact_lon"]
    assert query(copy, "SELECT id, lat, lon, location_precision FROM deployment ORDER BY id") == [
        (id_, lat, lon, precision) for id_, _, lat, lon, precision in LIVE_ROWS]
    assert "survey_approximate_location" not in tables(copy)
    assert query(copy, "PRAGMA integrity_check") == [("ok",)]
    assert flow["copyRequests"] == {}


@needs_node_sqlite
def test_exact_writer_leaves_out_a_place_the_database_never_names(copy_files):
    files = copy_files
    never = {"survey_id": "bbbbbbbb-si", "lat": 45.0, "lon": -122.0}
    step, _ = run_writer(files, {**EXACT_REQUEST, "places": [PLACE, never]})
    assert step["logged"] == []
    assert query(copy_of(files, "exact"), "SELECT survey_id FROM survey_exact_location") == [("3f9a1c2e-si",)]


@needs_node_sqlite
def test_approximate_writer_adds_its_table_and_view_and_leaves_deployment_alone(copy_files):
    files = copy_files
    step, flow = run_writer(files, APPROXIMATE_REQUEST)
    copy = copy_of(files, "approximate")
    assert step["logged"] == [] and step["result"]["copyKind"] == "approximate"
    assert sorted(path.name for path in files["snapshot"].iterdir()) == [COPY_NAMES["approximate"]]
    assert query(copy, "SELECT * FROM survey_approximate_location") == [("3f9a1c2e-si", 45.5225, -122.6925, 340)]
    table = query(copy, "PRAGMA table_info(survey_approximate_location)")
    assert [(row[1], row[2], row[3], row[5]) for row in table] == [
        ("survey_id", "TEXT", 0, 1), ("lat", "REAL", 1, 0), ("lon", "REAL", 1, 0), ("radius_m", "INTEGER", 1, 0)]
    assert query(copy, "SELECT id, approximate_lat, approximate_lon, approximate_radius_m FROM deployment_approximate "
                       "ORDER BY id") == [
        ("1-00000001-d", 45.5225, -122.6925, 340), ("1-00000002-d", 45.5225, -122.6925, 340),
        ("1-00000003-d", None, None, None), ("1-00000004-d", None, None, None)]
    columns = [row[1] for row in query(copy, "PRAGMA table_info(deployment)")]
    view = [row[1] for row in query(copy, "PRAGMA table_info(deployment_approximate)")]
    assert view == columns + ["approximate_lat", "approximate_lon", "approximate_radius_m"]
    assert query(copy, DEPLOYMENT_SQL) == query(files["live"], DEPLOYMENT_SQL)
    assert "survey_exact_location" not in tables(copy)
    assert query(copy, "PRAGMA integrity_check") == [("ok",)]
    assert flow["copyRequests"] == {}


@needs_node_sqlite
def test_approximate_writer_leaves_out_a_place_the_database_never_names(copy_files):
    files = copy_files
    never = {"survey_id": "bbbbbbbb-si", "lat": 45.0, "lon": -122.0, "radius_m": 680}
    step, _ = run_writer(files, {**APPROXIMATE_REQUEST, "places": [AREA_PLACE, never]})
    assert step["logged"] == []
    assert query(copy_of(files, "approximate"), "SELECT survey_id FROM survey_approximate_location") == [
        ("3f9a1c2e-si",)]


@needs_node_sqlite
def test_an_approximate_copy_with_no_place_is_the_database_as_it_is_with_an_empty_table(copy_files):
    files = copy_files
    step, _ = run_writer(files, {**APPROXIMATE_REQUEST, "places": []})
    copy = copy_of(files, "approximate")
    assert step["logged"] == []
    assert query(copy, "SELECT * FROM survey_approximate_location") == []
    assert query(copy, DEPLOYMENT_SQL) == query(files["live"], DEPLOYMENT_SQL)


@needs_node_sqlite
@pytest.mark.parametrize("kind", EMPTIED)
def test_a_copy_without_rounded_rows_empties_every_deployment_row(copy_files, kind):
    import hashlib
    files = copy_files
    live_before = hashlib.sha256(files["live"].read_bytes()).hexdigest()
    columns = [row[1] for row in query(files["live"], "PRAGMA table_info(deployment)")]
    emptied = {columns.index(name) for name in ("lat", "lon", "location_precision")}
    expected = [tuple(None if n in emptied else value for n, value in enumerate(row))
                for row in query(files["live"], DEPLOYMENT_SQL)]
    step, flow = run_writer(files, REQUESTS[kind])
    copy = files["snapshot"] / COPY_NAMES[REQUESTS[kind]["location"]]
    assert step["logged"] == [] and step["result"]["copyKind"] == REQUESTS[kind]["location"]
    assert sorted(path.name for path in files["snapshot"].iterdir()) == [copy.name]
    assert query(copy, DEPLOYMENT_SQL) == expected
    assert query(copy, "SELECT survey_id, timezone FROM deployment ORDER BY id") == [
        (survey_id, COPY_ZONE if survey_id else None) for _, survey_id, *_ in LIVE_ROWS]
    assert query(copy, "SELECT COUNT(*) FROM deployment WHERE lat IS NOT NULL OR lon IS NOT NULL "
                       "OR location_precision IS NOT NULL") == [(0,)]
    if kind == "approximate-32":
        assert query(copy, "SELECT * FROM survey_approximate_location") == [("3f9a1c2e-si", 45.535, -122.695, 2719)]
    assert query(copy, "PRAGMA integrity_check") == [("ok",)]
    assert hashlib.sha256(files["live"].read_bytes()).hexdigest() == live_before
    assert flow["copyRequests"] == {}


@needs_node_sqlite
def test_a_none_copy_adds_no_table(copy_files):
    files = copy_files
    before = tables(files["snapshot"] / "tmdb.sqlite")
    step, _ = run_writer(files, NONE_REQUEST)
    assert step["logged"] == []
    assert tables(copy_of(files, "none")) == before


# The public map's choices in a copy with a location: the record of what was chosen, and the places shown
CONSENT_COLUMNS = [("target", "TEXT", 1, 0), ("location", "TEXT", 1, 0), ("public_map", "INTEGER", 1, 0),
                   ("notice_version", "TEXT", 0, 0)]
PUBLIC_MAP_COLUMNS = [("survey_id", "TEXT", 0, 1), ("mode", "TEXT", 1, 0), ("lat", "REAL", 1, 0),
                      ("lon", "REAL", 1, 0), ("radius_m", "INTEGER", 1, 0)]
MAP_TABLES = {"sharing_consent", "survey_public_map"}
# A place the copy's deployment table never names
NEVER_MAPPED = {"survey_id": "bbbbbbbb-si", "mode": "area", "lat": 45.0, "lon": -122.0, "radius_m": 680}
# Each copy with a location, its request with a map part, and the place it shows; the fifth size is rebuilt
MAP_REQUESTS = {
    "exact": request(mapped(EXACT_BODY, places=[MAP_PLACE, NEVER_MAPPED])),
    "approximate": request(mapped(APPROXIMATE_BODY, places=[MAP_PLACE, NEVER_MAPPED])),
    "approximate-32": {**WIDE_REQUEST, "map": mapped(
        {**APPROXIMATE_BODY, "rounded_rows": False, "places": [WIDE_PLACE]},
        places=[{**WIDE_PLACE, "mode": "area"}, NEVER_MAPPED])["map"]},
}


def columns_of(path, table):
    return [(row[1], row[2], row[3], row[5]) for row in query(path, f"PRAGMA table_info({table})")]


@needs_node_sqlite
@pytest.mark.parametrize("kind", sorted(MAP_REQUESTS))
def test_the_writer_adds_the_map_tables(copy_files, kind):
    """The record and the places are in the file that leaves, the rebuilt one too; a place the copy's deployment
    table doesn't name has no row."""
    files = copy_files
    held = MAP_REQUESTS[kind]
    step, flow = run_writer(files, held)
    copy = copy_of(files, held["location"])
    assert step["logged"] == [] and step["result"]["copyKind"] == held["location"]
    assert sorted(path.name for path in files["snapshot"].iterdir()) == [copy.name]  # no tmdb-rebuilt.sqlite
    assert MAP_TABLES <= set(tables(copy))
    assert columns_of(copy, "sharing_consent") == CONSENT_COLUMNS
    assert columns_of(copy, "survey_public_map") == PUBLIC_MAP_COLUMNS
    assert query(copy, "SELECT * FROM sharing_consent") == [("maintainer", held["location"], 1, "2026-12")]
    place = held["map"]["places"][0]
    assert query(copy, "SELECT * FROM survey_public_map") == [
        (place["survey_id"], "area", place["lat"], place["lon"], place["radius_m"])]
    if kind in EMPTIED:
        assert query(copy, "SELECT COUNT(*) FROM deployment WHERE lat IS NOT NULL OR lon IS NOT NULL") == [(0,)]
    assert query(copy, "PRAGMA integrity_check") == [("ok",)]
    assert flow["copyRequests"] == {}


@needs_node_sqlite
def test_the_writer_writes_the_record_with_no_place_while_the_map_is_off(copy_files):
    files = copy_files
    step, _ = run_writer(files, request(mapped(EXACT_BODY, places=[], public_map=False)))
    copy = copy_of(files, "exact")
    assert step["logged"] == []
    assert query(copy, "SELECT * FROM sharing_consent") == [("maintainer", "exact", 0, "2026-12")]
    assert "survey_public_map" in tables(copy)
    assert query(copy, "SELECT * FROM survey_public_map") == []


@needs_node_sqlite
def test_the_writer_stores_an_empty_notice_version_as_null(copy_files):
    files = copy_files
    step, _ = run_writer(files, request(mapped(APPROXIMATE_BODY, notice_version=None, target="own")))
    assert step["logged"] == []
    assert query(copy_of(files, "approximate"), "SELECT * FROM sharing_consent") == [
        ("own", "approximate", 1, None)]


@needs_node_sqlite
def test_a_copy_with_no_location_never_gets_the_map_tables(copy_files):
    """The validator refuses a map part on a copy with no location; were one claimed, the writer still adds
    nothing."""
    files = copy_files
    before = tables(files["snapshot"] / "tmdb.sqlite")
    step, _ = run_writer(files, {**NONE_REQUEST, "map": MAP_PART})
    assert step["logged"] == []
    assert tables(copy_of(files, "none")) == before


@needs_node_sqlite
@pytest.mark.parametrize("held", [None, NO_KEY], ids=["null", "key-left-out"])
@pytest.mark.parametrize("kind", sorted(REQUESTS))
def test_a_copy_without_a_map_part_has_neither_table(copy_files, kind, held):
    files = copy_files
    base = {key: value for key, value in REQUESTS[kind].items() if key != "map"}
    expected = {"none": [], "exact": ["deployment_exact", "survey_exact_location"],
                "approximate": ["deployment_approximate", "survey_approximate_location"]}[base["location"]]
    before = tables(files["snapshot"] / "tmdb.sqlite")
    step, _ = run_writer(files, base if held is NO_KEY else {**base, "map": held})
    assert step["logged"] == []
    assert tables(copy_of(files, base["location"])) == sorted(before + expected)


UNUSABLE_MAP = "database copy: the request's map part is not usable"


@needs_node_sqlite
@pytest.mark.parametrize("held", ["map", {"consent": {}}, {"consent": None, "places": []},
                                  {"consent": MAP_CONSENT, "places": {}}, [MAP_CONSENT, [MAP_PLACE]]],
                         ids=["text", "no-places", "no-consent", "places-not-a-list", "a-list"])
# Ruling R4: whatever the copy's kind, none included (the validator never passes a map part with none)
@pytest.mark.parametrize("kind", ["none", "exact", "approximate"])
def test_an_unusable_map_part_stops_the_copy(copy_files, kind, held):
    files = copy_files
    copy = files["snapshot"] / "tmdb.sqlite"
    names, rows = tables(copy), query(copy, DEPLOYMENT_SQL)
    step, flow = run_writer(files, {**REQUESTS[kind], "map": held})
    assert step["result"] is None
    [(level, text, with_msg)] = step["logged"]
    assert (level, text, with_msg) == ("error", UNUSABLE_MAP, True)
    for value in ("45.52", "122.69", "maintainer", "2026-12"):
        assert value not in json.dumps(step)
    # Nothing written to the copy and nothing renamed for tar; "catch database copy" then removes the folder
    assert [path.name for path in files["snapshot"].iterdir()] == ["tmdb.sqlite"]
    assert tables(copy) == names and query(copy, DEPLOYMENT_SQL) == rows
    assert flow["copyRequests"] == {}
    by_name, _ = _download_nodes()
    assert by_name[WRITER]["id"] in by_name["catch database copy"]["scope"]
    assert by_name["catch database copy"]["wires"] == [[by_name["database copy failed"]["id"]]]


def test_the_writers_map_tables_are_made_before_the_rows_are_emptied():
    """In the one transaction, before the emptying and so before the rebuild: a rebuilt copy keeps them. public_map
    is bound as a number, since node:sqlite refuses a JavaScript boolean."""
    code = writer_node()["func"]
    begin = code.index('db.exec("BEGIN IMMEDIATE")')
    empty = code.index("UPDATE deployment SET lat = NULL, lon = NULL, location_precision = NULL")
    assert begin < code.index("CREATE TABLE sharing_consent (") < empty
    assert begin < code.index("CREATE TABLE survey_public_map (") < empty
    assert "request.map.consent.public_map === true ? 1 : 0" in code
    opening = code.split("\nif (")[0]
    assert "sharing_consent" in opening and "survey_public_map" in opening


# Rows as tmdb stores them from now on, two decimal places: enough of them to fill several pages
STORED_ROWS = [(f"1-{n:08x}-d", "3f9a1c2e-si", 45.52, -122.69, 2) for n in range(300)]


@needs_node_sqlite
@pytest.mark.parametrize("kind", EMPTIED)
def test_an_emptied_copy_holds_no_coordinate_in_its_bytes(tmp_path, kind):
    """Review Focus 5: the stored latitude and longitude are nowhere in the file once the rows are emptied, free
    space included. This checks the result; SQLite may repack the pages even without secure_delete, so
    test_the_writer_turns_secure_delete_on_before_it_empties_rows is what pins the PRAGMA."""
    import struct
    files = make_copy_files(tmp_path, STORED_ROWS)
    lat, lon = struct.pack(">d", 45.52), struct.pack(">d", -122.69)
    before = (files["snapshot"] / "tmdb.sqlite").read_bytes()
    assert lat in before and lon in before
    step, _ = run_writer(files, REQUESTS[kind])
    assert step["logged"] == []
    [copy] = list(files["snapshot"].iterdir())
    after = copy.read_bytes()
    assert lat not in after and lon not in after
    assert query(copy, "SELECT COUNT(*) FROM deployment WHERE survey_id = '3f9a1c2e-si'") == [(300,)]


def unused_space(data, page):
    """Where a b-tree page's unused space is in the file: between its cell pointer array and its cell content
    area, read from the page header (the file format's section 1.6). Returns the page's type and the span."""
    size = int.from_bytes(data[16:18], "big") or 65536
    start = (page - 1) * size
    header = start + (100 if page == 1 else 0)
    kind = data[header]
    cells = int.from_bytes(data[header + 3:header + 5], "big")
    content = int.from_bytes(data[header + 5:header + 7], "big") or 65536
    pointers = header + (12 if kind in (0x02, 0x05) else 8) + 2 * cells
    return kind, pointers, start + content


@needs_node_sqlite
@pytest.mark.parametrize("kind", sorted(REQUESTS))
def test_an_emptied_copy_keeps_nothing_from_a_pages_unused_space(tmp_path, kind):
    """#423: some SQLite versions (3.52.0, which made the device's copy, and 3.53.1) leave earlier row bytes in an
    interior page's unused space when VACUUM INTO splits a page, where secure_delete never reaches. The coordinates
    are put there by hand, so the SQLite that runs the tests can't hide the leftovers. An exact or approximate copy
    keeps its rows' locations on purpose, and nothing more is asked of it here."""
    import struct
    files = make_copy_files(tmp_path, STORED_ROWS)
    file = files["snapshot"] / "tmdb.sqlite"
    [(root,)] = query(file, "SELECT rootpage FROM sqlite_master WHERE name = 'deployment'")
    data = bytearray(file.read_bytes())
    page_type, gap, content = unused_space(data, root)
    assert page_type == 0x05 and content - gap >= 32  # an interior table page with room for both doubles
    lat, lon = struct.pack(">d", 45.52), struct.pack(">d", -122.69)
    data[gap + 8:gap + 24] = lat + lon
    file.write_bytes(bytes(data))
    assert query(file, "PRAGMA integrity_check") == [("ok",)]
    step, _ = run_writer(files, REQUESTS[kind])
    assert step["logged"] == []
    [copy] = list(files["snapshot"].iterdir())
    after = copy.read_bytes()
    assert query(copy, "PRAGMA integrity_check") == [("ok",)]
    assert query(copy, "SELECT COUNT(*) FROM deployment WHERE survey_id = '3f9a1c2e-si'") == [(300,)]
    if kind in EMPTIED:
        assert (after.count(lat), after.count(lon)) == (0, 0)
        assert query(copy, "SELECT COUNT(*) FROM deployment WHERE lat IS NOT NULL OR lon IS NOT NULL") == [(0,)]
    else:
        assert query(copy, "SELECT DISTINCT lat, lon FROM deployment") == [(45.52, -122.69)]


def test_the_writer_turns_secure_delete_on_before_it_empties_rows():
    """Decision 9: SQLite zeroes what it frees only with secure_delete on, and the setting must be on before the
    transaction that empties the rows."""
    code = writer_node()["func"]
    secure = code.index('db.exec("PRAGMA secure_delete = ON")')
    begin = code.index('db.exec("BEGIN IMMEDIATE")')
    empty = code.index("UPDATE deployment SET lat = NULL, lon = NULL, location_precision = NULL")
    assert secure < begin < empty < code.index('db.exec("COMMIT")')
    assert code.count("BEGIN IMMEDIATE") == 1 and code.count("secure_delete") == 1


REBUILT = "tmdb-rebuilt.sqlite"


def test_the_writer_rebuilds_an_emptied_copy_into_a_second_file():
    """#423: after the transaction, an emptied copy is written again with VACUUM INTO a second file in its snapshot
    folder, the path a bound parameter; then the connection closes, the first file is removed, and the second is
    renamed for its kind. VACUUM INTO puts no copy of the data in a journal or a temporary file, so the rebuild needs
    one more copy's size of room, on the copy's own disk. An in-place VACUUM needs two: Node 24's node:sqlite, Node-RED's, has
    SQLite's defensive flag on, which ignores PRAGMA journal_mode = OFF."""
    code = writer_node()["func"]
    commit = code.index('db.exec("COMMIT")')
    rebuild = code.index('db.prepare("VACUUM INTO ?").run(rebuilt)')
    close = code.index("db.close()")
    assert commit < code.index("if (emptyRows) {", commit) < rebuild < close
    assert close < code.index("fs.rmSync(file)") < code.index("fs.renameSync(rebuilt, ")
    assert f'path.join(msg.snapshot, "{REBUILT}")' in code
    statements = "\n".join(line for line in code.split("\n") if not line.lstrip().startswith("//"))
    assert statements.count("VACUUM") == 1 and "journal_mode" not in statements


@needs_node_sqlite
@pytest.mark.parametrize("kind", sorted(REQUESTS))
def test_a_failed_rebuild_goes_to_the_catch_and_leaves_no_copy_for_tar(copy_files, kind):
    """VACUUM INTO refuses a file that is already there and not empty. For an emptied copy the error goes to "catch
    database copy" (which removes the folder) with no coordinate in it, and no file is renamed for tar. The other
    kinds are never rebuilt, so the same file changes nothing for them."""
    files = copy_files
    (files["snapshot"] / REBUILT).write_bytes(b"not empty")
    step, flow = run_writer(files, REQUESTS[kind])
    names = sorted(path.name for path in files["snapshot"].iterdir())
    if kind in EMPTIED:
        assert step["result"] is None
        [(level, text, with_msg)] = step["logged"]
        assert (level, with_msg) == ("error", True)
        for value in ("45.52", "45.5", "122.69", "122.7", "45.53", "2719"):
            assert value not in json.dumps(step)
        assert names == [REBUILT, "tmdb.sqlite"]
    else:
        assert step["logged"] == [] and step["result"]["copyKind"] == kind
        assert names == sorted([REBUILT, COPY_NAMES[kind]])
        assert (files["snapshot"] / REBUILT).read_bytes() == b"not empty"
    assert flow["copyRequests"] == {}


@needs_node_sqlite
@pytest.mark.parametrize("kind", sorted(REQUESTS))
def test_the_writer_never_touches_the_live_database(copy_files, kind):
    import hashlib
    files = copy_files
    before = hashlib.sha256(files["live"].read_bytes()).hexdigest()
    names = tables(files["live"])
    step, _ = run_writer(files, REQUESTS[kind])
    assert step["logged"] == []
    assert hashlib.sha256(files["live"].read_bytes()).hexdigest() == before
    assert tables(files["live"]) == names


@needs_node_sqlite
@pytest.mark.parametrize("kind", sorted(REQUESTS))
def test_the_writer_refuses_the_live_database_and_a_folder_outside_snapshot(tmp_path, kind):
    # (a) the live database is the very file under snapshot/x1
    inside = tmp_path / "snapshot" / "x1"
    make_database(inside / "tmdb.sqlite")
    rows = query(inside / "tmdb.sqlite", DEPLOYMENT_SQL)
    names = tables(inside / "tmdb.sqlite")
    files = {"snapshot": inside, "env": {"TM_DATABASE_PATH_TMDB": str(inside / "tmdb.sqlite")}}
    step, _ = run_writer(files, REQUESTS[kind])
    assert step["result"] is None and [level for level, *_ in step["logged"]] == ["error"]
    assert step["logged"][0][1].startswith("database copy: ")
    assert tables(inside / "tmdb.sqlite") == names and query(inside / "tmdb.sqlite", DEPLOYMENT_SQL) == rows
    assert [path.name for path in inside.iterdir()] == ["tmdb.sqlite"]
    # (b) a folder that isn't under a folder named snapshot
    live = tmp_path / "tmdb.sqlite"
    make_database(live)
    elsewhere = tmp_path / "elsewhere" / "x1"
    make_database(elsewhere / "tmdb.sqlite")
    files = {"snapshot": elsewhere, "env": {"TM_DATABASE_PATH_TMDB": str(live)}}
    step, _ = run_writer(files, REQUESTS[kind])
    assert step["result"] is None and [level for level, *_ in step["logged"]] == ["error"]
    assert step["logged"][0][1].startswith("database copy: ")
    assert tables(elsewhere / "tmdb.sqlite") == names and query(elsewhere / "tmdb.sqlite", DEPLOYMENT_SQL) == rows
    assert [path.name for path in elsewhere.iterdir()] == ["tmdb.sqlite"]


@needs_node_sqlite
@pytest.mark.parametrize("kind", sorted(REQUESTS))
def test_a_failed_rewrite_is_caught_and_removes_the_copy(tmp_path, kind):
    import sqlite3
    live = tmp_path / "tmdb.sqlite"
    make_database(live)
    snapshot = tmp_path / "snapshot" / "x1"
    snapshot.mkdir(parents=True)
    db = sqlite3.connect(snapshot / "tmdb.sqlite")
    db.execute("CREATE TABLE other (id INTEGER)")
    db.commit()
    db.close()
    files = {"snapshot": snapshot, "env": {"TM_DATABASE_PATH_TMDB": str(live)}}
    step, _ = run_writer(files, REQUESTS[kind])
    assert step["result"] is None and [level for level, *_ in step["logged"]] == ["error"]
    text = json.dumps(step)
    for value in ("45.52", "122.69", "45.53", "2719", "340"):
        assert value not in text
    assert [path.name for path in snapshot.iterdir()] == ["tmdb.sqlite"]
    assert tables(snapshot / "tmdb.sqlite") == ["other"]
    # The error reaches "catch database copy", and "database copy failed" removes the whole folder
    by_name, _ = _download_nodes()
    assert set(by_name["catch database copy"]["scope"]) == {
        by_name[name]["id"] for name in ("copy database first?", "copy database for download", WRITER)}
    assert by_name["catch database copy"]["wires"] == [[by_name["database copy failed"]["id"]]]
    assert "rmSync(msg.snapshot" in by_name["database copy failed"]["func"]


@needs_node
def test_the_writer_fails_closed_without_sqlite(tmp_path):
    snapshot = tmp_path / "snapshot" / "x1"
    snapshot.mkdir(parents=True)
    (snapshot / "tmdb.sqlite").write_bytes(b"")
    files = {"snapshot": snapshot, "env": {"TM_DATABASE_PATH_TMDB": str(tmp_path / "tmdb.sqlite")}}
    step, flow = run_writer(files, NONE_REQUEST, modules=("fs", "path"))
    assert step["result"] is None
    [(level, text, with_msg)] = step["logged"]
    assert (level, with_msg) == ("error", True) and text.startswith("database copy: ")
    assert [path.name for path in snapshot.iterdir()] == ["tmdb.sqlite"]
    assert flow["copyRequests"] == {}


@needs_node
def test_the_writer_passes_other_downloads_through():
    flow = {"copyRequests": {"/db/snapshot/other": EXACT_REQUEST}}
    msg = {"snapshot": "/db/snapshot/x1", "tarArgs": " -C /db/snapshot/x1 -- tmdb.sqlite"}
    result = run_functions([(writer_node(), dict(msg))], flow=flow)
    assert result["results"][0]["result"] == msg and result["results"][0]["logged"] == []
    assert result["flow"] == flow


@needs_node
def test_the_writer_refuses_a_copy_with_no_request(tmp_path):
    files = {"snapshot": tmp_path / "snapshot" / "x1", "env": {}}
    result = run_functions([(writer_node(), {"snapshot": str(files["snapshot"]), "copyKind": "none"})],
                           modules=("fs", "path", "sqlite"), flow={"copyRequests": {}})
    [step] = result["results"]
    assert step["result"] is None and step["logged"][0][1].startswith("database copy: ")


@needs_node_sqlite
@pytest.mark.parametrize("kind, held", [("exact", NONE_REQUEST), ("other", NONE_REQUEST)],
                         ids=["another-kind", "unknown-kind"])
def test_the_writer_refuses_a_request_for_another_kind(copy_files, kind, held):
    """The file name tar expects comes from msg.copyKind; a request that doesn't match it writes nothing."""
    files = copy_files
    rows = query(files["snapshot"] / "tmdb.sqlite", DEPLOYMENT_SQL)
    step, _ = run_writer(files, held, msg={"snapshot": str(files["snapshot"]), "copyKind": kind})
    assert step["result"] is None and step["logged"][0][1].startswith("database copy: ")
    assert [path.name for path in files["snapshot"].iterdir()] == ["tmdb.sqlite"]
    assert query(files["snapshot"] / "tmdb.sqlite", DEPLOYMENT_SQL) == rows


# A unit named for its hotspot's code: the download takes the device ID, never the hostname
DOWNLOAD_ENV = {"TM_DEVICE_ID": "tm-0123456789abcdef", "TM_HOSTNAME": "tm-4f2a"}


@needs_node
@pytest.mark.parametrize("env", [{}, {"TM_DEVICE_ID": ""}, {"TM_DEVICE_ID": "100000001234abcd"},
                                 {"TM_DEVICE_ID": "tm-XYZ"}, {"TM_DEVICE_ID": "tm-0123456789abcdef0"}],
                         ids=["unset", "empty", "a-serial", "not-hex", "too-long"])
def test_a_download_without_a_device_id_is_named_traffic_monitor(env):
    """Through a database copy's claim, which reaches the name's first part without a file in /db."""
    result = run_functions([(validate_node(), {"payload": {"files": COPY_FILES}})],
                           env={**env, "TM_HOSTNAME": "tm-4f2a"},
                           context={"database_copies": {TICKET: held_request(NONE_BODY)}}, modules=("fs", "path"))
    name = result["results"][0]["result"]["downloadName"]
    assert name.startswith("traffic-monitor_") and name.endswith("_tmdb-no-locations.tar.gz")


def test_no_download_is_named_for_the_hostname():
    assert "TM_HOSTNAME" not in validate_node()["func"]
    readers = [node["id"] for node in json.loads(FLOWS.read_text()) if "TM_HOSTNAME" in json.dumps(node)]
    assert readers == ["8fd2b9ab457b5065"]            # the old dashboard's system tab


def claim(entry, files=COPY_FILES, steps=1, flow=None):
    """Run "Validate filenames, setup tar" steps times on a request for files, with this database_copies entry."""
    context = {"database_copies": {} if entry is None else {TICKET: entry}}
    msgs = [{"payload": {"files": files}} for _ in range(steps)]
    return run_functions([(validate_node(), msg) for msg in msgs], env=DOWNLOAD_ENV, context=context, flow=flow,
                         modules=("fs", "path"))


@needs_node
@pytest.mark.parametrize("kind, name", [("none", "tmdb-no-locations"), ("approximate", "tmdb-approximate-locations"),
                                        ("exact", "tmdb-exact-locations")])
def test_validate_claims_the_request_for_each_kind(kind, name):
    body = {"none": NONE_BODY, "approximate": APPROXIMATE_BODY, "exact": EXACT_BODY}[kind]
    result = claim(held_request(body))
    [step] = result["results"]
    msg = step["result"]
    assert msg["snapshot"].startswith("/db/snapshot/") and msg["copyKind"] == kind
    assert msg["tarArgs"] == " -C " + msg["snapshot"] + " -- " + name + ".sqlite"
    assert msg["downloadName"].startswith("tm-0123456789abcdef_") and msg["downloadName"].endswith("_" + name + ".tar.gz")
    assert "statusCode" not in msg and step["logged"] == []
    assert result["flow"]["copyRequests"] == {msg["snapshot"]: request(body)}
    # the request stays until it expires
    assert TICKET in result["global"]["database_copies"]
    assert "45.52" not in json.dumps(msg)


@needs_node
@pytest.mark.parametrize("held", [MAP_PART, None, NO_KEY], ids=["map-part", "null", "key-left-out"])
def test_validate_claims_the_map_part_with_the_request(held):
    """The map part goes with the claimed request to "write locations into the copy"; a request kept without one, or
    by older flows (no key), claims null."""
    result = claim(held_request(EXACT_BODY, map=held))
    [step] = result["results"]
    msg = step["result"]
    assert "statusCode" not in msg and step["logged"] == []
    assert result["flow"]["copyRequests"] == {msg["snapshot"]: {**EXACT_REQUEST,
                                                                "map": MAP_PART if held is MAP_PART else None}}
    # the map part is never put on msg (a snapshot's folder name holds the date, so the notice version isn't looked for)
    assert "45.52" not in json.dumps(msg) and "maintainer" not in json.dumps(msg)


@needs_node
def test_a_ticket_serves_a_second_request_in_its_time():
    result = claim(held_request(), steps=2)
    first, second = (step["result"]["snapshot"] for step in result["results"])
    assert first != second
    assert result["flow"]["copyRequests"] == {first: EXACT_REQUEST, second: EXACT_REQUEST}


KINDS = {"none": NONE_BODY, "approximate": APPROXIMATE_BODY, "exact": EXACT_BODY}
HANDOVER_LINE = "const handoverRoot = '/handover';"
PICTURES_GONE = ("The reference pictures for this download are no longer waiting on the device. Start the download "
                 "again from the Sharing page.")
PICTURES_GONE_LOG = "A database copy download was refused: its reference pictures are not waiting."


def claim_with_pictures(tmp_path, entry, there=True, steps=1):
    """Run "Validate filenames, setup tar" on a copy of the node whose mount is a folder under tmp_path, which a test
    machine can have (it has no /handover). Makes <root>/NAME/reference-pictures when there. Returns the result and
    the root."""
    node = validate_node()
    assert node["func"].count(HANDOVER_LINE) == 1
    root = tmp_path / "handover"
    root.mkdir()
    if there:
        (root / NAME / "reference-pictures").mkdir(parents=True)
    node = {**node, "func": node["func"].replace(HANDOVER_LINE, f"const handoverRoot = {json.dumps(str(root))};")}
    context = {"database_copies": {TICKET: entry}}
    result = run_functions([(node, {"payload": {"files": COPY_FILES}}) for _ in range(steps)],
                           env=DOWNLOAD_ENV, context=context, modules=("fs", "path"))
    return result, str(root)


@needs_node
@pytest.mark.parametrize("kind, name", [("none", "tmdb-no-locations"), ("approximate", "tmdb-approximate-locations"),
                                        ("exact", "tmdb-exact-locations")])
def test_validate_claims_a_request_with_pictures(tmp_path, kind, name):
    body = KINDS[kind]
    result, root = claim_with_pictures(tmp_path, held_request(body, pictures=NAME))
    [step] = result["results"]
    msg = step["result"]
    assert msg["snapshot"].startswith("/db/snapshot/") and msg["copyKind"] == kind
    assert msg["tarArgs"] == (" -C " + root + "/" + NAME + " reference-pictures -C " + msg["snapshot"] + " -- "
                              + name + ".sqlite")
    assert msg["downloadName"].startswith("tm-0123456789abcdef_")
    assert msg["downloadName"].endswith("_" + name + "-with-pictures.tar.gz")
    assert "statusCode" not in msg and step["logged"] == []
    # the request the copy is written from is as it was: the pictures are no fact about the copy's locations
    assert result["flow"]["copyRequests"] == {msg["snapshot"]: request(body)}
    assert TICKET in result["global"]["database_copies"]
    assert "45.52" not in json.dumps(msg)


@needs_node
@pytest.mark.parametrize("kind", ["none", "approximate", "exact"])
def test_a_claim_whose_pictures_are_gone_is_refused_and_starts_no_copy(tmp_path, kind):
    result, root = claim_with_pictures(tmp_path, held_request(KINDS[kind], pictures=NAME), there=False)
    [step] = result["results"]
    msg = step["result"]
    assert msg["statusCode"] == 404 and msg["payload"] == PICTURES_GONE
    assert "snapshot" not in msg and "copyKind" not in msg and "tarArgs" not in msg and "downloadName" not in msg
    assert step["logged"] == [["error", PICTURES_GONE_LOG, False]]
    assert not re.search(r"[0-9a-f]{8}", json.dumps(step["logged"]))
    assert NAME not in json.dumps(msg) + json.dumps(step["logged"]) and root not in json.dumps(step["logged"])
    assert result["flow"].get("copyRequests", {}) == {}


@needs_node
@pytest.mark.parametrize("held", ["../" + NAME[3:], NAME[:-1], NAME.upper(), NAME + "a", "", 7, True],
                         ids=["dots", "short", "upper-case", "long", "empty", "number", "boolean"])
def test_a_held_name_that_is_not_a_name_is_refused_as_gone(tmp_path, held):
    """The name is checked again at the claim, before it makes a path, so a held entry that isn't a name opens
    nothing."""
    result, root = claim_with_pictures(tmp_path, held_request(pictures=held))
    [step] = result["results"]
    msg = step["result"]
    assert msg["statusCode"] == 404 and msg["payload"] == PICTURES_GONE
    assert "snapshot" not in msg and "tarArgs" not in msg
    assert step["logged"] == [["error", PICTURES_GONE_LOG, False]]  # one fixed line, nothing of what was held
    assert not re.search(r"[0-9a-f]{8}", json.dumps(step["logged"]))
    assert result["flow"].get("copyRequests", {}) == {}


@needs_node
def test_a_second_fetch_gets_the_same_pictures(tmp_path):
    result, root = claim_with_pictures(tmp_path, held_request(EXACT_BODY, pictures=NAME), steps=2)
    first, second = (step["result"] for step in result["results"])
    assert first["snapshot"] != second["snapshot"]
    folder = " -C " + root + "/" + NAME + " reference-pictures -C "
    assert first["tarArgs"].startswith(folder) and second["tarArgs"].startswith(folder)
    assert result["flow"]["copyRequests"] == {first["snapshot"]: EXACT_REQUEST, second["snapshot"]: EXACT_REQUEST}
    assert TICKET in result["global"]["database_copies"]


@needs_node
@pytest.mark.parametrize("held", [None, NO_KEY], ids=["null", "key-left-out"])
@pytest.mark.parametrize("kind, name", [("none", "tmdb-no-locations"), ("approximate", "tmdb-approximate-locations"),
                                        ("exact", "tmdb-exact-locations")])
def test_a_claim_without_pictures_is_as_before(kind, name, held):
    """A request kept by older flows has no pictures key, and a new one without pictures has null."""
    body = KINDS[kind]
    result = claim(held_request(body, pictures=held))
    [step] = result["results"]
    msg = step["result"]
    assert msg["snapshot"].startswith("/db/snapshot/") and msg["copyKind"] == kind
    assert msg["tarArgs"] == " -C " + msg["snapshot"] + " -- " + name + ".sqlite"
    assert msg["downloadName"].startswith("tm-0123456789abcdef_") and msg["downloadName"].endswith("_" + name + ".tar.gz")
    assert "statusCode" not in msg and step["logged"] == []
    assert result["flow"]["copyRequests"] == {msg["snapshot"]: request(body)}


@needs("tar", "needs GNU tar")
@needs_node
def test_tar_takes_the_pictures_then_the_copy(tmp_path):
    result, root = claim_with_pictures(tmp_path, held_request(EXACT_BODY, pictures=NAME))
    msg = result["results"][0]["result"]
    (Path(root) / NAME / "reference-pictures" / "one_clean.jpg").write_bytes(b"x")
    snapshot = tmp_path / "snapshot"
    snapshot.mkdir()
    (snapshot / EXACT_NAME).write_bytes(b"y")
    args = msg["tarArgs"].replace(msg["snapshot"], str(snapshot))
    archive = tmp_path / "out.tar.gz"
    subprocess.run(["tar", "czf", str(archive), *shlex.split(args)], check=True, capture_output=True)
    listed = subprocess.run(["tar", "tzf", str(archive)], check=True, capture_output=True, text=True).stdout.split()
    assert listed == ["reference-pictures/", "reference-pictures/one_clean.jpg", EXACT_NAME]


@needs("tar", "needs GNU tar")
@needs_node
def test_tar_fails_when_the_folder_is_removed_after_the_claim(tmp_path):
    """The claim checks the folder once, and the copy then takes a while. A folder removed in between makes tar exit
    non-zero with no database in the archive, so the download fails and never carries the name `-with-pictures`
    without its pictures."""
    result, root = claim_with_pictures(tmp_path, held_request(EXACT_BODY, pictures=NAME))
    msg = result["results"][0]["result"]
    snapshot = tmp_path / "snapshot"
    snapshot.mkdir()
    (snapshot / EXACT_NAME).write_bytes(b"y")
    shutil.rmtree(Path(root) / NAME)  # what a delete, the timer, or a restart leaves
    args = msg["tarArgs"].replace(msg["snapshot"], str(snapshot))
    archive = tmp_path / "out.tar.gz"
    done = subprocess.run(["tar", "czf", str(archive), *shlex.split(args)], check=False, capture_output=True)
    assert done.returncode != 0
    listed = subprocess.run(["tar", "tzf", str(archive)], check=False, capture_output=True, text=True).stdout.split()
    assert EXACT_NAME not in listed


def test_no_flow_code_reads_a_picture():
    """The flows check that the folder is a directory and name it to tar; nothing lists it, opens a file in it, or
    copies it, and the mount's path is in the one node that claims the download."""
    flows = json.loads(FLOWS.read_text())
    ids = {"19330a26e7147ec2", "74bbeec1de9cbb88", "2398aa8b9ca25816"}
    functions = [node for node in flows if node["type"] == "function" and (node["id"] in ids or node.get("g") == "c3e71a6b79637b6f")]
    assert {node["id"] for node in functions} >= ids
    assert [node["id"] for node in functions if "/handover" in node["func"]] == ["2398aa8b9ca25816"]
    [claimer] = [node for node in functions if node["id"] == "2398aa8b9ca25816"]
    assert claimer["func"].count("/handover") == 1
    for call in ("readFileSync", "readdirSync", "cpSync", "copyFileSync", "createReadStream", "readFile", "readdir",
                 "opendirSync", "openSync"):
        assert call not in claimer["func"], call


@needs_node_sqlite
@pytest.mark.parametrize("body", [NONE_BODY, APPROXIMATE_BODY, EXACT_BODY], ids=["none", "approximate", "exact"])
def test_a_claimed_request_outlives_its_ticket(copy_files, body):
    """The claim takes the request when the download arrives, so a ticket that runs out during the copy doesn't
    spoil it."""
    files = copy_files
    claimed = claim(held_request(body))
    [msg] = [step["result"] for step in claimed["results"]]
    [held] = claimed["flow"]["copyRequests"].values()
    flow = {"copyRequests": {str(files["snapshot"]): held}}
    result = run_functions([(writer_node(), {"snapshot": str(files["snapshot"]), "copyKind": msg["copyKind"]})],
                           env=files["env"], flow=flow, context={"database_copies": {}}, modules=("fs", "path", "sqlite"))
    assert result["results"][0]["logged"] == []
    assert [path.name for path in files["snapshot"].iterdir()] == [COPY_NAMES[body["location"]]]


EXPIRY_TEXT = "This download link has expired. Start the download again from the Sharing page."


@needs_node
@pytest.mark.parametrize("entry", [None, {**held_request(), "expires": 1}], ids=["never-kept", "expired"])
def test_validate_refuses_an_unknown_or_expired_ticket(entry):
    result = claim(entry)
    [step] = result["results"]
    msg = step["result"]
    assert msg["statusCode"] == 404 and msg["payload"] == EXPIRY_TEXT
    assert "snapshot" not in msg and "copyKind" not in msg
    assert result["flow"] == {}
    assert result["global"]["database_copies"] == {}
    assert [level for level, *_ in step["logged"]] == ["error"]
    assert TICKET not in json.dumps(step["logged"])


@needs_node
def test_the_old_exact_name_is_not_a_copy():
    """tmdb-exact-<ticket> makes no copy: it gets the same answer as an expired link, and no claim."""
    result = claim(held_request(), files="tmdb-exact-" + TICKET)
    msg = result["results"][0]["result"]
    assert msg["statusCode"] == 404 and msg["payload"] == EXPIRY_TEXT
    assert "snapshot" not in msg and "copyKind" not in msg
    assert result["flow"] == {}


@needs_node
@pytest.mark.parametrize("files", [
    COPY_FILES + ",other.json",
    "other.json," + COPY_FILES,
    [COPY_FILES, COPY_FILES],
    [COPY_FILES, "other.json"],
    "tmdb-copy-" + TICKET.upper(),
    "TMDB-COPY-" + TICKET,
    "tmdb-copy-" + TICKET[:-1],
    "tmdb-copy-" + TICKET + "x",
    " tmdb-copy-" + TICKET,
    "tmdb-exact-" + TICKET,
    "tmdb-exact-" + TICKET + ",other.json",
], ids=["copy-then-other", "other-then-copy", "repeated-parameter", "repeated-with-other", "upper-case-ticket",
        "upper-case-name", "short", "long", "leading-space", "old-exact", "old-exact-then-other"])
def test_a_malformed_copy_link_is_refused_without_naming_its_ticket(files):
    """Only exactly one tmdb-copy-<32 hex> is a copy. Anything else that names a copy link gets the expired link's
    404 and a fixed log line, never the file checks' messages, which would name the file and so the ticket."""
    result = claim(held_request(), files=files)
    [step] = result["results"]
    msg = step["result"]
    assert msg["statusCode"] == 404 and msg["payload"] == EXPIRY_TEXT
    assert "snapshot" not in msg and "copyKind" not in msg and "tarArgs" not in msg
    assert result["flow"] == {}
    assert [level for level, *_ in step["logged"]] == ["error"]
    text = json.dumps(step["logged"]) + json.dumps(msg)
    for value in (TICKET, TICKET.upper(), TICKET[:-1], "tmdb-", "TMDB-"):
        assert value not in text


@needs_node
@pytest.mark.parametrize("step", ["claim", "refusal", "none", "approximate", "exact", "approximate-32"])
def test_no_download_message_carries_a_coordinate(step, tmp_path):
    if step == "claim":
        result = claim(held_request(APPROXIMATE_BODY))
    elif step == "refusal":
        result = claim(None)
    else:
        if not node_has_sqlite():
            missing_tool("needs a node with node:sqlite (22.13 or later)")
        files = make_copy_files(tmp_path, STORED_ROWS)
        step_result, _ = run_writer(files, REQUESTS[step])
        result = {"results": [step_result]}
    text = json.dumps(result["results"])
    for value in ("45.52", "122.69", "45.53", "122.6912"):
        assert value not in text


def test_the_copy_writer_is_wired_between_the_copy_and_tar():
    by_name, by_id = _download_nodes()
    stop, writer, zipper = by_name["stop if cancelled"], by_name[WRITER], by_name["zip files"]
    assert stop["wires"][0] == [writer["id"]]
    assert writer["type"] == "function" and writer["outputs"] == 1 and writer["wires"] == [[zipper["id"]]]
    assert writer["id"] in by_id["c3e71a6b79637b6f"]["nodes"] and writer["g"] == "c3e71a6b79637b6f"
    assert by_name["stop if cancelled"]["func"].count("copyRequests") == 1
    assert by_name["database copy failed"]["func"].count("copyRequests") == 1
    # The old hand-over's names are gone from every node
    text = FLOWS.read_text()
    for old in ("exactCopyPlaces", "exact_copies", "exactCopy", "exact-copy", "tmdb-exact-("):
        assert old not in text, old


COPY_NODES = ["208618ccc9a81219", "19330a26e7147ec2", "74bbeec1de9cbb88", "2398aa8b9ca25816", "a7ea83d9c70f2981",
              "5ce2b1e89783a67e", "58c31afcc851a8e0", "3a226e9922929100", "19275be7a9ef0fe2"]


def test_no_copy_node_holds_the_squares_rule():
    """Node-RED does no geometry: the areas and their sizes come from the control app."""
    by_id = {node["id"]: node for node in json.loads(FLOWS.read_text())}
    for node_id in COPY_NODES:
        code = by_id[node_id].get("func", "")
        for rule in ("1250", "111320", "Math.cos"):
            assert rule not in code, (by_id[node_id].get("name"), rule)


def test_the_control_app_names_the_copys_tables_as_the_writer_does():
    """The Sharing page's preview names the tables a copy adds; the writer is what creates them."""
    code = writer_node()["func"]
    assert f"CREATE TABLE {APPROXIMATE_TABLE} (" in code and f"CREATE TABLE {EXACT_TABLE} (" in code
    assert f"CREATE TABLE {CONSENT_TABLE} (" in code and f"CREATE TABLE {MAP_TABLE} (" in code
    assert sorted(re.findall(r"CREATE TABLE (\w+) \(", code)) == sorted(
        [APPROXIMATE_TABLE, EXACT_TABLE, CONSENT_TABLE, MAP_TABLE])


DOCS_POINT = Survey(id="3f9a1c2e-si", description=None, lat=45.52252, lon=-122.6912, status="used", source="ui",
                    created_at="", updated_at="", headings=[], timezone=None, keep_pictures=False)
# the place in use, with no location
NO_POINT = Survey(id="bbbbbbbb-si", description=None, lat=None, lon=None, status="in_use", source="ui",
                  created_at="", updated_at="", headings=[], timezone=None, keep_pictures=False)
CHOICES = [("none", 8), ("approximate", 1), ("approximate", 2), ("approximate", 4), ("approximate", 8),
           ("approximate", 32), ("exact", 8)]


OTHER_ROW = ("1-00000009-d", "aaaaaaaa-si", 45.0, -122.0, 2)
# What the database holds for the docs' place: stored as it is now, before the place had a location, by a
# development build at one place, and no row at all; and stored as it is now while the place in use has no location
PLACE_ROWS = {
    "stored-now": [("1-00000001-d", DOCS_POINT.id, 45.52, -122.69, 2)],
    "stored-without-a-location": [("1-00000001-d", DOCS_POINT.id, None, None, None)],
    "stored-at-one-place": [("1-00000001-d", DOCS_POINT.id, 45.5, -122.7, 1)],
    "no-row": [],
    "in-use-without-a-location": [("1-00000001-d", DOCS_POINT.id, 45.52, -122.69, 2),
                                  ("1-00000002-d", NO_POINT.id, None, None, None)],
}
IN_USE = {"in-use-without-a-location": NO_POINT}  # the place in use for a database; the docs' place otherwise


def what_node_red_answers(database, survey_id):
    """The rows "read survey deployments" answers for a place: the node's own statement, run on the database with the
    parameter bound as "tm-internal: validate survey query" binds it."""
    import sqlite3
    sql = named(json.loads(FLOWS.read_text()), "read survey deployments")["sql"]
    db = sqlite3.connect(database)
    db.row_factory = sqlite3.Row
    try:
        return [dict(row) for row in db.execute(sql, {"survey_id": survey_id})]
    finally:
        db.close()


@needs_node
@needs_node_sqlite
@pytest.mark.parametrize("held", sorted(PLACE_ROWS))
@pytest.mark.parametrize("location, size", CHOICES)
def test_the_preview_shows_what_the_writer_writes(tmp_path, location, size, held):
    """The request the control app posts is run through the validator and the writer on a copy; what the copy holds
    for the place is what the preview says, whatever its rows were stored as. The preview is given the rows Node-RED
    would answer from that database. A place in use with no location is shown first, and only its deployment rows."""
    in_use = IN_USE.get(held, DOCS_POINT)
    request = copy_request([DOCS_POINT], location, size)
    [step] = run_functions([(copy_validator(), copy_msg({"ticket": TICKET, **request}))])["results"]
    handed_on = step["result"][0]["databaseCopy"]
    files = make_copy_files(tmp_path, [*PLACE_ROWS[held], OTHER_ROW])

    class NodeRed:
        def deployments(self, survey_id):
            return what_node_red_answers(files["snapshot"] / "tmdb.sqlite", survey_id)

    rows = stored_rows(NodeRed(), shown([DOCS_POINT], in_use))  # before the writer renames the copy
    step, _ = run_writer(files, {key: handed_on[key] for key in ("location", "rounded_rows", "places")})
    assert step["logged"] == []
    copy = copy_of(files, location)
    held_now = preview([DOCS_POINT], in_use, location, size, rows)
    held_tables = {table.name: table for table in held_now.tables}
    deployment = held_tables["deployment"]
    assert deployment.columns == ["survey_id", "lat", "lon", "location_precision"]
    copy_rows = []
    for survey_id in dict.fromkeys([in_use.id, DOCS_POINT.id]):  # the one in use first
        place_rows = query(copy, "SELECT survey_id, lat, lon, location_precision FROM deployment "
                                 f"WHERE survey_id = '{survey_id}' ORDER BY id DESC")
        copy_rows.extend(list(row) for row in dict.fromkeys(place_rows))  # repeats dropped, the newest first
    assert deployment.rows == copy_rows
    added = [table for table in held_now.tables if table.name != "deployment"]
    assert [table.name for table in added] == [name for name in (APPROXIMATE_TABLE, EXACT_TABLE)
                                              if name in tables(copy)]
    for table in added:
        assert [row[1] for row in query(copy, f"PRAGMA table_info({table.name})")] == table.columns
        assert query(copy, f"SELECT * FROM {table.name} ORDER BY survey_id") == [tuple(row) for row in table.rows]
    assert held_now.more_places == 0


@needs_node
@needs_node_sqlite
@pytest.mark.parametrize("held", ["stored-now", "no-row"])
@pytest.mark.parametrize("map_on", [True, False], ids=["map-on", "map-off"])
@pytest.mark.parametrize("location, size", [choice for choice in CHOICES if choice[0] != "none"])
def test_the_preview_shows_the_map_tables_the_writer_writes(tmp_path, location, size, map_on, held):
    """The map part is run through the validator and the writer with the request; the two tables the preview adds for
    it are the rows the copy holds for the shown place, the record's one row and the place's row when a deployment
    row names it."""
    place = DOCS_POINT.model_copy(update={"map_display": "area", "map_size": 2})
    found = InForce("maintainer", True, Level("exact", None), map_on, "2026-12")
    chosen = map_part([place], location, size, found, True)
    assert chosen["consent"]["public_map"] is map_on
    request = {**copy_request([DOCS_POINT], location, size), "map": chosen}
    [step] = run_functions([(copy_validator(), copy_msg({"ticket": TICKET, **request}))])["results"]
    handed_on = step["result"][0]["databaseCopy"]
    files = make_copy_files(tmp_path, [*PLACE_ROWS[held], OTHER_ROW])

    class NodeRed:
        def deployments(self, survey_id):
            return what_node_red_answers(files["snapshot"] / "tmdb.sqlite", survey_id)

    rows = stored_rows(NodeRed(), shown([DOCS_POINT], DOCS_POINT))
    step, _ = run_writer(files, {key: handed_on[key] for key in ("location", "rounded_rows", "places", "map")})
    assert step["logged"] == []
    copy = copy_of(files, location)
    held_now = preview([DOCS_POINT], DOCS_POINT, location, size, rows, chosen)
    held_tables = {table.name: table for table in held_now.tables}
    assert list(held_tables)[-2:] == [CONSENT_TABLE, MAP_TABLE]
    for name in (CONSENT_TABLE, MAP_TABLE):
        table = held_tables[name]
        assert [row[1] for row in query(copy, f"PRAGMA table_info({name})")] == table.columns
        assert query(copy, f"SELECT * FROM {name} ORDER BY 1") == [tuple(row) for row in table.rows]
    assert len(held_tables[CONSENT_TABLE].rows) == 1
    assert len(held_tables[MAP_TABLE].rows) == (1 if map_on and held == "stored-now" else 0)


@pytest.mark.parametrize("body, detail", [case for case in COPY_CASES + PICTURE_CASES + COPY_MAP_CASES
                                          if isinstance(case[0], dict)])
def test_the_fake_refuses_what_the_validator_refuses(body, detail):
    """FakeNodeRed.keep_copy takes the ticket and the rest of the body, and answers as the validator does: 400 for
    every refused body, nothing kept; the accepted ones are kept, and the answer says whether pictures and a map part
    were taken."""
    fake = FakeNodeRed("/nonexistent/config.yml")
    request = {key: value for key, value in body.items() if key != "ticket"}
    if detail is None:
        assert fake.keep_copy(body["ticket"], request) == (("pictures" in body), ("map" in body))
        assert list(fake.copies) == [body["ticket"]]
        assert fake.copies[body["ticket"]]["pictures"] == body.get("pictures")
        assert fake.copies[body["ticket"]]["map"] == body.get("map")
        return
    with pytest.raises(NodeRedError) as raised:
        fake.keep_copy(body.get("ticket"), request)
    assert (raised.value.code, raised.value.status) == ("bad_request", 400)
    assert fake.copies == {}


def test_only_the_copy_writer_opens_a_database_itself():
    flows = json.loads(FLOWS.read_text())
    users = [node for node in flows if node["type"] == "function" and 'global.get("sqlite")' in node["func"]]
    assert [node["name"] for node in users] == [WRITER]
    creators = [node["name"] for node in flows if node["type"] == "function"
                and ("CREATE TABLE" in node["func"] or "CREATE VIEW" in node["func"])]
    assert creators == [WRITER]
    code = writer_node()["func"]
    # The one statement that changes a row: it empties the copy's locations, every row of them
    assert re.findall(r"\bUPDATE\b[^\"]*", code) == ["UPDATE deployment SET lat = NULL, lon = NULL, location_precision = NULL"]
    assert not re.search(r"\b(DELETE|DROP|ALTER|INSERT INTO deployment)\b", code)
    for node in flows:
        if node["type"] == "sqlite":
            for name in ("survey_exact_location", "deployment_exact", "survey_approximate_location",
                         "deployment_approximate"):
                assert name not in node.get("sql", ""), (node["id"], name)


@needs_node
@pytest.mark.parametrize("name, msg", [
    ("stop if cancelled", {"cancelCountAtCopy": 0}),
    ("database copy failed", {"error": {"message": "x"}}),
], ids=["cancelled", "failed"])
def test_a_copy_that_ends_early_drops_its_claimed_request(name, msg):
    """The writer is the only other place that takes the claimed request, so these two must not leave it behind."""
    by_name, _ = _download_nodes()
    flow = {"copyRequests": {"/db/snapshot/x1": EXACT_REQUEST, "/db/snapshot/x2": APPROXIMATE_REQUEST},
            "downloadCancelCount": 1}
    result = run_functions([(by_name[name], {"snapshot": "/db/snapshot/x1", **msg})], flow=flow,
                           modules=("fs", "path"))
    assert result["flow"]["copyRequests"] == {"/db/snapshot/x2": APPROXIMATE_REQUEST}
    assert "45.52" not in json.dumps(result["results"])


SERIAL_TYPES = ("serial-port", "serial in", "serial out", "serial control")


def test_no_node_is_switched_off_in_the_repo():
    """Every device gets this file as it is: "open and close radar ports" decides from config.yml, while Node-RED
    runs, which radar's port is open."""
    flows = json.loads(FLOWS.read_text())
    assert [node["id"] for node in flows if node["type"] in SERIAL_TYPES and "d" in node] == []


def test_each_radar_has_one_port_one_receive_and_one_send():
    """Each radar name is one serial-port node's ${name}, read by one serial in, written by one serial out, and
    opened and closed by one serial control, and no other node uses the port."""
    flows = json.loads(FLOWS.read_text())
    ports = [node for node in flows if node["type"] == "serial-port"]
    assert sorted(node["serialport"] for node in ports) == [f"${{{name}}}" for name in RADAR_NAMES]
    for port in ports:
        users = sorted(node["type"] for node in flows if node.get("serial") == port["id"])
        assert users == ["serial control", "serial in", "serial out"], port["serialport"]
        [receive] = [node for node in flows if node["type"] == "serial in" and node["serial"] == port["id"]]
        assert SERIAL_IN[receive["id"]] == port["serialport"][2:-1]
    assert sum(node["type"] in ("serial in", "serial out") for node in flows) == 8


# Dashboard times. A range typed on a page is read in the browser's time zone and sent as epoch seconds; the device
# takes numbers only.

MOVEMENTS_PAGE = "44a8b86a7733445f"   # ui-movements: Show Traffic Movements
MOVEMENTS_QUERY = "074231a725abbf5f"  # ui-movements: setup events query


@needs_node
@pytest.mark.parametrize("zone", ZONES)
@pytest.mark.parametrize("start, end", [("2026-07-01T00:00", "2026-12-01T08:30"),
                                        ("2026-03-08T02:30", "2026-03-08T12:00")], ids=["summer to winter", "skipped hour"])
def test_movements_sends_the_range_in_the_browsers_zone(zone, start, end):
    this = {"start": start, "end": end, "selectedZones": ["zone_a"], "pathOption": "initialFinal"}
    [sent] = run_method(method_body(node_by_id(MOVEMENTS_PAGE), "refresh() {"), this, tz=zone)
    assert sent == {"payload": {"start": epoch(start, zone), "end": epoch(end, zone)},
                    "zones": ["zone_a"], "pathOption": "initialFinal"}


def test_movements_builds_no_offset_by_hand():
    assert "getTimezoneOffset" not in method_body(node_by_id(MOVEMENTS_PAGE), "refresh() {")


@needs_node
def test_the_movements_query_takes_two_numbers():
    [step] = run_functions([(node_by_id(MOVEMENTS_QUERY), {"payload": {"start": 1782889200, "end": 1796112000.5}})])["results"]
    assert step["result"]["topic"] == "SELECT label, entered_zones FROM events WHERE start_time >= 1782889200 AND end_time < 1796112000.5"


@needs_node
@pytest.mark.parametrize("payload", [{"start": "0 OR 1=1", "end": 5}, {"start": 1, "end": None}, {"start": "5", "end": 6},
                                     {"end": 6}, {"start": [1], "end": 6}, {}])
def test_a_movements_range_that_isnt_two_numbers_runs_no_query(payload):
    [step] = run_functions([(node_by_id(MOVEMENTS_QUERY), {"payload": payload})])["results"]
    assert step["result"] is None
    assert step["logged"] == [["warn", "Movements: the time range isn't two numbers, so no query was run.", False]]


EXPORT_PAGE = "5b38db870275158e"   # ui-database: Download JSON UI
EXPORT_RANGE = "dbe100b9e5311dc4"  # ui-database: setup date & time part of SQL query
DECEMBER = 1796299200000           # 2026-12-03T12:00:00Z, in milliseconds


@needs_node
@pytest.mark.parametrize("zone", ZONES)
def test_the_export_sends_the_range_in_the_browsers_zone(zone):
    this = {"start": "2026-07-01T00:00", "end": "2026-12-01T08:30", "selectedLabels": ["car"]}
    [sent] = run_method(method_body(node_by_id(EXPORT_PAGE), "download() {"), this, tz=zone)
    assert sent == {"payload": {"events": ["car"], "start": epoch("2026-07-01T00:00", zone),
                                "end": epoch("2026-12-01T08:30", zone)}}


@needs_node
@pytest.mark.parametrize("zone", ZONES + ["UTC"])
def test_the_export_range_doesnt_depend_on_the_devices_zone_or_the_date(zone):
    """A July bound asked for in December was an hour off wherever the clocks change."""
    msg = {"payload": {"events": ["all"], "start": 1782889200, "end": 1796112000}}
    run = run_functions([(node_by_id(EXPORT_RANGE), msg, DECEMBER)], tz=zone)
    assert run["flow"] == {
        "download_events_date_time_query": " start_time >= 1782889200 AND end_time < 1796112000",
        "download_radar_date_time_query": " time >= 1782889200 AND time < 1796112000",
        "download_aq_date_time_query": "entryDateTime >= 1782889200 and entryDateTime < 1796112000",
    }
    assert run["results"][0]["result"]["payload"] == msg["payload"]


# Runs a page's validateStart and validateEnd on THIS (the defaults: a week ago to now), the edits in STEPS in order
# ([field, value]: sets it, then runs that field's validate method, as the input's change does); prints the end's
# error after each step
RANGE_CHECK_HARNESS = r"""
const self = { ...THIS };
self.validateStart = new Function(START);
self.validateEnd = new Function(END);
const errors = [];
for (const [field, value] of STEPS) {
    self[field] = value;
    (field === "start" ? self.validateStart : self.validateEnd).call(self);
    errors.push(self.endErrorMessage);
}
console.log(JSON.stringify(errors));
"""


def end_errors(page, steps):
    node = node_by_id(page)
    script = (RANGE_CHECK_HARNESS.replace("THIS", json.dumps({"start": "2026-11-27T06:30", "end": "2026-12-04T06:30",
                                                         "endErrorMessage": None}))
              .replace("START", json.dumps(method_body(node, "validateStart() {")))
              .replace("END", json.dumps(method_body(node, "validateEnd() {")))
              .replace("STEPS", json.dumps(steps)))
    result = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


@needs_node
@pytest.mark.parametrize("page", [EXPORT_PAGE, MOVEMENTS_PAGE], ids=["export", "movements"])
def test_the_ranges_check_follows_a_change_of_either_end(page):
    """A date and time input reports each part as it is typed, so an end typed one part at a time can pass at or
    before the start; moving the start afterwards must clear the error, and moving it past the end must set it."""
    after = "End date & time must be after start date and time"
    assert end_errors(page, [["start", "2026-12-04T03:00"], ["end", "2026-12-03T04:00"], ["start", "2026-12-03T01:00"],
                             ["end", "2026-12-04T04:00"], ["start", "2026-12-04T05:00"],
                             ["start", "2026-12-04T03:00"]]) == [None, after, None, None, after, None]


@needs_node
@pytest.mark.parametrize("payload", [{"start": "2026-07-01T07:00", "end": "2026-12-01T08:00"},
                                     {"start": 1, "end": "2 OR 1=1"}, {"start": None, "end": 2}, {}])
def test_a_range_that_isnt_two_numbers_exports_nothing(payload):
    run = run_functions([(node_by_id(EXPORT_RANGE), {"payload": {"events": ["all"], **payload}})])
    [step] = run["results"]
    assert step["result"] is None and run["flow"] == {}
    assert step["logged"] == [["warn", "Data export: the time range isn't two numbers, so nothing was exported. "
                                       "Reload the page and try again.", False]]


# The comment form is gone from the Data export page, and nothing reads or writes the comments table

COMMENT_NODES = {
    "2fedf545ef1a2008",  # group: Dashboard 2 - Comments Section
    "185db28c3b65f6fc",  # ui-form: Create New Comment
    "e175c8bb6f24e4ba",  # ui-template: comments instructions
    "e90591f39c2e3807",  # function: create comment payload
    "b261fa0f810dca01",  # sqlite: tmdb.comments, Prepared Statement
    "5fb1a87c22d5683b",  # inject: select latest 5 rows from comments
    "686d46c2bf6797a4",  # sqlite (unnamed)
    "e638af4d80889930",  # debug: sqlite select last 5 comments
    "d1b753e7c692d80c",  # ui-group: Create Local Comments
}
DATABASE_PAGE = "6599f3821baa508f"  # Dashboard 2.0 page: Database
COMMENTS_SQL = re.compile(r"\b(from|into|table|update|join)\s+comments\b", re.IGNORECASE)


def test_the_comment_nodes_are_gone():
    flows = json.loads(FLOWS.read_text())
    assert not COMMENT_NODES & {node["id"] for node in flows}
    assert [node["id"] for node in flows if any(node_id in json.dumps(node) for node_id in COMMENT_NODES)] == []


def test_the_database_page_has_its_three_groups():
    groups = [(node["name"], node["order"]) for node in json.loads(FLOWS.read_text())
              if node["type"] == "ui-group" and node.get("page") == DATABASE_PAGE]
    assert sorted(groups, key=lambda group: group[1]) == [("Download Database", 1), ("Download JSON", 2),
                                                          ("Processing File(s)", 3)]


def test_no_node_reads_or_writes_the_comments_table():
    assert [node["id"] for node in json.loads(FLOWS.read_text()) if COMMENTS_SQL.search(json.dumps(node))] == []


# One day for the day's numbers: today's counts, the car speed statistics, and the MQTT counts run from 04:00 to
# 04:00 in the device's time zone, by SQLite's localtime

DAILY_COUNTS = "170ddffb726db9e0"  # ui-monitoring: query events, daily cumulative counts in zone_capture
DAY_START = "unixepoch('now', 'localtime', '-4 hours', 'start of day', '+4 hours', 'utc')"
CAMERA = {"camera_selection": "camera_1_3fa9c2"}


@pytest.fixture
def clock_zone(monkeypatch):
    """clock_zone(zone) sets this process's time zone, which SQLite's localtime reads; put back afterwards."""
    def set_zone(zone):
        monkeypatch.setenv("TZ", zone)
        time.tzset()
    yield set_zone
    monkeypatch.undo()
    time.tzset()


def daily_query(node_id, now_utc):
    """The node's query with the clock stopped: its one 'now' becomes now_utc, 'YYYY-MM-DD HH:MM:SS' in UTC."""
    [step] = run_functions([(node_by_id(node_id), {"payload": {}})], flow=dict(CAMERA))["results"]
    topic = step["result"]["topic"]
    assert topic.count("'now'") == 1 and topic.count(f"frame_time >= {DAY_START}") == 1
    return topic.replace("'now'", f"'{now_utc}'")


def utc_text(local, zone, fold=0):
    return datetime.fromtimestamp(epoch(local, zone, fold), timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


@pytest.mark.parametrize("zone, now, fold, start", [
    ("America/Los_Angeles", "2026-12-03T10:30:00", 0, "2026-12-03T04:00:00"),
    ("America/Los_Angeles", "2026-12-03T02:30:00", 0, "2026-12-02T04:00:00"),
    ("America/Los_Angeles", "2026-12-03T03:59:59", 0, "2026-12-02T04:00:00"),
    ("America/Los_Angeles", "2026-12-03T04:00:00", 0, "2026-12-03T04:00:00"),
    ("Asia/Kolkata", "2026-12-04T01:15:00", 0, "2026-12-03T04:00:00"),
    ("America/St_Johns", "2026-07-01T23:45:00", 0, "2026-07-01T04:00:00"),
    ("Europe/Berlin", "2026-03-29T03:30:00", 0, "2026-03-28T04:00:00"),
    ("Europe/Berlin", "2026-03-29T05:00:00", 0, "2026-03-29T04:00:00"),
    ("America/Los_Angeles", "2026-11-01T01:30:00", 1, "2026-10-31T04:00:00"),
    ("America/Los_Angeles", "2026-11-01T04:30:00", 0, "2026-11-01T04:00:00"),
], ids=["mid-morning", "before 04:00", "one second before", "at 04:00", "Kolkata after midnight", "half-hour zone",
        "clocks forward, before", "clocks forward, after", "clocks back, the second 01:30", "clocks back, after"])
def test_the_day_runs_from_0400_to_0400(clock_zone, zone, now, fold, start):
    clock_zone(zone)
    [value] = sqlite3.connect(":memory:").execute("SELECT " + DAY_START.replace("'now'", f"'{utc_text(now, zone, fold)}'")).fetchone()
    assert value == epoch(start, zone)


@needs_node
def test_todays_counts_hold_the_hours_before_0400(clock_zone):
    clock_zone("America/Los_Angeles")
    con = sqlite3.connect(":memory:")
    con.executescript(SCHEMA_SQL.read_text())
    rows = [("left out", "2026-12-02T03:59:59"), ("first", "2026-12-02T04:00:00"), ("after midnight", "2026-12-03T01:00:00")]
    con.executemany("INSERT INTO events (id, camera, label, frame_time, entered_zones) VALUES (?, 'camera_1_3fa9c2', 'car', ?, ?)",
                    [(name, epoch(at, "America/Los_Angeles"), '["zone_capture"]') for name, at in rows])
    topic = daily_query(DAILY_COUNTS, utc_text("2026-12-03T02:30:00", "America/Los_Angeles"))
    assert con.execute(topic).fetchall() == [("car", 2)]


def test_every_title_names_the_same_day():
    flows = json.loads(FLOWS.read_text())
    for node in flows:
        shown = " ".join(str(node.get(key, "")) for key in ("name", "label", "format"))
        assert "since 0400" not in shown and "midnight" not in shown.lower(), node["id"]
    assert node_by_id("d077a9d3b85203c0")["label"] == "Cumulative Observations by Type since 04:00"
    assert "Today's Car Counts and Speeds, since 04:00" in node_by_id("c0e4e6adcc7a5782")["format"]
    assert "car speed stats for today, since 04:00" in node_by_id("5417aae0d14fa661")["format"]
    assert node_by_id("6d738ed81fefbedc")["label"] == "cumulative events by object since 04:00"


def test_the_day_starts_on_a_timer():
    flows = json.loads(FLOWS.read_text())
    [inject] = [node for node in flows if node["type"] == "inject" and node.get("crontab") == "00 04 * * *"]
    counts = node_by_id(DAILY_COUNTS)
    assert inject["wires"] == [[DAILY_COUNTS, SPEED_STATS]] and (inject["z"], inject["g"]) == (counts["z"], counts["g"])
    assert inject["id"] in node_by_id(counts["g"])["nodes"] and inject["repeat"] == "" and inject["once"] is False


CAMERA_PICKED = ["c7f00f59861cd00f", "5442ec8b3a493c72"]  # set flow.camera_selection: the legacy dashboard's, Dashboard 2.0's


def test_a_camera_selection_runs_the_days_queries_again():
    """A picker's message holds no event, so it reaches both queries past no switch: "only for zone_capture" passes
    events only, and the counts and the MQTT message would keep the camera before until the next object."""
    by_id = {node["id"]: node for node in json.loads(FLOWS.read_text())}
    for picked in CAMERA_PICKED:
        assert any((rule["p"], rule["pt"]) == ("camera_selection", "flow") for rule in by_id[picked]["rules"])
        seen, todo = set(), [picked]
        while todo:
            node = by_id[todo.pop()]
            if node["id"] not in seen:
                seen.add(node["id"])
                if node["id"] == picked or node["type"] in ("junction", "link in", "link out"):
                    todo.extend(target for output in node.get("wires", []) for target in output)
                    todo.extend(node.get("links", []) if node["type"] == "link out" else [])
        assert {DAILY_COUNTS, SPEED_STATS} <= seen, picked


@needs_node
def test_an_empty_day_breaks_nothing(clock_zone):
    """The 04:00 run finds nothing: the chart and MQTT functions and the speed table take the empty answers."""
    clock_zone("UTC")
    con = sqlite3.connect(":memory:")
    con.executescript(SCHEMA_SQL.read_text())
    con.row_factory = sqlite3.Row
    counts = [dict(row) for row in con.execute(daily_query(DAILY_COUNTS, "2026-06-10 04:00:00"))]
    speeds = [dict(row) for row in con.execute(daily_query(SPEED_STATS, "2026-06-10 04:00:00"))]
    assert counts == [] and len(speeds) == 1
    run = run_functions([(node_by_id("13a061996f9322f3"), {"payload": counts}),
                         (node_by_id("98571c77b9801a83"), {"payload": counts}),
                         (node_by_id("6d81c8e3c89b68f6"), {"payload": speeds})], flow={"event_latest": "car"})
    assert [step["logged"] for step in run["results"]] == [[], [], []]
    assert run["results"][1]["result"]["payload"] == {"event_latest": "car"}


def test_todays_counts_go_out_under_both_names():
    """tm/counts/today is the topic's name; tm/events is the older one, kept for the subscribers that have it."""
    flows = json.loads(FLOWS.read_text())
    by_id = {node["id"]: node for node in flows}
    [targets] = by_id["98571c77b9801a83"]["wires"]
    outs = [by_id[target] for target in targets]
    assert sorted(node["topic"] for node in outs) == ["tm/counts/today", "tm/events"]
    assert {(node["type"], node["qos"], node["retain"], node["broker"]) for node in outs} == {
        ("mqtt out", "1", "true", "a5d65dd0e3566daa")}
    assert by_id["d856c68660eb2202"]["topic"] == "tm/events"
    assert all(node["id"] in by_id[node["g"]]["nodes"] for node in outs)
    assert sorted(node["topic"] for node in flows if node["type"] == "mqtt out" and node["topic"].startswith("tm/")) == [
        "tm/counts/today", "tm/events"]


def test_the_dashboard_opens_on_monitoring():
    pages = [node for node in json.loads(FLOWS.read_text()) if node["type"] == "ui-page"]
    assert [(page["name"], page["order"]) for page in sorted(pages, key=lambda page: page["order"])] == [
        ("Monitoring", 1), ("Movements", 2), ("Database", 3), ("Air Quality", 4)]


# The radar charts on the Monitoring dashboard. Their charts library comes from the device (the UI build copies it
# into the reverse proxy's image), never from an address outside it, and a card says when it didn't load.

CHARTS_PAGE = "463d933f207505c2"  # Dashboard 2 - Monitoring: Latest Observations (updated as they happen)
CHARTS_SCRIPT = "/vendor/echarts.min.js"
CHARTS_MISSING = "The charts didn't load. Reload the page to try again."
UI = REPO / "tm-control" / "ui"


def loaded_addresses(text):
    """What a template's text makes a browser load: the src of each <script>, the href of each <link>, and each
    style rule's @import or url() that names a host."""
    found = []
    for tag, attribute in (("script", "src"), ("link", "href")):
        for match in re.finditer(rf"<{tag}\b[^>]*>", text, re.I):
            address = re.search(rf"""\b{attribute}\s*=\s*["']?([^"'\s>]+)""", match.group(0), re.I)
            if address:
                found.append(address.group(1))
    found += re.findall(r"""@import\s+["']?([^"';\s]+)""", text, re.I)
    found += re.findall(r"""url\(\s*["']?((?:[a-z][a-z0-9+.-]*:)?//[^"')\s]+)""", text, re.I)
    return found


def test_the_radar_charts_load_the_library_from_the_device():
    assert loaded_addresses(node_by_id(CHARTS_PAGE)["format"]) == [CHARTS_SCRIPT]


def test_no_template_loads_a_script_or_a_style_sheet_from_outside_the_device():
    """A script from another server runs as whoever is signed in, and is missing where there is no internet. This
    reads each node's markup and style rules; it can't see a script that a node's code adds."""
    outside = [(node["id"], address) for node in json.loads(FLOWS.read_text()) for value in node.values()
               if isinstance(value, str) for address in loaded_addresses(value) if not re.match(r"/(?!/)", address)]
    assert outside == []


def test_the_ui_build_writes_the_library_where_the_page_asks_for_it():
    """The page is Node-RED's and the file is in the reverse proxy's image: this is the one place that ties them."""
    [built] = re.findall(r"^export const CHARTS_LIBRARY = '([^']+)'$", (UI / "vite.charts.ts").read_text(), re.M)
    assert "/" + built == CHARTS_SCRIPT


def test_the_charts_library_is_pinned_to_one_exact_version():
    version = json.loads((UI / "package.json").read_text())["dependencies"]["echarts"]
    assert re.fullmatch(r"\d+\.\d+\.\d+", version)
    assert json.loads((UI / "package-lock.json").read_text())["packages"]["node_modules/echarts"]["version"] == version


# Runs mounted()'s body with a setInterval that hands back its function; looks LOOKS times, or until the looking is
# stopped, and the library arrives at look number ARRIVES (0: never). said is the look at which the cards first say so,
# and draws is each time the charts were drawn: after the page updated ($nextTick), or at once.
CHARTS_WAIT_HARNESS = r"""
const window = {};
let look = null, stopped = 0;
const setInterval = (fn, ms) => { look = fn; return ms; };
const clearInterval = (id) => { if (id === 100) stopped += 1; };
let updated = false;
const draws = [];
const self = {
    echartsReady: false,
    echartsMissing: false,
    $nextTick(fn) { updated = true; fn(); updated = false; },
    renderCharts() { draws.push(updated ? "after the page updates" : "at once"); },
};
new Function("window", "setInterval", "clearInterval", BODY).call(self, window, setInterval, clearInterval);
const said = [];
for (let n = 1; n <= LOOKS && stopped === 0; n += 1) {
    if (n === ARRIVES) window.echarts = {};
    look();
    if (self.echartsMissing && said.length === 0) said.push(n);
}
console.log(JSON.stringify({ ready: self.echartsReady, missing: self.echartsMissing, stopped, said, draws }));
"""


@needs_node
@pytest.mark.parametrize(
    "looks, arrives, expected",
    [
        (1, 1, {"ready": True, "missing": False, "stopped": 1, "said": [], "draws": ["after the page updates"]}),
        (99, 0, {"ready": False, "missing": False, "stopped": 0, "said": [], "draws": []}),
        (100, 0, {"ready": False, "missing": True, "stopped": 0, "said": [100], "draws": []}),
        (300, 0, {"ready": False, "missing": True, "stopped": 0, "said": [100], "draws": []}),
        (300, 150, {"ready": True, "missing": False, "stopped": 1, "said": [100], "draws": ["after the page updates"]}),
    ],
    ids=["there", "just-under-ten-seconds", "ten-seconds", "never", "late"],
)
def test_the_cards_say_so_after_ten_seconds_without_the_library(looks, arrives, expected):
    """Every 100 ms the page looks for the library. After 100 looks without it the cards say so, and the looking goes
    on, so a library that arrives late clears it. When the library is found, the cards already on the page are drawn,
    once, after the page has updated (a late library's chart areas are hidden until then)."""
    body = method_body(node_by_id(CHARTS_PAGE), "mounted() {")
    script = (CHARTS_WAIT_HARNESS.replace("LOOKS", str(looks)).replace("ARRIVES", str(arrives))
              .replace("BODY", json.dumps(body)))
    result = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == expected


def test_a_card_with_radar_readings_says_the_charts_did_not_load():
    page = node_by_id(CHARTS_PAGE)["format"]
    assert ('<p v-if="echartsMissing && item.details.radar_values.length > 0" class="chart-missing">'
            + CHARTS_MISSING + "</p>") in page
    assert page.count('<div v-show="!echartsMissing">') == 2  # the two chart areas give up their space
    # Declared in data(), or Vue keeps the flag without watching it and no card ever says so
    assert "echartsMissing: false" in method_body(node_by_id(CHARTS_PAGE), "data() {")
    assert "clearInterval(this.echartsTimer);" in method_body(node_by_id(CHARTS_PAGE), "unmounted() {")


# The dashboards' queries on the events table read a stretch of time through 0018's indexes, not the whole table

DAILY_CHART = "5f3716d2176c3ab4"   # ui-monitoring: query events, daily summary last 10 days in zone_capture
HOURLY_CHART = "928b71f25ce6e7b6"  # ui-monitoring: query events, 1-h counts last 36-h in zone_capture
BOUNDS = {DAILY_CHART: "frame_time > unixepoch('now', '-11 days')", HOURLY_CHART: "frame_time > unixepoch('now') - 36 * 3600"}
BY_FRAME_TIME = [DAILY_CHART, HOURLY_CHART, DAILY_COUNTS, SPEED_STATS, "158e6edae533bfdc", "12df4fdffa628238"]


def chart_query(node_id):
    [step] = run_functions([(node_by_id(node_id), {"payload": {}})], flow=dict(CAMERA))["results"]
    return step["result"]["topic"]


def events_plan(topic):
    con = sqlite3.connect(":memory:")
    con.executescript(SCHEMA_SQL.read_text())
    return " ".join(row[3] for row in con.execute("EXPLAIN QUERY PLAN " + topic) if "events" in row[3])


@needs_node
@pytest.mark.parametrize("node_id", BY_FRAME_TIME)
def test_a_dashboard_query_reads_only_its_stretch_of_events(node_id):
    assert events_plan(chart_query(node_id)) == "SEARCH events USING INDEX index_events_frame_time (frame_time>?)"


@needs_node
def test_the_movements_query_reads_only_its_stretch_of_events():
    [step] = run_functions([(node_by_id(MOVEMENTS_QUERY), {"payload": {"start": 1782889200, "end": 1796112000}})])["results"]
    assert "USING INDEX index_events_start_time" in events_plan(step["result"]["topic"])


@needs_node
@pytest.mark.parametrize("node_id", [DAILY_CHART, HOURLY_CHART], ids=["daily", "hourly"])
@pytest.mark.parametrize("zone, now", [("Africa/Cairo", "2026-05-03T02:30:00"), ("America/Los_Angeles", "2026-11-05T23:45:00"),
                                       ("Europe/Berlin", "2026-04-03T00:10:00"), ("Asia/Kolkata", "2026-07-01T12:00:00")])
def test_the_time_bound_leaves_out_no_event_the_chart_counts(clock_zone, node_id, zone, now):
    """The bound beside the chart's own condition is only there for the index. In Cairo on 24 April 2026 the clocks
    skip midnight, where a bound worked out as the day's start takes in an hour of the day before."""
    clock_zone(zone)
    con = sqlite3.connect(":memory:")
    con.executescript(SCHEMA_SQL.read_text())
    end = epoch(now, zone)
    con.executemany("INSERT INTO events (id, camera, label, frame_time, entered_zones) VALUES (?, 'camera_1_3fa9c2', 'car', ?, ?)",
                    [(str(n), end - n * 600 - 0.25, '["zone_capture"]') for n in range(12 * 144)])
    topic = chart_query(node_id)
    assert topic.count(BOUNDS[node_id]) == 1
    with_bound, without = (text.replace("'now'", f"'{utc_text(now, zone)}'")
                           for text in (topic, topic.replace(BOUNDS[node_id], "1")))
    # the first four columns: the hourly query's fifth, difference, is any one row's of the group, and nothing reads it
    rows, unbounded = ([row[:4] for row in con.execute(text)] for text in (with_bound, without))
    assert rows == unbounded and len(rows) == (10 if node_id == DAILY_CHART else 36)
