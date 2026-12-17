import datetime as dt
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

import bdr_decoder as d  # noqa: E402
from helpers import (  # noqa: E402
    build_xml, demo_eeprom, encode_header, encode_sample, make_event, SAMPLES, SLOT_SIZE,
)


class HeaderTests(unittest.TestCase):
    """El encabezado de ejemplo que dio el cliente (valores en hex / decimal)."""

    def setUp(self):
        raw = bytes.fromhex("AA55 12345678 20190010 000112 75 00070000 01 03")
        self.h = d.decode_header(raw)

    def test_completion_id(self):
        self.assertEqual(self.h["completion_id"], 43605)
        self.assertTrue(self.h["complete"])

    def test_event_id(self):
        self.assertEqual(self.h["event_id"], 305419896)

    def test_engine_hours_raw_and_scaled(self):
        # 0x20190010 = 538509328 (el ejemplo original listaba otro decimal; el hex es el dato)
        self.assertEqual(self.h["engine_hours_raw"], 0x20190010)
        self.assertEqual(self.h["engine_minutes"], 0x20190010 * 3)

    def test_power_up(self):
        self.assertEqual(self.h["power_up_raw"], 274)
        self.assertAlmostEqual(self.h["power_up_s"], 2.74)

    def test_other_fields(self):
        self.assertEqual(self.h["oldest_pre_trigger_index"], 117)
        self.assertEqual(self.h["event_lock_number"], 458752)
        self.assertEqual(self.h["following_distance_index"], 1)
        self.assertEqual(self.h["trigger_type"], 3)

    def test_incomplete_event(self):
        h = d.decode_header(encode_header(complete=False))
        self.assertFalse(h["complete"])


class SampleTests(unittest.TestCase):
    def test_roundtrip_all_fields(self):
        kw = dict(abs_warning_lamp=1, atc_warning_lamp=0, abs_status=1, abs_activity=1,
                  trailer_abs_status=0, parking_brake=1, atc_mud_snow_switch=0,
                  abs_off_road_switch=1, bdr_nvm_event_storage=1, stop_lamp_switch=2,
                  accel_raw=10, hill_start_aid_active=1, speed_ms=33, cruise_control_status=3,
                  radar_status=2, vdc1_brake_lamp=1, steering_raw=100,
                  driver_service_application=1, esp_intervention=1, esp_status=0)
        s = d.decode_sample(7, encode_sample(**kw))
        for key, value in kw.items():
            if key in ("accel_raw", "speed_ms", "steering_raw"):
                continue
            self.assertEqual(s[key], value, key)
        self.assertEqual(s["accel_raw"], 10)
        self.assertAlmostEqual(s["accel_pct"], 32.0)
        self.assertEqual(s["speed_ms"], 33)
        self.assertAlmostEqual(s["speed_kmh"], 118.8)
        self.assertAlmostEqual(s["steering_deg"], 100 * 5.372)
        self.assertEqual(s["time_s"], 3.5)          # 7 * 0.5 s
        self.assertFalse(s["undefined_bits_set"])

    def test_pedal_special_values(self):
        s30 = d.decode_sample(0, encode_sample(accel_raw=30))
        s31 = d.decode_sample(0, encode_sample(accel_raw=31))
        self.assertIsNone(s30["accel_pct"])
        self.assertEqual(s30["accel_text"], "96-100")
        self.assertIsNone(s31["accel_pct"])
        self.assertEqual(s31["accel_text"], "Invalid")

    def test_undefined_bits_are_flagged(self):
        raw = bytearray(encode_sample())
        raw[2] |= 0x80                                # byte 3 bit 7: no definido
        self.assertTrue(d.decode_sample(0, bytes(raw))["undefined_bits_set"])

    def test_sample_cell_formats(self):
        s = d.decode_sample(2, encode_sample(speed_ms=10, accel_raw=31, steering_raw=1))
        self.assertEqual(d.sample_cell("time_s", s, "Testing"), "1.0")
        self.assertEqual(d.sample_cell("speed_mph", s, "Testing"), "22.37")
        self.assertEqual(d.sample_cell("speed_kmh", s, "Testing"), "36.00")
        self.assertEqual(d.sample_cell("steering_deg", s, "Testing"), "5.37")
        self.assertEqual(d.sample_cell("accel", s, "Testing"), "Invalid")
        self.assertEqual(d.sample_cell("trigger", s, "Testing"), "Testing")


class FileTests(unittest.TestCase):
    def _decode(self, eeprom):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "x.xml")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(build_xml(eeprom))
            return d.decode_file(path)

    def test_demo_file(self):
        r = self._decode(demo_eeprom())
        self.assertEqual(len(r.events), 5)
        self.assertEqual([e.empty for e in r.events], [False, False, True, True, True])
        self.assertEqual(len(r.events[0].samples), SAMPLES)
        self.assertEqual(r.events[0].header["event_id"], 1)
        self.assertEqual(r.warnings, [])

    def test_all_zero_eeprom(self):
        r = self._decode(bytes(SLOT_SIZE * 5))
        self.assertTrue(all(e.empty for e in r.events))

    def test_samples_keep_file_order(self):
        samples = [encode_sample(speed_ms=i) for i in range(SAMPLES)]
        r = self._decode(make_event(encode_header(oldest=17), samples) + bytes(SLOT_SIZE * 4))
        self.assertEqual([s["speed_ms"] for s in r.events[0].samples], list(range(SAMPLES)))

    def test_bad_size_warns(self):
        r = self._decode(demo_eeprom() + b"\x01\x02")
        self.assertTrue(any("not a multiple" in w for w in r.warnings))

    def test_invalid_xml(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "bad.xml")
            with open(path, "w") as fh:
                fh.write("<a><b></a>")
            with self.assertRaises(ValueError):
                d.decode_file(path)

    def test_xml_without_eeprom(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "empty.xml")
            with open(path, "w") as fh:
                fh.write("<GSBCParameters><Vin>X</Vin></GSBCParameters>")
            with self.assertRaises(ValueError):
                d.decode_file(path)


class ReportContentTests(unittest.TestCase):
    def test_clean_notes_keeps_symbols_and_newlines(self):
        text = "Línea 1: ¡hola! <&> \\ ( ) % # @ ~ €\r\n\r\n\tsangría   \x00\x07"
        out = d.clean_notes(text)
        self.assertIn("¡hola! <&> \\ ( ) % # @ ~ €", out)
        self.assertIn("\n\n", out)
        self.assertNotIn("\x00", out)
        self.assertNotIn("\t", out)
        self.assertFalse(out.endswith(" "))

    def test_clean_notes_limit(self):
        self.assertEqual(len(d.clean_notes("x" * 10000)), d.MAX_NOTES_CHARS)

    def test_clean_field_single_line(self):
        self.assertEqual(d.clean_field("  a \n b\t c "), "a b c")

    def test_cover_blocks(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "x.xml")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(build_xml(demo_eeprom()))
            r = d.decode_file(path)
        blocks = d.cover_blocks(r, dt.datetime(2026, 1, 2, 3, 4, 5), "Planta", "Lalo", "nota")
        fields = dict(f for b in blocks for f in b)
        self.assertEqual(fields["Extraction Date"], "2026-01-02")
        self.assertEqual(fields["Extraction Time"], "03:04:05")
        self.assertEqual(fields["Extraction Location"], "Planta")
        self.assertEqual(fields["Extraction Performed by"], "Lalo")
        self.assertEqual(fields["Notes"], "nota")
        self.assertEqual(fields["Total BDR Event Count"], "2")
        self.assertEqual(fields["ECU Type"], "GSBC")

    def test_event_block_rows(self):
        h = d.decode_header(encode_header(event_id=7, engine_raw=61, power_raw=12345))
        rows = dict(d.event_block_rows(h))
        self.assertEqual(rows["Event Number"], "7")
        self.assertEqual(rows["Engine Hours"], "3 hours 3 minutes")   # 61 * 3 = 183 min
        self.assertEqual(rows["Power Up Time"], "123.45 seconds")


if __name__ == "__main__":
    unittest.main()
