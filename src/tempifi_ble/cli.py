"""The tempifi command."""

from __future__ import annotations

import argparse
import asyncio
import csv
import itertools
import sys
from pathlib import Path

from bleak.exc import BleakError

from . import config, protocol
from .client import HistoryError, fetch_history, scan


class _Help(argparse.HelpFormatter):
    """argparse's help, with its headings capitalized."""

    def add_usage(self, usage, actions, groups, prefix=None):
        super().add_usage(usage, actions, groups, "Usage: " if prefix is None else prefix)

    def start_section(self, heading):
        super().start_section(heading and heading.capitalize())


def _show(reading: protocol.Reading | None) -> str:
    if reading is None:
        return "reading not known yet"
    return (f"{reading.temperature_c:6.2f} C  {reading.temperature_f:6.2f} F  "
            f"{reading.humidity:5.1f} % humidity")


def _print_config_lines(new: list[str], sensors: dict[str, str], file: str) -> None:
    """What to paste into the config file to name the sensors that are not in it."""
    print(f"\nTo name {'this sensor' if len(new) == 1 else 'these sensors'}, "
          f"put this in {file} and change the names to suit:\n")
    if not sensors:
        print("[sensors]")
    free = (f"sensor{n}" for n in itertools.count(1) if f"sensor{n}" not in sensors)
    for name, address in zip(free, new):
        print(f'{name} = "{address}"')


async def _scan(args: argparse.Namespace) -> int:
    # A scan is how that file gets its first lines, so it may not exist yet.
    missing = args.config and not Path(args.config).expanduser().exists()
    sensors = {} if missing else config.load_sensors(args.config)
    names = {address: name for name, address in sensors.items()}
    new: list[str] = []
    found = False
    async for device, rssi, reading in scan(args.seconds):
        found = True
        name = names.get(device.address.upper(), "")
        if not name and device.address not in new:
            new.append(device.address)
        print(f"{device.address}  {rssi:4d} dBm  {_show(reading)}  {name}".rstrip(), flush=True)
    if not found:
        print("no tempi.fi sensor heard", file=sys.stderr)
    if new:
        _print_config_lines(new, sensors, args.config or str(config.DEFAULT_PATH))
    return 0 if found else 1


async def _history(args: argparse.Namespace) -> int:
    chosen = config.choose(args.sensors, config.load_sensors(args.config))
    protocol.history_request(args.count)  # refuse a bad count before any connection
    out = csv.writer(sys.stdout, delimiter="," if args.csv else "\t", lineterminator="\n")
    out.writerow(["sensor", "time", "temperature_c", "temperature_f", "humidity_percent"])
    failed = False
    for label, address in chosen:
        try:
            history = await fetch_history(address, args.count, args.timeout)
        except (HistoryError, protocol.ProtocolError, BleakError, OSError) as e:
            print(f"tempifi: {label}: {str(e) or type(e).__name__}", file=sys.stderr)
            failed = True
            continue
        if len(history.readings) < args.count:
            print(f"tempifi: {label}: sent {len(history.readings)} of {args.count} readings",
                  file=sys.stderr)
        for r in history.readings:
            out.writerow([label, r.time.astimezone().isoformat(" ", "seconds"),
                          f"{r.temperature_c:.2f}", f"{r.temperature_f:.2f}", f"{r.humidity:.1f}"])
        sys.stdout.flush()
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="tempifi", formatter_class=_Help, description="Read tempi.fi Bluetooth sensors.",
        epilog="Each command has its own help: tempifi scan -h, tempifi history -h.")
    parser.add_argument("--config", metavar="FILE",
                        help=f"the file that names your sensors (default {config.DEFAULT_PATH})")
    commands = parser.add_subparsers(title="commands", required=True, metavar="command")

    p = commands.add_parser("scan", formatter_class=_Help,
                            help="find sensors and print their temperature and humidity readings",
                            description="Listen for sensors and print their temperature and "
                                        "humidity readings, then the config lines for those that "
                                        "have no name yet.")
    p.add_argument("-s", "--seconds", type=float, default=15, help="how long to listen (default 15)")
    p.set_defaults(run=_scan)

    p = commands.add_parser("history", formatter_class=_Help,
                            help="fetch stored one-minute temperature and humidity readings",
                            description="Fetch stored one-minute temperature and humidity "
                                        "readings, as a tab-separated table. Times are local, "
                                        "with their offset from UTC.")
    p.add_argument("sensors", nargs="*", metavar="sensor",
                   help="a name from the config file, or an address as printed by scan "
                        "(default: every sensor in the config file)")
    p.add_argument("-n", "--count", type=int, default=60,
                   help="how many of the newest temperature and humidity readings to fetch from "
                        "each sensor "
                        "(default 60); a sensor that holds fewer sends all it has")
    p.add_argument("--csv", action="store_true", help="separate the columns with commas, not tabs")
    p.add_argument("--timeout", type=float, default=30,
                   help="longest wait, in seconds, to find, to connect and for data (default 30)")
    p.set_defaults(run=_history)

    args = parser.parse_args(argv)
    try:
        return asyncio.run(args.run(args))
    except (BleakError, OSError, ValueError) as e:
        print(f"tempifi: {str(e) or type(e).__name__}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
