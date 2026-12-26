import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from tempifi_ble import cli, client, protocol
from test_protocol import NINE

DONE = b"\x20" + bytes(9)
DEVICE = SimpleNamespace(address="AA:BB:CC:DD:EE:FF")


class Sensor:
    """Stands in for BleakClient."""

    script = ()
    writes = []

    def __init__(self, device, on_lost, timeout):
        self.on_lost, self.notify = on_lost, {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        self.on_lost(self)

    async def start_notify(self, uuid, callback):
        self.notify[uuid] = callback

    async def write_gatt_char(self, uuid, value, response):
        assert set(self.notify) == {protocol.STATUS, protocol.HISTORY}
        Sensor.writes.append((uuid, bytes(value), response))
        for what in self.script:
            if what == "lost":
                self.on_lost(self)
            else:
                self.notify[what[0]](None, bytearray(what[1]))


@pytest.fixture
def sensor(monkeypatch):
    monkeypatch.setattr(client, "BleakClient", Sensor)
    Sensor.writes = []
    return Sensor


PAGES = [(protocol.HISTORY, NINE[i : i + 20]) for i in range(0, 60, 20)]


def test_fetch_sends_only_the_apps_command(sensor):
    sensor.script = [*PAGES, (protocol.STATUS, DONE)]
    history = asyncio.run(client.fetch_history(DEVICE, 9))
    assert len(history.readings) == 9
    assert sensor.writes == [(protocol.COMMAND, bytes.fromhex("2009000000"), True)]


def test_end_message_before_the_last_page(sensor):
    sensor.script = [*PAGES[:2], (protocol.STATUS, DONE), PAGES[2]]
    assert len(asyncio.run(client.fetch_history(DEVICE, 9)).readings) == 9


@pytest.mark.parametrize("script, why", [
    ([PAGES[0], "lost"], "connection was lost after 20 bytes"),
    (PAGES[:2], "stopped answering after 40 bytes"),
    (PAGES, "stopped answering after 60 bytes"),
])
def test_incomplete_history_is_an_error(sensor, script, why):
    sensor.script = script
    with pytest.raises(client.HistoryError, match=why):
        asyncio.run(client.fetch_history(DEVICE, 9, timeout=0.05))


def test_sensor_not_heard(monkeypatch, capsys):
    async def nothing(address, timeout):
        return None

    monkeypatch.setattr(client.BleakScanner, "find_device_by_address", nothing)
    assert cli.main(["history", "AA:BB:CC:DD:EE:FF", "--timeout", "1"]) == 1
    assert "not heard within 1 s" in capsys.readouterr().err


def test_scan_yields_only_what_is_new(monkeypatch):
    a, b, c = (bytes.fromhex(h) for h in ("ada99e31", "dca79e31", "dca38931"))
    ours, other = [protocol.ADVERTISED_SERVICE], ["1234"]
    adverts = [
        (other, {1: a}),
        (ours, {1: a, 2: b}),
        (ours, {1: a, 2: b}),
        (ours, {1: a, 2: b, 3: c}),
    ]

    class Scanner:
        def __init__(self, callback):
            self.callback = callback

        async def __aenter__(self):
            for uuids, data in adverts:
                self.callback(DEVICE, SimpleNamespace(
                    service_uuids=uuids, manufacturer_data=data, rssi=-80))

        async def __aexit__(self, *_):
            pass

    monkeypatch.setattr(client, "BleakScanner", Scanner)

    async def run():
        return [r async for _, _, r in client.scan(0.05)]

    first, second = asyncio.run(run())
    assert first is None
    assert second == protocol.parse_manufacturer_data(c)


def test_empty_history_is_an_error(sensor):
    sensor.script = [(protocol.HISTORY, bytes(6) + b"\xff" * 14), (protocol.STATUS, DONE)]
    with pytest.raises(client.HistoryError, match="sent no readings"):
        asyncio.run(client.fetch_history(DEVICE, 9))


def test_slow_transfer_is_not_a_timeout(sensor, monkeypatch):
    async def write(self, uuid, value, response):
        async def send():
            for what, value in [*PAGES, (protocol.STATUS, DONE)]:
                await asyncio.sleep(0.06)
                self.notify[what](None, bytearray(value))

        self.sending = asyncio.create_task(send())

    monkeypatch.setattr(Sensor, "write_gatt_char", write)
    assert len(asyncio.run(client.fetch_history(DEVICE, 9, timeout=0.15)).readings) == 9


def test_failures_and_short_answers_are_reported(monkeypatch, capsys):
    async def refuse(*_):
        raise TimeoutError

    monkeypatch.setattr(cli, "fetch_history", refuse)
    assert cli.main(["history", DEVICE.address]) == 1
    assert capsys.readouterr().err == f"tempifi: {DEVICE.address}: TimeoutError\n"

    async def short(*_):
        return protocol.parse_history(NINE, datetime.now(timezone.utc))

    monkeypatch.setattr(cli, "fetch_history", short)
    assert cli.main(["history", DEVICE.address, "-n", "60"]) == 0
    assert "sent 9 of 60 readings" in capsys.readouterr().err


@pytest.mark.parametrize("call", ["start_notify", "write_gatt_char"])
def test_call_that_never_returns(sensor, monkeypatch, call):
    async def hang(*_, **__):
        await asyncio.sleep(1)

    monkeypatch.setattr(Sensor, call, hang)
    with pytest.raises(TimeoutError):
        asyncio.run(client.fetch_history(DEVICE, 9, timeout=0.05))
