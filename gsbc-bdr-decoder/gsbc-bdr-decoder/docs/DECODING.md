# Decoding specification

How `bdr_decoder.py` turns the XML into values. All multi-byte fields are **big-endian**.
Bits are numbered 7 (most significant) to 0.

## XML input

```xml
<GSBCParameters>
  <Vin>…</Vin> <AbsEcuType>GSBC</AbsEcuType> <AbsEcuPartNumber>…</AbsEcuPartNumber> …
  <EEPromData>
    <RawEEPROM>
      <TR><TD CLASS="AA" /><TD CLASS="55" /></TR>   <!-- one byte per TD, hex in CLASS -->
      …
```

Every `<TD CLASS="..">` under `RawEEPROM` is one byte. Any other top-level tag (VIN, part number,
serial, make/model …) is kept as ECU info; which tags exist varies between files.

## EEPROM layout

```
5 slots × 260 bytes = 1300 bytes
slot = 20-byte header + 40 samples × 6 bytes
```

A slot whose 260 bytes are all `00` is an **empty slot**.

## Header (20 bytes, 1-indexed)

| Bytes | Field | Decoding |
| --- | --- | --- |
| 1–2 | Event Completion ID | `AA55` = TRUE (event complete) |
| 3–6 | Event ID Number | unsigned 32-bit |
| 7–10 | Engine Hours | raw × 3 min |
| 11–13 | Power-Up Time | raw × 10 ms |
| 14 | Oldest pre-trigger sample index | reported as a value only |
| 15–18 | Event Lock Number | unsigned 32-bit |
| 19 | Active following distance table index | raw |
| 20 | Trigger type | raw (`3` = "Testing") |

Example: `AA55 12345678 20190010 000112 75 00070000 01 03`
→ complete, event ID `0x12345678`, power-up raw `0x112` = 274 (2.74 s), oldest index `0x75` = 117,
lock number `0x00070000` = 458752, FDA index 1, trigger 3.

## Sample (6 bytes)

Samples are listed in the order they appear in the file; sample *n* has time = *n* × 0.5 s.

| Byte | Bit(s) | Field | Values |
| --- | --- | --- | --- |
| 1 | 7 | ABS Warning Lamp | 0/1 |
| 1 | 6 | ATC Warning Lamp | 0/1 |
| 1 | 5 | ABS Status | 0/1 |
| 1 | 4 | ABS Activity | 0/1 |
| 1 | 3 | Trailer ABS Status | 0/1 |
| 1 | 2 | Parking Brake | 0/1 |
| 1 | 1 | ATC Mud Snow Switch | 0/1 |
| 1 | 0 | ABS Off Road Switch | 0/1 |
| 2 | 7 | BDR NVM Event Storage | 0/1 |
| 2 | 6–5 | Stop Lamp Switch | raw 0–3 |
| 2 | 4–0 | Accelerator Pedal Position | see below |
| 3 | 7 | *not defined* | warns if set |
| 3 | 6 | Hill Start Aid Active | 0/1 |
| 3 | 5–0 | Vehicle Speed | raw × 1 m/s (also shown in mph = × 2.23694 and km/h = × 3.6) |
| 4 | 7–6 | Cruise Control Status | raw 0–3 |
| 4 | 5–4 | Forward Looking RADAR (FLR) Status | raw 0–3 |
| 4 | 3–0 | *not used* | warns if set |
| 5 | 7 | VDC1 Brake Lamp | 0/1 |
| 5 | 6–0 | Steering Angle | raw × 5.372° (no sign, no offset) |
| 6 | 7–6 | Driver Service Application | raw 0–3 |
| 6 | 5 | ESP Intervention | 0/1 |
| 6 | 4 | ESP Status | 0/1 |
| 6 | 3–0 | *not used* | warns if set |

### Accelerator pedal

| Raw (5 bits) | Meaning |
| --- | --- |
| 0–29 | raw × 3.2 % |
| 30 | 96–100 % |
| 31 | Invalid |

## Changing a scale

All scales are constants at the top of `bdr_decoder.py` (`ENGINE_MIN_PER_BIT`,
`POWER_UP_MS_PER_BIT`, `ACCEL_PCT_PER_BIT`, `STEERING_DEG_PER_BIT`, `STEERING_OFFSET_DEG`, …).
Update the tests in `tests/test_decoder.py` along with them.
