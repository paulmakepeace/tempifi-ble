"""The bytes a tempi.fi sensor sends and accepts. No Bluetooth in here."""

from __future__ import annotations

import struct
from dataclasses import dataclass
from datetime import datetime, timedelta

_BASE = "efaa{:04x}-7777-772e-7465-6d70692e6669"
ADVERTISED_SERVICE = _BASE.format(0x0000)
COMMAND = _BASE.format(0x2000)
STATUS = _BASE.format(0x2001)
HISTORY = _BASE.format(0x2030)

# The only command ever seen from the vendor's app. Others are unknown and could
# change or erase something in the sensor, so this library sends no other.
_GET_HISTORY = 0x20

INTERVAL = timedelta(minutes=1)

_HEADER = struct.Struct("<HHHH")
_SAMPLE = struct.Struct("<HH")


class ProtocolError(ValueError):
    """The sensor sent something this library does not understand."""


@dataclass(frozen=True)
class Reading:
    """One reading. `time` is None when only the sensor's own order is known."""

    temperature_c: float
    humidity: float
    time: datetime | None = None

    @property
    def temperature_f(self) -> float:
        return self.temperature_c * 9 / 5 + 32


@dataclass(frozen=True)
class History:
    readings: tuple[Reading, ...]  # oldest first
    age_s: int  # how old the newest reading was when it was sent


def _reading(humidity: int, temperature: int, time: datetime | None = None) -> Reading:
    # The conversions of Sensirion's SHT2x sensors.
    return Reading(-46.85 + 175.72 * temperature / 65536, -6 + 125 * humidity / 65536, time)


def parse_manufacturer_data(value: bytes) -> Reading | None:
    """Decode the four bytes after the "company ID" of a broadcast, or None.

    That ID is not a company: it changes with every reading. A Bluetooth stack that
    merges broadcasts (BlueZ does) therefore keeps old readings under old IDs, and only
    the entry that has just appeared is current. `scan` takes care of this.
    """
    return _reading(*_SAMPLE.unpack(value)) if len(value) == _SAMPLE.size else None


def history_request(count: int) -> bytes:
    """The command that asks for the newest `count` readings.

    A sensor that holds fewer sends all it has.
    """
    if not 1 <= count < 2**32:
        raise ValueError(f"count must be from 1 to {2**32 - 1}")
    return struct.pack("<BI", _GET_HISTORY, count)


def is_history_done(status: bytes) -> bool:
    return status[:1] == bytes([_GET_HISTORY])


def history_complete(data: bytes) -> bool:
    """True once `data`, the joined notifications, holds every reading its header promises."""
    if len(data) < _HEADER.size:
        return False
    count = _HEADER.unpack_from(data)[0]
    return len(data) >= _HEADER.size + count * _SAMPLE.size


def parse_history(data: bytes, received: datetime | None = None) -> History:
    """Decode the joined history notifications.

    `received` is when they arrived; with it, every reading gets a time.
    """
    if not history_complete(data):
        raise ProtocolError(f"history cut short at {len(data)} bytes")
    count, age_s, _slot, _ = _HEADER.unpack_from(data)
    end = _HEADER.size + count * _SAMPLE.size
    if data[end:].strip(b"\xff"):
        raise ProtocolError("unexpected bytes after the last reading")
    newest = received - timedelta(seconds=age_s) if received else None
    return History(
        tuple(
            _reading(h, t, newest - (count - 1 - i) * INTERVAL if newest else None)
            for i, (h, t) in enumerate(_SAMPLE.iter_unpack(data[_HEADER.size : end]))
        ),
        age_s,
    )
