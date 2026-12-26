"""Talk to a tempi.fi sensor with bleak."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from datetime import datetime, timezone

from bleak import BleakClient, BleakScanner
from bleak.backends.device import BLEDevice

from . import protocol
from .protocol import History, Reading


class HistoryError(RuntimeError):
    """The sensor was not found, or did not answer a history request."""


async def scan(seconds: float) -> AsyncIterator[tuple[BLEDevice, int, Reading | None]]:
    """Yield (device, rssi, reading) for tempi.fi broadcasts heard within `seconds`.

    Each sensor is yielded when first heard and again when its reading changes. The
    reading is None while the system's Bluetooth stack offers several and the newest
    cannot be told apart, which lasts a minute at most.
    """
    heard: asyncio.Queue = asyncio.Queue()
    seen: dict[str, dict[int, bytes]] = {}

    def on_advert(device, advert) -> None:
        if protocol.ADVERTISED_SERVICE not in advert.service_uuids:
            return
        now = dict(advert.manufacturer_data)
        before = seen.get(device.address)
        seen[device.address] = now
        new = [v for k, v in now.items() if before is None or before.get(k) != v]
        reading = protocol.parse_manufacturer_data(new[0]) if len(new) == 1 else None
        if before is None or reading:
            heard.put_nowait((device, advert.rssi, reading))

    loop = asyncio.get_running_loop()
    deadline = loop.time() + seconds
    async with BleakScanner(on_advert):
        while (left := deadline - loop.time()) > 0:
            try:
                yield await asyncio.wait_for(heard.get(), left)
            except asyncio.TimeoutError:
                return


async def fetch_history(sensor: BLEDevice | str, count: int, timeout: float = 30) -> History:
    """Ask a sensor for its newest `count` readings, one a minute, over one connection.

    `sensor` is a device from `scan`, or its address (on macOS, the identifier that macOS
    shows in place of an address). `timeout` is the longest wait for each of finding,
    connecting, sending the request, and the next data. The sensor may send fewer readings
    than asked for.
    Raises HistoryError if the sensor is not heard, stops answering or drops the connection,
    and BleakError or TimeoutError if connecting or asking fails.
    """
    request = protocol.history_request(count)
    if isinstance(sensor, str):
        address = sensor
        sensor = await BleakScanner.find_device_by_address(address, timeout=timeout)
        if sensor is None:
            raise HistoryError(f"{address} was not heard within {timeout:g} s")

    data = bytearray()
    done, lost = asyncio.Event(), asyncio.Event()
    finished = False
    received = None

    def check() -> None:
        if finished and protocol.history_complete(data):
            done.set()

    def on_data(_, value: bytearray) -> None:
        nonlocal received
        # The age in the header counts back from the start of the reply.
        received = received or datetime.now(timezone.utc)
        data.extend(value)
        check()

    def on_status(_, value: bytearray) -> None:
        nonlocal finished
        finished = finished or protocol.is_history_done(value)
        check()

    async with BleakClient(sensor, lambda _: lost.set(), timeout=timeout) as client:
        async with asyncio.timeout(timeout):
            await client.start_notify(protocol.STATUS, on_status)
            await client.start_notify(protocol.HISTORY, on_data)
            await client.write_gatt_char(protocol.COMMAND, request, response=True)
        waits = [asyncio.create_task(e.wait()) for e in (done, lost)]
        try:
            before = -1
            while len(data) > before and not (done.is_set() or lost.is_set()):
                before = len(data)
                await asyncio.wait(waits, timeout=timeout, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in waits:
                task.cancel()
        if not done.is_set():
            why = "the connection was lost" if lost.is_set() else "the sensor stopped answering"
            raise HistoryError(f"{why} after {len(data)} bytes")
    history = protocol.parse_history(bytes(data), received)
    if not history.readings:
        raise HistoryError("the sensor sent no readings")
    return history
