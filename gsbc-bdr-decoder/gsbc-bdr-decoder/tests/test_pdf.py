import os
import re
import subprocess
import sys
import tempfile
import unittest
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

import bdr_decoder as d  # noqa: E402
import bdr_pdf  # noqa: E402
from helpers import build_xml, demo_eeprom  # noqa: E402


def _read(path):
    with open(path, "rb") as fh:
        return fh.read()


def pdf_text(pdf_bytes: bytes) -> str:
    """Texto de todas las paginas (descomprime los streams y junta los (..) Tj)."""
    out = []
    for m in re.finditer(rb"stream\n(.*?)\nendstream", pdf_bytes, re.S):
        try:
            content = zlib.decompress(m.group(1)).decode("latin-1")
        except zlib.error:
            continue
        out += re.findall(r"\((.*?)\) Tj", content)
    return re.sub(r"\\([()\\])", r"\1", "\n".join(out))       # quita los escapes \( \) \\


class PdfTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.xml = os.path.join(self.tmp.name, "sample.xml")
        with open(self.xml, "w", encoding="utf-8") as fh:
            fh.write(build_xml(demo_eeprom()))
        self.result = d.decode_file(self.xml)

    def test_valid_structure(self):
        out = os.path.join(self.tmp.name, "r.pdf")
        bdr_pdf.build_pdf(self.result, out, "Planta 1", "Lalo", notes="hola")
        data = _read(out)
        self.assertTrue(data.startswith(b"%PDF-1.4"))
        self.assertTrue(data.rstrip().endswith(b"%%EOF"))
        # portada + 2 eventos + hoja de notas de decodificacion
        self.assertEqual(len(re.findall(rb"/Type /Page /", data)), 4)

    def test_cover_text_and_no_raw_bytes_column(self):
        out = os.path.join(self.tmp.name, "r.pdf")
        bdr_pdf.build_pdf(self.result, out, "Planta 1", "Lalo", notes="una nota")
        text = pdf_text(_read(out))
        for expected in ("Planta 1", "Lalo", "una nota", "Total BDR Event Count", "Parking Brake", "Steering Angle"):
            self.assertIn(expected, text)
        self.assertNotIn("Raw bytes", text)

    def test_long_notes_continue_on_extra_pages(self):
        out = os.path.join(self.tmp.name, "r.pdf")
        notes = "\n".join(f"nota {i}" for i in range(150))
        bdr_pdf.build_pdf(self.result, out, "L", "P", notes=notes)
        data = _read(out)
        self.assertGreater(len(re.findall(rb"/Type /Page /", data)), 4)
        self.assertIn("Notes (continued)", pdf_text(data))
        self.assertIn("nota 149", pdf_text(data))

    def test_unsupported_characters_do_not_crash(self):
        out = os.path.join(self.tmp.name, "r.pdf")
        bdr_pdf.build_pdf(self.result, out, "日本 ✓ ≥", "Ñandú", notes="€ ™ \\ ( )")
        self.assertTrue(os.path.getsize(out) > 1000)

    def test_cli_non_interactive(self):
        out = os.path.join(self.tmp.name, "cli.pdf")
        proc = subprocess.run(
            [sys.executable, os.path.join(ROOT, "bdr_decoder.py"), self.xml, "-o", out,
             "-l", "Lab", "-p", "Tester", "-n", "a\\nb"],
            capture_output=True, text=True, stdin=subprocess.DEVNULL)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("2 event(s) decoded, 3 empty slot(s).", proc.stdout)
        self.assertTrue(os.path.exists(out))

    def test_cli_missing_file(self):
        proc = subprocess.run([sys.executable, os.path.join(ROOT, "bdr_decoder.py"), "nope.xml"],
                              capture_output=True, text=True, stdin=subprocess.DEVNULL)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("Error", proc.stderr)


if __name__ == "__main__":
    unittest.main()
