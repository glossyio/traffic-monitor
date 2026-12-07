"""The device id: one value in the devicetree's rule, Node-RED's env file, and the manifest; a start step that converts
old rows; and no deployment row that holds the serial number.

The serial and the id never leave the Pi: each comparison runs there and sends back true, the names of the values
that differ, or counts.
"""

import json
import shlex

from devpi_checks import require_pii_free

# The rule, as the installer's set_vars.yml applies it to the devicetree's serial (its last byte, a NUL, dropped).
RULE = """
import hashlib
serial = open('/sys/firmware/devicetree/base/serial-number', 'rb').read()[:-1].decode('ascii').strip().lower()
device_id = ('tm-' + hashlib.sha256(('traffic-monitor device id v1:' + serial).encode()).hexdigest()[:16]
             if serial else '')
"""

SAME_ID = RULE + """
import json, subprocess, sys
line = subprocess.run(['grep', '^TM_DEVICE_ID=', sys.argv[1]], capture_output=True, text=True).stdout.splitlines()
env_id = line[-1].split('=', 1)[1].strip() if line else None
manifest_id = json.load(open('/etc/traffic-monitor/manifest.json')).get('device_id')
differ = [name for name, value in (('env', env_id), ('manifest', manifest_id)) if value != device_id]
print(json.dumps(True if device_id and not differ else differ or ['rule']))
"""

ROWS = RULE + """
import json, sqlite3, sys
con = sqlite3.connect('file:' + sys.argv[1] + '?mode=ro', uri=True)
serial_rows = con.execute('SELECT COUNT(*) FROM deployment WHERE deviceName = ?', (serial,)).fetchone()[0]
open_rows = con.execute('SELECT COUNT(*) FROM deployment WHERE entryEndDateTime IS NULL').fetchone()[0]
open_with_id = con.execute('SELECT COUNT(*) FROM deployment WHERE entryEndDateTime IS NULL AND deviceName = ?',
                           (device_id,)).fetchone()[0]
print(json.dumps({'serial_rows': serial_rows, 'open_rows': open_rows, 'open_with_id': open_with_id,
                  'has_id': bool(device_id)}))
"""


def on_pi(host, script, *args):
    with host.sudo():
        output = host.check_output(f"python3 -c {shlex.quote(script)} " + " ".join(map(shlex.quote, args)))
    return json.loads(output)


def test_the_unit_has_one_device_id(host, codedir):
    """The id worked out from the devicetree's serial, the env file's TM_DEVICE_ID line, and the manifest's device_id
    are one value."""
    answer = on_pi(host, SAME_ID, f"{codedir}/node-red-tm/node-red-tm.env")
    assert answer is True, f"these differ from the id the rule gives: {answer}"


def test_node_red_converts_old_rows_before_it_starts(host):
    with host.sudo():
        starts = host.check_output("systemctl show node-red-tm.service -p ExecStartPre")
    assert "tmdb_device_id.py" in starts, "node-red-tm.service has no start line that runs tmdb_device_id.py"


def test_no_deployment_row_holds_the_serial(host, expect, codedir):
    require_pii_free(expect, reads="tmdb.sqlite")
    counts = on_pi(host, ROWS, f"{codedir}/node-red-tm/db/tmdb.sqlite")
    assert counts["has_id"], "the rule gives no id: the devicetree has no serial"
    assert counts["serial_rows"] == 0, f"{counts['serial_rows']} deployment rows hold the serial number"
    assert counts["open_with_id"] == counts["open_rows"], (
        f"{counts['open_rows'] - counts['open_with_id']} of {counts['open_rows']} open rows don't hold the device id")
