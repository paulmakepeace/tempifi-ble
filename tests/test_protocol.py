from datetime import datetime, timedelta, timezone

import pytest

from tempifi_ble import protocol

NINE = bytes.fromhex(
    "09001400ae42ffffb9a80235c2a8fd34bfa80d35f4a82735dfa8273500a93735d7a83235d8a8373552a97b35"
) + b"\xff" * 16


def test_broadcast():
    r = protocol.parse_manufacturer_data(bytes.fromhex("ada99e31"))
    assert (round(r.temperature_c, 2), round(r.humidity, 1)) == (-12.79, 76.8)
    assert protocol.parse_manufacturer_data(b"\x01\x02\x03") is None


def test_request_matches_the_app():
    assert protocol.history_request(104).hex() == "2068000000"
    assert protocol.history_request(9).hex() == "2009000000"


@pytest.mark.parametrize("count", [0, -1, 2**32])
def test_request_refuses_silly_counts(count):
    with pytest.raises(ValueError):
        protocol.history_request(count)


def test_history():
    now = datetime(2026, 1, 2, 3, 4, 25, tzinfo=timezone.utc)
    h = protocol.parse_history(NINE, now)
    assert len(h.readings) == 9 and h.age_s == 20
    assert [round(h.readings[i].temperature_f, 2) for i in (0, -1)] == [13.16, 13.75]
    assert h.readings[-1].time == now - timedelta(seconds=20)
    assert h.readings[0].time == now - timedelta(minutes=8, seconds=20)
    assert protocol.parse_history(NINE).readings[0].time is None


def test_history_without_padding_and_cut_short():
    whole = NINE[:44]
    assert protocol.history_complete(whole)
    assert len(protocol.parse_history(whole).readings) == 9
    for cut in (0, 7, 43):
        assert not protocol.history_complete(NINE[:cut])
        with pytest.raises(protocol.ProtocolError):
            protocol.parse_history(NINE[:cut])


def test_history_with_trailing_data():
    with pytest.raises(protocol.ProtocolError):
        protocol.parse_history(NINE[:44] + b"\x01")
