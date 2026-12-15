"""Command line for tm-control. On a device, run it as `tm-control <command>`."""

import argparse
import json
import logging
import os
from pathlib import Path

from tm_control.core import migrate


def serve():
    """Run the web app. The TM_CONTROL_* environment variables configure it (see core/settings.py)."""
    # Imported here so that `migrate` keeps working even if the web dependencies are broken.
    import uvicorn

    from tm_control.app import create_app
    from tm_control.core.settings import Settings
    from tm_control.modules.cameras.reference import HideTickets

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    logging.getLogger("uvicorn.access").addFilter(HideTickets())
    settings = Settings.from_env()
    app = create_app(settings)
    log = logging.getLogger(__name__)
    try:
        removed, deleted = app.state.pictures.sweep()  # before anything is served
    except Exception as e:  # whatever it was, the login must come up; the next start sweeps again
        log.error("pictures sweep failed: %s", type(e).__name__)  # the class only: the text holds a path
    else:
        log.info("pictures sweep: %d entries removed, %d rows deleted", removed, deleted)
    try:
        folders = app.state.handover.clear()  # no download waits across a start
    except Exception as e:  # the same: the login must come up, and the next start clears again
        log.error("pictures handover clear failed: %s", type(e).__name__)
    else:
        log.info("pictures handover: %d folders removed", folders)
    if not settings.fake:
        app.state.config_watch.start()  # a daemon thread; its first run comes at once
        app.state.setup_poster.start()  # the same, so it ends with the process
        app.state.feed_recovery.start()  # the same; its first reading comes 30 seconds after the start
        app.state.picture_taker.start()  # the same: it drops the takes of another power-on first
    elif os.environ.get("TM_CONTROL_FAKE_PICTURES") == "1":  # screenshots: the takes run, every wait divided by 60
        app.state.picture_taker.start()
    uvicorn.run(
        app,
        host=settings.host,
        port=settings.port,
        proxy_headers=True,
        forwarded_allow_ips="127.0.0.1",
        log_config=None,
    )
    return 0


# The same default as the web app's secrets_dir setting (core/settings.py)
DEFAULT_SECRETS_DIR = "/etc/traffic-monitor/secrets"


def run_migrate(args):
    """Run each migration step whose file was given, in this order, and return the highest exit code."""
    secrets_dir = args.secrets_dir or Path(os.environ.get("TM_CONTROL_SECRETS_DIR") or DEFAULT_SECRETS_DIR)
    codes = []
    if args.frigate_config:
        codes.append(migrate.run(args.frigate_config, dry_run=args.dry_run))
    if args.node_red_config:
        codes.append(migrate.run_node_red(args.node_red_config, secrets_dir, dry_run=args.dry_run))
    if args.node_red_headings:
        codes.append(migrate.run_node_red_headings(args.node_red_headings, dry_run=args.dry_run))
    if args.node_red_cosine:
        codes.append(migrate.run_node_red_cosine(args.node_red_cosine, dry_run=args.dry_run))
    if args.node_red_street:
        codes.append(migrate.run_node_red_street(args.node_red_street, dry_run=args.dry_run))
    if args.node_red_radar_settings:
        codes.append(migrate.run_node_red_radar_settings(args.node_red_radar_settings, dry_run=args.dry_run))
    if args.node_red_coordinates:
        codes.append(migrate.run_node_red_coordinates(args.node_red_coordinates, dry_run=args.dry_run))
    if args.plate_recognizer_env:
        codes.append(migrate.run_plate_recognizer_env(args.plate_recognizer_env, secrets_dir, dry_run=args.dry_run))
    if args.frigate_env:
        codes.append(migrate.run_frigate_env(args.frigate_env, secrets_dir, dry_run=args.dry_run))
    return max(codes)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="tm-control", description="Traffic Monitor control app")
    commands = parser.add_subparsers(dest="command", required=True)

    migrate_parser = commands.add_parser("migrate", help="update config files from older installs")
    migrate_parser.add_argument("--frigate-config", type=Path, help="path to Frigate's config.yml")
    migrate_parser.add_argument(
        "--node-red-config",
        type=Path,
        help="path to Node-RED's config.yml: move its secrets out and update the deployment keys (the installer's "
        "pass; never a bearing or a sensor's own lat and lon)",
    )
    migrate_parser.add_argument(
        "--node-red-headings",
        type=Path,
        help="path to Node-RED's config.yml: turn each old bearing into heading_deg, and nothing else (Node-RED's "
        "start runs this before any flow does; it needs no secrets)",
    )
    migrate_parser.add_argument(
        "--node-red-cosine",
        type=Path,
        help="path to Node-RED's config.yml: move a hand-set ^/ cosine angle from a radar's opt_api_commands_array "
        "into its cosine_inbound_deg / cosine_outbound_deg (Node-RED's start runs this before any flow does; it "
        "needs no secrets)",
    )
    migrate_parser.add_argument(
        "--node-red-street",
        type=Path,
        help="path to Node-RED's config.yml: rename the street's keys lanes_toward, lanes_away and toward_side to "
        "lanes_inbound, lanes_outbound and inbound_side (Node-RED's start runs this before any flow does; it needs "
        "no secrets)",
    )
    migrate_parser.add_argument(
        "--node-red-radar-settings",
        type=Path,
        help="path to Node-RED's config.yml: move a hand-set R>, M>, or speed unit command from a radar's "
        "opt_api_commands_array into its speed_min, magnitude_min, or speed_unit (Node-RED's start runs this after "
        "the cosine step and before any flow; it needs no secrets)",
    )
    migrate_parser.add_argument(
        "--node-red-coordinates",
        type=Path,
        help="path to Node-RED's config.yml: remove lat and lon from every sensor's own deployment block, and nothing "
        "else (Node-RED's start runs this before any flow does; it needs no secrets)",
    )
    migrate_parser.add_argument(
        "--plate-recognizer-env",
        type=Path,
        help="path to plate-recognizer.env: move a TOKEN and LICENSE_KEY typed into it to the secret files",
    )
    migrate_parser.add_argument(
        "--frigate-env",
        type=Path,
        help="path to frigate.env: move a PLUS_API_KEY typed into it to the secret files",
    )
    migrate_parser.add_argument(
        "--secrets-dir",
        type=Path,
        help=f"the device's secrets directory (default: TM_CONTROL_SECRETS_DIR, or {DEFAULT_SECRETS_DIR})",
    )
    migrate_parser.add_argument("--dry-run", action="store_true", help="report what would change without writing")

    commands.add_parser(
        "serve",
        help="run the web app",
        description="Run the web app. TM_CONTROL_BIND (default 127.0.0.1:8090) and the other TM_CONTROL_* "
        "environment variables configure it.",
    )

    commands.add_parser(
        "claim-status", help="print whether the device is claimed", description="Print claimed or unclaimed."
    )
    commands.add_parser(
        "seal-facts",
        help="the seal's own: print what the control app's records hold, as JSON",
        description="Print one JSON line of counts and switches from the control app's records, for tm-control seal, "
        "which runs it as a child so that root never opens the records. Holds no name, place, or secret.",
    )
    commands.add_parser(
        "set-setup-code",
        help="store the setup code read from stdin (unclaimed devices only)",
        description="Read the setup code from one line of stdin and store its hash while the device is unclaimed. "
        "Prints stored, or prints claimed and exits 3 when the device is already claimed.",
    )
    reset_parser = commands.add_parser(
        "reset-admin",
        help="delete every user and print a new setup code (run with sudo)",
        description="Unclaim the device: delete every user and print a new setup code for claiming it again. "
        "Must run as root.",
    )
    reset_parser.add_argument(
        "--setup-code-file",
        type=Path,
        help="where to keep the root-only copy of the code (default: /etc/traffic-monitor/setup-code, "
        "or TM_CONTROL_SETUP_CODE_FILE)",
    )

    card_parser = commands.add_parser(
        "card",
        help="print the device's card: its hotspot name and password and its setup code (run with sudo)",
        description="Print the device's hostname and addresses, its hotspot's name and password, and its setup code "
        "(or that it is already claimed). Must run as root.",
    )
    card_parser.add_argument("--json", action="store_true", help="print the same values as JSON")
    card_parser.add_argument(
        "--unclaimed-only",
        action="store_true",
        help="print nothing and exit 3 when the device is already claimed",
    )

    seal_parser = commands.add_parser(
        "seal",
        help="return a tested unit to its as-installed state, print its card, and power it down (run with sudo)",
        description="Remove what testing left on this unit, check it, print its card once as one line of JSON, and "
        "after the answer printed, remove the bench login, turn SSH off, and power the unit down. Must run as root, "
        "from a session on the unit. It removes data for good.",
    )
    seal_parser.add_argument("--name", required=True, help="this unit's name, which must be its hostname")
    seal_parser.add_argument("--bench-login", metavar="NAME", help="the account used for testing, removed in the last step")
    seal_parser.add_argument(
        "--used-unit", action="store_true", help="the unit has recorded traffic or been used at a place: seal it anyway"
    )
    seal_parser.add_argument("--in-unit", action="store_true", help=argparse.SUPPRESS)

    commands.add_parser(
        "fake-reset",
        help="start the fake device over, unclaimed, and print its setup code (fake mode only)",
        description="With TM_CONTROL_FAKE=1, delete the fake device's state (by default in ./.tm-control-fake/state) "
        "and print a new setup code. Refuses outside fake mode.",
    )
    commands.add_parser(
        "dump-openapi",
        help="print the API's OpenAPI document as JSON (for development)",
        description="Print the OpenAPI document the UI's client is typed from. Builds the app in fake mode with "
        "throwaway state, so it needs no device files.",
    )

    args = parser.parse_args(argv)
    if args.command == "migrate":
        if not (args.frigate_config or args.node_red_config or args.node_red_headings or args.node_red_cosine
                or args.node_red_street or args.node_red_radar_settings or args.node_red_coordinates
                or args.plate_recognizer_env or args.frigate_env):
            migrate_parser.error(
                "give at least one of --frigate-config, --node-red-config, --node-red-headings, "
                "--node-red-cosine, --node-red-street, --node-red-radar-settings, --node-red-coordinates, "
                "--plate-recognizer-env, --frigate-env"
            )
        return run_migrate(args)
    if args.command == "serve":
        return serve()
    if args.command == "dump-openapi":
        from tm_control import fake

        print(json.dumps(fake.openapi_document(), indent=2))
        return 0
    # Imported here, like serve's imports, so that `migrate` doesn't need the auth dependencies.
    from tm_control.core import claim_cli
    from tm_control.core.settings import Settings

    settings = Settings.from_env()
    if args.command == "fake-reset":
        from tm_control import fake

        return claim_cli.run(fake.reset, settings)
    if args.command == "claim-status":
        return claim_cli.run(claim_cli.claim_status, settings)
    if args.command == "seal-facts":
        from tm_control.seal import facts

        return claim_cli.run(facts.print_state_facts, settings)
    if args.command == "set-setup-code":
        return claim_cli.run(claim_cli.set_setup_code, settings)
    if args.command == "reset-admin":
        return claim_cli.run(claim_cli.reset_admin, settings, setup_code_file=args.setup_code_file)
    if args.command == "card":
        from tm_control.core import card

        return claim_cli.run(card.card, settings, as_json=args.json, unclaimed_only=args.unclaimed_only)
    if args.command == "seal":
        from tm_control.seal import command

        return command.seal(settings, name=args.name, bench_login=args.bench_login, used_unit=args.used_unit,
                            in_unit=args.in_unit)
    return 2
