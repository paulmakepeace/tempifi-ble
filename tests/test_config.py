from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from tempifi_ble import cli, client, config, protocol
from test_protocol import NINE

FREEZER, FRIDGE = "AA:BB:CC:DD:EE:01", "AA:BB:CC:DD:EE:02"
MAC_ID = "01234567-89AB-CDEF-0123-456789ABCDEF"


@pytest.fixture
def sensors(tmp_path):
    file = tmp_path / "sensors.toml"
    file.write_text(f'[sensors]\nfreezer = "{FREEZER.lower()}"\n"garage fridge" = "{FRIDGE}"\n')
    return str(file)


@pytest.fixture
def fetched(monkeypatch):
    asked = []

    async def fetch(address, count, timeout):
        asked.append(address)
        if address == FREEZER:
            raise client.HistoryError("not heard")
        return protocol.parse_history(NINE, datetime(2026, 1, 2, 3, 4, 25, tzinfo=timezone.utc))

    monkeypatch.setattr(cli, "fetch_history", fetch)
    return asked


def test_every_sensor_is_read_even_if_one_fails(sensors, fetched, capsys):
    assert cli.main(["--config", sensors, "history", "-n", "9", "--csv"]) == 1
    assert fetched == [FREEZER, FRIDGE]
    out, err = capsys.readouterr()
    lines = out.splitlines()
    assert len(lines) == 10
    assert lines[0] == "sensor,time,temperature_c,temperature_f,humidity_percent"
    assert err == "tempifi: freezer: not heard\n"


def test_one_sensor_by_name(sensors, fetched, capsys):
    assert cli.main(["--config", sensors, "history", "garage fridge"]) == 0
    assert fetched == [FRIDGE]
    header, first, *_ = (line.split("\t") for line in capsys.readouterr().out.splitlines())
    assert header == ["sensor", "time", "temperature_c", "temperature_f", "humidity_percent"]
    assert first[0] == "garage fridge"
    assert datetime.fromisoformat(first[1]) == datetime(2026, 1, 2, 2, 56, 5, tzinfo=timezone.utc)
    assert first[3:] == ["13.16", "76.4"]


def test_bad_count_connects_to_nothing(sensors, fetched, capsys):
    assert cli.main(["--config", sensors, "history", "-n", "0"]) == 1
    assert fetched == []
    assert "count must be from 1" in capsys.readouterr().err


def test_choose():
    known = {"freezer": FREEZER}
    assert config.choose([FREEZER.lower()], known) == [("freezer", FREEZER)]
    assert config.choose([MAC_ID], known) == [(MAC_ID, MAC_ID)]
    with pytest.raises(config.ConfigError, match="no sensor is named 'frezer'"):
        config.choose(["frezer"], known)
    with pytest.raises(config.ConfigError, match="give a sensor's address"):
        config.choose([], {})


@pytest.mark.parametrize("text, why", [
    ("", r"no \[sensors\] table"),
    ("sensors = 3", r"no \[sensors\] table"),
    ('[sensors]\nfreezer = "upstairs"', "'freezer' is not a Bluetooth address"),
    ("[sensors", "sensors.toml: "),
])
def test_bad_file(tmp_path, text, why):
    file = tmp_path / "sensors.toml"
    file.write_text(text)
    with pytest.raises(config.ConfigError, match=why):
        config.load_sensors(file)


def test_missing_file(tmp_path, monkeypatch):
    missing = tmp_path / "none.toml"
    with pytest.raises(config.ConfigError, match="does not exist"):
        config.load_sensors(missing)
    monkeypatch.setattr(config, "DEFAULT_PATH", missing)
    assert config.load_sensors() == {}


def test_scan_shows_names(sensors, monkeypatch, capsys):
    async def heard(seconds):
        yield SimpleNamespace(address=FREEZER), -70, None
        yield SimpleNamespace(address="AA:BB:CC:DD:EE:03"), -80, None

    monkeypatch.setattr(cli, "scan", heard)
    assert cli.main(["--config", sensors, "scan"]) == 0
    first, second, *rest = capsys.readouterr().out.splitlines()
    assert first.endswith("  freezer")
    assert second.endswith("known yet")
    assert rest[-1] == 'sensor1 = "AA:BB:CC:DD:EE:03"' and "[sensors]" not in rest


def test_scan_prints_a_config_file_that_loads(tmp_path, monkeypatch, capsys):
    async def heard(seconds):
        for address in (FREEZER, FRIDGE, FREEZER):
            yield SimpleNamespace(address=address), -70, None

    monkeypatch.setattr(cli, "scan", heard)
    file = tmp_path / "sensors.toml"
    monkeypatch.setattr(config, "DEFAULT_PATH", file)
    assert cli.main(["scan"]) == 0
    out = capsys.readouterr().out
    file.write_text(out[out.index("[sensors]"):])
    assert config.load_sensors() == {"sensor1": FREEZER, "sensor2": FRIDGE}
    assert cli.main(["--config", str(tmp_path / "new.toml"), "scan"]) == 0


@pytest.mark.parametrize("args, headings", [
    ([], ["Usage: tempifi ", "\nOptions:", "\nCommands:", "tempifi history -h"]),
    (["history"], ["Usage: tempifi history ", "\nOptions:", "\nPositional arguments:"]),
])
def test_help_headings(args, headings, monkeypatch, capsys):
    monkeypatch.setenv("NO_COLOR", "1")
    with pytest.raises(SystemExit):
        cli.main([*args, "-h"])
    out = capsys.readouterr().out
    assert [h for h in headings if h not in out] == []
