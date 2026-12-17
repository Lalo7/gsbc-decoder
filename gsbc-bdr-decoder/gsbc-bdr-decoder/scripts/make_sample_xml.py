"""Genera examples/sample_gsbc.xml (datos 100 % sinteticos, sin informacion real).

    python scripts/make_sample_xml.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))

from helpers import build_xml, demo_eeprom  # noqa: E402

out = os.path.join(ROOT, "examples", "sample_gsbc.xml")
with open(out, "w", encoding="utf-8", newline="\n") as fh:
    fh.write(build_xml(demo_eeprom()))
print("Escrito:", out)
