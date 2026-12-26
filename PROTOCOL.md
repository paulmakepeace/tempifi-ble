# The tempi.fi sensor's Bluetooth protocol

These notes come from one sensor: it reports itself as model `T2`, maker
`tempi.fi`, hardware 1.2.1, firmware 1.1.0 (although, oddly, the app says 1.0.10). Other models and versions may differ.

Each fact is marked with where it comes from:

- [M] measured for this project, over the air or from a recording of the maker's iPhone app
- [G] first published in [gpeavy/tempifi](https://github.com/gpeavy/tempifi)
- [V] the maker's [T3 user guide](https://wp.tempi.fi/wp-content/uploads/timeless/t3_user_guide_12_20_2025.pdf)
- [?] a guess

## Broadcast

- The address is random static. [M]
- The advertisement doesn't report a name, but the scan response does: `T_` and the sensor's address
  without colons. [M]
- A broadcast is sent every 1.29 s, and the same reading repeats for a minute. [M]
- Broadcasts stop while something is connected, and resume about 1 s after. [M]

Payload:

    02 01 06                                              flags
    11 07 69662e69706d65742e7777770000aaef                service UUID, little-endian
    07 ff  SS SS  HH HH  TT TT                            manufacturer data, three u16 LE

- The service UUID is `efaa0000-7777-772e-7465-6d70692e6669`; its tail is ASCII
  `www.tempi.fi`. [G], confirmed [M]
- `SS SS`, where a company ID belongs, changes with every reading. [G], confirmed [M] The low
  byte is the low byte of the minute counter. [M] The high byte drifts slowly: battery? [?]
- Humidity in % is -6 + 125 * HH / 65536. [G], not checked against another instrument
- Temperature in C is -46.85 + 175.72 * TT / 65536. [G], agrees with the app [M]

BlueZ and Home Assistant merge manufacturer data by company ID, so old readings pile up under
old "IDs". Use the raw advertisement, or only the entry that is new.

## Connection

No pairing is needed. The MTU is 23. The sensor prefers a 15 ms interval, latency 0 and a
timeout of 2 s. [M]

The service is `efaa1866-7777-772e-7465-6d70692e6669`, and its characteristics share the
base. [M]

| UUID part | Access | What it is |
|---|---|---|
| 2000 | write | command [M] |
| 2001 | read, notify | `20` and nine zeros after a finished history request [M] |
| 2010 | read | current reading [M] |
| 2020 | read | the address, then 14 bytes not understood |
| 2030 | read, notify | history data [M] |
| 2040 | read | not understood |

The current reading (2010) is 20 bytes, for example
`00010000a50042dfa82735aa47010000f056011d`. Counting from 0, byte 6 is the high byte of `SS SS`,
bytes 7-8 are humidity, bytes 9-10 are temperature, and bytes 11-14 are the minute counter,
u32 LE. [M] Byte 17 may count connections. [?] The rest is not understood.

## History request

This is what the app does. [M]

1. Turn on notifications for 2001, then for 2030.
2. Read 2020 and 2010. This can be skipped.
3. Write, with response, to 2000: `20`, then the number of readings wanted as u32 LE.
4. Join the 20-byte notifications that arrive on 2030. They hold:
   - a header of four u16 LE: the count, the seconds since the newest reading, that reading's
     `SS SS`, and `ffff`
   - for each reading, humidity then temperature, both u16 LE in the units of the broadcast,
     oldest first, one minute apart, ending with the current reading
   - `ff` to the end of the last notification
5. A notification on 2001, `20` and nine zeros, marks the end. Nothing is sent in reply.

A sensor asked for more than it holds sends all it has: a request for 600,000 returned
61,440. [M]

A request for 104 readings took 23 notifications and about 0.1 s after connecting. The
readings match those logged from the broadcasts at the time. [M]

## Not known

- Exactly how much is stored. Guide says 40 days [V] but I've pulled 61440 in one case. [M]
- What a battery change does.
- Any command other than `20`. I only pulled the one BLE trace. Careful what you send!
