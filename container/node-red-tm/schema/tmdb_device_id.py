#!/usr/bin/env python3
"""Put the device id in place of the Raspberry Pi's serial number in deployment rows that still hold it.

On the device this runs as ExecStartPre of node-red-tm.service, after the migrations and before any flow runs, at every
start: after the first time it finds no row, and a database put back from an older copy is converted at the next
start. It reads two lines of node-red-tm.env, TM_RPI_SN and TM_DEVICE_ID, and changes only deployment.deviceName. The
env file holds secrets, so nothing from it is printed: the script prints a count, or a key's name. It uses only the
standard library because it runs with the system python3, outside any venv.
"""

import argparse
import re
import sqlite3
import sys
from pathlib import Path

DEVICE_ID = re.compile(r"tm-[0-9a-f]{16}")
KEYS = ("TM_RPI_SN", "TM_DEVICE_ID")


def log(message):
    print(f"tmdb-device-id: {message}", file=sys.stderr, flush=True)


def read_env(path):
    """The two keys' values: a line counts when the text before its first "=" is exactly the key; the last wins."""
    values = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        key, sep, value = line.partition("=")
        if sep and key in KEYS:
            values[key] = value.strip()
    return values


def replace(db, serial, device_id):
    """Replace the serial with the id in one transaction; return how many rows changed."""
    con = sqlite3.connect(Path(db).resolve().as_uri() + "?mode=rw", uri=True, timeout=20)
    try:
        with con:
            cursor = con.execute("UPDATE deployment SET deviceName = :device_id WHERE deviceName = :serial",
                                 {"device_id": device_id, "serial": serial})
            return cursor.rowcount
    finally:
        con.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", type=Path, required=True,
                        help="database file, e.g. /opt/traffic-monitor/node-red-tm/db/tmdb.sqlite")
    parser.add_argument("--env", type=Path, required=True,
                        help="Node-RED's env file, e.g. /opt/traffic-monitor/node-red-tm/node-red-tm.env")
    args = parser.parse_args(argv)
    try:
        values = read_env(args.env)
    except (OSError, UnicodeDecodeError):
        log("nothing to do: no env file")
        return 0
    serial, device_id = values.get("TM_RPI_SN", ""), values.get("TM_DEVICE_ID", "")
    if not serial:
        log("nothing to do: TM_RPI_SN is not set")
        return 0
    if not DEVICE_ID.fullmatch(device_id):
        log("nothing to do: TM_DEVICE_ID is not a device id")
        return 0
    if serial == device_id:
        log("nothing to do: TM_RPI_SN and TM_DEVICE_ID are the same")
        return 0
    try:
        args.db.stat()
    except FileNotFoundError:
        log("nothing to do: no database yet")
        return 0
    except OSError as error:
        log(f"ERROR: {type(error).__name__}")
        return 1
    try:
        changed = replace(args.db, serial, device_id)
    except (sqlite3.Error, OSError) as error:
        log(f"ERROR: {type(error).__name__}")
        return 1
    if changed:
        log(f"replaced the serial number in {changed} deployment rows")
    else:
        log("no deployment row holds the serial number")
    return 0


if __name__ == "__main__":
    sys.exit(main())
