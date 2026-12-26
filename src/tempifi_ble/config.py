"""Names for sensors, kept in a TOML file."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

DEFAULT_PATH = Path("~/.config/tempifi/sensors.toml")

# macOS shows a UUID in place of the Bluetooth address.
_ADDRESS = re.compile(r"(?:[0-9A-F]{2}:){5}[0-9A-F]{2}|[0-9A-F]{8}(?:-[0-9A-F]{4}){3}-[0-9A-F]{12}")


class ConfigError(ValueError):
    """The sensor file is wrong, or does not have the sensor asked for."""


def is_address(text: str) -> bool:
    return _ADDRESS.fullmatch(text.upper()) is not None


def load_sensors(path: Path | str | None = None) -> dict[str, str]:
    """The {name: address} table of a sensor file.

    Without `path` this reads DEFAULT_PATH, and gives no sensors if that does not exist.
    """
    file = Path(path or DEFAULT_PATH).expanduser()
    try:
        sensors = tomllib.loads(file.read_text(encoding="utf-8-sig")).get("sensors")
    except FileNotFoundError:
        if path is None:
            return {}
        raise ConfigError(f"{file} does not exist") from None
    except ValueError as e:
        raise ConfigError(f"{file}: {e}") from None
    if not isinstance(sensors, dict):
        raise ConfigError(f"{file} has no [sensors] table")
    for name, address in sensors.items():
        if not isinstance(address, str) or not is_address(address):
            raise ConfigError(f"{file}: the address of {name!r} is not a Bluetooth address")
    return {name: address.upper() for name, address in sensors.items()}


def choose(wanted: list[str], sensors: dict[str, str]) -> list[tuple[str, str]]:
    """(label, address) for each name or address in `wanted`, or for every sensor if empty."""
    if not wanted:
        if not sensors:
            raise ConfigError(f"give a sensor's address, or list your sensors in {DEFAULT_PATH}")
        return list(sensors.items())
    names = {address: name for name, address in sensors.items()}
    chosen = []
    for want in wanted:
        if want in sensors:
            chosen.append((want, sensors[want]))
        elif is_address(want):
            chosen.append((names.get(want.upper(), want.upper()), want.upper()))
        else:
            raise ConfigError(f"no sensor is named {want!r}")
    return chosen
