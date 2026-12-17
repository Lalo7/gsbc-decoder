# GSBC BDR Decoder

[![CI](https://github.com/OWNER/gsbc-bdr-decoder/actions/workflows/ci.yml/badge.svg)](https://github.com/OWNER/gsbc-bdr-decoder/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen)
![License](https://img.shields.io/badge/license-MIT-lightgrey)

Decode the EEPROM dump of a **GSBC** ABS controller (exported as XML) into readable
**Brake Data Recorder (BDR)** events, browse them in a desktop GUI, and generate a
print-ready **PDF report**.

**Zero dependencies.** Standard library only: no `pip install`, no reportlab, no pandas.
It runs on locked-down work PCs where `pip` is not allowed.

| Events | Extraction data prompt | Cover tab |
| --- | --- | --- |
| ![Events tab](docs/img/gui-events.png) | ![Dialog](docs/img/gui-dialog.png) | ![Cover tab](docs/img/gui-cover.png) |

## Features

- **GUI** (tkinter): pick an XML, see every event slot, its header data and all 40 samples.
- **PDF report** generated with a built-in PDF writer: cover page, one landscape page per event
  with all decoded values, and a page of decoding notes.
- **Prompts for the cover page:** Extraction Location, Extraction Performed by and free-text Notes.
- **Command line** mode for scripting and batch use.
- **Safe by default:** empty slots are detected, malformed XML gives a clear error, and
  anything unexpected (wrong size, incomplete events, "unused" bits set) is reported as a warning.
- **Tested:** 27 unit tests, CI on Windows and Linux, Python 3.10 – 3.14.

## Quick start

You only need Python 3.10+ (tested up to 3.14) with tkinter. The python.org installer for Windows
includes both. Note that Python builds that ship embedded inside other tools often lack tkinter/Tcl.

```bash
git clone https://github.com/OWNER/gsbc-bdr-decoder.git
cd gsbc-bdr-decoder

python bdr_gui.py            # on Windows: py bdr_gui.py
```

Try it with the included synthetic file: choose `examples/sample_gsbc.xml`, then click
**Generar PDF…**. The result should look like [`examples/sample_report.pdf`](examples/sample_report.pdf).

### Command line

```bash
python bdr_decoder.py examples/sample_gsbc.xml \
    -o report.pdf \
    -l "Test bench 2" \
    -p "Jane Doe" \
    -n "Free text.\nSecond line."
```

| Option | Meaning |
| --- | --- |
| `-o, --output` | Output PDF (default: next to the XML, `*_report.pdf`) |
| `-l, --location` | *Extraction Location*: where the XML was extracted |
| `-p, --performed-by` | *Extraction Performed by*: name of the person |
| `-n, --notes` | *Notes*: free text (`\n` = new line) |
| `--notes-file` | Read the notes from a UTF-8 text file |

If `-l`, `-p` or `-n` are omitted in an interactive terminal, the tool asks for them. In a
non-interactive run they are left blank.

### Use as a library

```python
from bdr_decoder import decode_file
from bdr_pdf import build_pdf

result = decode_file("examples/sample_gsbc.xml")
for event in result.events:
    if not event.empty:
        print(event.slot, event.header["event_id"], len(event.samples))

build_pdf(result, "report.pdf", location="Lab", performed_by="Jane", notes="Hello")
```

## What gets decoded

Each XML holds a 1,300-byte EEPROM: **5 slots × 260 bytes**, each with a 20-byte header and
40 samples of 6 bytes (sampled every 0.5 s).

- **Header:** completion ID (`AA55` = complete), event number, engine hours (3 min/bit),
  power-up time (10 ms/bit), oldest pre-trigger sample index, event lock number,
  following-distance table index, trigger type.
- **Samples:** ABS / ATC lamps and status, parking brake, off-road and mud/snow switches,
  stop lamp, accelerator pedal (3.2 %/bit), vehicle speed (m/s → mph and km/h),
  steering angle (5.372°/bit), cruise control, forward-looking RADAR status,
  driver service application, ESP status and intervention, and more.

The complete byte and bit map is in [`docs/DECODING.md`](docs/DECODING.md).

## The PDF report

| Cover page | Event page |
| --- | --- |
| ![Cover](docs/img/report-cover.png) | ![Event](docs/img/report-event.png) |

The PDF writer uses the standard Helvetica/Courier fonts, so it needs no external libraries,
but it can only print the Windows-1252 character set (Latin letters, accents, `€`, `™`, …).
Other characters, such as emoji, `≥` or CJK, are replaced with `?` in the PDF (the GUI shows them
correctly).

## Build a standalone `.exe` (Windows)

On a machine where `pip` is allowed:

```bat
scripts\build_exe.bat
```

or manually:

```bat
py -m pip install pyinstaller
py -m PyInstaller --onefile --windowed --name GSBC_BDR_Decoder --hidden-import bdr_pdf --hidden-import bdr_decoder bdr_gui.py
```

Copy `dist\GSBC_BDR_Decoder.exe` to the target PC; it does not need Python installed. Unsigned
executables may be flagged by antivirus or SmartScreen, so you may need IT approval.

## Project layout

```
bdr_decoder.py    Backend: XML reading, header/sample decoding, shared report content, CLI
bdr_pdf.py        Dependency-free PDF writer and report layout
bdr_gui.py        tkinter GUI
tests/            unittest suite (synthetic data only)
examples/         Synthetic sample XML + the report it produces
docs/             Decoding specification and screenshots
scripts/          Sample generator and Windows build script
```

## Development

```bash
python -m unittest discover -s tests -v    # no installs needed
pip install ruff && ruff check .           # optional lint
python scripts/make_sample_xml.py          # regenerate examples/sample_gsbc.xml
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for guidelines.

## Notes and limitations

- Samples are shown in the order stored in the file. *Oldest Pre-Trigger Sample Index* is
  reported as a data field only and does not reorder anything.
- Steering angle uses the spec scale (7-bit raw value × 5.372°/bit) with no sign or offset applied.
- Only trigger type `3` ("Testing") has a known name; other values are shown as numbers.
- The 2-bit fields (Stop Lamp Switch, Cruise Control Status, Driver Service Application,
  FLR Status) are shown as raw values 0–3.

## Disclaimer

This is an independent tool. It is not affiliated with, endorsed by or supported by Bendix or any
ECU manufacturer; product and company names belong to their owners. The decoded values come from
the documented byte/bit layout and have not been certified. **Do not use this output as the sole
basis for accident reconstruction or legal decisions** without validation against the
manufacturer's official tools.

Never commit real VINs, serial numbers or customer data: see [SECURITY.md](SECURITY.md).

## License

[MIT](LICENSE)
