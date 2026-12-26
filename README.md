# tempifi-ble

Read [tempi.fi](https://tempi.fi) Bluetooth temperature and humidity sensors from a
computer, without the phone app. You can listen to the live temperature and humidity readings
that a sensor broadcasts, and fetch the one-minute history that it stores.

This is an unofficial project, not connected with the maker. It was worked out from one T2
sensor and tested on a second. The first reports hardware 1.2.1 and firmware 1.1.0 over
Bluetooth, though the maker's app shows firmware 1.0.10 for both. Other models may behave
differently.

## Install

You need Python 3.11 or later and a Bluetooth adapter that
[bleak](https://github.com/hbldh/bleak) supports.

```shell
pip install tempifi-ble
```

## Find your sensors

```shell
tempifi scan
```

This listens for 15 seconds and prints the address, signal strength, and temperature and
humidity readings of each sensor it hears:

```text
AA:BB:CC:DD:EE:01   -71 dBm  -12.79 C    8.98 F   76.8 % humidity
AA:BB:CC:DD:EE:02   -64 dBm    3.51 C   38.32 F   55.0 % humidity
```

A sensor's reading changes once a minute, so use `-s 90` to see it change. A sensor can show
"reading not known yet" at first, because some systems, Linux among them, offer several old
readings along with the new one. The next change, within a minute, settles it.

macOS hides Bluetooth addresses and shows a long identifier instead. Use that identifier
wherever this page says address. Another Mac will show a different one for the same sensor.
macOS also has to allow your terminal to use Bluetooth, under Privacy & Security in System
Settings; without that, it stops the command at once.

## Name your sensors

Create the folder `.config/tempifi` in your home directory, and in it a file `sensors.toml`
with the sensors you want to read. List as many as you like, each with a name of your choice:

```toml
[sensors]
freezer = "AA:BB:CC:DD:EE:01"
"garage fridge" = "AA:BB:CC:DD:EE:02"
```

You don't need to type the addresses: `tempifi scan` prints these lines for every sensor
that doesn't have a name yet, ready to paste. Once a sensor is named, `scan` shows the name beside its
readings, and the `history` command accepts it. To keep the file somewhere else, give its
path before the command: `tempifi --config my-sensors.toml scan`.

## Fetch the stored history

Output is tab-separated (TSV). `--csv` accepted too.

```text
tempifi history                              # the last 60 minutes of every named sensor
tempifi history freezer -n 1440              # the last day of one
tempifi history freezer -n 100000            # everything it has stored
tempifi history freezer "garage fridge"      # some of them
tempifi history AA:BB:CC:DD:EE:03            # one that has no name
tempifi history > readings.tsv               # save them, separated by tabs
tempifi history --csv > readings.csv         # or by commas
```

Sensors are read one after another. If one can't be reached, the error goes to standard
error, the others are still read, and the command exits with status 1.

If a sensor sends fewer readings than you asked for, a message on standard error says so.

The output is a table with a header row and the columns `sensor`, `time`, `temperature_c`,
`temperature_f` and `humidity_percent`, separated by tabs, or by commas with `--csv`. Times
are local and carry their offset from UTC, for example `2026-01-02 03:04:05-08:00`.

## Use it from Python

```python
import asyncio

from tempifi_ble import fetch_history, load_sensors, scan


async def main():
    async for device, rssi, reading in scan(seconds=15):
        if reading:
            print(device.address, reading.temperature_c, reading.humidity)

    for name, address in load_sensors().items():
        history = await fetch_history(address, count=60)
        for reading in history.readings:
            print(name, reading.time, reading.temperature_c, reading.humidity)


asyncio.run(main())
```

`load_sensors()` reads the same file as the command, or another if you pass its path.
`fetch_history` raises `HistoryError` when the sensor is not heard, stops answering or drops
the connection, and bleak's `BleakError` or Python's `TimeoutError` when connecting or asking
fails.

## Good to know

- The library sends the sensor only one command: the one the maker's app uses to ask for the
  newest readings.
- A sensor does not broadcast while something is connected to it. The library disconnects as
  soon as the history has arrived.
- The maker says that 40 days are stored. One sensor has returned 61,440 readings, which is
  more than 42 days. If you ask for more than a sensor holds, it sends all it has.
- A sensor's Bluetooth name contains its address, so take both out of anything you post.

[PROTOCOL.md](https://github.com/paulmakepeace/tempifi-ble/blob/main/PROTOCOL.md) describes
the Bluetooth protocol, for anyone who wants to read these sensors from something else.

## Develop

```shell
git clone https://github.com/paulmakepeace/tempifi-ble
cd tempifi-ble
uv run pytest
```

Without [uv](https://docs.astral.sh/uv/), install `requirements.txt` and pytest in a virtual
environment, then run `pytest`.

## Credit

[gpeavy/tempifi](https://github.com/gpeavy/tempifi), a Home Assistant integration, first
published the broadcast format and its conversion formulas. No code is taken from it.

## License

MIT
